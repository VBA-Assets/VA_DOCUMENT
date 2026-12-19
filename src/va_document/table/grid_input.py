"""表の画面のマウスとキーの操作（grid.Grid の部品。mixin）。"""
from .sheet import MAX_SIZE_MM, MIN_SIZE_MM

HIT = 5                         # 線・境目をつかめる近さ（画素。拡大率 100% のとき）


class GridInput:
    def _hit_filter_button(self, x, y):
        a = self._filter_area
        if a is None or a.head in self.sheet.hidden:
            return None
        for c in a.cols:
            x0, y0, x1, y1 = self.filter_button_box(c)
            if x0 <= x <= x1 and y0 <= y <= y1:
                return c
        return None

    # ======================================================================
    # マウス
    # ======================================================================

    def _hit_connector(self, x, y):
        s = self.sheet
        limit = HIT * self.scale
        best = None
        for i, k in enumerate(s.connectors):
            pts = [(px * self.px_mm, py * self.px_mm) for px, py in s.connector_path(k)]
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                d = _distance(x, y, ax, ay, bx, by)
                if d <= limit and (best is None or d < best[0]):
                    best = (d, i)
        return None if best is None else best[1]

    def set_pen(self, on):
        """蛍光ペンの状態にする（やめる）。その間は、マウスで選び終えるたびに、選んだ範囲の字に付ける（host.on_pen_stroke）。
        Shift・Ctrl で範囲を広げたり足したりはしない（前に付けた範囲に、もう一度効かせないため）。"""
        self.pen = on
        self.body.configure(cursor="pencil" if on else "")

    def _on_press(self, event, extend=False, add=False):
        self.body.focus_set()
        if self.pen:
            extend = add = False
        x, y = self._canvas_xy(event)
        if not extend and not add:
            col = self._hit_filter_button(x, y)
            if col is not None:
                self.commit_edit()
                self._drag = None
                self.host.on_filter_button(col)
                return
            hit = self._hit_connector(x, y)
            if hit is not None:
                self.commit_edit()
                self.sel.select_connector(hit)
                self.redraw_selection()
                self.host.selection_changed()
                return
        r, c = self.cell_at(x, y)
        if add:
            self.add_range(r, c, r, c)
        else:
            self.select(r, c, extend=extend)
        self._drag = "cells"

    def _on_drag(self, event):
        if self._drag != "cells":
            return
        x, y = self._canvas_xy(event)
        r, c = self.cell_at(x, y)
        if (r, c) != self.cursor:
            self.cursor = (r, c)
            self.redraw_selection()
            self.see(r, c)
            self.host.selection_changed()

    def _on_release(self, event):
        d, self._drag = self._drag, None
        if d == "cells" and self.pen:
            self.host.on_pen_stroke()

    def _on_right(self, event):
        x, y = self._canvas_xy(event)
        r, c = self.cell_at(x, y)
        if not self.sel.contains(r, c):
            self.select(r, c)
        self.host.show_cell_menu(event.x_root, event.y_root)

    # ---------- 見出し：選ぶ・幅と高さを変える ----------

    def _boundary(self, event, axis):
        """見出しの境目の上なら、その境目の左（上）の列（行）の番号。そうでなければ None。"""
        head = self.cols_head if axis == "col" else self.rows_head
        pos = head.canvasx(event.x) if axis == "col" else head.canvasy(event.y)
        count = self.sheet.cols if axis == "col" else self.sheet.rows
        edge = self.cx if axis == "col" else self.cy
        limit = HIT * self.scale
        for k in range(count):
            if axis == "row" and k in self.sheet.hidden:
                continue
            if abs(edge(k + 1) - pos) <= limit:
                return k
        return None

    def _head_index(self, event, axis):
        head = self.cols_head if axis == "col" else self.rows_head
        pos = head.canvasx(event.x) if axis == "col" else head.canvasy(event.y)
        r, c = self.cell_at(pos, 0) if axis == "col" else self.cell_at(0, pos)
        return c if axis == "col" else r

    def _whole_lines(self, axis, first, last):
        """first から last までの列（行）の全体の (始めのセル, 終わりのセル)。"""
        s = self.sheet
        if axis == "col":
            return (0, first), (s.rows - 1, last)
        return (first, 0), (last, s.cols - 1)

    def _head_motion(self, event, axis):
        head = self.cols_head if axis == "col" else self.rows_head
        cursor = ("sb_h_double_arrow" if axis == "col" else "sb_v_double_arrow") if self._boundary(event, axis) is not None else ""
        head.configure(cursor=cursor)

    def _resize_targets(self, axis, k):
        """境目の k 列（行）を操作するときに、一緒に変える列（行）。列の名前・行の番号で選んだ中なら、選んだすべて
        （Excel と同じ）。"""
        full = self.sel.full_lines(axis, self.sheet)
        targets = sorted(full) if k in full else [k]
        if axis == "row":
            targets = [t for t in targets if t not in self.sheet.hidden]
        return targets

    def _head_double(self, event, axis):
        """境目のダブルクリックは、幅（高さ）を字に合わせる（Excel と同じ。2026-11-29 班長指示）。境目でない所・Shift や Ctrl を
        押したときは、ふつうのクリックと同じ。"""
        k = self._boundary(event, axis)
        if k is None and self.pen:          # 蛍光ペンは、1回目のクリックで付けてある
            return
        if k is None or event.state & 0x5:
            self._head_press(event, axis, extend=bool(event.state & 0x1), add=bool(event.state & 0x4))
            return
        self.commit_edit()
        self._drag = None
        self.host.on_autofit(axis, self._resize_targets(axis, k))

    def _head_press(self, event, axis, extend=False, add=False):
        self.commit_edit()
        if self.pen:
            extend = add = False
        k = self._boundary(event, axis)
        if k is not None and not extend and not add:
            sizes = self.sheet.col_widths if axis == "col" else self.sheet.row_heights
            start = event.x if axis == "col" else event.y
            self._drag = ("resize", axis, k, start, list(sizes), self._resize_targets(axis, k))
            return
        index = self._head_index(event, axis)
        first = self.anchor[1 if axis == "col" else 0] if extend else index
        start, end = self._whole_lines(axis, first, index)
        if add:
            self.sel.add(start, end)
        else:
            if extend:
                self.anchor, self.cursor, self.connector = start, end, None
            else:
                self.sel.set(start, end)
        self._drag = ("select", axis)
        self._selected()

    def _head_drag(self, event, axis):
        d = self._drag
        if not d:
            return
        if d[0] == "resize":
            _, ax, k, start, original, targets = d
            pos = event.x if ax == "col" else event.y
            new = round(max(MIN_SIZE_MM, min(MAX_SIZE_MM, original[k] + (pos - start) / self.px_mm)), 1)
            sizes = self.sheet.col_widths if ax == "col" else self.sheet.row_heights
            for t in targets:
                sizes[t] = new
            self.redraw()
            return
        index = self._head_index(event, axis)
        s = self.sheet
        self.cursor = (s.rows - 1, index) if axis == "col" else (index, s.cols - 1)
        self.redraw_selection()

    def _head_release(self, event, axis):
        d, self._drag = self._drag, None
        if not d:
            return
        if d[0] == "resize":
            _, ax, k, _, original, _ = d
            sizes = self.sheet.col_widths if ax == "col" else self.sheet.row_heights
            new = list(sizes)
            sizes[:] = original
            if new != original:
                self.host.begin_change()
                sizes[:] = new
                self.host.changed()
                self.host.remember_line_size(ax, new[k])
            return
        self.host.selection_changed()
        if self.pen:
            self.host.on_pen_stroke()

    def _head_right(self, event, axis):
        index = self._head_index(event, axis)
        r1, c1, r2, c2 = self.selection()
        inside = c1 <= index <= c2 if axis == "col" else r1 <= index <= r2
        full = (r1, r2) == (0, self.sheet.rows - 1) if axis == "col" else (c1, c2) == (0, self.sheet.cols - 1)
        if not (inside and full) or self.areas:
            self.sel.set(*self._whole_lines(axis, index, index))
            self._selected()
        self.host.show_cell_menu(event.x_root, event.y_root, axis)

    # ======================================================================
    # キー
    # ======================================================================

    def jump(self, r, c, dr, dc):
        """Ctrl+矢印キーの行き先（Excel と同じ）。字の続いている中では、その続きの端まで。続きの端や空いたセルからは、次の
        字のあるセルまで。字のあるセルがなければ、表の端まで。"""
        s = self.sheet
        filled = lambda r, c: bool(s.cells.get((r, c)))

        def after(r, c):
            """次の見えているセル。表の端なら None。"""
            if dr:
                k = s.step_row(r, dr)
                return None if k == r else (k, c)
            return (r, c + dc) if 0 <= c + dc < s.cols else None

        step = after(r, c)
        if step is None:
            return r, c
        if filled(r, c) and filled(*step):
            while step is not None and filled(*step):
                r, c = step
                step = after(r, c)
            return r, c
        r, c = step
        while not filled(r, c) and after(r, c) is not None:
            r, c = after(r, c)
        return r, c

    def _on_key(self, event):
        if self.editor is not None:
            # 字を打って入力欄を開いたとき、IME で確定した字は、まとめて表に届く（最初の字で入力欄を開いても、残りの字は
            # 表に届く）。残りの字を入力欄に入れる（入れないと、最初の1字しか入らない。2026-11-28 班長の指摘）
            if _typed_char(event):
                self.cell_edit.insert_char(event.char)
                return "break"
            return None
        key, state = event.keysym, event.state
        shift = bool(state & 0x1)
        ctrl = bool(state & 0x4)
        r, c = self.cursor
        moves = {"Up": (-1, 0), "Down": (1, 0), "Left": (0, -1), "Right": (0, 1)}
        if key in moves:
            dr, dc = moves[key]
            if ctrl:
                target = self.jump(r, c, dr, dc)
            else:
                target = (self.sheet.step_row(r, dr) if dr else r), c + dc
            self.select(*target, extend=shift)
            return "break"
        if key in ("Return", "KP_Enter"):
            self.select(self.sheet.step_row(r, -1 if shift else 1), c)
            return "break"
        if key == "Tab":
            self.select(r, c + (-1 if shift else 1))
            return "break"
        if key == "ISO_Left_Tab":
            self.select(r, c - 1)
            return "break"
        if key == "Home":
            self.select(0 if ctrl else r, 0, extend=shift)
            return "break"
        if key in ("Prior", "Next"):
            rows = max(1, int(self.body.winfo_height() / max(self.cy(1), 1)) - 1)
            self.select(r + (-rows if key == "Prior" else rows), c, extend=shift)
            return "break"
        if key == "F2":
            self.begin_edit()
            return "break"
        if key == "Delete":
            self.host.on_delete()
            return "break"
        if key == "BackSpace":
            self.begin_edit("")
            return "break"
        if key == "Escape":
            if self.pen:
                self.host.set_pen(False)
                return "break"
            if self.cut is not None:            # 切り取りをやめる（Excel と同じ）
                self.cut = None
                self.redraw_selection()
                return "break"
            if self.areas or self.connector is not None:     # 足した範囲をやめ、今の範囲だけにする
                self.sel.single()
                self._selected()
            return "break"
        if ctrl or state & 0x20000:      # Ctrl・Alt のキーは、画面のショートカットに任せる
            return None
        if _typed_char(event):
            self.begin_edit(event.char)
            return "break"
        return None


def _typed_char(event):
    """打った字（セルに入れる字）か。Ctrl・Alt のキーと、Tab・Enter は除く。"""
    ch = event.char
    if not ch or event.state & 0x4 or event.state & 0x20000:
        return False
    return (ch.isprintable() or ord(ch) > 127) and ch not in "\t\r\n"


def _distance(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
    qx, qy = ax + t * dx, ay + t * dy
    return ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5
