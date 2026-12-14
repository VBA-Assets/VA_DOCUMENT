"""セルの番地と範囲の計算（sheet.py から分けた。2026-12-13 のリファクタリング）。行・列の番号は 0 から数え、範囲は
(上の行, 左の列, 下の行, 右の列)（両端のセルを含む）とする。"""
import re

_ADDRESS_RE = re.compile(r"^([A-Z]{1,3})([1-9][0-9]{0,4})$")


def col_name(c):
    """列の番号（0 から）を名前にする（0 → A、25 → Z、26 → AA）。"""
    name = ""
    c += 1
    while c > 0:
        c, rest = divmod(c - 1, 26)
        name = chr(ord("A") + rest) + name
    return name


def col_index(name):
    """列の名前を番号（0 から）にする。"""
    n = 0
    for ch in name:
        n = n * 26 + ord(ch) - ord("A") + 1
    return n - 1


def address(r, c):
    """セルの番地（"B3"）。"""
    return f"{col_name(c)}{r + 1}"


def range_address(r1, c1, r2, c2):
    """セルの範囲の番地（1つのセルなら "B3"、そうでなければ "B3:C4"）。"""
    if (r1, c1) == (r2, c2):
        return address(r1, c1)
    return f"{address(r1, c1)}:{address(r2, c2)}"


def parse_range(text):
    """範囲の番地（"B3" か "B3:C4"）を (上の行, 左の列, 下の行, 右の列) にする。読めなければ None。"""
    parts = text.strip().split(":")
    if len(parts) > 2:
        return None
    ends = [parse_address(p) for p in parts]
    if None in ends:
        return None
    (r1, c1), (r2, c2) = ends[0], ends[-1]
    return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


def parse_address(text):
    """番地（"B3"。半角の大文字）を (行, 列) にする。読めなければ None。"""
    m = _ADDRESS_RE.match(text.strip())
    if not m:
        return None
    return int(m.group(2)) - 1, col_index(m.group(1))


def overlaps(a, b):
    """2つの範囲 (上, 左, 下, 右) が、1つでも同じセルを含むか。"""
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def contains(box, inner):
    """範囲 box (上, 左, 下, 右) が、範囲 inner の全体を含むか。"""
    return box[0] <= inner[0] and box[1] <= inner[1] and inner[2] <= box[2] and inner[3] <= box[3]


def shift_span(a, b, at, n):
    """行（列）の番号の範囲 a〜b を、at の前に n 行入れた（n が負なら at から -n 行消した）後の範囲にする。
    すべて消えたら None。"""
    if n >= 0:
        return a + (n if a >= at else 0), b + (n if b >= at else 0)
    gone = range(at, at - n)
    left = [x - (-n if x >= at - n else 0) for x in range(a, b + 1) if x not in gone]
    return (left[0], left[-1]) if left else None


def shift_box(box, at, n, rows):
    """範囲 (上, 左, 下, 右)（後ろに、斜線の向きや図の番号が付いていてもよい）を、行（rows が偽なら列）の挿入・削除に合わせる。
    範囲の中に入れた・消した行は、範囲を広げる・縮める。範囲の行がすべて消えたら None。"""
    r1, c1, r2, c2, *rest = box
    span = shift_span(r1, r2, at, n) if rows else shift_span(c1, c2, at, n)
    if span is None:
        return None
    return (span[0], c1, span[1], c2, *rest) if rows else (r1, span[0], r2, span[1], *rest)


def move_box(box, dr, dc):
    """範囲（後ろに、斜線の向きなどが付いていてもよい）を、下へ dr 行・右へ dc 列動かす。"""
    r1, c1, r2, c2, *rest = box
    return (r1 + dr, c1 + dc, r2 + dr, c2 + dc, *rest)
