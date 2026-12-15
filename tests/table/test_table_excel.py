"""Excel の取り込み（excelfile.py・excelformat.py。2026-11-29 班長指示）の試験。ファイルは openpyxl で作る（架空の字だけ）。"""
import datetime
import zipfile

import openpyxl
import pytest
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils.datetime import WINDOWS_EPOCH

from va_document.table import excelformat, marks
from va_document.table.sheet_lines import DOUBLE, THICK, THIN
from va_document.table.tablefile import TableFileError
from tabledoc import TableDoc

WHEN = datetime.datetime(2026, 4, 5, 13, 7, 9)


@pytest.mark.parametrize("value, fmt, want", [
    (1234567, "#,##0", "1,234,567"), (-1234.5, "#,##0", "-1,235"), (0.125, "0%", "13%"),
    (1000000, excelformat.JA_FORMATS[5], "¥1,000,000"), (-500, '#,##0;"▲ "#,##0', "▲ 500"),
    (-500, "#,##0_);(#,##0)", "(500)"), (1500, excelformat.JA_FORMATS[42], "¥1,500"), (12, '0"円"', "12円"),
    (5, "000", "005"), (1234567, "000-0000", "123-4567"), (1234567, "#,##0,", "1,235"), (0.1 + 0.2, "General", "0.3"),
    (12, 'General"人"', "12人"), (WHEN, "yyyy/m/d", "2026/4/5"), (WHEN, 'ggge"年"m"月"d"日"', "令和8年4月5日"),
    (WHEN, "ge.m.d", "R8.4.5"), (WHEN, 'm"月"d"日"(aaa)', "4月5日(日)"), (WHEN, "h:mm AM/PM", "1:07 PM"),
    (WHEN, "yyyy/mm/dd hh:mm:ss", "2026/04/05 13:07:09"), (datetime.datetime(1989, 1, 7), 'ggge"年"', "昭和64年"),
    (46117, 'ggge"年"m"月"d"日"', "令和8年4月5日"), (datetime.timedelta(hours=27, minutes=5), "[h]:mm", "27:05"),
    ("架空", '@"様"', "架空様"), (True, "General", "TRUE"), (100, ";;;", ""),
])
def test_display(value, fmt, want):
    assert excelformat.display(value, fmt, WINDOWS_EPOCH) == (want, True)


@pytest.mark.parametrize("value, fmt", [(12345, "0.00E+00"), (0.5, "# ?/?"), (5, "[>=100]0;0")])
def test_display_unsupported_is_reported(value, fmt):
    text, ok = excelformat.display(value, fmt, WINDOWS_EPOCH)
    assert not ok and text == excelformat.general(value)


def _workbook():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "架空太郎の家系"
    ws["A1"] = "相続関係一覧"
    ws.merge_cells("A1:D1")
    ws["A1"].alignment = Alignment(horizontal="center")
    ws["A1"].font = Font(bold=True)
    ws["A3"] = "氏名"
    ws["B3"] = datetime.date(1950, 3, 15)
    ws["B3"].number_format = 'ggge"年"m"月"d"日"'
    ws["C3"] = 1234567
    ws["C3"].number_format = "#,##0"
    ws["D3"] = "折り返す架空の字"
    ws["D3"].alignment = Alignment(wrap_text=True, indent=1)
    ws["D4"] = "取り消した字"
    ws["D4"].font = Font(strike=True)
    ws["A4"] = "白い架空の字"
    ws["A4"].font = Font(color="FFFFFFFF")
    ws["C4"] = "=C3*2"                                   # openpyxl で書いた数式には、計算の結果がない
    thin, thick, double = Side(style="thin"), Side(style="medium"), Side(style="double")
    ws["A3"].border = Border(top=thick, bottom=thin, left=thin)
    ws["A4"].border = Border(top=double)                 # A3 の下と同じ辺：二重線を取る
    ws["A3"].comment = Comment("架空のメモ", "x")
    ws.column_dimensions["A"].width = 20.0
    ws.row_dimensions[3].height = 30
    ws["A5"] = "非表示の行の架空の字"
    ws.row_dimensions[5].hidden = True
    ws["A6"] = "その下の字"
    ws["E3"] = "非表示の列の字"
    ws.column_dimensions["E"].hidden = True
    ws["F3"] = "右の字"
    ws.page_setup.orientation = "landscape"
    ws.oddHeader.right.text = "別紙"
    ws.oddFooter.center.text = "&P/&N"
    second = wb.create_sheet("二枚目")
    second["B2"] = "架空花子"
    wb.create_sheet("空のシート")
    hidden = wb.create_sheet("隠し")
    hidden["A1"] = "隠しシートの架空の字"
    hidden.sheet_state = "hidden"
    return wb


def test_open_excel(cfg, tmp_path):
    path = tmp_path / "架空太郎.xlsx"
    _workbook().save(path)
    with zipfile.ZipFile(path, "a") as z:               # 図形の線は openpyxl で作れないので、図の部品を足す
        z.writestr("xl/drawings/drawing9.xml", '<xdr:wsDr><xdr:cxnSp macro=""></xdr:cxnSp><xdr:sp macro="">'
                                               '<xdr:spPr></xdr:spPr></xdr:sp></xdr:wsDr>')
    before = path.read_bytes()
    s = TableDoc(cfg)
    r = s.open_excel(path)
    sh = s.tables[0]
    assert [x.name for x in s.sheets] == ["シート1", "シート2"] and s.sheet.orientation == "Landscape"
    assert sh.text(0, 0) == "**相続関係一覧**"                   # 横に結合した中央の字は、左に寄せる
    assert sh.text(2, 1) == "--: 昭和25年3月15日" and sh.text(2, 2) == "--: 1,234,567"
    assert sh.text(2, 3) == "->1 折り返す架空の字" and (2, 3) in sh.wrap
    assert sh.text(3, 2) == "=C3*2"
    assert sh.hlines[(2, 0)] == THICK and sh.hlines[(3, 0)] == DOUBLE and sh.vlines[(2, 0)] == THIN
    assert sh.text(4, 0) == "その下の字" and sh.text(2, 4) == "右の字"      # 非表示の行・列は詰める
    assert abs(sh.col_widths[0] - 140 * 25.4 / 96) < 1
    # 3行目は、折り返した字が入るように広がる（ファイルの 30pt より高くなる）
    assert sh.row_heights[2] > 30 * 25.4 / 72 and "行の高さを" in r.messages[0]
    assert sh.header == "--: 別紙" and sh.footer == ""
    assert s.tables[1].text(1, 1) == "架空花子"
    message = r.messages[0]
    for part in ("図形の線 1 本", "図形 1 個", "非表示の行・列にある字 2 セル", "非表示のシート 1 枚", "コメント（メモ）1 件",
                 "結合したセル 1 か所", "取り消し線のある 1 セル", "白い字の 1 セル", "数式の 1 セル", "ページ番号",
                 "元は「架空太郎の家系」"):
        assert part in message, part
    text = s.vamd_text(version=1)
    assert "架空太郎の家系" not in text and "隠し" not in text and "非表示" not in text and "架空のメモ" not in text
    assert path.read_bytes() == before and s.is_modified() and s.pdf_path is None


def test_open_excel_saves_and_reopens(cfg, tmp_path):
    path = tmp_path / "a.xlsx"
    _workbook().save(path)
    s = TableDoc(cfg)
    s.open_excel(path)
    s.dictionary.register("架空花子", "人名", "Ａ")
    s.pseudonymize_sheets()
    s.save(pdf_path=tmp_path / "a.pdf")
    s2 = TableDoc(cfg)
    s2.open_vamd(s.vamd_path)
    assert s2.dictionary.find("〔人名Ａ〕").word == "架空花子"


def test_empty_string_formula_and_japanese_date_ids(cfg, tmp_path):
    """結果が空の字の数式は空のセルにする。日本語版の番号だけの日付の形式（31 など）は、日付の字にする。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "=1"
    ws["B1"] = datetime.date(2026, 4, 5)
    ws["B1"]._style.numFmtId = 31
    ws["C1"] = 46117
    ws["C1"].number_format = "0"                        # 書式の入れ物を作ってから、番号を入れ替える
    ws["C1"]._style.numFmtId = 28                     # openpyxl は日付と知らず、数のまま読む
    ws["D1"] = "字"
    source = tmp_path / "s.xlsx"
    wb.save(source)
    path = tmp_path / "f.xlsx"
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(path, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info)
            if info.filename == "xl/worksheets/sheet1.xml":
                assert b"<f>1</f><v></v>" in data or b"<f>1</f><v />" in data or b"<f>1</f>" in data
                data = data.replace(b'<c r="A1">', b'<c r="A1" t="str">').replace(b"<v></v>", b"<v/>")
            zout.writestr(info, data)
    s = TableDoc(cfg)
    r = s.open_excel(path)
    sh = s.tables[0]
    assert sh.text(0, 0) == "" and "数式の" not in r.messages[0]
    assert sh.text(0, 1) == "--: 2026年4月5日" and sh.text(0, 2) == "--: 令和8年4月5日"


def test_print_titles_become_repeated_lines(cfg, tmp_path):
    """Excel の印刷タイトルは、各ページに繰り返す見出しの行・列にする（非表示の行を詰めた番号で）。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in range(1, 6):
        for c in range(1, 4):
            ws.cell(r, c, "架空")
    ws.row_dimensions[1].hidden = True
    ws.print_title_rows = "2:3"
    ws.print_title_cols = "A:A"
    path = tmp_path / "t.xlsx"
    wb.save(path)
    s = TableDoc(cfg)
    s.open_excel(path)
    sh = s.tables[0]
    assert (sh.title_rows, sh.title_cols) == ((0, 1), (0, 0))


def test_excel_errors_keep_the_document(cfg, tmp_path):
    s = TableDoc(cfg)
    s.tables[0].set_text(0, 0, "架空の今の字")
    broken = tmp_path / "broken.xlsx"
    broken.write_bytes(b"not a zip")
    empty = tmp_path / "empty.xlsx"
    openpyxl.Workbook().save(empty)
    big = tmp_path / "big.xlsx"
    wb = openpyxl.Workbook()
    wb.active.cell(1001, 1, "字")
    wb.save(big)
    for path in (broken, empty, big):
        with pytest.raises(TableFileError):
            s.open_excel(path)
        assert s.tables[0].text(0, 0) == "架空の今の字"


def test_bold_lines_and_existing_asterisk(cfg, tmp_path):
    """太字は行ごとに囲む（記号は1行の中で閉じる）。字に * があるときは、囲まない（記号が崩れるため）。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "1行目\n2行目"
    ws["A2"] = "※*印"
    for ref in ("A1", "A2"):
        ws[ref].font = Font(bold=True)
    path = tmp_path / "b.xlsx"
    wb.save(path)
    s = TableDoc(cfg)
    s.open_excel(path)
    sh = s.tables[0]
    assert sh.text(0, 0) == "**1行目**\n**2行目**" and marks.plain(sh.text(0, 0)) == "1行目\n2行目"
    assert sh.text(1, 0) == "※*印"


def test_open_excel_from_screen(app, tmp_path, monkeypatch):
    from tkinter import messagebox
    path = tmp_path / "架空.xlsx"
    _workbook().save(path)
    shown = []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    app.win.open_path(path)
    assert shown and "取り込みました" in shown[0] and [x.name for x in app.session.sheets] == ["シート1", "シート2"]
    old = tmp_path / "古い.xls"
    old.write_bytes(b"x")
    assert not app.win.open_path(old)
    assert ".xlsx の形式" in shown[-1]


def test_numbers_are_not_wrapped(cfg, tmp_path):
    """Excel と同じく、数・日付には折り返しを付けない（2026-11-29）。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    for ref, value in (("A1", 12000000), ("B1", datetime.date(2026, 4, 5)), ("C1", "架空の字")):
        ws[ref] = value
        ws[ref].alignment = Alignment(wrap_text=True)
    path = tmp_path / "w.xlsx"
    wb.save(path)
    s = TableDoc(cfg)
    s.open_excel(path)
    assert s.tables[0].wrap == {(0, 2)}


def test_diagonals(cfg, tmp_path):
    """Excel の斜線は、向きごとに取り込む（両方なら×。結合したセルなら、その範囲の全体に。2026-12-05 班長指示）。"""
    from va_document.table.sheet_lines import DIAG_DOWN, DIAG_UP
    wb = openpyxl.Workbook()
    ws = wb.active
    thin = Side(style="thin")
    ws["B2"] = "架空太郎"
    ws["B2"].border = Border(diagonal=thin, diagonalUp=True, diagonalDown=True)
    ws["D2"] = "架空花子"
    ws.merge_cells("D2:E3")
    for ref in ("D2", "E2", "D3", "E3"):
        ws[ref].border = Border(diagonal=thin, diagonalUp=True, diagonalDown=True)
    ws["B5"].border = Border(diagonal=thin, diagonalDown=True)          # 字のない、片方だけの斜線
    ws["C7"].border = Border(diagonal=thin, diagonalUp=True, diagonalDown=True)     # 字も罫線もない×のセル
    path = tmp_path / "d.xlsx"
    wb.save(path)
    s = TableDoc(cfg)
    r = s.open_excel(path)
    assert s.tables[0].diagonals == [(1, 1, 1, 1, DIAG_DOWN), (1, 1, 1, 1, DIAG_UP), (1, 3, 2, 4, DIAG_DOWN),
                                          (1, 3, 2, 4, DIAG_UP), (4, 1, 4, 1, DIAG_DOWN), (6, 2, 6, 2, DIAG_DOWN),
                                          (6, 2, 6, 2, DIAG_UP)]
    assert not any("斜線" in m for m in r.messages)


def test_vertical_alignment(cfg, tmp_path):
    """上下の配置は、決めてあるものだけを取り込む（決めていないセルは既定の中央。2026-12-15 から）。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    for col, vertical in enumerate((None, "top", "center", "bottom"), 1):
        ws.cell(1, col, "架空").alignment = Alignment(vertical=vertical)
    path = tmp_path / "a.xlsx"
    wb.save(path)
    s = TableDoc(cfg)
    s.open_excel(path)
    sh = s.tables[0]
    assert [sh.text(0, c) for c in range(4)] == ["架空", ":^: 架空", "架空", ":_: 架空"]
