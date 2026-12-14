"""シートをページに組む（ページ分け・見出しの繰り返し・表題・ヘッダー・フッター）。描くのは pdfwriter。
長さはポイント、y はページの上から。

・シートの使っている範囲（sheet.Sheet.used_size）の全体が、シートの指定のページ数（はじめは 1 ページ）に収まるように縮める
  （入るときは縮めも広げもしない）。表は余白の内側の左上に置く。
・複数ページのシートでは、指定した見出しの行・列（sheet.Sheet.title_rows・title_cols）を、2ページ目からの上・左に繰り返す。
  繰り返した字の鍵は ("repeat", 行, 列) とする（pdfwriter が、開き直しで数えない印を付ける）。
・フィルタは画面だけのもので、隠した行（sheet.Sheet.hidden）も、すべて組む（2026-11-29 班長指示。filtering.py）。
・表題（sheet.Sheet.title）は、表のセルではなく、シートの最初のページの本文の上の端に、文書の種類の表題の配置で1行に置き、
  1行空けて表を置く（ヘッダー・フッターと同じように、シートごとに決める。最初のページだけとするのは 2026-11-29 班長指示）。
  横に分けた右のページも、行の高さがそろうように、同じだけ空ける。2ページ目より下のページは、本文の上の端から表を置く。
"""
import math
from bisect import bisect_right
from dataclasses import dataclass, field, replace
from itertools import accumulate

from . import filtering, marks
from .sheet import DEFAULT_ROW_MM, MAX_SIZE_MM, MIN_SIZE_MM, MM
from ..doctypes import DOC_TYPES, page_size
from ..fonts import Measure, default_fonts
from .textlayout import ASCENT, CELL_PADDING, LINE_GAP, arrange, count_lines, layout_text, paddings, text_lines

AREA_FONT_SIZE = 10.5           # ヘッダー・表題・フッター・ページ番号の字の大きさ（縮めない）
REPEAT_KEY = "repeat"           # 繰り返した見出しの字の鍵：("repeat", 行, 列)
FILTER_MARK_MM = 4.0            # 列の幅を字に合わせるとき、見出しの▼（画面だけ）が字に重ならないように足す幅（mm）


@dataclass
class PageLayout:
    """シートの1ページ分を組んだ結果。複数のページに分けたシートでは、off_x・off_y がそのページの左上に当たる位置（縮めた
    後のポイント。表の左上から）、col_range・row_range がそのページに置く列と行である。"""
    sheet: object
    page_w: float
    page_h: float
    margins: tuple              # (上, 下, 左, 右)（ポイント）
    scale: float
    rows: int                   # 組んだ範囲の行の数
    cols: int
    glyphs: list = field(default_factory=list)
    cell_glyphs: dict = field(default_factory=dict)     # (行, 列)・"header"・"footer" → [Glyph]
    clips: dict = field(default_factory=dict)           # 折り返さないセル → 字を出してよい横の範囲 (左, 右)（ポイント）
    off_x: float = 0.0
    off_y: float = 0.0
    pictures: dict = field(default_factory=dict)        # 図の記号のあるセル → 図の場所 (左, 上, 右, 下)（mm。シートの左上から）
    col_range: tuple = (0, 0)       # このページの列（始め, 終わりの次）
    row_range: tuple = (0, 0)
    region: tuple = None            # 複数ページのとき、罫線・線を描いてよい範囲 (左, 上, 右, 下)。1ページなら None
    sheet_index: int = 0
    table_top: float = None         # 表の上の端（ポイント。ページの上から）。None は本文の上の端
    repeats: list = field(default_factory=list)     # このページに繰り返す見出しの部分（PageLayout と同じ形。parts）

    def parts(self):
        """このページに置く表の部分：本体と、繰り返す見出し（左上の角・上の行・左の列）。それぞれ x・y・cell_rect が使える。"""
        return [self] + self.repeats

    def x(self, mm):
        return self.margins[2] + mm * MM * self.scale - self.off_x

    @property
    def top(self):
        """表の上の端（ポイント。ページの上から）。表題を置くページ（と、その右のページ）では、本文の上の端より下になる。"""
        return self.margins[0] if self.table_top is None else self.table_top

    def y(self, mm):
        return self.top + mm * MM * self.scale - self.off_y

    def cell_rect(self, r, c):
        """セルの (左, 上, 右, 下)（ポイント。ページの上から）。"""
        x0, y0, x1, y1 = self.sheet.cell_box(r, c)
        return self.x(x0), self.y(y0), self.x(x1), self.y(y1)

    def cell_at(self, px, py):
        """ページの上の点（ポイント）にあるセル (行, 列)。このページに置いた範囲（繰り返した見出しも）の外なら None。"""
        s = self.sheet
        if px < self.margins[2] or py < self.top:
            return None
        for part in self.parts():
            (r1, r2), (c1, c2) = part.row_range, part.col_range
            if px < part.x(s.col_x(c1)) or py < part.y(s.row_y(r1)):
                continue
            r = next((r for r in range(r1, r2) if py < part.y(s.row_y(r + 1))), None)
            c = next((c for c in range(c1, c2) if px < part.x(s.col_x(c + 1))), None)
            if r is not None and c is not None:
                return r, c
        return None


def fit_row_heights(sheet, rows, variants, fonts=None):
    """rows の行で、2行以上になる字（折り返し・セルの中の改行）が入らなければ、行の高さを広げる（縮めない）。広げた行の数を
    返す（2026-11-29 班長指示「自動で広げる」。入らないと、上下の行に重なるため）。variants(行, 列) は、そのセルの字の
    並び（画面の記号の字と、PDF の実名の字の両方が入る高さにする）。"""
    grown = 0
    for r, need in _line_heights(sheet, rows, variants, 2, fonts).items():
        if need > sheet.row_heights[r] + 0.05:
            sheet.row_heights[r] = _round_size(need)
            grown += 1
    return grown


def _line_heights(sheet, rows, variants, min_lines, fonts=None):
    """rows の行のうち字のある行の、字の行がすべて入る高さ（mm）を {行: 高さ} で返す。min_lines 行より少ないセルは数えない
    （数えるセルのない行は 0）。"""
    measure = Measure(fonts or default_fonts())
    size = sheet.font_size
    in_row = {}
    for r, c in sheet.cells:
        in_row.setdefault(r, []).append(c)
    heights = {}
    for r in sorted(set(rows) & set(in_row)):
        heights[r] = 0.0
        for c in in_row[r]:
            for text in variants(r, c):
                r2, c2 = sheet.text_end(r, c, text)
                n = count_lines(text, sum(sheet.col_widths[c:c2 + 1]) * MM, size, CELL_PADDING, measure,
                                (r, c) in sheet.wrap)
                if n >= min_lines:      # 図の範囲が下の行にまたがるときは、下の行の高さも使う
                    heights[r] = max(heights[r], n * size * LINE_GAP / MM - sum(sheet.row_heights[r + 1:r2 + 1]))
    return heights


def _round_size(mm):
    """幅・高さを、0.1mm きざみに切り上げ、使える範囲に収める。"""
    return max(MIN_SIZE_MM, min(MAX_SIZE_MM, math.ceil(mm * 10 - 1e-6) / 10))


def auto_row_heights(sheet, rows, variants, fonts=None):
    """rows の行の、字に合わせた高さ（mm）を {行: 高さ} で返す（行の番号の境目のダブルクリック。Excel と同じく、縮めもする。
    2026-11-29 班長指示）。字の行が既定の高さに入る行と、字のない行は、既定の高さにする。"""
    need = _line_heights(sheet, rows, variants, 1, fonts)
    return {r: _round_size(max(DEFAULT_ROW_MM, need.get(r, 0.0))) for r in rows}


def fit_col_widths(sheet, cols, variants, fonts=None):
    """cols の列の、字に合わせた幅（mm）を {列: 幅} で返す（列の名前の境目のダブルクリック。Excel と同じ。2026-11-29 班長指示）。
    合わせる字のない列は入れない（幅を変えない）。折り返すセルは、今の幅で折り返して出ている行の長さを数える（1行で出ている
    字は、その長さになる。折り返している字は、広げない。この PC の Excel の動きを確かめた。2026-11-29。はじめは改行のない折り返しの
    セルを数えず、住所の列が見出しの幅まで縮んだ。班長指摘）。絞り込みで隠した行は数えない。"""
    measure = Measure(fonts or default_fonts())
    size = sheet.font_size
    area = filtering.area(sheet)
    cols = set(cols)
    widths = {}
    for r, c in sheet.cells:
        if c not in cols or r in sheet.hidden:
            continue
        mark = FILTER_MARK_MM if area is not None and r == area.head and c in area.cols else 0.0
        for text in variants(r, c):
            if not marks.plain(text):       # 図の記号だけのセル（字がないので、図の大きさを決めている列の幅を縮めない）
                continue
            lead = marks.split_lead(text)
            left, right = paddings(lead, size, CELL_PADDING, None)
            inner = max(sheet.col_widths[c] * MM - left - right, size)      # 折り返す幅（count_lines と同じ）
            lines = text_lines(lead.body, inner, size, measure, (r, c) in sheet.wrap)
            longest = max(sum(atom[0] for atom in line) for line in lines)
            need = (longest + left + right) / MM + mark
            if marks.find_images(text):     # 図と字のセル：図の場所が要るので、縮めない
                need = max(need, sheet.col_widths[c])
            widths[c] = max(widths.get(c, 0.0), need)
    return {c: _round_size(w) for c, w in widths.items()}


def title_block(sheet):
    """表の上に置く表題の分の高さ（ポイント。表題の1行と、空ける1行）。表題がなければ 0。字の中身（実名か記号か）によらない
    ように、表題は1行とする（開き直しの突き合わせ〔recover.py〕で、同じ位置になるように）。"""
    return 2 * AREA_FONT_SIZE * LINE_GAP if sheet.title else 0.0


def _title_glyphs(text, lay, measure, doc_type):
    """表題を、本文の上の端の1行に、文書の種類の表題の配置で組む。本文の幅に入らないときは、入るまで字を小さくする。"""
    lead = marks.split_lead(marks.TITLE + marks.split_lead(text).body)
    left, right = lay.margins[2], lay.page_w - lay.margins[3]
    size = AREA_FONT_SIZE
    pad_left, pad_right = paddings(lead, size, 0, doc_type)
    used = sum(atom[0] for line in text_lines(lead.body, 0, size, measure, False) for atom in line)
    if used + pad_left + pad_right > right - left:
        size *= (right - left) / (used + pad_left + pad_right)
    box = (left, lay.margins[0], right, lay.margins[0] + AREA_FONT_SIZE * LINE_GAP)
    return layout_text(marks.TITLE + marks.MIDDLE + lead.body, box, size, 0, measure, doc_type, wrap=False)


def repeated(span, start):
    """start 番目の行（列）から始まるページに繰り返す見出しの (始め, 終わりの次)。なければ None。span は見出しの
    (始め, 終わり〔含む〕)。そのページに見出しそのものがあるところ（始めのページ）では、繰り返さない（Excel の
    「印刷タイトル」と同じ）。"""
    if span is None or start <= span[0]:
        return None
    return span[0], min(span[1] + 1, start)


def _repeat_size(sizes, span, start):
    rep = repeated(span, start)
    return sum(sizes[rep[0]:rep[1]]) if rep else 0.0


def _split(sizes, limit, span=None, first=None):
    """長さの並びを、順に limit を超えないように区切った (始め, 終わりの次) の並び（1つで超えるものは、それだけで区切る）。
    2つ目からの区切りには、繰り返す見出し（span）の分を数える。1つ目の区切りの長さが違うときは first（表題のある分）。"""
    ranges, start, used = [], 0, 0.0
    for i, size in enumerate(sizes):
        room = limit if ranges or first is None else first
        if i > start and used + size > room + 1e-6:
            ranges.append((start, i))
            start, used = i, _repeat_size(sizes, span, i)
        used += size
    ranges.append((start, len(sizes)))
    return ranges


def _fits(sizes, ranges, span, limit, first=None):
    return all(_repeat_size(sizes, span, a) + sum(sizes[a:b]) <= (limit if k or first is None else first) + 1e-6
               for k, (a, b) in enumerate(ranges))


def _used_span(span, count):
    """見出しの指定のうち、使っている範囲にある分。なければ None。"""
    if span is None or span[0] >= count:
        return None
    return span[0], min(span[1], count - 1)


def page_plan(sheet, settings):
    """シートのページ分け。(ページの幅, 高さ, 余白〔上, 下, 左, 右〕, 使っている行の数, 列の数, 縮める倍率, 横のページごとの
    列の範囲, 縦のページごとの行の範囲)（ポイント）。

    使っている範囲の全体が、シートの指定（横 pages_wide・縦 pages_tall ページ）に収まる、いちばん大きい倍率にする（広げない。
    Excel の「次のページ数に合わせて印刷」と同じ。2026-11-29 班長指示）。ページの区切りは、行と列の境目にする（セルの途中で
    切らない）。繰り返す見出しの行・列がある場合は、その分も数える。区切りの都合で指定のページに収まらないときは、収まるまで
    少しずつ縮める。"""
    dt = DOC_TYPES[settings.doc_type]
    page_w, page_h = page_size(settings.orientation)
    margins = tuple(v * MM for v in dt.margins)
    rows, cols = sheet.used_size()
    widths = [w * MM for w in sheet.col_widths[:cols]]
    heights = [h * MM for h in sheet.row_heights[:rows]]
    room_w = page_w - margins[2] - margins[3]
    room_h = page_h - margins[0] - margins[1]
    title_h = title_block(sheet)            # 表題の分は、上の段のページだけで使う
    across, down = max(1, sheet.pages_wide), max(1, sheet.pages_tall)
    scale = min(1.0, across * room_w / sum(widths), (down * room_h - title_h) / sum(heights), room_w / max(widths),
                room_h / max(heights))
    title_rows, title_cols = _used_span(sheet.title_rows, rows), _used_span(sheet.title_cols, cols)
    while True:
        limit_w, limit_h = room_w / scale, room_h / scale
        col_ranges = _split(widths, limit_w, title_cols)
        first_h = (room_h - title_h) / scale
        row_ranges = _split(heights, limit_h, title_rows, first_h)
        if (len(col_ranges) <= across and len(row_ranges) <= down and _fits(widths, col_ranges, title_cols, limit_w)
                and _fits(heights, row_ranges, title_rows, limit_h, first_h)):
            return page_w, page_h, margins, rows, cols, scale, col_ranges, row_ranges
        scale *= 0.995


def layout_sheet(sheet, real_texts, settings, fonts=None, pseudonym_spans=None, sheet_index=0):
    """シートを組み、ページ（PageLayout）の並びを返す。ページの順は、上から下へ、次に右の列へ（Excel の初めの設定と同じ）。
    real_texts は (行, 列)・"header"・"title"・"footer" → 実名の字（記号入り）。pseudonym_spans は、同じ鍵 → 仮名化した語の位置
    [(始め, 終わり)]（記号を除いた字の上。プレビューの地の色）。

    字は、ヘッダー、表題、セル（上の行から）、フッターの順に組む（PDF の字の並びも、この順）。ヘッダーは、上のページ番号
    （右上）の行の1行下、フッターは、下のページ番号（中下・右下）の行の1行上に置く（ページ番号を付けないときも、同じ位置。
    2026-11-28 班長指示）。ヘッダー・フッターは、どのページにも出す。表題は、最初のページだけに出す。"""
    composer = _Composer(sheet, settings, Measure(fonts or default_fonts()), pseudonym_spans or {}, sheet_index)
    composer.add_area("header", real_texts.get("header"), header_baseline)
    composer.add_title(real_texts.get("title"))
    for r, c in sorted(k for k in real_texts if isinstance(k, tuple)):
        if r < composer.rows and c < composer.cols:
            composer.add_cell(r, c, real_texts[(r, c)])
    composer.add_area("footer", real_texts.get("footer"), footer_baseline)
    return composer.pages


class _Composer:
    """1枚のシートのページを作り、字を置く（layout_sheet の本体）。

    列 j（横の何番目のページか）・段 i（縦の何番目か）のページは、pages[j * 段の数 + i]。各ページは、本体と、繰り返す見出し
    の部分（PageLayout.repeats）からなる。位置は「表の左上から（縮めた後のポイント）」で組んでから、ページの位置にずらす。"""

    def __init__(self, sheet, settings, measure, spans, sheet_index):
        self.sheet, self.measure, self.spans = sheet, measure, spans
        self.doc_type = DOC_TYPES[settings.doc_type]
        page_w, page_h, margins, self.rows, self.cols, scale, self.col_ranges, self.row_ranges = page_plan(sheet, settings)
        self.margins, self.scale = margins, scale
        self.size, self.padding = sheet.font_size * scale, CELL_PADDING * scale
        xs = list(accumulate(sheet.col_widths, initial=0.0))    # 列の左端・行の上端（mm。行の数だけ足し合わせ直さない）
        ys = list(accumulate(sheet.row_heights, initial=0.0))
        self.col_at = col_at = lambda c: xs[c] * MM * scale     # 表の左端から、列の左端まで（縮めた後のポイント）
        self.row_at = row_at = lambda r: ys[r] * MM * scale
        title_rows, title_cols = _used_span(sheet.title_rows, self.rows), _used_span(sheet.title_cols, self.cols)
        # 列・段ごとの、繰り返す見出しと、その幅（高さ）
        self.rep_cols = [repeated(title_cols, a) for a, _ in self.col_ranges]
        self.rep_rows = [repeated(title_rows, a) for a, _ in self.row_ranges]
        rep_w = [col_at(t[1]) - col_at(t[0]) if t else 0.0 for t in self.rep_cols]
        rep_h = [row_at(t[1]) - row_at(t[0]) if t else 0.0 for t in self.rep_rows]
        self.lefts = [col_at(a) - rep_w[j] for j, (a, _) in enumerate(self.col_ranges)]     # 本体の off_x
        self.tops = [row_at(a) - rep_h[i] for i, (a, _) in enumerate(self.row_ranges)]      # 本体の off_y
        self.pictures = {}
        self.starts = [col_at(a) for a, _ in self.col_ranges]
        # 表の上の端（段ごと）。表題のある上の段は、その分だけ下げる
        self.band_top = [margins[0] + (title_block(sheet) if i == 0 else 0.0) for i in range(len(self.row_ranges))]
        paged = len(self.col_ranges) * len(self.row_ranges) > 1
        self.pages = []
        for j, (c1, c2) in enumerate(self.col_ranges):
            for i, (r1, r2) in enumerate(self.row_ranges):
                # 本体と、繰り返す見出しの部分。横・縦それぞれ (行・列の範囲, off, ページの上の始まり, 長さ)
                across = [((c1, c2), self.lefts[j], margins[2] + rep_w[j], col_at(c2) - col_at(c1))]
                down = [((r1, r2), self.tops[i], self.band_top[i] + rep_h[i], row_at(r2) - row_at(r1))]
                if self.rep_cols[j]:
                    across.append((self.rep_cols[j], col_at(self.rep_cols[j][0]), margins[2], rep_w[j]))
                if self.rep_rows[i]:
                    down.append((self.rep_rows[i], row_at(self.rep_rows[i][0]), self.band_top[i], rep_h[i]))
                parts = []
                for rows_, off_y, top, height in down:
                    for cols_, off_x, left, width in across:
                        region = (left, top, left + width, top + height) if paged else None
                        parts.append(PageLayout(sheet, page_w, page_h, margins, scale, self.rows, self.cols, off_x=off_x, pictures=self.pictures,
                                                off_y=off_y, col_range=cols_, row_range=rows_, region=region,
                                                sheet_index=sheet_index, table_top=self.band_top[i]))
                parts[0].repeats = parts[1:]
                self.pages.append(parts[0])

    def page_at(self, j, i):
        return self.pages[j * len(self.row_ranges) + i]

    def add(self, page, key, glyphs, mark_key=None):
        """ページに字を足す。mark_key は、仮名化した語の位置を調べる鍵（繰り返した字は、元のセルの鍵）。"""
        marked = set()
        for a, b in self.spans.get(mark_key or key, ()):
            marked.update(range(a, b))
        for g in glyphs:
            g.pseudonym = g.index in marked
        page.cell_glyphs.setdefault(key, []).extend(glyphs)
        page.glyphs += glyphs

    def add_area(self, key, text, baseline):
        """ヘッダー・フッター（どのページにも出す）。"""
        if text:
            for page in self.pages:
                self.add(page, key, layout_text(marks.join_lead(marks.split_lead(text), valign=marks.MIDDLE),
                                                _area_box(page, baseline(page)), AREA_FONT_SIZE, 0, self.measure))

    def add_title(self, text):
        """表題（シートの最初のページだけに出す。2026-11-29 班長指示）。"""
        if text:
            self.add(self.pages[0], "title", _title_glyphs(text, self.pages[0], self.measure, self.doc_type))

    def add_cell(self, r, c, text):
        """セルの字を、その行のあるページ（と、見出しを繰り返すページ）に置く。"""
        key = (r, c)
        placed, clip = self._place_across(r, c, text)
        last = min(self.sheet.text_end(r, c, text)[0], self.rows - 1)
        parts = {}
        for j, again_col, g, dx in placed:
            # 図の範囲が2つ以上の行にまたがるときは、字のある行のページに置く
            row = max((k for k in range(r + 1, last + 1) if self.row_at(k) <= g.y - g.size / 3), default=r)
            for i, again_row, dy in self._bands(row):
                parts.setdefault((j, i, again_row or again_col), []).append(replace(g, x=g.x + dx, y=g.y + dy))
        for (j, i, again), part in sorted(parts.items()):
            target = self.page_at(j, i)
            name = (REPEAT_KEY,) + key if again else key
            self.add(target, name, part, key)
            if clip and not again:
                target.clips[name] = tuple(self.margins[2] + v - target.off_x for v in clip)

    def _bands(self, r):
        """r 行目を置く段の [(段, 見出しの行としての繰り返しか, 縦にずらす量)]。"""
        i0 = next(k for k, (a, b) in enumerate(self.row_ranges) if a <= r < b)
        return [(i0, False, self.band_top[i0] - self.tops[i0])] + [
            (i, True, self.band_top[i] - self.row_at(t[0])) for i, t in enumerate(self.rep_rows) if t and t[0] <= r < t[1]]

    def _place_across(self, r, c, text):
        """セルの字を、表の左上からの位置で組み、[(列, 見出しの列としての繰り返しか, 字, 横にずらす量)] と、字を出してよい
        横の範囲（折り返さないセルがはみ出すときだけ。なければ None）を返す。"""
        sheet, col_at, row_at, scale = self.sheet, self.col_at, self.row_at, self.scale
        width_of = lambda g: self.measure.width(g.ch, g.size, g.bold)
        wrap = (r, c) in sheet.wrap
        r2, c2 = sheet.text_end(r, c, text)
        x0, y0, x1, y1 = col_at(c), row_at(r), col_at(c2 + 1), row_at(r2 + 1)
        glyphs, picture = arrange(text, (x0, y0, x1, y1), self.size, self.padding, self.measure, wrap=wrap)
        if picture:
            self.pictures[(r, c)] = tuple(v / (MM * scale) for v in picture)
        clip = None
        if not wrap and glyphs:
            # はみ出す分は、字のない隣のセルへ出し、字のあるセルの手前で切る（Excel と同じ）
            left = min(g.x for g in glyphs)
            right = max(g.x + width_of(g) for g in glyphs)
            if left < x0 - 0.01 or right > x1 + 0.01:
                a, b = sheet.overflow_cols(r, c, left / (MM * scale), right / (MM * scale))
                clip = (col_at(a), col_at(max(b, c2) + 1))
        placed = []
        for g in glyphs:
            centre = g.x + width_of(g) / 2
            # 隣のページの列にはみ出した字は、そのページに置く（Excel と同じく、続きが次のページに出る）
            k = max(0, bisect_right(self.starts, centre) - 1)
            placed.append((k, False, g, self.margins[2] - self.lefts[k]))
            for j, t in enumerate(self.rep_cols):       # 見出しの列のセルは、ほかの列のページの左にも繰り返す
                if t and t[0] <= c < t[1] and col_at(t[0]) <= centre < col_at(t[1]) \
                        and (clip is None or clip[0] <= centre < clip[1]):
                    placed.append((j, True, g, self.margins[2] - col_at(t[0])))
        return placed, clip


# ページ番号・ヘッダー・フッターの位置（基準線。ページの上から。ポイント）
def top_number_baseline(lay):
    """上のページ番号（右上）の行：上の余白の中ほど。"""
    return lay.margins[0] / 2 + AREA_FONT_SIZE / 3


def bottom_number_baseline(lay):
    """下のページ番号（中下・右下）の行：下の余白の下から3分の1ほど。"""
    return lay.page_h - lay.margins[1] / 3 + AREA_FONT_SIZE / 3


def header_baseline(lay):
    """ヘッダー：上のページ番号の行の1行下。"""
    return top_number_baseline(lay) + AREA_FONT_SIZE * LINE_GAP


def footer_baseline(lay):
    """フッター：下のページ番号の行の1行上。"""
    return bottom_number_baseline(lay) - AREA_FONT_SIZE * LINE_GAP


def _area_box(lay, baseline):
    """ヘッダー・フッターを組む箱（左右は本文の幅。1行目の基準線が baseline に来る高さ。行を箱の上下の中央に
    置く〔marks.MIDDLE〕ので、1行の高さの箱にする）。"""
    size, step = AREA_FONT_SIZE, AREA_FONT_SIZE * LINE_GAP
    top = baseline - ((step - size) / 2 + size * ASCENT)
    return lay.margins[2], top, lay.page_w - lay.margins[3], top + step
