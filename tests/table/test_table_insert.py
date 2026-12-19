"""［下に行を追加］［右に列を追加］（2026-12-19）。字はすべて架空のもの。"""
import pytest

from va_document.table.sheet import MAX_COLS, MAX_ROWS
from va_document.table.sheet_lines import BORDER_ALL, DOWN, THIN, Connector


@pytest.fixture
def small(app):
    """9行×8列の、升目の付いた表（行の高さ・列の幅は、少しずつ違う）。"""
    app.begin_change()
    s = app.current_sheet
    s.delete_rows(9, s.rows - 9)
    s.delete_cols(8, s.cols - 8)
    s.row_heights[:] = [8.0 + r for r in range(9)]
    s.col_widths[:] = [20.0 + c for c in range(8)]
    s.set_borders(0, 0, 8, 7, BORDER_ALL, THIN)
    for r in range(9):
        s.set_text(r, 7, f"架空{r}")
    app.changed()
    return app


def _invoke(app, label, where=None):
    menu = app.cell_menus[where]
    menu.invoke(next(i for i in range(menu.index("end") + 1)
                     if menu.type(i) == "command" and menu.entrycget(i, "label") == label))


def test_add_below_the_last_row(small):
    app, s = small, small.current_sheet
    before, undo = app.session.sheet.body(), len(app._undo)
    app.grid.select(8, 3)
    _invoke(app, "下に行を追加")
    assert (s.rows, s.cols) == (10, 8) and s.row_heights[8:] == [16.0, 16.0] and s.text(8, 7) == "架空8"
    assert (9, 0) in s.hlines and (10, 0) not in s.hlines and (9, 0) not in s.vlines     # 表の下の辺は、元の行に残る
    assert app.grid.selection() == (9, 3, 9, 3) and "下に行を 1 つ追加" in app.status.cget("text")
    assert len(app._undo) == undo + 1
    app.on_undo()
    assert app.session.sheet.body() == before and app.current_sheet.rows == 9


def test_add_right_of_the_last_columns(small):
    app, s = small, small.current_sheet
    app.grid.select_range(0, 6, 8, 7)                       # 列の全体を2つ
    _invoke(app, "右に列を追加", "col")
    assert (s.rows, s.cols) == (9, 10) and s.col_widths[6:] == [26.0, 27.0, 27.0, 27.0] and s.text(3, 7) == "架空3"
    assert app.grid.selection() == (0, 8, 8, 9)
    app.on_undo()
    assert app.current_sheet.cols == 8


def test_add_in_the_middle(small):
    """途中でも使え、高さは下の行ではなく、選んだ行にならう。後ろの字・線は、一緒に動く。"""
    app, s = small, small.current_sheet
    s.connectors = [Connector(1, 1, 5, 1, DOWN)]
    s.title_rows = (0, 2)
    app.grid.select_range(1, 0, 2, 0)
    app.on_insert("row", after=True)
    assert s.row_heights[:6] == [8.0, 9.0, 10.0, 10.0, 10.0, 11.0]
    assert [s.text(r, 7) for r in range(6)] == ["架空0", "架空1", "架空2", "", "", "架空3"]
    assert s.connectors[0].start == (1, 1, 1, 1) and s.connectors[0].end == (7, 1, 7, 1) and s.title_rows == (0, 2)
    app.on_insert("row")                                    # 元の［行を挿入］は、今までどおり前に入れる
    assert s.text(3, 7) == "" and s.text(7, 7) == "架空3"


def test_add_is_refused_like_insert(small, monkeypatch):
    from va_document.table import table_ops
    told = []
    monkeypatch.setattr(table_ops.messagebox, "showinfo", lambda title, text, **kw: told.append(text))
    app, g, s = small, small.grid, small.current_sheet
    undo = len(app._undo)
    g.select(0, 0)
    g.add_range(3, 3, 3, 3)                                 # 離れた範囲
    app.on_insert("row", after=True)
    g.select(8, 0)
    s.hidden = {4}                                          # フィルタで隠した行がある
    app.on_insert("row", after=True)
    s.hidden = set()
    assert s.rows == 9 and len(told) == 2 and len(app._undo) == undo
    s.insert_rows(9, MAX_ROWS)
    s.insert_cols(8, MAX_COLS)
    g.redraw()
    g.select(MAX_ROWS - 1, MAX_COLS - 1)
    app.on_insert("row", after=True)
    app.on_insert("col", after=True)
    assert (s.rows, s.cols) == (MAX_ROWS, MAX_COLS) and told[2:] == ["これ以上、増やせません。"] * 2 and len(app._undo) == undo


def test_add_again_with_f4(small):
    app = small
    app.grid.select(0, 7)
    app.on_insert("col", after=True)
    app.win.on_repeat()
    assert app.current_sheet.cols == 10 and app.grid.selection() == (0, 9, 0, 9)
