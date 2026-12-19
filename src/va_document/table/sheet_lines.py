"""罫線・斜線・コネクタ（家系図の線）のデータと、その操作（sheet.py から分けた。2026-12-13 のリファクタリング）。

・SheetLines は、シート（sheet.Sheet）の、線の部分。線そのもの（hlines・vlines・diagonals・connectors）と、列の幅・行の高さは Sheet が持つ。
・線の持ち方は、sheet.py の初めの説明のとおり。画面と PDF での線の太さと形は lines.py。
"""
from dataclasses import dataclass, replace

from .cells import contains, move_box, overlaps, shift_box

# 線の種類（罫線とコネクタで共通。VAコネクトと同じ4種類）。太さなどは lines.LINE_STYLES
THIN, DOTTED, THICK, DOUBLE = "細線", "点線", "太線", "二重線"
LINE_KINDS = (THIN, DOTTED, THICK, DOUBLE)

# コネクタの向き（VAコネクトの［右へ］［下へ］）
RIGHT, DOWN = "右へ", "下へ"
DIRECTIONS = (RIGHT, DOWN)

# 罫線の引き方（set_borders の mode）
BORDER_ALL, BORDER_OUTSIDE, BORDER_TOP, BORDER_BOTTOM, BORDER_LEFT, BORDER_RIGHT, BORDER_NONE = (
    "格子", "外枠", "上罫線", "下罫線", "左罫線", "右罫線", "枠なし")
BORDER_MODES = (BORDER_ALL, BORDER_OUTSIDE, BORDER_TOP, BORDER_BOTTOM, BORDER_LEFT, BORDER_RIGHT, BORDER_NONE)
# 斜線の向き（Excel の斜線の罫線と同じ2つ。両方を引いた範囲は×に見える）
DIAG_DOWN, DIAG_UP = "右下がり", "右上がり"
DIAG_DIRS = (DIAG_DOWN, DIAG_UP)

# リボンの［罫線］のメニュー：Excel の［罫線］のメニューと同じ項目・並び・アクセスキー（2026-11-28 班長指示）。
# (項目の名前, アクセスキー, 引き方, 線の種類, アイコン)。None は区切りの線。罫線の線の種類は項目で決まり、コネクタの
# ［線の種類］とは別にする。最後の斜線の2つは、Excel のメニューにはない このツールだけの項目で、引き方は斜線の向きの組
# （2026-12-05 班長指示。はじめは×だけを「コネクタ」の組のボタンにしたが、セルの罫線から選べるようにし、斜線も足した。
# ×は、2つの斜線を引けば足りるので、項目にしない（同日 班長指示「右上がりと右下がりのコマンドがあれば、「✕」は不要」）。
# アクセスキーは Excel のメニューで使っていない D・U）
BORDER_COMMANDS = (
    ("下罫線", "O", BORDER_BOTTOM, THIN, "border_bottom"),
    ("上罫線", "P", BORDER_TOP, THIN, "border_top"),
    ("左罫線", "L", BORDER_LEFT, THIN, "border_left"),
    ("右罫線", "R", BORDER_RIGHT, THIN, "border_right"),
    None,
    ("枠なし", "N", BORDER_NONE, None, "border_none"),
    ("格子", "A", BORDER_ALL, THIN, "border_all"),
    ("外枠", "S", BORDER_OUTSIDE, THIN, "border_outside"),
    ("太い外枠", "T", BORDER_OUTSIDE, THICK, "border_thick_outside"),
    None,
    ("下二重罫線", "B", BORDER_BOTTOM, DOUBLE, "border_bottom_double"),
    ("下太罫線", "H", BORDER_BOTTOM, THICK, "border_bottom_thick"),
    None,
    ("右下がり斜線", "D", (DIAG_DOWN,), THIN, "diag_down"),
    ("右上がり斜線", "U", (DIAG_UP,), THIN, "diag_up"),
)
BORDER_COMMAND = {c[0]: c for c in BORDER_COMMANDS if c}


@dataclass
class Connector:
    """コネクタ（家系図の線）。始点の範囲から終点の範囲へ引く（VAコネクトと同じ。VAコネクトは Excel で選んだ範囲の
    1つ目を始点、2つ目を終点とし、範囲の全体の位置と大きさで線を置く）。

    ・始点の範囲は (r1, c1)〜(r1b, c1b)、終点の範囲は (r2, c2)〜(r2b, c2b)（左上と右下のセル。1つのセルなら同じ）。
    ・direction が「右へ」なら、終点の範囲の左端（高さの中央）につなぐ。「下へ」なら、上端（幅の中央）につなぐ。
    ・from_center が偽なら始点の範囲の外周（右へは右端、下へは下端）から、真なら範囲の中央から引く。どちらも、
      右へは範囲の高さの中央、下へは幅の中央の位置になる。
    ・始点と終点の線の高さ（下へは横の位置）が同じなら直線、そうでなければカギ線（途中で直角に曲がる線）にする。
    ・corner_before_end が真なら、カギ線の角を終点の手前のセル（右へは終点の範囲の左上のセルの1つ左の列の左端、
      下へは1つ上の行の上端）に合わせる。偽なら、始点と終点の真ん中で曲げる。
    ・cross が真なら、線の中央（線の長さの半分の所）に小さな×を付ける（家系図で、離婚した夫婦の線の印。2026-12-05 班長指示）。
    """
    r1: int
    c1: int
    r2: int
    c2: int
    direction: str = RIGHT
    from_center: bool = False
    corner_before_end: bool = True
    kind: str = THIN
    r1b: int = None
    c1b: int = None
    r2b: int = None
    c2b: int = None
    cross: bool = False

    def __post_init__(self):
        self.r1b = self.r1 if self.r1b is None else self.r1b
        self.c1b = self.c1 if self.c1b is None else self.c1b
        self.r2b = self.r2 if self.r2b is None else self.r2b
        self.c2b = self.c2 if self.c2b is None else self.c2b

    @classmethod
    def between(cls, start, end, *args, **options):
        """始点の範囲 start・終点の範囲 end (上の行, 左の列, 下の行, 右の列) から作る（後ろは direction から）。"""
        k = cls(*start[:2], *end[:2], *args, **options)
        k.start, k.end = start, end
        return k

    @property
    def start(self):
        """始点の範囲 (上の行, 左の列, 下の行, 右の列)。"""
        return self.r1, self.c1, self.r1b, self.c1b

    @start.setter
    def start(self, box):
        self.r1, self.c1, self.r1b, self.c1b = box

    @property
    def end(self):
        """終点の範囲 (上の行, 左の列, 下の行, 右の列)。"""
        return self.r2, self.c2, self.r2b, self.c2b

    @end.setter
    def end(self, box):
        self.r2, self.c2, self.r2b, self.c2b = box

    def shift(self, at, n, rows):
        """行（rows が偽なら列）の挿入・削除に合わせる（cells.shift_box）。始点か終点の範囲がすべて消えたら False を返す。"""
        start, end = shift_box(self.start, at, n, rows), shift_box(self.end, at, n, rows)
        if start is None or end is None:
            return False
        self.start, self.end = start, end
        return True


def check_connector(direction, start, end):
    """コネクタを引けるかを確かめ、引けなければ理由の文を返す（引けるなら None）。start・end は始点・終点の範囲
    (上の行, 左の列, 下の行, 右の列)。VAコネクトと同じく、「右へ」は終点が始点より右に、「下へ」は終点が始点より下に
    あるときに使う（範囲が重なっていては、引けない）。"""
    if start == end:
        return "始点と終点に、別のセルを選んでください。"
    if direction == RIGHT and end[1] <= start[3]:
        return "「右へ」は、終点のセルが始点のセルより右にあるときに使います。"
    if direction == DOWN and end[0] <= start[2]:
        return "「下へ」は、終点のセルが始点のセルより下にあるときに使います。"
    return None


CROSS_MARK_MM = 2.8              # コネクタの中央の×の幅と高さ（離婚した夫婦の線の印。2026-12-05）


def path_middle(points):
    """折れ線の、長さの半分の所の点。"""
    lengths = [((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 for (x1, y1), (x2, y2) in zip(points, points[1:])]
    rest = sum(lengths) / 2
    for ((x1, y1), (x2, y2)), n in zip(zip(points, points[1:]), lengths):
        if rest <= n and n > 0:
            f = rest / n
            return x1 + (x2 - x1) * f, y1 + (y2 - y1) * f
        rest -= n
    return points[-1]


@dataclass
class CopiedLines:
    """コピーした範囲の罫線・斜線・コネクタ（SheetLines.copy_lines）。行・列の番号は、範囲の左上のセルから数える。"""
    hlines: dict
    vlines: dict
    diagonals: list
    connectors: list

    def __bool__(self):
        return bool(self.hlines or self.vlines or self.diagonals or self.connectors)


class SheetLines:

    # ---------- 罫線 ----------

    def set_borders(self, r1, c1, r2, c2, mode, kind=THIN):
        """範囲（両端を含む）に罫線を引く・消す。mode は BORDER_MODES のいずれか。［枠なし］は、範囲にかかる斜線も消す
        （Excel の［枠なし］も斜線を消す。2026-12-05 にこの PC の Excel で確かめた）。"""
        r1, r2 = sorted((r1, r2))
        c1, c2 = sorted((c1, c2))

        def edges(first, last, begin, end):
            """引く・消す辺の、行（列）の番号。格子と［枠なし］は、範囲の中の辺もすべて。"""
            if mode in (BORDER_ALL, BORDER_NONE):
                return range(first, last + 2)
            return [first] * (mode in (BORDER_OUTSIDE, begin)) + [last + 1] * (mode in (BORDER_OUTSIDE, end))
        across = [(r, c) for r in edges(r1, r2, BORDER_TOP, BORDER_BOTTOM) for c in range(c1, c2 + 1)]
        down = [(r, c) for c in edges(c1, c2, BORDER_LEFT, BORDER_RIGHT) for r in range(r1, r2 + 1)]
        for borders, keys in ((self.hlines, across), (self.vlines, down)):
            for key in keys:
                if mode == BORDER_NONE:
                    borders.pop(key, None)
                else:
                    borders[key] = kind
        if mode == BORDER_NONE:
            self.diagonals = [d for d in self.diagonals if not overlaps(d, (r1, c1, r2, c2))]

    def _owns(self, rows, line, at, side):
        """罫線の1つの辺が、その片側の箱（表の升目も）の辺か。rows が真なら line 行目の上の辺の at 列目の分、偽なら line 列目の左の辺の
        at 行目の分。side は、-1 なら上（左）側、0 なら下（右）側。罫線は隣り合うセルで共有していて、どちらのセルのものかは持って
        いないので、線をたどって、両方の端に、その側へ直角に出る線があるかで見分ける。"""
        along, across = (self.hlines, self.vlines) if rows else (self.vlines, self.hlines)
        has_side = lambda p: ((line + side, p) if rows else (p, line + side)) in across
        has_line = lambda p: ((line, p) if rows else (p, line)) in along
        a = at
        while not has_side(a):
            a -= 1
            if not has_line(a):
                return False
        b = at + 1
        while not has_side(b):
            if not has_line(b):
                return False
            b += 1
        return True

    def _take_borders(self, box):
        """範囲 box の罫線を外し、外した（範囲と一緒に動かす）罫線を返す（_borders_of と同じ形）。"""
        taken, gone = self._borders_of(box)
        for lines, key in gone:             # 見分けが済んでから外す
            del lines[key]
        return taken

    def _borders_of(self, box):
        """範囲 box と一緒に動かす・写す罫線 ({(行, 列): 種類}, {(行, 列): 種類}) と、範囲を動かすときに外す罫線 [(hlines か
        vlines, (行, 列))]。端の辺は、外側の箱の辺でもあれば外さず（隣の箱が欠けないように）、外側の箱だけの辺なら動かさない・
        写さない。"""
        r1, c1, r2, c2 = box
        taken, gone = ({}, {}), []
        for rows, lines, first, last, at in ((True, self.hlines, r1, r2 + 1, range(c1, c2 + 1)),
                                             (False, self.vlines, c1, c2 + 1, range(r1, r2 + 1))):
            for line in range(first, last + 1):
                for p in at:
                    key = (line, p) if rows else (p, line)
                    if key not in lines:
                        continue
                    outside = line in (first, last) and self._owns(rows, line, p, -1 if line == first else 0)
                    if not outside or self._owns(rows, line, p, 0 if line == first else -1):
                        taken[0 if rows else 1][key] = lines[key]
                    if not outside:
                        gone.append((lines, key))
        return taken, gone

    def copy_lines(self, box, rows):
        """範囲 box の罫線・斜線・コネクタの写し（CopiedLines）。rows は、範囲の中の写す行（フィルタで隠れた行を除いたもの）。端の辺は、
        切り取りと同じ見分け方で、外側の箱だけの辺なら写さない。斜線は範囲の全体、コネクタは始点・終点の両方の範囲の全体が box に
        あるものだけを写す（Excel と同じ。2026-12-19 班長指示「コネクタや罫線もコピー＆ペースト」）。"""
        (across, down), _ = self._borders_of(box)
        at, left = {r: i for i, r in enumerate(rows)}, box[1]
        hlines = {}
        for i, r in enumerate(rows):        # 間の行が隠れているときは、上の行の下の辺より、下の行の上の辺を先にする
            for c in range(box[1], box[3] + 1):
                for key, new in (((r, c), (i, c - left)), ((r + 1, c), (i + 1, c - left))):
                    if key in across:
                        hlines[new] = across[key]

        def inside(b):
            """範囲 b を、写した後の番号にする。b の全体が box になければ（行がすべて隠れていても）None。"""
            kept = [at[r] for r in range(b[0], b[2] + 1) if r in at]
            return (kept[0], b[1] - left, kept[-1], b[3] - left, *b[4:]) if kept and contains(box, b) else None
        ends = [(k, inside(k.start), inside(k.end)) for k in self.connectors]
        return CopiedLines(hlines, {(at[r], c - left): kind for (r, c), kind in down.items() if r in at},
                           [d for d in map(inside, self.diagonals) if d],
                           [_with_ends(k, start, end) for k, start, end in ends if start and end])

    def paste_lines(self, copied, rows, c0, cols):
        """写した線 copied を、行 rows（上から順。フィルタで隠れた行があれば、とびとび）・c0 列目から cols 列の所に貼る。そこにあった
        罫線・斜線と入れ替える（切り取りの貼り付けと同じ）。コネクタは足すだけで、同じ所を結ぶ線があれば入れ替える。表に入らない
        分は貼らない。"""
        last = c0 + cols - 1
        for r1, r2 in _runs(rows):
            box = r1, c0, r2, last
            self._take_borders(box)
            self.diagonals = [d for d in self.diagonals if not contains(box, d)]
        for (i, c), kind in copied.hlines.items():
            for r in ([rows[i]] if i < len(rows) else []) + ([rows[i - 1] + 1] if 0 < i <= len(rows) else []):
                if c < cols:
                    self.hlines[(r, c0 + c)] = kind
        for (i, c), kind in copied.vlines.items():
            if i < len(rows) and c <= cols:
                self.vlines[(rows[i], c0 + c)] = kind

        def placed(b):
            return (rows[b[0]], c0 + b[1], rows[b[2]], c0 + b[3], *b[4:]) if b[2] < len(rows) and b[3] < cols else None
        self.diagonals += [d for d in map(placed, copied.diagonals) if d]
        for k in copied.connectors:
            start, end = placed(k.start), placed(k.end)
            if start and end:
                self.connectors = [x for x in self.connectors if (x.start, x.end) != (start, end)]
                self.connectors.append(_with_ends(k, start, end))

    def _move_lines(self, box, to, dr, dc):
        """範囲 box の罫線・斜線・コネクタを、シート to の、下へ dr 行・右へ dc 列の所へ移す（move_range から呼ぶ。移し方と戻り値は
        そこの説明のとおり）。"""
        new = move_box(box, dr, dc)
        diagonals = [move_box(d, dr, dc) for d in self.diagonals if contains(box, d)]
        self.diagonals = [d for d in self.diagonals if not contains(box, d)]
        borders = self._take_borders(box)
        to._take_borders(new)
        to.diagonals = [d for d in to.diagonals if not contains(new, d)] + diagonals
        for lines, moved in zip((to.hlines, to.vlines), borders):
            lines.update({(r + dr, c + dc): kind for (r, c), kind in moved.items()})
        lost = turned = 0
        keep = []
        for k in self.connectors:
            ends = contains(box, k.start), contains(box, k.end)
            if not any(ends):
                keep.append(k)
                continue
            if to is not self and not all(ends):
                lost += 1
                continue
            fitted = check_connector(k.direction, k.start, k.end) is None
            if ends[0]:
                k.start = move_box(k.start, dr, dc)
            if ends[1]:
                k.end = move_box(k.end, dr, dc)
            turned += fitted and check_connector(k.direction, k.start, k.end) is not None
            (keep if to is self else to.connectors).append(k)
        self.connectors = keep
        return lost, turned

    # ---------- コネクタ ----------

    def connector_path(self, k):
        """コネクタの折れ線の点 [(x, y)]（mm。シートの左上から）。VAコネクトの AddConector と同じ位置にする
        （始点・終点の範囲の全体の位置と大きさで決める。VAコネクトの rngBegin・rngEnd の Left・Top・Width・Height）。"""
        begin, end, sizes, before = self.range_box(*k.start), self.range_box(*k.end), self.col_widths, k.c2 - 1
        if k.direction == DOWN:         # 「下へ」は、縦と横を入れ替えて「右へ」と同じに求め、終わりに戻す
            begin, end, sizes, before = _turned(begin), _turned(end), self.row_heights, k.r2 - 1
        x1, y1, x2, y2 = begin
        x = (x1 + x2) / 2 if k.from_center else x2
        y = (y1 + y2) / 2
        end_x, end_y = end[0], (end[1] + end[3]) / 2
        if abs(y - end_y) < 1e-9:
            points = [(x, y), (end_x, end_y)]
        else:
            length = end_x - x
            corner = x + length / 2
            if k.corner_before_end and before >= 0 and length != 0 and length > sizes[before]:
                corner = end_x - sizes[before]
            points = [(x, y), (corner, y), (corner, end_y), (end_x, end_y)]
        return [(b, a) for a, b in points] if k.direction == DOWN else points

    def connector_cross(self, k):
        """コネクタの中央の×の2本の線 [[(x, y), (x, y)], [(x, y), (x, y)]]（mm）。中央は、線の長さの半分の所（曲がる線でも、
        線をたどった半分の所）。×の大きさは、線の太さや種類によらず同じ（CROSS_MARK_MM）。"""
        x, y = path_middle(self.connector_path(k))
        a = CROSS_MARK_MM / 2
        return [[(x - a, y - a), (x + a, y + a)], [(x - a, y + a), (x + a, y - a)]]

    # ---------- 斜線と×（家系図で亡くなった人の箱。2026-12-05 班長指示） ----------

    def diagonal_path(self, d):
        """斜線 (上, 左, 下, 右, 向き) の線の両端 [(x, y), (x, y)]（mm。シートの左上から）。範囲の全体の、右下がりは左上から
        右下、右上がりは左下から右上。"""
        x1, y1, x2, y2 = self.range_box(*d[:4])
        return [(x1, y1), (x2, y2)] if d[4] == DIAG_DOWN else [(x1, y2), (x2, y1)]

    def toggle_diagonals(self, boxes, ways, remove=None):
        """範囲ごとに、ways の向きの斜線を引く（ways が両方の向きなら×）。選んだ範囲のどれにも、ways のどの向きにも、かかる
        斜線がすでにあれば、引かずに、かかる ways の向きの斜線を消す（同じ項目で消せるように。箱の中の1つのセルを選んでも
        消える）。そうでなければ、かかる ways の向きの斜線を消してから引く（右下がりだけの箱に×を選べば、×にする）。
        remove があれば、切り替えず、真なら消すだけ、偽なら引くだけにする（F4 で繰り返すとき）。引いたら True、消したら False を
        返す。"""
        boxes = list(dict.fromkeys(tuple(b) for b in boxes))
        hit = lambda d: d[4] in ways and any(overlaps(d, b) for b in boxes)
        if remove is None:
            remove = all(any(d[4] == w and overlaps(d, b) for d in self.diagonals) for b in boxes for w in ways)
        self.diagonals = [d for d in self.diagonals if not hit(d)]
        if remove:
            return False
        self.diagonals += [b + (w,) for b in boxes for w in ways]
        return True


def _with_ends(k, start, end):
    """コネクタ k と同じ種類・引き方で、始点・終点の範囲が start・end のもの。"""
    new = replace(k)
    new.start, new.end = start, end
    return new


def _runs(rows):
    """小さい順の行の番号を、続いている所ごとの (始め, 終わり) にする。"""
    runs = []
    for r in rows:
        if runs and runs[-1][1] == r - 1:
            runs[-1][1] = r
        else:
            runs.append([r, r])
    return runs


def _turned(box):
    """(左, 上, 右, 下) の縦と横を入れ替える。"""
    x1, y1, x2, y2 = box
    return y1, x1, y2, x2
