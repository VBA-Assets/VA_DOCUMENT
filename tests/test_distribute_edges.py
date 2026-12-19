"""均等割付の範囲の読み取り（端に太字などの記号があるとき）の試験。"""
from va_document.document import split_inline_full


def test_distribute_with_marks_at_the_edges():
    """「[**見出し**]{5}」も均等割付として読む（［太字］の後に［均等割付］を押すと、この形になる。2026-12-19）。"""
    r = split_inline_full("甲[**見出し**]{5}乙[*丙*丁]{4}")
    assert r.plain == "甲見出し乙丙丁" and r.distribute == ((1, 4, 5), (5, 7, 4))
    assert r.bold == {1, 2, 3} and r.dots == {5}
    assert split_inline_full("**[見出し]{5}**").distribute == ((0, 3, 5),)
