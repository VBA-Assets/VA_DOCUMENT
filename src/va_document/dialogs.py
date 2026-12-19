"""確認の画面（仮名化・外で書き換えられた・記号の元の語・内容証明・オプション・AI への指示・
印刷）。

テキストとテーブルの両方で使う画面は、文の中の言葉（「エディター」か「表」か）だけが違うので、言葉を Words にまとめ、
画面の words で切り替える（Ver500 で、VA Table の同じ画面を1つにした）。テーブルだけの画面は table\\dialogs.py。"""
import tkinter as tk
from dataclasses import dataclass
from tkinter import messagebox, ttk

from . import APP_NAME, errors, theme
from .pseudonym import (CLOSE, KINDS, OPEN, TOKEN_RE, Entry, NotRegistrable, is_token, letters_to_number, make_token,
                        normalize_label, normalize_token, token_label, trim_selection)


@dataclass(frozen=True)
class Words:
    """子の画面の文のうち、テキストとテーブルで違う言葉。"""
    rename: str             # 元の語を直すと、どこの記号が変わるか
    tokens: str             # 記号が出ている所
    earlier: str            # 記号をそろえる相手
    outside_name: str       # 外で書き換えられたものの呼び方
    target: str             # 取り込む先
    changed: str            # 変わった所の示し方
    current: str            # 今の中身
    missing_place: str      # 元の語の分からない記号が入る所
    occurrences: str        # 記号に置き換わる所を数える範囲
    prompt_for: str         # AI への指示を使うもの
    print_note: str = ""    # 印刷の大きさの説明に足す字


TEXT_WORDS = Words("文章", "テキスト", "前の書面", "構文ファイル（VAMD）が、VA Documentの外", "テキスト",
                   "変わった段落は右の青い線で示", "テキストの文章", "テキスト", "今の文章", "文書")
TABLE_WORDS = Words("表", "表", "前の表", "構文ファイル（VAMD）が、VA Documentの外", "表",
                    "変わったセルは右上の青い印で示", "今の表", "表", "今の表", "表", "（向きは、レイアウトの「向き」のとおり）")


class _Dialog(tk.Toplevel):
    words = TEXT_WORDS

    def __init__(self, parent, title):
        super().__init__(parent)
        win = parent
        while win is not None and not hasattr(type(win), "table_active"):
            win = win.master
        if win is not None and win.table_active():      # 今のシートがテーブルなら、テーブルの言葉にする
            self.words = TABLE_WORDS
        self.title(title)
        self.transient(parent)
        self.configure(background=theme.WINDOW_BG)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda e: self.cancel())

    def run(self):
        self.update_idletasks()
        parent = self.master.winfo_toplevel()
        x = parent.winfo_rootx() + max((parent.winfo_width() - self.winfo_reqwidth()) // 2, 0)
        y = parent.winfo_rooty() + max((parent.winfo_height() - self.winfo_reqheight()) // 3, 0)
        self.geometry(f"+{x}+{y}")
        outer = self.grab_current()             # この画面を開いた画面（オプションから開いた「AI への指示」など）
        self.grab_set()
        # キーの入力先をこの画面に移す（後ろの欄に残ると、Esc がこの画面に届かず、閉じられない。2026-12-19 班長指摘）。
        # 画面の中の欄を選んであれば、そのままにする
        if self.focus_lastfor() is self:
            self.focus_set()
        self.wait_window()
        if outer is not None and outer.winfo_exists():      # 閉じたら、操作とキーの入力先を、開いた画面に戻す
            outer.grab_set()
            outer.focus_lastfor().focus_set()

    def cancel(self):
        self.destroy()

    def buttons(self, ok_text, ok_command, cancel_text="キャンセル"):
        bar = ttk.Frame(self, padding=(12, 8, 12, 12))
        bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text=cancel_text, command=self.cancel).pack(side="right")
        ok = ttk.Button(bar, text=ok_text, style="Accent.TButton", command=ok_command)
        ok.pack(side="right", padx=(0, 8))
        return bar


class _TokenFields:
    """種別と記号の字の欄（仮名化・一覧の変更の画面で使う）。記号の字は自動で入れず、利用者が必ず打つ（2026-10-25 班長決定。
    「自分の側はＡから、相手の側はＸから」・番号・漢字など、文書をまたいで同じ人に同じ記号を付けられる
    ように。英字・数字・漢字などを使え、字数の制限はない。はじめは英字を選ぶボタンだったが、同じ日に打ち込む欄に戻した）。"""

    branched = False        # 記号の字の後ろに乱数の枝番を付ける画面か（RegisterManyDialog）

    def token_fields(self, body, dictionary, kind, letters, keep=None):
        self.dictionary, self.keep = dictionary, keep
        self.kind = tk.StringVar(value=kind)
        self.letters = tk.StringVar(value=letters)
        row = ttk.Frame(body)
        row.pack(anchor="w", fill="x", pady=(4, 0))
        ttk.Label(row, text="種別").pack(side="left", padx=(0, 8))
        for k in KINDS:
            ttk.Radiobutton(row, text=k, value=k, variable=self.kind).pack(side="left", padx=(0, 6))
        row = ttk.Frame(body)
        row.pack(anchor="w", fill="x", pady=(8, 0))
        ttk.Label(row, text="記号の字").pack(side="left", padx=(0, 8))
        self.letters_box = ttk.Entry(row, textvariable=self.letters, width=16)
        self.letters_box.pack(side="left")
        self.preview = ttk.Label(row, text="")
        self.preview.pack(side="left", padx=(12, 0))
        ttk.Label(body, text="英字・数字・漢字などを使えます（例：Ａ、１、甲）。", style="Note.TLabel"
                  ).pack(anchor="w", pady=(4, 0))
        self.used_label = ttk.Label(body, text="", style="Note.TLabel", wraplength=420, justify="left")
        self.used_label.pack(anchor="w", pady=(6, 0))
        self.kind.trace_add("write", lambda *a: self._show())
        self.letters.trace_add("write", lambda *a: self._show())
        self._show()

    def _show(self):
        kind, letters = self.kind.get(), self.letters.get()
        branch = "－（乱数）" if self.branched else ""
        self.preview.configure(text=f"記号：〔{kind}{normalize_label(letters) or '？'}{branch}〕")
        mine = self.keep.token if self.keep is not None else None
        current = {e.token: e.word for e in self.dictionary.entries.values()}
        in_use, released, branches = [], [], {}
        # 英字の記号を Ａ・Ｂ…ＡＡ の順に先に、ほかの字の記号を後に並べる。枝番の付いた記号は、字ごとにまとめる（多くの
        # セルを仮名化すると、画面が縦に伸びるため）
        for label in sorted(self.dictionary.used[kind], key=lambda x: (letters_to_number(x) == 0, letters_to_number(x), x)):
            base, dash, _ = label.partition("－")
            if dash and (self.keep is None or make_token(kind, label) != self.keep.token):
                branches[base] = branches.get(base, 0) + 1
                continue
            token = make_token(kind, label)
            if token == mine:
                continue
            if token in current:
                in_use.append(f"{token}（{current[token]}）")
            else:
                before = self.dictionary.released.get(token)
                released.append(f"{token}（{before}）" if before else token)
        # 記号ごとに改行する（Tk の折り返しは、記号の途中や括弧の中でも切れるため）
        lines = []
        for base, count in branches.items():
            in_use.append(f"{OPEN}{kind}{base}－…{CLOSE}（枝番の記号 {count} 個）")
        if in_use:
            lines += ["この文書で使っている記号（使えません）："] + ["　" + x for x in in_use]
        if released:
            lines += ["解除した記号（別の語に付けるときは確かめます）："] + ["　" + x for x in released]
        self.used_label.configure(text="\n".join(lines) if lines else "この文書で、この種別の記号はまだ使っていません。")

    def target_word(self):
        """記号を付ける語（解除した記号を別の語に付けるかを確かめるため）。"""
        raise NotImplementedError

    def checked_token(self):
        """選んだ種別・記号の字で記号を作れるかを確かめ、(種別, 記号の字) を返す。作れなければ理由を知らせて None
        （画面は閉じない）。解除した記号を別の語に付けるときは、付けるかを尋ねる（2026-10-25 班長決定）。"""
        try:
            token = self.dictionary.check_token(self.kind.get(), self.letters.get(), keep=self.keep)
        except NotRegistrable as e:
            messagebox.showerror(APP_NAME, str(e), parent=self)
            self.letters_box.focus_set()
            return None
        if self.keep is None or token != self.keep.token:
            warning = self.dictionary.reuse_warning(token, self.target_word())
            if warning and not messagebox.askyesno(APP_NAME, warning, parent=self):
                self.letters_box.focus_set()
                return None
        return self.kind.get(), self.letters.get()


class EntryDialog(_Dialog, _TokenFields):
    """仮名化の画面（Ver510。2026-12-18 班長決定。それまでの「仮名化」と「記号・元の語の変更」の2つの画面を1つにした）。

    ［選択範囲を仮名化］と、仮名リストの行のダブルクリックで開く。欄は「元の語」「種別」「記号の字」で、どの開き方でも同じ並びとし、
    どの欄もいつでも直せる。開いたときに入れておく値だけが、開き方で違う。
    ・selected：選んだ字。記号の形なら種別と記号の字に、そうでなければ元の語に入れる（仮名リストにあれば、もう一方も埋める）。
    ・entry：仮名リストにある語（Entry）。元の語・種別・記号の字を埋め、［解除］を押せるようにする。
    ・planner(元の語, 種別, 記号の字)：(画面の下に出す文, 記号, 解除した記号を付けるかを確かめるか) を返す。結べなければ
      NotRegistrable（理由を知らせて画面を閉じない）。文書は変えない。
    result は (元の語, 種別, 記号の字)・UNREGISTER・None（キャンセル）。"""

    def __init__(self, parent, dictionary, selected="", entry=None, planner=None):
        super().__init__(parent, "仮名化")
        self.result = None
        self.entry, self.planner = entry, planner
        self.selected = trim_selection(selected or "")
        self.selected_token = normalize_token(self.selected) if is_token(self.selected) else ""
        if entry is not None:
            word, kind, letters = entry.word, entry.kind, token_label(entry.token) or ""
        elif self.selected_token:
            word, kind, letters = "", TOKEN_RE.fullmatch(self.selected_token).group(1), token_label(self.selected_token)
        else:
            word, kind, letters = self.selected, KINDS[0], ""
        body = ttk.Frame(self, padding=(16, 14, 16, 4))
        body.pack(fill="both")
        # 文ごとに改行する（Tk の折り返しは、「PDF」の後の空白でも切れるため）
        head = (f"{entry.token}（{entry.word}）の、元の語と記号を変えます。" if entry is not None else
                "元の語には、プレビューと PDF に出す語（実名）を入れます。\n種別を選び、記号の字を入れてください。")
        ttk.Label(body, text=head, justify="left").pack(anchor="w", pady=(0, 8))
        row = ttk.Frame(body)
        row.pack(anchor="w", fill="x")
        ttk.Label(row, text="元の語").pack(side="left", padx=(0, 8))
        self.word = tk.StringVar(value=word)
        box = ttk.Entry(row, textvariable=self.word, width=36)
        box.pack(side="left", fill="x", expand=True)
        # 選んだ記号は、使っている記号・解除した記号の一覧に出さない（これから元の語を入れる記号なので）
        keep = entry if entry is not None else (Entry("", kind, self.selected_token) if self.selected_token else None)
        self.token_fields(body, dictionary, kind, letters, keep=keep)
        self.note = ttk.Label(body, text="", style="Note.TLabel", wraplength=440, justify="left")
        if entry is None:                   # 仮名リストにある語では、下の決まった説明を出す
            self.note.pack(anchor="w", pady=(8, 0))
        else:
            # 文ごとに改行する（Tk の折り返しは行頭の禁則を守らず、「AI」の後の空白でも切れるため）
            ttk.Label(body, text=f"元の語を直すと、{self.words.rename}の中のこの記号は、すべて新しい語になります（誤字の訂正など）。\n"
                      f"記号を変えると、{self.words.tokens}の記号も変わります（{self.words.earlier}と記号をそろえるときなど）。\n"
                      "AI の前の回答にある前の記号は、取り込むときに「仮名化する語の一覧にない記号」として知らせます。",
                      style="Note.TLabel", justify="left").pack(anchor="w", pady=(8, 0))
        bar = self.buttons("変更", self.ok)
        # ［解除］は、［変更］［キャンセル］から離して左端に置く。仮名リストにある語のときだけ押せる
        self.unregister_button = ttk.Button(bar, text="解除", command=self.unregister,
                                            state="normal" if entry is not None else "disabled")
        self.unregister_button.pack(side="left")
        self.bind("<Return>", lambda e: self.ok())
        for var in (self.word, self.kind, self.letters):
            var.trace_add("write", lambda *a: self._show_plan())
        self._show_plan()
        # 最初に打つ欄に、字を打てる状態で開く（語を選んだときは記号の字、記号を選んだとき・何も選ばないときは元の語）
        if entry is None and self.selected and not self.selected_token:
            self.letters_box.focus_set()
        else:
            box.select_range(0, "end")
            box.focus_set()
        self.run()

    def _plan(self):
        return self.planner(self.word.get(), self.kind.get(), self.letters.get())

    def _show_plan(self):
        """［変更］を押すと何が起きるかを、画面の下に出す（結べないあいだは出さない。理由は［変更］を押したときに知らせる）。"""
        if self.planner is None:
            return
        try:
            text = self._plan()[0]
        except (NotRegistrable, ValueError, KeyError):
            text = ""
        # 空白で折り返さないようにする（記号の前後の空白で切れると、読みにくいため。字の数で折り返す）
        self.note.configure(text=text.replace(" ", "\u00a0"))

    def target_word(self):
        return self.word.get()

    def ok(self):
        try:
            _, token, ask_reuse = self._plan() if self.planner else ("", None, False)
        except NotRegistrable as e:
            messagebox.showerror(APP_NAME, str(e), parent=self)
            return
        if ask_reuse:
            warning = self.dictionary.reuse_warning(token, self.word.get())
            if warning and not messagebox.askyesno(APP_NAME, warning, parent=self):
                self.letters_box.focus_set()
                return
        self.result = (self.word.get(), self.kind.get(), self.letters.get())
        self.destroy()

    def unregister(self):
        """仮名化を解除する（記号は元の語に戻る）。［いいえ］なら画面に戻る。"""
        e = self.entry
        if e is not None and messagebox.askyesno(APP_NAME, f"「{e.word}」（{e.token}）の仮名化を解除しますか？\n"
                                                 f"{self.words.tokens}の記号は、元の語に戻ります。", parent=self):
            self.result = UNREGISTER
            self.destroy()


# 仮名化の画面で［解除］を押したときの result
UNREGISTER = "unregister"


class _ChoiceDialog(_Dialog):
    """説明と、いくつかのボタンから1つを選ぶ画面。result は選んだ値（右端のボタン・Esc なら None）。"""

    WRAP = 640              # 説明を折り返す幅（画素）

    def choices(self, message, options, cancel_text):
        """options は (ボタンの字, 値) の並び（左から。先頭を主なボタンにする）。"""
        self.result = None
        body = ttk.Frame(self, padding=(16, 14, 16, 4))
        body.pack(fill="both")
        ttk.Label(body, text=message, justify="left", wraplength=self.WRAP).pack(anchor="w")
        bar = ttk.Frame(self, padding=(12, 10, 12, 12))
        bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text=cancel_text, command=self.cancel).pack(side="right")
        for k, (text, value) in reversed(list(enumerate(options))):
            ttk.Button(bar, text=text, command=lambda v=value: self.choose(v),
                       style="TButton" if k else "Accent.TButton").pack(side="right", padx=(0, 8))
        self.run()

    def choose(self, value):
        self.result = value
        self.destroy()


class ChangedOutsideDialog(_ChoiceDialog):
    """構文ファイルが外で書き換えられたことを知らせ、どうするかを尋ねる。result は "import"・"overwrite"・None。
    names は、書き換えられたシートの名前（シートが1つだけの文書では空）。"""

    WRAP = 760

    def __init__(self, parent, at_save, names=()):
        super().__init__(parent, "構文ファイルが書き換えられています")
        w = self.words
        msg = (f"{w.outside_name}で書き換えられています"
               "（テキストエディターで直した、AI の回答を上書き保存した、など）。\n"
               + (f"書き換えられたシート：{'、'.join(f'「{n}」' for n in names)}\n" if names else ""))
        if at_save:
            msg += ("このまま保存すると、外で書き換えた中身は消えます。\n"
                    f"［取り込む］：外で書き換えた中身を{w.target}に取り込んでから保存します（{w.changed}します）。\n"
                    f"［上書きする］：外で書き換えた中身を捨てて、{w.current}で保存します。")
        else:
            msg += f"外で書き換えた中身を、{w.target}に取り込みますか？（{w.changed}し、Ctrl+Z で元に戻せます）"
        self.choices(msg, [("取り込む", "import")] + [("上書きする", "overwrite")] * at_save, "キャンセル" if at_save else "取り込まない")


class InUseDialog(_ChoiceDialog):
    """開こうとした文書が、ほかで編集中のとき（editing.InUse）に、どうするかを尋ねる（設計書の5.6。2026-12-14 班長決定）。result は
    opening.VIEW（閲覧だけ）・opening.TAKE（印を外して開く）・None（開かない）。"""

    def __init__(self, parent, in_use):
        from .opening import TAKE, VIEW
        super().__init__(parent, "編集中の文書")
        since = f"{in_use.since.month}月{in_use.since.day}日 {in_use.since:%H:%M}"
        view = "［閲覧だけで開く］：見ることと印刷はできますが、保存はできません。"
        if in_use.here:         # このパソコンの別の画面で、確かに開いている：印は外せない
            self.choices(f"この文書は、このパソコンの別の VA Document で編集中です（{since} から）。\n\n{view}",
                         [("閲覧だけで開く", VIEW)], "開かない")
            return
        self.choices(f"この文書は、ほかのパソコンで編集中です（{since} から）。\n\n{view}\n"
                     "［編集中の印を外して開く］：だれも編集していないのに、この知らせが出るときに使います（パソコンの電源が急に切れた"
                     "ときなどに、印が残ることがあります）。編集している人がいないことを、先に確かめてください。",
                     [("閲覧だけで開く", VIEW), ("編集中の印を外して開く", TAKE)], "開かない")


class SheetsMissingDialog(_ChoiceDialog):
    """一部のシートの構文ファイルが見つからないとき（opening.SheetsMissing）に、どうするかを尋ねる（設計書の3.4。2026-12-14
    班長決定）。result は opening.REBUILD（PDF から作り直す）・opening.SKIP（あるシートだけを開く）・None。"""

    def __init__(self, parent, missing):
        from .opening import REBUILD, SKIP
        super().__init__(parent, "構文ファイルが見つかりません")
        message = f"この文書の {missing.total} 枚のシートのうち、次の構文ファイルが見つかりません：\n" + "、".join(missing.names)
        options = [("あるシートだけを開く", SKIP)]
        if missing.can_rebuild:
            options.insert(0, ("PDF から作り直す", REBUILD))
            # \u00a0：ボタンの名前の中で、行が分かれないようにする
            message += ("\n\n［PDF\u00a0から作り直す］：見つからないシートを、書式付きファイル（PDF）から作り直して、すべてのシートを開きます。"
                        "見つかったシートから仮名リストに戻せた語は記号になりますが、ほかの語は、仮名化していたものも実名のまま残ります。"
                        "書式が元と違うことがあります。")
        self.choices(message + "\n\n［あるシートだけを開く］：見つからないシートは開きません。そのまま保存すると、PDF から消えます。",
                     options, "キャンセル")


class VamdMissingDialog(_ChoiceDialog):
    """VA Document で作った PDF の構文ファイルが見つからないとき、どうするかを尋ねる（設計書の5.6。2026-12-14 班長決定）。result は
    "choose"（構文ファイルを選ぶ）・"new"（新しい文書として開く）・None。"""

    def __init__(self, parent, name, folder):
        super().__init__(parent, "構文ファイルが見つかりません")
        self.choices(f"この書式付きファイル（PDF）の構文ファイルが見つかりません：{name}\n探した場所：{folder}\n\n"
                     "ほかの人やほかのパソコンで作った文書なら、［キャンセル］を押し、［ファイル］→［オプション…］の"
                     "「構文ファイル（.vamd）の保存場所」を、その人と同じフォルダにしてから、開き直してください。\n\n"
                     "構文ファイルがほかの場所にあるときは、［構文ファイルを選ぶ］で選んでください。次に保存するとき、上の"
                     "「探した場所」に保存するので、その後は選ばずに開けます。\n\n"
                     "［新しい文書として開く］を選ぶと、仮名化していない、新しい文書になります（仮名リストは空で、文章は実名の"
                     "ままです）。AI に渡す前に、仮名化し直してください。",
                     [("構文ファイルを選ぶ", "choose"), ("新しい文書として開く", "new")], "キャンセル")


class MissingDialog(_Dialog):
    """元の語が求まらなかった記号の、元の語を利用者に尋ねる（仕様.md の7）。"""

    def __init__(self, parent, result):
        super().__init__(parent, "記号の元の語")
        self.answers = {}
        r = result.recovery
        head = ttk.Frame(self, padding=(12, 12, 12, 4))
        head.pack(fill="x")
        ttk.Label(head, text="次の記号の元の語が、PDF から求まりませんでした。分かるものは入力してください。\n"
                             f"空のままにした記号は、記号のまま{self.words.missing_place}に入ります（後から、仮名リストの「（未入力）」の行をダブルクリックして入れられます）。",
                  justify="left").pack(anchor="w")
        grid = ttk.Frame(self, padding=(12, 4))
        grid.pack(fill="both", expand=True)
        self.entries = {}
        for n, tok in enumerate(result.unresolved):
            ttk.Label(grid, text=tok).grid(row=n, column=0, sticky="w", padx=(0, 8), pady=2)
            e = ttk.Entry(grid, width=40)
            e.grid(row=n, column=1, sticky="we", pady=2)
            if tok in r.conflicts:
                best = max(r.conflicts[tok].items(), key=lambda kv: kv[1])[0]
                e.insert(0, best)
                ttk.Label(grid, style="Note.TLabel",
                          text="候補：" + "、".join(r.conflicts[tok])).grid(row=n, column=2, sticky="w", padx=(8, 0))
            self.entries[tok] = e
        self.buttons("決める", self.accept, "空のまま開く")
        self.run()

    def accept(self):
        self.answers = {tok: e.get() for tok, e in self.entries.items()}
        self.destroy()


class _ConfirmDialog(_Dialog):
    """［…する］を押したときだけ、ok が真になる画面。"""

    ok = False

    def accept(self):
        self.ok = True
        self.destroy()


class NaiyouDialog(_ConfirmDialog):
    """内容証明の書式に合わない所（字数・行数・テーブルのシート）を知らせ、保存するかを尋ねる（2026-10-24 班長指示）。message は
    その説明。ok が真なら保存する。"""

    def __init__(self, parent, message):
        super().__init__(parent, "内容証明の書式")
        body = ttk.Frame(self, padding=(16, 14, 16, 4))
        body.pack(fill="both")
        ttk.Label(body, text=message + "\n\nこのまま保存すると、内容証明として出せないことがあります。",
                  justify="left", wraplength=520).pack(anchor="w")
        bar = ttk.Frame(self, padding=(12, 10, 12, 12))
        bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text="このまま保存する", command=self.accept).pack(side="right")
        stop = ttk.Button(bar, text="保存をやめて直す", style="Accent.TButton", command=self.cancel)
        stop.pack(side="right", padx=(0, 8))
        stop.focus_set()
        self.bind("<Return>", lambda e: self.cancel())
        self.run()


class LoadEntriesDialog(_ConfirmDialog):
    """［ファイルから読み込む］：読み込む仮名化した語を見せ、読み込むかを確かめる（2026-10-29 班長決定）。選んだファイルの
    名前（どの案件の文書かを見分ける手がかり）・足す語の一覧・今の一覧と同じ語の数・今の文章で記号に置き換わる所の数・作り直せなかった
    記号の数を出す。ok が真なら読み込む。"""

    def __init__(self, parent, loaded):
        super().__init__(parent, "仮名化する語を読み込む")
        body = ttk.Frame(self, padding=(16, 14, 16, 4))
        body.pack(fill="both", expand=True)
        plan = loaded.plan
        ttk.Label(body, text=f"次のファイルの文書から、仮名化する語を {len(plan.add)} 語読み込みます。\n"
                             f"　{loaded.pdf_path.name}\n"
                             "この文書と同じ案件のファイルかを、確かめてください。",
                  justify="left", wraplength=520).pack(anchor="w")
        row = ttk.Frame(body)
        row.pack(fill="both", expand=True, pady=(10, 0))
        tree = ttk.Treeview(row, columns=("token", "word", "kind"), show="headings", height=min(max(len(plan.add), 3), 12),
                            selectmode="none")
        for col, label, width in (("token", "仮名", 120), ("word", "元の語", 300), ("kind", "種別", 80)):
            tree.heading(col, text=label, anchor="w")
            tree.column(col, width=width, anchor="w", stretch=col == "word")
        for e in sorted(plan.add, key=lambda e: (KINDS.index(e.kind), e.token)):
            tree.insert("", "end", values=(e.token, e.word, e.kind))
        bar = ttk.Scrollbar(row, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        notes = []
        if plan.same:
            notes.append(f"この文書の一覧に同じ語・同じ記号であるもの {len(plan.same)} 語は、そのままにします。")
        notes.append(f"{self.words.occurrences}で記号に置き換わる所：{loaded.occurrences} か所（PDF の字は変わりません）。")
        if loaded.unrecovered:
            notes.append(f"元の語を作り直せなかった記号 {loaded.unrecovered} 個は、読み込みません。")
        ttk.Label(body, text="\n".join(notes), style="Note.TLabel", justify="left", wraplength=520
                  ).pack(anchor="w", pady=(8, 0))
        self.buttons("読み込む", self.accept)
        self.run()


class OptionsDialog(_Dialog):
    """オプション（構文ファイルの保存場所、エディターの書体・字の大きさ・行の間隔。2026-10-24 班長指示。ナビゲーションの
    書体・字の大きさ・行の間隔。2026-11-24 班長指示）。
    一番上の「この文書の番号と目次」だけは、この PC の設定でなく、今の文書の設定（2026-12-14 班長決定）。
    result は {"document"（vamd.Settings の項目: 値）, "vamd_folder", "font_family", "font_size", "line_spacing", "nav_font_family", "nav_font_size",
    "nav_line_spacing", "prompt", "table_prompt"}（prompt・table_prompt は、直した AI への指示〔テキスト・テーブル〕。直して
    いなければ None。やめたら result が None）。"""

    DEFAULT_FONT = "（既定）"
    RESET_NOTE = "保存場所と、この文書の番号と目次は変わりません。"
    LIST_BOX_TITLE = "ナビゲーション・仮名リスト"     # 2つの一覧に共通の書体の設定の枠

    # 今の文書の番号と目次（vamd.Settings の項目, 名前, 説明）
    DOCUMENT_CHECKS = (
        ("page_continued", "ページ番号連続", "すべてのシートを通して番号を付けます。外すと、シートごとに1から付けます。"),
        ("heading_continued", "見出し番号連続", "前のテキストのシートの続きの番号を付けます。外すと、シートごとに最初から付けます。"),
        ("toc_all", "目次に全シートの見出し", "ほかのシートの名前と見出しも載せます。外すと、目次を置いたシートの見出しだけを載せます。"))

    def __init__(self, parent, cfg, font_choices, size_range, spacing_range, prompts, nav_spacing_range, settings):
        super().__init__(parent, "オプション")
        self.result = None
        self.size_range, self.spacing_range, self.nav_spacing_range = size_range, spacing_range, nav_spacing_range
        self.prompts = prompts              # {"prompt"・"table_prompt": (今の指示, 既定の指示)}
        self.new_prompts, self.prompt_notes = {}, {}
        body = ttk.Frame(self, padding=(16, 14, 16, 4))
        body.pack(fill="both", expand=True)
        box = ttk.Labelframe(body, text="この文書の番号と目次", padding=(10, 6))
        box.pack(fill="x")
        self.document = {}
        for r, (key, label, note) in enumerate(self.DOCUMENT_CHECKS):
            self.document[key] = var = tk.BooleanVar(self, value=getattr(settings, key))
            tk.Checkbutton(box, text=label, variable=var).grid(row=r, column=0, sticky="w")
            ttk.Label(box, text=note, style="Note.TLabel").grid(row=r, column=1, sticky="w", padx=(10, 0))
        box = ttk.Labelframe(body, text="構文ファイル（.vamd）の保存場所", padding=(10, 6))
        box.pack(fill="x", pady=(10, 0))
        self.folder = tk.StringVar(value=cfg.vamd_folder)
        row = ttk.Frame(box)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.folder, width=60).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="参照", command=self.browse).pack(side="left", padx=(6, 0))
        # 注意書きは文ごとに改行する（Tk の折り返しは語の途中で切れるため）
        ttk.Label(box, style="Note.TLabel", justify="left",
                  text="共有フォルダも選べます（ほかの人と文書を共有するとき）。\n"
                       "このフォルダには構文ファイル（仮名化済み）だけを置き、書式付きファイル（PDF）や案件の資料（実名入り）は"
                       "置かないでください。\n"
                       "ほかの人が構文ファイルを開いて実名に戻すには、同じ文書の書式付きファイル（PDF）も必要です。").pack(anchor="w", pady=(6, 0))
        self.family, self.size, self.spacing = self._font_box(
            body, "テキスト", cfg.editor_font_family, cfg.editor_font_size, cfg.editor_line_spacing_pt, font_choices,
            spacing_range, "書体は、全角と半角の幅がそろうものから選べます。\n"
                           "書体・字の大きさ・行の間隔は、テキストの見た目だけで、PDF には関係しません。")
        # ナビゲーション（見出しの一覧）と「仮名化する語」の一覧も、エディターと同じ項目を変えられる（2026-11-24 班長指示。
        # 2つの一覧は同じ字にし、設定も1つにした）。（既定）の書体は、テキストの（既定）と同じ（同日 班長指摘）
        self.nav_family, self.nav_size, self.nav_spacing = self._font_box(
            body, self.LIST_BOX_TITLE, cfg.nav_font_family, cfg.nav_font_size, cfg.nav_line_spacing_pt, font_choices,
            nav_spacing_range, "（既定）の書体は、テキストの（既定）と同じです。\n"
                               "書体・字の大きさ・行の間隔は、2つの一覧の見た目だけで、PDF には関係しません。")
        box = ttk.Labelframe(body, text="AI への指示（構文ファイルの上の部分）", padding=(10, 6))
        box.pack(fill="x", pady=(10, 0))
        for r, (key, label) in enumerate((("prompt", "テキスト"), ("table_prompt", "テーブル"))):
            ttk.Label(box, text=label).grid(row=r, column=0, sticky="w", padx=(0, 8), pady=2)
            self.prompt_notes[key] = note = ttk.Label(box, style="Note.TLabel")
            note.grid(row=r, column=1, sticky="w", pady=2)
            ttk.Button(box, text="確認・修正", command=lambda k=key: self.edit_prompt(k)).grid(row=r, column=2, sticky="e", pady=2)
            self._show_prompt_state(key)
        box.columnconfigure(1, weight=1)
        bar = self.buttons("OK", self.accept, "キャンセル")
        ttk.Button(bar, text="すべてを既定に戻す", command=self.reset).pack(side="left")
        ttk.Label(bar, text=self.RESET_NOTE, style="Note.TLabel").pack(side="left", padx=(8, 16))
        self.run()

    def reset(self):
        """［すべてを既定に戻す］（2026-12-18 班長指示）。画面の値だけを変え、［OK］で決まる。保存場所（共有フォルダを使う人の保存先が
        気づかないうちに変わるため）と、今の文書の設定は変えない（2026-12-19 班長決定）。"""
        from .config import AppConfig
        base = AppConfig()
        for (family, size, spacing), values in (
                ((self.family, self.size, self.spacing),
                 (base.editor_font_family, base.editor_font_size, base.editor_line_spacing_pt)),
                ((self.nav_family, self.nav_size, self.nav_spacing),
                 (base.nav_font_family, base.nav_font_size, base.nav_line_spacing_pt))):
            family.set(values[0] or self.DEFAULT_FONT)
            size.set(str(values[1]))
            spacing.set(str(values[2]))
        for key, (current, default) in self.prompts.items():
            if current.rstrip() == default.rstrip():
                self.new_prompts.pop(key, None)         # もともと既定なら、直していないのと同じにする
            else:
                self.new_prompts[key] = default
            self._show_prompt_state(key)

    def _font_box(self, body, title, family, size, spacing, font_choices, spacing_range, note):
        """書体・字の大きさ・行の間隔の枠（エディター・ナビゲーションで同じ形）。(書体, 字の大きさ, 行の間隔) の変数を返す。"""
        box = ttk.Labelframe(body, text=title, padding=(10, 6))
        box.pack(fill="x", pady=(10, 0))
        family = tk.StringVar(value=family or self.DEFAULT_FONT)
        size, spacing = tk.StringVar(value=str(size)), tk.StringVar(value=str(spacing))
        ttk.Label(box, text="書体").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=2)
        ttk.Combobox(box, textvariable=family, state="readonly", width=20,
                     values=[self.DEFAULT_FONT] + list(font_choices)).grid(row=0, column=1, sticky="w", pady=2)
        for r, (label, var, rng, unit) in enumerate((("字の大きさ", size, self.size_range, "ポイント"),
                                                     ("行の間隔", spacing, spacing_range,
                                                      "ポイント（行の上と下に足す間隔）")), start=1):
            ttk.Label(box, text=label).grid(row=r, column=0, sticky="w", padx=(0, 8), pady=2)
            cell = ttk.Frame(box)
            cell.grid(row=r, column=1, sticky="w", pady=2)
            ttk.Spinbox(cell, textvariable=var, from_=rng[0], to=rng[1], width=5).pack(side="left")
            ttk.Label(cell, text=unit, style="Note.TLabel").pack(side="left", padx=(6, 0))
        # 注意書きの幅の余りは、右の空いた列に回す（名前の列が広がって、枠ごとに選択欄の左端がずれないように）
        ttk.Label(box, style="Note.TLabel", justify="left", text=note).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))
        box.columnconfigure(2, weight=1)
        return family, size, spacing

    def _numbers(self, title, size, spacing, spacing_range):
        """枠（title）の字の大きさと行の間隔を数にする。数でない・範囲の外なら知らせて None。"""
        try:
            size, spacing = int(size.get()), int(spacing.get())
        except ValueError:
            messagebox.showerror(APP_NAME, f"{title}の字の大きさと行の間隔は、数字で入れてください。", parent=self)
            return None
        if not (self.size_range[0] <= size <= self.size_range[1] and spacing_range[0] <= spacing <= spacing_range[1]):
            messagebox.showerror(APP_NAME, f"{title}の字の大きさは {self.size_range[0]}〜{self.size_range[1]}、行の間隔は "
                                 f"{spacing_range[0]}〜{spacing_range[1]} の数字にしてください。", parent=self)
            return None
        return size, spacing

    def _show_prompt_state(self, key):
        current, default = self.new_prompts.get(key, self.prompts[key][0]), self.prompts[key][1]
        same = current.rstrip() == default.rstrip()
        self.prompt_notes[key].configure(text="既定の指示を使っています。" if same else "ユーザーによって書き換えられた指示を使っています。")

    def edit_prompt(self, key="prompt"):
        dlg = PromptDialog(self, self.new_prompts.get(key, self.prompts[key][0]), self.prompts[key][1],
                           TEXT_WORDS if key == "prompt" else TABLE_WORDS)
        if dlg.result is not None:
            self.new_prompts[key] = dlg.result
            self._show_prompt_state(key)

    def browse(self):
        from tkinter import filedialog
        folder = filedialog.askdirectory(parent=self, title="構文ファイルの保存場所", initialdir=self.folder.get(),
                                         mustexist=True)
        if folder:
            self.folder.set(folder)

    def accept(self):
        from pathlib import Path
        folder = self.folder.get().strip()
        if not folder or not Path(folder).is_dir():
            messagebox.showerror(APP_NAME, "構文ファイルの保存場所のフォルダが見つかりません。", parent=self)
            return
        editor = self._numbers("テキスト", self.size, self.spacing, self.spacing_range)
        if editor is None:
            return
        nav = self._numbers(self.LIST_BOX_TITLE, self.nav_size, self.nav_spacing, self.nav_spacing_range)
        if nav is None:
            return

        def family(var):
            return "" if var.get() == self.DEFAULT_FONT else var.get()
        self.result = {"document": {key: var.get() for key, var in self.document.items()}, "vamd_folder": folder, "font_family": family(self.family), "font_size": editor[0],
                       "line_spacing": editor[1], "nav_font_family": family(self.nav_family), "nav_font_size": nav[0],
                       "nav_line_spacing": nav[1], **{k: self.new_prompts.get(k) for k in self.prompts}}
        self.destroy()


class PromptDialog(_Dialog):
    """AI への指示（構文ファイルの区切りの行より上の部分）を確かめ、直す（2026-10-24 班長指示）。
    result は直した指示（やめたら None）。"""

    def __init__(self, parent, prompt, default_prompt, words=TEXT_WORDS):
        super().__init__(parent, "AI への指示")
        self.words = words
        self.result = None
        self.default_prompt = default_prompt
        head = ttk.Frame(self, padding=(12, 12, 12, 4))
        head.pack(fill="x")
        ttk.Label(head, justify="left",
                  text=f"構文ファイルの上に付ける、AI への指示です。今の{self.words.prompt_for}と、これから作る{self.words.prompt_for}に使います。\n"
                       "記号（〔人名Ａ〕など）や区切りの行を残すよう求める部分は、消さないでください。").pack(anchor="w")
        frame = ttk.Frame(self, padding=(12, 0))
        frame.pack(fill="both", expand=True)
        self.text = tk.Text(frame, wrap="char", height=24, width=90, font=theme.editor_font(parent), padx=6, pady=6,
                            undo=True)
        ys = ttk.Scrollbar(frame, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.insert("1.0", prompt.rstrip("\n"))
        bar = self.buttons("OK", self.accept, "キャンセル")
        ttk.Button(bar, text="既定に戻す", command=self.reset).pack(side="left")
        self.run()

    def reset(self):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", self.default_prompt.rstrip("\n"))

    def accept(self):
        self.result = self.text.get("1.0", "end-1c").rstrip() + "\n"
        self.destroy()


class PrintDialog(_Dialog):
    """VA Document の「印刷」画面（プリンター・部数・ページ。2026-10-24 班長決定。Windows 11 の新しい印刷画面は、
    プレビューの欄に「このアプリは印刷プレビューをサポートしていません」と出て紛らわしいため）。
    右に印刷プレビューを置く（印刷するページを1枚ずつ、紙に出るものと同じ色〔字だけのページは灰色、画像のあるページは
    カラー。printing.page_is_color〕の1ページ全体で見せる。蛍光ペンと仮名化する語の色は、PDF・印刷と同じく付かない。
    2026-10-30 班長決定）。pdf_data は印刷する PDF（バイト列）。
    result は (プリンターの名前, DEVMODE〔プロパティで直さなければ None〕, 部数, ページ〔0 から〕のリスト)。やめたら None。"""

    PREVIEW_HEIGHT = 380    # 印刷プレビューのページの高さ（画素。画面の拡大率 100% のとき）

    def __init__(self, parent, pdf_data, printer_names, chosen, show_properties):
        from .pdfpages import PdfPages
        super().__init__(parent, "印刷")
        self.result = None
        self.doc = PdfPages(pdf_data)
        self.pages, self.show_properties = len(self.doc), show_properties
        pages = self.pages
        self.modes = {}             # プリンター → プロパティで直した設定
        self._build_preview()
        body = ttk.Frame(self, padding=(16, 14, 16, 4))
        body.pack(fill="both")
        box = ttk.Labelframe(body, text="プリンター", padding=(10, 6))
        box.pack(fill="x")
        self.printer = tk.StringVar(value=chosen if chosen in printer_names else
                                    (printer_names[0] if printer_names else ""))
        ttk.Combobox(box, textvariable=self.printer, values=printer_names, state="readonly", width=40).pack(
            side="left")
        ttk.Button(box, text="プロパティ", command=self.properties).pack(side="left", padx=(8, 0))
        box = ttk.Labelframe(body, text="印刷するページ", padding=(10, 6))
        box.pack(fill="x", pady=(10, 0))
        self.which = tk.StringVar(value="all")
        # 「プレビューのページ」は置かない（プレビューにページ送りがなく、見ているページを選ぶ場面がないため。1ページだけ
        # 刷るときは、番号を指定して印刷プレビューで確かめる。2026-10-30 班長決定）
        ttk.Radiobutton(box, text=f"すべて（{pages} ページ）", value="all", variable=self.which).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=1)
        ttk.Radiobutton(box, text="ページを指定", value="range", variable=self.which).grid(
            row=1, column=0, sticky="w", pady=1)
        self.range = tk.StringVar()
        entry = ttk.Entry(box, textvariable=self.range, width=20)
        entry.grid(row=1, column=1, sticky="w", padx=(6, 0))
        entry.bind("<FocusIn>", lambda e: self.which.set("range"))
        ttk.Label(box, text="例：1-3, 5", style="Note.TLabel").grid(row=1, column=2, sticky="w", padx=(6, 0))
        # ページの選び方を変えたら、印刷プレビューを、印刷する最初のページにする
        self.which.trace_add("write", lambda *a: self._show_page(reset=True))
        self.range.trace_add("write", lambda *a: self._show_page(reset=True))
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(10, 0))
        ttk.Label(row, text="部数").pack(side="left")
        self.copies = tk.StringVar(value="1")
        ttk.Spinbox(row, textvariable=self.copies, from_=1, to=99, width=5).pack(side="left", padx=(8, 0))
        ttk.Label(body, style="Note.TLabel", justify="left",
                  text=f"印刷プレビューのとおりに、A4 の実際の大きさで印刷します{self.words.print_note}。\n"
                       "用紙のトレイ・両面などは、［プロパティ］で決めてください。").pack(anchor="w", pady=(10, 0))
        self.buttons("印刷", self.accept, "キャンセル")
        self.bind("<Return>", lambda e: self.accept())
        self._show_page(reset=True)
        self.run()

    def _build_preview(self):
        """右の印刷プレビュー（ページの絵と、印刷するページを送る［＜］［＞］）。左の欄より先に置く（ボタンの段は左の欄の下）。"""
        side = ttk.Frame(self, padding=(0, 14, 16, 12))
        side.pack(side="right", fill="y")
        ttk.Label(side, text="印刷プレビュー", style="Note.TLabel").pack(anchor="w")
        scale = max(1.0, self.winfo_fpixels("1i") / 96)
        # 縦と横のページの混ざる文書では、どちらも入る大きさの欄の中央に出す（ページを送っても、画面の大きさが変わらないように）
        page_w, page_h = (max(x) for x in zip(*(self.doc.size(k) for k in range(self.pages))))
        self._zoom = self.PREVIEW_HEIGHT * scale / page_h
        w, h = round(page_w * self._zoom), round(page_h * self._zoom)
        # 読めない指定のときに出す白い紙（絵の大きさを変えず、画面が伸び縮みしないように）
        self._blank = tk.PhotoImage(width=w, height=h)
        self._blank.put(theme.FIELD_BG, to=(0, 0, w, h))
        holder = ttk.Frame(side, style="Border.TFrame", padding=1)
        holder.pack(pady=(4, 6))
        self.page_view = tk.Label(holder, image=self._blank, compound="center", borderwidth=0, width=w, height=h,
                                  background=theme.WINDOW_BG, foreground=theme.NOTE)
        self.page_view.pack()
        nav = ttk.Frame(side)
        nav.pack()
        self._prev = ttk.Button(nav, text="＜", style="Small.TButton", command=lambda: self._show_page(step=-1))
        self._prev.pack(side="left")
        self.page_note = ttk.Label(nav, width=18, anchor="center")
        self.page_note.pack(side="left")
        self._next = ttk.Button(nav, text="＞", style="Small.TButton", command=lambda: self._show_page(step=1))
        self._next.pack(side="left")
        self._shown = 0             # 印刷するページのうち、見せている順番（0 から）

    def _chosen_pages(self):
        """印刷するページ（0 から）のリスト。指定が読めなければ ValueError。"""
        from .printing import parse_pages
        if self.which.get() == "all":
            return list(range(self.pages))
        return parse_pages(self.range.get(), self.pages)

    def _show_page(self, step=0, reset=False):
        """印刷するページのうち、今の順番から step だけ送ったページを、印刷と同じ色で見せる。"""
        from .printing import page_is_color
        try:
            pages = self._chosen_pages()
        except ValueError:
            message = "ページを指定してください" if not self.range.get().strip() else "ページの指定を読めません"
            self.page_view.configure(image=self._blank, text=message)
            self.page_note.configure(text="")
            self._prev.configure(state="disabled")
            self._next.configure(state="disabled")
            return
        self._shown = 0 if reset else max(0, min(len(pages) - 1, self._shown + step))
        k = pages[self._shown]
        pix = self.doc.render(k, self._zoom, gray=not page_is_color(self.doc, k))
        self._page_image = tk.PhotoImage(data=pix.png())
        self.page_view.configure(image=self._page_image, text="")
        self.page_note.configure(text=f"{k + 1} ページ（{self._shown + 1} / {len(pages)}）")
        self._prev.configure(state="normal" if self._shown > 0 else "disabled")
        self._next.configure(state="normal" if self._shown < len(pages) - 1 else "disabled")

    def destroy(self):
        self.doc.close()
        super().destroy()

    def properties(self):
        name = self.printer.get()
        if not name:
            return
        try:
            mode = self.show_properties(int(self.wm_frame(), 16), name, self.modes.get(name))
        except Exception as e:
            error_log = getattr(self.master, "errors", None)    # 本体の誤りの記録（診断情報に載せる）
            if error_log is not None:
                error_log.record(e, "プリンターの設定")
            messagebox.showerror(APP_NAME, f"プリンターの設定の画面を開けませんでした。\n{errors.describe(e)}",
                                 parent=self)
            return
        if mode is not None:
            self.modes[name] = mode

    def accept(self):
        name = self.printer.get()
        if not name:
            messagebox.showerror(APP_NAME, "プリンターを選んでください。", parent=self)
            return
        try:
            copies = int(self.copies.get())
            if not 1 <= copies <= 99:
                raise ValueError
        except ValueError:
            messagebox.showerror(APP_NAME, "部数は 1〜99 の数字にしてください。", parent=self)
            return
        try:
            pages = self._chosen_pages()
        except ValueError:
            messagebox.showerror(APP_NAME, f"ページの指定を読めません（1〜{self.pages} の数字を、「1-3, 5」のように"
                                 "書いてください）。", parent=self)
            return
        self.result = (name, self.modes.get(name), copies, pages)
        self.destroy()

