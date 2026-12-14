"""試験の道具：構文ファイル1つ（シート1つの文書）と PDF の突き合わせ。"""
from va_document import vamd
from va_document.reopen import rebuild_document
from va_document.sheets import DocSheet


def rebuild_dictionary(content, pdf):
    sheet, _ = DocSheet.from_content(content)
    return rebuild_document(content.doc_id, [sheet], content.settings or vamd.Settings(), str(pdf))
