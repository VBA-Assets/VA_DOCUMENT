"""表の試験で使う文書（テーブルのシートだけの文書）。"""
from va_document import vamd
from va_document.doctypes import TABLE_SHEET
from va_document.session import Session
from va_document.sheets import DocSheet, table_settings
from va_document.table import syntax


class TableDoc(Session):
    """はじめのシートがテーブルの文書（ほかは、文書の部品 session.Session のまま）。"""

    def new(self):
        super().new()
        self.sheets = [DocSheet(1, TABLE_SHEET, self.sheet.name)]

    @property
    def tables(self):
        """シートの表（table.sheet.Sheet）の並び。"""
        return [s.table for s in self.sheets]

    def add_table(self, table, name):
        """シートを足す（今のシートは、最初のシートのまま）。"""
        self.add_sheet(TABLE_SHEET, name).table = table
        self.current = 0

    @property
    def table_settings(self):
        """表を組む部品に渡す設定（今のシートの向き）。"""
        return table_settings(self.sheet, self.settings)

    def layouts(self):
        """組んだ結果（すべてのシートの、すべてのページ）。"""
        self.compose()
        return [lay for s in self.sheets for lay in s.made.layouts]


def read_table(text):
    """構文ファイルの中身から表を作る。(表, 読めなかった行) を返す。"""
    return syntax.parse_sheet(vamd.parse_text(text).body)


def review(doc, text):
    """AI の回答 text を、文書 doc の今の表と比べる。"""
    return doc.review_table(text)[1]
