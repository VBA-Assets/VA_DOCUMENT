"""表の画面の描画（grid.Grid の部品。mixin）。

大きい表でも重くしない作り（2026-11-29 班長指示「カーソルの移動が遅い」）：
・選んだ範囲を変えるだけのときは、表は描き直さず、選択の枠・地、現在行の地と見出しの色だけを描き直す（redraw_selection）。
・字は、見えている行と、その上下 DRAW_MARGIN_ROWS 行だけを描き、送ったら、足りない行を足して、離れた行を消す。
・行・列の境目の画素（Grid._positions）と、画面の書体の字の幅（Grid._advance）は、覚えて使う。
・続きの字は、PDF の位置と RUN_TOLERANCE 画素より離れない間は、1つの部品にまとめて描く（_put_chars。1字ずつの部品だと、
  送るたびの描き直しが遅い）。
・図は、写真を出さず、セルの字の記号（[IMAGE 3]）のまま出す（VA Document のエディターと同じ。2026-12-13 班長指示。図そのものは
  プレビューで見る）。
"""
from .. import theme
from . import filtering, marks
from .cells import col_name
from .sheet_lines import THIN
from ..fonts import Measure, default_fonts
from .lines import LINE_STYLES, offset_path, segments
from ..pseudonym import TOKEN_RE
from .textlayout import ASCENT, CELL_PADDING, LINE_GAP, layout_text, text_lines, wrap_atoms

# 見た目の値（画面だけ。PDF には関係しない）
GRID_LINE = "#e1e1e1"           # セルの境目の薄い線（PDF には出ない）
HEAD_BG = "#f3f3f3"             # 見出しの地
HEAD_SELECTED_BG = "#dcdcdc"    # 選んだ範囲の見出しの地
SELECT_FILL = "#e8f1fb"         # 選んだ範囲の地
CHANGED_MARK = theme.ACCENT     # AI の回答で変わったセルの印（右上の三角）
RAW_MIN_SCALE = 0.55            # ［マークダウン］でセルに収まらない字は、この倍率まで小さくする
DRAW_MARGIN_ROWS = 20           # 字を描くのは、見えている行と、その上下この行数まで（大きい表でも重くならないように）
RUN_TOLERANCE = 1.0             # 字をまとめて描くとき、PDF の組み方の位置から離れてよい画素
IMAGE_FRAME = "#a0a0a0"         # 図の範囲の枠（2つ以上のセルにまたがるとき）


class TkMeasure:
    """字の幅を測る（textlayout.layout_text に渡す）。PDF と同じ書体の幅（ポイントの値を画素に読み替える）で測る。

    画面の書体（Tk）の幅で測ると、画素に丸めた分だけ広くなり、PDF では5字入るセルに、画面では4字しか入らないことがあった
    （折り返す位置が、画面と PDF で違った。2026-11-28 に見つけた）。画面の字は、この幅で決めた位置に置く。"""

    def __init__(self, grid):
        self.grid = grid
        self._widths = {}
        self._pdf = None

    def width(self, ch, size, bold=False):
        key = (ch, round(size * 4), bold)
        if key not in self._widths:
            try:
                if self._pdf is None:
                    self._pdf = Measure(default_fonts())
                self._widths[key] = self._pdf.width(ch, size, bold)
            except Exception:           # PDF の書体を読めないときは、画面の書体で測る
                self._widths[key] = self.grid.font(size, bold).measure(ch)
        return self._widths[key]


class _Placed:
    """［マークダウン］を出すときの、置いた1字（字・左端・上端・幅・字の何字目か）。"""
    __slots__ = ("ch", "x", "y", "w", "i")

    def __init__(self, ch, x, y, w, i):
        self.ch, self.x, self.y, self.w, self.i = ch, x, y, w, i


def _token_positions(text, registered):
    """字のうち、仮名化した語の記号（registered にあるもの）の字の位置（0 から）。地の色を付ける所。"""
    return {i for m in TOKEN_RE.finditer(text) if m.group(0) in registered for i in range(m.start(), m.end())}


class GridDraw:
    def redraw(self):
        """表の全体を描き直す（字・罫線・列の幅などを変えた後）。"""
        if self.sheet is None:
            return
        self._xs = self._ys = None
        self._by_row = {}
        for r, c in self.sheet.cells:
            self._by_row.setdefault(r, []).append(c)
        self._filter_area = filtering.area(self.sheet)
        self._update_scroll()
        self._draw_heads()
        self._draw_body()
        # 見出しの送りを、表と合わせ直す
        self._xview("moveto", self.body.xview()[0])
        self._yview("moveto", self.body.yview()[0])

    def redraw_selection(self):
        """選んだ範囲を変えた後に呼ぶ。表は描き直さず、選択の枠・地と、見出しの色だけを描き直す。"""
        if self.sheet is None:
            return
        if self._drawn_rows is None or self.connector != self._drawn_connector:
            self.redraw()               # コネクタは、選ぶと線の色が変わる
            return
        for axis, head in (("col", self.cols_head), ("row", self.rows_head)):
            new, old = self._selected_heads(axis), self._head_on[axis]
            items = self._head_items[axis]
            for k in old - new:
                head.itemconfigure(items[k], fill=HEAD_BG)
            for k in new - old:
                head.itemconfigure(items[k], fill=HEAD_SELECTED_BG)
            self._head_on[axis] = new
        self.body.delete("sel", "selfill", "curline")
        self._draw_selection()
        self._place_caret()         # IME の変換中の字が、今のセルに出るように
        self._place_editor()

    def _selected_heads(self, axis):
        """地の色を濃くする見出し（選んだ範囲にある列・行）。"""
        out = set()
        for r1, c1, r2, c2 in self.ranges():
            out.update(range(c1, c2 + 1) if axis == "col" else range(r1, r2 + 1))
        return out

    def _draw_heads(self):
        s = self.sheet
        ch, rh = self.cols_head, self.rows_head
        cols_on, rows_on = self._selected_heads("col"), self._selected_heads("row")
        self._head_on = {"col": cols_on, "row": rows_on}
        self._head_items = {"col": [], "row": []}
        ch.delete("all")
        rh.delete("all")
        for c in range(s.cols):
            x0, x1 = self.cx(c), self.cx(c + 1)
            fill = HEAD_SELECTED_BG if c in cols_on else HEAD_BG
            self._head_items["col"].append(ch.create_rectangle(x0, 0, x1, self.head_h, fill=fill, outline=theme.BORDER))
            ch.create_text((x0 + x1) / 2, self.head_h / 2, text=col_name(c), font=self.head_font, fill=theme.TEXT)
        for r in range(s.rows):
            y0, y1 = self.cy(r), self.cy(r + 1)
            fill = HEAD_SELECTED_BG if r in rows_on else HEAD_BG
            self._head_items["row"].append(rh.create_rectangle(0, y0, self.head_w, y1, fill=fill, outline=theme.BORDER))
            if y1 - y0 >= 8:
                rh.create_text(self.head_w / 2, (y0 + y1) / 2, text=str(r + 1), font=self.head_font,
                               fill=theme.ACCENT if s.hidden else theme.TEXT)
        # 各ページに繰り返す見出しの行・列には、番号の左・名前の上に青い帯を付ける
        bar = max(3, round(4 * self.scale))
        if s.title_rows:
            first, last = s.title_rows
            rh.create_rectangle(1, self.cy(first), 1 + bar, self.cy(min(last + 1, s.rows)), fill=theme.ACCENT,
                                outline="", tags="title")
        if s.title_cols:
            first, last = s.title_cols
            ch.create_rectangle(self.cx(first), 1, self.cx(min(last + 1, s.cols)), 1 + bar, fill=theme.ACCENT,
                                outline="", tags="title")

    def _draw_body(self):
        s, b = self.sheet, self.body
        b.delete("all")
        w, h = self.cx(s.cols), self.cy(s.rows)
        # セルの境目（PDF には出ない薄い線）
        for c in range(s.cols + 1):
            x = self.cx(c)
            b.create_line(x, 0, x, h, fill=GRID_LINE, tags="gridline")
        for r in range(s.rows + 1):
            y = self.cy(r)
            b.create_line(0, y, w, y, fill=GRID_LINE, tags="gridline")
        self._draw_image_frames()
        first, last = self._rows_to_draw()
        self._drawn_rows = (first, last)
        self._draw_rows(range(first, last + 1))
        self._draw_lines()
        self._draw_selection()
        b.tag_raise("filterbtn")

    def _draw_image_frames(self):
        """2つ以上のセルにまたがる図に、どこまでが図の範囲かが分かるように、灰色の細い枠を描く（図の記号は、セルの字として描く）。"""
        for r1, c1, r2, c2, _ in self.sheet.images:
            if (r1, c1) != (r2, c2):
                x0, y0, x1, y1 = self._range_px(r1, c1, r2, c2)
                self.body.create_rectangle(x0 + 2, y0 + 2, x1 - 2, y1 - 2, outline=IMAGE_FRAME, tags="image")

    def _room(self, r, c, text, box, lines, size):
        """字を置く箱。図の範囲が2つ以上の行にまたがるセルで、字が2行以上になるときは、1行目の位置を変えずに、範囲の下の端まで
        下へ広げる（「文字<改行>[IMAGE 1]{3行2列}」が、1つの行の高さに押し込まれて読めなくならないように）。"""
        last = self.sheet.text_end(r, c, text)[0]
        if lines < 2 or last == r:
            return box
        x0, y0, x1, y1 = box
        return x0, y0, x1, min(y1 + (lines - 1) * size * LINE_GAP, self.cell_px(last, c)[3])

    def _layout_cell(self, r, c, text, box, size, padding, wrap):
        """［書式付き］のセルの字を組む。図の記号（[IMAGE 1]）は、VA Document のエディターと同じく、字として出す（PDF には出ない）。
        記号の分だけ字が長くなって入らないときは、入るまで字を小さくする（PDF と同じ字の大きさでは、記号が切れて読めないため）。"""
        width_of = lambda g: self._advance(g.ch, g.size, g.bold)
        has_image = bool(marks.find_images(text))
        smallest = max(6.0, size * RAW_MIN_SCALE)
        cell = box
        while True:
            if has_image:
                body, width = marks.split_lead(text).body, max(cell[2] - cell[0] - 2 * padding, size)
                lines = len(text_lines(body, width, size, self._measure, wrap, images=True))
                box = self._room(r, c, text, cell, lines, size)
            glyphs = layout_text(text, box, size, padding, self._measure, wrap=wrap, images=True)
            shown = glyphs if wrap else self._clip(r, c, glyphs, width_of)
            if not has_image or size <= smallest or (
                    len(shown) == len(glyphs) and lines * size * LINE_GAP <= box[3] - box[1] + 1):
                return shown
            size = max(smallest, size * 0.9)

    def _visible_rows(self):
        """表に見えている (始めの行, 終わりの行)。画面に出る前は、画面の高さの分とする。"""
        height = self.body.winfo_height()
        if height <= 1:
            height = self.winfo_screenheight()
        top = max(self.body.canvasy(0), 0)
        return self.cell_at(0, top)[0], self.cell_at(0, top + height)[0]

    def _rows_to_draw(self):
        first, last = self._visible_rows()
        return max(0, first - DRAW_MARGIN_ROWS), min(self.sheet.rows - 1, last + DRAW_MARGIN_ROWS)

    def _draw_if_scrolled(self):
        """送って、字を描いていない行が見える所に来たら、足りない行の字を足し、離れた行の字を消す。"""
        if self.sheet is None or self._drawn_rows is None:
            return
        first, last = self._visible_rows()
        old_first, old_last = self._drawn_rows
        if old_first <= first and last <= old_last:
            return
        first, last = self._rows_to_draw()
        for r in range(old_first, old_last + 1):
            if not first <= r <= last:
                self.body.delete(f"row{r}")
        self._drawn_rows = (first, last)
        self._draw_rows(r for r in range(first, last + 1) if not old_first <= r <= old_last)
        self.body.tag_raise("line")         # 後から描いた字が、罫線・線と選択の枠の上に来ないようにする
        self.body.tag_raise("sel")
        self.body.tag_raise("filterbtn")

    def _draw_rows(self, rows):
        """rows の行の字を描く（行ごとのタグを付け、送ったときに行ごとに消せるようにする）。"""
        s = self.sheet
        size = self.cell_font_px()
        padding = CELL_PADDING * self.px_pt
        registered = {e.token for e in self.host.session.dictionary.entries.values()}
        draw = self._draw_raw if self.host.show_marks() else self._draw_formatted
        for r in rows:
            if r in s.hidden:
                continue
            self._row_tags = ("text", f"row{r}")
            if self._filter_area is not None and r == self._filter_area.head:
                self._draw_filter_buttons()
            for c in self._by_row.get(r, ()):
                text = s.cells.get((r, c))
                if text is None:
                    continue
                box = self.cell_px(r, c)
                draw(r, c, text, box, size, padding, registered, (r, c) in s.wrap)
                self._draw_changed_mark(r, c, box)

    def _draw_formatted(self, r, c, text, box, size, padding, registered, wrap):
        """［書式付き］を出しているとき：セルの字を、仕上がりの形（書式を当てた形）で描く。"""
        b = self.body
        glyphs = self._layout_cell(r, c, text, box, size, padding, wrap)
        tokens = _token_positions(marks.plain(text, images=True), registered)
        chars = []
        for g in glyphs:
            ascent, linespace = self._metrics(g.size, g.bold)
            x, top = g.x, g.y - ascent
            if g.index in tokens or g.highlight:
                b.create_rectangle(x, top, x + self._advance(g.ch, g.size, g.bold), top + linespace, outline="",
                                   fill=theme.HIGHLIGHT_BG if g.highlight else theme.REGISTERED_BG, tags=self._row_tags)
            chars.append((x, top, g.ch, g.size, g.bold, theme.ACCENT if g.image else theme.TEXT))
            if g.dots and not g.ch.isspace():
                rad = max(1.0, g.size * 0.07)
                cx, cy = x + self._advance(g.ch, g.size, g.bold) / 2, top - rad * 1.2
                b.create_oval(cx - rad, cy - rad, cx + rad, cy + rad, fill=theme.TEXT, outline="", tags=self._row_tags)
        self._put_chars(chars)

    def filter_button_box(self, c):
        """見出しの行の c 列の▼の箱（Canvas の画素）。セルの右下。"""
        x0, y0, x1, y1 = self.cell_px(self._filter_area.head, c)
        size = min(round(15 * self.scale), max(x1 - x0 - 2, 4), max(y1 - y0 - 2, 4))
        return x1 - size - 1, y1 - size - 1, x1 - 1, y1 - 1

    def _draw_filter_buttons(self):
        """見出しの行の▼（絞り込んでいる列は、青いじょうごの形）。画面だけのもので、PDF には出ない。"""
        b = self.body
        tags = (*self._row_tags, "filterbtn")
        for c in self._filter_area.cols:
            x0, y0, x1, y1 = self.filter_button_box(c)
            w, h = x1 - x0, y1 - y0
            filtered = c in self.sheet.filters
            b.create_rectangle(x0, y0, x1, y1, fill=theme.FIELD_BG, outline=theme.ACCENT if filtered else theme.BORDER,
                               tags=tags)
            if filtered:
                points = (.18, .22, .82, .22, .58, .52, .58, .82, .42, .70, .42, .52)
            else:
                points = (.22, .36, .78, .36, .50, .70)
            b.create_polygon(*(x0 + v * w if k % 2 == 0 else y0 + v * h for k, v in enumerate(points)),
                             fill=theme.ACCENT if filtered else theme.TEXT, outline="", tags=tags)

    def _draw_changed_mark(self, r, c, box):
        """AI の回答で変わったセルの、右上の青い三角。"""
        if (r, c) in self.changed_marks:
            x0, y0, x1, _ = box
            k = 7 * self.scale
            self.body.create_polygon(x1 - k, y0, x1, y0, x1, y0 + k, fill=CHANGED_MARK, outline="", tags=self._row_tags)

    def _clip(self, r, c, items, width_of):
        """折り返さないセルの字のうち、出してよい範囲（字のない隣のセルまで。sheet.Sheet.overflow_cols）に入るものだけを返す
        （PDF では範囲で切る。画面では、はみ出す字を描かない）。items は .x を持つ字の並び。"""
        if not items:
            return items
        left = min(g.x for g in items)
        right = max(g.x + width_of(g) for g in items)
        x0, _, x1, _ = self.cell_px(r, c)
        if left >= x0 - 0.5 and right <= x1 + 0.5:
            return items
        c1, c2 = self.sheet.overflow_cols(r, c, left / self.px_mm, right / self.px_mm)
        lo, hi = self.cx(c1) - 0.5, self.cx(c2 + 1) + 0.5
        return [g for g in items if g.x >= lo and g.x + width_of(g) <= hi]

    def _raw_lines(self, text, size, width):
        """記号付きの字を行に分ける（width が None なら、セルの中の改行だけで分ける）。行は [(幅, [(字, None, 何字目)], False)]。"""
        lines, i = [], 0
        for para in text.split("\n"):
            atoms = [(self._measure.width(ch, size), [(ch, None, i + k)], False) for k, ch in enumerate(para)]
            lines += wrap_atoms(atoms, width) if width else [atoms]
            i += len(para) + 1
        return lines

    def _raw_place(self, lines, box, size, padding):
        """行を、セルの左に寄せ、上下の中央に置く（配置の記号のないセルの、仕上がりと同じ位置。上下の既定を中央にした
        2026-12-15 から。それまでは上。2026-12-15 班長指摘「構文モードで表示中、テキストの位置が「上」になっている」）。
        セルに入りきらないときは、上の端から置く（仕上がりと同じ）。"""
        x0, y0, _, y1 = box
        ascent = self._metrics(size)[0]
        step = size * LINE_GAP
        top = y0 + max(y1 - y0 - step * len(lines), 0.0) / 2
        placed = []
        for k, line in enumerate(lines):
            y = top + step * k + (step - size) / 2 + size * ASCENT - ascent
            x = x0 + padding
            for w, chars, _ in line:
                ch, _, i = chars[0]
                placed.append(_Placed(ch, x, y, w, i))
                x += w
        return placed

    def _draw_raw(self, r, c, text, box, size, padding, registered, wrap):
        """［構文］を出しているとき：セルの字を記号付きのまま、左に寄せ、上下の中央に組み、記号の字を青く出す（VA Document のエディターと
        同じ色。2026-11-28 班長決定）。配置・太字などの書式は当てない（記号で読む）。仮名化した語の記号の地は薄い緑。

        字は、必ずセルの中に収める。記号の分だけ字が長くなるので、そのまま組むと、折り返した行が上下のセルに重なり、折り返さない
        字は途中で切れて読めなくなる（2026-11-29 班長指摘。金額のセルが上下の行に重なった）。いつもの組み方で収まらないときは、
        セルの幅で折り返し、収まるまで字を小さくする。いちばん小さくしても収まらないときは、入る行だけを出し、終わりに「…」を
        付ける。"""
        b = self.body
        cell = box
        x0, _, x1, _ = box
        fits = lambda lines, s: len(lines) * s * LINE_GAP <= box[3] - box[1] + 1
        lines = self._raw_lines(text, size, max(x1 - x0 - 2 * padding, size) if wrap else None)
        box = self._room(r, c, text, cell, len(lines), size)
        placed = self._raw_place(lines, box, size, padding)
        if not wrap:
            placed = self._clip(r, c, placed, lambda g: g.w)
        cut = False
        if not fits(lines, size) or len(placed) < sum(len(line) for line in lines):
            smallest = max(6.0, size * RAW_MIN_SCALE)
            while True:
                lines = self._raw_lines(text, size, max(x1 - x0 - 2 * padding, size))
                box = self._room(r, c, text, cell, len(lines), size)
                if fits(lines, size) or size <= smallest:
                    break
                size = max(smallest, size * 0.9)
            if not fits(lines, size):
                keep = max(1, int((box[3] - box[1] + 1) // (size * LINE_GAP)))
                cut, lines = len(lines) > keep, lines[:keep]
            placed = self._raw_place(lines, box, size, padding)
        mark_at = marks.mark_positions(text)
        if cut and placed:
            placed[-1].ch, placed[-1].i = "…", -1
            mark_at = mark_at | {-1}
        tokens = _token_positions(text, registered)
        linespace = self._metrics(size)[1]
        chars = []
        for g in placed:
            if g.i in tokens:
                b.create_rectangle(g.x, g.y, g.x + g.w, g.y + linespace, outline="", fill=theme.REGISTERED_BG,
                                   tags=self._row_tags)
            chars.append((g.x, g.y, g.ch, size, False, theme.ACCENT if g.i in mark_at else theme.TEXT))
        self._put_chars(chars)

    def _put_chars(self, chars):
        """(左, 上, 字, 大きさ, 太字, 色) の字を描く。同じ行・書体・色で、続けて描いた位置が PDF の組み方の位置と
        RUN_TOLERANCE 画素より離れない字は、1つの部品にまとめる。"""
        run = None              # [左, 上, 字の並び, 書体の鍵（大きさ, 太字, 色）, 次の字が来る位置]
        for x, top, ch, size, bold, color in chars:
            key = (round(size), bold, color)
            width = self._advance(ch, size, bold)
            if run and run[3] == key and abs(run[1] - top) < 0.5 and abs(run[4] - x) <= RUN_TOLERANCE:
                run[2].append(ch)
                run[4] += width
                continue
            if run:
                self._put_run(run)
            run = [x, top, [ch], key, x + width]
        if run:
            self._put_run(run)

    def _put_run(self, run):
        x, top, chars, (size, bold, color), _ = run
        self.body.create_text(x, top, text="".join(chars), anchor="nw", font=self.font(size, bold), fill=color,
                              tags=self._row_tags)

    def _line_px(self, points, kind, color=theme.TEXT, extra_width=0):
        b = self.body
        width, dash, double = LINE_STYLES.get(kind, LINE_STYLES["細線"])
        px = max(1, round(width * self.px_pt)) + extra_width
        opts = {"fill": color, "width": px, "capstyle": "butt", "joinstyle": "miter", "tags": "line"}
        if dash:
            opts["dash"] = (max(2, round(dash[0] * self.px_pt)), max(2, round(dash[1] * self.px_pt)))
        if double:
            d = max(1.5, 1.6 * self.px_pt / 2)
            for sign in (1, -1):
                pts = offset_path(points, d * sign)
                b.create_line(*[v for p in pts for v in p], **opts)
        else:
            b.create_line(*[v for p in points for v in p], **opts)

    def _draw_lines(self):
        s = self.sheet
        for r, c1, c2, kind in segments(s.hlines, True, s.rows, s.cols):
            y = self.cy(r)
            self._line_px([(self.cx(c1), y), (self.cx(c2), y)], kind)
        for col, r1, r2, kind in segments(s.vlines, False, s.rows, s.cols):
            x = self.cx(col)
            self._line_px([(x, self.cy(r1)), (x, self.cy(r2))], kind)
        for i, k in enumerate(s.connectors):
            pts = [(x * self.px_mm, y * self.px_mm) for x, y in s.connector_path(k)]
            selected = i == self.connector
            self._line_px(pts, k.kind, theme.ACCENT if selected else theme.TEXT, 2 if selected else 0)
            if k.cross:                 # 線の中央の×（PDF と同じく細線）
                for seg in s.connector_cross(k):
                    self._line_px([(x * self.px_mm, y * self.px_mm) for x, y in seg], THIN,
                                  theme.ACCENT if selected else theme.TEXT, 1 if selected else 0)
        for d in s.diagonals:           # 斜線（PDF と同じく細線）
            self._line_px([(x * self.px_mm, y * self.px_mm) for x, y in s.diagonal_path(d)], THIN)
        self._drawn_connector = self.connector

    def _range_px(self, r1, c1, r2, c2):
        x0, y0, _, _ = self.cell_px(r1, c1)
        _, _, x1, y1 = self.cell_px(r2, c2)
        return x0, y0, x1, y1

    def _draw_selection(self):
        """選んだ範囲の地（字の下）と枠（字の上）を描く。カーソルのある行の地は、表の幅いっぱいに薄い灰色にする（現在行の
        強調表示。VA Document のエディターと同じ色。プレビューも同じ行を灰色にする。preview._draw_current_row。2026-12-02
        班長指示）。いちばん下に置き、選んだ範囲の地・セルの境目の線・字の印の色が見えるようにする。"""
        b = self.body
        s = self.sheet
        if s.has_content():
            r = self.cursor[0]
            b.create_rectangle(0, self.cy(r), self.cx(s.cols), self.cy(r + 1), fill=theme.CURRENT_LINE_BG, outline="",
                               tags="curline")
        ranges = self.ranges()
        # 選んだ範囲の地（範囲を足していれば、1つのセルの範囲も塗る）。今のセル（字を打つと入るセル）は、Excel と同じく、
        # 塗らずに残して示す（それまでは内側に細い枠を描いていたが、そのセルだけ罫線の色が変わって見えた。2026-12-05 班長指摘）
        multi = len(ranges) > 1 or ranges[0][:2] != ranges[0][2:]
        for r1, c1, r2, c2 in ranges:
            if multi:
                b.create_rectangle(*self._range_px(r1, c1, r2, c2), fill=SELECT_FILL, outline="", tags="selfill")
        if multi and self.connector is None:
            b.create_rectangle(*self.cell_px(*self.cursor), outline="", tags="selfill",
                               fill=theme.CURRENT_LINE_BG if s.has_content() else theme.FIELD_BG)
        b.tag_lower("selfill")
        b.tag_lower("curline")
        if self.connector is not None:
            self._draw_cut()
            return
        for box in ranges[:-1]:             # Ctrl で足す前に選んでいた範囲は、細い枠
            b.create_rectangle(*self._range_px(*box), outline=theme.ACCENT, width=1, tags="sel")
        r1, c1, r2, c2 = self.selection()
        b.create_rectangle(*self._range_px(r1, c1, r2, c2), outline=theme.ACCENT, width=2, tags="sel")
        self._draw_cut()

    def _draw_cut(self):
        """切り取った範囲（貼り付けるまで）を、Excel と同じく破線の枠で示す。選んだ範囲の枠と重なっても破線に見えるよう、白の上に描く。"""
        if self.cut is not None and self.cut[0] is self.sheet:
            box = self._range_px(*self.cut[1])
            self.body.create_rectangle(*box, outline=theme.FIELD_BG, width=2, tags="sel")
            self.body.create_rectangle(*box, outline=theme.ACCENT, width=2, dash=(6, 4), tags="sel")
