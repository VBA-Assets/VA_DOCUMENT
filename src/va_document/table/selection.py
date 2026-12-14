"""表の選んだ範囲（Excel と同じ）。画面から独立させる。

・最後に選んだ範囲は、始めのセル anchor と、今のセル cursor で持つ。
・Ctrl＋クリックで足す前に選んでいた範囲は、areas に選んだ順で持つ。
・コネクタ（家系図の線）を選んでいるときは、connector がその番号（セルの範囲は足していない状態にする）。
・絞り込みで隠れた行は、選んだセル・行に数えない。
"""
from . import marks


def box(a, b):
    """2つのセルを対角にした範囲 (上の行, 左の列, 下の行, 右の列)。"""
    return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])


class Selection:
    def __init__(self):
        self.reset()

    def reset(self):
        """左上のセルだけを選んだ状態にする。"""
        self.set((0, 0))

    # ---------- 変える ----------

    def set(self, anchor, cursor=None):
        """anchor から cursor（省けば anchor）までの1つの範囲にする（足した範囲と、線の選択はやめる）。"""
        self.anchor = anchor
        self.cursor = anchor if cursor is None else cursor
        self.areas = []
        self.connector = None

    def move(self, cell, extend=False):
        """今のセルを cell にする。extend なら、今の範囲を cell まで広げる（足した範囲は残す）。"""
        self.cursor = cell
        if not extend:
            self.anchor = cell
            self.areas = []
        self.connector = None

    def add(self, anchor, cursor):
        """今の範囲を残したまま、離れた範囲を足す（足した範囲が、今の範囲になる）。"""
        if self.connector is None:
            self.areas.append((self.anchor, self.cursor))
        self.anchor, self.cursor, self.connector = anchor, cursor, None

    def single(self):
        """足した範囲と線の選択をやめ、今の範囲だけにする。"""
        self.areas, self.connector = [], None

    def select_connector(self, index):
        """index 番目の線を選ぶ（セルは、今のセルだけにする）。"""
        self.anchor, self.areas, self.connector = self.cursor, [], index

    # ---------- 調べる ----------

    def current(self):
        """今の範囲（最後に選んだ範囲。今のセルのある範囲）。"""
        return box(self.anchor, self.cursor)

    def ranges(self):
        """選んだ範囲のすべて（選んだ順。最後が今の範囲）。"""
        return [box(a, b) for a, b in self.areas] + [self.current()]

    def contains(self, r, c):
        return any(r1 <= r <= r2 and c1 <= c <= c2 for r1, c1, r2, c2 in self.ranges())

    def cells(self, sheet):
        """選んだセルのすべて（範囲が重なっていても、1つのセルは1回だけ）。"""
        cells = {}
        for r1, c1, r2, c2 in self.ranges():
            for r in sheet.shown_rows(r1, r2):
                for c in range(c1, c2 + 1):
                    cells[(r, c)] = None
        return list(cells)

    def filled_cells(self, sheet):
        """選んだセルのうち、字のあるもの（番地の順。図の記号だけのセルは除く）。字のあるセルの側から調べる（大きい範囲を選んでも重くならないように）。"""
        ranges = self.ranges()
        return [(r, c) for (r, c), text in sorted(sheet.cells.items()) if marks.plain(text).strip() and r not in sheet.hidden
                and any(r1 <= r <= r2 and c1 <= c <= c2 for r1, c1, r2, c2 in ranges)]

    def lines(self, axis, sheet):
        """選んでいる範囲の列（axis="col"）・行（"row"）の番号（小さい順）。"""
        ranges = self.ranges()
        if axis == "col":
            return sorted({c for _, c1, _, c2 in ranges for c in range(c1, c2 + 1)})
        return sorted({r for r1, _, r2, _ in ranges for r in range(r1, r2 + 1)} - sheet.hidden)

    def full_lines(self, axis, sheet):
        """列（行）の全体を選んだ範囲の、列（行）の番号。"""
        out = set()
        for r1, c1, r2, c2 in self.ranges():
            if axis == "col" and (r1, r2) == (0, sheet.rows - 1):
                out.update(range(c1, c2 + 1))
            elif axis == "row" and (c1, c2) == (0, sheet.cols - 1):
                out.update(range(r1, r2 + 1))
        return out

    def connector_ends(self):
        """コネクタの始点と終点の範囲 ((上, 左, 下, 右), (上, 左, 下, 右))。Ctrl で足した1つ目の範囲を始点、2つ目を終点に
        する（VAコネクトが Excel の選択の1つ目と2つ目の範囲を使うのと同じ）。範囲が1つなら None（VAコネクトと同じ）。"""
        ranges = self.ranges()
        if len(ranges) < 2:
            return None
        return ranges[0], ranges[1]
