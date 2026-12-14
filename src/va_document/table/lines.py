"""罫線とコネクタの線の形（PDF と画面で共通）。"""
from .sheet_lines import DOTTED, DOUBLE, THICK, THIN


# 線の種類 → (太さ, 点線の間隔〔なければ None〕, 二重線か)。罫線とコネクタで共通。細線・点線は VAコネクトと同じ 0.75pt
LINE_STYLES = {THIN: (0.75, None, False), DOTTED: (0.75, (1.5, 1.5), False), THICK: (2.0, None, False),
               DOUBLE: (0.6, None, True)}
DOUBLE_GAP = 1.6                # 二重線の2本の線の中心の間（ポイント）


def offset_path(points, d):
    """直角に折れる線を、左右に d だけずらした線（二重線の1本）。"""
    out = []
    n = len(points)
    for i, (x, y) in enumerate(points):
        nx = ny = 0.0
        for a, b in ((i - 1, i), (i, i + 1)):
            if 0 <= a and b < n:
                (ax, ay), (bx, by) = points[a], points[b]
                length = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 or 1.0
                px, py = -(by - ay) / length, (bx - ax) / length
                # 直角の角では、2つの辺の法線を足す（向きのそろう辺では、1つだけ使う）
                if abs(nx * px + ny * py) < 1e-9:
                    nx, ny = nx + px, ny + py
        out.append((x + nx * d, y + ny * d))
    return out


def segments(lines, horizontal, rows, cols):
    """罫線の辺を、同じ種類で続くものをつないだ (固定の番号, 始め, 終わり, 種類) にする。"""
    out = []
    by_line = {}
    for (r, cc), kind in lines.items():
        fixed, moving = (r, cc) if horizontal else (cc, r)
        if horizontal and (r > rows or cc >= cols) or not horizontal and (cc > cols or r >= rows):
            continue
        by_line.setdefault(fixed, []).append((moving, kind))
    for fixed, items in by_line.items():
        items.sort()
        start, prev, kind = None, None, None
        for moving, k in items + [(None, None)]:
            if start is not None and (moving != prev + 1 or k != kind):
                out.append((fixed, start, prev + 1, kind))
                start = None
            if moving is not None and start is None:
                start, kind = moving, k
            prev = moving
    return out
