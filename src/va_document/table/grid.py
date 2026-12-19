"""表の入力欄（Excel のようなセルの並び。tkinter の Canvas で描く）。

・列の名前（A・B…）と行の番号の見出し、セル、罫線、コネクタ（家系図の線）を描く。字は、PDF と同じ組み方（textlayout.layout_text）で
  セルの中に置く（太字・均等割付・配置・インデントも、PDF と同じ形で見える）。セルの字は記号（〔人名Ａ〕など）のまま出し、
  仮名化した語の記号の地を薄い緑にする（VA Document のエディターと同じ。実名はプレビューで見る）。
・セルを選ぶ：クリック、Shift＋クリック・ドラッグ（範囲）、矢印キー（Shift で範囲。Ctrl で、Excel と同じく字の続きの端へ
  ジャンプする）。Ctrl＋クリック・ドラッグで、離れた範囲を足す
  （Excel と同じ。罫線は範囲ごとに引く）。コネクタは、1つ目の範囲を始点、2つ目の範囲を終点にし、範囲の全体の位置と大きさで
  線を置く（VAコネクトと同じ：始点の範囲を選び、Ctrl を押しながら終点の範囲を選ぶ）。列・行の見出しを押すと、列・行の全体を選ぶ（Ctrl で足す）。
・字を打つ：セルを選んで字を打つと、そのセルの字を入れ替える。ダブルクリック・F2 で、今の字を直す。Enter で確定して下へ、Tab で右へ、
  Esc でやめる。セルの中の改行は Shift+Enter（チャットの入力欄などと同じ。2026-11-29 班長指示）か Alt+Enter（Excel と同じ）。
・列の幅・行の高さ：見出しの境目をドラッグする（リボンの［列の幅］［行の高さ］の欄に mm で入れることもできる）。
  見出しで選んだ列（行）の境目をドラッグすると、選んだ列（行）をすべて同じ幅（高さ）にする（Excel と同じ。2026-11-28 班長指示）。
・コネクタは、線をクリックすると選べ、Delete で消せる。
・絞り込み（filtering.py）：見出しの行の▼を押すと、並べ替え・絞り込みの一覧を出す。隠した行（sheet.hidden）は高さ 0 とし、
  矢印キー・選択は飛ばす。隠しているときは、行の番号を青くする（Excel と同じ）。
・表示の倍率（set_zoom）：セル・字・線を一緒に拡大・縮小する（画面だけ。PDF には関係しない。2026-11-28 班長指示）。
  Ctrl＋ホイールでも変える（host.zoom_by）。見出しの大きさは変えない。
表のデータを変えるときは、必ず host.begin_change()（Ctrl+Z の記録）を先に呼び、変えた後に host.changed() を呼ぶ。

部品（mixin）：描画は grid_draw.py（大きい表でも重くしない作りも、そこに書く）、マウスとキーは grid_input.py、セルの入力欄は
grid_editor.py。このモジュールは、部品の組み立て・位置・選択・表示の倍率・送り。
"""
import tkinter as tk
from bisect import bisect_right
from itertools import accumulate
from tkinter import font as tkfont

from .. import theme
from .cells import address
from .grid_draw import HEAD_BG, GridDraw, TkMeasure
from .grid_editor import GridEditor
from .grid_input import GridInput
from .selection import Selection

MINCHO = ("ＭＳ 明朝", "MS Mincho", "IPA明朝", "IPAMincho", "Hiragino Mincho ProN")
GOTHIC = ("ＭＳ ゴシック", "MS Gothic", "IPAゴシック", "IPAGothic", "Hiragino Sans")


class Grid(GridDraw, GridInput, GridEditor, tk.Frame):
    def __init__(self, master, host):
        super().__init__(master, background=theme.BORDER, highlightthickness=0)
        self.host = host
        self.sheet = None
        self.sel = Selection()          # 選んだ範囲・線
        self.changed_marks = set()      # AI の回答で変わったセル（今のシートの (行, 列)）
        self._drawn_rows = None         # 字を描いてある行の範囲（_draw_rows）
        self._xs = self._ys = None      # 列・行の境目の画素（_positions。redraw で作り直す）
        self._by_row = {}               # 行 → 字のある列（redraw で作り直す）
        self._row_tags = ()             # 今描いている行の字に付けるタグ
        self._advance_cache = {}        # (字の大きさ, 太字, 字) → 画面の書体の幅
        self._font_metrics = {}         # (字の大きさ, 太字) → (ascent, linespace)
        self._head_items = {"col": [], "row": []}       # 見出しの地の Canvas の部品
        self._head_on = {"col": set(), "row": set()}    # 地の色を濃くしている見出し
        self._drawn_connector = None    # 描いてある線で、選んだ色にしているコネクタ
        self._filter_area = None        # ▼の付く範囲（filtering.area。redraw で作り直す）
        self.editor = None              # セルの中の入力欄（tk.Text）
        self.cell_edit = None           # その編集と見せ方（cell_edit.CellEdit）
        self._edit_cell = None
        self._fonts = {}
        self._measure = TkMeasure(self)
        self._drag = None
        self.cut = None                 # 切り取って、まだ貼り付けていない範囲 (シート, (上, 左, 下, 右), クリップボードに置いた字)
        self.pen = False                # 蛍光ペンの状態（押してから範囲を選ぶ。set_pen）
        self.scale = max(1.0, self.winfo_fpixels("1i") / 96)
        self.zoom = 1.0                 # 表示の倍率（1.0 が 100%）
        self._base_mm = self.winfo_fpixels("1m")
        self._base_pt = self.winfo_fpixels("1p")
        self.px_mm = self._base_mm      # 1mm・1ポイントの画素（倍率を掛けたもの）
        self.px_pt = self._base_pt
        self.head_h = round(22 * self.scale)
        self.head_w = round(44 * self.scale)
        families = set(tkfont.families(self))
        self.mincho = next((f for f in MINCHO if f in families), tkfont.nametofont("TkDefaultFont").actual("family"))
        self.gothic = next((f for f in GOTHIC if f in families), self.mincho)
        self.head_font = tkfont.nametofont("TkDefaultFont")
        self._build()

    # ======================================================================
    # 部品
    # ======================================================================

    def _build(self):
        bg = theme.FIELD_BG
        self.corner = tk.Canvas(self, width=self.head_w, height=self.head_h, background=HEAD_BG, highlightthickness=0)
        self.cols_head = tk.Canvas(self, height=self.head_h, background=HEAD_BG, highlightthickness=0)
        self.rows_head = tk.Canvas(self, width=self.head_w, background=HEAD_BG, highlightthickness=0)
        self.body = tk.Canvas(self, background=bg, highlightthickness=0, takefocus=True)
        from tkinter import ttk
        self.xbar = ttk.Scrollbar(self, orient="horizontal", command=self._xview)
        self.ybar = ttk.Scrollbar(self, orient="vertical", command=self._yview)
        self.body.configure(xscrollcommand=self.xbar.set, yscrollcommand=self.ybar.set)
        self.corner.grid(row=0, column=0, sticky="nsew")
        self.cols_head.grid(row=0, column=1, sticky="ew", padx=(1, 0))
        self.rows_head.grid(row=1, column=0, sticky="ns", pady=(1, 0))
        self.body.grid(row=1, column=1, sticky="nsew", padx=(1, 0), pady=(1, 0))
        self.ybar.grid(row=0, column=2, rowspan=2, sticky="ns")
        self.xbar.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.rowconfigure(1, weight=1)
        self.columnconfigure(1, weight=1)
        b = self.body
        b.bind("<Button-1>", self._on_press)
        b.bind("<Shift-Button-1>", lambda e: self._on_press(e, extend=True))
        b.bind("<Control-Button-1>", lambda e: self._on_press(e, add=True))
        b.bind("<B1-Motion>", self._on_drag)
        b.bind("<ButtonRelease-1>", self._on_release)
        b.bind("<Double-Button-1>", lambda e: None if self.pen else self.begin_edit())
        b.bind("<Button-3>", self._on_right)
        for w in (b, self.rows_head):
            w.bind("<MouseWheel>", lambda e: self._yview("scroll", -3 if e.delta > 0 else 3, "units"))
        for w in (b, self.cols_head):
            w.bind("<Shift-MouseWheel>", lambda e: self._xview("scroll", -3 if e.delta > 0 else 3, "units"))
        for w in (b, self.rows_head, self.cols_head):
            w.bind("<Control-MouseWheel>", lambda e: (self.host.zoom_by(1 if e.delta > 0 else -1), "break")[1])
        b.bind("<Key>", self._on_key)
        b.bind("<Configure>", lambda e: (self._update_scroll(), self._align_scroll()))
        b.bind("<FocusIn>", lambda e: (self._place_caret(), self.after_idle(lambda: self._fit_ime(b))))
        for head, axis in ((self.cols_head, "col"), (self.rows_head, "row")):
            head.bind("<Button-1>", lambda e, a=axis: self._head_press(e, a))
            head.bind("<Double-Button-1>", lambda e, a=axis: self._head_double(e, a))
            head.bind("<Shift-Button-1>", lambda e, a=axis: self._head_press(e, a, extend=True))
            head.bind("<Control-Button-1>", lambda e, a=axis: self._head_press(e, a, add=True))
            head.bind("<B1-Motion>", lambda e, a=axis: self._head_drag(e, a))
            head.bind("<ButtonRelease-1>", lambda e, a=axis: self._head_release(e, a))
            head.bind("<Motion>", lambda e, a=axis: self._head_motion(e, a))
            head.bind("<Button-3>", lambda e, a=axis: self._head_right(e, a))
        self.corner.bind("<Button-1>", lambda e: self.select_all())

    def set_zoom(self, zoom):
        """表示の倍率を変える（zoom は 1.0 が 100%）。セルの入力欄を開いていれば、確定してから変える。"""
        if zoom == self.zoom:
            return
        self.commit_edit()
        self.zoom = zoom
        self.px_mm, self.px_pt = self._base_mm * zoom, self._base_pt * zoom
        self._xs = self._ys = None
        if self.sheet is None:
            return
        self.redraw()
        self.see(*self.cursor)
        self._fit_ime(self.body)

    def cell_font_px(self):
        """セルの字の大きさ（画素。シートの字の大きさ × 倍率）。"""
        return self.sheet.font_size * self.px_pt

    def font(self, size, bold=False):
        key = (round(size), bold)
        if key not in self._fonts:
            self._fonts[key] = tkfont.Font(root=self, family=self.gothic if bold else self.mincho, size=-max(1, round(size)))
        return self._fonts[key]

    def _advance(self, ch, size, bold=False):
        """画面の書体の字の幅（画素）。Tk に尋ねるのは1字につき1回にする。"""
        key = (round(size), bold, ch)
        if key not in self._advance_cache:
            self._advance_cache[key] = self.font(size, bold).measure(ch)
        return self._advance_cache[key]

    def _metrics(self, size, bold=False):
        """画面の書体の (ascent, linespace)（画素）。"""
        key = (round(size), bold)
        if key not in self._font_metrics:
            font = self.font(size, bold)
            self._font_metrics[key] = (font.metrics("ascent"), font.metrics("linespace"))
        return self._font_metrics[key]

    # ======================================================================
    # 位置（画素）
    # ======================================================================

    def _positions(self):
        """列の左の端と行の上の端の画素の並び（終わりは、表の右と下の端）。行の数だけ足し合わせ直さないように覚える。"""
        s = self.sheet
        if self._xs is None or len(self._xs) != s.cols + 1 or len(self._ys) != s.rows + 1:
            k = self.px_mm
            self._xs = [v * k for v in accumulate(s.col_widths, initial=0.0)]
            self._ys = [v * k for v in accumulate((0.0 if r in s.hidden else h for r, h in enumerate(s.row_heights)),
                                                  initial=0.0)]
        return self._xs, self._ys

    def cx(self, c):
        return self._positions()[0][c]

    def cy(self, r):
        return self._positions()[1][r]

    def cell_px(self, r, c):
        xs, ys = self._positions()
        return xs[c], ys[r], xs[c + 1], ys[r + 1]

    def _canvas_xy(self, event):
        return self.body.canvasx(event.x), self.body.canvasy(event.y)

    def cell_at(self, x, y):
        """Canvas の上の点（画素）のセル。外なら端のセルにする。"""
        s = self.sheet
        xs, ys = self._positions()
        return (max(0, min(s.rows - 1, bisect_right(ys, y) - 1)),
                max(0, min(s.cols - 1, bisect_right(xs, x) - 1)))

    # ======================================================================
    # 選択
    # ======================================================================

    # 選んだ範囲は、self.sel（selection.Selection）が持つ。下の属性は、その中身を指す
    cursor = property(lambda self: self.sel.cursor, lambda self, v: setattr(self.sel, "cursor", v))
    anchor = property(lambda self: self.sel.anchor, lambda self, v: setattr(self.sel, "anchor", v))
    areas = property(lambda self: self.sel.areas, lambda self, v: setattr(self.sel, "areas", v))
    connector = property(lambda self: self.sel.connector, lambda self, v: setattr(self.sel, "connector", v))

    def selection(self):
        """今の範囲 (上の行, 左の列, 下の行, 右の列)。"""
        return self.sel.current()

    def ranges(self):
        return self.sel.ranges()

    def selected_cells(self):
        return self.sel.cells(self.sheet)

    def connector_ends(self):
        return self.sel.connector_ends()

    def select(self, r, c, extend=False):
        """セルを選ぶ。extend なら、今の範囲を (r, c) まで広げる（Ctrl で足した範囲は残す）。"""
        self.commit_edit()
        s = self.sheet
        r, c = max(0, min(r, s.rows - 1)), max(0, min(c, s.cols - 1))
        if r in s.hidden:               # 隠れた行は、すぐ下（なければ上）の見えている行にする
            below = s.step_row(r, 1)
            r = below if below != r else s.step_row(r, -1)
        self.sel.move((r, c), extend)
        self._selected(see=(r, c))

    def select_range(self, r1, c1, r2, c2):
        self.commit_edit()
        self.sel.set((r1, c1), (r2, c2))
        self._selected()

    def select_all(self):
        s = self.sheet
        self.select_range(0, 0, s.rows - 1, s.cols - 1)

    def add_range(self, r1, c1, r2, c2):
        """今の範囲を残したまま、離れた範囲を足す（Ctrl＋クリック。Excel と同じ）。足した範囲が今の範囲になる。"""
        self.commit_edit()
        self.sel.add((r1, c1), (r2, c2))
        self._selected(see=(r2, c2))

    def _selected(self, see=None):
        """選んだ範囲を変えた後：選択を描き直し、see のセルが見える所まで送り、画面の欄を合わせる。"""
        self.redraw_selection()
        if see is not None:
            self.see(*see)
        self.host.selection_changed()

    def see(self, r, c):
        """セルが見える所まで送る。"""
        b = self.body
        if b.winfo_width() <= 1 or b.winfo_height() <= 1:
            return                      # 画面に出る前（大きさが決まる前）は送らない
        x0, y0, x1, y1 = self.cell_px(r, c)
        total_w, total_h = max(self.cx(self.sheet.cols), 1), max(self.cy(self.sheet.rows), 1)
        vx0, vx1 = b.canvasx(0), b.canvasx(b.winfo_width())
        vy0, vy1 = b.canvasy(0), b.canvasy(b.winfo_height())
        if x0 < vx0:
            self._xview("moveto", x0 / total_w)
        elif x1 > vx1:
            self._xview("moveto", max(0, x1 - (vx1 - vx0)) / total_w)
        if y0 < vy0:
            self._yview("moveto", y0 / total_h)
        elif y1 > vy1:
            self._yview("moveto", max(0, y1 - (vy1 - vy0)) / total_h)

    # ======================================================================
    # 描く
    # ======================================================================

    def set_sheet(self, sheet, changed_marks=()):
        self.cancel_edit()
        self.sheet = sheet
        self._xs = self._ys = None
        self._drawn_rows = None
        self.sel.reset()
        self.changed_marks = set(changed_marks)
        self.redraw()
        self._fit_ime(self.body)        # シートごとに字の大きさが違う
        self._xview("moveto", 0)
        self._yview("moveto", 0)

    def _update_scroll(self):
        if self.sheet is None:
            return
        w, h = self.cx(self.sheet.cols), self.cy(self.sheet.rows)
        self.body.configure(scrollregion=(0, 0, w, h))
        self.cols_head.configure(scrollregion=(0, 0, w + 200, self.head_h))
        self.rows_head.configure(scrollregion=(0, 0, self.head_w, h + 200))

    def _align_scroll(self):
        """欄の大きさや表を変えた後に、今の位置のまま、表・列の名前・行の番号の送りをそろえる。"""
        if self.sheet is not None:
            self._xview("moveto", self.body.xview()[0])
            self._yview("moveto", self.body.yview()[0])

    # 表が欄に収まる向きには送らない。Canvas は、表（scrollregion）が欄より小さいと、左上への行き過ぎを止めず、表だけが動いて、
    # 列の名前・行の番号とずれる（2026-12-19 班長の指摘）

    def _xview(self, *args):
        self.body.xview(*(args if self.cx(self.sheet.cols) > self.body.winfo_width() else ("moveto", 0)))
        self.cols_head.xview_moveto(self.body.xview()[0] * self.cx(self.sheet.cols) / (self.cx(self.sheet.cols) + 200))
        self._place_editor()
        self._place_caret()

    def _yview(self, *args):
        self.body.yview(*(args if self.cy(self.sheet.rows) > self.body.winfo_height() else ("moveto", 0)))
        self.rows_head.yview_moveto(self.body.yview()[0] * self.cy(self.sheet.rows) / (self.cy(self.sheet.rows) + 200))
        self._draw_if_scrolled()
        self._place_editor()
        self._place_caret()


def address_label(sel, cursor):
    """選んだ範囲の名前（"B3" か "B3:D5"）。"""
    r1, c1, r2, c2 = sel
    if (r1, c1) == (r2, c2):
        return address(*cursor)
    return f"{address(r1, c1)}:{address(r2, c2)}"


def ranges_label(ranges, cursor):
    """選んだ範囲のすべての名前を「,」でつなぐ（"B3:D5,F2"。Excel の番地の書き方と同じ）。最後が今の範囲。"""
    names = [address_label(box, box[:2]) for box in ranges[:-1]]
    return ",".join(names + [address_label(ranges[-1], cursor)])
