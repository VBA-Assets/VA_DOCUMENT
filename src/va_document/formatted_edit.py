"""［書式付き］のまま（記号を隠したまま）編集する仕組み（2026-12-19 班長決定。試作\\書式付き編集）。

入力欄（tk.Text）の字は、いつも記号入りのままで、［書式付き］では記号を見えなくしているだけである。そのまま Tk に編集させると、
BackSpace が見えない記号を1字だけ消すなどして、書式が壊れる。そこで、キーを先に受け、次のように扱う。

・入力欄の位置を「行の、見える何字目の後ろか」（k）に直して考える（FormattedEdit.place・column）。
・操作の後に見えるはずの字と書式（Ch の並び）を先に作り、記号をそのまま残して書き換えた行が、読み直してそのとおりになるかを
  確かめる。なるなら、記号に手を付けない（字を1つ打つ・消すだけなら、Tk に任せる）。ならないときだけ、その行の、字を囲む記号を
  付け直す（compose）。どうしても書けない書式は外し、字は必ず残す。
・行頭の記号（見出し・配置など）は、字を囲む記号と分けて扱う。扱い方は、使う側（host）が決める。

テキストの入力欄（marks_view.py）と、テーブルのセルの入力欄（table\\cell_edit.py）が使う。host が持つもの：
  formatted()          ［書式付き］か（偽なら何もしない）
  sync()               隠す範囲を、今の字に合わせる
  lead(n, line)        n 行目の、隠している行頭の記号の字数（なければ 0）
  norm(line)           行頭の記号がある行を、字を囲む記号が行頭の記号の後ろに来る形にする（字の数は同じ）
  read(line, lead)     lead 字目から後ろの、見える字の並び [Ch]
  unlead(lead)         行頭の BackSpace で、行頭の記号を1つ外した残り
  next_lead(lead)      行末の Enter で、次の行に付ける行頭の記号
  whole                行頭の記号が、入力欄の初めの行だけにあり、全体に効くか（セル）
  empty_lead(lead)     字のない行の Enter で、行頭の記号を外した残り（外さずに改行するなら None）
"""
import difflib
import math
from typing import NamedTuple

from .layout import is_half
from .undo import undoable

BOLD, HIGHLIGHT, DOTS = "**", "==", "*"
_MARK_CHARS = "*=[]{}"          # 打つと、字を囲む記号になりうる字
_SPACES = " 　"
_MOVES = {"Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next", "Tab", "Escape"}
_CONTROL, _ALT = 0x4, 0x20000   # Tk の event.state の Ctrl・Alt（Windows）


class Ch(NamedTuple):
    """見える字の1字。"""
    ch: str
    marks: frozenset        # 書式（"**" "==" "*" と、均等割付の ("[", 組の番号, 字数)）
    col: int = -1           # 行の何字目か


# ---------- 行を作る ----------

def _kinds(marks):
    return {m if isinstance(m, str) else m[::2] for m in marks}     # 均等割付は、組の番号を見ない


def same(got, want):
    """見える字と書式が同じか（空白の書式は、書ける形が限られるので見ない）。"""
    return len(got) == len(want) and all(
        a.ch == b.ch and (a.ch in _SPACES or _kinds(a.marks) == _kinds(b.marks)) for a, b in zip(got, want))


def _settle_spaces(chars):
    """書式の端の空白を書式の外に出し（「**太字 **」は記号にならない）、同じ書式に挟まれた空白は、書式の中に入れる。"""
    out = [c.marks for c in chars]
    k = 0
    while k < len(chars):
        e = k
        while e < len(chars) and chars[e].ch in _SPACES:
            e += 1
        if e > k:
            around = (out[k - 1] if k else frozenset()) & (chars[e].marks if e < len(chars) else frozenset())
            for i in range(k, e):
                out[i] = around | {m for m in chars[i].marks if not isinstance(m, str)}
        k = max(e, k + 1)
    return out


def is_distributed(mark):
    return not isinstance(mark, str)


def distributed(c):
    return any(is_distributed(m) for m in c.marks)


def build(chars, flat=False, group_inside=False):
    """見える字の並びを、記号入りの字にする。flat が真なら、書式が変わるたびに、すべての記号を閉じて開き直す。
    group_inside が真なら、太字などを均等割付の外側に付ける（セルでは、均等割付の中の書式は読まれない）。"""
    marks = _settle_spaces(chars)
    out, opened = [], []

    def close(keep):
        for m in reversed(opened[:]):
            if m not in keep:
                out.append(m if isinstance(m, str) else f"]{{{m[2]}}}")
                opened.remove(m)

    def length(m, k):
        e = k
        while e < len(marks) and m in marks[e]:
            e += 1
        return (e, is_distributed(m) != group_inside, str(m)) if group_inside else (is_distributed(m), e, str(m))
    for k, c in enumerate(chars):
        now = marks[k]
        if now != set(opened):
            same_group = {m for m in opened if not isinstance(m, str)} == {m for m in now if not isinstance(m, str)}
            close({m for m in now if not isinstance(m, str)} if flat and same_group else () if flat else now)
            for m in sorted(now - set(opened), key=lambda m: length(m, k), reverse=True):
                out.append(m if isinstance(m, str) else "[")
                opened.append(m)
        out.append(c.ch)
    close(())
    return "".join(out)


def _without(chars, kinds):
    return [c._replace(marks=frozenset(m for m in c.marks if (m if isinstance(m, str) else "[") not in kinds)) for c in chars]


def compose(chars, read, lead="", naive=None):
    """見える字が chars になる行を作る（lead は行頭の記号）。記号をそのまま残した形 naive（行頭の記号の後ろ）でよければ、それを
    使う。書けない書式は外す（「2*甲*3」のように、記号として読まれない所の傍点など）。"""
    for dropped in ((), (DOTS,), (DOTS, "["), (DOTS, "[", BOLD, HIGHLIGHT)):
        want = _without(chars, dropped)
        for body in ([naive] if naive is not None else []) + [
                build(want), build(want, flat=True), build(want, group_inside=True)]:
            if same(read(lead + body, len(lead)), want):
                return lead + body
    return lead + "".join(c.ch for c in chars)


def restyle(line, start, end, mark, on, read, first=None):
    """行の start〜end 字目の、見える字の書式 mark を付ける（on が偽なら外す）。first は、先に試す形の行。
    (新しい行, 始め, 終わり) を返す。"""
    chars = read(line, 0)
    hit = [k for k, c in enumerate(chars) if start <= c.col < end]
    if not hit:
        return line, start, end
    want = list(chars)
    for k in hit:
        want[k] = chars[k]._replace(marks=chars[k].marks | {mark} if on else chars[k].marks - {mark})
    if first is not None and len(build(want)) <= len(first):
        first = None                    # 記号の数が同じなら、「**==字**==」のように食い違わない形にする
    new = compose(want, read, naive=first)
    got = read(new, 0)
    return new, got[hit[0]].col, got[hit[-1]].col + 1


def restyle_distribute(line, start, end, on, read, first=None):
    """行の start〜end 字目を均等割付にする（on が偽なら、そこにかかる均等割付の全体を外す）。返す値は restyle と同じ。"""
    chars = read(line, 0)
    hit = [k for k, c in enumerate(chars) if start <= c.col < end]
    if not hit:
        return line, start, end
    gone = {m for k in hit for m in chars[k].marks if is_distributed(m)}
    want = [c._replace(marks=c.marks - gone) for c in chars]
    if on:
        mark = ("[", -1, math.ceil(sum(0.5 if is_half(chars[k].ch) else 1 for k in hit)))
        for k in hit:
            want[k] = want[k]._replace(marks=want[k].marks | {mark})
    new = compose(want, read, naive=first)
    got = read(new, 0)
    return new, got[hit[0]].col, got[hit[-1]].col + 1


# ---------- 入力欄 ----------

class _Line(NamedTuple):
    raw: str            # 行の字（行頭の記号がある行は、host.norm の形）
    lead: int           # 行頭の記号の字数
    chars: list         # 見える字
    moved: bool         # raw が、入力欄の字と違うか

    @property
    def head(self):
        return self.raw[:self.lead]

    def gap(self, k):
        """見える k 字目の前後の間の、行の中の位置の範囲（始め, 終わり）。"""
        return (self.chars[k - 1].col + 1 if k else self.lead,
                self.chars[k].col if k < len(self.chars) else len(self.raw))

    def keep(self, a, b):
        """見える a〜b 字目だけを残した、行頭の記号の後ろ（字を囲む記号は、すべて残す）。"""
        gone = {c.col for k, c in enumerate(self.chars) if not a <= k < b}
        return "".join(c for i, c in enumerate(self.raw) if i >= self.lead and i not in gone)


class FormattedEdit:
    """1つの入力欄の、［書式付き］のままの編集。"""

    def __init__(self, text, host):
        self.text, self.host = text, host
        self.typing = None          # これから打つ字の書式 (カーソルの位置, 書式)。なければ、前の字に合わせる
        self._mark_typed = False    # 記号になりうる字を打った直後か
        text.bind("<Button-1>", lambda e: self.forget(), add="+")

    def forget(self):
        self.typing, self._mark_typed = None, False

    # ---------- 位置 ----------

    def line(self, n):
        shown = raw = self.text.get(f"{n}.0", f"{n}.end")
        lead = self.host.lead(n, raw)
        if lead:
            raw = self.host.norm(raw)
        return _Line(raw, lead, self.host.read(raw, lead), raw != shown)

    def _shown(self, n):
        """入力欄にあるままの n 行目の、見える字の位置と、行の字数。"""
        shown = self.text.get(f"{n}.0", f"{n}.end")
        chars = self.host.read(shown, 0)
        return [c.col for c in chars[len(chars) - len(self.line(n).chars):]], len(shown)

    def place(self, index):
        """入力欄の位置の (行, 見える何字目の後ろか)。"""
        n, col = map(int, self.text.index(index).split("."))
        return n, sum(c < col for c in self._shown(n)[0])

    def column(self, n, k):
        """見える k 字目の後ろの、行の中の位置（字を囲む記号の内側。行の初めでは、最初の見える字の前）。"""
        cols, length = self._shown(n)
        return length if not cols else cols[min(k, len(cols)) - 1] + 1 if k else cols[0]

    def put_caret(self, n, k):
        self.text.mark_set("insert", f"{n}.{self.column(n, k)}")

    def tidy_caret(self):
        """隠した記号の中や外にあるカーソルを、見える字のすぐ後ろに置く（隠した字の間では、カーソルが描かれないことがある）。"""
        t = self.text
        if t.tag_ranges("sel"):
            return
        at = t.index("insert")
        n, k = self.place(at)
        new = f"{n}.{self.column(n, k)}"
        if self._mark_typed:            # 「**太字**」と打ち終えたら、その後ろは太字にしない
            self._mark_typed = False
            if new != at:
                line, col = t.get(f"{n}.0", f"{n}.end"), int(at.split(".")[1])
                found = [c for c in self.host.read(line[:col] + "あ" + line[col:], 0) if c.col == col]
                self.typing = (new, found[0].marks if found else frozenset())
        if new != at:
            t.mark_set("insert", new)

    def selection(self):
        """選んだ範囲の (始め, 終わり)（見える字の位置）。選んでいない・記号だけを選んでいるなら None。"""
        if not self.text.tag_ranges("sel"):
            return None
        a, b = self.place("sel.first"), self.place("sel.last")
        return (a, b) if a != b else None

    def selected_range(self):
        """選んだ範囲の (始め, 終わり)（入力欄の位置）を、見える字に合わせたもの。行をまたぐときは、行の初めの位置を、行頭の記号の
        前にする（行の全体を選んだとみなせるように）。"""
        sel = self.selection()
        if sel is None:
            return None
        (la, ka), (lb, kb) = sel
        a, b = self.text.index("sel.first"), self.text.index("sel.last")
        if a == f"{la}.0" and b == self.text.index(f"{la}.end"):
            return a, b                 # 行の全体（行頭の記号も）を選んだ
        if la == lb:
            cols = self._shown(la)[0]
            return f"{la}.{cols[ka]}", f"{lb}.{cols[kb - 1] + 1}"
        cols, length = self._shown(la)
        return (f"{la}.{0 if ka == 0 else cols[ka] if ka < len(cols) else length}",
                self.text.index(f"{lb}.end") if kb and kb == len(self._shown(lb)[0]) else f"{lb}.{self.column(lb, kb) if kb else 0}")

    def plain(self):
        """カーソルのある行（選んでいれば、選んだ範囲の始めと終わりの行）に、隠した記号がないか（Tk に任せてよいか）。"""
        t = self.text
        ends = ("sel.first", "sel.last") if t.tag_ranges("sel") else ("insert",)
        lines = [self.line(int(t.index(i).split(".")[0])) for i in ends]
        return all(not ln.lead and len(ln.chars) == len(ln.raw) for ln in lines)

    # ---------- 書き換え ----------

    def write(self, n, new, k, n2=None):
        """n 行目（n2 があれば、n〜n2 行目）を new に書き換え、カーソルを見える k 字目の後ろに置く。"""
        t = self.text
        old = t.get(f"{n}.0", f"{n}.end")
        with undoable(t):
            if n2 is not None and n2 > n:
                t.delete(f"{n}.end", f"{n2}.end")
            for tag, i1, i2, j1, j2 in reversed(difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()):
                if tag != "equal":
                    t.delete(f"{n}.{i1}", f"{n}.{i2}")
                    t.insert(f"{n}.{i1}", new[j1:j2])
        t.tag_remove("sel", "1.0", "end")
        self.host.sync()
        self.put_caret(n, k)
        t.see("insert")

    def delete_range(self, a, b):
        """見える位置 a〜b の字を消す（行をまたげば、つなぐ）。"""
        (la, ka), (lb, kb) = a, b
        first, last = self.line(la), self.line(lb)
        if la == lb:
            chars, naive = first.chars[:ka] + first.chars[kb:], None
            gone = {c.col for c in first.chars[ka:kb]}
            naive = "".join(c for i, c in enumerate(first.raw) if i >= first.lead and i not in gone)
            head = first.head
        else:
            chars = first.chars[:ka] + last.chars[kb:]
            naive = first.keep(0, ka) + last.keep(kb, len(last.chars))
            # 行の初めから次の行の初めまでを消したとき・空の行につないだときは、残る行の行頭の記号を残す
            head = last.head if not self.host.whole and ka == 0 and (kb == 0 or not first.chars and not first.lead) else first.head
        self.write(la, compose(chars, self.host.read, head, naive), ka, lb)

    def delete_selection(self):
        """選んだ字を消す。選んでいたら True。"""
        t = self.text
        sel = self.selection()
        if sel is None:
            t.tag_remove("sel", "1.0", "end")
            return False
        (la, ka), (lb, kb) = sel
        if not self.host.whole and ka == 0 and la == 1 and lb == int(t.index("end-1c").split(".")[0]) and kb == len(self.line(lb).chars) and la != lb:
            with undoable(t):           # 文章の全体を選んだときは、行頭の記号も残さない
                t.delete("1.0", "end")
            self.host.sync()
            return True
        self.delete_range(*sel)
        return True

    def split(self, n, k):
        """n 行目を見える k 字目の後ろで分けた (行頭の記号の付いた前, 行頭の記号のない後ろ)。書式は、両方に付ける。"""
        ln, read = self.line(n), self.host.read
        left, right = ln.chars[:k], ln.chars[k:]
        lo, hi = ln.gap(k)
        for p in range(lo, hi + 1):
            if same(read(ln.raw[:p], ln.lead), left) and same(read(ln.raw[p:], 0), right):
                return ln.raw[:p], ln.raw[p:]
        return compose(left, read, ln.head), compose(right, read)

    # ---------- 字を打つ ----------

    def _styles(self, ln, k):
        """見える k 字目の後ろに打つ字の書式：太字は前の字に合わせ（Word と同じ。行の初めでは次の字）、ほかの書式は、その中に
        打つときだけ付ける。"""
        if self.typing is not None and self.typing[0] == self.text.index("insert"):
            return self.typing[1]
        before = ln.chars[k - 1].marks if k else None
        after = ln.chars[k].marks if k < len(ln.chars) else frozenset()
        return after & {BOLD} if before is None else frozenset(m for m in before if m == BOLD or m in after)

    def _gap_for(self, ln, k, marks, ch="あ"):
        """見える k 字目の後ろに ch を打つと、書式が marks になる位置（なければ None）。"""
        want = ln.chars[:k] + [Ch(ch, marks)] + ln.chars[k:]
        lo, hi = ln.gap(k)
        return next((p for p in range(lo, hi + 1)
                     if same(self.host.read(ln.raw[:p] + ch + ln.raw[p:], ln.lead), want)), None)

    def type_char(self, ch):
        """字を1つ打つ。Tk に任せてよければ None（カーソルは、打つ所に置いてある）、自分で書き換えたら "break"。"""
        t, sel = self.text, self.selection()
        if sel is not None:
            (n, k), _ = sel
            marks = next((c.marks for c in self.line(n).chars[k:k + 1]), frozenset())   # 選んだ最初の字に合わせる
            with undoable(t):
                self.delete_selection()
                self.typing = (t.index("insert"), marks)
                if self._type(ch) is None:
                    t.insert("insert", ch)
            return "break"
        return self._type(ch)

    def _type(self, ch):
        t = self.text
        n, k = self.place("insert")
        ln = self.line(n)
        marks = self._styles(ln, k)
        if not marks and ln.raw.isalnum():
            return None                 # 記号のない行は、調べるまでもない
        if ch in _MARK_CHARS:
            p = self._gap_for(ln, k, marks)
            self._mark_typed = True
            if p is not None and not ln.moved:
                t.mark_set("insert", f"{n}.{p}")
            return None
        before = ln.chars[k - 1].marks if k else frozenset()
        for wanted in dict.fromkeys((marks, before)):       # 書けない所（傍点のすぐ後ろの英字など）では、前の字の書式に含める
            p = self._gap_for(ln, k, wanted, ch)
            if p is not None and not ln.moved:
                t.mark_set("insert", f"{n}.{p}")
                self.typing = (f"{n}.{p + 1}", wanted)
                return None
            chars = ln.chars[:k] + [Ch(ch, wanted)] + ln.chars[k:]
            new = compose(chars, self.host.read, ln.head)
            if same(self.host.read(new, ln.lead), chars):
                break
        self.write(n, new, k + 1)
        self.typing = (t.index("insert"), wanted)
        return "break"

    def toggle_typing(self, mark):
        """これから打つ字の書式 mark を、付ける・外す（字を選んでいないときの Ctrl+B）。付けたら True。"""
        self.host.sync()
        n, k = self.place("insert")
        self.put_caret(n, k)
        marks = self._styles(self.line(n), k) ^ {mark}
        self.typing = (self.text.index("insert"), frozenset(marks))
        return mark in marks

    # ---------- 消す・改行する ----------

    def backspace(self):
        if self.delete_selection():
            return "break"
        n, k = self.place("insert")
        ln = self.line(n)
        if k == 0:
            if ln.lead:
                self.write(n, self.host.unlead(ln.head) + ln.raw[ln.lead:], 0)
            elif n > 1:
                self.delete_range((n - 1, len(self.line(n - 1).chars)), (n, 0))
            return "break"
        return self._delete_one(n, k, k - 1)

    def delete(self):
        if self.delete_selection():
            return "break"
        n, k = self.place("insert")
        if k < len(self.line(n).chars):
            return self._delete_one(n, k, k)
        if n < int(self.text.index("end-1c").split(".")[0]):
            self.delete_range((n, k), (n + 1, 0))
        return "break"

    def _delete_one(self, n, caret, k):
        """見える k 字目を消す。記号に触れないときは、Tk に任せる（続けて消した字を、Ctrl+Z でまとめて戻せるように）。"""
        ln = self.line(n)
        col = ln.chars[k].col
        raw = ln.raw[:col] + ln.raw[col + 1:]
        if not ln.moved and same(self.host.read(raw, ln.lead), ln.chars[:k] + ln.chars[k + 1:]):
            self.text.mark_set("insert", f"{n}.{col + (caret > k)}")
            return None
        self.delete_range((n, k), (n, k + 1))
        return "break"

    def enter(self):
        t = self.text
        if self.plain():
            return None                 # 記号のない行は、ふつうの改行
        with undoable(t):
            self.delete_selection()
            n, k = self.place("insert")
            ln = self.line(n)
            if not ln.chars and ln.lead and (rest := self.host.empty_lead(ln.head)) is not None:
                self.write(n, rest, 0)          # 字のない見出し・箇条書きの行：記号を外す（Word と同じ）
                return "break"
            if k == 0 and ln.chars:             # 行の初め：前に空の行を入れる（この行の記号は、そのまま）
                t.insert(f"{n}.{ln.lead if self.host.whole else 0}", "\n")
            elif k == len(ln.chars):
                t.insert(f"{n}.end", "\n" + self.host.next_lead(ln.head))
            else:
                left, right = self.split(n, k)
                self.write(n, left, k)
                t.insert(f"{n}.end", "\n" + ("" if self.host.whole else ln.head) + right)
            self.host.sync()
            self.put_caret(n + 1, 0)
            t.see("insert")
        self.forget()
        return "break"

    # ---------- コピー・貼り付け ----------

    def copied(self):
        """選んだ字（記号入り）。途中から選んだ行の、字を囲む記号は、選んだ所だけを囲む形にする。選んでいなければ ""。"""
        sel = self.selection()
        if sel is None:
            return ""
        (la, ka), (lb, kb) = sel
        out = []
        for n in range(la, lb + 1):
            ln = self.line(n)
            s, e = ka if n == la else 0, kb if n == lb else len(ln.chars)
            if la != lb and s == 0 and (e or n < lb) and not (self.host.whole and n == 1):
                out.append(ln.raw if e == len(ln.chars) else compose(ln.chars[:e], self.host.read, ln.head))
            else:
                out.append(compose(ln.chars[s:e], self.host.read))
        return "\n".join(out)

    def ready_to_insert(self, new):
        """貼る字 new を入れる前に呼ぶ（undoable の中で）：選んだ字を消し、カーソルを、入れても記号が壊れない所に置く。"""
        self.host.sync()
        self.delete_selection()
        n, k = self.place("insert")
        ln = self.line(n)
        if "\n" not in new and not any(c in new for c in _MARK_CHARS):
            p = self._gap_for(ln, k, self._styles(ln, k))
            if p is not None and not ln.moved and new.strip(_SPACES) == new:
                self.text.mark_set("insert", f"{n}.{p}")
                return
        left, right = self.split(n, k)
        self.write(n, left + right, k)
        self.text.mark_set("insert", f"{n}.{len(left)}")

    # ---------- キー ----------

    def on_key(self, event):
        """<Key>。記号に触れるキーだけを受け、ほかは None（Tk のもとの働き）。"""
        if not self.host.formatted():
            return None
        key = event.keysym
        if key in _MOVES:
            self.forget()
            return None
        if key in ("BackSpace", "Delete"):
            self.host.sync()
            self.forget()
            return self.backspace() if key == "BackSpace" else self.delete()
        if bool(event.state & _CONTROL) != bool(event.state & _ALT) or not event.char or not event.char.isprintable():
            return None
        self.host.sync()
        self.tidy_caret()
        return self.type_char(event.char)
