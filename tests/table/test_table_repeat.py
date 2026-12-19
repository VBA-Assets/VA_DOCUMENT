"""直前の設定の繰り返し（F4。repeat.py。2026-12-19 班長指示）の試験：テーブルのシート。字はすべて架空のもの。"""
from types import SimpleNamespace

import pytest

from va_document.doctypes import LANDSCAPE, PORTRAIT
from va_document.table import marks
from va_document.table.sheet_lines import RIGHT


@pytest.fixture
def pane(app):
    """B2〜B5 に字の入ったテーブル（まだ何も設定していない）。"""
    s = app.current_sheet
    for r, t in enumerate(("原告", "被告人", "架空", "丙川"), 1):
        s.set_text(r, 1, t)
    app.grid.redraw()
    app.win._last_setting = None
    return app


def _texts(pane):
    return [pane.current_sheet.text(r, 1) for r in (1, 2, 3, 4)]


@pytest.mark.parametrize("command, args, on", [
    ("on_wrap", ("**",), "**{}**"), ("on_wrap", ("*",), "*{}*"), ("on_wrap", ("==",), "=={}=="), ("on_indent", (), "->1 {}")])
def test_toggles(pane, command, args, on):
    """付けた後の F4 は付けるだけ（付いているセルは外さない）。外した後の F4 は外すだけ。"""
    g, repeat = pane.grid, pane.win.on_repeat
    press = lambda: getattr(pane, command)(*args)
    g.select(1, 1)
    press()
    g.select(2, 1)
    repeat()
    repeat()
    g.select_range(1, 1, 3, 1)              # 付いているセルと、付いていないセル
    repeat()
    assert _texts(pane) == [on.format("原告"), on.format("被告人"), on.format("架空"), "丙川"]
    g.select(1, 1)
    press()                                 # 外す
    g.select_range(2, 1, 4, 1)
    repeat()
    assert _texts(pane) == ["原告", "被告人", "架空", "丙川"]


def test_distribute(pane):
    pane.grid.select(1, 1)
    pane.on_distribute()
    pane.grid.select(2, 1)
    pane.win.on_repeat()
    pane.win.on_repeat()
    assert _texts(pane)[:2] == ["[原告]{2}", "[被告人]{3}"]


def test_in_cell_editor(pane):
    """セルの入力欄で選んだ字にも効く。"""
    g = pane.grid
    g.select(1, 1)
    pane.on_wrap("**")
    g.select(2, 1)
    g.begin_edit()
    g.editor.tag_add("sel", "1.0", "1.2")
    pane.win.on_repeat()
    pane.win.on_repeat()
    g.commit_edit()
    assert pane.current_sheet.text(2, 1) == "**被告**人"


def test_alignment(pane):
    g = pane.grid
    g.select(1, 1)
    pane.on_align(marks.RIGHT)
    g.select(2, 1)
    pane.win.on_repeat()
    g.select(1, 1)
    pane.on_align(marks.TOP, "valign")
    g.select(3, 1)
    pane.win.on_repeat()
    assert _texts(pane) == ["--: :^: 原告", "--: 被告人", ":^: 架空", "丙川"]


def test_borders_and_diagonals(pane):
    g, s = pane.grid, pane.current_sheet
    s.hlines.clear(), s.vlines.clear(), s.diagonals.clear()
    g.select(1, 1)
    pane.on_border("下罫線")
    one = len(s.hlines)
    g.select(1, 3)
    pane.win.on_repeat()
    assert one and len(s.hlines) == 2 * one
    g.select(1, 1)
    pane.on_border("右下がり斜線")
    g.select(2, 1)
    pane.win.on_repeat()
    pane.win.on_repeat()                    # もう一度押しても消えない
    assert {d[:4] for d in s.diagonals} == {(1, 1, 1, 1), (2, 1, 2, 1)}
    pane.on_border("右下がり斜線")          # 消す
    g.select(1, 1)
    pane.win.on_repeat()
    undo = len(pane._undo)
    pane.win.on_repeat()                    # 消すものがなければ、元に戻す記録も足さない
    assert not s.diagonals and len(pane._undo) == undo


def test_sizes(pane):
    """列の幅・行の高さ：欄で決めたときも、境目のドラッグのときも。"""
    g, s = pane.grid, pane.current_sheet
    g.select(0, 0)
    pane.col_width_box.delete(0, "end")
    pane.col_width_box.insert(0, "33")
    pane.on_size_box("col")
    g.select(0, 3)
    pane.win.on_repeat()
    assert (s.col_widths[0], s.col_widths[3]) == (33, 33)
    edge = g.cy(3) - g.rows_head.canvasy(0)
    g._head_press(SimpleNamespace(x=3, y=edge, state=0), "row")
    g._head_drag(SimpleNamespace(x=3, y=edge + 40, state=0), "row")
    g._head_release(SimpleNamespace(x=3, y=edge + 40, state=0), "row")
    new = s.row_heights[2]
    g.select(5, 0)
    assert s.row_heights[5] != new
    pane.win.on_repeat()
    assert s.row_heights[5] == new


def test_autofit(pane):
    g, s = pane.grid, pane.current_sheet
    s.set_text(1, 2, "架空の長い字の入ったセル")
    s.set_text(1, 3, "架空の長い字の入ったセル")
    g.select(0, 0)
    pane.on_autofit("col", [2])
    g.select(0, 3)
    pane.win.on_repeat()
    assert s.col_widths[2] == s.col_widths[3]


def test_wrap_rows_and_columns(pane):
    g, s = pane.grid, pane.current_sheet
    g.select(1, 1)
    pane.wrap_var.set(True)
    pane.on_text_wrap()
    g.select(2, 1)
    pane.win.on_repeat()
    assert {(1, 1), (2, 1)} <= s.wrap
    rows = s.rows
    g.select(2, 1)
    pane.on_insert("row")
    g.select(4, 1)
    pane.win.on_repeat()
    assert s.rows == rows + 2 and [s.text(r, 1) for r in range(1, 7)] == ["原告", "", "被告人", "", "架空", "丙川"]
    g.select(4, 1)
    pane.on_delete_lines("row")
    g.select(2, 1)
    pane.win.on_repeat()
    assert s.rows == rows and _texts(pane) == ["原告", "被告人", "架空", "丙川"]
    pane.on_undo()                          # F4 も、Ctrl+Z 1回で戻せる
    assert pane.current_sheet.rows == rows + 1


def test_connectors(pane):
    """コネクタ：次の始点・終点を選んで F4 で、同じ向きの線を引く。線の種類も、ほかの線に繰り返せる。"""
    g, s = pane.grid, pane.current_sheet
    s.connectors.clear()
    for r in (1, 5):
        g.select(r, 1)
        g.add_range(r, 3, r, 3)
        pane.on_connect(RIGHT) if r == 1 else pane.win.on_repeat()
    assert [(k.start[0], k.direction) for k in s.connectors] == [(1, RIGHT), (5, RIGHT)]
    g.sel.select_connector(0)
    pane.line_kind.set("点線")
    pane.on_line_kind()
    g.sel.select_connector(1)
    pane.selection_changed()
    pane.win.on_repeat()
    assert [k.kind for k in s.connectors] == ["点線", "点線"]


def test_sheet_settings(pane):
    """字の大きさ・向き・ページ数（シートごとの設定）は、値を覚えて当てる。"""
    s = pane.current_sheet
    for box, value, command, get in (
            (pane.font_size_box, "8", pane.on_font_size, lambda: s.font_size),
            (pane.pages_tall_box, "3", lambda: pane.on_pages("pages_tall"), lambda: s.pages_tall)):
        old = box.get()
        box.set(value)
        command()
        assert get() == float(value)
        label, func = pane.win._last_setting[1:]
        box.set(old)
        command()                           # 前の値に戻す（これも設定なので、上で覚えたものを使う）
        pane.win._last_setting = (pane.session.sheet.kind, label, func)
        pane.win.on_repeat()
        assert get() == float(value)
    pane.orientation_box.set("横")
    pane.on_orientation()
    pane.session.sheet.orientation = PORTRAIT
    pane.orientation_box.set("縦")
    pane.win.on_repeat()
    assert pane.session.sheet.orientation == LANDSCAPE


def test_typing_keeps_the_setting(pane):
    g = pane.grid
    g.select(1, 1)
    pane.on_wrap("**")
    g.select(5, 1)
    g.begin_edit("乙")
    g.commit_edit()
    g.select(5, 1)
    pane.win.on_repeat()
    assert pane.current_sheet.text(5, 1) == "**乙**"
