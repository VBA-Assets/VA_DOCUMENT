"""時間のかかる処理の間、マウスカーソルを処理中の形にする（2026-12-15 班長指示）。

処理の間は画面のイベントが動かないので、Windows では、Tk の cursor の設定ではなく、Windows の SetCursor で、その場で変える（Tk の
設定は、次にマウスが動くまで画面に出ないことがある）。確認の画面を出す所は囲まず、待たせる処理だけを囲む。
"""
import sys
from contextlib import contextmanager

_WAIT_CURSOR = 32514        # IDC_WAIT

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes
    _user32 = ctypes.WinDLL("user32")
    _user32.LoadCursorW.argtypes = (wintypes.HINSTANCE, ctypes.c_void_p)
    _user32.LoadCursorW.restype = _user32.SetCursor.restype = wintypes.HANDLE
    _user32.SetCursor.argtypes = (wintypes.HANDLE,)


def _show(win):
    if sys.platform == "win32":
        _user32.SetCursor(_user32.LoadCursorW(None, _WAIT_CURSOR))
    else:
        win.configure(cursor="watch")
        win.update_idletasks()


def _restore(win):
    if sys.platform == "win32":
        # 同じ位置に置き直して、マウスの下の部品のカーソルに戻させる（マウスを動かさなくても戻るように）
        at = wintypes.POINT()
        if _user32.GetCursorPos(ctypes.byref(at)):
            _user32.SetCursorPos(at.x, at.y)
    else:
        win.configure(cursor="")


@contextmanager
def busy(win):
    """with busy(ウィンドウ): の間、処理中のカーソルを出す。重ねて使ってよい（いちばん外側が終わったら戻す）。"""
    win.busy_depth = getattr(win, "busy_depth", 0) + 1
    try:
        _show(win)
        yield
    finally:
        win.busy_depth -= 1
        if not win.busy_depth:
            _restore(win)
