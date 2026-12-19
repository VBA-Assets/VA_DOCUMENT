"""セルの字の記号（VA Document と同じ記号。ここに読み取り方をまとめ、画面・PDF・構文ファイルの確かめは、ここの定義を使う）。

行頭の記号（記号の後に半角空白）：
  :=: VA Document の表題の記号。テーブルの表題は、表の外のシートの字（sheet.Sheet.title。配置は文書の種類で決まる）で、
      セルの字の :=: は中央と同じにする
  :-: 中央　　--: 右　　:-- 左（記号のないときと同じ）
  :^: 上　　:_: 下　　:|: 上下の中央（記号のないときと同じ。左右の既定を「左」としたのは 2026-12-13 班長指示。上下の既定は、
      同日に「上」としたが、2026-12-15 班長指示で「中央」に改めた〔標準のセルの高さでは、上に寄せると字の置き方が美しくない〕。
      Ver500 までは、記号のない字を上に置き、中央に :|: を付けていた。今は、中央には付けず、上に :^: を付ける）
  ->2 左インデント（数字が全角の字数）
字の記号：
  **語** 太字（ゴシック）　*語* 傍点　***語*** 太字と傍点　==語== 蛍光ペン（プレビューだけ。PDF・印刷には出ない）
  [語]{5} 均等割付（「語」を5字の幅に割り付ける）
図の記号（VA Document の [IMAGE 1]{30} と同じ考え方。2026-12-13 班長指示「[IMAGE 1]は、マークダウン（テキスト）にする」）：
  [IMAGE 1] 図1 を、このセルに置く　　[IMAGE 1]{3行2列} このセルを左上とする 3行×2列 の範囲に置く
  字と一緒に書ける（文字[IMAGE 1]）。図の位置は、この記号だけで決まる（ほかに持たない）。テーブルには記号のまま出し、PDF の字には
  入れない。PDF では、記号と字の並びのとおりに、上の行の字を図の上、下の行の字を図の下、同じ行の前の字を図の左、後ろの字を図の
  右に置く（同日 班長指示。textlayout.arrange）。
セルの中の改行は、字の中の改行（\\n）で持つ（構文ファイルでは <br> と書く。syntax.py）。
"""
import re
from dataclasses import dataclass, replace

TITLE, CENTER, RIGHT, LEFT = ":=: ", ":-: ", "--: ", ":-- "
ALIGN_MARKS = (TITLE, CENTER, RIGHT, LEFT)
TOP, MIDDLE, BOTTOM = ":^: ", ":|: ", ":_: "
_LEAD_RE = re.compile(r"^(?:(:=: |:-: |--: |:-- )|(:\^: |:\|: |:_: )|->(\d{1,2}) )")
IMAGE_RE = re.compile(r"\[(?i:image) ([1-9][0-9]{0,4})\](?:\{([1-9][0-9]{0,2})行([1-9][0-9]{0,2})列\})?")
_IMAGE_PLACE = "\ufdd0"         # 書式の記号を読む間、図の記号の代わりに置く字（文字として使われない符号）
_DISTRIBUTED_RE = re.compile(r"\[([^\[\]\n]+)\]\{\d{1,2}\}")        # 均等割付で囲んだ字の全体（fullmatch で使う）
_INLINE_RE = re.compile(r"\[([^\[\]\n]+)\]\{(\d{1,2})\}|\*\*\*(.+?)\*\*\*|\*\*(.+?)\*\*|\*(.+?)\*|==(.+?)==")


@dataclass
class Lead:
    align: str = ""       # ALIGN_MARKS のいずれか（なければ ""）
    valign: str = ""      # 上下の配置（TOP・MIDDLE・BOTTOM。なければ ""＝中央）
    indent: int = 0       # 左インデント（全角の字数）
    body: str = ""        # 記号の後ろの字


@dataclass(frozen=True)
class Run:
    """字の一続き（同じ書式の字）。distribute は均等割付の字数（なければ 0）。"""
    text: str
    bold: bool = False
    dots: bool = False
    highlight: bool = False
    distribute: int = 0
    image: bool = False         # 図の記号（runs の images が真のときだけ）


def split_lead(text):
    """行頭の記号を読む（左右の配置・上下の配置・インデントは、どの順でもよい）。"""
    lead = Lead()
    rest = text
    for _ in range(3):
        m = _LEAD_RE.match(rest)
        if not m:
            break
        if m.group(1) and not lead.align:
            lead.align = m.group(1)
        elif m.group(2) and not lead.valign:
            lead.valign = m.group(2)
        elif m.group(3) and not lead.indent:
            lead.indent = int(m.group(3))
        else:
            break
        rest = rest[m.end():]
    lead.body = rest
    return lead


def join_lead(lead, **changes):
    """行頭の記号（Lead。changes の項目は、その値に替える）を付けた字を作る（左右の配置、上下の配置、インデントの順）。既定の左（:-- ）
    と上下の中央（:|: ）は付けない。"""
    lead = replace(lead, **changes)
    head = (lead.align if lead.align != LEFT else "") + (lead.valign if lead.valign != MIDDLE else "")
    if lead.indent:
        head += f"->{lead.indent} "
    return head + lead.body


def runs(body, images=False):
    """字の記号を読み、Run の並びにする（記号は除く）。閉じていない記号は、字のまま残す。図の記号は除き、images が真なら、
    記号のままの Run（image が真）にして残す。書式の記号が図の記号をまたいでいても（**文字[IMAGE 1]文字**）、書式は字に効く。"""
    pictures = [m.group(0) for m in IMAGE_RE.finditer(body)]
    if not pictures:
        return _runs(body)
    out = []
    for run in _runs(IMAGE_RE.sub(_IMAGE_PLACE, body)):
        for k, part in enumerate(run.text.split(_IMAGE_PLACE)):
            if k and images and pictures:
                out.append(Run(pictures.pop(0), image=True))
            if part:
                out.append(replace(run, text=part))
    return out


def _runs(body, bold=False, dots=False, highlight=False):
    out = []
    pos = 0
    for m in _INLINE_RE.finditer(body):
        if m.start() > pos:
            out.append(Run(body[pos:m.start()], bold, dots, highlight))
        if m.group(1) is not None:
            plain = "".join(r.text for r in _runs(m.group(1), bold, dots, highlight))
            out.append(Run(plain, bold, dots, highlight, int(m.group(2))))
        elif m.group(3) is not None:
            out += _runs(m.group(3), True, True, highlight)
        elif m.group(4) is not None:
            out += _runs(m.group(4), True, dots, highlight)
        elif m.group(5) is not None:
            out += _runs(m.group(5), bold, True, highlight)
        else:
            out += _runs(m.group(6), bold, dots, True)
        pos = m.end()
    if pos < len(body):
        out.append(Run(body[pos:], bold, dots, highlight))
    return [r for r in out if r.text]


def mark_positions(text):
    """字（記号入り）のうち、記号の字の位置（0 から）の集まり。表の［マークダウン］を出すときに、記号の字だけを青くするために使う
    （行頭の配置・インデントの記号と、** * == [ ]{5} の囲み。runs と同じ読み方で、閉じていない記号は字として扱う）。"""
    out = set()
    lead = split_lead(text)
    start = len(text) - len(lead.body)
    out.update(range(start))

    def walk(body, offset):
        for m in _INLINE_RE.finditer(body):
            a, b = m.start() + offset, m.end() + offset
            if m.group(1) is not None:
                inner = m.start(1) + offset
                out.add(a)                                  # [
                out.update(range(inner + len(m.group(1)), b))   # ]{5}
                walk(m.group(1), inner)
                continue
            g = next(k for k in (3, 4, 5, 6) if m.group(k) is not None)
            width = m.start(g) - m.start()
            out.update(range(a, a + width))
            out.update(range(b - width, b))
            walk(m.group(g), m.start(g) + offset)
    walk(lead.body, start)
    for m in IMAGE_RE.finditer(text):
        out.update(range(m.start(), m.end()))
    return out


def plain(text, images=False):
    """記号を除いた字（画面の表示・検索・PDF の字との突き合わせに使う）。images が真なら、図の記号は残す。"""
    return "".join(r.text for r in runs(split_lead(text).body, images=images))


# ---------- 図の記号 ----------

def image_mark(number, rows=1, cols=1):
    return f"[IMAGE {number}]" + (f"{{{rows}行{cols}列}}" if (rows, cols) != (1, 1) else "")


def image_names(numbers):
    """知らせの文に入れる図の名前（「[IMAGE 1]、[IMAGE 2]」。10 個まで）。"""
    return "、".join(image_mark(n) for n in numbers[:10])


def find_images(text):
    """字の中の図の記号の [(番号, 行の数, 列の数)]。"""
    if "[" not in text:
        return []
    return [(int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1)) for m in IMAGE_RE.finditer(text)]


def replace_image(text, number, new):
    """字の中の図 number の記号を new に替える。new が空の字なら消す（記号だけの行は、行ごと消す）。"""
    start = len(text) - len(split_lead(text).body)
    for m in reversed(list(IMAGE_RE.finditer(text))):
        if int(m.group(1)) != number:
            continue
        a, b = m.span()
        if not new and (a == start or text[a - 1] == "\n") and (b == len(text) or text[b] == "\n"):
            if b < len(text):
                b += 1
            elif a > start:
                a -= 1
        text = text[:a] + new + text[b:]
    return text


def _segments(body):
    """字を、図の記号と改行の所で分ける（書式のボタンが、図の記号を巻き込まず、並びも変えないようにするため。書式の記号は行を
    またぐと読まれないので、行ごとに付ける。2026-12-13）。[(字, 書式を付ける字か)]。"""
    out, pos = [], 0
    for m in re.finditer(rf"(?:\n|{IMAGE_RE.pattern})+", body):
        out += [(body[pos:m.start()], m.start() > pos), (m.group(0), False)]
        pos = m.end()
    return out + [(body[pos:], pos < len(body))]


def alignment(text):
    """セルの字の (左右, 上下) の配置の記号（記号がなければ、既定の LEFT・MIDDLE）。:=: は、セルでは中央と同じ。"""
    lead = split_lead(text)
    return (CENTER if lead.align == TITLE else lead.align or LEFT, lead.valign or MIDDLE)


def slack(text):
    """セルの字・図の (左, 上) に、空いた幅・高さのうちどれだけを取るか（0 左・上、0.5 中央、1 右・下）。"""
    align, valign = alignment(text)
    return {CENTER: 0.5, RIGHT: 1.0}.get(align, 0.0), {MIDDLE: 0.5, BOTTOM: 1.0}.get(valign, 0.0)


def set_align(text, field, mark):
    """左右の配置（field が "align"）か上下の配置（"valign"）を mark にする。"""
    return text if alignment(text)[0 if field == "align" else 1] == mark else join_lead(split_lead(text), **{field: mark})


def toggle_indent(text, release=None):
    """インデントを付ける・外す。release があれば、付け外しを切り替えず、真なら外すだけ、偽なら付けるだけにする（F4 で直前の
    設定を繰り返すとき。下の toggle_・…_selection も同じ）。"""
    lead = split_lead(text)
    if release is None:
        release = bool(lead.indent)
    return join_lead(lead, indent=0 if release else lead.indent or 1)


def _wrapped(body, mark):
    return len(body) >= 2 * len(mark) and body.startswith(mark) and body.endswith(mark)


def _marked(body, mark):
    """字の全体が mark で囲んであるか（太字だけの字〔**語**〕は、傍点〔*〕で囲んであるとは数えない）。"""
    return _wrapped(body, mark) and not (mark == "*" and _wrapped(body, "**") and not _wrapped(body, "***"))


def _toggle(text, marked, add, strip, release=None):
    """セルの字全体（行頭の記号の後ろ。図の記号と改行で分けた、それぞれの字）に記号を add(字) で付ける。どの字にも付いていれば
    （marked(字)）、strip(字) で外す。"""
    lead = split_lead(text)
    parts = _segments(lead.body)
    if release is None:
        release = all(marked(t) for t, is_text in parts if is_text)
    if release:
        change = lambda t: strip(t) if marked(t) else t
    else:
        change = lambda t: t if marked(t) else add(t)
    return join_lead(lead, body="".join(change(t) if is_text else t for t, is_text in parts))


def toggle_wrap(text, mark, release=None):
    """セルの字全体（行頭の記号の後ろ）を mark（** * ==）で囲む。すでに囲んであれば外す。空のセルは変えない。"""
    return _toggle(text, lambda t: _marked(t, mark), lambda t: mark + t + mark, lambda t: t[len(mark):-len(mark)],
                   release)


def toggle_distribute(text, release=None):
    """セルの字全体を均等割付にする（[語]{字数}。字数は字の数。もう一度押すと外す）。"""
    return _toggle(text, _DISTRIBUTED_RE.fullmatch, lambda t: f"[{t}]{{{len(plain(t))}}}",
                   lambda t: _DISTRIBUTED_RE.fullmatch(t).group(1), release)


def wrap_selection(text, start, end, mark, release=None):
    """字の start〜end（選んだ所）を mark で囲む。すでに囲んであれば外す（VA Document のエディターと同じ）。"""
    sel = text[start:end]
    if not sel:
        return text, start, end
    before, after = text[:start], text[end:]
    outside, inside = before.endswith(mark) and after.startswith(mark), _wrapped(sel, mark)
    if release is not None and release != (outside or inside):
        return text, start, end
    if outside:
        return before[:-len(mark)] + sel + after[len(mark):], start - len(mark), end - len(mark)
    if inside:
        inner = sel[len(mark):-len(mark)]
        return before + inner + after, start, start + len(inner)
    return before + mark + sel + mark + after, start, end + 2 * len(mark)


def distribute_selection(text, start, end, release=None):
    """字の start〜end（選んだ所）を均等割付にする。すでに均等割付なら外す。"""
    sel = text[start:end]
    m = _DISTRIBUTED_RE.fullmatch(sel)
    if release is not None and release != bool(m):
        return text, start, end
    if m:
        inner = m.group(1)
        return text[:start] + inner + text[end:], start, start + len(inner)
    if not sel or "\n" in sel or "[" in sel or "]" in sel:
        return text, start, end
    new = f"[{sel}]{{{len(sel)}}}"
    return text[:start] + new + text[end:], start, start + len(new)
