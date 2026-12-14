"""検索と置換（Ctrl+F・Ctrl+H）。画面は1つで、すべてのシートを探し、見つかったシートに切り替える（Ver500。班長決定）。

シートの中で探す・選ぶ・置き換える所は、テキスト（下の FindMixin）とテーブル（table/find_ops.py）で、同じ名前の処理を持つ：
count_found・mark_found・clear_found・find_here・replace_here・replace_in_sheet。
"""
import re
import tkinter as tk
import unicodedata
from tkinter import ttk

from . import theme
from .undo import undoable

# 検索する文字列の前後から、いつも除く字（半角空白・ノーブレークスペース・タブ・改行）。全角空白は後ろだけ除く
_EDGE = "  \t\r\n"


def search_word(text):
    """検索する文字列を整える（2026-11-30 班長決定。VA Table の検索の直しを受けた）。

    PDF やチャットの画面から写した名前を貼ると、後ろに区切りの空白・改行が付いたり、目に見えない字（ゼロ幅スペース・
    BOM・方向の印など。Unicode の書式文字 Cf）が混じったりして、仮名化した語でも見つからなかった。そこで、目に見えない字を
    除き、前後の半角空白・タブ・改行を除き、後ろの全角空白を除く。前の全角空白は残す（「　原告」で字下げの段落を探す・
    置き換えるため）。除くと何も残らないとき（全角空白だけを探すなど）は、除かずに探す。置換後の文字列は整えない。"""
    word = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    word = word.strip(_EDGE).rstrip(_EDGE + "　")
    return word or text


class FindDialog(tk.Toplevel):
    """検索と置換の画面（メモ帳と同じく、開いたまま使える。2026-10-23 班長指示）。

    シートの中身は常に仮名なので、仮名化した語（実名）を入れると記号を探す・記号にする。［すべて置換］は、シートごとに Ctrl+Z
    1回で元に戻せる。
    ［検索］（Ctrl+F）では検索の欄とボタンだけを、［置換］（Ctrl+H）では置換の欄とボタンも出す（メモ帳・Word と同じ。
    2026-10-25 班長指摘。それまでは、どちらも同じ画面だった）。開いたまま、もう片方を押すと切り替わる。
    """

    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.transient(main)
        self.resizable(False, False)
        self.configure(background=theme.WINDOW_BG)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        self.find_var = tk.StringVar()
        self.replace_var = tk.StringVar()
        self.case_var = tk.BooleanVar(value=False)
        body = ttk.Frame(self, padding=(12, 12, 12, 4))
        body.pack(fill="both")
        ttk.Label(body, text="検索する文字列").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=2)
        self.find_entry = ttk.Entry(body, textvariable=self.find_var, width=36)
        self.find_entry.grid(row=0, column=1, sticky="we", pady=2)
        self.replace_label = ttk.Label(body, text="置換後の文字列")
        self.replace_label.grid(row=1, column=0, sticky="w", padx=(0, 8), pady=2)
        self.replace_entry = ttk.Entry(body, textvariable=self.replace_var, width=36)
        self.replace_entry.grid(row=1, column=1, sticky="we", pady=2)
        tk.Checkbutton(body, text="大文字と小文字を区別する", variable=self.case_var,
                       command=self.mark_all).grid(row=2, column=1, sticky="w", pady=(4, 0))
        buttons = ttk.Frame(body, padding=(12, 0, 0, 0))
        buttons.grid(row=0, column=2, rowspan=4, sticky="n")
        self.buttons = {}
        for r, (label, command, style) in enumerate((("次を検索", lambda: self.find(True), "Accent.TButton"),
                                                     ("前を検索", lambda: self.find(False), "TButton"),
                                                     ("置換", self.replace_one, "TButton"),
                                                     ("すべて置換", self.replace_all, "TButton"),
                                                     ("閉じる", self.close, "TButton"))):
            self.buttons[label] = b = ttk.Button(buttons, text=label, style=style, command=command, width=12)
            b.grid(row=r, column=0, sticky="we", pady=(0, 4))
        # 置換のときだけ出すもの
        self._replace_widgets = (self.replace_label, self.replace_entry, self.buttons["置換"], self.buttons["すべて置換"])
        self.replace_mode = None
        self.message = ttk.Label(self, style="Note.TLabel", padding=(12, 0, 12, 10))
        self.message.pack(fill="x")
        self.find_entry.bind("<Return>", lambda e: self.find(True))
        self.replace_entry.bind("<Return>", lambda e: self.replace_one())
        self.find_var.trace_add("write", lambda *a: self.mark_all())

    def show(self, initial, replace):
        if initial:
            self.find_var.set(initial)
        self._set_mode(replace)
        self.deiconify()
        self.lift()
        self.update_idletasks()
        if not getattr(self, "_placed", False):
            m = self.main
            x = m.winfo_rootx() + m.winfo_width() - self.winfo_reqwidth() - 40
            y = m.winfo_rooty() + 120
            self.geometry(f"+{max(x, 0)}+{y}")
            self._placed = True
        entry = self.replace_entry if replace and self.find_var.get() else self.find_entry
        entry.focus_set()
        entry.select_range(0, "end")
        self.mark_all()

    def _set_mode(self, replace):
        """検索だけの画面と、置換もする画面を切り替える。"""
        if replace == self.replace_mode:
            return
        self.replace_mode = replace
        self.title("置換" if replace else "検索")
        for w in self._replace_widgets:
            if replace:
                w.grid()
            else:
                w.grid_remove()

    def _pattern(self):
        """検索する文字列（re の形。なければ None）。仮名化した語（実名）で検索したときは、記号を探す（シートの中身は常に仮名。
        2026-10-24）。貼り付けた字の前後の空白・改行と、目に見えない字は除く（search_word）。"""
        word = self.main.session.dictionary.pseudonymize(search_word(self.find_var.get()))
        return re.compile(re.escape(word), 0 if self.case_var.get() else re.IGNORECASE) if word else None

    def _counts(self, pattern):
        """シートごとの、見つかった数。"""
        session = self.main.session
        if pattern is None:
            return [0] * len(session.sheets)
        return [self.main.dispatch("count_found", pattern) if s is session.sheet else s.count(pattern)
                for s in session.sheets]

    def mark_all(self):
        """今のシートの見つかった所に色を付け、件数を出す。文字列を変えたとき・シートを切り替えたときに呼ぶ。"""
        pattern = self._pattern()
        self.main.dispatch("clear_found")
        if pattern is not None:
            self.main.dispatch("mark_found", pattern)
        counts = self._counts(pattern)
        total, here = sum(counts), counts[self.main.session.current]
        text = f"{total} 件見つかりました。" if total else "見つかりません。"
        if total and len(counts) > 1:
            text = f"{total} 件見つかりました（このシートに {here} 件）。"
        self.message.configure(text=text if self.find_var.get() else "")

    def find(self, forward=True):
        """今の所の次（前）を探して選ぶ。今のシートの終わりまでになければ、次のシート（最後まで行ったら、初めのシート）に移る。"""
        pattern = self._pattern()
        if pattern is None:
            return False
        main = self.main
        if main.dispatch("find_here", pattern, forward, False):
            return True
        sheets, now = main.session.sheets, main.session.current
        step = 1 if forward else -1
        for k in range(1, len(sheets) + 1):             # 最後は、今のシートの端から
            at = (now + step * k) % len(sheets)
            if at != now and not sheets[at].count(pattern):
                continue
            main.show_sheet(at)
            if main.dispatch("find_here", pattern, forward, True):
                return True
        main.show_sheet(now)
        self.message.configure(text="見つかりません。")
        return False

    def replace_one(self):
        """選んでいる箇所が検索する文字列なら置き換え、次を検索する。"""
        pattern = self._pattern()
        if pattern is None:
            return
        self.main.dispatch("replace_here", pattern, self._replacement())
        self.find(True)
        self.mark_all()

    def replace_all(self):
        """すべてのシートの、見つかった所を置き換える（見ていたシートに戻る）。"""
        pattern = self._pattern()
        counts = self._counts(pattern)
        if not any(counts):
            self.message.configure(text="見つかりません。")
            return
        main, new = self.main, self._replacement()
        now, done = main.session.current, []
        for at in [k for k in range(len(counts)) if k != now] + [now]:
            if counts[at]:
                main.show_sheet(at)
                done.append(main.dispatch("replace_in_sheet", pattern, new))
        main.show_sheet(now)
        self.mark_all()
        undo = "Ctrl+Z で元に戻せます" if len(counts) == 1 else f"{len(done)} 枚のシート。シートごとに、Ctrl+Z で元に戻せます"
        self.message.configure(text=f"{sum(done)} 件を置換しました（{undo}）。")

    def _replacement(self):
        """置き換える文字列（仮名化した語なら記号にする。シートの中身は常に仮名）。"""
        return self.main.session.dictionary.pseudonymize(self.replace_var.get())

    def close(self):
        self.main.dispatch("clear_found")
        self.withdraw()
        self.main.focus_editor()


class FindMixin:
    """検索の画面を開く所と、テキストのシートの中の検索と置換（MainWindow に混ぜて使う）。"""

    def on_find(self, replace):
        """検索と置換の画面を開く（開いていれば前に出す）。テキストで選んでいる文字があれば、検索する文字列に入れる。"""
        self.commit_cell()
        selected = "" if self.table_active() else self._selection()
        if self._find_dialog is None or not self._find_dialog.winfo_exists():
            self._find_dialog = FindDialog(self)
        self._find_dialog.show(selected if "\n" not in selected else "", replace)

    def _open_find(self):
        """開いている検索の画面（なければ None）。"""
        d = self.__dict__.get("_find_dialog")
        return d if d is not None and d.winfo_exists() and d.winfo_viewable() else None

    def _found_places(self, pattern):
        """見つかった箇所 [(行, 始めの字, 終わりの字)] を、文書の初めから順に返す。行ごとに探す（Tk の検索と違い、［書式付き］で
        隠した記号の中も、そのまま探せる）。"""
        return [(n, m.start(), m.end()) for n, line in enumerate(self.raw_text().split("\n"), start=1)
                for m in pattern.finditer(line)]

    def count_found(self, pattern):
        return len(self._found_places(pattern))

    def mark_found(self, pattern):
        """見つかった所に色を付ける。"""
        places = self._found_places(pattern)
        if places:
            self.text.tag_add("found", *(at for n, a, b in places for at in (f"{n}.{a}", f"{n}.{b}")))

    def clear_found(self):
        self.text.tag_remove("found", "1.0", "end")
        self.text.tag_remove("found_current", "1.0", "end")

    def find_here(self, pattern, forward, from_edge):
        """選んでいる所（なければカーソル）の次（forward が偽なら前）の、見つかった所を選ぶ。from_edge なら、文章の端から探す。"""
        places = self._found_places(pattern)
        if not from_edge:
            at = ("sel.last" if forward else "sel.first") if self.text.tag_ranges("sel") else "insert"
            here = tuple(map(int, self.text.index(at).split(".")))
            places = [(n, a, b) for n, a, b in places if ((n, a) >= here if forward else (n, b) <= here)]
        if not places:
            return False
        n, start, end = places[0 if forward else -1]
        a, b = f"{n}.{start}", f"{n}.{end}"
        self.text.tag_remove("sel", "1.0", "end")
        self.text.tag_add("sel", a, b)
        # 検索の画面に入力の場所があるとエディターの選択の色が薄くなるので、今の1か所に別の色を付ける
        self.text.tag_remove("found_current", "1.0", "end")
        self.text.tag_add("found_current", a, b)
        self.text.mark_set("insert", b if forward else a)
        self.text.see(a)
        return True

    def replace_here(self, pattern, new):
        """選んでいる字が探す字なら、new に置き換える。"""
        if not self.text.tag_ranges("sel") or not pattern.fullmatch(self.text.get("sel.first", "sel.last")):
            return
        first = self.text.index("sel.first")
        with undoable(self.text):
            self.text.delete("sel.first", "sel.last")
            self.text.insert(first, new)
        self.text.mark_set("insert", f"{first}+{len(new)}c")

    def replace_in_sheet(self, pattern, new):
        """見つかった所をすべて new に置き換え、数を返す。Ctrl+Z 1回で、すべて元に戻る。"""
        places = self._found_places(pattern)
        with undoable(self.text):
            for n, a, b in reversed(places):
                self.text.delete(f"{n}.{a}", f"{n}.{b}")
                self.text.insert(f"{n}.{a}", new)
        return len(places)
