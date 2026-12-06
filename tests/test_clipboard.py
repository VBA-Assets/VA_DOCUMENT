"""クリップボードを読む所（clipboard.py）の試験。クリップボードの中身の組み合わせごとに、何を先に見るかの判定を確かめる。
利用者の PC のクリップボードは読まない（has_files・字・画像を差し替える）。"""
import tkinter as tk

import pytest
from PIL import Image

from va_document import clipboard


class _Widget:
    """字を返す Tk の部品の代わり（None なら、クリップボードに字がない）。"""

    def __init__(self, text):
        self._text = text

    def selection_get(self, selection):
        assert selection == "CLIPBOARD"
        if self._text is None:
            raise tk.TclError("CLIPBOARD selection doesn't exist")
        return self._text


@pytest.mark.parametrize("files, text, kind, got", [
    (True, "D:/架空のフォルダ/架空.png", clipboard.FILES, ""),    # ファイル：Tk がパスを字として返しても、字としない
    (True, None, clipboard.FILES, ""),
    (False, "ふつうの文章", clipboard.TEXT, "ふつうの文章"),     # 字（画像・HTML が一緒にあっても字。2026-10-29 班長決定）
    (False, "", clipboard.OTHER, ""),                          # 空の字は、字がないのと同じ（画像を見る）
    (False, None, clipboard.OTHER, ""),
])
def test_peek_order(monkeypatch, files, text, kind, got):
    monkeypatch.setattr(clipboard, "has_files", lambda: files)
    content = clipboard.peek(_Widget(text))
    assert content.kind == kind and content.text == got


def test_pictures_reads_only_image_files(monkeypatch, tmp_path):
    """コピーしたファイルのうち、画像のファイルだけを入れる。画像でないファイル・読めないときは入れない。"""
    from PIL import ImageGrab
    png = tmp_path / "架空.png"
    Image.new("RGB", (40, 30), (30, 90, 160)).save(png)
    txt = tmp_path / "架空.txt"
    txt.write_bytes("字".encode("utf-8"))
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: [str(txt), str(png)])
    got = clipboard.pictures()
    assert len(got) == 1 and (got[0].width, got[0].height) == (40, 30)
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: [str(txt)])
    assert clipboard.pictures() == []
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: None)
    assert clipboard.pictures() == []
    monkeypatch.setattr(ImageGrab, "grabclipboard", lambda: Image.new("RGB", (20, 10)))
    assert len(clipboard.pictures()) == 1

    def fail():
        raise OSError("クリップボードを開けない")
    monkeypatch.setattr(ImageGrab, "grabclipboard", fail)
    assert clipboard.pictures() == []
