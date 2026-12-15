"""図（セルの中の写真など。2026-12-06 班長指示。検討_図の挿入.md）の試験。字・画像はすべて架空のもの。"""
import io
from tkinter import filedialog, messagebox

import pytest
from PIL import Image

from va_document import clipboard, images
from va_document.table import filtering, marks, syntax
from va_document.doctypes import TABLE_SHEET
from va_document.sheets import DocSheet, table_settings
from va_document.vamd import Settings
from va_document.table.sheet import Sheet, fit_picture
from va_document.pdffile import read_images
from tabledoc import TableDoc, review

RED = (220, 20, 20)


def _png(size=(300, 200), color=RED, **info):
    im = Image.new("RGB", size, color)
    buf = io.BytesIO()
    if info:
        from PIL.PngImagePlugin import PngInfo
        meta = PngInfo()
        for k, v in info.items():
            meta.add_text(k, v)
        im.save(buf, "PNG", pnginfo=meta)
    else:
        im.save(buf, "PNG")
    return buf.getvalue()


def _picture(size=(300, 200), color=RED):
    return images.from_bytes(_png(size, color))


# ---------- 取り込み（VA Document から写した部分） ----------

def test_import_strips_metadata():
    """取り込むときに、PNG の文字の欄（作成者・パス）と JPEG の EXIF を除く。透過は白地に重ねる。"""
    data = _png(Author="KakuuTaro", Comment="C:/Users/kakuu/secret.png")
    pic = images.from_bytes(data)
    assert b"KakuuTaro" not in pic.data and b"secret" not in pic.data and pic.size == (300, 200)
    im = Image.new("RGB", (40, 20), RED)
    exif = Image.Exif()
    exif[0x013B] = "KakuuTaro"          # 作成者
    exif[0x0112] = 6                    # 向き（右へ 90 度）
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif.tobytes())
    pic = images.from_bytes(buf.getvalue())
    assert b"KakuuTaro" not in pic.data and pic.size == (20, 40)
    with pytest.raises(images.NotImage):
        images.from_bytes(b"not an image")


# ---------- 置き方（sheet.py） ----------

def test_fit_picture_keeps_ratio_and_centres():
    """範囲の全体に、縦横の比を保って収まるいちばん大きい大きさで、中央に置く（端から IMAGE_PADDING_MM を除く）。"""
    x0, y0, x1, y1 = fit_picture((0, 0, 40, 20), 300, 200, padding=0)
    assert (round(x1 - x0, 6), round(y1 - y0, 6)) == (30, 20) and (x0, y0) == (5, 0)
    x0, y0, x1, y1 = fit_picture((10, 10, 30, 50), 100, 100, padding=1)
    assert (x1 - x0, y1 - y0) == (18, 18) and (x0 + x1) / 2 == 20 and (y0 + y1) / 2 == 30


def test_put_replace_remove_and_shift():
    s = Sheet()
    assert not s.has_content()
    s.put_image((2, 1, 4, 2), 1)
    assert s.has_content() and s.used_size() == (5, 3)
    s.put_image((4, 2, 5, 3), 2)        # かかる図は取り替える（Excel の［セルに配置］と同じ）
    assert s.images == [(4, 2, 5, 3, 2)]
    s.put_image((0, 0, 0, 0), 3)
    assert s.images_in([(5, 3, 5, 3)]) == [(4, 2, 5, 3, 2)]     # 範囲の中の1つのセルでもかかる
    s.insert_rows(1, 2)
    s.insert_cols(0, 1)
    assert s.images == [(0, 1, 0, 1, 3), (6, 3, 7, 4, 2)]
    s.insert_rows(7, 1)                 # 範囲の中に行を入れると、範囲を広げる
    assert s.images == [(0, 1, 0, 1, 3), (6, 3, 8, 4, 2)] and s.text(6, 3) == "[IMAGE 2]{3行2列}"
    s.delete_rows(8, 1)                 # 範囲の中の行を消すと、範囲を縮める
    assert s.images == [(0, 1, 0, 1, 3), (6, 3, 7, 4, 2)]
    s.delete_rows(6, 1)                 # 記号のある左上のセルの行を消しても、範囲が残れば、残った左上のセルに書き直す
    assert s.images == [(0, 1, 0, 1, 3), (6, 3, 6, 4, 2)]
    s.delete_cols(1, 1)                 # 範囲の列がすべて消えたら、図も消す
    assert s.images == [(6, 2, 6, 3, 2)]
    assert s.remove_images([(6, 3, 6, 3)]) == 1 and not s.images


def test_image_mark_is_cell_text():
    """図は、セルの字の中の記号で置く（VA Document と同じ。2026-12-13 班長指示）。字のあるセルは「文字[IMAGE 1]」になる。"""
    s = Sheet()
    s.set_text(1, 1, "文字")
    s.put_image((1, 1, 1, 1), 1)
    assert s.text(1, 1) == "文字[IMAGE 1]" and s.images == [(1, 1, 1, 1, 1)]
    s.put_image((1, 1, 1, 1), 2)        # 入れ直すと、記号を取り替え、字は残す
    assert s.text(1, 1) == "文字[IMAGE 2]"
    s.set_text(3, 0, "[IMAGE 3]{2行3列}")       # 打っても、貼っても同じ
    assert s.images == [(1, 1, 1, 1, 2), (3, 0, 4, 2, 3)]
    s.set_text(59, 25, "[IMAGE 5]{9行9列}")     # 表の外に出る分は、表の端まで
    assert s.images[-1] == (59, 25, 59, 25, 5)
    assert s.remove_images([(1, 1, 1, 1)]) == 1 and s.text(1, 1) == "文字"


def test_image_mark_with_other_marks():
    """図の記号は、PDF の字・検索の字に入らず、書式のボタンは記号を巻き込まない。"""
    assert marks.plain(":-: **文字**[IMAGE 1]") == "文字" and marks.plain("[IMAGE 1]{3行2列}") == ""
    assert marks.plain("**文字**[IMAGE 1]", images=True) == "文字[IMAGE 1]"
    assert marks.toggle_wrap("文字[IMAGE 1]", "**") == "**文字**[IMAGE 1]"
    assert marks.toggle_wrap("**文字**[IMAGE 1]", "**") == "文字[IMAGE 1]"
    assert marks.toggle_wrap("[IMAGE 1]", "**") == "[IMAGE 1]"
    assert marks.toggle_distribute("原告[IMAGE 1]") == "[原告]{2}[IMAGE 1]"
    assert marks.toggle_distribute("[原告]{2}[IMAGE 1]") == "原告[IMAGE 1]"
    assert marks.mark_positions("字[IMAGE 1]") == set(range(1, 10))
    assert marks.find_images("[IMAGE 0][image 2][IMAGE 100000]") == [(2, 1, 1)]


# ---------- 構文ファイル（syntax.py） ----------

def test_syntax_image_marks():
    s = Sheet()
    s.set_text(7, 0, "文字")
    s.put_image((2, 1, 4, 2), 1)
    s.put_image((7, 0, 7, 0), 12)
    lines = syntax.sheet_lines(s)
    assert "B3: [IMAGE 1]{3行2列}" in lines and "A8: 文字[IMAGE 12]" in lines
    assert not any(ln.startswith("[IMAGE]") for ln in lines)
    table, unknown = syntax.parse_sheet(lines + ["[IMAGE] 5 C9"])      # 図の行は、読めなかった行にする
    assert table.images == s.images and unknown == ["[IMAGE] 5 C9"]
    assert "[IMAGE 1]{3行2列}" in syntax.PROMPT and "図そのものは渡していない" in syntax.PROMPT


def test_review_images(cfg):
    """AI の回答で、図の記号が消えた・今の表にない番号が出た・同じ番号が2か所に出たときは知らせる。大きさが変われば、表の形の
    変わったところとして知らせる。"""
    s = TableDoc(cfg)
    s.tables[0].cells = {(1, 1): "[IMAGE 1]{2行2列}", (5, 5): "[IMAGE 2]"}
    head = next(ln for ln in s.vamd_text().splitlines() if ln.startswith("===="))
    r = review(s, head + "\nB2: [IMAGE 1]{3行2列}\nF6: [IMAGE 3]\nG7: [IMAGE 3]\n")
    assert r.lost_images == [2] and r.new_images == [3] and r.doubled_images == [3]
    assert any("図の位置・大きさが変わりました" in t for t in r.structure)


def test_marks_keep_order_around_image():
    """書式のボタン・図の削除・入れ替えは、字と図の記号の並びを変えない。"""
    text = ":-: 上の字\n左[IMAGE 1]右\n下の字"
    bold = marks.toggle_wrap(text, "**")
    assert bold == ":-: **上の字**\n**左**[IMAGE 1]**右**\n**下の字**" and marks.toggle_wrap(bold, "**") == text
    assert marks.toggle_wrap("一\n二", "**") == "**一**\n**二**" and marks.plain("**一**\n**二**") == "一\n二"
    assert marks.toggle_wrap("", "**") == "" and marks.toggle_wrap("[IMAGE 1]\n", "**") == "[IMAGE 1]\n"
    assert marks.toggle_distribute("原告\n[IMAGE 1]") == "[原告]{2}\n[IMAGE 1]"
    assert marks.toggle_distribute("[原告]{2}\n[IMAGE 1]") == "原告\n[IMAGE 1]"
    assert marks.plain("**左[IMAGE 1]右**") == "左右" and all(r.bold for r in marks.runs("**左[IMAGE 1]右**"))
    assert marks.replace_image("上\n[IMAGE 1]\n下", 1, "") == "上\n下" and marks.replace_image("上\n[IMAGE 1]", 1, "") == "上"
    assert marks.replace_image(":-: [IMAGE 1]\n下", 1, "") == ":-: 下" and marks.replace_image("左[IMAGE 1]右", 1, "") == "左右"
    s = Sheet(cells={(1, 1): "上\n[IMAGE 1]\n下"})
    s.put_image((1, 1, 2, 1), 2)
    assert s.text(1, 1) == "上\n[IMAGE 2]{2行1列}\n下" and s.images == [(1, 1, 2, 1, 2)]


@pytest.mark.parametrize("text, where", [("字\n[IMAGE 1]", "above"), ("[IMAGE 1]\n字", "below"), ("字[IMAGE 1]", "left"),
                                         ("[IMAGE 1]字", "right")])
@pytest.mark.parametrize("size", [(1, 1), (3, 2)])
def test_text_is_placed_around_image(text, where, size):
    """記号と字の並びのとおりに、字を図の上下左右に置く（2026-12-13 班長指示）。2つ以上のセルの図では、範囲の全体の上下左右。"""
    from va_document.table.layout import layout_sheet
    from va_document.table.pdfimages import placements
    s = Sheet()
    s.row_heights[1] = 30
    s.set_text(1, 1, text.replace("[IMAGE 1]", marks.image_mark(1, *size)))
    lay = layout_sheet(s, dict(s.cells), table_settings(DocSheet(1, TABLE_SHEET), Settings()))[0]
    (_, (x0, y0, x1, y1), _), = placements(lay, {1: _picture()})
    (g,) = lay.glyphs
    edges = {"above": y0 - g.y, "below": g.y - g.size * .8 - y1, "left": x0 - (g.x + g.size), "right": g.x - x1}
    assert edges[where] > 0 and x1 - x0 > 5 and y1 - y0 > 5
    end = s.text_end(1, 1, s.text(1, 1))
    box = [f(v) for f, v in zip((lay.x, lay.y, lay.x, lay.y), s.range_box(1, 1, *end))]
    assert box[0] <= min(x0, g.x) and max(x1, g.x + g.size) <= box[2] and box[1] <= min(y0, g.y - g.size * .86) \
        and max(y1, g.y) <= box[3]


def test_text_around_image_four_sides_and_row_height():
    from va_document.table.layout import fit_row_heights, layout_sheet
    s = Sheet()
    s.set_text(0, 0, "上\n左[IMAGE 1]右\n下一\n下二")
    assert fit_row_heights(s, [0], lambda r, c: [s.text(r, c)]) == 1        # 上1行・図1行分・下2行が入る高さ
    assert s.row_heights[0] >= 4 * 10.5 * 1.25 / (72 / 25.4) - 0.1
    lay = layout_sheet(s, dict(s.cells), table_settings(DocSheet(1, TABLE_SHEET), Settings()))[0]
    assert "".join(g.ch for g in lay.glyphs) == "上左右下一下二"
    s = Sheet()                         # 図の範囲が下の行にまたがるときは、下の行の高さも使う
    s.set_text(0, 0, "上\n[IMAGE 1]{4行2列}\n下")
    assert fit_row_heights(s, [0], lambda r, c: [s.text(r, c)]) == 0


def test_long_side_text_leaves_room_for_image():
    """左右の長い字は、折り返さないセルでも折り返し、図の場所を残す。"""
    from va_document.table.layout import layout_sheet
    s = Sheet()
    s.row_heights[0] = 40
    s.set_text(0, 0, "とても長い架空の説明の字[IMAGE 1]")
    lay = layout_sheet(s, dict(s.cells), table_settings(DocSheet(1, TABLE_SHEET), Settings()))[0]
    x0, _, x1, _ = lay.pictures[(0, 0)]
    assert x1 - x0 > 8 and len({g.y for g in lay.glyphs}) > 1


def test_text_around_image_across_pages_and_reopen(cfg, tmp_path):
    """ページの境目にかかる図では、下の字を、図の下の端のあるページに置く。開き直すと、実名も図も元に戻る。"""
    s = TableDoc(cfg)
    sh = s.tables[0]
    sh.pages_tall = 2
    s.dictionary.register("架空太郎", "人名", "Ａ")
    n = s.add_picture(_picture())
    for r in range(30):
        sh.row_heights[r] = 15
    sh.set_text(14, 1, s.dictionary.pseudonymize("架空太郎の家\n") + marks.image_mark(n, 6, 3) + "\n下の字")
    lays = s.layouts()
    texts = ["".join(g.ch for g in lay.glyphs) for lay in lays]
    assert len(lays) == 2 and texts == ["架空太郎の家", "下の字"]
    assert all(0 < g.y < lay.page_h for lay in lays for g in lay.glyphs)
    pdf = tmp_path / "境目.pdf"
    s.save(pdf_path=pdf)
    s2 = TableDoc(cfg)
    r = s2.open_pdf(pdf)
    assert r.recovery.exact and "架空太郎" in s2.dictionary.entries and s2.images[n].size == s.images[n].size


# ---------- PDF・保存・開き直し ----------

def _session_with_image(cfg, rows=None):
    s = TableDoc(cfg)
    sh = s.tables[0]
    sh.set_text(1, 1, "架空太郎")
    s.dictionary.register("架空太郎", "人名", "Ａ")
    s.pseudonymize_sheets()
    n = s.add_picture(_picture())
    sh.put_image((2, 1, 4, 2) if rows is None else rows, n)
    return s, sh, n


def _pixel(pdf_data, page, x_pt, y_pt, scale=2):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_data)
    im = doc[page].render(scale=scale).to_pil().convert("RGB")
    return im.getpixel((round(x_pt * scale), round(y_pt * scale)))


def test_pdf_places_image_under_text(cfg):
    """図は、範囲の中に置き、範囲のほかのセルの字はその上に重ねる（プレビューも保存も同じ）。"""
    s, sh, n = _session_with_image(cfg)
    sh.set_text(2, 1, ":-: :|: " + sh.text(2, 1))
    sh.set_text(3, 1, "架空")          # 図の範囲の中の字
    lay = s.layouts()[0]
    box = fit_picture(sh.range_box(2, 1, 4, 2), 300, 200)
    cx, cy = lay.x((box[0] + box[2]) / 2), lay.y((box[1] + box[3]) / 2)
    left_edge = lay.x(sh.range_box(2, 1, 4, 2)[0]) + 0.3       # 図の外（縦横の比を保つので、左右が空く）
    data = s.preview_pdf()
    r, g, b = _pixel(data, 0, cx, lay.y(sh.row_y(2) + 1))
    assert r > 180 and g < 80 and b < 80
    assert _pixel(data, 0, left_edge, cy) == (255, 255, 255)
    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as p:
        assert "架空" in p.pages[0].extract_text() and len(p.pages[0].images) == 1
    content = __import__("pypdf").PdfReader(io.BytesIO(data)).pages[0].get_contents().get_data()
    assert content.index(b" Do Q") < content.index(b"BT")       # 図を先に描き、字を後に描く


def test_alignment_moves_picture(cfg):
    """セルの左右・上下の配置は、図にも効く。既定は左・上下の中央（2026-12-13 班長指摘「図の配置が機能しない」。上下の既定は 2026-12-15 から中央）。"""
    from va_document.table.pdfimages import placements
    s, sh, n = _session_with_image(cfg)
    for size, axis in (((300, 60), 1), ((60, 300), 0)):         # 横長の図は上下に、縦長の図は左右に余る
        s.images[n] = _picture(size, (200, 20, 20))
        for mark, want in ((marks.TOP, 0), (marks.CENTER, 0.5), (marks.RIGHT + marks.BOTTOM, 1)):
            sh.set_text(2, 1, mark + marks.image_mark(n, 3, 2))
            lay = s.layouts()[0]
            (_, box, _), = placements(lay, s.images)
            x0, y0, x1, y1 = sh.range_box(2, 1, 4, 2)
            area = (lay.x(x0), lay.y(y0), lay.x(x1), lay.y(y1))
            before, after = box[axis] - area[axis], area[axis + 2] - box[axis + 2]
            assert before / (before + after) == pytest.approx(want, abs=0.06)


def test_alignment_list_on_picture(app, cfg):
    """配置の一覧は、図のあるセルと、図の範囲の中のどのセルを選んでも、図に効く。"""
    g, sh = app.grid, app.current_sheet
    n = app.session.add_picture(_picture((30, 20), (200, 20, 20)))
    app.begin_change()
    sh.put_image((1, 1, 3, 2), n)
    app.changed()
    g.select(3, 2)                                              # 範囲の右下（記号は左上のセルにある）
    app.on_align(marks.RIGHT)
    app.on_align(marks.BOTTOM, "valign")
    assert sh.cells == {(1, 1): f"--: :_: {marks.image_mark(n, 3, 2)}"}
    assert (app.align_button.cget("text"), app.valign_button.cget("text")) == ("右", "下")
    app.on_indent()                                             # 図だけなら、インデントは付けない
    assert "->" not in sh.text(1, 1)


def test_save_and_reopen_restores_images(cfg, tmp_path):
    s, sh, n = _session_with_image(cfg)
    n2 = s.add_picture(_picture((50, 100), (20, 20, 200)))
    sh.put_image((8, 0, 9, 0), n2)
    pdf = tmp_path / "架空の家系図.pdf"
    s.save(pdf_path=pdf)
    text = s.vamd_path.read_text(encoding="utf-8")
    assert "B3: [IMAGE 1]{3行2列}" in text and "A9: [IMAGE 2]{2行1列}" in text and "PNG" not in text
    got = read_images(pdf)
    assert set(got) == {1, 2} and got[1].size == (300, 200) and got[2].size == (50, 100)
    s2 = TableDoc(cfg)
    r = s2.open_pdf(pdf)
    assert r.recovery.exact and not r.messages and not s2.is_modified()
    assert s2.images[1].size == (300, 200) and s2.tables[0].images == sh.images
    assert s2.dictionary.find("〔人名Ａ〕").word == "架空太郎"   # 図は、字の突き合わせに影響しない
    # 構文ファイルで番号を入れ替えても、番号で正しい図に戻る
    swapped = text.replace("[IMAGE 1]", "[IMAGE x]").replace("[IMAGE 2]", "[IMAGE 1]").replace("[IMAGE x]", "[IMAGE 2]")
    s.vamd_path.write_text(swapped, encoding="utf-8")
    s3 = TableDoc(cfg)
    s3.open_pdf(pdf)
    assert s3.tables[0].images == [(2, 1, 4, 2, 2), (8, 0, 9, 0, 1)] and s3.images[2].size == (50, 100)
    # 番号は使い回さない
    assert s3.add_picture(_picture()) == 3


def test_open_without_pdf_tells_missing_images(cfg, tmp_path):
    s, sh, n = _session_with_image(cfg)
    pdf = tmp_path / "架空.pdf"
    s.save(pdf_path=pdf)
    s2 = TableDoc(cfg)
    s2.open_vamd(s.vamd_path, False)
    assert s2.missing_images() == [1]
    data = s2.preview_pdf()             # データのない図は、プレビューで枠だけを出す（字は出さない）
    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as p:
        assert not p.pages[0].images and "図" not in p.pages[0].extract_text()
    # PDF にあって構文ファイルにない図
    text = s.vamd_path.read_text(encoding="utf-8").replace("B3: [IMAGE 1]{3行2列}\n", "")
    s.vamd_path.write_text(text, encoding="utf-8")
    s3 = TableDoc(cfg)
    r = s3.open_pdf(pdf)
    assert any("構文ファイルにありません" in m for m in r.messages)


def test_image_in_repeated_title_rows_and_split_pages(cfg, tmp_path):
    """複数ページのとき、繰り返す見出しの行の図は各ページに出し（データは PDF に1つ）、ページの境目にかかる図は、それぞれの
    ページで切って出す。"""
    s, sh, n = _session_with_image(cfg, rows=(0, 0, 0, 1))
    sh.row_heights = [30.0] * 60
    sh.set_text(40, 0, "架空花子")
    sh.title_rows = (0, 0)
    sh.pages_tall = 3
    n2 = s.add_picture(_picture((100, 100), (20, 160, 20)))
    lays = s.layouts()
    first_rows = lays[0].row_range
    sh.put_image((first_rows[1] - 1, 2, first_rows[1], 2), n2)     # 1ページ目と2ページ目の境目にかかる
    lays = s.layouts()
    assert len(lays) >= 2
    pdf = tmp_path / "複数.pdf"
    s.save(pdf_path=pdf)
    import pdfplumber
    with pdfplumber.open(pdf) as p:
        counts = [len(page.images) for page in p.pages]
    assert counts[0] == 2 and counts[1] == 2 and all(c >= 1 for c in counts)
    assert set(read_images(pdf)) == {1, 2}


def test_images_below_header_block_filter(cfg):
    s = TableDoc(cfg)
    sh = s.tables[0]
    for r, t in enumerate(("氏名", "架空太郎", "架空花子")):
        sh.set_text(r, 0, t)
    sh.title_rows = (0, 0)
    a = filtering.area(sh)
    sh.put_image((0, 1, 0, 1), 1)
    assert not filtering.blocking_lines(sh, a)
    sh.put_image((1, 1, 1, 1), 1)
    assert filtering.blocking_lines(sh, a)


# ---------- 画面 ----------

def test_insert_delete_and_undo_on_screen(app, tmp_path, monkeypatch):
    """［図］でファイルを選んで、選んだ範囲に入れる。Delete で字と一緒に消え、Ctrl+Z で戻る。右クリックの［図を削除］は、
    図だけを消す。"""
    path = tmp_path / "架空の写真.png"
    path.write_bytes(_png())
    monkeypatch.setattr(filedialog, "askopenfilename", lambda **k: str(path))
    g, s = app.grid, app.current_sheet
    s.set_text(2, 1, "架空")
    g.select_range(2, 1, 4, 2)
    app.on_image()
    assert s.images == [(2, 1, 4, 2, 1)] and 1 in app.session.images
    assert "図 [IMAGE 1] を B3:C5 に入れました" in app.status.cget("text") and g.body.find_withtag("image")
    assert app.session.is_modified() and "B3: 架空[IMAGE 1]{3行2列}" in app.session.sheet.body()
    g.select(3, 2)                      # 範囲の中の1つのセルを選んで Delete
    app.on_delete()
    assert not s.images and s.text(2, 1) == "架空"
    app.on_undo()
    s = app.current_sheet
    assert s.images == [(2, 1, 4, 2, 1)] and app.grid.body.find_withtag("image")
    g.select_range(2, 1, 2, 1)
    app.on_delete()                     # 字と図を一緒に消す
    assert not s.images and not s.text(2, 1)
    app.on_undo()
    s = app.current_sheet
    g.select(4, 2)
    assert app.selected_images()
    app.on_delete_images()
    assert not s.images and s.text(2, 1) == "架空"
    # 読めないファイル
    path.write_bytes(b"not an image")
    shown = []
    monkeypatch.setattr(messagebox, "showerror", lambda *a, **k: shown.append(a[1]))
    app.on_image()
    assert shown and not app.current_sheet.images
    # 離れた範囲を選んでいるときは、入れない
    g.select_range(0, 0, 0, 0)
    g.add_range(5, 5, 5, 5)
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    path.write_bytes(_png())
    app.on_image()
    assert "離れた範囲" in shown[-1] and not app.current_sheet.images


def _drawn(g, color):
    """テーブルに描いた、その色の字（上から下、左から右の順につないだもの）。"""
    items = [i for i in g.body.find_withtag("text") if g.body.type(i) == "text" and g.body.itemcget(i, "fill") == color]
    return "".join(g.body.itemcget(i, "text") for i in sorted(items, key=lambda i: (g.body.coords(i)[1], g.body.coords(i)[0])))


def test_table_shows_image_mark(app, monkeypatch):
    """テーブルでは、図を写真でなく、セルの字の記号のまま青い字で出す（［構文］でも［書式付き］でも。VA Document のエディターと
    同じ）。2つ以上のセルにまたがる図には枠も描く。"""
    from va_document import theme
    g, s = app.grid, app.current_sheet
    app.session.images[3] = _picture()
    s.set_text(1, 1, "**文字**")
    s.put_image((1, 1, 1, 1), 3)
    s.put_image((3, 1, 5, 2), 12)       # データのない図
    for raw in (False, True):
        monkeypatch.setattr(app, "show_marks", lambda: raw)
        g.redraw()
        blue = _drawn(g, theme.ACCENT)
        assert "[IMAGE 3]" in blue and "[IMAGE 12]{3行2列}" in blue and ("**" in blue) == raw
        assert _drawn(g, theme.TEXT) == "文字"
        assert len(g.body.find_withtag("image")) == 1 and "image" not in [g.body.type(i) for i in g.body.find_all()]


def test_image_mark_shrinks_to_fit(app):
    """記号の分だけ字が長くなって入らないときは、［書式付き］でも字を小さくして、セルに収める。"""
    g, s = app.grid, app.current_sheet
    s.put_image((1, 1, 1, 1), 1)
    s.set_text(1, 2, "架空")            # 右のセルに字があるので、はみ出せない
    s.col_widths[1] = 14
    g.redraw()
    size = g.cell_font_px()
    glyphs = g._layout_cell(1, 1, s.text(1, 1), g.cell_px(1, 1), size, 2, False)
    assert "".join(x.ch for x in glyphs) == "[IMAGE 1]" and glyphs[0].size < size


def test_edit_copy_and_delete_image_mark(app, monkeypatch):
    """記号はセルの字なので、打ち直す・コピーして貼る・消すで、図もそのとおりになる。"""
    g, s = app.grid, app.current_sheet
    app.session.images[1] = _picture()
    app.set_cell_text(2, 2, "文字[IMAGE 1]")
    assert s.images == [(2, 2, 2, 2, 1)] and not app.session.missing_images()
    monkeypatch.setattr(clipboard, "text", lambda widget: "文字[IMAGE 1]")
    g.select(4, 4)
    app.on_paste_cells()
    assert [d[:2] for d in s.images] == [(2, 2), (4, 4)]
    app.set_cell_text(2, 2, "文字")
    assert [d[:2] for d in s.images] == [(4, 4)]
    g.select(4, 4)
    app.on_delete()
    assert not s.images and not s.text(4, 4)


def test_paste_picture_from_clipboard(app, monkeypatch):
    """Ctrl+V：クリップボードに字がなく画像があれば、選んだ範囲に図として入れる。字があれば、いまのとおり字を貼る。"""
    g = app.grid
    g.select_range(1, 1, 2, 2)

    def no_text(widget):
        return None
    monkeypatch.setattr(clipboard, "text", no_text)
    monkeypatch.setattr(clipboard, "pictures", lambda: [_picture()])
    app.on_paste_cells()
    assert app.current_sheet.images == [(1, 1, 2, 2, 1)]
    monkeypatch.setattr(clipboard, "text", lambda widget: "架空\t字")
    g.select(5, 0)
    app.on_paste_cells()
    s = app.current_sheet
    assert s.text(5, 0) == "架空" and s.text(5, 1) == "字" and len(s.images) == 1
    monkeypatch.setattr(clipboard, "text", no_text)
    monkeypatch.setattr(clipboard, "pictures", lambda: [])
    app.on_paste_cells()                # 字も画像もなければ、何もしない
    assert len(app.current_sheet.images) == 1


def test_paste_copied_image_file_not_path(app, monkeypatch):
    """エクスプローラーでコピーした画像ファイル：Tk はパスを字として返すが、パスを貼らずに図を入れる（2026-12-06 班長指摘）。
    画像でないファイルなら、何も貼らずに知らせる。"""
    s, g = app.current_sheet, app.grid
    g.select_range(3, 3, 4, 4)
    monkeypatch.setattr(clipboard, "has_files", lambda: True)
    monkeypatch.setattr(clipboard, "text", lambda widget: "C:/Users/kakuu/架空.png")
    monkeypatch.setattr(clipboard, "pictures", lambda: [_picture()])
    app.on_paste_cells()
    assert (3, 3, 4, 4) in [b[:4] for b in s.images] and s.text(3, 3) == "[IMAGE 1]{2行2列}"
    g.select(8, 0)
    monkeypatch.setattr(clipboard, "pictures", lambda: [])
    before = list(s.images)
    app.on_paste_cells()
    assert s.text(8, 0) == "" and s.images == before and "画像のファイルがありません" in app.status.cget("text")


def test_save_asks_when_image_data_missing(app, tmp_path, monkeypatch):
    s = app.current_sheet
    s.put_image((0, 0, 1, 1), 5)        # データのない図
    app.session.pdf_path = tmp_path / "架空.pdf"
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    assert not app.win.on_save()
    assert asked and "画像のない" in asked[0] and "[IMAGE 5]" in asked[0]


# ---------- エクスプローラーから落とす（2026-12-06 班長決定） ----------

def _root_xy(g, r, c):
    """セル (r, c) の中央の、画面の上の位置（落としたときの x_root・y_root）。"""
    g.update()
    x0, y0, x1, y1 = g.cell_px(r, c)
    b = g.body
    return (b.winfo_rootx() + int((x0 + x1) / 2 - b.canvasx(0)), b.winfo_rooty() + int((y0 + y1) / 2 - b.canvasy(0)))


def test_drop_targets_registered(app):
    pytest.importorskip("tkinterdnd2")
    assert app.win.file_drop and "<<Drop>>" in app.grid.body.bind()


def test_drop_image_file(app, tmp_path):
    """画像のファイルを落とす：選んでいる範囲の中なら、その範囲に入れる。範囲の外なら、落とした所のセル1つを選んで入れる。
    テーブルの外（プレビューなど）に落としたら、選んでいる範囲に入れる。"""
    from va_document import file_ops
    png = tmp_path / "架空 の写真.png"           # 空白を含む名前（tkdnd は {} で囲む）
    png.write_bytes(_png())
    s, g = app.current_sheet, app.grid
    g.select_range(1, 1, 3, 3)
    app.win.open_dropped(file_ops.dropped_paths(f"{{{png}}}"), cell=_root_xy(g, 2, 2))
    assert s.images == [(1, 1, 3, 3, 1)]
    app.win.open_dropped([str(png)], cell=_root_xy(g, 6, 4))
    assert (6, 4, 6, 4) in [b[:4] for b in s.images] and g.selection() == (6, 4, 6, 4)
    g.select_range(8, 0, 9, 1)
    app.win.open_dropped([str(png)])
    assert (8, 0, 9, 1) in [b[:4] for b in s.images]
    app.on_undo()
    assert (8, 0, 9, 1) not in [b[:4] for b in app.current_sheet.images]     # Ctrl+Z で戻せる


def test_drop_image_into_one_of_several_ranges(app, tmp_path):
    """Ctrl で離れた範囲を選んでいるときは、落とした所を含む範囲に入れる。"""
    png = tmp_path / "架空.png"
    png.write_bytes(_png())
    g = app.grid
    g.select_range(1, 1, 2, 2)
    g.add_range(5, 5, 6, 6)
    app.win.open_dropped([str(png)], cell=_root_xy(g, 1, 2))
    assert app.current_sheet.images == [(1, 1, 2, 2, 1)]


def test_drop_other_files(app, tmp_path, monkeypatch):
    """画像でなければ開く（1つだけ）。2つ以上・フォルダは開かずに知らせる。"""
    shown, opened = [], []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    monkeypatch.setattr(app.win, "open_path", opened.append)
    csv = tmp_path / "架空.csv"
    csv.write_text("a,b", encoding="utf-8")
    app.win.open_dropped([str(csv), str(csv)])
    app.win.open_dropped([str(tmp_path)])
    assert len(shown) == 2 and "1つだけ" in shown[0] and "開けません" in shown[1] and not opened
    app.win.open_dropped([str(csv)])
    assert opened == [csv]


def test_drop_refused_while_filtered(app, tmp_path, monkeypatch):
    png = tmp_path / "架空.png"
    png.write_bytes(_png())
    shown = []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    app.current_sheet.hidden = {3}
    app.win.open_dropped([str(png)])
    assert shown and "フィルタ" in shown[0] and not app.current_sheet.images
    app.current_sheet.hidden = set()
