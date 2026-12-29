"""左右の欄（ナビゲーション・エディター・プレビュー）の並びと幅（2026-11-24 班長指示）と、仮名リストの高さ。

メインの画面（app.MainWindow）の部品（mixin）。self.panes（tk.PanedWindow）・self._nav_pane・self._preview_pane・
self._work_pane は MainWindow が持つ。

・欄は左から、ナビゲーション（［ナビゲーション］にチェックを入れたときだけ）、エディター（いつも）、プレビュー（［プレビュー］に
  チェックを入れたときだけ）の順に並べる（2026-12-30 班長決定。それまでは、プレビューがナビゲーションとエディターの間にあった）。
・ナビゲーションを出す・隠すときは、エディターの幅を変えず、プレビューの幅で加減する（プレビューを隠していれば、エディターの
  幅で加減する）。プレビューを出す・隠すときは、ナビゲーションの幅を変えず、エディターの幅で加減する。
・仮名リストは、編集の欄の下に置き、間の境目をドラッグして高さを変える（self._work_rows。2026-12-15 班長指示）。
・出すかどうかと、ナビゲーション・プレビューの幅、仮名リストの高さは、この PC の設定に覚え、次に起動したときに戻す。
"""
import time
import tkinter as tk
from tkinter import ttk

from . import config, theme

PREVIEW_MIN_WIDTH = 300         # プレビューの幅の最小（画素）
PREVIEW_DEFAULT_WIDTH = 620     # プレビューを初めて出すときの幅（画素）
EDITOR_MIN_WIDTH = 560          # エディターの幅の最小（画素）
EDITOR_MIN_HEIGHT = 150         # エディターの高さの最小（画素）
LIST_ROWS = 4                   # 仮名リストの既定の高さ（語の行の数）。最小は1行
SASH_RESTORE_SECONDS = 1.5      # 画面が動き始めてから、欄の幅を置き直す間（秒）


class PaneMixin:
    """左右の欄の並びと幅（MainWindow に混ぜて使う）。"""

    def _pane_shown(self, pane):
        return str(pane) in (str(p) for p in self.panes.panes())

    def preview_shown(self):
        """プレビューを出しているか。"""
        return self._pane_shown(self._preview_pane)

    def _pane_widths(self):
        """出している欄の今の幅 {"nav": 画素, "preview": 画素}（出していない欄は入れない）。"""
        out = {}
        if self.nav_shown():            # ナビゲーションの右の境目は、いつも最初の境目
            out["nav"] = self.panes.sash_coord(0)[0]
        if self.preview_shown():        # プレビューの左の境目は、いつも最後の境目
            sash = int(self.panes.cget("sashwidth"))
            out["preview"] = self.panes.winfo_width() - self.panes.sash_coord(len(out))[0] - sash
        return out

    def _place_panes(self, nav=None, preview=None):
        """出している欄の幅を、ナビゲーション nav・プレビュー preview（画素。None なら今の幅のまま）にする。エディターは
        残りの幅。境目は右から置く（ウィンドウに入りきらないときは、後で置くナビゲーションの幅が残り、プレビューが狭まる）。"""
        widths = self._pane_widths()
        sash = int(self.panes.cget("sashwidth"))
        places = []
        if "nav" in widths:
            places.append((0, widths["nav"] if nav is None else nav))
        if "preview" in widths:
            width = widths["preview"] if preview is None else preview
            places.append((len(places), self.panes.winfo_width() - width - sash))
        try:
            for k, x in reversed(places):
                if self.panes.sash_coord(k)[0] != x:
                    self.panes.sash_place(k, x, 0)
        except tk.TclError:
            pass

    def _add_preview_pane(self, width):
        self.panes.add(self._preview_pane, after=self._work_pane, minsize=PREVIEW_MIN_WIDTH, width=width,
                       stretch="always")

    def on_toggle_preview(self):
        """リボンの［プレビュー］のチェックに合わせて、プレビューを出す・隠す（2026-11-24 班長指示）。ナビゲーションの幅は
        変えず、エディターの幅で加減する。隠している間も、開く・保存・印刷などは、そのまま使える（印刷は Ctrl+P）。"""
        show = bool(self.preview_var.get())
        if show == self.preview_shown():
            return
        widths = self._pane_widths()
        if show:
            width = max(PREVIEW_MIN_WIDTH, self.cfg.preview_width or PREVIEW_DEFAULT_WIDTH)
            self._add_preview_pane(width)
            self.update_idletasks()
            self._place_panes(nav=widths.get("nav"), preview=width)
            # 隠している間は、ページを画像にしていない（preview.py）。今の文章のページを並べ、カーソルの所へ送る
            self.after_idle(self._show_preview_again)
        else:
            self.cfg.preview_width = widths["preview"]
            self.panes.forget(self._preview_pane)
            self.update_idletasks()
            self._place_panes(nav=widths.get("nav"))
        self.cfg.preview_visible = show
        config.save(self.cfg)

    def _show_preview_again(self):
        self._layout_pages()
        self._show_caret()

    def on_toggle_navigation(self):
        """リボンの［ナビゲーション］のチェックに合わせて、一番左に出す・隠す。エディターの幅は変えず、プレビューの幅で
        加減する（プレビューを隠していれば、エディターの幅で加減する）。出すかどうかと幅は、この PC の設定に覚える。"""
        show = bool(self.nav_var.get())
        if show == self.nav_shown():
            return
        widths = self._pane_widths()
        sash = int(self.panes.cget("sashwidth"))
        if show:
            width = self.nav_start_width()
            self._add_nav_pane(width)
            self.update_idletasks()
            preview = widths.get("preview")
            self._place_panes(nav=width, preview=None if preview is None
                              else max(PREVIEW_MIN_WIDTH, preview - width - sash))
        else:
            self.cfg.nav_width = widths["nav"]
            self.panes.forget(self._nav_pane)
            self.update_idletasks()
            if "preview" in widths:
                self._place_panes(preview=widths["preview"] + widths["nav"] + sash)
        self.cfg.nav_visible = show
        config.save(self.cfg)
        if show:
            self._refresh_navigation()

    # ---------- 仮名リストの高さ ----------

    def _init_list_pane(self):
        """編集の欄の下に、仮名リストを置く。"""
        self._list_fitted = None        # 高さを合わせたときの値（境目を動かしたかを見分ける）
        self._work_rows.add(self._editor_frame, minsize=EDITOR_MIN_HEIGHT, stretch="always")
        self._add_list_pane()
        self._work_rows.bind("<Configure>", self._fit_list_pane, add="+")
        self._work_rows.bind("<ButtonRelease-1>", self._remember_list_height, add="+")

    def _add_list_pane(self):
        self._work_rows.add(self._dictionary_frame, stretch="never")
        self._fit_list_pane()

    def _fit_list_pane(self, event=None):
        """仮名リストを、覚えている高さ（なければ既定の高さ）にする。ウィンドウが低いときは、編集の欄の最小の高さが残る
        所までに抑える（覚えている高さは変えないので、ウィンドウを高くすれば戻る）。"""
        if not self.ai_shown():
            return
        natural = self._dictionary_frame.winfo_reqheight()
        least = natural - (LIST_ROWS - 1) * int(ttk.Style(self).lookup(theme.LIST_STYLE, "rowheight"))
        room = self._work_rows.winfo_height() - int(self._work_rows.cget("sashwidth")) - EDITOR_MIN_HEIGHT
        self._list_fitted = max(least, min(self.cfg.list_height or natural, room))
        self._work_rows.paneconfigure(self._dictionary_frame, minsize=least, height=self._list_fitted)

    def _remember_list_height(self, event=None):
        """境目をドラッグし終えたら、その高さを覚える（設定のファイルには、閉じるときに書く）。"""
        self.update_idletasks()
        height = self._dictionary_frame.winfo_height()
        if self.ai_shown() and height != self._list_fitted:
            self.cfg.list_height = self._list_fitted = height

    # ---------- 起動したときに戻す・閉じるときに覚える ----------

    def _restore_panes(self):
        """前回の欄の幅を戻す。起動直後は大きさが何度か変わるので、少しの間は、欄の大きさが変わるたびに置き直す。
        その間は、画面が動き始めてから（最初の after_idle から）数える。ウィンドウを作る所から数えると、起動に時間のかかる PC では、
        大きさが決まる前に終わり、覚えた幅に戻らなかった（2026-12-30）。"""
        if not (self.nav_shown() or (self.preview_shown() and self.cfg.preview_width > 0)):
            return
        self._sash_until = float("inf")

        def start():
            self._sash_until = time.monotonic() + SASH_RESTORE_SECONDS
            self._place_sash()
        for widget in (self.panes, self._preview_pane, self._work_pane, self._nav_pane):
            widget.bind("<Configure>", self._place_sash, add="+")
        self.after_idle(start)

    def _place_sash(self, event=None):
        if self._sash_until is None or time.monotonic() > self._sash_until:
            self._sash_until = None
            return
        nav = self.nav_start_width() if self.nav_shown() else None
        preview = max(PREVIEW_MIN_WIDTH, self.cfg.preview_width) if self.cfg.preview_width > 0 else None
        self._place_panes(nav=nav, preview=preview)

    def _remember_panes(self):
        """出している欄の幅を、設定に覚える（隠している欄は、隠したときに覚えた幅のまま）。"""
        widths = self._pane_widths()
        if "nav" in widths:
            self.cfg.nav_width = widths["nav"]
        if "preview" in widths:
            self.cfg.preview_width = widths["preview"]
