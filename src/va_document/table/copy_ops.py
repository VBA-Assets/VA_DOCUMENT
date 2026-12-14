"""コピー・切り取り・貼り付けと、上・左のセルのコピー（table_ops.py から分けた。2026-12-13 のリファクタリング）。メインの画面
（app.MainWindow）の部品（mixin）。

・クリップボードには、タブ区切りの字を置く（Excel のセルのコピーと同じ形）。コピーと貼り付けで運ぶのは、字（記号も）だけ。
・切り取りは、貼り付けるまで表を変えない（grid.cut に覚える）。貼り付けると、罫線・線・図も一緒に移す（sheet.Sheet.move_range）。
・クリップボードを読む所と、何を先に見るかの決まりは clipboard.py。画像の貼り付けは image_ops.paste_picture。
"""
import re
from tkinter import messagebox

from .. import clipboard
from . import APP_NAME
from .sheet import MAX_COLS, MAX_ROWS


class CopyMixin:

    def _focus_is_text(self):
        w = self.focus_get()
        return w is not None and w.winfo_class() in ("Text", "TEntry", "Entry", "TSpinbox", "TCombobox")

    def on_copy_cells(self, cut=False):
        """Ctrl+C・Ctrl+X：選んだ範囲の字を、クリップボードに置く。切り取りは、Excel と同じく、貼り付けるまで元の所に残し、
        破線の枠で示す（_move_cells。2026-12-13 班長指示。それまでは、切り取ると字だけがすぐ消え、罫線・線は残った）。"""
        if self._focus_is_text():
            return False
        if not self.single_range("切り取り" if cut else "コピー") or cut and self.filtered_refuse("切り取ることは"):
            return True
        s = self.current_sheet
        r1, c1, r2, c2 = self.grid.selection()
        data = "".join("\t".join(_tsv_cell(s.text(r, c)) for c in range(c1, c2 + 1)) + "\r\n" for r in s.shown_rows(r1, r2))
        self.clipboard_clear()
        self.clipboard_append(data)
        self.grid.cut = (s, (r1, c1, r2, c2), data) if cut else None
        self.grid.redraw_selection()
        self.status.configure(text="切り取りました。移す先の左上のセルを選んで、貼り付けてください（字・罫線・線・図が一緒に移ります。"
                                   "やめるときは Esc）。" if cut else "コピーしました（仮名化した語は、記号のままです）。")
        return True

    def _move_cells(self, source, box):
        """切り取った範囲を、今のシートの選んだセルを左上とする所へ移す（sheet.Sheet.move_range）。"""
        s = self.current_sheet
        r0, c0 = self.grid.selection()[:2]
        if source is s and (r0, c0) == box[:2]:
            self.grid.cut = None
            self.grid.redraw_selection()
            return
        if self.filtered_refuse("移すことは"):
            return
        if source.hidden:                   # 切り取った後に、元のシートをフィルタで隠した
            messagebox.showinfo(APP_NAME, "元のシートで、フィルタが行を隠しているので、移すことはできません。"
                                "フィルタを解除してから、もう一度お試しください。", parent=self)
            return
        r2, c2 = r0 + box[2] - box[0], c0 + box[3] - box[1]
        if r2 >= MAX_ROWS or c2 >= MAX_COLS:
            messagebox.showinfo(APP_NAME, f"1つのシートは {MAX_ROWS} 行・{MAX_COLS} 列までなので、ここには入りません。", parent=self)
            return
        self.begin_change()
        if source is not s:
            self.note_other_sheet(source)
        s.grow(r2 + 1, c2 + 1)
        lost, turned = source.move_range(box, s, r0, c0)
        self.clipboard_clear()              # 移すのは1回だけ（Excel と同じ）
        self.grid.sel.set((r0, c0), (r2, c2))
        notes = [f"別のシートのセルとつないでいた線 {lost} 本は、消しました。"] if lost else []
        if source is not s:
            notes.append("元のシートのセルは、そのシートで Ctrl+Z を押すと戻ります。")
        notes += [f"線 {turned} 本は、始点と終点の位置が向きに合わなくなりました。引き直してください。"] if turned else []
        self.changed("移しました（Ctrl+Z で戻せます）。" + "".join(notes))

    def on_paste_cells(self):
        """Ctrl+V：クリップボードの字（Excel のセルのコピーと同じタブ区切り）を貼る。エクスプローラーでコピーしたファイル・字が
        なく画像があるときは、選んだ範囲に図として入れる（何を先に見るかは clipboard.peek）。切り取った範囲があれば、罫線・線ごと
        移す（_move_cells。その後にほかのものをコピーしていれば、ふつうに貼る）。"""
        if self._focus_is_text():
            return False
        content = clipboard.peek(self)      # 何を先に見るかの決まりは clipboard.py
        if content.kind == clipboard.FILES:
            self.paste_picture(files=True)  # パスは字として貼らない。画像のファイルなら図として入れる
            return True
        if content.kind != clipboard.TEXT:
            self.paste_picture()
            return True
        cut, rows = self.grid.cut, parse_tsv(content.text)
        if cut is not None and parse_tsv(cut[2]) == rows and any(x.table is cut[0] for x in self.session.sheets):
            self._move_cells(*cut[:2])
            return True
        s = self.current_sheet
        r0, c0 = self.grid.selection()[:2]
        # 絞り込んでいるときは、見えている行に順に貼る（隠れた行は変えない）
        targets = s.shown_rows(r0)[:len(rows)]
        targets += range(s.rows, s.rows + len(rows) - len(targets))     # 足りない分は、下に行を足す
        last_c = c0 + max(len(row) for row in rows) - 1
        self.begin_change()
        s.grow(targets[-1] + 1, last_c + 1)
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                if targets[i] < s.rows and c0 + j < s.cols:
                    s.set_text(targets[i], c0 + j, self.session.dictionary.pseudonymize(text))
        self.grid.sel.set((r0, c0), (min(targets[-1], s.rows - 1), min(last_c, s.cols - 1)))
        self.changed("貼り付けました（仮名化した語は、記号にしました）。")
        return True

    def on_fill(self, axis):
        """Ctrl+D（axis="row"）は上のセル、Ctrl+R（"col"）は左のセルを、選んだセルにコピーする（2026-12-13 班長指示。Excel と同じ）。
        2行（列）以上の範囲では、範囲のいちばん上の行（左の列）を、残りの行（列）にコピーする。字（記号も）と折り返しを写し、
        罫線は写さない（貼り付け・並べ替えと同じ）。隠れた行は、写す元にも先にもしない。"""
        s = self.current_sheet
        pairs = []
        for r1, c1, r2, c2 in self.grid.sel.ranges():
            rows, cols = s.shown_rows(r1, r2), list(range(c1, c2 + 1))
            if axis == "row":
                if len(rows) == 1:
                    rows = [s.step_row(r1, -1)] + rows
                pairs += [((rows[0], c), (r, c)) for r in rows[1:] for c in cols]
            else:
                if len(cols) == 1:
                    cols = [max(c1 - 1, 0)] + cols
                pairs += [((r, cols[0]), (r, c)) for r in rows for c in cols[1:]]
        side = "上" if axis == "row" else "左"
        pairs = [(a, b) for a, b in pairs if a != b]
        if not pairs:
            self.status.configure(text=f"{side}にセルがないので、コピーしませんでした。")
            return
        self.begin_change()
        for source, target in pairs:
            s.set_text(*target, s.text(*source))
            (s.wrap.add if source in s.wrap else s.wrap.discard)(target)
        self.changed(f"{side}のセルをコピーしました。")


def _tsv_cell(text):
    if any(ch in text for ch in '\t\n"'):
        return '"' + text.replace('"', '""') + '"'
    return text


def parse_tsv(data):
    """タブ区切りの字（Excel のセルのコピー）を、行と列の並びにする。" で囲んだ字の中の改行・タブはセルの字とする。"""
    data = data.replace("\r\n", "\n").replace("\r", "\n")
    if data.endswith("\n"):
        data = data[:-1]
    rows, row, cell, i, quoted = [], [], [], 0, False
    while i < len(data):
        ch = data[i]
        if quoted:
            if ch == '"' and i + 1 < len(data) and data[i + 1] == '"':
                cell.append('"')
                i += 2
                continue
            if ch == '"':
                quoted = False
            else:
                cell.append(ch)
        elif ch == '"' and not cell:
            quoted = True
        elif ch == "\t":
            row.append("".join(cell))
            cell = []
        elif ch == "\n":
            row.append("".join(cell))
            rows.append(row)
            row, cell = [], []
        else:
            cell.append(ch)
        i += 1
    row.append("".join(cell))
    rows.append(row)
    return [[re.sub(r"[\x00-\x08\x0b-\x1f]", "", t) for t in r] for r in rows]
