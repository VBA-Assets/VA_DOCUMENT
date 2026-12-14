"""文書のシート（Ver500。`検討_VA_Tableの統合_設計書.md`）：シートの並びと、シートごとに覚えておく組んだ結果。画面からは独立
させる。

・1つの文書は、テキスト（マークダウン）とテーブル（table.sheet.Sheet）のシートを、順番に並べたもの。1つの PDF になり、
  構文ファイルはシートごとに1つ作る。シート番号は、並べ替えても変えず、文書を閉じるまで使い回さない。
・中身とシートの名前は、記号（仮名化した語を置き換えたもの）で持つ。実名は、組むときに記号を元の語に戻して作る。
・組んだ結果は、シートごとに覚え、中身・設定などの変わったシートだけを組み直す（compose。処理を遅くしないため）。
・見出しの番号・ページ番号・目次をシートの間で続ける設定（オプションの「この文書の番号と目次」）も、compose で扱う。
"""
from .cleanup import clean_lines
from .doctypes import PORTRAIT, TEXT_SHEET, doc_type_for
from .document import image_numbers, parse
from .layout import TOC_MAX_PASSES, TocContext, Typesetter, sheet_entry, toc_entries, toc_levels
from .pdffile import page_numbers
from .pdfwriter import TextPart
from .table import marks, syntax
from .table.sheet import Sheet
from .table.layout import layout_sheet
from .table.pdfwriter import TablePart
from .textmap import LayoutMap
from .vamd import SheetInfo

DEFAULT_NAME = "シート"
MAX_LEVEL = 9                   # 見出しの段の上限


class DocSheet:
    """文書の1枚のシート。"""

    def __init__(self, number, kind=TEXT_SHEET, name="", text="", table=None, orientation=PORTRAIT):
        self.number, self.kind, self.name = number, kind, name
        self.text = text                        # テキストの中身（記号入り）
        self.table = table if table is not None or kind == TEXT_SHEET else Sheet()    # テーブルの中身（記号入り）
        self.orientation = orientation          # テーブルの用紙の向き（テキストは縦だけ）
        self.file = None                        # 構文ファイルの場所（決まった名前のときは None。Session.vamd_path_of）
        self.stamp = None                       # 最後に書いた・読んだ構文ファイルの中身の指紋（外での書き換えを見分ける）
        self.saved_body = None                  # 最後に保存した（開いた）ときの中身
        self.changed_version = 0                # 中身が最後に変わった版（AI の回答が古いかを見分ける）
        self.made = None                        # 組んだ結果（TextMade・TableMade）
        self.drawn = None                       # プレビューに描いた PDF（描いたときの状態, バイト列。Session.preview_pdfs）
        self.pages = 0                          # 最後に組んだときのページ数

    @classmethod
    def from_content(cls, content):
        """構文ファイルの中身（vamd.Content）から作る。(DocSheet, 読めなかった表の行) を返す。"""
        info = content.sheet
        sheet = cls(info.number, info.kind, info.name, orientation=info.orientation)
        if info.kind == TEXT_SHEET:
            sheet.text = content.body_text
            return sheet, []
        sheet.table, unknown = syntax.parse_sheet(content.body)
        return sheet, unknown

    def info(self, order, total):
        """区切りの行に書く、シートの項目。"""
        return SheetInfo(self.number, order, total, self.kind, self.name, self.orientation)

    def body(self):
        """構文ファイルに書く中身（記号入り）。"""
        return self.text if self.kind == TEXT_SHEET else "\n".join(syntax.sheet_lines(self.table))

    def note_saved(self, version):
        """版 version で保存した（開いた）ことを覚える。前の版から中身が変わっていれば、変わった版も改める。"""
        body = self.body()
        if body != self.saved_body:
            self.saved_body, self.changed_version = body, version

    def map_texts(self, func):
        """シートの字（と名前）を、すべて func(字) で置き換える（仮名化・解除・記号の変更）。"""
        self.name = func(self.name)
        if self.kind == TEXT_SHEET:
            self.text = func(self.text)
        else:
            self.table.map_texts(func)

    def image_numbers(self):
        """シートに置いた画像・図の番号を、出てくる順に（同じ番号も重ねて）返す。"""
        if self.kind == TEXT_SHEET:
            return image_numbers(self.text.split("\n"))
        return [d[4] for d in self.table.images]

    def count(self, pattern):
        """中身にある、探す字 pattern（re の形）の数。テーブルでは、セルの字だけを数える。"""
        texts = [self.text] if self.kind == TEXT_SHEET else self.table.cells.values()
        return sum(len(pattern.findall(t)) for t in texts)

    def has_content(self):
        if self.kind == TEXT_SHEET:
            return bool(self.text.strip())
        return self.table != Sheet()


def new_name(sheets, order=None):
    """シートの名前の、はじめの値（「シート1」…。ほかのシートと重ならないもの）。order は文書の何枚目か（省けば、最後に足すシート）。"""
    names, n = {s.name for s in sheets}, order or len(sheets) + 1
    while f"{DEFAULT_NAME}{n}" in names:
        n += 1
    return f"{DEFAULT_NAME}{n}"


# ---------- 組む ----------

class TextMade:
    """テキストのシートを組んだ結果。作ったときは段落に分けただけで、arrange で行に組む。"""

    def __init__(self, key, real, dt, page_number, sizes, start):
        self.key, self.real = key, real
        self.cleaned, self.origins, _ = clean_lines(real)
        self.ts = Typesetter(dt, page_number)
        self.ts.image_sizes = dict(sizes)
        self.start, self.counters = tuple(start), list(start)   # 見出しの番号の数えの、始まりと終わりの値（次のシートに続ける）
        self.paras = parse(self.cleaned, dt, self.counters)
        self.toc_levels = toc_levels(self.paras)                # 目次が載せる段（目次がなければ 0）
        self.toc = None                         # 行に組んだときの TocContext
        self.guess = TocContext()               # はじめに組むときの TocContext（_read_text）

    def arrange(self, toc):
        """行に組む。目次に載せるもの（toc。TocContext）が前と同じなら、何もしないで偽を返す。"""
        if toc == self.toc:
            return False
        self.toc = toc
        self.lines = self.ts.layout(self.paras, toc)
        self.map = LayoutMap(self.ts, self.lines, self.paras, self.cleaned, self.origins)   # エディターの位置との対応（連動）
        self.marked = ()                        # 地の色の印を付けたときの、仮名化した語
        self.pages = TextPart(self.ts, self.lines).count
        return True

    def state(self):
        """作った後に変わるもの（行に組んだときの目次と、地の色を付けた語）。描き直すかを見分けるために使う。"""
        return self.toc, self.marked

    def toc_entries(self, first):
        """このシートの見出し（TocEntry）。ページは、最初のページに first と印字したときの番号。"""
        return [e._replace(page=first + self.ts.para_page(pi) - 1) for pi, e in toc_entries(self.paras, MAX_LEVEL)]

    def mark_pseudonyms(self, dictionary):
        """組んだ字のうち、仮名化した語の字に印を付ける（プレビューで、どこが仮名化されているかを示すため）。"""
        words = tuple(dictionary.entries)
        if words == self.marked:
            return
        self.marked, marked = words, set()
        for n, line in enumerate(self.real.split("\n")):
            for a, b, _ in dictionary.spans(line):
                marked.update((n, c) for c in range(a, b))
        for ln in self.lines:
            for g in ln.glyphs:
                g.pseudonym = self.map.glyph_source(ln, g) in marked
        for piece in self.ts.tables:
            for g in piece.glyphs:
                g.pseudonym = self.map.cell_glyph_source(piece, g) in marked


class TableMade:
    """テーブルのシートを組んだ結果。"""

    def __init__(self, key, sheet, texts, settings, spans, index):
        self.key, self.settings = key, settings
        self.layouts = layout_sheet(sheet, texts, settings, pseudonym_spans=spans, sheet_index=index)
        self.pages = len(self.layouts)

    def state(self):
        return None                             # 作った後に変わるものはない


def compose(sheets, settings, dictionary, images, highlight=False):
    """すべてのシートを組み、PDF に描く部分（pdfwriter.TextPart・table.pdfwriter.TablePart）を、シートの順に返す。組んだ結果は
    シートごとに覚えておき（DocSheet.made）、変わったシートだけを組み直す。highlight が真なら、仮名化した語の字に印を付ける
    （プレビュー）。"""
    counters, parts = [0] * 9, []
    for k, s in enumerate(sheets):
        if s.kind == TEXT_SHEET:
            counters = _read_text(s, settings, dictionary, images, counters if settings.heading_continued else [0] * 9)
        else:
            _compose_table(s, settings, dictionary, k, highlight)
    _arrange_texts(sheets, settings, [dictionary.restore(s.name)[0] for s in sheets])
    for s in sheets:
        if s.kind == TEXT_SHEET:
            if highlight:
                s.made.mark_pseudonyms(dictionary)
            parts.append(TextPart(s.made.ts, s.made.lines, settings.page_number, settings.line_numbers))
        else:
            parts.append(TablePart(s.made.layouts, s.made.settings))
    return parts


def around(entries, k, levels):
    """k 番目のシートの目次（levels 段目まで）に載せる、前のシートの名前と見出し、後ろのシートの名前と見出し（目次のあるシートの
    名前は載せない）。entries は、シートごとの、名前と見出し（TocEntry）のリスト。"""
    def pick(part):
        return tuple(e for found in part for e in found if e.level <= levels)
    return pick(entries[:k]), pick(entries[k + 1:])


def _arrange_texts(sheets, settings, names):
    """テキストのシートを行に組む（names はシートの名前。実名）。目次には、ほかのシートの名前・見出しとページも要るので、目次のあるシートは後から組む。目次の長さで
    後ろのシートのページ番号が変わるので、変わらなくなるまで組み直す。"""
    with_toc = []
    for k, s in enumerate(sheets):
        if s.kind == TEXT_SHEET:
            if s.made.toc_levels:
                with_toc.append(k)
            if s.made.toc is None:
                s.made.arrange(s.made.guess)
    for _ in range(TOC_MAX_PASSES if with_toc else 0):
        firsts = [first for first, _ in page_numbers([s.made.pages for s in sheets], settings.page_continued)]
        entries = [[sheet_entry(name, first), *(s.made.toc_entries(first) if s.kind == TEXT_SHEET else ())]
                   if settings.toc_all else [] for s, name, first in zip(sheets, names, firsts)]
        changed = [sheets[k].made.arrange(TocContext(firsts[k], *around(entries, k, sheets[k].made.toc_levels)))
                   for k in with_toc]
        if not any(changed):
            break


def _read_text(s, settings, dictionary, images, start):
    """テキストのシートの文章を、変わっていれば段落に分け（s.made）、見出しの番号の数えの終わりの値を返す。"""
    real = dictionary.restore(s.text)[0]
    sizes = tuple((n, images[n].size) for n in sorted(set(s.image_numbers())) if n in images)
    key = (real, settings.doc_type, settings.one_width, settings.page_number, sizes, tuple(start))
    if s.made is None or s.made.key != key:
        old = s.made
        s.made = TextMade(key, real, doc_type_for(settings.doc_type, settings.one_width), settings.page_number, sizes,
                          start)
        # 目次は、前に組んだときのほかのシートの見出しで、まず組む（字を打つたびに2回組まないように）
        if old is not None and old.toc is not None and s.made.toc_levels:
            s.made.guess = old.toc
    return s.made.counters


def table_settings(sheet, settings):
    """テーブルの部品に渡す設定（文書の種類・ページ番号と、そのシートの向き）。"""
    return syntax.Settings(settings.doc_type, settings.page_number, sheet.orientation)


def _compose_table(s, settings, dictionary, index, highlight):
    highlight = highlight and bool(dictionary.entries)
    key = (id(s.table), s.body(), tuple((e.word, e.token) for e in dictionary.entries.values()), settings.doc_type,
           settings.page_number, s.orientation, index, highlight)
    if s.made is None or s.made.key != key:
        texts = s.table.real_texts(dictionary)
        spans = {at: [(a, b) for a, b, _ in dictionary.spans(marks.plain(t))] for at, t in texts.items()} \
            if highlight else None
        s.made = TableMade(key, s.table, texts, table_settings(s, settings), spans, index)
