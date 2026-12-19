"""罫線・斜線・コネクタも一緒に写すコピーと貼り付け、字だけの貼り付け（2026-12-19 班長指示）と、表の送り。字はすべて架空のもの。"""
import pytest

from va_document import clipboard
from va_document.table.sheet import Sheet
from va_document.table.sheet_lines import BORDER_ALL, BORDER_OUTSIDE, DOWN, RIGHT, THICK, THIN, Connector


def _family(s):
    """父の箱（B2:C3。×付き・折り返し）と母の箱（E2:F3）、夫婦の線（×付き）、父から子（B7）への線。"""
    s.set_text(1, 1, ":|: 架空一郎")
    s.set_text(1, 4, "**架空花子**")
    s.wrap.add((1, 1))
    s.set_borders(1, 1, 2, 2, BORDER_OUTSIDE, THICK)
    s.set_borders(1, 4, 2, 5, BORDER_OUTSIDE, THIN)
    s.toggle_diagonals([(1, 1, 2, 2)], ("右下がり", "右上がり"))
    s.connectors = [Connector(1, 1, 1, 4, RIGHT, r1b=2, c1b=2, r2b=2, c2b=5, kind=THICK, cross=True),
                    Connector(1, 1, 6, 1, DOWN, r1b=2, c1b=2)]
    return s


def _part(lines, rows, cols):
    """罫線のうち、行が rows・列が cols にあるもの。"""
    return {k: v for k, v in lines.items() if k[0] in rows and k[1] in cols}


def _copy(app, box, to, plain=False):
    g = app.grid
    g.select_range(*box)
    app.on_copy_cells()
    g.select(*to)
    (app.on_paste_cells_plain if plain else app.on_paste_cells)()


# ---------- データ ----------

def test_copy_lines_keeps_the_source():
    s, before, other = _family(Sheet()), _family(Sheet()), Sheet()
    copied = s.copy_lines((1, 1, 2, 5), [1, 2])
    assert s == before
    other.paste_lines(copied, [10, 11], 3, 5)
    want = Sheet()
    want.set_borders(10, 3, 11, 4, BORDER_OUTSIDE, THICK)
    want.set_borders(10, 6, 11, 7, BORDER_OUTSIDE, THIN)
    assert other.hlines == want.hlines and other.vlines == want.vlines
    assert sorted(other.diagonals) == sorted([(10, 3, 11, 4, "右下がり"), (10, 3, 11, 4, "右上がり")])
    k, = other.connectors                                   # 子への線は、片方の端だけなので写さない
    assert (k.start, k.end, k.kind, k.cross, k.direction) == ((10, 3, 11, 4), (10, 6, 11, 7), THICK, True, RIGHT)
    other.paste_lines(copied, [10, 11], 3, 5)               # 同じ所にもう一度貼っても、線が重ならない
    assert len(other.connectors) == 1 and len(other.diagonals) == 2


def test_copy_lines_of_a_grid_cell_and_neighbour():
    s = Sheet()
    s.set_borders(0, 0, 3, 3, BORDER_ALL, THIN)
    copied = s.copy_lines((1, 1, 1, 1), [1])                # 升目の1つ：四方の辺
    assert set(copied.hlines) == {(0, 0), (1, 0)} and set(copied.vlines) == {(0, 0), (0, 1)}
    assert not s.copy_lines((0, 4, 3, 5), range(4))         # 表の右隣の、罫線のないセル：表の右の辺は写さない
    s.paste_lines(s.copy_lines((8, 8, 8, 8), [8]), [1], 1, 1)       # 罫線のないセルを貼っても、隣の升目の辺は残る
    assert len(s.hlines) == 20 and len(s.vlines) == 20


def test_paste_lines_outside_and_hidden_rows():
    s = _family(Sheet())
    copied = s.copy_lines((1, 1, 2, 5), [2])                # 1行目が隠れている：見えている行だけの箱になる
    assert copied.connectors[0].start == (0, 0, 0, 1) and {d[:4] for d in copied.diagonals} == {(0, 0, 0, 1)}
    copied = s.copy_lines((1, 1, 2, 5), [1, 2])
    other = Sheet()
    other.paste_lines(copied, [58, 59], 24, 2)              # 右の端で、母の箱が入らない
    assert not other.connectors and len(other.diagonals) == 2
    assert all(r <= other.rows and c < other.cols for r, c in other.hlines)
    assert all(r < other.rows and c <= other.cols for r, c in other.vlines)
    other = Sheet()
    other.paste_lines(copied, [3, 6], 0, 5)                 # 間の行が隠れている所に貼る
    assert {r for r, c in other.vlines} == {3, 6} and {d[:4] for d in other.diagonals} == {(3, 0, 6, 1)}


# ---------- 画面 ----------

def test_paste_with_lines(app):
    app.begin_change()
    s = _family(app.current_sheet)
    s.set_borders(20, 0, 23, 6, BORDER_ALL, THIN)           # 貼る先の升目は、写したものに入れ替わる
    app.changed()
    before = app.session.sheet.body()
    undo = len(app._undo)
    _copy(app, (1, 1, 2, 5), (30, 2))
    assert s.text(30, 2) == ":|: 架空一郎" and s.text(30, 5) == "**架空花子**" and (30, 2) in s.wrap
    assert set(_part(s.hlines, (30, 32), range(26)).values()) == {THICK, THIN} and len(s.connectors) == 3
    assert s.connectors[2].start == (30, 2, 31, 3) and "Ctrl+Shift+V" in app.status.cget("text")
    assert len(app._undo) == undo + 1
    app.on_undo()
    assert app.session.sheet.body() == before
    s = app.current_sheet
    _copy(app, (1, 1, 2, 5), (21, 1))
    assert (22, 2) not in s.hlines and (21, 2) not in s.vlines and s.vlines[(21, 3)] == THICK
    app.session.dictionary.register("架空一郎", "人名", "Ａ")     # コピーした後に仮名化しても、実名を貼らない
    app.grid.select(40, 1)
    app.on_paste_cells()
    assert s.text(40, 1) == ":|: 〔人名Ａ〕"


def test_paste_lines_to_other_sheet(app):
    from va_document.doctypes import TABLE_SHEET
    app.begin_change()
    _family(app.current_sheet)
    app.changed()
    app.grid.select_range(1, 1, 2, 5)
    app.on_copy_cells()
    app.win.on_add_sheet(TABLE_SHEET)
    app.grid.select(0, 0)
    app.on_paste_cells()
    s = app.current_sheet
    assert s.text(0, 0) == ":|: 架空一郎" and len(s.connectors) == 1 and len(s.diagonals) == 2 and s.hlines


def test_paste_plain_keeps_lines(app):
    """Ctrl+Shift+V：字だけ。貼る先の罫線・斜線・線・折り返しは変わらない。"""
    app.begin_change()
    s = _family(app.current_sheet)
    s.set_borders(20, 0, 23, 6, BORDER_ALL, THIN)
    s.wrap.add((21, 4))
    app.changed()
    lines = dict(s.hlines), dict(s.vlines), list(s.diagonals), list(s.connectors), set(s.wrap)
    _copy(app, (1, 1, 2, 5), (21, 1), plain=True)
    assert s.text(21, 1) == ":|: 架空一郎" and s.text(21, 4) == "**架空花子**"
    assert (s.hlines, s.vlines, s.diagonals, s.connectors, s.wrap) == lines
    app.grid.select_range(1, 1, 2, 2)                       # 切り取った範囲は、移さずに字だけを写す
    app.on_copy_cells(cut=True)
    app.grid.select(30, 1)
    app.on_paste_cells_plain()
    assert s.text(30, 1) == s.text(1, 1) == ":|: 架空一郎" and app.grid.cut is None
    assert (s.hlines, s.vlines, s.diagonals, s.connectors, s.wrap) == lines


def test_other_apps_text_does_not_bring_lines(app, monkeypatch):
    """ほかのアプリでコピーした字は、前にコピーしたセルと同じ字でも、字だけを貼る。"""
    app.begin_change()
    s = app.current_sheet
    s.set_text(1, 1, "架空😀")
    s.set_borders(1, 1, 1, 1, BORDER_OUTSIDE, THIN)
    app.changed()
    app.grid.select(1, 1)
    app.on_copy_cells()
    assert clipboard.is_ours()
    with monkeypatch.context() as m:
        m.setattr(clipboard, "is_ours", lambda: False)
        app.grid.select(5, 5)
        app.on_paste_cells()
    assert s.text(5, 5) == "架空😀" and len(s.hlines) == 2
    app.grid.select(7, 5)
    app.on_paste_cells()
    assert s.text(7, 5) == "架空😀" and len(s.hlines) == 4
    app.clipboard_clear()
    app.clipboard_append("乙")
    app.grid.select(5, 5)
    app.on_paste_cells()
    assert s.text(5, 5) == "乙" and len(s.hlines) == 4


def test_paste_plain_ignores_files_and_empty(app, monkeypatch):
    undo = len(app._undo)
    monkeypatch.setattr(clipboard, "has_files", lambda: True)
    app.on_paste_cells_plain()
    assert "字として貼りません" in app.status.cget("text")
    monkeypatch.setattr(clipboard, "has_files", lambda: False)
    monkeypatch.setattr(clipboard, "text", lambda w: None)
    app.on_paste_cells_plain()
    assert len(app._undo) == undo
    assert all(app.win.bind(f"<Control-Shift-Key-{k}>") for k in "vV")


# ---------- 表の送りと、選んだ所の戻し（2026-12-19 班長の指摘） ----------

@pytest.fixture
def shown(app):
    app.win.geometry("1400x900")
    app.win.deiconify()
    app.win.update()
    yield app
    app.win.withdraw()


def _origins(app):
    g = app.grid
    g.update()
    return [round(v) for v in (g.body.canvasx(0), g.cols_head.canvasx(0), g.body.canvasy(0), g.rows_head.canvasy(0))]


def test_small_table_does_not_scroll(shown):
    """表が欄より小さいとき、ホイールを回しても、表だけが動いて列の名前・行の番号とずれることがない。"""
    app, g = shown, shown.grid
    for delta in (-120, -120, -120):
        g.body.event_generate("<MouseWheel>", delta=delta, x=50, y=50)
    x, head_x, y, head_y = _origins(app)
    assert y > 0 and abs(y - head_y) <= 1                   # 大きい表は、一緒に送る
    s = app.current_sheet
    app.begin_change()
    s.delete_rows(9, s.rows - 9)                            # 送ったまま、欄より小さくする
    s.delete_cols(5, s.cols - 5)
    app.changed()
    assert _origins(app) == [0, 0, 0, 0]
    for seq in ("<MouseWheel>", "<Shift-MouseWheel>"):
        for delta in (120, 120, -120, 120):
            g.body.event_generate(seq, delta=delta, x=50, y=50)
            assert _origins(app) == [0, 0, 0, 0]
    assert g.body.winfo_height() > g.cy(s.rows)


def test_scroll_follows_window_size(shown):
    """いちばん下まで送ってからウィンドウを広げても、表と行の番号がそろう。"""
    app, g, s = shown, shown.grid, shown.current_sheet
    app.begin_change()
    s.delete_rows(18, s.rows - 18)
    app.changed()
    app.win.geometry("1000x600")
    app.win.update()
    g._yview("moveto", 1.0)
    assert _origins(app)[2] > 0
    app.win.geometry("1400x1000")
    app.win.update()
    x, head_x, y, head_y = _origins(app)
    assert abs(y - head_y) <= 1 and abs(x - head_x) <= 1 and y >= 0


def test_selection_is_drawn_after_coming_back(app):
    """ほかのシートから戻ると、選択の枠と見出しの色が、戻した所に出る（A1 のままにならない）。"""
    g = app.grid
    g.select(8, 2)
    frame = g.body.coords(g.body.find_withtag("sel")[0])
    app.leave()
    app.show()
    assert g.cursor == (8, 2) and g._head_on == {"col": {2}, "row": {8}}
    assert g.body.coords(g.body.find_withtag("sel")[0]) == frame


def test_paste_plain_in_cell_editor(shown):
    """セルの入力欄の中の Ctrl+Shift+V は、カーソルの所に1回だけ貼る。"""
    app, g = shown, shown.grid
    g.select(9, 1)
    g.begin_edit("丙")
    app.clipboard_clear()
    app.clipboard_append("丁")
    g.editor.focus_force()
    app.win.update()
    g.editor.event_generate("<Control-Shift-Key-V>")
    app.win.update()
    g.commit_edit()
    assert app.current_sheet.text(9, 1) == "丙丁"
