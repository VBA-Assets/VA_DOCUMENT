"""文書を開く処理（仕様.md の9.2。session.Session の部品。mixin）：構文ファイル・PDF・テンプレート・Word の文書・テキスト・CSV・Excel。
"""
from dataclasses import dataclass, field
from pathlib import Path

from . import editing, template, vamd
from .doctypes import LANDSCAPE, PORTRAIT, TABLE_SHEET, TEXT_SHEET
from .docxmarkdown import DocxError
from .docxmarkdown import convert as docx_to_markdown
from .docxmarkdown import notices as docx_notices
from .files import stamp
from .pdffile import page_count, read_id, read_images, read_sheets
from .pdfmarkdown import convert as pdf_to_markdown
from .pdftext import plain_text as pdf_plain_text
from .pseudonym import Dictionary, tokens_in
from .recover import Recovery
from .reopen import rebuild_document, rebuild_sheets
from .sheets import DocSheet, new_name
from .table import fit, tablefile

EDIT, VIEW, TAKE = "edit", "view", "take"       # 文書の開き方（open_vamd の access）
REBUILD, SKIP = "rebuild", "skip"               # 構文ファイルのないシートの扱い（open_vamd の lost）：PDF から作り直す・開かない


@dataclass
class OpenResult:
    text: str                                   # 入力欄に入れる文章（求まらない記号は記号のまま）
    recovery: Recovery = None                   # 構文ファイルから開いたときの突き合わせの結果
    messages: list = field(default_factory=list)  # 利用者に知らせること
    error: Exception = None                     # PDF の見出し・配置を読み取れなかったときの誤り（誤りの記録に残す）
    note: str = ""                              # 開いた後に、状態の欄に添える知らせ

    @property
    def unresolved(self):
        """利用者に元の語を尋ねる記号（求まらない記号と、違う語が対応した記号）。"""
        if self.recovery is None:
            return []
        return list(self.recovery.missing) + [t for t in self.recovery.conflicts if t not in self.recovery.missing]


class OtherFileMissing(FileNotFoundError):
    """読み込む文書の相手のファイル（PDF なら構文ファイル、構文ファイルなら PDF）が見つからない。kind は見つからない
    ほう（"vamd"・"pdf"）、found はもう一方のパス。"""

    def __init__(self, kind, found):
        super().__init__(kind)
        self.kind, self.found = kind, found


class SheetsMissing(Exception):
    """同じ文書の、一部のシートの構文ファイルが見つからない（画面で、どうするかを尋ねる。2026-12-14 班長決定。設計書の3.4）。
    names は見つからないシートの呼び名、total は文書のシートの数、can_rebuild は PDF から作り直せるか。"""

    def __init__(self, names, total, can_rebuild):
        super().__init__("、".join(names))
        self.names, self.total, self.can_rebuild = names, total, can_rebuild


@dataclass
class Collected:
    """集めた構文ファイル（_collect）。"""
    doc_id: str
    settings: vamd.Settings     # 選んだファイルの設定
    version: int                # いちばん新しい版
    sheets: list = field(default_factory=list)      # DocSheet（文書の順）
    current: int = 0            # 選んだファイルのシート
    unknown: list = field(default_factory=list)     # 読めなかった表の行
    versions: set = field(default_factory=set)
    orders: list = field(default_factory=list)      # 見つかったシートの、文書の何枚目か
    total: int = 1              # 文書のシートの数

    def lost(self, placed):
        """見つからないシートの呼び名。placed は PDF の識別子のシート（pdffile.read_sheets）で、あればファイルの名前も添える。"""
        out = []
        for order in sorted(set(range(1, self.total + 1)) - set(self.orders)):
            name = f"（{vamd.file_name(self.doc_id, placed[order - 1][0])}）" if placed and len(placed) == self.total else ""
            out.append(f"{order} 枚目{name}")
        return out

    def matches(self, placed, pages):
        """PDF（シートの並び placed、ページの数 pages）が、集めたシートと同じ並びか（見つからないシートのページが分かるか）。"""
        return (bool(placed) and len(placed) == self.total and sum(n for _, _, n in placed) == pages
                and all(placed[k - 1][:2] == (s.number, s.kind) for k, s in zip(self.orders, self.sheets)))


def _unknown_words(sheets):
    """PDF なしで開くときの (Dictionary, Recovery)。中身の記号は、すべて利用者に尋ねる。"""
    d, r = Dictionary(), Recovery()
    r.missing = list(dict.fromkeys(t for s in sheets for t in tokens_in(s.body())))
    for tok in r.missing + [t for s in sheets for t in tokens_in(s.name)]:
        d.note_used(tok)
    return d, r


class NoTextInPdf(ValueError):
    """PDF に字の層がない（OCR していないスキャンなど）。"""


class NoTextInDocx(ValueError):
    """Word の文書に、取り込める字がない。"""


class OpeningMixin:
    def find_vamd(self, doc_id):
        """構文ファイルのフォルダから、文書ID の構文ファイル（<文書ID>.vamd。なければ、ほかのシートの <文書ID>-2.vamd など）を
        探す（なければ None）。PDF から開くとき・PDF から仮名化した語を読み込むときに使う（find_pdf と対）。"""
        folder = Path(self.cfg.vamd_folder)
        candidate = folder / vamd.file_name(doc_id)
        return candidate if candidate.exists() else next(iter(sorted(folder.glob(f"{doc_id}-*{vamd.EXTENSION}"))), None)

    def find_pdf(self, doc_id):
        """これまでに PDF を保存したフォルダから、文書ID の合う PDF を探す（版がいちばん新しいもの）。"""
        best = None
        for folder in self.cfg.pdf_folders:
            try:
                candidates = list(Path(folder).glob("*.pdf"))
            except OSError:
                continue
            for p in candidates:
                try:
                    pid = read_id(str(p))
                except Exception:
                    continue
                if pid and pid[0] == doc_id and (best is None or pid[1] > best[1]):
                    best = (p, pid[1])
        return best[0] if best else None

    def _collect(self, path):
        """構文ファイル path と同じフォルダにある、同じ文書のすべてのシートの構文ファイルを集める（Collected）。"""
        path = Path(path)
        chosen = vamd.read_file(path)
        found = {chosen.sheet.number: (chosen, path)}
        for p in sorted(path.parent.glob(f"{chosen.doc_id}*{vamd.EXTENSION}")):
            try:
                content = vamd.read_file(p)
            except (OSError, ValueError):       # 区切りの行のないファイルなど
                continue
            if content.doc_id == chosen.doc_id:
                found.setdefault(content.sheet.number, (content, p))
        # 版の新しいものから、順の重ならないものを採る（削除したシートのファイルが残っていても、文書に戻さないように）
        kept = {}
        for content, p in sorted(found.values(), key=lambda f: (f[0] is not chosen, -f[0].version, f[0].sheet.number)):
            kept.setdefault(content.sheet.order, (content, p))
        got = Collected(chosen.doc_id, chosen.settings or vamd.Settings(), max(c.version for c, _ in kept.values()))
        for order in sorted(kept):
            content, p = kept[order]
            s, unknown = DocSheet.from_content(content)
            s.stamp = stamp(p)
            s.file = None if p.name == vamd.file_name(chosen.doc_id, s.number) else p
            got.sheets.append(s)
            got.unknown += unknown
            got.versions.add(content.version)
            if content is chosen:
                got.current = len(got.sheets) - 1
        got.orders = sorted(kept)
        got.total = max((c for c, _ in kept.values()), key=lambda c: c.version).sheet.total
        return got

    def open_vamd(self, path, pdf_path=None, access=EDIT, lost=None):
        """構文ファイルを開く（同じ文書の、ほかのシートの構文ファイルも合わせて開く）。pdf_path が None なら探し、False なら
        PDF なしで開く（記号は利用者に尋ねる）。access は、編集する（EDIT。ほかで編集中なら editing.InUse を出す）・閲覧だけ
        （VIEW）・ほかの編集中の印を外して編集する（TAKE）。lost は、構文ファイルのないシートの扱い（None なら SheetsMissing を
        出す。PDF から作り直す〔REBUILD〕・あるシートだけを開く〔SKIP〕）。

        PDF が見つからないときは FileNotFoundError を出す（画面で利用者に PDF を選んでもらう）。
        """
        got = self._collect(path)
        if pdf_path is None:
            pdf_path = self.find_pdf(got.doc_id)
            if pdf_path is None:
                raise FileNotFoundError(got.doc_id)
        messages, placed, pdf_version = [], None, 0
        if pdf_path:
            d, r = rebuild_document(got.doc_id, got.sheets, got.settings, str(pdf_path))
            pdf_version, placed = read_id(str(pdf_path))[1], read_sheets(str(pdf_path))
        else:
            d, r = _unknown_words(got.sheets)
        same_version = got.versions == {pdf_version}
        missing = got.lost(placed)
        if missing and lost is None:
            raise SheetsMissing(missing, got.total, got.matches(placed, page_count(pdf_path) if pdf_path else 0))
        sheets, chosen, rebuilt = got.sheets, got.sheets[got.current], []
        if missing and lost == REBUILD:
            sheets, rebuilt = rebuild_sheets({s.number: s for s in got.sheets}, placed, got.settings, pdf_path, d)
        elif missing:
            messages.append(f"次のシートは開いていません：{'、'.join(missing)}\n"
                            "このまま保存すると、これらのシートは PDF から消えます。")
        if pdf_path and not same_version:
            old = next(v for v in sorted(got.versions, reverse=True) if v != pdf_version)
            messages.append(f"構文ファイル（版 {old}）と書式付きファイル（PDF。版 {pdf_version}）の版が違います。"
                            "変わっていない部分から、記号の元の語を求めました。")
        elif pdf_path and not r.exact and not missing:
            messages.append("構文ファイルが、書式付きファイル（PDF）を保存した後に直されています。変わっていない部分から、記号の元の語を求めました。")
        if got.unknown:
            messages.append(f"テーブルの構文ファイルの、読めなかった行 {len(got.unknown)} 行を除きました"
                            f"（最初の行：{got.unknown[0][:40]}）。")
        mark = None if access == VIEW else editing.take(Path(path).parent, got.doc_id, force=access == TAKE)
        self.new()
        self.mark, self.read_only = mark, access == VIEW
        self.sheets, self.current = sheets, sheets.index(chosen)
        self._last_number = max([s.number for s in sheets] + [number for number, _, _ in placed or ()])
        for k, s in enumerate(sheets, start=1):
            s.name = s.name or new_name(sheets, k)
        if rebuilt:
            messages.append(self._rebuilt_message(rebuilt))
        unused = self._take_images(pdf_path) if pdf_path else []
        if unused and (rebuilt or not missing):
            messages.append("書式付きファイル（PDF）にある画像 " + "・".join(map(str, unused)) + " が、構文ファイルに"
                            "ありません（次に保存すると、PDF から消えます。残すときは、[IMAGE 番号] の行を書き戻して"
                            "ください）。")
        self.doc_id = got.doc_id
        self.version = max(got.version, pdf_version)
        for s in self.sheets:
            s.note_saved(self.version)      # 前にいつ変わったかは分からないので、今の版で変わったとみなす
        self.settings = got.settings
        self.dictionary = d
        self.pdf_path = Path(pdf_path) if pdf_path else None
        self.folder = Path(path).parent
        if self.read_only or pdf_path and r.exact and same_version and not missing and not got.unknown:
            self.saved = self._state()          # 閲覧だけのときは、利用者が変えたかだけを見る
        return OpenResult(self._shown_text(), r, messages, note="（閲覧だけ）" if self.read_only else "")

    def _take_images(self, pdf_path):
        """PDF の画像を取り込み、構文ファイルにない画像の番号を返す。画像は、PDF の番号の目印で、構文ファイルの画像の行と結び直す
        （行の順が変わっていても取り違えない）。"""
        self.images = read_images(str(pdf_path))
        self._last_image = max(self.images, default=0)
        return [n for n in sorted(self.images) if n not in self.image_numbers()]

    def _rebuilt_message(self, rebuilt):
        """PDF から作り直したシートについての知らせ。rebuilt は [(DocSheet, 置けなかった線の数)]。"""
        names = "、".join(f"「{s.name}」（{self.sheets.index(s) + 1} 枚目）" for s, _ in rebuilt)
        message = (f"次のシートを PDF から作り直しました：{names}\n\n"
                   "・仮名リストにない語は、実名のままです。AI に渡す前に、仮名化してください。\n"
                   "・書式が元と違うことがあります。PDF と見比べて、確かめてください。")
        if any(s.kind == TABLE_SHEET for s, _ in rebuilt):
            message += "テーブルは、罫線で囲んでいない欄と、家系図の線を確かめてください。"
        unplaced = sum(n for _, n in rebuilt)
        if unplaced:
            message += f"\n・テーブルの線のうち {unplaced} 本は、置けませんでした。"
        return message + "\n・シートの名前には、仮の名前を付けました。\n・保存すると、構文ファイルを作ります。"

    def _shown_text(self):
        """開いた後に、入力欄に入れる文章（テーブルのシートなら空）。"""
        return self.real_text() if self.sheet.kind == TEXT_SHEET else ""

    def resolve(self, answers):
        """利用者が答えた記号の元の語（{記号: 語}。空の語は記号のまま）を辞書に入れ、開いた文書の文章を返す。"""
        for tok, word in answers.items():
            word = word.strip()
            if word:
                self.dictionary.add_known(word, tok)
        self.pseudonymize_sheets()              # PDF から作り直したシートにある、答えてもらった語
        if self.read_only:
            self.saved = self._state()
        return self._shown_text()

    def open_pdf(self, path, vamd_path=None, access=EDIT, lost=None):
        """PDF を開く。VA Documentの PDF なら、構文ファイル（vamd_path。None なら探す）を開く（access・lost は open_vamd と同じ）。
        見つからなければ OtherFileMissing を出す（画面で、どうするかを尋ねる。2026-12-14 班長決定。設計書の5.6）。

        ほかのソフトで作った PDF と、新しい文書として開く VA Document の PDF（vamd_path が False）は、字の位置と番号から、
        見出し・配置・表などを戻したマークダウンにする（pdfmarkdown.py。VA疑似アウトラインの機能を取り込んだもの。2026-11-24 班長指示）。文書の種類・
        ページ番号・行番号の設定も、PDF に合わせる。新しい文書として開き、保存すると PDF と構文ファイルを作る（開いた
        PDF は書き換えない）。読み取りに失敗したときは、前の版と同じく、字だけを取り出す（失敗は OpenResult.error）。
        """
        pid = read_id(str(path))
        if pid and vamd_path is None:
            vamd_path = self.find_vamd(pid[0])
            if vamd_path is None:
                raise OtherFileMissing("vamd", Path(path))
        if pid and vamd_path:
            result = self.open_vamd(vamd_path, path, access, lost)
            self.current = 0                    # PDF を開いたときは、最初のシートから見せる
            result.text = self._shown_text()
            return result
        error = converted = None
        try:
            converted = pdf_to_markdown(path, self._default_settings())
            text = converted.text if converted is not None else ""
        except Exception as e:      # 読み取れない形の PDF でも、字だけは取り出せるように
            error = e
            text = pdf_plain_text(path)
        if not text.strip():
            # 字の層のない PDF（OCR していないスキャンなど）は、今の文書を消さずに知らせる（2026-10-24）
            raise NoTextInPdf("この PDF には、取り出せる字がありません（スキャンした画像だけで、OCR の字が入っていません）。\n"
                              "スキャンのソフトで OCR（ScanSnap なら「検索可能な PDF にする」）をしてから、もう一度開いてください。")
        self.new()
        msg = "新しい文書として開きました。" if pid else "VA Document で作った PDF ではありません。"
        if converted is None:
            return OpenResult(text, None, [msg + "文字だけを取り出しました（見出し・配置は戻していません）。"], error)
        self.settings = converted.settings
        msg += (f"字の位置と番号から、見出し・配置・表などを戻しました（文書の種類：{self.doc_type.label}）。\n"
                "元の PDF と見比べて、確かめてください。保存すると、PDF の保存先を尋ね、PDF と構文ファイルを作ります"
                "（開いた PDF は書き換えません）。")
        if converted.images:
            msg += "\nこの PDF の画像は取り込んでいません。要る画像は、［画像］で入れてください。"
        return OpenResult(text, None, [msg])

    def open_docx(self, path):
        """Word の文書（.docx）を開く（Ver420。2026-11-24 班長指示。docxmarkdown.py）。

        PDF を開くのと同じく、新しい文書として開く（文書の使い回しの機能は作らない。2026-11-24 班長決定）。段落・見出し・
        配置・表・改ページ・画像などを戻したマークダウンにし、文書の種類・ページ番号・行番号の設定も Word の文書に合わせる。
        画像は、付加情報を除いて作り直し、メモリにだけ持つ（保存すると PDF に入る）。取り込まなかったもの（変更履歴の
        削除した字・コメント・隠し文字・脚注・テキストボックスの字など）は、知らせる。開いた docx は書き換えない。"""
        try:
            converted = docx_to_markdown(Path(path).read_bytes(), self._default_settings())
        except (DocxError, OSError):
            raise
        except Exception as e:      # 思わぬ形の文書：今の文書を消さずに知らせる（誤りの記録には型と場所を残す）
            raise DocxError("この Word の文書は、読み取れない形です。Word で開き、［名前を付けて保存］で保存し直してから、"
                            "もう一度開いてください。") from e
        if not converted.text.strip():
            raise NoTextInDocx("この Word の文書には、取り込める字がありません。")
        self.new()
        self.settings = converted.settings
        self.images = dict(converted.pictures)
        self._last_image = max(self.images, default=0)
        msg = (f"Word の文書から、見出し・配置・表などを戻しました（文書の種類：{self.doc_type.label}）。\n"
               "元の Word の文書と見比べて、確かめてください。保存すると、PDF の保存先を尋ね、PDF と構文ファイルを作ります"
               "（開いた Word の文書は書き換えません）。")
        notes = docx_notices(converted.report)
        if notes:
            msg += "\n\n" + "\n".join(notes)
        return OpenResult(converted.text, None, [msg])

    def open_text(self, path):
        """テキスト・マークダウンを開く（素材の取り込み用。新しい文書になる）。"""
        raw = Path(path).read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp932", errors="replace")
        self.new()
        return OpenResult(text.replace("\r\n", "\n"))

    def open_template(self, path):
        """テンプレート（.vamt。template.py）を、新しい文書として開く（開いたファイルは書き換えない）。文書の設定とシートは、
        テンプレートのものにする。記号は、仮名リストに「（未入力）」と出る。読めないときは、今の文書を変えない。"""
        try:
            text = Path(path).read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise template.NotTemplate("テンプレートとして読めません（文字コードが UTF-8 ではありません）。") from e
        settings, sheets, unknown, total = template.parse(text)
        self.new()
        messages = []
        if settings is not None:
            self.settings = settings.normalized()
        else:
            messages.append("テンプレートの区切りの行から、文書の種類を読み取れませんでした。文書の種類とページ番号を確かめてください。")
        self.sheets, self._last_number = sheets, len(sheets)
        if total > len(sheets):
            messages.append(f"テンプレートには {total} 枚のシートがあったはずですが、{len(sheets)} 枚しか読み取れませんでした。"
                            "区切りの行が消えていないかを確かめてください。")
        if unknown:
            messages.append(f"テンプレートのテーブルの、読めなかった行 {len(unknown)} 行を除きました（最初の行：{unknown[0][:40]}）。")
        fields = len(self.unassigned_tokens())
        note = f"　記入欄 {fields} つ（仮名リストの「（未入力）」をダブルクリック）" if fields else ""
        return OpenResult(self._shown_text(), messages=messages, note=note)

    def _new_tables(self, tables, landscape=False):
        """新しい文書を、テーブルのシートだけにする（CSV・Excel を開いたとき）。字が入るように広げた行の数を返す。"""
        self.new()
        self.sheets = []
        for k, table in enumerate(tables, start=1):
            self.sheets.append(DocSheet(k, TABLE_SHEET, new_name(self.sheets), table=table,
                                        orientation=LANDSCAPE if landscape else PORTRAIT))
        self._last_number = len(self.sheets)
        return sum(fit.fit_all_rows(t, self.dictionary) for t in tables)

    def open_table(self, path):
        """CSV・TSV を、テーブルのシート1枚の新しい文書として開く（開いたファイルは書き換えない）。シートの名前は、ファイルの名前に
        しない（シートの名前は構文ファイルに書くので、実名の入ったファイル名が AI に渡るため）。読めないときは、今の文書を変えない。"""
        rows = tablefile.read_rows(path)
        table = DocSheet(1, TABLE_SHEET).table
        height, width = len(rows), max(len(row) for row in rows)
        table.insert_rows(table.rows, max(0, height - table.rows))
        table.insert_cols(table.cols, max(0, width - table.cols))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                table.set_text(r, c, text)
        grown = self._new_tables([table])
        note = f"（{height} 行 × {width} 列）。保存すると、PDF と構文ファイルを作ります（開いたファイルは書き換えません）。"
        if grown:
            note += f"字が入るように、行の高さを {grown} 行広げました。"
        return OpenResult("", note=note)

    def open_excel(self, path):
        """Excel のファイル（.xlsx・.xlsm）を、シートごとのテーブルの新しい文書として開く（開いたファイルは書き換えない）。用紙の
        向きは最初のシートに合わせる。読めないときは、今の文書を変えない。"""
        from .table.excelfile import read_book
        imported = read_book(path)
        grown = self._new_tables(imported.sheets, imported.landscape)
        message = ("Excel のファイルから、字・列の幅・行の高さ・罫線などを取り込みました。元のファイルと見比べて、確かめてください。"
                   "保存すると、PDF と構文ファイルを作ります（開いたファイルは書き換えません）。")
        renamed = [(s.name, old) for s, old in zip(self.sheets, imported.names) if s.name != old]
        if renamed:
            message += ("\n\nシートの名前は付け直しました（名前は構文ファイルに書くので、AI に渡るため）："
                        + "、".join(f"{new}（元は「{old}」）" for new, old in renamed[:10]))
        lines = imported.report.lines()
        if grown:
            lines.append(f"折り返した字・改行した字が入るように、行の高さを {grown} 行広げました。")
        if lines:
            message += "\n\n" + "\n".join("・" + line for line in lines)
        return OpenResult("", messages=[message], note=f"（シート {len(self.sheets)} 枚）。")
