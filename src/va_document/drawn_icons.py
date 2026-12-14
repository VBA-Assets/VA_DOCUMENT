"""VA Table で足したボタン・メニューのアイコン（罫線・線の種類・コネクタ・斜線）を、Pillow で線を描いて作る。

・VA Document から写したアイコン（icons\\png。Fluent UI System Icons）には、罫線などの絵がないので、ここで描く
  （2026-11-28 班長指示。罫線のメニューは、Excel の［罫線］のメニューと同じ絵柄にする）。
・形は 16 画素の升目で決め、画面の拡大率に合わせた大きさ（size）に掛けて描く。線は画素にそろえて描き、ぼかさない。
・色は theme.py の色（字の色・押せないときの色・アイコンの塗り）を使う。形を変えたいときは、SHAPES の定義を直す。
"""
import io

from PIL import Image, ImageDraw

from . import theme

FAINT = "#a8a8a8"               # 罫線のアイコンの、線のない辺（点線）の色
FAINT_DISABLED = "#d8d8d8"

# 罫線のアイコン：(太く描く辺, 線の種類)。辺は top・bottom・left・right・inner（内側の縦横の線）
BORDER_SHAPES = {
    "border_bottom": ({"bottom"}, "thin"),
    "border_top": ({"top"}, "thin"),
    "border_left": ({"left"}, "thin"),
    "border_right": ({"right"}, "thin"),
    "border_none": (set(), "thin"),
    "border_all": ({"top", "bottom", "left", "right", "inner"}, "thin"),
    "border_outside": ({"top", "bottom", "left", "right"}, "thin"),
    "border_thick_outside": ({"top", "bottom", "left", "right"}, "thick"),
    "border_bottom_double": ({"bottom"}, "double"),
    "border_bottom_thick": ({"bottom"}, "thick"),
}
# 線の種類の見本（横に長い絵。幅は高さの2倍）
LINE_SHAPES = ("line_thin", "line_dotted", "line_thick", "line_double")
# コネクタのボタン（カギ線と、始点のセル）
CONNECT_SHAPES = ("connect_right", "connect_down")
# ［罫線］のメニューの斜線：(右下がりを描くか, 右上がりを描くか)（2026-12-05）
DIAGONAL_SHAPES = {"diag_down": (True, False), "diag_up": (False, True)}
# 上下の配置の一覧：2本の字の行の、上の行の位置（16 画素の升目）（2026-12-13）
VALIGN_SHAPES = {"valign_top": 4, "valign_middle": 6, "valign_bottom": 8}
NAMES = set(BORDER_SHAPES) | set(LINE_SHAPES) | set(CONNECT_SHAPES) | set(DIAGONAL_SHAPES) | set(VALIGN_SHAPES)


def _px(v, k):
    return int(round(v * k))


def _dotted(draw, x0, y0, x1, y1, color, w):
    """点線（線の太さと同じ間をあける）を、縦か横に引く。"""
    if y0 == y1:
        for x in range(x0, x1 + 1, 2 * w):
            draw.rectangle((x, y0, x + w - 1, y0 + w - 1), fill=color)
    else:
        for y in range(y0, y1 + 1, 2 * w):
            draw.rectangle((x0, y, x0 + w - 1, y + w - 1), fill=color)


def _canvas(size):
    """アイコンの下地：(16 画素の絵からの倍率, 透明な画像, その画像に描く道具)。"""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    return size / 16, im, ImageDraw.Draw(im)


def _border(name, size, disabled):
    edges, kind = BORDER_SHAPES[name]
    k, im, d = _canvas(size)
    dark = theme.DISABLED_TEXT if disabled else theme.TEXT
    faint = FAINT_DISABLED if disabled else FAINT
    w = max(1, _px(1, k))
    lo, hi = _px(2, k), _px(13, k)
    mid = (lo + hi) // 2
    if kind == "double":
        hi = _px(12, k)                 # 下の二重線の2本目を入れる場所をあける
        mid = (lo + hi) // 2
    lines = {"top": (lo, lo, hi, lo), "bottom": (lo, hi, hi, hi), "left": (lo, lo, lo, hi), "right": (hi, lo, hi, hi)}
    inner = [(mid, lo, mid, hi), (lo, mid, hi, mid)]
    for x0, y0, x1, y1 in list(lines.values()) + inner:
        _dotted(d, x0, y0, x1, y1, faint, w)
    heavy = max(2, _px(2, k)) if kind == "thick" else w
    for edge in edges:
        segs = inner if edge == "inner" else [lines[edge]]
        for x0, y0, x1, y1 in segs:
            if kind == "thick" and edge != "inner":
                # 太線は、枠の内側へ太らせる（外へはみ出さない）
                if y0 == y1:
                    y0, y1 = (y0, y0 + heavy - 1) if edge == "top" else (y0 - heavy + 1, y0)
                else:
                    x0, x1 = (x0, x0 + heavy - 1) if edge == "left" else (x0 - heavy + 1, x0)
                d.rectangle((x0, y0, x1 + w - 1, y1 + w - 1), fill=dark)
            else:
                d.rectangle((x0, y0, x1 + w - 1, y1 + w - 1), fill=dark)
            if kind == "double":
                gap = max(2, _px(2, k))
                d.rectangle((x0, y0 + gap, x1 + w - 1, y1 + gap + w - 1), fill=dark)
    return im


def _line(name, size, disabled):
    k = size / 16
    width, height = size * 2, size
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    dark = theme.DISABLED_TEXT if disabled else theme.TEXT
    x0, x1 = _px(1, k), width - _px(2, k)
    y = height // 2
    w = max(1, _px(1, k))
    if name == "line_thin":
        d.rectangle((x0, y, x1, y + w - 1), fill=dark)
    elif name == "line_dotted":
        step = max(2, _px(2, k))
        for x in range(x0, x1, step * 2):
            d.rectangle((x, y, min(x + step - 1, x1), y + w - 1), fill=dark)
    elif name == "line_thick":
        t = max(3, _px(3, k))
        d.rectangle((x0, y - t // 2, x1, y - t // 2 + t - 1), fill=dark)
    else:
        gap = max(3, _px(3, k))
        d.rectangle((x0, y - gap // 2, x1, y - gap // 2 + w - 1), fill=dark)
        d.rectangle((x0, y - gap // 2 + gap, x1, y - gap // 2 + gap + w - 1), fill=dark)
    return im


def _connect(name, size, disabled):
    """始点のセル（塗った四角）から、カギ線で終点へ向かう矢印。"""
    k, im, d = _canvas(size)
    dark = theme.DISABLED_TEXT if disabled else theme.TEXT
    tint = theme.ICON_TINT_DISABLED if disabled else theme.ICON_TINT
    w = max(1, _px(1, k))
    p = lambda *v: tuple(_px(c, k) for c in v)
    d.rectangle(p(1, 1, 6, 5), fill=tint, outline=dark, width=w)
    a = max(2, _px(3, k))           # 矢じりの大きさ
    if name == "connect_right":
        pts = [p(6, 3), p(9, 3), p(9, 12), p(14, 12)]
        tip = p(15, 12)
        head = [tip, (tip[0] - a, tip[1] - a), (tip[0] - a, tip[1] + a)]
    else:
        pts = [p(3, 5), p(3, 8), p(12, 8), p(12, 14)]
        tip = p(12, 15)
        head = [tip, (tip[0] - a, tip[1] - a), (tip[0] + a, tip[1] - a)]
    d.line(pts, fill=dark, width=w)
    d.polygon(head, fill=dark)
    return im


def _diagonal(name, size, disabled):
    """斜線のアイコン：罫線のアイコンと同じ、点線の枠（線のない辺）の中に、斜線を濃く描く。"""
    downs, ups = DIAGONAL_SHAPES[name]
    k, im, d = _canvas(size)
    dark = theme.DISABLED_TEXT if disabled else theme.TEXT
    faint = FAINT_DISABLED if disabled else FAINT
    w = max(1, _px(1, k))
    lo, hi = _px(2, k), _px(13, k)
    for x0, y0, x1, y1 in ((lo, lo, hi, lo), (lo, hi, hi, hi), (lo, lo, lo, hi), (hi, lo, hi, hi)):
        _dotted(d, x0, y0, x1, y1, faint, w)
    if downs:
        d.line([(lo, lo), (hi, hi)], fill=dark, width=w)
    if ups:
        d.line([(lo, hi), (hi, lo)], fill=dark, width=w)
    return im


def _valign(name, size, disabled):
    """上下の配置のアイコン：セルの上と下の辺（薄い線）の間に、字の行を表す2本の濃い線を、上・中央・下に置く。"""
    k, im, d = _canvas(size)
    dark = theme.DISABLED_TEXT if disabled else theme.TEXT
    faint = FAINT_DISABLED if disabled else FAINT
    w = max(1, _px(1, k))
    for y in (1, 14):
        d.rectangle((_px(1, k), _px(y, k), _px(14, k) + w - 1, _px(y, k) + w - 1), fill=faint)
    for y, x0, x1 in ((VALIGN_SHAPES[name], 3, 12), (VALIGN_SHAPES[name] + 3, 5, 10)):
        d.rectangle((_px(x0, k), _px(y, k), _px(x1, k) + w - 1, _px(y, k) + w - 1), fill=dark)
    return im


def image(name, size, disabled=False):
    """アイコンの Pillow の画像（線の種類の見本は、幅が高さの2倍）。名前がなければ None。"""
    if name in DIAGONAL_SHAPES:
        return _diagonal(name, size, disabled)
    if name in BORDER_SHAPES:
        return _border(name, size, disabled)
    if name in LINE_SHAPES:
        return _line(name, size, disabled)
    if name in VALIGN_SHAPES:
        return _valign(name, size, disabled)
    if name in CONNECT_SHAPES:
        return _connect(name, size, disabled)
    return None


def png(name, size, disabled=False):
    im = image(name, size, disabled)
    if im is None:
        return None
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()
