"""AI 連携のうち、テーブルだけのもの：セルの仮名化・解除（複数のセルをまとめて行うものも）と、AI の回答の表への取り込み。
仮名リスト・構文ファイルのコピー・外での書き換えは、文書の画面の ai_ops.py（テキストと共通）。

メインの画面（app.MainWindow）の部品（mixin）。
"""
from tkinter import TclError, messagebox

from ..ai_ops import HOW_TO_ASSIGN, UNREGISTER, entry_form, source_notes, warn_taken_in
from ..pseudonym import TOKEN_RE, NotRegistrable, is_token, replace_standin, token_at, tokens_in, trim_selection
from . import APP_NAME, marks
from .cells import address
from .dialogs import RegisterManyDialog


class AiMixin:

    # ---------- 仮名化 ----------

    def _selected_word(self):
        """仮名化する語：セルの入力欄で字を選んでいれば、その字。そうでなければ、今のセルの字（記号を除いたもの）。"""
        ed = self.grid.editor
        if ed is not None:
            span = None if self.show_marks() else self.grid.cell_edit.selected_range()
            if span:
                return ed.get(*span)            # 隠した記号の際まで選んだ範囲を、見える字に合わせる
            try:
                return ed.get("sel.first", "sel.last")
            except TclError:
                pass
            # 字を選んでいなくても、カーソルが記号の上にあれば、その記号を選ぶ（テキストと同じ。2026-12-18 班長指示）
            line, col = map(int, ed.index("insert").split("."))
            span = token_at(ed.get(f"{line}.0", f"{line}.end"), col)
            if span is not None:
                ed.tag_add("sel", f"{line}.{span[0]}", f"{line}.{span[1]}")
                return ed.get(f"{line}.{span[0]}", f"{line}.{span[1]}")
            return marks.plain(self.grid.editor_text())
        return marks.plain(self.current_sheet.text(*self.grid.cursor))

    def on_register(self):
        """［選択範囲を仮名化…］。複数のセルを選んでいれば、選んだセル（字のあるもの）のすべてが仮名化されていれば解除し、そう
        でなければ選んだセルの字のすべてを仮名化する（どちらも 2026-11-29 班長指示）。セルを1つ選んだとき・セルの入力欄で字を
        選んだときは、テキストと同じ仮名化の画面を開く（Ver510。2026-12-18 班長決定）。ただし、記号とほかの字の混じったセルを
        1つ選んだときは、これまでどおり、そのセルの記号の解除を尋ねる。"""
        g = self.grid
        if g.editor is None:
            if len(g.selected_cells()) > 1:
                tokens = self._cell_tokens()
                if tokens:
                    self._unregister_cells(tokens)
                else:
                    self._register_cells()
                return
            tokens = self._cell_tokens()
            if tokens and not is_token(self._selected_word()):
                self._unregister_cells(tokens)
                return
        selected = trim_selection(self._selected_word())
        begun = g.editor is not None
        if begun:
            # 入力中の字は、表に入れてから画面を開く（置き換える所の数に入るように。Ctrl+Z 1回で、入力と仮名化を一緒に戻す）
            text, cell = g.editor_text(), g.cursor
            g.cancel_edit()
            self.begin_change(others=True)
            self.current_sheet.set_text(*cell, text)
        entry = self.session.dictionary.find(selected) if selected else None
        result, plan = entry_form(self, self.session, selected, entry)
        if plan is not None:
            self.apply_bind(plan, begun=begun)
            return
        if begun:
            self.changed()                        # 入れた字だけを残す（字が変わっていなければ、Ctrl+Z の記録から外す）
            if self._undo and self._undo[-1][0].cells == self.current_sheet.cells:
                self.drop_change()
        if result == UNREGISTER:
            self._unregister(entry.token)
        elif result is not None:
            self.win._apply_edit(entry, result)

    def apply_bind(self, plan, begun=False):
        """仮名化の画面の［変更］（仮名リストにない語・記号。テーブル）。代わりの字・記号を、すべてのシートで置き換え、元の語を
        仮名リストに入れる。Ctrl+Z 1回で、置き換えと仮名リスト・ほかのシートを一緒に戻す。begun なら、Ctrl+Z の記録は始めてある。"""
        self.grid.commit_edit()
        if not begun:
            self.begin_change(others=True)
        self.session.bind(plan)
        self.session.pseudonymize_sheets()        # 表の元の語を、すべて記号に置き換える
        self.win._refresh_dictionary()
        self.changed(plan.done())

    def _cell_words(self):
        """選んだセルの字（記号を除いたもの）のうち、仮名化する語（同じ字は1つ）と、仮名化しないセルの理由ごとの番地。"""
        s, d = self.current_sheet, self.session.dictionary
        words, skipped = {}, {}
        for r, c in sorted(self.grid.selected_cells()):
            word = trim_selection(marks.plain(s.text(r, c)))
            if not word or word in d.entries or TOKEN_RE.fullmatch(word):
                continue                    # 空のセル・仮名化しているセル
            if "\n" in word:
                skipped.setdefault("改行のあるセル", []).append(address(r, c))
                continue
            if TOKEN_RE.search(word):
                skipped.setdefault("記号の混じったセル", []).append(address(r, c))
                continue
            try:
                d.check(word)
            except NotRegistrable:
                skipped.setdefault("仮名化できない字のセル", []).append(address(r, c))
                continue
            words[word] = None
        return list(words), skipped

    def _register_cells(self):
        """選んだ複数のセルの字を、まとめて仮名化する。字が1種類なら記号は1つ、2種類以上なら、記号の字の後ろに乱数の枝番を
        付ける（仮名どうしの関連を推し量られないように）。"""
        words, skipped = self._cell_words()
        note = "".join(f"\n{why}は、仮名化していません（{'・'.join(cells[:8])}"
                       f"{f' ほか {len(cells) - 8} セル' if len(cells) > 8 else ''}）。セルの中の語を選んで仮名化してください。"
                       for why, cells in skipped.items())
        if not words:
            messagebox.showinfo(APP_NAME, "選んだセルに、仮名化する字がありません。" + note, parent=self)
            return
        d = self.session.dictionary
        if len(words) == 1:                       # 字が1種類なら、セルを1つ選んだときと同じ仮名化の画面（Ver510）
            result, plan = entry_form(self, self.session, words[0])
            if plan is None:
                return
            self.apply_bind(plan)
            if note:
                messagebox.showinfo(APP_NAME, plan.done() + note, parent=self)
            return
        chosen = RegisterManyDialog(self, words, d).result
        if chosen is None:
            return
        self.begin_change()
        d.register_branched(words, *chosen)
        message = f"{len(words)} 種類の字を、乱数の枝番を付けた記号で仮名化しました。"
        self.session.pseudonymize_sheets()        # 表の同じ語を、すべて記号に置き換える
        self.win._refresh_dictionary()
        self.changed(message)
        if note:
            messagebox.showinfo(APP_NAME, message + note, parent=self)

    def _selected_texts(self):
        """選んだ範囲の、字のあるセルの字（番地の順。絞り込みで隠れた行は除く。右クリックのたびに使う）。"""
        s = self.current_sheet
        return [s.cells[key] for key in self.grid.sel.filled_cells(s)]

    def selected_tokens(self):
        """選んだ範囲のセルにある記号の並び（同じものは1つ）。"""
        return list(dict.fromkeys(t for text in self._selected_texts() for t in tokens_in(text)))

    def _cell_tokens(self):
        """選んだセル（字のあるもの）のすべてに記号があれば、その記号の並び（同じものは1つ）。記号のないセルがあるか、字の
        あるセルがなければ None。"""
        texts = self._selected_texts()
        if not texts or not all(tokens_in(text) for text in texts):
            return None
        return self.selected_tokens()

    def on_unregister_cells(self):
        """右クリックの［選択範囲の仮名化を解除…］。記号のないセルが混じっていても、選んだ範囲の記号を解除する。"""
        self.grid.commit_edit()
        tokens = self.selected_tokens()
        if not tokens:
            messagebox.showinfo(APP_NAME, "選んだ範囲に、仮名化した語がありません。", parent=self)
            return
        self._unregister_cells(tokens)

    def _unregister_cells(self, tokens):
        """選んだ範囲の記号の仮名化を、まとめて解除する（確かめてから）。解除は、選んだセルだけでなく、表の同じ記号のすべてに
        効く（一部だけ実名に戻すと、戻した実名が構文ファイルに残り、AI に渡るため）。"""
        d = self.session.dictionary
        entries = [e for e in map(d.find, tokens) if e is not None]
        if not entries:
            messagebox.showinfo(APP_NAME, "選んだセルの記号は、元の語が分からないため、解除できません。", parent=self)
            return
        if len(entries) == 1:
            question = f"「{entries[0].word}」は {entries[0].token} として仮名化しています。仮名化を解除しますか？"
        else:
            listed = "\n".join(f"{e.token}　{e.word}" for e in entries[:12])
            more = f"\nほか {len(entries) - 12} 個" if len(entries) > 12 else ""
            question = f"次の {len(entries)} 個の仮名化を解除しますか？\n\n{listed}{more}"
        question += "\n\nすべてのシートの同じ記号が、元の語に戻ります（Ctrl+Z で元に戻せます）。"
        if not messagebox.askyesno(APP_NAME, question, parent=self):
            return
        if len(entries) == 1:
            self._unregister(entries[0].token)
            return
        self.begin_change()
        for e in entries:
            self.session.unregister(e.token)        # 表の記号を、元の語に戻す
        self.win._refresh_dictionary()
        self.changed(f"{len(entries)} 個の仮名化を解除しました。")

    def register_in_dialog(self, dialog, selected, text):
        """表題・ヘッダー・フッターの画面で選んだ語を仮名化し、仮名化した後の欄の字を返す（しなければ None）。"""
        word = trim_selection(selected)
        if not word:
            messagebox.showinfo(APP_NAME, "仮名化する語を、欄の中で選んでから押してください。", parent=dialog)
            return None
        d = self.session.dictionary
        if d.find(word) is None:
            result, plan = entry_form(dialog, self.session, word, extra=[text])
            if plan is None:
                return None
            self.apply_bind(plan)                 # 表・表題・ヘッダー・フッターの同じ語を、すべて記号に置き換える
            if plan.standin:
                text = replace_standin(text, plan.standin, plan.token)
        return self.session.dictionary.pseudonymize(text)

    def _unregister(self, token):
        self.grid.commit_edit()
        self.begin_change()
        e = self.session.unregister(token)      # 表の記号を、元の語に戻す
        self.win._refresh_dictionary()
        if e:
            self.changed(f"「{e.word}」（{e.token}）の仮名化を解除しました。")

    # ---------- AI の回答の取り込み ----------

    def put_answer(self, answer_text, origin):
        """AI の回答（または外で書き換えられた構文ファイル）を表に取り込む（ai_ops.take_in から呼ぶ）。Ctrl+Z 1回で元に戻せる。状態の
        欄に出す知らせの並びを返す。"""
        content, r = self.session.review_table(answer_text)
        self.begin_change()
        self.session.apply_table(content)
        self.grid.set_sheet(self.current_sheet)
        self.grid.changed_marks = {key for key in r.changed_cells if isinstance(key, tuple)}
        self.win._refresh_dictionary()
        problems = []
        if r.unknown_tokens:
            problems.append("仮名化する語の一覧にない記号（記号のまま入れました）：" + "、".join(r.unknown_tokens) + "\n" + HOW_TO_ASSIGN)
        if r.lost_tokens:
            problems.append("前の表にあって、なくなった記号：" + "、".join(r.lost_tokens))
        if r.lost_marks:
            problems.append("配置などの記号が変わったセル：\n" + "\n".join(f"　{a}　{t[:30]}" for a, t in r.lost_marks[:10]))
        if r.structure:
            name = self.session.sheet_name(self.session.sheet)
            problems.append("表の形の変わったところ：\n" + "\n".join(f"　シート「{name}」{t}" for t in r.structure[:10]))
        if r.removed_cells:
            more = f"\n　ほか {len(r.removed_cells) - 10} セル" if len(r.removed_cells) > 10 else ""
            problems.append(f"字がなくなったセル（{len(r.removed_cells)}）：\n" + "\n".join(
                f"　{a}　{self.session.dictionary.restore(t)[0][:30]}" for a, t in r.removed_cells[:10]) + more)
        for numbers, what in ((r.lost_images, "なくなった図の記号（PDF からも消えます）"),
                              (r.new_images, "前の表にない図の記号（AI が作ったものです。図のデータがないので、プレビューに枠だけを出します）"),
                              (r.doubled_images, "2つ以上の所に置かれた図")):
            if numbers:
                problems.append(f"{what}：{marks.image_names(numbers)}")
        if r.unknown_lines:
            problems.append(f"読めなかった行（取り込んでいません。{len(r.unknown_lines)} 行）：\n"
                            + "\n".join("　" + ln[:50] for ln in r.unknown_lines[:5]))
        warn_taken_in(self, origin, problems)
        grown = self._fit_changed()             # 保存する前に、字が入るように行の高さを広げる
        self.changed()
        notes = [f"変わった・増えたセル {len(r.changed_cells)}（右上の青い印）"]
        if r.removed_cells:
            notes.append(f"字がなくなったセル {len(r.removed_cells)}")
        notes += source_notes(content, r)
        if grown:
            notes.append(f"字が入るように、行の高さを {grown} 行広げました")
        return notes
