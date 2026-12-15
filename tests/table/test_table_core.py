"""表のデータ・記号・構文ファイル・保存と開き直し（画面を使わない部分）の試験。字はすべて架空のもの。"""
import copy

import pytest

from va_document.table import marks, syntax
from va_document.table.sheet import Sheet
from va_document.table.cells import address, col_index, col_name, parse_address
from va_document.table.sheet_lines import (BORDER_ALL, BORDER_NONE, BORDER_OUTSIDE, DOWN, RIGHT, THICK, THIN, Connector,
                                  check_connector)
from va_document.pdffile import read_id
from va_document.vamd import OtherDocument
from tabledoc import TableDoc, read_table, review


# ---------- 番地 ----------

def test_addresses():
    assert [col_name(c) for c in (0, 25, 26, 51, 52, 701, 702)] == ["A", "Z", "AA", "AZ", "BA", "ZZ", "AAA"]
    assert all(col_index(col_name(c)) == c for c in range(800))
    assert address(2, 1) == "B3" and parse_address("B3") == (2, 1) and parse_address("b3") is None


# ---------- 罫線・行と列 ----------

def test_borders_share_edges():
    s = Sheet()
    s.set_borders(1, 1, 2, 2, BORDER_OUTSIDE, THICK)
    assert {(1, 1), (1, 2), (3, 1), (3, 2)} == set(s.hlines)
    assert {(1, 1), (2, 1), (1, 3), (2, 3)} == set(s.vlines)
    s.set_borders(1, 1, 2, 2, BORDER_ALL, THIN)
    assert len(s.hlines) == 6 and len(s.vlines) == 6 and set(s.hlines.values()) == {THIN}
    s.set_borders(1, 1, 2, 2, BORDER_NONE)
    assert not s.hlines and not s.vlines


def test_insert_and_delete_rows_move_everything():
    s = Sheet()
    s.set_text(3, 2, "架空")
    s.set_borders(3, 2, 3, 2, BORDER_OUTSIDE)
    s.connectors.append(Connector(0, 0, 3, 2, DOWN))
    s.insert_rows(1, 2)
    assert s.text(5, 2) == "架空" and s.connectors[0].r2 == 5 and (5, 2) in s.hlines and (6, 2) in s.hlines
    assert s.rows == 62
    s.delete_rows(5, 1)          # 終点の行を消すと、その線も消える
    assert not s.connectors and s.text(5, 2) == ""
    s.insert_cols(0, 1)
    assert s.cols == 27
    s.delete_cols(0, 27)         # 1列は残す
    assert s.cols == 1


def test_connector_path_like_va_connect():
    """VAコネクトの AddConector と同じ位置：右へは始点の右端から終点の左端（高さの中央）へ、角は終点の1つ左の列の左端。"""
    s = Sheet()
    k = Connector(1, 1, 4, 4, RIGHT)
    pts = s.connector_path(k)
    assert pts[0] == (40.0, 12.0) and pts[-1] == (80.0, 36.0)
    assert pts[1][0] == 60.0           # 終点 E 列の1つ左（D 列）の左端
    k.corner_before_end = False
    assert s.connector_path(k)[1][0] == 60.0       # 真ん中（40 と 80 の間）
    k = Connector(1, 1, 5, 3, DOWN, from_center=True)
    pts = s.connector_path(k)
    assert pts[0] == (30.0, 12.0) and pts[-1] == (70.0, 40.0) and pts[1][1] == 32.0
    assert len(Sheet().connector_path(Connector(1, 1, 1, 4, RIGHT))) == 2      # 同じ行なら直線
    assert check_connector(RIGHT, (1, 3, 1, 3), (1, 2, 1, 2)) and check_connector(DOWN, (3, 1, 3, 1), (2, 1, 2, 1))
    assert not check_connector(DOWN, (1, 1, 1, 1), (3, 0, 3, 0))


def test_connector_between_ranges():
    """始点・終点が範囲なら、範囲の全体の位置と大きさで線を置く（VAコネクトの rngBegin・rngEnd と同じ。2026-11-28 班長指示）。
    列の幅は 20 mm、行の高さは 8 mm。"""
    s = Sheet()
    k = Connector(1, 1, 4, 4, RIGHT, r1b=2, c1b=2, r2b=5, c2b=5)        # B2:C3 から E5:F6 へ
    pts = s.connector_path(k)
    assert pts[0] == (60.0, 16.0) and pts[-1] == (80.0, 40.0)       # B2:C3 の右端・高さの中央 → E5:F6 の左端・高さの中央
    k.from_center = True
    assert s.connector_path(k)[0] == (40.0, 16.0)                   # 範囲の中央
    k = Connector(1, 1, 4, 3, DOWN, r1b=1, c1b=2)                    # B2:C2 から D5 へ（下へ）
    assert s.connector_path(k)[0] == (40.0, 16.0)                   # 範囲の幅の中央・下端
    assert check_connector(RIGHT, (1, 1, 2, 2), (1, 2, 1, 2))       # 重なっていては引けない
    assert not check_connector(RIGHT, (1, 1, 2, 2), (4, 3, 5, 3))
    # 範囲の中に行を入れると広がり、範囲の行を一部消すと縮み、すべて消すと線も消える
    s.connectors.append(Connector(1, 1, 4, 4, RIGHT, r1b=2, c1b=2, r2b=5, c2b=5))
    s.insert_rows(2, 1)
    assert s.connectors[0].start == (1, 1, 3, 2) and s.connectors[0].end == (5, 4, 6, 5)
    s.delete_rows(1, 2)
    assert s.connectors[0].start == (1, 1, 1, 2) and s.connectors[0].end == (3, 4, 4, 5)
    s.delete_cols(1, 2)
    assert not s.connectors


def test_used_size():
    s = Sheet()
    assert s.used_size() == (1, 1)
    s.set_text(4, 2, "架空")
    s.connectors.append(Connector(0, 0, 1, 6, RIGHT))
    assert s.used_size() == (5, 7)


# ---------- 記号 ----------

def test_marks():
    assert marks.plain(":-: ->2 **架空**の[原告]{5}") == "架空の原告"
    lead = marks.split_lead("->2 :-: 架空")
    assert (lead.align, lead.indent, lead.body) == (marks.CENTER, 2, "架空")
    assert marks.set_align(":-: 架空", "align", marks.CENTER) == ":-: 架空"
    assert marks.set_align("--: 架空", "align", marks.CENTER) == ":-: 架空"
    assert marks.toggle_wrap(":-: 架空", "**") == ":-: **架空**"
    assert marks.toggle_wrap("**架空**", "**") == "架空"
    assert marks.toggle_wrap("**架空**", "*") == "***架空***"
    assert marks.toggle_distribute("原告") == "[原告]{2}" and marks.toggle_distribute("[原告]{5}") == "原告"
    assert marks.wrap_selection("架空太郎", 2, 4, "**") == ("架空**太郎**", 2, 8)
    runs = marks.runs("**太**==蛍==*点*")
    assert [(r.text, r.bold, r.highlight, r.dots) for r in runs] == [("太", True, False, False), ("蛍", False, True, False),
                                                                     ("点", False, False, True)]


# ---------- 構文ファイル ----------

def _sample_doc(cfg):
    doc = TableDoc(cfg)
    s = doc.tables[0]
    s.col_widths[2] = 35.5
    s.set_text(1, 1, ":-: 〔人名Ａ〕")
    s.set_text(2, 1, "1行目\n2行目")
    s.header = "--: 別紙"
    s.set_borders(1, 1, 2, 3, BORDER_OUTSIDE, THICK)
    s.connectors.append(Connector(1, 1, 4, 2, DOWN, True, False, "二重線"))
    s.connectors.append(Connector(1, 1, 3, 5, RIGHT, r1b=2, c1b=2, r2b=4, c2b=6))     # 範囲から範囲へ
    return doc


def test_table_round_trip(cfg):
    s = _sample_doc(cfg)
    text = s.vamd_text()
    assert "B3: 1行目<br>2行目" in text and "[COLS] 20*2 35.5 20*23" in text
    assert "[CONNECT] B2 C5 下へ" in text and "[CONNECT] B2:C3 F4:G5 右へ" in text
    table, unknown = read_table("前置き\n```\n" + text[text.index("===="):] + "```\n結び")
    assert not unknown
    assert syntax.sheet_lines(table) == syntax.sheet_lines(s.tables[0])


def test_unknown_lines_and_extend():
    table, unknown = syntax.parse_sheet(["Z70: 架空", "[HLINE] 3 B-D 細線", "変な行"])
    assert unknown == ["変な行"] and table.rows == 70 and table.text(69, 25) == "架空"


# ---------- 保存・開き直し・対応表の作り直し ----------

def _session_with_names(cfg):
    s = TableDoc(cfg)
    sh = s.tables[0]
    sh.set_text(1, 1, ":-: 架空太郎")
    sh.set_text(1, 3, "架空花子（架空太郎の妻）")
    sh.set_text(4, 0, "**架空一郎**")
    sh.header = "--: 別紙 架空太郎"
    sh.connectors.append(Connector(1, 1, 1, 3, RIGHT, kind="二重線"))
    s.add_table(Sheet(), "二枚目")
    s.tables[1].set_text(0, 0, "[架空花子]{6}")
    s.dictionary.register("架空太郎", "人名", "Ａ")
    s.dictionary.register("架空花子", "人名", "Ｂ")
    s.pseudonymize_sheets()
    return s


def test_save_and_reopen_rebuilds_dictionary(cfg, tmp_path):
    s = _session_with_names(cfg)
    assert "架空太郎" not in s.sheets[0].body() and "〔人名Ａ〕" in s.sheets[0].body()
    pdf = tmp_path / "架空の家系図.pdf"
    s.save(pdf_path=pdf)
    assert read_id(pdf) == (s.doc_id, 1) and s.vamd_path.exists()
    vatb_text = s.vamd_path.read_text(encoding="utf-8")
    assert "架空太郎" not in vatb_text and "架空花子" not in vatb_text and str(tmp_path) not in vatb_text
    s2 = TableDoc(cfg)
    r = s2.open_vamd(s.vamd_path)
    assert r.recovery.exact and not r.unresolved and not r.messages
    assert {e.token: e.word for e in s2.dictionary.entries.values()} == {"〔人名Ａ〕": "架空太郎", "〔人名Ｂ〕": "架空花子"}
    assert not s2.is_modified()
    s3 = TableDoc(cfg)
    s3.open_pdf(pdf)                   # PDF から開いても、構文ファイルを見つけて開く
    assert s3.dictionary.find("〔人名Ｂ〕").word == "架空花子"


def test_pdf_has_one_page_per_sheet_and_orientation(cfg, tmp_path):
    import pdfplumber
    s = _session_with_names(cfg)
    s.sheets[0].orientation = "Landscape"
    pdf = tmp_path / "横.pdf"
    s.save(pdf_path=pdf)
    with pdfplumber.open(pdf) as p:
        assert len(p.pages) == 2 and p.pages[0].width > p.pages[0].height
        text = p.pages[0].extract_text()
    assert "架空太郎" in text and "〔人名" not in text


def test_reopen_after_syntax_edited(cfg, tmp_path):
    """構文ファイルを PDF の後に直したセルは飛ばし、変わっていないセルから記号の元の語を求める。"""
    s = _session_with_names(cfg)
    s.save(pdf_path=tmp_path / "a.pdf")
    text = s.vamd_path.read_text(encoding="utf-8").replace("B2: :-: 〔人名Ａ〕", "B2: :-: 〔人名Ａ〕様")
    s.vamd_path.write_bytes(text.encode("utf-8"))
    s2 = TableDoc(cfg)
    r = s2.open_vamd(s.vamd_path)
    assert not r.recovery.exact and not r.unresolved      # 〔人名Ａ〕はヘッダーから求まる
    assert s2.dictionary.find("〔人名Ａ〕").word == "架空太郎" and s2.is_modified()


def test_review_answer(cfg, tmp_path):
    s = _session_with_names(cfg)
    s.save(pdf_path=tmp_path / "a.pdf")
    text = s.vamd_text()
    answer = (text[text.index("===="):]
              .replace("B2: :-: 〔人名Ａ〕", "B2: 〔人名Ａ〕")
              .replace("[CONNECT] B2 D2 右へ 外周から 手前で曲げる 二重線", "")
              + "C7: 〔人名Ｚ〕の子\n")
    content, r = s.review_table(answer)
    assert r.unknown_tokens == ["〔人名Ｚ〕"]
    assert [a for a, _ in r.lost_marks] == ["B2"]
    assert any("線（コネクタ）" in t for t in r.structure)
    assert r.changed_cells == [(1, 1), (6, 2)]
    with pytest.raises(OtherDocument):
        s.sheet_for_answer(answer.replace(s.doc_id, "ZZZZZZZZ"))
    s.apply_table(content)
    assert s.tables[0].text(6, 2) == "〔人名Ｚ〕の子" and not s.tables[0].connectors


def test_load_entries_from_other_book(cfg, tmp_path):
    other = _session_with_names(cfg)
    other.save(pdf_path=tmp_path / "他.pdf")
    s = TableDoc(cfg)
    s.tables[0].set_text(0, 0, "架空太郎と架空花子")
    vamd_path, pdf_path = s.other_files(tmp_path / "他.pdf")
    loaded = s.entries_from(vamd_path, pdf_path)
    assert len(loaded.plan.add) == 2 and loaded.occurrences == 2 and not loaded.plan.conflicts
    s.merge_entries(loaded)
    s.pseudonymize_sheets()
    assert s.tables[0].text(0, 0) == "〔人名Ａ〕と〔人名Ｂ〕"


def test_font_size_per_sheet(cfg):
    """セルの字の大きさは、シートごとに持ち、構文ファイルの [FONTSIZE] と PDF に効く（表の全体を1ページに収めるため、
    字を小さくする。2026-11-28 班長指示）。"""
    from va_document.table.sheet import DEFAULT_FONT_SIZE
    from va_document.table.layout import layout_sheet
    s = _sample_doc(cfg)
    assert "[FONTSIZE]" not in s.sheet.body()                  # 既定（10.5）のときは書かない
    s.tables[0].font_size = 8.5
    text = s.sheet.body()
    assert "[ROWS] 8*60\n[FONTSIZE] 8.5\n" in text
    table, unknown = syntax.parse_sheet(text.split("\n"))
    assert table.font_size == 8.5 and not unknown
    table, unknown = syntax.parse_sheet(["[FONTSIZE] 99"])
    assert unknown == ["[FONTSIZE] 99"] and table.font_size == DEFAULT_FONT_SIZE
    s = TableDoc(cfg)
    s.tables[0].set_text(0, 0, "架空")
    s.tables[0].font_size = 8.0
    lay = layout_sheet(s.tables[0], {(0, 0): "架空"}, s.table_settings)[0]
    assert lay.scale == 1.0 and {g.size for g in lay.glyphs} == {8.0}


def test_title_is_outside_the_table(cfg, tmp_path):
    """表題は、表のセルではなく、シートごとの字。本文の上の端の1行に文書の種類の表題の配置で置き、1行空けて表を置く
    （2026-11-29 班長指示）。構文ファイルの [TITLE] で残り、表題にしかない実名も、開き直して戻せる。"""
    from va_document.table.layout import AREA_FONT_SIZE, layout_sheet
    from va_document.table.textlayout import LINE_GAP
    s = TableDoc(cfg)
    sh = s.tables[0]
    sh.set_text(0, 3, "架空花子")
    sh.set_text(2, 1, "架空")
    assert s.layouts()[0].top == s.layouts()[0].margins[0]       # 表題がなければ、表は本文の上の端から
    sh.title = "相続関係説明図"
    lay = s.layouts()[0]
    assert abs(lay.top - (lay.margins[0] + 2 * AREA_FONT_SIZE * LINE_GAP)) < 0.01
    assert lay.cell_rect(0, 0)[1] == lay.top
    glyphs = lay.cell_glyphs["title"]
    left, right = lay.margins[2], lay.page_w - lay.margins[3]
    assert all(lay.margins[0] < g.y < lay.margins[0] + AREA_FONT_SIZE * LINE_GAP for g in glyphs)
    assert abs((glyphs[0].x + glyphs[-1].x + glyphs[-1].size) / 2 - (left + right) / 2) < 1   # 裁判所提出書類：中央
    for doc_type in ("Kouyou", "Keiyaku1"):                      # 公用文・契約書1：3字あけた左揃え（字の間は広げない）
        s.settings.doc_type = doc_type
        lay = layout_sheet(sh, sh.real_texts(s.dictionary), s.table_settings)[0]
        glyphs = lay.cell_glyphs["title"]
        size = glyphs[0].size
        assert abs(glyphs[0].x - (lay.margins[2] + 3 * size)) < 0.5
        assert all(abs(b.x - a.x - size) < 0.01 for a, b in zip(glyphs, glyphs[1:]))
    s.settings.doc_type = "Technical"                            # 技術文書：左
    lay = layout_sheet(sh, sh.real_texts(s.dictionary), s.table_settings)[0]
    assert abs(lay.cell_glyphs["title"][0].x - lay.margins[2]) < 0.5
    sh.title = "架空の長い表題" * 20                              # 本文の幅に入らないときは、字を小さくして1行
    lay = layout_sheet(sh, sh.real_texts(s.dictionary), s.table_settings)[0]
    glyphs = lay.cell_glyphs["title"]
    assert len({g.y for g in glyphs}) == 1 and glyphs[-1].x + glyphs[-1].size <= lay.page_w - lay.margins[3] + 0.5
    s.settings.doc_type = "Saiban"
    sh.title = "被相続人　架空太郎　相続関係説明図"
    s.dictionary.register("架空太郎", "人名", "Ａ")             # 表題にしかない名前
    s.dictionary.register("架空花子", "人名", "Ｂ")
    s.pseudonymize_sheets()
    assert sh.title == "被相続人　〔人名Ａ〕　相続関係説明図"
    text = s.vamd_text()
    assert "[TITLE] 被相続人　〔人名Ａ〕　相続関係説明図\n" in text and "架空太郎" not in text
    s.save(pdf_path=tmp_path / "表題.pdf")
    s2 = TableDoc(cfg)
    r = s2.open_vamd(s.vamd_path)
    assert r.recovery.exact and s2.dictionary.find("〔人名Ａ〕").word == "架空太郎"
    assert s2.tables[0].title == "被相続人　〔人名Ａ〕　相続関係説明図"


def test_text_wrap_and_overflow(cfg, tmp_path):
    """［文字列を折り返す］（2026-11-28 班長指示）：折り返さないセルは1行のまま、字のない隣のセルへはみ出し、字のあるセルの
    手前で切る。折り返すセルは、セルの幅で折り返す。構文ファイルの [WRAP] で残り、開き直せる。"""
    from va_document.table.sheet import Sheet
    s = TableDoc(cfg)
    sh = s.tables[0]
    long = "架空の長い名前の人の字"                      # 11字。20mm（10.5pt で5字ほど）のセルに入らない
    sh.set_text(0, 0, long)
    sh.set_text(1, 0, long)
    sh.set_text(1, 2, "架空")                            # B2 は空き、C2 に字がある
    sh.set_text(2, 0, long)
    sh.wrap = {(2, 0)}
    lay = s.layouts()[0]
    rows = {key: {round(g.y, 1) for g in lay.cell_glyphs[key]} for key in ((0, 0), (1, 0), (2, 0))}
    assert len(rows[(0, 0)]) == 1 and len(rows[(1, 0)]) == 1 and len(rows[(2, 0)]) > 1
    assert (0, 0) in lay.clips and lay.clips[(0, 0)][1] > lay.x(sh.col_x(2))      # A1 は右の空いたセルまで
    assert abs(lay.clips[(1, 0)][1] - lay.x(sh.col_x(2))) < 0.01                  # A2 は C2 の手前で切る
    assert (2, 0) not in lay.clips
    assert Sheet().overflow_cols(0, 3, 50, 90) == (2, 4)                          # 中央：左右へ
    assert "[WRAP] A3" in s.sheet.body().split("\n")
    s.tables[0].wrap = {(4, 1), (4, 2), (4, 3), (6, 0)}
    assert "[WRAP] B5:D5 A7" in s.sheet.body().split("\n")
    assert syntax.parse_sheet(s.sheet.body().split("\n"))[0].wrap == {(4, 1), (4, 2), (4, 3), (6, 0)}
    sh.insert_rows(0, 1)
    assert sh.wrap == {(5, 1), (5, 2), (5, 3), (7, 0)}
    s.tables[0].wrap = {(2, 0)}
    s.dictionary.register("架空", "人名", "Ａ")
    s.pseudonymize_sheets()
    s.save(pdf_path=tmp_path / "折り返し.pdf")
    s2 = TableDoc(cfg)
    r = s2.open_vamd(s.vamd_path)
    assert r.recovery.exact and s2.tables[0].wrap == {(2, 0)}


def test_header_footer_next_to_page_number(cfg, tmp_path):
    """ヘッダーは上のページ番号（右上）の行の1行下、フッターは下のページ番号（中下・右下）の行の1行上に置く
    （2026-11-28 班長指示）。開き直せる（ページ番号を余白の字から除いて突き合わせる）。"""
    import pdfplumber
    from va_document.table.layout import AREA_FONT_SIZE, bottom_number_baseline, top_number_baseline
    from va_document.table.textlayout import LINE_GAP
    step = AREA_FONT_SIZE * LINE_GAP
    for page_number in ("TopRight", "BottomCenter"):
        s = TableDoc(cfg)
        s.settings.page_number = page_number
        sh = s.tables[0]
        sh.header = "--: 別紙 架空太郎"
        sh.footer = ":-: 架空の足"
        sh.set_text(0, 0, "架空太郎")
        lay = s.layouts()[0]
        assert abs(lay.cell_glyphs["header"][0].y - (top_number_baseline(lay) + step)) < 0.01
        assert abs(lay.cell_glyphs["footer"][0].y - (bottom_number_baseline(lay) - step)) < 0.01
        s.dictionary.register("架空太郎", "人名", "Ａ")
        s.pseudonymize_sheets()
        pdf = tmp_path / f"{page_number}.pdf"
        s.save(pdf_path=pdf)
        with pdfplumber.open(pdf) as p:
            words = {w["text"]: w for w in p.pages[0].extract_words()}
        number = words["１」"] if page_number == "TopRight" else words["1"]
        foot = words["架空の足"]
        if page_number == "TopRight":
            assert words["別紙"]["top"] > number["top"]          # ページ番号の下
        else:
            assert foot["top"] < number["top"]                  # ページ番号の上
        s2 = TableDoc(cfg)
        r = s2.open_vamd(s.vamd_path)
        assert r.recovery.exact and s2.dictionary.find("〔人名Ａ〕").word == "架空太郎"


def test_open_csv_and_tsv(cfg, tmp_path):
    """［開く］で CSV・TSV を読み込む（2026-11-29 班長指示）。字はそのまま、シートの名前にファイルの名前を使わず、開いた
    ファイルは書き換えない。読めない文字コード・大きすぎる表は、今の文書を変えずに断る。"""
    from va_document.table.tablefile import TableFileError
    s = TableDoc(cfg)
    data = '氏名,続柄,備考\r\n架空太郎,父,"住所,あり\r\n2行目"\r\n架空花子,=1+1,\r\n,,\r\n'.encode("cp932")
    path = tmp_path / "架空太郎の一覧.csv"
    path.write_bytes(data)
    r = s.open_table(path)
    sh = s.tables[0]
    assert sh.text(0, 0) == "氏名" and sh.text(1, 2) == "住所,あり\n2行目" and sh.text(2, 1) == "=1+1"
    assert s.sheet.name == "シート1" and "3 行 × 3 列" in r.note and s.is_modified() and s.pdf_path is None
    assert "架空太郎の一覧" not in s.vamd_text(version=1) and path.read_bytes() == data
    for encoding, suffix, sep in (("utf-8-sig", ".csv", ","), ("utf-8", ".tsv", "\t"), ("utf-16", ".tsv", "\t")):
        p = tmp_path / f"a{suffix}"
        p.write_bytes(f"架空①{sep}字\n".encode(encoding))
        s.open_table(p)
        assert (s.tables[0].text(0, 0), s.tables[0].text(0, 1)) == ("架空①", "字")
    big = tmp_path / "big.csv"                           # 61 行・30 列：表の行と列を足す
    big.write_bytes("\n".join(",".join(["a"] * 30) for _ in range(61)).encode())
    s.open_table(big)
    assert (s.tables[0].rows, s.tables[0].cols) == (61, 30)
    for name, content in (("bad.csv", b"\x81\x20\xff"), ("empty.csv", b",,\n\n"), ("large.csv", b"a\n" * 1001),
                          ("bin.csv", b"a\x00b")):
        p = tmp_path / name
        p.write_bytes(content)
        with pytest.raises(TableFileError):
            s.open_table(p)
        assert s.tables[0].rows == 61               # 今の文書は変えない


# ---------- 複数ページ（2026-11-29 班長指示） ----------

def _long_session(cfg, rows=120, cols=6):
    s = TableDoc(cfg)
    sh = s.tables[0]
    sh.insert_rows(sh.rows, max(0, rows - sh.rows))
    sh.title = "架空の一覧"
    for r in range(1, rows):
        for c in range(cols):
            sh.set_text(r, c, f"字{r}_{c}")
    sh.set_text(5, 2, "架空太郎")
    sh.set_text(rows - 1, cols - 1, "架空花子")
    sh.header, sh.footer = "--: 別紙 架空太郎", ":-: 架空の足"
    s.dictionary.register("架空太郎", "人名", "Ａ")
    s.dictionary.register("架空花子", "人名", "Ｂ")
    s.pseudonymize_sheets()
    return s


def test_page_plan_fits_into_requested_pages(cfg):
    from va_document.table.layout import page_plan
    s = _long_session(cfg)
    sh = s.tables[0]
    one = page_plan(sh, s.table_settings)
    assert len(one[6]) == len(one[7]) == 1
    sh.pages_tall = 3
    _, _, margins, rows, _, scale, across, down = page_plan(sh, s.table_settings)
    assert len(across) == 1 and 2 <= len(down) <= 3 and scale > one[5]
    assert down[0][0] == 0 and down[-1][1] == rows and all(a[1] == b[0] for a, b in zip(down, down[1:]))
    sh.pages_wide, sh.pages_tall = 5, 5              # 拡大はしない：小さい表は、少ないページになる
    small = TableDoc(cfg).tables[0]
    small.set_text(0, 0, "架空")
    small.pages_wide = small.pages_tall = 5
    plan = page_plan(small, s.table_settings)
    assert plan[5] == 1.0 and len(plan[6]) == len(plan[7]) == 1


def test_multi_page_pdf_and_reopen(cfg, tmp_path):
    """横 2・縦 3 ページに分けた PDF：ページ番号は通し、ヘッダー・フッターはどのページにも出し、開き直すと対応表が作り直せる。
    隣のページにはみ出した字は、次のページに続く。"""
    import pdfplumber
    s = _long_session(cfg, cols=12)
    sh = s.tables[0]
    sh.pages_wide, sh.pages_tall = 2, 3
    lays = s.layouts()
    across = sorted({p.col_range for p in lays})
    boundary = across[0][1]                          # 2 ページ目の左端の列
    sh.set_text(10, boundary - 1, "境目をまたぐ架空の長い字")
    sh.set_text(10, boundary, "")
    second = Sheet()
    second.set_text(0, 0, "架空太郎の二枚目")
    s.add_table(second, "二枚目")
    s.pseudonymize_sheets()
    n = len(s.layouts())
    pdf = tmp_path / "m.pdf"
    s.save(pdf_path=pdf)
    with pdfplumber.open(pdf) as p:
        assert len(p.pages) == n >= 5
        texts = [page.extract_text() for page in p.pages]
    assert all("別紙" in t and "架空の足" in t for t in texts[:-1])
    assert [t.split()[-1] for t in texts] == [str(k) for k in range(1, n + 1)]
    joined = "".join("".join(page.split()) for page in texts)
    assert "架空太郎" in joined and "〔人名" not in joined
    s2 = TableDoc(cfg)
    r = s2.open_vamd(s.vamd_path)
    assert s2.dictionary.find("〔人名Ａ〕").word == "架空太郎" and s2.dictionary.find("〔人名Ｂ〕").word == "架空花子"
    assert not r.unresolved
    assert (s2.tables[0].pages_wide, s2.tables[0].pages_tall) == (2, 3)


def test_repeated_title_rows_and_columns(cfg, tmp_path):
    """見出しの行・列は、2ページ目からの上・左に繰り返す。繰り返した字には PDF の中で Artifact の印を付け、開き直しで数えない。
    クリックは、繰り返した見出しのセルを指す。"""
    import pdfplumber
    from va_document.table.layout import page_plan
    s = _long_session(cfg, cols=12)
    sh = s.tables[0]
    sh.title = "架空太郎の一覧"
    sh.set_text(1, 0, "架空花子")
    sh.set_text(1, 5, "列の名前")
    sh.pages_wide, sh.pages_tall = 2, 4
    s.pseudonymize_sheets()
    sh.title_rows, sh.title_cols = (0, 1), (0, 0)
    _, _, margins, rows, cols, scale, across, down = page_plan(sh, s.table_settings)
    assert len(across) == 2 and 2 <= len(down) <= 4
    lays = s.layouts()
    first, last = lays[0], lays[-1]
    assert not first.repeats and len(last.repeats) == 3              # 角・上の行・左の列
    for page in lays[1:]:
        for part in page.repeats:
            x0, y0, x1, y1 = part.cell_rect(part.row_range[0], part.col_range[0])
            assert page.cell_at((x0 + x1) / 2, (y0 + y1) / 2) == (part.row_range[0], part.col_range[0])
        x0, y0, x1, y1 = page.cell_rect(page.row_range[0], page.col_range[0])
        assert page.cell_at((x0 + x1) / 2, (y0 + y1) / 2) == (page.row_range[0], page.col_range[0])
        assert x1 <= page.page_w - margins[3] + 0.5 and page.y(sh.row_y(page.row_range[1])) <= page.page_h - margins[1] + 0.5
    pdf = tmp_path / "t.pdf"
    s.save(pdf_path=pdf)
    with pdfplumber.open(pdf) as p:
        for n, page in enumerate(p.pages):
            text = "".join(page.extract_text().split())
            assert ("架空太郎の一覧" in text) == (n == 0) and "架空花子" in text, n     # 表題は最初のページだけ
            again = "".join(c["text"] for c in page.chars if c.get("tag") == "Artifact")
            assert ("架空花子" in again) == (n > 0), n
    s2 = TableDoc(cfg)
    r = s2.open_vamd(s.vamd_path)
    assert r.recovery.exact and not r.unresolved
    assert (s2.tables[0].title_rows, s2.tables[0].title_cols) == ((0, 1), (0, 0))


def test_title_lines_move_with_insert_and_delete_and_syntax(cfg):
    s = TableDoc(cfg)
    sh = s.tables[0]
    sh.set_text(0, 0, "架空")
    sh.title_rows, sh.title_cols = (1, 2), (0, 1)
    sh.insert_rows(0, 2)
    sh.insert_cols(1, 1)
    assert (sh.title_rows, sh.title_cols) == ((3, 4), (0, 2))
    sh.delete_rows(3, 1)
    assert sh.title_rows == (3, 3)
    sh.delete_rows(3, 1)
    sh.delete_cols(0, 1)
    assert (sh.title_rows, sh.title_cols) == (None, (0, 1))
    sh.title_rows = (2, 4)
    text = s.sheet.body()
    assert "[TITLEROWS] 3-5" in text and "[TITLECOLS] A-B" in text
    back = read_table(s.vamd_text())[0]
    assert (back.title_rows, back.title_cols) == ((2, 4), (0, 1))


def test_pages_in_syntax(cfg):
    s = TableDoc(cfg)
    s.tables[0].pages_wide = 2
    s.tables[0].set_text(0, 0, "架空")
    text = s.vamd_text(version=1)
    assert "[PAGES] 2 1" in text
    table = read_table(text)[0]
    assert (table.pages_wide, table.pages_tall) == (2, 1)
    assert read_table(text.replace("\n[PAGES] 2 1", "\n[PAGES] 0 1"))[1] == ["[PAGES] 0 1"]
    s.tables[0].pages_wide = 1
    assert "[PAGES]" not in s.sheet.body()


def test_branched_tokens_are_random_and_survive_reopen(cfg, tmp_path):
    """複数の語をまとめて仮名化すると、記号の字に乱数の枝番が付く。AI の回答で線が半角になっても戻り、開き直せる。"""
    from va_document.pseudonym import TOKEN_RE, Dictionary, NotRegistrable, normalize_token, tokens_in
    d = Dictionary()
    words = [f"架空{k}郎" for k in "一二三四五六七八九十"]
    tokens = d.register_branched(words, "人名", "a")
    assert len(set(tokens)) == 10 and all(TOKEN_RE.fullmatch(t) and t.startswith("〔人名Ａ－") for t in tokens)
    numbers = [int(t[len("〔人名Ａ－"):-1]) for t in tokens]
    assert all(100 <= n <= 999 for n in numbers)
    assert Dictionary().register_branched(words, "人名", "a") != tokens       # 乱数（同じ並びになる確率はほぼない）
    half = tokens[0].replace("－", "-")
    assert normalize_token(half) == tokens[0] and d.restore(half)[0] == words[0] and tokens_in(half) == [tokens[0]]
    with pytest.raises(NotRegistrable):
        d.register_branched(["架空花子"], "人名", "Ａ－1")
    assert d.change_token(tokens[1], "人名", "Ｂ-7") == tokens[1] and d.find("〔人名Ｂ－７〕").word == words[1]
    s = TableDoc(cfg)
    sh = s.tables[0]
    for r, w in enumerate(words):
        sh.set_text(r, 0, w)
    s.dictionary.register_branched(words, "人名", "Ａ")
    s.pseudonymize_sheets()
    assert all(TOKEN_RE.fullmatch(sh.text(r, 0)) for r in range(10))
    assert "架空" not in s.sheet.body()
    s.save(pdf_path=tmp_path / "枝.pdf")
    s2 = TableDoc(cfg)
    r = s2.open_vamd(s.vamd_path)
    assert r.recovery.exact and sorted(e.word for e in s2.dictionary.entries.values()) == sorted(words)


def test_title_only_on_first_page(cfg):
    """表題は最初のページだけ（2026-11-29 班長指示）。下のページの表は本文の上の端から、横に分けた右のページは、行がそろう
    ように同じ高さから始める。"""
    s = _long_session(cfg, cols=12)
    sh = s.tables[0]
    sh.pages_wide, sh.pages_tall = 2, 4
    lays = s.layouts()
    down = len({p.row_range for p in lays})
    first, below, right = lays[0], lays[1], lays[down]
    assert "title" in first.cell_glyphs and all("title" not in p.cell_glyphs for p in lays[1:])
    assert first.top > first.margins[0] and below.top == below.margins[0] and right.top == first.top
    assert below.row_range[1] - below.row_range[0] >= first.row_range[1] - first.row_range[0]
    for p in lays:                                      # どのページも、表は本文の下の端を超えない
        assert p.y(sh.row_y(p.row_range[1])) <= p.page_h - p.margins[1] + 0.5


def _list_session(cfg):
    """見出しの行と、4行のデータの表（架空）。"""
    s = TableDoc(cfg)
    sh = s.tables[0]
    rows = (("氏名", "生年月日", "金額"), ("架空太郎", "昭和13年3月15日", "1,000円"), ("架空花子", "令和2年1月5日", "△50円"),
            ("架空一郎", "平成元年4月1日", "200円"), ("架空二郎", "", "合計"))
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            sh.set_text(r, c, text)
    sh.title_rows = (0, 0)
    return s, sh


def test_filter_area_sort_and_filter(cfg):
    """見出しの行の下の、空の行の手前までがデータ。並べ替えは、数・日付（和暦）・字の順で、空はいつも下。仮名化した語は実名で
    比べる。フィルタは画面だけで、PDF には全部の行を出す。"""
    from va_document.table import filtering
    s, sh = _list_session(cfg)
    sh.set_text(6, 0, "表の外の注")                     # 空の行の下は、データに入れない
    a = filtering.area(sh)
    assert (a.head, list(a.cols), list(a.rows)) == (0, [0, 1, 2], [1, 2, 3, 4])
    real = lambda t: s.dictionary.restore(t)[0]
    sh.wrap = {(1, 0)}
    sh.row_heights[1] = 15.0
    assert filtering.sort(sh, a, 1, False, real)
    assert [sh.text(r, 0) for r in a.rows] == ["架空太郎", "架空一郎", "架空花子", "架空二郎"]
    assert sh.wrap == {(1, 0)} and sh.row_heights[1] == 15.0 and sh.text(6, 0) == "表の外の注"
    filtering.sort(sh, a, 2, False, real)
    assert [sh.text(r, 2) for r in a.rows] == ["△50円", "200円", "1,000円", "合計"]
    filtering.sort(sh, a, 2, True, real)
    assert [sh.text(r, 2) for r in a.rows] == ["合計", "1,000円", "200円", "△50円"]
    filtering.sort(sh, a, 1, True, real)
    assert sh.text(a.rows[-1], 1) == ""                  # 降順でも、空は下
    s.dictionary.register("架空太郎", "人名", "Ｚ")
    s.dictionary.register("架空一郎", "人名", "Ａ")
    s.pseudonymize_sheets()
    filtering.sort(sh, a, 0, False, real)                # 記号（Ａ・Ｚ）の順ではなく、実名の字の順
    order = [real(sh.text(r, 0)) for r in a.rows]
    assert order == sorted(order)
    assert filtering.values(sh, a, 1, real)[-1] == ""
    assert filtering.values(sh, a, 2, real)[:2] == ["△50円", "200円"]
    sh.filters[2] = {"200円", "合計"}
    filtering.apply(sh)
    assert len(sh.hidden) == 2 and all(sh.text(r, 2) in ("200円", "合計") for r in a.rows if r not in sh.hidden)
    lay = s.layouts()[0]
    assert sum(1 for k in lay.cell_glyphs if isinstance(k, tuple) and k[1] == 0 and 1 <= k[0] <= 4) == 4   # PDF は全部の行
    assert copy.deepcopy(sh).hidden == sh.hidden
    assert "200円" in s.sheet.body() and "△50円" in s.sheet.body()
    sh.title_rows = None
    filtering.apply(sh)
    assert not sh.hidden and filtering.area(sh) is None


def test_sort_key_reads_japanese_numbers_and_dates():
    from va_document.table.filtering import sort_key
    assert sort_key("１,０００株") == (0, 1000.0) and sort_key("¥3,500") == (0, 3500.0) and sort_key("150.25㎡") == (0, 150.25)
    assert sort_key("令和元年5月1日") == (0, 20190501) and sort_key("昭和13年生") == (0, 19380000)
    assert sort_key("R2.1.5") == (0, 20200105) and sort_key("2025/4/1") == (0, 20250401)
    assert sort_key("2番3")[0] == 1 and sort_key("2分の1")[0] == 1 and sort_key("  ") is None
    assert sort_key("**アイ**") == sort_key("あい")


def test_filter_does_not_reach_pdf_or_syntax(cfg, tmp_path):
    """フィルタは画面だけのもの（2026-11-29 班長指示「改める」）。隠した行も PDF と構文ファイルに書き、開き直すとフィルタは
    なく、隠した行の仮名化した語も求まる。フィルタの字も記号にする。"""
    import pdfplumber
    from va_document.table import filtering
    s, sh = _list_session(cfg)
    sh.filters = {0: {"架空花子", "架空一郎"}}
    filtering.apply(sh)
    assert sh.hidden == {1, 4}
    for name, letter in (("架空太郎", "Ａ"), ("架空花子", "Ｂ"), ("架空一郎", "Ｃ")):
        s.dictionary.register(name, "人名", letter)
    s.pseudonymize_sheets()
    assert sh.filters == {0: {"〔人名Ｂ〕", "〔人名Ｃ〕"}}
    text = s.vamd_text(version=1)
    assert "[FILTER]" not in text and "[HIDDEN]" not in text and "〔人名Ａ〕" in text and "架空太郎" not in text
    pdf = tmp_path / "全部の行.pdf"
    s.save(pdf_path=pdf)
    with pdfplumber.open(pdf) as p:
        joined = "".join("".join(page.extract_text().split()) for page in p.pages)
    assert all(name in joined for name in ("架空太郎", "架空花子", "架空一郎", "架空二郎"))
    s2 = TableDoc(cfg)
    r = s2.open_vamd(s.vamd_path, pdf)
    assert r.recovery.exact and not r.recovery.missing and not r.messages
    assert s2.dictionary.find("〔人名Ａ〕").word == "架空太郎"
    assert not s2.tables[0].hidden and not s2.tables[0].filters


def test_selection_without_screen():
    """選んだ範囲は、画面がなくても調べられる。隠れた行は、選んだセル・行に数えない。"""
    from va_document.table.selection import Selection
    sh = Sheet()
    sh.set_text(0, 0, "架空")
    sh.set_text(2, 1, "架空")
    sh.hidden = {1}
    sel = Selection()
    sel.set((2, 1), (0, 0))
    assert sel.current() == (0, 0, 2, 1) and sel.lines("row", sh) == [0, 2] and len(sel.cells(sh)) == 4
    assert sel.filled_cells(sh) == [(0, 0), (2, 1)] and sel.contains(1, 1) and sel.connector_ends() is None
    sel.add((4, 0), (4, 3))
    assert sel.ranges() == [(0, 0, 2, 1), (4, 0, 4, 3)] and sel.connector_ends() == ((0, 0, 2, 1), (4, 0, 4, 3))
    sel.select_connector(0)
    assert sel.ranges() == [(4, 3, 4, 3)] and sel.connector == 0
    sel.move((0, 0))
    assert sel.connector is None and sh.step_row(0, 1) == 2 and sh.step_row(0, -1) == 0 and sh.shown_rows(0, 2) == [0, 2]


def test_filter_values_split_multi_line_cells(cfg):
    """セルの中に何行かある値は、1行ずつを値とし、どれか1つが選んだ値なら出す（VA Filing と同じ）。"""
    from va_document.table import filtering
    s = TableDoc(cfg)
    sh = s.tables[0]
    for r, text in enumerate(("相手方", "架空甲\n架空乙", "**架空乙**", "架空丙", " ")):
        sh.set_text(r, 0, text)
        sh.set_text(r, 1, f"番号{r}")
    sh.title_rows = (0, 0)
    a = filtering.area(sh)
    real = lambda t: t
    assert filtering.values(sh, a, 0, real) == ["架空丙", "架空乙", "架空甲", ""]      # 同じ順（字の順）で、空は最後
    sh.filters = {0: {"架空乙"}}
    filtering.apply(sh)
    assert sh.hidden == {3, 4}
    sh.filters = {0: {""}}
    filtering.apply(sh)
    assert sh.hidden == {1, 2, 3}



# ---------- 斜線と×（家系図で亡くなった人の箱。2026-12-05 班長指示） ----------

def test_diagonals_toggle_move_and_clear():
    """斜線は範囲と向きで持ち、範囲の全体の対角に引く（×は両方の向き）。同じ向きの斜線が範囲にかかっていれば消す。
    行・列の挿入・削除で動き、［枠なし］で消える。"""
    from va_document.table.cells import overlaps
    from va_document.table.sheet_lines import DIAG_DIRS, DIAG_DOWN, DIAG_UP
    s = Sheet()
    assert s.toggle_diagonals([(1, 1, 2, 3), (5, 5, 5, 5)], DIAG_DIRS)
    assert s.diagonals == [(1, 1, 2, 3, DIAG_DOWN), (1, 1, 2, 3, DIAG_UP), (5, 5, 5, 5, DIAG_DOWN), (5, 5, 5, 5, DIAG_UP)]
    assert s.has_content() and s.used_size() == (6, 6)
    x0, y0, x1, y1 = s.range_box(1, 1, 2, 3)
    assert s.diagonal_path((1, 1, 2, 3, DIAG_DOWN)) == [(x0, y0), (x1, y1)]
    assert s.diagonal_path((1, 1, 2, 3, DIAG_UP)) == [(x0, y1), (x1, y0)]
    assert not s.toggle_diagonals([(2, 2, 2, 2)], DIAG_DIRS)          # 箱の中の1つのセルを選んでも消える
    assert s.diagonals == [(5, 5, 5, 5, DIAG_DOWN), (5, 5, 5, 5, DIAG_UP)]
    assert not s.toggle_diagonals([(5, 5, 5, 5)], (DIAG_UP,))          # 向きごとに消せる
    assert s.diagonals == [(5, 5, 5, 5, DIAG_DOWN)]
    assert s.toggle_diagonals([(5, 5, 5, 5)], DIAG_DIRS)               # 片方だけなら、×で両方そろえる
    assert s.diagonals == [(5, 5, 5, 5, DIAG_DOWN), (5, 5, 5, 5, DIAG_UP)]
    s.diagonals = [(5, 5, 5, 5, DIAG_UP)]
    s.toggle_diagonals([(1, 1, 2, 3)], (DIAG_DOWN,))
    s.insert_rows(0, 2)
    s.insert_cols(2, 1)
    assert s.diagonals == [(7, 6, 7, 6, DIAG_UP), (3, 1, 4, 4, DIAG_DOWN)]
    s.delete_rows(3, 1)
    assert s.diagonals == [(6, 6, 6, 6, DIAG_UP), (3, 1, 3, 4, DIAG_DOWN)]
    s.delete_cols(6, 1)
    assert s.diagonals == [(3, 1, 3, 4, DIAG_DOWN)]
    s.set_borders(3, 4, 3, 4, BORDER_OUTSIDE)
    s.set_borders(0, 0, 0, 0, BORDER_NONE)               # かからない範囲の［枠なし］では消えない
    assert s.diagonals
    s.set_borders(3, 3, 3, 4, BORDER_NONE)               # Excel の［枠なし］と同じく、斜線も消す
    assert not s.diagonals and not s.vlines
    assert overlaps((0, 0, 1, 1), (1, 1, 3, 3)) and not overlaps((0, 0, 1, 1), (2, 0, 2, 1))


def test_diagonals_in_syntax_pdf_and_review(cfg, tmp_path):
    """斜線は構文ファイルの [DIAGONAL] で、AI に渡し、取り込む前に変わったことを知らせる。PDF には対角の線を描く。"""
    import pdfplumber
    from va_document.table.sheet_lines import DIAG_DOWN, DIAG_UP
    s = TableDoc(cfg)
    sh = s.tables[0]
    sh.set_text(1, 1, "架空太郎")
    sh.diagonals = [(1, 1, 1, 1, DIAG_DOWN), (1, 1, 1, 1, DIAG_UP), (3, 2, 4, 3, DIAG_DOWN), (3, 2, 4, 3, DIAG_UP),
                    (6, 1, 6, 1, DIAG_DOWN), (7, 1, 7, 1, DIAG_UP)]
    text = s.vamd_text(version=1)
    lines = ["[DIAGONAL] × B2 C4:D5", "[DIAGONAL] 右下がり B7", "[DIAGONAL] 右上がり B8"]
    assert "\n".join(lines) in text
    back, unknown = read_table(text)
    assert not unknown and sorted(back.diagonals) == sorted(sh.diagonals)
    assert read_table(text.replace(lines[0], "[DIAGONAL] × B2 変"))[1] == ["[DIAGONAL] × B2 変"]
    assert read_table(text.replace(lines[0], "[DIAGONAL] 斜め B2"))[1] == ["[DIAGONAL] 斜め B2"]
    far = read_table(text.replace(lines[0], "[DIAGONAL] 右下がり B70"))[0]
    assert far.rows == 70 and (69, 1, 69, 1, DIAG_DOWN) in far.diagonals
    r = review(s, text.replace(lines[0], "[DIAGONAL] × B2"))
    assert "の斜線（×）が変わりました。" in r.structure
    pdf = tmp_path / "斜線.pdf"
    s.save(pdf_path=pdf)
    with pdfplumber.open(pdf) as p:
        page = p.pages[0]
        slanted = [ln for ln in page.lines + page.curves
                   if abs(ln["x0"] - ln["x1"]) > 1 and abs(ln["top"] - ln["bottom"]) > 1]
    assert len(slanted) == 6
    s2 = TableDoc(cfg)
    assert s2.open_vamd(s.vamd_path, pdf).recovery.exact and sorted(s2.tables[0].diagonals) == sorted(sh.diagonals)


def test_diagonals_below_header_block_filter(cfg):
    """見出しの行より下に斜線があれば、行を動かすと斜線がずれるので、フィルタ・並べ替えをしない（コネクタと同じ）。"""
    from va_document.table import filtering
    from va_document.table.sheet_lines import DIAG_DOWN
    s, sh = _list_session(cfg)
    a = filtering.area(sh)
    sh.diagonals = [(0, 0, 0, 0, DIAG_DOWN)]
    assert not filtering.blocking_lines(sh, a)
    sh.diagonals = [(2, 0, 2, 0, DIAG_DOWN)]
    assert filtering.blocking_lines(sh, a)
    sh.filters = {0: {"架空花子"}}
    filtering.apply(sh)
    assert not sh.filters and not sh.hidden


# ---------- コネクタの中央の×（家系図で離婚した夫婦の線の印。2026-12-05 班長指示） ----------

def test_connector_cross_middle_syntax_and_pdf(cfg, tmp_path):
    """［×を付ける］の×は、線の長さの半分の所に付く（曲がる線でも）。構文ファイルでは [CONNECT] の最後の「×」。PDF には
    細線の2本の斜めの線を描き、開き直しても残る。"""
    import pdfplumber
    from va_document.table.sheet_lines import CROSS_MARK_MM, path_middle
    assert path_middle([(0, 0), (10, 0)]) == (5, 0)
    assert path_middle([(0, 0), (0, 4), (6, 4), (6, 8)]) == (3, 4)
    s = TableDoc(cfg)
    sh = s.tables[0]
    sh.set_text(1, 1, "架空太郎")
    sh.set_text(1, 3, "架空花子")
    k = Connector(1, 1, 1, 3, RIGHT, False, True, "二重線", cross=True)
    sh.connectors.append(k)
    (x1, y1), (x2, y2) = sh.connector_path(k)
    a = CROSS_MARK_MM / 2
    mx, my = (x1 + x2) / 2, y1
    assert sh.connector_cross(k) == [[(mx - a, my - a), (mx + a, my + a)], [(mx - a, my + a), (mx + a, my - a)]]
    text = s.vamd_text(version=1)
    line = "[CONNECT] B2 D2 右へ 外周から 手前で曲げる 二重線 ×"
    assert line in text
    back, unknown = read_table(text)
    assert not unknown and back.connectors == [k]
    assert read_table(text.replace(line, line[:-2]))[0].connectors[0].cross is False
    assert read_table(text.replace(line, line + " ×"))[1] == [line + " ×"]
    assert read_table(text.replace(line, line[:-1] + "○"))[1] == [line[:-1] + "○"]
    assert "線" in "".join(review(s, text.replace(line, line[:-2])).structure)
    pdf = tmp_path / "離婚.pdf"
    s.save(pdf_path=pdf)
    with pdfplumber.open(pdf) as p:
        page = p.pages[0]
        slanted = [ln for ln in page.lines + page.curves
                   if abs(ln["x0"] - ln["x1"]) > 1 and abs(ln["top"] - ln["bottom"]) > 1]
    assert len(slanted) == 2
    s2 = TableDoc(cfg)
    assert s2.open_vamd(s.vamd_path, pdf).recovery.exact and s2.tables[0].connectors == [k]


# ---------- 左右・上下の配置（2026-12-13 班長指示。既定は左・中央〔上下の既定は 2026-12-15 班長指示で上から中央に改めた〕） ----------

def test_vertical_marks():
    assert marks.alignment("架空") == marks.alignment(":-- :|: 架空") == (marks.LEFT, marks.MIDDLE)
    assert marks.alignment(":^: 架空") == (marks.LEFT, marks.TOP)
    assert marks.alignment("->1 :_: --: 架空") == (marks.RIGHT, marks.BOTTOM)
    assert marks.set_align("架空", "valign", marks.TOP) == ":^: 架空"
    assert marks.set_align("架空", "valign", marks.MIDDLE) == "架空"
    assert marks.set_align(":|: 架空", "valign", marks.BOTTOM) == ":_: 架空"      # Ver500 までの中央の記号
    assert marks.set_align(":-: ->2 **架空**", "valign", marks.BOTTOM) == ":-: :_: ->2 **架空**"
    assert marks.set_align(":-: :_: ->2 架空", "valign", marks.MIDDLE) == ":-: ->2 架空"
    assert marks.set_align(":-: :_: ->2 架空", "align", marks.LEFT) == ":_: ->2 架空"
    assert marks.toggle_wrap(":^: 架空", "**") == ":^: **架空**" and marks.plain(":^: 架空") == "架空"
    assert marks.slack("架空") == (0.0, 0.5) and marks.slack(":^: 架空") == (0.0, 0.0)


def test_vertical_alignment_in_pdf_and_reopen(cfg, tmp_path):
    """上下の配置は、PDF の字の位置に出て、構文ファイルと PDF から開き直しても残る。既定は中央。"""
    import pdfplumber
    s = _session_with_names(cfg)
    sh = s.tables[0]
    sh.row_heights[7] = 30
    words = {0: marks.TOP + "うえ", 1: "なか", 2: marks.BOTTOM + "した", 3: marks.BOTTOM + "架空太郎"}
    for c, text in words.items():
        sh.set_text(7, c, text)
    sh.set_text(8, 0, marks.CENTER + marks.TOP)              # 字のないセルの配置（後から打つ字のため）
    s.pseudonymize_sheets()
    pdf = tmp_path / "a.pdf"
    s.save(pdf_path=pdf)
    with pdfplumber.open(pdf) as p:
        tops = {ch["text"]: ch["top"] for ch in p.pages[0].chars if ch["text"] in "うなし"}
    assert tops["な"] - tops["う"] == pytest.approx(tops["し"] - tops["な"], abs=0.1) and tops["な"] - tops["う"] > 20
    s2 = TableDoc(cfg)
    r = s2.open_vamd(s.vamd_path)
    sheet = s2.tables[0]
    assert r.recovery.exact and sheet.text(7, 0) == ":^: うえ" and sheet.text(7, 1) == "なか"
    assert sheet.text(7, 3) == ":_: 〔人名Ａ〕" and marks.alignment(sheet.text(8, 0)) == (marks.CENTER, marks.TOP)


# ---------- 範囲の移動（切り取りと貼り付け。2026-12-13 班長指示） ----------

def _family():
    """父の箱（B2:C3。亡くなった人の×）と母の箱（E2:F3）、夫婦の線、父から子（B7）への線。"""
    s = Sheet()
    s.set_text(1, 1, ":|: 架空一郎")
    s.set_text(1, 4, "架空花子")
    s.wrap = {(1, 1)}
    s.set_borders(1, 1, 2, 2, BORDER_OUTSIDE, THICK)
    s.set_borders(1, 4, 2, 5, BORDER_OUTSIDE, THIN)
    s.toggle_diagonals([(1, 1, 2, 2)], ("右下がり", "右上がり"))
    s.connectors = [Connector(1, 1, 1, 4, RIGHT, r1b=2, c1b=2, r2b=2, c2b=5), Connector(1, 1, 6, 1, DOWN, r1b=2, c1b=2)]
    return s


def test_move_range_takes_borders_and_lines():
    s = _family()
    other = {k: v for k, v in s.hlines.items() if k[1] >= 4}, {k: v for k, v in s.vlines.items() if k[1] >= 4}
    assert s.move_range((1, 1, 2, 2), s, 3, 0) == (0, 0)
    want = Sheet()
    want.set_borders(3, 0, 4, 1, BORDER_OUTSIDE, THICK)
    assert s.cells == {(3, 0): ":|: 架空一郎", (1, 4): "架空花子"} and s.wrap == {(3, 0)}
    assert s.hlines == {**want.hlines, **other[0]} and s.vlines == {**want.vlines, **other[1]}
    assert {d[:4] for d in s.diagonals} == {(3, 0, 4, 1)} and len(s.diagonals) == 2
    assert [(k.start, k.end) for k in s.connectors] == [((3, 0, 4, 1), (1, 4, 2, 5)), ((3, 0, 4, 1), (6, 1, 6, 1))]


def test_move_range_overlapping_and_all_lines():
    s = _family()
    before = _family()
    assert s.move_range((1, 1, 2, 5), s, 2, 2) == (0, 0)            # 元の範囲と重なる所へ
    assert s.connectors[0].start == (2, 2, 3, 3) and s.connectors[0].end == (2, 5, 3, 6)
    assert s.move_range((2, 2, 3, 6), s, 1, 1) == (0, 0)            # 戻せば、元の形になる
    assert (s.cells, s.hlines, s.vlines, set(s.diagonals), s.connectors) == (
        before.cells, before.hlines, before.vlines, set(before.diagonals), before.connectors)


def test_move_range_keeps_neighbours_borders():
    """隣の箱・表の升目の辺でもある線は、元の所にも残す。隣の箱だけの辺は、動かさない（Excel で確かめた動きと同じ）。"""
    s = Sheet()
    s.set_borders(0, 0, 3, 3, BORDER_ALL, THIN)                     # 升目
    grid = dict(s.hlines), dict(s.vlines)
    s.move_range((1, 1, 1, 1), s, 6, 6)
    assert {k: v for k, v in s.hlines.items() if k[0] < 5} == grid[0] and {k: v for k, v in s.vlines.items() if k[0] < 5} == grid[1]
    assert {k for k in s.hlines if k[0] > 5} == {(6, 6), (7, 6)} and {k for k in s.vlines if k[0] > 5} == {(6, 6), (6, 7)}
    s = Sheet()
    s.set_borders(1, 1, 2, 3, BORDER_OUTSIDE, THIN)                 # 上の箱（3列）と、すぐ下の箱
    top = dict(s.hlines), dict(s.vlines)
    s.set_borders(3, 1, 4, 3, BORDER_OUTSIDE, THIN)
    s.move_range((3, 1, 4, 3), s, 8, 1)
    assert {k: v for k, v in s.hlines.items() if k[0] < 8} == top[0] and {k for k in s.hlines if k[0] >= 8} == {
        (r, c) for r in (8, 10) for c in (1, 2, 3)}
    s = Sheet()
    s.set_borders(1, 1, 1, 1, BORDER_OUTSIDE, THIN)
    s.set_text(1, 2, "架空")                                         # 箱の右隣の、罫線のない字
    s.move_range((1, 2, 1, 2), s, 5, 5)
    assert s.vlines == {(1, 1): THIN, (1, 2): THIN} and s.text(5, 5) == "架空"
    s.move_range((5, 5, 5, 5), s, 1, 1)                             # 箱の中へ移すと、箱は入れ替わる
    assert not s.vlines and not s.hlines and s.cells == {(1, 1): "架空"}


def test_move_range_to_other_sheet_and_turned():
    s, other = _family(), Sheet()
    assert s.move_range((1, 1, 2, 5), other, 0, 0) == (1, 0)        # 子への線は、片方だけなので消える
    assert not s.cells and not s.hlines and not s.vlines and not s.connectors and not s.diagonals
    assert other.connectors[0].start == (0, 0, 1, 1) and other.connectors[0].end == (0, 3, 1, 4)
    s = _family()
    assert s.move_range((1, 1, 2, 2), s, 10, 8) == (0, 2)           # 父が、母の右・子の下へ行った
