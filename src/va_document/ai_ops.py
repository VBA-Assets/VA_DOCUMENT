"""AI 連携：仮名化（選択範囲を仮名化・解除・一覧）、構文ファイルのコピー、AI の回答の取り込み、
外で書き換えられた構文ファイルの取り込み、「AI 連携」の欄を出す・隠す（［AI 連携］のチェック）。

メインの画面（app.MainWindow）の部品（mixin）。保存（on_save）は file_ops.FileMixin が持つ。
"""
import copy
from dataclasses import dataclass
from tkinter import TclError, filedialog, messagebox

from . import APP_NAME, clipboard, config, errors, vamd
from .dialogs import UNREGISTER, ChangedOutsideDialog, EntryDialog, LoadEntriesDialog
from .pseudonym import (KINDS, TOKEN_RE, NotRegistrable, is_token, normalize_token, standin_spans, token_at, token_label,
                        trim_selection)
from .undo import undoable

UNASSIGNED = "（未入力）"     # 仮名リストで、元の語のない記号の「元の語」の欄に出す字（Ver510）
# 元の語のない記号を知らせるときに添える、元の語の入れ方（Ver510）
HOW_TO_ASSIGN = "仮名リストの「（未入力）」の行をダブルクリックするか、記号を選んで［仮名化］を押すと、元の語（実名）を入れられます。"
from .recover import PdfMismatch
from .opening import OtherFileMissing


def entry_form(parent, session, selected="", entry=None, extra=()):
    """仮名化の画面（dialogs.EntryDialog）を開き、(result, plan) を返す。result は (元の語, 種別, 記号の字)・UNREGISTER・None。
    plan は、仮名リストにない語・記号のとき（entry が None）の session.BindPlan（ほかは None）。記号の字は自動で振らず、
    利用者が必ず選ぶ（2026-10-25 班長決定）。extra は、まだシートに入っていない字（表題などの画面の欄）。

    選んだ字に改行・タブがあるときは、画面を開かずに知らせて (None, None) を返す。"""
    selected = trim_selection(selected or "")
    if any(ord(c) < 32 for c in selected):
        messagebox.showerror(APP_NAME, "1つの段落の中で、文字だけを選んでください（改行・タブを含む範囲は仮名化できません）。",
                             parent=parent)
        return None, None
    d = session.dictionary
    if entry is not None:
        def planner(word, kind, letters):
            session.check_edit(entry.token, word, kind, letters)
            token = d.check_token(kind, letters, keep=entry)
            return "", token, token != entry.token
    else:
        sel_token = normalize_token(selected) if is_token(selected) else ""

        def planner(word, kind, letters):
            plan = session.plan_bind(selected, word, kind, letters, extra)
            # 選んだ記号に元の語を入れるときは、記号が文章にあるのが当たり前なので、解除した記号の確かめはしない
            # （前に別の語に使って解除していたときだけ確かめる）
            ask = plan.new and (plan.token != sel_token or d.released.get(plan.token) is not None)
            return plan.describe(), plan.token, ask
    result = EntryDialog(parent, d, selected, entry, planner).result
    if entry is not None or result is None or result == UNREGISTER:
        return result, None
    return result, session.plan_bind(selected, *result, extra)


def warn_taken_in(parent, origin, problems):
    """AI の回答を取り込んだ後に、確かめてもらう点 problems を知らせる（なければ何もしない）。"""
    if problems:
        messagebox.showwarning(APP_NAME, f"{origin}を取り込みました。次の点を確かめてください。\n\n"
                               + "\n\n".join(problems) + "\n\n取り込む前に戻すときは、Ctrl+Z を押してください。", parent=parent)


def source_notes(content, review):
    """状態の欄に出す、取り込んだ回答についての知らせ（前の版をもとにした回答・除いた行）。AI の画面が混ぜた内部の目印の行は、
    除いて知らせる（2026-10-25 班長決定）。"""
    notes = []
    if review.older:
        notes.append(f"前の版（版 {content.version}）をもとにした回答")
    if content.dropped:
        notes.append(f"AI の内部の目印と思われる行 {len(content.dropped)} 行（{content.dropped[0]}）を除きました")
    return notes


@dataclass
class DictionaryStep:
    """仮名化の登録・解除の1回分。Ctrl+Z・Ctrl+Y で一覧も一緒に戻すために覚える（メモリの中だけ）。
    Tk の元に戻すの記録には印を付けられないので、書き換えの前後の文章で見分ける。"""
    registered: bool    # True なら登録、False なら解除
    word: str
    kind: str
    token: str
    before: str         # 書き換える前の文章
    after: str          # 書き換えた後の文章
    snaps: tuple = None  # 仮名化の画面の［変更］：(前, 後) の (仮名リストの写し, session.capture_sheets)。Ctrl+Z・Ctrl+Y で、
    #                      仮名リストとほかのシートを、この写しに戻す（代わりの字の置き換え・記号への元の語の入力。Ver510）


class AiMixin:
    """AI 連携の操作（MainWindow に混ぜて使う）。テーブルの仮名化・回答の取り込みは table/ai_ops.py。"""

    def _refresh_dictionary(self):
        """仮名リストを作り直す。文書にある記号で元の語のないものも、「（未入力）」として灰色で並べる（Ver510。2026-12-18 班長決定）。"""
        rows = [(e.token, e.word, e.kind, ()) for e in self.session.dictionary.entries.values()]
        rows += [(t, UNASSIGNED, TOKEN_RE.fullmatch(t).group(1), ("unassigned",))
                 for t in self.session.unassigned_tokens(self._editor_raw())]
        self._shown_rows = rows
        self.tree.delete(*self.tree.get_children())
        for token, word, kind, tags in sorted(rows, key=lambda r: (KINDS.index(r[2]), r[0])):
            self.tree.insert("", "end", iid=token, values=(token, word, kind), tags=tags)
        self._sync_ai_area()

    def _editor_raw(self):
        """テキストのエディターの字（テーブルのシート・組み立ての途中なら None）。"""
        return None if "text" not in self.__dict__ or self.table_active() else self.raw_text()

    def _refresh_unassigned(self):
        """文章が変わった後に、仮名リストの「（未入力）」の行を合わせる（変わったときだけ作り直す）。"""
        if "tree" not in self.__dict__:
            return
        if set(self.session.unassigned_tokens(self._editor_raw())) != {r[0] for r in getattr(self, "_shown_rows", ()) if r[1] == UNASSIGNED}:
            self._refresh_dictionary()

    # ------------------------------------------------------------------
    # 「AI 連携」を出す・隠す（2026-11-24 班長決定。AI を使わない利用者のため）
    # ------------------------------------------------------------------

    def ai_shown(self):
        """「仮名化する語」の一覧と「AI 連携」の組を出しているか。"""
        return bool(self._dictionary_frame.winfo_manager())

    def on_toggle_ai(self):
        """リボンの［AI 連携］のチェックに合わせて、出す・隠す。出すかどうかは、この PC の設定に覚える。"""
        self.cfg.ai_visible = bool(self.ai_var.get())
        self._ai_forced = False
        config.save(self.cfg)
        self._sync_ai_area()

    def _sync_ai_area(self):
        """「仮名化する語」の一覧・「AI 連携」の組・エディターの右クリックの［選択範囲を仮名化…］を、出す・隠す。

        ・利用者がチェックを外していれば隠す（設定の ai_visible）。
        ・仮名化する語がある文書では、チェックに関わらず出し、チェックを外せなくする（どの語を伏せているかが見えないまま、
          AI に渡す・取り込むことがないように。方針の目的3）。語をすべて解除すれば外せるが、その文書の間は出したままにする。
        ・自動で出したのは、その文書の間だけ。［閉じる］・［開く］で別の文書になったら、利用者が選んでいた形に戻す
          （設定は書き換えない。app._load_text が _ai_forced を戻す）。
        """
        own = self.__dict__
        if "_dictionary_frame" not in own or "ai_check" not in own or "_editor_frame" not in own:
            return                      # 組み立ての途中
        has_words = bool(self.session.dictionary.entries)
        if has_words:
            self._ai_forced = True
        show = self.cfg.ai_visible or own.get("_ai_forced", False)
        self.ai_var.set(show)
        self.ai_check.configure(state="disabled" if has_words else "normal")
        if "editor_menu" in own:
            self._set_editor_menu_ai(show)
        if show == self.ai_shown():
            return
        if show:
            self._add_list_pane()
            self._ai_box.pack(before=self.ribbon, **self.AI_BOX_PACK)
        else:
            self._work_rows.forget(self._dictionary_frame)
            self._ai_box.pack_forget()
        self.after_idle(self._align_ribbon_heights)

    def on_register(self):
        """［選択範囲を仮名化］（テキスト）。選んだ字で仮名化の画面を開く（何も選んでいなければ、空の画面。Ver510）。"""
        selected = trim_selection(self._selection()) or self._select_token_at_cursor()
        self.open_entry(selected, self.session.dictionary.find(selected) if selected else None)

    def _select_token_at_cursor(self):
        """字を選ばずに［仮名化］を押したとき、カーソルが記号の上にあれば、その記号を選んで返す（2026-12-18 班長指示）。
        なければ ""。"""
        line, col = map(int, self.text.index("insert").split("."))
        span = token_at(self.text.get(f"{line}.0", f"{line}.end"), col)
        if span is None:
            return ""
        self.text.tag_add("sel", f"{line}.{span[0]}", f"{line}.{span[1]}")
        return self.text.get(f"{line}.{span[0]}", f"{line}.{span[1]}")

    def open_entry(self, selected="", entry=None):
        """仮名化の画面を開き、答えに合わせて、仮名化・元の語と記号の変更・解除をする（テキストとテーブルで共通。Ver510）。"""
        if self.table_active():
            self.table_pane.grid.commit_edit()
        result, plan = entry_form(self, self.session, selected, entry)
        if result is None:
            return
        if result == UNREGISTER:
            self.dispatch("_unregister", entry.token)
        elif entry is not None:
            self._apply_edit(entry, result)
        else:
            self.dispatch("apply_bind", plan)

    def apply_bind(self, plan):
        """仮名化の画面の［変更］（仮名リストにない語・記号。テキスト）。代わりの字・記号をエディターで置き換え、ほかのシートも
        置き換えて、元の語を仮名リストに入れる。Ctrl+Z 1回で、置き換えと仮名リストを一緒に戻す（ほかのシートも、写しで戻す）。"""
        before = self.raw_text()
        snap = (copy.deepcopy(self.session.dictionary), self.session.capture_sheets())
        # 選んだ記号に元の語を入れるだけのときも、その記号を置き換え直して、Ctrl+Z の記録に残す（字は変わらない）
        target = plan.standin or (plan.token if plan.new else "")
        spans = standin_spans(before, target) if target else []
        with undoable(self.text):
            for a, b in reversed(spans):
                self.text.delete(f"1.0+{a}c", f"1.0+{b}c")
                self.text.insert(f"1.0+{a}c", plan.token)
            self.session.bind(plan, skip=self.session.sheet)
            self._after_dictionary_change()  # エディターの元の語を、すべて記号に置き換える
        if spans or self.raw_text() != before:
            self._redo_steps.clear()
            after = (copy.deepcopy(self.session.dictionary), self.session.capture_sheets())
            self._undo_steps.append(DictionaryStep(True, plan.word, plan.kind, plan.token, before, self.raw_text(),
                                                   (snap, after)))
        self.text.edit_modified(False)
        self._update_title()
        self.status.configure(text=plan.done())

    def _note_dictionary_step(self, registered, word, kind, token, before):
        self._redo_steps.clear()
        if self.raw_text() != before:    # 記号の中の字を選んだときなど、書き換わる語がなければ、Ctrl+Z の記録もない
            self._undo_steps.append(DictionaryStep(registered, word, kind, token, before, self.raw_text()))

    def on_undo(self, event=None):
        """Ctrl+Z。仮名化の登録・解除まで戻ったら、一覧の語も一緒に戻す（2026-11-01 班長決定）。記号に置き換えた
        ところだけを戻すと、次に組み直すときにまた記号になって先へ戻れないので、続けてその前の操作も戻す。"""
        had_word = self.session.dictionary.spans(self.raw_text())
        self._undo_once()
        if not had_word and self.session.dictionary.spans(self.raw_text()):
            self._undo_once()
        return "break"

    def on_redo(self, event=None):
        """Ctrl+Y。on_undo の逆。"""
        had_word = self.session.dictionary.spans(self.raw_text())
        self._redo_once()
        if not had_word and self.session.dictionary.spans(self.raw_text()):
            self._redo_once()
        return "break"

    def _undo_once(self):
        before = self.raw_text()
        self.text.edit_separator()      # Tk の <<Undo>> と同じく、前後を区切る（戻した所に、次の直しが混ざらないように）
        try:
            self.text.edit_undo()
        except TclError:
            return                      # 戻す操作がない
        finally:
            self.text.edit_separator()
        step = self._undo_steps[-1] if self._undo_steps else None
        if step is None or before != step.after or self.raw_text() != step.before:
            return
        self._redo_steps.append(self._undo_steps.pop())
        self._apply_step(step, not step.registered)

    def _redo_once(self):
        before = self.raw_text()
        try:
            self.text.edit_redo()
        except TclError:
            return                      # やり直す操作がない
        step = self._redo_steps[-1] if self._redo_steps else None
        if step is None or before != step.before or self.raw_text() != step.after:
            return
        self._undo_steps.append(self._redo_steps.pop())
        self._apply_step(step, step.registered)

    def _apply_step(self, step, register):
        """Ctrl+Z・Ctrl+Y で戻した文章に合わせて、一覧の語を足す・除く。除くときは解除と同じ処理を通す（語が文章に
        残っていると、保存するときに知らせる）。仮名化の画面の［変更］は、写しに戻す。"""
        if step.snaps is not None:
            dictionary, sheets = step.snaps[1 if register else 0]
            self.session.dictionary = copy.deepcopy(dictionary)
            self.session.put_back_sheets(sheets)
            if step.word not in step.snaps[0][0].entries:
                # 新しく入れた元の語は、解除と同じく覚える（文章に実名のまま残れば、保存するときに知らせる）
                if register:
                    self.session.released.pop(step.word, None)
                else:
                    self.session.released[step.word] = None
            self._after_dictionary_change(tokenize=False)
            self.status.configure(text=f"「{step.word}」を {step.token} として仮名化しました。" if register else
                                  f"「{step.word}」（{step.token}）の仮名化を解除しました。")
            return
        if register:
            self.session.dictionary.register(step.word, step.kind, token_label(step.token))
            message = f"「{step.word}」を {step.token} として仮名化しました。"
        else:
            self.session.unregister(step.token)
            message = f"「{step.word}」（{step.token}）の仮名化を解除しました。"
        self._after_dictionary_change(tokenize=False)
        self.status.configure(text=message)

    def _after_dictionary_change(self, tokenize=True):
        """仮名化した語を登録・変更・解除した後に、ほかのシート・一覧・エディター・確認表示・題を新しくする。tokenize なら、
        エディターに実名のまま残っている仮名化した語を記号にする（解除・Ctrl+Z のときは要らない）。"""
        self._refresh_dictionary()
        self.session.pseudonymize_sheets()
        if self.table_active():
            self.table_pane.changed()
            return
        if tokenize:
            self._tokenize_editor()
        self._highlight()
        self._render_preview()
        self._refresh_navigation()      # シートの名前・ほかのシートの見出しの語も変わる
        self._update_title()

    def _unregister(self, token):
        before = self.raw_text()
        e = self.session.dictionary.find(token)
        if e:
            # エディターの記号を、先に元の語に戻す（解除した語が記号のまま残らないように）
            self._replace_in_editor(token, e.word)
        e = self.session.unregister(token)
        self._after_dictionary_change(tokenize=False)
        if e:
            self._note_dictionary_step(False, e.word, e.kind, e.token, before)
            self.status.configure(text=f"「{e.word}」（{e.token}）の仮名化を解除しました。")

    def on_edit_entry(self):
        """一覧の行をダブルクリックしたとき、仮名化の画面を開く（2026-10-25 班長決定。Ver510 で［選択範囲を仮名化］と同じ画面にした）。
        「（未入力）」の行は、その記号を選んだものとして開く（記号に元の語を入れる）。"""
        sel = self.tree.selection()
        if not sel:
            return
        e = self.session.dictionary.find(sel[0])
        self.open_entry("" if e is not None else sel[0], e)

    def _apply_edit(self, e, chosen):
        """仮名リストにある語 e の記号と元の語を変える（2026-10-25 班長決定）。元の語を直すと文章の中のその記号がすべて新しい語に
        なり、新しい語がエディターに実名のままあれば記号にする。記号を変えると、エディターの記号も変える（前の記号を別の語に
        付けるときは、画面で確かめる）。"""
        table = self.table_active()
        if table:                           # テーブルでは、一覧も Ctrl+Z で戻せる
            self.table_pane.grid.commit_edit()
            self.table_pane.begin_change()
        try:
            old_word, old_token = self.session.edit(e.token, *chosen)
        except NotRegistrable as err:
            if table:
                self.table_pane.drop_change()
            messagebox.showerror(APP_NAME, str(err), parent=self)
            return
        if not table:
            # 語か記号が変わると、覚えている登録・解除を戻せなくなる（Ctrl+Z で一覧は戻らない）
            self._undo_steps.clear()
            self._redo_steps.clear()
            if old_token != e.token:
                self._replace_in_editor(old_token, e.token)
        self._after_dictionary_change()  # 新しい語をエディターに打ってあれば、記号にする
        self.tree.selection_set(e.token)
        changes = []
        if old_token != e.token:
            changes.append(f"記号を {old_token} から {e.token} に")
        if old_word != e.word:
            changes.append(f"元の語を「{old_word}」から「{e.word}」に")
        self.status.configure(text=("、".join(changes) + "変えました。") if changes else "変えていません。")

    def on_load_entries(self):
        """［ファイルから読み込む］：同じ案件の書式付きファイル（PDF）か構文ファイルを選び、その文書の仮名化した語を、今の
        一覧に足す（2026-10-29 班長決定。検討_仮名化した語の読み込み.md）。対応表は、開き直すときと同じく PDF と構文ファイルを
        突き合わせてメモリの中で作り直す（クリップボード・ファイルに出さない）。食い違いが1つでもあれば何も読み込まず、
        読み込む前に一覧を見せて確かめる。選んだファイルの場所は覚えない。"""
        self.commit_cell()
        path = filedialog.askopenfilename(parent=self, title="仮名化する語を読み込むファイル",
                                          filetypes=[("書式付きファイル・構文ファイル", f"*.pdf *{vamd.EXTENSION}"),
                                                     ("書式付きファイル（PDF）", "*.pdf"),
                                                     ("構文ファイル", f"*{vamd.EXTENSION}")])
        if not path:
            return
        try:
            try:
                vamd_path, pdf_path = self.session.other_files(path)
            except OtherFileMissing as e:
                msg = ("この書式付きファイル（PDF）の構文ファイルが、構文ファイルのフォルダに見つかりません。構文ファイルを選びますか？"
                       if e.kind == "vamd" else
                       "この構文ファイルの書式付きファイル（PDF）が、これまでに保存したフォルダに見つかりません。PDF を選びますか？")
                if not messagebox.askyesno(APP_NAME, msg + "\n（仮名化する語は、PDF と構文ファイルの両方から作り直します）",
                                           parent=self):
                    return
                other = self.ask_other_file(e.kind)
                if other is None:
                    return
                vamd_path, pdf_path = (other, e.found) if e.kind == "vamd" else (e.found, other)
            loaded = self.session.entries_from(vamd_path, pdf_path, self.real_text())
        except vamd.NoSeparator as e:
            self.errors.record(e, "仮名化する語の読み込み")
            messagebox.showerror(APP_NAME, f"構文ファイルとして読めません。\n{e}", parent=self)
            return
        except (PdfMismatch, OSError, ValueError) as e:
            self.errors.record(e, "仮名化する語の読み込み")
            messagebox.showerror(APP_NAME, f"読み込めませんでした。\n{errors.describe(e)}", parent=self)
            return
        plan = loaded.plan
        if plan.conflicts:
            lines = "\n".join("　" + why for _, why in plan.conflicts[:10])
            more = f"\n　ほか {len(plan.conflicts) - 10} 語" if len(plan.conflicts) > 10 else ""
            messagebox.showwarning(APP_NAME, f"この文書の仮名化する語と食い違うため、読み込みませんでした（{loaded.pdf_path.name}）：\n"
                                   f"{lines}{more}\n\n同じ案件のファイルなら、この文書の一覧（ダブルクリックで編集）を直してから、"
                                   "もう一度読み込んでください。", parent=self)
            return
        if not plan.add:
            messagebox.showinfo(APP_NAME, f"新しく読み込む語はありません（{loaded.pdf_path.name}。同じ語 {len(plan.same)} 語）。",
                                parent=self)
            return
        if not LoadEntriesDialog(self, loaded).ok:
            return
        if self.table_active():
            self.table_pane.begin_change()
        n = self.session.merge_entries(loaded)
        self._after_dictionary_change()     # エディターの読み込んだ語を、記号に置き換える
        self.status.configure(text=f"{loaded.pdf_path.name} の文書から、仮名化する語を {n} 語読み込みました。")

    def on_copy_vamd(self):
        """構文ファイルの中身をクリップボードに写す（直していれば、先に保存する）。"""
        self.commit_cell()
        text = self.real_text()
        saved = ""
        if self.session.is_modified(text) or self.session.version == 0 or not self.session.vamd_path.exists():
            if not messagebox.askyesno(APP_NAME, "構文ファイルをコピーする前に、書式付きファイル（PDF）と構文ファイルを保存します。"
                                       "よろしいですか？", parent=self):
                return
            if not self.on_save():
                return
            # 保存したことも、コピーの知らせと一緒に下の欄に出す（2026-10-26 班長指摘）
            saved = f"版 {self.session.version} を保存し、"
        data = self.session.vamd_path.read_text(encoding="utf-8")
        self.clipboard_clear()
        self.clipboard_append(data)
        only = "今のシートの、" if len(self.session.sheets) > 1 else ""
        self.status.configure(text=f"{saved}{only}AI に渡す構文ファイル（仮名化済み）の中身をコピーしました。AI のチャット画面に貼り付けてください。")

    def on_copy_path(self):
        """構文ファイルのフルパスをクリップボードに写す（2026-10-24 班長指示）。保存していなければ写さない。"""
        if not self.session.version:
            return
        path = str(self.session.vamd_path)
        self.clipboard_clear()
        self.clipboard_append(path)
        self.status.configure(text=f"構文ファイルのパスをコピーしました：{path}")

    def on_import(self):
        """［貼り付け］：クリップボードの AI の回答を、確認の画面なしでエディターに取り込む（2026-10-23 班長決定）。回答に2つ以上の
        シートがあれば、すべて取り込む（同じシートが2つあれば、前のもの）。"""
        clip = clipboard.peek(self).text           # コピーしたファイルのときは ""（パスを回答として読まない）
        if not vamd.has_separator(clip) and "==== VA Document" not in clip:
            messagebox.showinfo(APP_NAME, "クリップボードに AI の回答がありません。\n"
                                "AI の画面で、回答のコードブロックのコピーボタンを押してから、［貼り付け］を押してください"
                                "（回答の最初の行に「==== VA Document 文書ID …」の区切りの行が要ります）。", parent=self)
            return
        self.commit_cell()
        answers = {}
        try:
            for text in vamd.split_answers(clip):
                s = self.session.sheets[self.session.sheet_for_answer(text)]
                answers.setdefault(s.number, (s, text))
        except (vamd.NoSeparator, vamd.OtherDocument) as e:
            self._refuse_answer(e)
            return
        self.take_in(list(answers.values()), "AI の回答")

    def _refuse_answer(self, e):
        self.errors.record(e, "AI の回答の取り込み")
        messagebox.showerror(APP_NAME, f"取り込めません。\n{e}", parent=self)

    def take_in(self, answers, origin, taken=()):
        """AI の回答（または外で書き換えられた構文ファイル）を取り込み、保存する。answers は (シート, 中身) の並びで、シートごとに
        そのシートに切り替えて取り込み、すべて取り込んでから1回だけ保存する（1つずつ保存すると、まだ取り込んでいない構文ファイルを
        上書きするため）。taken は、外で書き換えられた中身を取り込んだシートの番号（保存するときに、改めて尋ねない）。
        取り込んで保存できたら True。"""
        if self._refuse_view_only():
            return False
        notes = []
        for s, text in answers:
            self.show_sheet(self.session.sheets.index(s))
            try:
                got = self.dispatch("put_answer", text, origin)
            except (vamd.NoSeparator, vamd.OtherDocument) as e:
                self._refuse_answer(e)
                return False
            notes.append((f"「{self.session.sheet_name(s)}」：" if len(answers) > 1 else "") + "、".join(got))
        saved = self.on_save(taken, allow_unknown=True)
        head = f"{origin}を取り込み、版 {self.session.version} を保存しました。" if saved else \
            f"{origin}を取り込みました（まだ保存していません）。"
        self.status.configure(text=head + "　" + "　".join(notes) + "。Ctrl+Z で取り込む前に戻せます。")
        return saved

    def put_answer(self, answer_text, origin):
        """AI の回答（または外で書き換えられた構文ファイル）を、エディターに入れる（テーブルは table/ai_ops.py）。

        ・文書ID が違う・区切りの行がないときは、入れずに例外を出す。
        ・変わった段落・増えた段落は、エディターの右端に青い線を付けて示す（次に取り込むまで残る）。
        ・記号・配置の記号の問題と、消えた段落は、あるときだけ知らせる。Ctrl+Z 1回で元に戻せる。
        状態の欄に出す知らせの並びを返す。
        """
        text = self.real_text()
        content, r = self.session.review_answer(answer_text, text)
        new_text = self.session.apply_answer(content)
        self._replace_undoable(self.session.body(new_text))      # エディターは仮名のまま
        self.text.tag_remove("changed", "1.0", "end")
        for k in r.changed_lines:
            self.text.tag_add("changed", f"{k + 1}.0", f"{k + 1}.end+1c")
        if r.changed_lines:
            self.text.see(f"{r.changed_lines[0] + 1}.0")
        problems = []
        if r.unknown_tokens:
            problems.append("仮名化する語の一覧にない記号（記号のまま入れました）：" + "、".join(r.unknown_tokens) + "\n" + HOW_TO_ASSIGN)
        if r.lost_tokens:
            problems.append("前の文章にあって、なくなった記号：" + "、".join(r.lost_tokens))
        if r.lost_marks:
            problems.append("なくなった配置などの記号：\n" + "\n".join(f"　{m}　{ln[:40]}" for m, ln in r.lost_marks[:10]))
        if r.unknown_images:
            problems.append("この文書にない画像の番号（画像のない枠になります）："
                            + "、".join(f"[IMAGE {n}]" for n in r.unknown_images))
        if r.added_images:
            problems.append("増えた画像の行（同じ画像を2か所に置きます）：" + "、".join(f"[IMAGE {n}]" for n in r.added_images))
        if r.footnotes:
            problems.append("脚注の記号（VA Documentは脚注を組めないため、記号は字のまま PDF に出ます。"
                            "本文の括弧書きなどに直してください）：" + "、".join(r.footnotes))
        if r.removed:
            restored = [self.session.dictionary.restore(ln)[0] for ln in r.removed]
            more = f"\n　ほか {len(restored) - 10} 段落" if len(restored) > 10 else ""
            problems.append(f"消えた段落（{len(restored)}）：\n" + "\n".join(f"　{ln[:50]}" for ln in restored[:10]) + more)
        warn_taken_in(self, origin, problems)
        notes = [f"変わった・増えた段落 {len(r.changed_lines)}（右の青い線）"]
        if r.removed:
            notes.append(f"消えた段落 {len(r.removed)}")
        return notes + source_notes(content, r)

    def _ask_outside(self, sheets, at_save):
        """構文ファイルが外で書き換えられたシート sheets について、どうするかを尋ねる（ChangedOutsideDialog の result）。2つ以上
        あるときも、まとめて1回だけ尋ねる。"""
        s = self.session
        if s.sheet not in sheets:
            self.show_sheet(s.sheets.index(sheets[0]))      # ほかのシートなら、そのシートを見せてから尋ねる
        names = [s.sheet_name(x) for x in sheets] if len(s.sheets) > 1 else []
        return ChangedOutsideDialog(self, at_save, names).result

    def _import_outside(self, sheets, taken=()):
        """シート sheets の、外で書き換えられた構文ファイルの中身を、［貼り付け］と同じく取り込み、保存する。取り込めないものが
        1つでもあれば、どれも取り込まない（保存すると、そのファイルを上書きするため）。"""
        self.commit_cell()
        answers = [(s, self.session.outside_vamd_text(s)) for s in sheets]
        try:
            for s, text in answers:
                if self.session.sheets[self.session.sheet_for_answer(text)] is not s:
                    raise vamd.OtherDocument(f"シート「{self.session.sheet_name(s)}」の構文ファイルが、別のシートの中身に書き換えられています。")
        except (vamd.NoSeparator, vamd.OtherDocument) as e:
            self._refuse_answer(e)
            return False
        return self.take_in(answers, "構文ファイル（外で書き換えたもの）", [*taken, *(s.number for s in sheets)])

    def _on_focus_in(self, event=None):
        """VA Documentの画面に戻ったとき、構文ファイルが外で書き換えられていれば、取り込むかを尋ねる
        （取り込まないと答えた中身については、もう一度は尋ねない。保存するときには、改めて尋ねる）。"""
        if self._focus_job is None:
            self._focus_job = self.after(300, self._check_outside)

    def _check_outside(self):
        self._focus_job = None
        # 確認の画面・メニュー・選択欄の一覧を開いている間（入力を握る部品があるとき）は、見に行かない。握っている部品は、
        # 名前の字だけで確かめる（grab_current は部品を探すので、選択欄の一覧のような Tk の中だけの部品だと KeyError に
        # なっていた。2026-11-24、班長の PC の誤りの記録で見つけた。Ver304 からあった）
        if self._checking_outside or self.tk.call("grab", "current"):
            return
        s = self.session
        if s.read_only:
            return
        try:
            stamps = {x.number: s.outside_stamp(x) for x in s.outside_sheets()}
        except OSError:
            return
        sheets = [x for x in s.sheets if x.number in stamps and stamps[x.number] != self._declined_stamps.get(x.number)]
        if not sheets:
            return
        self._checking_outside = True
        try:
            if self._stop_if_saved_elsewhere():
                self._declined_stamps.update(stamps)
                return
            choice = self._ask_outside(sheets, at_save=False)
            self._declined_stamps.update(stamps)
            if choice == "import":
                self._import_outside(sheets)
        finally:
            self._checking_outside = False
