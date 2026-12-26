"""テーブルのシートの構文ファイルの、表の行の書き方・読み方と、AI の回答を取り込む前の確かめ（区切りの行・ファイルの読み書きは、
テキストのシートと同じ vamd.py）。

・表は、次の行で書く（AI が読んで直しやすいよう、字のあるセルだけを番地で書く）。
    [COLS] 20 15 20*24      列の幅（mm。A 列から順に。「20*24」は 20 が 24 列続く）
    [ROWS] 8*60             行の高さ（mm。1行目から順に）
    [FONTSIZE] 9            セルの字の大きさ（ポイント。既定の 10.5 のときは書かない）
    [WRAP] B3:D3 F5         字を折り返すセル（Excel の「文字列を折り返す」。行ごとに、続く列をまとめる）
    [PAGES] 2 3             横・縦それぞれ何ページまでに収めるか（1 1 のときは書かない）
    [TITLEROWS] 1-3 / [TITLECOLS] A-B   各ページに繰り返す見出しの行・列
    [TITLE] 相続関係説明図   表の上に置く表題（表のセルではない）
    [HEADER] 字 / [FOOTER] 字   ヘッダー・フッター
    B3: 字                  セルの字（記号入り。セルの中の改行は <br>）
    [HLINE] 3 B-D 細線      横の罫線（3行目の上の辺の、B 列から D 列まで）
    [VLINE] C 2-5 細線      縦の罫線（C 列の左の辺の、2行目から5行目まで）
    [CONNECT] B2 D5 下へ 外周から 手前で曲げる 細線    コネクタ（家系図の線。最後に × があれば、線の中央に×）
    [DIAGONAL] × B4 D7:E8   斜線を引く範囲（範囲の全体の対角に引く。× は両方の向き、ほかに 右下がり・右上がり）
  図は、セルの字の中の記号で書く（B3: 文字[IMAGE 1]。2つ以上のセルにまたがるときは [IMAGE 1]{3行2列}。marks.py。2026-12-13 班長
  指示。図のデータは書かず、PDF の中にだけ持つ）。

"""
import hashlib
import re
from dataclasses import dataclass, field

from . import marks
from .sheet import (AREAS, DEFAULT_FONT_SIZE, MAX_COLS, MAX_FONT_SIZE, MAX_PAGES, MAX_ROWS, MAX_SIZE_MM,
                   MIN_FONT_SIZE, MIN_SIZE_MM, Sheet)
from .cells import address, col_index, col_name, parse_address, parse_range, range_address
from .sheet_lines import DIAG_DIRS, DIAG_DOWN, DIAG_UP, DIRECTIONS, LINE_KINDS, Connector
from ..doctypes import DEFAULT_DOC_TYPE, PAGE_NUMBER_BOTTOM_CENTER, PORTRAIT
from ..pseudonym import tokens_in
from ..vamd import OtherDocument

BR = "<br>"
CELL_RE = re.compile(r"^([A-Z]{1,3}[1-9][0-9]{0,4})[:：]\s?(.*)$")
FROM_EDGE, FROM_CENTER = "外周から", "中央から"
CORNER_BEFORE_END, CORNER_MIDDLE = "手前で曲げる", "真ん中で曲げる"

TABLE_RULES = """・[COLS] [ROWS] [FONTSIZE] [WRAP] [PAGES] [TITLEROWS] [TITLECOLS] [HEADER] [TITLE] [FOOTER] [HLINE] [VLINE] [CONNECT] [DIAGONAL] の行は、私が求めたときを除き、変えない。
・図の記号（[IMAGE 1] など）は、消さず、番号を変えず、新しく作らない（図のない番号は、VA Document で表に出せない）。別のセルに移すこと、大きさ（{3行2列}）を変えること、同じセルの字との並び（前後と <br>）を変えることは、私が求めたときだけとする。
・セルの字を書くときは、「番地: 字」の形を守る（番地は半角の英大文字と数字）。セルの中で改行するときは <br> を使い、1つのセルは1行に書く。
・セルの字の先頭の配置の記号（:=: :-: --: :^: :_: ->2 など）と、太字・傍点・均等割付・蛍光ペンの記号は、元のまま残す。新しく付けるのは、私が求めたときだけとする。
"""

# 書き方の説明と決まり（テーブル）。構文ファイルの指示（PROMPT）と、テンプレートの指示（template.py）の両方に入る
TABLE_SYNTAX = """表は、次の行で書いてある。
・[COLS] と [ROWS]：列の幅と行の高さ（mm。A 列・1行目から順に。「20*24」は、20 が 24 列〔行〕続くこと）。
・[FONTSIZE] 9：そのシートのセルの字の大きさ（ポイント）。この行がなければ 10.5 である。
・[WRAP] B3:D3 F5：セルの幅で字を折り返すセル（B3 から D3 までと F5）。ここにないセルの字は折り返さず、1行のまま隣の空いたセルにはみ出す。
・[PAGES] 2 3：そのシートを、横 2・縦 3 ページまでに分けて組む。この行がなければ 1 ページである。
・[TITLE] 字：そのシートの表題。表の上に置く（表のセルではない）。表題を変えるときは、この行を直す。
・[TITLEROWS] 1-3 と [TITLECOLS] A-B：複数ページのとき、各ページの上に繰り返す行（1〜3行目）と、左に繰り返す列（A〜B 列）。
・[HEADER] と [FOOTER]：ページの上と下の余白に出す字。
・「B3: 字」：B 列の3行目のセルの字。字のないセルは書いていない。セルの中の改行は <br> で表す。
・[HLINE] 3 B-D 細線：3行目の上の辺の、B 列から D 列までの横の罫線（最後の行の下の辺は、その次の行の番号で表す）。[VLINE] C 2-5 細線：C 列の左の辺の、2行目から5行目までの縦の罫線。線の種類は 細線・点線・太線・二重線。
・[CONNECT] B2 D5 下へ 外周から 手前で曲げる 細線：B2 のセルから D5 のセルへ引く線（家系図の線）。始点と終点は、B2:C3 のようにセルの範囲のこともある（範囲の全体の位置と大きさで線を置く）。「右へ」は終点の左端に、「下へ」は終点の上端につなぐ。「外周から」「中央から」は始点のどこから引くか、「手前で曲げる」「真ん中で曲げる」は、途中で直角に曲がる位置である。線の種類の後ろに「×」があれば、線の中央に小さな×を付ける（家系図で、離婚した夫婦の線に付ける）。
・[DIAGONAL] × B4 D7:E8：斜線を引く範囲（B4 のセルと、D7 から E8 まで）。範囲の全体の対角に引く。× は右下がりと右上がりの2本（家系図で、亡くなった人の箱に引く）、右下がり は左上から右下へ1本、右上がり は左下から右上へ1本である。
セルの字の先頭の「:-: 」は中央揃え、「--: 」は右揃え（どちらもなければ左揃え）、「:^: 」は上揃え、「:_: 」は下揃え（どちらもなければ上下の中央揃え）、「->2 」はセルの中の左インデント（数字が全角の字数）の記号である（記号の後に半角空白を1つ置く）。**語** は太字、*語* は傍点（字の上の点）、[語]{5} は語を5字の幅に均等に割り付ける記号、==語== は私が画面で付けた目印（蛍光ペン。PDF には出ない）である。セルの字の中の [IMAGE 1] は、図（写真など）の1番をそのセルに置く記号、[IMAGE 1]{3行2列} は、そのセルを左上とする3行×2列の範囲に置く記号である。同じセルの字は、記号との並びのとおりに置かれる：記号の上の行（<br> で分けた行）の字は図の上、下の行の字は図の下、同じ行の前の字は図の左、後ろの字は図の右に出る。図そのものは渡していない（VA Document の中にあり、番号で結び付けている）。図の中身は分からないので、推測しない。
"""

PROMPT = """このファイルは、ツール「VA Document」の構文ファイル（AI に渡すために、実名を記号に置き換えたもの）である。「==== VA Document」で始まる区切りの行より上は AI への指示、下は編集する表である。

1　状況
区切りの行より下は、ツール「VA Document」で作っている表（家系図・一覧表など）である。VA Document は、これを読み込み、シートごとに PDF のページ（ふだんは1ページ）に組む。
人や会社の実名を AI に渡さないため、人名・法人名・地名・番号などは、〔人名Ａ〕〔法人Ｘ〕〔地名１〕〔その他甲〕のような記号（〔 〕の中は、種別〔人名・法人・地名・番号・その他〕の後に、英字・数字・漢字などの字）に置き換えてある。同じ記号は、表のどこでも同じ語を表す。記号の中の字は私が決めたもので、元の語とは関係がない。〔人名Ａ－４８２〕のように、字の後に「－」と数字（枝番）が付く記号もある。枝番は乱数で意味がなく、枝番の違う記号は別の語を表す。枝番の大小や並びから、順序や関係を推し量らない。VA Document は、あなたの回答を取り込むときに、記号を文字どおりに探して元の語に戻す。記号が少しでも変わると（括弧が［］や()に変わる、中の字が変わる、「同人」「同社」に言い換えられる）、その部分は元に戻らない。
""" + TABLE_SYNTAX + """区切りの行には、文書ID・版と、文書の種類などの設定が書いてある。VA Document は、回答の最初の行にある区切りの行で、どの表のどの版をもとにした回答かを確かめる。区切りの行がないと、回答を取り込めない。

2　任務
VA Document に取り込ませるだけで、実名に戻った表が正しい形で出来上がるよう、記号・区切りの行と、表の行の書き方を変えずに残したまま、私の依頼に応える。

3　実行
必ず達成すること：
・記号（〔人名Ａ〕など）は、括弧と中の字（枝番も）を含めて一字も変えずに書く。言い換えない。記号の中身を推測しない。表と私の依頼にない記号を作らない（私が依頼の中で書いた記号は、表にある記号と同じく扱う）。
""" + TABLE_RULES + """・依頼がセルの字の書き直しである場合は、依頼した箇所以外の字を変えない（要約・言い換えをしない）。
最終状態：回答を VA Document に取り込むと、記号がすべて実名に戻り、表の形（列の幅・行の高さ・字の大きさ・罫線・線・斜線・図）が元の表と同じに保たれている。

4　使えるもの・制約
・記号の後に「さん」「様」などを付けるのは構わない。
・このファイルと同じフォルダにあるほかの構文ファイル（.vamd）は、別の案件の文書か、この文書のほかのシートである。私が渡したもの以外は、開いたり、内容を参考にしたりしない（記号は文書ごとに別の語を表す。文書ID が同じファイルの間では、同じ記号は同じ語を表す）。
・記号は文書ごとに振っている。この会話で前に扱った文書の記号は、この表の同じ記号と別の語を表すことがある。ほかの文書の記号を、この表にそのまま書き写さない。
・記号の扱いについて確かめたいことがあれば、回答する前に質問すること。

5　成果物・報告
・表を書き直したときは、区切りの行から表の最後までの全体を、1つのコードブロックに入れて出力すること。コードブロックの最初の行は、区切りの行を一字も変えずに書く。この指示の部分は出力しない。コードブロックの前後の説明は短くする。
・全体を出力する前に、区切りの行・記号・表の行の書き方が、元の表と同じ形で残っているかを確かめること。
"""
# 既定の指示の印。オプションで指示を書き換えた後に、既定の指示が新しくなったかを見分ける（config.table_prompt_base）
PROMPT_SHA256 = hashlib.sha256(PROMPT.rstrip().encode("utf-8")).hexdigest()


@dataclass
class Settings:
    """表を組む部品（layout・pdfwriter）に渡す設定。"""
    doc_type: str = DEFAULT_DOC_TYPE
    page_number: str = PAGE_NUMBER_BOTTOM_CENTER
    orientation: str = PORTRAIT


@dataclass
class Content:
    """AI の回答の中身（session.review_table）。"""
    doc_id: str
    version: int
    table: Sheet = None
    dropped: list = field(default_factory=list)     # 除いた AI の内部の目印の行
    unknown: list = field(default_factory=list)     # 読めなかった行（そのまま捨てる。取り込むときに知らせる）


# ---------- 表を行にする・行から表を作る ----------

def _num(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _sizes(values):
    """[20, 20, 15] → "20*2 15"（同じ値が続くものをまとめる）。"""
    out, k = [], 0
    while k < len(values):
        j = k
        while j < len(values) and values[j] == values[k]:
            j += 1
        n = j - k
        out.append(_num(values[k]) + (f"*{n}" if n > 1 else ""))
        k = j
    return " ".join(out)


def _parse_sizes(text, limit):
    values = []
    for part in text.split():
        value, _, count = part.partition("*")
        v = float(value)
        n = int(count) if count else 1
        if not (MIN_SIZE_MM <= v <= MAX_SIZE_MM) or n < 1 or len(values) + n > limit:
            raise ValueError(part)
        values += [v] * n
    if not values:
        raise ValueError(text)
    return values


def _runs(lines, horizontal):
    """罫線の辺を、同じ種類で続くものをまとめた (固定の番号, 始め, 終わり〔含む〕, 種類) にする。"""
    groups = {}
    for (r, c), kind in lines.items():
        fixed, moving = (r, c) if horizontal else (c, r)
        groups.setdefault(fixed, []).append((moving, kind))
    out = []
    for fixed in sorted(groups):
        items = sorted(groups[fixed])
        start, prev, kind = items[0][0], items[0][0], items[0][1]
        for moving, k in items[1:]:
            if moving == prev + 1 and k == kind:
                prev = moving
                continue
            out.append((fixed, start, prev, kind))
            start, prev, kind = moving, moving, k
        out.append((fixed, start, prev, kind))
    return out


def _wrap_runs(cells):
    """折り返すセルを、行ごとに続く列でまとめた (行, 始めの列, 終わりの列) にする。"""
    out = []
    for r, c in sorted(cells):
        if out and out[-1][0] == r and out[-1][2] == c - 1:
            out[-1] = (r, out[-1][1], c)
        else:
            out.append((r, c, c))
    return out


_RANGE_RE = re.compile(r"^(\d+)-(\d+)$")
_COLS_RANGE_RE = re.compile(r"^([A-Z]{1,3})-([A-Z]{1,3})$")


# ---------- シートの1行ずつ（設定ごとに、書き方と読み方を組にする） ----------

def _write_sizes(attr):
    return lambda sheet: [_sizes(getattr(sheet, attr))]


def _read_sizes(attr, limit):
    def read(sheet, rest):
        setattr(sheet, attr, _parse_sizes(rest, limit))
    return read


def _write_text(attr):
    return lambda sheet: [getattr(sheet, attr).replace("\n", " ")] if getattr(sheet, attr) else []


def _read_text(attr):
    def read(sheet, rest):
        setattr(sheet, attr, rest.strip())
    return read


def _read_title(sheet, rest):
    sheet.title = marks.split_lead(rest.strip()).body          # 表題の配置は文書の種類で決まるので、記号は外す


def _write_font_size(sheet):
    return [_num(sheet.font_size)] if sheet.font_size != DEFAULT_FONT_SIZE else []


def _read_font_size(sheet, rest):
    v = float(rest.strip())
    if not MIN_FONT_SIZE <= v <= MAX_FONT_SIZE:
        raise ValueError(rest)
    sheet.font_size = v


def _write_pages(sheet):
    pages = (sheet.pages_wide, sheet.pages_tall)
    return [f"{pages[0]} {pages[1]}"] if pages != (1, 1) else []


def _read_pages(sheet, rest):
    across, down = (int(v) for v in rest.split())
    if not (1 <= across <= MAX_PAGES and 1 <= down <= MAX_PAGES):
        raise ValueError(rest)
    sheet.pages_wide, sheet.pages_tall = across, down


def _write_title_rows(sheet):
    return [f"{sheet.title_rows[0] + 1}-{sheet.title_rows[1] + 1}"] if sheet.title_rows else []


def _read_title_rows(sheet, rest):
    m = _RANGE_RE.match(rest.strip())
    if not m or not 1 <= int(m.group(1)) <= int(m.group(2)) <= MAX_ROWS:
        raise ValueError(rest)
    sheet.title_rows = (int(m.group(1)) - 1, int(m.group(2)) - 1)


def _write_title_cols(sheet):
    return [f"{col_name(sheet.title_cols[0])}-{col_name(sheet.title_cols[1])}"] if sheet.title_cols else []


def _read_title_cols(sheet, rest):
    m = _COLS_RANGE_RE.match(rest.strip())
    if not m or not col_index(m.group(1)) <= col_index(m.group(2)) < MAX_COLS:
        raise ValueError(rest)
    sheet.title_cols = (col_index(m.group(1)), col_index(m.group(2)))


def _write_wrap(sheet):
    ranges = [range_address(r, c1, r, c2) for r, c1, c2 in _wrap_runs(sheet.wrap)]
    return [" ".join(ranges)] if ranges else []


def _read_wrap(sheet, rest):
    cells = set()
    for word in rest.split():
        a = parse_range(word)
        if a is None:
            raise ValueError(rest)
        r1, c1, r2, c2 = a
        cells.update((r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1))
    sheet.wrap |= cells


def _write_cells(sheet):
    return [f"{address(r, c)}: {sheet.cells[(r, c)].replace(chr(10), BR)}" for r, c in sorted(sheet.cells)]


def _read_cell(sheet, line):
    m = CELL_RE.match(line)
    if not m:
        raise ValueError(line)
    r, c = parse_address(m.group(1))
    text = m.group(2).rstrip().replace(BR, "\n")
    if text and not marks.split_lead(text + " ").body:      # 配置の記号だけのセル：行の終わりの空白も記号のうち
        text += " "
    sheet.set_text(r, c, text)


def _write_hlines(sheet):
    return [f"{r + 1} {col_name(c1)}-{col_name(c2)} {kind}" for r, c1, c2, kind in _runs(sheet.hlines, True)]


def _read_hline(sheet, rest):
    row, cols, kind = rest.split()
    m = _COLS_RANGE_RE.match(cols) or re.match(r"^([A-Z]{1,3})()$", cols)
    if kind not in LINE_KINDS or not m:
        raise ValueError(rest)
    c1 = col_index(m.group(1))
    c2 = col_index(m.group(2)) if m.group(2) else c1
    for c in range(c1, c2 + 1):
        sheet.hlines[(int(row) - 1, c)] = kind


def _write_vlines(sheet):
    return [f"{col_name(c)} {r1 + 1}-{r2 + 1} {kind}" for c, r1, r2, kind in _runs(sheet.vlines, False)]


def _read_vline(sheet, rest):
    col, rows, kind = rest.split()
    m = _RANGE_RE.match(rows) or re.match(r"^(\d+)()$", rows)
    if kind not in LINE_KINDS or not m or not re.fullmatch(r"[A-Z]{1,3}", col):
        raise ValueError(rest)
    r1 = int(m.group(1)) - 1
    r2 = int(m.group(2)) - 1 if m.group(2) else r1
    for r in range(r1, r2 + 1):
        sheet.vlines[(r, col_index(col))] = kind


CROSS_WORD = "×"                # 構文ファイルで、コネクタの中央の×と、右下がりと右上がりの両方の斜線（×）を表す字


def _write_connectors(sheet):
    return [f"{range_address(*k.start)} {range_address(*k.end)} {k.direction} "
            f"{FROM_CENTER if k.from_center else FROM_EDGE} "
            f"{CORNER_BEFORE_END if k.corner_before_end else CORNER_MIDDLE} {k.kind}{' ' + CROSS_WORD if k.cross else ''}"
            for k in sheet.connectors]


def _read_connector(sheet, rest):
    words = rest.split()
    if len(words) not in (6, 7) or words[6:] not in ([], [CROSS_WORD]):
        raise ValueError(rest)
    a, b = parse_range(words[0]), parse_range(words[1])
    if a is None or b is None or words[2] not in DIRECTIONS or words[3] not in (FROM_EDGE, FROM_CENTER) \
            or words[4] not in (CORNER_BEFORE_END, CORNER_MIDDLE) or words[5] not in LINE_KINDS:
        raise ValueError(rest)
    sheet.connectors.append(Connector.between(a, b, words[2], words[3] == FROM_CENTER, words[4] == CORNER_BEFORE_END,
                                              words[5], cross=len(words) == 7))


def _write_diagonals(sheet):
    """斜線を、×（同じ範囲に両方の向き）・右下がり・右上がりの順に、1行ずつにまとめる。"""
    ways = {}
    for d in sheet.diagonals:
        ways.setdefault(d[:4], set()).add(d[4])
    lines = []
    for word, want in ((CROSS_WORD, set(DIAG_DIRS)), (DIAG_DOWN, {DIAG_DOWN}), (DIAG_UP, {DIAG_UP})):
        ranges = [range_address(*box) for box, w in ways.items() if w == want]
        if ranges:
            lines.append(f"{word} " + " ".join(ranges))
    return lines


def _read_diagonals(sheet, rest):
    words = rest.split()
    ways = {CROSS_WORD: DIAG_DIRS, DIAG_DOWN: (DIAG_DOWN,), DIAG_UP: (DIAG_UP,)}.get(words[0] if words else None)
    boxes = [parse_range(word) for word in words[1:]]
    if ways is None or not boxes or None in boxes:
        raise ValueError(rest)
    sheet.diagonals += [b + (w,) for b in boxes for w in ways if b + (w,) not in sheet.diagonals]


# シートの行の (タグ, 書き方〔タグの後ろの字の並び。書かないときは空〕, 読み方〔タグの後ろの字を sheet に入れる。読めなければ
# ValueError〕)。書く順。タグが None のものは、セルの字（「B3: 字」）。シートの設定を足すときは、ここと、_CHANGES（取り込む前の
# 知らせ）と、PROMPT に足す。
_LINES = (
    ("[COLS]", _write_sizes("col_widths"), _read_sizes("col_widths", MAX_COLS)),
    ("[ROWS]", _write_sizes("row_heights"), _read_sizes("row_heights", MAX_ROWS)),
    ("[FONTSIZE]", _write_font_size, _read_font_size),
    ("[PAGES]", _write_pages, _read_pages),
    ("[TITLEROWS]", _write_title_rows, _read_title_rows),
    ("[TITLECOLS]", _write_title_cols, _read_title_cols),
    ("[WRAP]", _write_wrap, _read_wrap),
    ("[HEADER]", _write_text("header"), _read_text("header")),
    ("[TITLE]", _write_text("title"), _read_title),
    ("[FOOTER]", _write_text("footer"), _read_text("footer")),
    (None, _write_cells, _read_cell),
    ("[HLINE]", _write_hlines, _read_hline),
    ("[VLINE]", _write_vlines, _read_vline),
    ("[CONNECT]", _write_connectors, _read_connector),
    ("[DIAGONAL]", _write_diagonals, _read_diagonals),
)

# 取り込む前に知らせる、表の形の変わった所（知らせる順）：(比べる Sheet の項目, 「シート「…」」の後ろに続ける文)。表題・
# ヘッダー・フッターとセルの字は、変わった所として印を付ける（review）
_CHANGES = (
    (("col_widths", "row_heights"), "の列の幅・行の高さが変わりました。"),
    (("hlines", "vlines"), "の罫線が変わりました。"),
    (("pages_wide", "pages_tall"), "のページ数が変わりました。"),
    (("title_rows", "title_cols"), "の、繰り返す見出しの行・列が変わりました。"),
    (("wrap",), "の字を折り返すセルが変わりました。"),
    (("connectors",), "の線（コネクタ）が変わりました。"),
    (("diagonals",), "の斜線（×）が変わりました。"),
    (("images",), "の図の位置・大きさが変わりました。"),
)


def sheet_lines(sheet):
    """構文ファイルに書く、表の行。"""
    lines = []
    for tag, write, _ in _LINES:
        lines += write(sheet) if tag is None else [f"{tag} {rest}" for rest in write(sheet)]
    return lines


def _parse_line(sheet, line):
    """表の1行を sheet に入れる。読めなければ ValueError。"""
    for tag, _, read in _LINES:
        if tag is not None and line.startswith(tag):
            read(sheet, line[len(tag):])
            return
    _read_cell(sheet, line)


def _fit(sheet):
    """表の行が、列・行の数より外を指しているときは、列・行を足す（上限まで）。上限の外のものは捨てる。"""
    rows, cols = sheet.rows, sheet.cols
    need_r = max([r + 1 for r, _ in sheet.cells] + [r for r, _ in sheet.hlines] + [r + 1 for r, _ in sheet.vlines]
                 + [max(k.r1b, k.r2b) + 1 for k in sheet.connectors] + [d[2] + 1 for d in sheet.diagonals] + [rows])
    need_c = max([c + 1 for _, c in sheet.cells] + [c + 1 for _, c in sheet.hlines] + [c for _, c in sheet.vlines]
                 + [max(k.c1b, k.c2b) + 1 for k in sheet.connectors] + [d[3] + 1 for d in sheet.diagonals] + [cols])
    if need_r > rows:
        sheet.row_heights += [sheet.row_heights[-1]] * (min(need_r, MAX_ROWS) - rows)
    if need_c > cols:
        sheet.col_widths += [sheet.col_widths[-1]] * (min(need_c, MAX_COLS) - cols)
    sheet.cells = {k: v for k, v in sheet.cells.items() if k[0] < sheet.rows and k[1] < sheet.cols}
    sheet.wrap = {k for k in sheet.wrap if k[0] < sheet.rows and k[1] < sheet.cols}
    sheet.hlines = {k: v for k, v in sheet.hlines.items() if k[0] <= sheet.rows and k[1] < sheet.cols}
    sheet.vlines = {k: v for k, v in sheet.vlines.items() if k[0] < sheet.rows and k[1] <= sheet.cols}
    sheet.connectors = [k for k in sheet.connectors
                        if max(k.r1b, k.r2b) < sheet.rows and max(k.c1b, k.c2b) < sheet.cols]
    sheet.diagonals = [d for d in sheet.diagonals if d[2] < sheet.rows and d[3] < sheet.cols]


def parse_sheet(lines):
    """表の行（構文ファイルの、区切りの行より下）から Sheet を作る。(Sheet, 読めなかった行のリスト) を返す。"""
    sheet, unknown = Sheet(), []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        try:
            _parse_line(sheet, line)
        except (ValueError, TypeError):
            unknown.append(raw)
    _fit(sheet)
    return sheet, unknown


# ---------- 取り込む前の確かめ ----------

@dataclass
class Review:
    older: bool = False
    newer: bool = False
    unknown_tokens: list = field(default_factory=list)      # 登録していない記号
    lost_tokens: list = field(default_factory=list)         # 今の表にあって、回答で消えた記号
    changed_cells: list = field(default_factory=list)       # 場所（(行, 列)・"title" など。回答の表の上の）
    removed_cells: list = field(default_factory=list)       # [(番地, 今の字)]（回答で消えたセル）
    structure: list = field(default_factory=list)           # 表の形の変わったところ（_CHANGES の文）
    lost_marks: list = field(default_factory=list)          # 消えた配置などの記号 [(番地, 今の字)]
    # 図の記号（[IMAGE 1]）：回答でなくなった番号・今の表にない番号（AI が作ったもの）・2つ以上の所に置かれた番号
    lost_images: list = field(default_factory=list)
    new_images: list = field(default_factory=list)
    doubled_images: list = field(default_factory=list)
    unknown_lines: list = field(default_factory=list)


def _lead_marks(text):
    return (*marks.alignment(text), marks.split_lead(text).indent)


def review(content, doc_id, version, old, dictionary):
    """AI の回答（content）を、今の表（old。記号入り）と比べる。文書ID が違えば OtherDocument。"""
    if content.doc_id != doc_id:
        raise OtherDocument(f"この回答は、別の文書（文書ID {content.doc_id}）のものです。開いている文書の文書ID は {doc_id} です。")
    new = content.table
    r = Review(older=content.version < version, newer=content.version > version, unknown_lines=list(content.unknown))
    new_tokens, old_tokens = (tokens_in("\n".join(text for _, text in t.all_texts())) for t in (new, old))
    r.unknown_tokens = [t for t in dict.fromkeys(new_tokens) if dictionary.find(t) is None]
    r.lost_tokens = [t for t in dict.fromkeys(old_tokens) if t not in new_tokens]
    for key in set(old.cells) | set(new.cells):
        before, after = old.text(*key), new.text(*key)
        if before == after:
            continue
        if not after:
            r.removed_cells.append((address(*key), before))
            continue
        r.changed_cells.append(key)
        if before and _lead_marks(before) != _lead_marks(after):
            r.lost_marks.append((address(*key), before))
    r.changed_cells += [part for part, _ in AREAS if getattr(old, part) != getattr(new, part)]
    r.changed_cells.sort(key=str)
    r.structure = [message for attrs, message in _CHANGES if any(getattr(old, x) != getattr(new, x) for x in attrs)]
    old_images, new_images = ([d[4] for d in t.images] for t in (old, new))
    r.lost_images = sorted(set(old_images) - set(new_images))
    r.new_images = sorted(set(new_images) - set(old_images))
    r.doubled_images = sorted({n for n in new_images if new_images.count(n) > 1})
    return r
