"""構文ファイル（記号入り）と PDF（実名入り）を突き合わせて、記号と元の語の対応表を作り直す（VA Document の recover.py と
同じ考え方。対応表はメモリの中だけに持ち、どのファイルにも書かない）。

・PDF の字（pdfplumber）を、セルの番地の印（MCID。pdfwriter が付ける）で、セルごとに分ける。ヘッダー・表題・フッターは、
  印がないので位置で分ける（ヘッダーは上の余白、表題は本文の上の端の1行、フッターは下の余白の字。ページ番号は、ページの
  最後に描いているので、下の余白の字の終わりから除く）。
・セルごとに、構文ファイルの字（記号を除いた字）の記号の所を「何かの字」とした型を作り、PDF の字と比べて、記号の元の語を求める。
・複数ページで繰り返した見出しの字（PDF の中で Artifact の印がある字。pdfwriter）は、数えない。
・構文ファイルを PDF の後に直したセルは、型が合わないので飛ばす。求まらない記号は、画面で利用者に尋ねる。
"""
import re
from collections import Counter

from . import marks
from .sheet import AREAS
from ..doctypes import PAGE_NUMBER_NONE, page_number_text
from .layout import AREA_FONT_SIZE, layout_sheet
from .pdfwriter import MCID_COLS
from .textlayout import LINE_GAP
from ..recover import Recovery
from ..pseudonym import TOKEN_RE, normalize_token, tokens_in


def _pattern(text):
    """記号入りの字から、記号を「何かの字」にした型と、型の中の記号の順の並びを作る。"""
    parts, tokens, pos, seen = [], [], 0, {}
    for m in TOKEN_RE.finditer(text):
        parts.append(re.escape(text[pos:m.start()]))
        tok = normalize_token(m.group(0))
        if tok in seen:
            parts.append(f"(?P={seen[tok]})")
        else:
            name = f"t{len(seen)}"
            seen[tok] = name
            parts.append(f"(?P<{name}>.+?)")
            tokens.append((tok, name))
        pos = m.end()
    parts.append(re.escape(text[pos:]))
    return re.compile("".join(parts), re.S), tokens


def _sheet_texts(pdf_pages, layouts, settings, first_no, total):
    """1枚のシートの PDF のページ（ページ分けしたときは複数）の字を、セル・ヘッダー・表題・フッターに分けた {鍵: 字}。

    セルの字は、番地の印（MCID）で分ける（隣のページにはみ出した字は、ページの順につなぐ）。ヘッダー・表題・フッターは、
    最初のページのものを、位置で分ける。"""
    out = {}
    for k, (page, lay) in enumerate(zip(pdf_pages, layouts)):
        top, bottom = lay.margins[0], lay.page_h - lay.margins[1]
        title_bottom = top + (AREA_FONT_SIZE * LINE_GAP if lay.sheet.title else 0)
        areas = {}
        for ch in page.chars:
            if ch.get("tag") == "Artifact":         # 繰り返した見出し
                continue
            mcid = ch.get("mcid")
            if mcid is not None:
                key = divmod(mcid, MCID_COLS)
                out[key] = out.get(key, "") + ch["text"]
                continue
            cy = (ch["top"] + ch["bottom"]) / 2
            if cy < top:
                area = "header"
            elif cy > bottom:
                area = "footer"
            elif cy < title_bottom:
                area = "title"
            else:
                continue
            areas[area] = areas.get(area, "") + ch["text"]
        if settings.page_number != PAGE_NUMBER_NONE:
            # ページ番号（ページの最後に描いた字）を、余白の字の終わりから除く
            number = page_number_text(settings.page_number, first_no + k, total).replace(" ", "")
            for area in ("footer", "header"):
                text = areas.get(area, "")
                if text.replace(" ", "").endswith(number):
                    cut, kept = len(number), text
                    while cut and kept:
                        if kept[-1] != " ":
                            cut -= 1
                        kept = kept[:-1]
                    areas[area] = kept.rstrip()
                    break
        if k == 0:
            out.update(areas)
    return out


def recover_sheet(sheet, pdf_pages, settings, shown):
    """1枚のシートと、PDF のそのシートのページ（pdfplumber）を比べ、記号ごとに対応した語を求める（Recovery の votes と matches）。
    shown は (最初のページに印字した番号, 総数)。"""
    layouts = layout_sheet(sheet, {}, settings)         # ページ分けは、字の中身によらない
    same = len(layouts) == len(pdf_pages)
    texts = _sheet_texts(pdf_pages, layouts, settings, *shown)
    pseudo = dict(sheet.cells)
    pseudo.update({key: getattr(sheet, key) for key, _ in AREAS if getattr(sheet, key)})
    votes = {}
    for key, text in pseudo.items():
        flat = marks.plain(text).replace("\n", "")
        real = texts.get(key, "")
        if not tokens_in(flat):
            same = same and _same(flat, real)
            continue
        pattern, tokens = _pattern(flat)
        m = pattern.fullmatch(real)
        if not m:
            m = pattern.fullmatch(real.replace(" ", "")) if " " not in flat else None
        if not m:
            same = False
            continue
        for tok, name in tokens:
            votes.setdefault(tok, Counter())[m.group(name)] += 1
    # 型に合ったセルの語は votes のとおりなので、違う語が対応していなければ、求めた語で戻すと PDF と同じになる
    return Recovery(votes=votes, matches=lambda found: same)


def _same(a, b):
    return a == b or a.replace(" ", "") == b.replace(" ", "")
