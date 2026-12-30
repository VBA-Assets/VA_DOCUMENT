"""［書式付き］のまま（記号を隠したまま）の編集（formatted_edit.py・marks_view.py。2026-12-19 班長決定）の試験。"""
import random

import pytest

from va_document import config
from va_document.formatted_edit import Ch, build, compose, same
from va_document.marks_view import read_line


@pytest.fixture
def w(main_window, tmp_path):
    w = main_window
    w.cfg = config.AppConfig(vamd_folder=str(tmp_path), nav_visible=False)
    from va_document.session import Session
    w.session = Session(w.cfg)
    w.marks_var.set(False)
    w.cfg.show_marks = False
    w.deiconify()
    w._load_text("")
    w.update()
    w.text.focus_force()
    w.update()
    yield w
    w._load_text("")
    w.withdraw()


def load(w, text, n=1, k=0, k2=None, n2=None):
    """text を入れ、n 行目の見える k 字目の後ろにカーソルを置く（k2 があれば、そこまで選ぶ）。"""
    w._load_text(text)
    w.text.edit_reset()
    f = w.formatted
    f.forget()
    f.put_caret(n, k)
    if k2 is not None:
        a, b = f"{n}.{f.column(n, k)}", f"{n2 or n}.{f.column(n2 or n, k2)}"
        w.text.tag_add("sel", a, b)
        w.text.mark_set("insert", b)
    w._show_current_line()


def press(w, *keys):
    for key in keys:
        if len(key) == 1:
            type_char(w, key)
        else:
            w.text.event_generate(f"<{key}>")


def type_char(w, ch):
    """字を1つ打つ（キーの処理を通し、任されたら Tk と同じく入れる）。"""
    from types import SimpleNamespace
    if w.formatted.on_key(SimpleNamespace(keysym="x", state=0, char=ch)) is None:
        w.text.insert("insert", ch)


def raw(w):
    return w.raw_text()


CASES = [
    ("太字の直後の BackSpace", "前**太字**後", (1, 3), ["BackSpace"], "前**太**後"),
    ("太字の直前の Delete", "前**太字**後", (1, 1), ["Delete"], "前**字**後"),
    ("太字の字をすべて消す", "前**太**後", (1, 2), ["BackSpace"], "前後"),
    ("傍点・蛍光ペンの字をすべて消す", "前*点*と==蛍==後", (1, 2), ["BackSpace", "Delete", "Delete"], "前後"),
    ("太字の後ろに打つ", "前**太**後", (1, 2), ["字"], "前**太字**後"),
    ("太字の前に打つ", "前**太**後", (1, 1), ["字"], "前字**太**後"),
    ("蛍光ペンの後ろに打つ", "前==蛍==後", (1, 2), ["字"], "前==蛍==字後"),
    ("蛍光ペンの中に打つ", "前==蛍光==後", (1, 2), ["字"], "前==蛍字光==後"),
    ("均等割付の後ろに打つ", "[原告]{5}", (1, 2), ["字"], "[原告]{5}字"),
    ("太字で空白を挟んで打つ", "**太**", (1, 1), ["字", " ", "甲"], "**太字 甲**"),
    ("Ctrl+B で太字をやめて打つ", "**太**", (1, 1), ["Control-b", "字", "だ"], "**太**字だ"),
    ("Ctrl+B で太字を始めて打つ", "前後", (1, 1), ["Control-b", "太", "字", "Control-b", "外"], "前**太字**外後"),
    # 画像の行（均等割付と同じ形だが、記号は隠さない。2026-12-31 班長指摘「図表のサイズが修正できない」）
    ("画像の幅を消して打つ", "[IMAGE 1]{16}", (1, 12), ["BackSpace", "BackSpace", "2", "0"], "[IMAGE 1]{20}"),
    ("画像の幅の1字を直す", "[IMAGE 1]{16}", (1, 11), ["Delete", "2"], "[IMAGE 1]{12}"),
    ("画像の幅を全角で打つ", "[IMAGE 1]{16}", (1, 12), ["BackSpace", "BackSpace", "８", "BackSpace", "8"], "[IMAGE 1]{8}"),
    ("中央の画像の幅", ":-: [IMAGE 1]{16}", (1, 16), ["BackSpace", "BackSpace", "8"], ":-: [IMAGE 1]{8}"),
    ("右の画像の幅", "--: ->3 [IMAGE 1]{16}", (1, 20), ["BackSpace", "BackSpace", "8"], "--: ->3 [IMAGE 1]{8}"),
    ("画像の番号を直す", "[IMAGE 1]{16}", (1, 8), ["BackSpace", "2"], "[IMAGE 2]{16}"),
    ("記号を打って太字にした後", "", (1, 0), list("前**太**後"), "前**太**後"),
    ("見出しの記号を打つ", "", (1, 0), list("## 見出し"), "## 見出し"),
    ("見出しの頭の BackSpace", "本文\n## 見出し", (2, 0), ["BackSpace"], "本文\n見出し"),
    ("見出しの頭の BackSpace を2回", "本文\n## 見出し", (2, 0), ["BackSpace", "BackSpace"], "本文見出し"),
    ("中央・インデントを順に外す", ":-: ->2 　本文", (1, 0), ["BackSpace", "BackSpace"], ":-: 本文"),
    ("本文の頭の BackSpace", "## 見出し\n本文", (2, 0), ["BackSpace"], "## 見出し本文"),
    ("空の行の Delete", "本文\n\n## 見出し", (2, 0), ["Delete"], "本文\n## 見出し"),
    ("行末の Delete", "本文\n## 見出し", (1, 2), ["Delete"], "本文見出し"),
    ("太字の途中の Enter", "**太字**", (1, 1), ["Return"], "**太**\n**字**"),
    ("太字の末尾の Enter", "**太字**", (1, 2), ["Return"], "**太字**\n"),
    ("見出しの末尾の Enter", "## 見出し", (1, 3), ["Return"], "## 見出し\n"),
    ("見出しの途中の Enter", "## 見出し", (1, 1), ["Return"], "## 見\n## 出し"),
    ("箇条書きの Enter", "- 甲", (1, 1), ["Return", "乙"], "- 甲\n- 乙"),
    ("空の箇条書きの Enter", "- 甲", (1, 1), ["Return", "Return"], "- 甲\n"),
    ("段落番号の Enter", "1. 甲", (1, 1), ["Return", "乙"], "1. 甲\n1. 乙"),
    ("見出しの頭の Enter", "本文\n## 見出し", (2, 0), ["Return"], "本文\n\n## 見出し"),
    ("右揃えの後は変換しない見出し", "# 一\n--: 以上\n# 字のまま", (3, 0), ["Delete"], "# 一\n--: 以上\n 字のまま"),
    ("表のセルの太字", "| 甲 | 乙 |\n|---|---|\n| **太** | b |", (3, 3), ["BackSpace"], "| 甲 | 乙 |\n|---|---|\n|  | b |"),
    ("傍点のすぐ後ろの英字は、傍点に含める", "*点*", (1, 1), ["a"], "*点a*"),
]


@pytest.mark.parametrize("name, text, at, keys, want", CASES, ids=[c[0] for c in CASES])
def test_keys(w, name, text, at, keys, want):
    """見える字だけを見て編集しても、記号が壊れない。Ctrl+Z で元の文章に戻せる。"""
    load(w, text, *at)
    press(w, *keys)
    assert raw(w) == want
    for _ in range(20):
        w.on_undo()
    assert raw(w) == text


def test_selected_text(w):
    """選んだ字を、消す・打ち替える・太字にする・コピーする。"""
    load(w, "前**太字だ**後", 1, 2, 5)
    press(w, "Delete")
    assert raw(w) == "前**太**"
    load(w, "前**太字だ**後", 1, 2, 3)
    press(w, "新")
    assert raw(w) == "前**太新だ**後"
    load(w, "前**太字だ**後", 1, 2, 3)          # 太字の一部だけを外す
    w.on_bold()
    assert raw(w) == "前**太**字**だ**後" and w._selection() == "字"
    w.on_bold()
    assert raw(w) == "前**太字だ**後" and w._selection() == "字"
    load(w, "前**太字だ**後", 1, 0, 2)          # 太字の外から中まで：すべて太字に
    w.on_bold()
    assert raw(w) == "**前太字だ**後"
    load(w, "前**太字だ**後", 1, 2, 5)
    assert w.formatted.copied() == "**字だ**後"
    load(w, "## 見出し\n本文。\n次の行。", 1, 0, 1, n2=3)      # 行の初めからなら、行頭の記号も写す
    assert w.formatted.copied() == "## 見出し\n本文。\n次"
    press(w, "Delete")
    assert raw(w) == "## の行。"
    load(w, "## 見出し\n本文。", 1, 0, 3, n2=2)               # 全体を消したら、何も残らない
    press(w, "BackSpace")
    assert raw(w) == ""


def test_image_width_selected(w):
    """画像の幅の数字を選んで打つ・消すと、その数字だけが変わる。途中も、記号は隠さない（2026-12-31 班長指摘）。"""
    for line, a in (("[IMAGE 1]{16}", 10), (":-: [IMAGE 1]{16}", 14)):
        load(w, "# 見出し\n" + line + "\n本文", 2, a, a + 2)
        press(w, "8")
        assert raw(w) == "# 見出し\n" + line.replace("16", "8") + "\n本文"
        load(w, "# 見出し\n" + line + "\n本文", 2, a, a + 2)
        for keys in (["BackSpace"], ["2"], ["4"]):
            press(w, *keys)
            w.refresh()
            w._show_current_line()
            assert not [r for r in w.text.tag_ranges("view_hidden") if str(r).startswith("2.")]
        assert raw(w) == "# 見出し\n" + line.replace("16", "24") + "\n本文"
        assert w.text.index("insert") == f"2.{a + 2}"


def test_dots_and_distribute_on_part(w):
    load(w, "[原告]{5}は", 1, 0, 1)             # 均等割付の中の字を選んで押すと、その均等割付を外す
    w.on_distribute()
    assert raw(w) == "原告は"
    load(w, "**太字だ**", 1, 1, 2)
    w.on_dots()
    assert raw(w) == "**太*****字*****だ**" and w._selection() == "字"
    assert same(read_line(raw(w)), [Ch("太", frozenset(["**"])), Ch("字", frozenset(["**", "*"])), Ch("だ", frozenset(["**"]))])


def test_paste(w, monkeypatch):
    """太字の途中に貼っても、記号が壊れない。"""
    from va_document import clipboard
    monkeypatch.setattr(clipboard, "html", lambda: None)

    def paste(text):
        w.clipboard_clear()
        w.clipboard_append(text)
        if w._on_paste() is None:
            w.text.event_generate("<<Paste>>")
    for clip, want in (("貼る", "**太貼る字**"), ("一\n二", "**太**一\n二**字**"), ("**濃**い", "**太****濃**い**字**")):
        load(w, "**太字**", 1, 1)
        paste(clip)
        assert raw(w) == want
        w.on_undo()
        assert raw(w) == "**太字**"


def test_syntax_view_is_untouched(w):
    """［構文］では、キーの働きを変えない。"""
    w.marks_var.set(True)
    w.on_toggle_marks()
    w._load_text("**太**")
    w.text.mark_set("insert", "1.5")
    w.text.event_generate("<BackSpace>")
    assert raw(w) == "**太*" and w.text.index("insert") == "1.4"
    w.marks_var.set(False)
    w.on_toggle_marks()


def test_caret_is_drawn(w):
    """カーソルは、隠した記号の中に残さず、見える字の際に置く。番号は出したまま。"""
    load(w, "## 見出し\n**太**", 1, 0)
    w.update()
    assert w.text.index("insert") == "1.3" and w.text.bbox("insert")
    w.text.mark_set("insert", "2.5")
    w._show_current_line()
    assert w.text.index("insert") == "2.3"
    assert [lab.cget("text") for lab in w._number_labels if lab.va_place] == ["１"]


def test_build_and_compose():
    """書けない書式は外しても、字は必ず残す。"""
    b, d = frozenset(["**"]), frozenset(["*"])
    assert build([Ch("太", b), Ch(" ", b), Ch("字", b), Ch(" ", b)]) == "**太 字** "
    assert compose([Ch("2", frozenset()), Ch("点", d), Ch("3", frozenset())], read_line) == "2点3"


ATOMS = ["甲", "乙", " ", "　", "a", "**丙丁**", "==戊己==", "*庚辛*", "***壬癸***", "**子==丑==寅**", "[卯辰]{4}", "〔人名Ａ〕"]
LEADS = ["", "", "## ", "- ", "1. ", ":-: ", "->2 ", "　"]


def test_random_edits(w, monkeypatch):
    """でたらめな操作を続けても、見える字が、記号のないふつうの入力欄で同じ操作をしたときと同じになる。1回ごとに Ctrl+Z で戻る。"""
    rnd = random.Random(20261219)
    f, t = w.formatted, w.text
    done = 0
    for _ in range(90):
        lines = [rnd.choice(LEADS) + "".join(rnd.choice(ATOMS) for _ in range(rnd.randint(0, 6))) for _ in range(4)]
        load(w, "# 見出し\n" + "\n".join(lines))
        for _ in range(25):
            f.forget()
            t.tag_remove("sel", "1.0", "end")
            w._follow_edits()
            rows = ["".join(c.ch for c in f.line(n).chars) for n in range(1, int(t.index("end-1c").split(".")[0]) + 1)]
            places = [(n, k) for n, r in enumerate(rows, 1) for k in range(len(r) + 1)]
            a, b = sorted((rnd.choice(places), rnd.choice(places)))
            if rnd.random() < 0.6:
                b = a
            f.put_caret(*a)
            if a != b:
                t.tag_add("sel", f"{a[0]}.{f.column(*a)}", f"{b[0]}.{f.column(*b)}")
                if f.selection() != (a, b):
                    continue                # 字のない行の端など、見えない所だけを選んだとき
            flat = "\n".join(rows)
            if any(c in flat for c in "*=[]"):
                break                       # 対にならない記号が字として見えている文章（「*庚**辛*」など）は、別の話
            x, y = (sum(len(r) + 1 for r in rows[:n - 1]) + k for n, k in (a, b))
            before, lead = raw(w), f.line(a[0]).lead
            op = rnd.choice(["字", "a", " ", "BackSpace", "Delete", "bold", "dots", "pen"])
            if op in ("bold", "dots", "pen"):
                if a == b:
                    continue
                w._toggle_wrap({"bold": "**", "dots": "*", "pen": "=="}[op])
                want = flat
            else:
                press(w, op)
                if len(op) == 1:
                    want = flat[:x] + op + flat[y:]
                elif a != b:
                    want = flat[:x] + flat[y:]
                elif op == "BackSpace":
                    want = flat if a[1] == 0 and lead else flat[:max(x - 1, 0)] + flat[x:]
                else:
                    want = flat[:x] + flat[x + 1:]
            t.tag_remove("sel", "1.0", "end")
            w._apply_marks_view()
            got = "\n".join("".join(c.ch for c in f.line(n).chars) for n in range(1, int(t.index("end-1c").split(".")[0]) + 1))
            # 行頭に打った・残った空白は、字下げの記号として隠れることがある
            assert got.replace(" ", "").replace("　", "") == want.replace(" ", "").replace("　", ""), (op, a, b, before, raw(w))
            after = raw(w)
            if after != before:
                w.on_undo()
                assert raw(w) == before, (op, a, b)
                w.on_redo()
                assert raw(w) == after
            done += 1
    assert done > 800
