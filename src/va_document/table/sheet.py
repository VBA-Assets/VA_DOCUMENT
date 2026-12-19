"""テーブルのシートの表（セル・罫線・コネクタ）のデータと、その操作。画面からは独立させる。

・1つのシートが1つの表で、PDF では指定のページ数（はじめは1ページ）になる。シートの名前・並びは、sheets.DocSheet が持つ。
・セルの字は、画面に出すときと同じく、仮名化した語を記号（〔人名Ａ〕など）に置き換えた形で持つ（VA Document の
  エディターと同じ。実名は、PDF に組むときに記号を元の語に戻して作る。session.py）。
・セルの字には、VA Document と同じ記号を書ける（行頭の :-: 中央・--: 右・:^: 上・:_: 下・->2 インデント、
  **太字**・*傍点*・==蛍光ペン==・[語]{5} 均等割付。marks.py）。
・罫線は、セルの辺ごとに持つ。横の罫線 hlines[(r, c)] は r 行目の上の辺（r が行の数なら、最後の行の下の辺）の c 列目の分、
  縦の罫線 vlines[(r, c)] は c 列目の左の辺（c が列の数なら、最後の列の右の辺）の r 行目の分。隣り合うセルで辺を
  共有するので、片方のセルの右と、隣のセルの左が食い違うことがない。
・コネクタ（家系図の線）は、始点と終点のセルの範囲で持つ（VAコネクトと同じ考え方。列の幅や行の高さを変えても、セルに付いて動く）。
・斜線（右下がり・右上がり。両方そろえば×。家系図で亡くなった人の箱に引く）は、範囲と向きで持ち、範囲の全体の対角に引く
  （Excel の斜線の罫線は1つのセルか結合したセルに引くが、テーブルにはセルの結合がなく、箱が2つ以上のセルにまたがることが
  あるため。2026-12-05 班長決定）。
・図（写真など）は、セルの字の中の記号 [IMAGE 1]（2つ以上のセルにまたがるときは [IMAGE 1]{3行2列}）で置く（VA Document と同じ
  考え方。2026-12-13 班長指示）。範囲の全体に、縦横の比を保って収まるいちばん大きい大きさで、セルの配置に合わせて置く（Excel 365 の
  ［セルに配置］と同じ考え。検討_図の挿入.md）。図のデータは、ここには持たない（session.Session.images。番号で結ぶ）。
・セルの番地と範囲の計算は cells.py、罫線・斜線・コネクタの操作は sheet_lines.py（Sheet の、線の部分）。
・長さは mm で持つ（利用者が変えたくなる初めの値は、下の定数の1か所に集める）。行・列の番号は 0 から数える。
"""
from dataclasses import dataclass, field

from . import marks
from .cells import contains, move_box, overlaps, shift_box, shift_span
from .sheet_lines import SheetLines

MM = 72 / 25.4                  # 1mm のポイント数

# 利用者が変えたくなる値（新しいシートの大きさ）
DEFAULT_COL_MM = 20.0           # 列の幅（mm）
DEFAULT_ROW_MM = 8.0            # 行の高さ（mm）
DEFAULT_ROWS = 60               # 行の数
DEFAULT_COLS = 26               # 列の数（A〜Z）
MAX_ROWS = 1000
MAX_COLS = 200
MIN_SIZE_MM = 1.0               # 列の幅・行の高さの最小（mm）
MAX_SIZE_MM = 300.0             # 列の幅・行の高さの最大（mm）
MAX_PAGES = 50                  # 1つのシートの、横・縦それぞれのページ数の上限
# セルの字の大きさ（ポイント。シートごと。表の全体を1ページに収めるため、字を小さくすることがある。2026-11-28 班長指示）
DEFAULT_FONT_SIZE = 10.5
MIN_FONT_SIZE, MAX_FONT_SIZE = 5.0, 24.0

IMAGE_PADDING_MM = 0.5          # 図と範囲の端の間（罫線に重ならないように）


def fit_picture(box, width, height, padding=IMAGE_PADDING_MM, slack=(0.5, 0.5)):
    """箱 (左, 上, 右, 下) の内側（端から padding を除く）に、幅 width・高さ height（画素などの比）の図を、縦横の比を保って
    収まるいちばん大きい大きさで置いたときの (左, 上, 右, 下)。slack は、空いた幅・高さのうち、図の左・上に取る割合
    （セルの配置。marks.slack）。"""
    x0, y0, x1, y1 = box
    pad_x, pad_y = min(padding, (x1 - x0) / 4), min(padding, (y1 - y0) / 4)
    room_w, room_h = x1 - x0 - 2 * pad_x, y1 - y0 - 2 * pad_y
    k = min(room_w / max(width, 1), room_h / max(height, 1))
    w, h = width * k, height * k
    left, top = x0 + pad_x + (room_w - w) * slack[0], y0 + pad_y + (room_h - h) * slack[1]
    return left, top, left + w, top + h


# シートごとの、表の外の字 (項目, 呼び名)。ページの上から下の順
AREAS = (("header", "ヘッダー"), ("title", "表題"), ("footer", "フッター"))


@dataclass
class Sheet(SheetLines):
    col_widths: list = field(default_factory=lambda: [DEFAULT_COL_MM] * DEFAULT_COLS)
    row_heights: list = field(default_factory=lambda: [DEFAULT_ROW_MM] * DEFAULT_ROWS)
    cells: dict = field(default_factory=dict)        # (行, 列) → 字（記号入り。空の字は持たない）
    hlines: dict = field(default_factory=dict)       # (行, 列) → 線の種類（その行の上の辺）
    vlines: dict = field(default_factory=dict)       # (行, 列) → 線の種類（その列の左の辺）
    connectors: list = field(default_factory=list)
    # 斜線 [(上の行, 左の列, 下の行, 右の列, 向き)]。範囲の全体の対角に引く。同じ範囲に両方の向きがあれば×（家系図で亡くなった
    # 人の箱。2026-12-05 班長指示）
    diagonals: list = field(default_factory=list)
    header: str = ""                                 # ヘッダー（上の余白に出す字。記号入り）
    # 表題：表の上に置く字（記号入り。1行。配置は文書の種類で決まる。表のセルではなく、ヘッダー・フッターと同じように
    # シートごとに決める。2026-11-29 班長指示）。title_rows（各ページに繰り返す行）とは別のもの
    title: str = ""
    footer: str = ""                                 # フッター（下の余白に出す字。記号入り）
    font_size: float = DEFAULT_FONT_SIZE             # セルの字の大きさ（ポイント。PDF に縮めて入れるときは、字も縮む）
    # 字を折り返すセル（Excel の「文字列を折り返す」。2026-11-28 班長指示）。ここにないセルの字は折り返さず、1行のまま、
    # 空いている隣のセルにはみ出す（字のあるセルの手前で切る。Excel と同じ）。セルの中の改行（Shift+Enter）は、どちらでも効く
    wrap: set = field(default_factory=set)
    # このシートを、横・縦それぞれ何ページまでに収めるか（Excel の「次のページ数に合わせて印刷」と同じ。2026-11-29 班長指示）。
    # 字の大きさは縮めることはあっても広げないので、表が小さければ、指定より少ないページになる
    pages_wide: int = 1
    pages_tall: int = 1
    # 各ページの上・左に繰り返す見出しの行・列 (始め, 終わり〔含む〕)。なければ None（Excel の「印刷タイトル」と同じ。
    # 右クリックのメニューで決める。2026-11-29 班長指示）
    title_rows: tuple = None
    title_cols: tuple = None
    # フィルタ（列 → 見せる字）と、隠している行。画面だけのもので、PDF・構文ファイルには関係せず、保存しない（filtering.py。
    # 2026-11-29 班長指示「改める」。はじめは PDF にも反映したが、注意の画面や場合分けが増えたため）
    filters: dict = field(default_factory=dict, compare=False)
    hidden: set = field(default_factory=set, compare=False)

    @property
    def rows(self):
        return len(self.row_heights)

    @property
    def cols(self):
        return len(self.col_widths)

    # ---------- 字 ----------

    def text(self, r, c):
        return self.cells.get((r, c), "")

    def set_text(self, r, c, text):
        if text:
            self.cells[(r, c)] = text
        else:
            self.cells.pop((r, c), None)

    def all_texts(self):
        """すべての字を、(場所, 字) で返す。場所は (行, 列) か AREAS の鍵。順は、ヘッダー、表題、セル、フッター。"""
        out = [("header", self.header), ("title", self.title), *sorted(self.cells.items()), ("footer", self.footer)]
        return [(key, text) for key, text in out if text]

    def map_texts(self, func):
        """すべての字を func(字) で置き換える（仮名化・解除で記号を入れ替えるとき）。"""
        self.header = func(self.header) if self.header else self.header
        self.title = func(self.title) if self.title else self.title
        # フィルタの字はセルの字の写しなので、同じように置き換える（仮名化した後も、同じ行を見せるように）
        self.filters = {c: {func(v) if v else v for v in allowed} for c, allowed in self.filters.items()}
        self.footer = func(self.footer) if self.footer else self.footer
        for key in list(self.cells):
            self.set_text(*key, func(self.cells[key]))

    def real_texts(self, dictionary):
        """実名の字（記号を元の語に戻したもの）。鍵は (行, 列)・"header"・"title"・"footer"。"""
        out = {key: dictionary.restore(t)[0] for key, t in self.cells.items()}
        for key, _ in AREAS:
            if getattr(self, key):
                out[key] = dictionary.restore(getattr(self, key))[0]
        return out

    @property
    def images(self):
        """図 [(上の行, 左の列, 下の行, 右の列, 番号)]。セルの字の図の記号（[IMAGE 1]{3行2列}。marks.py）から求める（図の位置は、
        記号だけで決まる。2026-12-13 班長指示）。範囲が表の外に出るときは、表の端までとする。番号は文書の中で振り、図の
        データ（session.Session.images）と結ぶ。データは構文ファイルに書かず、PDF の中にだけ持つ（図は仮名化できないため）。"""
        return [(r, c, min(r + h, self.rows) - 1, min(c + w, self.cols) - 1, n)
                for (r, c), text in sorted(self.cells.items()) for n, h, w in marks.find_images(text)]

    def has_content(self):
        """表に字（図の記号も）・罫線・コネクタ・斜線のどれかがあるか（ないときは、表とプレビューに現在行の地の色を付けない。字のない白紙で
        1行目だけが灰色に見えないように。VA Document の現在行の強調表示と同じ。2026-12-02）。"""
        return bool(self.cells or self.hlines or self.vlines or self.connectors or self.diagonals)

    # ---------- フィルタで隠れた行 ----------

    def shown_rows(self, first=0, last=None):
        """first から last（省けばいちばん下。含む）までの、隠れていない行。"""
        last = self.rows - 1 if last is None else last
        return [r for r in range(first, last + 1) if r not in self.hidden]

    def step_row(self, r, step):
        """r 行目から step（+1 下・-1 上）の向きの、次の隠れていない行。なければ r。"""
        k = r + step
        while 0 <= k < self.rows:
            if k not in self.hidden:
                return k
            k += step
        return r

    # ---------- 位置（mm。シートの左上から） ----------

    def col_x(self, c):
        """c 列目の左端の位置（mm）。c が列の数なら右端。"""
        return sum(self.col_widths[:c])

    def row_y(self, r):
        return sum(self.row_heights[:r])

    def cell_box(self, r, c):
        """セルの (左, 上, 右, 下)（mm）。"""
        x, y = self.col_x(c), self.row_y(r)
        return x, y, x + self.col_widths[c], y + self.row_heights[r]

    def used_size(self):
        """使っている範囲の (行の数, 列の数)。字・罫線・コネクタ・斜線・図のあるいちばん下の行と右の列まで（左上の空いた行・列は、
        余白として残す）。何もなければ (1, 1)。PDF には、この範囲を指定のページ数に分けて入れる。"""
        rows, cols = 1, 1
        for (r, c) in self.cells:
            rows, cols = max(rows, r + 1), max(cols, c + 1)
        for (r, c) in self.hlines:
            rows, cols = max(rows, r), max(cols, c + 1)
        for (r, c) in self.vlines:
            rows, cols = max(rows, r + 1), max(cols, c)
        for k in self.connectors:
            rows = max(rows, k.r1b + 1, k.r2b + 1)
            cols = max(cols, k.c1b + 1, k.c2b + 1)
        for _, _, r2, c2, _ in self.diagonals + self.images:
            rows, cols = max(rows, r2 + 1), max(cols, c2 + 1)
        return min(rows, self.rows), min(cols, self.cols)

    def range_box(self, r1, c1, r2, c2):
        """範囲（両端のセルを含む）の (左, 上, 右, 下)（mm）。"""
        return self.col_x(c1), self.row_y(r1), self.col_x(c2 + 1), self.row_y(r2 + 1)

    # ---------- 字のはみ出しと、行の高さの確かめ直し ----------

    def overflow_cols(self, r, c, left_mm, right_mm):
        """折り返さないセル (r, c) の字が、左端 left_mm から右端 right_mm（mm。シートの左端から）まで広がるとき、字を出して
        よい列の範囲 (始めの列, 終わりの列) を返す。セルからはみ出す分は、字のない隣のセルへ広げ、字のあるセルの手前で止める
        （Excel と同じ。2026-11-28 班長指示）。"""
        c1 = c2 = c
        while c2 + 1 < self.cols and self.col_x(c2 + 1) < right_mm - 1e-6 and not self.text(r, c2 + 1):
            c2 += 1
        while c1 > 0 and self.col_x(c1) > left_mm + 1e-6 and not self.text(r, c1 - 1):
            c1 -= 1
        return c1, c2

    def rows_to_fit(self, before):
        """変える前の形 before（None なら新しいシート）と比べて、字が入るかを確かめ直す行。字・折り返し・列の幅・字の大きさが
        変わった行だけ（行の高さだけを利用者が変えた行は、広げ直さない）。"""
        all_rows = {r for r, _ in self.cells}
        if before is None or before.font_size != self.font_size:
            return all_rows
        rows = {r for (r, c) in set(before.cells) | set(self.cells) if before.text(r, c) != self.text(r, c)}
        rows |= {r for r, _ in before.wrap ^ self.wrap}
        widths = {c for c, (a, b) in enumerate(zip(before.col_widths, self.col_widths)) if a != b}
        rows |= {r for r, c in self.cells if c in widths}
        return {r for r in rows if r < self.rows}

    # ---------- 行・列の挿入と削除 ----------

    def insert_rows(self, at, n=1, like=None):
        """at 行目の前に n 行を入れ、入れた数を返す（入れた行の高さは、like 行目〔省けば at 行目〕と同じ。上限を超える分は
        入れない）。"""
        return self._insert(at, n, True, like)

    def insert_cols(self, at, n=1, like=None):
        """at 列目の前に n 列を入れ、入れた数を返す（insert_rows と同じ）。"""
        return self._insert(at, n, False, like)

    def delete_rows(self, at, n=1):
        """at 行目から n 行を消し、消した数を返す（その行の字・罫線を消す。コネクタは、始点か終点の範囲の行がすべて消えたら
        消し、そうでなければ範囲を縮める。斜線・図も同じ）。行は1行は残す。"""
        return self._delete(at, n, True)

    def delete_cols(self, at, n=1):
        """at 列目から n 列を消し、消した数を返す（delete_rows と同じ）。"""
        return self._delete(at, n, False)

    def grow(self, rows, cols):
        """行が rows、列が cols より少なければ、足りない分を下と右に足す（貼り付け・移動。上限を超える分は足さない）。"""
        self.insert_rows(self.rows, rows - self.rows)
        self.insert_cols(self.cols, cols - self.cols)

    def _insert(self, at, n, rows, like=None):
        sizes, limit, default = ((self.row_heights, MAX_ROWS, DEFAULT_ROW_MM) if rows
                                 else (self.col_widths, MAX_COLS, DEFAULT_COL_MM))
        n = min(n, limit - len(sizes))
        if n <= 0:
            return 0
        images = self.images
        like = min(at, len(sizes) - 1) if like is None else like
        sizes[at:at] = [sizes[like] if sizes else default] * n
        self._shift(images, at, n, rows)
        return n

    def _delete(self, at, n, rows):
        sizes = self.row_heights if rows else self.col_widths
        n = min(n, len(sizes) - at, len(sizes) - 1)
        if n <= 0:
            return 0
        images = self.images
        del sizes[at:at + n]
        self._shift(images, at, -n, rows)
        return n

    def _shift(self, images, at, n, rows):
        """at の前に n 行（rows が偽なら列）を入れた（n が負なら、at から -n 行を消した）後に、セルの位置で持つものを合わせる。
        images は、その前の図。"""
        def moved(keys, first=at):
            """前の (行, 列) → 後の (行, 列)。first より前は動かさない。消した行（列）のものは除く。"""
            out = {}
            for r, c in keys:
                i = r if rows else c
                if n < 0 and at <= i < at - n:
                    continue
                i += n if i >= first else 0
                out[(r, c)] = (i, c) if rows else (r, i)
            return out

        def shifted(items, first=at):
            return {new: items[old] for old, new in moved(items, first).items()}
        # 入れるときは、at の上（左）の辺は、動かさずに前の行（列）の側に残す。消すときは、消した行の上の辺を消し、消した範囲の下の
        # 辺を、残った行の上の辺として残す
        edge = at + 1 if n > 0 else at
        self.cells = shifted(self.cells)
        self.wrap = set(moved(self.wrap).values())
        self.hlines = shifted(self.hlines, edge if rows else at)
        self.vlines = shifted(self.vlines, at if rows else edge)
        title = "title_rows" if rows else "title_cols"
        span = getattr(self, title)
        setattr(self, title, span and shift_span(*span, at, n))
        self.connectors = [k for k in self.connectors if k.shift(at, n, rows)]
        self.diagonals = [d for d in (shift_box(d, at, n, rows) for d in self.diagonals) if d]
        self._move_images(images, at, n, rows)

    # ---------- 範囲の移動（切り取りと貼り付け。2026-12-13 班長指示） ----------

    def move_range(self, box, to, r0, c0):
        """範囲 box (上, 左, 下, 右) を、シート to（同じシートでもよい）の (r0, c0) を左上とする所へ移す。字（図の記号も）・
        折り返し・罫線・斜線を移し、移す先にあったものと入れ替える（Excel の切り取りと貼り付けと同じ。2026-12-13 に、この PC の Excel で
        確かめた）。コネクタは、始点・終点の範囲の全体が box にあれば、その端が付いて動く（両端なら線ごと動き、片方なら線が伸び縮みする）。
        列の幅・行の高さは変えない。移す先の行・列は、呼ぶ側で足しておく。
        戻り値は (消したコネクタの数〔別のシートへ片方の端だけを移したもの〕, 向きが合わなくなったコネクタの数)。"""
        dr, dc = r0 - box[0], c0 - box[1]
        new = move_box(box, dr, dc)
        inside = lambda key, b: contains(b, key + key)
        cells = {k: t for k, t in self.cells.items() if inside(k, box)}
        wrap = {k for k in self.wrap if inside(k, box)}
        self.cells = {k: t for k, t in self.cells.items() if k not in cells}
        self.wrap -= wrap
        to.cells = {k: t for k, t in to.cells.items() if not inside(k, new)}
        to.wrap = {k for k in to.wrap if not inside(k, new)}
        to.cells.update({(r + dr, c + dc): t for (r, c), t in cells.items()})
        to.wrap |= {(r + dr, c + dc) for r, c in wrap}
        return self._move_lines(box, to, dr, dc)

    # ---------- 図（2026-12-06 班長指示） ----------

    def text_end(self, r, c, text):
        """セル (r, c) の字 text を置く箱の、右下のセル (行, 列)。ふつうはそのセル。図の記号があれば、図の範囲の右下のセル（字を、図の
        範囲の全体の上下左右に置くため）。"""
        _, h, w = (marks.find_images(text) or [(0, 1, 1)])[0]
        return min(r + h, self.rows) - 1, min(c + w, self.cols) - 1

    def put_image(self, box, number):
        """範囲 box (上, 左, 下, 右) に図を置く（左上のセルの字の後ろに、図の記号を書く）。範囲にかかる図があれば、取り替える
        （Excel の［セルに配置］で、図のあるセルに入れたときと同じ）。左上のセルに前の図の記号があれば、その所に書く（字と図の
        並びを変えないため）。"""
        r, c = box[:2]
        old = next((d for d in self.images_in([box]) if d[:2] == (r, c)), None)
        if old:
            mark = marks.image_mark(number, box[2] - r + 1, box[3] - c + 1)
            self.set_text(r, c, marks.replace_image(self.text(r, c), old[4], mark))
        self.remove_images([box], keep=(r, c, number))
        if not old:
            self._write_image(*box, number)

    def _write_image(self, r1, c1, r2, c2, number):
        self.set_text(r1, c1, self.text(r1, c1) + marks.image_mark(number, r2 - r1 + 1, c2 - c1 + 1))

    def _move_images(self, images, at, n, rows):
        """行（rows が偽なら列）の挿入・削除の後、記号の大きさを範囲に合わせる（images は、その前の図）。左上のセルが消えても範囲が
        残るときは、残った範囲の左上のセルに記号を書き直す。"""
        for d in images:
            new = shift_box(d, at, n, rows)
            if new is None:
                continue
            first = d[0] if rows else d[1]
            if n < 0 and at <= first < at - n:
                self._write_image(*new)
            elif new[2] - new[0] != d[2] - d[0] or new[3] - new[1] != d[3] - d[1]:
                mark = marks.image_mark(d[4], new[2] - new[0] + 1, new[3] - new[1] + 1)
                self.set_text(new[0], new[1], marks.replace_image(self.text(new[0], new[1]), d[4], mark))

    def images_in(self, boxes):
        """範囲 boxes のどれかに、1つでもセルがかかる図。"""
        return [d for d in self.images if any(overlaps(d, b) for b in boxes)]

    def remove_images(self, boxes, keep=None):
        """範囲 boxes のどれかにかかる図の記号を消し、消した数を返す（箱の中の1つのセルを選んでも消える。斜線と同じ）。
        keep は、消さない図 (行, 列, 番号)。"""
        gone = [d for d in self.images_in(boxes) if (d[0], d[1], d[4]) != keep]
        for r, c, _, _, number in gone:
            self.set_text(r, c, marks.replace_image(self.text(r, c), number, ""))
        return len(gone)


def validate_name(name, others):
    """シートの名前を確かめ、使えなければ理由の文を返す（使えるなら None）。"""
    name = name.strip()
    if not name:
        return "シートの名前を入れてください。"
    if len(name) > 31:
        return "シートの名前は 31 字までにしてください。"
    if any(ch in name for ch in "[]\n\t"):
        return "シートの名前に、半角の [ ] と、タブ・改行は使えません。"
    if name in others:
        return f"「{name}」という名前のシートが、すでにあります。"
    return None
