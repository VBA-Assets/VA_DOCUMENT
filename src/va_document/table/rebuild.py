"""テーブルのシートを、構文ファイルなしで、VA Document の PDF だけから作り直す（2026-12-14 班長決定。設計書の3.4。試作：
試作\\table_from_pdf.py、試作\\table_from_pdf_check.py）。開くときの呼び出しは reopen.rebuild_sheets。

・手がかり：セルの番地の印（MCID）、罫線・コネクタ・斜線の線とその描く順（pdfwriter.py）、線の太さ（縮めた倍率が分かる）、
  複数ページのシートの切り抜きの枠（ページに置いた範囲が分かる）、折り返さない字の切り抜きの枠、図の場所。
・PDF にないもの：字も線もない列・行の幅と高さ、はみ出していないセルの折り返し、コネクタがつなぐセルの範囲、図のセルの配置など。
  線と字の位置から推し量るので、元と違うことがある（罫線で囲んでいない欄の幅と、家系図の線で起きやすい）。
・線・枠の描き方（pdfwriter.py）を変えたら、ここも合わせること（tests\\test_rebuild.py で確かめる）。
"""
from collections import Counter
from dataclasses import dataclass, field

from pypdf.generic import ContentStream

from ..doctypes import LANDSCAPE, PAGE_NUMBER_NONE, PORTRAIT, page_number_text
from ..fonts import Measure, default_fonts
from ..pdffile import placed_images, take_number
from . import marks
from .edges import TOL, fill_edges, index_of, rising, solve_edges, span_around
from .layout import AREA_FONT_SIZE
from .lines import LINE_STYLES
from .pdfwriter import DOT_RISE, MCID_COLS, REGION_EDGE
from .sheet import DEFAULT_COL_MM, DEFAULT_FONT_SIZE, DEFAULT_ROW_MM, MM, Sheet
from .sheet_lines import DIAG_DOWN, DIAG_UP, DOTTED, DOUBLE, DOWN, RIGHT, THICK, THIN, Connector, check_connector
from .textlayout import ASCENT, CELL_PADDING, LINE_GAP


# ---------- ページを読む ----------

@dataclass
class Stroke:
    points: list            # [(x, y)]（y はページの上から。後で mm の、シートの左上からの位置にする）
    width: float
    kind: str = ""
    part: int = 0           # ページの中の何番目の部分（本体、繰り返した見出し）か
    after_clip: bool = False


@dataclass
class PageMarks:
    strokes: list = field(default_factory=list)
    regions: list = field(default_factory=list)     # 部分ごとの切り抜きの枠 (左, 上, 右, 下)
    clips: dict = field(default_factory=dict)       # セル → 字の切り抜きの横の範囲
    dots: list = field(default_factory=list)        # 傍点の中心


def read_marks(reader, page):
    """ページの命令を順に読み、線・切り抜き・傍点を取り出す。"""
    out, h = PageMarks(), float(page.mediabox.height)
    path, rect, width, dash, group = [], None, 1.0, False, []
    in_part, clipped, pending = False, False, None
    curve = False

    def close_group():
        if group:
            pts = [(sum(v[0] for v in p) / len(p), sum(v[1] for v in p) / len(p)) for p in zip(*group)]     # 二重線は2本の真ん中
            kind = DOUBLE if len(group) == 2 else DOTTED if dash else ""
            out.strokes.append(Stroke(pts, width, kind, len(out.regions) - clipped, clipped))
            group.clear()

    for operands, op in ContentStream(page.get_contents(), reader).operations:
        op = op.decode() if isinstance(op, bytes) else op
        if op == "J":                           # 罫線と線の部分の始まり（pdfwriter._draw_borders_and_lines）
            in_part, clipped = True, False
        elif op == "w":
            close_group()
            width = float(operands[0])
        elif op == "d":
            dash = bool(operands[0])
        elif op in ("n", "q"):
            path, curve = [], False
        elif op == "m":
            path, curve = [(float(operands[0]), h - float(operands[1]))], False
        elif op == "l":
            path.append((float(operands[0]), h - float(operands[1])))
        elif op == "c":
            curve = True
            path.append((float(operands[4]), h - float(operands[5])))
        elif op == "re":
            x, y, w, t = (float(v) for v in operands)
            rect = (x, h - y - t, x + w, h - y)
        elif op == "S" and in_part:
            group.append(path)
            path = []
        elif op in ("f", "f*") and curve:
            xs, ys = [p[0] for p in path], [p[1] for p in path]
            out.dots.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))
        elif op in ("W", "W*") and rect:
            if in_part:
                close_group()
                e = REGION_EDGE
                out.regions.append((rect[0] + e, rect[1] + e, rect[2] - e, rect[3] - e))
                clipped = True
            else:
                pending = rect
            rect = None
        elif op == "BDC":
            mcid = operands[1].get("/MCID") if len(operands) > 1 and hasattr(operands[1], "get") else None
            if mcid is not None and pending:
                out.clips[divmod(int(mcid), MCID_COLS)] = (pending[0], pending[2])
            pending = None
        elif op == "Q":
            if in_part:
                close_group()
                in_part = False
            pending = None
    close_group()
    return out


@dataclass
class Glyph:
    ch: str
    x: float                # 左端
    y: float                # 基準線（上から）
    size: float
    bold: bool
    cell: tuple             # セルの番地 (行, 列)。表題・ヘッダー・フッターと、繰り返した見出しの字は None
    repeated: bool          # 繰り返した見出しの字か
    dotted: bool = False


def _read_glyphs(page, dots):
    """pdfplumber の1ページの字。"""
    h, out = float(page.height), []
    for c in page.chars:
        repeated = c.get("tag") == "Artifact"
        cell = divmod(c["mcid"], MCID_COLS) if c.get("mcid") is not None and not repeated else None
        out.append(Glyph(c["text"], c["matrix"][4], h - c["matrix"][5], c["size"],
                         "othic" in c["fontname"] or "ゴシック" in c["fontname"], cell, repeated))
    for x, y in dots:
        for g in out:
            if abs(y - (g.y - g.size * DOT_RISE)) < 0.05 and g.x - 0.01 < x < g.x + g.size + 0.01:
                g.dotted = True
                break
    return out


def find_scale(strokes):
    """線の太さから、縮めた倍率と、太線・細線の別を求める。倍率が分からなければ None。"""
    guesses = [s.width / LINE_STYLES[s.kind][0] for s in strokes if s.kind]
    solid = sorted({round(s.width, 4) for s in strokes if not s.kind})
    ratio = LINE_STYLES[THICK][0] / LINE_STYLES[THIN][0]
    if not guesses and len(solid) >= 2:
        guesses = [solid[0] / LINE_STYLES[THIN][0]]
    if not guesses and solid:
        w = solid[0]
        guesses = [w / LINE_STYLES[THIN][0] if w <= LINE_STYLES[THIN][0] + 1e-3 else w / LINE_STYLES[THICK][0]]
    if not guesses:
        return None
    scale = Counter(round(g, 4) for g in guesses).most_common(1)[0][0]
    for s in strokes:
        if not s.kind:
            s.kind = THICK if s.width > scale * LINE_STYLES[THIN][0] * (1 + ratio) / 2 else THIN
    return min(scale, 1.0)


# ---------- 作り直し ----------

class _Place:
    """ページの位置（ポイント）を、シートの左上からの位置（mm）にする。"""

    def __init__(self, left, top, x, y, mm):
        self.left, self.top, self.x0, self.y0, self.mm = left, top, x, y, mm

    def x(self, v):
        return (v - self.left) / self.mm + self.x0

    def y(self, v):
        return (v - self.top) / self.mm + self.y0


def rebuild(reader, pages, dt, page_number, shown, used):
    """PDF の1枚のテーブルのシートのページを、表に戻す。(Sheet, 用紙の向き, 置けなかった線の数) を返す。

    reader は pypdf の PdfReader、pages はそのシートのページ（pdfplumber）の並び。shown は (最初のページに印字した番号, 総数)。
    used は、もう使った図の番号の集まり（使った番号を足す。pdffile.take_number）。"""
    ml, mr, mt, mb = (dt.margins[k] * MM for k in (2, 3, 0, 1))
    width, height = float(pages[0].width), float(pages[0].height)
    sheet = Sheet()
    read = [read_marks(reader, reader.pages[p.page_number - 1]) for p in pages]
    glyphs = [_read_glyphs(p, m.dots) for p, m in zip(pages, read)]
    measure = Measure(default_fonts())
    sizes = Counter(round(g.size, 3) for page in glyphs for g in page if g.cell is not None)
    size = sizes.most_common(1)[0][0] if sizes else AREA_FONT_SIZE      # 描いた（縮めた後の）字の大きさ
    body = ml, mt, width - mr, height - mb             # 余白の内側（左, 上, 右, 下）
    scale = find_scale([s for m in read for s in m.strokes]) or _scale_without_lines(size, read, glyphs, body)
    full = size / scale
    sheet.font_size = round(full * 2) / 2 if abs(full * 2 - round(full * 2)) < 0.02 else round(full, 2)
    mm = MM * scale
    number = page_number_text(page_number, *shown) if page_number != PAGE_NUMBER_NONE else ""
    _put_areas(sheet, glyphs[0], measure, body, number)
    top = mt + (2 * AREA_FONT_SIZE * LINE_GAP if sheet.title else 0.0)
    if len(pages) > 1 and all(m.regions for m in read):
        place, x_sure, y_sure = _place_pages(sheet, read, glyphs, mm)
    else:
        place, x_sure, y_sure = [_Place(ml, top, 0.0, 0.0, mm)] * len(pages), set(), set()
    borders, paths = _split_strokes(read, place)
    lines_of, clips = _cell_lines(read, glyphs, place, mm)
    box = _text_boxes(lines_of, size, mm, measure)
    cols, rows = _axes(borders, [p for p in paths if len(p[0]) == 4], box, clips, x_sure, y_sure, CELL_PADDING * scale / mm)
    cols, rows = [round(v, 1) for v in cols], [round(v, 1) for v in rows]   # 境目を丸める（幅を丸めると、ずれが積み重なる）
    sheet.col_widths = [round(b - a, 1) for a, b in zip(cols, cols[1:])]
    sheet.row_heights = [round(b - a, 1) for a, b in zip(rows, rows[1:])]
    _put_borders(sheet, borders, cols, rows, paths)
    unplaced = _put_paths(sheet, paths, cols, rows)
    _put_cells(sheet, lines_of, clips, cols, rows, size, CELL_PADDING * scale, mm, measure)
    _put_images(sheet, pages, read, place, cols, rows, used)
    _put_repeats(sheet, read, cols, rows, mm)
    return sheet, LANDSCAPE if width > height else PORTRAIT, unplaced


def _scale_without_lines(size, read, glyphs, body):
    """線のない表の、縮めた倍率。用紙いっぱいに置いてあり、字が既定の大きさより小さければ、既定の大きさから縮めたとみる。"""
    left, top, right, bottom = body
    ends = [(r[2] - r[0] + left, r[3] - r[1] + top) for m in read for r in m.regions[:1]] \
        or [(g.x + g.size, g.y) for page in glyphs for g in page if g.cell is not None]
    full = any(x - left >= 0.85 * (right - left) or y - top >= 0.85 * (bottom - top) for x, y in ends)
    return min(1.0, size / DEFAULT_FONT_SIZE) if full else 1.0


def _put_areas(sheet, glyphs, measure, body, number):
    """表題・ヘッダー・フッター（番地の印のない字）。body は余白の内側 (左, 上, 右, 下)、number は印字したページ番号。"""
    left, top, right, bottom = body
    areas = {"header": [], "title": [], "footer": []}
    for g in glyphs:
        if g.cell is None and not g.repeated:
            middle = g.y - g.size * 0.36
            areas["header" if middle < top else "footer" if middle > bottom else "title"].append(g)
    for name in ("footer", "header"):
        if number and "".join(g.ch for g in areas[name]).endswith(number):
            del areas[name][-len(number):]
            break
    for name, own in areas.items():
        ink = [g for g in own if g.ch.strip()]
        if not ink:
            continue
        align = ""
        if name == "header" and ink[0].x > left + 1:
            end = max(g.x + measure.width(g.ch, g.size, g.bold) for g in ink if abs(g.y - ink[0].y) < 0.1)
            align = marks.RIGHT if abs(end - right) < 1 else marks.CENTER
        setattr(sheet, name, align + "".join(g.ch for g in own))


def _place_pages(sheet, read, glyphs, mm):
    """複数ページのシートの、ページごとの _Place と、ページの境目（列・行の境目でもある）の位置。"""
    mains = [m.regions[0] for m in read]
    down = _grid(mains, [[g.cell[0] for g in page if g.cell] for page in glyphs])
    across = len(read) // down
    wide, tall = [0.0], [0.0]
    for j in range(across):
        wide.append(wide[-1] + (mains[j * down][2] - mains[j * down][0]) / mm)
    for i in range(down):
        tall.append(tall[-1] + (mains[i][3] - mains[i][1]) / mm)
    sheet.pages_wide, sheet.pages_tall = across, down
    return [_Place(r[0], r[1], wide[k // down], tall[k % down], mm) for k, r in enumerate(mains)], set(wide), set(tall)


def _split_strokes(read, place):
    """線を、罫線 [(点の並び, 線の種類, 横か)] と、コネクタ・斜線 [(点の並び, 線の種類)] に分ける（位置は mm）。罫線は、横、縦の
    順に、コネクタ・斜線より先に描いてある。"""
    borders, paths = [], {}
    for m, at in zip(read, place):
        vertical_seen = other_seen = False
        for s in m.strokes:
            if s.part:                  # 繰り返した見出しの部分
                continue
            pts = [(at.x(x), at.y(y)) for x, y in s.points]
            level, plumb = abs(pts[0][1] - pts[-1][1]) < 0.01, abs(pts[0][0] - pts[-1][0]) < 0.01
            if len(pts) == 2 and (level or plumb) and not s.after_clip and not other_seen and not (level and vertical_seen):
                vertical_seen = vertical_seen or plumb
                borders.append((pts, s.kind, level))
            else:
                other_seen = True
                # ページの境目をまたぐ線は、2つのページに出ているので、1つにする
                key = (tuple((round(x, 1), round(y, 1)) for x, y in pts), s.kind) if len(read) > 1 else len(paths)
                paths.setdefault(key, (pts, s.kind))
    return borders, list(paths.values())


def _cell_lines(read, glyphs, place, mm):
    """({セル: 行ごとの字}, {セル: 字の切り抜きの横の範囲}) を返す。字の位置はシートの左上からのポイント、範囲は mm。"""
    cells, clips = {}, {}
    for m, page, at in zip(read, glyphs, place):
        for g in page:
            if g.cell is not None:
                g.x, g.y = at.x(g.x) * mm, at.y(g.y) * mm
                cells.setdefault(g.cell, []).append(g)
        for key, (a, b) in m.clips.items():
            clips.setdefault(key, (at.x(a), at.x(b)))
    return {key: _lines_of(own) for key, own in cells.items()}, clips


def _text_boxes(lines_of, size, mm, measure):
    """{セル: 字の範囲 (左, 上, 右, 下)}（mm）。"""
    step, out = size * LINE_GAP, {}
    for key, lines in lines_of.items():
        above = (step - size) / 2 + size * ASCENT       # 行の上の端から基準線まで
        out[key] = (min(ln[0].x for ln in lines) / mm, (lines[0][0].y - above) / mm,
                    max(ln[-1].x + measure.width(ln[-1].ch, size, ln[-1].bold) for ln in lines) / mm,
                    (lines[-1][0].y - above + step) / mm)
    return out


def _lines_of(glyphs):
    """セルの字を、基準線ごとの行に分ける。"""
    lines = []
    for g in glyphs:
        if lines and abs(lines[-1][-1].y - g.y) < 0.05 and g.x > lines[-1][-1].x - 0.01:
            lines[-1].append(g)
        else:
            lines.append([g])
    return lines


def _with_marks(glyphs, n=0):
    """同じ書式の字の並びに、太字・傍点と、均等割付（n 字の幅。0 ならしない）の記号を付けた字。"""
    star = "*" * ((2 if glyphs[0].bold else 0) + (1 if glyphs[0].dotted else 0))
    text = "".join(g.ch for g in glyphs)
    return f"{star}[{text}]{{{n}}}{star}" if n else star + text + star


def _line_text(line, size, measure):
    """1行の字に、太字・傍点・均等割付の記号を付けた字。"""
    width = lambda g: measure.width(g.ch, size, g.bold)
    groups, k = [], 0
    while k < len(line):            # 字の間が、字の幅より広く、等しいところ：均等割付
        j = k + 1
        gap = lambda m: line[m].x - line[m - 1].x - width(line[m - 1])
        if j < len(line) and gap(j) > 0.05 * size:
            first = gap(j)
            while j < len(line) and abs(gap(j) - first) < 0.02 * size:
                j += 1
            n = round((line[j - 1].x + width(line[j - 1]) - line[k].x) / size)
            groups.append((line[k:j], n))
        else:
            groups.append((line[k:j], 0))
        k = j
    runs = []                       # 続けて書ける字の並び [(字の並び, 均等割付の字数)]
    for part, n in groups:
        last = runs[-1] if runs else None
        if last and not n and not last[1] and (last[0][0].bold, last[0][0].dotted) == (part[0].bold, part[0].dotted):
            last[0].extend(part)
        else:
            runs.append((part, n))
    return "".join(_with_marks(part, n) for part, n in runs)


def _grid(regions, rows_on):
    """複数ページのシートの、縦に並ぶページの数（段の数）。ページは、上から下へ、次に右の列へ並ぶ。"""
    n = len(regions)
    for m in range(n, 0, -1):
        if n % m:
            continue
        ok = True
        for k in range(n):
            j, i = divmod(k, m)
            same_col, same_row = regions[j * m], regions[i]
            ok = ok and abs((regions[k][2] - regions[k][0]) - (same_col[2] - same_col[0])) < 0.1
            ok = ok and abs((regions[k][3] - regions[k][1]) - (same_row[3] - same_row[1])) < 0.1
        for a in range(n):
            for b in range(a + 1, n):
                if a // m == b // m and rows_on[a] and rows_on[b] and max(rows_on[a]) >= min(rows_on[b]):
                    ok = False
        if ok:
            return m
    return n


def _text_row_edges(known, down):
    """線で決まらない行の上の端を、字の位置から決める（known に足す）。セルの字は、既定で上下の中央に置く（2026-12-15 班長指示。
    それまでは上）ので、隣り合う行の字の中央の間の幅（いちばん多いもの）を行の高さとみて、字の中央から上へその半分の所とする。
    隣り合う行がなければ、字の上の端とする（字は上に寄せたとみて、記号 :^: を付ける。PDF の見た目は同じ）。"""
    centre = {r: (a + b) / 2 for r, (a, b) in down.items()}
    pitches = Counter(round(centre[r + 1] - centre[r], 1) for r in centre
                      if r + 1 in centre and r not in known and r + 1 not in known and centre[r + 1] > centre[r])
    pitch = pitches.most_common(1)[0][0] if pitches else 0.0
    for r in sorted(down):
        if r in known:
            continue
        top = min(down[r][0], centre[r] - pitch / 2) if pitch else down[r][0]
        if r - 1 in down:
            top = max(top, down[r - 1][1])
        known[r] = max(top, max((v for i, v in known.items() if i < r), default=0.0))


def _axes(borders, paths, box, clips, x_sure, y_sure, pad):
    """列と行の境目（mm）。"""
    xs, ys = set(x_sure), set(y_sure)
    for pts, _, level in borders:
        xs.update((pts[0][0], pts[-1][0]))
        ys.update((pts[0][1], pts[-1][1]))
    for pts, _ in paths:             # カギ線：終点は、終点の範囲の端。真ん中でない角は、終点の手前の列（行）の端
        axis, into = (0, xs) if abs(pts[0][1] - pts[1][1]) < 0.01 else (1, ys)
        into.add(pts[-1][axis])
        if abs(pts[1][axis] - (pts[0][axis] + pts[-1][axis]) / 2) > TOL:
            into.add(pts[1][axis])
    for a, b in clips.values():
        xs.update((a, b))
    max_c = max([c for _, c in box] + [0])
    max_r = max([r for r, _ in box] + [0])
    across, down = {}, {}
    for (r, c), (x0, y0, x1, y1) in box.items():
        if (r, c) in clips:                 # はみ出した字。この列の中にあるのは、左・右にそろえた端か、中央
            left, right = clips[r, c]
            x0 = x1 = x0 if abs(x0 - pad - left) < TOL else x1 if abs(x1 + pad - right) < TOL else (x0 + x1) / 2
        a, b = across.get(c, (1e9, -1e9))
        across[c] = min(a, x0), max(b, x1)
        a, b = down.get(r, (1e9, -1e9))
        down[r] = min(a, y0), max(b, y1)
    known_x = solve_edges(xs, across, DEFAULT_COL_MM)
    _add_text_edges(known_x, across, box, clips, pad)
    known_x = rising(known_x)
    known_y = solve_edges(ys, down, DEFAULT_ROW_MM)
    _text_row_edges(known_y, down)
    known_y = rising(known_y)
    cols = fill_edges(known_x, max(max_c + 1, max(known_x)), DEFAULT_COL_MM)
    rows = fill_edges(known_y, max(max_r + 1, max(known_y)), DEFAULT_ROW_MM)
    return cols, rows


def _add_text_edges(known, across, box, clips, pad):
    """線のない列の境目を、その列の字の左端・右端のうち、多くそろっているほうから決めて、known に足す。"""
    for c in sorted(across):
        if c in known:
            continue
        own = [b for k, b in box.items() if k[1] == c and k not in clips] or [(across[c][0], 0, across[c][1], 0)]
        lefts = Counter(round(b[0], 1) for b in own).most_common(1)[0]
        rights = Counter(round(b[2], 1) for b in own).most_common(1)[0]
        if lefts[1] >= rights[1]:
            known[c] = lefts[0] - pad
        elif c + 1 not in known:
            known[c + 1] = rights[0] + pad


def _put_borders(sheet, borders, cols, rows, paths):
    for pts, kind, level in borders:
        a, b = (pts[0][0], pts[-1][0]) if level else (pts[0][1], pts[-1][1])
        at = pts[0][1] if level else pts[0][0]
        along, fixed = (cols, rows) if level else (rows, cols)
        i, j, k = index_of(along, a), index_of(along, b), index_of(fixed, at)
        if None in (i, j, k):
            paths.append((pts, kind))        # セルの辺に乗らない線：コネクタ
            continue
        for n in range(i, j):
            if level:
                sheet.hlines[(k, n)] = kind
            else:
                sheet.vlines[(n, k)] = kind


def _put_paths(sheet, paths, cols, rows):
    """コネクタ（×も）と斜線。置けなかった線の数を返す。"""
    k, unplaced, last = 0, 0, None
    while k < len(paths):
        pts, kind = paths[k]
        pair = paths[k + 1][0] if k + 1 < len(paths) else None
        slope = len(pts) == 2 and abs(pts[0][0] - pts[1][0]) > 0.01 and abs(pts[0][1] - pts[1][1]) > 0.01
        if slope:
            (x0, y0), (x1, y1) = pts
            small = abs(abs(x1 - x0) - 2.8) < 0.05 and abs(abs(y1 - y0) - 2.8) < 0.05
            if small and last is not None and pair and len(pair) == 2 and abs(pair[0][0] - x0) < 0.05:
                last.cross = True
                k += 2
                continue
            c = [index_of(cols, v) for v in sorted((x0, x1))]
            r = [index_of(rows, v) for v in sorted((y0, y1))]
            if None in c + r:
                unplaced += 1
            else:
                sheet.diagonals.append((r[0], c[0], r[1] - 1, c[1] - 1, DIAG_DOWN if y1 > y0 else DIAG_UP))
            last = None
            k += 1
            continue
        last = _connector(pts, kind, cols, rows)
        if last is None:
            unplaced += 1
        else:
            sheet.connectors.append(last)
        k += 1
    return unplaced


def _connector(pts, kind, cols, rows):
    """カギ線・直線の、つなぐセルの範囲を求めたコネクタ。求まらなければ None。"""
    right = abs(pts[0][1] - pts[1][1]) < 0.01
    along, side = (cols, rows) if right else (rows, cols)
    if not right:
        pts = [(y, x) for x, y in pts]
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    end = index_of(along, x1)
    to, frm = span_around(side, y1), span_around(side, y0)
    if end is None or end >= len(along) - 1 or to is None or frm is None:
        return None
    start, centre = index_of(along, x0), False
    if start is not None and start > 0:
        first = (start - 1, start - 1)
    else:
        first, centre = span_around(along, x0), True
        if first is None:
            return None
    before = len(pts) == 4 and abs(pts[1][0] - (x0 + x1) / 2) > TOL or len(pts) == 2
    box = lambda a, s: (s[0], a[0], s[1], a[1]) if right else (a[0], s[0], a[1], s[1])
    way = RIGHT if right else DOWN
    begin, finish = box(first, frm), box((end, end), to)
    if check_connector(way, begin, finish):
        return None
    return Connector.between(begin, finish, way, centre, before, kind)


def _put_cells(sheet, lines_of, clips, cols, rows, size, pad, mm, measure):
    """セルの字を、配置の記号を付けて入れ、折り返すセルに印を付ける。"""
    tol = 0.06 * mm
    for (r, c), lines in sorted(lines_of.items()):
        x0, x1 = cols[c] * mm, cols[c + 1] * mm
        y0, y1 = rows[r] * mm, rows[r + 1] * mm
        width = lambda g: measure.width(g.ch, size, g.bold)
        ends = [(ln[0].x, ln[-1].x + width(ln[-1])) for ln in lines]
        head, indent = _align_across([a - x0 - pad for a, _ in ends], [x1 - pad - b for _, b in ends], size, tol)
        step = size * LINE_GAP
        above = lines[0][0].y - (step - size) / 2 - size * ASCENT - y0         # 字の上のあき
        head += _align_down(above, y1 - y0 - above - step * len(lines), tol)
        if indent:
            head += f"->{indent} "
        texts = [_line_text(ln, size, measure) for ln in lines]
        body = texts[0]
        room = x1 - x0 - 2 * pad - indent * size
        # どの行も列の幅に収まれば、折り返すセルとみる（はみ出す行があれば、折り返さないセル）
        wraps = (r, c) not in clips and all(b - a <= max(room, size) + 0.05 for a, b in ends)
        for prev, line, text in zip(lines, lines[1:], texts[1:]):
            used = prev[-1].x + width(prev[-1]) - prev[0].x
            # 次の字が入らないときは、折り返した行とみる
            body += text if wraps and used + width(line[0]) > room + 0.05 else "\n" + text
        sheet.cells[(r, c)] = head + body.replace("****", "")
        if wraps and len(lines) > 1:
            sheet.wrap.add((r, c))


def _align_across(lefts, rights, size, tol):
    """行ごとの左のあき・右のあきから、(左右の配置の記号, 左インデントの字数) を決める。"""
    near = lambda gaps: all(abs(g) < tol for g in gaps)
    if near(lefts):
        return "", 0
    if near(rights):
        return marks.RIGHT, 0
    if all(abs(a - b) < 2 * tol for a, b in zip(lefts, rights)):
        return marks.CENTER, 0
    n = round(min(lefts) / size)
    return "", n if n > 0 and abs(min(lefts) - n * size) < 2 * tol else 0


def _align_down(above, below, tol):
    """字の上のあき・下のあきから、上下の配置の記号を決める（既定の中央は ""。上下のあきが同じなら中央とする。セルに入りきらない
    字は、配置によらず上の端から置くので〔textlayout〕、中央とする）。"""
    if abs(above - below) < 2 * tol or below < -tol:
        return ""
    return marks.TOP if abs(above) < tol else marks.BOTTOM if abs(below) < tol else ""


def _put_images(sheet, pages, read, place, cols, rows, used):
    """図を、その場所を囲むいちばん小さいセルの範囲に置く。"""
    seen = set()
    for page, m, at in zip(pages, read, place):
        for numbers, (x0, y0, x1, y1) in placed_images(page):
            if m.regions:               # 繰り返した見出しの中の図は、本体の枠の外にある
                a, b, c, d = m.regions[0]
                if min(x1, c) - max(x0, a) < 1 or min(y1, d) - max(y0, b) < 1:
                    continue
            x0, y0, x1, y1 = at.x(x0), at.y(y0), at.x(x1), at.y(y1)
            key = tuple(numbers), round(x0), round(y0)
            if key in seen:             # ページの境目をまたぐ図は、2つのページに出ている
                continue
            seen.add(key)
            c1 = max((i for i, e in enumerate(cols[:-1]) if e <= x0 + TOL), default=0)
            r1 = max((i for i, e in enumerate(rows[:-1]) if e <= y0 + TOL), default=0)
            c2 = min((i for i, e in enumerate(cols) if e >= x1 - TOL), default=len(cols) - 1)
            r2 = min((i for i, e in enumerate(rows) if e >= y1 - TOL), default=len(rows) - 1)
            mark = marks.image_mark(take_number(numbers, used), max(1, r2 - r1), max(1, c2 - c1))
            sheet.set_text(r1, c1, sheet.text(r1, c1) + mark)


def _put_repeats(sheet, read, cols, rows, mm):
    """2ページ目からの上・左に繰り返した見出しの行・列（切り抜きの枠の高さ・幅から）。"""
    for m in read:
        for part in m.regions[1:]:
            main = m.regions[0]
            if abs(part[3] - main[1]) < 0.1 and abs(part[0] - main[0]) < 0.1 and sheet.title_rows is None:
                k = index_of(rows, (part[3] - part[1]) / mm)
                sheet.title_rows = (0, k - 1) if k else None
            if abs(part[2] - main[0]) < 0.1 and abs(part[1] - main[1]) < 0.1 and sheet.title_cols is None:
                k = index_of(cols, (part[2] - part[0]) / mm)
                sheet.title_cols = (0, k - 1) if k else None
