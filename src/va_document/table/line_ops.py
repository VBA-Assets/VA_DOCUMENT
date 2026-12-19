"""罫線・斜線・コネクタ（家系図の線）の操作（table_ops.py から分けた。2026-12-06 班長指示）。メインの画面（app.MainWindow）の
部品（mixin）。表を変える操作は、ほかの表の操作と同じく begin_change → 変える → changed の順にする。

・罫線は、［罫線］のメニュー（sheet_lines.BORDER_COMMANDS。Excel と同じ項目）で引く。線の種類は項目で決まる。
・斜線は、［罫線］のメニューの最後の［右下がり斜線］［右上がり斜線］で、範囲の全体の対角に引く（Sheet.toggle_diagonals）。
・コネクタは、VAコネクトと同じく、始点の範囲を選び、Ctrl を押しながら終点の範囲を選んで、［右へ引く］［下へ引く］で引く。
・Delete で線を消す処理は、ほかのセルの消し方と同じ所（table_ops.on_delete）にある。
"""
from tkinter import messagebox

from . import APP_NAME
from .sheet import Sheet
from .cells import range_address
from .sheet_lines import BORDER_COMMAND, BORDER_NONE, Connector, check_connector


class LineMixin:

    # ---------- 罫線 ----------

    def on_border(self, command):
        """［罫線］のメニューの項目（sheet_lines.BORDER_COMMANDS の名前。「下罫線」など）で、罫線を引く・消す。線の種類は項目で決まる
        （Excel と同じ。コネクタの［線の種類］は使わない。2026-11-28 班長指示）。Ctrl で離れた範囲を足していれば、範囲ごとに
        引く（外枠なら、範囲ごとの外枠。Excel と同じ）。［枠なし］は斜線も消す（Excel の［枠なし］が斜線も消すのと同じ）。
        斜線の項目（引き方が斜線の向きの組）は on_diagonal に渡す。"""
        self.grid.commit_edit()
        _, _, mode, kind, _ = BORDER_COMMAND[command]
        if isinstance(mode, tuple):
            self.on_diagonal(command, mode)
            return
        self.win.remember(f"罫線「{command}」", self.on_border, command)
        s = self.current_sheet
        before = (dict(s.hlines), dict(s.vlines), list(s.diagonals))
        trial = Sheet(col_widths=list(s.col_widths), row_heights=list(s.row_heights), hlines=dict(s.hlines),
                      vlines=dict(s.vlines), diagonals=list(s.diagonals))
        for r1, c1, r2, c2 in self.grid.ranges():
            trial.set_borders(r1, c1, r2, c2, mode, kind)
        if (trial.hlines, trial.vlines, trial.diagonals) == before:
            return
        self.begin_change()
        s.hlines, s.vlines, s.diagonals = trial.hlines, trial.vlines, trial.diagonals
        self.changed(f"{command}を引きました。" if mode != BORDER_NONE else "罫線を消しました。")

    def on_line_kind(self, event=None):
        """コネクタの［線の種類］を選んだとき：コネクタを選んでいれば、その線の種類を変える。"""
        g = self.grid
        if g.connector is not None:
            k = self.current_sheet.connectors[g.connector]
            if k.kind != self.line_kind.get():
                self.begin_change()
                k.kind = self.line_kind.get()
                self.changed()
            self.win.remember(f"線の種類「{k.kind}」", self._repeat_choice, self.line_kind, k.kind, self.on_line_kind)
        self.grid.body.focus_set()

    # ---------- コネクタ（家系図の線。VAコネクトと同じ引き方） ----------

    def on_connect(self, direction):
        self.grid.commit_edit()
        if self.filtered_refuse("線を引くことは"):
            return
        g = self.grid
        ends = g.connector_ends()
        if ends is None:
            messagebox.showinfo(APP_NAME, "始点と終点のセルを選択してください。\n"
                                "始点のセル（範囲）を選び、Ctrl キーを押しながら終点のセル（範囲）を選んでから押します。",
                                parent=self)
            return
        start, end = ends
        why = check_connector(direction, start, end)
        if why:
            messagebox.showinfo(APP_NAME, why, parent=self)
            return
        k = Connector.between(start, end, direction, bool(self.from_center_var.get()), bool(self.corner_var.get()),
                              self.line_kind.get(), cross=bool(self.cross_var.get()))
        s = self.current_sheet
        self.begin_change()
        s.connectors.append(k)
        self.cross_var.set(False)       # ［×を付ける］は、引いた線だけに効かせ、毎回外す（2026-12-05 班長指示）
        g.sel.select_connector(len(s.connectors) - 1)
        self.changed(f"{range_address(*start)} から {range_address(*end)} へ線を引きました（Delete で削除できます）。")
        self.win.remember(f"{direction}引く線", self.on_connect, direction)    # 引き方は、そのときのリボンの選び方による

    # ---------- 斜線（2026-12-05 班長指示） ----------

    def on_diagonal(self, command, ways, release=None):
        """［罫線］のメニューの［右下がり斜線］［右上がり斜線］：選んだ範囲（Ctrl で足した範囲も、範囲ごと）の全体の
        対角に斜線を引く（家系図で亡くなった人の箱。2026-12-05 班長指示）。選んだ範囲にその斜線があれば、引かずに消す
        （同じ項目で消せるように。Sheet.toggle_diagonals。release は、その remove）。"""
        self.grid.commit_edit()
        if self.filtered_refuse("斜線を引くことは"):
            return
        s = self.current_sheet
        before = set(s.diagonals)
        self.begin_change()
        drawn = s.toggle_diagonals(self.grid.ranges(), ways, release)
        self.win.remember_toggle(f"罫線「{command}」", not drawn, self.on_diagonal, command, ways)
        if set(s.diagonals) == before:      # F4 で、ないものを消す・あるものを引くとき
            self.drop_change()
            return
        self.changed(f"［{command}］を引きました（もう一度選ぶと消せます）。" if drawn else f"［{command}］を消しました。")
