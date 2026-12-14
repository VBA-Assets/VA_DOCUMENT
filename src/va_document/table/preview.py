"""テーブルのシートのプレビュー：今のシートのページを、表を分けた形に並べて出し、表の現在行と連動させる。PDF と、ページを並べる
canvas は、テキストと同じもの（..preview）を使う。pane.TablePane の部品（mixin）。
"""
import tkinter as tk

from .. import theme
from ..preview import _png


class PreviewMixin:
    def _init_preview(self):
        self._preview_images, self._preview_places, self._preview_pixels = {}, [], {}
        self._current_row_images = []
        self._preview_sheet = None      # 最後に並べたシート（替わったら、一番上から出す）

    @property
    def canvas(self):
        return self.win.canvas

    @property
    def _preview_layouts(self):
        """最後に組んだ、今のシートのページ（layout.SheetLayout の並び）。"""
        made = self.session.sheet.made
        return made.layouts if made is not None else []

    def draw_preview(self):
        """今のシートのページを、表を分けた形に並べて出す（横のページは右へ、縦のページは下へ）。横のページがすべて欄の幅に
        入り、1ページが欄の高さに入る大きさにする。下に続くときは、スクロールして見る。画像にするのは、見えているページだけ
        とする（ページの多い表でも重くならないように。VA Document の確認表示と同じ。2026-11-29 班長指示）。"""
        c = self.canvas
        c.delete("all")
        self._preview_images, self._preview_places, self._preview_pixels = {}, [], {}
        doc, lays, first = self.win._preview_doc, self._preview_layouts, self.session.page_first
        if doc is None or not lays or first + len(lays) > len(doc):
            return
        across = sorted({lay.col_range for lay in lays})
        down = sorted({lay.row_range for lay in lays})
        page_w, page_h = doc.size(first)
        cw, ch = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        pad = 10
        zoom = min((cw - pad * (len(across) + 1)) / (len(across) * page_w), (ch - 2 * pad) / page_h)
        zoom = max(zoom, 0.05)
        bottom = 0
        width, height = max(1, round(page_w * zoom)), max(1, round(page_h * zoom))
        total = len(across) * width + (len(across) - 1) * pad
        for k, lay in enumerate(lays):
            col, row = across.index(lay.col_range), down.index(lay.row_range)
            x0 = max(pad, (cw - total) // 2) + col * (width + pad)
            y0 = pad + row * (height + pad)
            c.create_rectangle(x0 - 1, y0 - 1, x0 + width, y0 + height, outline=theme.BORDER, fill=theme.FIELD_BG)
            self._preview_places.append((x0, y0, width, height, zoom, k))
            bottom = max(bottom, y0 + height + pad)
        c.configure(scrollregion=(0, 0, cw, max(ch, bottom)))
        if self.session.sheet is not self._preview_sheet:
            self._preview_sheet = self.session.sheet
            c.yview_moveto(0)
        # ページの番号は、文書全体での番号
        number = f"{first + 1}" if len(lays) == 1 else f"{first + 1}〜{first + len(lays)}"
        self.win.page_label.configure(text=f"{number} / {len(doc)}")
        self.render_visible_pages()

    def render_visible_pages(self, draw_row=True):
        """プレビューの、見えているページ（とその前後1ページ分の高さ）を画像にする。画像にしたページは、そのままにする。
        新しく画像にしたページがあれば、現在行の帯を描き直す（draw_row。帯はページの画像から切り出すため）。"""
        c, doc, places, first = self.canvas, self.win._preview_doc, self._preview_places, self.session.page_first
        if doc is None or not places:
            return
        height = c.winfo_height() if c.winfo_height() > 1 else self.winfo_screenheight()
        top = c.canvasy(0)
        rendered = False
        for x0, y0, w, h, zoom, k in places:
            if k in self._preview_images or first + k >= len(doc) or y0 + h < top - h or y0 > top + height + h:
                continue
            self._preview_pixels[k] = doc.render(first + k, zoom).image()
            self._preview_images[k] = tk.PhotoImage(data=_png(self._preview_pixels[k]))
            c.create_image(x0, y0, image=self._preview_images[k], anchor="nw")
            rendered = True
        if rendered and draw_row:
            self._draw_current_row()

    def _current_row_bands(self):
        """表のカーソルのある行を置いた所の [(ページ, 左, 上, 右, 下)]（ページの番号と、ポイント。ページの上から）。横に分けた
        ページのそれぞれと、各ページに繰り返す見出しの行にも付ける。字・罫線・コネクタのないシートでは付けない。
        帯の幅は、本文の左の余白から右の余白まで（表の現在行が行の全体に付くのと合わせる。2026-12-02 班長指摘）。"""
        lays = self._preview_layouts
        if not self.win.preview_shown() or not lays or not self.current_sheet.has_content():
            return []
        r = self.grid.cursor[0]
        bands = []
        for place in self._preview_places:
            k = place[5]
            if k >= len(lays):
                continue
            for part in lays[k].parts():
                (r1, r2), (c1, c2) = part.row_range, part.col_range
                if r1 <= r < r2 and c1 < c2:
                    s = part.sheet
                    band = (place, part.margins[2], part.y(s.row_y(r)), part.page_w - part.margins[3],
                            part.y(s.row_y(r + 1)))
                    if band not in bands:       # 横に繰り返す見出しの列の部分は、同じ帯になる
                        bands.append(band)
        return bands

    def _draw_current_row(self, scroll=False):
        """表のカーソルのある行を、プレビューでも薄い灰色の地にする（表の現在行と同じ色。VA Document のプレビューの現在行と
        同じ作り：ページの画像から行の帯を切り出し、灰色を掛け合わせた画像を上に重ねる。字・蛍光ペン・仮名化した語の色は、
        そのまま見える。2026-12-02 班長指示）。帯は本文の幅（左右の余白の間）とする。scroll なら、帯が1つも
        見えていないときに、最初の帯が上から3分の1の高さに来るように送る（VA Document と同じ）。"""
        from PIL import Image, ImageChops
        c = self.canvas
        c.delete("currow")
        self._current_row_images = []
        bands = self._current_row_bands()
        if not bands:
            return
        if scroll:
            view_top, view_h = c.canvasy(0), c.winfo_height()
            spans = [(y0 + top * zoom, y0 + bottom * zoom) for (_, y0, _, _, zoom, _), _, top, _, bottom in bands]
            if not any(a < view_top + view_h and b > view_top for a, b in spans):
                total = float(c.cget("scrollregion").split()[3] or 1)
                c.yview_moveto(max(0.0, (spans[0][0] - view_h / 3) / total))
                self.render_visible_pages(draw_row=False)
        for (x0, y0, _, _, zoom, k), left, top, right, bottom in bands:
            page = self._preview_pixels.get(k)
            if page is None:            # まだ画像にしていないページ（画像にしたときに描く）
                continue
            box = (max(0, round(left * zoom)), max(0, round(top * zoom)),
                   min(page.width, round(right * zoom)), min(page.height, max(round(top * zoom) + 1, round(bottom * zoom))))
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            band = page.crop(box)
            # 白は灰色に、字の黒は黒のままになる（掛け合わせ）
            image = tk.PhotoImage(data=_png(ImageChops.multiply(band, Image.new(band.mode, band.size, theme.CURRENT_LINE_BG))))
            self._current_row_images.append(image)
            c.create_image(x0 + box[0], y0 + box[1], image=image, anchor="nw", tags="currow")

    def on_preview_click(self, event):
        lays = self._preview_layouts
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        for x0, y0, w, h, zoom, k in self._preview_places:
            if k < len(lays) and x0 <= x < x0 + w and y0 <= y < y0 + h:
                cell = lays[k].cell_at((x - x0) / zoom, (y - y0) / zoom)
                if cell is not None:
                    self.grid.select(*cell)
                    self.grid.body.focus_set()
                return
