"""テーブルだけの子の画面：まとめての仮名化・フィルタ・表題とヘッダーとフッター。シートの名前の画面は、どちらの種類のシートでも使う。
ほかの画面（仮名化・印刷など）は、テキストと同じもの（..dialogs）を使う。

子の画面の題名は、その画面でする事の名前とする（ツールの名前を付けない。標準 01「ウィンドウとメッセージの題名」）。
"""
import tkinter as tk
from tkinter import messagebox, ttk

from .. import theme
from ..dialogs import _Dialog, _TokenFields
from ..pseudonym import KINDS, NotRegistrable
from . import APP_NAME
from .normalize import normalize


class RegisterManyDialog(_Dialog, _TokenFields):
    """複数のセルの字（異なる語）を、まとめて仮名化するときの、種別と記号の字。記号の字の後ろに乱数の枝番を付ける
    （2026-11-29 班長指示）。result は (種別, 記号の字)。"""

    branched = True

    def __init__(self, parent, words, dictionary):
        super().__init__(parent, "仮名化")
        self.result = None
        body = ttk.Frame(self, padding=(16, 14, 16, 4))
        body.pack(fill="both")
        ttk.Label(body, text=f"選んだセルの {len(words)} 種類の字を仮名化します。種別を選び、記号の字を入れてください。"
                  ).pack(anchor="w")
        row = ttk.Frame(body)
        row.pack(anchor="w", fill="x", pady=(4, 6))
        self.words = tk.Listbox(row, height=min(len(words), 8), activestyle="none", exportselection=False,
                                relief="flat", highlightthickness=1, highlightbackground=theme.BORDER)
        for w in words:
            self.words.insert("end", w)
        self.words.pack(side="left", fill="x", expand=True)
        if len(words) > 8:
            bar = ttk.Scrollbar(row, orient="vertical", command=self.words.yview)
            self.words.configure(yscrollcommand=bar.set)
            bar.pack(side="left", fill="y")
        self.token_fields(body, dictionary, KINDS[0], "")
        ttk.Label(body, style="Note.TLabel", wraplength=420, justify="left",
                  text="字ごとに、記号の字の後ろに乱数の枝番を付けます。\n例：〔人名Ａ－４８２〕\n"
                       "同じ字は、選んでいないセル・表題・ヘッダー・フッターでも、すべて記号になります。"
                  ).pack(anchor="w", pady=(6, 0))
        self.buttons("仮名化する", self.ok)
        self.bind("<Return>", lambda e: self.ok())
        self.letters_box.focus_set()
        self.run()

    def ok(self):
        try:
            self.dictionary.check_base(self.kind.get(), self.letters.get())
        except NotRegistrable as e:
            messagebox.showerror(APP_NAME, str(e), parent=self)
            self.letters_box.focus_set()
            return
        self.result = self.kind.get(), self.letters.get()
        self.destroy()


class FilterDialog(_Dialog):
    """見出しの行の▼を押したときの、フィルタの画面。VA Case・VA Filing のフィルタの画面（common\\ui\\list_view.py の
    FilterPopup）と同じ作りに、並べ替えのボタンと、画面だけであることの注記を足したもの（2026-11-29 班長指示「揃える」）。

    値ごとにチェック（☑・☐）を付けて選ぶ。値を探す欄・すべて選ぶ・すべて外す・この列のフィルタを解除・OK・キャンセル。
    値が多くても速いよう、チェックボックスを並べず、一覧（Treeview）の行の頭の印で示す。
    result は ("asc"・"desc", None)、("filter", 出す値の集合)、("clear", None)。やめたら None。"""

    ON, OFF = "☑", "☐"
    BLANK_LABEL = "（空白）"

    def __init__(self, parent, column, values, checked):
        super().__init__(parent, "フィルタ")
        self.result = None
        self.values = list(values)
        self.checked = set(checked)
        self.resizable(False, True)
        bar = self.buttons("OK", self.accept)
        self.ok_button = bar.pack_slaves()[-1]
        ttk.Button(bar, text="この列のフィルタを解除", command=lambda: self.choose("clear", None)).pack(side="left")
        body = ttk.Frame(self, padding=(12, 10, 12, 0))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"列：{column}").pack(anchor="w", pady=(0, 6))
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(0, 8))
        for label, kind in (("昇順で並べ替え", "asc"), ("降順で並べ替え", "desc")):
            ttk.Button(row, text=label, command=lambda k=kind: self.choose(k, None)).pack(side="left", padx=(0, 6))
        ttk.Label(body, text="値を探す", style="Note.TLabel").pack(anchor="w")
        self.search_var = tk.StringVar(self)
        self.search_box = ttk.Entry(body, textvariable=self.search_var, width=30)
        self.search_box.pack(fill="x")
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(6, 4))
        ttk.Button(row, text="すべて選ぶ", command=lambda: self.set_all(True)).pack(side="left")
        ttk.Button(row, text="すべて外す", command=lambda: self.set_all(False)).pack(side="left", padx=(6, 0))
        row = ttk.Frame(body)
        row.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(row, show="tree", selectmode="browse", height=14)
        self.tree.column("#0", width=round(300 * max(1.0, self.winfo_fpixels("1i") / 96)))
        scroll = ttk.Scrollbar(row, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.bind("<ButtonRelease-1>", self.on_click)
        self.tree.bind("<space>", lambda e: (self.toggle(self.tree.focus()), "break")[1])
        self.note = ttk.Label(body, text="", style="Note.TLabel")
        self.note.pack(anchor="w", pady=(4, 0))
        ttk.Label(body, style="Note.TLabel", justify="left", wraplength=360,
                  text="フィルタは画面だけのものです。PDF・印刷と構文ファイル（AI に渡すもの）には、すべての行が出ます。"
                  ).pack(anchor="w", pady=(4, 0))
        self.bind("<Return>", lambda e: self.accept())
        self.search_var.trace_add("write", lambda *a: self.fill())
        self.fill()
        self.run()

    def run(self):
        """マウスの所に出す（画面の下や右にはみ出すときは、内側に寄せる）。"""
        self.update_idletasks()
        x, y = self.winfo_pointerx() - 20, self.winfo_pointery() + 10
        x = max(0, min(x, self.winfo_screenwidth() - self.winfo_reqwidth()))
        y = max(0, min(y, self.winfo_screenheight() - self.winfo_reqheight() - 60))
        self.geometry(f"+{x}+{y}")
        self.grab_set()
        self.search_box.focus_set()
        self.wait_window()

    def label(self, value):
        return value if value else self.BLANK_LABEL

    def shown_values(self):
        """値を探す欄の語に当てはまる値（異字体・かな・全角半角などは同じとする。normalize.py）。"""
        q = normalize(self.search_var.get().strip())
        return [v for v in self.values if not q or q in normalize(self.label(v))]

    def _item_text(self, value):
        return f"{self.ON if value in self.checked else self.OFF}  {self.label(value)}"

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        for v in self.shown_values():
            self.tree.insert("", "end", iid=str(self.values.index(v)), text=self._item_text(v))
        self._update_ok()

    def on_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "tree":
            self.toggle(self.tree.identify_row(event.y))

    def toggle(self, item):
        if not item:
            return
        value = self.values[int(item)]
        self.checked ^= {value}
        self.tree.item(item, text=self._item_text(value))
        self._update_ok()

    def set_all(self, on):
        """いま見えている値（値を探す欄で絞っていれば、その値）を、すべて選ぶ・外す。"""
        shown = set(self.shown_values())
        self.checked = self.checked | shown if on else self.checked - shown
        self.fill()

    def _update_ok(self):
        n = len(self.checked & set(self.values))
        self.note.configure(text=f"{len(self.values)} 個の値のうち {n} 個を選んでいます")
        self.ok_button.state(["!disabled"] if n else ["disabled"])      # 何も選ばないと、1行も出なくなるため

    def choose(self, kind, value):
        self.result = (kind, value)
        self.destroy()

    def accept(self):
        chosen = self.checked & set(self.values)
        if not chosen:
            return
        if chosen == set(self.values):          # すべて選んだら、その列のフィルタを外す
            self.choose("clear", None)
        else:
            self.choose("filter", chosen)


class AreaDialog(_Dialog):
    """ヘッダー・フッター（ページの上・下の余白に出す字）と、表題を決める。result は (字, 配置の記号)（やめたら None）。
    字は1行。消すときは、空にして［OK］を押す。align が None なら、配置は選ばせない（表題。文書の種類で決まる）。
    register(画面, 選んだ字, 欄の字) を渡すと、［選択範囲を仮名化…］を出す（表の外の字にしかない実名も、仮名化できるように
    するため）。返り値は、仮名化した後の欄の字（しなければ None）。"""

    ALIGNS = (("左", ""), ("中央", ":-: "), ("右", "--: "))

    def __init__(self, parent, title, text, align, note, register=None):
        super().__init__(parent, title)
        self.result = None
        body = ttk.Frame(self, padding=(16, 14, 16, 4))
        body.pack(fill="both")
        self.text = tk.StringVar(value=text)
        self.box = box = ttk.Entry(body, textvariable=self.text, width=56, exportselection=False)
        box.pack(anchor="w", fill="x")
        self.register = register
        if register is not None:
            ttk.Button(body, text="選択範囲を仮名化…", style="Small.TButton", command=self.on_register
                       ).pack(anchor="w", pady=(6, 0))
        self.align = tk.StringVar(value=align or "")
        if align is not None:
            row = ttk.Frame(body)
            row.pack(anchor="w", pady=(8, 0))
            ttk.Label(row, text="配置").pack(side="left", padx=(0, 8))
            for label, mark in self.ALIGNS:
                ttk.Radiobutton(row, text=label, value=mark, variable=self.align).pack(side="left", padx=(0, 6))
        ttk.Label(body, text=note, style="Note.TLabel", justify="left").pack(anchor="w", pady=(8, 0))
        self.buttons("OK", self.accept)
        self.bind("<Return>", lambda e: self.accept())
        box.focus_set()
        box.icursor("end")
        self.run()

    def on_register(self):
        selected = self.box.selection_get() if self.box.selection_present() else ""
        new = self.register(self, selected, self.text.get())
        self.grab_set()                     # 仮名化の画面を閉じた後、この画面に操作を戻す
        if new is not None:
            self.text.set(new)
        self.box.focus_set()
        self.box.icursor("end")

    def accept(self):
        self.result = (self.text.get().strip(), self.align.get())
        self.destroy()


class NameDialog(_Dialog):
    """シートの名前を決める。check(名前) が理由の文を返したら、知らせて画面に戻る。result は名前（やめたら None）。"""

    def __init__(self, parent, title, name, check):
        super().__init__(parent, title)
        self.result = None
        self.check = check
        body = ttk.Frame(self, padding=(16, 14, 16, 4))
        body.pack(fill="both")
        row = ttk.Frame(body)
        row.pack(anchor="w")
        ttk.Label(row, text="シートの名前").pack(side="left", padx=(0, 8))
        self.name = tk.StringVar(value=name)
        box = ttk.Entry(row, textvariable=self.name, width=32)
        box.pack(side="left")
        ttk.Label(body, text="シートの名前は、構文ファイルにも書きます（AI に渡ります）。実名を入れないでください。",
                  style="Note.TLabel").pack(anchor="w", pady=(6, 0))
        self.buttons("OK", self.accept)
        self.bind("<Return>", lambda e: self.accept())
        box.select_range(0, "end")
        box.focus_set()
        self.run()

    def accept(self):
        name = self.name.get().strip()
        why = self.check(name)
        if why:
            messagebox.showerror(APP_NAME, why, parent=self)
            return
        self.result = name
        self.destroy()
