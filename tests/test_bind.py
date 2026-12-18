"""仮名化の画面で、元の語と記号を結ぶ（Ver510。2026-12-18 班長決定）の試験。

AI が記号（〔人名Ａ〕）や代わりの字（「甲」「A」「被告人」など）で書いた文章に、VA Document で実名を入れる。画面は conftest の
main_window。字はすべて架空のもの。"""
from types import SimpleNamespace

import pytest

from va_document import ai_ops, config, diagnostics
from va_document.dialogs import UNREGISTER, EntryDialog
from va_document.doctypes import TABLE_SHEET, TEXT_SHEET
from va_document.pseudonym import NotRegistrable, is_token, replace_standin, standin_spans, token_at
from va_document.session import Session

AI_TEXT = "# 契約書\n甲は、乙に対し、本件建物を売り渡す。\n甲板の修理は、甲の負担とする。\n〔人名Ｘ〕は立ち会う。\n"


# ---------- 置き換えの決まり（pseudonym.py） ----------

def test_is_token():
    assert is_token("〔人名Ａ〕") and is_token(" 〔人名A〕\n") and is_token("〔法人甲〕") and is_token("〔人名Ａ－４８２〕")
    assert not is_token("〔人名Ａ〕さん") and not is_token("人名Ａ") and not is_token("甲") and not is_token("〔備考〕")


def test_standin_spans_kanji_replaces_inside_words():
    """漢字・かなは、ほかの語の中の同じ字も置き換える（「甲板」の「甲」も）。記号の中の字は置き換えない。"""
    text = "甲と甲板と〔人名甲〕"
    assert [text[a:b] for a, b in standin_spans(text, "甲")] == ["甲", "甲"]
    assert replace_standin(text, "甲", "〔人名Ａ〕") == "〔人名Ａ〕と〔人名Ａ〕板と〔人名甲〕"


def test_standin_spans_alnum_needs_boundaries():
    """英字・数字は、前後が英字・数字でない所だけを置き換える。半角と全角は別の字。"""
    text = "Aは、A4判のPDFをAに渡す。Ａは別の字。〔人名A〕"
    assert replace_standin(text, "A", "〔人名Ｂ〕") == "〔人名Ｂ〕は、A4判のPDFを〔人名Ｂ〕に渡す。Ａは別の字。〔人名A〕"
    wide = "Ａは、Ａ４判のＰＤＦをＡに渡す。Aは別の字。〔人名Ａ〕"
    assert replace_standin(wide, "Ａ", "〔人名Ｂ〕") == "〔人名Ｂ〕は、Ａ４判のＰＤＦを〔人名Ｂ〕に渡す。Aは別の字。〔人名Ａ〕"
    assert replace_standin("X社とXY社", "X社", "〔法人Ａ〕") == "〔法人Ａ〕とXY社"


def test_standin_spans_words_and_tokens():
    """「被告人」のような語も置き換える（「被告人質問」の中も）。記号を代わりの字にすると、英字が半角の記号も同じ記号とする。"""
    assert replace_standin("被告人は、被告人質問で", "被告人", "〔人名Ａ〕") == "〔人名Ａ〕は、〔人名Ａ〕質問で"
    assert replace_standin("〔人名A〕と〔人名Ａ〕と〔人名ＡＢ〕", "〔人名Ａ〕", "〔人名Ｃ〕") == "〔人名Ｃ〕と〔人名Ｃ〕と〔人名ＡＢ〕"


# ---------- 結ぶ中身（Session.plan_bind・bind） ----------

@pytest.fixture
def session(tmp_path):
    s = Session(config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル")))
    s.put_text(AI_TEXT)
    return s


def test_plan_bind_standin(session):
    """選んだ字と違う元の語を入れると、選んだ字を代わりの字として、すべてのシートで記号に置き換える。代わりの字は仮名リストに
    入れない。"""
    plan = session.plan_bind("甲", "丁野四郎", "人名", "a")
    assert (plan.token, plan.new, plan.standin, plan.count) == ("〔人名Ａ〕", True, "甲", 3)
    assert "「甲」（3か所）を 〔人名Ａ〕 に置き換え" in plan.describe() and "「丁野四郎」と出します" in plan.describe()
    assert session.sheet.text == AI_TEXT                     # 作るだけでは変えない
    session.bind(plan)
    assert session.sheet.text.startswith("# 契約書\n〔人名Ａ〕は、乙に対し") and "〔人名Ａ〕板" in session.sheet.text
    assert set(session.dictionary.entries) == {"丁野四郎"}
    assert session.real_text().startswith("# 契約書\n丁野四郎は、乙に対し")


def test_plan_bind_assigns_token(session):
    """AI が書いた記号を選び、元の語を入れると、その記号に元の語が入る（文章は変わらない）。"""
    plan = session.plan_bind("〔人名Ｘ〕", "丙川次郎", "人名", "ｘ")
    assert (plan.token, plan.new, plan.standin, plan.count) == ("〔人名Ｘ〕", True, "", 1)
    assert plan.describe() == "〔人名Ｘ〕（1か所）を、プレビューと PDF で「丙川次郎」と出します。"
    session.bind(plan)
    assert session.sheet.text == AI_TEXT and session.real_text().endswith("丙川次郎は立ち会う。\n")
    assert session.unassigned_tokens() == []


def test_plan_bind_changes_selected_token(session):
    """記号を選んで、記号の字も変えると、文章の記号も新しい記号になる。"""
    plan = session.plan_bind("〔人名Ｘ〕", "丙川次郎", "人名", "Ｂ")
    assert plan.standin == "〔人名Ｘ〕" and plan.count == 1
    session.bind(plan)
    assert "〔人名Ｂ〕は立ち会う" in session.sheet.text and "〔人名Ｘ〕" not in session.sheet.text


def test_plan_bind_refusals(session):
    """結べないときは、理由を知らせる（文書は変えない）。"""
    session.dictionary.register("乙山花子", "人名", "Ｂ")
    cases = [
        (("甲", "", "人名", "Ａ"), "元の語を入れてください"),
        (("Ａ", "Ａ", "人名", "Ｃ"), "元の語に実名を入れてください"),      # 英字だけの語は、元の語のままでは仮名化しない
        (("甲", "丁野四郎", "人名", "Ｂ"), "使っています"),
        (("甲", "乙山花子", "人名", "Ｃ"), "すでに 〔人名Ｂ〕"),
        (("丁", "丁野四郎", "人名", "Ｃ"), "置き換える所がありません"),
        (("〔人名Ｘ〕は", "丁野四郎", "人名", "Ｃ"), "記号の一部を含む範囲"),
    ]
    for args, message in cases:
        with pytest.raises(NotRegistrable, match=message):
            session.plan_bind(*args)
    assert session.sheet.text == AI_TEXT and set(session.dictionary.entries) == {"乙山花子"}
    # 元の語がすでに同じ記号で仮名リストにあれば、代わりの字だけを置き換える
    plan = session.plan_bind("乙", "乙山花子", "人名", "Ｂ")
    assert not plan.new and plan.standin == "乙" and plan.count == 1


def test_plan_bind_plain_registration(session):
    """選んだ字のまま、または何も選ばずに元の語を入れると、今と同じ仮名化（元の語を仮名リストに入れる）。"""
    plan = session.plan_bind("", "丁野四郎", "人名", "Ｄ")
    assert (plan.standin, plan.new, plan.count) == ("", True, 0) and plan.describe() == "「丁野四郎」を 〔人名Ｄ〕 として仮名化します。"
    session.bind(plan)
    assert session.dictionary.find("丁野四郎").token == "〔人名Ｄ〕"


# ---------- 画面 ----------

@pytest.fixture
def window(main_window, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "settings.json")
    w = main_window
    w.errors = diagnostics.ErrorLog(tmp_path / "errors.json")
    w.cfg = config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル"), nav_visible=False)
    w.session = Session(w.cfg)
    w._load_text(AI_TEXT)
    w.refresh()
    w.update()
    return w


def _answer(monkeypatch, result, seen=None):
    """仮名化の画面の代わり。開いたときの値を seen に残し、result を返す。"""
    def dialog(parent, d, selected="", entry=None, planner=None):
        if seen is not None:
            seen.append((selected, entry, planner))
        return SimpleNamespace(result=result(selected, entry) if callable(result) else result)
    monkeypatch.setattr(ai_ops, "EntryDialog", dialog)


def _select(w, start, end):
    w.text.tag_remove("sel", "1.0", "end")
    w.text.tag_add("sel", start, end)


def test_unassigned_tokens_in_list(window, monkeypatch):
    """文書にある記号で元の語のないものは、仮名リストに「（未入力）」として灰色で出る。ダブルクリックで元の語を入れられる。"""
    w = window
    assert w.tree.item("〔人名Ｘ〕", "values")[1] == "（未入力）" and "unassigned" in w.tree.item("〔人名Ｘ〕", "tags")
    w.text.insert("end", "〔法人Ｙ〕も立ち会う。\n")
    w.refresh()
    assert w.tree.exists("〔法人Ｙ〕")
    seen = []
    _answer(monkeypatch, ("丙川次郎", "人名", "Ｘ"), seen)
    w.tree.selection_set("〔人名Ｘ〕")
    w.on_edit_entry()
    assert seen[0][:2] == ("〔人名Ｘ〕", None)
    assert w.tree.item("〔人名Ｘ〕", "values")[1] == "丙川次郎" and w.real_text().count("丙川次郎は立ち会う") == 1
    assert "〔人名Ｘ〕 の元の語を「丙川次郎」にしました" in str(w.status.cget("text"))
    w.on_undo()                                              # Ctrl+Z 1回で、元の語のない記号に戻る
    assert w.session.dictionary.find("〔人名Ｘ〕") is None and w.tree.item("〔人名Ｘ〕", "values")[1] == "（未入力）"
    w.on_redo()
    assert w.session.dictionary.find("〔人名Ｘ〕").word == "丙川次郎"


def test_standin_in_text_and_other_sheets(window, monkeypatch):
    """「甲」を選び、元の語に実名を入れると、すべてのシートの「甲」が記号になり、プレビューには実名が出る。Ctrl+Z 1回で、
    ほかのシートも一緒に戻る。"""
    w = window
    w.on_add_sheet(TABLE_SHEET)
    w.table_pane.set_cell_text(0, 0, "甲の住所")
    table = w.session.sheet.table
    w.session.rename_sheet(1, "甲の一覧")
    w.show_sheet(0)
    _select(w, "2.0", "2.1")
    _answer(monkeypatch, lambda selected, entry: (("丁野四郎", "人名", "Ａ") if selected == "甲" else None))
    before = w.raw_text()
    w.on_register()
    assert w.raw_text().startswith("# 契約書\n〔人名Ａ〕は、乙に対し") and w.raw_text().count("〔人名Ａ〕") == 3
    assert w.real_text().startswith("# 契約書\n丁野四郎は、乙に対し")
    assert table.text(0, 0) == "〔人名Ａ〕の住所" and w.session.sheets[1].name == "〔人名Ａ〕の一覧"
    assert set(w.session.dictionary.entries) == {"丁野四郎"} and "（5か所）" in str(w.status.cget("text"))   # 文章3・セル・シートの名前
    w.on_undo()
    assert w.raw_text() == before and table.text(0, 0) == "甲の住所" and w.session.sheets[1].name == "甲の一覧"
    assert not w.session.dictionary.entries
    w.on_redo()
    assert table.text(0, 0) == "〔人名Ａ〕の住所" and w.session.dictionary.find("丁野四郎") is not None


def test_register_opens_same_dialog(window, monkeypatch):
    """［選択範囲を仮名化］：語を選べば元の語に、記号を選べば種別と記号の字に、何も選ばなければ空で開く。仮名リストにある記号を
    選べば、ダブルクリックと同じく、その語を入れて開く（［解除］を押せる）。"""
    w = window
    seen = []
    _answer(monkeypatch, None, seen)
    _select(w, "2.3", "2.4")                                 # 「乙」
    w.on_register()
    w.text.tag_remove("sel", "1.0", "end")
    w.on_register()
    assert [s[0] for s in seen] == ["乙", ""]
    w.session.dictionary.register("丙川次郎", "人名", "Ｘ")
    w._after_dictionary_change()
    _select(w, "4.0", "4.5")                                 # 「〔人名Ｘ〕」
    _answer(monkeypatch, lambda selected, entry: UNREGISTER if entry is not None else None, seen)
    w.on_register()
    assert seen[-1][1].word == "丙川次郎" and w.real_text().endswith("丙川次郎は立ち会う。\n")
    assert "〔人名Ｘ〕" not in w.raw_text() and w.session.dictionary.find("丙川次郎") is None


def test_entry_dialog_fields(window, monkeypatch):
    """仮名化の画面に入れておく値と、画面の下の文・［解除］・最初に打つ欄。"""
    from va_document import dialogs
    w, d, seen = window, window.session.dictionary, []

    def look(dlg):
        w.update_idletasks()
        seen.append(dict(word=dlg.word.get(), kind=dlg.kind.get(), letters=dlg.letters.get(), note=str(dlg.note.cget("text")).replace("\u00a0", " "),
                         unregister=str(dlg.unregister_button.cget("state"))))
        dlg.destroy()
    monkeypatch.setattr(dialogs._Dialog, "run", look)
    planner = lambda *a: (w.session.plan_bind(sel, *a).describe(), None, False)
    sel = "〔人名Ｘ〕"
    EntryDialog(w, d, sel, planner=planner)
    assert seen[-1]["word"] == "" and (seen[-1]["kind"], seen[-1]["letters"]) == ("人名", "Ｘ")
    assert seen[-1]["unregister"] == "disabled" and seen[-1]["note"] == ""      # 元の語が空のあいだは、文を出さない
    sel = "甲"
    EntryDialog(w, d, sel, planner=planner)
    assert (seen[-1]["word"], seen[-1]["letters"]) == ("甲", "")
    d.register("丙川次郎", "法人", "Ｂ")
    EntryDialog(w, d, entry=d.find("丙川次郎"))
    assert (seen[-1]["word"], seen[-1]["kind"], seen[-1]["letters"], seen[-1]["unregister"]) == ("丙川次郎", "法人", "Ｂ", "normal")


def test_entry_dialog_note_and_ok(window, monkeypatch):
    """画面の下に、［変更］で何が起きるかを出す。元の語を直すと、置き換える字と数が出る。"""
    from va_document import dialogs
    w, d = window, window.session.dictionary
    notes = []

    def run(dlg):
        dlg.letters.set("Ａ")
        notes.append(str(dlg.note.cget("text")).replace("\u00a0", " "))
        dlg.word.set("丁野四郎")
        notes.append(str(dlg.note.cget("text")).replace("\u00a0", " "))
        dlg.ok()
    monkeypatch.setattr(dialogs._Dialog, "run", run)
    _select(w, "2.0", "2.1")
    result, plan = ai_ops.entry_form(w, w.session, "甲")
    assert notes[0] == "「甲」を 〔人名Ａ〕 として仮名化します。"     # 元の語が選んだ字のままなら、今と同じ仮名化
    assert notes[1] == "すべてのシートの「甲」（3か所）を 〔人名Ａ〕 に置き換え、プレビューと PDF には「丁野四郎」と出します。"
    assert result == ("丁野四郎", "人名", "Ａ") and plan.standin == "甲" and plan.count == 3


def test_table_cell_standin(window, monkeypatch):
    """テーブルでセルを1つ選んで押しても、同じ画面と働き。Ctrl+Z 1回で、ほかのシートも一緒に戻る。"""
    w = window
    w.on_add_sheet(TABLE_SHEET)
    pane = w.table_pane
    pane.set_cell_text(0, 0, "乙")
    pane.set_cell_text(1, 0, "乙の子")
    pane.grid.select(0, 0)
    _answer(monkeypatch, lambda selected, entry: ("乙山花子", "人名", "Ｂ") if selected == "乙" else None)
    pane.on_register()
    s = w.session.sheet.table
    assert s.text(0, 0) == "〔人名Ｂ〕" and s.text(1, 0) == "〔人名Ｂ〕の子"
    assert "〔人名Ｂ〕に対し" in w.session.sheets[0].text
    pane.on_undo()
    s = w.session.sheet.table
    assert s.text(0, 0) == "乙" and "乙に対し" in w.session.sheets[0].text and not w.session.dictionary.entries
    w.show_sheet(0)
    assert "乙に対し" in w.raw_text()


def test_ai_draft_round_trip(window, monkeypatch):
    """claude.ai との往復（2026-12-18）：空の構文ファイルを渡し、「〔人名Ａ〕を原告、〔法人Ｂ〕を被告として…」と頼んだ回答を
    取り込むと、記号は「（未入力）」の行になり、元の語を入れると、プレビューと PDF の字が実名になる。"""
    from pathlib import Path
    w = window
    w._load_text("")
    w.session.doc_id, w.session.version = "B8LBWYRV", 1
    w.session.sheet.changed_version = 0
    w.refresh()
    seen = []
    monkeypatch.setattr(ai_ops, "warn_taken_in", lambda parent, origin, problems: seen.extend(problems))
    answer = (Path(__file__).parent / "data" / "AI往復試験" / "回答_起案.txt").read_text(encoding="utf-8")
    w.put_answer(answer, "AI の回答")
    w.refresh()
    assert "〔人名Ａ〕、〔法人Ｂ〕" in seen[0] and "（未入力）" in seen[0]
    assert [w.tree.item(t, "values")[1] for t in ("〔人名Ａ〕", "〔法人Ｂ〕")] == ["（未入力）", "（未入力）"]
    _answer(monkeypatch, lambda selected, entry: {"〔人名Ａ〕": ("甲野太郎", "人名", "Ａ"),
                                                  "〔法人Ｂ〕": ("乙山商事株式会社", "法人", "Ｂ")}[selected])
    for token in ("〔人名Ａ〕", "〔法人Ｂ〕"):
        w.tree.selection_set(token)
        w.on_edit_entry()
    assert "原告甲野太郎は、被告乙山商事株式会社に対し" in w.real_text()
    assert "〔人名Ａ〕" in w.raw_text() and not w.session.unassigned_tokens()


def test_selection_shows_over_registered(window):
    """仮名化した語を選ぶと、選んだ範囲の色が仮名化の地の色より上に出る（2026-12-18 班長指摘）。"""
    names = window.text.tag_names()                         # 優先の低い順
    assert names.index("registered") < names.index("sel")


def test_token_at():
    """カーソルの位置にある記号。〕のすぐ右も、その記号の上とする。2つの記号の間なら、次の記号。"""
    line = "甲〔人名Ａ〕〔法人Ｂ〕は"
    assert token_at(line, 0) is None and token_at(line, 12) is None
    assert token_at(line, 1) == (1, 6) and token_at(line, 3) == (1, 6)
    assert token_at(line, 6) == (6, 11) and token_at(line, 11) == (6, 11)


def test_register_takes_token_at_cursor(window, monkeypatch):
    """字を選ばずに［仮名化］を押すと、カーソルが記号の上にあれば、その記号を選んで画面を開く（2026-12-18 班長指示）。"""
    w = window
    seen = []
    _answer(monkeypatch, None, seen)
    w.text.tag_remove("sel", "1.0", "end")
    for at, want in (("4.2", "〔人名Ｘ〕"), ("4.5", "〔人名Ｘ〕"), ("4.0", "〔人名Ｘ〕"), ("4.6", ""), ("2.1", "")):
        w.text.tag_remove("sel", "1.0", "end")
        w.text.mark_set("insert", at)
        w.on_register()
        assert seen[-1][0] == want, at
        assert (w._sel_range() == ("4.0", "4.5")) == bool(want)


def test_table_editor_takes_token_at_cursor(window, monkeypatch):
    """テーブルのセルの入力欄でも、字を選ばずに押すと、カーソルの上の記号を選んで画面を開く。"""
    w = window
    w.on_add_sheet(TABLE_SHEET)
    pane = w.table_pane
    pane.set_cell_text(0, 0, "〔人名Ｘ〕の住所")
    pane.grid.select(0, 0)
    pane.grid.begin_edit()
    pane.grid.editor.mark_set("insert", "1.3")
    seen = []
    _answer(monkeypatch, None, seen)
    pane.on_register()
    assert seen[-1][0] == "〔人名Ｘ〕"
    assert w.session.sheet.table.text(0, 0) == "〔人名Ｘ〕の住所"
