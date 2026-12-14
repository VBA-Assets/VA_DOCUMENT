"""フィルタと並べ替えの操作（見出しの行の▼。2026-11-29 班長指示。table_ops.py から分けた。2026-12-13 のリファクタリング）。
メインの画面（app.MainWindow）の部品（mixin）。考え方と計算は filtering.py。
"""
from tkinter import messagebox

from . import APP_NAME, filtering
from .cells import col_name
from .dialogs import FilterDialog


class FilterMixin:

    def on_filter_button(self, col):
        """見出しの行の▼を押した：並べ替えるか、フィルタを掛ける。"""
        self.grid.commit_edit()
        s = self.current_sheet
        a = filtering.area(s)
        if a is None or col not in a.cols:
            return
        if filtering.blocking_lines(s, a):
            messagebox.showinfo(APP_NAME, "見出しの行より下に線（コネクタ）・斜線・図があるため、並べ替えとフィルタはできません"
                                "（行を動かすと、線・斜線・図の位置がずれるため）。", parent=self)
            return
        values = filtering.values(s, a, col, self._real)
        checked = set(values) & s.filters[col] if col in s.filters else set(values)
        name = filtering.shown(s.text(a.head, col)) or f"{col_name(col)} 列"
        result = FilterDialog(self, name, values, checked).result
        if result is None:
            return
        kind, chosen = result
        if kind in ("asc", "desc"):
            self.sort_column(col, kind == "desc")
            return
        filters = dict(s.filters)
        if kind == "clear":
            filters.pop(col, None)
        else:
            filters[col] = set(chosen)
        if filters == s.filters:
            return
        self._set_filters(filters, a)

    def _set_filters(self, filters, a):
        s = self.current_sheet          # フィルタは画面だけのもの（PDF・構文ファイル・Ctrl+Z の記録には入れない）
        s.filters = filters
        if filters:
            filtering.apply(s)
        else:
            filtering.clear(s)
        self._filter_changed(a)

    def _filter_changed(self, a):
        """フィルタを変えた後：表を描き直し、何行を出しているかを知らせる。"""
        s, g = self.current_sheet, self.grid
        r, c = g.cursor
        if r in s.hidden and a is not None:
            r = a.head
        g.sel.set((r, c))
        if s.filters:
            message = (f"{len(a.rows)} 行のうち {len(a.rows) - len(s.hidden)} 行を見せています（画面だけです。PDF には、すべての行が"
                       "出ます）。")
        else:
            message = "フィルタを解除して、すべての行を出しました。"
        g.redraw()
        self._show_cell_info()
        self.status.configure(text=message)
        g.see(r, c)

    def _real(self, text):
        """記号を実名に戻した字（並びの順は、実名で決める。filtering.py）。"""
        return self.session.dictionary.restore(text)[0]

    def sort_column(self, col, descending):
        """col 列の順に、データの行を並べ替える（Ctrl+Z で戻せる）。"""
        s = self.current_sheet
        a = filtering.area(s)
        self.begin_change()
        self._fit_from = None       # 行の高さは、行と一緒に動かす
        if not filtering.sort(s, a, col, descending, self._real):
            self.drop_change()
            self.status.configure(text="並びは変わりません。")
            return
        self.grid.changed_marks = set()
        filtering.apply(s)
        self.changed(f"{len(a.rows)} 行を{'降順' if descending else '昇順'}に並べ替えました（Ctrl+Z で元に戻せます）。")

    def filtered_refuse(self, what):
        """フィルタで行を隠している間は、隠れた行も変わってしまう操作を断る。断ったら True。"""
        if not self.current_sheet.hidden:
            return False
        messagebox.showinfo(APP_NAME, f"フィルタで行を隠している間は、{what}できません。じょうごの形の▼を押して、"
                            "［この列のフィルタを解除］してから、もう一度お試しください。", parent=self)
        return True
