"""1つの文書の作業（組む・保存・構文ファイル・AI の回答の取り込み。開く処理は opening.py）。画面からは独立させる。

・文書は、テキストとテーブルのシートを並べたもの（sheets.py。Ver500）。1つの PDF と、シートごとの構文ファイルになる。
  text を受け取る処理の text は、今のシート（テキスト）の実名の文章で、受け取ったら記号にしてシートに入れる（put_text）。
・エディターは記号で表示し、実名の文章（記号を元の語に戻したもの）は、画面から受け取って組むだけで、ファイルには
  しない（仕様.md の9.1）。
  手元に残すのは、PDF（実名）と構文ファイル（記号）の2つで、いつも同じ版で保存する。
・辞書・対応表はメモリの中だけに持つ（Dictionary）。開き直したときは、構文ファイルと PDF を突き合わせて作り直す。
・構文ファイルは、AI に渡す前も後も、テキストエディターや画面で自由に直してよい（2026-10-23 班長指示）。
  直した構文ファイルを開くと、変わっていない部分から対応表を作り直し、求まらない記号は利用者に尋ねる。
  指示の部分を書き換えていれば、保存するときもその指示を残す。
"""
import copy
from dataclasses import dataclass, replace
from pathlib import Path

from . import editing, pdffile, vamd
from .doctypes import TEXT_SHEET, doc_type_for
from .document import IMAGE_MAX
from .files import replace_files, stamp
from .opening import OpeningMixin, OtherFileMissing
from .pdffile import page_numbers, read_id
from .pseudonym import Dictionary, NotRegistrable, tokens_in, trim_selection
from .reopen import rebuild_document
from .sheets import DocSheet, compose, new_name
from .table import syntax


@dataclass
class LoadedEntries:
    """ほかの文書から作り直した仮名化した語（［ファイルから読み込む］。2026-10-29 班長決定）。"""
    pdf_path: Path              # 突き合わせた書式付きファイル（確認の画面に名前を出す。案件を見分ける手がかり）
    plan: object                # pseudonym.MergePlan
    occurrences: int = 0        # 今の文章で、足す語が記号に置き換わる所の数
    unrecovered: int = 0        # 作り直せなかった記号の数（構文ファイルを PDF の後に直していた、など。読み込まない）


class Session(OpeningMixin):
    def __init__(self, cfg):
        self.cfg = cfg
        self.mark = None                # 編集中の印（editing.Mark。保存していない文書・閲覧だけなら None）
        self.new()

    def _default_settings(self):
        """新しい文書の設定（この PC の設定の、文書の種類・ページ番号・行番号・番号1字）。"""
        return vamd.Settings(self.cfg.doc_type, self.cfg.page_number, self.cfg.line_numbers,
                             self.cfg.one_width).normalized()

    def close(self):
        """文書を閉じる（編集中の印を外す）。"""
        if self.mark is not None:
            self.mark.release()
            self.mark = None

    def new(self):
        self.close()
        self.read_only = False          # 閲覧だけで開いたか（保存できない。ほかの人が編集中の文書。設計書の5.6）
        self.doc_id = vamd.new_doc_id()
        self.version = 0
        self.settings = self._default_settings()
        self.dictionary = Dictionary()
        # AI への指示：すべての文書に共通（ユーザーによってオプションで書き換えられた指示。None なら既定の指示。
        # 2026-10-28 班長決定。開いた構文ファイルの指示は使わない）
        prompt = self.cfg.ai_prompt
        self.prompt = None if not prompt or vamd.is_default_prompt(prompt) else prompt
        self.table_prompt = self.cfg.table_prompt or None       # テーブルの構文ファイルの指示（None なら既定の指示）
        self.pdf_path = None
        # シートの並び（sheets.DocSheet）と、今のシートの位置。はじめはテキストのシート1つ
        self.sheets = [DocSheet(1, name=new_name([]))]
        self.current = 0
        self._last_number = 1           # 振ったことのあるシート番号の最大（削除したシートの番号を使い回さない）
        self._removed = []              # 削除したシートの構文ファイル（保存するときに消す）
        self.deleted = []               # 削除したシート（[(シート, 位置, そのときの仮名化した語)]。文書を閉じるまで戻せる）
        self.folder = None              # 今の構文ファイルのあるフォルダ（開いた・最後に保存した場所。まだ保存していなければ None）
        self.saved = None               # 保存したときの中身（_state。まだ保存していなければ None）
        # 仮名化を解除した語・変える前の元の語（メモリの中だけ）。保存するとき、構文ファイルに実名のまま残って
        # いれば知らせる（2026-10-25 班長指示）
        self.released = {}
        # 画像（[IMAGE 1]{30}。番号 → 付加情報を除いた画像。メモリの中だけ。保存すると PDF に入る。2026-10-29 班長決定）。
        # 行を消しても、Ctrl+Z で戻せるように、閉じるまで残す（PDF に入れるのは、文章にある番号だけ）
        self.images = {}
        self._last_image = 0            # 振ったことのある画像の番号の最大（消した画像の番号を使い回さない）

    # ---------- 状態 ----------

    @property
    def sheet(self):
        """今のシート。"""
        return self.sheets[self.current]

    @property
    def layout_map(self):
        """今のシートがテキストなら、最後に組んだ結果とエディターの位置の対応（プレビューとの連動に使う）。"""
        s = self.sheet
        return s.made.map if s.kind == TEXT_SHEET and s.made is not None else None

    @property
    def page_first(self):
        """最後に組んだときの、今のシートの最初のページ（文書全体で 0 から）。"""
        return sum(s.pages for s in self.sheets[:self.current])

    def vamd_path_of(self, sheet):
        """シートの、今の構文ファイルの場所（開いた・最後に保存した場所。次に保存する場所は、_save_paths）。"""
        if sheet.file is not None:
            return sheet.file
        return Path(self.folder or self.cfg.vamd_folder) / vamd.file_name(self.doc_id, sheet.number)

    @property
    def vamd_path(self):
        return self.vamd_path_of(self.sheet)

    def _moves(self):
        """次の保存で、構文ファイルの場所が、今の場所から設定のフォルダに変わるか。"""
        return self.folder is not None and self.folder.resolve() != Path(self.cfg.vamd_folder).resolve()

    def _save_paths(self):
        """保存するときの、シートごとの構文ファイルの場所。どこから開いた文書でも、設定のフォルダに保存する（PDF を開くときは
        設定のフォルダだけを探すので、ほかの場所に保存すると、開くたびに選ぶことになるため。2026-12-15 班長指示）。"""
        if self._moves():
            return [Path(self.cfg.vamd_folder) / vamd.file_name(self.doc_id, s.number) for s in self.sheets]
        return [self.vamd_path_of(s) for s in self.sheets]

    def save_overwrites(self):
        """ほかの場所から開いた文書を保存するとき、設定のフォルダに既にある、同じ文書の構文ファイル（上書きになるもの）。"""
        return [p for p in self._save_paths() if p.exists()] if self._moves() else []

    @property
    def doc_type(self):
        return doc_type_for(self.settings.doc_type, self.settings.one_width)

    def put_text(self, text):
        """今のシート（テキスト）の文章を、text（実名）にする。None なら何もしない。"""
        if text is not None:
            if self.sheet.kind != TEXT_SHEET:
                raise ValueError("今のシートは、テキストではありません。")
            self.sheet.text = self.body(text)

    def real_text(self):
        """今のシート（テキスト）の、実名の文章。"""
        return self.dictionary.restore(self.sheet.text)[0]

    def pseudonymize_sheets(self):
        """すべてのシートの字（と名前）に実名のまま残る仮名化した語を、記号にする。"""
        for s in self.sheets:
            s.map_texts(self.dictionary.pseudonymize)

    def _state(self):
        """構文ファイルと PDF に出る中身（保存した後に変えたかを見分けるため）。文末の改行・行末の空白の違いは除く（構文ファイル
        〔記号〕の表示から戻すと、文末の改行がなくなるため）。

        語を仮名化・解除すると、文章が同じでも構文ファイルの中身（記号）が変わるので、記号入りと実名の両方を持つ
        （保存し直さないまま［コピー］で前の構文ファイルを写し、仮名化する前の実名を AI に渡さないように）。"""
        def both(text):
            return _normalized(text), _normalized(self.dictionary.restore(text)[0])
        return replace(self.settings), [(s.number, s.kind, s.orientation, both(s.name), both(s.body())) for s in self.sheets]

    def is_modified(self, text=None):
        """保存した後に、文章・設定・構文ファイルの中身・シートの並びを変えたか。"""
        self.put_text(text)
        self.pseudonymize_sheets()
        if self.saved is None:
            return len(self.sheets) > 1 or self.sheet.has_content()
        return self._state() != self.saved

    # ---------- シート（Ver500） ----------

    def add_sheet(self, kind=TEXT_SHEET, name=None):
        """今のシートの後ろに、新しいシートを足し、今のシートにする。name（実名でよい）がなければ「シート2」など。"""
        name = self.dictionary.pseudonymize(name) if name else new_name(self.sheets)
        self._last_number += 1
        self.current += 1
        self.sheets.insert(self.current, DocSheet(self._last_number, kind, name))
        return self.sheet

    def remove_sheet(self, index):
        """シートを削除する（最後の1つは削除できない）。構文ファイルは、保存するときに消す。"""
        if len(self.sheets) == 1:
            raise ValueError("シートは、1つ以上要ります。")
        s = self.sheets.pop(index)
        self._removed.append(self.vamd_path_of(s))
        self.deleted.append((s, index, copy.deepcopy(self.dictionary)))
        if self.current > index or self.current == len(self.sheets):
            self.current -= 1
        return s

    def restore_sheet(self):
        """最後に削除したシートを元の位置に戻し、今のシートにする。削除した後に仮名化・解除した語は、今の一覧に合わせる。"""
        s, index, words = self.deleted.pop()
        s.map_texts(lambda t: self.dictionary.pseudonymize(words.restore(t)[0]))
        self._removed = [p for p in self._removed if p != self.vamd_path_of(s)]
        self.current = min(index, len(self.sheets))
        self.sheets.insert(self.current, s)
        return s

    def move_sheet(self, index, to):
        """シートの順を変える（今のシートは変えない）。"""
        now = self.sheet
        self.sheets.insert(to, self.sheets.pop(index))
        self.current = self.sheets.index(now)

    def rename_sheet(self, index, name):
        """シートの名前を変える（name は実名でよい。構文ファイルには記号で書く）。"""
        self.sheets[index].name = self.dictionary.pseudonymize(name.strip())

    def sheet_name(self, sheet):
        """画面に出す、シートの名前（実名）。"""
        return self.dictionary.restore(sheet.name)[0]

    # ---------- 組む ----------

    def _parts(self, highlight=False):
        """すべてのシートを組む（変わったシートだけを組み直す）。(PDF に描く部分, 印字するページ番号) を返す。"""
        parts = compose(self.sheets, self.settings, self.dictionary, self.images, highlight)
        for s, p in zip(self.sheets, parts):
            s.pages = p.count
        return parts, page_numbers([s.pages for s in self.sheets], self.settings.page_continued)

    def compose(self, text=None):
        """すべてのシートを組む（組んだ結果は、シートの made に残る）。"""
        self.put_text(text)
        self._parts()

    def typeset(self, text=None):
        """組み、今のシート（テキスト）の (Typesetter, 行) を返す。"""
        self.compose(text)
        return self.sheet.made.ts, self.sheet.made.lines

    def preview_pdf(self, text=None, highlight=False):
        """プレビュー・印刷の PDF（すべてのシート。メモリの中だけ。識別子は入れない）。highlight が真なら、プレビューだけの色を
        付ける（蛍光ペンの黄と、仮名化した語の地の色。2026-10-24 班長指示）。"""
        self.put_text(text)
        parts, numbers = self._parts(highlight)
        return pdffile.build(parts, highlight=highlight, images=self.images, numbers=numbers)

    def preview_pdfs(self, text=None):
        """プレビューの PDF（preview_pdf の highlight）を、シートごとに分けたリスト。中身も印字する番号も変わらないシートは、前に描いた
        ものを使う（1枚に字を打つたびに、ほかのシートまで描き直さないため。描く時間は、組む時間より長い）。"""
        self.put_text(text)
        parts, numbers = self._parts(True)
        for s, part, number in zip(self.sheets, parts, numbers):
            key = (s.made, s.made.state(), number, self.settings.page_number, self.settings.line_numbers,
                   [self.images.get(n) for n in s.image_numbers()])
            if s.drawn is None or s.drawn[0] != key:
                s.drawn = key, pdffile.build([part], highlight=True, images=self.images, numbers=[number])
        return [s.drawn[1] for s in self.sheets]

    # ---------- 構文ファイル ----------

    def body(self, text):
        """記号に置き換えた文書。"""
        return self.dictionary.pseudonymize(text)

    def _prompt_of(self, sheet):
        return self.prompt if sheet.kind == TEXT_SHEET else self.table_prompt or syntax.PROMPT

    def _file_text(self, sheet, version):
        """シートの構文ファイルの中身。"""
        prompt = self._prompt_of(sheet)
        info = sheet.info(self.sheets.index(sheet) + 1, len(self.sheets))
        return vamd.build(self.doc_id, version, self.settings, sheet.body(), prompt, info)

    def vamd_text(self, text=None, version=None):
        """今のシートの構文ファイルの中身。"""
        self.put_text(text)
        self.pseudonymize_sheets()
        return self._file_text(self.sheet, self.version if version is None else version)

    def rewrite_prompt(self):
        """AI への指示を直したとき、保存してある構文ファイルの指示の部分だけを書き直す（版と文書は変えない。
        PDF と同じ版の文書のまま）。"""
        for s in self.sheets if self.version and self.saved is not None and not self.read_only else ():
            path = self.vamd_path_of(s)
            if path.exists():
                old = vamd.read_file(path)
                vamd.write_file(path, vamd.build(old.doc_id, old.version, old.settings or self.settings, old.body_text,
                                                 self._prompt_of(s), old.sheet))
                s.stamp = stamp(path)

    # ---------- 保存（仕様.md の9.1） ----------

    def save(self, text=None, pdf_path=None):
        """PDF と、すべてのシートの構文ファイルを、同じ文書ID・同じ（1つ上げた）版で保存する。すべてを一時ファイルに書き終えて
        から、PDF、構文ファイルの順に置き換える。削除したシートの構文ファイルは、その後に消す。ほかの場所から開いた構文ファイルは、
        設定のフォルダに保存し（_save_paths）、元の場所のものは、消さずに残す。"""
        if self.read_only:
            raise ValueError("閲覧だけで開いている文書は、保存できません。")
        self.put_text(text)
        self.pseudonymize_sheets()
        pdf_path = Path(pdf_path or self.pdf_path)
        version = self.version + 1
        parts, numbers = self._parts()
        data = pdffile.build(parts, self.doc_id, version, images=self.images, numbers=numbers,
                             sheets=[(s.number, s.kind) for s in self.sheets])
        paths, moves = self._save_paths(), self._moves()
        replace_files([(pdf_path, data)] + [(path, self._file_text(s, version).encode("utf-8"))
                                            for s, path in zip(self.sheets, paths)])
        for path in self._removed if not moves else ():
            path.unlink(missing_ok=True)
        self._removed = []
        self.folder = Path(self.cfg.vamd_folder)
        if moves and self.mark is not None:     # 編集中の印も、保存した場所に置き直す
            self.mark.release()
            self.mark = None
        for s, path in zip(self.sheets, paths):
            if moves:
                s.file = None
            s.stamp = stamp(path)
            s.note_saved(version)
        self.version = version
        self.pdf_path = pdf_path
        self.saved = self._state()
        if self.mark is None:                   # 新しい文書は、はじめて保存したときから、編集中の印を置く
            try:
                self.mark = editing.take(paths[0].parent, self.doc_id)
            except editing.InUse:
                pass
        self.cfg.remember_pdf_folder(pdf_path.parent)
        self.cfg.remember_settings(self.settings)

    # ---------- 画像（[IMAGE 1]{30}。2026-10-29 班長決定） ----------

    def image_numbers(self):
        """すべてのシートの画像・図の番号を、出てくる順に返す（番号は、文書全体で1つの並び）。"""
        return list(dict.fromkeys(n for s in self.sheets for n in s.image_numbers()))

    def add_picture(self, picture, text=None):
        """画像を加え、振った番号を返す（その文書で使ったことのある番号の最大＋1。文章にある、データのない番号も避ける）。
        番号が IMAGE_MAX を超えるときは ValueError。"""
        self.put_text(text)
        n = max([self._last_image, *self.images, *self.image_numbers()], default=0) + 1
        if n > IMAGE_MAX:
            raise ValueError(f"画像の番号が {IMAGE_MAX} を超えるため、これ以上入れられません。")
        self.images[n] = picture
        self._last_image = n
        return n

    def missing_images(self, text=None):
        """文書にあって、画像のデータがない番号（PDF なしで開いた、別の文書から行を写した、など）。出てくる順。"""
        self.put_text(text)
        return [n for n in self.image_numbers() if n not in self.images]

    # ---------- ほかの文書からの読み込み（［ファイルから読み込む］。2026-10-29 班長決定） ----------

    def other_files(self, path):
        """読み込む文書の (構文ファイル, PDF) を返す。選んだのが PDF なら、識別子の文書ID で構文ファイルのフォルダから
        構文ファイルを、構文ファイルなら、PDF を保存したことのあるフォルダから PDF を探す（開くときと同じ find_vamd・
        find_pdf）。相手が
        見つからなければ OtherFileMissing。VA Document の PDF でなければ ValueError。今の文書そのものなら ValueError。"""
        path = Path(path)
        if path.suffix.lower() == ".pdf":
            pid = read_id(str(path))
            if pid is None:
                raise ValueError("VA Document で作った書式付きファイル（PDF）ではありません。")
            self._check_other(pid[0])
            found = self.find_vamd(pid[0])
            if found is None:
                raise OtherFileMissing("vamd", path)
            return found, path
        content = vamd.read_file(path)
        self._check_other(content.doc_id)
        pdf = self.find_pdf(content.doc_id)
        if pdf is None:
            raise OtherFileMissing("pdf", path)
        return path, pdf

    def _check_other(self, doc_id):
        if doc_id == self.doc_id:
            raise ValueError("選んだファイルは、今開いている文書のものです。")

    def entries_from(self, vamd_path, pdf_path, text=None):
        """読み込む文書の構文ファイルと PDF を突き合わせて仮名化した語を作り直し（開き直すときと同じ。対応表はメモリの
        中だけ）、今の一覧と比べた LoadedEntries を返す。text は今の文章（実名）。今の文書は変えない。
        作り直せなかった記号・違う語が対応した記号は読み込まない。PDF が別の文書のものなら PdfMismatch。"""
        got = self._collect(vamd_path)
        self._check_other(got.doc_id)
        d, r = rebuild_document(got.doc_id, got.sheets, got.settings, str(pdf_path))
        self.put_text(text)
        self.pseudonymize_sheets()
        body = "\n".join(s.body() for s in self.sheets)
        known = {e.token for e in self.dictionary.entries.values()}
        unknown = [t for t in dict.fromkeys(tokens_in(body)) if t not in known]
        plan = self.dictionary.plan_merge(list(d.entries.values()), unknown)
        added = Dictionary()
        for e in plan.add:
            added.add_known(e.word, e.token)
        return LoadedEntries(Path(pdf_path), plan, len(added.spans(body)),
                             len(set(r.missing) | set(r.conflicts)))

    def merge_entries(self, loaded):
        """LoadedEntries の足す語を、今の一覧に足す（食い違いがあれば何も足さない。呼ぶ側で確かめてから呼ぶ）。"""
        if loaded.plan.conflicts:
            raise ValueError("食い違いがあるため、読み込めません。")
        self.dictionary.merge(loaded.plan.add)
        return len(loaded.plan.add)

    # ---------- 仮名化の解除・元の語の変更 ----------

    def unregister(self, word_or_token):
        """仮名化を解除する（解除した語は、保存するときの確かめのために覚えておく）。"""
        e = self.dictionary.unregister(word_or_token)
        if e:
            self._replace_token(e.token, e.word)
            self.released[e.word] = None
        return e

    def _replace_token(self, token, word):
        """すべてのシートの記号 token を word にする（解除したとき・記号を変えたとき。今見ていないシートの記号も、元の語に戻せなく
        ならないように）。"""
        for s in self.sheets:
            s.map_texts(lambda t: t.replace(token, word))

    def replace_dictionary(self, new):
        """仮名化した語の一覧を new に替え（表の Ctrl+Z で、仮名化・解除・変更を戻したとき）、今のシート以外の字と、シートの名前の
        記号・語を合わせる（今のシートの中身は、呼ぶ側で戻す）。一覧からなくなった語は、解除したときと同じく覚えておく。
        一覧が変わったら True。"""
        gone, came = self._dictionary_difference(new)
        convert = self.converter(new)
        self.dictionary = new
        if not gone and not came:
            return False
        for s in self.sheets:
            if s is self.sheet:
                s.name = convert(s.name)
            else:
                s.map_texts(convert)
        self.released.update({w: None for w, _ in gone if w not in new.entries})
        return True

    def _dictionary_difference(self, new):
        """今の一覧にだけある (語, 記号) と、一覧 new にだけある (語, 記号)。"""
        now, then = ({(e.word, e.token) for e in d.entries.values()} for d in (self.dictionary, new))
        return now - then, then - now

    def converter(self, new):
        """今の一覧で書かれた字を、一覧 new の字にする関数（表の Ctrl+Z・Ctrl+Y 1回分の違いを合わせる）。"""
        gone, came = self._dictionary_difference(new)
        if len(gone) == len(came) == 1:         # 元の語・記号の変更：記号を、変える前（後）の記号にする
            swaps = [(next(iter(gone))[1], next(iter(came))[1])]
        else:                                   # 解除：記号を、元の語に戻す（登録は、下の pseudonymize で記号になる）
            swaps = [(token, word) for word, token in gone]

        def convert(text):
            for old, to in swaps:
                text = text.replace(old, to)
            return new.pseudonymize(text)
        return convert

    def rename(self, word_or_token, new_word):
        """仮名化した語の元の語を変え、前の語を返す（前の語は、保存するときの確かめのために覚えておく）。"""
        e = self.dictionary.find(word_or_token)
        old = self.dictionary.rename(word_or_token, new_word)
        if e.word != old:
            self.released[old] = None
            self.released.pop(e.word, None)      # 前に解除した語を、改めて元の語にした
        return old

    def edit(self, token, word, kind, letters):
        """仮名化した語の元の語と記号を変え、(前の語, 前の記号) を返す（一覧の変更。2026-10-25 班長決定）。どちらかが
        変えられなければ、どちらも変えずに NotRegistrable を出す。"""
        e = self.dictionary.find(token)
        if e is None:
            raise KeyError(token)
        self.dictionary.check_token(kind, letters, keep=e)
        word = trim_selection(word)
        if word != e.word:
            if word in self.dictionary.entries:
                raise NotRegistrable(f"「{word}」は、すでに {self.dictionary.entries[word].token} として仮名化しています。")
            self.dictionary.check(word)
        old_word = self.rename(token, word)
        old_token = self.dictionary.change_token(word, kind, letters)
        if old_token != e.token:
            self._replace_token(old_token, e.token)
        return old_word, old_token

    def released_in(self, text=None):
        """仮名化を解除した語・変える前の元の語のうち、構文ファイル（記号に置き換えた文書。シートの名前も）に実名のまま残るもの
        {語: 数}。"""
        self.put_text(text)
        self.pseudonymize_sheets()
        body = "\n".join(t for s in self.sheets for t in (s.name, s.body()))
        return {w: body.count(w) for w in self.released if w in body}

    def accept_released(self, words):
        """利用者が残してよいと答えた語を、もう知らせない。"""
        for w in words:
            self.released.pop(w, None)

    # ---------- 外での書き換え ----------

    def saved_elsewhere(self):
        """開いた（最後に保存した）後に、PDF がほかの人（ほかの画面）に保存し直されていれば、その版。なければ None
        （編集中の印が働かなかったときの備え。このまま保存すると、相手の直しが消えるため。設計書の5.6）。"""
        try:
            pid = read_id(str(self.pdf_path)) if self.pdf_path and self.version else None
        except Exception:                       # なくなった・読めない
            return None
        return pid[1] if pid and pid[0] == self.doc_id and pid[1] > self.version else None

    def outside_sheets(self):
        """構文ファイルが外で書き換えられたシート（DocSheet の並び）。"""
        return [s for s in self.sheets if self.vamd_changed_outside(s)]

    def vamd_changed_outside(self, sheet=None):
        """シート（省けば今のシート）の構文ファイルが、最後に書いた・読んだときから、VA Documentの外で書き換えられたか
        （テキストエディターで直した、AI の回答を上書き保存した、など。2026-10-23 班長了承）。"""
        sheet = sheet or self.sheet
        path = self.vamd_path_of(sheet)
        if not path.exists():
            return False
        return stamp(path) != sheet.stamp

    def outside_vamd_text(self, sheet=None):
        """シート（省けば今のシート）の、外で書き換えられた構文ファイルの中身。"""
        return self.vamd_path_of(sheet or self.sheet).read_bytes().decode("utf-8-sig", errors="replace")

    def outside_stamp(self, sheet=None):
        path = self.vamd_path_of(sheet or self.sheet)
        return stamp(path) if path.exists() else None

    # ---------- AI の回答の取り込み（仕様.md の8.3） ----------

    def review_answer(self, answer_text, current_text):
        """AI の回答を読み、今の文章と比べる。(Content, Review) を返す（文書ID 違い・区切りの行なしは例外）。"""
        content = vamd.parse_text(answer_text)
        r = vamd.review(content, self.doc_id, self.version, self.body(current_text).splitlines(), self.dictionary,
                        self.images)
        r.older = self._is_older(content)
        return content, r

    def _is_older(self, content):
        """回答が、今のシートの中身が最後に変わった版より、前の版をもとにしているか（版は全シートで一緒に上がるので、ほかのシート
        だけが変わった版は数えない）。"""
        return content.version < self.sheet.changed_version

    def apply_answer(self, content):
        """回答を取り込んだ実名の文章を返す（取り込む前の文章には、画面のエディターの Ctrl+Z で戻る）。"""
        for tok in tokens_in(content.body_text):
            self.dictionary.note_used(tok)
        return self.dictionary.restore(content.body_text)[0]

    def sheet_for_answer(self, answer_text):
        """AI の回答（構文ファイル）の、取り込む先のシートの位置。文書ID が違う・シートがないときは OtherDocument。"""
        content = vamd.parse_text(answer_text)
        if content.doc_id != self.doc_id:
            raise vamd.OtherDocument(f"この回答は、別の文書（文書ID {content.doc_id}）のものです。"
                                     f"開いている文書の文書ID は {self.doc_id} です。")
        at = next((k for k, s in enumerate(self.sheets) if s.number == content.sheet.number), None)
        if at is None or self.sheets[at].kind != content.sheet.kind:
            raise vamd.OtherDocument("この回答のシートが、開いている文書にありません（シートを削除したか、区切りの行が変わっています）。")
        return at

    def review_table(self, answer_text):
        """AI の回答（今のシート〔テーブル〕の構文ファイル）を読み、今の表と比べる。(syntax.Content, syntax.Review) を返す。"""
        got = vamd.parse_text(answer_text)
        sheet, unknown = syntax.parse_sheet(got.body)
        content = syntax.Content(got.doc_id, got.version, sheet, got.dropped, unknown)
        r = syntax.review(content, self.doc_id, self.version, self.sheet.table, self.dictionary)
        r.older = self._is_older(content)
        return content, r

    def apply_table(self, content):
        """回答の表を、今のシートの表にする（取り込む前の表には、画面の Ctrl+Z で戻る）。"""
        for _, text in content.table.all_texts():
            for tok in tokens_in(text):
                self.dictionary.note_used(tok)
        self.sheet.table = content.table
        self.sheet.table.map_texts(self.dictionary.pseudonymize)


def _normalized(text):
    return "\n".join(ln.rstrip() for ln in text.strip("\n").splitlines())
