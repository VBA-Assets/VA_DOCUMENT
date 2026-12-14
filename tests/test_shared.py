"""共有フォルダで、複数の人が使うときの備え（設計書の5.6。2026-12-14 班長決定）：編集中の印、閲覧だけで開く、ほかの人に保存し直された
文書を上書きしない、構文ファイルの見つからない PDF。名前はすべて架空のもの。"""
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import pytest

from va_document import ai_ops, config, diagnostics, dialogs, editing, file_ops
from va_document.doctypes import TEXT_SHEET
from va_document.pdffile import read_id
from va_document.opening import REBUILD, SKIP, TAKE, VIEW, OtherFileMissing, SheetsMissing
from va_document.session import Session

TEXT = "# 架空の書面\n甲野太郎は、争う。"


@pytest.fixture
def cfg(tmp_path):
    (tmp_path / "共有").mkdir()
    return config.AppConfig(vamd_folder=str(tmp_path / "共有"), nav_visible=False)


@pytest.fixture
def saved(cfg, tmp_path):
    """保存してある文書（閉じてある）の PDF。"""
    s = Session(cfg)
    s.dictionary.register("甲野太郎", "人名", "Ａ")
    s.put_text(TEXT)
    pdf = tmp_path / "PDF" / "架空の準備書面.pdf"
    s.save(pdf_path=pdf)
    s.close()
    return pdf


def marks(cfg):
    return sorted(Path(cfg.vamd_folder).glob("*" + editing.EXTENSION))


@pytest.fixture
def elsewhere(cfg, saved, monkeypatch):
    """saved を、ほかのパソコンで開いている Session。"""
    other = Session(cfg)
    with monkeypatch.context() as m:
        m.setattr(editing, "_pc", lambda doc_id: "0123456789abcdef")
        other.open_pdf(saved)
    return other


# ---------- 印 ----------

def test_mark_is_placed_while_open(cfg, saved):
    """開いている間だけ印があり、印には、実名・文書の名前・フォルダのパス・パソコンや利用者の名前がない。"""
    import getpass
    import platform
    assert not marks(cfg)
    s = Session(cfg)
    s.open_pdf(saved)
    [mark] = marks(cfg)
    raw = mark.read_text(encoding="utf-8")
    assert mark.name == s.doc_id + ".lock" and "\n" not in raw
    for word in ("甲野", "架空", saved.stem, str(cfg.vamd_folder), "共有", platform.node(), getpass.getuser()):
        assert word not in raw
    s.open_pdf(saved)                           # 同じ画面で開き直すのは、ほかの人の編集ではない
    assert len(marks(cfg)) == 1
    s.new()
    assert not marks(cfg)


def test_new_document_is_marked_at_first_save(cfg, tmp_path):
    s = Session(cfg)
    s.put_text(TEXT)
    assert not marks(cfg)
    s.save(pdf_path=tmp_path / "新しい書面.pdf")
    assert len(marks(cfg)) == 1
    s.save()
    s.close()
    assert not marks(cfg)


def test_document_open_on_other_pc(cfg, saved, elsewhere):
    s = Session(cfg)
    with pytest.raises(editing.InUse) as e:
        s.open_pdf(saved)
    assert not e.value.here and abs((datetime.now() - e.value.since).total_seconds()) < 120
    with pytest.raises(editing.InUse):
        s.open_vamd(elsewhere.vamd_path)
    assert s.version == 0 and not s.sheet.text                  # 開けなかったときは、今の文書のまま
    raw = marks(cfg)[0].read_bytes()
    # 閲覧だけ：印には触れず、保存できない
    s.open_pdf(saved, access=VIEW)
    assert s.read_only and s.real_text() == TEXT and not s.is_modified()
    before = {p.name: p.read_bytes() for p in Path(cfg.vamd_folder).iterdir()}
    with pytest.raises(ValueError):
        s.save()
    s.prompt = "別の指示\n"
    s.rewrite_prompt()
    assert {p.name: p.read_bytes() for p in Path(cfg.vamd_folder).iterdir()} == before
    s.new()
    assert marks(cfg)[0].read_bytes() == raw and not s.read_only
    # 印を外して開く：前の人が閉じても、後から置いた印は消えない
    s.open_pdf(saved, access=TAKE)
    assert marks(cfg)[0].read_bytes() != raw and not s.read_only
    elsewhere.close()
    assert len(marks(cfg)) == 1
    s.close()
    assert not marks(cfg)


def test_mark_of_this_pc(cfg, saved):
    """同じパソコンの印は、プロセスが動いていれば編集中、もう動いていなければ（異常終了）黙って外す。"""
    s = Session(cfg)
    s.open_pdf(saved)
    line, path = s.mark.line, s.mark.path
    s.close()
    me = f"{os.getpid()}-{editing._started(os.getpid())}"
    assert me in line
    other = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        started = editing._started(other.pid)
        path.write_text(line.replace(me, f"{other.pid}-{started}"), encoding="utf-8")
        with pytest.raises(editing.InUse) as e:
            s.open_pdf(saved)
        assert e.value.here
        if os.name == "nt":                     # 同じ番号が、後から始まった別のプロセスに付いたとき
            path.write_text(line.replace(me, f"{other.pid}-{started - 1}"), encoding="utf-8")
            s.open_pdf(saved)
            s.close()
        path.write_text(line.replace(me, f"{other.pid}-{started}"), encoding="utf-8")
    finally:
        other.communicate(b"\n")
    s.open_pdf(saved)
    assert s.mark is not None and path.read_text(encoding="utf-8") == s.mark.line


@pytest.mark.parametrize("raw", [b"", b"\xff\xfe", "VA Document 編集中".encode()])
def test_unreadable_mark_is_replaced(cfg, saved, raw):
    s = Session(cfg)
    s.open_pdf(saved)
    path = s.mark.path
    s.close()
    path.write_bytes(raw)
    s.open_pdf(saved)
    assert path.read_text(encoding="utf-8") == s.mark.line


def test_open_without_mark_when_folder_is_not_writable(cfg, saved, monkeypatch):
    """印を書けないフォルダでは、印なしで続ける。"""
    monkeypatch.setattr("builtins.open", _refuse_lock(open))
    s = Session(cfg)
    s.open_pdf(saved)
    assert s.mark is None and not s.read_only and not marks(cfg)


def _refuse_lock(real):
    def opened(path, *a, **k):
        if str(path).endswith(editing.EXTENSION):
            raise PermissionError(13, "書けない")
        return real(path, *a, **k)
    return opened


# ---------- ほかの人に保存し直された ----------

def test_saved_elsewhere(cfg, saved, elsewhere):
    s = Session(cfg)
    s.open_pdf(saved, access=TAKE)
    assert s.saved_elsewhere() is None
    elsewhere.put_text(TEXT + "\n相手の直し")
    elsewhere.save()
    assert s.saved_elsewhere() == 2 and elsewhere.saved_elsewhere() is None
    s.open_pdf(saved, access=TAKE)
    assert s.saved_elsewhere() is None and "相手の直し" in s.real_text()


# ---------- 画面 ----------

@pytest.fixture
def window(main_window, cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "settings.json")
    w = main_window
    w.errors = diagnostics.ErrorLog(tmp_path / "errors.json")
    w.session.close()
    w.cfg = cfg
    w.session = Session(cfg)
    w._load_text("")
    w.refresh()
    w.update()
    yield w
    w.session.new()
    w._load_text("")


def _choose(monkeypatch, name, result):
    """確認の画面 name で、result を選んだことにする。出た回数のリストを返す。"""
    shown = []

    class Answer:
        def __init__(self, parent, *a):
            shown.append(a)
            self.result = result
    monkeypatch.setattr(file_ops, name, Answer)
    return shown


def _box(monkeypatch, kind, answer):
    shown = []
    monkeypatch.setattr(messagebox, kind, lambda title, text, **k: (shown.append(text), answer)[1])
    return shown


def test_window_opens_view_only(window, saved, elsewhere, monkeypatch):
    """編集中の文書は、尋ねてから開く。閲覧だけなら、題に出て、保存・取り込み・印刷のための保存ができない。"""
    w = window
    _choose(monkeypatch, "InUseDialog", None)
    w.open_path(saved)
    assert w.session.version == 0 and not w.raw_text().strip()          # 開かない
    shown = _choose(monkeypatch, "InUseDialog", VIEW)
    w.open_path(saved)
    assert len(shown) == 1 and w.session.read_only and w.title() == "架空の準備書面.pdf（閲覧だけ） - VA Document"
    assert w.status.cget("text").endswith("（閲覧だけ）")
    infos = _box(monkeypatch, "showinfo", None)
    assert not w.on_save() and "閲覧だけで開いているので、保存できません" in infos[0]
    assert not w.take_in([(w.session.sheet, "")], "AI の回答") and len(infos) == 2
    # 外で書き換えられても（ほかの人が保存しても）、取り込みを尋ねない
    elsewhere.put_text(TEXT + "\n相手の直し")
    elsewhere.save()
    monkeypatch.setattr(ai_ops, "ChangedOutsideDialog", None)
    w._check_outside()
    # 変えていなければそのまま閉じ、変えていれば、捨ててよいかを尋ねる
    assert w._confirm_discard()
    w.text.insert("end", "書き足し")
    asked = _box(monkeypatch, "askokcancel", False)
    assert not w._confirm_discard() and "変更は保存できません" in asked[0]
    _box(monkeypatch, "askokcancel", True)
    assert w.on_close_document() and not w.session.read_only and len(marks(w.cfg)) == 1


def test_window_does_not_overwrite_other_persons_save(window, saved, elsewhere, monkeypatch):
    """開いた後に、ほかの人が保存し直していれば、保存を止めて、最新のものを開き直すかを尋ねる。"""
    w = window
    _choose(monkeypatch, "InUseDialog", TAKE)
    w.open_path(saved)
    w.text.insert("end", "自分の直し")
    elsewhere.put_text(TEXT + "\n相手の直し")
    elsewhere.save()
    files = {p: p.read_bytes() for p in [saved, elsewhere.vamd_path]}
    monkeypatch.setattr(ai_ops, "ChangedOutsideDialog", None)           # 構文ファイルの取り込みとしては尋ねない
    asked = _box(monkeypatch, "askyesno", False)
    w._check_outside()
    w._check_outside()                                                  # 同じものは、もう一度は尋ねない
    assert len(asked) == 1 and "今の版 2" in asked[0]
    assert not w.on_save() and len(asked) == 2
    assert {p: p.read_bytes() for p in files} == files and "自分の直し" in w.raw_text()
    _box(monkeypatch, "askyesno", True)
    assert not w.on_save()
    assert "相手の直し" in w.raw_text() and "自分の直し" not in w.raw_text()
    w.text.insert("end", "\n後の直し")
    assert w.on_save() and read_id(saved) == (w.session.doc_id, 3)


def test_vamd_changed_by_ai_is_still_taken_in(window, saved, monkeypatch):
    """構文ファイルだけが書き換えられたとき（AI・テキストエディター）は、これまでのとおり取り込む。"""
    w = window
    w.open_path(saved)
    path = w.session.vamd_path
    path.write_bytes(path.read_bytes().replace("争う".encode(), "認める".encode()))
    shown = []

    class Answer:
        def __init__(self, parent, at_save, names):
            shown.append(at_save)
            self.result = "import"
    monkeypatch.setattr(ai_ops, "ChangedOutsideDialog", Answer)
    w._check_outside()
    assert shown == [False] and "認める" in w.raw_text() and w.session.version == 2


def test_pdf_without_vamd(window, saved, cfg, tmp_path, monkeypatch):
    """VA Document で作った PDF の構文ファイルが見つからないときは、開く前に尋ねる。"""
    w = window
    moved = tmp_path / "別のフォルダ"
    moved.mkdir()
    [vamd_file] = Path(cfg.vamd_folder).glob("*.vamd")
    vamd_file = vamd_file.rename(moved / vamd_file.name)
    with pytest.raises(OtherFileMissing):
        Session(cfg).open_pdf(saved)
    w.text.insert("1.0", "書きかけ")
    shown = _choose(monkeypatch, "VamdMissingDialog", None)
    w.open_path(saved)
    assert shown == [(saved.name, cfg.vamd_folder)] and w.raw_text().strip() == "書きかけ"
    _choose(monkeypatch, "VamdMissingDialog", "choose")
    monkeypatch.setattr(filedialog, "askopenfilename", lambda **k: "")
    w.open_path(saved)
    assert w.raw_text().strip() == "書きかけ"
    monkeypatch.setattr(filedialog, "askopenfilename", lambda **k: str(vamd_file))
    w.open_path(saved)
    assert "〔人名Ａ〕は、争う。" in w.raw_text() and w.session.version == 1 and w.session.vamd_path == vamd_file
    assert (moved / f"{w.session.doc_id}.lock").exists()                # 印は、構文ファイルと同じフォルダに置く
    infos = _box(monkeypatch, "showinfo", None)
    _choose(monkeypatch, "VamdMissingDialog", "new")
    w.open_path(saved)
    assert "甲野太郎は、争う。" in w.raw_text() and w.session.version == 0 and not w.session.dictionary.entries
    assert infos[0].startswith("新しい文書として開きました。") and not list(moved.glob("*.lock"))


def test_window_asks_about_lost_sheets(window, cfg, tmp_path, monkeypatch):
    """一部のシートの構文ファイルが見つからないときは、開く前に尋ねる（設計書の3.4）。ほかで編集中のときは、続けて尋ねる。"""
    w, other = window, Session(cfg)
    other.dictionary.register("甲野太郎", "人名", "Ａ")
    other.put_text(TEXT)
    other.add_sheet(TEXT_SHEET)
    other.put_text("# 別紙\n甲野太郎と見本和子。")
    pdf = tmp_path / "架空の申立書.pdf"
    with monkeypatch.context() as m:
        m.setattr(editing, "_pc", lambda doc_id: "0123456789abcdef")
        other.save(pdf_path=pdf)
    other.vamd_path_of(other.sheets[1]).unlink()
    infos = _box(monkeypatch, "showinfo", None)
    w.text.insert("1.0", "書きかけ")
    shown = _choose(monkeypatch, "SheetsMissingDialog", None)
    w.open_path(pdf)
    assert shown[0][0].can_rebuild and w.raw_text().strip() == "書きかけ" and not infos
    _choose(monkeypatch, "SheetsMissingDialog", REBUILD)
    in_use = _choose(monkeypatch, "InUseDialog", None)
    w.open_path(pdf)
    assert len(in_use) == 1 and w.raw_text().strip() == "書きかけ"
    _choose(monkeypatch, "InUseDialog", TAKE)
    w.open_path(pdf)
    assert [s.kind for s in w.session.sheets] == [TEXT_SHEET] * 2 and "実名のままです" in infos[0]
    assert w.session.sheets[1].text == "# 別紙\n〔人名Ａ〕と見本和子。" and "架空の申立書.pdf" in w.title()
    w.show_sheet(1)
    assert "〔人名Ａ〕と見本和子。" in w.raw_text()
    _choose(monkeypatch, "SheetsMissingDialog", SKIP)
    w.open_path(other.vamd_path_of(other.sheets[0]))
    assert len(w.session.sheets) == 1 and "PDF から消えます" in infos[-1]


def test_pdf_of_other_software_is_opened_as_before(window, monkeypatch):
    w = window
    infos = _box(monkeypatch, "showinfo", None)
    w.open_path(Path(__file__).parent / "data" / "裁判所" / "VA公用文.pdf")
    assert infos[0].startswith("VA Document で作った PDF ではありません。")


def test_dialogs(window, monkeypatch):
    """尋ねる画面のボタン。このパソコンの別の画面で編集中のときは、印を外せない。"""
    monkeypatch.setattr(dialogs._Dialog, "run", lambda self: None)

    def buttons(dlg):
        out, stack = {}, [dlg]
        while stack:
            x = stack.pop()
            stack += x.winfo_children()
            if x.winfo_class() == "TButton":
                out[x.cget("text")] = x
        return out
    since = datetime(2026, 12, 14, 9, 5)
    for here, names in ((True, {"閲覧だけで開く", "開かない"}), (False, {"閲覧だけで開く", "編集中の印を外して開く", "開かない"})):
        dlg = dialogs.InUseDialog(window, editing.InUse(here, since))
        assert set(buttons(dlg)) == names
        buttons(dlg)["閲覧だけで開く"].invoke()
        assert dlg.result == VIEW
    for can_rebuild in (True, False):           # PDF が見つからないとき・PDF と合わないときは、作り直せない
        dlg = dialogs.SheetsMissingDialog(window, SheetsMissing(["2 枚目（ABCDEFGH-2.vamd）"], 3, can_rebuild))
        assert set(buttons(dlg)) == ({"PDF から作り直す"} if can_rebuild else set()) | {"あるシートだけを開く", "キャンセル"}
        buttons(dlg)["あるシートだけを開く"].invoke()
        assert dlg.result == SKIP
    dlg = dialogs.VamdMissingDialog(window, "架空.pdf", "共有")
    assert set(buttons(dlg)) == {"構文ファイルを選ぶ", "新しい文書として開く", "キャンセル"}
    buttons(dlg)["キャンセル"].invoke()
    assert dlg.result is None


def test_closing_window_releases_mark(window, saved):
    """画面を閉じる処理で、印を外す（on_close は session.close を呼ぶ。ここでは呼ばれる所だけを試す）。"""
    window.open_path(saved)
    assert len(marks(window.cfg)) == 1 and window.session.sheet.kind == TEXT_SHEET
    window.session.close()
    assert not marks(window.cfg)


# ---------- 構文ファイルの保存場所（2026-12-15 班長指示） ----------

def move_out(cfg, tmp_path):
    """構文ファイルを、設定の保存場所から、ほかのフォルダに移す。"""
    other = tmp_path / "ほかの場所"
    other.mkdir()
    moved = []
    for p in sorted(Path(cfg.vamd_folder).glob("*.vamd"), key=lambda p: p.stem):      # 1枚目のシートから
        moved.append(p.replace(other / p.name))
    return moved


def test_saving_puts_vamd_into_the_configured_folder(cfg, tmp_path):
    """ほかの場所の構文ファイルを選んで開いても、保存すると設定の保存場所に書き、次からは選ばずに開ける。元のファイルは残す。"""
    s = Session(cfg)
    s.put_text("甲野太郎の主張。")
    s.dictionary.register("甲野太郎", "人名")
    s.add_sheet("table", "別紙１")
    pdf = tmp_path / "PDF" / "準備書面.pdf"
    pdf.parent.mkdir()
    s.save(None, pdf)
    s.close()
    moved = move_out(cfg, tmp_path)
    before = [p.read_bytes() for p in moved]
    assert len(moved) == 2

    a = Session(cfg)
    with pytest.raises(OtherFileMissing):
        a.open_pdf(pdf)
    a.open_pdf(pdf, moved[0])
    assert a.vamd_path == moved[0] and not a.save_overwrites()
    assert list(moved[0].parent.glob("*.lock")) and not marks(cfg)
    a.save()
    folder = Path(cfg.vamd_folder)
    assert {p.name for p in folder.glob("*.vamd")} == {p.name for p in moved}
    assert a.vamd_path == folder / moved[0].name and not a.outside_sheets()
    assert [p.read_bytes() for p in moved] == before                    # 元の場所のファイルは、変えず、消さない
    assert marks(cfg) and not list(moved[0].parent.glob("*.lock"))      # 編集中の印も移す
    a.close()
    assert not marks(cfg)

    b = Session(cfg)
    r = b.open_pdf(pdf)                                                 # 選ばずに開ける
    assert r.text == "甲野太郎の主張。" and len(b.sheets) == 2 and not r.messages and b.version == 2
    b.close()


def test_removed_sheet_is_kept_where_it_was_opened(cfg, tmp_path):
    """ほかの場所から開いてシートを削除し、保存しても、元の場所のファイルは消さない。保存場所には、残したシートだけを書く。"""
    s = Session(cfg)
    s.put_text("本文。")
    s.add_sheet("table", "別紙１")
    pdf = tmp_path / "PDF" / "準備書面.pdf"
    pdf.parent.mkdir()
    s.save(None, pdf)
    s.close()
    moved = move_out(cfg, tmp_path)
    a = Session(cfg)
    a.open_pdf(pdf, moved[0])
    a.remove_sheet(1)
    a.save()
    a.close()
    assert all(p.exists() for p in moved)
    assert [p.name for p in Path(cfg.vamd_folder).glob("*.vamd")] == [moved[0].name]


def test_window_saves_into_the_configured_folder(window, saved, cfg, tmp_path, monkeypatch):
    """班長が見つけた流れ：PDF を開き、構文ファイルを選び、保存する。次は、尋ねられずに開ける。保存場所に同じ文書の構文ファイルが
    既にあるときは、上書きしてよいかを尋ねる。"""
    w = window
    [vamd_file] = move_out(cfg, tmp_path)
    _choose(monkeypatch, "VamdMissingDialog", "choose")
    monkeypatch.setattr(filedialog, "askopenfilename", lambda **k: str(vamd_file))
    w.open_path(saved)
    assert w.on_save() and w.session.vamd_path.parent == Path(cfg.vamd_folder)
    assert w.on_close_document()
    shown = _choose(monkeypatch, "VamdMissingDialog", None)
    w.open_path(saved)
    assert not shown and w.session.version == 2 and "〔人名Ａ〕は、争う。" in w.raw_text()
    assert w.on_close_document()
    # 元の場所の構文ファイルを直に開いて保存する：保存場所の版2に上書きになるので尋ねる
    infos = _box(monkeypatch, "showinfo", None)
    w.open_path(vamd_file)
    assert "版が違います" in infos[0]
    asked = _box(monkeypatch, "askokcancel", False)
    inside = Path(cfg.vamd_folder) / vamd_file.name
    kept = inside.read_bytes()
    assert not w.on_save() and vamd_file.name in asked[0] and inside.read_bytes() == kept
    assert read_id(str(saved))[1] == 2                                  # PDF も書いていない
    _box(monkeypatch, "askokcancel", True)
    assert w.on_save() and inside.read_bytes() != kept and w.session.version == 3
    asked = _box(monkeypatch, "askokcancel", False)
    assert w.on_save() and not asked                                    # 次からは尋ねない
