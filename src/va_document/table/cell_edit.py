"""セルの入力欄の、［書式付き］のままの編集（2026-12-19 班長決定）。記号を隠し、太字などの書式を当てて見せる。編集の仕組みは、
テキストと同じ（..\\formatted_edit.py）。ここには、セルの記号の読み方と、入力欄の見せ方だけを書く。

テキストとの違い：行頭の記号（配置・->N）は、セルの初めの行だけにある。図の記号（[IMAGE 1]）は隠さない（字のまま見せる）。
均等割付の中の一部だけの太字などは、セルでは読まれないので、均等割付の全体に付ける。
"""
from .. import theme
from ..formatted_edit import Ch, FormattedEdit, distributed, is_distributed, restyle, restyle_distribute
from ..undo import undoable
from . import marks

_HIDDEN, _ALIGN = "view_hidden", "view_align"
_GAP = "\ufdd0"         # 図の記号を読む間、代わりに置く字


def read_line(line, lead=0):
    """セルの字の1行の、lead 字目から後ろの、見える字（formatted_edit.Ch）の並び。"""
    masked = marks.IMAGE_RE.sub(lambda m: _GAP * len(m.group(0)), line)
    out, groups = [], [0]

    def walk(body, offset, styles):
        pos = 0
        for m in marks._INLINE_RE.finditer(body):
            add(body[pos:m.start()], offset + pos, styles)
            g = next(k for k in (1, 3, 4, 5, 6) if m.group(k) is not None)
            at = offset + m.start(g)
            if g == 1:
                groups[0] += 1
                inner = styles | {("[", groups[0], int(m.group(2)))}
                start = len(out)
                walk(m.group(1), at, frozenset())
                out[start:] = [c._replace(marks=inner) for c in out[start:]]       # 均等割付の中の書式は、読まれない
            else:
                walk(m.group(g), at, styles | {3: {"**", "*"}, 4: {"**"}, 5: {"*"}, 6: {"=="}}[g])
            pos = m.end()
        add(body[pos:], offset + pos, styles)

    def add(part, offset, styles):
        out.extend(Ch(line[offset + i], styles, offset + i) for i in range(len(part)))
    walk(masked[lead:], lead, frozenset())
    return out


class _CellHost:
    """セルの入力欄の、記号の読み方（FormattedEdit の host）。"""

    whole = True            # 行頭の記号は、初めの行だけのもの（セルの全体に効く）
    read = staticmethod(read_line)

    def __init__(self, cell):
        self.cell = cell

    def formatted(self):
        return not self.cell.show_marks()

    def sync(self):
        self.cell.show()

    def lead(self, n, line):
        return len(line) - len(marks.split_lead(line).body) if n == 1 else 0

    def norm(self, line):
        return line

    def unlead(self, lead):
        """行頭の記号の、いちばん後ろの1つを外す。"""
        rest = lead
        while rest:
            m = marks._LEAD_RE.match(rest)
            if m.end() == len(rest):
                return lead[:len(lead) - len(rest)]
            rest = rest[m.end():]
        return ""

    def next_lead(self, lead):
        return ""

    def empty_lead(self, lead):
        return None


class CellEdit(FormattedEdit):
    """セルの入力欄 text の編集と見せ方。show_marks() が真（［構文］）なら、何もしない。"""

    def __init__(self, text, show_marks, bold_font):
        self.show_marks = show_marks
        super().__init__(text, _CellHost(self))
        text.tag_configure("bold", font=bold_font)
        text.tag_configure("dots", underline=True)
        text.tag_configure("highlight", background=theme.HIGHLIGHT_BG)
        text.tag_configure(_HIDDEN, elide=True)
        text.tag_raise("sel")
        text.bind("<Key>", self._on_key, add="+")
        text.bind("<ButtonRelease-1>", lambda e: text.after_idle(self.settle), add="+")
        for seq, cut in (("<<Copy>>", False), ("<<Cut>>", True)):
            text.bind(seq, lambda e, cut=cut: self._on_copy(cut))
        text.bind("<<Paste>>", self._on_paste)
        self.settle()

    def _on_key(self, event):
        self.text.after_idle(self.settle)
        return self.on_key(event)

    def settle(self):
        """見せ方を今の字に合わせ、カーソルを見える字の際に置く。"""
        if self.text.winfo_exists():
            self.show()
            if not self.show_marks():
                self.tidy_caret()

    def show(self):
        t = self.text
        for tag in (_HIDDEN, _ALIGN, "bold", "dots", "highlight"):
            t.tag_remove(tag, "1.0", "end")
        if self.show_marks():
            return
        text = t.get("1.0", "end-1c")
        for n, line in enumerate(text.split("\n"), 1):
            chars = read_line(line, self.host.lead(n, line))
            shown = {c.col for c in chars}
            for k in range(len(line)):
                if k not in shown:
                    t.tag_add(_HIDDEN, f"{n}.{k}")
            for c in chars:
                for mark, tag in (("**", "bold"), ("*", "dots"), ("==", "highlight")):
                    if mark in c.marks:
                        t.tag_add(tag, f"{n}.{c.col}")
        t.tag_configure(_ALIGN, justify={marks.CENTER: "center", marks.RIGHT: "right"}.get(marks.alignment(text)[0], "left"))
        t.tag_add(_ALIGN, "1.0", "end")

    def insert_char(self, ch):
        """表に届いた字（IME で確定した残りの字）を入れる。"""
        if self.show_marks() or self.type_char(ch) is None:
            self.text.insert("insert", ch)
        self.settle()
        self.text.see("insert")

    def new_line(self):
        """セルの中の改行。"""
        if self.show_marks() or self.enter() is None:
            self.text.insert("insert", "\n")
        self.settle()
        self.text.see("insert")

    def _on_copy(self, cut):
        if self.show_marks():
            return None
        copied = self.copied()
        if copied:
            self.text.clipboard_clear()
            self.text.clipboard_append(copied)
            if cut:
                self.forget()
                self.delete_selection()
        return "break"

    def _on_paste(self, event=None):
        self.text.after_idle(self.settle)
        if self.show_marks():
            return None
        clip = self.text.tk.call("clipboard", "get") if self._has_clip() else ""
        if clip:
            with undoable(self.text):
                self.ready_to_insert(clip)
                self.text.insert("insert", clip)
            self.text.see("insert")
        return "break"

    def _has_clip(self):
        from tkinter import TclError
        try:
            return bool(self.text.clipboard_get())
        except TclError:
            return False

    def toggle(self, mark, release=None):
        """選んだ字の書式 mark（** * ==。均等割付は "["）を付ける・外す。行をまたげば、行ごとに。外したら真、付けたら偽、字を
        選んでいなければ None を返す。"""
        sel = self.selection()
        if sel is None:
            return None
        (la, ka), (lb, kb) = sel
        found = []                      # (行, 始め, 終わり)
        for n in range(la, lb + 1):
            chars = self.line(n).chars
            hit = list(range(ka if n == la else 0, kb if n == lb else len(chars)))
            while hit and chars[hit[0]].ch in " 　":
                hit.pop(0)
            while hit and chars[hit[-1]].ch in " 　":
                hit.pop()
            if hit:
                inside = {m for k in hit for m in chars[k].marks if is_distributed(m)}
                hit += [k for k, c in enumerate(chars) if c.marks & inside]
                found.append((n, chars[min(hit)].col, chars[max(hit)].col + 1))
        if not found:
            return None

        def on(n, s, e):
            inner = [c for c in read_line(self._raw(n)) if s <= c.col < e and c.ch not in " 　"]
            return all(distributed(c) if mark == "[" else mark in c.marks for c in inner)
        if release is None:
            release = all(on(*f) for f in found)
        t, spans = self.text, []
        with undoable(t):
            for n, s, e in found:
                if on(n, s, e) == (not release):
                    spans.append((n, s, e))
                    continue
                line = self._raw(n)
                new, s, e = (restyle_distribute(line, s, e, not release, read_line) if mark == "["
                             else restyle(line, s, e, mark, not release, read_line))
                t.delete(f"{n}.0", f"{n}.end")
                t.insert(f"{n}.0", new)
                spans.append((n, s, e))
        t.tag_remove("sel", "1.0", "end")
        a, b = f"{spans[0][0]}.{spans[0][1]}", f"{spans[-1][0]}.{spans[-1][2]}"
        t.tag_add("sel", a, b)
        t.mark_set("insert", b)
        self.show()
        t.focus_set()
        return release

    def _raw(self, n):
        return self.text.get(f"{n}.0", f"{n}.end")
