"""構文ファイルのないシートを、PDF から作り直す（reopen.rebuild_sheets・pdfmarkdown.convert_sheet・table\\rebuild.py。2026-12-14
班長決定。検討_VA_Tableの統合_設計書.md の3.4）。名前はすべて架空のもの。"""
import io
from pathlib import Path

import pypdfium2
import pytest
from PIL import Image, ImageChops

from va_document import config, images, reopen, vamd
from va_document.doctypes import LANDSCAPE, PORTRAIT, TABLE_SHEET, TEXT_SHEET
from va_document.opening import REBUILD, SKIP, VIEW, SheetsMissing
from va_document.session import Session
from va_document.table import syntax

DATA = Path(__file__).parent / "data"

# 家系図（離婚の×・亡くなった人の×・カギ線）
FAMILY = """[COLS] 6*30
[ROWS] 5*60
[TITLE] 相続関係説明図
B2: :-: 夫
B3: :-: **架空太郎**
F2: 妻
F3: 架空花子
J3: 前妻　見本和子
B12: 長男
B13: 架空一郎
F12: 長女
F13: 架空次子
[HLINE] 2 B-D 細線
[HLINE] 5 B-D 細線
[VLINE] B 2-4 細線
[VLINE] E 2-4 細線
[HLINE] 2 F-H 細線
[HLINE] 5 F-H 細線
[VLINE] F 2-4 細線
[VLINE] I 2-4 細線
[HLINE] 12 B-D 細線
[HLINE] 15 B-D 細線
[VLINE] B 12-14 細線
[VLINE] E 12-14 細線
[HLINE] 12 F-H 細線
[HLINE] 15 F-H 細線
[VLINE] F 12-14 細線
[VLINE] I 12-14 細線
[CONNECT] B2:D4 F2:H4 右へ 外周から 手前で曲げる 二重線 ×
[CONNECT] B2:H4 B12:D14 下へ 中央から 真ん中で曲げる 細線
[CONNECT] B2:H4 F12:H14 下へ 中央から 真ん中で曲げる 細線
[DIAGONAL] × B2:D4
"""

# 縮めて入れる一覧・折り返し・右寄せ・均等割付・上下の中央・字下げ・傍点
LEDGER = """[COLS] 10 30 60 40 40 70
[ROWS] 8 16*6
[FONTSIZE] 12
[WRAP] C2:C7 F2:F7
[HEADER] --: 別紙2
A1: :-: :|: 番号
B1: :-: :|: 名目
C1: :-: :|: 内容
D1: :-: :|: 金額
E1: :-: :|: 支払日
F1: :-: :|: 摘要
A2: :-: :|: 1
B2: :|: [治療費]{5}
C2: 架空病院における令和8年4月から同年9月までの通院に要した費用
D2: --: :|: 123,456円
E2: :-: :_: 令和8年9月30日
F2: ->1 甲3の領収書のとおり。<br>ただし、*文書料*を除く。
A3: :-: :|: 2
B3: :|: [交通費]{5}
C3: 電車・バス代
D3: --: :|: 7,890円
E3: :-: :_: 令和8年9月30日
A4: :-: :|: 3
B4: :|: [慰謝料]{5}
D4: --: :|: 1,000,000円
A7: :-: :|: 計
D7: --: :|: 1,131,346円
[HLINE] 1 A-F 太線
[HLINE] 2 A-F 二重線
[HLINE] 3 A-F 点線
[HLINE] 4 A-F 点線
[HLINE] 5 A-F 点線
[HLINE] 6 A-F 点線
[HLINE] 7 A-F 細線
[HLINE] 8 A-F 太線
[VLINE] A 1-7 太線
[VLINE] B 1-7 細線
[VLINE] C 1-7 細線
[VLINE] D 1-7 細線
[VLINE] E 1-7 細線
[VLINE] F 1-7 細線
[VLINE] G 1-7 太線
"""

# 幅の違う列・行の家系図（箱は1つのセル。叔母の欄だけ、罫線で囲んでいない）
FAMILY2 = """[COLS] 34 9 34 14 34 9 34
[ROWS] 6 14 5 7 14 6 14
[WRAP] A2:G7
A2: :-: 祖父<br>架空古太郎
C2: :-: 祖母<br>架空古子
A5: :-: :|: 父<br>架空太郎
C5: :-: :|: 母<br>架空花子
E5: :-: :|: 叔父<br>架空次郎
G5: :-: :|: 叔母<br>見本和子
A7: :-: 長男<br>**架空一郎**
C7: :-: 長女<br>架空次子
[HLINE] 2 A-A 細線
[HLINE] 3 A-A 細線
[HLINE] 2 C-C 細線
[HLINE] 3 C-C 細線
[HLINE] 5 A-A 細線
[HLINE] 6 A-A 細線
[HLINE] 5 C-C 細線
[HLINE] 6 C-C 細線
[HLINE] 5 E-E 点線
[HLINE] 6 E-E 点線
[HLINE] 7 A-A 太線
[HLINE] 8 A-A 太線
[HLINE] 7 C-C 細線
[HLINE] 8 C-C 細線
[VLINE] A 2-2 細線
[VLINE] B 2-2 細線
[VLINE] C 2-2 細線
[VLINE] D 2-2 細線
[VLINE] A 5-5 細線
[VLINE] B 5-5 細線
[VLINE] C 5-5 細線
[VLINE] D 5-5 細線
[VLINE] E 5-5 点線
[VLINE] F 5-5 点線
[VLINE] A 7-7 太線
[VLINE] B 7-7 太線
[VLINE] C 7-7 細線
[VLINE] D 7-7 細線
[CONNECT] A2 C2 右へ 外周から 手前で曲げる 二重線
[CONNECT] A2:C2 A5 下へ 中央から 手前で曲げる 細線
[CONNECT] A2:C2 E5 下へ 中央から 手前で曲げる 細線
[CONNECT] A2:C2 G5 下へ 中央から 手前で曲げる 細線
[CONNECT] A5 C5 右へ 外周から 手前で曲げる 二重線
[CONNECT] A5:C5 A7 下へ 中央から 真ん中で曲げる 細線
[CONNECT] A5:C5 C7 下へ 中央から 真ん中で曲げる 細線
[DIAGONAL] × A2
[DIAGONAL] 右上がり C2
"""

# いくつかのセルを囲んだ箱。字は左上のセルにあり、下・右の空いたセルにはみ出す
BOXES = """[COLS] 12 20 30 20*3 12*2
[ROWS] 8 12 8*6 16 12
B2: 長男<br>見本次郎太
F2: :-: 甲
B6: 妻<br>見本花
G9: 二男<br>見本三郎
[HLINE] 2 B-C 細線
[HLINE] 2 F-F 細線
[HLINE] 3 F-F 細線
[HLINE] 4 B-C 細線
[HLINE] 6 B-B 細線
[HLINE] 8 B-B 細線
[HLINE] 9 G-H 細線
[HLINE] 10 G-H 細線
[VLINE] B 2-3 細線
[VLINE] B 6-7 細線
[VLINE] C 6-7 細線
[VLINE] D 2-3 細線
[VLINE] F 2-2 細線
[VLINE] G 2-2 細線
[VLINE] G 9-9 細線
[VLINE] I 9-9 細線
"""

# 罫線のない一覧
PLAIN = """[COLS] 20 45 25 60
[ROWS] 8*10
A1: 日付
B1: 相手方
C1: --: 金額
D1: 備考
A2: 4月1日
B2: 架空商事
C2: --: 1,200
D2: 現金
A3: 4月15日
B3: 見本工業株式会社
C3: --: 30,000
A5: 5月2日
B5: 架空商事
C5: --: 4,500
D5: 振込
"""


@pytest.fixture
def session(tmp_path):
    s = Session(config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル")))
    yield s
    s.close()


def put_table(s, body, orientation=PORTRAIT):
    sheet = s.add_sheet(TABLE_SHEET)
    sheet.table, unknown = syntax.parse_sheet(body.split("\n"))
    sheet.orientation = orientation
    assert not unknown
    return sheet


def reopen_without(s, tmp_path, *orders, **how):
    """保存し、orders（何枚目か）のシートの構文ファイルを消してから、PDF から作り直して開いた (Session, OpenResult, PDF)。"""
    pdf = tmp_path / "もと.pdf"
    s.save(pdf_path=pdf)
    for k in orders:
        s.vamd_path_of(s.sheets[k - 1]).unlink()
    s.close()
    new = Session(s.cfg)
    return new, new.open_pdf(pdf, lost=REBUILD, **how), pdf


def pictures(pdf):
    with pypdfium2.PdfDocument(str(pdf)) as doc:
        return [page.render(scale=1.5).to_pil().convert("L") for page in doc]


def looks_same(s, pdf, tmp_path):
    """s を保存した PDF の見た目（画素）が、pdf と同じか。"""
    again = tmp_path / "作り直し.pdf"
    s.save(pdf_path=again)
    a, b = pictures(pdf), pictures(again)
    return len(a) == len(b) and not any(ImageChops.difference(x, y).getbbox() for x, y in zip(a, b))


# ---------- テキスト ----------

@pytest.mark.parametrize("sample, doc_type", [
    ("裁判所", "Saiban"), ("裁判所", "Business"), ("半角と箇条書き", "Saiban"), ("半角と箇条書き", "Kouyou"), ("長い文書", "Saiban"),
    ("契約書1", "Keiyaku1"), ("契約書2", "Keiyaku2"), ("内容証明", "Naiyou"), ("公用文", "Kouyou"), ("技術", "Technical")])
def test_text_sheet_comes_back_as_written(session, tmp_path, sample, doc_type):
    """VA公用文と比べている見本が、字も記号も元のとおりに戻る（空白と段落の印が PDF にあるため）。"""
    text = (DATA / sample / "見本.md").read_text(encoding="utf-8").strip("\n")
    session.settings = vamd.Settings(doc_type).normalized()
    session.put_text("1枚目。")
    session.add_sheet(TEXT_SHEET)
    session.put_text(text)
    s, r, pdf = reopen_without(session, tmp_path, 2)
    assert s.sheets[1].text == text
    assert looks_same(s, pdf, tmp_path)


@pytest.mark.parametrize("continued", [True, False])
def test_headings_continue_from_the_sheet_before(session, tmp_path, continued):
    """見出しの番号がシートの間で続く文書（オプションの「見出し番号連続」）では、途中の番号から始まる見出しも、見出しに戻る。"""
    session.settings.heading_continued = continued
    session.put_text("# 当事者\n申立人。\n# 経緯\n次のとおり。")
    session.add_sheet(TEXT_SHEET)
    second = "# 主張\n争う。\n## 理由\n次のとおり。"
    session.put_text(second)
    session.add_sheet(TEXT_SHEET)
    third = "# 結語\n以上のとおり。"
    session.put_text(third)
    s, _, pdf = reopen_without(session, tmp_path, 2, 3)
    assert [x.text for x in s.sheets[1:]] == [second, third] and looks_same(s, pdf, tmp_path)


def test_header_footer_bold_and_table_in_text(session, tmp_path):
    session.put_text("1枚目。")
    session.add_sheet(TEXT_SHEET)
    text = "\n".join(["[HEADER] --: 別紙", "[FOOTER] 架空の件", ":=: 一覧", "**重要**な点は、次のとおり。", "| 氏名 | 続柄 |",
                      "|---|---|", "| 見本和子 | 長女 |", "<<<", "2ページ目。"])
    session.put_text(text)
    s, _, _ = reopen_without(session, tmp_path, 2)
    assert s.sheets[1].text == text


# ---------- テーブル ----------

@pytest.mark.parametrize("body, orientation", [(FAMILY, LANDSCAPE), (BOXES, PORTRAIT), (LEDGER, PORTRAIT), (PLAIN, PORTRAIT),
                                               (FAMILY + "[PAGES] 2 1\n", LANDSCAPE)])
def test_table_sheet_looks_the_same(session, tmp_path, body, orientation):
    session.put_text("1枚目。")
    sheet = put_table(session, body, orientation)
    s, r, pdf = reopen_without(session, tmp_path, 2)
    new = s.sheets[1]
    assert new.kind == TABLE_SHEET and new.orientation == orientation and new.table.font_size == sheet.table.font_size
    assert new.table.cells == sheet.table.cells
    assert looks_same(s, pdf, tmp_path) and "置けませんでした" not in r.messages[0]


def test_lines_that_cannot_be_placed_are_reported(session, tmp_path):
    session.put_text("1枚目。")
    sheet = put_table(session, FAMILY2, LANDSCAPE)
    s, r, _ = reopen_without(session, tmp_path, 2)
    assert len(r.messages) == 1 and "線のうち 1 本は、置けませんでした" in r.messages[0] and "家系図の線" in r.messages[0]
    table = s.sheets[1].table
    assert table.hlines == sheet.table.hlines and table.vlines == sheet.table.vlines and len(table.connectors) == 6


def test_empty_table_sheet(session, tmp_path):
    session.put_text("1枚目。")
    session.add_sheet(TABLE_SHEET)
    s, _, _ = reopen_without(session, tmp_path, 2)
    assert not s.sheets[1].table.cells and not s.sheets[1].table.hlines


def test_same_picture_with_two_numbers(session, tmp_path):
    """中身が同じ画像は PDF に1つだけ入り、番号が2つ付く。どの場所にも、別々の番号を戻す。"""
    buf = io.BytesIO()
    Image.new("RGB", (60, 40), (200, 120, 40)).save(buf, "PNG")
    for _ in range(3):                          # 番号は、文書にないものを順に振る
        session.images[len(session.images) + 1] = images.from_bytes(buf.getvalue())
    session.put_text("1枚目。\n[IMAGE 2]{10}")
    put_table(session, "[COLS] 30*3\n[ROWS] 20*3\nA1: [IMAGE 1]\nC3: [IMAGE 3]\n[HLINE] 1 A-C 細線\n[HLINE] 4 A-C 細線\n"
                       "[VLINE] A 1-3 細線\n[VLINE] D 1-3 細線\n[HLINE] 2 A-C 細線\n[HLINE] 3 A-C 細線\n[VLINE] B 1-3 細線\n"
                       "[VLINE] C 1-3 細線")
    s, _, pdf = reopen_without(session, tmp_path, 2)
    assert s.sheets[1].table.cells == {(0, 0): "[IMAGE 1]", (2, 2): "[IMAGE 3]"} and not s.missing_images()
    assert looks_same(s, pdf, tmp_path)


# ---------- 開く ----------

@pytest.fixture
def document(session):
    """〔人名Ａ〕が1枚目と2枚目に、〔人名Ｂ〕が2枚目だけにある、3枚の文書。"""
    session.dictionary.register("甲野太郎", "人名")
    session.dictionary.register("丙川花子", "人名")
    session.put_text("甲野太郎の申立て。")
    put_table(session, "A1: 甲野太郎\nB1: 丙川花子")
    session.add_sheet(TEXT_SHEET, "丁田の別紙")
    session.put_text("甲野太郎と丙川花子。")
    session.pseudonymize_sheets()
    return session


def test_known_words_become_tokens_again(document, tmp_path):
    """ほかのシートから求めた語は記号に戻り、見つからないシートにしかない語は実名のまま残る（そのことを知らせる）。"""
    s, r, _ = reopen_without(document, tmp_path, 2, 3)
    assert s.sheets[1].table.cells == {(0, 0): "〔人名Ａ〕", (0, 1): "丙川花子"} and s.sheets[2].text == "〔人名Ａ〕と丙川花子。"
    assert [x.name for x in s.sheets] == ["シート1", "シート2", "シート3"] and s.current == 0
    assert len(r.messages) == 1 and "「シート2」（2 枚目）、「シート3」（3 枚目）" in r.messages[0]
    assert "実名のままです" in r.messages[0] and not r.unresolved


def test_saving_makes_the_lost_files(document, tmp_path):
    s, _, pdf = reopen_without(document, tmp_path, 1)
    assert s.is_modified() and s.doc_id == document.doc_id and not s.outside_sheets()
    s.save()
    assert s.vamd_path_of(s.sheets[0]).exists()
    s.close()
    again = Session(s.cfg)
    r = again.open_pdf(pdf)
    assert not r.messages and r.recovery.exact and not again.is_modified()
    assert [x.number for x in again.sheets] == [1, 2, 3] and again.add_sheet(TEXT_SHEET).number == 4


def test_lost_sheets_are_asked_before_opening(document, tmp_path):
    """どうするかを決めるまで、今の文書も、編集中の印も変えない。"""
    reopen_without(document, tmp_path, 2)[0].close()
    pdf = tmp_path / "もと.pdf"
    s = Session(document.cfg)
    s.put_text("今の文書。")
    with pytest.raises(SheetsMissing) as e:
        s.open_pdf(pdf)
    assert e.value.total == 3 and e.value.can_rebuild and e.value.names[0].startswith("2 枚目（")
    assert s.sheets[0].text == "今の文書。" and s.mark is None
    r = s.open_pdf(pdf, lost=SKIP)
    assert [x.number for x in s.sheets] == [1, 3] and "PDF から消えます" in r.messages[0]


def test_cannot_rebuild_without_a_matching_pdf(document, tmp_path):
    reopen_without(document, tmp_path, 2)[0].close()
    first = document.vamd_path_of(document.sheets[0])
    s = Session(document.cfg)
    with pytest.raises(SheetsMissing) as e:
        s.open_vamd(first, False)                               # PDF なしで開く
    assert not e.value.can_rebuild
    text = first.read_text(encoding="utf-8")
    assert "1/3" in text
    first.write_bytes(text.replace("1/3", "1/4").encode("utf-8"))        # PDF と、シートの数が違う
    third = document.vamd_path_of(document.sheets[2])
    third.write_bytes(third.read_text(encoding="utf-8").replace("3/3", "3/4").encode("utf-8"))
    with pytest.raises(SheetsMissing) as e:
        s.open_pdf(tmp_path / "もと.pdf")
    assert not e.value.can_rebuild


def test_view_only(document, tmp_path):
    s, _, _ = reopen_without(document, tmp_path, 2, access=VIEW)
    assert s.read_only and not s.is_modified() and len(s.sheets) == 3


def test_answered_words_become_tokens_in_rebuilt_sheets(document, tmp_path):
    """元の語を利用者が答えた記号は、作り直したシートの字でも記号になる。"""
    reopen_without(document, tmp_path, 2)[0].close()
    third = document.vamd_path_of(document.sheets[2])
    third.write_bytes(third.read_text(encoding="utf-8").replace("〔人名Ａ〕と〔人名Ｂ〕。", "全く違う文。〔人名Ｂ〕").encode("utf-8"))
    s = Session(document.cfg)
    r = s.open_pdf(tmp_path / "もと.pdf", lost=REBUILD)
    assert r.unresolved == ["〔人名Ｂ〕"] and s.sheets[1].table.cells[0, 1] == "丙川花子"
    s.resolve({"〔人名Ｂ〕": "丙川花子"})
    assert s.sheets[1].table.cells[0, 1] == "〔人名Ｂ〕"


def test_failure_keeps_the_current_document(document, tmp_path, monkeypatch):
    reopen_without(document, tmp_path, 2)[0].close()
    s = Session(document.cfg)
    s.put_text("今の文書。")

    def broken(*args):
        raise KeyError("甲野太郎")
    monkeypatch.setattr(reopen, "rebuild", broken)
    with pytest.raises(reopen.RebuildFailed) as e:
        s.open_pdf(tmp_path / "もと.pdf", lost=REBUILD)
    assert "2 枚目" in str(e.value) and "甲野太郎" not in str(e.value) and s.sheets[0].text == "今の文書。" and s.mark is None
