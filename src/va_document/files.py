"""ファイルの書き出し（PDF・構文ファイル）と、中身の印。"""
import hashlib
import os
import tempfile
from pathlib import Path


def replace_files(items):
    """[(パス, バイト列)] を書き出す。すべてを、それぞれの書き出し先と同じフォルダの一時ファイルに書き終えてから、順に置き換える
    （途中で止まっても前の版が壊れず、先頭の PDF がほかのソフトで開かれていて置き換えられないときは、後ろの構文ファイルも
    前の版のまま残る）。"""
    temps = []
    try:
        for path, data in items:
            path = os.path.abspath(path)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fd, tmp = tempfile.mkstemp(suffix=os.path.splitext(path)[1], dir=os.path.dirname(path))
            temps.append((tmp, path))
            with os.fdopen(fd, "wb") as f:
                f.write(data)
        for tmp, path in temps:
            os.replace(tmp, path)
    finally:
        for tmp, _ in temps:
            if os.path.exists(tmp):
                os.remove(tmp)


def stamp(path):
    """ファイルの中身の印（ハッシュ）。外で書き換えられたかを見分けるために使う。"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
