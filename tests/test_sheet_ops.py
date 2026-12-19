"""シートの操作（sheet_ops.py）と、シートの種類による画面の切り替えの試験。画面は conftest の main_window。字はすべて架空のもの。"""
from tkinter import filedialog, messagebox
from types import SimpleNamespace

import pytest

from va_document import ai_ops, app, config, diagnostics, dialogs, file_ops, sheet_ops, vamd
from va_document.doctypes import TABLE_SHEET, TEXT_SHEET
from va_document.session import Session
from va_document.table import syntax

TEXT = "# 架空の書面\n## 第一の見出し\n甲野太郎は、争う。\n## 第二の見出し\n本文\n"


@pytest.fixture
def window(main_window, tmp_path, monkeypatch):
    """テキストのシート1つの文書を出した画面。"""
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "settings.json")
    w = main_window
    w.errors = diagnostics.ErrorLog(tmp_path / "errors.json")
    w.cfg = config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル"), nav_visible=False)
    w.session = Session(w.cfg)
    w._load_text(TEXT)
    w.refresh()
    w.update()
    return w


def _register(w, word="甲野太郎", letters="Ａ"):
    w.session.dictionary.register(word, "人名", letters)
    w._after_dictionary_change()


def _names(w):
    return [w.session.sheet_name(s) for s in w.session.sheets]


def _nav(w):
    return {i: w.nav_tree.item(i, "text") for i in w._nav_items()}


# ---------- 追加と切り替え ----------

def test_add_sheet_and_switch(window):
    """［シートを追加］で、今のシートの次に入り、そのシートが出る。戻すと、字・カーソル・Ctrl+Z の記録が元のまま。"""
    w = window
    w.text.mark_set("insert", "3.2")
    w.text.insert("insert", "追加")
    w.text.edit_separator()
    before = w.raw_text()
    w.on_add_sheet(TABLE_SHEET)
    assert w.table_active() and w.table_pane.winfo_manager() and not w._editor_box.winfo_manager()
    assert w.raw_text() == "" and w.real_text() is None
    w.table_pane.set_cell_text(0, 0, "架空の表")
    w.on_add_sheet(TEXT_SHEET)
    assert not w.table_active() and w.raw_text() == "" and _names(w) == ["シート1", "シート2", "シート3"]
    w.text.insert("1.0", "三枚目")
    w.show_sheet(0)
    assert w.raw_text() == before and w.text.index("insert") == "3.4" and w._editor_box.winfo_manager()
    w.on_undo()
    assert w.raw_text() == TEXT.rstrip("\n") or w.raw_text() == TEXT
    w.show_sheet(2)
    assert w.raw_text() == "三枚目"
    w.on_undo()                                             # ほかのシートの書き換えは戻さない
    w.show_sheet(0)
    assert "第一の見出し" in w.raw_text()
    w.show_sheet(1)
    assert w.table_pane.current_sheet.text(0, 0) == "架空の表"


def test_undo_history_is_dropped_when_words_changed_elsewhere(window):
    """離れている間に仮名化した語が変わったシートでは、Ctrl+Z の記録を消す（前の記号・語に戻すと、元の語が分からなくなるため）。"""
    w = window
    w.on_add_sheet(TABLE_SHEET)
    pane = w.table_pane
    pane.set_cell_text(0, 0, "甲野太郎の子")
    w.show_sheet(0)
    _register(w)
    assert "〔人名Ａ〕は、争う" in w.raw_text()
    w.show_sheet(1)
    assert pane.current_sheet.text(0, 0) == "〔人名Ａ〕の子" and not pane._undo
    pane.on_undo()
    assert pane.current_sheet.text(0, 0) == "〔人名Ａ〕の子"
    w.session.unregister("〔人名Ａ〕")
    w._after_dictionary_change()
    w.show_sheet(0)
    assert "甲野太郎は、争う" in w.raw_text()
    w.on_undo()
    assert "甲野太郎は、争う" in w.raw_text()


def test_table_undo_of_registration_reaches_other_sheets(window):
    """テーブルで仮名化したのを Ctrl+Z で戻すと、ほかのシートの字も元の語に戻る。"""
    w = window
    w.on_add_sheet(TABLE_SHEET)
    pane = w.table_pane
    pane.set_cell_text(0, 0, "甲野太郎")
    pane.begin_change()
    w.session.dictionary.register("甲野太郎", "人名", "Ａ")
    w.session.pseudonymize_sheets()
    pane.changed()
    assert "〔人名Ａ〕" in w.session.sheets[0].text
    pane.on_undo()
    assert pane.current_sheet.text(0, 0) == "甲野太郎" and not w.session.dictionary.entries
    assert "〔人名Ａ〕" not in w.session.sheets[0].text and "甲野太郎は、争う" in w.session.sheets[0].text
    pane.on_redo()
    assert "〔人名Ａ〕" in w.session.sheets[0].text


# ---------- 移動・名前・削除 ----------

def test_move_rename_delete_restore(window, monkeypatch):
    w = window
    w.nav_var.set(True)
    w.on_toggle_navigation()
    w.on_add_sheet(TABLE_SHEET)
    w.table_pane.set_cell_text(1, 1, "架空")
    w.on_move_sheet(1, -1)
    assert _names(w) == ["シート2", "シート1"] and w.session.current == 0 and w.table_active()
    w.on_move_sheet(0, -1)                                  # 端より先へは動かさない
    assert _names(w) == ["シート2", "シート1"]
    _register(w)
    monkeypatch.setattr(sheet_ops, "NameDialog", lambda *a, **k: SimpleNamespace(result="甲野太郎の家系図"))
    w.on_rename_sheet()
    assert _names(w)[0] == "甲野太郎の家系図" and w.session.sheet.name == "〔人名Ａ〕の家系図"
    assert "〔人名Ａ〕の家系図" in _nav(w).values()         # 見出しと同じく、記号で示す
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: False)
    w.on_delete_sheet(0)                                    # いいえ
    assert len(w.session.sheets) == 2 and w.table_active()
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    w.on_delete_sheet(0)
    assert "甲野太郎の家系図" in asked[0] and _names(w) == ["シート1"] and not w.table_active()
    told = []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    w.on_delete_sheet(0)                                    # 最後の1つは削除できない
    assert told and _names(w) == ["シート1"]
    w.on_restore_sheet()
    assert _names(w) == ["甲野太郎の家系図", "シート1"] and w.table_pane.current_sheet.text(1, 1) == "架空"


def test_close_document_drops_every_sheet(window, monkeypatch):
    w = window
    w.on_add_sheet(TEXT_SHEET)
    w.text.insert("1.0", "二枚目")
    w.on_add_sheet(TABLE_SHEET)
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)    # 保存しない
    w.on_close_document()
    assert w.is_blank() and _names(w) == ["シート1"] and not w._editors and w.raw_text() == "" and not w.table_active()


# ---------- ナビゲーション ----------

def test_navigation_lists_sheets_and_headings(window):
    """シートの名前の下に、そのシートの見出しが並ぶ。ほかのシートの見出しを押すと、そのシートの見出しの行へ動く。"""
    w = window
    w.nav_var.set(True)
    w.on_toggle_navigation()
    w.on_add_sheet(TABLE_SHEET)
    w.on_add_sheet(TEXT_SHEET)
    w.text.insert("1.0", "まえがき\n## 別紙の見出し\n本文\n")
    w.text.edit_modified(True)
    w.on_text_modified()
    w.refresh()
    assert list(_nav(w)) == ["s1", "s1h0", "s1h1", "s1h2", "s2", "s3", "s3h0"] and w.nav_tree.item("s3h0", "text") == "１　別紙の見出し"
    w._nav_go("s1h1")
    assert w.session.current == 0 and w.text.index("insert") in ("2.0", "2.3") and w.nav_tree.selection() == ("s1h1",)
    w._nav_go("s3h0")
    assert w.session.current == 2 and w.text.index("insert") in ("2.0", "2.3")
    w._nav_go("s2")
    assert w.table_active() and w.nav_tree.selection() == ("s2",)


def test_sheet_menu_states(window, monkeypatch):
    w = window
    w._nav_go("s1")
    monkeypatch.setattr(w.sheet_menu, "tk_popup", lambda *a: None)

    def states():
        w._post_sheet_menu(SimpleNamespace(x_root=0, y_root=0))
        return [str(w.sheet_menu.entrycget(x, "state")) for x in ("上へ移動", "下へ移動", "削除", "削除したシートを戻す")]
    assert states() == ["disabled"] * 4
    w.on_add_sheet(TABLE_SHEET)
    assert states() == ["normal", "disabled", "normal", "disabled"]
    w.on_delete_sheet(1)                                    # 空のシートは、確かめずに削除する
    assert states() == ["disabled", "disabled", "disabled", "normal"]


# ---------- リボン・キー・プレビュー ----------

def test_ribbon_and_keys_follow_sheet_kind(window, monkeypatch):
    """リボンの組は、シートの種類で替わる。高さは変わらない。同じキーが、種類に応じた処理を呼ぶ。"""
    w = window
    w.deiconify()
    w.geometry("1530x900")              # はじめの幅。どちらの種類でも1段に入る
    w.update()
    text_groups, height = [g.title for g in w.ribbon.shown_groups()], w.ribbon.winfo_reqheight()
    w.on_add_sheet(TABLE_SHEET)
    w.update_idletasks()
    table_groups = [g.title for g in w.ribbon.shown_groups()]
    assert "コネクタ" in table_groups and "コネクタ" not in text_groups and text_groups[0] == table_groups[0] == "ファイル"
    assert w.ribbon.winfo_reqheight() == height
    assert w.zoom_box.winfo_manager() and not w.line_numbers_check.winfo_manager()
    called = []
    for name in ("on_indent", "on_highlight"):
        monkeypatch.setattr(w.table_pane, name, lambda n=name: called.append(("table", n)))
        monkeypatch.setattr(w, name, lambda n=name: called.append(("text", n)))
    monkeypatch.setattr(w.table_pane, "on_fill", lambda axis: called.append(("table", axis)))
    monkeypatch.setattr(w, "on_align", lambda mark: called.append(("text", mark)))
    try:
        def press(*keys):
            w.focus_editor()
            w.update()
            for k in keys:
                w.focus_get().event_generate(k)
        w.table_pane.grid.body.focus_force()
        press("<Control-Key-i>", "<Control-Key-r>", "<Control-Key-d>")
        assert called == [("table", "on_indent"), ("table", "col"), ("table", "row")]
        called.clear()
        w.show_sheet(0)
        w.text.focus_force()
        press("<Control-Key-i>", "<Control-Key-r>")
        assert [c[0] for c in called] == ["text", "text"] and called[0][1] == "on_indent"
    finally:
        w.withdraw()
    assert [g.title for g in w.ribbon.shown_groups()] == text_groups and not w.zoom_box.winfo_manager()


def test_preview_shows_current_sheet_with_document_page_number(window):
    w = window
    w.on_add_sheet(TABLE_SHEET)
    w.table_pane.set_cell_text(0, 0, "架空")
    w.refresh()
    assert w.page_label.cget("text") == "2 / 2" and len(w._preview_doc) == 2
    w.show_sheet(0)
    assert w.page_label.cget("text") == "1 / 2"
    w.on_move_sheet(0, 1)
    assert w.page_label.cget("text") == "2 / 2"


# ---------- AI とのやり取り ----------

def _save(w, tmp_path, monkeypatch):
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **k: str(tmp_path / "架空の書面.pdf"))
    assert w.on_save()


def test_answer_goes_to_its_own_sheet(window, tmp_path, monkeypatch):
    """ほかのシートの回答を貼り付けると、そのシートに切り替えて取り込む。今のシートの中身は変わらない。"""
    w = window
    _register(w)
    w.on_add_sheet(TABLE_SHEET)
    w.table_pane.set_cell_text(0, 0, "甲野太郎")
    _save(w, tmp_path, monkeypatch)
    table = w.session.vamd_path.read_text(encoding="utf-8")
    assert "A1: 〔人名Ａ〕" in table and "甲野太郎" not in table and syntax.PROMPT[:60] in table and "争う" not in table
    w.show_sheet(0)
    answer = w.session.vamd_path.read_text(encoding="utf-8")
    answer = answer[answer.index("==== VA Document 文書ID"):].replace("争う。", "強く争う。")
    w.show_sheet(1)

    def paste(text):
        monkeypatch.setattr(ai_ops.clipboard, "peek", lambda widget: SimpleNamespace(text=text))
        w.on_import()
    paste(answer)
    assert w.session.current == 0 and "〔人名Ａ〕は、強く争う。" in w.raw_text()
    assert w.session.sheets[1].table.text(0, 0) == "〔人名Ａ〕" and not w.session.is_modified(w.real_text())
    paste(table[table.index("==== VA Document 文書ID"):].replace("A1: 〔人名Ａ〕", "A1: 〔人名Ａ〕の父"))
    assert w.session.current == 1 and w.table_pane.current_sheet.text(0, 0) == "〔人名Ａ〕の父"
    # 削除したシートの回答・ほかの文書の回答は、取り込まずに知らせる
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    w.on_delete_sheet(1)
    shown = []
    monkeypatch.setattr(messagebox, "showerror", lambda *a, **k: shown.append(a[1]))
    paste(table[table.index("==== VA Document 文書ID"):])
    paste(answer.replace(w.session.doc_id, "ZZZZZZZZ"))
    assert len(shown) == 2 and "シートが" in shown[0] and "別の文書" in shown[1] and "強く争う" in w.raw_text()


def test_outside_change_of_other_sheet(window, tmp_path, monkeypatch):
    """今のシートでないシートの構文ファイルが外で書き換えられても、気づいて、そのシートに切り替えて取り込む。"""
    w = window
    w.on_add_sheet(TABLE_SHEET)
    w.table_pane.set_cell_text(0, 0, "架空")
    _save(w, tmp_path, monkeypatch)
    path = w.session.vamd_path_of(w.session.sheets[0])
    path.write_bytes(path.read_bytes().replace("本文".encode(), "直した本文".encode()))
    monkeypatch.setattr(ai_ops, "ChangedOutsideDialog", lambda *a, **k: SimpleNamespace(result="import"))
    w._check_outside()
    assert w.session.current == 0 and "直した本文" in w.raw_text() and w.session.version == 2


def test_table_prompt_option_rewrites_table_files_only(window, tmp_path, monkeypatch):
    """オプションで直したテーブル用の AI への指示は、テーブルの構文ファイルだけに入る。"""
    w = window
    w.on_add_sheet(TABLE_SHEET)
    w.table_pane.set_cell_text(0, 0, "架空")
    _save(w, tmp_path, monkeypatch)
    w.session.table_prompt = "1　状況\n架空の、表の指示\n"
    w.session.rewrite_prompt()
    text, table = (w.session.vamd_path_of(s).read_text(encoding="utf-8") for s in w.session.sheets)
    assert "架空の、表の指示" in table and "架空の、表の指示" not in text
    assert vamd.parse_text(table).version == 1 and not w.session.vamd_changed_outside(w.session.sheets[1])


# ---------- 保存と開き直し・診断情報 ----------

def test_save_and_reopen_document(window, tmp_path, monkeypatch):
    w = window
    _register(w)
    w.on_add_sheet(TABLE_SHEET)
    w.table_pane.set_cell_text(0, 0, "甲野太郎")
    _save(w, tmp_path, monkeypatch)
    w.on_close_document()
    assert w.is_blank()
    w.open_path(tmp_path / "架空の書面.pdf")
    assert _names(w) == ["シート1", "シート2"] and w.session.current == 0 and "〔人名Ａ〕は、争う" in w.raw_text()
    assert w.session.dictionary.find("〔人名Ａ〕").word == "甲野太郎" and not w.session.is_modified(w.real_text())
    w.show_sheet(1)
    assert w.table_pane.current_sheet.text(0, 0) == "〔人名Ａ〕" and not w.title().startswith("＊")


def test_diagnostics_of_table_has_no_contents(window):
    w = window
    _register(w)
    w.on_add_sheet(TABLE_SHEET)
    w.table_pane.set_cell_text(0, 0, "甲野太郎の架空の字")
    w.session.rename_sheet(1, "架空の名前")
    text = w.diagnostic_text()
    assert "テーブル（今のシート）" in text
    for word in ("甲野太郎", "架空", "〔人名Ａ〕"):
        assert word not in text


# ---------- 段階4：全シートにまたがる動き（設計書の5） ----------

def _table_sheet(w, *cells):
    """テーブルのシートを足し、(0, 0)・(1, 0)… に字を入れる。"""
    w.on_add_sheet(TABLE_SHEET)
    for r, text in enumerate(cells):
        w.table_pane.set_cell_text(r, 0, text)
    return w.session.sheet


def _answer(text):
    """構文ファイルの中身から、AI への指示を除いたもの。"""
    return text[text.index("==== VA Document 文書ID"):]


def _outside(w, index, old, new):
    path = w.session.vamd_path_of(w.session.sheets[index])
    data = path.read_bytes().decode("utf-8")
    assert old in data
    path.write_bytes(data.replace(old, new).encode("utf-8"))


def test_text_undo_of_registration_reaches_other_sheets(window, monkeypatch):
    """5.1・5.2：テキストで仮名化・解除したのを Ctrl+Z・Ctrl+Y で戻すと、ほかのシートの字と名前も合う（実名が残らない）。"""
    w = window
    table = _table_sheet(w, "甲野太郎の子").table
    w.session.rename_sheet(1, "甲野太郎の一覧")
    w.show_sheet(0)
    w.text.tag_add("sel", "3.0", "3.4")
    monkeypatch.setattr(ai_ops, "EntryDialog", lambda parent, d, selected="", *a, **k: SimpleNamespace(result=(selected, "人名", "Ａ")))
    w.on_register()
    other = w.session.sheets[1]
    assert table.text(0, 0) == "〔人名Ａ〕の子" and other.name == "〔人名Ａ〕の一覧"
    w.on_undo()
    assert table.text(0, 0) == "甲野太郎の子" and other.name == "甲野太郎の一覧" and "甲野太郎は、争う" in w.raw_text()
    w.on_redo()
    assert table.text(0, 0) == "〔人名Ａ〕の子" and other.name == "〔人名Ａ〕の一覧" and "〔人名Ａ〕は、争う" in w.raw_text()
    w._unregister("〔人名Ａ〕")
    assert table.text(0, 0) == "甲野太郎の子"
    w.on_undo()                                             # 解除を戻す
    assert table.text(0, 0) == "〔人名Ａ〕の子" and other.name == "〔人名Ａ〕の一覧" and "〔人名Ａ〕は、争う" in w.raw_text()


def test_table_undo_of_edited_entry_reaches_other_sheets(window, monkeypatch):
    """5.2：テーブルで、元の語と記号を変えたのを戻すと、ほかのシートの記号も戻り、フィルタで見せている行も変わらない。"""
    w = window
    _register(w)
    _table_sheet(w, "甲野太郎")
    pane = w.table_pane
    monkeypatch.setattr(ai_ops, "EntryDialog", lambda *a, **k: SimpleNamespace(result=("甲野太朗", "人名", "Ｂ")))
    w.tree.selection_set("〔人名Ａ〕")
    w.on_edit_entry()
    assert "〔人名Ｂ〕は、争う" in w.session.sheets[0].text and pane.current_sheet.text(0, 0) == "〔人名Ｂ〕"
    assert w.session.converter(pane._undo[-1][1])("〔人名Ｂ〕と甲野太郎") == "〔人名Ａ〕と〔人名Ａ〕"
    pane.on_undo()
    assert "〔人名Ａ〕は、争う" in w.session.sheets[0].text and pane.current_sheet.text(0, 0) == "〔人名Ａ〕"
    assert [(e.word, e.token) for e in w.session.dictionary.entries.values()] == [("甲野太郎", "〔人名Ａ〕")]
    pane.on_redo()
    assert "〔人名Ｂ〕は、争う" in w.session.sheets[0].text and w.session.dictionary.find("〔人名Ｂ〕").word == "甲野太朗"


def test_copy_gives_current_sheet_only(window, tmp_path, monkeypatch):
    """5.3：［コピー］［パスをコピー］が渡すのは、今のシートだけ。"""
    w = window
    _table_sheet(w, "架空の表")
    _save(w, tmp_path, monkeypatch)
    w.on_copy_vamd()
    assert "架空の表" in w.clipboard_get() and "争う" not in w.clipboard_get()
    w.on_copy_path()
    assert w.clipboard_get().endswith("-2.vamd")
    w.show_sheet(0)
    w.on_copy_vamd()
    assert "争う" in w.clipboard_get() and "架空の表" not in w.clipboard_get()
    w.clipboard_clear()


def test_older_answer_is_told_only_when_that_sheet_changed(window, tmp_path, monkeypatch):
    """5.3：前の版をもとにした回答の知らせは、その版より後に、そのシートが変わったときだけ出す。"""
    w = window
    _table_sheet(w, "架空")
    _save(w, tmp_path, monkeypatch)                         # 版 1
    old_table = _answer(w.session.vamd_text())
    w.show_sheet(0)
    old_text = _answer(w.session.vamd_text())
    for word in ("一つ目。", "二つ目。"):                   # 版 2・3：テキストだけが変わる
        w.text.insert("end", word)
        assert w.on_save()
    assert w.session.version == 3
    assert w.take_in([(w.session.sheets[1], old_table.replace("架空", "架空の答え"))], "AI の回答")
    assert "前の版" not in w.status.cget("text") and w.table_pane.current_sheet.text(0, 0) == "架空の答え"
    shown = []
    monkeypatch.setattr(messagebox, "showwarning", lambda *a, **k: shown.append(a[1]))
    assert w.take_in([(w.session.sheets[0], old_text)], "AI の回答") and "消えた段落" in shown[0]
    assert "前の版（版 1）をもとにした回答" in w.status.cget("text") and w.session.current == 0


def test_marks_of_changed_cells_stay_after_switching(window, tmp_path, monkeypatch):
    """2つのテーブルのシートに続けて取り込んでも、どちらのシートにも、変わったセルの青い印が残る。"""
    w = window
    answers = []
    _table_sheet(w, "架空一")
    _table_sheet(w, "架空二")
    _save(w, tmp_path, monkeypatch)
    for k in (1, 2):
        w.show_sheet(k)
        answers.append((w.session.sheets[k], _answer(w.session.vamd_text()).replace("架空", "架空の")))
    assert w.take_in(answers, "AI の回答") and w.table_pane.grid.changed_marks == {(0, 0)}
    w.show_sheet(1)
    assert w.table_pane.grid.changed_marks == {(0, 0)}
    w.show_sheet(0)
    w.show_sheet(2)
    assert w.table_pane.grid.changed_marks == {(0, 0)}
    w.table_pane.set_cell_text(0, 0, "直した")
    w.show_sheet(1)
    w.show_sheet(2)
    assert w.table_pane.grid.changed_marks == set()


def test_outside_changes_are_taken_in_together(window, tmp_path, monkeypatch):
    """5.3：2つのシートの構文ファイルが外で書き換えられていたら、1回だけ尋ね、すべて取り込んでから1回だけ保存する。"""
    w = window
    _table_sheet(w, "架空")
    _table_sheet(w, "三枚目")
    _save(w, tmp_path, monkeypatch)
    _outside(w, 0, "本文", "直した本文")
    _outside(w, 1, "A1: 架空", "A1: 直した架空")
    asked = []
    monkeypatch.setattr(ai_ops, "ChangedOutsideDialog",
                        lambda parent, at_save, names: asked.append((at_save, names)) or SimpleNamespace(result="import"))
    w._check_outside()
    assert asked == [(False, ["シート1", "シート2"])] and w.session.version == 2
    assert "直した本文" in w.session.sheets[0].text and w.session.sheets[1].table.text(0, 0) == "直した架空"
    assert not w.session.outside_sheets() and not w.session.is_modified(w.real_text())
    assert "「シート1」：" in w.status.cget("text") and "「シート2」：" in w.status.cget("text")
    for k, word in ((0, "直した本文"), (1, "直した架空")):
        assert word in w.session.vamd_path_of(w.session.sheets[k]).read_text(encoding="utf-8")
    w.show_sheet(0)                                         # シートごとに、Ctrl+Z で戻せる
    w.on_undo()
    assert "直した本文" not in w.raw_text() and w.session.sheets[1].table.text(0, 0) == "直した架空"


def test_outside_changes_at_save(window, tmp_path, monkeypatch):
    """5.3：取り込まないと答えたシートは、次の保存で黙って上書きしない。取り込めない中身があれば、どれも取り込まず、保存しない。"""
    w = window
    _table_sheet(w, "架空")
    _save(w, tmp_path, monkeypatch)
    asked, answers = [], [None]

    def ask(parent, at_save, names):
        asked.append((at_save, names))
        return SimpleNamespace(result=answers[0])
    monkeypatch.setattr(ai_ops, "ChangedOutsideDialog", ask)
    _outside(w, 0, "本文", "直した本文")
    w._check_outside()
    w._check_outside()                                      # 同じ中身は、もう一度は尋ねない
    assert asked == [(False, ["シート1"])]
    _outside(w, 1, "A1: 架空", "A1: 直した架空")
    answers[0] = "import"
    w._check_outside()                                      # シート2 を取り込んで保存するとき、シート1 を尋ねる
    assert asked[1:] == [(False, ["シート2"]), (True, ["シート1"])]
    assert "直した本文" in w.session.sheets[0].text and w.session.sheets[1].table.text(0, 0) == "直した架空"
    assert w.session.version == 2 and not w.session.outside_sheets()
    # シート2 のファイルを、シート1 の中身で上書きしてしまった
    paths = [w.session.vamd_path_of(s) for s in w.session.sheets]
    _outside(w, 0, "直した本文", "また直した本文")
    paths[1].write_bytes(paths[0].read_bytes())
    shown = []
    monkeypatch.setattr(messagebox, "showerror", lambda *a, **k: shown.append(a[1]))
    assert not w.on_save()
    assert "シート「シート2」の構文ファイルが、別のシートの中身" in shown[0] and w.session.version == 2
    assert "また直した本文" not in w.session.sheets[0].text and "また直した本文" in paths[0].read_text(encoding="utf-8")


def test_prompts_mention_other_sheets():
    """5.3：AI への指示に、渡したもの以外のシートのファイルを開かないことを書く。セクション区切りの説明は書かない。"""
    for prompt in (vamd.PROMPT, syntax.PROMPT):
        assert "この文書のほかのシートである。私が渡したもの以外は、開いたり" in prompt
        assert "記号は文書ごとに振っている" in prompt
    assert "<<<=" not in vamd.PROMPT and "セクション区切り" not in vamd.PROMPT
    assert vamd.PROMPT_SHA256 not in vamd.PREVIOUS_PROMPTS


def test_find_goes_through_all_sheets(window):
    """5.4：すべてのシートを順に探し、見つかったシートに切り替える。検索の画面は、切り替えても閉じない。"""
    w = window
    _register(w)
    _table_sheet(w, "空き", "架空と甲野太郎", "ABC")
    w.on_add_sheet(TEXT_SHEET)                              # 見つからないシート
    w.on_add_sheet(TEXT_SHEET)
    w.text.insert("1.0", "末尾の甲野太郎\n")
    w.refresh()
    w.show_sheet(0)
    w.text.mark_set("insert", "1.0")
    w.on_find(False)
    d = w._find_dialog
    d.case_var.set(False)                                   # 画面は試験の全体で1つなので、前の試験の設定が残る
    w.deiconify()
    w.update()
    d.find_var.set("甲野太郎")                              # 実名でも、記号を探す
    assert d.message.cget("text") == "3 件見つかりました（このシートに 1 件）。"
    assert d.find() and w.session.current == 0 and w.text.get("sel.first", "sel.last") == "〔人名Ａ〕"
    assert d.find() and w.session.current == 1 and w.table_pane.grid.cursor == (1, 0)
    assert d.winfo_viewable() and not w.text.tag_ranges("found")
    assert d.find() and w.session.current == 3 and w.text.index("sel.first") == "1.3"
    assert d.find() and w.session.current == 0              # 最後まで行ったら、初めのシートから
    assert d.find(False) and w.session.current == 3         # 前を検索
    assert d.find(False) and w.session.current == 1
    d.find_var.set("abc")                                   # 大文字と小文字の区別は、テーブルでも同じ
    assert d.find() and w.table_pane.grid.cursor == (2, 0)
    d.case_var.set(True)
    assert not d.find() and d.message.cget("text") == "見つかりません。" and w.session.current == 1
    d.case_var.set(False)
    d.close()
    assert not d.winfo_viewable()


def test_replace_all_in_all_sheets(window):
    """5.4：［すべて置換］は全シートに効き、シートごとに Ctrl+Z で戻せる。見ていたシートは変わらない。"""
    w = window
    _table_sheet(w, "本文の表", "本文と本文")
    w.show_sheet(0)
    w.on_find(True)
    d = w._find_dialog
    d.find_var.set("本文")
    d.replace_var.set(r"文案\1")
    d.replace_all()
    assert w.session.current == 0 and "4 件を置換しました（2 枚のシート" in d.message.cget("text")
    table = w.session.sheets[1].table
    assert r"文案\1" in w.raw_text() and table.text(1, 0) == r"文案\1と文案\1"
    w.on_undo()
    assert "本文" in w.raw_text() and "文案" not in w.raw_text() and table.text(0, 0) == r"文案\1の表"
    w.show_sheet(1)
    w.table_pane.on_undo()
    assert w.table_pane.current_sheet.text(1, 0) == "本文と本文"
    w.table_pane.grid.select(0, 0)
    d.replace_one()                                         # ［置換］は、選んでいるセルの中だけ。次のセルに移る
    cells = w.table_pane.current_sheet
    assert (cells.text(0, 0), cells.text(1, 0)) == (r"文案\1の表", "本文と本文") and w.table_pane.grid.cursor == (1, 0)
    d.close()


def test_naiyou_with_table_sheet(window, tmp_path, monkeypatch):
    """5.5：内容証明の字数・行数はテキストのシートだけで確かめ、テーブルのシートがあれば、保存の前に知らせる。"""
    w = window
    w.session.settings.doc_type = "Naiyou"
    w.session.settings.page_number = "None"
    w._load_text("本文。\n")
    w.on_add_sheet(TEXT_SHEET)
    w.text.insert("1.0", "あ" * 10)
    _table_sheet(w, "架" * 40)
    asked, ok = [], [False]
    monkeypatch.setattr(file_ops, "NaiyouDialog",
                        lambda parent, message: asked.append(message) or SimpleNamespace(ok=ok[0]))
    w.session.pdf_path = tmp_path / "通知書.pdf"
    assert not w.on_save() and not w.session.pdf_path.exists()
    assert len(asked) == 1 and "テーブルのシートがあります：「シート3」" in asked[0]
    ok[0] = True
    assert w.on_save() and w.session.pdf_path.exists()


# ---------- 段階5：この文書の番号と目次（設計書の2.5・4.1） ----------

def _answer_options(monkeypatch, w, **document):
    """オプションの画面で、「この文書の番号と目次」だけを変えて［OK］を押したことにする。"""
    class Answer:
        def __init__(self, parent, cfg, *rest):
            self.result = {"document": document, "vamd_folder": cfg.vamd_folder, "font_family": cfg.editor_font_family,
                           "font_size": cfg.editor_font_size, "line_spacing": cfg.editor_line_spacing_pt,
                           "nav_font_family": cfg.nav_font_family, "nav_font_size": cfg.nav_font_size,
                           "nav_line_spacing": cfg.nav_line_spacing_pt, "prompt": None, "table_prompt": None}
    monkeypatch.setattr(app, "OptionsDialog", Answer)
    w.on_options()


def _numbers(w):
    """テキストの欄の左に出ている番号（行の順）。"""
    return [v.number for _, v in sorted(w._views.items()) if v.number]


def test_heading_numbers_continue_everywhere(window, monkeypatch):
    """見出し番号連続：ナビゲーション・テキストの欄の左の番号・プレビューが、同じ続きの番号になる。前のシートの見出しを足すと、
    後ろのシートの番号も変わる。"""
    w = window
    w.nav_var.set(True)
    w.on_toggle_navigation()
    w.marks_var.set(False)
    w.on_toggle_marks()
    w.on_add_sheet(TABLE_SHEET)
    w.on_add_sheet(TEXT_SHEET)
    w.text.insert("1.0", "# 別紙の見出し\n本文\n")
    w.refresh()
    assert _nav(w)["s3h0"] == "第１　別紙の見出し" and _numbers(w) == ["第１"]
    _answer_options(monkeypatch, w, heading_continued=True)
    assert _nav(w)["s3h0"] == "第２　別紙の見出し" and _numbers(w) == ["第２"]
    assert w.session.is_modified()
    w.show_sheet(0)
    w.text.insert("1.0", "# 足した見出し\n")
    w.refresh()
    assert _nav(w)["s1h0"] == "第１　足した見出し" and _nav(w)["s3h0"] == "第３　別紙の見出し"
    w.show_sheet(2)
    assert _numbers(w) == ["第３"]
    made = w.session.sheet.made
    assert "".join(g.ch for g in made.lines[0].glyphs).startswith("第３")
    w.session.move_sheet(2, 0)                              # 順を変えると、番号も変わる
    w.refresh()
    assert _nav(w)["s3h0"] == "第１　別紙の見出し" and _nav(w)["s1h0"] == "第２　足した見出し"


def test_document_number_options_are_saved_in_the_document(window, tmp_path, monkeypatch):
    """番号と目次の設定は、構文ファイルの区切りの行に書き、この PC の設定には覚えない。新しい文書は、はじめの値に戻る。"""
    w = window
    w.session.pdf_path = tmp_path / "申立書.pdf"
    _answer_options(monkeypatch, w, page_continued=False, heading_continued=True, toc_all=False)
    assert w.on_save()
    raw = w.session.vamd_path.read_text(encoding="utf-8")
    assert "ページ番号連続 なし 見出し番号連続 あり 目次全シート なし" in raw
    _answer_options(monkeypatch, w)                         # 何も変えなければ、保存していない変更にならない
    assert not w.session.is_modified(w.real_text())
    assert not [k for k in config.AppConfig.__dataclass_fields__ if "continued" in k or "toc" in k]
    assert w.on_close_document()
    assert w.session.settings.page_continued and not w.session.settings.heading_continued and w.session.settings.toc_all


def test_options_dialog_shows_document_settings(window, monkeypatch):
    """オプションの一番上に「この文書の番号と目次」の枠があり、今の文書の値が入っている。"""
    monkeypatch.setattr(dialogs._Dialog, "run", lambda self: None)
    prompts = {"prompt": (vamd.PROMPT, vamd.PROMPT), "table_prompt": (syntax.PROMPT, syntax.PROMPT)}
    settings = vamd.Settings(page_continued=False, heading_continued=True, toc_all=False)
    window.cfg.vamd_folder = str(config.config_path().parent)
    dlg = dialogs.OptionsDialog(window, window.cfg, [], (8, 20), (6, 15), prompts, (0, 15), settings)
    assert {k: v.get() for k, v in dlg.document.items()} == {"page_continued": False, "heading_continued": True, "toc_all": False}
    dlg.document["toc_all"].set(True)
    dlg.accept()
    assert dlg.result["document"] == {"page_continued": False, "heading_continued": True, "toc_all": True}


# ---------- 段階6：2つのシートの回答を、まとめて貼り付ける ----------

@pytest.mark.parametrize("fences", [True, False])
def test_paste_answer_with_two_sheets(window, tmp_path, monkeypatch, fences):
    """回答に2つのシートがあれば（シートごとのコードブロックでも、1つのコードブロックに続けて書かれていても）、すべて取り込む。"""
    w = window
    _register(w)
    w.on_add_sheet(TABLE_SHEET)
    w.table_pane.set_cell_text(0, 0, "甲野太郎")
    w.session.pdf_path = tmp_path / "申立書.pdf"
    assert w.on_save()
    files = [w.session.vamd_path_of(s).read_text(encoding="utf-8") for s in w.session.sheets]
    body, table = (f[f.index("==== VA Document 文書ID"):].rstrip("\n") for f in files)
    body, table = body.replace("争う", "認める"), table.replace("A1: 〔人名Ａ〕", "A1: 〔人名Ａ〕の表")
    between = "\n```\n\n次は、表です。\n\n```\n" if fences else "\n\n"
    from va_document import clipboard
    monkeypatch.setattr(clipboard, "peek", lambda win: SimpleNamespace(text=f"直しました。\n\n```\n{body}{between}{table}\n```\n以上です。"))
    w.on_import()
    assert w.session.version == 2 and "〔人名Ａ〕は、認める。" in w.session.sheets[0].text
    assert "表" not in w.session.sheets[0].text and w.session.sheets[1].table.text(0, 0) == "〔人名Ａ〕の表"
    assert "「シート1」：" in w.status.cget("text") and "「シート2」：" in w.status.cget("text")
