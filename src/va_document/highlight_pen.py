"""蛍光ペンの状態（［蛍光ペン］を押してから、マウスで範囲を選ぶ）。

メインの画面（app.MainWindow）の部品（mixin。editor_ops.EditorMixin が混ぜる）。self.text（tk.Text）・self.status・
self.highlight_button は MainWindow が持つ。

Word と同じく、字を選んでから［蛍光ペン］（Ctrl+Alt+H）を押せば、すぐ付ける。選ばずに押すと「蛍光ペンの状態」にし、
その後にマウスで選び終えるたびに、選んだ字に付ける（付いていれば外す）。もう一度押すか、Esc を押すか、字を直し始めると
やめる。その間、ボタンは押したままの色にし、マウスの形をペンにする（2026-11-30 班長指示。VA Table で 2026-11-30 に
作った働きを写した）。

蛍光ペンの状態では、Shift・Ctrl のクリックで選んだ範囲を広げず、ダブルクリック・トリプルクリックで語や行を選ばない
（どれも、ふつうのクリックとして扱う）。前に付けた範囲に、もう一度効いて外れてしまうため。
"""
import tkinter as tk

PEN_CURSOR = "pencil"           # 蛍光ペンの状態のマウスの形
TEXT_CURSOR = "xterm"           # ふだんのエディターのマウスの形（Tk の Text の既定）
PEN_STATUS = ("蛍光ペン：選んだ字に付けます（付いていれば外します）。やめるときは、もう一度［蛍光ペン］を押すか、"
              "Esc を押してください。")
# 字を直し始めたとみなすキー（字を打つキーのほかに）
_EDIT_KEYS = {"BackSpace", "Delete", "Return", "KP_Enter", "Tab"}
_CONTROL, _ALT = 0x4, 0x20000   # Tk の event.state の Ctrl・Alt（Windows）


class PenMixin:
    """蛍光ペンの状態（MainWindow に混ぜて使う）。"""

    def _init_pen(self):
        """self.text を作った直後に呼ぶ。"""
        self._pen = False
        t = self.text
        t.bind("<ButtonRelease-1>", self._on_pen_release, add="+")
        for seq in ("<Shift-Button-1>", "<Control-Button-1>", "<Double-Button-1>", "<Triple-Button-1>"):
            t.bind(seq, self._on_pen_plain_click)
        t.bind("<Key>", self._on_pen_key, add="+")

    @property
    def pen_on(self):
        return self._pen

    def on_highlight(self):
        """［蛍光ペン］（Ctrl+Alt+H）。字を選んでいれば、すぐ付ける（==文字== で囲む。既に囲まれていれば外す）。選んで
        いなければ、蛍光ペンの状態にする（蛍光ペンの状態で押せば、やめる）。蛍光ペンは、プレビューだけで黄色に塗り、
        保存する PDF と印刷には出さない（2026-10-24 班長指示）。"""
        if self._pen:
            self.set_pen(False)
            return
        if self.text.tag_ranges("sel"):
            self._wrap_highlight()
            return
        self.set_pen(True)

    def _wrap_highlight(self, release=None):
        """選んだ字に蛍光ペンを付ける・外す。F4 で繰り返せるように覚える（release は editor_ops.on_bold と同じ）。"""
        self.remember_toggle("蛍光ペン", self._toggle_wrap("==", release), self._wrap_highlight)

    def set_pen(self, on):
        """蛍光ペンの状態にする（on が偽なら、やめる）。"""
        if on == self._pen:
            return
        self._pen = on
        self.text.configure(cursor=PEN_CURSOR if on else TEXT_CURSOR)
        self.highlight_button.state(["pressed"] if on else ["!pressed"])
        self.status.configure(text=PEN_STATUS if on else "")
        if on:
            self.text.focus_set()

    def _on_pen_release(self, event):
        """蛍光ペンの状態で、マウスで選び終えたとき：選んだ字に付け（外し）、選んだ印を消して、黄色の地を見せる。"""
        if not self._pen or not self.text.tag_ranges("sel"):
            return None
        self._wrap_highlight()
        try:
            end = self.text.index("sel.last")
        except tk.TclError:
            end = self.text.index("insert")
        self.text.tag_remove("sel", "1.0", "end")
        self.text.mark_set("insert", end)
        return None

    def _on_pen_plain_click(self, event):
        """蛍光ペンの状態では、Shift・Ctrl のクリック、ダブルクリック、トリプルクリックを、ふつうのクリックとして扱う。
        蛍光ペンの状態でなければ、Tk のもとの働き（範囲を広げる・語を選ぶなど）にまかせる。"""
        if not self._pen:
            return None
        self.tk.call("tk::TextButton1", self.text, event.x, event.y)
        self.text.tag_remove("sel", "1.0", "end")
        return "break"

    def _on_pen_key(self, event):
        """Esc でやめる。字を直し始めたら（字を打つ・消す・改行する）、やめる（キーの働きは、そのまま行う）。"""
        if not self._pen:
            return None
        if event.keysym == "Escape":
            self.set_pen(False)
            return "break"
        if event.state & (_CONTROL | _ALT):
            return None             # Ctrl+Alt+H（もう一度押してやめる）などのショートカットキーは、その処理にまかせる
        if event.keysym in _EDIT_KEYS or (event.char and event.char.isprintable()):
            self.set_pen(False)
        return None
