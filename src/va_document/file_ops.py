"""ファイルの操作：開く・保存（PDF と構文ファイルを同じ版で）・テンプレートとして保存・閉じる・印刷。

メインの画面（app.MainWindow）の部品（mixin）。
"""
import os
import re
import subprocess
from pathlib import Path
from tkinter import filedialog, messagebox

from . import APP_NAME, config, editing, errors, images, naiyou, printing, template, vamd
from .busy import busy
from .dialogs import InUseDialog, MissingDialog, NaiyouDialog, PrintDialog, SheetsMissingDialog, VamdMissingDialog
from .doctypes import PAGE_NUMBER_LABELS, PAGE_NUMBER_NONE, TABLE_SHEET, TEXT_SHEET
from .document import image_mark
from .fonts import FontNotEmbeddable
from .pseudonym import TOKEN_RE
from .recover import PdfMismatch
from .opening import OtherFileMissing, SheetsMissing
from .table import tablefile

# ［開く］の画面のファイルの種類。最初のものが既定。開けるものをまとめて出し、開けないファイル
# （テキストとして読むと文字化けする）は出さない（2026-10-27 班長決定。「すべてのファイル」を既定にする案と比べた）。
# Word の文書（.docx）は Ver420 から（2026-11-24 班長指示。古い形式の .doc は開けない）
OPEN_FILETYPES = [
    ("開けるファイル（構文ファイル・書式付きファイル・テンプレート・Word の文書・Excel・CSV・テキストファイル・マークダウン）",
     f"*{vamd.EXTENSION} *.pdf *{template.EXTENSION} *.docx *.xlsx *.xlsm *.csv *.tsv *.txt *.md"),
    ("VA Document（構文ファイル・書式付きファイル）", f"*{vamd.EXTENSION} *.pdf"),
    ("テンプレート", f"*{template.EXTENSION}"), ("Word の文書", "*.docx"),
    ("Excel・CSV・TSV", "*.xlsx *.xlsm *.csv *.tsv"), ("テキストファイル・マークダウン", "*.txt *.md"),
    ("すべてのファイル", "*.*")]


# 開けない古い形式のファイルの、拡張子と知らせ
OLD_FORMATS = {
    ".doc": "古い形式の Word の文書（.doc）は開けません。Word で開き、［名前を付けて保存］で「Word 文書（*.docx）」を選んで"
            "保存し直してから、開いてください。",
    tablefile.OLD_EXCEL_EXTENSION: "古い形式の Excel のファイル（.xls）は開けません。Excel で開き、［名前を付けて保存］で .xlsx の"
                                   "形式にしてから、開いてください。"}
# エクスプローラーから落として開けるファイルの拡張子（［開く］の「開けるファイル」と同じ）
DROP_SUFFIXES = ((vamd.EXTENSION, ".pdf", template.EXTENSION, ".docx", ".txt", ".md") + tablefile.EXTENSIONS
                 + tablefile.EXCEL_EXTENSIONS)
# 落としたファイルの一覧（tkdnd の文字列。空白を含むパスは {} で囲まれる）
_DROP_PATH_RE = re.compile(r"\{([^}]*)\}|(\S+)")


def dropped_paths(data):
    """落としたファイルのパスの一覧。Tcl の splitlist はバックスラッシュを解釈して Windows のパスを壊すので、
    {} と空白だけで分ける（VA FAX の _parse_dropped_paths と同じ）。"""
    return [braced or bare for braced, bare in _DROP_PATH_RE.findall(data)]


def start_in(*folders):
    """ファイルを選ぶ画面の、最初に出すフォルダの指定（folders のうち、今もある最初のもの。どれもなければ、Windows に任せる）。Windows が覚える前回の
    フォルダはアプリに1つなので、指定しないと、テンプレートを保存した後に、PDF の保存や［開く］の画面までテンプレートのフォルダで
    開く。そのため、前回のフォルダを種類ごとに覚えて指定する（2026-12-27 班長決定）。"""
    found = next((f for f in folders if f and Path(f).is_dir()), None)
    return {"initialdir": found} if found else {}


class FileMixin:
    """ファイルの操作（MainWindow に混ぜて使う）。"""

    def _init_file_drop(self, widgets):
        """エクスプローラーからファイルを落として開けるようにする（2026-10-28 班長指示。VA FAX と同じ tkinterdnd2）。
        widgets は落とす先（ウィンドウの中の左右の枠・確認表示・エディター。ウィンドウ〔tk.Tk〕そのものは、tkinterdnd2 の
        <<Drop>> を結び付けられない）。tkinterdnd2 がない・読めないとき（ソースから使う Mac など）は、落とせないだけで、
        ほかは変わらない。落とせるようにできたら True。"""
        try:
            from tkinterdnd2 import TkinterDnD
            TkinterDnD._require(self)
            for w in widgets:
                self._accept_drop(w)
        except Exception:
            return False
        return True

    def _accept_drop(self, widget):
        from tkinterdnd2 import DND_FILES
        widget.drop_target_register(DND_FILES)
        widget.dnd_bind("<<Drop>>", self._on_file_drop)

    def _on_file_drop(self, event):
        # 落とす操作が終わってから開く（落としている間に確認の画面を出すと、エクスプローラーが待たされる）
        at = self._drop_index(event)
        paths = dropped_paths(event.data)
        cell = (event.x_root, event.y_root) if event.widget is self.table_pane.grid.body else None
        self.after(0, lambda: self.open_dropped(paths, at, cell))
        return event.action

    def _drop_index(self, event):
        """エディターに落としたときの、落とした所の字の位置（ほかの所に落としたときは None）。"""
        if getattr(event, "widget", None) is not self.text:
            return None
        try:
            x = int(event.x_root) - self.text.winfo_rootx()
            y = int(event.y_root) - self.text.winfo_rooty()
        except (AttributeError, TypeError, ValueError):
            return None
        return self.text.index(f"@{x},{y}")

    def open_dropped(self, paths, at=None, cell=None):
        """落としたファイルを開く（［開く］と同じ。保存していない変更があれば、先に尋ねる）。開くのは1つだけで、
        2つ以上・フォルダ・開けない種類（古い形式の Word〔.doc〕など。テキストとして読むと文字化けする）は開かずに
        知らせる。落としたファイルがすべて画像のファイルなら、開かずに画像として入れる（いくつでもよい。at は、エディターに
        落としたときの落とした所。image_ops.drop_pictures。2026-12-06 班長指摘「図のドラッグアンドドロップができない」）。
        テーブルのシートでは、最初の1つを図として入れる（cell は、表に落としたときの画面の位置）。"""
        if paths and all(images.is_image_path(p) and not Path(p).is_dir() for p in paths):
            if self.table_active():
                self.table_pane.drop_picture(paths[0], cell is not None, *(cell or (0, 0)))
            else:
                self.drop_pictures(paths, at)
            return
        if len(paths) != 1:
            messagebox.showinfo(APP_NAME, "開くファイルを1つだけ落としてください。", parent=self)
            return
        path = Path(paths[0])
        if path.is_dir() or path.suffix.lower() not in DROP_SUFFIXES:
            messagebox.showinfo(APP_NAME, f"このファイルは開けません：{path.name}\n開けるのは、構文ファイル（{vamd.EXTENSION}）・"
                                f"書式付きファイル（.pdf）・テンプレート（{template.EXTENSION}）・Word の文書（.docx）・Excel（.xlsx・.xlsm）・CSV・TSV・"
                                "テキストファイル（.txt）・マークダウン（.md）です。",
                                parent=self)
            return
        if not self._confirm_discard():
            return
        self.open_path(path)

    def on_open(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(parent=self, title="開く", filetypes=OPEN_FILETYPES,
                                          **start_in(self.cfg.open_folder, *self.cfg.pdf_folders[:1]))
        if path:
            self.cfg.open_folder = str(Path(path).parent)
            config.save(self.cfg)
            self.open_path(Path(path))

    def open_path(self, path):
        old = OLD_FORMATS.get(path.suffix.lower())
        if old is not None:
            messagebox.showinfo(APP_NAME, old, parent=self)
            return
        try:
            result = self._read_document(path)
        except vamd.NoSeparator as e:
            self.errors.record(e, "開く")
            messagebox.showerror(APP_NAME, f"構文ファイルとして読めません。\n{e}", parent=self)
            return
        except (PdfMismatch, OSError, ValueError) as e:
            self.errors.record(e, "開く")
            messagebox.showerror(APP_NAME, f"開けませんでした。\n{errors.describe(e)}", parent=self)
            return
        if result is None:
            return
        if result.error is not None:
            self.errors.record(result.error, "PDF の読み取り")      # 字だけを取り出して開いた（型と場所だけを残す）
        text = result.text
        if result.unresolved:
            answers = MissingDialog(self, result).answers
            text = self.session.resolve(answers)
        with busy(self):
            self._load_text(text)
            if self.preview_shown():
                self._layout_pages(keep=False)     # 開いた文書は、1ページ目の上から表示する（隠していれば、出したときに並べる）
        if path.suffix.lower() == template.EXTENSION and self.session.unassigned_tokens():
            # 記入欄（「（未入力）」の行）が見えるように、この文書の間、仮名リストを出す（設定は変えない）
            self._ai_forced = True
            self._sync_ai_area()
        for m in result.messages:
            messagebox.showinfo(APP_NAME, m, parent=self)
        self.status.configure(text=f"開きました：{path.name}{result.note}")

    def _read_document(self, path):
        """ファイルを、種類に合わせて session に開く。OpenResult を返す（やめたら None）。"""
        suffix = path.suffix.lower()
        if suffix == vamd.EXTENSION:
            return self._open_vamd(path)
        if suffix == ".pdf":
            return self._open_pdf(path)
        s = self.session
        open_ = (s.open_template if suffix == template.EXTENSION else s.open_docx if suffix == ".docx" else s.open_table if suffix in tablefile.EXTENSIONS
                 else s.open_excel if suffix in tablefile.EXCEL_EXTENSIONS else s.open_text)
        with busy(self):
            return open_(path)

    def _open_shared(self, open_):
        """文書を開く（open_(access=…, lost=…) を呼ぶ）。一部のシートの構文ファイルが見つからないとき・ほかで編集中のときは、どうするかを
        尋ねてから開く。開かなければ None。"""
        chosen = {}
        while True:
            try:
                with busy(self):
                    return open_(**chosen)
            except SheetsMissing as e:
                key, answer = "lost", SheetsMissingDialog(self, e).result
            except editing.InUse as e:
                key, answer = "access", InUseDialog(self, e).result
            if answer is None:
                return None
            chosen[key] = answer

    def _open_pdf(self, path):
        try:
            return self._open_shared(lambda **how: self.session.open_pdf(path, **how))
        except OtherFileMissing:
            pass
        choice = VamdMissingDialog(self, path.name, self.cfg.vamd_folder).result
        if choice == "new":
            with busy(self):
                return self.session.open_pdf(path, False)
        chosen = self.ask_other_file("vamd") if choice else None
        if chosen is None:
            return None
        return self._open_shared(lambda **how: self.session.open_pdf(path, chosen, **how))

    def _open_vamd(self, path):
        try:
            return self._open_shared(lambda **how: self.session.open_vamd(path, **how))
        except FileNotFoundError:
            pass
        choice = messagebox.askyesnocancel(
            APP_NAME, "この構文ファイルと同じ文書ID の書式付きファイル（PDF）が、これまでに保存したフォルダに見つかりません。\n"
            "PDF を選びますか？\n（［いいえ］：PDF なしで開き、記号の元の語を入力します）", parent=self)
        if choice is None:
            return None
        if choice:
            pdf = self.ask_other_file("pdf")
            if pdf is None:
                return None
        else:
            pdf = False
        return self._open_shared(lambda **how: self.session.open_vamd(path, pdf, **how))

    def ask_other_file(self, kind):
        """相手のファイル（kind が "pdf" なら書式付きファイル、"vamd" なら構文ファイル）が見つからないとき、選んで
        もらう（開く・［ファイルから読み込む］で共通。選んだ場所は覚えない）。選ばなければ None。"""
        title, types = (("PDF を選ぶ", [("PDF", "*.pdf")]) if kind == "pdf"
                        else ("構文ファイルを選ぶ", [("構文ファイル", f"*{vamd.EXTENSION}")]))
        path = filedialog.askopenfilename(parent=self, title=title, filetypes=types)
        return Path(path) if path else None

    def _confirm_discard(self):
        """保存していない変更があれば、保存するかを尋ねる。続けてよければ True。"""
        self.commit_cell()
        text = self.real_text()
        if not self.session.is_modified(text):
            return True
        if self.session.read_only:
            return messagebox.askokcancel(APP_NAME, "閲覧だけで開いているので、変更は保存できません。変更を捨てて、続けますか？",
                                          default=messagebox.CANCEL, parent=self)
        answer = messagebox.askyesnocancel(APP_NAME, "保存していない変更があります。保存しますか？", parent=self)
        if answer is None:
            return False
        return self.on_save() if answer else True

    def on_close_document(self):
        """今の文書を閉じて、新しい文書にする（Word の「閉じる」。VA Document は終わらない。2026-10-24 班長指示）。
        保存していない変更があれば尋ねる。仮名化した語の一覧（実名と記号の対応）が消えることは確かめない（保存した
        文書は、開き直せば構文ファイルと PDF を突き合わせて作り直せる。2026-10-27 班長指示）。"""
        if self.is_blank():             # 白紙のまま変えていない（押せない。Ctrl+W で来たとき）
            return False
        if not self._confirm_discard():
            return False
        self.session.new()
        self._load_text("")             # 設定の欄・仮名化した語の一覧・題も、ここで新しい文書のものにする
        self._layout_pages(keep=False)
        self.status.configure(text="文書を閉じました。新しい文書です。")
        return True

    def _refuse_view_only(self):
        """閲覧だけで開いた文書なら、保存できないことを知らせて True を返す。"""
        if self.session.read_only:
            messagebox.showinfo(APP_NAME, "閲覧だけで開いているので、保存できません。\n"
                                "編集するときは、編集している人が閉じてから、開き直してください。", parent=self)
        return self.session.read_only

    def _stop_if_saved_elsewhere(self):
        """開いた後に、ほかの人が文書を保存し直していれば、知らせて、最新のものを開き直すかを尋ねる（上書きすると、相手の直しが
        消えるため。設計書の5.6。2026-12-14 班長決定）。保存し直されていれば True（保存・取り込みをやめる）。"""
        version = self.session.saved_elsewhere()
        if version is None:
            return False
        if messagebox.askyesno(APP_NAME, "この文書は、開いた後に、ほかの人（またはほかのパソコン）に保存し直されています"
                               f"（開いた版 {self.session.version}、今の版 {version}）。\n"
                               "上書きすると相手の直しが消えるので、保存できません。\n\n"
                               "最新のものを開き直しますか？\n"
                               "（この画面で直した所は消えます。要る所は、［いいえ］を押し、コピーして控えてから開き直してください）",
                               icon=messagebox.WARNING, default=messagebox.NO, parent=self):
            self.open_path(self.session.pdf_path)
        return True

    def on_save(self, taken=(), allow_unknown=False):
        """PDF と構文ファイルを、同じ版で保存する。保存できたら True。

        構文ファイルが外で書き換えられていれば（テキストエディターで直した、AI の回答を上書き保存した、など）、
        黙って上書きせず、取り込むか・上書きするかを尋ねる（2026-10-23 班長了承）。taken の番号のシートは、外で書き換えられた
        中身を取り込んだところなので、尋ねない。
        エディターは常に仮名で、見えているものがそのまま構文ファイルに書かれるので、保存の前の確認画面
        （構文ファイルに書く中身の確認）は出さない（2026-10-24 班長決定）。
        """
        self.commit_cell()
        if self._refuse_view_only() or self._stop_if_saved_elsewhere():
            return False
        changed = [s for s in self.session.outside_sheets() if s.number not in taken]
        if changed:
            choice = self._ask_outside(changed, at_save=True)
            if choice is None:
                return False
            if choice == "import":
                return self._import_outside(changed, taken)
        text = self.real_text()
        pdf = self.session.pdf_path
        if pdf is None:
            pdf = self._ask_pdf_path()
            if pdf is None:
                return False
        if not self._guard_tokens(text, allow_unknown):
            return False
        if not self._check_released(text):
            return False
        if not self._check_missing_images(text):
            return False
        if self.session.settings.doc_type == naiyou.DOC_TYPE and not self._check_naiyou(text):
            return False
        if not self._check_overwrite():
            return False
        try:
            with busy(self):
                self.session.save(None, pdf)        # 今のシートの文章は、上の確かめでシートに入れてある
        except PermissionError as e:
            self.errors.record(e, "保存")
            messagebox.showerror(APP_NAME, f"PDF を保存できませんでした。PDF をほかのソフトで開いていれば、閉じてから"
                                 f"もう一度保存してください。\n{pdf}", parent=self)
            return False
        except (OSError, FontNotEmbeddable) as e:
            self.errors.record(e, "保存")
            messagebox.showerror(APP_NAME, f"保存できませんでした。\n{errors.describe(e)}", parent=self)
            return False
        config.save(self.cfg)
        self._update_title()
        self.status.configure(text=f"版 {self.session.version} を保存しました。書式付き（PDF）：{self.session.pdf_path.name}　"
                                   f"構文（VAMD）：{self.session.vamd_path.name}")
        return True

    def on_save_template(self):
        """［テンプレートとして保存…］：文書のすべてのシートを、記号のまま、テンプレート（.vamt）に書き出す（2026-12-27 班長決定。
        仕様.md の9.4）。保存した文書でも使える。今の文書の PDF・構文ファイル・保存の状態は変えない。見えているものをそのまま書くので、
        確認の画面は出さない。"""
        self.commit_cell()
        if self.is_blank():
            return False
        text = self.real_text()
        self.session.put_text(text)
        self.session.pseudonymize_sheets()
        if any(vamd.has_separator(s.body()) for s in self.session.sheets):
            messagebox.showerror(APP_NAME, "文書の中に、区切りの行（==== VA Document …）があります。このまま書き出すと、開いたときに"
                                 "シートの境目を取り違えるので、保存しません。その行を消してから、もう一度保存してください。", parent=self)
            return False
        path = self._ask_template_path()
        if path is None:
            return False
        try:
            self.session.save_template(path)
        except OSError as e:
            self.errors.record(e, "テンプレートとして保存")
            messagebox.showerror(APP_NAME, f"テンプレートを保存できませんでした。\n{errors.describe(e)}", parent=self)
            return False
        self.cfg.template_folder = str(path.parent)
        config.save(self.cfg)
        note = "画像は入りません。画像の印だけが残ります。" if self.session.image_numbers() else ""
        self.status.configure(text=f"テンプレートを保存しました：{path.name}　{note}".rstrip())
        return True

    def _ask_template_path(self):
        """テンプレートの保存先を尋ねる（やめたら None）。最初に出すのは、前にテンプレートを保存したフォルダ。"""
        start = start_in(self.cfg.template_folder)
        if not start:
            folder = vamd.documents_folder() / template.FOLDER
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError:             # 作れなければ、Windows に任せる
                pass
            start = start_in(str(folder))
        while True:
            chosen = filedialog.asksaveasfilename(parent=self, title="テンプレートとして保存", defaultextension=template.EXTENSION,
                                                  filetypes=[("テンプレート", f"*{template.EXTENSION}")], **start)
            if not chosen:
                return None
            path = Path(chosen)
            if path.suffix.lower() != template.EXTENSION:       # ほかの拡張子を書いたとき、そのファイルを上書きしない
                path = path.with_name(path.name + template.EXTENSION)
                if path.exists() and not messagebox.askyesno(APP_NAME, f"{path.name} は、すでにあります。上書きしますか？",
                                                             default=messagebox.NO, parent=self):
                    continue
            if path.parent.resolve() == Path(self.cfg.vamd_folder).resolve():
                messagebox.showwarning(APP_NAME, "構文ファイルのフォルダには、テンプレートを保存しないでください。AI に渡す構文ファイルと"
                                       "混ざってしまいます。", parent=self)
                continue
            return path

    def _check_overwrite(self):
        """ほかの場所から開いた構文ファイルを、設定の保存場所に保存するとき、同じ文書の構文ファイルが既にあれば、上書きしてよいかを
        尋ねる（2026-12-15）。保存してよければ True。"""
        names = [p.name for p in self.session.save_overwrites()]
        return not names or messagebox.askokcancel(
            APP_NAME, "構文ファイルの保存場所に、同じ文書の構文ファイルが既にあります：\n"
            f"{'、'.join(names)}\n\n"
            "保存すると、今の画面の内容で上書きします。よろしいですか？", icon=messagebox.WARNING,
            default=messagebox.CANCEL, parent=self)

    def _check_released(self, text):
        """仮名化を解除した語・変える前の元の語が、構文ファイル（AI に渡すもの）に実名のまま残っていれば知らせ、
        保存するかを尋ねる（2026-10-25 班長指示）。保存してよければ True。
        残してよいと答えた語は、もう知らせない。"""
        found = self.session.released_in(text)
        if not found:
            return True
        lines = "\n".join(f"　{w}（{n} か所）" for w, n in list(found.items())[:10])
        more = f"\n　ほか {len(found) - 10} 語" if len(found) > 10 else ""
        if messagebox.askyesno(APP_NAME, "仮名化を解除した語（または、変える前の元の語）が、文章に残っています：\n"
                               f"{lines}{more}\n\nこのまま保存すると、構文ファイル（AI に渡すもの）に実名のまま書かれます。"
                               "仮名化するはずの語であれば、直してから保存してください。"
                               "仮名化するときは、語を選んで［仮名化］を押してください。\n\n"
                               "このまま保存しますか？", parent=self):
            self.session.accept_released(found)
            return True
        # 最初に残っている所を、そのシートを出して、選んで見せる（中身は記号入りなので、残った語はそのままある）
        word = next(iter(found))
        at = next((k for k, s in enumerate(self.session.sheets) if word in s.body()), None)
        if at is None:
            return False                            # シートの名前にある
        self.show_sheet(at)
        if self.table_active():
            self.table_pane.select_text(word)
            return False
        first = self.text.search(word, "1.0", stopindex="end", elide=True)     # 隠した記号の中も探す（marks_view）
        if first:
            self.text.tag_remove("sel", "1.0", "end")
            self.text.tag_add("sel", first, f"{first}+{len(word)}c")
            self.text.mark_set("insert", first)
            self.text.see(first)
            self.text.focus_set()
        return False

    def _check_missing_images(self, text):
        """画像のデータがない [IMAGE n]（PDF なしで開いた、別の文書から行を写した、AI が作った、など）があれば、
        エディターのカーソルをその行に動かし、保存するかを尋ねる（既定は保存をやめる。2026-10-29 班長決定）。
        このまま保存すると、その所は空けたまま（枠は描かない）。保存してよければ True。"""
        missing = self.session.missing_images(text)
        if not missing:
            return True
        names = "、".join(f"[IMAGE {n}]" for n in missing)
        self.show_sheet(next(k for k, s in enumerate(self.session.sheets) if missing[0] in s.image_numbers()))
        if self.table_active():
            self.table_pane.select_text(f"[IMAGE {missing[0]}]")
        for k, line in enumerate(self.raw_text().split("\n")):
            mark = image_mark(line)
            if mark and mark[0] == missing[0]:
                self.text.tag_remove("sel", "1.0", "end")
                self.text.mark_set("insert", f"{k + 1}.0")
                self.text.see(f"{k + 1}.0")
                break
        return messagebox.askyesno(APP_NAME, f"画像のない画像の記号があります：{names}\n\n"
                                   "書式付きファイル（PDF）が見つからずに開いた文書や、別の文書から写した行では、画像が"
                                   "戻りません。このまま保存すると、その所は空けたまま保存します。"
                                   "画像を入れるときは、テキストでは、その行にカーソルを置いて［画像］を押し、［別の画像に差し替える］を選んで"
                                   "ください。テーブルでは、そのセルを選んで［図］を押してください（どちらも、大きさと位置はそのまま"
                                   "です）。要らなければ、記号を消してください。\n\n"
                                   "このまま保存しますか？", default=messagebox.NO, parent=self)

    def _check_naiyou(self, text):
        """内容証明なら、保存する前に VA内容証明郵便と同じ字数・行数のチェックをする（2026-10-24 班長指示）。
        ページ番号が「なし」でなければ「なし」にして知らせる（VA内容証明郵便がヘッダー・フッターを消すのと同じ）。
        超えた所があれば、エディターのカーソルをその行に動かし、保存するかを尋ねる。テーブルのシートがあれば、内容証明の書式に
        合わないことを知らせて尋ねる（Ver500）。保存してよければ True。"""
        if self.session.settings.page_number != PAGE_NUMBER_NONE:
            self.page_number_box.set(PAGE_NUMBER_LABELS[PAGE_NUMBER_NONE])
            self.on_settings_changed()
            messagebox.showinfo(APP_NAME, "内容証明にはページ番号を付けないため、ページ番号を「なし」にしました。",
                                parent=self)
        with busy(self):
            self.session.compose(text)
        for at, s in enumerate(self.session.sheets):
            problem = naiyou.check(s.made.ts, s.made.lines) if s.kind == TEXT_SHEET else None
            if problem is None:
                continue
            self.show_sheet(at)
            hit = self.session.layout_map.hit(problem.page - 1, problem.x, problem.y)
            if hit is not None:
                self._move_cursor(*hit)
            if not NaiyouDialog(self, problem.message() + "\n\nテキストのカーソルを、その行に動かしました。").ok:
                return False
            break
        tables = [f"「{self.session.sheet_name(s)}」" for s in self.session.sheets if s.kind == TABLE_SHEET]
        return not tables or NaiyouDialog(self, f"テーブルのシートがあります：{'、'.join(tables)}\n"
                                          f"テーブルは、内容証明の書式（1行 {naiyou.MAX_CHARS} 字・1枚 {naiyou.MAX_LINES} 行まで）に合いません。").ok

    def _guard_tokens(self, text, allow_unknown=False):
        """保存する文書（text は今のシートの実名の文章）に、構文ファイルの区切りの行や、仮名化した語にない記号が残っていないかを
        確かめる。

        区切りの行があれば保存しない（仮名の文章が紛れ込んでいる）。仮名化した語にない記号（AI が作った〔人名Ｃ〕など）
        があれば、PDF に記号のまま出ることを知らせて、保存するかを尋ねる（仮名化した語の記号は、実名に戻してある）。
        保存してよければ True。allow_unknown なら尋ねない（AI の回答の取り込みで、すでに知らせているため）。
        """
        self.session.put_text(text)
        self.session.pseudonymize_sheets()
        sheets = [self.session.dictionary.restore(s.body())[0] for s in self.session.sheets]
        if any(vamd.has_separator(t) for t in sheets):
            messagebox.showerror(APP_NAME, "実名の文章の中に、構文ファイルの区切りの行（==== VA Document …）があります。"
                                 "仮名の文章が紛れ込んでいるおそれがあるため、保存しません。\n\n"
                                 "AI の回答を Ctrl+V で貼り付けた場合は、Ctrl+Z で貼り付ける前に戻してから、"
                                 "「AI 連携」の［貼り付け］で取り込んでください（区切りの行を外し、文書ID と版を確かめ、"
                                 "記号を実名に戻して、変わった段落に印を付けます）。\n"
                                 "そうでない場合は、区切りの行とその上（AI への指示）を消してから保存してください。", parent=self)
            return False
        unknown = list(dict.fromkeys(m.group(0) for t in sheets for m in TOKEN_RE.finditer(t)))
        if not unknown or allow_unknown:
            return True
        return messagebox.askyesno(APP_NAME, "仮名化する語の一覧にない記号があります（AI が作った記号など）：\n"
                                   + "、".join(unknown) + "\n\nこのまま保存すると、PDF には記号のまま出ます。"
                                   "元の語が分かれば、仮名リストの「（未入力）」の行をダブルクリックするか、記号を選んで［仮名化］を押すと、元の語（実名）を入れられます。\n"
                                   "このまま保存しますか？", parent=self)

    def _ask_pdf_path(self):
        # 画面の題は、画面の「書式付き（PDF）ファイル」の呼び方にそろえる（2026-10-26 班長指示）
        while True:
            path = filedialog.asksaveasfilename(parent=self, title="書式付き（PDF）ファイルの保存先", defaultextension=".pdf",
                                                filetypes=[("PDF", "*.pdf")],
                                                **start_in(*self.cfg.pdf_folders[:1]))
            if not path:
                return None
            path = Path(path)
            if path.parent.resolve() == Path(self.cfg.vamd_folder).resolve():
                messagebox.showwarning(APP_NAME, "構文ファイルのフォルダには、書式付きファイル（PDF。実名入り）を保存しないでください。"
                                       "AI がフォルダの中を読むと、実名の PDF に届いてしまいます。", parent=self)
                continue
            return path

    def on_open_folder(self):
        """［フォルダーを開く］：PDF の保存先をエクスプローラー（Mac では Finder）で開き、その PDF を選んだ状態にする
        （2026-12-14 班長決定）。"""
        path = os.path.abspath(self.session.pdf_path)
        if not os.path.exists(path):
            messagebox.showwarning(APP_NAME, f"書式付きファイル（PDF）が見つかりません。移したか、名前を変えた可能性があります。\n{path}",
                                   parent=self)
            return
        try:
            # explorer は、パスだけを " " で囲んだ形でないと、空白や「,」のあるパスを正しく読まない
            subprocess.Popen(f'explorer /select,"{path}"' if os.name == "nt" else ["open", "-R", path])
        except OSError as e:
            self.errors.record(e, "フォルダーを開く")
            messagebox.showerror(APP_NAME, f"フォルダーを開けませんでした。\n{errors.describe(e)}", parent=self)

    def on_print(self):
        """印刷の画面で選んだページを、プリンターに実際のサイズ（A4）で印刷する。保存していない変更があれば、先に保存する
        （印刷したものと、保存した書式付きファイル〔PDF〕が違わないように。2026-10-26 班長指示。それまでは保存しなくても
        印刷できた）。保存をやめたら印刷しない。白紙のまま変えていない間は、何もしない（［印刷］を押せない。Ctrl+P も
        効かせない。2026-11-24 班長指摘）。"""
        if self.is_blank():
            return
        if not printing.available():
            # Windows だけ（Mac などでは［印刷］を押せない。Ctrl+P も効かせない）。保存した PDF を、PDF のソフトで印刷する
            messagebox.showinfo(APP_NAME, "この PC では、VA Document から印刷できません。保存した PDF を開いて印刷してください。",
                                parent=self)
            return
        self.commit_cell()
        text = self.real_text()
        saved = ""
        if self.session.is_modified(text):
            if not self.on_save():                      # 記号・区切りの行の確かめも、保存のときに行う
                return
            text = self.real_text()
            # 保存したことは、印刷の知らせと一緒に下の欄に出す（印刷の途中の知らせで上書きされるため。2026-10-26 班長指摘）
            saved = f"版 {self.session.version} を保存し、"
        elif not self._guard_tokens(text):
            return
        try:
            with busy(self):
                data = self.session.preview_pdf(text)
        except Exception as e:
            self.errors.record(e, "印刷")
            messagebox.showerror(APP_NAME, f"印刷するページを組めませんでした。\n{errors.describe(e)}", parent=self)
            return
        # VA Document の「印刷」画面で選ぶ（2026-10-24 班長決定。Windows の新しい印刷画面の紛らわしい知らせを避ける）。
        # 印刷プレビューで、紙に出るものを確かめられる（2026-10-30 班長決定）
        choice = PrintDialog(self, data, printing.printers(), self._last_printer or printing.default_printer(),
                             printing.show_properties).result
        if choice is None:
            return
        name, mode, copies, page_list = choice
        self._last_printer = name

        def progress(done, total):
            self.status.configure(text=f"印刷しています（{done} / {total} ページ）…")
            self.update_idletasks()
        try:
            # 印刷の文書の名前は、Word と同じく PDF のファイル名（保存していなければ「VA Document」）。
            # 2026-10-23 班長決定（文書ID にしていたが、Microsoft Print to PDF で作った PDF の題名にもなるため改めた）
            doc_name = self.session.pdf_path.stem if self.session.pdf_path else APP_NAME
            with busy(self):
                n = printing.print_pdf(data, name, doc_name, mode, copies, page_list, progress=progress)
        except (printing.PrintError, OSError) as e:
            self.errors.record(e, "印刷")
            messagebox.showerror(APP_NAME, f"印刷できませんでした。\n{errors.describe(e)}", parent=self)
            self.status.configure(text="印刷できませんでした。")
            return
        self.status.configure(text=f"{saved}{n} ページをプリンターに送りました。")

