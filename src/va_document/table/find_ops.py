"""テーブルのシートの中の検索と置換（画面は find_dialog.FindDialog。テキストは find_dialog.FindMixin）。

・セルの字（記号入り。画面に出ている字）を、行・列の順に探し、見つけたセルを選ぶ。絞り込みで隠れた行は、選べないので探さない
  （Excel と同じ）。［すべて置換］は、隠れた行も置き換える（絞り込みは画面だけのもので、PDF にはすべての行が出るため）。
・［置換］は、選んでいるセルの字の中の、探す字をすべて置き換える。
"""


class FindMixin:
    """TablePane に混ぜて使う。"""

    def count_found(self, pattern):
        return self.session.sheet.count(pattern)

    def mark_found(self, pattern):
        """テーブルでは、見つかった所に色を付けない（見つけたセルを選ぶ）。"""

    def clear_found(self):
        pass

    def find_here(self, pattern, forward, from_edge):
        """今のセルの次（forward が偽なら前）の、見つかったセルを選ぶ。from_edge なら、表の端から探す。"""
        s, here = self.current_sheet, self.grid.cursor
        cells = [key for key, text in sorted(s.cells.items()) if key[0] not in s.hidden and pattern.search(text)]
        if not from_edge:
            cells = [key for key in cells if (key > here if forward else key < here)]
        if not cells:
            return False
        self.grid.select(*cells[0 if forward else -1])
        return True

    def replace_here(self, pattern, new):
        """選んでいるセルの字の中の、探す字を new に置き換える。"""
        key = self.grid.cursor
        text = self.current_sheet.text(*key)
        if pattern.search(text):
            self.set_cell_text(*key, pattern.sub(lambda m: new, text))

    def replace_in_sheet(self, pattern, new):
        """今のシートのセルの、見つかった所をすべて new に置き換え、数を返す。Ctrl+Z 1回で元に戻る。"""
        self.grid.commit_edit()
        s, count = self.current_sheet, 0
        self.begin_change()
        for key, text in list(s.cells.items()):
            text, n = pattern.subn(lambda m: new, text)
            if n:
                s.set_text(*key, self.session.dictionary.pseudonymize(text))
                count += n
        self.changed(f"{count} か所を置き換えました。")
        return count
