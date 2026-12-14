"""印刷の色（2026-10-30 班長決定）：字だけのページは灰色、画像のあるページはカラーで送る。カラーのページは、上から
BAND_ROWS 行ずつに分けて送り、帯の間がすかないこと。Microsoft Print to PDF に印刷して確かめる（Windows だけ）。"""
import time

import pytest
from PIL import Image

import pdfcheck
from va_document import printing
from va_document.pdfpages import PdfPages

H = 841.9


def color_pdf():
    """1ページ目は字だけ、2ページ目は字と、帯の切れ目をまたぐ高さのカラーの画像（用紙の上から 100〜700pt）。"""
    from reportlab.lib.utils import ImageReader
    red = ImageReader(Image.new("RGB", (40, 200), (220, 40, 40)))

    def page(k, image=False):
        def draw(c):
            c.setFont("Helvetica", 12)
            c.drawString(72, H - 72, f"page {k}")
            if image:
                c.drawImage(red, 100, H - 700, width=200, height=600)
        return draw
    return pdfcheck.make_pdf(page(1), page(2, image=True), size=(595.3, H))


def test_page_is_color():
    with PdfPages(color_pdf()) as doc:
        assert not printing.page_is_color(doc, 0)
        assert printing.page_is_color(doc, 1)


@pytest.fixture
def quiet_faulthandler():
    """Microsoft Print to PDF のドライバーは、中で Windows の例外を起こして中で処理する（test_app.py と同じ）。"""
    import faulthandler
    was = faulthandler.is_enabled()
    faulthandler.disable()
    yield
    if was:
        faulthandler.enable()


def wait_for(out):
    """Microsoft Print to PDF が書き終えるのを待つ。"""
    for _ in range(50):
        if out.exists() and out.stat().st_size:
            break
        time.sleep(0.2)
    time.sleep(0.5)


@pytest.mark.skipif(not printing.available(), reason="印刷は Windows だけ")
@pytest.mark.parametrize("pages", [None, [1, 2], [2]])
def test_portrait_and_landscape_pages_in_one_job(tmp_path, quiet_faulthandler, pages):
    """縦と横のシートの混ざる文書は、1回の印刷の中で、ページごとに用紙の向きを切り替える（Ver500。設計書の8）。字は、どの
    ページでも同じ位置に、実際の大きさで出る。"""
    if "Microsoft Print to PDF" not in printing.printers():
        pytest.skip("Microsoft Print to PDF がない")
    from va_document import config
    from va_document.doctypes import LANDSCAPE, TABLE_SHEET, TEXT_SHEET
    from va_document.session import Session
    s = Session(config.AppConfig(vamd_folder=str(tmp_path)))
    s.put_text("# 縦の見出し\n本文")
    for at in (None, (30, 1)):                      # 横のテーブル（2枚目は、縦のテーブル）
        s.add_sheet(TABLE_SHEET)
        t = s.sheet.table
        if at is None:
            s.sheet.orientation = LANDSCAPE
        for r in range(4):
            for c in range(4):
                t.set_text(r, c, f"欄{r}{c}")
    s.sheets[1], s.sheets[2] = s.sheets[2], s.sheets[1]
    s.add_sheet(TEXT_SHEET)
    s.put_text("# 終わりの見出し\n本文")
    data = s.preview_pdf()
    with PdfPages(data) as doc:
        source = [doc.size(k) for k in range(len(doc))]
        wide = [w > h for w, h in source]
        assert wide == [False, False, True, False]
        ink = [_ink(doc, k) for k in range(len(doc))]
    out = tmp_path / "印刷.pdf"
    chosen = pages or list(range(len(source)))
    assert printing.print_pdf(data, "Microsoft Print to PDF", "向きの試験", pages=pages, output=str(out)) == len(chosen)
    wait_for(out)
    with PdfPages(out) as doc:
        assert len(doc) == len(chosen)
        for at, k in enumerate(chosen):
            w, h = doc.size(at)
            assert (w > h) == wide[k] and abs(w - source[k][0]) < 2 and abs(h - source[k][1]) < 2
            assert all(abs(a - b) <= 2 for a, b in zip(_ink(doc, at), ink[k])), (_ink(doc, at), ink[k])


def _ink(doc, k):
    """ページの、字・線のある範囲（ポイント）。"""
    pix = doc.render(k, 1, gray=True)
    im = Image.frombytes("L", (pix.width, pix.height), bytes(pix.data), "raw", "L", pix.stride)
    return im.point(lambda v: 255 if v < 160 else 0).getbbox()


@pytest.mark.skipif(not printing.available(), reason="印刷は Windows だけ")
def test_color_page_is_printed_in_color_without_gaps(tmp_path, quiet_faulthandler):
    if "Microsoft Print to PDF" not in printing.printers():
        pytest.skip("Microsoft Print to PDF がない")
    out = tmp_path / "印刷.pdf"
    assert printing.print_pdf(color_pdf(), "Microsoft Print to PDF", "色の試験", output=str(out)) == 2
    wait_for(out)
    assert pdfcheck.page_count(out) == 2
    gray = pdfcheck.render(out, 0, dpi=72).convert("RGB")
    assert all(len(set(gray.getpixel((x, y)))) == 1 for x in range(0, gray.width, 7) for y in range(0, gray.height, 7))
    # 2ページ目の画像は赤いまま。画像の上から下まで（帯の切れ目をまたいで）、白い行がない
    pix = pdfcheck.render(out, 1, dpi=150).convert("RGB")
    z = 150 / 72
    x = round(200 * z)
    reds = [pix.getpixel((x, y)) for y in range(round(105 * z), round(695 * z))]
    assert all(r > 150 and g < 120 and b < 120 for r, g, b in reds), [c for c in reds if c[0] <= 150 or c[1] >= 120][:3]
    # 送った解像度（600 dpi）でも、帯の切れ目（BAND_ROWS 行ごと）の前後に、白い行がない
    z = 600 / 72
    fine = pdfcheck.render(out, 1, dpi=600).convert("RGB")
    cut_rows = [r for r in range(printing.BAND_ROWS, round(700 * z), printing.BAND_ROWS) if r > round(100 * z)]
    assert cut_rows
    for r in cut_rows:
        for y in range(max(0, r - 3), min(fine.height, r + 3)):
            cr, cg, cb = fine.getpixel((round(200 * z), y))
            assert cr > 150 and cg < 120, (r, y, (cr, cg, cb))
