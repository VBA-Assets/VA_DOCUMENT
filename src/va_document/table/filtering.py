"""フィルタと並べ替え（VA Case・VA Filing のフィルタと同じ考え方に、並べ替えを足したもの。2026-11-29 班長指示「見出し行に
フィルターボタンを追加し」「（VA Filing と）揃える」）。画面から独立させる。

・見出しの行は、各ページに繰り返す行（sheet.Sheet.title_rows）のいちばん下の行とする。▼は、その行の字のある列（左から右まで）に付く。
・データは、見出しの行の下の行から、それらの列がすべて空の行の手前まで（Excel と同じ）。
・値は、画面の字（記号を除く。仮名化した語は記号のまま）。セルの中に何行かある値は、1行ずつを値とし、どれか1つが選んだ
  値なら出す（VA Filing と同じ）。空のセルの値は ""（画面では「（空白）」）。何列かに掛けたときは、すべてに当てはまる行だけを
  出す。
・フィルタ（Sheet.filters・hidden）は画面だけのもの（2026-11-29 班長指示「改める」）。PDF・印刷・構文ファイルには、すべての行が
  出て、フィルタは保存しない（はじめは PDF にも反映したが、開き直すと語が求まらない場合と、注意の画面が増えたため）。▼が
  なくなったら、フィルタを解除する（drop_unreachable）。
・並べ替えは表を書き換える（Ctrl+Z で戻せる）。データの行の、▼の付いた列の字・折り返しと、行の高さを入れ替える。罫線は
  動かさない。
・並べ替えの順は、実名に戻した字で決める（画面の記号の順では意味がないため）。昇順は、数・日付（和暦も）、字の順。降順は
  その逆。空のセルの行は、いつも下。漢字は読みの順ではない（ふりがなを持たないため）。値の一覧も、同じ順に並べる。
"""
import re
import unicodedata
from dataclasses import dataclass

from . import marks

_ERAS = {"明治": 1867, "大正": 1911, "昭和": 1925, "平成": 1988, "令和": 2018, "M": 1867, "T": 1911, "S": 1925,
         "H": 1988, "R": 2018}
_HALF = str.maketrans("０１２３４５６７８９，．－＋／ＭＴＳＨＲ　", "0123456789,.-+/MTSHR ")
_ERA_DATE = re.compile(r"(明治|大正|昭和|平成|令和|[MTSHR])\s*(元|\d{1,2})\s*[年./-]?"
                       r"(?:\s*(\d{1,2})\s*[月./-](?:\s*(\d{1,2})\s*日?)?)?\s*(?:生|没)?")
_DATE = re.compile(r"(\d{4})\s*[年./-](?:\s*(\d{1,2})\s*(?:[月./-](?:\s*(\d{1,2})\s*日?)?)?)?\s*(?:生|没)?")
_NUMBER = re.compile(r"([-+−△▲]?)\s*[¥￥]?\s*(\d[\d,]*(?:\.\d+)?)\s*(\D{0,4})")


@dataclass
class Area:
    """フィルタのできる範囲。"""
    head: int               # 見出しの行
    cols: range             # ▼の付く列
    rows: range             # データの行


def area(sheet):
    """シートのフィルタのできる範囲（Area）。見出しの行がないか、下にデータがなければ None。"""
    if sheet.title_rows is None or sheet.title_rows[1] >= sheet.rows:
        return None
    head = sheet.title_rows[1]
    used = [c for c in range(sheet.cols) if sheet.text(head, c)]
    if not used:
        return None
    cols = range(used[0], used[-1] + 1)
    end = head + 1
    while end < sheet.rows and any(sheet.text(end, c) for c in cols):
        end += 1
    return Area(head, cols, range(head + 1, end)) if end > head + 1 else None


def blocking_lines(sheet, a):
    """見出しの行より下にかかる線（コネクタ）・斜線・図があるか（行を隠したり入れ替えたりすると、線・斜線・図の位置がずれるので、
    フィルタ・並べ替えをしない。図は 2026-12-06 班長決定）。"""
    return (any(max(k.r1, k.r2, k.r1b, k.r2b) > a.head for k in sheet.connectors)
            or any(d[2] > a.head for d in sheet.diagonals + sheet.images))


def shown(text):
    """画面の字（記号を除いたもの。何行かあるものは、空白でつなぐ）。列の名前に使う。"""
    return marks.plain(text).replace("\n", " ").strip()


def cell_values(text):
    """セルの値の集合（記号を除いた字の1行ずつ。空なら "" ひとつ）。"""
    return {line.strip() for line in marks.plain(text).split("\n") if line.strip()} or {""}


def sort_key(text):
    """並べ替えの順を決める値。空なら None。数・日付は (0, 数)、ほかの字は (1, 字)。"""
    value = marks.plain(text).replace("\n", " ").strip()
    if not value:
        return None
    half = value.translate(_HALF)
    m = _ERA_DATE.fullmatch(half)
    if m:
        year = 1 if m.group(2) == "元" else int(m.group(2))
        return 0, (_ERAS[m.group(1)] + year) * 10000 + int(m.group(3) or 0) * 100 + int(m.group(4) or 0)
    m = _DATE.fullmatch(half)
    if m:
        return 0, int(m.group(1)) * 10000 + int(m.group(2) or 0) * 100 + int(m.group(3) or 0)
    m = _NUMBER.fullmatch(half)
    if m:
        number = float(m.group(2).replace(",", ""))
        return 0, -number if m.group(1) in ("-", "−", "△", "▲") else number
    # カタカナは、ひらがなと同じ順にする
    folded = unicodedata.normalize("NFKC", value).casefold()
    return 1, "".join(chr(ord(ch) - 0x60) if "ァ" <= ch <= "ヶ" else ch for ch in folded)


def _passes(sheet, r, filters):
    return all(cell_values(sheet.text(r, c)) & allowed for c, allowed in filters.items())


def values(sheet, a, col, real):
    """col 列のフィルタの一覧の値（同じ値は1つ。並べ替えの順で、空の "" は最後）。ほかの列のフィルタで隠れる行の値は除く
    （Excel と同じ）。real(字) は、記号を元の語に戻した字。"""
    others = {c: allowed for c, allowed in sheet.filters.items() if c != col}
    found = set()
    for r in a.rows:
        if _passes(sheet, r, others):
            found |= cell_values(sheet.text(r, col))
    keys = {v: sort_key(real(v)) for v in found}
    return sorted(found, key=lambda v: (v == "", keys[v] or (0, 0), v))


def apply(sheet):
    """sheet.filters（列 → 出す値の集合）から、隠す行（sheet.hidden）を決める。範囲がなくなっていれば、フィルタをやめる。"""
    a = area(sheet)
    if a is None or blocking_lines(sheet, a):
        sheet.filters, sheet.hidden = {}, set()
        return
    sheet.filters = {c: v for c, v in sheet.filters.items() if c in a.cols}
    sheet.hidden = {r for r in a.rows if not _passes(sheet, r, sheet.filters)}


def clear(sheet):
    sheet.filters, sheet.hidden = {}, set()


def drop_unreachable(sheet):
    """フィルタを掛けた列の▼がなくなったら（見出しの字を消した・線を引いたなど）、フィルタを解除して、すべての行を出す（解除は
    ▼からしかできないので、隠れたままにしない）。解除したら True。"""
    if not sheet.filters and not sheet.hidden:
        return False
    a = area(sheet)
    if a is not None and sheet.filters and set(sheet.filters) <= set(a.cols) and not blocking_lines(sheet, a):
        return False
    clear(sheet)
    return True


def sort(sheet, a, col, descending, real):
    """データの行を col 列の順に並べ替える（▼の付いた列の字・折り返しと、行の高さを入れ替える）。順が変わらなければ False。"""
    keys = {r: sort_key(real(sheet.text(r, col))) for r in a.rows}
    order = sorted((r for r in a.rows if keys[r] is not None), key=lambda r: keys[r], reverse=descending)
    order += [r for r in a.rows if keys[r] is None]
    if order == list(a.rows):
        return False
    cells = {(r, c): sheet.text(r, c) for r in a.rows for c in a.cols}
    wrap = {(r, c) for r, c in sheet.wrap if r in a.rows and c in a.cols}
    heights = {r: sheet.row_heights[r] for r in a.rows}
    sheet.wrap -= wrap
    for new, old in zip(a.rows, order):
        sheet.row_heights[new] = heights[old]
        for c in a.cols:
            sheet.set_text(new, c, cells[(old, c)])
            if (old, c) in wrap:
                sheet.wrap.add((new, c))
    return True
