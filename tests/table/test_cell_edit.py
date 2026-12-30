"""セルの入力欄の、［書式付き］のままの編集（table\\cell_edit.py。2026-12-19 班長決定）の試験。"""
import random

import pytest

from va_document.table import marks
from va_document.table.cell_edit import read_line


def open_cell(app, text, n=1, k=None, k2=None):
    """セルに text を入れ、入力欄を開いて、n 行目の見える k 字目の後ろ（なければ終わり）にカーソルを置く（k2 まで選ぶ）。"""
    g = app.grid
    g.cancel_edit()
    app.current_sheet.set_text(0, 0, text)
    g.select(0, 0)
    g.begin_edit()
    ce = g.cell_edit
    if k is not None:
        ce.put_caret(n, k)
    if k2 is not None:
        g.editor.tag_add("sel", f"{n}.{ce.column(n, k)}", f"{n}.{ce.column(n, k2)}")
    return g, ce


def shown(ed):
    return "".join(c for i, c in enumerate(ed.get("1.0", "end-1c")) if "view_hidden" not in ed.tag_names(f"1.0+{i}c"))


def key(ce, name):
    if len(name) == 1:
        ce.insert_char(name)
    else:
        ce.settle()
        if (ce.backspace if name == "BackSpace" else ce.delete)() is None:
            ce.text.delete("insert-1c" if name == "BackSpace" else "insert")
        ce.settle()


def test_image_size_can_be_edited(app):
    """図の記号の大きさ（{3行2列}）の数字を、［書式付き］のまま直せる（テキストの画像と同じ。2026-12-31 班長指摘）。"""
    text = "字[IMAGE 1]{3行2列}"
    for old, digits, want in (("3行", ("BackSpace", "1", "2"), "字[IMAGE 1]{12行2列}"), ("2列", ("BackSpace", "4"), "字[IMAGE 1]{3行4列}")):
        g, ce = open_cell(app, text, 1, text.index(old) + 1)
        for name in digits:
            key(ce, name)
            assert shown(g.editor) == g.editor.get("1.0", "end-1c")
        assert g.editor.get("1.0", "end-1c") == want
        g.cancel_edit()


def test_marks_are_hidden(app):
    g, ce = open_cell(app, ":-: **太字**と==蛍光==\n*点*[均等]{5}[IMAGE 1]")
    ed = g.editor
    assert shown(ed) == "太字と蛍光\n点均等[IMAGE 1]"
    assert "bold" in ed.tag_names("1.6") and "bold" not in ed.tag_names("1.10")
    assert ed.tag_cget("view_align", "justify") == "center"
    app.win.marks_var.set(True)                     # ［構文］では、記号を出す
    app.win.on_toggle_marks()
    if g.cell_edit is None:
        g.begin_edit()
    assert shown(g.editor) == ":-: **太字**と==蛍光==\n*点*[均等]{5}[IMAGE 1]"
    app.win.marks_var.set(False)
    app.win.on_toggle_marks()
    g.cancel_edit()


@pytest.mark.parametrize("text, at, keys, want", [
    ("前**太字**後", (1, 3), ["BackSpace"], "前**太**後"),
    ("前**太**後", (1, 2), ["BackSpace"], "前後"),
    ("**太**", (1, 1), ["字"], "**太字**"),
    (":-: 中央", (1, 0), ["BackSpace"], "中央"),
    (":-: :^: 中央", (1, 0), ["BackSpace"], ":-: 中央"),
    (":-: 中央", (1, 2), ["BackSpace", "BackSpace", "新"], ":-: 新"),
    ("[均等]{5}", (1, 1), ["BackSpace"], "[等]{5}"),
    ("甲\n**乙**", (2, 0), ["BackSpace"], "甲**乙**"),
    ("*点*", (1, 1), ["3"], "*点*3"),
])
def test_keys(app, text, at, keys, want):
    g, ce = open_cell(app, text, *at)
    for k in keys:
        key(ce, k)
    assert g.editor_text() == want
    g.commit_edit()
    assert app.current_sheet.text(0, 0) == want


def test_new_line_and_empty(app):
    g, ce = open_cell(app, ":-: **太字**", 1, 1)
    ce.new_line()
    assert g.editor_text() == ":-: **太**\n**字**"
    g, ce = open_cell(app, ":-: 中央", 1, 0)        # 初めの行の頭で改行しても、配置の記号は初めに残す
    ce.new_line()
    assert g.editor_text() == ":-: \n中央"
    g, ce = open_cell(app, ":-: 中央", 1, 0, 2)
    key(ce, "Delete")
    g.commit_edit()
    assert app.current_sheet.text(0, 0) == ""       # 見えない記号だけを残さない


def test_buttons_on_part(app):
    g, ce = open_cell(app, "**太字だ**", 1, 1, 2)
    app.on_wrap("**")
    assert g.editor_text() == "**太**字**だ**"
    app.on_wrap("**")
    assert g.editor_text() == "**太字だ**"
    g, ce = open_cell(app, "[均等]{5}", 1, 0, 1)    # 均等割付の一部の太字は、均等割付の全体に付ける
    app.on_wrap("**")
    assert g.editor_text() == "**[均等]{5}**"
    app.on_distribute()
    assert g.editor_text() == "**均等**"
    g.cancel_edit()


def test_paste(app):
    g, ce = open_cell(app, "**太字**", 1, 1)
    app.win.clipboard_clear()
    app.win.clipboard_append("一\n二")
    ce._on_paste()
    assert g.editor_text() == "**太**一\n二**字**"
    g.cancel_edit()


def test_read_line_is_same_as_drawn():
    """入力欄の読み方は、表に描く読み方（marks.runs）と同じ。"""
    rnd = random.Random(1)
    for _ in range(3000):
        s = "".join(rnd.choice(["甲", "乙", " ", "*", "**", "==", "[", "]{3}", "[丙丁]{4}", "[IMAGE 1]", "a"])
                    for _ in range(rnd.randint(1, 9)))
        drawn = [(c, r.bold, r.dots, r.highlight, r.distribute) for r in marks.runs(s, images=True) if not r.image for c in r.text]
        at = {k for m in marks.IMAGE_RE.finditer(s) for k in range(m.start(), m.end())}
        got = [(c.ch, "**" in c.marks, "*" in c.marks, "==" in c.marks,
                next((m[2] for m in c.marks if not isinstance(m, str)), 0)) for c in read_line(s) if c.col not in at]
        assert got == drawn, s


def test_random_edits(app):
    rnd = random.Random(20261219)
    atoms = ["甲", "乙", " ", "**丙丁**", "==戊己==", "*庚辛*", "**子==丑==寅**", "[卯辰]{4}"]
    for _ in range(60):
        text = rnd.choice(["", ":-: ", "->2 "]) + "甲" + "".join(rnd.choice(atoms) for _ in range(rnd.randint(0, 5)))
        g, ce = open_cell(app, text)
        for _ in range(12):
            ce.forget()
            n, plain = len(ce.line(1).chars), "".join(c.ch for c in ce.line(1).chars)
            a, b = sorted((rnd.randint(0, n), rnd.randint(0, n)))
            if rnd.random() < 0.5:
                b = a
            if any(c in plain for c in "*=[]"):
                break
            ce.put_caret(1, a)
            if a != b:
                g.editor.tag_add("sel", f"1.{ce.column(1, a)}", f"1.{ce.column(1, b)}")
            op, before, lead = rnd.choice(["字", "a", "BackSpace", "Delete", "**", "*", "==", "["]), g.editor_text(), ce.line(1).lead
            if op in ("**", "*", "==", "["):
                want = plain
                if a != b:
                    ce.toggle(op)
            else:
                key(ce, op)
                want = (plain[:a] + op + plain[b:] if len(op) == 1 else plain[:a] + plain[b:] if a != b else
                        plain if op == "BackSpace" and a == 0 else
                        plain[:a - 1] + plain[a:] if op == "BackSpace" else plain[:a] + plain[a + 1:])
            g.editor.tag_remove("sel", "1.0", "end")
            assert "".join(c.ch for c in ce.line(1).chars) == want, (op, a, b, before, g.editor_text())
    g.cancel_edit()
