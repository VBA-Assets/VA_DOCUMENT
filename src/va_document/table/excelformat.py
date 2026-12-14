"""Excel の表示形式（日付・金額・桁区切りなど）に従って、値を字にする（Excel の取り込み。excelfile.py。2026-11-29 班長指示）。

・Excel のファイルに入っているのは値と表示形式で、画面に出る字は入っていないので、ここで字にする。日本語版の Excel の
  表示に合わせる（番号だけの日付の形式・¥ の通貨・和暦・曜日）。
・作れない形式（指数・分数・条件の付いた形式など）は、標準の形にして、呼ぶ側に知らせる（Excel と違う字になったセルを、
  利用者が確かめられるようにするため）。
"""
import datetime
import re
from decimal import ROUND_HALF_UP, Decimal

from openpyxl.utils.datetime import from_excel

GENERAL = "General"
# 番号だけで指定する表示形式（ファイルに形式の字がない）のうち、日本語版の Excel と openpyxl の解釈が違うもの
_DATE_YMD = "yyyy/m/d"
JA_FORMATS = {
    5: '"¥"#,##0;"¥"\\-#,##0', 6: '"¥"#,##0;[Red]"¥"\\-#,##0', 7: '"¥"#,##0.00;"¥"\\-#,##0.00',
    8: '"¥"#,##0.00;[Red]"¥"\\-#,##0.00', 14: _DATE_YMD, 22: "yyyy/m/d h:mm",
    27: "ge.m.d", 28: 'ggge"年"m"月"d"日"', 29: 'ggge"年"m"月"d"日"', 30: "m/d/yy", 31: 'yyyy"年"m"月"d"日"',
    32: 'h"時"mm"分"', 33: 'h"時"mm"分"ss"秒"', 34: 'yyyy"年"m"月"', 35: 'm"月"d"日"', 36: "ge.m.d",
    42: '_("¥"* #,##0_);_("¥"* \\(#,##0\\);_("¥"* "-"_);_(@_)',
    44: '_("¥"* #,##0.00_);_("¥"* \\(#,##0.00\\);_("¥"* "-"??_);_(@_)',
    50: "ge.m.d", 51: 'ggge"年"m"月"d"日"', 52: 'yyyy"年"m"月"', 53: 'm"月"d"日"', 54: 'ggge"年"m"月"d"日"',
    55: 'yyyy"年"m"月"', 56: 'm"月"d"日"', 57: "ge.m.d", 58: 'ggge"年"m"月"d"日"',
}
# 和暦：(始まりの日, 1字, 漢字1字, 漢字)
ERAS = ((datetime.date(2019, 5, 1), "R", "令", "令和"), (datetime.date(1989, 1, 8), "H", "平", "平成"),
        (datetime.date(1926, 12, 25), "S", "昭", "昭和"), (datetime.date(1912, 7, 30), "T", "大", "大正"),
        (datetime.date(1868, 9, 8), "M", "明", "明治"))
WEEKDAYS = "月火水木金土日"
WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December")


class Unsupported(ValueError):
    """作れない表示形式。"""


def _sections(fmt):
    """表示形式を、区切り（;）ごとの部分の並びにする。部分は [(種類, 字)]。種類は lit（そのまま出す字）・code（形式の記号）・
    elapsed（[h] などの経過時間）・cond（条件）。"""
    sections, tokens, i = [], [], 0
    while i < len(fmt):
        ch = fmt[i]
        if ch == '"':
            end = fmt.find('"', i + 1)
            end = len(fmt) if end < 0 else end
            tokens.append(("lit", fmt[i + 1:end]))
            i = end
        elif ch == "\\":
            tokens.append(("lit", fmt[i + 1:i + 2]))
            i += 1
        elif ch == "_":                     # 次の字の幅の空き（画面では空白1字にする。両端の空白は後で除く）
            tokens.append(("lit", " "))
            i += 1
        elif ch == "*":                     # 幅いっぱいまで次の字を繰り返す（字にしない）
            i += 1
        elif ch == "[":
            end = fmt.find("]", i + 1)
            end = len(fmt) if end < 0 else end
            inner = fmt[i + 1:end]
            if inner.startswith("$"):       # 通貨の記号（[$¥-411]）・地域（[$-411]）
                tokens.append(("lit", inner[1:].split("-")[0]))
            elif inner.lower() in ("h", "hh", "m", "mm", "s", "ss"):
                tokens.append(("elapsed", inner.lower()))
            elif inner[:1] in "<>=":
                tokens.append(("cond", inner))
            i = end                         # 色の指定は無視する
        elif ch == ";":
            sections.append(tokens)
            tokens = []
        else:
            tokens.append(("code", ch))
        i += 1
    sections.append(tokens)
    return sections


def _codes(tokens):
    return "".join(t for kind, t in tokens if kind == "code")


def is_date_format(fmt):
    """日付・時刻の表示形式か。"""
    if not fmt or fmt == GENERAL or fmt == "@":
        return False
    tokens = _sections(fmt)[0]
    if any(kind == "elapsed" for kind, _ in tokens):
        return True
    codes = _codes(tokens).replace("General", "")
    if re.search(r"[0#]", codes) and not re.search(r"[ymdhs]", codes, re.I):
        return False
    return bool(re.search(r"[ymdhsg]|(?<![0#.])e(?![+-])|aaa", codes, re.I))


def general(value):
    """標準の表示形式の数。"""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if value == int(value) and abs(value) < 1e11:
        return str(int(value))
    return f"{value:.10g}".replace("e", "E")


def _number(value, tokens):
    """数を、数の表示形式の1つの部分（tokens）で字にする。value は符号を除いた数。"""
    codes = _codes(tokens)
    if "General" in codes:
        out = "".join(t for kind, t in tokens if kind == "lit")
        rest = codes.replace("General", "")
        if rest.strip():
            raise Unsupported(codes)
        before = []
        for kind, t in tokens:
            if kind == "code":
                break
            before.append(t)
        head = "".join(before)
        return head + general(value) + out[len(head):]
    if "E+" in codes.upper() or "E-" in codes.upper() or "/" in codes and re.search(r"[0#?]", codes):
        raise Unsupported(codes)
    places = [i for i, (kind, t) in enumerate(tokens) if kind == "code" and t in "0#?"]
    if not places:
        return "".join(t for kind, t in tokens if not (kind == "code" and t in "@"))
    first, last = places[0], places[-1]
    # 最後の桁の記号の後ろの「,」は、1000 で割る指定
    scale_end = last + 1
    while scale_end < len(tokens) and tokens[scale_end] == ("code", ","):
        value = value / 1000
        scale_end += 1
    if first > 0 and tokens[first - 1] == ("code", "."):
        first -= 1
    head = "".join(t for _, t in tokens[:first] if t != "%")
    tail = "".join(t for _, t in tokens[scale_end:])
    percents = sum(1 for kind, t in tokens if kind == "code" and t == "%")
    head += "%" * sum(1 for kind, t in tokens[:first] if kind == "code" and t == "%")
    body = tokens[first:last + 1]
    value = value * 100 ** percents
    point = next((i for i, tk in enumerate(body) if tk == ("code", ".")), None)
    int_part, dec_part = (body, []) if point is None else (body[:point], body[point + 1:])
    decimals = sum(1 for kind, t in dec_part if kind == "code" and t in "0#?")
    rounded = Decimal(repr(float(value)) if isinstance(value, float) else str(value)).quantize(
        Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    digits, _, fraction = f"{rounded:f}".partition(".")
    digits = digits.lstrip("0")
    zeros = sum(1 for kind, t in int_part if t == "0")
    digits = digits.rjust(zeros, "0")
    grouped = any(tk == ("code", ",") for tk in int_part)
    slots = [tk for tk in int_part if tk != ("code", ",")]
    if any(kind == "lit" or t not in "0#?" for kind, t in slots):
        # 桁の間に字のある形式（郵便番号の 000-0000 など）：右の桁から順に入れる
        out, rest = [], digits
        for kind, t in reversed(slots):
            if kind == "code" and t in "0#?":
                if rest:
                    out.append(rest[-1])
                    rest = rest[:-1]
            else:
                out.append(t)
        integer = rest + "".join(reversed(out))
    elif grouped and digits:
        integer = ""
        while len(digits) > 3:
            integer = "," + digits[-3:] + integer
            digits = digits[:-3]
        integer = digits + integer
    else:
        integer = digits
    text = integer
    if point is not None:
        required = 0
        for i, (kind, t) in enumerate([tk for tk in dec_part if tk[1] in "0#?"]):
            if t == "0":
                required = i + 1
        fraction = (fraction or "").ljust(decimals, "0")
        fraction = fraction[:max(required, len(fraction.rstrip("0")))]
        text += "." + fraction
    return head + text + tail


def _era(day):
    for start, short, kanji1, kanji in ERAS:
        if day >= start:
            return day.year - start.year + 1, short, kanji1, kanji
    raise Unsupported("era")


def _date(value, tokens):
    """日付・時刻を、表示形式の1つの部分で字にする。value は datetime・time・timedelta。"""
    if isinstance(value, datetime.timedelta):
        total = int(round(value.total_seconds()))
        when = datetime.datetime(1900, 1, 1) + datetime.timedelta(seconds=total % 86400)
        elapsed = {"h": total // 3600, "m": total // 60, "s": total}
    else:
        if isinstance(value, datetime.time):
            when = datetime.datetime.combine(datetime.date(1899, 12, 31), value)
        elif isinstance(value, datetime.datetime):
            when = value
        else:
            when = datetime.datetime.combine(value, datetime.time())
        elapsed = None
    # 同じ字の続きをまとめる
    parts = []
    text = "".join(t if kind == "code" else "\0" for kind, t in tokens)
    i = n = 0
    while i < len(tokens):
        kind, t = tokens[i]
        if kind != "code":
            parts.append((kind, t))
            i += 1
            continue
        m = re.match(r"AM/PM|A/P", text[i:], re.I)
        if m:
            parts.append(("ampm", m.group(0)))
            i += len(m.group(0))
            continue
        ch = t.lower()
        n = 1
        if ch in "ymdhsgear":
            while i + n < len(tokens) and tokens[i + n][0] == "code" and tokens[i + n][1].lower() == ch:
                n += 1
            parts.append(("date", ch * n))
        else:
            parts.append(("lit", t))
        i += n
    twelve = any(kind == "ampm" for kind, _ in parts)
    out = []
    dates = [k for k, (kind, _) in enumerate(parts) if kind in ("date", "elapsed")]
    for k, (kind, t) in enumerate(parts):
        if kind == "lit":
            out.append(t)
            continue
        if kind == "ampm":
            am, pm = ("A", "P") if t.upper() == "A/P" else ("AM", "PM")
            out.append(am if when.hour < 12 else pm)
            continue
        if kind == "elapsed":
            if elapsed is None:
                raise Unsupported(t)
            out.append(str(elapsed[t[0]]).rjust(len(t), "0"))
            continue
        if kind != "date":
            raise Unsupported(t)
        ch, n = t[0], len(t)
        pos = dates.index(k)
        before = parts[dates[pos - 1]][1] if pos > 0 else ""
        after = parts[dates[pos + 1]][1] if pos + 1 < len(dates) else ""
        if ch == "m" and n <= 2 and (before.startswith("h") or after.startswith("s")):
            out.append(str(when.minute).rjust(n, "0"))
        elif ch == "y":
            out.append(f"{when.year % 100:02d}" if n <= 2 else str(when.year))
        elif ch == "m":
            name = MONTHS_EN[when.month - 1]
            out.append(str(when.month).rjust(n, "0") if n <= 2 else
                       name[:3] if n == 3 else name if n == 4 else name[:1])
        elif ch == "d":
            name = WEEKDAYS_EN[when.weekday()]
            out.append(str(when.day).rjust(n, "0") if n <= 2 else name[:3] if n == 3 else name)
        elif ch == "a":
            if n < 3:
                raise Unsupported(t)
            out.append(WEEKDAYS[when.weekday()] + ("曜日" if n >= 4 else ""))
        elif ch == "h":
            hour = (when.hour % 12 or 12) if twelve else when.hour
            out.append(str(hour).rjust(min(n, 2), "0"))
        elif ch == "s":
            out.append(str(when.second).rjust(min(n, 2), "0"))
        else:
            year, short, kanji1, kanji = _era(when.date())
            if ch == "g":
                out.append(short if n == 1 else kanji1 if n == 2 else kanji)
            elif ch == "e":
                out.append(str(year).rjust(min(n, 2), "0"))
            else:                                   # r（和暦の年）・rr（元号と年）
                out.append(f"{kanji}{year:02d}" if n >= 2 else f"{year:02d}")
    return "".join(out)


def display(value, fmt, epoch):
    """値 value を表示形式 fmt で字にする。(字, 作れたか) を返す。作れないときの字は、標準の形にする。
    epoch はブックの日付の起点（openpyxl の Workbook.epoch）。"""
    fmt = fmt or GENERAL
    if value is None:
        return "", True
    if isinstance(value, bool):
        return general(value), True
    if isinstance(value, str):
        sections = _sections(fmt)
        tokens = sections[3] if len(sections) > 3 else (sections[0] if "@" in _codes(sections[0]) else None)
        if tokens is None:
            return value, True
        return "".join(value if (kind, t) == ("code", "@") else t for kind, t in tokens if kind in ("lit", "code")).strip(), True
    try:
        if isinstance(value, (datetime.date, datetime.time, datetime.timedelta)):
            if fmt == GENERAL or not is_date_format(fmt):
                raise Unsupported(fmt)
            return _date(value, _sections(fmt)[0]).strip(), True
        if fmt == GENERAL or fmt == "@":
            return general(value), True
        if is_date_format(fmt):
            return _date(from_excel(value, epoch), _sections(fmt)[0]).strip(), True
        sections = _sections(fmt)
        if any(kind == "cond" for tokens in sections for kind, _ in tokens):
            raise Unsupported(fmt)
        sign, number = "", value
        if value < 0 and len(sections) > 1:
            tokens, number = sections[1], -value
        elif value == 0 and len(sections) > 2:
            tokens = sections[2]
        else:
            tokens = sections[0]
            if value < 0:
                sign, number = "-", -value
        text = _number(number, tokens).strip()
        if sign and not re.search(r"[1-9]", text):
            sign = ""                       # 丸めて 0 になる負の数
        return sign + text, True
    except (Unsupported, ArithmeticError, ValueError, OverflowError):
        if isinstance(value, datetime.datetime):
            day = f"{value.year}/{value.month}/{value.day}"
            return day if value.time() == datetime.time() else f"{day} {value.hour}:{value.minute:02d}", False
        if isinstance(value, (datetime.date, datetime.time, datetime.timedelta)):
            return str(value), False
        return general(value), False
