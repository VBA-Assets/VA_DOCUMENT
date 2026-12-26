"""すべてのシートの構文ファイルと PDF を突き合わせて、仮名化した語の対応表を作り直す（Ver500。設計書の3.4）。

PDF を、識別子のシートごとのページ数（pdffile.read_sheets）でシートに分け、テキストは recover.py、テーブルは table\\recover.py で、
記号ごとに対応した語を集め、1つの対応表にまとめる。対応表はメモリの中だけに持つ。構文ファイルのないシートを PDF から作り直すのも
ここ（rebuild_sheets）。
"""
from collections import Counter

from pypdf import PdfReader

from .cleanup import clean_lines
from .doctypes import TEXT_SHEET, doc_type_for
from .document import parse
from .pdffile import page_numbers, read_id, read_sheets
from .pdfmarkdown import convert_sheet
from .pdftext import open_pdf, page_chars
from .pseudonym import Dictionary, tokens_in
from .layout import TocContext, Typesetter, sheet_entry, toc_entries, toc_levels
from .recover import PdfMismatch, Recovery, Source, mark_tokens, recover
from .sheets import MAX_LEVEL, DocSheet, around, table_settings
from .table.rebuild import rebuild
from .table.recover import recover_sheet


def rebuild_document(doc_id, sheets, settings, pdf_path):
    """sheets（DocSheet のリスト。文書の順）と PDF から、(Dictionary, Recovery) を作る。

    PDF の識別子の文書ID が違えば PdfMismatch を出す。版が違っても突き合わせる（求まらない記号・違う語が対応した記号は
    Recovery に入るので、利用者に尋ねる。違う語が対応した記号は、対応表に入れない）。構文ファイルに出てくる記号の英字は、
    元の語が求まらなくても使ったものとして覚え、新しい語に同じ記号を振らない。シートの名前にだけある記号は、目次に名前が
    載っていれば元の語が求まる。求まらなければ、記号のまま残す（利用者に尋ねない）。"""
    pid = read_id(pdf_path)
    if pid is None or pid[0] != doc_id:
        raise PdfMismatch("この PDF は、構文ファイルと同じ文書のものではありません。")
    votes, results = {}, []
    with open_pdf(pdf_path) as pdf:
        placed = read_sheets(pdf_path) or [(1, TEXT_SHEET, len(pdf.pages))]
        same = sum(n for _, _, n in placed) == len(pdf.pages)
        pages, at = {}, 0
        for (number, kind, n), shown in zip(placed, page_numbers([n for _, _, n in placed], settings.page_continued)):
            pages[number, kind] = pdf.pages[at:at + n], shown
            at += n
        sources, entries = _read_texts(sheets, settings)
        for k, s in enumerate(sheets):
            own, shown = pages.get((s.number, s.kind), ([], (1, 0)))
            if s.kind == TEXT_SHEET:
                toc = TocContext(shown[0], *around(entries, k, toc_levels(sources[k].paras)))
                r = recover(sources[k], [page_chars(p, units=True) for p in own], settings.page_number, shown, toc)
            else:
                r = recover_sheet(s.table, own, table_settings(s, settings), shown)
            results.append(r)
            for tok, words in r.votes.items():
                votes.setdefault(tok, Counter()).update(words)
    d, r = Dictionary(), Recovery()
    in_bodies = dict.fromkeys(t for s in sheets for t in tokens_in(s.body()))
    for tok in in_bodies | dict.fromkeys(t for s in sheets for t in tokens_in(s.name)):
        d.note_used(tok)
        words = votes.get(tok)
        if not words:
            if tok in in_bodies:
                r.missing.append(tok)
            continue
        word = words.most_common(1)[0][0]
        r.found[tok] = word
        if len(words) > 1 or word in d.entries:         # 違う語が対応した・同じ語が2つの記号に対応した
            r.conflicts[tok] = dict(words)
        else:
            d.add_known(word, tok)
    r.exact = same and not r.missing and not r.conflicts and all(got.matches(r.found) for got in results)
    return d, r


class RebuildFailed(ValueError):
    """PDF からシートを作り直せなかった。"""


def rebuild_sheets(present, placed, settings, pdf_path, dictionary):
    """構文ファイルのないシートを、PDF のそのシートのページから作り直す（2026-12-14 班長決定。設計書の3.4）。

    present は {シート番号: 構文ファイルから読んだ DocSheet}、placed は PDF の識別子のシート（pdffile.read_sheets）。
    文書の順のすべてのシートと、作り直した [(DocSheet, 置けなかった線の数)] を返す。テキストは、構文ファイルのない PDF を開くときと
    同じ処理（pdfmarkdown.py）、テーブルは table\\rebuild.py で作る。仮名化した語（dictionary。ほかのシートから求めたもの）は、記号に
    戻す。"""
    dt = doc_type_for(settings.doc_type, settings.one_width)
    reader = PdfReader(str(pdf_path))
    used = {n for s in present.values() for n in s.image_numbers()}
    sheets, rebuilt, counters, at = [], [], [0] * 9, 0
    with open_pdf(pdf_path) as pdf:
        for (number, kind, n), shown in zip(placed, page_numbers([n for _, _, n in placed], settings.page_continued)):
            pages, at = pdf.pages[at:at + n], at + n
            if not settings.heading_continued:
                counters = [0] * 9
            sheet = present.get(number)
            if sheet is None:
                sheet, unplaced = DocSheet(number, kind), 0
                try:
                    if kind == TEXT_SHEET:
                        sheet.text = convert_sheet(pages, Typesetter(dt, settings.page_number), shown, counters, used)
                    else:
                        sheet.table, sheet.orientation, unplaced = rebuild(reader, pages, dt, settings.page_number, shown, used)
                except Exception as e:      # 思わぬ形の PDF：今の文書を消さずに知らせる（誤りの記録には型と場所を残す）
                    raise RebuildFailed(f"{len(sheets) + 1} 枚目のシートを、PDF から作り直せませんでした。もう一度開き、"
                                        "［あるシートだけを開く］を選んでください。") from e
                sheet.map_texts(dictionary.pseudonymize)
                rebuilt.append((sheet, unplaced))
            if kind == TEXT_SHEET:
                parse(sheet.text.split("\n"), dt, counters)         # 見出しの番号を、次のシートに続ける
            sheets.append(sheet)
    return sheets, rebuilt


def _read_texts(sheets, settings):
    """テキストのシートを段落に分け、(シートごとの recover.Source〔テーブルは None〕, シートごとの、目次に載せる名前と見出し) を返す。"""
    dt = doc_type_for(settings.doc_type, settings.one_width)
    marks, counters, sources, entries = {}, [0] * 9, [], []
    for s in sheets:
        source = None
        if s.kind == TEXT_SHEET:
            if not settings.heading_continued:
                counters = [0] * 9
            source = Source(clean_lines(s.text)[0], dt, counters, marks)     # PDF と同じく、整形してから比べる
        sources.append(source)
        heads = [e for _, e in toc_entries(source.paras, MAX_LEVEL)] if source is not None else []
        entries.append([sheet_entry(mark_tokens(s.name, marks)), *heads] if settings.toc_all else [])
    return sources, entries
