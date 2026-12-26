"""テンプレート（.vamt）：書き出し・開く・画面の操作（2026-12-27 班長決定。仕様.md の9.4）。使う字はすべて架空のもの。"""
import copy
from pathlib import Path
from tkinter import filedialog, messagebox

import pytest
from PIL import Image

from test_app import window  # noqa: F401（画面の fixture）
from va_document import config, file_ops, images, template, vamd
from va_document.doctypes import LANDSCAPE, TABLE_SHEET, TEXT_SHEET
from va_document.session import Session

BODY = ":=: 合意書\n--: 〔人名Ａ〕\n# 目的\n　甲野太郎は、[合意]{5}する。\n\n| 項目 | 額 |\n|---{8}|---:|\n| 〔番号金額〕 | 1 |\n[IMAGE 2]{30}"


@pytest.fixture
def cfg(tmp_path):
    return config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル"))


@pytest.fixture
def two_sheets(cfg):
    """テキストとテーブル（横向き）の2枚で、甲野太郎を仮名化した文書。"""
    s = Session(cfg)
    s.settings = vamd.Settings("Business", line_numbers=True, page_continued=False,
                               heading_continued=True, toc_all=False).normalized()
    s.put_text(BODY)
    s.add_sheet(TABLE_SHEET, "甲野太郎の一覧")
    s.sheet.orientation = LANDSCAPE
    t = s.sheet.table
    t.set_text(0, 0, "甲野太郎")
    t.set_text(2, 1, ":-: 〔その他契約日〕\n予定")
    t.put_image((3, 1, 5, 2), 4)
    s.dictionary.register("甲野太郎", "人名", "売主")
    return s


def test_round_trip(two_sheets, cfg, tmp_path):
    """すべてのシートの中身・名前・用紙の向きと、文書の設定が、書き出して開いても変わらない。実名・文書ID・版は書かない。"""
    path = tmp_path / "ひな形.vamt"
    two_sheets.save_template(path)
    text = path.read_text(encoding="utf-8")
    assert "甲野太郎" not in text and "〔人名売主〕" in text
    assert two_sheets.doc_id not in text and "文書ID" not in text.split("==== VA Document テンプレート ")[-1]
    before = path.read_bytes()
    got = Session(cfg)
    result = got.open_template(path)
    assert got.settings == two_sheets.settings
    assert [(s.number, s.kind, s.name, s.orientation, s.body()) for s in got.sheets] == \
        [(s.number, s.kind, s.name, s.orientation, s.body()) for s in two_sheets.sheets]
    assert result.messages == [] and "記入欄 4 つ" in result.note
    assert got.unassigned_tokens() == ["〔人名Ａ〕", "〔人名売主〕", "〔番号金額〕", "〔その他契約日〕"]
    # 新しい文書であり、保存しても、テンプレートは書き換わらない
    assert got.pdf_path is None and got.version == 0 and got.doc_id != two_sheets.doc_id
    got.save(pdf_path=tmp_path / "書面.pdf")
    assert path.read_bytes() == before
    # もう一度テンプレートにしても、同じ中身になる
    got.save_template(tmp_path / "2.vamt")
    assert (tmp_path / "2.vamt").read_bytes() == before


def test_saved_document_is_not_touched(two_sheets, tmp_path):
    """保存した文書からも作れ、文書の PDF・構文ファイル・版・保存の状態は変わらない。"""
    two_sheets.save(pdf_path=tmp_path / "書面.pdf")
    files = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    settings = copy.copy(two_sheets.cfg.pdf_folders)
    two_sheets.save_template(tmp_path / "ひな形.vamt")
    assert not two_sheets.is_modified() and two_sheets.version == 1
    assert all(p.read_bytes() == data for p, data in files.items()) and two_sheets.cfg.pdf_folders == settings


@pytest.mark.parametrize("doc_type", list(vamd.DOC_TYPES))
def test_every_doc_type(doc_type, cfg, tmp_path):
    s = Session(cfg)
    s.settings = vamd.Settings(doc_type, line_numbers=True, one_width=True).normalized()
    s.put_text("字")
    s.save_template(tmp_path / "a.vamt")
    got = Session(cfg)
    got.open_template(tmp_path / "a.vamt")
    assert got.settings == s.settings


def test_answer_of_ai(two_sheets, cfg):
    """AI の回答（前置き・コードブロック・結び）で上書きしたファイルも開ける。コードブロックでなければ、``` は本文の字のまま。"""
    text = template.build(two_sheets.settings, two_sheets.sheets)
    body = text[text.index("==== VA Document テンプレート 種類"):]
    settings, sheets, unknown, total = template.parse("直しました。\n```\n" + body + "```\n以上です。\n")
    assert [s.body() for s in sheets] == [s.body() for s in two_sheets.sheets] and not unknown and total == 2
    two_sheets.sheets[0].text = "上\n```\n下"
    assert template.parse(template.build(two_sheets.settings, two_sheets.sheets))[1][0].text == "上\n```\n下"


def test_prompt_explains_only_the_kinds(two_sheets):
    text, table = two_sheets.sheets
    both, only_text, only_table = template.prompt([text, table]), template.prompt([text]), template.prompt([table])
    assert "マークダウンである" in both and "[COLS]" in both
    assert "[COLS]" not in only_text and "マークダウンである" not in only_table and "[COLS]" in only_table
    # 指示の文の中に、区切りの行と読める行がない
    assert not any(template.SEPARATOR_RE.match(ln) for ln in both.splitlines())


def test_broken_templates(two_sheets, cfg, tmp_path):
    """区切りの行がなければ、今の文書を変えずに断る。設定が読めない・シートが足りない・表の行が読めないときは、知らせて開く。"""
    s = Session(cfg)
    s.put_text("今の文書")
    path = tmp_path / "a.vamt"
    for data in ("ただの文章".encode(), "日本語".encode("cp932"), b""):
        path.write_bytes(data)
        with pytest.raises(template.NotTemplate):
            s.open_template(path)
        assert s.sheet.text == "今の文書"
    text = template.build(two_sheets.settings, two_sheets.sheets)
    head = text.index("==== VA Document テンプレート 種類")
    second = text.index("==== VA Document テンプレート 種類", head + 5)
    path.write_text(text[:second].replace("種類 ", "種別 "), encoding="utf-8")
    messages = s.open_template(path).messages
    assert len(messages) == 2 and "文書の種類" in messages[0] and "2 枚" in messages[1]
    path.write_text(text + "読めない行\n", encoding="utf-8")
    assert "読めなかった行 1 行" in s.open_template(path).messages[0]


# ---------- 画面 ----------

def _dialogs(monkeypatch, save="", open_=""):
    """ファイルを選ぶ画面を差し替え、渡された引数の記録を返す。"""
    asked = []
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **k: asked.append(k) or str(save))
    monkeypatch.setattr(filedialog, "askopenfilename", lambda **k: asked.append(k) or str(open_))
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)       # 保存しない
    return asked


def test_menu_saves_and_opens(window, tmp_path, monkeypatch):  # noqa: F811
    """［テンプレートとして保存…］→［開く］。フォルダは、テンプレート・PDF・［開く］で別々に覚える。"""
    docs, there, pdfs = tmp_path / "ドキュメント", tmp_path / "共有", tmp_path / "PDF"
    there.mkdir()
    pdfs.mkdir()
    monkeypatch.setattr(vamd, "documents_folder", lambda: docs)
    asked = _dialogs(monkeypatch, there / "ひな形", there / "ひな形.vamt")      # 拡張子を書かなくても付く
    window.cfg.pdf_folders = [str(pdfs)]
    window.file_menu.invoke("テンプレートとして保存…")
    assert asked[-1]["initialdir"] == str(docs / "テンプレート") and (docs / "テンプレート").is_dir()
    path = there / "ひな形.vamt"
    text = path.read_text(encoding="utf-8")
    assert "甲野太郎" not in text and "ひな形.vamt" in window.status.cget("text")
    assert window.session.pdf_path is None
    assert config.load(tmp_path / "settings.json").template_folder == str(there)
    raw = window.raw_text()
    window._ask_pdf_path()
    assert asked[-1]["initialdir"] == str(pdfs)
    window.on_open()
    assert asked[-1]["initialdir"] == str(pdfs)             # まだ［開く］を使っていなければ、PDF のフォルダ
    assert window.raw_text().rstrip() == raw.rstrip() and window.cfg.open_folder == str(there)
    rows = [window.tree.item(i, "values") for i in window.tree.get_children()]
    assert any("（未入力）" in str(r) for r in rows)
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)       # 上書きする
    window.on_save_template()
    assert asked[-1]["initialdir"] == str(there)
    assert file_ops.start_in("", str(tmp_path / "ない")) == {}      # どれもなければ、Windows に任せる
    # 覚えたフォルダがなくなったら、はじめのフォルダに戻す
    window.cfg.template_folder = str(tmp_path / "ない")
    window.on_save_template()
    assert asked[-1]["initialdir"] == str(docs / "テンプレート")


def test_list_is_shown_for_fields(window, tmp_path, monkeypatch):  # noqa: F811
    """［AI 連携］を外していても、記入欄のあるテンプレートを開くと、仮名リストを出す（設定は変えない）。"""
    path = tmp_path / "a.vamt"
    window.session.save_template(path, window.real_text())
    _dialogs(monkeypatch)
    window.on_close_document()
    window.cfg.ai_visible = False
    window._sync_ai_area()
    assert not window.ai_shown()
    window.open_path(path)
    assert window.ai_shown() and not window.cfg.ai_visible
    window.on_close_document()
    assert not window.ai_shown()


def test_refusals(window, tmp_path, monkeypatch):  # noqa: F811
    """白紙では押せない。構文ファイルのフォルダには保存しない。文書の中に区切りの行があれば保存しない。"""
    vamds = Path(window.cfg.vamd_folder)
    vamds.mkdir(parents=True, exist_ok=True)
    answers = [str(vamds / "a.vamt"), ""]
    warned = []
    monkeypatch.setattr(vamd, "documents_folder", lambda: tmp_path)
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **k: answers.pop(0))
    monkeypatch.setattr(messagebox, "showwarning", lambda *a, **k: warned.append(a[1]))
    monkeypatch.setattr(messagebox, "showerror", lambda *a, **k: warned.append(a[1]))
    assert not window.on_save_template()
    assert len(warned) == 1 and not answers and not list(vamds.glob("*.vamt"))
    line = f"==== VA Document テンプレート {vamd.separator_items(vamd.Settings(), vamd.SheetInfo())} ===="
    window.text.insert("end", "\n" + line)
    assert not window.on_save_template() and "区切りの行" in warned[-1]
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)
    window.on_close_document()
    assert window.file_menu.entrycget("テンプレートとして保存…", "state") == "disabled" and not window.on_save_template()


def test_other_suffix_does_not_overwrite(window, tmp_path, monkeypatch):  # noqa: F811
    pdf = tmp_path / "書面.pdf"
    pdf.write_bytes(b"x")
    monkeypatch.setattr(vamd, "documents_folder", lambda: tmp_path)
    _dialogs(monkeypatch, pdf)
    assert window.on_save_template() and pdf.read_bytes() == b"x" and (tmp_path / "書面.pdf.vamt").exists()


def test_images_become_blanks(window, tmp_path, monkeypatch):  # noqa: F811
    """画像は入らず、印が残る。印の所で差し替えると、テキストは幅と配置、テーブルは範囲と配置が変わらない。"""
    png = tmp_path / "図.png"
    Image.new("RGB", (40, 30), "white").save(png)
    _dialogs(monkeypatch, tmp_path / "a.vamt", png)
    monkeypatch.setattr(vamd, "documents_folder", lambda: tmp_path)
    s = window.session
    n = s.add_picture(images.from_file(png), window.raw_text())
    window.text.insert("end", f"\n--: [IMAGE {n}]{{12}}")
    s.put_text(window.real_text())
    s.add_sheet(TABLE_SHEET)
    m = s.add_picture(images.from_file(png))
    s.sheet.table.set_text(1, 1, f":-: 上\n[IMAGE {m}]{{3行2列}}")
    s.current = 0
    assert window.on_save_template() and "画像は入りません" in window.status.cget("text")
    window.open_path(tmp_path / "a.vamt")
    s = window.session
    assert s.images == {} and s.missing_images(window.real_text()) == [n, m]
    row = next(k for k, ln in enumerate(window.raw_text().split("\n"), start=1) if "[IMAGE" in ln)
    window.text.mark_set("insert", f"{row}.0")
    window.on_image_replace()
    assert window._line(row) == f"--: [IMAGE {m + 1}]{{12}}" and s.missing_images(window.real_text()) == [m]
    window.show_sheet(1)
    pane = window.table_pane
    pane.grid.select(1, 1)
    pane.on_image()
    assert pane.current_sheet.text(1, 1) == f":-: 上\n[IMAGE {m + 2}]{{3行2列}}" and not s.missing_images()
    # 画像のある所では、今までどおり、選んだ範囲（1つのセル）に入れ直す
    pane.on_image()
    assert "行" not in pane.current_sheet.text(1, 1)


def test_file_types():
    assert "*.vamt" in file_ops.OPEN_FILETYPES[0][1] and ".vamt" in file_ops.DROP_SUFFIXES
