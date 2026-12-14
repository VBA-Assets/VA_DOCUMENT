"""図（写真など）を PDF に入れる（pdfwriter.py から分けた。2026-12-06 班長指示〔検討_図の挿入.md〕。作りは
VA Document の pdfwriter.py の画像と同じ〔pypdf だけで入れ・取り出す〕）。

・図は、ページの字・罫線の下に敷く（図の範囲のほかのセルの字・罫線は、図に重なる。2026-12-06 班長決定。図の記号のあるセルの字は、
  図の上下左右に置くので重ならない。2026-12-13 班長指示）。reportlab で描いたページの中身の前に、図を描く
  命令を足す（insert_images）。
・図のデータは、画像の辞書に番号の目印 /VAMDImage を1つ入れて PDF の中に持つ（構文ファイルには、番号と大きさだけを書く）。
  開き直すときは、この番号で、セルの字の [IMAGE 1] の記号と結び直す（pdffile.read_images）。
・図のデータがない番号は、プレビューだけ、範囲に灰色の枠と対角線を描く（draw_missing。字は描かない。突き合わせを乱さないため）。
"""
from . import marks
from .sheet import fit_picture
from ..pdffile import num

MISSING_COLOR = (0.6, 0.6, 0.6)  # データのない図の枠（プレビューだけ）


def placements(lay, images):
    """ページに置く図の [(番号, 図の (左, 上, 右, 下), 切る範囲 (左, 上, 右, 下) か None)]（ポイント。ページの上から）。
    複数ページのシートでは、図の範囲のうち、そのページ（と繰り返す見出しの部分）に入る所だけを出す（コネクタと同じく、
    部分の範囲で切る）。"""
    s, out = lay.sheet, []
    for d in s.images:
        pic = images.get(d[4])
        for part in lay.parts():
            (r1, r2), (c1, c2) = part.row_range, part.col_range
            if not (d[0] < r2 and r1 <= d[2] and d[1] < c2 and c1 <= d[3]):
                continue
            box = lay.pictures.get(d[:2]) or s.range_box(*d[:4])       # 字の上下左右の残り（textlayout.arrange）
            if pic:
                box = fit_picture(box, *pic.size, slack=marks.slack(s.text(*d[:2])))     # 図も、セルの配置に従う
            out.append((d[4], (part.x(box[0]), part.y(box[1]), part.x(box[2]), part.y(box[3])), part.region))
    return out


def _clip_ops(clip, page_h):
    if clip is None:
        return ""
    x0, y0, x1, y1 = clip
    return f"{num(x0)} {num(page_h - y1)} {num(x1 - x0)} {num(y1 - y0)} re W n "


def draw_missing(c, lay, missing):
    """図のデータがない番号の範囲に、灰色の枠と対角線を描く（プレビューだけ。字は描かない：PDF の字の並びに入れず、
    突き合わせ〔recover.py〕を乱さないため）。"""
    items = [(box, clip) for n, box, clip in placements(lay, {}) if n in missing]
    for (x0, y0, x1, y1), clip in items:
        c.saveState()
        if clip:
            p = c.beginPath()
            p.rect(clip[0], lay.page_h - clip[3], clip[2] - clip[0], clip[3] - clip[1])
            c.clipPath(p, stroke=0, fill=0)
        c.setStrokeColorRGB(*MISSING_COLOR)
        c.setLineWidth(0.5)
        c.setDash([])
        y0, y1 = lay.page_h - y0, lay.page_h - y1
        c.rect(x0, y1, x1 - x0, y0 - y1, stroke=1, fill=0)
        c.line(x0, y0, x1, y1)
        c.line(x0, y1, x1, y0)
        c.restoreState()


def insert_images(pages, layouts, store):
    """図を所定の位置に、ページの字・罫線の下に入れる（store は pdffile.ImageStore）。複数ページで繰り返す見出しの中の図などは、
    同じ図を1つだけ入れて、どこからも使う。"""
    for page, lay in zip(pages, layouts):
        items = []
        for n, (x0, y0, x1, y1), clip in placements(lay, store.images):
            ref = store.ref(n)
            if ref is not None:
                items.append((ref, x0, lay.page_h - y1, x1 - x0, y1 - y0, _clip_ops(clip, lay.page_h)))
        store.put(page, items, under=True)
