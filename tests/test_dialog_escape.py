"""どの画面も、開いた直後に Esc で閉じられる（2026-12-19 班長指摘。キーの入力先が後ろの欄に残り、オプションなどの画面は、中の欄を一度
クリックするまで Esc が効かなかった）。名前はすべて架空のもの。"""
import os
from datetime import datetime
from types import SimpleNamespace as NS

import pytest

from va_document import config, diagnostics, dialogs, editing, vamd
from va_document.opening import SheetsMissing
from va_document.pseudonym import Dictionary
from va_document.session import Session
from va_document.table import dialogs as table_dialogs
from va_document.table import syntax


def _options(w):
    prompts = {"prompt": (vamd.PROMPT, vamd.PROMPT), "table_prompt": (syntax.PROMPT, syntax.PROMPT)}
    return dialogs.OptionsDialog(w, w.cfg, ["ＭＳ ゴシック"], (8, 20), (6, 15), prompts, (0, 15), vamd.Settings())


OPEN = {
    "OptionsDialog": _options,
    "PromptDialog": lambda w: dialogs.PromptDialog(w, "指示", "既定の指示"),
    "PrintDialog": lambda w: dialogs.PrintDialog(w, w.session.preview_pdf(w.real_text()), ["架空のプリンター"], "", lambda *a: None),
    "EntryDialog": lambda w: dialogs.EntryDialog(w, Dictionary(), "架空太郎"),
    "MissingDialog": lambda w: dialogs.MissingDialog(w, NS(recovery=NS(conflicts={}), unresolved=["〔人名Ａ〕"])),
    "NaiyouDialog": lambda w: dialogs.NaiyouDialog(w, "字数が多すぎます。"),
    "LoadEntriesDialog": lambda w: dialogs.LoadEntriesDialog(
        w, NS(plan=NS(add=[], same=[]), pdf_path=NS(name="架空.pdf"), occurrences=0, unrecovered=0)),
    "ChangedOutsideDialog": lambda w: dialogs.ChangedOutsideDialog(w, True),
    "InUseDialog": lambda w: dialogs.InUseDialog(w, editing.InUse(False, datetime(2026, 12, 14, 9, 5))),
    "SheetsMissingDialog": lambda w: dialogs.SheetsMissingDialog(w, SheetsMissing(["2 枚目（ABCDEFGH-2.vamd）"], 3, True)),
    "VamdMissingDialog": lambda w: dialogs.VamdMissingDialog(w, "架空.pdf", "共有"),
    "RegisterManyDialog": lambda w: table_dialogs.RegisterManyDialog(w, ["架空一郎", "架空二郎"], Dictionary()),
    "FilterDialog": lambda w: table_dialogs.FilterDialog(w, "列", ["架空"], ["架空"]),
    "AreaDialog": lambda w: table_dialogs.AreaDialog(w, "ヘッダー", "", "", "注記"),
    "NameDialog": lambda w: table_dialogs.NameDialog(w, "シートの名前", "シート1", lambda name: None),
}


@pytest.fixture
def w(main_window, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "settings.json")
    w = main_window
    w.errors = diagnostics.ErrorLog(tmp_path / "errors.json")
    w.cfg = config.AppConfig(vamd_folder=str(tmp_path), nav_visible=False)
    w.session = Session(w.cfg)
    w._load_text("架空の文章")
    w.deiconify()
    w.update()
    w.text.focus_force()
    w.update()
    assert w.focus_get() is w.text, "エディターがキーボードの焦点を得られなかった（ほかの画面を操作中など）"
    yield w
    w.withdraw()


def _opened(w):
    """開いている画面（外側から）。"""
    out = [c for c in w.winfo_children() if isinstance(c, dialogs._Dialog)]
    return out + [d for c in out for d in _opened(c)]


def _escape(w):
    """キーの入力先に Esc を送り、残った画面の名前を返す。"""
    w.focus_get().event_generate("<Escape>")
    w.update()
    return [type(d).__name__ for d in _opened(w)]


def test_every_dialog_is_listed():
    """画面を足したら、OPEN にも足す。"""
    def leaves(cls):
        return [x for c in cls.__subclasses__() for x in leaves(c)] or [cls.__name__]
    assert sorted(leaves(dialogs._Dialog)) == sorted(OPEN)


@pytest.mark.parametrize("name", OPEN)
def test_escape_closes_dialog_just_opened(w, name):
    if name == "PrintDialog" and os.name != "nt":
        pytest.skip("印刷は Windows だけ")
    left = []

    def press():
        try:
            left.append(_escape(w))
        finally:
            for d in reversed(_opened(w)):      # 閉じられなかったときも、試験を止めない
                d.destroy()
    w.after(200, press)
    OPEN[name](w)
    assert left == [[]]


def test_escape_closes_nested_dialogs_one_by_one(w):
    """オプションから開いた「AI への指示」を Esc で閉じると、オプションに戻り、もう一度の Esc でオプションも閉じる。"""
    log = []

    def inner():
        log.append(_escape(w))
        for d in _opened(w)[1:]:                # 閉じられなかったときも、試験を止めない
            d.destroy()

    def after_inner():
        log.append(w.grab_current() is _opened(w)[0])       # 後ろの画面を操作できない状態に戻っている
        log.append(_escape(w))

    def outer():
        try:
            w.after(200, inner)
            _opened(w)[0].edit_prompt()
            after_inner()
        finally:
            for d in reversed(_opened(w)):
                d.destroy()
    w.after(200, outer)
    _options(w)
    assert log == [["OptionsDialog"], True, []]
