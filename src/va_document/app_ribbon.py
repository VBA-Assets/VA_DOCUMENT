"""リボンとメニュー（app.MainWindow の部品。mixin）。共通の組と、テキストのシートで出す組を作る。テーブルのシートで出す組は、
table/app_ribbon.py が足す。リボンの部品（組・ボタンの並べ方）は ribbon.py。
"""
import tkinter as tk
from tkinter import ttk

from . import APP_NAME, printing
from .doctypes import DOC_TYPES, PAGE_NUMBER_LABELS, TEXT_SHEET
from .document import (BULLET_MARK, CENTER_MARK, FOOTER_MARK, HEADER_MARK, HEADING_BUTTON_MARK, LEFT_MARK, NUMBER_MARK,
                       PAGE_BREAK_MARK, RIGHT_MARK, TITLE_MARK, TOC_MARK)
from .ribbon import Ribbon, labeled_rows


class RibbonMixin:
    def _build_ribbon(self, parent):
        """リボン。ボタンは Word のリボンと同じ形にする（組の名前を下に、大小のボタン、重ねたときだけ枠。2026-10-24
        班長指示）。組の順は、ファイル・レイアウト・書式・挿入・編集・表示。大きいボタンは AI 連携の［選択範囲を仮名化］
        （2026-10-24 班長指示）と、幅があるときの［開く］［保存］［見出し］（2026-10-30 班長指示）。「AI 連携」の組は、ほかの組の流れから外し、白い地を枠で囲んでウィンドウの右上に置く（AI に渡す・
        取り込む操作だけの組であることを示す。ほかの組が折り返しても、右上から動かない。2026-10-30 班長決定）。
        「書式」と「挿入」はテキストのシートだけで出す。テーブルのシートで出す組は、table/app_ribbon.py が足す。"""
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
        # ［印刷］：すべてのシートを、実際のサイズで印刷する（2026-12-14 班長決定で、プレビューの上から移した）
        self.print_button = g.small("印刷", self.on_print)
        self.print_button.configure(state="normal" if printing.available() else "disabled")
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
        self.layout_group, self.layout_frame = g, frame
        self.doc_type_box.bind("<<ComboboxSelected>>", self.on_settings_changed)
        self.page_number_box.bind("<<ComboboxSelected>>", self.on_settings_changed)
        # 「書式」の組：左端の列に［見出し］［箇条書き］［段落番号］［インデント］を上から順に置き（見出しは ## で付け、レベルは
        # エディターで # の数を直す。2026-10-25 班長指示。2026-10-27 に「スタイル」〔今の「レイアウト」〕から移した。
        # ［インデント］は、2026-12-07 班長指示で、配置のボタンの右の列の一番上から［段落番号］の下に移した。［見出し］を
        # 大きくしたときは［箇条書き］〜［インデント］で1列、小さいときは［インデント］だけの列になる。ribbon.break_column）、
        # その右の列に［太字］［傍点］［均等割付］を上から順に置き（2026-10-24 班長指示）、その右に配置のボタン
        # ［左］［中央］［右］（［左］は 2026-12-07 班長指示で足した。見出しの段に合わせた自動のインデントの中でも左端に
        # 寄せたいときのため。->0 と同じ。それまでは「標準が左なので要らない」として置かなかった）
        g = rb.group("書式", TEXT_SHEET)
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
        g = rb.group("挿入", TEXT_SHEET)
        for label, mark in (("改ページ", PAGE_BREAK_MARK), ("目次", TOC_MARK)):    # 載せる見出しのレベルは手で直す（2026-10-24）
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
        self.edit_group = g = rb.group("編集")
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
        self.highlight_button = g.small("蛍光ペン", lambda: self.dispatch("on_highlight"))     # 押してから範囲を選ぶ（highlight_pen.py）
        # 仮名化・コピー・貼り付けは一連の操作なので、1つの組にする（2026-10-23 班長指示）。［選択範囲を仮名化］は
        # 大きいボタン、［コピー］［貼り付け］はその右に積む小さいボタンにする（2026-10-24・25 班長指示）
        g = self.ai_ribbon.group("AI 連携")
        self.register_button = g.large("仮名化", lambda: self.dispatch("on_register"))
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

    def _build_menu(self):
        """メニューバーの「ファイル」（開く・保存・テンプレートとして保存・閉じる・印刷・オプション）と「ヘルプ」（操作マニュアルを開く・
        診断情報をコピー・VA Document について）。ほかの操作はリボンに置く。［オプション］は、リボンから外し、「ファイル」からだけ開く
        （2026-11-14 班長指示。項目の名前の「…」は、画面が開くことを示す。VA Case の「この PC の設定…」と同じ）。

        メニューバーは、ウィンドウを表示してから付ける（after_idle）。表示する前に、ウィンドウのアイコンとメニューバーを
        両方付けると、Windows の Tk が、覚えておいたウィンドウの大きさ（高さがメニューバーの分だけ縮む）か位置を
        取り違え、起動するたびにウィンドウが縮んだり、前の位置に戻らなかったりする（2026-11-13 に確かめた）。"""
        bar = tk.Menu(self)
        f = tk.Menu(bar, tearoff=False)
        # ［開く］［保存］［閉じる］は、リボンのボタンと同じ操作（2026-11-14 班長指示「［ファイル］に項目を足す」）。
        # ［オプション…］は一番下に置く。［印刷…］は、2026-12-14 班長決定で、リボンに移したときに足した。「…」は画面が開くもの
        f.add_command(label="開く…", command=lambda: self.on_open(), accelerator="Ctrl+O")
        f.add_command(label="保存", command=lambda: self.on_save(), accelerator="Ctrl+S")
        # ［テンプレートとして保存…］は、書面を作るたびに使うものではないので、リボンには置かない（2026-12-27 班長決定）
        f.add_command(label="テンプレートとして保存…", command=lambda: self.on_save_template())
        f.add_command(label="閉じる", command=lambda: self.on_close_document(), accelerator="Ctrl+W")
        f.add_command(label="印刷…", command=lambda: self.on_print(), accelerator="Ctrl+P")
        f.add_separator()
        f.add_command(label="オプション…", command=lambda: self.on_options())
        bar.add_cascade(label="ファイル", menu=f)
        self.file_menu = f
        self._update_close_state()
        h = tk.Menu(bar, tearoff=False)
        # 使い方を調べる［操作マニュアルを開く］を先頭に置く（2026-12-29 班長指示。manual.py）
        h.add_command(label="操作マニュアルを開く", command=lambda: self.on_open_manual())
        h.add_separator()
        h.add_command(label="診断情報をコピー", command=self.on_copy_diagnostics)
        h.add_separator()
        h.add_command(label=f"{APP_NAME} について", command=self.on_about)
        bar.add_cascade(label="ヘルプ", menu=h)
        self.menu_bar, self.help_menu = bar, h
        self.after_idle(lambda: self.configure(menu=bar))

    ABOUT_LINE = "公用文・裁判所提出書類・ビジネス文書のためのワープロ"     # README・GitHub の説明文と同じ（2026-12-19 班長決定）
    # 「AI 連携」の囲みの置き方（隠して出し直すときも、同じ置き方にする）
    AI_BOX_PACK = {"side": "right", "anchor": "n", "pady": (0, 4)}
