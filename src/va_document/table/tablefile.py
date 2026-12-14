"""表のファイル（.csv・.tsv）を読む（［開く］。2026-11-29 班長指示）。

・1行目・A 列から順に、字をそのままセルに入れる。数式（=で始まる字）も計算せず、字のまま入れる。引用符（"）で囲んだ字の中の
  区切りと改行は、セルの中の字とする（Excel と同じ）。
・文字コードは、BOM があれば UTF-16（Excel の「Unicode テキスト」）、なければ UTF-8（BOM はあってもなくてもよい）、
  読めなければ Shift_JIS（Excel の「CSV（コンマ区切り）」）とする。どれでも読めないときは開かない（読めない字を別の字に
  置き換えて開くと、利用者の字が変わるため）。
・表の上限（行・列の数）を超えるファイルは開かない（超えた分を黙って捨てないため）。
・開いたファイルは書き換えない。ファイルの名前と場所は、どこにも残さない。
"""
import codecs
import csv
import io
import re
from pathlib import Path

from .sheet import MAX_COLS, MAX_ROWS

EXTENSIONS = (".csv", ".tsv")
# Excel のファイル（excelfile.py。openpyxl は、開くときに読み込む）。古い形式の .xls は開けない
EXCEL_EXTENSIONS = (".xlsx", ".xlsm")
OLD_EXCEL_EXTENSION = ".xls"
# セルの字に入れない制御文字（タブと改行は残す）
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f]")


class TableFileError(ValueError):
    """表のファイルとして開けない（文は利用者向け）。"""


def decode(data):
    """ファイルの中身（バイト列）を字にする。"""
    utf16 = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    for encoding in (("utf-16",) if utf16 else ("utf-8-sig", "cp932")):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise TableFileError("文字コードを読めません。読めるのは、UTF-8・Shift_JIS・UTF-16 の CSV・TSV です。")


def read_rows(path):
    """CSV（コンマ区切り）・TSV（タブ区切り）を、行と列の字の並びにする。終わりの空の行・列は除く。"""
    path = Path(path)
    text = decode(path.read_bytes())
    if "\x00" in text:
        raise TableFileError("字だけのファイルではないため、開けません。")
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    try:
        rows = [[_CONTROL.sub("", cell.replace("\r\n", "\n").replace("\r", "\n")) for cell in row]
                for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)]
    except csv.Error as e:
        raise TableFileError("CSV・TSV の形を読めないため、開けません。") from e
    rows = [row[:max((i + 1 for i, cell in enumerate(row) if cell), default=0)] for row in rows]
    while rows and not rows[-1]:
        rows.pop()
    if not rows:
        raise TableFileError("このファイルには、字がありません。")
    height, width = len(rows), max(len(row) for row in rows)
    if height > MAX_ROWS or width > MAX_COLS:
        raise TableFileError(f"表が大きすぎるため、開けません（{height} 行 × {width} 列）。"
                             f"テーブルは、{MAX_ROWS} 行・{MAX_COLS} 列までです。")
    return rows
