"""Excel のファイル（.xlsx・.xlsm）を読み、テーブルのシートにする（［開く］。2026-11-29 班長指示。家系図の線〔図形〕は取り込まない）。

取り込むもの：セルの字（値を表示形式どおりの字にする。excelformat.py）、列の幅・行の高さ、罫線（斜線も）、中央・右の配置、インデント、
太字、文字列の折り返し、字の大きさ（シートで1つ。いちばん多い大きさ）、ヘッダー・フッター、用紙の向き、シート。

方針（VA Document の Word の取り込みと同じ考え方）：
・見えないもの（非表示の行・列・シート）、注記（コメント）、図形・画像・グラフは取り込まず、数を知らせる。
・Excel と違う見え方になるもの（結合したセル、取り消し線、白い字、作れない表示形式など）は、知らせる。
・ファイルの名前・場所・シートの名前は、表に入れない（構文ファイルに書き、AI に渡るため）。シートは「シート1」…に付け直し、
  元の名前は知らせの中にだけ出す。
・マクロは動かさない（openpyxl は字と書式を読むだけ）。開いたファイルは書き換えない。

openpyxl（MIT License）の内部（ws._cells・cell._style.numFmtId・wb._fonts）を使う：書式のあるセルだけを読むためと、日本語版の
Excel の番号だけの日付の形式を見分けるため。openpyxl の版を上げたら、test_excel で確かめること。
"""
import datetime
import io
import math
import re
import warnings
import zipfile
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
from openpyxl.utils import column_index_from_string

from . import marks
from .sheet import (DEFAULT_COLS, DEFAULT_ROWS, MAX_COLS, MAX_FONT_SIZE, MAX_ROWS, MAX_SIZE_MM, MIN_FONT_SIZE,
                   MIN_SIZE_MM, Sheet)
from .cells import address
from .sheet_lines import DIAG_DOWN, DIAG_UP, DOTTED, DOUBLE, THICK, THIN
from .excelformat import JA_FORMATS, display
from .tablefile import TableFileError

BORDER_KINDS = {"thin": THIN, "hair": DOTTED, "dotted": DOTTED, "dashed": DOTTED, "dashDot": DOTTED,
                "dashDotDot": DOTTED, "slantDashDot": DOTTED, "medium": THICK, "mediumDashed": THICK,
                "mediumDashDot": THICK, "mediumDashDotDot": THICK, "thick": THICK, "double": DOUBLE}
_RANK = {DOTTED: 1, THIN: 2, THICK: 3, DOUBLE: 4}       # 隣のセルと同じ辺に違う線があるときは、大きい方
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f]")
# ヘッダー・フッターの書式の記号（書体・大きさ・色・太字など）
_HF_STYLE = re.compile(r'&"[^"]*"|&K[0-9A-Fa-f]{6}|&K\d\d[+-]\d{3}|&\d+|&[BIUSEXYOHG]')
_HF_PAGE = re.compile(r"&[PNDT]|&\[(?:Page|Pages|Date|Time)\]")         # ページ番号・日付・時刻
_HF_NAME = re.compile(r"&[FAZ]|&\[(?:File|Tab|Path)\]")                 # ファイルの名前・シートの名前・場所


@dataclass
class Report:
    """取り込まなかったもの・Excel と違う見え方になるものの数。"""
    counts: Counter = field(default_factory=Counter)
    formats: list = field(default_factory=list)     # 表示形式を作れなかったセル（「シート1 B3」）

    def lines(self):
        n = self.counts
        out = []
        if n["connector"]:
            out.append(f"図形の線 {n['connector']} 本は取り込んでいません。要る線は、［コネクタ］で引き直してください。")
        shapes = [f"{label} {n[key]} 個" for key, label in (("shape", "図形"), ("picture", "画像"), ("chart", "グラフ"))
                  if n[key]]
        if shapes:
            more = "（テキストボックスなどの中の字も、取り込んでいません）" if n["shape"] else ""
            out.append("・".join(shapes) + f"は取り込んでいません{more}。")
        hidden = []
        if n["hidden_cell"]:
            hidden.append(f"非表示の行・列にある字 {n['hidden_cell']} セル")
        if n["hidden_sheet"]:
            hidden.append(f"非表示のシート {n['hidden_sheet']} 枚")
        if hidden:
            out.append("、".join(hidden) + "は取り込んでいません。")
        if n["comment"]:
            out.append(f"コメント（メモ）{n['comment']} 件は取り込んでいません。")
        if n["merged"]:
            out.append(f"結合したセル {n['merged']} か所は、結合を解いて、左上のセルに字を入れました（横に結合した中央・右の"
                       "字は、左に寄せました）。")
        if n["strike"]:
            out.append(f"取り消し線のある {n['strike']} セルは、取り消し線なしで入れました。消したはずの字が出ないか、"
                       "確かめてください。")
        if n["white"]:
            out.append(f"白い字の {n['white']} セルは、黒い字で出ます。見えないはずの字が出ないか、確かめてください。")
        if n["uncached"]:
            out.append(f"計算の結果がファイルにない数式の {n['uncached']} セルは、数式の字のまま入れました。")
        if self.formats:
            more = f" ほか {len(self.formats) - 8} セル" if len(self.formats) > 8 else ""
            out.append(f"Excel と同じ形にできなかった表示形式の {len(self.formats)} セルは、標準の形で入れました："
                       + "、".join(self.formats[:8]) + more)
        if n["area"]:
            out.append("ヘッダー・フッターのページ番号・日付・ファイルの名前などは取り込んでいません（ページ番号は、"
                       "レイアウトの「ページ番号」で決めます）。")
        if n["fill"]:
            out.append("塗りつぶしと字の色は取り込んでいません。")
        return out


@dataclass
class Imported:
    sheets: list            # table.sheet.Sheet（取り込んだ順）
    landscape: bool
    report: Report
    names: list             # 元のシートの名前（取り込んだ順）


@dataclass
class _Metrics:
    """ブックの標準の書体から決まる、列の幅の単位など。"""
    digit_px: int           # 標準の書体の数字の幅（96 dpi の画素）
    font_size: float
    row_pt: float           # 行の高さの指定がないときの高さ（ポイント）


def _metrics(wb):
    font = wb._fonts[0] if wb._fonts else None
    name = (font.name or "") if font is not None else ""
    size = float(font.sz or 11) if font is not None else 11.0
    gothic_yu = "游" in name or name.startswith("Yu ")
    return _Metrics(max(1, round((8 if gothic_yu else 7) * size / 11)), size, 18.75 if gothic_yu else 13.5)


def _mm_from_px(px):
    return max(MIN_SIZE_MM, min(MAX_SIZE_MM, round(px * 25.4 / 96, 2)))


def _mm_from_pt(pt):
    return max(MIN_SIZE_MM, min(MAX_SIZE_MM, round(pt * 25.4 / 72, 2)))


def _width_px(width, m):
    """ファイルの列の幅（標準の書体の数字の幅を単位とする値）を画素にする（Excel と同じ計算）。"""
    return int((256 * width + int(128 / m.digit_px)) / 256 * m.digit_px)


def read_book(path):
    """Excel のファイルを読む。開けないとき・大きすぎるとき・字がないときは TableFileError。"""
    data = Path(path).read_bytes()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")             # 読み飛ばす部品の知らせ（取り込まないものは、下で数える）
            wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)       # 数式は、最後に計算した値
            formulas = openpyxl.load_workbook(io.BytesIO(data), data_only=False)
    except Exception as e:
        raise TableFileError("Excel のファイルとして読めません。パスワードで保護されたファイルは開けません。Excel で、"
                             "パスワードなしの .xlsx の形式に保存し直してください。") from e
    report = Report()
    m = _metrics(wb)
    sheets, names, landscape = [], [], False
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            report.counts["hidden_sheet"] += 1
            continue
        sheet = _read_sheet(ws, formulas[ws.title], wb.epoch, m, report, f"シート{len(sheets) + 1}")
        if sheet is None:
            continue
        if not sheets:
            landscape = ws.page_setup.orientation == "landscape"
        sheets.append(sheet)
        names.append(ws.title)
    if not sheets:
        raise TableFileError("このファイルには、取り込める字や罫線がありません。")
    _count_drawings(data, report)
    return Imported(sheets, landscape, report, names)


def _hidden(ws):
    rows = {r for r, d in ws.row_dimensions.items() if d.hidden}
    cols = set()
    for d in ws.column_dimensions.values():
        if d.hidden and d.min:
            cols.update(range(d.min, min(d.max or d.min, d.min + 20000) + 1))
    return rows, cols


def _sides(cell):
    """セルの罫線の (辺, 線の種類)。"""
    border = cell.border
    for side in ("top", "bottom", "left", "right"):
        line = getattr(border, side)
        kind = BORDER_KINDS.get(line.style) if line is not None else None
        if kind:
            yield side, kind


def _diagonal(cell):
    """セルの斜線の罫線の向き（DIAG_DOWN・DIAG_UP の組。両方なら×）。なければ空。線の種類は取り込まない（VA Table の斜線は
    細線だけ）。"""
    border = cell.border
    if border.diagonal is None or not BORDER_KINDS.get(border.diagonal.style):
        return ()
    return tuple(w for w, on in ((DIAG_DOWN, border.diagonalDown), (DIAG_UP, border.diagonalUp)) if on)


def _read_sheet(ws, formula_ws, epoch, m, report, name):
    """1枚のシートを読む。字も罫線もなければ None。"""
    hidden_rows, hidden_cols = _hidden(ws)
    cells, last_row, last_col = {}, 0, 0
    for (r, c), cell in ws._cells.items():
        has_value = cell.value not in (None, "")
        formula = formula_ws._cells.get((r, c))
        has_value = has_value or (formula is not None and formula.data_type == "f" and cell.data_type != "str")
        if cell.comment is not None:
            report.counts["comment"] += 1
        if r in hidden_rows or c in hidden_cols:
            if has_value:
                report.counts["hidden_cell"] += 1
            continue
        if has_value or next(_sides(cell), None) or _diagonal(cell):
            cells[(r, c)] = cell
            last_row, last_col = max(last_row, r), max(last_col, c)
    if not cells:
        return None
    hidden_r, hidden_c = sorted(hidden_rows), sorted(hidden_cols)
    new_row = lambda r: r - 1 - bisect_left(hidden_r, r)            # 非表示の行を除いた番号（0 から）
    new_col = lambda c: c - 1 - bisect_left(hidden_c, c)
    height, width = new_row(last_row) + 1, new_col(last_col) + 1
    if height > MAX_ROWS or width > MAX_COLS:
        raise TableFileError(f"表が大きすぎるため、開けません（{height} 行 × {width} 列）。"
                             f"テーブルは、{MAX_ROWS} 行・{MAX_COLS} 列までです。")
    sheet = Sheet()
    _read_sizes(ws, sheet, m, max(DEFAULT_ROWS, height), max(DEFAULT_COLS, width), hidden_rows, hidden_cols)

    # 結合したセル：字は左上のセルに入れ、内側の罫線は引かない
    merged = {}
    for area in ws.merged_cells.ranges:
        report.counts["merged"] += 1
        for r in range(area.min_row, min(area.max_row, last_row) + 1):
            for c in range(area.min_col, min(area.max_col, last_col) + 1):
                merged[(r, c)] = area

    sizes = Counter()
    for (r, c), cell in sorted(cells.items()):
        row, col = new_row(r), new_col(c)
        area = merged.get((r, c))
        _read_borders(sheet, cell, row, col, area, r, c)
        if area is not None and (r, c) != (area.min_row, area.min_col):
            continue
        # 斜線（両方なら×）：結合したセルなら、結合した範囲の全体に引く（範囲の端が非表示の行・列なら、その手前まで）
        ways = _diagonal(cell)
        if ways:
            box = (row, col, row, col)
            if area is not None:
                last_r, last_c = area.max_row, area.max_col
                box = (row, col, min(sheet.rows - 1, max(row, new_row(last_r) - (last_r in hidden_rows))),
                       min(sheet.cols - 1, max(col, new_col(last_c) - (last_c in hidden_cols))))
            sheet.diagonals += [box + (w,) for w in ways]
        text = _read_text(cell, formula_ws._cells.get((r, c)), epoch, report, f"{name} {address(row, col)}")
        if not text:
            continue
        sizes[float(cell.font.sz or m.font_size)] += 1
        _set_cell(sheet, row, col, cell, text, area is not None and area.max_col > area.min_col, report)
    font_size = sizes.most_common(1)[0][0] if sizes else m.font_size
    sheet.font_size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, font_size))
    sheet.header = _area_text(ws.oddHeader, report)
    # 印刷タイトル（各ページに繰り返す行・列）。非表示の行・列を詰めた後の番号にする
    sheet.title_rows = _title_span(ws.print_title_rows, new_row, int, sheet.rows)
    sheet.title_cols = _title_span(ws.print_title_cols, new_col, column_index_from_string, sheet.cols)
    sheet.footer = _area_text(ws.oddFooter, report)
    return sheet


def _title_span(text, visible, number, limit):
    """Excel の印刷タイトルの指定（"$1:$3"・"$A:$B"）を、(始め, 終わり) にする。なければ None。"""
    m = re.search(r"\$?([A-Z]+|\d+):\$?([A-Z]+|\d+)", str(text or ""))
    if not m:
        return None
    first, last = visible(number(m.group(1))), visible(number(m.group(2)))
    first, last = max(0, min(first, last)), min(limit - 1, max(first, last))
    return (first, last) if first <= last else None


def _read_sizes(ws, sheet, m, rows, cols, hidden_rows, hidden_cols):
    """列の幅と行の高さ（非表示の行・列は除いて詰める）。"""
    fmt = ws.sheet_format
    if fmt.defaultColWidth:
        default_col = _width_px(fmt.defaultColWidth, m)
    else:
        default_col = math.ceil(((fmt.baseColWidth or 8) * m.digit_px + 5) / 8) * 8
    widths = {}
    for d in ws.column_dimensions.values():
        if d.min and d.width:
            for c in range(d.min, min(d.max or d.min, MAX_COLS + len(hidden_cols)) + 1):
                widths[c] = _width_px(d.width, m)
    visible = (c for c in range(1, cols + len(hidden_cols) + 1) if c not in hidden_cols)
    sheet.col_widths = [_mm_from_px(widths.get(c, default_col)) for c, _ in zip(visible, range(cols))]
    default_row = fmt.defaultRowHeight if fmt.customHeight else m.row_pt
    visible = (r for r in range(1, rows + len(hidden_rows) + 1) if r not in hidden_rows)
    heights = []
    for r, _ in zip(visible, range(rows)):
        d = ws.row_dimensions.get(r)
        heights.append(_mm_from_pt(d.height if d is not None and d.height else default_row))
    sheet.row_heights = heights


def _read_borders(sheet, cell, row, col, area, r, c):
    for side, kind in _sides(cell):
        if area is not None:            # 結合した範囲の内側の線は引かない
            if (side == "top" and r > area.min_row) or (side == "bottom" and r < area.max_row) \
                    or (side == "left" and c > area.min_col) or (side == "right" and c < area.max_col):
                continue
        lines = sheet.hlines if side in ("top", "bottom") else sheet.vlines
        key = (row + (side == "bottom"), col + (side == "right"))
        if _RANK[kind] > _RANK.get(lines.get(key), 0):
            lines[key] = kind


def _read_text(cell, formula, epoch, report, where):
    """セルの値を、表示形式どおりの字にする。"""
    value = cell.value
    if value is None:
        if formula is None or formula.data_type != "f" or cell.data_type == "str":
            return ""                       # 空のセル・結果が空の字の数式
        report.counts["uncached"] += 1      # 計算の結果がファイルにない数式
        text = str(getattr(formula.value, "text", formula.value) or "")
    elif cell.data_type == "e":
        text = str(value)
    else:
        number_format = JA_FORMATS.get(cell._style.numFmtId, cell.number_format)
        text, ok = display(value, number_format, epoch)
        if not ok:
            report.formats.append(where)
    return _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))


def _set_cell(sheet, row, col, cell, text, merged_across, report):
    """字に、配置・インデント・太字の記号を付けてセルに入れ、折り返しを決める。"""
    font, alignment = cell.font, cell.alignment
    horizontal = alignment.horizontal
    value = cell.value
    align = ""
    if horizontal in (None, "general"):
        # Excel は、指定がなければ数と日付を右に、TRUE・FALSE とエラーを中央に寄せる
        if isinstance(value, bool) or cell.data_type == "e":
            align = marks.CENTER
        elif isinstance(value, (int, float, datetime.date, datetime.time, datetime.timedelta)):
            align = marks.RIGHT
    elif horizontal in ("center", "centerContinuous", "distributed"):
        align = marks.CENTER
    elif horizontal == "right":
        align = marks.RIGHT
    if merged_across:
        align = ""                          # 横に結合したセル：左上のセルの幅では、中央・右にすると位置がずれる
    # 上下の配置は、決めてあるときだけ取り込む（決めていないセルは、テーブルの既定にする。2026-12-13。既定は、2026-12-15 から中央）
    valign = {"top": marks.TOP, "center": marks.MIDDLE, "justify": marks.MIDDLE, "distributed": marks.MIDDLE,
              "bottom": marks.BOTTOM}.get(alignment.vertical, "")
    if font.b and "*" not in text:          # 太字の記号は1行の中で閉じる（marks.py）
        text = "\n".join(f"**{line}**" if line else line for line in text.split("\n"))
    if font.strike:
        report.counts["strike"] += 1
    color = font.color
    filled = cell.fill is not None and cell.fill.fill_type is not None
    if color is not None and color.type == "rgb" and str(color.rgb).upper().endswith("FFFFFF") and not filled:
        report.counts["white"] += 1
    if filled or (color is not None and color.type == "rgb" and not str(color.rgb).upper().endswith("000000")):
        report.counts["fill"] += 1
    sheet.set_text(row, col, marks.join_lead(marks.Lead(
        align=align, valign=valign, indent=min(int(alignment.indent or 0), 99), body=text)))
    # Excel は、数・日付を折り返さない（狭いと ### などにする）。折り返すと、桁の途中で行が分かれる
    if alignment.wrapText and not merged_across and not isinstance(
            value, (int, float, datetime.date, datetime.time, datetime.timedelta)):
        sheet.wrap.add((row, col))


def _area_text(part, report):
    """ヘッダー・フッターを、1行の字（配置の記号付き）にする。ページ番号・日付・ファイルやシートの名前の入った部分は除く。"""
    if part is None:
        return ""
    found = []
    for align, item in (("", part.left), (marks.CENTER, part.center), (marks.RIGHT, part.right)):
        raw = getattr(item, "text", None)
        if not raw:
            continue
        text = _HF_STYLE.sub("", raw.replace("&&", "\0"))
        if _HF_PAGE.search(text) or _HF_NAME.search(text):
            report.counts["area"] += 1
            continue
        text = _CONTROL.sub("", " ".join(text.split("\n"))).replace("\0", "&").strip()
        if text:
            found.append((align, text))
    if not found:
        return ""
    if len(found) == 1:
        return marks.join_lead(marks.Lead(align=found[0][0], body=found[0][1]))
    return "　".join(text for _, text in found)


def _count_drawings(data, report):
    """図形の線・図形・画像・グラフの数を、ファイルの中の図の部品から数える（openpyxl は図形を読まないため）。"""
    patterns = (("connector", rb"<(?:\w+:)?cxnSp[ >]"), ("shape", rb"<(?:\w+:)?sp[ >]"),
                ("picture", rb"<(?:\w+:)?pic[ >]"), ("chart", rb"<(?:\w+:)?graphicFrame[ >]"))
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for name in z.namelist():
                if name.startswith("xl/drawings/") and name.endswith(".xml"):
                    content = z.read(name)
                    for key, pattern in patterns:
                        report.counts[key] += len(re.findall(pattern, content))
    except (zipfile.BadZipFile, OSError, KeyError):
        pass
