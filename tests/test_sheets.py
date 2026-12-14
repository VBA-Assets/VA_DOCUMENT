"""テキストとテーブルのシートを並べた文書（Ver500。検討_VA_Tableの統合_設計書.md の3・4）。名前はすべて架空のもの。"""
import dataclasses
import io
import re
import shutil
import unicodedata
from pathlib import Path

import pdfplumber
import pypdfium2
import pytest
from PIL import Image
from pypdf import PdfReader

from va_document import config, images, vamd
from va_document.doctypes import LANDSCAPE, PORTRAIT, TABLE_SHEET, TEXT_SHEET
from va_document.opening import SKIP
from va_document.pdffile import page_numbers, read_id, read_sheets
from va_document.pdfpages import PdfPages
from va_document.session import Session
from va_document.table import syntax

DATA = Path(__file__).parent / "data"
NAMES = [("甲野太郎", "人名"), ("乙山商事株式会社", "法人"), ("丙川花子", "人名"), ("丁田市戊町", "地名")]

FIRST = "\n".join(["[HEADER] --: 丙川花子の件", ":=: 申立書", "申立人　甲野太郎", "[TOC]", "# 当事者", "甲野太郎は、乙山商事株式会社の従業員である。",
                   "## 住所", "甲野太郎の住所は、丁田市戊町である。", "[IMAGE 1]{10}", "<<<", "# 経緯", "争いがない。", "--: 以上"])
THIRD = "\n".join([":=: 別紙", "# 乙山商事株式会社の主張", "丙川花子", "乙山商事株式会社", "# 結語", "甲野太郎の主張のとおりである。"])


def picture(color):
    buf = io.BytesIO()
    Image.new("RGB", (60, 40), color).save(buf, "PNG")
    return images.from_bytes(buf.getvalue())


@pytest.fixture
def session(tmp_path):
    """テキスト・テーブル（横、2ページ）・テキストの3枚の文書。"""
    s = Session(config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル")))
    for word, kind in NAMES:
        s.dictionary.register(word, kind)
    assert s.add_picture(picture((200, 120, 40))) == 1
    s.put_text(FIRST)
    sheet = s.add_sheet(TABLE_SHEET, "甲野太郎 相続関係図")
    sheet.orientation = LANDSCAPE
    t = sheet.table
    t.insert_rows(t.rows, 60 - t.rows)
    t.title, t.header, t.footer, t.pages_tall, t.title_rows = "丙川花子の一覧", "甲野太郎", "乙山商事株式会社", 2, (0, 0)
    for key, text in {(0, 0): "氏名", (0, 1): "続柄", (1, 0): "甲野太郎", (1, 1): "丙川花子", (2, 0): "**丙川花子**の妻",
                      (30, 0): "丁田市戊町", (58, 1): "終わり"}.items():
        t.set_text(*key, text)
    t.set_text(3, 2, "[IMAGE 2]{3行2列}")
    assert s.add_picture(picture((20, 90, 200))) == 3           # 表にある番号も避ける
    s.images[2] = s.images.pop(3)
    s.add_sheet(TEXT_SHEET)
    s.put_text(THIRD)
    return s


def save(s, tmp_path, name="申立書.pdf"):
    pdf = tmp_path / "事件" / name
    pdf.parent.mkdir(exist_ok=True)
    s.save(pdf_path=pdf)
    return pdf


def contents(s):
    """文書の中身（実名）：シートごとの (番号, 種類, 名前, 向き, 中身)。"""
    back = s.dictionary.restore
    return [(x.number, x.kind, back(x.name)[0], x.orientation, back(x.body())[0]) for x in s.sheets]


def page_texts(pdf):
    with pdfplumber.open(pdf) as doc:
        return ["".join(c["text"] for c in p.chars) for p in doc.pages]


def pixels(pic):
    """画像の画素（PDF に入れるときに作り直すので、バイト列では比べない）。"""
    im = Image.open(io.BytesIO(pic.data)).convert("RGB")
    return im.size, im.tobytes()


def rendered(data):
    """PDF の各ページの見た目（画素）。"""
    doc = pypdfium2.PdfDocument(data)
    return [page.render().to_pil().tobytes() for page in doc]


# ---------- 保存 ----------

def test_save_writes_one_pdf_and_one_vamd_per_sheet(session, tmp_path):
    pdf = save(session, tmp_path)
    folder = tmp_path / "構文ファイル"
    files = sorted(p.name for p in folder.iterdir())
    doc = session.doc_id
    assert files == [f"{doc}-2.vamd", f"{doc}-3.vamd", f"{doc}.lock", f"{doc}.vamd"]       # .lock は編集中の印（editing.py）
    assert read_id(pdf) == (doc, 1)
    assert read_sheets(pdf) == [(1, TEXT_SHEET, 2), (2, TABLE_SHEET, 2), (3, TEXT_SHEET, 1)]
    sizes = [tuple(round(float(v)) for v in p.mediabox[2:]) for p in PdfReader(pdf).pages]
    assert sizes == [(595, 842)] * 2 + [(842, 595)] * 2 + [(595, 842)]
    # 構文ファイルに、実名（シートの名前も）・PDF の名前・フォルダのパスがない
    for p in folder.iterdir():
        raw = p.read_text(encoding="utf-8")
        for word in [w for w, _ in NAMES] + ["申立書.pdf", str(tmp_path)]:
            assert word not in raw, (p.name, word)
        assert b"\r" not in p.read_bytes()
    # AI に渡すファイルには、そのシートの中身だけがある
    table = vamd.read_file(folder / f"{doc}-2.vamd")
    assert table.sheet == vamd.SheetInfo(2, 2, 3, TABLE_SHEET, "〔人名Ａ〕 相続関係図", LANDSCAPE)
    assert table.body[0].startswith("[COLS]") and "申立人" not in "\n".join(table.body)
    assert table.prompt.rstrip() == syntax.PROMPT.rstrip()
    assert vamd.read_file(folder / f"{doc}.vamd").prompt.rstrip() == vamd.PROMPT.rstrip()
    assert not session.is_modified()
    # 識別子・文書情報に、実名やシートの名前がない
    assert PdfReader(pdf).metadata is None


def test_table_prompt_is_for_va_document():
    for word in ("VA Table", "[SHEET]", ".vatb"):
        assert word not in syntax.PROMPT
    assert "ツール「VA Document」" in syntax.PROMPT and "[COLS]" in syntax.PROMPT


# ---------- 開き直す ----------

@pytest.mark.parametrize("page_number", ["BottomCenter", "TopRight", "None"])
@pytest.mark.parametrize("pages", [True, False])
@pytest.mark.parametrize("headings", [True, False])
def test_reopen_restores_every_name(session, tmp_path, pages, headings, page_number):
    session.settings.page_continued, session.settings.heading_continued = pages, headings
    session.settings.page_number = page_number
    pdf = save(session, tmp_path)
    for start in (pdf, session.vamd_path_of(session.sheets[1])):
        s = Session(session.cfg)
        r = s.open_pdf(start) if start is pdf else s.open_vamd(start)
        assert not r.unresolved and not r.messages and r.recovery.exact
        assert contents(s) == contents(session) and s.settings == session.settings
        assert {e.word: e.token for e in s.dictionary.entries.values()} == \
            {e.word: e.token for e in session.dictionary.entries.values()}
        assert {n: pixels(p) for n, p in s.images.items()} == {n: pixels(p) for n, p in session.images.items()}
        assert not s.is_modified()
        # PDF を開くと最初のシート、構文ファイルを開くとそのシートを見せる
        assert s.current == (0 if start is pdf else 1) and r.text == (FIRST if start is pdf else "")
        assert s.add_sheet().number == 4


@pytest.mark.parametrize("pages, headings, numbers, last", [
    (True, False, ["1/5", "2/5", "3/5", "4/5", "5/5"], ["第１", "第２"]),
    (False, False, ["1/2", "2/2", "1/2", "2/2", "1/1"], ["第１", "第２"]),
    (True, True, ["1/5", "2/5", "3/5", "4/5", "5/5"], ["第３", "第４"]),
    (False, True, ["1/2", "2/2", "1/2", "2/2", "1/1"], ["第３", "第４"]),
])
def test_numbers(session, tmp_path, pages, headings, numbers, last):
    """ページ番号連続・見出し番号連続（設計書の4.1）。見出しの番号は、間のテーブルを飛ばして続く。"""
    from va_document.doctypes import PAGE_NUMBER_LABELS, page_number_text
    style = next(k for k in PAGE_NUMBER_LABELS if "/" in page_number_text(k, 1, 5))
    session.settings.page_number = style
    session.settings.page_continued, session.settings.heading_continued = pages, headings
    texts = page_texts(save(session, tmp_path))
    for text, number in zip(texts, numbers):
        assert text.replace(" ", "").endswith(number)
    made = session.sheets[2].made
    heads = ["".join(g.ch for g in ln.glyphs if g.is_number).strip() for ln in made.lines if any(g.is_number for g in ln.glyphs)]
    assert heads == last


# ---------- 番号と目次（段階5。オプションの「この文書の番号と目次」の3つの設定） ----------

def numbered(cfg, pages, headings, toc):
    """目次が2つのシートにある、4枚の文書（1枚目の目次は、全シートの見出しを載せると2ページになる）。"""
    s = Session(cfg)
    for word, kind in NAMES:
        s.dictionary.register(word, kind)
    s.settings.page_continued, s.settings.heading_continued, s.settings.toc_all = pages, headings, toc
    s.settings.page_number = "BottomRight"                      # 「1/3」の形（印字した番号と総数を確かめるため）
    s.put_text("\n".join([":=: 申立書", "[TOC]", "<<<", "# 当事者", "甲野太郎", "#", "## 甲野太郎の経歴", "### 学歴", "<<<",
                          "# 経緯", "争いがない。", "--: 以上"]))
    sheet = s.add_sheet(TABLE_SHEET, "一覧")
    sheet.table.insert_rows(sheet.table.rows, 60 - sheet.table.rows)
    sheet.table.pages_tall = 2
    sheet.table.set_text(58, 1, "丁田市戊町")
    s.add_sheet(TEXT_SHEET)
    s.put_text("\n".join([":=: 別紙", "[TOC:1]", "# 乙山商事株式会社の主張", "丙川花子"]
                         + [f"# 項目{k}\n## 細目{k}\n丁田市戊町" for k in range(1, 31)]))
    s.add_sheet(TEXT_SHEET)
    s.put_text("# 結語\n甲野太郎の主張のとおりである。")
    return s


def page_lines(pdf):
    """PDF のページごとの字。行を改行で分ける。"""
    out = []
    with pdfplumber.open(pdf) as doc:
        for page in doc.pages:
            text, last = "", None
            for c in page.chars:
                y = round(c["bottom"])
                text += ("\n" if last is not None and y != last else "") + c["text"]
                last = y
            out.append(text)
    return out


def shown_toc(text):
    """PDF の1ページの字から、目次の項目 [(見出しの字, ページの番号)]。点線（.）で見分ける。"""
    return [(label, int(n)) for label, n in re.findall(r"([^.\n]+?)\.{3,}(\d+)", text)]


@pytest.mark.parametrize("toc", [True, False])
@pytest.mark.parametrize("headings", [True, False])
@pytest.mark.parametrize("pages", [True, False])
def test_toc_and_numbers_in_every_combination(tmp_path, pages, headings, toc):
    """3つの設定の8つの組み合わせで、PDF の目次の見出し・番号・ページが、見出しのあるページに印字した番号と一致し、開き直すと
    すべて元に戻る（設計書の4.1・8）。目次の項目は、PDF の本文にある見出しと突き合わせる。"""
    cfg = config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル"))
    s = numbered(cfg, pages, headings, toc)
    pdf = save(s, tmp_path)
    placed = read_sheets(pdf)
    counts = [n for _, _, n in placed]
    assert [(number, kind) for number, kind, _ in placed] == [(1, TEXT_SHEET), (2, TABLE_SHEET), (3, TEXT_SHEET), (4, TEXT_SHEET)]
    texts, at = page_lines(pdf), 0
    entries, where = {}, {}         # シート番号 → 目次の項目、見出しの字 → [(シート番号, 印字した番号)]
    for number, kind, n in placed:
        for k in range(n):
            text = texts[at + k]
            shown = f"{at + k + 1}/{sum(counts)}" if pages else f"{k + 1}/{n}"
            assert text.endswith(shown)
            body = text[:-len(shown)]
            entries.setdefault(number, []).extend(shown_toc(body))
            rest = re.sub(r"[^.\n]+?\.{3,}\d+", "", body)
            for name in ("当事者", "甲野太郎の経歴", "経緯", "乙山商事株式会社の主張", "結語", *(f"項目{j}" for j in range(1, 31))):
                for m in re.finditer(r"(第[０-９0-9]+(?:　| )(?:１)?(?:　)?)" + name + r"(?![0-9])", rest):
                    where[name] = (number, int(shown.split("/")[0]), m.group(1).strip("　 "))
        at += n
    own = {1: ["当事者", "甲野太郎の経歴", "経緯"], 3: ["乙山商事株式会社の主張"] + [f"項目{j}" for j in range(1, 31)],
           4: ["結語"]}
    everything = own[1] + own[3] + own[4]
    assert set(where) == set(everything)
    # 見出しの番号：続けるなら通し（当事者・複合見出し・経緯で第３まで）、続けないならシートごとに第１から
    first = lambda name: int("".join(ch for ch in unicodedata.normalize("NFKC", where[name][2]).split()[0] if ch.isdigit()))
    assert [first(n) for n in ("当事者", "甲野太郎の経歴", "経緯")] == [1, 2, 3]
    assert first("乙山商事株式会社の主張") == (4 if headings else 1) and first("項目30") == (34 if headings else 31)
    assert first("結語") == (35 if headings else 1)
    # 目次：ほかのシートの名前と最初のページ（ナビゲーションと同じ並び。目次のあるシートの名前は載せない。2026-12-15 班長指示）
    starts = {number: 1 + (sum(counts[:k]) if pages else 0) for k, (number, _, _) in enumerate(placed)}
    names_of = {1: "シート1", 2: "一覧", 3: "シート3", 4: "シート4"}
    for number in (1, 3):
        order = [label for label, _ in entries[number]]
        shown = [(label, n) for label, n in entries[number] if label in names_of.values()]
        assert shown == ([(names_of[k], starts[k]) for k in (1, 2, 3, 4) if k != number] if toc else [])
        if toc:
            assert order[-2] == "シート4" and order[-1].endswith("結語")      # 名前の次に、そのシートの見出し
        entries[number] = [e for e in entries[number] if e not in shown]
    # 目次：載せる見出しと、そのページに印字した番号
    for number in (1, 3):
        names = everything if toc else own[number]
        got = [(label, n) for label, n in entries[number] if "細目" not in label and "学歴" not in label]
        assert len(got) == len(names)
        for (label, n), name in zip(got, names):
            assert label.endswith(name) and n == where[name][1]
            assert unicodedata.normalize("NFKC", label).split()[0] == unicodedata.normalize("NFKC", where[name][2]).split()[0]
        # 段：1枚目は3段目まで（細目も載る）、3枚目の [TOC:1] は1段目だけ
        assert any("細目" in label for label, _ in entries[number]) == (number == 1 and toc)
    assert not entries[2] and not entries[4]
    again = Session(cfg)
    r = again.open_pdf(pdf)
    assert not r.unresolved and not r.messages and r.recovery.exact
    assert contents(again) == contents(s) and again.settings == s.settings and not again.is_modified()


def test_toc_follows_other_sheets(tmp_path):
    """ほかのシートの見出し・ページが変わると、目次のあるシートも組み直す。変わらなければ、組み直さない。"""
    s = numbered(config.AppConfig(vamd_folder=str(tmp_path)), True, False, True)
    s.compose()
    made, first = [x.made for x in s.sheets], s.sheets[0].made.lines
    s.put_text("# 結語\n甲野太郎の主張のとおりである。追記")            # 見出しとページは同じ
    s.compose()
    assert s.sheets[0].made is made[0] and s.sheets[0].made.lines is first
    s.put_text("# 結論\n甲野太郎の主張のとおりである。")
    s.compose()
    assert s.sheets[0].made is made[0]                                   # 文章は読み直さず、行だけを組み直す
    texts = ["".join(g.ch for g in ln.glyphs) for ln in s.sheets[0].made.lines]
    assert any("結論" in x for x in texts) and not any("結語" in x for x in texts)
    page = lambda: next(int(x.rsplit(".", 1)[1]) for x in
                        ("".join(g.ch for g in ln.glyphs) for ln in s.sheets[0].made.lines) if "結論" in x)
    before = page()
    s.sheets[1].table.pages_tall = 1
    s.compose()
    assert page() == before - 1


def test_toc_with_missing_sheet_still_recovers_names(tmp_path):
    """目次に見出しの載っているシートの構文ファイルが足りなくても、あるシートの実名は戻る。"""
    cfg = config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル"))
    s = numbered(cfg, True, False, True)
    pdf = save(s, tmp_path)
    s.vamd_path_of(s.sheets[2]).unlink()
    again = Session(cfg)
    r = again.open_pdf(pdf, lost=SKIP)
    assert len(r.messages) == 1 and not r.unresolved
    assert contents(again) == [c for c in contents(s) if c[0] != 3]


def test_number_settings_are_not_taken_over(tmp_path):
    """番号と目次の設定は文書ごとで、次の新しい文書は、いつもはじめの値（2026-12-14 班長決定）。"""
    cfg = config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル"))
    s = numbered(cfg, False, True, False)
    save(s, tmp_path)
    s.new()
    assert (s.settings.page_continued, s.settings.heading_continued, s.settings.toc_all) == (True, False, True)


def test_page_numbers():
    assert page_numbers([3, 1, 2]) == [(1, 6), (4, 6), (5, 6)]
    assert page_numbers([3, 1, 2], False) == [(1, 3), (1, 1), (1, 2)]


def test_open_document_saved_with_ver440(tmp_path):
    """Ver440 で保存した PDF と構文ファイル（tests\\data\\Ver440。Ver440 のソースで作ったもの）を開き、保存し直せる。"""
    folder = tmp_path / "Ver440"
    shutil.copytree(DATA / "Ver440", folder)
    text = (folder / "文章.txt").read_bytes().decode("utf-8")
    pdf = folder / "準備書面_Ver440.pdf"
    s = Session(config.AppConfig(vamd_folder=str(folder)))
    r = s.open_pdf(pdf)
    assert r.text == text and not r.messages and not r.unresolved and not s.is_modified(text)
    assert s.settings == vamd.Settings("Saiban", s.settings.page_number, True) and s.settings.page_continued
    assert set(s.images) == {1} and [x.name for x in s.sheets] == ["シート1"]
    s.add_sheet(TABLE_SHEET).table.set_text(0, 0, "甲野太郎")
    s.save()
    again = Session(s.cfg)
    r = again.open_pdf(pdf)
    assert not r.messages and contents(again) == contents(s) and again.version == 2


def test_word_only_in_sheet_name_stays_a_token(session, tmp_path):
    """シートの名前にだけある語は、PDF に元の語がないので、開き直すと記号のまま（利用者に尋ねない）。"""
    session.dictionary.register("己野五郎", "人名")
    session.rename_sheet(0, "己野五郎の件")
    pdf = save(session, tmp_path)
    s = Session(session.cfg)
    r = s.open_pdf(pdf)
    assert not r.unresolved and s.sheet_name(s.sheets[0]) == "〔人名Ｃ〕の件"
    assert s.dictionary.register("庚山六郎", "人名") == "〔人名Ｄ〕"         # 同じ記号を振り直さない


def test_different_words_in_different_sheets_are_asked(session, tmp_path):
    """同じ記号に、シートによって違う語が対応したら、対応表に入れずに尋ねる。"""
    pdf = save(session, tmp_path)
    path = session.vamd_path_of(session.sheets[2])
    raw = path.read_text(encoding="utf-8")
    path.write_bytes(raw.replace("〔人名Ａ〕の主張のとおり", "〔人名Ｂ〕の主張のとおり").encode("utf-8"))
    s = Session(session.cfg)
    r = s.open_pdf(pdf)
    assert r.unresolved == ["〔人名Ｂ〕"] and set(r.recovery.conflicts["〔人名Ｂ〕"]) == {"甲野太郎", "丙川花子"}
    assert s.is_modified() and len(r.messages) == 1


def test_open_without_pdf(session, tmp_path):
    save(session, tmp_path)
    s = Session(session.cfg)
    r = s.open_vamd(session.vamd_path_of(session.sheets[0]), False)
    assert sorted(r.unresolved) == sorted(e.token for e in session.dictionary.entries.values())
    assert s.missing_images() == [1, 2]
    s.resolve({e.token: e.word for e in session.dictionary.entries.values()})
    assert contents(s) == contents(session)


def test_missing_sheet_file_is_reported(session, tmp_path):
    pdf = save(session, tmp_path)
    lost = session.vamd_path_of(session.sheets[1])
    lost.unlink()
    s = Session(session.cfg)
    r = s.open_pdf(pdf, lost=SKIP)
    assert len(r.messages) == 1 and f"2 枚目（{lost.name}）" in r.messages[0] and not r.unresolved
    assert [x.number for x in s.sheets] == [1, 3] and s.is_modified()
    assert contents(s) == [c for c in contents(session) if c[0] != 2]
    # 選んだのがシート1でなくても（シート1のファイルがなくても）、PDF から開ける
    session.vamd_path_of(session.sheets[0]).unlink()
    r = s.open_pdf(pdf, lost=SKIP)
    assert [x.number for x in s.sheets] == [3] and "1 枚目" in r.messages[0] and "2 枚目" in r.messages[0]


# ---------- シートの並び ----------

def test_move_and_remove_sheets(session, tmp_path):
    pdf = save(session, tmp_path)
    names = [session.vamd_path_of(x) for x in session.sheets]
    session.move_sheet(2, 0)
    assert [x.number for x in session.sheets] == [3, 1, 2] and session.sheet.number == 3 and session.is_modified()
    old = names[1].read_bytes()
    session.remove_sheet(2)
    assert names[1].exists()                                    # 消すのは、保存するとき
    save(session, tmp_path)
    assert not names[1].exists() and read_sheets(pdf) == [(3, TEXT_SHEET, 1), (1, TEXT_SHEET, 2)]
    assert session.add_sheet(TABLE_SHEET).number == 4           # 番号は使い回さない
    s = Session(session.cfg)
    assert not s.open_pdf(pdf).messages and [x.number for x in s.sheets] == [3, 1]
    # 削除したシートのファイルが残っていても（同期で戻った、など）、文書には戻らない
    names[1].write_bytes(old)
    r = s.open_pdf(pdf)
    assert [x.number for x in s.sheets] == [3, 1] and not r.messages
    with pytest.raises(ValueError):
        s.remove_sheet(0)
        s.remove_sheet(0)


def test_nothing_changes_when_pdf_cannot_be_written(session, tmp_path):
    """PDF がほかのソフトで開かれていて書けないときは、構文ファイルも前の版のまま（設計書の3.3）。"""
    pdf = save(session, tmp_path)
    folder = tmp_path / "構文ファイル"
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    session.put_text(THIRD + "\n追記")
    with open(pdf, "rb"):                       # Windows では、開いている間は置き換えられない
        try:
            session.save()
        except PermissionError:
            pass
        else:
            pytest.skip("この環境では、開いているファイルを置き換えられる")
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    assert session.version == 1 and session.is_modified() and len(list(pdf.parent.iterdir())) == 1
    session.save()
    assert session.version == 2 and not session.is_modified()


def test_only_changed_sheets_are_typeset_again(session):
    session.preview_pdf(highlight=True)
    made = [x.made for x in session.sheets]
    session.preview_pdf(highlight=True)
    assert [x.made for x in session.sheets] == made
    session.put_text(THIRD + "\n追記")
    session.preview_pdf(highlight=True)
    assert [x.made is m for x, m in zip(session.sheets, made)] == [True, True, False]
    session.sheets[1].table.set_text(5, 0, "追記")
    session.preview_pdf(highlight=True)
    assert session.sheets[0].made is made[0] and session.sheets[1].made is not made[1]
    # 見出し番号連続のときは、前のシートの見出しの数が変わると、後ろのシートも組み直す
    session.settings.heading_continued = True
    session.preview_pdf()
    last = session.sheets[2].made
    session.sheets[0].text += "\n追記"
    session.preview_pdf()
    assert session.sheets[2].made is last
    session.sheets[0].text = session.sheets[0].text.replace("# 経緯", "# 経緯\n# 続き")
    session.preview_pdf()
    assert session.sheets[2].made is not last


def test_preview_is_the_same_as_before_highlight(session):
    """プレビューの色を付けて組んだ後でも、印刷の PDF には色が付かず、解除した語の色は残らない。"""
    plain = session.preview_pdf()
    colored = session.preview_pdf(highlight=True)
    assert colored != plain and session.preview_pdf() == plain
    for word, _ in NAMES:
        session.unregister(word)
    assert rendered(session.preview_pdf(highlight=True)) == rendered(plain) != rendered(colored)


# ---------- 仮名化 ----------

def test_dictionary_works_on_every_sheet(session, tmp_path):
    """解除・変更は、今見ていないシートの記号にも効き、後から登録した語も、すべての構文ファイルで記号になる。"""
    before = contents(session)
    session.edit("〔人名Ａ〕", "甲野太郎", "人名", "Ｋ")
    assert contents(session) == before and "〔人名Ｋ〕" in session.sheets[0].text and "〔人名Ａ〕" not in session.sheets[1].body()
    session.unregister("乙山商事株式会社")
    assert contents(session) == before and session.sheets[1].table.footer == "乙山商事株式会社"
    assert session.released_in() == {"乙山商事株式会社": 4}
    session.dictionary.register("申立人", "その他")
    save(session, tmp_path)
    for s in session.sheets:
        assert "申立人" not in session.vamd_path_of(s).read_text(encoding="utf-8").split("\n====")[-1]


def test_entries_from_reads_every_sheet(session, tmp_path):
    pdf = save(session, tmp_path)
    other = Session(session.cfg)
    path, found = other.other_files(pdf)
    loaded = other.entries_from(path, found, "甲野太郎")
    assert {e.word for e in loaded.plan.add} == {w for w, _ in NAMES} and loaded.occurrences == 1 and not loaded.unrecovered


# ---------- 区切りの行 ----------

@pytest.mark.parametrize("info", [
    vamd.SheetInfo(),
    vamd.SheetInfo(12, 2, 3, TABLE_SHEET, "〔人名Ａ〕の「別紙」 一覧 シート 9", LANDSCAPE),
    vamd.SheetInfo(2, 1, 2, TEXT_SHEET, "順 5/6 ==== 内容 テーブル"),
    vamd.SheetInfo(3, 3, 3, TABLE_SHEET, "", PORTRAIT),
])
def test_separator_line_round_trip(info):
    settings = vamd.Settings("Keiyaku1", "TopRight", True, False, False, True)
    line = vamd.separator_line("K7Q29XMD", 3, settings, info)
    assert vamd.parse_separator_line(line) == ("K7Q29XMD", 3, settings) and vamd.parse_sheet_info(line) == info


def test_separator_line_of_ver440():
    line = "==== VA Document 文書ID K7Q29XMD 版 3 種類 公用文 ページ番号 中下 行番号 なし 番号1字 なし ===="
    assert vamd.parse_sheet_info(line) == vamd.SheetInfo()
    assert vamd.parse_separator_line(line)[2].page_continued and not vamd.parse_separator_line(line)[2].heading_continued
    assert vamd.file_name("K7Q29XMD", 1) == "K7Q29XMD.vamd" and vamd.file_name("K7Q29XMD", 2) == "K7Q29XMD-2.vamd"


def test_preview_redraws_only_changed_sheets(tmp_path, monkeypatch):
    """プレビューは、変わったシートだけを描き直し、見た目は、すべてを描き直したものと同じになる。"""
    from va_document import pdffile
    s = Session(config.AppConfig(vamd_folder=str(tmp_path)))
    s.dictionary.register("甲野太郎", "人名", "Ａ")
    s.put_text("[TOC]\n# 架空の主張\n甲野太郎は、==争う==。")
    s.add_sheet(TABLE_SHEET)
    s.sheet.table.set_text(0, 0, "甲野太郎")
    s.add_sheet(TEXT_SHEET)
    s.put_text("# 補足\n乙川花子")
    drawn, build = [], pdffile.build
    monkeypatch.setattr(pdffile, "build", lambda parts, *a, **k: (drawn.append(len(parts)), build(parts, *a, **k))[1])

    def check(n):
        """n 枚だけを描き直す。"""
        drawn.clear()
        got = s.preview_pdfs()
        assert drawn == [1] * n
        with PdfPages(*got) as a, PdfPages(s.preview_pdf(highlight=True)) as b:
            assert len(a) == len(b)
            assert [a.render(k, 1).data for k in range(len(a))] == [b.render(k, 1).data for k in range(len(b))]
    check(3)
    check(0)
    s.sheets[1].table.set_text(1, 0, "書き足し")
    check(1)
    s.put_text("# 補足\n乙川花子は、認める。")
    check(1)
    s.put_text("# 補足の二\n乙川花子は、認める。")                   # 1枚目の目次にも載っている
    check(2)
    s.dictionary.register("乙川花子", "人名", "Ｂ")                    # 仮名化した語の地の色
    s.pseudonymize_sheets()
    check(3)
    s.settings = dataclasses.replace(s.settings, line_numbers=not s.settings.line_numbers)
    check(3)
    s.settings = dataclasses.replace(s.settings, page_continued=False)
    check(3)
    s.sheets[0].text += "\n<<<\n次のページ"
    s.settings = dataclasses.replace(s.settings, page_continued=True)
    check(3)


def test_names_in_toc_are_real_and_come_back(tmp_path):
    """仮名化した語の入ったシートの名前は、目次に実名で出る。名前にだけある語も、目次から元に戻る。名前を変えると、目次も変わる。"""
    cfg = config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル"))
    s = Session(cfg)
    s.dictionary.register("甲野太郎", "人名")
    s.put_text("[TOC]\n# 主張\n争う。")
    s.add_sheet(TABLE_SHEET, "別紙１ 甲野太郎の財産")
    pdf = save(s, tmp_path)
    assert shown_toc(page_lines(pdf)[0]) == [("第１ 主張", 1), ("別紙１ 甲野太郎の財産", 2)]
    assert all("甲野" not in p.read_text(encoding="utf-8") for p in Path(cfg.vamd_folder).glob("*.vamd"))
    again = Session(cfg)
    r = again.open_pdf(pdf)
    assert r.recovery.exact and not r.messages and not r.unresolved
    assert again.sheet_name(again.sheets[1]) == "別紙１ 甲野太郎の財産" and "甲野太郎" in again.dictionary.entries
    again.rename_sheet(1, "別紙１ 財産")
    again.save()
    assert shown_toc(page_lines(pdf)[0])[1] == ("別紙１ 財産", 2)
    # 目次に名前がなければ、名前にだけある記号は、記号のまま残す（尋ねない）
    again.rename_sheet(1, "別紙１ 甲野太郎の財産")
    again.settings.toc_all = False
    again.save()
    last = Session(cfg)
    r = last.open_pdf(pdf)
    assert not r.unresolved and "〔人名" in last.sheet_name(last.sheets[1])
