"""PDF に使う書体（場所・埋め込みの許可・登録）と、その書体での字の幅。テキストとテーブルの両方で使う（Ver500 で、pdfwriter.py と
VA Table の fonts.py を1つにした）。テーブルの画面の表も、同じ幅で字を組む。"""
import os
import sys
from pathlib import Path

from fontTools.ttLib import TTCollection, TTFont as FTFont
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


def _font_dir():
    """同梱の書体（assets/fonts）の場所。exe（PyInstaller）では展開先（Windows の exe には入れない）。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent)) / "assets" / "fonts"
    return Path(__file__).resolve().parents[2] / "assets" / "fonts"


# 書体の組（本文の明朝、太字のゴシック）。各書体は (ファイル, ttc の中の番号)。太字はゴシックで描く（VAスタイルの
# 太字と同じ。字の幅は明朝と同じ）
MS_FONTS = ((r"C:\Windows\Fonts\msmincho.ttc", 0), (r"C:\Windows\Fonts\msgothic.ttc", 0))   # ＭＳ 明朝・ＭＳ ゴシック
# Mac など、ＭＳ 明朝のない PC では、同梱の IPA明朝・IPAゴシック（IPAフォントライセンス v1.0。再配布できる）を使う。
# IPAex ではなく IPA を使うのは、ＭＳ 明朝と同じく英数字も含めてすべての字が等幅（半角は全角の半分）で、ページ番号の
# 中央寄せと行番号の数字の送りが同じになるため。Mac のヒラギノは、reportlab が読めない形（CFF）なので使えない
# （2026-10-25 班長決定）。字は1字ずつ位置を決めて置くので、本文の字の位置は書体によらない
IPA_FONTS = ((str(_font_dir() / "ipam.ttf"), 0), (str(_font_dir() / "ipag.ttf"), 0))


def default_fonts():
    return MS_FONTS if os.name == "nt" and os.path.exists(MS_FONTS[0][0]) else IPA_FONTS


class FontNotEmbeddable(Exception):
    """書体ファイルが、文書への埋め込みを許していない。"""


def check_embeddable(path, index=0):
    """書体ファイルの埋め込みの許可（fsType）を確かめる。許されていなければ FontNotEmbeddable を出す。"""
    font = TTCollection(path).fonts[index] if path.lower().endswith(".ttc") else FTFont(path)
    fs_type = font["OS/2"].fsType
    if fs_type & 0x0002:
        raise FontNotEmbeddable(f"{os.path.basename(path)} は、文書への埋め込みが許されていない書体です（fsType={fs_type}）。")
    return fs_type


def register_font(path, index=0):
    """書体を登録し、登録した名前を返す。名前は書体ファイルごとに替える（reportlab は、登録した名前に別の書体を
    登録し直せない。試験では書体の組を替えて書き出す）。PDF に入る書体の名前は、書体そのものの名前（MS-Mincho など）。"""
    name = f"VAMD-{Path(path).stem}-{index}"
    if name not in pdfmetrics.getRegisteredFontNames():
        check_embeddable(path, index)
        pdfmetrics.registerFont(TTFont(name, path, subfontIndex=index))
    return name


class Measure:
    """字の幅を測る（登録した書体で）。"""

    def __init__(self, fonts):
        self.regular = register_font(*fonts[0])
        self._fonts = fonts
        self._bold = None
        self._widths = {}       # (字, 大きさ, 太字) → 幅（大きい表で、同じ字を何度も測らないように）

    @property
    def bold(self):
        if self._bold is None:
            self._bold = register_font(*self._fonts[1])
        return self._bold

    def width(self, ch, size, bold=False):
        key = (ch, size, bold)
        if key not in self._widths:
            self._widths[key] = pdfmetrics.stringWidth(ch, self.bold if bold else self.regular, size)
        return self._widths[key]
