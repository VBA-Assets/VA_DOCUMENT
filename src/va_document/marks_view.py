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
・カーソルのある行（段落）だけは、記号を出し、番号を出さない（隠した記号の前後でカーソルが迷ったり、見えない記号を
  消したりしないため）。蛍光ペンの状態の間は、カーソルの行も隠す（字を直していないので）。どの行の記号を出すかは
  _line_to_reveal の1か所で決める。
・字そのもの（コピー・保存・構文ファイル・検索）は変えない。隠すのは見た目だけである。

左の位置と番号は、プレビューを組んだとき（session.layout_map）のものを使う（打っている間は、少し遅れて合う）。
メインの画面（app.MainWindow）の部品（mixin。editor_ops.EditorMixin が混ぜる）。外から呼ぶのは、組み直したときの
_apply_marks_view（app.refresh）、カーソルが動いたときの _sync_marks_view（current_line・highlight_pen）、字を囲む
ボタンの前の _trim_hidden_selection（editor_ops）である。
"""
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass, field

from . import config, theme
from .doctypes import TITLE_CENTER
from .document import (BODY, BULLET, CENTER, HEADING, NUMBER, RIGHT, TABLE, TITLE, has_inline_marks, inline_mark_spans,
                       parse)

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
        self._revealed = None       # 記号を出している行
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
        else:
            self._apply_marks_view()
        self.focus_editor()

    # ---------- 見せ方を求める ----------

    def _compute_views(self):
        """すべての行の見せ方 {行の番号: LineView}。"""
        lines = self.raw_text().split("\n")
        dt = self.session.doc_type
        geometry, ts = self._layout_geometry()
        views = {}
        for p in parse(lines, dt):
            n = p.src_line
            if n < 0:
                continue
            if p.image:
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
        """エディターの全角1字の幅（画素）。"""
        return tkfont.Font(self, font=theme.editor_font(self)).measure("あ")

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
            self.text.tag_configure(name, lmargin1=first, lmargin2=rest)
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
        self._revealed = self._line_to_reveal()
        if self._revealed:
            self._reveal(self._revealed)
        self._place_numbers()

    def _line_to_reveal(self):
        """記号を出す行：カーソルの行。蛍光ペンの状態では、どの行も出さない（字を直していないので。付けた直後に、
        カーソルの残った行の == が出てしまっていた。2026-11-30 班長指摘）。"""
        if self.pen_on:
            return None
        return int(self.text.index("insert").split(".")[0])

    def _show_view(self, n, v):
        t = self.text
        for a, b in v.hidden:
            t.tag_add(HIDDEN_TAG, f"{n}.{a}", f"{n}.{b}")
        for tag in v.tags:
            t.tag_add(tag, f"{n}.0", f"{n}.0 +1line")

    def _reveal(self, n):
        """行 n の、隠した記号だけを出す（配置と左の位置はそのままにし、行が左右に跳ばないようにする）。"""
        self.text.tag_remove(HIDDEN_TAG, f"{n}.0", f"{n}.0 +1line")

    def _sync_marks_view(self):
        """カーソルが動いたとき・蛍光ペンの状態を変えたとき：記号を出す行を _line_to_reveal に合わせ、番号を置き直す。
        それまで記号を出していた行の字が、見せ方を求めたときから変わっていれば（字を打った・行を足したなど）、すべて
        求め直す。"""
        if not self.marks_shown():
            new = self._line_to_reveal()
            old, self._revealed = self._revealed, new
            if new:
                self._reveal(new)
            if old and old != new:
                if self._line_unchanged(old):
                    v = self._views.get(old)
                    if v is not None:
                        self._show_view(old, v)
                else:
                    self._apply_marks_view()
                    return          # 番号も置き直した
        self._place_numbers()

    def _line_unchanged(self, n):
        """行 n の字と、文書の行の数が、見せ方を求めたときのままか。"""
        lines = self._view_lines
        return (n <= len(lines) and self.text.get(f"{n}.0", f"{n}.end") == lines[n - 1]
                and int(self.text.index("end-1c").split(".")[0]) == len(lines))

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
        """見えている行の番号を、本文の1字目の左に重ねる（記号を出している行には出さない）。置いた所が変わらなければ、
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
            if v is None or not v.number or n == self._revealed:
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
