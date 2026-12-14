"""PDF から表を作り直すとき（rebuild.py）の、列・行の境目を決める計算。位置はシートの左上からの mm。"""
import math
from collections import Counter

TOL = 0.15          # 同じ位置とみなす差（mm）
LEAST = 1.0         # 列・行の幅の、いちばん小さい値とみるもの（mm）


def solve_edges(points, spans, default):
    """境目の位置の集まり points を、列（行）の番号に割り当て、{番号: 位置} を返す。

    spans は {番号: (字の始まり, 字の終わり)}。番号 i の境目は、その番号の字の始まりより前、i + 1 の境目は後でなければならない
    （字の終わりは、下・右の空いたセルにはみ出していることがある）。字のない所は、幅が、ほかの列の幅か既定の幅にいちばん近くなる
    ように番号を選ぶ。"""
    pts = [0.0]
    for p in sorted(points):
        if p - pts[-1] > TOL:
            pts.append(p)
    order = sorted(spans.items())
    limits = []
    for p in pts:
        lo, hi = 0, 10 ** 6
        for i, (a, b) in order:
            if p <= a + TOL:
                hi = min(hi, i)
            else:
                lo = max(lo, i + 1)
        limits.append((lo, hi))
    keep = [k for k, (lo, hi) in enumerate(limits) if lo <= hi]
    pts, limits = [pts[k] for k in keep], [limits[k] for k in keep]
    if not pts or pts[0] != 0.0:
        pts, limits = [0.0] + pts, [(0, 0)] + limits
    limits[0] = (0, 0)
    even = _even_edges(pts, limits, spans, default)
    if even:
        return even
    gaps = Counter(round(b - a, 1) for a, b in zip(pts, pts[1:]))
    sizes = [default] + [g for g, _ in gaps.most_common(4) if g >= 4]

    def cost(g, k):
        return min(abs(math.log(g / k / d)) + (0.05 if n else 0) for n, d in enumerate(sizes)) + 2 * (k - 1)

    def misfit(i0, k, p0, p1):
        """境目 i0 と i0 + k の間の字の、置きにくさ。番号の順に並べて置けないもの（どの列・行も、幅が LEAST はあるとみる）を重く、
        終わりの境目をはみ出すものを軽くみる。始まりの境目の次から始まらないもの（箱の字は、箱の左上のセルにある）は、
        ほかで決まらないときだけ避ける。"""
        bad = 0
        for j in range(k):
            if i0 + j in spans:
                a, b = spans[i0 + j]
                bad += 10 * (a < p0 + j * LEAST - TOL or a > p1 - (k - 1 - j) * LEAST + TOL) + (b > p1 + TOL) + 0.02 * j
        return bad

    best = [{0: (0.0, None)}]
    for j in range(1, len(pts)):
        now, g = {}, pts[j] - pts[j - 1]
        lo, hi = limits[j]
        for i0, (c0, _) in best[-1].items():
            for k in range(1, min(40, max(2, int(g / 1.0) + 1))):
                i = i0 + k
                if not lo <= i <= hi:
                    continue
                c = c0 + cost(g, k) + misfit(i0, k, pts[j - 1], pts[j])
                if i not in now or c < now[i][0]:
                    now[i] = (c, i0)
        if not now:                     # 割り当てられない境目は、飛ばす
            now = {i: (c, i) for i, (c, _) in best[-1].items()}
            pts[j] = pts[j - 1]
        best.append(now)
    i = min(best[-1], key=lambda k: best[-1][k][0])
    out = {}
    for j in range(len(pts) - 1, -1, -1):
        out[i] = pts[j]
        i = best[j][i][1] if best[j][i][1] is not None else i
    return out


def _even_edges(pts, limits, spans, default):
    """すべての境目が、同じ幅のマス目（家系図を描くための細かい列・行など）に乗るときの {番号: 位置}。乗らなければ None。"""
    gaps = [b - a for a, b in zip(pts, pts[1:])]
    if not gaps:
        return None
    for d in [default] + [min(gaps) / n for n in (1, 2, 3, 4)]:
        if d < 2:
            continue
        at = [round(p / d) for p in pts]
        d = pts[-1] / at[-1] if at[-1] else d           # 丸めのずれをならす
        if len(set(at)) == len(at) and all(abs(i * d - p) <= TOL and lo <= i <= hi for i, p, (lo, hi) in zip(at, pts, limits)) \
                and all(i * d - TOL <= a < (i + 1) * d for i, (a, _) in spans.items()):
            return {i: i * d for i in range(max(at[-1], max(spans, default=0) + 1) + 1)}
    return None


def fill_edges(known, count, default):
    """分かった境目の間を等分し、その外は既定の幅として、境目 0〜count を返す。"""
    edges, keys = [0.0] * (count + 1), sorted(k for k in known if k <= count)
    for a, b in zip(keys, keys[1:]):
        for i in range(a, b + 1):
            edges[i] = known[a] + (known[b] - known[a]) * (i - a) / (b - a)
    for i in range(keys[-1] + 1, count + 1):
        edges[i] = edges[i - 1] + default
    return edges


def index_of(edges, v, tol=TOL):
    for i, e in enumerate(edges):
        if abs(e - v) <= tol:
            return i
    return None


def rising(known):
    """前の境目と近すぎる（1 mm に満たない）境目を除く。"""
    out, last = {}, -1.0
    for k in sorted(known):
        if known[k] > last + 0.9 or k == 0:
            out[k] = last = known[k]
    return out


def span_around(edges, centre):
    """中央が centre になる、いちばん小さい範囲 (始め, 終わり)。"""
    best = None
    for a in range(len(edges) - 1):
        for b in range(a, len(edges) - 1):
            if abs((edges[a] + edges[b + 1]) / 2 - centre) <= TOL / 2 and (best is None or b - a < best[1] - best[0]):
                best = a, b
    return best
