"""図の操作（［図］・右クリックの［図を挿入…］［図を削除］・Ctrl+V の画像・エクスプローラーから落とした画像）。
メインの画面（app.MainWindow）の部品（mixin）。2026-12-06 班長指示（検討_図の挿入.md）。VA Document の image_ops.py にあたる。

・図は、選んだ範囲の全体に、縦横の比を保って収め、セルの配置に合わせて置く（sheet.Sheet.put_image・fit_picture）。範囲にかかる図があれば取り替える。
・図のデータは session.images（番号 → images.Picture）に持ち、表には、左上のセルの字に記号（[IMAGE 1]。2つ以上のセルにまたがる
  ときは [IMAGE 1]{3行2列}）だけを書く（AI に図を渡さない。2026-12-13 班長指示）。
・表を変えるのは、ほかの表の操作と同じく begin_change → 変える → changed の順（Ctrl+Z で戻せる）。
・Delete で字と一緒に図を消す処理は、ほかのセルの消し方と同じ所（table_ops.on_delete）にある。
"""
from tkinter import filedialog, messagebox

from .. import clipboard, images
from . import APP_NAME, marks
from .cells import range_address

PUT = "図を入れることは"      # 入れられないときの知らせ（filtered_refuse・single_range）に入れる語


class ImageMixin:

    def on_image(self):
        """［図］・右クリックの［図を挿入…］：画像のファイルを選び、選んだ範囲に置く。ファイルを選ぶ画面の最初のフォルダは覚えない
        （画像のフォルダを設定ファイルに書かない。VA Document と同じ）。"""
        self.grid.commit_edit()
        if self.filtered_refuse(PUT) or not self.single_range(PUT):
            return
        path = filedialog.askopenfilename(parent=self, title="図を挿入", filetypes=images.FILE_TYPES)
        if not path:
            return
        picture = self._picture_from_file(path, "選んで")
        if picture:
            self.put_picture(picture)

    def paste_picture(self, files=False):
        """Ctrl+V で、クリップボードに字がないとき・ファイルをコピーしたとき（copy_ops.on_paste_cells から呼ぶ）：クリップボードの
        画像を、選んだ範囲に図として入れる（画像ファイルを2つ以上コピーしたときは、最初の1つ）。files は、エクスプローラーで
        コピーしたファイルのとき（画像のファイルがなければ、そのことを知らせる）。"""
        pictures = clipboard.pictures()
        if not pictures:
            if files:
                self.status.configure(text="コピーしたファイルに、図として入れられる画像のファイルがありません"
                                           "（ファイルのパスは貼りません）。")
            return
        if self.filtered_refuse(PUT) or not self.single_range(PUT):
            return
        self.put_picture(pictures[0])

    def drop_picture(self, path, on_table, x_root=0, y_root=0):
        """エクスプローラーから落とした画像のファイルを図として入れる（文書の画面の file_ops.open_dropped から呼ぶ）。テーブルに落としたときは、
        選んでいる範囲の中なら、その範囲に入れ、範囲の外なら、落とした所のセル1つを選んで入れる（2026-12-06 班長決定）。
        テーブルの外に落としたときは、選んでいる範囲に入れる（［図］と同じ）。"""
        g = self.grid
        g.commit_edit()
        if self.filtered_refuse(PUT):
            return
        if on_table:
            b = g.body
            r, c = g.cell_at(b.canvasx(x_root - b.winfo_rootx()), b.canvasy(y_root - b.winfo_rooty()))
            inside = [box for box in g.ranges() if box[0] <= r <= box[2] and box[1] <= c <= box[3]]
            if inside:
                if len(g.ranges()) > 1:
                    g.select_range(*inside[-1])
            else:
                g.select(r, c)
        if not self.single_range(PUT):
            return
        picture = self._picture_from_file(path, "落として")
        if picture:
            self.put_picture(picture)

    def _picture_from_file(self, path, how):
        """画像のファイルを読む。読めなければ知らせて None（how は「選んで」「落として」。知らせの文に入れる）。"""
        try:
            return images.from_file(path)
        except (OSError, images.NotImage) as e:
            self.errors.record(e, "図の挿入")
            messagebox.showerror(APP_NAME, f"図として読めないファイルです。PNG・JPEG などの画像のファイルを{how}ください。",
                                 parent=self)
            return None

    def put_picture(self, picture):
        """図のデータを、選んだ範囲に置く。範囲にかかる図があれば、取り替える。"""
        s = self.current_sheet
        box = self._empty_image_box(self.grid.selection())
        replaced = bool(s.images_in([box]))
        try:
            number = self.session.add_picture(picture)
        except ValueError as e:
            messagebox.showerror(APP_NAME, str(e), parent=self)
            return
        self.begin_change()
        s.put_image(box, number)
        self.changed(f"図 {marks.image_mark(number)} を {range_address(*box)} に{'入れ替えました' if replaced else '入れました'}（Delete で削除できます。"
                     "図は AI に渡りません）。")

    def _empty_image_box(self, box):
        """図を置く範囲。選んだのが1つのセルで、画像のない図の印（テンプレートの記入欄など）にかかるときは、その印の範囲の全体
        （決めておいた大きさを変えないため。2026-12-27）。"""
        if box[:2] != box[2:]:
            return box
        empty = [d for d in self.current_sheet.images_in([box]) if d[4] not in self.session.images]
        return empty[0][:4] if empty else box

    def on_delete_images(self):
        """右クリックの［図を削除］：選んだ範囲にかかる図の記号を消す（ほかの字は残す）。"""
        self.grid.commit_edit()
        s = self.current_sheet
        if not s.images_in(self.grid.ranges()):
            return
        self.begin_change()
        n = s.remove_images(self.grid.ranges())
        self.changed(f"図を {n} つ削除しました（Ctrl+Z で元に戻せます）。")

    def selected_images(self):
        """選んだ範囲にかかる図（右クリックの［図を削除］を押せるか）。"""
        return self.current_sheet.images_in(self.grid.ranges())
