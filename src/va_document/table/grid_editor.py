"""表のセルの中の入力欄と、IME の変換中の字の位置・書体（grid.Grid の部品。mixin）。"""
import tkinter as tk

from .. import ime, theme
from . import marks
from .cell_edit import CellEdit
from .textlayout import CELL_PADDING


class GridEditor:
    def _fit_ime(self, widget):
        """IME の変換中の字の書体と大きさを、セルの字（入力欄の字）とそろえる（そろえないと、変換中の字が大きく出る。
        2026-11-28 班長の指摘。ime.py は VA Document から写した）。"""
        if widget.winfo_exists() and self.sheet is not None:
            ime.set_composition_font(widget, self.mincho, self.sheet.font_size * self.zoom)

    def _place_caret(self):
        """字を入れる位置（キャレット）を、今のセルの左上に置く。IME（日本語入力）の変換中の字は、ここに出る（置かないと、
        表の外側に出る。2026-11-28 班長の指摘）。入力欄を開いているときは、入力欄が自分で置く。"""
        if self.editor is not None or self.sheet is None:
            return
        x0, y0, _, _ = self.cell_px(*self.cursor)
        x = round(x0 - self.body.canvasx(0) + CELL_PADDING * self.px_pt)
        y = round(y0 - self.body.canvasy(0) + 2)
        height = self._metrics(self.cell_font_px())[1]
        try:
            self.tk.call("tk", "caret", self.body, "-x", x, "-y", y, "-height", height)
        except tk.TclError:
            pass

    # ======================================================================
    # セルの中の入力欄
    # ======================================================================

    def begin_edit(self, initial=None):
        """今のセルの字を直す入力欄を出す。initial があれば、セルの字をそれに入れ替えて始める（字を打ったとき）。"""
        if self.editor is not None:
            return
        if self.pen:                        # 字を直し始めたら、蛍光ペンをやめる
            self.host.set_pen(False)
        r, c = self.cursor
        self.sel.set(self.cursor)
        self.redraw_selection()
        text = self.sheet.text(r, c) if initial is None else initial
        size = self.cell_font_px()
        ed = tk.Text(self.body, wrap="char", undo=True, font=self.font(size), relief="flat", borderwidth=0,
                     highlightthickness=2, highlightcolor=theme.ACCENT, highlightbackground=theme.ACCENT,
                     padx=2, pady=1)
        ed.insert("1.0", text)
        ed.edit_reset()
        ed.mark_set("insert", "end-1c")
        self.editor, self._edit_cell = ed, (r, c)
        self.cell_edit = CellEdit(ed, self.host.show_marks, self.font(size, bold=True))
        self._editor_window = self.body.create_window(0, 0, window=ed, anchor="nw")
        self._place_editor()
        ed.bind("<Return>", lambda e: (self.commit_edit(), self.select(self.sheet.step_row(r, 1), c), "break")[2])
        ed.bind("<KP_Enter>", lambda e: (self.commit_edit(), self.select(self.sheet.step_row(r, 1), c), "break")[2])
        for seq in ("<Shift-Return>", "<Shift-KP_Enter>", "<Alt-Return>"):     # セルの中の改行
            ed.bind(seq, lambda e: (self.cell_edit.new_line(), "break")[1])
        ed.bind("<Tab>", lambda e: (self.commit_edit(), self.select(r, c + 1), "break")[2])
        ed.bind("<Shift-Tab>", lambda e: (self.commit_edit(), self.select(r, c - 1), "break")[2])
        ed.bind("<Escape>", lambda e: (self.cancel_edit(), "break")[1])
        ed.bind("<FocusOut>", lambda e: self.after_idle(self._focus_left))
        ed.bind("<FocusIn>", lambda e: self.after_idle(lambda: self._fit_ime(ed)), add="+")
        self.host.editing_changed(True)
        ed.focus_set()

    def _place_editor(self):
        if self.editor is None:
            return
        r, c = self._edit_cell
        x0, y0, x1, y1 = self.cell_px(r, c)
        w = max(x1 - x0, 120 * self.scale)
        h = max(y1 - y0, self.font(self.cell_font_px()).metrics("linespace") * 2 + 8)
        self.body.coords(self._editor_window, x0, y0)
        self.body.itemconfigure(self._editor_window, width=w, height=h)

    def _focus_left(self):
        """入力欄から焦点が離れたら確定する（リボンのボタン・メニューに焦点が移ったときは、確定しない）。"""
        if self.editor is None:
            return
        focus = self.focus_get()
        if focus is None or focus is self.editor or str(focus).startswith(str(self.editor)):
            return
        self.commit_edit()

    def editor_text(self):
        return self.editor.get("1.0", "end-1c") if self.editor is not None else None

    def commit_edit(self):
        """入力欄の字をセルに入れる（変えていなければ、何もしない）。"""
        if self.editor is None:
            return
        ed, (r, c) = self.editor, self._edit_cell
        text = ed.get("1.0", "end-1c").rstrip("\n")
        if not self.host.show_marks() and not marks.split_lead(text).body:
            text = ""                       # 字をすべて消したセルに、見えない配置の記号を残さない
        self._close_editor()
        if text != self.sheet.text(r, c):
            self.host.set_cell_text(r, c, text)
        self.body.focus_set()

    def cancel_edit(self):
        if self.editor is None:
            return
        self._close_editor()
        self.body.focus_set()

    def _close_editor(self):
        ed = self.editor
        self.editor, self._edit_cell, self.cell_edit = None, None, None
        self.body.delete(self._editor_window)
        ed.destroy()
        self.host.editing_changed(False)
        self.redraw()
