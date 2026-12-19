"""書式の操作（「書式」の［太字］［傍点］［均等割付］・配置・［インデント］と、［蛍光ペン］。table_ops.py から分けた。2026-12-13 の
リファクタリング）。メインの画面（app.MainWindow）の部品（mixin）。

書式は、セルの字の記号（marks.py。VA Document と同じ記号）で持つ。セルの入力欄を出しているときは、欄の字を変え（_edit_marks）、
そうでなければ、選んだセルの字を変える（_apply_to_cells。begin_change → 変える → changed の順）。
"""
from . import marks


class FormatMixin:

    def _apply_to_cells(self, func, status=None, cells=None):
        """選んだセル（cells があれば、そのセル）のうち、字のあるものの字を func(字) にする。"""
        s = self.current_sheet
        cells = [k for k in (self.grid.selected_cells() if cells is None else cells) if s.text(*k)]
        new = {k: func(s.text(*k)) for k in cells}
        if all(new[k] == s.text(*k) for k in cells):
            return False
        self.begin_change()
        for k, t in new.items():
            s.set_text(*k, t)
        self.changed(status)
        return True

    def _edit_marks(self, whole, part=None):
        """セルの入力欄を出しているとき、欄の字の記号を変え、変えた後の字を返す（出していなければ None）。字を選んでいて、part が
        あれば、その所だけを part(字, 始め, 終わり) → (字, 始め, 終わり) で変える。そうでなければ、字の全体を whole(字) で変える。"""
        ed = self.grid.editor
        if ed is None:
            return None
        text = self.grid.editor_text()
        if part and ed.tag_ranges("sel"):
            new, a, b = part(text, *(len(ed.get("1.0", k)) for k in ("sel.first", "sel.last")))
        else:
            new = whole(text)
            a, b = 0 if part else len(new), len(new)
        _set_editor(ed, new, a, b)
        self.grid.cell_edit.settle()
        return new

    def _toggle_marks(self, label, mark, whole, part, again, *args, release=None):
        """字を囲む記号を付ける・外す（入力欄で字を選んでいれば part、そうでなければ whole。_edit_marks と同じ）。付けたか外したかを、
        今のセル（変わらなければ、最初に変わったセル）の字の長さで見て、F4 で again(*args, release=…) を呼べるように覚える。
        ［書式付き］で字を選んでいるときは、見える字で決める（cell_edit）。字が変わったかを返す。"""
        cell = self.grid.cell_edit
        if cell is not None and not self.show_marks() and cell.selection():
            before = self.grid.editor_text()
            done = cell.toggle(mark, release)
            self.win.remember_toggle(label, done, again, *args)
            return self.grid.editor_text() != before

        def texts():
            if self.grid.editor is not None:
                return [self.grid.editor_text()]
            return [self.current_sheet.text(*k) for k in [self.grid.cursor] + self.grid.selected_cells()]
        before = texts()
        if self._edit_marks(whole, part) is None:
            self._apply_to_cells(whole)
        release = next((len(new) < len(old) for old, new in zip(before, texts()) if new != old), None)
        self.win.remember_toggle(label, release, again, *args)
        return release is not None

    WRAP_LABELS = {"**": "太字", "*": "傍点", "==": "蛍光ペン"}

    def on_wrap(self, mark, release=None):
        """［太字］［傍点］［蛍光ペン］。入力欄で字を選んでいれば、その字を囲む。そうでなければ、選んだセルの字全体を囲む。release が
        あれば、付け外しを切り替えず、真なら外すだけ、偽なら囲むだけにする（F4 で直前の設定を繰り返すとき。on_distribute・
        on_indent も同じ）。字が変わったかを返す。"""
        return self._toggle_marks(self.WRAP_LABELS[mark], mark, lambda t: marks.toggle_wrap(t, mark, release),
                                  lambda t, a, b: marks.wrap_selection(t, a, b, mark, release), self.on_wrap, mark,
                                  release=release)

    def on_highlight(self):
        """［蛍光ペン］（Ctrl+Alt+H）。Word と同じく、字を選んでいれば（入力欄で選んだ字、または2つ以上のセル）、すぐ付ける。
        選んでいなければ（セル1つだけ）、蛍光ペンの状態にし、その後にマウスで選んだ範囲の字に付ける（2026-11-30 班長指示
        「ボタンを押してから範囲を選ぶ」）。蛍光ペンの状態は、もう一度押すか、Esc を押すか、字を直し始めるとやめる。"""
        if self.grid.pen:
            self.set_pen(False)
            return
        ed = self.grid.editor
        if (ed.tag_ranges("sel") if ed is not None else len(self.grid.selected_cells()) > 1):
            self.on_wrap("==")
            return
        self.grid.commit_edit()
        self.set_pen(True)

    def set_pen(self, on):
        self.grid.set_pen(on)
        self.highlight_button.state(["pressed"] if on else ["!pressed"])
        self.status.configure(text="蛍光ペン：選んだ範囲の字に付けます（付いていれば外します）。やめるときは、もう一度［蛍光ペン］を"
                                   "押すか、Esc を押してください。" if on else "")

    def on_pen_stroke(self):
        """蛍光ペンの状態で、マウスで範囲を選び終えたとき。"""
        if not self.on_wrap("=="):
            self.status.configure(text="蛍光ペン：字のあるセルを選んでください。やめるときは、もう一度［蛍光ペン］を押すか、"
                                       "Esc を押してください。")

    def on_distribute(self, release=None):
        """［均等割付］。効かせる字は、on_wrap と同じ。"""
        self._toggle_marks("均等割付", "[", lambda t: marks.toggle_distribute(t, release),
                           lambda t, a, b: marks.distribute_selection(t, a, b, release), self.on_distribute, release=release)

    def lead_cells(self):
        """配置・インデントの記号を持つセル：選んだセルと、選んだ範囲にかかる図の、記号のあるセル（範囲の左上）。"""
        s, g = self.current_sheet, self.grid
        cells = g.selected_cells()
        have = set(cells)
        return cells + [d[:2] for d in s.images_in(g.ranges()) if d[:2] not in have]

    def _apply_lead(self, func, name):
        """選んだセルの行頭の記号を func(字) で変える（配置・インデント）。字も図もないセルには付けない：行・列・表の全体を選んで
        変えると、空のセルのすべてに記号が入ったため（2026-12-13 班長指摘）。前に付いた、空のセルの記号は外す。"""
        s, cells = self.current_sheet, self.lead_cells()
        if not any(marks.split_lead(s.text(*k)).body for k in cells):
            self.status.configure(text=f"{name}：字か図のあるセルを選んでください。")
        self._apply_to_cells(lambda t: func(t) if marks.split_lead(t).body else "", cells=cells)

    def on_align(self, mark, field="align"):
        """「書式」の左右の配置（field が "align"。左・中央・右）と上下の配置（"valign"。上・中央・下）の一覧：セルの字の先頭の配置の
        記号を付け替える（既定の左・上は、記号を外す）。図にも効く（pdfimages.placements。2026-12-13 班長指摘）。"""
        change = lambda t: marks.set_align(t, field, mark)
        new = self._edit_marks(change)
        if new is None:
            self._apply_lead(change, "配置")
        self._show_alignment(new)           # 変えるセルがなかったときは、一覧を今のセルの配置に戻す
        name = next(label for label, m, _ in (self.ALIGNS if field == "align" else self.VALIGNS) if m == mark)
        self.win.remember(f"{'左右' if field == 'align' else '上下'}の配置「{name}」", self.on_align, mark, field)

    def on_indent(self, release=None):
        """［インデント］：付ける。選んだセルのすべてに付いていれば外す。"""
        new = self._edit_marks(lambda t: marks.toggle_indent(t, release))
        if new is not None:
            self.win.remember_toggle("インデント", not marks.split_lead(new).indent, self.on_indent)
            return
        s = self.current_sheet
        texts = [t for t in (s.text(*k) for k in self.lead_cells()) if marks.plain(t)]
        remove = all(marks.split_lead(t).indent for t in texts) if release is None else release
        indent = 0 if remove else 1             # 図だけのセルには、インデントを付けない（図は動かない）
        self._apply_lead(lambda t: marks.join_lead(marks.split_lead(t), indent=indent if marks.plain(t) else 0), "インデント")
        self.win.remember_toggle("インデント", remove if texts else None, self.on_indent)


def _set_editor(ed, text, a, b):
    """入力欄の字を入れ替え、a〜b 字目を選ぶ（同じなら、カーソルだけを置く）。"""
    ed.delete("1.0", "end")
    ed.insert("1.0", text)
    ed.tag_remove("sel", "1.0", "end")
    if a != b:
        ed.tag_add("sel", f"1.0+{a}c", f"1.0+{b}c")
    ed.mark_set("insert", f"1.0+{b}c")
    ed.focus_set()
