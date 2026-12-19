"""直前の設定の繰り返し（F4。repeat.py。2026-12-19 班長指示）の試験：テキストのシートと、共通のところ。テーブルは
tests/table/test_table_repeat.py。画面は conftest の main_window。字はすべて架空のもの。"""
from types import SimpleNamespace

import pytest

from va_document import config, diagnostics
from va_document.document import (BULLET_MARK, CENTER_MARK, HEADER_MARK, HEADING_BUTTON_MARK, PAGE_BREAK_MARK, RIGHT_MARK,
                                  TITLE_MARK, TOC_MARK)
from va_document.doctypes import TABLE_SHEET
from va_document.session import Session

TEXT = "架空の一行目\n架空の二行目\n架空の三行目\n架空の四行目\n"


@pytest.fixture
def w(main_window, tmp_path, monkeypatch):
    """テキストのシート1つの文書を出した画面（まだ何も設定していない）。"""
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "settings.json")
    w = main_window
    w.errors = diagnostics.ErrorLog(tmp_path / "errors.json")
    w.cfg = config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル"), nav_visible=False)
    w.session = Session(w.cfg)
    w._load_text(TEXT)
    w._last_setting = None
    w.status.configure(text="")
    return w


def _line(w, n):
    return w.text.get(f"{n}.0", f"{n}.end")


def _caret(w, index):
    w.text.tag_remove("sel", "1.0", "end")
    w.text.mark_set("insert", index)


def _select(w, a, b):
    _caret(w, b)
    w.text.tag_add("sel", a, b)


def test_nothing_to_repeat(w):
    before = w.raw_text()
    w.on_repeat()
    assert w.raw_text() == before and "まだありません" in w.status.cget("text")


def test_f4_key_only_without_modifiers(w):
    """F4 だけで働き、Alt+F4（閉じる）・Ctrl+F4・Shift+F4 では働かない。NumLock（0x8）が入っていても働く。"""
    assert w.bind("<Key-F4>")
    _caret(w, "1.0")
    w.on_align(CENTER_MARK)
    _caret(w, "2.0")
    for state in (0x20000, 0x4, 0x1, 0x20000 | 0x8):
        assert w._on_repeat_key(SimpleNamespace(state=state)) is None
    assert _line(w, 2) == "架空の二行目"
    assert w._on_repeat_key(SimpleNamespace(state=0x8)) == "break"
    assert _line(w, 2) == ":-: 架空の二行目"


def test_f4_key_from_editor(w):
    """エディターで F4 を押すと、1回だけ働く。"""
    w.deiconify()
    w.update()
    w.text.focus_force()
    w.update()
    assert w.focus_get() is w.text, "エディターがキーボードの焦点を得られなかった（ほかの画面を操作中など）"
    _caret(w, "1.0")
    w.on_line_mark(PAGE_BREAK_MARK)
    _caret(w, "4.0")
    w.text.event_generate("<Key-F4>")
    assert w.raw_text().split("\n")[:5] == ["<<<", "架空の一行目", "架空の二行目", "<<<", "架空の三行目"]


@pytest.mark.parametrize("command, args, on", [
    ("on_align", (CENTER_MARK,), ":-: {}"), ("on_align", (RIGHT_MARK,), "--: {}"), ("on_align", (TITLE_MARK,), ":=: {}"),
    ("on_indent", (), "->1 {}"), ("on_area", (HEADER_MARK,), "[HEADER] {}"),
    ("on_paragraph_kind", (HEADING_BUTTON_MARK,), "## {}"), ("on_paragraph_kind", (BULLET_MARK,), "- {}")])
def test_line_settings(w, command, args, on):
    """行の設定：付けた後の F4 は、何度押しても付けたまま。外した後の F4 は、外すだけで、付いていない行には付けない。"""
    press = lambda: getattr(w, command)(*args)
    _caret(w, "1.0")
    press()
    _caret(w, "2.0")
    w.on_repeat()
    w.on_repeat()                           # ボタンと違い、もう一度押しても外れない
    _select(w, "3.0", "4.end")
    w.on_repeat()
    assert [_line(w, n) for n in (1, 2, 3, 4)] == [on.format(f"架空の{k}行目") for k in "一二三四"]
    _caret(w, "1.0")
    press()                                 # 外す
    _select(w, "2.0", "3.end")
    w.on_repeat()
    w.on_repeat()
    assert [_line(w, n) for n in (1, 2, 3)] == [f"架空の{k}行目" for k in "一二三"]
    assert _line(w, 4) == on.format("架空の四行目")


def test_release_keeps_other_marks(w):
    """外す設定の繰り返しは、同じ記号の付いている行だけに効く（右揃えの行の記号は、［中央］を外す F4 では外れない）。"""
    w._load_text(":-: 一\n--: 二\n:-: 三\n- 四\n## 五\n")
    _caret(w, "1.0")
    w.on_align(CENTER_MARK)
    _select(w, "2.0", "3.end")
    w.on_repeat()
    assert [_line(w, n) for n in (1, 2, 3)] == ["一", "--: 二", "三"]
    w._load_text("- 一\n## 二\n- 三\n")
    _caret(w, "1.0")
    w.on_paragraph_kind(BULLET_MARK)
    _select(w, "2.0", "3.end")
    w.on_repeat()
    assert [_line(w, n) for n in (1, 2, 3)] == ["一", "## 二", "三"]


@pytest.mark.parametrize("command, mark, label", [("on_bold", "**", "太字"), ("on_dots", "*", "傍点"),
                                                  ("on_highlight", "==", "蛍光ペン")])
def test_inline_settings(w, command, mark, label):
    _select(w, "1.0", "1.2")
    getattr(w, command)()
    _select(w, "2.0", "2.2")
    w.on_repeat()
    w.on_repeat()
    assert _line(w, 2) == f"{mark}架空{mark}の二行目" and w._last_setting[1] == label
    getattr(w, command)()                   # 外す（字は選んだまま）
    assert _line(w, 2) == "架空の二行目" and w._last_setting[1] == f"{label}の解除"
    _select(w, "3.0", "3.2")
    w.on_repeat()                           # 付いていない字には付けない
    assert _line(w, 3) == "架空の三行目"
    _select(w, "1.0", "1.end")
    w.text.tag_remove("sel", f"1.{len(mark) * 2 + 2}", "1.end")
    w.on_repeat()
    assert _line(w, 1) == "架空の一行目"


def test_distribute_counts_the_new_word(w):
    """均等割付の字数は、繰り返した先の字で数える。"""
    _select(w, "1.0", "1.2")
    w.on_distribute()
    _select(w, "2.0", "2.3")
    w.on_repeat()
    w.on_repeat()
    assert (_line(w, 1), _line(w, 2)) == ("[架空]{2}の一行目", "[架空の]{3}二行目")


def test_bold_with_nothing_selected_is_not_remembered(w):
    """何も変えなかった操作は覚えず、その前の設定のままにする。"""
    _caret(w, "1.0")
    w.on_align(CENTER_MARK)
    _caret(w, "2.0")
    w.on_bold()
    assert w._last_setting[1] == "中央"


def test_typing_and_undo_keep_the_setting(w):
    """字を打っても、Ctrl+Z で戻しても、直前の設定は変わらない。F4 は Ctrl+Z 1回で戻せる。"""
    _caret(w, "1.0")
    w.on_indent()
    _caret(w, "2.0")
    w.text.insert("insert", "追加")
    w.text.edit_separator()
    w.on_repeat()
    assert _line(w, 2) == "->1 追加架空の二行目"
    w.text.edit_undo()
    assert _line(w, 2) == "追加架空の二行目"
    w.on_repeat()
    assert _line(w, 2) == "->1 追加架空の二行目"


def test_outline_plain_justify(w):
    w._load_text("# 一\n## 二\n## 三\n:-: 四\n--: 五\n")
    _caret(w, "2.0")
    w.on_outline(1)
    _caret(w, "3.0")
    w.on_repeat()
    w.on_repeat()                           # レベルは、押すたびに1つずつ下がる
    assert (_line(w, 2), _line(w, 3)) == ("### 二", "#### 三")
    w.on_plain()
    _caret(w, "2.0")
    w.on_repeat()
    assert (_line(w, 2), _line(w, 3)) == ("二", "三")
    _caret(w, "4.0")
    w.on_justify()
    _caret(w, "5.0")
    w.on_repeat()
    assert (_line(w, 4), _line(w, 5)) == ("四", "五")


def test_toc_is_not_repeated(w):
    _caret(w, "1.0")
    w.on_line_mark(PAGE_BREAK_MARK)
    w.on_line_mark(TOC_MARK)
    assert w._last_setting[1] == "改ページ"


def test_markdown_table(w):
    """マークダウンの表：セルの配置、列の配置（区切りの行）、見出しの下の2重線、列を足す。"""
    w._load_text("| 甲 | 乙 |\n|---|---|\n| 丙 | --: 丁 |\n")
    _caret(w, "1.3")
    w.on_align(CENTER_MARK)
    _caret(w, "3.3")
    w.on_repeat()
    w.on_repeat()
    assert (_line(w, 1), _line(w, 3)) == ("| :-: 甲 | 乙 |", "| :-: 丙 | --: 丁 |")
    w.on_align(CENTER_MARK)                 # 外す
    _select(w, "3.0", "3.end")
    w.on_repeat()
    assert _line(w, 3) == "| 丙 | --: 丁 |"
    _caret(w, "2.2")
    w.on_align(RIGHT_MARK)
    _caret(w, "2.7")
    w.on_repeat()
    w.on_repeat()
    assert _line(w, 2) == "|---:|---:|"
    w.on_table_double()
    w.on_repeat()
    assert _line(w, 2) == "|===:|===:|"
    w.on_table_column()
    w.on_repeat()
    assert _line(w, 2).count("|") == 5


def test_setting_holds_no_text_of_the_document(w):
    """覚えるのは設定の名前と値だけで、文書の字を持たない（別の文書に混ざらないように）。"""
    _select(w, "1.0", "1.4")
    w.on_bold()
    _, label, func = w._last_setting
    assert label == "太字" and func.args == () and func.keywords == {"release": False}


def test_other_kind_of_sheet(w):
    """テキストで行った設定は、テーブルのシートでは繰り返さず、知らせる。テキストに戻れば使える。"""
    _caret(w, "1.0")
    w.on_indent()
    w.on_add_sheet(TABLE_SHEET)
    assert w.table_active()
    w.on_repeat()
    assert "テキストのシートで行ったので" in w.status.cget("text") and not w.session.sheet.table.cells
    w.show_sheet(0)
    _caret(w, "2.0")
    w.on_repeat()
    assert _line(w, 2) == "->1 架空の二行目"
