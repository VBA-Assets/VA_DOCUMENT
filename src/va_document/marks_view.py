"""エディターの表示の切り替え［構文］［書式付き］（エディターの上の段の右端。2026-11-30 班長指示。VA Table と同じ考え方）。

記号をいつも出すと、行頭の記号（## ・->2 ・:-: など）の分だけ段落の左端がばらばらになり、出来上がりの印象が PDF と違って
見える。そこで、［書式付き］のときは、エディターの記号を隠し、書式を当てて出す（メモ帳の［構文］［書式付き］の切り替えと
同じ考え方。この PC の設定に覚える。既定は［書式付き］）。［構文］は、記号をすべて出す。
はじめはリボンの「表示」の組の［マークダウン］のチェックだったが、2026-12-06 班長指示で、メモ帳にならった2つの切り替えにし、
エディターだけに効く操作なので、エディターの上（［パスをコピー］と同じ段）に移した。チェックの「マークダウン」の名前は、
入れたときに記号を出すのか、書式を当てるのかが読み分けにくかった。以下の［マークダウン］を外したときは［書式付き］と読む。

・隠す記号：見出し（#）・箇条書き（- ）・段落番号（1. ）・配置（:=: :-: --: ）・->N と、その前後の字下げの空白、字を囲む
  記号（** == * と均等割付の [ ]{N}）。表の | と区切りの行、改ページ・目次・画像の行、[HEADER] [FOOTER] は、
  隠さない（行の働きそのものを示す記号なので）。表のセル・ヘッダー・フッターの中の字を囲む記号は隠す。仮名化の記号
  （〔人名Ａ〕など）は、AI に渡る形を見せるため、いつも出す。
・当てる書式：中央・右は行の配置、それ以外は、PDF と同じ左の位置（layout.Typesetter.indents。字数をエディターの字の幅に
  直す）。画像と表の行も、記号は出したまま、PDF で画像・表を置く所（左端・中央・右）に置く（2026-12-06 班長指摘）。
  太字・蛍光ペン・傍点は、これまでどおり印の色や形で示す。
・見出し・箇条書き・段落番号の番号（「第１」「１」「・」など。組むときに付くもので、エディターの字にはない）は、行の左を
  空けた所に、灰色の字の小さな部品を重ねて出す。エディターの字には何も足さないので、字の位置の数え方は変わらない
  （字の間に絵を差し込むと、行と字の位置で場所を決めている所が 65 か所ほどずれるため、この形にした。2026-11-30）。
・カーソルのある行も、記号を隠したまま編集する（2026-12-19 班長決定。それまでは、カーソルの行だけ記号を出していた。隠した
  記号を壊さずに編集する仕組みは formatted_edit.py）。->N・{N} の字数は、［構文］に切り替えて数字を直す（同日 班長決定）。
・字そのもの（コピー・保存・構文ファイル・検索）は変えない。隠すのは見た目だけである。

左の位置と番号は、プレビューを組んだとき（session.layout_map）のものを使う（打っている間は、少し遅れて合う）。隠す範囲と
太字などの色は、字が変わるたびに、変わった行だけを合わせる（_follow_edits）。
メインの画面（app.MainWindow）の部品（mixin。editor_ops.EditorMixin が混ぜる）。外から呼ぶのは、組み直したときの
_apply_marks_view（app.refresh）、字が変わった・カーソルが動いたときの _sync_marks_view（current_line）、字を囲む
ボタンの前の _trim_hidden_selection（editor_ops）と、self.formatted（FormattedEdit。貼り付け・選択範囲・Enter）である。
"""
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass, field

from . import config, theme
from .doctypes import TITLE_CENTER
from .document import (BODY, BULLET, CENTER, HEADING, HEADING_MARK_RE, LIST_MARK_RE, NUMBER, RIGHT, TABLE, TITLE, has_inline_marks,
                       image_mark, inline_mark_spans, is_image_draft, is_line_mark, is_table_line, lead_len, move_wraps_after_marks, parse,
                       split_inline_full, split_lead_marks)
from .formatted_edit import Ch, FormattedEdit

HIDDEN_TAG = "view_hidden"          # 隠す記号（elide）
CENTER_TAG, RIGHT_TAG = "view_center", "view_right"
_MARGIN_TAG = "view_margin_{}_{}"   # 左の余白（1行目, 2行目から。画素）
_RMARGIN_TAG = "view_rmargin_{}"    # 右揃えの行の右の余白（--: ->N。画素）
_TEXT_KINDS = (BODY, HEADING, BULLET, NUMBER)


@dataclass
class LineView:
    """1つの行（段落）の、記号を隠したときの見せ方。"""
    text: str                       # 行の字（変わっていないかを確かめるため）
    hidden: list = field(default_factory=list)  # 隠す範囲 [(始め, 終わり)]（行の何字目か）
    tags: list = field(default_factory=list)    # 行の全体に付ける印（配置・左の余白）
    start: int = 0                  # 本文の1字目（隠した記号の後ろ）の、行の何字目か
    number: str = ""                # 左に出す番号
    number_gap: int = 0             # 番号の左端から本文の1字目までの幅（画素）


def _inline_marks(line, start=0):
    """行の start 字目から後ろの、字を囲む記号（** == * [ ]{N}）の範囲。"""
    if not has_inline_marks(line):
        return []
    return [(a, b) for a, b in inline_mark_spans(line)[0] if a >= start]


def read_line(line, lead=0):
    """行の lead 字目から後ろの、見える字（formatted_edit.Ch）の並び。画像の行の記号（[IMAGE 1]{16}）は、
    隠さないので、すべて見える字とする（均等割付と同じ形なので、2026-12-31 までは [ と ]{16} を隠した記号と読み、幅の数字を
    直せなかった。同日 班長指摘）。"""
    if not has_inline_marks(line) or is_image_draft(line):
        return [Ch(c, frozenset(), k) for k, c in enumerate(line) if k >= lead]
    r = split_inline_full(line)
    group = {k: ("[", i, n) for i, (a, b, n) in enumerate(r.distribute) for k in range(a, b)}
    styles = (("**", r.bold), ("==", r.highlight), ("*", r.dots))
    return [Ch(c, frozenset([w for w, at in styles if k in at] + ([group[k]] if k in group else [])), r.cols[k])
            for k, c in enumerate(r.plain) if r.cols[k] >= lead]


def _list_mark(lead):
    """行頭の記号 lead の終わりの、見出し・箇条書き・段落番号の記号の始まり（なければ None）。"""
    rest = split_lead_marks(lead).rest
    body = rest.lstrip(" 　")
    m = HEADING_MARK_RE.fullmatch(body) or LIST_MARK_RE.fullmatch(body)
    return len(lead) - len(body) if m else None


class _EditorHost:
    """テキストの入力欄の、記号の読み方（formatted_edit.FormattedEdit の host）。w は MainWindow。"""

    def __init__(self, w):
        self.w = w

    def formatted(self):
        return not self.w.marks_shown()

    def sync(self):
        self.w._follow_edits()

    def lead(self, n, line):
        v = self.w._views.get(n)
        if v is None or not v.start or (0, v.start) not in v.hidden:
            return 0
        return lead_len(move_wraps_after_marks(line))

    whole = False
    norm = staticmethod(move_wraps_after_marks)
    read = staticmethod(read_line)

    def unlead(self, lead):
        """外すのは、見出し・箇条書き・段落番号、字下げの空白（1つずつ）、->N、配置の順。"""
        at = _list_mark(lead)
        if at is not None:
            return lead[:at]
        p = split_lead_marks(lead)
        if p.rest:
            return lead[:-1]
        return (p._replace(left="") if p.left else p._replace(align="")).join()

    def next_lead(self, lead):
        """次の行に続けるのは、箇条書き・段落番号だけ（見出しの次の行は本文にする）。"""
        at = _list_mark(lead)
        return lead if at is not None and LIST_MARK_RE.fullmatch(lead[at:]) else ""

    def empty_lead(self, lead):
        at = _list_mark(lead)
        return None if at is None else lead[:at]


class MarksViewMixin:
    """エディターの［構文］［書式付き］（MainWindow に混ぜて使う）。"""

    def _init_marks_view(self):
        """self.text を作った直後に呼ぶ（蛍光ペンの状態〔highlight_pen._init_pen〕の後）。"""
        t = self.text
        t.tag_configure(HIDDEN_TAG, elide=True)
        t.tag_configure(CENTER_TAG, justify="center")
        t.tag_configure(RIGHT_TAG, justify="right")
        self._views = {}            # 行の番号（1 から）→ LineView
        self._view_lines = []       # 見せ方を求めたときの行の字（_sync_marks_view）
        self.formatted = FormattedEdit(t, _EditorHost(self))     # 記号を隠したままの編集
        t.bind("<Key>", self.formatted.on_key, add="+")
        for seq, cut in (("<<Copy>>", False), ("<<Cut>>", True)):
            t.bind(seq, lambda e, cut=cut: self._on_formatted_copy(cut))
        self._margin_tags = set()
        self._number_labels = []    # 番号の部品（使い回す）
        t.bind("<Configure>", lambda e: self._place_numbers(), add="+")

    def marks_shown(self):
        return bool(self.cfg.show_marks)

    def on_toggle_marks(self):
        """［構文］（marks_var が True）なら記号を出し、［書式付き］（False）なら隠す（この PC の設定に覚える）。"""
        self.cfg.show_marks = bool(self.marks_var.get())
        config.save(self.cfg)
        if self.table_active():
            self.table_pane.grid.redraw()
            if self.table_pane.grid.cell_edit is not None:
                self.table_pane.grid.cell_edit.settle()
        else:
            self._apply_marks_view()
        self.focus_editor()

    # ---------- 見せ方を求める ----------

    def _compute_views(self, laid=True):
        """すべての行の見せ方 {行の番号: LineView}。laid が偽なら、左の位置と番号を求めない（打っている間）。"""
        self._full_px = tkfont.Font(self, font=theme.editor_font(self)).measure("あ")
        lines = self.raw_text().split("\n")
        dt = self.session.doc_type
        geometry, ts = self._layout_geometry() if laid else ({}, None)
        views = {}
        for p in parse(lines, dt):
            n = p.src_line
            if n < 0:
                continue
            if p.image or p.kind in _TEXT_KINDS and is_image_draft(lines[n]):   # 数字を直している途中も、記号を隠さない
                views[n + 1] = self._image_view(p, lines[n], geometry.get(n + 1), ts)
                continue
            if p.kind == TABLE:
                # 表の行は、字を囲む記号だけを隠す（表の | と区切りの行〔|===|〕は、行の働きを示すので出したまま）。
                # 表のすべての行（区切りの行も）を、PDF で表を置く左端に置く（layout_blocks.table_left。それまでは左端の
                # ままで、レベル2の本文の中の表も行の頭に出ていた。2026-12-06 班長指摘）
                laid = geometry.get(n + 1)
                tags = []
                if laid is not None and ts is not None:
                    left = round(ts.table_left(laid[0]) / ts.pitch * self._char_px())
                    if left > 0:
                        tags.append(self._margin_tag(left, left))
                for k in range(n, p.src_end + 1):
                    hidden = [] if k == n + 1 else _inline_marks(lines[k])
                    if hidden or tags:
                        views[k + 1] = LineView(lines[k], hidden=hidden, tags=list(tags))
                continue
            elif p.area:
                # ヘッダー・フッターの行も、字を囲む記号だけを隠す（行頭の [HEADER] [FOOTER] は出したまま）
                rows = [n]
            elif p.kind in _TEXT_KINDS:
                views[n + 1] = self._text_view(p, lines[n], dt, geometry.get(n + 1), ts)
                continue
            else:
                continue
            # 表のセル・ヘッダー・フッターの == などが、［マークダウン］を外しても出ていた（2026-11-30 班長指摘「蛍光ペンの
            # マークダウンが、記号のチェックを外しても表示されている」）
            start = p.src_col if p.area else 0
            for k in rows:
                hidden = _inline_marks(lines[k], start)
                if hidden:
                    views[k + 1] = LineView(lines[k], hidden=hidden, start=start)
        return views

    def _text_view(self, p, line, dt, laid, ts):
        """本文・見出し・箇条書き・段落番号の行の見せ方。laid は組んだ (段落, 行の並び)（組んでいなければ None）。"""
        start = p.source_col(0) if p.text else len(line)
        v = LineView(line, start=start)
        if start > 0:
            v.hidden.append((0, start))         # 行頭の記号と字下げの空白
        v.hidden += _inline_marks(line, start)
        if p.align == CENTER or (p.align == TITLE and dt.title_align == TITLE_CENTER):
            v.tags.append(CENTER_TAG)
        elif p.align == RIGHT:
            v.tags.append(RIGHT_TAG)
            if laid is not None and ts is not None:
                self._add_right_margin(v, ts.indents(laid[0])[2], ts)
        elif laid is not None and ts is not None:
            self._set_margin_and_number(v, *laid, ts)
        return v

    def _add_right_margin(self, v, right, ts):
        """右揃えの行の右インデント（--: ->N。ポイント）を、エディターの右の余白にする（2026-12-07）。"""
        px = round(right / ts.pitch * self._char_px())
        if px > 0:
            name = _RMARGIN_TAG.format(px)
            if name not in self._margin_tags:
                self.text.tag_configure(name, rmargin=px)
                self._margin_tags.add(name)
            v.tags.append(name)

    def _image_view(self, p, line, laid, ts):
        """画像の行（[IMAGE 1]{30}）の見せ方。記号は隠さず（行の働きそのものを示すので）、PDF で画像を置く所に合わせて
        置く：中央・表題は中央、右は右、それ以外は、画像を置ける範囲の左端（その段落の本文の左インデント。->N があれば
        その字数。layout_blocks.image_left）。それまでは左端のままで、レベル2の本文の中の画像も行の頭に出ていた
        （2026-12-06 班長指摘）。"""
        v = LineView(line)
        if p.align in (CENTER, TITLE):
            v.tags.append(CENTER_TAG)
        elif p.align == RIGHT:
            v.tags.append(RIGHT_TAG)
            if laid is not None and ts is not None:
                self._add_right_margin(v, ts.image_right(laid[0]), ts)
        elif laid is not None and ts is not None:
            left = round(ts.image_left(laid[0]) / ts.pitch * self._char_px())
            if left > 0:
                v.tags.append(self._margin_tag(left, left))
        return v

    def _set_margin_and_number(self, v, laid, laid_lines, ts):
        """組んだ段落 laid の左の位置と番号を、v の左の余白と番号にする（字数をエディターの全角1字の幅に直す）。"""
        full = self._char_px()

        def px(pt):
            return round(pt / ts.pitch * full)
        left, first, _ = ts.indents(laid)
        # 1行目の番号と本文の1字目の位置は、組んだ字の位置による（番号の字は、箇条書きの「・」のように、
        # 1行目のインデントとずれた所に置かれることがある）
        glyphs = laid_lines[0].glyphs if laid_lines else []
        number_x = [g.x for g in glyphs if g.is_number]
        body = [g.x for g in glyphs if not g.is_number]
        first_x = number_x[0] if number_x else left + first
        body_x = body[0] if body else first_x
        if laid.number.strip():
            if not body:
                body_x = first_x + sum(ts.advance(c) for c in laid.number)
            v.number = laid.number.rstrip(" 　")
            v.number_gap = px(body_x) - px(first_x)
        v.tags.append(self._margin_tag(px(body_x), px(left)))

    def _char_px(self):
        """エディターの全角1字の幅（画素）。_compute_views の初めに1回だけ測る（行ごとに測ると、長い文書で1秒近くかかった）。"""
        return self._full_px

    def _layout_geometry(self):
        """プレビューを組んだときの、エディターの行（1 から）→ (段落, 組んだ行の並び)。組んでいなければ空。"""
        m = self.session.layout_map
        if m is None:
            return {}, None
        out = {}
        for k, (orig, _) in enumerate(m.origins):
            pi = m.para_of_line.get(k)
            if pi is not None and m.paras[pi].src_line == k:
                out[orig + 1] = (m.paras[pi], m.lines_of_para.get(pi, []))
        return out, m.ts

    def _margin_tag(self, first, rest):
        name = _MARGIN_TAG.format(first, rest)
        if name not in self._margin_tags:
            # 左の余白は、いつも入力欄の地の色にする（指定しないと、Tk は行の最初の字の地の色で塗り、段落の先頭の仮名化した
            # 語の色が左端まで伸びていた。2026-12-31 班長指摘）。現在行の灰色が勝つよう、現在行の印より下に置く
            self.text.tag_configure(name, lmargin1=first, lmargin2=rest, lmargincolor=theme.FIELD_BG)
            self.text.tag_lower(name)
            self._margin_tags.add(name)
        return name

    # ---------- 当てる・外す ----------

    def _apply_marks_view(self):
        """すべての行の見せ方を求め直して当てる（文章を組み直したとき・［マークダウン］を切り替えたとき）。"""
        t = self.text
        for tag in (HIDDEN_TAG, CENTER_TAG, RIGHT_TAG, *self._margin_tags):
            t.tag_remove(tag, "1.0", "end")
        self._views = {} if self.marks_shown() else self._compute_views()
        self._view_lines = self.raw_text().split("\n")
        for n, v in self._views.items():
            self._show_view(n, v)
        if not self.marks_shown():
            self.formatted.tidy_caret()
        self._place_numbers()

    def _show_view(self, n, v):
        t = self.text
        for a, b in v.hidden:
            t.tag_add(HIDDEN_TAG, f"{n}.{a}", f"{n}.{b}")
        for tag in v.tags:
            t.tag_add(tag, f"{n}.0", f"{n}.0 +1line")

    def _sync_marks_view(self):
        """字が変わった・カーソルが動いたとき：隠す範囲を今の字に合わせ、カーソルを見える字の際に置き、番号を置き直す。"""
        if not self.marks_shown() and not self.table_active():
            self._follow_edits()
            self.formatted.tidy_caret()
        self._place_numbers()

    def _follow_edits(self):
        """見せ方を求めた後に字が変わっていれば、変わった行だけを合わせる（左の位置・番号は、組み直したときに合う）。"""
        lines = self.raw_text().split("\n")
        old = self._view_lines
        if lines == old or self.marks_shown():
            return
        head = 0
        while head < min(len(lines), len(old)) and lines[head] == old[head]:
            head += 1
        tail = 0
        while tail < min(len(lines), len(old)) - head and lines[-1 - tail] == old[-1 - tail]:
            tail += 1
        self._view_lines = lines
        changed = range(head + 1, len(lines) - tail + 1)        # 変わった行の番号（1 から）
        if len(lines) == len(old) and len(changed) == 1:
            n = head + 1
            view = self._same_lead_view(n, old[head], lines[head])
            if view is not None:
                self._views[n] = view
                self._redraw_line(n)
                return
        shift = len(lines) - len(old)
        moved = {n if n <= head else n + shift: v for n, v in self._views.items() if n <= head or n > len(old) - tail}
        before = {n: self._views[n] for n in self._views if head < n <= len(old) - tail}
        views = self._compute_views(laid=False)
        self._views = {}
        for n in range(1, len(lines) + 1):
            new, kept = views.get(n), moved.get(n)
            if n in changed:
                if new is not None:
                    # 左の位置・番号は、前の同じ所の行のものを使う（新しい行は、すぐ上の行と行頭の記号が同じなら、その位置）
                    like = before.get(n) or self._views.get(n - 1)
                    same_lead = like is not None and like.text[:lead_len(like.text)] == lines[n - 1][:lead_len(lines[n - 1])]
                    new.tags = list(like.tags) if same_lead else []
                    new.number, new.number_gap = (like.number, like.number_gap) if same_lead and n in before else ("", 0)
                    self._views[n] = new
                self._redraw_line(n)
            elif (new.hidden if new else []) != (kept.hidden if kept else []):
                # 字は変わっていないが、見出しとして読むかどうかが変わった行（右揃えの行を入れたときなど）
                if new is not None:
                    self._views[n] = new
                self._redraw_line(n)
            elif kept is not None:
                self._views[n] = kept

    def _same_lead_view(self, n, old, new):
        """1行の中だけが変わり、行頭の記号が同じときの、新しい見せ方（文書の全体を読み直さずに済ませる）。決められなければ
        None。"""
        v = self._views.get(n)
        if v is None or (0, v.start) not in v.hidden and v.start:
            return None
        a, b = move_wraps_after_marks(old), move_wraps_after_marks(new)
        lead = lead_len(a)
        if (a != old or b != new or lead_len(b) != lead or a[:lead] != b[:lead] or not a[lead:].strip() or not b[lead:].strip()
                or any(is_table_line(s) or is_line_mark(s) or image_mark(s) or s.startswith("[") for s in (a, b))):
            return None
        start = v.start
        if start:
            chars = read_line(new, lead)
            start = chars[0].col if chars else len(new)
        hidden = ([(0, start)] if start else []) + _inline_marks(new, start)
        return LineView(new, hidden, v.tags, start, v.number, v.number_gap)

    def _redraw_line(self, n):
        """n 行目の、隠す範囲・左の位置・太字などの印を付け直す。"""
        t = self.text
        line = t.get(f"{n}.0", f"{n}.end")
        for tag in (HIDDEN_TAG, CENTER_TAG, RIGHT_TAG, *self._margin_tags, "bold", "highlight", "dots"):
            t.tag_remove(tag, f"{n}.0", f"{n}.0 +1line")
        if has_inline_marks(line):
            for tag, spans in zip(("bold", "highlight", "dots"), inline_mark_spans(line)[1:]):
                for a, b in spans:
                    t.tag_add(tag, f"{n}.{a}", f"{n}.{b}")
        v = self._views.get(n)
        if v is not None:
            self._show_view(n, v)

    def _on_formatted_copy(self, cut):
        """［書式付き］の Ctrl+C・Ctrl+X：選んだ所の書式の記号を、対にそろえてコピーする。［構文］では、Tk のもとの働き。"""
        if self.marks_shown():
            return None
        self._follow_edits()
        copied = self.formatted.copied()
        if copied:
            self.clipboard_clear()
            self.clipboard_append(copied)
            if cut:
                self.formatted.forget()
                self.formatted.delete_selection()
        return "break"

    def _trim_hidden_selection(self):
        """何行かにまたがって選んだとき、最初の行・最後の行で選んだ字が、隠した記号だけなら、その行を選んだ範囲から外す
        （次の行の頭の隠した == の際まで選ぶと、見えない記号だけを選んだ行ができ、そこに記号が重なっていた。2026-11-30）。
        字を囲むボタン（太字・傍点・蛍光ペン）の前に呼ぶ。見える字を選んだ行は変えない（行の全体を選んだときの働きを
        変えないため）。"""
        t = self.text
        if not self._views or not t.tag_ranges("sel"):
            return
        a, b = t.index("sel.first"), t.index("sel.last")

        def visible(x, y):
            return t.compare(x, "<", y) and (t.count(x, y, "displaychars") or (0,))[0] > 0
        while t.compare(a, "<", b) and t.compare(f"{a} lineend", "<", b) and not visible(a, f"{a} lineend"):
            a = t.index(f"{a} lineend +1c")
        # 終わりが行の頭にあるときは、その行の字を選んでいないので、そのままにする（行の頭へ戻しても動かず、
        # 回り続けていた。2026-11-30）
        while t.compare(f"{b} linestart", ">", a) and t.compare(f"{b} linestart", "<", b) \
                and not visible(f"{b} linestart", b):
            b = t.index(f"{b} linestart")
        if (a, b) != (t.index("sel.first"), t.index("sel.last")):
            t.tag_remove("sel", "1.0", "end")
            t.tag_add("sel", a, b)

    # ---------- 番号 ----------

    def _place_numbers(self):
        """見えている行の番号を、本文の1字目の左に重ねる。置いた所が変わらなければ、
        置き直さない。"""
        used = 0
        if self._views and not self.marks_shown():
            for n, v, x, y in self._number_places():
                label = self._number_label(used)
                used += 1
                place = (x, y, v.number, n, v.start)
                if label.va_place != place:
                    label.configure(text=v.number, font=theme.editor_font(self))
                    label.place(x=x, y=y)
                    label.va_place = place
        for label in self._number_labels[used:]:
            if label.va_place is not None:
                label.place_forget()
                label.va_place = None

    def _number_places(self):
        """見えている行のうち、番号を出す行の (行, LineView, x, y)（place の位置）。"""
        t = self.text
        ascent = tkfont.Font(self, font=theme.editor_font(self)).metrics("ascent")
        # place の位置は、エディターの枠と内側の余白（padx・pady）の内側から数える（bbox は窓の左上から）
        edge = int(t.cget("bd")) + int(t.cget("highlightthickness"))
        ix, iy = edge + int(t.cget("padx")), edge + int(t.cget("pady"))
        top = int(t.index("@0,0").split(".")[0])
        bottom = int(t.index(f"@0,{t.winfo_height()}").split(".")[0])
        for n in range(top, bottom + 1):
            v = self._views.get(n)
            if v is None or not v.number:
                continue
            box, info = t.bbox(f"{n}.{v.start}"), t.dlineinfo(f"{n}.{v.start}")
            if box is None or info is None:
                continue
            # 番号の字の基準線を、本文の字の基準線にそろえる（行の上の間隔があるので、字の箱の上端ではそろわない）
            yield n, v, box[0] - v.number_gap - ix, info[1] + info[4] - ascent - iy

    def _number_label(self, k):
        while len(self._number_labels) <= k:
            label = tk.Label(self.text, font=theme.editor_font(self), fg=theme.NOTE, bg=self.text.cget("background"),
                             bd=0, padx=0, pady=0, highlightthickness=0, cursor="xterm")
            label.va_place = None   # 置いた所 (x, y, 番号, 行, 本文の1字目)
            # 番号を押したら、その段落の頭にカーソルを置く（番号は字ではないので、選べない）
            label.bind("<Button-1>", lambda e, w=label: self._on_number_click(w))
            self._number_labels.append(label)
        return self._number_labels[k]

    def _on_number_click(self, label):
        if label.va_place is None:
            return "break"
        _, _, _, n, start = label.va_place
        self.text.mark_set("insert", f"{n}.{start}")
        self.text.tag_remove("sel", "1.0", "end")
        self.text.focus_set()
        self._schedule_current_line()
        return "break"
