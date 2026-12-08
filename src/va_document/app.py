"""VA Documentの画面（tkinter・ttk。仕様.md の4）。

・画面のまとめ役。部品（mixin）を混ぜて使う：エディターの操作（editor_ops.py。現在行の強調表示は current_line.py、表の挿入と
  表のセルは table_ops.py）、確認表示（preview.py）、
  ファイルの操作（file_ops.py：開く・保存・閉じる・印刷）、AI 連携（ai_ops.py：仮名化・コピー・取り込み）、
  ナビゲーション（navigation.py：見出しの一覧。見出しの範囲の操作は outline.py）、欄の並びと幅（panes.py：ナビゲーション・
  プレビューを出す・隠す）。
・エディターは常に仮名（記号）で表示し、実名は確認表示で見る（2026-10-24 班長決定）。
・確認表示は、組んだ PDF（メモリの中で作る）のページを画像にして表示する。文章を一時ファイルに書かない。
・外部と通信しない。クリップボードは、利用者がボタンを押したときだけ使う。
"""
import os
import re
import time
import sys
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont, messagebox, ttk

from . import APP_NAME, __version__, config, diagnostics, ime, printing, theme, tooltip, vamd
from .ai_ops import AiMixin
from .doctypes import DOC_TYPES, PAGE_NUMBER_LABELS
from .document import (BULLET_MARK, CENTER_MARK, FOOTER_MARK, HEADER_MARK, HEADING_BUTTON_MARK, LEFT_MARK, NUMBER_MARK,
                       PAGE_BREAK_MARK, RIGHT_MARK, SECTION_BREAK_MARK, TITLE_MARK, TOC_MARK)
from .dialogs import OptionsDialog
from .editor_ops import EditorMixin
from .file_ops import FileMixin
from .icons import IconSet
from .navigation import NavigationMixin
from .panes import EDITOR_MIN_WIDTH, PREVIEW_DEFAULT_WIDTH, PaneMixin
from .ribbon import Ribbon, labeled_rows
from .preview import PREVIEW_SCROLL_STEP, PreviewMixin
from .session import Session

VERSION_LABEL = "Ver" + __version__.replace(".", "")
REFRESH_DELAY_MS = 600
# 既定の AI への指示が新しくなったときの知らせ（書き換えられた指示を使っている人に、起動のときに一度だけ。2026-10-28 班長決定）
PROMPT_UPDATED_NOTICE = ("この版で、AI への指示の既定の文が新しくなりました。いまは、ユーザーによって書き換えられた指示を"
                         "使っているため、新しい既定の文は使われていません。オプションの［確認・修正］で、新しい既定の文と"
                         "見比べてください。［既定に戻す］を押すと、新しい既定の文に替わります。")


def _on_screen(geometry):
    """「幅x高さ+x+y」のウィンドウのタイトルの辺りが、今つながっている画面の上にあるか（外したモニターに
    出ないように）。Windows 以外では、Tk の画面の大きさの内にあるかで見る。"""
    m = re.match(r"(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)$", geometry)
    if not m:
        return False
    w, h = int(m.group(1)), int(m.group(2))
    x, y = int(m.group(3).lstrip("+")), int(m.group(4).lstrip("+"))     # 「+-1900」は左の画面
    if w < 300 or h < 200:
        return False
    px, py = x + min(w // 2, 200), y + 15
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        monitor_from_point = ctypes.windll.user32.MonitorFromPoint
        monitor_from_point.argtypes = [wintypes.POINT, wintypes.DWORD]
        monitor_from_point.restype = wintypes.HANDLE
        return bool(monitor_from_point(wintypes.POINT(px, py), 0))     # 0 = MONITOR_DEFAULTTONULL
    return 0 <= px and 0 <= py


def _icon_photos(path):
    """アイコンのファイル（.ico）から、大きさの違う画像（大きい順）を作る。作れなければ空のリスト。"""
    try:
        import io
        from PIL import Image
        photos = []
        with Image.open(path) as im:
            for size in sorted(im.info.get("sizes", []), reverse=True):
                if size[0] not in (256, 48, 32, 16):
                    continue
                im.size = size
                buf = io.BytesIO()
                im.convert("RGBA").save(buf, format="PNG")
                photos.append(tk.PhotoImage(data=buf.getvalue()))
        return photos
    except Exception:
        return []


def window_icon_path():
    """アイコン（assets/VA_Document.ico）の場所。exe（PyInstaller）では展開先に入れたもの（VA mints と同じ）。"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    else:
        base = Path(__file__).resolve().parents[2]
    return base / "assets" / "VA_Document.ico"


class MainWindow(EditorMixin, PreviewMixin, FileMixin, AiMixin, NavigationMixin, PaneMixin, tk.Tk):
    """メインの画面。エディターの操作（editor_ops）・確認表示（preview）・ファイルの操作（file_ops）・
    AI 連携（ai_ops）・ナビゲーション（navigation）・欄の並びと幅（panes）の部品を混ぜて使う。"""

    def __init__(self, cfg=None, open_path=None):
        super().__init__()
        # 起きた誤りの記録（型と場所だけ。［ヘルプ］→［診断情報をコピー］に載せる。2026-11-10 班長決定）
        self.errors = diagnostics.ErrorLog()
        theme.apply_theme(self)
        self.cfg = cfg or config.load()
        # オプションのエディターの書体・字の大きさ・行の間隔（2026-10-24 班長指示）
        theme.set_editor_prefs(self.cfg.editor_font_family, self.cfg.editor_font_size, self.cfg.editor_line_spacing_pt)
        # ナビゲーションの書体・字の大きさ・行の間隔（2026-11-24 班長指示）
        theme.apply_nav_prefs(self, self.cfg.nav_font_family, self.cfg.nav_font_size, self.cfg.nav_line_spacing_pt)
        self.session = Session(self.cfg)
        self._refresh_job = None
        self._preview_doc = None
        self._layout_warning = ""       # 状態の欄に出している、組んだときの知らせ（ヘッダーが本文に重なるなど）
        self._preview_page = 0
        self._page_tops = []
        self._sash_until = None         # 起動したときに欄の幅を置き直す間の終わり（panes._restore_panes）
        self._pdf_name_text = ""        # プレビューの上の PDF の名前（入りきらないときは、省いて出す）
        self._loading = False
        self._last_printer = ""         # 前に印刷したプリンター（起動している間だけ覚える）
        self.geometry("1500x900")
        self._normal_geometry = None
        # ウィンドウ・タスクバーのアイコン（exe のアイコンは、PyInstaller の spec で別に埋め込む）。
        # 見つからない・読めないときは既定のまま（起動を妨げない）
        icon = window_icon_path()
        if icon.exists():
            try:
                if os.name == "nt":
                    self.iconbitmap(default=str(icon))
                # ウィンドウ自身にも大小のアイコンを付ける（タスクバー・Alt+Tab が、このアイコンを使う）
                self._icon_images = _icon_photos(icon)
                if self._icon_images:
                    self.iconphoto(True, *self._icon_images)      # これから作るウィンドウ（確認画面など）にも
                    self.iconphoto(False, *self._icon_images)     # このウィンドウ自身に
            except tk.TclError:
                pass
        self.minsize(900, 600)
        # ボタンのアイコン（Fluent UI System Icons。作れなくても、字のボタンのまま使える）。リボンを作る前に用意する
        try:
            self.icons = IconSet(self)
        except Exception:
            self.icons = None
        self._build()
        self._restore_window()
        # ボタンにマウスを重ねると説明を出す（アイコンだけのボタンの字を消す前に付ける）
        self._tooltips = tooltip.attach(self)
        # リボンの外のボタン（［印刷］［パスをコピー］など）にアイコンを付ける
        if self.icons is not None:
            try:
                self.icons.decorate(self)
            except Exception:
                pass
        self._load_text("")
        self._update_title()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._focus_job = None
        self._checking_outside = False
        self._declined_stamp = None
        self.bind("<FocusIn>", self._on_focus_in)
        self._find_dialog = None
        self._bind_keys()
        # エクスプローラーからファイルを落として開く（ウィンドウの中の左右の枠・確認表示・エディター。2026-10-28 班長指示）
        self.file_drop = self._init_file_drop([self.panes, self.canvas, self.text])
        if open_path:
            self.after(100, lambda: self.open_path(Path(open_path)))
        self.after(300, self.notify_prompt_update)

    def notify_prompt_update(self):
        """ユーザーによって書き換えられた AI への指示を使っていて、書き換えた後に既定の指示が新しくなったときに、
        一度だけ知らせる（2026-10-28 班長決定）。知らせたら True。"""
        if not self.session.prompt or self.cfg.ai_prompt_base == vamd.PROMPT_SHA256:
            return False
        self.cfg.ai_prompt_base = vamd.PROMPT_SHA256
        config.save(self.cfg)
        messagebox.showinfo(APP_NAME, PROMPT_UPDATED_NOTICE, parent=self)
        return True

    # ======================================================================
    # ショートカットキー（2026-10-23 班長指示：Word と同じキー）
    # ======================================================================

    # Tk のエディターがもともと持つ Emacs 風のキー（Word にない働き）。外す
    TK_EMACS_KEYS = ("<Control-Key-d>", "<Control-Key-h>", "<Control-Key-i>", "<Control-Key-k>", "<Control-Key-o>",
                     "<Control-Key-t>", "<Control-Key-space>", "<Control-Shift-Key-space>", "<Meta-Key-b>",
                     "<Meta-Key-d>", "<Meta-Key-f>", "<Meta-Key-less>", "<Meta-Key-greater>",
                     "<Meta-Key-BackSpace>", "<Meta-Key-Delete>")

    def _bind_keys(self):
        for seq in self.TK_EMACS_KEYS:
            self.text.bind_class("Text", seq, "")

        # Mac では、Ctrl に加えて Command（⌘）でも同じ働きにする（Mac のふつうのキー。2026-10-25）
        mods = ("Control", "Command") if self.tk.call("tk", "windowingsystem") == "aqua" else ("Control",)

        def key(letter, command, mac=True):
            # Caps Lock のときも効くよう、大文字・小文字の両方に付ける。このウィンドウの中だけで効く
            # （mac が偽なら Command には付けない。Command+H は Mac で「隠す」）
            for mod in (mods if mac else ("Control",)):
                for k in (letter, letter.upper()):
                    self.bind(f"<{mod}-Key-{k}>", lambda e: (command(), "break")[1])
        key("o", self.on_open)
        key("s", self.on_save)
        key("w", self.on_close_document)     # ［閉じる］（Word と同じ Ctrl+W。標準 02「メニュー」。2026-11-21 班長決定）
        key("p", self.on_print)
        key("f", lambda: self.on_find(False))
        key("h", lambda: self.on_find(True), mac=False)
        key("l", lambda: self.on_align(LEFT_MARK))      # ［左］（Word と同じ Ctrl+L。2026-12-07）
        key("e", lambda: self.on_align(CENTER_MARK))
        key("r", lambda: self.on_align(RIGHT_MARK))
        key("b", self.on_bold)
        # 蛍光ペンは Word と同じ Ctrl+Alt+H（Ctrl+H の置換より細かい指定なので、こちらが先に効く）
        for k in ("h", "H"):
            self.bind(f"<Control-Alt-Key-{k}>", lambda e: (self.on_highlight(), "break")[1])
        # 次のキーは、エディターのもとの働き（改行・選択を広げる）より先に受ける
        for mod in mods:
            self.text.bind(f"<{mod}-Return>", lambda e: (self.on_line_mark(PAGE_BREAK_MARK), "break")[1])
        # インデント（Ctrl+I。付ける・外す。エディターのもとの働きはタブを入れる）。2026-10-24 班長指示
        for mod in mods:
            for k in ("i", "I"):
                for widget in (self, self.text):
                    widget.bind(f"<{mod}-Key-{k}>", lambda e: (self.on_indent(), "break")[1])
        # 見出しの行を選んで Enter を押すと、同じ段の見出しの前の空行をそろえる（2026-10-28 班長決定。
        # editor_ops.on_editor_return。Ctrl+Enter〔改ページ〕は上で受けるので、ここには来ない）
        self.text.bind("<Return>", self.on_editor_return)
        # 表の中の Tab・Shift+Tab は、次・前のセルへ動く（2026-10-31 班長決定。table_ops.on_table_tab）
        self.text.bind("<Tab>", lambda e: self.on_table_tab(1))
        self.text.bind("<Shift-Tab>", lambda e: self.on_table_tab(-1))
        # Ctrl+Shift+V は、表にせず字のまま貼る（2026-10-31 班長決定）
        for mod in mods:
            for k in ("v", "V"):
                self.text.bind(f"<{mod}-Shift-Key-{k}>", lambda e: self.on_paste_plain())
        self.text.bind("<Alt-Shift-Left>", lambda e: (self.on_outline(-1), "break")[1])
        self.text.bind("<Alt-Shift-Right>", lambda e: (self.on_outline(1), "break")[1])
        for seq in ("<Control-Shift-Key-N>", "<Control-Shift-Key-n>"):
            self.bind(seq, lambda e: (self.on_plain(), "break")[1])

    # ======================================================================
    # 部品
    # ======================================================================

    def _build(self):
        """上にリボン（ウィンドウの幅いっぱい。Word や PDF のツールと同じ）、その下の左にプレビュー、右に入力欄を置く
        （2026-10-30 班長決定。それまでは、左のプレビューをウィンドウの上下いっぱいに置き、リボンは右の入力欄の上に
        置いていた。リボンが右の構文ファイルの名前の下にあり、PDF にも関わる「ファイル」の組が、構文ファイルだけの
        操作に見えたため）。左右の上には、それぞれのファイルの名前と、そのファイルの操作のボタンを置く。
        リボンの「表示」の［ナビゲーション］にチェックを入れたときだけ、プレビューの左（一番左）に見出しの一覧を出す
        （2026-11-24 班長指示。navigation.py）。プレビューも、［プレビュー］にチェックを入れたときだけ出す（同日 班長指示。
        欄の並びと幅は panes.py）。"""
        self._build_menu()
        self._build_ribbon(self)
        self.panes = panes = tk.PanedWindow(self, orient="horizontal", sashwidth=6, bd=0)
        panes.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._build_navigation(panes)
        # 左：プレビュー
        self._preview_pane = preview = ttk.Frame(panes)
        self._build_preview(preview)
        # 右：入力欄。下の部品から順に置く（入力欄が残りの高さを使う）
        self._work_pane = work = ttk.Frame(panes)
        panes.add(work, minsize=EDITOR_MIN_WIDTH, stretch="always")
        if self.cfg.preview_visible:
            self._add_preview_pane(PREVIEW_DEFAULT_WIDTH)
        if self.cfg.nav_visible:
            self._add_nav_pane(self.nav_start_width())
        self._build_name_row(work)
        # ナビゲーションの題の行の高さを、エディターの上の構文ファイルの名前の行（プレビューの上の PDF の名前の行と同じ
        # 高さ）にそろえる（一覧とプレビュー・エディターの上端をそろえる。プレビューを隠していても、そろうように）
        self._name_row.bind("<Configure>", lambda e: self._nav_head.configure(height=e.height), add="+")
        self.status = ttk.Label(work, style="Note.TLabel", padding=(4, 4, 0, 0))
        self.status.pack(side="bottom", fill="x")
        self._build_dictionary_list(work)
        self._build_editor(work)

    def _build_preview(self, preview):
        """プレビュー（PDF の名前・［印刷］・ページの番号、ページを並べる canvas）。ページはいつも欄の幅に合わせ、
        ページ送り・表示倍率のボタンは置かない（ページは、エディターのカーソル・ホイール・スクロールバーで送る。
        2026-10-30 班長決定）。"""
        # プレビューの上に PDF のファイル名を出し（2026-10-24 班長指示）、そのすぐ右に［印刷］を置く（右の構文ファイルの
        # 名前と［パスをコピー］と同じ形。2026-10-30 班長決定。それまではページ送りの段の右端）。行の右端にページの番号
        # （見ているページ / 全部のページ）。番号を先に置き、名前が長いときに押し出されないようにする
        self._pdf_name_row = row = ttk.Frame(preview)
        row.pack(fill="x")
        self.page_label = ttk.Label(row, style="Note.TLabel", width=9, anchor="e", padding=(0, 0, 0, 4))
        self.page_label.pack(side="right")
        self.pdf_name_label = ttk.Label(row, style="Note.TLabel", anchor="w", padding=(0, 0, 0, 4))
        self.pdf_name_label.pack(side="left")
        self._pdf_name_tip = tooltip.Tooltip(self.pdf_name_label, "")      # 省いたときだけ、名前の全体を出す
        # 実際のサイズで印刷する（2026-10-23 班長決定）
        self.print_button = ttk.Button(row, text="印刷", style="Small.TButton", command=self.on_print,
                                       state="normal" if printing.available() else "disabled")
        self.print_button.pack(side="left", padx=(8, 0), pady=(0, 4))
        row.bind("<Configure>", lambda e: self._fit_pdf_name(), add="+")
        holder = ttk.Frame(preview)
        holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(holder, yscrollincrement=PREVIEW_SCROLL_STEP)
        self._preview_yscroll = ttk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._on_yscroll)
        self._preview_yscroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._layout_pages())
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-3 if e.delta > 0 else 3, "units"))
        # 確認表示をクリックすると、その字の位置にエディターのカーソルを動かす（2026-10-23 班長指示）
        self.canvas.bind("<Button-1>", self.on_preview_click)

    def _build_name_row(self, work):
        """エディターの最上段：構文ファイルの名前と［パスをコピー］。"""
        # 構文ファイルの名前は、エディターのすぐ上に、プレビューの上の PDF のファイル名と高さをそろえて出す（2026-10-24
        # 班長指示。どちらの行にも同じ大きさのボタンがあるので、高さは自然にそろう）。名前の右に［パスをコピー］（構文
        # ファイルのフルパスをコピーする。Claude Code に「このファイルを直して」と渡す、Claude の添付の画面の「ファイル名」
        # の欄に貼る、などに使う。2026-10-24 班長指示）
        self._name_row = name_row = ttk.Frame(work)
        name_row.pack(fill="x")
        self.doc_id_label = ttk.Label(name_row, style="Note.TLabel", anchor="w", padding=(4, 0, 0, 4))
        self.doc_id_label.pack(side="left")
        self._vamd_name_text = ""
        self._vamd_name_tip = tooltip.Tooltip(self.doc_id_label, "")       # 省いたときだけ、名前の全体を出す
        name_row.bind("<Configure>", lambda e: self._fit_vamd_name(), add="+")
        # 行の右端に、エディターの表示の切り替え［構文］［書式付き］（メモ帳の表示の切り替えにならう。エディターだけに効く
        # 操作なので、エディターの上に置く。2026-12-06 班長指示。それまではリボンの「表示」の組の［マークダウン］のチェック
        # だった）。［構文］は記号をすべて出し、［書式付き］は記号を隠して書式を当てる（marks_view.py）。この PC の設定に覚える。
        # 右端から置き、名前が長いときに押し出されないようにする
        self.marks_var = tk.BooleanVar(value=self.cfg.show_marks)
        self.marks_switch = switch = ttk.Frame(name_row)
        switch.pack(side="right", pady=(0, 4))
        self.marks_buttons = {}
        for text, value in (("構文", True), ("書式付き", False)):
            b = ttk.Radiobutton(switch, text=text, value=value, variable=self.marks_var, style=theme.SEGMENT_STYLE,
                                command=self.on_toggle_marks, takefocus=False)
            b.pack(side="left")
            self.marks_buttons[text] = b
        self.copy_path_button = ttk.Button(name_row, text="パスをコピー", style="Small.TButton", command=self.on_copy_path)
        self.copy_path_button.pack(side="left", padx=(8, 0), pady=(0, 4))

    def _build_ribbon(self, parent):
        """リボン。ボタンは Word のリボンと同じ形にする（組の名前を下に、大小のボタン、重ねたときだけ枠。2026-10-24
        班長指示）。組の順は、ファイル・レイアウト・書式・挿入・編集・表示。大きいボタンは AI 連携の［選択範囲を仮名化］
        （2026-10-24 班長指示）と、幅があるときの［開く］［保存］［見出し］（2026-10-30 班長指示）。「AI 連携」の組は、ほかの組の流れから外し、白い地を枠で囲んでウィンドウの右上に置く（AI に渡す・
        取り込む操作だけの組であることを示す。ほかの組が折り返しても、右上から動かない。2026-10-30 班長決定）。"""
        top = ttk.Frame(parent)
        top.pack(fill="x", padx=8, pady=(8, 0))
        # 囲みを先に置く（ウィンドウが狭いときは、ほかの組の側が縮んで折り返す）
        self._ai_box = box = ttk.Frame(top, style="Border.TFrame", padding=1)
        box.pack(**self.AI_BOX_PACK)
        self.ai_ribbon = Ribbon(box, self.icons, boxed=True)
        self.ai_ribbon.pack()
        self.ribbon = rb = Ribbon(top, self.icons)
        # リボンの下に境界線は引かない（上にないので、下だけだと釣り合わない。2026-10-24 班長指示）
        rb.pack(side="left", fill="x", expand=True, anchor="n", pady=(0, 4))
        # ボタンのアイコンは、ボタンの字から icons.BUTTON_ICONS で引く（ribbon.py）
        # ［開く］［保存］［見出し］は、リボンが1段に入りきる幅があれば大きいボタンにする（入らなければ、折り返す前に
        # 小さくする。2026-10-30 班長指示。ribbon.py）
        g = rb.group("ファイル")
        g.small("開く", self.on_open, grow=True)
        # ［保存］は、いつも同じ見た目にする（保存していない変更があるときの青い枠は、2026-10-26 に外した。班長決定。
        # 保存していない変更は題の「＊」で示し、閉じる・開く・印刷・コピーの前に保存する〔尋ねる〕）
        self.save_button = g.small("保存", self.on_save, grow=True)
        # ［閉じる］は今の文書を閉じて新しい文書にする（VA Document は終わらない）。［オプション］（構文ファイルの
        # 保存場所とエディターの見た目。2026-10-24 班長指示）は、リボンに置かず、メニューバーの「ファイル」からだけ開く
        # （2026-11-14 班長指示。_build_menu）
        # ［新規作成］は置かない。起動したときから新しい文書があり、書き終えたら［閉じる］で新しい文書に戻す。白紙のまま
        # 変えていない間は、［閉じる］を押せない（標準 02「メニュー」。2026-11-21 班長決定）
        self.close_button = g.small("閉じる", self.on_close_document)
        # 過去の文書を使い回す［コピーとして開く］［名前を付けて保存］は置かない（2026-10-25 班長決定。仕様.md の9.4）
        # 文書の種類・ページ番号の選択欄と、行番号・番号1字のチェックは「レイアウト」の組、文字列に記号を付けるボタンは
        # 「書式」の組にする（2026-10-25 班長指示で1つの「書式」の組から分け、2026-10-27 班長指示で［見出し］［箇条書き］
        # ［段落番号］を「スタイル」から「書式」の左端の列に移した）。組の名前は、見出しなどを移した後の中身に合わせて、
        # 「スタイル」から Word のタブの名前の「レイアウト」に改めた（行番号・余白などのページ設定がある。挿入・表示と
        # 同じくタブの名前を使う。2026-10-27 班長決定）。選択欄の左端をそろえる。［左］は 2026-12-07 班長指示で置いた。
        # 同じボタンをもう一度押すと解除する（2026-10-23・24 班長指示）
        g = rb.group("レイアウト")
        frame, (self.doc_type_box, self.page_number_box) = labeled_rows(g.body, [
            ("文書の種類", lambda m: ttk.Combobox(m, state="readonly", width=16,
                                                values=[d.label for d in DOC_TYPES.values()])),
            ("ページ番号", lambda m: ttk.Combobox(m, state="readonly", width=16,
                                                values=list(PAGE_NUMBER_LABELS.values())))])
        # 行番号は、ページ番号の選択欄の下に置くチェックで付ける（VA公用文のセットアップと同じく、ページ番号と並べる。
        # 内容証明では付けない。2026-10-24 班長指示）。［番号1字］を足したので、右ではなく選択欄の左端にそろえる
        # （2026-10-26 班長了承）
        self.line_numbers_var = tk.BooleanVar(value=False)
        self.line_numbers_check = tk.Checkbutton(frame, text="行番号", variable=self.line_numbers_var,
                                                 command=self.on_settings_changed)
        self.line_numbers_check.grid(row=2, column=1, sticky="w", pady=1)
        # 見出し番号を全角1字の幅に縮めるチェック（VA疑似アウトラインの「数字を全角1文字扱いにする」。複合見出しの
        # 上下の字をそろえるため。2026-10-26 班長指示）。行番号と同じ行の、選択欄の名前の列に置く（選択欄の下に並べると詰まる）。契約書1・技術文書では使えない
        self.one_width_var = tk.BooleanVar(value=False)
        self.one_width_check = tk.Checkbutton(frame, text="番号1字", variable=self.one_width_var,
                                              command=self.on_settings_changed)
        self.one_width_check.grid(row=2, column=0, sticky="w", pady=1)
        g.block(frame)
        self.doc_type_box.bind("<<ComboboxSelected>>", self.on_settings_changed)
        self.page_number_box.bind("<<ComboboxSelected>>", self.on_settings_changed)
        # 「書式」の組：左端の列に［見出し］［箇条書き］［段落番号］［インデント］を上から順に置き（見出しは ## で付け、レベルは
        # エディターで # の数を直す。2026-10-25 班長指示。2026-10-27 に「スタイル」〔今の「レイアウト」〕から移した。
        # ［インデント］は、2026-12-07 班長指示で、配置のボタンの右の列の一番上から［段落番号］の下に移した。［見出し］を
        # 大きくしたときは［箇条書き］〜［インデント］で1列、小さいときは［インデント］だけの列になる。ribbon.break_column）、
        # その右の列に［太字］［傍点］［均等割付］を上から順に置き（2026-10-24 班長指示）、その右に配置のボタン
        # ［左］［中央］［右］（［左］は 2026-12-07 班長指示で足した。見出しの段に合わせた自動のインデントの中でも左端に
        # 寄せたいときのため。->0 と同じ。それまでは「標準が左なので要らない」として置かなかった）
        g = rb.group("書式")
        for label, mark in (("見出し", HEADING_BUTTON_MARK), ("箇条書き", BULLET_MARK), ("段落番号", NUMBER_MARK)):
            g.small(label, lambda m=mark: self.on_paragraph_kind(m), grow=label == "見出し")
        g.small("インデント", self.on_indent)
        g.break_column()
        g.small("太字", self.on_bold)
        g.small("傍点", self.on_dots)
        g.small("均等割付", self.on_distribute)
        for label, mark in (("左", LEFT_MARK), ("中央", CENTER_MARK), ("右", RIGHT_MARK)):
            g.small(label, lambda m=mark: self.on_align(m))
        # ［表題］は配置のボタンの右の列の一番上に置く（2026-12-07 班長指示で［左］の場所から移した）
        g.small("表題", lambda: self.on_align(TITLE_MARK))
        # ［ヘッダー］は、選んだ行の行頭に [HEADER] を付け外しする。配置のボタンと同じく行頭の記号を付け外しするので、
        # ［表題］の下に置く（2026-10-25 班長指示。2026-12-07 までは［インデント］の下）。［フッター］は［ヘッダー］の下に置き、行頭に [FOOTER] を付け外し
        # する（2026-10-25 にはボタンを置かず手で書くとしたが、2026-11-03 班長指示で足した）
        g.small("ヘッダー", lambda: self.on_area(HEADER_MARK))
        g.small("フッター", lambda: self.on_area(FOOTER_MARK))
        # 1行あけるのは、エディターの空の行で行う（Word と同じ。［空行］は置かない。2026-10-23 班長決定）
        g = rb.group("挿入")
        for label, mark in (("改ページ", PAGE_BREAK_MARK), ("セクション区切り", SECTION_BREAK_MARK),
                            ("目次", TOC_MARK)):   # 載せる見出しのレベルは手で直す（2026-10-24）
            g.small(label, lambda m=mark: self.on_line_mark(m))
        # ［表］：空の表（マークダウンの表）を入れる。表の中で押すと、列の追加などのメニューを出す。Excel・Word の表の
        # コピーは Ctrl+V で表になる（2026-10-31 班長決定）。［表］［画像］も、［開く］などと同じく、幅があれば大きい
        # ボタンにする（2026-11-03 班長指示）
        self.table_button = g.small("表", self.on_table, grow=True)
        # ［画像］：画像ファイルを選んで [IMAGE n]{幅} の行を入れる。クリップボードの画像は Ctrl+V（Win+V も）で入れる
        # （2026-10-29 班長決定）。画像の行で押すと、差し替え・幅のメニューを出す（2026-10-31 班長決定）
        self.image_button = g.small("画像", self.on_image, grow=True)
        # 見出しの前の空行は、ボタンを置かず、見出しの行を選んで Enter を押して同じ段にそろえる（2026-10-28 班長決定）
        # 検索・置換は「編集」の組にする（Word のリボンのホームのタブと同じ名前。2026-10-23 班長決定）
        g = rb.group("編集")
        g.small("検索", lambda: self.on_find(False))
        g.small("置換", lambda: self.on_find(True))
        # 蛍光ペンは「表示」の組にして、「編集」の右に置く（確認表示だけに出し、PDF・印刷には出さない。2026-10-24 班長指示）
        g = rb.group("表示")
        # 左の列に、上から［AI 連携］［プレビュー］［ナビゲーション］のチェック、右の列に［蛍光ペン］（2026-11-24 班長指示）。
        # ［AI 連携］：チェックを外すと、「仮名化する語」の一覧・「AI 連携」の組・エディターの右クリックの［選択範囲を仮名化…］を
        # 隠す（AI を使わない利用者のため。同日 班長決定。ai_ops._sync_ai_area）。仮名化する語がある間は、外せない
        self.ai_var = tk.BooleanVar(value=self.cfg.ai_visible)
        self.ai_check = tk.Checkbutton(g.body, text="AI 連携", variable=self.ai_var, command=self.on_toggle_ai)
        g.stack(self.ai_check)
        # ［ナビゲーション］：チェックを入れたときだけ、一番左に見出しの一覧を出す（Word の［表示］の［ナビゲーション
        # ウィンドウ］と同じ。2026-11-24 班長指示）。出すかどうかは、この PC の設定に覚える。［蛍光ペン］の下の行に置く
        # （同日 班長指示）
        # ［プレビュー］：チェックを入れたときだけ、プレビューを出す（［蛍光ペン］と［ナビゲーション］の間。2026-11-24 班長
        # 指示）。隠している間も、開く・保存・印刷（Ctrl+P）などは使える
        self.preview_var = tk.BooleanVar(value=self.cfg.preview_visible)
        self.preview_check = tk.Checkbutton(g.body, text="プレビュー", variable=self.preview_var,
                                            command=self.on_toggle_preview)
        g.stack(self.preview_check)
        self.nav_var = tk.BooleanVar(value=self.cfg.nav_visible)
        self.nav_check = tk.Checkbutton(g.body, text="ナビゲーション", variable=self.nav_var,
                                        command=self.on_toggle_navigation)
        g.stack(self.nav_check)
        # エディターの記号を出す・隠す切り替えは、2026-12-06 班長指示で、ここ（［マークダウン］のチェック）からエディターの上の
        # ［構文］［書式付き］に移した（_build_name_row）
        self.highlight_button = g.small("蛍光ペン", self.on_highlight)     # 押してから範囲を選ぶ（highlight_pen.py）
        # 仮名化・コピー・貼り付けは一連の操作なので、1つの組にする（2026-10-23 班長指示）。［選択範囲を仮名化］は
        # 大きいボタン、［コピー］［貼り付け］はその右に積む小さいボタンにする（2026-10-24・25 班長指示）
        g = self.ai_ribbon.group("AI 連携")
        self.register_button = g.large("選択範囲を\n仮名化", self.on_register)
        g.small("コピー", self.on_copy_vamd)
        g.small("貼り付け", self.on_import)
        # 組の大きさが決まってから（画面に出たとき・大きさが変わったとき）高さをそろえる。［開く］などを大きくした・
        # 小さくしたときは、ほかの組の高さが変わるので、それも待ってそろえ直す
        self.ai_ribbon.bind("<Configure>", lambda e: self._align_ribbon_heights(), add="+")
        rb.bind("<Configure>", lambda e: self.after_idle(self._align_ribbon_heights), add="+")

    def _align_ribbon_heights(self):
        """「AI 連携」の囲みと、ほかの組の高さをそろえる（組の名前の下端をそろえる）。囲みの枠と余白の分（上下で
        2 画素ずつ）を差し引く。"""
        frame = 4
        main = max((g.winfo_reqheight() for g in self.ribbon.groups), default=0)
        ai = max((g.winfo_reqheight() for g in self.ai_ribbon.groups), default=0)
        # 「AI 連携」を隠しているときは、ほかの組の高さだけで決める
        height = max(main, ai + frame) if self._ai_box.winfo_manager() else main
        if height != self.ribbon._min_height:
            self.ribbon.set_min_height(height)
            self.ai_ribbon.set_min_height(height - frame)

    def _build_dictionary_list(self, work):
        """仮名化した語の一覧（エディターの下。下の状態の欄の上）。"""
        self._dictionary_frame = bottom = ttk.Frame(work, padding=(4, 6, 0, 0))
        bottom.pack(side="bottom", fill="x")
        # 一覧の題の右に、変え方を添える（［解除］［変更］のボタンは置かず、行のダブルクリックで開く変更の画面で
        # 変える・解除する。画面を簡潔にし、仮名化の解除を手軽にしすぎないため。2026-10-27 班長指示）
        title_row = ttk.Frame(bottom)
        title_row.pack(anchor="w")
        # 題は「仮名リスト」、列の見出しは「仮名」（2026-11-27 班長指示。それまでは「仮名化する語」「記号」）
        ttk.Label(title_row, text="仮名リスト").pack(side="left")
        ttk.Label(title_row, text="（ダブルクリックで編集）", style="Note.TLabel").pack(side="left")
        # 同じ案件のほかの文書（書式付きファイル・構文ファイル）から、仮名化した語を今の一覧に足す（2026-10-29 班長決定）
        ttk.Button(title_row, text="ファイルから読み込む", style="Small.TButton", command=self.on_load_entries
                   ).pack(side="left", padx=(8, 0))
        tree_row = ttk.Frame(bottom)
        tree_row.pack(fill="x")
        # 字は、ナビゲーションと同じ書体・大きさ・行の間隔（オプションの「ナビゲーション・仮名リスト」。2026-11-24 班長指示）
        self.tree = ttk.Treeview(tree_row, columns=("token", "word", "kind"), show="headings", height=4,
                                 selectmode="browse", style=theme.LIST_STYLE)
        for col, label, width in (("token", "仮名", 120), ("word", "元の語", 300), ("kind", "種別", 80)):
            self.tree.heading(col, text=label, anchor="w")
            self.tree.column(col, width=width, anchor="w", stretch=col == "word")
        tys = ttk.Scrollbar(tree_row, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tys.set)
        self.tree.pack(side="left", fill="x", expand=True)
        tys.pack(side="left", fill="y")
        # 行をダブルクリックすると、その語の記号と元の語を変える画面を開く（2026-10-25 班長決定。登録した語の誤りの
        # 訂正と、文書をまたいでそろえる記号の付け替え。画面の下の［解除］で仮名化を解除する。2026-10-27 班長指示。
        # ［すべて解除］は、押すと構文ファイルが実名だらけになるので置かない）
        self.tree.bind("<Double-Button-1>", lambda e: self.on_edit_entry() if self.tree.identify_row(e.y) else None)

    def _build_editor(self, work):
        """エディター（入力欄）と、記号・太字・検索などの色付けの設定。"""
        # エディターは常に仮名（記号）で表示し、実名は確認表示で見る（実名・仮名の切り替えはなくした。2026-10-24 班長決定）
        self._editor_frame = editor = ttk.Frame(work, padding=(4, 0, 0, 0))
        editor.pack(fill="both", expand=True)
        self.text = tk.Text(editor, wrap="char", undo=True, font=theme.editor_font(self), padx=6, pady=6,
                            **theme.editor_spacing(self))
        self._init_current_line()       # 現在行の強調表示（2026-11-27 班長指示）
        self._init_pen()                # 蛍光ペンの状態（押してから範囲を選ぶ。2026-11-30 班長指示）
        self._init_marks_view()         # ［マークダウン］：記号を隠して書式を当てる（2026-11-30 班長指示）
        ys = ttk.Scrollbar(editor, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=lambda first, last: (ys.set(first, last), self._schedule_current_line()))
        ys.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_configure("registered", background=theme.REGISTERED_BG)
        # 配置・改ページなどの記号（:=: など）は、確認表示の印と同じ青い字で示す（2026-10-23 班長指示）
        self.text.tag_configure("mark", foreground=theme.ACCENT)
        # 太字（**文字**）の字は、エディターでも太く示す（2026-10-24）
        family, size = theme.editor_font(self)
        self.text.tag_configure("bold", font=(family, size, "bold"))
        # 傍点（*文字*）の字は、エディターでは下線で示す（Tk の入力欄は字の上に点を描けないため）
        self.text.tag_configure("dots", underline=True)
        # 蛍光ペン（==文字==）の字は黄色の地で示す。仮名化した語・検索で見つけた字の地の色を優先する（下に置く）
        self.text.tag_configure("highlight", background=theme.HIGHLIGHT_BG)
        self.text.tag_lower("highlight")
        self.text.bind("<<Modified>>", self.on_text_modified, add="+")     # 現在行の置き直し（_init_current_line）を消さない
        # IME の入力中の文字を、エディターと同じ書体・大きさで表示する（2026-10-23 班長指摘）
        self.text.bind("<FocusIn>", lambda e: self.after_idle(self._fit_ime), add="+")
        # 貼り付け（Ctrl+V）は、仮名化した語を記号に置き換えて貼る（エディターは常に仮名。2026-10-24）
        self.text.bind("<<Paste>>", self._on_paste)
        # Ctrl+Z・Ctrl+Y は、仮名化の登録・解除も一緒に戻す（2026-11-01 班長決定）
        self.text.bind("<<Undo>>", self.on_undo)
        self.text.bind("<<Redo>>", self.on_redo)
        # 右クリックのメニュー（コピー・貼り付け。2026-11-15 班長指示。editor_ops）
        self._init_editor_menu()
        # エディターでカーソルを動かすと、その字のあるページを確認表示に出す（2026-10-23 班長指示）
        self._caret_job = None
        # マウスで押したときは待たずに出す。キーで動かすときは、押し続けている間に何度も描かないよう、少し待つ（2026-11-27
        # 班長指摘「プレビューの反応がやや遅い」。それまでは、どちらも 0.12 秒待っていた）
        self.text.bind("<KeyRelease>", lambda e: self._schedule_caret(), add="+")
        self.text.bind("<ButtonRelease-1>", lambda e: self._schedule_caret(0), add="+")
        self.text.tag_configure("found", background=theme.FOUND_BG)
        self.text.tag_configure("found_current", background=theme.CURRENT_FOUND_BG, foreground=theme.CURRENT_FOUND_FG)
        # AI の回答で変わった段落の印（右端の青い線。Word の変更線と同じ考え方。左端では行頭のマークダウンの記号の
        # じゃまになるため、右端にする。2026-10-24 班長指示）
        self.text.tag_configure("changed", rmargin=theme.CHANGE_BAR_WIDTH, rmargincolor=theme.ACCENT)
        self.text.tag_lower("found", "sel")
        self._lower_current_line()      # 現在行の地の色は、ほかの印（蛍光ペンなど）の下に置く（current_line.py）

    # ======================================================================
    # ヘルプ・診断情報（2026-11-10 班長決定：Python のツールに、次の版上げのときに入れる。VA mints・VA Case と同じ形）
    # ======================================================================

    def _build_menu(self):
        """メニューバーの「ファイル」（開く・保存・閉じる・オプション）と「ヘルプ」（診断情報をコピー・VA Document
        について）。ほかの操作はリボンに置く。［オプション］は、リボンから外し、「ファイル」からだけ開く（2026-11-14 班長指示。項目の名前の「…」は、
        画面が開くことを示す。VA Case の「この PC の設定…」と同じ）。

        メニューバーは、ウィンドウを表示してから付ける（after_idle）。表示する前に、ウィンドウのアイコンとメニューバーを
        両方付けると、Windows の Tk が、覚えておいたウィンドウの大きさ（高さがメニューバーの分だけ縮む）か位置を
        取り違え、起動するたびにウィンドウが縮んだり、前の位置に戻らなかったりする（2026-11-13 に確かめた）。"""
        bar = tk.Menu(self)
        f = tk.Menu(bar, tearoff=False)
        # ［開く］［保存］［閉じる］は、リボンのボタンと同じ操作（2026-11-14 班長指示「［ファイル］に項目を足す」）。
        # ［オプション…］は一番下に置き、［印刷］は置かない（印刷はプレビューの上の［印刷］から。同日 班長指示）。
        # 「…」は画面が開くもの
        f.add_command(label="開く…", command=lambda: self.on_open(), accelerator="Ctrl+O")
        f.add_command(label="保存", command=lambda: self.on_save(), accelerator="Ctrl+S")
        f.add_command(label="閉じる", command=lambda: self.on_close_document(), accelerator="Ctrl+W")
        f.add_separator()
        f.add_command(label="オプション…", command=lambda: self.on_options())
        bar.add_cascade(label="ファイル", menu=f)
        self.file_menu = f
        self._update_close_state()
        h = tk.Menu(bar, tearoff=False)
        h.add_command(label="診断情報をコピー", command=self.on_copy_diagnostics)
        h.add_separator()
        h.add_command(label=f"{APP_NAME} について", command=self.on_about)
        bar.add_cascade(label="ヘルプ", menu=h)
        self.menu_bar, self.help_menu = bar, h
        self.after_idle(lambda: self.configure(menu=bar))

    ABOUT_LINE = "実名を AI に渡さずに、VA公用文と同じ書式の文書を作る"
    # 「AI 連携」の囲みの置き方（隠して出し直すときも、同じ置き方にする）
    AI_BOX_PACK = {"side": "right", "anchor": "n", "pady": (0, 4)}

    def about_text(self):
        """「について」の文。VA Case・VA FAX と同じ形：名前と版・1行の説明・空の行・作った者・ライセンス（2026-11-14
        班長指示「「について」の書き方は、VA CASEに合わせる」。ライセンスは Ver300 から MIT License。それまでは AGPL-3.0。
        部品のライセンスは、配布物に添える THIRD_PARTY_NOTICES.txt に書く）。"""
        return f"{APP_NAME}  {VERSION_LABEL}\n{self.ABOUT_LINE}\n\nVBAアセット（vba-assets.net）\nMIT License"

    def on_about(self):
        messagebox.showinfo(APP_NAME, self.about_text(), parent=self)

    def report_callback_exception(self, exc_type, exc, tb):
        """画面の処理（ボタン・キーなど）で起きた、予期しない誤りを覚える（Tk の既定どおり、出力にも出す）。"""
        self.errors.record(exc, "画面の処理")
        super().report_callback_exception(exc_type, exc, tb)

    def on_copy_diagnostics(self):
        """診断情報をクリップボードに写す（利用者がメニューを選んだときだけクリップボードを使う。仕様.md の10）。"""
        text = self.diagnostic_text()
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo(APP_NAME, "診断情報をコピーしました。\n\n"
                            "不具合を相談するときは、これを貼り付けて渡してください。版・環境・設定・件数・誤りの起きた"
                            "場所だけが入っていて、文章の中身、仮名化した語、ファイルの名前、ファイルやフォルダの場所は"
                            "入っていません。\n"
                            "渡す前に、メモ帳などに貼り付けて、中身を確かめることができます。", parent=self)

    def diagnostic_text(self):
        """診断情報の文。中身（文章・仮名化した語と記号・ファイルの名前・場所・例外のメッセージの本文）を一切入れない
        （diagnostics.py の冒頭）。"""
        d = diagnostics
        cfg, s = self.cfg, self.session
        yes = lambda flag: "はい" if flag else "いいえ"
        lines = [f"{APP_NAME} 診断情報（{time.strftime('%Y-%m-%d %H:%M')}）",
                 "※ 文章の中身、仮名化した語と記号、ファイルの名前、ファイルやフォルダの場所、利用者と PC の名前は"
                 "入っていません。", ""]
        lines += ["■ 環境"] + d.environment_lines(self, APP_NAME, VERSION_LABEL) + [""]
        default_folder = Path(cfg.vamd_folder) == vamd.default_folder()
        lines += ["■ この PC の設定",
                  f"新しい文書の既定：{DOC_TYPES[cfg.doc_type].label}・ページ番号 {PAGE_NUMBER_LABELS[cfg.page_number]}・"
                  f"行番号 {yes(cfg.line_numbers)}・番号1字 {yes(cfg.one_width)}",
                  f"構文ファイルの保存場所：{'既定の場所' if default_folder else '変えた場所'}・"
                  f"{d.folder_state(cfg.vamd_folder)}",
                  f"PDF を保存したフォルダ（覚えている数）：{len(cfg.pdf_folders)}",
                  f"エディター：書体 {cfg.editor_font_family or '既定'}・{cfg.editor_font_size}pt・"
                  f"行の間隔 {cfg.editor_line_spacing_pt}pt",
                  f"ナビゲーション：書体 {cfg.nav_font_family or '既定'}・{cfg.nav_font_size}pt・"
                  f"行の間隔 {cfg.nav_line_spacing_pt}pt",
                  f"AI への指示：{'書き換えあり' if cfg.ai_prompt else '既定'}",
                  f"ウィンドウ：{cfg.window_geometry or '設定なし'}・最大化 {yes(cfg.window_zoomed)}・"
                  f"プレビューの幅 {cfg.preview_width}・プレビュー {yes(cfg.preview_visible)}・"
                  f"ナビゲーション {yes(cfg.nav_visible)}・AI 連携 {yes(cfg.ai_visible)}", ""]
        text = self.raw_text()
        try:
            modified = s.is_modified(self.real_text())
        except Exception as e:
            modified = f"確かめられない（{type(e).__name__}）"
        kinds = {}
        for entry in s.dictionary.entries.values():
            kinds[entry.kind] = kinds.get(entry.kind, 0) + 1
        pages = len(self._page_tops) if self._preview_doc is not None else 0
        lines += ["■ 今の文書",
                  f"文書の種類：{s.doc_type.label}・ページ番号 {PAGE_NUMBER_LABELS[s.settings.page_number]}・"
                  f"行番号 {yes(s.settings.line_numbers)}・番号1字 {yes(s.settings.one_width)}",
                  f"保存：{f'版 {s.version}' if s.version else 'まだ'}・保存していない変更 "
                  f"{modified if isinstance(modified, str) else yes(modified)}・"
                  f"構文ファイル {'開いたファイル' if s.vamd_file else '決まったフォルダ'}",
                  f"エディター：{len(text)} 字・{text.count(chr(10)) + 1 if text else 0} 行",
                  "仮名化した語：" + (f"{len(s.dictionary.entries)} 語（"
                                    + "・".join(f"{k} {n}" for k, n in sorted(kinds.items())) + "）"
                                    if s.dictionary.entries else "なし"),
                  f"画像：{len(s.images)} 枚・プレビュー：{pages} ページ・"
                  f"組んだときの知らせ {'あり' if self._layout_warning else 'なし'}"]
        records = self.errors.records
        lines += ["", f"■ 起きた誤り（新しいものから {min(len(records), d.SHOW_ERRORS)} 件。覚えているのは全 {len(records)} 件）"]
        if not records:
            lines.append("なし")
        for r in reversed(records[-d.SHOW_ERRORS:]):
            lines += d.format_record(r)
        return "\n".join(lines) + "\n"

    # ======================================================================
    # 入力欄
    # ======================================================================

    def _load_text(self, text):
        """入力欄の中身を入れ替える（実名の文章を渡す。エディターには、仮名化した語を記号に置き換えて入れる）。"""
        self._loading = True
        self.set_pen(False)             # 蛍光ペンの状態は、文書を入れ替えたらやめる
        self.text.delete("1.0", "end")
        self.text.insert("1.0", self.session.dictionary.pseudonymize(text))
        self.text.edit_reset()
        self._undo_steps, self._redo_steps = [], []     # Ctrl+Z で戻せる仮名化の登録・解除（ai_ops.on_undo）
        self._ai_forced = False         # 仮名化する語があるので「AI 連携」を出している文書か（ai_ops._sync_ai_area）
        self.text.edit_modified(False)
        self._loading = False
        self._sync_settings_boxes()
        self._refresh_dictionary()
        self._update_title()
        self.register_button.configure(state="normal")
        self.refresh()

    def raw_text(self):
        return self.text.get("1.0", "end-1c")

    def real_text(self):
        """実名の文章（エディターの記号を、仮名化した語に戻したもの。仮名化した語にない記号は、記号のまま）。"""
        return self.session.dictionary.restore(self.raw_text())[0]

    def on_text_modified(self, event=None):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if not self._loading:
            self._update_title()
            self.refresh(delay=True)

    def refresh(self, delay=False):
        if self._refresh_job is not None:
            self.after_cancel(self._refresh_job)
            self._refresh_job = None
        if delay:
            self._refresh_job = self.after(REFRESH_DELAY_MS, self.refresh)
            return
        self._tokenize_editor()
        self._highlight()
        self._render_preview()
        self._apply_marks_view()        # 組んだ結果の左の位置・番号を使う（marks_view.py）
        self._refresh_navigation()

    def _fit_ime(self):
        family, size = theme.editor_font(self)
        if family != "TkFixedFont":
            ime.set_composition_font(self.text, family, size)

    # ======================================================================
    # 文書の設定・オプション・ウィンドウ
    # ======================================================================

    def on_settings_changed(self, event=None):
        labels = {d.label: d.key for d in DOC_TYPES.values()}
        pages = {v: k for k, v in PAGE_NUMBER_LABELS.items()}
        doc_type = labels[self.doc_type_box.get()]
        self.session.settings = vamd.Settings(doc_type, pages[self.page_number_box.get()], self.line_numbers_var.get(),
                                              self.one_width_var.get()).normalized()
        self._sync_settings_boxes()
        # 次に起動したときの新しい文書も、この設定で始める（2026-10-23 班長指示）
        self.cfg.remember_settings(self.session.settings)
        config.save(self.cfg)
        self._update_title()
        self.refresh()

    def _sync_settings_boxes(self):
        s = self.session.settings
        self.doc_type_box.set(self.session.doc_type.label)
        self.page_number_box.set(PAGE_NUMBER_LABELS[s.page_number])
        self.line_numbers_var.set(s.line_numbers)
        self.line_numbers_check.configure(state="normal" if s.allows_line_numbers() else "disabled")
        self.one_width_var.set(s.one_width)
        self.one_width_check.configure(state="normal" if s.allows_one_width() else "disabled")


    # ---------- ウィンドウの大きさ・位置（前回終了したときに戻す。2026-10-23 班長指示） ----------

    def _restore_window(self):
        cfg = self.cfg
        if cfg.window_geometry and _on_screen(cfg.window_geometry):
            self.geometry(cfg.window_geometry)
            self._normal_geometry = cfg.window_geometry
        if cfg.window_zoomed:
            try:
                self.state("zoomed")
            except tk.TclError:
                pass
        # 左右の欄の幅（ナビゲーション・プレビュー）は、ウィンドウの大きさが決まってから置く（panes.py）
        self._restore_panes()
        self.bind("<Configure>", self._on_window_configure, add="+")

    def _on_window_configure(self, event=None):
        # 最大化していないときの大きさ・位置を覚えておく（最大化したまま閉じても、元の大きさに戻せるように）
        if event is not None and event.widget is self and self.state() == "normal":
            self._normal_geometry = self.geometry()

    def _remember_window(self):
        cfg = self.cfg
        try:
            zoomed = self.state() == "zoomed"
            cfg.window_zoomed = zoomed
            cfg.window_geometry = (self._normal_geometry if zoomed and self._normal_geometry else self.geometry())
            self._remember_panes()
        except tk.TclError:
            pass
        # 文書の種類・ページ番号も覚える（次に起動したときの新しい文書は、この設定で始める。2026-10-23 班長指示）
        cfg.remember_settings(self.session.settings)

    def on_options(self):
        """オプション（構文ファイルの保存場所、エディターの書体・字の大きさ・行の間隔。2026-10-24 班長指示。ナビゲーションの
        書体・字の大きさ・行の間隔。2026-11-24 班長指示）。"""
        dlg = OptionsDialog(self, self.cfg, theme.editor_font_choices(self), config.FONT_SIZE_RANGE,
                            config.LINE_SPACING_RANGE, self.session.prompt or vamd.PROMPT, vamd.PROMPT,
                            config.NAV_LINE_SPACING_RANGE)
        r = dlg.result
        if r is None:
            return
        old_folder = Path(self.cfg.vamd_folder)
        if Path(r["vamd_folder"]).resolve() != old_folder.resolve():
            # 今の文書は、これまでの場所の構文ファイルを使い続ける（新しい文書から、新しい場所に保存する）
            current = old_folder / vamd.file_name(self.session.doc_id)
            if self.session.vamd_file is None and current.exists():
                self.session.vamd_file = current
            self.cfg.vamd_folder = r["vamd_folder"]
        self.cfg.editor_font_family = r["font_family"]
        self.cfg.editor_font_size = r["font_size"]
        self.cfg.editor_line_spacing_pt = r["line_spacing"]
        self.cfg.nav_font_family = r["nav_font_family"]
        self.cfg.nav_font_size = r["nav_font_size"]
        self.cfg.nav_line_spacing_pt = r["nav_line_spacing"]
        if r["prompt"] is not None:
            # AI への指示：すべての文書に共通（2026-10-28 班長決定）。今の文書の保存してある構文ファイルの指示も書き直す。
            # ほかの文書は、開いて保存するときに書き直す
            custom = None if vamd.is_default_prompt(r["prompt"]) else r["prompt"]
            self.session.prompt = custom
            self.cfg.ai_prompt = custom or ""
            self.cfg.ai_prompt_base = vamd.PROMPT_SHA256 if custom else ""
            self.session.rewrite_prompt()
        config.save(self.cfg)
        self._apply_editor_prefs()
        self.status.configure(text="オプションを変えました。")

    def _apply_editor_prefs(self):
        """オプションのエディター・ナビゲーションの書体・字の大きさ・行の間隔を、エディターと一覧に当てる。"""
        theme.set_editor_prefs(self.cfg.editor_font_family, self.cfg.editor_font_size, self.cfg.editor_line_spacing_pt)
        family, size = theme.editor_font(self)
        self.text.configure(font=(family, size), **theme.editor_spacing(self))
        self.text.tag_configure("bold", font=(family, size, "bold"))
        self._fit_ime()
        theme.apply_nav_prefs(self, self.cfg.nav_font_family, self.cfg.nav_font_size, self.cfg.nav_line_spacing_pt)

    def on_close(self):
        # 仮名化した語の一覧が消えることは確かめない（保存した文書は、開き直せば構文ファイルと PDF を突き合わせて
        # 作り直せる。保存していない変更は _confirm_discard で尋ねる。2026-10-27 班長指示）
        if not self._confirm_discard():
            return
        self._remember_window()
        config.save(self.cfg)
        if self._preview_doc is not None:
            self._preview_doc.close()
        self.destroy()

    def _update_title(self):
        name = self.session.pdf_path.name if self.session.pdf_path else "新しい文書"
        try:
            modified = self.session.is_modified(self.real_text())
        except Exception:
            modified = True
        self.title(f"{'＊' if modified else ''}{name} - {APP_NAME}")
        self._update_close_state()
        # 確認表示の上に PDF、エディターの上に構文ファイルの名前と版を出す（2026-10-24 班長指示）。文書ID は
        # 構文ファイルの名前（<文書ID>.vamd）。保存するまではどちらもないので、そう書く
        s = self.session
        # 保存していない文書は、エディターが空なら「開かれていません」（起動したとき・閉じた後）、書いていれば
        # 「保存していません」（2026-10-24 班長指摘）
        none = "（開かれていません）" if not self.raw_text().strip() else "（保存していません）"
        # 題は「プレビュー」「エディター」（左の「ナビゲーション」にそろえる。2026-11-27 班長指示。それまでは
        # 「書式付き（PDF）ファイル」「構文（VAMD）ファイル」）
        self._pdf_name_text = (f"プレビュー：{s.pdf_path.name}" if s.pdf_path and s.version
                               else f"プレビュー：{none}")
        self._fit_pdf_name()
        # 版は画面に出さない（PDF と構文ファイルの組を確かめる内部の仕組み。古い回答の知らせなどで、必要なときだけ出す。
        # 2026-10-24 班長指示）
        self._vamd_name_text = f"エディター：{s.vamd_path.name}" if s.version else f"エディター：{none}"
        self._fit_vamd_name()
        self.copy_path_button.configure(state="normal" if s.version else "disabled")

    def is_blank(self):
        """白紙のまま変えていない新しい文書か（保存したことがなく、エディターが空。［閉じる］を押せない。標準 02「メニュー」。
        2026-11-21 班長決定）。"""
        s = self.session
        return s.pdf_path is None and s.saved_text is None and not self.raw_text().strip()

    def _update_close_state(self):
        # 組み立ての途中（エディター・ボタン・メニューがまだない）なら、後で呼ばれたときに合わせる。Tk を継いだ画面の
        # getattr はない属性を Tk に回すので、自分の属性だけを見る
        own = self.__dict__
        if "text" not in own:
            return
        state = "disabled" if self.is_blank() else "normal"
        if own.get("close_button") is not None:
            own["close_button"].configure(state=state)
        if own.get("file_menu") is not None:
            own["file_menu"].entryconfigure("閉じる", state=state)
        # ［印刷］も、白紙のまま変えていない間は押せない（刷るものがない。2026-11-24 班長指摘）。印刷できない PC（Mac など）
        # では、いつも押せない
        if own.get("print_button") is not None:
            own["print_button"].configure(state=state if printing.available() else "disabled")

    def _fit_pdf_name(self):
        """PDF の名前が行に入りきらないときは、後ろを「…」で省き、マウスを重ねると全体を出す（［印刷］とページの番号を
        押し出さないように。2026-10-30）。行の幅がまだ決まっていないときは、省かない。"""
        room = (self._pdf_name_row.winfo_width() - self.print_button.winfo_reqwidth()
                - self.page_label.winfo_reqwidth() - 16)
        self._fit_name(self.pdf_name_label, self._pdf_name_tip, self._pdf_name_text, room)

    def _fit_vamd_name(self):
        """構文ファイルの名前も同じく省く（［パスをコピー］と、右端の［構文］［書式付き］を押し出さないように。2026-12-06）。"""
        room = (self._name_row.winfo_width() - self.copy_path_button.winfo_reqwidth()
                - self.marks_switch.winfo_reqwidth() - 24)
        self._fit_name(self.doc_id_label, self._vamd_name_tip, self._vamd_name_text, room)

    def _fit_name(self, label, tip, text, room):
        """label に text を出す。room（画素）に入りきらないときは、後ろを「…」で省き、tip（マウスを重ねたときの説明）に
        全体を出す。room が決まっていない（1 以下）ときは、省かない。"""
        shown = text
        if room > 1:
            font = tkfont.nametofont(ttk.Style(self).lookup("TLabel", "font") or "TkDefaultFont")
            if font.measure(text) > room:
                while shown and font.measure(shown + "…") > room:
                    shown = shown[:-1]
                shown += "…"
        if str(label.cget("text")) != shown:
            label.configure(text=shown)
        tip.text = text if shown != text else ""


APP_USER_MODEL_ID = "VBAAssets.VADocument.Source"


def main():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        if not getattr(sys, "frozen", False):
            # python で起動したときも、タスクバーに VA Documentのアイコンを出す（python.exe のウィンドウとして
            # まとめられないようにする。2026-10-23 班長了承）。exe では、埋め込んだアイコンを使うので付けない
            # （インストーラーのショートカットとピン留めの扱いがずれないように）
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
            except Exception:
                pass
    path = sys.argv[1] if len(sys.argv) > 1 else None
    try:
        window = MainWindow(open_path=path)
    except Exception as e:
        # 起動できなかったことも覚える（次に起動できたときに、診断情報で渡せる）
        diagnostics.ErrorLog().record(e, "起動")
        raise
    window.mainloop()


if __name__ == "__main__":
    main()
