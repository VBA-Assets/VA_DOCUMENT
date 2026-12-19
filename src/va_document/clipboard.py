"""クリップボードを読む所（2026-12-06 のリファクタリング。それまでは editor_ops・images・html_paste に分かれていた）。

貼り付けで、クリップボードの何を先に見るかの決まり（peek が判定する。貼り方は paste_ops）：
1 エクスプローラーでコピーしたファイル（CF_HDROP）：画像のファイルなら画像として入れ、画像でないファイルなら何も貼らずに
  知らせる。Windows の Tk（8.6.15）はファイルのコピーをパスの字として返すが、パスは字として貼らない（パスに利用者の名前
  などが入る。字を先に見ていたため、画像ファイルをコピーして Ctrl+V を押すとパスが入った。2026-12-06）。
2 字：字と画像・HTML の両方があるとき（Excel・Word からのコピー）も、字を貼る（2026-10-29 班長決定）。字の中では、
  Word・ブラウザーの書式（HTML）→ Excel・Word の表 → ただの字 の順に試す。
3 画像（字がないとき）：Win+V で選んだ画像も、Windows が置き直してから Ctrl+V を送るので、ここを通る。

・クリップボードは、利用者が押したとき（Ctrl+V・Ctrl+Shift+V・［貼り付け］）だけ読む。見張ったり覗いたりしない（2026-10-29）。
・読んだものはメモリの中だけで扱い、一時ファイルを作らない。
・試験では、has_files・text・html・pictures を差し替えて、利用者の PC のクリップボードに左右されないようにする（tests\\conftest.py）。
"""
import ctypes
import sys
import tkinter as tk
from dataclasses import dataclass

from PIL import ImageGrab

from . import images

FILES = "files"     # エクスプローラーでコピーしたファイル
TEXT = "text"       # 字（Content.text に入れる）
OTHER = "other"     # ファイルも字もない（画像があるかもしれない。pictures で読む）

_CF_HDROP = 15


@dataclass(frozen=True)
class Content:
    """クリップボードに何があるか（決まりの順で、最初に当たったもの）。"""
    kind: str
    text: str = ""


def peek(widget):
    """クリップボードに何があるかを、決まりの順（この部品の説明の1〜3）で判定する。widget は字を読むための Tk の部品。
    画像と HTML は、ここでは読まない（重いので、要るときに pictures・html で読む）。"""
    if has_files():
        return Content(FILES)
    clip = text(widget)
    if clip:
        return Content(TEXT, clip)
    return Content(OTHER)


def has_files():
    """クリップボードに、エクスプローラーでコピーしたファイル（CF_HDROP）があるか。Windows だけ（Mac は常に False）。"""
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.user32.IsClipboardFormatAvailable(_CF_HDROP))
    except (AttributeError, OSError):
        return False


def is_ours():
    """クリップボードの中身を置いたのが、この VA Document か（Windows だけ。ほかでは、見分けられないので True）。"""
    if sys.platform != "win32":
        return True
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user32.GetClipboardOwner.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    process = ctypes.c_ulong(0)
    owner = user32.GetClipboardOwner()
    if owner:
        user32.GetWindowThreadProcessId(owner, ctypes.byref(process))
    return process.value == kernel32.GetCurrentProcessId()


def text(widget):
    """クリップボードの字（なければ None）。clipboard_get ではなく selection_get で読む：Tk の clipboard_get は、
    VA Document 自身がクリップボードに置いた約 4000 バイトを超える文章を読み戻すと、その区切りで日本語の字が化ける
    （Tk 8.6.15。2026-10-29 に確かめた。ほかのアプリから写した文章は化けない）。"""
    try:
        return widget.selection_get(selection="CLIPBOARD")
    except tk.TclError:
        return None


def html():
    """クリップボードの HTML（CF_HTML のバイト列）。なければ None。Windows だけ。書式の読み取りは html_paste。"""
    if sys.platform != "win32":
        return None
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user32.RegisterClipboardFormatW.argtypes = [ctypes.c_wchar_p]
    user32.RegisterClipboardFormatW.restype = ctypes.c_uint
    user32.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint]
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    fmt = user32.RegisterClipboardFormatW("HTML Format")
    if not fmt or not user32.IsClipboardFormatAvailable(fmt) or not user32.OpenClipboard(None):
        return None
    try:
        handle = user32.GetClipboardData(fmt)
        pointer = kernel32.GlobalLock(handle) if handle else None
        if not pointer:
            return None
        try:
            return ctypes.string_at(pointer, kernel32.GlobalSize(handle))
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def pictures():
    """クリップボードの画像を読む。画像があれば [Picture]、画像ファイルをコピーしたもの（エクスプローラーでコピーした
    ファイル）なら、そのうちの画像ファイルの [Picture]、なければ []。取り込み（付加情報を除いて作り直す）は images。
    Windows ではメモリの中で読み（PNG か DIB）、Mac では osascript の出力から読む。どちらも一時ファイルを作らない。"""
    try:
        got = ImageGrab.grabclipboard()
    except Exception:
        return []
    if got is None:
        return []
    if isinstance(got, list):
        out = []
        for path in got:
            try:
                out.append(images.from_file(path))
            except (OSError, images.NotImage):
                continue        # 画像でないファイルは入れない
        return out
    return [images.from_image(got, jpeg=False)]
