"""VA Documentの画面（tkinter・ttk。仕様.md の4）。

・画面のまとめ役。部品（mixin）を混ぜて使う：リボンとメニュー（app_ribbon.py）、エディターの操作（editor_ops.py。現在行の
  強調表示は current_line.py、表の挿入と表のセルは table_ops.py）、確認表示（preview.py）、
  ファイルの操作（file_ops.py：開く・保存・閉じる・印刷）、AI 連携（ai_ops.py：仮名化・コピー・取り込み）、
  ナビゲーション（navigation.py：シートと見出しの一覧。見出しの範囲の操作は outline.py）、欄の並びと幅（panes.py：ナビゲーション・
  プレビューを出す・隠す）、シートの切り替え・追加・削除（sheet_ops.py）、直前の設定の繰り返し（repeat.py：F4）。
・文書はシート（テキスト・テーブル）の並びで、編集の欄・リボンは、今のシートの種類で替わる。テーブルの欄は table/pane.py
  （Ver500）。「エディター」は、テキストのシートの入力欄のこと。
・エディターは常に仮名（記号）で表示し、実名は確認表示で見る（2026-10-24 班長決定）。
・確認表示は、組んだ PDF（メモリの中で作る）のページを画像にして表示する。文章を一時ファイルに書かない。
・外部と通信しない。クリップボードは、利用者がボタンを押したときだけ使う。
"""
import os
import re
import time
import sys
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import font as tkfont, messagebox, ttk

from . import APP_NAME, __version__, config, diagnostics, ime, manual, printing, theme, tooltip, vamd
from .ai_ops import AiMixin
from .app_ribbon import RibbonMixin
from .busy import busy
from .doctypes import DOC_TYPES, PAGE_NUMBER_LABELS, TEXT_SHEET
from .document import CENTER_MARK, LEFT_MARK, PAGE_BREAK_MARK, RIGHT_MARK
from .dialogs import OptionsDialog
from .editor_ops import EditorMixin
from .file_ops import FileMixin
from .icons import IconSet
from .navigation import NavigationMixin
from .panes import EDITOR_MIN_WIDTH, LIST_ROWS, PREVIEW_DEFAULT_WIDTH, PREVIEW_MIN_WIDTH, PaneMixin
from .preview import PREVIEW_SCROLL_STEP, PreviewMixin
from .repeat import RepeatMixin
from .session import Session
from .sheet_ops import SheetMixin
from .table import syntax
from .table.pane import TablePane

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


class MainWindow(RibbonMixin, SheetMixin, EditorMixin, PreviewMixin, FileMixin, AiMixin, NavigationMixin, PaneMixin,
                 RepeatMixin, tk.Tk):
    """メインの画面。エディターの操作（editor_ops）・確認表示（preview）・ファイルの操作（file_ops）・
    AI 連携（ai_ops）・ナビゲーション（navigation）・欄の並びと幅（panes）・シート（sheet_ops）・
    直前の設定の繰り返し（repeat）の部品を混ぜて使う。"""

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
        self.file_drop = False
        self._find_dialog = None
        self._declined_stamps = {}      # 外で書き換えられた構文ファイルを、取り込まないとした時刻など（シート番号 → 印）
        self._init_sheets()
        self._last_printer = ""         # 前に印刷したプリンター（起動している間だけ覚える）
        self.geometry("1530x900")       # テーブルのリボンも1段に入る幅（画面の幅 1920・拡大率 125% の最大化でも入る）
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
        self.bind("<FocusIn>", self._on_focus_in)
        self._bind_keys()
        # エクスプローラーからファイルを落として開く（ウィンドウの中の左右の枠・確認表示・エディター。2026-10-28 班長指示）
        self.file_drop = self._init_file_drop([self.panes, self.canvas, self.text, self.table_pane.grid.body])
        if open_path:
            self.after(100, lambda: self.open_path(Path(open_path)))
        self.after(300, self.notify_prompt_update)

    def notify_prompt_update(self):
        """ユーザーによって書き換えられた AI への指示を使っていて、書き換えた後に既定の指示が新しくなったときに、
        一度だけ知らせる（2026-10-28 班長決定）。知らせたら True。"""
        text_old = bool(self.session.prompt) and self.cfg.ai_prompt_base != vamd.PROMPT_SHA256
        table_old = bool(self.session.table_prompt) and self.cfg.table_prompt_base != syntax.PROMPT_SHA256
        if not text_old and not table_old:
            return False
        if text_old:
            self.cfg.ai_prompt_base = vamd.PROMPT_SHA256
        if table_old:
            self.cfg.table_prompt_base = syntax.PROMPT_SHA256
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

    def _key_mods(self):
        # Mac では、Ctrl に加えて Command（⌘）でも同じ働きにする（Mac のふつうのキー。2026-10-25）
        return ("Control", "Command") if self.tk.call("tk", "windowingsystem") == "aqua" else ("Control",)

    def _bind_keys(self):
        """ウィンドウのどこにいても効くキー。テキストとテーブルで働きの違うものは、今のシートの種類で分ける。"""
        for seq in self.TK_EMACS_KEYS:
            self.text.bind_class("Text", seq, "")

        def key(letter, text=None, table=None, mac=True, on_text=True):
            """Ctrl+letter を、テキストのシートでは text、テーブルのシートでは table の処理にする（None なら、入力欄のもとの働きに
            任せる）。on_text が偽なら、テーブルのシートでも、字の入力欄（セルの入力欄・検索の欄など）の中では、もとの働きに
            任せる（コピー・元に戻すなど）。mac が偽なら Command には付けない（Command+H は Mac で「隠す」）。"""
            def handler(e):
                command = table if self.table_active() else text
                if command is None or not on_text and self.table_active() and self.table_pane._focus_is_text():
                    return None
                command()
                return "break"
            # Caps Lock のときも効くよう、大文字・小文字の両方に付ける。このウィンドウの中だけで効く
            for mod in (self._key_mods() if mac else ("Control",)):
                for k in (letter, letter.upper()):
                    self.bind(f"<{mod}-Key-{k}>", handler)

        def both(letter, command, **kw):
            key(letter, command, command, **kw)
        pane = self.table_pane
        both("o", self.on_open)
        both("s", self.on_save)
        both("w", self.on_close_document)     # ［閉じる］（Word と同じ Ctrl+W。標準 02「メニュー」。2026-11-21 班長決定）
        both("p", self.on_print)
        both("f", lambda: self.on_find(False))
        both("h", lambda: self.on_find(True), mac=False)
        both("i", lambda: self.dispatch("on_indent"))   # インデント（付ける・外す。2026-10-24 班長指示）
        key("b", self.on_bold, lambda: pane.on_wrap("**"))
        key("l", lambda: self.on_align(LEFT_MARK))      # ［左］（Word と同じ Ctrl+L。2026-12-07）
        key("e", lambda: self.on_align(CENTER_MARK))
        key("j", self.on_justify)                       # 両端揃え：配置の記号を外す（Word と同じ Ctrl+J。2026-12-18 班長指示）
        # テーブルの Ctrl+R は、Excel と同じ「右へ引く」（右揃えのキーにしない。2026-12-13 班長指示）。テキストとテーブルで、Ctrl+R の
        # 働きは違う
        key("r", lambda: self.on_align(RIGHT_MARK), lambda: pane.on_fill("col"), on_text=False)
        key("d", None, lambda: pane.on_fill("row"), on_text=False)
        key("z", None, pane.on_undo, on_text=False)
        key("y", None, pane.on_redo, on_text=False)
        key("c", None, pane.on_copy_cells, on_text=False)
        key("x", None, lambda: pane.on_copy_cells(cut=True), on_text=False)
        key("v", None, pane.on_paste_cells, on_text=False)
        key("a", None, pane.grid.select_all, on_text=False)
        # 蛍光ペンは Word と同じ Ctrl+Alt+H（Ctrl+H の置換より細かい指定なので、こちらが先に効く）
        for k in ("h", "H"):
            self.bind(f"<Control-Alt-Key-{k}>", lambda e: (self.dispatch("on_highlight"), "break")[1])
        self.bind("<Key-F4>", self._on_repeat_key)      # 直前の設定の繰り返し（Excel と同じ。2026-12-19 班長指示）
        # テーブルの Ctrl+Shift+V は、字だけを貼る（2026-12-19 班長指示）。テキストの分は _bind_editor_keys
        for mod in self._key_mods():
            for k in ("v", "V"):
                self.bind(f"<{mod}-Shift-Key-{k}>",
                          lambda e: "break" if self.table_active() and pane.on_paste_cells_plain() else None)
        for seq in ("<Control-Shift-Key-N>", "<Control-Shift-Key-n>"):
            self.bind(seq, lambda e: None if self.table_active() else (self.on_plain(), "break")[1])

    def _bind_editor_keys(self):
        """テキストの入力欄（self.text）のキー。エディターのもとの働き（改行・選択を広げる・タブ）より先に受ける。"""
        mods = self._key_mods()
        for mod in mods:
            self.text.bind(f"<{mod}-Return>", lambda e: (self.on_line_mark(PAGE_BREAK_MARK), "break")[1])
            for k in ("i", "I"):
                self.text.bind(f"<{mod}-Key-{k}>", lambda e: (self.on_indent(), "break")[1])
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

    # ======================================================================
    # 部品
    # ======================================================================

    def _build(self):
        """上にリボン（ウィンドウの幅いっぱい。Word や PDF のツールと同じ）、その下の左に入力欄、右にプレビューを置く
        （左右は 2026-12-30 班長決定。それまでは逆だった。リボンは 2026-10-30 班長決定。それまでは、左のプレビューを
        ウィンドウの上下いっぱいに置き、リボンは右の入力欄の上に置いていた。リボンが右の構文ファイルの名前の下にあり、PDF にも関わる「ファイル」の組が、構文ファイルだけの
        操作に見えたため）。左右の上には、それぞれのファイルの名前と、そのファイルの操作のボタンを置く。
        リボンの「表示」の［ナビゲーション］にチェックを入れたときだけ、入力欄の左（一番左）に見出しの一覧を出す
        （2026-11-24 班長指示。navigation.py）。プレビューも、［プレビュー］にチェックを入れたときだけ出す（同日 班長指示。
        欄の並びと幅は panes.py）。"""
        self._build_menu()
        self._build_ribbon(self)
        self.panes = panes = tk.PanedWindow(self, orient="horizontal", sashwidth=6, bd=0)
        panes.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._build_navigation(panes)
        # 右：プレビュー
        self._preview_pane = preview = ttk.Frame(panes)
        self._build_preview(preview)
        # その左：入力欄。下の部品から順に置く（入力欄が残りの高さを使う）
        self._work_pane = work = ttk.Frame(panes)
        panes.add(work, minsize=EDITOR_MIN_WIDTH, stretch="always")
        if self.cfg.preview_visible:
            self._add_preview_pane(PREVIEW_DEFAULT_WIDTH)
        if self.cfg.nav_visible:
            self._add_nav_pane(self.nav_start_width())
        self._build_name_row(work)
        # ナビゲーションの題の行の高さを、エディターの上の構文ファイルの名前の行（プレビューの上の PDF の名前の行と同じ
        # 高さ）にそろえる（一覧とプレビュー・エディターの上端をそろえる。プレビューを隠していても、そろうように）
        self._name_row.bind("<Configure>", lambda e: [row.configure(height=e.height) for row in
                                                      (self._nav_head, self._pdf_name_row)], add="+")
        self.status = ttk.Label(work, style="Note.TLabel", padding=(4, 4, 0, 0))
        self.status.pack(side="bottom", fill="x")
        # 編集の欄と仮名リストは、間の境目をドラッグして、高さを変えられる（2026-12-15 班長指示。panes.py）
        self._work_rows = rows = tk.PanedWindow(work, orient="vertical", sashwidth=6, bd=0)
        rows.pack(fill="both", expand=True)
        self._build_dictionary_list(rows)
        self._build_editor(rows)
        self._init_list_pane()
        preview.lift()      # Tab キーで動く順を、欄の並び（ナビゲーション・入力欄・プレビュー）にそろえる

    def _build_preview(self, preview):
        """プレビュー（PDF の名前・ページの番号、ページを並べる canvas。今のシートのページだけを出す）。ページはいつも欄の幅に合わせ、
        ページ送り・表示倍率のボタンは置かない（ページは、エディターのカーソル・ホイール・スクロールバーで送る。
        2026-10-30 班長決定）。"""
        # プレビューの上に PDF のファイル名を出し（2026-10-24 班長指示）、行の右端にページの番号（見ているページ / 全部の
        # ページ。どちらも文書全体での番号）を出す。番号を先に置き、名前が長いときに押し出されないようにする。［印刷］は、
        # すべてのシートを刷るので、ここではなくリボンの「ファイル」の組に置く（2026-12-14 班長決定。それまでは PDF の名前の右）
        self._pdf_name_row = row = ttk.Frame(preview, height=1)
        row.pack(fill="x")
        row.pack_propagate(False)       # 高さは、エディターの上の段にそろえる（_build）
        self.page_label = ttk.Label(row, style="Note.TLabel", width=9, anchor="e", padding=(0, 0, 0, 4))
        self.page_label.pack(side="right")
        self.pdf_name_label = ttk.Label(row, style="Note.TLabel", anchor="w", padding=(0, 0, 0, 4))
        self.pdf_name_label.pack(side="left")
        self._pdf_name_tip = tooltip.Tooltip(self.pdf_name_label, "")      # 省いたときだけ、名前の全体を出す
        # ［フォルダーを開く］（2026-12-14 班長決定）。［PDF を開く］は置かない（ほかのソフトで開いたままだと、保存できないことがある）
        self.folder_button = ttk.Button(row, text="フォルダーを開く", style="Small.TButton", command=self.on_open_folder)
        self.folder_button.pack(side="left", padx=(8, 0), pady=(0, 4))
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
        """編集の欄の最上段：構文ファイルの名前と［パスをコピー］、「AI 連携」のボタン、表示の切り替え。"""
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
        # 行の右端に、エディターの表示の切り替え［書式付き］［構文］（メモ帳の表示の切り替えにならう。エディターだけに効く
        # 操作なので、エディターの上に置く。2026-12-06 班長指示。それまではリボンの「表示」の組の［マークダウン］のチェック
        # だった）。［構文］は記号をすべて出し、［書式付き］は記号を隠して書式を当てる（marks_view.py）。この PC の設定に覚える。
        # 右端から置き、名前が長いときに押し出されないようにする。並びは、Claude と同じく［書式付き］を左にする（2026-12-19 班長指示）
        self.marks_var = tk.BooleanVar(value=self.cfg.show_marks)
        self.marks_switch = switch = ttk.Frame(name_row)
        switch.pack(side="right", pady=(0, 4))
        self.marks_buttons = {}
        for text, value in (("書式付き", False), ("構文", True)):
            b = ttk.Radiobutton(switch, text=text, value=value, variable=self.marks_var, style=theme.SEGMENT_STYLE,
                                command=self.on_toggle_marks, takefocus=False)
            b.pack(side="left")
            self.marks_buttons[text] = b
        # テーブルの表示の倍率（画面だけ。PDF には関係しない）。テーブルのシートのときだけ、右端に出す（sheet_ops._show_kind）
        self.zoom_box = ttk.Combobox(name_row, state="readonly", width=6, justify="right",
                                     values=[f"{z}%" for z in config.ZOOM_CHOICES])
        self.zoom_box.set(f"{self.cfg.table_zoom}%")
        self.zoom_box.bind("<<ComboboxSelected>>", self.on_zoom)
        self.zoom_label = ttk.Label(name_row, text="倍率", padding=(12, 0, 4, 4))
        self.copy_path_button = ttk.Button(name_row, text="パスをコピー", style="Small.TButton", command=self.on_copy_path)
        self.copy_path_button.pack(side="left", padx=(8, 0), pady=(0, 4))
        # 「AI 連携」：仮名化・コピー・貼り付けは一連の操作なので、1つにまとめる（2026-10-23 班長指示）。編集の欄の文章に働く
        # 操作なので、編集の欄の上に置く（2026-12-30 班長決定。それまではリボンの右上に、白い地を枠で囲んで置いていた。同じ日に
        # プレビューを右に移し、実名の出るプレビューの真上に［コピー］が来たため）。［パスをコピー］と紛れないよう、切り替えの側
        # （右）に寄せ、前に名前を出す。押しても、キーボードの焦点は入力欄に残す（リボンのボタンと同じ）
        self.ai_buttons = box = ttk.Frame(name_row)
        self._ai_label = ttk.Label(box, text="AI 連携", style="Note.TLabel", padding=(0, 0, 4, 0))
        self._ai_label.pack(side="left")
        self._ai_widths = None          # {狭い形か: ボタンの並びの幅}。_measure_ai_buttons
        self.register_button, self.copy_vamd_button, self.import_button = (
            ttk.Button(box, text=text, style="Small.TButton", command=command, takefocus=False) for text, command in (
                ("仮名化", lambda: self.dispatch("on_register")), ("コピー", self.on_copy_vamd),
                ("貼り付け", self.on_import)))
        for k, b in enumerate((self.register_button, self.copy_vamd_button, self.import_button)):
            b.pack(side="left", padx=(4 if k else 0, 0))
        box.pack(**self.AI_BUTTONS_PACK)

    # 「AI 連携」のボタンの置き方（隠して出し直すときも、同じ置き方にする）
    AI_BUTTONS_PACK = {"side": "right", "padx": (8, 12), "pady": (0, 4)}

    def _set_ai_compact(self, compact):
        """「AI 連携」のボタンを、狭い形（「AI 連携」の名前とアイコンを省いて、
        字だけのボタンにする。2026-12-30 班長指示）にするか、ふつうの形にするか。"""
        if compact == (not self._ai_label.winfo_manager()):
            return
        if compact:
            self._ai_label.pack_forget()
        else:
            self._ai_label.pack(side="left", before=self.register_button)
        for b in (self.register_button, self.copy_vamd_button, self.import_button):
            b.configure(compound="text" if compact else "left")

    def _measure_ai_buttons(self):
        """「AI 連携」のボタンの、ふつうの形と狭い形の幅を一度だけ測り、狭い形なら上の段の部品がすべて入るように、編集の欄の
        最小の幅を決める（拡大率の高い画面では、部品が大きくなるため）。アイコンが付くまでは測らない（False を返す）。"""
        if self._ai_widths is None and str(self.register_button.cget("image")):
            self._ai_widths = widths = {}       # 測る間の Configure で、もう一度測り始めないように、先に置く
            for compact in (True, False):
                self._set_ai_compact(compact)
                self.ai_buttons.update_idletasks()
                widths[compact] = self.ai_buttons.winfo_reqwidth() + sum(self.AI_BUTTONS_PACK["padx"])
            least = (self.copy_path_button.winfo_reqwidth() + self.marks_switch.winfo_reqwidth() + 24 + widths[True]
                     + self.zoom_label.winfo_reqwidth() + self.zoom_box.winfo_reqwidth() + self._name_width("テーブル：…") + 2)
            least = max(EDITOR_MIN_WIDTH, least)
            self.panes.paneconfigure(self._work_pane, minsize=least)
            # いちばん狭いウィンドウでも、編集の欄とプレビューが並んで入るように（22 は、左右の余白と境目）
            self.minsize(max(900, least + PREVIEW_MIN_WIDTH + 22), 600)
        return self._ai_widths is not None and len(self._ai_widths) == 2

    def _name_width(self, text):
        """上の段の名前の書体で text を書いたときの幅（画素）。"""
        return tkfont.nametofont(ttk.Style(self).lookup("TLabel", "font") or "TkDefaultFont").measure(text)

    def on_zoom(self, event=None):
        self.table_pane.set_zoom(int(self.zoom_box.get().rstrip("%")))
        self.focus_editor()

    def _build_dictionary_list(self, rows):
        """仮名化した語の一覧（エディターの下。下の状態の欄の上）。"""
        self._dictionary_frame = bottom = ttk.Frame(rows, padding=(4, 0, 0, 0))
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
        tree_row.pack(fill="both", expand=True)
        # 字は、ナビゲーションと同じ書体・大きさ・行の間隔（オプションの「ナビゲーション・仮名リスト」。2026-11-24 班長指示）
        self.tree = ttk.Treeview(tree_row, columns=("token", "word", "kind"), show="headings", height=LIST_ROWS,
                                 selectmode="browse", style=theme.LIST_STYLE)
        for col, label, width in (("token", "仮名", 120), ("word", "元の語", 300), ("kind", "種別", 80)):
            self.tree.heading(col, text=label, anchor="w")
            self.tree.column(col, width=width, anchor="w", stretch=col == "word")
        tys = ttk.Scrollbar(tree_row, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tys.set)
        self.tree.pack(side="left", fill="both", expand=True)
        tys.pack(side="left", fill="y")
        # 文書にある記号で、元の語のないもの（「（未入力）」の行）は灰色で示す（Ver510。2026-12-18 班長決定）
        self.tree.tag_configure("unassigned", foreground=theme.NOTE)
        # 行をダブルクリックすると、その語の記号と元の語を変える画面を開く（2026-10-25 班長決定。登録した語の誤りの
        # 訂正と、文書をまたいでそろえる記号の付け替え。画面の下の［解除］で仮名化を解除する。2026-10-27 班長指示。
        # ［すべて解除］は、押すと構文ファイルが実名だらけになるので置かない）
        self.tree.bind("<Double-Button-1>", lambda e: self.on_edit_entry() if self.tree.identify_row(e.y) else None)

    def _build_editor(self, rows):
        """編集の欄：テキストの入力欄と、テーブルの欄。今のシートの種類の方だけを出す（sheet_ops._show_kind）。"""
        self._editor_frame = ttk.Frame(rows, padding=(4, 0, 0, 0))
        self._new_editor()
        self._editor_box.pack(fill="both", expand=True)
        self.table_pane = TablePane(self._editor_frame, self)

    def _new_editor(self):
        """エディター（テキストのシートの入力欄。シートごとに1つ）と、記号・太字・検索などの色付けの設定・キーを作る。"""
        # エディターは常に仮名（記号）で表示し、実名は確認表示で見る（実名・仮名の切り替えはなくした。2026-10-24 班長決定）
        self._editor_box = editor = ttk.Frame(self._editor_frame)
        self._undo_steps, self._redo_steps = [], []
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
        # 仮名化した語の地の色は、選んだ範囲の色の下に置く（後から作った印が上になり、選んだことが見えなかった。
        # 2026-12-18 班長指摘）
        self.text.tag_lower("registered", "sel")
        self._lower_current_line()      # 現在行の地の色は、ほかの印（蛍光ペンなど）の下に置く（current_line.py）
        self._bind_editor_keys()
        if self.file_drop:
            self._accept_drop(self.text)

    # ======================================================================
    # ヘルプ・診断情報（2026-11-10 班長決定：Python のツールに、次の版上げのときに入れる。VA mints・VA Case と同じ形）
    # ======================================================================

    def about_text(self):
        """「について」の文。VA Case・VA FAX と同じ形：名前と版・1行の説明・空の行・作った者・ライセンス（2026-11-14
        班長指示「「について」の書き方は、VA CASEに合わせる」。ライセンスは Ver300 から MIT License。それまでは AGPL-3.0。
        部品のライセンスは、配布物に添える THIRD_PARTY_NOTICES.txt に書く）。"""
        return f"{APP_NAME}  {VERSION_LABEL}\n{self.ABOUT_LINE}\n\nVBAアセット（vba-assets.net）\nMIT License"

    def on_about(self):
        messagebox.showinfo(APP_NAME, self.about_text(), parent=self)

    def on_open_manual(self):
        """今の版の操作マニュアル（PDF）を、PDF に関連付けたソフトで開く（manual.py。2026-12-29 班長指示）。"""
        path = manual.find()
        if path is None:
            messagebox.showwarning(APP_NAME, manual.missing_message(), parent=self)
            return
        try:
            manual.open_file(path)
        except OSError as e:
            self.errors.record(e, "操作マニュアルを開く")
            messagebox.showerror(APP_NAME, "操作マニュアルを開けませんでした。\n\nPDF を開くソフト（Microsoft Edge、Adobe "
                                 "Acrobat Reader など）が、このパソコンで使えるかを確かめてください。", parent=self)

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
                  f"テキスト：書体 {cfg.editor_font_family or '既定'}・{cfg.editor_font_size}pt・"
                  f"行の間隔 {cfg.editor_line_spacing_pt}pt",
                  f"ナビゲーション：書体 {cfg.nav_font_family or '既定'}・{cfg.nav_font_size}pt・"
                  f"行の間隔 {cfg.nav_line_spacing_pt}pt",
                  f"テーブル：倍率 {cfg.table_zoom}%",
                  f"AI への指示：テキスト {'書き換えあり' if cfg.ai_prompt else '既定'}・"
                  f"テーブル {'書き換えあり' if cfg.table_prompt else '既定'}",
                  f"ウィンドウ：{cfg.window_geometry or '設定なし'}・最大化 {yes(cfg.window_zoomed)}・"
                  f"プレビューの幅 {cfg.preview_width}・プレビュー {yes(cfg.preview_visible)}・"
                  f"ナビゲーション {yes(cfg.nav_visible)}・AI 連携 {yes(cfg.ai_visible)}・仮名リストの高さ {cfg.list_height or '既定'}", ""]
        text, table = self.raw_text(), s.sheet.table
        shown = (f"テーブル（今のシート）：{table.rows} 行 × {table.cols} 列・字のあるセル {len(table.cells)}"
                 if self.table_active() else
                 f"テキスト（今のシート）：{len(text)} 字・{text.count(chr(10)) + 1 if text else 0} 行")
        texts = sum(x.kind == TEXT_SHEET for x in s.sheets)
        try:
            modified = s.is_modified(self.real_text())
        except Exception as e:
            modified = f"確かめられない（{type(e).__name__}）"
        kinds = {}
        for entry in s.dictionary.entries.values():
            kinds[entry.kind] = kinds.get(entry.kind, 0) + 1
        pages = len(self._preview_doc) if self._preview_doc is not None else 0
        lines += ["■ 今の文書",
                  f"文書の種類：{s.doc_type.label}・ページ番号 {PAGE_NUMBER_LABELS[s.settings.page_number]}・"
                  f"行番号 {yes(s.settings.line_numbers)}・番号1字 {yes(s.settings.one_width)}",
                  f"ページ番号連続 {yes(s.settings.page_continued)}・見出し番号連続 {yes(s.settings.heading_continued)}・"
                  f"目次に全シートの見出し {yes(s.settings.toc_all)}",
                  f"保存：{f'版 {s.version}' if s.version else 'まだ'}・保存していない変更 "
                  f"{modified if isinstance(modified, str) else yes(modified)}・"
                  f"構文ファイル {'ほかの場所（保存すると設定の場所へ）' if s._moves() else '設定の場所'}",
                  f"シート：{len(s.sheets)}（テキスト {texts}・テーブル {len(s.sheets) - texts}）", shown,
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
        """画面を、今の文書（session）のものに入れ替える。text は、今のシートの実名の文章（エディターには、仮名化した語を記号に
        置き換えて入れる。今のシートがテーブルなら使わない）。"""
        self.set_pen(False)             # 蛍光ペンの状態は、文書を入れ替えたらやめる
        self._declined_stamps = {}
        self._ai_forced = False         # 仮名化する語があるので「AI 連携」を出している文書か（ai_ops._sync_ai_area）
        self._reset_sheets()
        if not self.table_active():
            self._fill_editor(self.session.dictionary.pseudonymize(text))
        self._show_kind()
        self._sync_settings_boxes()
        self._refresh_dictionary()
        self._update_title()
        self.register_button.configure(state="normal")
        self.refresh()

    def raw_text(self):
        """今のシートの文章（記号入り）。テーブルのシートなら ""。"""
        return "" if self.table_active() else self.text.get("1.0", "end-1c")

    def real_text(self):
        """実名の文章（エディターの記号を、仮名化した語に戻したもの。仮名化した語にない記号は、記号のまま）。
        テーブルのシートなら None（中身は session が持つ）。"""
        if self.table_active():
            return None
        return self.session.dictionary.restore(self.raw_text())[0]

    def on_text_modified(self, event=None):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if not self._loading:
            self._update_title()
            self.refresh(delay=True)

    def refresh(self, delay=False):
        """文章を組み直し、プレビュー・記号の色・ナビゲーションを合わせる。delay なら、少し待ってから（文章を打っている間は、打つたびに
        組み直さず、処理中のカーソルも出さない）。"""
        if self._refresh_job is not None:
            self.after_cancel(self._refresh_job)
            self._refresh_job = None
        if delay:
            self._refresh_job = self.after(REFRESH_DELAY_MS, self._refresh_now)
            return
        with busy(self):
            self._refresh_now()

    def _refresh_now(self):
        self._refresh_job = None
        if self.table_active():
            self._render_preview()
            self._refresh_navigation()
            self._refresh_unassigned()
            return
        self._tokenize_editor()
        self._highlight()
        self._render_preview()
        self._apply_marks_view()        # 組んだ結果の左の位置・番号を使う（marks_view.py）
        self._refresh_navigation()
        self._refresh_unassigned()      # 貼った・取り込んだ文章の、元の語のない記号を仮名リストに出す

    def refresh_waiting(self):
        """プレビューの作り直しを待っているか。"""
        return self._refresh_job is not None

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
        self.commit_cell()
        self.session.settings = replace(self.session.settings, doc_type=doc_type,
                                        page_number=pages[self.page_number_box.get()],
                                        line_numbers=self.line_numbers_var.get(),
                                        one_width=self.one_width_var.get()).normalized()
        self._sync_settings_boxes()
        # 次に起動したときの新しい文書も、この設定で始める（2026-10-23 班長指示）
        self.cfg.remember_settings(self.session.settings)
        config.save(self.cfg)
        self._update_title()
        if self.table_active():
            self.table_pane.grid.redraw()       # 1ページに入る範囲が変わる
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
                            config.LINE_SPACING_RANGE,
                            {"prompt": (self.session.prompt or vamd.PROMPT, vamd.PROMPT),
                             "table_prompt": (self.session.table_prompt or syntax.PROMPT, syntax.PROMPT)},
                            config.NAV_LINE_SPACING_RANGE, self.session.settings)
        r = dlg.result
        if r is None:
            return
        # この文書の番号と目次：文書ごとの設定（新しい文書に引き継がない。2026-12-14 班長決定）
        old = self.session.settings
        self.session.settings = replace(old, **r["document"])
        self.cfg.vamd_folder = r["vamd_folder"]     # 今の文書も、次に保存するときから、新しい場所に保存する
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
        if r["table_prompt"] is not None:
            custom = None if r["table_prompt"].rstrip() == syntax.PROMPT.rstrip() else r["table_prompt"]
            self.session.table_prompt = custom
            self.cfg.table_prompt = custom or ""
            self.cfg.table_prompt_base = syntax.PROMPT_SHA256 if custom else ""
        if r["prompt"] is not None or r["table_prompt"] is not None:
            self.session.rewrite_prompt()
        config.save(self.cfg)
        self._apply_editor_prefs()
        if self.session.settings != old:
            self.commit_cell()
            self._update_title()
            self.refresh()
        self.status.configure(text="オプションを変えました。")

    def _apply_editor_prefs(self):
        """オプションのエディター・ナビゲーションの書体・字の大きさ・行の間隔を、エディターと一覧に当てる。"""
        theme.set_editor_prefs(self.cfg.editor_font_family, self.cfg.editor_font_size, self.cfg.editor_line_spacing_pt)
        family, size = theme.editor_font(self)
        for text in [self.text] + [state["text"] for state in self._editors.values()]:
            text.configure(font=(family, size), **theme.editor_spacing(self))
            text.tag_configure("bold", font=(family, size, "bold"))
        self._fit_ime()
        theme.apply_nav_prefs(self, self.cfg.nav_font_family, self.cfg.nav_font_size, self.cfg.nav_line_spacing_pt)
        self._fit_nav_font()
        self.after_idle(self._fit_list_pane)        # 仮名リストの既定・最小の高さは、行の高さで決まる

    def on_close(self):
        # 仮名化した語の一覧が消えることは確かめない（保存した文書は、開き直せば構文ファイルと PDF を突き合わせて
        # 作り直せる。保存していない変更は _confirm_discard で尋ねる。2026-10-27 班長指示）
        if not self._confirm_discard():
            return
        self._remember_window()
        config.save(self.cfg)
        if self._preview_doc is not None:
            self._preview_doc.close()
        self.session.close()
        self.destroy()

    def _update_title(self):
        name = self.session.pdf_path.name if self.session.pdf_path else "新しい文書"
        try:
            modified = self.session.is_modified(self.real_text())
        except Exception:
            modified = True
        view = "（閲覧だけ）" if self.session.read_only else ""
        self.title(f"{'＊' if modified else ''}{name}{view} - {APP_NAME}")
        self._update_close_state()
        # 確認表示の上に PDF、エディターの上に構文ファイルの名前と版を出す（2026-10-24 班長指示）。文書ID は
        # 構文ファイルの名前（<文書ID>.vamd）。保存するまではどちらもないので、そう書く
        s = self.session
        # 保存していない文書は、エディターが空なら「開かれていません」（起動したとき・閉じた後）、書いていれば
        # 「保存していません」（2026-10-24 班長指摘）
        none = "（開かれていません）" if not self._has_content() else "（保存していません）"
        # 題は「プレビュー」と、今のシートの種類の「テキスト」「テーブル」（左の「ナビゲーション」にそろえる。2026-11-27 班長指示。
        # 「テキスト」は、2026-12-14 班長の提案で「エディター」から改めた）
        self._pdf_name_text = (f"プレビュー：{s.pdf_path.name}" if s.pdf_path and s.version
                               else f"プレビュー：{none}")
        self._fit_pdf_name()
        # 版は画面に出さない（PDF と構文ファイルの組を確かめる内部の仕組み。古い回答の知らせなどで、必要なときだけ出す。
        # 2026-10-24 班長指示）
        kind = "テーブル" if self.table_active() else "テキスト"
        self._vamd_name_text = f"{kind}：{s.vamd_path.name}" if s.version else f"{kind}：{none}"
        self._fit_vamd_name()
        self.copy_path_button.configure(state="normal" if s.version else "disabled")
        self.folder_button.configure(state="normal" if s.version and s.pdf_path else "disabled")

    def _has_content(self):
        """文書に中身があるか（シートが2つ以上あるか、1つのシートに字などがある）。"""
        s = self.session
        if len(s.sheets) > 1:
            return True
        return s.sheet.has_content() if self.table_active() else bool(self.raw_text().strip())

    def is_blank(self):
        """白紙のまま変えていない新しい文書か（保存したことがなく、中身がない。［閉じる］を押せない。標準 02「メニュー」。
        2026-11-21 班長決定）。"""
        s = self.session
        return s.pdf_path is None and s.saved is None and not self._has_content()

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
            own["file_menu"].entryconfigure("テンプレートとして保存…", state=state)      # 白紙なら、書くものがない
        # ［印刷］も、白紙のまま変えていない間は押せない（刷るものがない。2026-11-24 班長指摘）。印刷できない PC（Mac など）
        # では、いつも押せない
        can_print = state if printing.available() else "disabled"
        if own.get("print_button") is not None:
            own["print_button"].configure(state=can_print)
        if own.get("file_menu") is not None:
            own["file_menu"].entryconfigure("印刷…", state=can_print)

    def _fit_pdf_name(self):
        """PDF の名前が行に入りきらないときは、後ろを「…」で省き、マウスを重ねると全体を出す（［フォルダーを開く］と
        ページの番号を押し出さないように。2026-10-30）。行の幅がまだ決まっていないときは、省かない。"""
        room = (self._pdf_name_row.winfo_width() - self.folder_button.winfo_reqwidth()
                - self.page_label.winfo_reqwidth() - 16)
        self._fit_name(self.pdf_name_label, self._pdf_name_tip, self._pdf_name_text, room)

    def _fit_vamd_name(self):
        """構文ファイルの名前も同じく省く（［パスをコピー］と、右側の「AI 連携」・［構文］［書式付き］を押し出さないように。2026-12-06）。"""
        room = (self._name_row.winfo_width() - self.copy_path_button.winfo_reqwidth()
                - self.marks_switch.winfo_reqwidth() - 24)
        if self.table_active():
            room -= self.zoom_label.winfo_reqwidth() + self.zoom_box.winfo_reqwidth()
        if self.ai_buttons.winfo_manager() and self._measure_ai_buttons():
            # ふつうの形では名前が全角 10 字分も出ないときは、狭い形にする
            compact = room - self._ai_widths[False] < self._name_width("あ" * 10)
            self._set_ai_compact(compact)
            room -= self._ai_widths[compact]
        self._fit_name(self.doc_id_label, self._vamd_name_tip, self._vamd_name_text, room)

    def _fit_name(self, label, tip, text, room):
        """label に text を出す。room（画素）に入りきらないときは、後ろを「…」で省き、tip（マウスを重ねたときの説明）に
        全体を出す。room が決まっていない（1 以下）ときは、省かない。"""
        shown = text
        if room > 1:
            if self._name_width(text) > room:
                while shown and self._name_width(shown + "…") > room:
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
