"""表の操作（元に戻す・セルの字・見出し・表題・列の幅と行の高さ・行と列の挿入と削除・折り返し）。
書式は format_ops.py、コピーと貼り付けは copy_ops.py、フィルタは filter_ops.py、罫線・斜線・コネクタは line_ops.py、図は image_ops.py。

メインの画面（app.MainWindow）の部品（mixin）。表を変える操作は、すべて begin_change（Ctrl+Z の記録）→ 変える → changed の順にする。
"""
import copy
from tkinter import messagebox

from . import APP_NAME, filtering, fit, marks
from .sheet import MAX_SIZE_MM, MIN_SIZE_MM
from .cells import col_name
from .dialogs import AreaDialog
from .fields import format_number, parse_number
from .layout import page_plan

UNDO_LIMIT = 100        # Ctrl+Z で戻せる回数


class TableMixin:

    # ======================================================================
    # 元に戻す・やり直す（今のシートの表と、仮名化した語を、まとめて戻す。記録はシートごと。pane.TablePane.show）
    # ======================================================================

    def _snapshot(self, others=False):
        """今のシートの表・仮名化した語・選んでいる所の写し。others なら、ほかのシートの字の写しも足す（session.capture_sheets。
        仮名化の画面の［変更］で、ほかのシートの代わりの字も置き換えるため。Ver510）。"""
        g = self.grid
        snap = copy.deepcopy(self.current_sheet), copy.deepcopy(self.session.dictionary), (g.anchor, g.cursor)
        return snap + (self.session.capture_sheets(),) if others else snap

    def begin_change(self, others=False):
        """表を変える前に呼ぶ（今の形を Ctrl+Z の記録に入れる）。切り取って貼り付けていない範囲は、やめる（Excel と同じ）。
        others は _snapshot と同じ。"""
        self.grid.cut = None
        self._undo.append(self._snapshot(others))
        del self._undo[:-UNDO_LIMIT]
        self._redo.clear()
        self._fit_from = self._undo[-1][0]      # 変えた後に、行の高さを確かめる行を、この形と比べて決める

    def drop_change(self):
        """begin_change の後、何も変えなかったときに呼ぶ（Ctrl+Z の記録から外す）。"""
        self._undo.pop()
        self._fit_from = None

    def _fit_changed(self):
        """変えた字・折り返し・列の幅・字の大きさに合わせて、字が入らない行の高さを広げる（2026-11-29 班長指示）。begin_change の
        後に1回だけ働く（元に戻す・行の高さを利用者が変えたときは、広げ直さない）。広げた行の数を返す。"""
        before, self._fit_from = self._fit_from, None
        if before is None:
            return 0
        s = self.current_sheet
        return fit.fit_rows(s, s.rows_to_fit(before), self.session.dictionary)

    def changed(self, status=None):
        """表を変えた後に呼ぶ（行の高さを合わせ、画面・プレビュー・題を新しくする）。"""
        grown = self._fit_changed()
        if grown:
            status = (status or "") + f"字が入るように、行の高さを {grown} 行広げました。"
        if filtering.drop_unreachable(self.current_sheet):
            status = (status or "") + "▼がなくなったので、フィルタを解除しました。"
        self.grid.redraw()
        self.font_size_box.set(format_number(self.current_sheet.font_size))       # 字の大きさは、シートごと
        self.win._update_title()
        self._show_cell_info()
        self.win.refresh(delay=True)
        if status:
            self.status.configure(text=status)

    def _restore(self, snap):
        sheet, dictionary, (anchor, cursor) = snap[:3]
        self._fit_from = None
        # フィルタは画面だけのものなので、元に戻さず、今のままにする。フィルタの字は、戻した後の記号の付け方に直す（仮名化を
        # 元に戻すと、記号の字のままでは、どの行にも合わなくなるため）
        convert = self.session.converter(dictionary)
        sheet.filters = {c: {convert(v) if v else v for v in allowed}
                         for c, allowed in self.current_sheet.filters.items()}
        sheet.hidden = set()
        if sheet.filters:
            filtering.apply(sheet)
        # 仮名化・解除を戻したときは、ほかのシートの同じ語・同じ記号も合わせる（session.replace_dictionary）
        self.session.replace_dictionary(copy.deepcopy(dictionary))
        if len(snap) > 3:                   # 仮名化の画面の［変更］：ほかのシートは、写しに戻す
            self.session.put_back_sheets(snap[3])
        self.session.sheet.table = sheet
        self.grid.set_sheet(sheet)
        clamp = lambda p: (min(p[0], sheet.rows - 1), min(p[1], sheet.cols - 1))
        self.grid.sel.set(clamp(anchor), clamp(cursor))
        self.win._refresh_dictionary()
        self.changed()

    def on_undo(self):
        self.grid.commit_edit()
        if not self._undo:
            return
        self._redo.append(self._snapshot(len(self._undo[-1]) > 3))
        self._restore(self._undo.pop())
        self.status.configure(text="元に戻しました。")

    def on_redo(self):
        self.grid.commit_edit()
        if not self._redo:
            return
        self._undo.append(self._snapshot(len(self._redo[-1]) > 3))
        self._restore(self._redo.pop())
        self.status.configure(text="やり直しました。")

    @property
    def current_sheet(self):
        """今のシートの表（sheet.Sheet）。"""
        return self.session.sheet.table

    # ======================================================================
    # セルの字
    # ======================================================================

    def set_cell_text(self, r, c, text):
        """セルの字を入れる（仮名化した語は記号にする）。"""
        text = self.session.dictionary.pseudonymize(text)
        if not marks.split_lead(text).body:         # 配置の記号だけで、字がない
            text = ""
        if text == self.current_sheet.text(r, c):
            self.grid.redraw()
            return
        self.begin_change()
        self.current_sheet.set_text(r, c, text)
        self.grid.changed_marks.discard((r, c))
        self.changed()

    def on_delete(self):
        """Delete：選んだコネクタを消す。コネクタを選んでいなければ、選んだセルの字と、選んだ範囲にかかる図を消す（罫線は残す。
        図は、Excel の［セルに配置］の図と同じく、字と一緒に消す。2026-12-06 班長決定）。"""
        g, s = self.grid, self.current_sheet
        if g.connector is not None:
            self.begin_change()
            del s.connectors[g.connector]
            g.sel.single()
            self.changed("線を削除しました。")
            return
        cells = [k for k in g.selected_cells() if s.text(*k)]
        pictures = s.images_in(g.ranges())
        if not cells and not pictures:
            return
        self.begin_change()
        for k in cells:
            s.set_text(*k, "")
        s.remove_images(g.ranges())
        self.changed("図を削除しました（Ctrl+Z で元に戻せます）。" if pictures else None)

    # ---------- 各ページに繰り返す見出し（右クリックのメニュー。2026-11-29 班長指示） ----------

    def is_title_lines(self, axis):
        """選んでいる行（列）が、すべて、各ページに繰り返す見出しに入っているか。"""
        span = getattr(self.current_sheet, "title_rows" if axis == "row" else "title_cols")
        lines = self.selected_lines(axis)
        return span is not None and bool(lines) and span[0] <= lines[0] and lines[-1] <= span[1]

    def on_title_lines(self, axis):
        """［この行（列）を各ページの見出しにする］：選んだ行（列）の始めから終わりまでを、見出しにする。すでに見出しの行（列）
        で選ぶと、行（列）の見出しをやめる（見出しは、行・列それぞれ、続いた1か所。Excel の「印刷タイトル」と同じ）。"""
        self.grid.commit_edit()
        s = self.current_sheet
        word, side, box = ("行", "上", "縦") if axis == "row" else ("列", "左", "横")
        attr = "title_rows" if axis == "row" else "title_cols"
        lines = self.selected_lines(axis)
        new = None if self.is_title_lines(axis) else (lines[0], lines[-1])
        if new == getattr(s, attr):
            return
        self.begin_change()
        self._fit_from = None       # 見出しを決めても、セルの字の入り方は変わらない
        setattr(s, attr, new)
        if axis == "row":
            filtering.clear(s)      # ▼の付く行が変わるので、絞り込みはやめる
        if new is None:
            self.changed(f"{word}の見出しの繰り返しをやめました。")
        else:
            plan = page_plan(s, self.settings)
            pages = len(plan[7] if axis == "row" else plan[6])
            message = (f"{_spans(word, list(range(new[0], new[1] + 1)))}を、各ページの見出しにしました"
                       f"（次のページからも、{side}に繰り返して出します）。")
            if pages == 1:
                message += f"今は{box}が1ページなので、繰り返しは出ません（レイアウトの［{box}］でページ数を増やすと出ます）。"
            if axis == "row" and filtering.area(s) is not None:
                message += "見出しの行の▼で、並べ替えとフィルタができます。"
            self.changed(message)
        self.grid.body.focus_set()

    # ---------- 表題・ヘッダー・フッター ----------

    def on_title(self):
        """［表題］：今のシートの表の上に置く表題を決める（表のセルではなく、ヘッダー・フッターと同じようにシートごとに決める。
        2026-11-29 班長指示）。配置は文書の種類で決まるので、画面では選ばない。"""
        self.grid.commit_edit()
        s = self.current_sheet
        note = ("このシートの最初のページの、表の上に1行で出します。配置は、レイアウトの「文書の種類」で決まります。\n"
                "太字（**語**）などの記号も使えます。消すときは、空にして［OK］を押してください。")
        result = AreaDialog(self, "表題", s.title, None, note,
                            self.register_in_dialog if self.ai_shown() else None).result
        if result is None:
            return
        new = self.session.dictionary.pseudonymize(marks.split_lead(result[0]).body.strip())
        if new == s.title:
            return
        self.begin_change()
        self._fit_from = None       # 表題を変えても、セルの字の入り方は変わらない
        s.title = new
        self.changed(f"表題を{'変えました（表の上に出ます。プレビューで確かめてください）' if new else '消しました'}。")

    def on_area(self, part):
        """［ヘッダー］［フッター］：今のシートのページの上・下の余白に出す字を決める。"""
        self.grid.commit_edit()
        s = self.current_sheet
        lead = marks.split_lead(getattr(s, part))
        title, where = (("ヘッダー", "上の余白の、右上のページ番号の行の1行下") if part == "header"
                        else ("フッター", "下の余白の、中下・右下のページ番号の行の1行上"))
        note = (f"このシートのページの{where}に出します（「別紙」などに使います）。\n"
                "太字（**語**）などの記号も使えます。消すときは、空にして［OK］を押してください。")
        result = AreaDialog(self, title, lead.body, lead.align if lead.align in (marks.CENTER, marks.RIGHT) else "",
                            note, self.register_in_dialog if self.ai_shown() else None).result
        if result is None:
            return
        text, align = result
        new = self.session.dictionary.pseudonymize(marks.join_lead(marks.Lead(align=align, body=text)) if text else "")
        if new == getattr(s, part):
            return
        self.begin_change()
        setattr(s, part, new)
        self.changed(f"{title}を{'変えました' if new else '消しました'}。")

    # ---------- 列の幅・行の高さ・行と列 ----------

    def selected_lines(self, axis):
        """選んでいる範囲（Ctrl で足した範囲も）の列（axis="col"）・行（"row"）の番号（小さい順）。"""
        return self.grid.sel.lines(axis, self.current_sheet)

    def on_size_box(self, axis):
        """［列の幅］［行の高さ］の欄で Enter：選んでいるすべての列の幅（行の高さ）を、欄の値（mm）にする。"""
        box = self.col_width_box if axis == "col" else self.row_height_box
        what = "列の幅" if axis == "col" else "行の高さ"
        s = self.current_sheet
        sizes = s.col_widths if axis == "col" else s.row_heights
        v = parse_number(box.get(), "mm")
        if v is None or not MIN_SIZE_MM <= v <= MAX_SIZE_MM:
            messagebox.showinfo(APP_NAME, f"{what}は、{format_number(MIN_SIZE_MM)}〜{format_number(MAX_SIZE_MM)} の数字（mm）で入れてください。",
                                parent=self)
            self._sync_size_boxes()
            return "break"
        self.set_line_size(axis, round(v, 1))
        return "break"

    def set_line_size(self, axis, v):
        """選んでいるすべての列の幅（行の高さ）を v mm にする。"""
        s = self.current_sheet
        sizes = s.col_widths if axis == "col" else s.row_heights
        self.grid.commit_edit()
        lines = self.selected_lines(axis)
        if any(sizes[k] != v for k in lines):
            self.begin_change()
            for k in lines:
                sizes[k] = v
            self.changed(f"{_size_label(axis, lines)}を {format_number(v)} mm にしました。")
        self._sync_size_boxes()
        self.grid.body.focus_set()
        self.remember_line_size(axis, v)

    def remember_line_size(self, axis, v):
        """列の幅（行の高さ）を v mm にしたことを、F4 で繰り返せるように覚える（境目のドラッグでも、grid_input から呼ぶ）。"""
        self.win.remember(f"{'列の幅' if axis == 'col' else '行の高さ'} {format_number(v)} mm", self.set_line_size, axis, v)

    def on_autofit(self, axis, lines=None):
        """列の名前・行の番号の境目のダブルクリック：列の幅（行の高さ）を字に合わせる（Excel と同じ。2026-11-29 班長指示）。
        lines がなければ、選んでいる列（行）を合わせる（F4 で繰り返すとき）。"""
        self.grid.commit_edit()
        lines = self.selected_lines(axis) if lines is None else lines
        self.win.remember(f"{'列の幅' if axis == 'col' else '行の高さ'}を字に合わせる", self.on_autofit, axis)
        s = self.current_sheet
        sizes = s.col_widths if axis == "col" else s.row_heights
        new = fit.autofit_sizes(s, axis, lines, self.session.dictionary)
        what = _size_label(axis, lines)
        if not new:
            self.status.configure(text=f"{what}は、変えるところがありません。")
            return
        self.begin_change()
        for k, v in new.items():
            sizes[k] = v
        self.changed(f"{what}を字に合わせました。")
        self._sync_size_boxes()

    def single_range(self, what):
        """Ctrl で離れた範囲を足しているときは、使えないことを知らせて False を返す（Excel と同じ）。"""
        if len(self.grid.ranges()) == 1:
            return True
        messagebox.showinfo(APP_NAME, f"離れた範囲を選んでいるときは、{what}できません。\n"
                            "1つの範囲を選んでから、もう一度お試しください。", parent=self)
        return False

    def on_insert(self, axis, after=False):
        """［行を挿入］［列を挿入］：選んだ行（列）の数だけ、その前に入れる。after なら［下に行を追加］［右に列を追加］：後ろに入れ、
        高さ（幅）は、選んだいちばん下の行（右の列）にならう（表のいちばん下・右にも足せるように。2026-12-19）。どちらも、入れた
        行（列）を選んだ状態になる。"""
        self.grid.commit_edit()
        if self.filtered_refuse("行や列を挿入") or not self.single_range("挿入"):
            return
        s = self.current_sheet
        r1, c1, r2, c2 = self.grid.selection()
        self.begin_change()
        self._fit_from = None       # 行・列の挿入と削除では、字の入り方は変わらない
        first, last, insert = (r1, r2, s.insert_rows) if axis == "row" else (c1, c2, s.insert_cols)
        n = insert(last + 1, last - first + 1, like=last) if after else insert(first, last - first + 1)
        if not n:
            self._undo.pop()
            messagebox.showinfo(APP_NAME, "これ以上、増やせません。", parent=self)
            return
        name = "行" if axis == "row" else "列"
        if after:
            side = "下" if axis == "row" else "右"
            new = (r2 + 1, c1, r2 + n, c2) if axis == "row" else (r1, c2 + 1, r2, c2 + n)
            self.grid.sel.set(new[:2], new[2:])
            self.changed(f"{side}に{name}を {n} つ追加しました。")
            self.grid.see(*(new[2:] if axis == "col" else (new[2], new[1])))
            self.win.remember(f"{side}に{name}を追加", self.on_insert, axis, after=True)
            return
        self.changed(f"{name}を {n} つ挿入しました。")
        self.win.remember(f"{name}を挿入", self.on_insert, axis)

    def on_delete_lines(self, axis):
        self.grid.commit_edit()
        if self.filtered_refuse("行や列を削除") or not self.single_range("削除"):
            return
        s = self.current_sheet
        r1, c1, r2, c2 = self.grid.selection()
        self.begin_change()
        self._fit_from = None       # 行・列の挿入と削除では、字の入り方は変わらない
        n = s.delete_rows(r1, r2 - r1 + 1) if axis == "row" else s.delete_cols(c1, c2 - c1 + 1)
        if not n:
            self._undo.pop()
            return
        g = self.grid
        g.sel.set((min(r1, s.rows - 1), min(c1, s.cols - 1)))
        self.changed(f"{'行' if axis == 'row' else '列'}を {n} つ削除しました（Ctrl+Z で元に戻せます）。")
        self.win.remember(f"{'行' if axis == 'row' else '列'}を削除", self.on_delete_lines, axis)

    # ---------- 文字列の折り返し ----------

    def on_text_wrap(self):
        """［文字列を折り返す］：選んだセル（Ctrl で足した範囲も）を、チェックに合わせて、折り返す・折り返さないにする（Excel と
        同じ。2026-11-28 班長指示）。字のないセルにも当てる（後から打つ字に効く）。"""
        self.grid.commit_edit()
        s = self.current_sheet
        on = bool(self.wrap_var.get())
        cells = set(self.grid.selected_cells())
        new = (s.wrap | cells) if on else (s.wrap - cells)
        if new != s.wrap:
            self.begin_change()
            s.wrap = new
            self.changed("字を折り返すようにしました。" if on else "字を折り返さないようにしました。")
        self.grid.body.focus_set()
        self.win.remember("文字列を折り返す" if on else "文字列を折り返すの解除", self._repeat_choice, self.wrap_var, on,
                          self.on_text_wrap)

    @staticmethod
    def _repeat_choice(box, value, command):
        """F4 で、リボンの欄・チェック box を直前の値に戻してから、その処理を行う。"""
        box.set(value)
        command()


def _size_label(axis, lines):
    """幅・高さを変えた列・行の名前（"B〜D 列の幅"、"2 行目の高さ"）。"""
    return f"{_spans('列', lines)}の幅" if axis == "col" else f"{_spans('行', lines)}の高さ"


def _spans(name, indices):
    """列・行の番号の並び（小さい順）を、続いている所ごとにまとめた名前にする（"B〜D・F 列"、"2・4〜5 行目"）。"""
    label = col_name if name == "列" else (lambda k: str(k + 1))
    runs = []
    for k in indices:
        if runs and k == runs[-1][1] + 1:
            runs[-1][1] = k
        else:
            runs.append([k, k])
    text = "・".join(label(a) if a == b else f"{label(a)}〜{label(b)}" for a, b in runs)
    return f"{text} 列" if name == "列" else f"{text} 行目"
