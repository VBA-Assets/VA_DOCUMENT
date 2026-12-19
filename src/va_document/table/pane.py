"""テーブルの編集の欄（今のシートがテーブルのときに、テキストの欄の代わりに出す。Ver500）。

・欄は1つで、テーブルのシートを切り替えて使い回す（show）。元に戻す記録は、シートごとに持つ。
・ウィンドウ（app.MainWindow）のもの：文書（session）・設定・状態の欄・仮名リスト・プレビューの欄・保存や印刷。この欄のもの：
  表（grid.Grid）、番地と字の行、表のリボンの組、表の操作（table_ops・format_ops・copy_ops・filter_ops・line_ops・image_ops）、
  セルの仮名化と回答の取り込み（ai_ops）、プレビューの表のページの並べ方（preview）。
"""
import copy
import tkinter as tk
from tkinter import messagebox, ttk

from .. import config, menus, tooltip
from ..doctypes import ORIENTATION_LABELS, TABLE_SHEET
from ..sheets import table_settings
from . import APP_NAME, marks
from .ai_ops import AiMixin
from .app_ribbon import RibbonMixin
from .sheet import MAX_FONT_SIZE, MAX_PAGES, MIN_FONT_SIZE
from .cells import range_address
from .copy_ops import CopyMixin
from .fields import format_number, parse_number
from .filter_ops import FilterMixin
from .find_ops import FindMixin
from .format_ops import FormatMixin
from .grid import Grid, ranges_label
from .image_ops import ImageMixin
from .layout import page_plan
from .line_ops import LineMixin
from .preview import PreviewMixin
from .table_ops import TableMixin
from .tooltip import TIPS


class TablePane(RibbonMixin, PreviewMixin, TableMixin, FormatMixin, CopyMixin, FilterMixin, LineMixin, ImageMixin,
                AiMixin, FindMixin, ttk.Frame):
    def __init__(self, master, win):
        super().__init__(master)
        self.win = win
        self._histories = {}            # シートごとの、元に戻す・やり直す記録（シート番号 → (戻す, やり直す, 選んでいた所)）
        self._marks = {}                # シートごとの、AI の回答で変わったセル（シート番号 → grid.changed_marks。いくつかのシートに
                                        # まとめて取り込んだとき、切り替えても消えないように）
        self._shown = None              # 出しているシート（sheets.DocSheet）
        self._undo, self._redo = [], []
        self._fit_from = None           # 行の高さを確かめる前の形（table_ops._fit_changed）
        self._init_preview()
        self.cell_info = ttk.Label(self, style="Note.TLabel", anchor="w", padding=(0, 0, 0, 4))
        self.cell_info.pack(fill="x")
        self.grid = Grid(self, self)
        self.grid.set_zoom(self.cfg.table_zoom / 100)
        self.grid.pack(fill="both", expand=True)
        self._build_cell_menu()
        self._build_ribbon(win.ribbon)
        self.tips = []
        for g in self.ribbon_groups:
            self.tips += tooltip.attach(g, TIPS)
            g.tips_attached = True          # 文書の画面の tooltip.attach で、テキストの説明を付けないように

    # ---------- ウィンドウのもの ----------

    @property
    def session(self):
        return self.win.session

    @property
    def cfg(self):
        return self.win.cfg

    @property
    def status(self):
        return self.win.status

    @property
    def errors(self):
        return self.win.errors

    @property
    def icons(self):
        return self.win.icons

    @property
    def highlight_button(self):
        return self.win.highlight_button

    @property
    def settings(self):
        """表の部品に渡す設定（文書の種類・ページ番号と、今のシートの向き）。"""
        return table_settings(self.session.sheet, self.session.settings)

    def ai_shown(self):
        return self.win.ai_shown()

    def show_marks(self):
        """セルの字を記号付きで出しているか（編集の欄の上の［構文］。grid.Grid が使う）。"""
        return self.win.marks_shown()

    # ======================================================================
    # シート
    # ======================================================================

    def show(self):
        """今のシート（テーブル）を出す。前に出したときの、選んでいた所と、元に戻す記録に戻す。"""
        sheet = self.session.sheet
        if sheet.kind != TABLE_SHEET:
            return
        self._undo, self._redo, selected = self._histories.get(sheet.number, ([], [], None))
        self._shown, self._fit_from = sheet, None
        self.grid.set_sheet(sheet.table, self._marks.pop(sheet.number, ()))
        if selected is not None:
            clamp = lambda p: (min(p[0], sheet.table.rows - 1), min(p[1], sheet.table.cols - 1))
            self.grid.sel.set(*map(clamp, selected))
            self.grid.redraw_selection()    # 枠と見出しの色も、戻した所に合わせる（2026-12-19）
            self.grid.see(*self.grid.cursor)
        self.font_size_box.set(format_number(sheet.table.font_size))
        self.orientation_box.set(ORIENTATION_LABELS[sheet.orientation])
        self._show_cell_info()

    def leave(self):
        """ほかのシートに移る前に、入力中のセルを決め、選んでいる所と元に戻す記録を覚える。"""
        self.grid.commit_edit()
        self.set_pen(False)
        if self._shown is not None:
            self._histories[self._shown.number] = (self._undo, self._redo, (self.grid.anchor, self.grid.cursor))
            self._marks[self._shown.number] = self.grid.changed_marks

    def clear_history(self, number=None):
        """元に戻す記録を消す（number があれば、そのシートの分だけ）。"""
        if number is None:
            self._histories, self._marks = {}, {}
            self._shown = None
            self._undo, self._redo = [], []
        elif number in self._histories:
            self._histories[number] = ([], [], self._histories[number][2])

    def note_other_sheet(self, table):
        """別のシートの表 table を変える前に、今の形を、そのシートの元に戻す記録に入れる（切り取ったセルを移すとき）。"""
        sheet = next(s for s in self.session.sheets if s.table is table)
        undo, _, selected = self._histories.get(sheet.number, ([], [], None))
        undo.append((copy.deepcopy(table), copy.deepcopy(self.session.dictionary), selected or ((0, 0), (0, 0))))
        self._histories[sheet.number] = (undo, [], selected)

    # ======================================================================
    # 右クリックのメニュー
    # ======================================================================

    def _build_cell_menu(self):
        """表の右クリックのメニュー。セル（None）・行の番号（"row"）・列の名前（"col"）の上で出すものを作る。違いは、
        見出しの繰り返し（2026-11-29 班長指示）の項目だけである。"""
        self.title_vars = {axis: tk.BooleanVar(self) for axis in ("row", "col")}
        self.cell_menus = {where: self._cell_menu(axes) for where, axes in
                           ((None, ("row", "col")), ("row", ("row",)), ("col", ("col",)))}

    def _cell_menu(self, title_axes):
        m = tk.Menu(self, tearoff=False)
        m.add_command(label="切り取り", command=lambda: self.on_copy_cells(cut=True), accelerator="Ctrl+X")
        m.add_command(label="コピー", command=self.on_copy_cells, accelerator="Ctrl+C")
        m.add_command(label="貼り付け", command=self.on_paste_cells, accelerator="Ctrl+V")
        m.add_separator()
        m.add_command(label="行を挿入", command=lambda: self.on_insert("row"))
        m.add_command(label="下に行を追加", command=lambda: self.on_insert("row", after=True))
        m.add_command(label="行を削除", command=lambda: self.on_delete_lines("row"))
        m.add_command(label="列を挿入", command=lambda: self.on_insert("col"))
        m.add_command(label="右に列を追加", command=lambda: self.on_insert("col", after=True))
        m.add_command(label="列を削除", command=lambda: self.on_delete_lines("col"))
        m.add_separator()
        m.add_command(label="図を挿入…", command=self.on_image)
        m.add_command(label="図を削除", command=self.on_delete_images)
        m.add_separator()
        for axis in title_axes:
            m.add_checkbutton(label=f"この{'行' if axis == 'row' else '列'}を各ページの見出しにする",
                              variable=self.title_vars[axis], command=lambda a=axis: self.on_title_lines(a))
        m.add_separator()
        m.add_command(label="仮名化…", command=self.on_register)
        m.add_command(label="選択範囲の仮名化を解除…", command=self.on_unregister_cells)
        return m

    def show_cell_menu(self, x, y, where=None):
        for axis, var in self.title_vars.items():
            var.set(self.is_title_lines(axis))
        menu = self.cell_menus[where]
        menu.entryconfigure("仮名化…", state="normal" if self.ai_shown() else "disabled")
        menu.entryconfigure("選択範囲の仮名化を解除…", state="normal" if self.selected_tokens() else "disabled")
        menu.entryconfigure("図を削除", state="normal" if self.selected_images() else "disabled")
        menus.post(menu, x, y)

    # ======================================================================
    # 表の状態の知らせ（grid.Grid から呼ばれる）
    # ======================================================================

    def selection_changed(self):
        if self.win.refresh_waiting():
            self.win.refresh(delay=True)    # セルを移っている間は、プレビューの作り直しを待つ（矢印キーが重くならないように）
        self._show_cell_info()
        self._draw_current_row(scroll=True)     # プレビューの現在行の帯（preview.py）
        g = self.grid
        if g.connector is not None and g.connector < len(self.current_sheet.connectors):
            self.line_kind.set(self.current_sheet.connectors[g.connector].kind)

    def editing_changed(self, editing):
        if not editing:             # 入力欄で変えた配置を取り消した（Esc）ときに、セルの配置に戻す
            self._show_alignment()

    def _show_alignment(self, text=None):
        """「書式」の左右・上下の配置の一覧に、今のセル（text があれば、その字）の配置を出す。今のセルが空なら、選んだ範囲
        （図の範囲も）の最初の、字か図のあるセルの配置を出す（行・列・表の全体を選んだとき、今のセルは空のことが多いため）。"""
        if text is None:
            s, g = self.current_sheet, self.grid
            text = s.text(*g.cursor)
            if not marks.split_lead(text).body:
                text = next((s.text(*k) for k in self.lead_cells() if marks.split_lead(s.text(*k)).body), text)
        align, valign = marks.alignment(text)
        for var, value in ((self.align_var, align), (self.valign_var, valign)):
            if var.get() != value:          # セルを移るたびに一覧のボタンを描き直さない
                var.set(value)

    def _show_cell_info(self):
        """表の上に、選んだセルの番地と字（記号入り）を出す。コネクタを選んでいれば、その線のこと。リボンの
        ［文字列を折り返す］と配置の一覧にも、今のセルの設定を出す（選んだとき・変えたとき・元に戻したとき）。"""
        g, s = self.grid, self.current_sheet
        self.wrap_var.set(g.cursor in s.wrap)
        if g.editor is None:
            self._show_alignment()
        if g.connector is not None and g.connector < len(s.connectors):
            k = s.connectors[g.connector]
            text = (f"線：{range_address(*k.start)} から {range_address(*k.end)} へ（{k.direction}・"
                    f"{'中央から' if k.from_center else '外周から'}・{'手前で曲げる' if k.corner_before_end else '真ん中で曲げる'}・"
                    f"{k.kind}{'・中央に×' if k.cross else ''}）。Delete で削除、［線の種類］で種類を変えられます。")
        else:
            label = ranges_label(g.ranges(), g.cursor)
            raw = s.text(*g.cursor).replace("\n", "↵")
            text = f"{label}　{raw[:80]}"
        self.cell_info.configure(text=text)
        self._sync_size_boxes()

    def _sync_size_boxes(self):
        """［列の幅］［行の高さ］の欄に、選んでいる列・行（Ctrl で足した範囲も）の値を出す（そろっていなければ空。Excel と同じ）。"""
        s = self.current_sheet
        self.pages_wide_box.set(str(s.pages_wide))
        self.pages_tall_box.set(str(s.pages_tall))
        for axis, box, sizes in (("col", self.col_width_box, s.col_widths), ("row", self.row_height_box, s.row_heights)):
            values = {sizes[k] for k in self.selected_lines(axis) if k < len(sizes)}
            box.delete(0, "end")
            if len(values) == 1:
                box.insert(0, format_number(values.pop()))

    # ======================================================================
    # 向き・ページ数・字の大きさ・倍率
    # ======================================================================

    def on_orientation(self, event=None):
        """［向き］：今のシートの用紙の向き（シートごと）。"""
        orients = {v: k for k, v in ORIENTATION_LABELS.items()}
        self.grid.commit_edit()
        self.session.sheet.orientation = orients[self.orientation_box.get()]
        self._remember_box("向き", self.orientation_box, self.on_orientation)
        self.win._update_title()
        self.grid.redraw()
        self.win.refresh()
        self.grid.body.focus_set()

    def on_pages(self, attr, event=None):
        """［横］［縦］のページ数を、今のシートに当てる。"""
        s = self.current_sheet
        box = self.pages_wide_box if attr == "pages_wide" else self.pages_tall_box
        v = parse_number(box.get(), "ページ")
        if v is None or v != int(v) or not 1 <= v <= MAX_PAGES:
            box.set(str(getattr(s, attr)))
            if event is None or event.type != tk.EventType.FocusOut:
                messagebox.showinfo(APP_NAME, f"ページ数は、1〜{MAX_PAGES} の整数で入れてください。", parent=self)
            return "break"
        if int(v) != getattr(s, attr):
            self.grid.commit_edit()
            self.begin_change()
            self._fit_from = None       # ページ数を変えても、セルの字の入り方は変わらない
            setattr(s, attr, int(v))
            _, _, _, _, _, scale, across, down = page_plan(s, self.settings)
            self.changed(f"このシートは、横 {len(across)} × 縦 {len(down)} ページになります（大きさ {round(scale * 100)}%）。")
            self.win.remember(f"{'横' if box is self.pages_wide_box else '縦'}のページ数「{int(v)}」", self._repeat_choice,
                              box, str(int(v)), lambda: self.on_pages(attr))
        box.set(str(int(v)))
        if event is not None and event.type != tk.EventType.FocusOut:
            self.grid.body.focus_set()
        return "break"

    def on_font_size(self, event=None):
        """［字の大きさ］：今のシートのセルの字の大きさ（ポイント）を変える（PDF にも効く）。"""
        s = self.current_sheet
        v = parse_number(self.font_size_box.get(), "pt")
        if v is not None:
            v = round(v * 2) / 2                    # 0.5 ポイントきざみ（Word・Excel と同じ）
        if v is None or not MIN_FONT_SIZE <= v <= MAX_FONT_SIZE:
            self.font_size_box.set(format_number(s.font_size))
            if event is None or event.type != tk.EventType.FocusOut:
                messagebox.showinfo(APP_NAME, f"字の大きさは、{format_number(MIN_FONT_SIZE)}〜{format_number(MAX_FONT_SIZE)} の数字"
                                    "（ポイント）で入れてください。", parent=self)
            return "break"
        if v != s.font_size:
            self.grid.commit_edit()
            self.begin_change()
            s.font_size = v
            self.changed(f"このシートの字の大きさを {format_number(v)} ポイントにしました。")
            self.grid._fit_ime(self.grid.body)
            self._remember_box("字の大きさ", self.font_size_box, self.on_font_size)
        self.font_size_box.set(format_number(v))
        if event is not None and event.type != tk.EventType.FocusOut:
            self.grid.body.focus_set()
        return "break"

    def _remember_box(self, label, box, command):
        """リボンの欄 box で決めた、シートごとの設定を、F4 でほかのシートに繰り返せるように覚える。"""
        self.win.remember(f"{label}「{box.get()}」", self._repeat_choice, box, box.get(), command)

    def zoom_by(self, step):
        """倍率を、選べる値の1つ上（step=1）・1つ下（step=-1）にする（Ctrl＋ホイール）。"""
        choices = config.ZOOM_CHOICES
        k = choices.index(self.cfg.table_zoom) if self.cfg.table_zoom in choices else choices.index(100)
        self.set_zoom(choices[max(0, min(len(choices) - 1, k + step))])

    def set_zoom(self, percent):
        self.cfg.table_zoom = percent
        self.win.zoom_box.set(f"{percent}%")
        self.grid.set_zoom(percent / 100)
        self.status.configure(text=f"テーブルの倍率を {percent}% にしました（PDF には関係しません）。")

    # ======================================================================
    # そのほか
    # ======================================================================

    def on_border_menu(self):
        menus.post_below(self.border_menu, self.border_button)

    def select_text(self, word):
        """字 word のある最初のセルを選ぶ。"""
        found = next((key for key, text in sorted(self.current_sheet.cells.items()) if word in text), None)
        if found is not None:
            self.grid.select(*found)

    def focus_editor(self):
        self.grid.body.focus_set()
