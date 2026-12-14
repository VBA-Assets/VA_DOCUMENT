"""語を比べるための形にそろえる（VA Case の common\\search.py の normalize を写したもの。VAサーチと同じ同一視）。
フィルタの「値を探す」に使う（2026-11-29 班長指示「VA Filing と揃える」）。直すときは、VA Case と違いがないかを確かめる。

1. 異字体を同一視する（IVS を除き、置換表で代表の字にする。高⇔髙・斉⇔齋⇔斎など）
2. 全角/半角・大文字/小文字を同一視する
3. ひらがな/カタカナを同一視する
4. 濁点・半濁点の有無を同一視する（が⇔か、ぱ⇔は）
5. 小書き文字を同一視する（っ⇔つ、ゃ⇔や）
6. 長音（ー）とハイフンを除く（サーバ⇔サーバー）
"""
import re
import unicodedata

# 異字体の置換表（キー → 代表の字）
VARIANTS = {
    "亞": "亜", "醫": "医", "榮": "栄", "惠": "恵",
    "會": "会", "學": "学", "國": "国", "劍": "剣", "廣": "広", "舊": "旧", "\U00020BB7": "吉",
    "齋": "斉", "齊": "斉", "斎": "斉", "櫻": "桜", "澤": "沢", "嶋": "島", "嶌": "島", "壽": "寿", "眞": "真",
    "穰": "穣",
    "髙": "高", "瀧": "滝", "鐵": "鉄", "德": "徳", "冨": "富", "豐": "豊",
    "濱": "浜", "濵": "浜", "邉": "辺", "邊": "辺", "檜": "桧", "渕": "淵",
    "萬": "万", "峯": "峰", "楳": "梅",
    "藪": "薮",
    "龍": "竜", "禮": "礼",
    "﨑": "崎", "區": "区",
}
_VARIANT_TABLE = str.maketrans(VARIANTS)

# 異体字セレクタ（IVS：U+E0100〜E01EF、SVS：U+FE00〜FE0F）
_SELECTORS = re.compile("[\U000E0100-\U000E01EF︀-️]")

_SMALL = str.maketrans("ァィゥェォッャュョヮヵヶ", "アイウエオツヤユヨワカケ")
_CHOON = str.maketrans("", "", "ー-‐‑‒–—―－ｰ−")
_DAKUTEN = {"゙", "゚"}


def _to_katakana(s):
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in s)


def normalize(text):
    """比べるための形にする。"""
    s = _SELECTORS.sub("", text)
    s = s.translate(_VARIANT_TABLE)
    s = unicodedata.normalize("NFKC", s)   # 全角/半角（英数字・カナ）と、互換用の漢字（塚・隆など）を揃える
    s = _to_katakana(s)
    s = "".join(c for c in unicodedata.normalize("NFD", s) if c not in _DAKUTEN)
    s = unicodedata.normalize("NFC", s)
    s = s.translate(_SMALL)
    s = s.translate(_CHOON)
    return s.casefold()
