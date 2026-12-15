"""セル・表題・ヘッダー・フッターの字を、箱の中に組む（PDF と画面で共通）。字の幅は measure.width(字, 大きさ, 太字) で
測る。長さの単位は呼ぶ側に合わせる（PDF はポイント、画面は画素）。行頭の記号で左・中央・右の配置とインデントを決める
（marks.py）。図の記号のあるセルでは、記号と字の並びのとおりに、字を図の上下左右に置き、残りを図の場所にする（arrange。
2026-12-13 班長指示）。"""
from dataclasses import dataclass

from . import marks
from ..doctypes import TITLE_CENTER

CELL_PADDING = 2.0              # セルの左右の内側の余白（縮める前。ポイント）
LINE_GAP = 1.25                 # 行送り（字の大きさの倍）
ASCENT = 0.86                   # 基準線から字の上端まで（字の大きさの倍。ＭＳ 明朝・IPA明朝）


@dataclass
class Glyph:
    ch: str
    x: float
    y: float                    # 基準線（ページの上から）
    size: float
    bold: bool = False
    dots: bool = False
    highlight: bool = False
    pseudonym: bool = False
    index: int = 0              # 記号を除いた字（marks.plain）の何字目か
    image: bool = False         # 図の記号の字（テーブルの画面だけ）


def _atoms(body, size, measure, images=False):
    """字を、折り返しの単位（1字、または均等割付の一続き）に分ける。[(幅, [(字, Run, 何字目)], 割付か)] の段落のリストと、
    最初の図の記号の位置（何番目の段落の、何番目の単位の前か。なければ None）。images が偽なら、図の記号は字にしない。"""
    paragraphs, slot = [[]], None
    index = 0
    for run in marks.runs(body, images=True):
        if run.image and not images:
            slot = slot or (len(paragraphs) - 1, len(paragraphs[-1]))
            continue
        if run.distribute:
            chars = []
            for ch in run.text:
                chars.append((ch, run, index))
                index += 1
            paragraphs[-1].append((run.distribute * size, chars, True))
            continue
        for ch in run.text:
            if ch == "\n":
                paragraphs.append([])
            else:
                paragraphs[-1].append((measure.width(ch, size, run.bold), [(ch, run, index)], False))
            index += 1
    return paragraphs, slot


def wrap_atoms(atoms, width):
    """単位を、幅 width に収まる行に分ける（字の途中では切らない。1つで幅を超える単位は、そのまま1行に置く）。"""
    lines, current, used = [], [], 0.0
    for atom in atoms:
        w = atom[0]
        if current and used + w > width + 1e-6:
            lines.append(current)
            current, used = [], 0.0
        current.append(atom)
        used += w
    lines.append(current)
    return lines


def paddings(lead, size, padding, doc_type):
    """字の左右の余白（行頭の記号のインデントと、表題のインデント）。doc_type は、表題を組むときだけ渡す（セルの字は None）。"""
    left, right = padding + lead.indent * size, padding
    if doc_type is not None and lead.align == marks.TITLE:
        left += doc_type.title_indent * size
        right += doc_type.title_indent * size
    return left, right


def _fill(paragraphs, width):
    """段落を、幅 width で折り返した行に分ける（width が None なら、折り返さない）。"""
    return [line for p in paragraphs for line in (wrap_atoms(p, width) if width else [p])]


def text_lines(body, width, size, measure, wrap, images=False):
    """記号を除く前の本文を、行に分ける（wrap が偽なら、セルの中の改行だけで分ける）。"""
    return _fill(_atoms(body, size, measure, images)[0], width if wrap else None)


def _around(paragraphs, slot, width, wrap):
    """図の (上, 左, 右, 下) に置く行。左右の字は、図の場所が残るように、折り返さないセルでも、幅の半分（左右の両方にあるときは
    3分の1）までで折り返す。"""
    p, i = slot
    left, right = paragraphs[p][:i], paragraphs[p][i:]
    side = width / (3 if left and right else 2)
    fill = width if wrap else None
    return (_fill(paragraphs[:p], fill), _fill([left], side) if left else [], _fill([right], side) if right else [],
            _fill(paragraphs[p + 1:], fill))


def count_lines(text, box_width, size, padding, measure, wrap):
    """セルの字（記号入り）が、幅 box_width の箱で何行分の高さになるか（arrange と同じ分け方。図の分は、少なくとも1行とする）。"""
    lead = marks.split_lead(text)
    left, right = paddings(lead, size, padding, None)
    width = max(box_width - left - right, size)
    paragraphs, slot = _atoms(lead.body, size, measure)
    if slot is None:
        return len(_fill(paragraphs, width if wrap else None))
    above, left, right, below = _around(paragraphs, slot, width, wrap)
    return len(above) + max(len(left), len(right), 1) + len(below)


def layout_text(*args, **options):
    """字を箱の中に組み、[Glyph] を返す（arrange の字だけ）。"""
    return arrange(*args, **options)[0]


def arrange(text, box, size, padding, measure, doc_type=None, glyph_index_offset=0, wrap=True, images=False):
    """字（記号入り）を、箱 (左, 上, 右, 下) の中に組み、([Glyph], 図の場所) を返す。上下の位置は、行頭の記号で
    決める（:^: 上・:_: 下。なければ中央。入りきらない字は上の端から）。wrap が偽なら、箱の幅で折り返さない（セルの中の改行だけで行を分け、配置に合わせて箱の外へはみ出す。
    Excel の「文字列を折り返す」を外したとき）。

    図の記号があれば、記号の上の行の字を箱の上の端、下の行の字を下の端、同じ行の前の字を左の端、後ろの字を右の端に置き（左右の
    字の上下の位置は、行頭の記号による）、残りを図の場所 (左, 上, 右, 下) とする（図の記号がなければ None）。
    images が真なら、図の記号も字として、ふつうの字と同じに組む（テーブルの画面だけ。図の場所は None）。"""
    lead = marks.split_lead(text)
    x0, y0, x1, y1 = box
    align = lead.align
    left_pad, right_pad = paddings(lead, size, padding, doc_type)
    if align == marks.TITLE:
        # 表題の配置は文書の種類で決まる。セルの字の :=: は、中央とする。公用文・契約書1の「両端揃え」は、VA Document・Word と
        # 同じく、段落の最後の行（表題は1行）は字の間を広げず、インデントの位置に左をそろえる（2026-11-29 班長指摘。それまでは、
        # 字の間を広げて両端にそろえていた）
        align = marks.CENTER if doc_type is None or doc_type.title_align == TITLE_CENTER else marks.LEFT
    width = max(x1 - x0 - left_pad - right_pad, size)
    step = size * LINE_GAP
    slack = marks.slack(text)[1]                # 空いた高さのうち、字の上に取る割合
    # セルに入りきらない字は、配置によらず上の端から置き、下へはみ出させる（上の罫線に字が重ならないように。上下の既定を中央に
    # した 2026-12-15 から。家系図の箱のように、2行の字を次の行へはみ出させて置く書き方が、それまでと同じに見える）
    start = lambda lines, top, bottom: top + max(bottom - top - step * len(lines), 0.0) * slack
    put = lambda lines, left, width, top: _put_lines(lines, align, left, width, top, size, measure, glyph_index_offset)
    paragraphs, slot = _atoms(lead.body, size, measure, images)
    x = x0 + left_pad
    if slot is None:
        lines = _fill(paragraphs, width if wrap else None)
        return put(lines, x, width, start(lines, y0, y1)), None
    above, left, right, below = _around(paragraphs, slot, width, wrap)
    used = lambda lines: max((sum(a[0] for a in line) for line in lines), default=0.0)
    top = y0 + step * len(above)
    bottom = max(y1 - step * len(below), top + size / 2)
    glyphs = put(above, x, width, y0)
    glyphs += put(left, x, used(left), start(left, top, bottom))
    glyphs += put(right, x + width - used(right), used(right), start(right, top, bottom))
    glyphs += put(below, x, width, bottom)
    return glyphs, (x + used(left) if left else x0, top, x + width - used(right) if right else x1, bottom)


def _put_lines(lines, align, left, width, top, size, measure, glyph_index_offset):
    """行を、左端 left・幅 width の所に、上の端 top から下へ置く（配置は align）。"""
    step = size * LINE_GAP
    glyphs = []
    for k, line in enumerate(lines):
        baseline = top + step * k + (step - size) / 2 + size * ASCENT
        used = sum(a[0] for a in line)
        if align == marks.CENTER:
            x = left + (width - used) / 2
        elif align == marks.RIGHT:
            x = left + width - used
        else:
            x = left
        for w, chars, distributed in line:
            if distributed:
                widths = [measure.width(ch, size, run.bold) for ch, run, _ in chars]
                if len(chars) == 1:
                    positions = [x + (w - widths[0]) / 2]
                else:
                    spread = (w - sum(widths)) / (len(chars) - 1)
                    positions, px = [], x
                    for cw in widths:
                        positions.append(px)
                        px += cw + spread
                for (ch, run, i), px in zip(chars, positions):
                    glyphs.append(Glyph(ch, px, baseline, size, run.bold, run.dots, run.highlight,
                                        index=glyph_index_offset + i))
            else:
                ch, run, i = chars[0]
                glyphs.append(Glyph(ch, x, baseline, size, run.bold, run.dots, run.highlight,
                                    index=glyph_index_offset + i, image=run.image))
            x += w
    return glyphs
