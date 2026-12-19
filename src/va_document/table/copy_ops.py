"""コピー・切り取り・貼り付けと、上・左のセルのコピー（table_ops.py から分けた。2026-12-13 のリファクタリング）。メインの画面
（app.MainWindow）の部品（mixin）。

・クリップボードには、タブ区切りの字を置く（Excel のセルのコピーと同じ形）。罫線・斜線・コネクタ・折り返しは、クリップボードに
  置かず、メモリに覚える（_copied）。Ctrl+V では、クリップボードがコピーしたときのままなら、それも一緒に貼る（2026-12-19 班長
  指示。それまでは字だけを貼った）。Ctrl+Shift+V は、字（記号も）だけを貼る。
・切り取りは、貼り付けるまで表を変えない（grid.cut に覚える）。貼り付けると、罫線・線・図も一緒に移す（sheet.Sheet.move_range）。
・クリップボードを読む所と、何を先に見るかの決まりは clipboard.py。画像の貼り付けは image_ops.paste_picture。
"""
import re
from tkinter import messagebox

from .. import clipboard
from . import APP_NAME
from .sheet import MAX_COLS, MAX_ROWS


class CopyMixin:
    _copied = None      # 最後にコピーした (クリップボードに置いた字, 罫線などの写し〔sheet_lines.CopiedLines〕, 折り返すセル)

    def _focus_is_text(self):
        w = self.focus_get()
        return w is not None and w.winfo_class() in ("Text", "TEntry", "Entry", "TSpinbox", "TCombobox")

    def on_copy_cells(self, cut=False):
        """Ctrl+C・Ctrl+X：選んだ範囲の字を、クリップボードに置く。コピーは、罫線なども覚える（_copied）。切り取りは、Excel と同じく、貼り付けるまで元の所に残し、
        破線の枠で示す（_move_cells。2026-12-13 班長指示。それまでは、切り取ると字だけがすぐ消え、罫線・線は残った）。"""
        if self._focus_is_text():
            return False
        if not self.single_range("切り取り" if cut else "コピー") or cut and self.filtered_refuse("切り取ることは"):
            return True
        s = self.current_sheet
        r1, c1, r2, c2 = self.grid.selection()
        rows = s.shown_rows(r1, r2)
        data = "".join("\t".join(_tsv_cell(s.text(r, c)) for c in range(c1, c2 + 1)) + "\r\n" for r in rows)
        self.clipboard_clear()
        self.clipboard_append(data)
        self.grid.cut = (s, (r1, c1, r2, c2), data) if cut else None
        self._copied = None if cut else (data, s.copy_lines((r1, c1, r2, c2), rows), {
            (i, c - c1) for i, r in enumerate(rows) for c in range(c1, c2 + 1) if (r, c) in s.wrap})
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
        移す（_move_cells。その後にほかのものをコピーしていれば、ふつうに貼る）。VA Document でコピーしたセルは、罫線・斜線・
        コネクタ・折り返しも貼る。Excel など、ほかのアプリの字を貼るときは、貼る先の罫線などを変えない。"""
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
        self._paste_rows(rows, self._copied if self._copied_is_on(content.text) else None)
        return True

    def on_paste_cells_plain(self):
        """Ctrl+Shift+V：字だけを貼る（記号は字なので残る。貼る先の罫線・線・折り返しは変えない。2026-12-19 班長指示）。切り取った
        範囲でも、移さずに字を写す（表を変えるので、切り取りはやめたことになる）。ファイルと図は貼らない（paste_ops.on_paste_plain と
        同じ）。"""
        if self._focus_is_text():           # セルの入力欄など：ふつうに貼る（Tk は、Ctrl+Shift+V では貼らない）
            self.focus_get().event_generate("<<Paste>>")
            return True
        content = clipboard.peek(self)
        if content.kind == clipboard.FILES:
            self.status.configure(text="コピーしたファイルは、字として貼りません。画像のファイルは Ctrl+V で入れられます。")
        elif content.kind == clipboard.TEXT:
            self._paste_rows(parse_tsv(content.text))
        return True

    def _copied_is_on(self, text):
        """クリップボードの字 text が、このテーブルで最後にコピーしたままか（同じ字でも、ほかのアプリがコピーしたものなら False）。"""
        same = lambda t: t.replace("\r\n", "\n")
        return self._copied is not None and same(self._copied[0]) == same(text) and clipboard.is_ours()

    def _paste_rows(self, rows, copied=None):
        """字の並び rows を、選んだセルを左上とする所に貼る。copied（_copied の形）があれば、罫線・線・折り返しも貼る。"""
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
        note = "貼り付けました（仮名化した語は、記号にしました）。"
        if copied:
            _, lines, wrap = copied
            targets = [r for r in targets if r < s.rows]
            cols = min(last_c, s.cols - 1) - c0 + 1
            s.paste_lines(lines, targets, c0, cols)
            for i, r in enumerate(targets):
                for j in range(cols):
                    (s.wrap.add if (i, j) in wrap else s.wrap.discard)((r, c0 + j))
            if lines:
                note = "罫線・線も一緒に貼り付けました。字だけを貼るときは、Ctrl+Z で戻し、Ctrl+Shift+V を押します。"
        self.changed(note)

    def on_fill(self, axis):
        """Ctrl+D（axis="row"）は上のセル、Ctrl+R（"col"）は左のセルを、選んだセルにコピーする（2026-12-13 班長指示。Excel と同じ）。
        2行（列）以上の範囲では、範囲のいちばん上の行（左の列）を、残りの行（列）にコピーする。字（記号も）と折り返しを写し、
        罫線は写さない（並べ替えと同じ）。隠れた行は、写す元にも先にもしない。"""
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
