"""画面の操作の試験（画面は試験の全体で1つ。conftest の app）。字はすべて架空のもの。"""
import re
from tkinter import messagebox
from types import SimpleNamespace

from va_document.table import marks
from va_document.table.sheet import DEFAULT_ROW_MM, MM
from va_document.table.sheet_lines import BORDER_ALL, BORDER_COMMANDS, DOWN, RIGHT


def test_edit_cell_and_undo(app):
    g = app.grid
    g.select(2, 1)
    g.begin_edit("架")
    g.editor.insert("end", "空")
    g.commit_edit()
    assert app.current_sheet.text(2, 1) == "架空"
    app.on_wrap("**")
    assert app.current_sheet.text(2, 1) == "**架空**"
    app.on_align(marks.CENTER)
    assert app.current_sheet.text(2, 1) == ":-: **架空**"
    app.on_undo()
    app.on_undo()
    assert app.current_sheet.text(2, 1) == "架空"
    app.on_redo()
    assert app.current_sheet.text(2, 1) == "**架空**"


def test_bold_on_selection_in_editor(app):
    g = app.grid
    g.select(0, 0)
    g.begin_edit("架空太郎")
    g.editor.tag_add("sel", "1.2", "1.4")
    app.on_wrap("**")
    g.commit_edit()
    assert app.current_sheet.text(0, 0) == "架空**太郎**"


def test_highlighter_press_then_select(app):
    """［蛍光ペン］は、押してから範囲を選ぶ（Word と同じ。2026-11-30 班長指示）。選んでから押せば、すぐ付ける。"""
    g, s = app.grid, app.current_sheet
    app.begin_change()
    for r in (10, 11, 12):
        s.set_text(r, 6, f"架空{r}")
    app.changed()

    def event(r, c):
        return SimpleNamespace(x=g.cx(c) + 3 - g.body.canvasx(0), y=g.cy(r) + 3 - g.body.canvasy(0), state=0)

    g.select(10, 6)
    app.on_highlight()                                  # セル1つ：蛍光ペンの状態にするだけ
    assert g.pen and s.text(10, 6) == "架空10" and "pressed" in app.highlight_button.state()
    g._on_press(event(10, 6))
    g._on_drag(event(11, 6))
    g._on_release(event(11, 6))
    assert [s.text(r, 6) for r in (10, 11, 12)] == ["==架空10==", "==架空11==", "架空12"]
    g._on_press(event(12, 6), extend=True)              # Shift でも広げない（付けた範囲に、もう一度効かせない）
    g._on_release(event(12, 6))
    assert [s.text(r, 6) for r in (10, 11, 12)] == ["==架空10==", "==架空11==", "==架空12=="]
    g._on_press(event(11, 6))                           # 付いていれば外す
    g._on_release(event(11, 6))
    assert s.text(11, 6) == "架空11" and g.pen
    assert g._on_key(SimpleNamespace(keysym="Escape", char="", state=0)) == "break"
    assert not g.pen and "pressed" not in app.highlight_button.state()
    g._on_press(event(11, 6))                           # やめた後は、選ぶだけ
    g._on_release(event(11, 6))
    assert s.text(11, 6) == "架空11"
    app.on_highlight()
    app.on_highlight()                                  # もう一度押すと、やめる
    assert not g.pen
    app.on_highlight()
    g.begin_edit()                                      # 字を直し始めたら、やめる
    assert not g.pen
    g.cancel_edit()
    g.select_range(10, 6, 11, 6)
    app.on_highlight()                                  # 選んでから押すと、すぐ付ける（外す）
    assert not g.pen and [s.text(r, 6) for r in (10, 11)] == ["架空10", "==架空11=="]
    app.on_undo()
    assert [app.current_sheet.text(r, 6) for r in (10, 11)] == ["==架空10==", "架空11"]


def test_typing_keeps_all_chars(app):
    """セルを選んで字を打つと、IME で確定した字がまとめて表に届いても、すべての字が入る（最初の1字しか入らなかった。
    2026-11-28 班長の指摘）。"""
    g = app.grid
    g.select(4, 1)
    for ch in "架空太":                  # 3字とも表に届く（1字目で入力欄が開いた後も、表に届く）
        g._on_key(SimpleNamespace(keysym="??", char=ch, state=0))
    assert g.editor_text() == "架空太"
    assert g._on_key(SimpleNamespace(keysym="a", char="a", state=0x4)) is None     # Ctrl のキーは入れない
    assert g.editor_text() == "架空太"
    g.cancel_edit()
    g.select(4, 1)
    for ch in "abc":
        g._on_key(SimpleNamespace(keysym=ch, char=ch, state=0))
    assert g.editor_text() == "abc"
    g.commit_edit()
    assert app.current_sheet.text(4, 1) == "abc"


def test_ime_position_is_the_cell(app):
    """IME の変換中の字は、Tk のキャレット（tk caret）の位置に出る。今のセルの左上に置く（置かないと、ウィンドウの左上に
    出る。Tk は焦点を得るたびに、キャレットをウィンドウの左上に戻すので、焦点を得たときにも置き直す。2026-11-28 班長の指摘）。"""
    g = app.grid
    g.select(3, 2)
    app.tk.call("tk", "caret", app, "-x", 0, "-y", 0)        # Tk が焦点を得たときに戻す形
    g.body.event_generate("<FocusIn>")
    x0, y0, _, _ = g.cell_px(3, 2)
    caret = app.tk.splitlist(app.tk.call("tk", "caret", g.body))
    pos = dict(zip(caret[::2], (int(v) for v in caret[1::2])))
    assert abs(pos["-x"] - (x0 - g.body.canvasx(0))) <= 6 and abs(pos["-y"] - (y0 - g.body.canvasy(0))) <= 4
    g.select(6, 4)                      # セルを移ると、ついて動く
    caret = app.tk.splitlist(app.tk.call("tk", "caret", g.body))
    assert int(caret[caret.index("-y") + 1]) > pos["-y"]


def test_ime_font_is_the_cell_font(app, monkeypatch):
    """IME の変換中の字の書体と大きさを、セルの字（入力欄の字）とそろえる（変換中の字が大きく出た。2026-11-28 班長の指摘）。"""
    from va_document import ime
    from va_document.table.sheet import DEFAULT_FONT_SIZE
    g = app.grid
    assert isinstance(ime.set_composition_font(g.body, g.mincho, DEFAULT_FONT_SIZE), int)     # 本物を呼んでも落ちない
    calls = []
    monkeypatch.setattr(ime, "set_composition_font", lambda *a: calls.append(a) or 1)
    g.select(2, 2)
    g.body.event_generate("<FocusIn>")
    app.update()
    assert calls and calls[-1] == (g.body, g.mincho, DEFAULT_FONT_SIZE)
    g._fit_ime(g.body)
    assert calls[-1] == (g.body, g.mincho, DEFAULT_FONT_SIZE)
    g.begin_edit()                      # 入力欄にも、焦点を得たときにそろえる（隠した画面では入力欄に事象が届かないので、
    assert g.editor.bind("<FocusIn>")   # 結び付けがあることを確かめる）
    g.cancel_edit()


def test_borders_and_connectors(app, monkeypatch):
    g = app.grid
    g.select_range(1, 1, 2, 2)
    app.line_kind.set("点線")           # コネクタの線の種類は、罫線に使わない
    app.on_border("太い外枠")
    s = app.current_sheet
    assert s.hlines[(1, 1)] == "太線" and s.vlines[(2, 3)] == "太線"
    app.on_border("下二重罫線")
    assert s.hlines[(3, 1)] == "二重線" and s.hlines[(1, 1)] == "太線"
    app.on_border("枠なし")
    assert not s.hlines and not s.vlines
    app.on_border("太い外枠")
    shown = []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    g.select(1, 1)
    app.on_connect(RIGHT)              # 終点を選んでいない
    assert shown and not s.connectors
    g.select(1, 1)
    g.add_range(4, 3, 4, 3)          # Ctrl＋クリックで終点のセルを足す
    app.line_kind.set("細線")
    app.on_connect(DOWN)
    assert len(s.connectors) == 1 and s.connectors[0].direction == DOWN and g.connector == 0
    app.line_kind.set("二重線")
    app.on_line_kind()
    assert s.connectors[0].kind == "二重線"
    app.on_delete()
    assert not s.connectors
    shown.clear()
    g.select_range(1, 1, 4, 3)
    app.on_connect(RIGHT)              # 範囲が1つだけでは引かない（VAコネクトと同じ）
    assert shown and not s.connectors
    g.select_range(1, 1, 2, 2)          # B2:C3 を選び、Ctrl で E5:F6 を足して、範囲の中央から右へ引く
    g.add_range(4, 4, 5, 5)
    app.from_center_var.set(True)
    app.on_connect(RIGHT)
    k = s.connectors[0]
    assert k.start == (1, 1, 2, 2) and k.end == (4, 4, 5, 5)
    x0, y0, x1, y1 = s.range_box(1, 1, 2, 2)
    assert s.connector_path(k)[0] == ((x0 + x1) / 2, (y0 + y1) / 2)
    app.from_center_var.set(False)


def test_borders_on_separate_ranges(app, monkeypatch):
    """Ctrl＋クリック・ドラッグで離れた範囲を足し、外枠を範囲ごとに引く（2026-11-28 班長指示）。"""
    g, s = app.grid, app.current_sheet
    s.hlines.clear()
    s.vlines.clear()

    def at(r, c):                       # セルの中ほどを押したときの事象（画面の左上を表の左上とする）
        g.body.xview_moveto(0)
        g.body.yview_moveto(0)
        x0, y0, x1, y1 = g.cell_px(r, c)
        return SimpleNamespace(x=(x0 + x1) / 2, y=(y0 + y1) / 2)
    g._on_press(at(1, 1))               # B2:C3 をドラッグで選ぶ
    g._on_drag(at(2, 2))
    g._drag = None
    g._on_press(at(5, 4), add=True)     # Ctrl を押しながら E6:F6 をドラッグで足す
    g._on_drag(at(5, 5))
    g._drag = None
    assert g.ranges() == [(1, 1, 2, 2), (5, 4, 5, 5)]
    assert app.cell_info.cget("text").startswith("B2:C3,E6:F6")
    assert len(g.selected_cells()) == 6
    app.on_border("外枠")
    # 範囲ごとの外枠：B2:C3 の上下左右と、E6:F6 の上下左右。間（D 列・4〜5 行目）には引かない
    assert {(1, 1), (1, 2), (3, 1), (3, 2), (5, 4), (5, 5), (6, 4), (6, 5)} == set(s.hlines)
    assert {(1, 1), (2, 1), (1, 3), (2, 3), (5, 4), (5, 6)} == set(s.vlines)
    app.on_undo()                       # 元に戻すと、シートを写しに入れ替える
    s = app.current_sheet
    assert not s.hlines and not s.vlines
    shown = []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    g.add_range(8, 0, 8, 0)
    app.on_insert("row")                # 離れた範囲では、挿入しない（Excel と同じ）
    assert shown and s.text(9, 0) == ""
    g.select(0, 0)                      # ふつうにクリックすると、足した範囲はやめる
    assert g.ranges() == [(0, 0, 0, 0)]


def test_rows_cols_and_sizes(app):
    s = app.current_sheet
    s.set_text(3, 3, "架空")
    app.grid.select_range(1, 1, 2, 1)
    app.on_insert("row")
    assert s.text(5, 3) == "架空"
    app.on_delete_lines("row")
    assert s.text(3, 3) == "架空"
    app.on_insert("col")
    assert s.text(3, 4) == "架空"


def test_paste_tsv_is_pseudonymized(app):
    app.session.dictionary.register("架空太郎", "人名", "Ａ")
    app.grid.select(0, 0)
    app.clipboard_clear()
    app.clipboard_append('架空太郎\t"改行\n入り"\r\n三\t四\r\n')
    app.grid.body.focus_set()
    app.update()
    app.on_paste_cells()
    s = app.current_sheet
    assert (s.text(0, 0), s.text(0, 1), s.text(1, 0), s.text(1, 1)) == ("〔人名Ａ〕", "改行\n入り", "三", "四")


def test_sheets(app, monkeypatch):
    """テーブルのシートを切り替えると、表・選んでいた所・Ctrl+Z の記録が、シートごとに入れ替わる。"""
    from va_document.doctypes import TABLE_SHEET
    app.grid.select(2, 2)
    app.set_cell_text(2, 2, "一枚目")
    app.win.on_add_sheet(TABLE_SHEET)
    assert app.current_sheet.text(2, 2) == "" and app.grid.cursor == (0, 0)
    app.on_undo()                                       # 新しいシートには、戻すものがない
    app.set_cell_text(0, 0, "二枚目")
    app.win.show_sheet(0)
    assert app.current_sheet.text(2, 2) == "一枚目" and app.grid.cursor == (2, 2)
    app.on_undo()
    assert app.current_sheet.text(2, 2) == "" and app.session.sheets[1].table.text(0, 0) == "二枚目"
    app.on_redo()
    assert app.current_sheet.text(2, 2) == "一枚目"


def test_register_and_import_answer(app, monkeypatch, tmp_path):
    from va_document import file_ops
    s = app.current_sheet
    s.set_text(0, 0, "架空太郎")
    s.set_text(1, 0, "架空太郎の子")
    app.grid.select(0, 0)
    monkeypatch.setattr("va_document.ai_ops.EntryDialog", lambda parent, d, selected="", *a, **k: type("D", (), {"result": (selected, "人名", "Ａ")})())
    app.on_register()
    assert s.text(0, 0) == "〔人名Ａ〕" and s.text(1, 0) == "〔人名Ａ〕の子"
    app.on_undo()
    assert s.text(0, 0) == "架空太郎" if app.current_sheet is s else app.current_sheet.text(0, 0) == "架空太郎"
    app.on_redo()
    monkeypatch.setattr(file_ops.filedialog, "asksaveasfilename", lambda **k: str(tmp_path / "架空.pdf"))
    assert app.win.on_save()
    text = app.session.vamd_text()
    answer = text[text.index("===="):].replace("A2: 〔人名Ａ〕の子", "A2: 〔人名Ａ〕の長男")
    monkeypatch.setattr(messagebox, "showwarning", lambda *a, **k: None)
    assert app.win.take_in([(app.session.sheet, answer)], "AI の回答")
    assert app.current_sheet.text(1, 0) == "〔人名Ａ〕の長男" and (1, 0) in app.grid.changed_marks
    assert app.session.version == 2 and not app.session.is_modified()


def test_settings_and_preview(app):
    app.orientation_box.set("横")
    app.on_orientation()
    assert app.session.sheet.orientation == "Landscape"
    app.current_sheet.set_text(0, 0, "架空")
    app.win.preview_var.set(True)
    app.win.refresh()
    w, h = app.win._preview_doc.size(0)
    assert w > h
    app.orientation_box.set("縦")
    app.on_orientation()


def test_font_size_box(app, monkeypatch):
    """［字の大きさ］で、今のシートのセルの字の大きさを変える（Ctrl+Z で戻せる。シートを替えると、そのシートの大きさを出す）。"""
    from va_document.doctypes import TABLE_SHEET
    g = app.grid
    assert app.font_size_box.get() == "10.5"
    app.current_sheet.set_text(0, 0, "架空")
    app.font_size_box.set("８")                 # 全角の数字も受ける
    app.on_font_size()
    s = app.current_sheet
    assert s.font_size == 8.0 and app.font_size_box.get() == "8"
    assert abs(g.cell_font_px() - 8.0 * g.px_pt) < 1e-9
    shown = []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    app.font_size_box.set("100")                # 範囲の外は、知らせて元の値に戻す
    app.on_font_size()
    assert shown and app.current_sheet.font_size == 8.0 and app.font_size_box.get() == "8"
    app.win.on_add_sheet(TABLE_SHEET)
    assert app.font_size_box.get() == "10.5"    # 新しいシートは既定の大きさ
    app.win.show_sheet(0)
    assert app.font_size_box.get() == "8"
    app.on_undo()                               # 字の大きさを戻す
    assert app.current_sheet.font_size == 10.5 and app.font_size_box.get() == "10.5"


def test_zoom(app):
    """表示の倍率：セル・字・線を一緒に拡大する（画面だけ。PDF には関係しない。2026-11-28 班長指示）。"""
    g = app.grid
    x0, y0, x1, y1 = g.cell_px(2, 3)
    size = g.cell_font_px()
    app.win.zoom_box.set("150%")
    app.win.on_zoom()
    assert app.cfg.table_zoom == 150 and g.zoom == 1.5
    assert [round(v, 6) for v in g.cell_px(2, 3)] == [round(v * 1.5, 6) for v in (x0, y0, x1, y1)]
    assert abs(g.cell_font_px() - size * 1.5) < 1e-9
    app.zoom_by(1)
    assert app.cfg.table_zoom == 175 and app.win.zoom_box.get() == "175%"
    for _ in range(20):
        app.zoom_by(-1)
    assert app.cfg.table_zoom == 50
    app.set_zoom(100)
    assert g.cell_px(2, 3) == (x0, y0, x1, y1)


def test_size_boxes(app, monkeypatch):
    """［列の幅］［行の高さ］の欄をいつも出し、選んでいる列・行の値を見せる。Enter で、選んでいるすべての列・行に当てる
    （2026-11-28 班長指示）。"""
    g, s = app.grid, app.current_sheet
    g.select(1, 1)
    assert app.col_width_box.get() == "20" and app.row_height_box.get() == "8"
    app.col_width_box.delete(0, "end")
    app.col_width_box.insert(0, "３５．５")              # 全角も受ける
    app.on_size_box("col")
    assert s.col_widths[1] == 35.5 and s.col_widths[2] == 20.0
    g.select_range(1, 1, 2, 3)                          # B〜D 列：幅がそろっていないので空
    assert app.col_width_box.get() == ""
    g.add_range(5, 5, 5, 5)                             # Ctrl で足した F 列も
    app.col_width_box.insert(0, "12mm")
    app.on_size_box("col")
    app.row_height_box.delete(0, "end")
    app.row_height_box.insert(0, "10")
    app.on_size_box("row")
    assert [s.col_widths[c] for c in (1, 2, 3, 4, 5)] == [12.0, 12.0, 12.0, 20.0, 12.0]
    assert [s.row_heights[r] for r in (0, 1, 2, 3, 4, 5)] == [8.0, 10.0, 10.0, 8.0, 8.0, 10.0]
    assert app.col_width_box.get() == "12" and app.row_height_box.get() == "10"
    shown = []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    app.col_width_box.delete(0, "end")
    app.col_width_box.insert(0, "幅")                   # 数でなければ知らせて、元の値に戻す
    app.on_size_box("col")
    assert shown and app.col_width_box.get() == "12"
    app.on_undo()
    s = app.current_sheet
    assert s.row_heights[1] == 8.0 and s.col_widths[1] == 12.0


def test_drag_selected_columns_together(app):
    """列の名前で選んだ列の境目をドラッグすると、選んだ列をすべて同じ幅にする（Excel と同じ。2026-11-28 班長指示）。
    選んでいない列の境目なら、その列だけを変える。"""
    g, s = app.grid, app.current_sheet
    g.body.xview_moveto(0)
    g.cols_head.xview_moveto(0)
    g.rows_head.yview_moveto(0)
    app.update_idletasks()

    def head_x(c):
        return SimpleNamespace(x=g.cx(c) + (g.cx(c + 1) - g.cx(c)) / 2, y=5)

    def edge_x(c, dx=0):
        return SimpleNamespace(x=g.cx(c + 1) + dx, y=5)
    s.col_widths[2] = 30.0
    g._head_press(head_x(1), "col")                     # B 列を選び、Shift で D 列まで
    g._head_release(head_x(1), "col")
    g._head_press(head_x(3), "col", extend=True)
    g._head_release(head_x(3), "col")
    assert g.sel.full_lines("col", s) == {1, 2, 3}
    g._head_press(edge_x(2), "col")                     # C 列の右の境目を 10mm 右へ
    g._head_drag(edge_x(2, 10 * g.px_mm), "col")
    g._head_release(edge_x(2, 10 * g.px_mm), "col")
    assert [s.col_widths[c] for c in (0, 1, 2, 3, 4)] == [20.0, 40.0, 40.0, 40.0, 20.0]
    assert app.col_width_box.get() == "40"
    g._head_press(edge_x(5), "col")                     # 選んでいない F 列は、F 列だけ
    g._head_drag(edge_x(5, -5 * g.px_mm), "col")
    g._head_release(edge_x(5, -5 * g.px_mm), "col")
    assert s.col_widths[5] == 15.0 and s.col_widths[1] == 40.0
    g.select_range(1, 1, 3, 1)                          # 見出しで選んでいない（セルの範囲の）行は、その行だけ
    y = g.cy(2)
    g._head_press(SimpleNamespace(x=5, y=y), "row")
    g._head_drag(SimpleNamespace(x=5, y=y + 4 * g.px_mm), "row")
    g._head_release(SimpleNamespace(x=5, y=y + 4 * g.px_mm), "row")
    assert [s.row_heights[r] for r in (0, 1, 2)] == [8.0, 12.0, 8.0]
    app.on_undo()
    assert app.current_sheet.row_heights[1] == 8.0


def test_ribbon_border_menu_and_connector_group(app):
    """［罫線］のメニューは Excel と同じ項目・並び・アクセスキーで、アイコンが付く。コネクタの［線の種類］の一覧は、見本の
    アイコン付きで、選ぶとボタンの字が変わる（2026-11-28 班長指示）。"""
    m = app.border_menu
    labels = [m.entrycget(i, "label") if m.type(i) == "command" else "-" for i in range(m.index("end") + 1)]
    assert labels == ["下罫線(O)", "上罫線(P)", "左罫線(L)", "右罫線(R)", "-", "枠なし(N)", "格子(A)", "外枠(S)",
                      "太い外枠(T)", "-", "下二重罫線(B)", "下太罫線(H)", "-", "右下がり斜線(D)", "右上がり斜線(U)"]
    assert all(m.entrycget(i, "image") for i in range(m.index("end") + 1) if m.type(i) == "command")
    assert [c[0] for c in BORDER_COMMANDS if c] == [x.split("(")[0] for x in labels if x != "-"]
    groups = [g.title for g in app.win.ribbon.shown_groups()]
    assert "罫線" not in groups and "線を引く" not in groups and "コネクタ" in groups
    app.line_kind.set("二重線")
    assert str(app.line_kind_button.cget("text")) == "二重線" and app.line_kind_button.cget("image")
    menu = app.nametowidget(app.line_kind_button.cget("menu"))
    assert [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)] == ["細線", "点線", "太線", "二重線"]
    app.line_kind.set("細線")


def test_drawn_icons():
    from va_document import drawn_icons
    for name in drawn_icons.NAMES:
        for size in (16, 24, 40):
            im = drawn_icons.image(name, size)
            assert im.size == ((size * 2, size) if name.startswith("line_") else (size, size))
            assert im.getbbox() is not None          # 何か描いてある


def test_show_marks(app):
    """［表示］の［マークダウン］：入れると、セルの字を記号付きで出し、記号の字を青くする（2026-11-28 班長決定）。"""
    from va_document import theme
    from va_document.table import marks
    app.current_sheet.set_text(0, 0, ":-: **架空**")
    app.win.marks_var.set(True)
    app.win.on_toggle_marks()
    items = [app.grid.body.itemcget(i, "text") for i in app.grid.body.find_all() if app.grid.body.type(i) == "text"]
    assert "".join(items) == ":-: **架空**"
    blue = [app.grid.body.itemcget(i, "text") for i in app.grid.body.find_all()
            if app.grid.body.type(i) == "text" and app.grid.body.itemcget(i, "fill") == theme.ACCENT]
    assert "".join(blue) == ":-: ****" and app.cfg.show_marks
    assert marks.mark_positions("[原告]{5}") == {0, 3, 4, 5, 6}
    app.win.marks_var.set(False)
    app.win.on_toggle_marks()
    items = [app.grid.body.itemcget(i, "text") for i in app.grid.body.find_all() if app.grid.body.type(i) == "text"]
    assert "".join(items) == "架空"


def test_view_controls_above_table(app):
    """表示の切り替え［構文］［書式付き］と「倍率」は、テーブルの上の段（［パスをコピー］と同じ段）の右端に置く
    （メモ帳にならう。2026-12-06 班長指示。それまではリボンの「表示」の組）。押すと記号を出す・隠し、設定に覚える。"""
    import tkinter as tk
    from tkinter import ttk
    row = app.win._name_row
    syntax, formatted = app.win.marks_buttons["構文"], app.win.marks_buttons["書式付き"]
    assert app.win.marks_switch.master is row and app.win.zoom_box.master is row and app.win.copy_path_button.master is row
    assert [w.pack_info()["side"] for w in (app.win.zoom_box, app.win.zoom_label, app.win.marks_switch)] == ["right"] * 3
    # 段の高さは、［パスをコピー］より高くしない（左のシート・プレビューの題の段とそろえているため）
    for w in (app.win.marks_switch, app.win.zoom_box, app.win.zoom_label):
        assert w.winfo_reqheight() <= app.win.copy_path_button.winfo_reqheight(), w
    def descendants(w):
        for c in w.winfo_children():
            yield c
            yield from descendants(c)
    view = next(g for g in app.win.ribbon.shown_groups() if g.title == "表示").body
    assert not [w for w in descendants(view) if isinstance(w, ttk.Combobox)
                or isinstance(w, tk.Checkbutton) and str(w.cget("text")) == "マークダウン"]
    tips = {}
    for t in app.win._tooltips:
        tips.setdefault(t.widget, t.text)
    assert "記号" in tips[syntax] and "書式付きファイル" in tips[formatted] and "倍率" in tips[app.win.zoom_box]
    # 名前が入りきらないときは、後ろを「…」で省き、［パスをコピー］と右端を押し出さない
    app.win.deiconify()
    app.win.geometry("1400x700")
    app.win._vamd_name_text = "テーブル：" + "長い名前" * 60
    app.win._fit_vamd_name()
    app.update()
    try:
        assert str(app.win.doc_id_label.cget("text")).endswith("…") and app.win._vamd_name_tip.text == app.win._vamd_name_text
        b = app.win.copy_path_button
        assert b.winfo_width() >= b.winfo_reqwidth() and b.winfo_x() + b.winfo_width() <= app.win.marks_switch.winfo_x()
        app.win._update_title()
        app.update()
        assert not str(app.win.doc_id_label.cget("text")).endswith("…") and app.win._vamd_name_tip.text == ""
    finally:
        app.win.withdraw()
    app.current_sheet.set_text(0, 0, "**架空**")
    syntax.invoke()
    assert app.win.marks_var.get() is True and app.cfg.show_marks and "selected" in syntax.state()
    formatted.invoke()
    assert app.win.marks_var.get() is False and not app.cfg.show_marks and "selected" in formatted.state()
    items = [app.grid.body.itemcget(i, "text") for i in app.grid.body.find_all() if app.grid.body.type(i) == "text"]
    assert "".join(items) == "架空"


def test_autofit_by_double_click_on_boundary(app):
    """列の名前・行の番号の境目のダブルクリックで、幅・高さを字に合わせる（Excel と同じ。2026-11-29 班長指示）。"""
    grid, s = app.grid, app.current_sheet
    app.begin_change()
    s.set_text(0, 0, "相続関係説明図の長い見出し")
    s.set_text(0, 1, "住所")
    s.set_text(1, 1, "架空県架空市架空町一丁目")      # 折り返す設定でも、広い列では1行で出ている
    s.wrap.add((1, 1))
    s.set_text(2, 3, "折り返して出ている長い字。折り返して出ている長い字。")
    s.wrap.add((2, 3))
    s.col_widths[1] = 80.0
    s.row_heights[4] = 30.0
    app.changed()
    app.update()

    def double(axis, k, state=0):
        head = grid.cols_head if axis == "col" else grid.rows_head
        edge = (grid.cx if axis == "col" else grid.cy)(k + 1)
        pos = int(edge - (head.canvasx(0) if axis == "col" else head.canvasy(0)))
        event = SimpleNamespace(x=pos if axis == "col" else 5, y=5 if axis == "col" else pos, state=state)
        grid._head_double(event, axis)
        app.update()

    size_mm = s.font_size / MM
    double("col", 0)
    assert 13 * size_mm < s.col_widths[0] < 13 * size_mm + 2.5          # 13字が1行で入る幅（左右の余白を含む）
    double("col", 1)
    assert 12 * size_mm < s.col_widths[1] < 12 * size_mm + 2.5          # 1行で出ている字の長さに合わせる（見出しではなく）
    double("col", 3)
    assert s.col_widths[3] <= 20.0                                      # 折り返して出ている列は、広げない
    width = s.col_widths[2]
    double("col", 2)
    assert s.col_widths[2] == width                                     # 字のない列は変えない
    double("row", 4)
    assert s.row_heights[4] == DEFAULT_ROW_MM                           # 字のない行は既定の高さに戻す
    app.on_undo()
    assert app.current_sheet.row_heights[4] == 30.0                     # Ctrl+Z で戻せる
    app.on_redo()
    s = app.current_sheet
    assert s.row_heights[4] == DEFAULT_ROW_MM
    double("row", 2)
    assert s.row_heights[2] > DEFAULT_ROW_MM                            # 折り返した行がすべて入る高さ


def test_text_wrap_checkbox(app):
    """［文字列を折り返す］のチェックは、今のセルの設定を出し、押すと選んだセルに当たる。Ctrl+Z で戻る。"""
    g = app.grid
    g.select_range(0, 0, 1, 1)
    app.wrap_var.set(True)
    app.on_text_wrap()
    assert app.current_sheet.wrap == {(0, 0), (0, 1), (1, 0), (1, 1)}
    g.select(3, 3)
    assert not app.wrap_var.get()
    g.select(1, 1)
    assert app.wrap_var.get()
    app.wrap_var.set(False)
    app.on_text_wrap()
    assert (1, 1) not in app.current_sheet.wrap
    app.on_undo()
    assert (1, 1) in app.current_sheet.wrap and app.wrap_var.get()


def test_open_csv_from_screen(app, tmp_path, monkeypatch):
    """画面の［開く］で CSV を開くと、新しい文書になる。読めないときは知らせて、今の文書を残す。"""
    path = tmp_path / "架空.csv"
    path.write_bytes("架空,字\n".encode("utf-8"))
    app.win.open_path(path)
    assert app.current_sheet.text(0, 1) == "字" and app.win.title().startswith("＊新しい文書")
    assert "1 行 × 2 列" in app.status.cget("text")
    shown = []
    monkeypatch.setattr(messagebox, "showerror", lambda *a, **k: shown.append(a[1]))
    bad = tmp_path / "架空2.csv"
    bad.write_bytes(b"a\x00b")
    app.win.open_path(bad)
    assert shown and "字だけのファイルではない" in shown[0] and app.current_sheet.text(0, 1) == "字"


def test_large_table_draws_rows_when_scrolled(app):
    """字は見えている行の周りだけを描き、送ると、その行の字も描く（大きい表でも重くならないように。2026-11-29）。"""
    s = app.current_sheet
    s.insert_rows(s.rows, 340)
    for r in range(s.rows):
        s.set_text(r, 0, f"架{r}")
    app.grid.redraw()
    app.update_idletasks()

    def drawn():
        b = app.grid.body
        return "".join(b.itemcget(i, "text") for i in b.find_all() if b.type(i) == "text")

    assert "架0" in drawn() and "架399" not in drawn()
    app.grid._yview("moveto", 1.0)
    assert "架399" in drawn()
    app.grid._yview("moveto", 0.0)
    assert "架0" in drawn()


def test_marks_stay_inside_the_cell(app):
    """［マークダウン］を出すと記号の分だけ字が長くなるが、セルの中に収める（上下の行に重ならない。2026-11-29 班長指摘）。"""
    sh = app.current_sheet
    sh.col_widths[2] = 22.0
    sh.row_heights[3] = 6.35
    sh.set_text(3, 2, "--: ¥12,000,000")
    sh.wrap.add((3, 2))
    sh.set_text(4, 0, "架空の長い長い長い長い長い長い長い長い長い長い長い長い字" * 3)
    sh.set_text(4, 1, "隣")
    app.win.marks_var.set(True)
    app.win.on_toggle_marks()
    g = app.grid
    b = g.body
    for (r, c) in ((3, 2), (4, 0)):
        x0, y0, x1, y1 = g.cell_px(r, c)
        items = [i for i in b.find_all() if b.type(i) == "text" and x0 <= b.coords(i)[0] < x1
                 and y0 - 2 * g.px_mm < b.coords(i)[1] < y1]
        assert items
        assert all(b.bbox(i)[1] >= y0 - 3 and b.bbox(i)[3] <= y1 + 4 for i in items), (r, c)
        shown = "".join(b.itemcget(i, "text") for i in items)
        assert shown == "--: ¥12,000,000" if c == 2 else shown.endswith("…")
    app.win.marks_var.set(False)
    app.win.on_toggle_marks()


def test_row_height_grows_for_wrapped_and_multiline_cells(app):
    """折り返した字・改行した字が入らない行は、高さを自動で広げる（2026-11-29 班長指示）。縮めず、利用者が行の高さを変えた
    行は広げ直さない。Ctrl+Z で戻る。"""
    from va_document.table.textlayout import LINE_GAP
    from va_document.table.sheet import MM
    sh = app.current_sheet
    base = sh.row_heights[0]
    app.set_cell_text(0, 0, "架空の長い長い長い長い字")
    assert sh.row_heights[0] == base                     # 折り返さない1行の字では変えない
    app.grid.select(0, 0)
    app.wrap_var.set(True)
    app.on_text_wrap()
    grown = app.current_sheet.row_heights[0]
    lines = app.session.layouts()[0].cell_glyphs[(0, 0)]
    n = len({round(g.y, 1) for g in lines})
    assert n >= 3 and grown >= n * app.current_sheet.font_size * LINE_GAP / MM - 0.1 and "行の高さ" in app.status.cget("text")
    app.on_undo()
    assert app.current_sheet.row_heights[0] == base
    app.set_cell_text(1, 0, "1行目\n2行目\n3行目")
    assert app.current_sheet.row_heights[1] > base        # セルの中の改行も
    sh = app.current_sheet
    app.begin_change()
    sh.row_heights[1] = 5.0                              # 利用者が高さを変えた行は、広げ直さない
    app.changed()
    assert app.current_sheet.row_heights[1] == 5.0
    app.grid.select(1, 1)
    app.set_cell_text(3, 3, "架空")                       # ほかの行を直しても、変えない
    assert app.current_sheet.row_heights[1] == 5.0


def test_row_height_uses_longer_of_symbol_and_real_name(app):
    """画面の記号の字と、PDF の実名の字の両方が入る高さにする。"""
    sh = app.current_sheet
    sh.col_widths[0] = 30.0
    sh.wrap.add((0, 0))
    app.session.dictionary.register("架", "人名", "とても長い記号の字です")
    app.set_cell_text(0, 0, "架")
    sh = app.current_sheet
    assert sh.text(0, 0) == "〔人名とても長い記号の字です〕" and sh.row_heights[0] > 8.0


def test_page_boxes_and_preview(app):
    """レイアウトの［横］［縦］でページ数を決める。プレビューは分けた形に並べ、クリックでそのセルを選ぶ。Ctrl+Z で戻る。"""
    sh = app.current_sheet
    sh.insert_rows(sh.rows, 140)
    for r in range(200):
        sh.set_text(r, 0, f"字{r}")
    app.pages_tall_box.set("3")
    app.on_pages("pages_tall")
    assert app.current_sheet.pages_tall == 3 and "縦 3 ページ" in app.status.cget("text")
    app.win.preview_var.set(True)
    app.canvas.configure(width=600, height=800)
    app.update_idletasks()
    app.win.refresh()
    assert len(app._preview_places) == 3 and "1〜3 / 3" in app.win.page_label.cget("text")
    x0, y0, w, h, zoom, k = app._preview_places[1]
    lay = app._preview_layouts[k]
    r = lay.row_range[0] + 2
    left, top, right, bottom = lay.cell_rect(r, 0)

    class Event:
        x = x0 + (left + right) / 2 * zoom - app.canvas.canvasx(0)
        y = y0 + (top + bottom) / 2 * zoom - app.canvas.canvasy(0)

    app.on_preview_click(Event())
    assert app.grid.cursor == (r, 0)
    app.pages_tall_box.set("99")
    from tkinter import messagebox
    shown = []
    original = messagebox.showinfo
    messagebox.showinfo = lambda *a, **k: shown.append(a[1])
    try:
        app.on_pages("pages_tall")
    finally:
        messagebox.showinfo = original
    assert shown and app.current_sheet.pages_tall == 3 and app.pages_tall_box.get() == "3"
    app.on_undo()
    assert app.current_sheet.pages_tall == 1


def test_current_row_in_table_and_preview(app, monkeypatch):
    """カーソルのある行の地を、表では表の幅いっぱいに、プレビューではその行を置いたページの本文の幅の帯に、薄い灰色にする（VA Document の
    現在行と同じ色。2026-12-02 班長指示）。白紙のシートでは付けない。プレビューの帯が見えていなければ、見える所へ送る。"""
    from va_document import theme
    g, sh = app.grid, app.current_sheet
    app.win.preview_var.set(True)
    # 試験では画面に出さないので、プレビューの欄の大きさを決めておく
    monkeypatch.setattr(app.canvas, "winfo_width", lambda: 600)
    monkeypatch.setattr(app.canvas, "winfo_height", lambda: 800)
    app.win.refresh()
    g.select(2, 1)
    assert not g.body.find_withtag("curline") and not app.canvas.find_withtag("currow")     # 白紙
    sh.insert_rows(sh.rows, 140)
    for r in range(200):
        sh.set_text(r, 0, f"字{r}")
    app.pages_tall_box.set("3")
    app.on_pages("pages_tall")
    app.win.refresh()
    app.canvas.yview_moveto(0)
    g.select(2, 1)
    (item,) = g.body.find_withtag("curline")
    assert g.body.coords(item) == [0, g.cy(2), g.cx(sh.cols), g.cy(3)]
    assert g.body.itemcget(item, "fill") == theme.CURRENT_LINE_BG
    assert g.body.find_all()[0] == item         # いちばん下（セルの境目の線・選んだ範囲の地・字の下）
    g.select(150, 0)
    (item,) = g.body.find_withtag("curline")
    assert g.body.coords(item)[1] == g.cy(150)
    # プレビュー：150 行目のあるページにだけ帯があり、そのページが見えている。帯の字のない所は灰色
    lays = app._preview_layouts
    (place,) = [p for p in app._preview_places if lays[p[5]].row_range[0] <= 150 < lays[p[5]].row_range[1]]
    x0, y0, w, h, zoom, k = place
    (band,) = app.canvas.find_withtag("currow")
    bx, by = app.canvas.coords(band)
    lay = lays[k]
    assert abs(by - (y0 + lay.cell_rect(150, 0)[1] * zoom)) <= 1 and x0 <= bx < x0 + w
    # 帯の幅は、表の幅ではなく本文の幅（左右の余白の間。表の現在行が行の全体に付くのと合わせる）
    assert abs(bx - (x0 + lay.margins[2] * zoom)) <= 1
    assert abs(app._current_row_images[0].width() - (lay.page_w - lay.margins[2] - lay.margins[3]) * zoom) <= 2
    view_top = app.canvas.canvasy(0)          # 帯のところまで送った
    assert 0 < view_top <= by < view_top + 800
    image = app._current_row_images[0]
    hex_color = "#%02x%02x%02x" % tuple(image.get(image.width() - 2, image.height() // 2))
    assert hex_color == theme.CURRENT_LINE_BG
    # プレビューを隠しているときは描かない
    monkeypatch.setattr(app.win, "preview_shown", lambda: False)
    g.select(3, 0)
    assert not app.canvas.find_withtag("currow")


def test_title_lines_from_right_click_menu(app):
    """右クリックのメニューで見出しの行・列を決め、もう一度選ぶとやめる。表の番号・名前に青い帯が付き、Ctrl+Z で戻る。"""
    g, sh = app.grid, app.current_sheet
    g.anchor, g.cursor, g.areas = (0, 0), (1, sh.cols - 1), []
    app.on_title_lines("row")
    sh = app.current_sheet
    assert sh.title_rows == (0, 1) and app.is_title_lines("row")
    assert g.rows_head.find_withtag("title") and not g.cols_head.find_withtag("title")
    labels = lambda m: [m.entrycget(i, "label") for i in range(m.index("end") + 1) if m.type(i) == "checkbutton"]
    assert labels(app.cell_menus["row"]) == ["この行を各ページの見出しにする"]
    assert labels(app.cell_menus["col"]) == ["この列を各ページの見出しにする"]
    assert len(labels(app.cell_menus[None])) == 2
    g.select(1, 2)
    app.on_title_lines("col")
    assert app.current_sheet.title_cols == (2, 2)
    app.on_title_lines("row")                           # 見出しの中の行で選ぶと、やめる
    assert app.current_sheet.title_rows is None and app.current_sheet.title_cols == (2, 2)
    app.on_undo()
    assert app.current_sheet.title_rows == (0, 1)


def test_title_dialog_sets_sheet_title_and_registers(app, monkeypatch):
    """［表題］は、セルではなくシートの表題を決める。画面で選んだ語は、その場で仮名化できる。"""
    from va_document.table import table_ops

    class Registered:
        def __init__(self, parent, dictionary, selected="", entry=None, planner=None):
            self.result = (selected, "人名", "Ａ")

    monkeypatch.setattr("va_document.ai_ops.EntryDialog", Registered)

    def dialog(parent, title, text, align, note, register=None):
        assert title == "表題" and align is None
        new = register(parent, "架空太郎", "被相続人 架空太郎")

        class Done:
            result = (new, "")
        return Done()

    monkeypatch.setattr(table_ops, "AreaDialog", dialog)
    app.on_title()
    sh = app.current_sheet
    assert sh.title == "被相続人 〔人名Ａ〕" and not sh.cells
    assert app.session.dictionary.find("〔人名Ａ〕").word == "架空太郎"


def test_find_with_real_name(app):
    """検索に仮名化した語（実名）を入れても、セルの記号を探す（VA Document と同じ。2026-11-30 班長指示）。置換も同じ。"""
    s = app.current_sheet
    app.begin_change()
    s.set_text(3, 2, "被相続人 架空太郎")
    s.set_text(5, 1, "架空花子")
    app.changed()
    app.session.dictionary.register("架空太郎", "人名", "Ａ")
    app.session.pseudonymize_sheets()
    s = app.current_sheet
    assert s.text(3, 2) == "被相続人 〔人名Ａ〕"
    app.grid.select(0, 0)
    app.win.on_find(True)
    dlg = app.win._find_dialog
    dlg.withdraw()
    try:
        dlg.find_var.set("架空太郎")
        assert dlg.find() and app.grid.cursor == (3, 2)
        app.grid.select(0, 0)
        dlg.find_var.set("架空太郎 　\r\n")      # PDF やセルから写して貼った字（後ろに区切りの空白・改行が付く）
        assert dlg.find() and app.grid.cursor == (3, 2)
        app.grid.select(0, 0)
        dlg.find_var.set("﻿架空​太郎‎")     # ウェブやチャットの画面から写した字（幅のない字が混じる）
        assert dlg.find() and app.grid.cursor == (3, 2)
        dlg.find_var.set("太郎")                     # 実名の一部は、記号の中にないので見つからない（VA Document と同じ）
        assert not dlg.find()
        dlg.find_var.set("架空太郎")
        dlg.replace_var.set("架空一郎")
        dlg.replace_all()
        assert app.current_sheet.text(3, 2) == "被相続人 架空一郎"
    finally:
        dlg.close()


def test_ctrl_arrow_jumps_like_excel(app):
    """Ctrl+矢印：字の続きの端へ。端や空きからは次の字へ。字がなければ表の端へ。Shift を足すと範囲を広げる。"""
    g, sh = app.grid, app.current_sheet
    for r in (0, 1, 2, 5, 6):
        sh.set_text(r, 0, "架空")
    sh.set_text(0, 3, "架空")
    g.redraw()
    down = []
    r = 0
    for _ in range(4):
        r = g.jump(r, 0, 1, 0)[0]
        down.append(r)
    assert down == [2, 5, 6, sh.rows - 1]
    assert g.jump(sh.rows - 1, 0, -1, 0) == (6, 0) and g.jump(6, 0, -1, 0) == (5, 0) and g.jump(5, 0, -1, 0) == (2, 0)
    assert g.jump(0, 0, 0, 1) == (0, 3) and g.jump(0, 3, 0, 1) == (0, sh.cols - 1) and g.jump(0, 0, 0, -1) == (0, 0)

    class Event:
        keysym, state, char = "Down", 0x4, ""

    g.select(0, 0)
    assert g._on_key(Event()) == "break" and g.cursor == (2, 0) and g.ranges() == [(2, 0, 2, 0)]
    Event.state = 0x5                                   # Ctrl+Shift
    g._on_key(Event())
    assert g.cursor == (5, 0) and g.selection() == (2, 0, 5, 0)


def test_large_table_draws_only_visible_rows(app):
    """大きい表でも、字は見えている行の周りだけを描き、送ったら足して、離れた行は消す（矢印キーが重くならないように）。"""
    g, sh = app.grid, app.current_sheet
    sh.insert_rows(sh.rows, 600 - sh.rows)
    for r in range(600):
        sh.set_text(r, 0, f"架空{r}")
    g.redraw()
    first, last = g._drawn_rows
    assert first == 0 and last < 599 and not g.body.find_withtag("row599")
    g._yview("moveto", 1.0)
    first, last = g._drawn_rows
    assert last == 599 and g.body.find_withtag("row599") and not g.body.find_withtag("row0")
    drawn = len(g.body.find_withtag("text"))
    g.select(598, 0)                                    # 選ぶだけでは、字を描き直さない
    assert len(g.body.find_withtag("text")) == drawn and g.body.find_withtag("sel")
    texts = [g.body.itemcget(i, "text") for i in g.body.find_withtag("row598")]
    assert "".join(texts) == "架空598"


def test_register_many_cells(app, monkeypatch):
    """複数のセルを選んで仮名化すると、選んだセルの字のすべてを仮名化する。同じ字は同じ記号、違う字は枝番。改行のある
    セルは仮名化せず、知らせる。"""
    from va_document.table import ai_ops
    g, sh = app.grid, app.current_sheet
    for k, text in enumerate(("架空太郎", "架空花子", "架空太郎", "**架空一郎**", "架空\n二郎")):
        sh.set_text(k, 0, text)
    sh.set_text(0, 2, "架空花子の長男")                    # 選んでいないセルの同じ字も記号になる
    g.redraw()
    asked, told = [], []

    class Many:
        def __init__(self, parent, words, dictionary):
            asked.append(words)
            self.result = ("人名", "Ａ")

    monkeypatch.setattr(ai_ops, "RegisterManyDialog", Many)
    monkeypatch.setattr(ai_ops.messagebox, "showinfo", lambda title, text, **kw: told.append(text))
    g.select(0, 0)
    g.select(4, 0, extend=True)
    app.on_register()
    sh = app.current_sheet
    assert asked == [["架空太郎", "架空花子", "架空一郎"]]
    d = app.session.dictionary
    a, b, c = (d.entries[w].token for w in asked[0])
    assert len({a, b, c}) == 3 and all(t.startswith("〔人名Ａ－") for t in (a, b, c))
    assert [sh.text(r, 0) for r in range(4)] == [a, b, a, f"**{c}**"]
    assert sh.text(4, 0) == "架空\n二郎" and sh.text(0, 2) == f"{b}の長男"
    assert told and "改行のあるセル" in told[0] and "A5" in told[0]
    app.on_undo()
    assert app.current_sheet.text(0, 0) == "架空太郎" and not app.session.dictionary.entries


def test_filter_button_and_hidden_rows(app, monkeypatch):
    """見出しの行に▼を出し、絞り込んだ行は画面で隠す（矢印・選択・コピー・貼り付けは飛ばす）。行の挿入は断り、並べ替えは
    Ctrl+Z で戻せる。"""
    from va_document.table import filter_ops, table_ops
    g, sh = app.grid, app.current_sheet
    for r, (a, b) in enumerate((("種類", "金額"), ("預金", "300"), ("土地", "100"), ("預金", "200"))):
        sh.set_text(r, 0, a)
        sh.set_text(r, 1, b)
    g.redraw()
    assert not g.body.find_withtag("filterbtn")
    g.select(0, 0)
    app.on_title_lines("row")
    assert g.body.find_withtag("filterbtn") and "▼" in app.status.cget("text")

    class Choose:
        answer = ("filter", {"預金"})

        def __init__(self, *args):
            self.result = Choose.answer

    monkeypatch.setattr(filter_ops, "FilterDialog", Choose)
    x0, y0, x1, y1 = g.filter_button_box(0)
    assert g._hit_filter_button((x0 + x1) / 2, (y0 + y1) / 2) == 0
    app.on_filter_button(0)
    assert sh.hidden == {2} and g.cy(2) == g.cy(3) and not g.body.find_withtag("row2")
    assert "3 行のうち 2 行" in app.status.cget("text")
    g.select(1, 0)

    class Down:
        keysym, state, char = "Down", 0, ""

    g._on_key(Down())
    assert g.cursor == (3, 0)
    g.select(1, 0)
    g.select(3, 1, extend=True)
    assert (2, 0) not in g.selected_cells() and app.selected_lines("row") == [1, 3]
    app.on_copy_cells()
    assert app.clipboard_get().split() == ["預金", "300", "預金", "200"]
    app.clipboard_clear()
    app.clipboard_append("甲\r\n乙\r\n")
    g.select(1, 0)
    app.on_paste_cells()
    sh = app.current_sheet
    assert [sh.text(r, 0) for r in (1, 2, 3)] == ["甲", "土地", "乙"]
    app.on_undo()
    told = []
    monkeypatch.setattr(table_ops.messagebox, "showinfo", lambda title, text, **kw: told.append(text))
    sh = app.current_sheet
    rows = sh.rows
    app.on_insert("row")
    assert told and "フィルタで行を隠している間" in told[-1] and "この列のフィルタを解除" in told[-1]
    assert app.current_sheet.rows == rows
    app.grid.select(0, 0)
    assert app.find_here(re.compile("預金"), True, False) and app.grid.cursor == (1, 0)
    assert not app.find_here(re.compile("土地"), True, True)    # 検索は、隠れた行を探さない
    # フィルタは画面だけ：構文ファイルにも PDF にも関係せず、保存していない変更にも数えない（2026-11-29 班長指示）
    sh = app.current_sheet
    assert "[HIDDEN]" not in app.session.vamd_text() and "土地" in app.session.vamd_text()
    state = app.session._state()
    Choose.answer = ("clear", None)
    app.on_filter_button(0)
    assert not app.current_sheet.hidden and not app.current_sheet.filters and app.session._state() == state
    assert "解除して" in app.status.cget("text")
    Choose.answer = ("asc", None)
    app.on_filter_button(1)
    assert [app.current_sheet.text(r, 1) for r in (1, 2, 3)] == ["100", "200", "300"]
    app.on_undo()
    assert [app.current_sheet.text(r, 1) for r in (1, 2, 3)] == ["300", "100", "200"]


def test_filter_is_kept_by_undo_and_dropped_without_button(app, monkeypatch):
    """「元に戻す」はフィルタを変えない（仮名化を戻しても、同じ行を見せる）。▼がなくなれば、フィルタを解除して全部の行を出す。"""
    from va_document.table import filter_ops
    g, sh = app.grid, app.current_sheet
    for r, row in enumerate((("種類", "金額"), ("預金", "1"), ("土地", "2"), ("預金", "3"))):
        for c, text in enumerate(row):
            sh.set_text(r, c, text)
    sh.title_rows = (0, 0)
    g.redraw()

    class Choose:
        def __init__(self, *args):
            self.result = ("filter", {"預金"})

    monkeypatch.setattr(filter_ops, "FilterDialog", Choose)
    app.begin_change()                                  # 仮名化する
    app.session.dictionary.register("預金", "その他", "Ａ")
    app.session.pseudonymize_sheets()
    app.changed()

    class ChooseToken(Choose):
        def __init__(self, *args):
            self.result = ("filter", {"〔その他Ａ〕"})

    monkeypatch.setattr(filter_ops, "FilterDialog", ChooseToken)
    app.on_filter_button(0)
    assert app.current_sheet.hidden == {2}
    app.on_undo()                                       # 仮名化を戻す。フィルタは、同じ行を見せたまま
    assert app.current_sheet.text(1, 0) == "預金" and app.current_sheet.hidden == {2}
    assert app.current_sheet.filters == {0: {"預金"}}
    app.on_redo()
    assert app.current_sheet.hidden == {2} and app.current_sheet.filters == {0: {"〔その他Ａ〕"}}
    app.set_cell_text(0, 0, "")                         # フィルタを掛けた列の▼がなくなる
    sh = app.current_sheet
    assert not sh.hidden and not sh.filters and "フィルタを解除しました" in app.status.cget("text")


def test_unregister_many_cells(app, monkeypatch):
    """選んだセル（字のあるもの）のすべてが仮名化されている範囲でボタンを押すと、確かめてから、まとめて解除する。表の同じ
    記号は、選んでいないセルも元の語に戻る。仮名化していないセルが混じれば、仮名化する。"""
    from va_document.table import ai_ops
    g, sh = app.grid, app.current_sheet
    d = app.session.dictionary
    d.register("架空太郎", "人名", "Ａ")
    d.register("架空花子", "人名", "Ｂ")
    sh.set_text(0, 0, "〔人名Ａ〕")
    sh.set_text(1, 0, "妻\n**〔人名Ｂ〕**")              # 記号のほかの字があっても、仮名化されたセル
    sh.set_text(3, 0, "〔人名Ａ〕")
    sh.set_text(0, 2, "〔人名Ｂ〕の長男")                  # 選んでいないセル
    g.redraw()
    asked = []
    answer = [False]
    monkeypatch.setattr(ai_ops.messagebox, "askyesno", lambda title, text, **kw: (asked.append(text), answer[0])[1])
    g.select(0, 0)
    g.select(3, 0, extend=True)                         # 空のセル（A3）を含む
    app.on_register()
    assert "2 個の仮名化を解除しますか" in asked[-1] and "架空花子" in asked[-1]
    assert app.current_sheet.text(0, 0) == "〔人名Ａ〕" and len(app.session.dictionary.entries) == 2     # いいえ
    answer[0] = True
    app.on_register()
    sh = app.current_sheet
    assert [sh.text(r, 0) for r in (0, 1, 3)] == ["架空太郎", "妻\n**架空花子**", "架空太郎"]
    assert sh.text(0, 2) == "架空花子の長男" and not app.session.dictionary.entries
    app.on_undo()
    sh = app.current_sheet
    assert sh.text(0, 0) == "〔人名Ａ〕" and len(app.session.dictionary.entries) == 2
    g.select(1, 0)                                      # 1つのセルでも同じ（記号のほかの字があっても）
    app.on_register()
    assert "「架空花子」は 〔人名Ｂ〕" in asked[-1] and app.current_sheet.text(1, 0) == "妻\n**架空花子**"
    app.on_undo()
    app.current_sheet.set_text(2, 0, "架空一郎")          # 仮名化していないセルが混じる
    app.grid.redraw()
    seen = []

    class Register:
        def __init__(self, parent, dictionary, selected="", entry=None, planner=None):
            seen.append(selected)
            self.result = None

    monkeypatch.setattr("va_document.ai_ops.EntryDialog", Register)
    count = len(asked)
    app.grid.select(0, 0)
    app.grid.select(3, 0, extend=True)
    app.on_register()
    assert seen == ["架空一郎"] and len(asked) == count


def test_unregister_from_right_click_menu(app, monkeypatch):
    """右クリックの［選択範囲の仮名化を解除…］は、仮名化していないセルが混じっていても、選んだ範囲の記号を解除する。記号が
    なければ、使えない。"""
    from va_document.table import ai_ops
    g, sh = app.grid, app.current_sheet
    d = app.session.dictionary
    d.register("架空太郎", "人名", "Ａ")
    d.register("架空花子", "人名", "Ｂ")
    sh.set_text(0, 0, "氏名")
    sh.set_text(1, 0, "〔人名Ａ〕")
    sh.set_text(1, 1, "〔人名Ｂ〕")                       # 選んでいない列
    g.redraw()
    for menu in app.cell_menus.values():
        menu.tk_popup = lambda *a: None                 # 画面に出さずに、項目の状態だけを確かめる
    state = lambda: str(app.cell_menus[None].entrycget("選択範囲の仮名化を解除…", "state"))
    g.select(0, 0)
    app.show_cell_menu(0, 0)
    assert state() == "disabled" and app.selected_tokens() == []
    g.select(1, 0, extend=True)
    app.show_cell_menu(0, 0)
    assert state() == "normal" and app.selected_tokens() == ["〔人名Ａ〕"]
    asked = []
    monkeypatch.setattr(ai_ops.messagebox, "askyesno", lambda title, text, **kw: (asked.append(text), True)[1])
    app.on_unregister_cells()
    sh = app.current_sheet
    assert sh.text(1, 0) == "架空太郎" and sh.text(1, 1) == "〔人名Ｂ〕" and "架空太郎" in asked[-1]
    assert [e.word for e in app.session.dictionary.entries.values()] == ["架空花子"]
    for menu in app.cell_menus.values():
        del menu.tk_popup


def test_filter_dialog_like_va_filing(app, monkeypatch):
    """フィルタの画面は VA Filing と同じ作り：値を探す欄、すべて選ぶ・外す（見えている値だけ）、選んだ数、何も選ばなければ
    OK を押せない、すべて選んで OK ならその列のフィルタを外す。"""
    from va_document.table import dialogs
    monkeypatch.setattr(dialogs.FilterDialog, "run", lambda self: None)
    d = dialogs.FilterDialog(app, "氏名", ["高橋", "髙橋花子", "サーバー", ""], {"高橋", "サーバー"})
    try:
        assert d.title() == "フィルタ" and d.note.cget("text") == "4 個の値のうち 2 個を選んでいます"
        assert [d.tree.item(i, "text") for i in d.tree.get_children()][-1] == "☐  （空白）"
        d.search_var.set("たかはし")
        assert d.shown_values() == []
        d.search_var.set("髙")                                  # 異字体は同じ
        assert d.shown_values() == ["高橋", "髙橋花子"]
        d.set_all(True)
        assert d.checked == {"高橋", "髙橋花子", "サーバー"}
        d.set_all(False)
        assert d.checked == {"サーバー"}
        d.search_var.set("")
        d.set_all(False)
        assert "disabled" in d.ok_button.state()
        d.accept()                                              # 何も選んでいなければ、閉じない
        assert d.result is None and d.winfo_exists()
        d.set_all(True)
        d.accept()
        assert d.result == ("clear", None)
    finally:
        if d.winfo_exists():
            d.destroy()
    d = dialogs.FilterDialog(app, "氏名", ["甲", "乙"], {"甲"})
    d.accept()
    assert d.result == ("filter", {"甲"})


def test_ribbon_number_boxes_are_right_aligned(app):
    """リボンの数値の欄は右揃え（2026-11-29 班長指示）。"""
    for box in (app.pages_wide_box, app.pages_tall_box, app.col_width_box, app.row_height_box, app.font_size_box,
                app.win.zoom_box):
        assert str(box.cget("justify")) == "right"



def test_border_menu_diagonals(app, monkeypatch):
    """［罫線］の［右下がり斜線］［右上がり斜線］：選んだ範囲（Ctrl で足した範囲も、範囲ごと）の全体の対角に引き、もう一度
    選ぶと消す。両方を引けば×になる（［×］の項目は置かない）。［枠なし］でも消え、Ctrl+Z で戻せる。フィルタで行を隠して
    いる間は断る（2026-12-05 班長指示）。"""
    from va_document.table.sheet_lines import DIAG_DOWN, DIAG_UP
    g, s = app.grid, app.current_sheet
    s.diagonals.clear()
    g.select_range(1, 1, 2, 2)
    g.add_range(5, 4, 5, 4)
    app.on_border("右下がり斜線")
    assert "［右下がり斜線］を引きました" in app.status.cget("text") and g.body.find_withtag("line")
    app.on_border("右上がり斜線")
    assert s.diagonals == [(1, 1, 2, 2, DIAG_DOWN), (5, 4, 5, 4, DIAG_DOWN), (1, 1, 2, 2, DIAG_UP), (5, 4, 5, 4, DIAG_UP)]
    g.select(2, 2)
    app.on_border("右上がり斜線")       # 箱の中のセルを選んで選ぶと、その箱のその向きの斜線を消す
    assert s.diagonals == [(1, 1, 2, 2, DIAG_DOWN), (5, 4, 5, 4, DIAG_DOWN), (5, 4, 5, 4, DIAG_UP)]
    assert "［右上がり斜線］を消しました" in app.status.cget("text")
    app.on_undo()
    s = app.current_sheet
    assert len(s.diagonals) == 4
    g.select_range(5, 3, 8, 4)
    app.on_border("枠なし")
    assert s.diagonals == [(1, 1, 2, 2, DIAG_DOWN), (1, 1, 2, 2, DIAG_UP)]
    s.hidden = {9}
    shown = []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    g.select(8, 8)
    app.on_border("右下がり斜線")
    assert shown and "斜線を引くことは" in shown[0] and not any(d[:4] == (8, 8, 8, 8) for d in s.diagonals)
    s.hidden = set()
    s.diagonals.clear()
    app.grid.redraw()


def test_connector_cross_check(app):
    """「コネクタ」の［×を付ける］（チェック）：入れて［右へ引く］［下へ引く］で引くと、線の中央に×が付く。引いたら、チェックを
    外す（2026-12-05 班長指示）。"""
    g = app.grid
    s = app.current_sheet
    s.connectors.clear()
    assert app.cross_var.get() is False
    g.select(1, 1)
    g.add_range(1, 3, 1, 3)
    app.cross_var.set(True)
    app.on_connect(RIGHT)
    assert s.connectors[0].cross and "中央に×" in app.cell_info.cget("text")
    assert len(g.body.find_withtag("line")) == 3
    assert app.cross_var.get() is False         # 引いたら外す（次の線に×が付かないように）
    g.select(1, 1)
    g.add_range(4, 1, 4, 1)
    app.on_connect(DOWN)
    assert not s.connectors[1].cross
    s.connectors.clear()
    app.grid.redraw()


def test_fill_down_and_right(app):
    """Ctrl+D は上のセル、Ctrl+R は左のセルを写す（2026-12-13 班長指示。動きは、この PC の Excel で確かめたものと同じ）。"""
    g, s = app.grid, app.current_sheet

    def reset():
        for r in range(6):
            for c in range(5):
                s.set_text(r, c, f"{r}{c}")

    def press(key):                     # 隠した画面にはキーが届かないことがあるので、処理を直接呼ぶ
        app.on_fill({"d": "row", "r": "col"}[key])

    reset()
    s.set_text(1, 1, "--: **架空**")
    s.wrap.add((1, 1))
    g.select(2, 1)
    press("d")                          # セル1つ：上のセル（書式の記号と折り返しも）
    assert s.text(2, 1) == "--: **架空**" and (2, 1) in s.wrap and s.text(3, 1) == "31"
    app.on_undo()
    s = app.current_sheet
    assert s.text(2, 1) == "21" and (2, 1) not in s.wrap
    press("r")                          # セル1つ：左のセル
    assert s.text(2, 1) == "20"
    reset()
    g.select_range(2, 1, 2, 3)          # 1行の範囲：上の行
    press("d")
    assert [s.text(2, c) for c in range(5)] == ["20", "11", "12", "13", "24"]
    reset()
    g.select_range(1, 1, 3, 2)          # 2行以上の範囲：いちばん上の行を、残りの行に
    press("d")
    assert [[s.text(r, c) for c in (1, 2)] for r in range(5)] == [["01", "02"]] + [["11", "12"]] * 3 + [["41", "42"]]
    reset()
    g.select_range(1, 1, 2, 3)          # 2列以上の範囲：いちばん左の列を、残りの列に
    press("r")
    assert [[s.text(r, c) for c in range(5)] for r in (1, 2)] == [["10", "11", "11", "11", "14"], ["20", "21", "21", "21", "24"]]
    reset()
    s.set_text(1, 1, "")                # 空のセルも写す
    g.select(2, 1)
    press("d")
    assert s.text(2, 1) == ""
    reset()
    undo = len(app._undo)
    g.select(0, 0)                      # いちばん上・左では何もしない
    press("d")
    press("r")
    assert s.text(0, 0) == "00" and len(app._undo) == undo
    s.hidden = {2, 3}                   # フィルタで隠れた行は、写す元にも先にもしない
    g.select(4, 1)
    press("d")
    assert s.text(4, 1) == "11"
    s.hidden = {2, 3}                   # （▼のない表なので、表を変えると解除される）
    g.select_range(1, 2, 5, 2)
    press("d")
    assert [s.text(r, 2) for r in range(6)] == ["02", "12", "22", "32", "12", "12"]
    s.hidden = set()
    assert all(app.win.bind(f"<Control-Key-{k}>") for k in "dDrR")


def _pick(app, button, label):
    """配置の一覧（メニュー）の項目を選ぶ。"""
    menu = app.nametowidget(button.cget("menu"))
    menu.invoke(next(i for i in range(menu.index("end") + 1) if menu.entrycget(i, "label") == label))


def test_alignment_lists(app):
    """「書式」の左右・上下の配置は、2つのドロップダウンリスト。既定は左・中央で、今のセルの配置を出す（2026-12-13 班長指示。
    上下の既定は、2026-12-15 班長指示で上から中央に改め、記号は中央に付けず、上に付けるようにした）。"""
    g, s = app.grid, app.current_sheet
    shown = lambda: (app.align_button.cget("text"), app.valign_button.cget("text"))
    for button, labels in ((app.align_button, ["左", "中央", "右"]), (app.valign_button, ["上", "中央", "下"])):
        menu = app.nametowidget(button.cget("menu"))
        assert [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)] == labels
        assert all(menu.entrycget(i, "image") for i in range(menu.index("end") + 1))
    app.begin_change()
    s.set_text(1, 1, "->2 架空")
    app.changed()
    g.select(1, 1)
    assert shown() == ("左", "中央")
    _pick(app, app.align_button, "右")
    _pick(app, app.valign_button, "下")
    assert s.text(1, 1) == "--: :_: ->2 架空" and shown() == ("右", "下")
    _pick(app, app.valign_button, "下")                      # もう一度選んでも、外れない
    assert s.text(1, 1) == "--: :_: ->2 架空"
    g.select(2, 2)
    assert shown() == ("左", "中央")
    g.select_range(1, 1, 1, 2)
    _pick(app, app.valign_button, "上")                      # 選んだセルのうち、字のあるセルだけ
    assert s.text(1, 1) == "--: :^: ->2 架空" and s.text(1, 2) == ""
    app.on_undo()
    s = app.current_sheet                                    # 元に戻すと、シートは別の物に替わる
    assert s.text(1, 1) == "--: :_: ->2 架空" and s.text(1, 2) == ""
    g.select(1, 1)
    _pick(app, app.align_button, "左")
    _pick(app, app.valign_button, "中央")
    assert s.text(1, 1) == "->2 架空" and shown() == ("左", "中央")
    app.begin_change()
    s.set_text(1, 1, ":|: 架空")                              # Ver500 までの中央の記号も読み、選び直すと外す
    app.changed()
    g.select(1, 1)
    assert shown() == ("左", "中央")
    _pick(app, app.valign_button, "下")
    _pick(app, app.valign_button, "中央")
    assert s.text(1, 1) == "架空"
    assert not any(app.bind(f"<Control-Key-{k}>") for k in "eE")      # Ctrl+E は中央揃えにしない（2026-12-13 班長指示）


def test_raw_view_places_text_in_the_middle(app):
    """［構文］の表示でも、セルの字を上下の中央に置く。入りきらない字は、上の端から置く（2026-12-15 班長指摘「構文モードで
    表示中、テキストの位置が「上」になっている」）。"""
    g = app.grid
    size = 20.0
    lines = g._raw_lines("架空", size, None)
    top = lambda height: g._raw_place(lines, (0, 0, 200, height), size, 2)[0].y
    assert abs(top(200) - top(100) - 50) < 1e-6
    assert top(1) == top(2)                                  # 入りきらないときは、上の端から


def test_alignment_skips_cells_without_text(app):
    """行・列・表の全体を選んで配置・インデントを変えても、空のセルには記号を入れない（2026-12-13 班長指摘）。前に入った記号は、
    配置を選び直すと外れる。"""
    g, s = app.grid, app.current_sheet
    app.begin_change()
    s.set_text(1, 1, "架空")
    s.set_text(3, 1, "[IMAGE 9]")
    s.set_text(4, 1, ":-: :|: ")                              # 前に入った、字のないセルの記号
    app.changed()
    g.select_all()
    _pick(app, app.align_button, "中央")
    _pick(app, app.valign_button, "下")
    assert (app.align_button.cget("text"), app.valign_button.cget("text")) == ("中央", "下")    # 今のセル（A1）は空
    app.on_indent()
    assert s.cells == {(1, 1): ":-: :_: ->1 架空", (3, 1): ":-: :_: [IMAGE 9]"}
    g.select(6, 2)
    _pick(app, app.align_button, "右")                       # 字のないセルだけなら、何も変えず、一覧を戻す
    assert s.text(6, 2) == "" and app.align_button.cget("text") == "左" and "字か図のあるセル" in app.status.cget("text")
    g.begin_edit()
    _pick(app, app.align_button, "右")                       # 入力欄で付けても、字を打たなければ残さない
    g.commit_edit()
    assert s.text(6, 2) == ""


def test_alignment_lists_in_cell_editor(app):
    """セルの入力欄を開いたまま配置を選ぶと、入力欄の字に記号が付く。Esc で取り消すと、一覧もセルの配置に戻る。"""
    g, s = app.grid, app.current_sheet
    app.begin_change()
    s.set_text(1, 1, "架空")
    app.changed()
    g.select(1, 1)
    g.begin_edit()
    _pick(app, app.valign_button, "上")
    assert g.editor_text() == ":^: 架空" and app.valign_button.cget("text") == "上"
    g.cancel_edit()
    assert s.text(1, 1) == "架空" and app.valign_button.cget("text") == "中央"


def test_cut_and_paste_moves_everything(app, monkeypatch):
    """切り取りは、貼り付けるまで元の所に残し（Excel と同じ）、貼り付けると、字・罫線・線・図が一緒に移る（2026-12-13 班長指示）。"""
    from va_document.table import copy_ops
    told = []
    monkeypatch.setattr(copy_ops.messagebox, "showinfo", lambda title, text, **kw: told.append(text))
    g, s = app.grid, app.current_sheet
    app.begin_change()
    s.set_text(1, 1, "架空")
    s.set_text(2, 1, "[IMAGE 1]{1行2列}")
    s.set_borders(1, 1, 2, 2, BORDER_ALL, "細線")
    app.changed()
    before = app.session.sheet.body()
    g.select_range(1, 1, 2, 2)
    app.on_copy_cells(cut=True)
    assert g.cut[1] == (1, 1, 2, 2) and app.session.sheet.body() == before and not app._undo[1:]
    g.select(1, 1)
    app.on_paste_cells()                                    # 同じ所なら、何も変えない
    assert g.cut is None and app.session.sheet.body() == before
    g.select_range(1, 1, 2, 2)
    app.on_copy_cells(cut=True)
    g.select(s.rows - 1, s.cols - 1)                        # 表の端：足りない行・列を足す
    r, c = g.cursor
    app.on_paste_cells()
    assert s.cells == {(r, c): "架空", (r + 1, c): "[IMAGE 1]{1行2列}"} and (s.rows, s.cols) == (r + 2, c + 2)
    assert len(s.hlines) == 6 and len(s.vlines) == 6 and g.selection() == (r, c, r + 1, c + 1) and g.cut is None
    app.on_undo()
    assert app.session.sheet.body() == before
    s = app.current_sheet
    g.select(1, 1)
    app.on_copy_cells(cut=True)
    g._on_key(SimpleNamespace(keysym="Escape", state=0, char=""))
    assert g.cut is None
    app.on_copy_cells(cut=True)
    app.clipboard_clear()                                   # 切り取った後に、ほかのものをコピーした
    app.clipboard_append("乙\r\n")
    g.select(5, 5)
    app.on_paste_cells()
    assert s.text(5, 5) == "乙" and s.text(1, 1) == "架空" and g.cut is None
    g.select(1, 1)
    app.on_copy_cells(cut=True)
    g.select(6, 6)
    app.on_wrap("**")                                       # 字のないセルなので、何も変わらない
    g.select(5, 5)
    app.on_wrap("**")                                       # 表を変えると、切り取りをやめる（Excel と同じ）
    assert g.cut is None and not told


def test_dialog_words_and_branched_tokens(app, monkeypatch):
    """テキストと共通の子の画面が、テーブルでは「表」の言葉で出る。枝番の記号は、字ごとに1行にまとめる（画面が縦に伸びない
    ように。Ver500 で画面を1つにしたとき、この行が抜けかけた）。"""
    from va_document import dialogs as common
    from va_document.doctypes import TEXT_SHEET
    d = app.session.dictionary
    d.register("架空一郎", "人名", "Ａ")
    entry = d.find("架空一郎")
    d.register_branched(["架空の語一", "架空の語二", "架空の語三"], "人名", "Ｂ")
    seen = []

    def texts(w):
        out = [str(w.cget("text"))] if "text" in (w.keys() or ()) else []
        return out + [t for c in w.winfo_children() for t in texts(c)]
    monkeypatch.setattr(common._Dialog, "run", lambda self: (self.update_idletasks(), seen.append("\n".join(texts(self))), self.destroy()))
    common.EntryDialog(app, d, "架空二郎")
    assert "（枝番の記号 3 個）" in seen[-1] and seen[-1].count("〔人名Ｂ") == 1 and "〔人名Ａ〕（架空一郎）" in seen[-1]
    common.EntryDialog(app, d, entry=entry)
    assert "表の記号も変わります" in seen[-1] and "テキスト" not in seen[-1]
    common.ChangedOutsideDialog(app.win, True)
    assert "今の表で保存します" in seen[-1] and "変わったセルは右上の青い印" in seen[-1]
    app.win.on_add_sheet(TEXT_SHEET)                        # テキストのシートでは、テキストの言葉
    common.EntryDialog(app.win, d, entry=entry)
    assert "テキストの記号も変わります" in seen[-1]
