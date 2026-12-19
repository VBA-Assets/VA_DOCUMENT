"""エディターの貼り付け（Ctrl+V・Ctrl+Shift+V。画面の部品〔mixin〕。2026-12-06 のリファクタリングで editor_ops から分けた）。

何を先に見るかの決まりは clipboard（peek）にある。ここは、その答えに従って貼る。
・字は、仮名化した語を記号に置き換えて貼る（エディターは常に仮名。2026-10-24）。
・字が Word・ブラウザーの書式付きなら書式を記号にして（html_paste。2026-10-31 班長決定）、Excel・Word の表のコピーなら
  表として（table_ops）貼る。
・画像は images で作り直して入れる（image_ops.insert_pictures）。ファイルのパスは字として貼らない（2026-12-06）。
"""
from . import clipboard, html_paste
from .document import is_table_line
from .undo import undoable


class PasteMixin:
    """エディターの貼り付け（MainWindow に混ぜて使う）。"""

    def _on_paste(self, event=None):
        """Ctrl+V（右クリックの［貼り付け］も）。仮名化する語がないただの字は、Tk の貼り付けに任せる（None を返す）。"""
        content = clipboard.peek(self)
        if content.kind == clipboard.FILES:
            self.paste_pictures(files=True)
            return "break"
        if content.kind == clipboard.OTHER:
            return "break" if self.paste_pictures() else None
        clip = content.text
        if self.paste_html(clip) or self.paste_table(clip):
            return "break"
        if not self.session.dictionary.spans(clip) and (self.marks_shown() or self.formatted.plain()):
            return None
        self._paste_text(clip)
        return "break"

    def on_paste_plain(self):
        """Ctrl+Shift+V：表にせず、字のまま貼る（仮名化した語は Ctrl+V と同じく記号に置き換える。2026-10-31 班長決定）。
        エクスプローラーでコピーしたファイルは、パスを字として貼らずに知らせる（2026-12-06）。"""
        content = clipboard.peek(self)
        if content.kind == clipboard.FILES:
            self.status.configure(text="コピーしたファイルは、字として貼りません。画像のファイルは Ctrl+V で入れられます。")
        elif content.kind == clipboard.TEXT:
            self._paste_text(content.text)
        return "break"

    def paste_pictures(self, files=False):
        """クリップボードの画像（エクスプローラーでコピーした画像ファイルも）を入れる。入れたら True。
        files は、エクスプローラーでコピーしたファイルのとき（画像のファイルがなければ、そのことを知らせる。2026-12-06）。"""
        pictures = clipboard.pictures()
        if not pictures:
            if files:
                self.status.configure(text="コピーしたファイルに、画像として入れられるファイルがありません"
                                           "（ファイルのパスは貼りません）。")
            return False
        self.insert_pictures(pictures)
        return True

    def paste_html(self, clip):
        """Word・ブラウザーからコピーした書式付きの字を、書式を記号にして貼る。貼ったら True。字はプレーンな字（clip）のまま変えず、
        書式を読めないときは False（呼ぶ側が、これまでどおりに貼る）。行の途中に貼るときは、1行目に配置の記号を付けない。"""
        data = clipboard.html()
        if not data:
            return False
        blank = not self._sel_range() and not self.text.get("insert linestart", "insert lineend").strip()
        lines = html_paste.convert(data, clip, self.session.dictionary, first_align=blank)
        if lines is None:
            return False
        with undoable(self.text):
            self._ready_to_paste("\n".join(lines))
            if any(is_table_line(line) for line in lines):
                first = self._insert_block(lines)
                self.text.mark_set("insert", f"{first + len(lines) - 1}.end")
            else:
                self.text.insert("insert", "\n".join(lines))
        self.text.see("insert")
        self.status.configure(text="書式を記号にして貼りました。Ctrl+Z で戻し、Ctrl+Shift+V で字のまま貼れます。")
        return True

    def _ready_to_paste(self, new):
        """選んだ字を消し、new を入れる所にカーソルを置く（［書式付き］では、隠した記号を壊さない所に。formatted_edit）。"""
        if not self.marks_shown():
            self.formatted.ready_to_insert(new)
        elif self._sel_range():
            self.text.delete("sel.first", "sel.last")

    def _paste_text(self, clip):
        """クリップボードの字を、仮名化した語を記号に置き換えて貼る。"""
        spans = self.session.dictionary.spans(clip)
        with undoable(self.text):
            new = self.session.dictionary.pseudonymize(clip)
            self._ready_to_paste(new)
            self.text.insert("insert", new)
        self.text.see("insert")
        if spans:
            self.status.configure(text=f"貼り付けた文章の仮名化する語 {len(spans)} か所を、記号に置き換えました。")
