"""シートの操作：今のシートの切り替え、追加・名前の変更・移動・削除、シートの種類による画面の切り替え（Ver500）。

メインの画面（app.MainWindow）の部品（mixin）。シートの並びは session（sheets.DocSheet）が持つ。

・編集の欄（self._editor_frame）には、テキストの入力欄（tk.Text。シートごとに1つ）か、テーブルの欄（table.pane.TablePane。1つを
  使い回す）のどちらかを出す。self.text は、今の（テーブルのシートなら、最後に出した）テキストの入力欄。
・テキストの入力欄と、その画面の状態（EDITOR_STATE）は、シートごとに持ち、切り替えるときに入れ替える。Ctrl+Z の記録も、
  シートごとになる。入力欄は、そのシートを初めて出すときに作る。
・シートを離れている間に仮名化した語の一覧が変わったら、戻ったときに、そのシートの Ctrl+Z の記録を消す（前の一覧のときの
  記号・語に戻すと、記号の元の語が分からなくなるため）。
"""
from tkinter import messagebox

from . import APP_NAME
from .doctypes import TABLE_SHEET, TEXT_SHEET
from .table.sheet import validate_name
from .table.dialogs import NameDialog

# シートごとに入れ替える、テキストの入力欄と、その画面の状態
EDITOR_STATE = ("text", "_editor_box", "editor_menu", "_undo_steps", "_redo_steps", "_current_line_at", "_pen", "_views",
                "_view_lines", "formatted", "_margin_tags", "_number_labels")


class SheetMixin:
    """シートの操作（MainWindow に混ぜて使う）。"""

    def _init_sheets(self):
        """部品を組み立てる前に呼ぶ。"""
        self._editors = {}              # 出していないテキストのシートの入力欄（シート番号 → EDITOR_STATE の値）
        self._editor_number = None      # self.text がどのシートのものか（まだ決まっていなければ None）
        self._left = {}                 # 離れたシートの、離れたときの（仮名化した語, 見た目に関わる設定）
        self._shown_kind = None         # 画面を合わせてあるシートの種類
        self._preview_stale = True      # プレビューの PDF が、今の文書のものでないか

    # ---------- 今のシートの種類 ----------

    def table_active(self):
        """今のシートがテーブルか。"""
        return self.session.sheet.kind == TABLE_SHEET

    def dispatch(self, name, *args):
        """今のシートの編集の欄の操作 name を呼ぶ（テキストとテーブルで、同じ名前の処理を持つもの）。"""
        return getattr(self.table_pane if self.table_active() else self, name)(*args)

    def commit_cell(self):
        """テーブルのセルの入力中の字を決める（保存・印刷など、文書の全体を使う操作の前に呼ぶ）。"""
        if self.table_active():
            self.table_pane.grid.commit_edit()

    def focus_editor(self):
        """キーボードの焦点を、今のシートの編集の欄に移す。"""
        if self.table_active():
            self.table_pane.focus_editor()
        else:
            self.text.focus_set()

    # ---------- 切り替え ----------

    def show_sheet(self, index):
        """index 番目のシートを出す（前に出したときの、カーソル・選んでいた所に戻す）。"""
        if index == self.session.current:
            return
        self._leave_sheet()
        self.session.current = index
        self._enter_sheet()
        self.status.configure(text="")          # 前のシートでの操作の知らせは消す

    def _leave_sheet(self):
        s = self.session.sheet
        if self._open_find() is not None:
            self.dispatch("clear_found")
        if self.table_active():
            self.table_pane.leave()
        else:
            self.set_pen(False)
            self._tokenize_editor()
            self.session.put_text(self.real_text())
            self._cancel_editor_jobs()
        self._left[s.number] = (self._words(), self._view_key())

    def _enter_sheet(self):
        s = self.session.sheet
        left = self._left.pop(s.number, None)
        changed_words = left is not None and left[0] != self._words()
        redraw = left is None or left[1] != self._view_key()
        if self.table_active():
            if changed_words:
                self.table_pane.clear_history(s.number)
            self.table_pane.show()
        else:
            self._use_editor(s.number)
            if changed_words or self.raw_text() != s.text:
                self._fill_editor(s.text)
                redraw = True
        self._show_kind()
        if self._preview_stale or self._refresh_job is not None:
            self.refresh()
        else:
            if redraw and not self.table_active():
                self._highlight()
                self._apply_marks_view()
            self._layout_pages(keep=False)
            self._refresh_navigation()
        self._update_title()
        if not self.table_active():
            self._show_current_line(force=True)
            self._show_caret()
        if (d := self._open_find()) is not None:
            d.mark_all()

    def _words(self):
        return {(e.word, e.token) for e in self.session.dictionary.entries.values()}

    def _view_key(self):
        """テキストの入力欄の見た目に関わる設定（離れている間に変わったら、色付けと番号を当て直す）。"""
        s, cfg = self.session.settings, self.cfg
        start = getattr(self.session.sheet.made, "start", None)      # 見出しの番号の始まり（見出し番号連続）
        return (start, cfg.show_marks, s.doc_type, s.page_number, s.one_width, cfg.editor_font_family, cfg.editor_font_size,
                cfg.editor_line_spacing_pt)

    def _show_kind(self):
        """今のシートの編集の欄を出し、種類が変わったら、リボン・欄の上の段を合わせる。"""
        table = self.table_active()
        focused = str(self.focus_get() or "").startswith(str(self._editor_frame))
        shown, hidden = (self.table_pane, self._editor_box) if table else (self._editor_box, self.table_pane)
        hidden.pack_forget()
        if not shown.winfo_manager():
            shown.pack(fill="both", expand=True)
        if focused:
            self.focus_editor()         # 隠した欄に、打った字が入らないように
        kind = self.session.sheet.kind
        if kind == self._shown_kind:
            return
        self._shown_kind = kind
        for w in (self.line_numbers_check, self.one_width_check):
            w.grid_remove() if table else w.grid()
        self.table_pane.show_layout_parts(table)
        for w in (self.zoom_box, self.zoom_label):
            w.pack_forget()
        if table:
            self.zoom_box.pack(side="right", pady=(0, 4), before=self.marks_switch)
            self.zoom_label.pack(side="right", before=self.marks_switch)
        self.ribbon.show_kind(kind)
        self._align_ribbon_heights()

    # ---------- テキストの入力欄（シートごと） ----------

    def _use_editor(self, number):
        """シート number の入力欄を self.text にする（なければ作る）。"""
        if number == self._editor_number:
            return
        if self._editor_number is not None:
            self._editors[self._editor_number] = {name: self.__dict__[name] for name in EDITOR_STATE}
            self._editor_box.pack_forget()
            if number in self._editors:
                self.__dict__.update(self._editors.pop(number))
            else:
                self._new_editor()
        self._editor_number = number

    def _fill_editor(self, text):
        """入力欄の字を text（記号入り）に入れ替え、Ctrl+Z の記録を消す。"""
        loading, self._loading = self._loading, True
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.edit_reset()
        self._undo_steps, self._redo_steps = [], []     # Ctrl+Z で戻せる仮名化の登録・解除（ai_ops.on_undo）
        self.text.edit_modified(False)
        self._loading = loading

    def _cancel_editor_jobs(self):
        for name in ("_current_line_job", "_caret_job"):
            if self.__dict__.get(name) is not None:
                self.after_cancel(self.__dict__[name])
            self.__dict__[name] = None

    def _drop_editor(self, number):
        """シート number（今のシートではないもの）の入力欄を捨てる。"""
        state = self._editors.pop(number, None)
        if state is not None:
            state["_editor_box"].destroy()
        elif number == self._editor_number:
            self._editor_number = None

    def _reset_sheets(self):
        """文書を入れ替えたとき：入力欄を1つだけ残し、シートごとの記録を消して、今のシートを出す用意をする。"""
        if (d := self._open_find()) is not None:
            d.close()
        self._cancel_editor_jobs()
        for number in list(self._editors):
            self._drop_editor(number)
        self._left = {}
        self._editor_number = None
        self._preview_stale = True
        self.table_pane.clear_history()
        if self.table_active():
            self._fill_editor("")
            self.table_pane.show()
        else:
            self._use_editor(self.session.sheet.number)

    # ---------- 追加・名前・移動・削除 ----------

    def on_add_sheet(self, kind):
        """［シートを追加］：今のシートの次に、新しいシート（テキスト・テーブル）を入れて出す。"""
        self._leave_sheet()
        s = self.session.add_sheet(kind)
        self._after_sheets_changed()
        self.focus_editor()
        self.status.configure(text=f"シート「{s.name}」を追加しました。名前は、ナビゲーションでダブルクリックすると変えられます。")

    def _after_sheets_changed(self):
        """シートの並びを変えた後（今のシートが替わったとき）。"""
        self._preview_stale = True
        self._enter_sheet()

    def on_rename_sheet(self, index=None):
        """シートの名前を変える。名前の中の仮名化した語は、構文ファイルには記号で書く。"""
        index = self.session.current if index is None else index
        s = self.session.sheets[index]
        others = [self.session.sheet_name(x) for x in self.session.sheets if x is not s]
        name = NameDialog(self, "シートの名前の変更", self.session.sheet_name(s), lambda n: validate_name(n, others)).result
        if name is None:
            return
        self.session.rename_sheet(index, name)
        self._preview_stale = True              # ほかのシートの目次に、名前が載る
        self.refresh()
        self._update_title()

    def on_move_sheet(self, index, step):
        """シートを、1つ上（step=-1）・1つ下（step=1）へ動かす。"""
        if not 0 <= index + step < len(self.session.sheets):
            return
        self.commit_cell()
        self.session.move_sheet(index, index + step)
        self._preview_stale = True
        self.refresh()
        self._update_title()

    def on_delete_sheet(self, index):
        """シートを削除する（中身があれば確かめる）。［削除したシートを戻す］で戻せる。"""
        if len(self.session.sheets) == 1:
            messagebox.showinfo(APP_NAME, "シートは1つ以上要るので、削除できません。", parent=self)
            return
        self._leave_sheet()
        s = self.session.sheets[index]
        if s.has_content() and not messagebox.askyesno(
                APP_NAME, f"シート「{self.session.sheet_name(s)}」を削除しますか？\n（文書を閉じるまでは、右クリックの"
                          "［削除したシートを戻す］で戻せます）", parent=self):
            self._enter_sheet()
            return
        self.session.remove_sheet(index)
        if s.kind == TEXT_SHEET:
            self._drop_editor(s.number)
        self._left.pop(s.number, None)
        self.table_pane.clear_history(s.number)
        self._after_sheets_changed()
        self.status.configure(text=f"シート「{self.session.sheet_name(s)}」を削除しました。")

    def on_restore_sheet(self):
        """最後に削除したシートを、元の位置に戻して出す。"""
        if not self.session.deleted:
            return
        self._leave_sheet()
        s = self.session.restore_sheet()
        self._after_sheets_changed()
        self.status.configure(text=f"シート「{self.session.sheet_name(s)}」を戻しました。")
