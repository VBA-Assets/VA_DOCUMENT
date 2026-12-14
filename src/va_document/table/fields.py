"""リボンの欄の数の読み書き（列の幅・行の高さ・字の大きさ・ページ数）。"""


def format_number(v):
    """字の大きさ・長さの表し方（10.5 → "10.5"、9.0 → "9"）。"""
    return f"{v:.1f}".rstrip("0").rstrip(".")


def parse_number(text, unit):
    """欄に入れた数（全角の数字、後ろの単位〔mm・pt〕も受ける）。数でなければ None。"""
    text = text.strip().translate(str.maketrans("０１２３４５６７８９．ｍｐｔ", "0123456789.mpt"))
    text = text[:-len(unit)].strip() if text.lower().endswith(unit) else text
    try:
        return float(text)
    except ValueError:
        return None
