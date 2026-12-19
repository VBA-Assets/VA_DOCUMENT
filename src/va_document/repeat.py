"""直前の設定の繰り返し（F4。Excel と同じ。2026-12-19 班長指示）。

メインの画面（app.MainWindow）の部品（mixin）。書式・配置・罫線・列の幅などの処理が、終わったところで remember を呼び、F4 で
同じ処理を、いま選んでいる所に行う。テキストとテーブルで同じものを使う（テーブルの欄からは self.win.remember）。

・覚えるのは、直前の1つだけ。字を打つ・貼り付ける・元に戻すなどの操作では変わらない。
・もう一度押すと外れるボタン（太字など）は、付けたか外したかも覚える。F4 では付け外しを切り替えず、付けた後なら付け、外した後なら
  外す（release。None は、ボタンを押したときの付け外し）。
・覚えるのは、処理の名前と値（太字、列の幅 30mm など）だけで、文書の字は入れない。ファイルにも書かない（別の文書で F4 を
  押しても、前の文書の字が混ざらないように）。
"""
from functools import partial

from .doctypes import SHEET_LABELS

_SHIFT, _CONTROL, _ALT = 0x1, 0x4, 0x20000      # Tk の event.state（Windows）


class RepeatMixin:
    _last_setting = None        # (シートの種類, 設定の名前, 処理)

    def remember(self, label, func, *args, **kwargs):
        """今のシートで行った設定 label を、func(*args, **kwargs) で繰り返せるように覚える。"""
        self._last_setting = self.session.sheet.kind, label, partial(func, *args, **kwargs)

    def remember_toggle(self, label, release, func, *args):
        """付け外しする設定を覚える。release は、外したら真、付けたら偽、何もしなかったら None（覚えない）。"""
        if release is not None:
            self.remember(f"{label}の解除" if release else label, func, *args, release=release)

    def on_repeat(self):
        """F4：直前の設定を、いま選んでいる所に繰り返す。"""
        if self._last_setting is None:
            self.status.configure(text="繰り返す設定が、まだありません。")
            return
        kind, label, func = self._last_setting
        if kind != self.session.sheet.kind:
            self.status.configure(text=f"直前の設定（{label}）は、{SHEET_LABELS[kind]}のシートで行ったので、"
                                       "このシートでは繰り返せません。")
            return
        func()

    def _on_repeat_key(self, event):
        # Tk は、Alt+F4（ウィンドウを閉じる）・Ctrl+F4 なども <F4> に渡すので、F4 だけを押したときに限る
        if event.state & (_SHIFT | _CONTROL | _ALT):
            return None
        self.on_repeat()
        return "break"
