"""試験の道具（標準 02「テスト」）。

設定と誤りの記録は、一時フォルダに置く（班長の設定〔%APPDATA%\\VA Document〕に書かない）。
使う字・ファイルの名前はすべて架空のもの（実データは使わない）。
"""
import os
import tempfile

import pytest


@pytest.fixture(scope="session", autouse=True)
def _session_config_dir():
    """試験の全体で使う置き場所。画面（test_app.py の main_window）のように、試験ごとの fixture より先に作るものも、
    班長の設定を読み書きしないようにする。"""
    with tempfile.TemporaryDirectory() as folder:
        old = os.environ.get("VA_DOCUMENT_CONFIG_DIR")
        os.environ["VA_DOCUMENT_CONFIG_DIR"] = folder
        yield folder
        if old is None:
            os.environ.pop("VA_DOCUMENT_CONFIG_DIR", None)
        else:
            os.environ["VA_DOCUMENT_CONFIG_DIR"] = old


@pytest.fixture(autouse=True)
def _config_dir(tmp_path, monkeypatch):
    """試験ごとの置き場所。"""
    folder = tmp_path / "設定"
    monkeypatch.setenv("VA_DOCUMENT_CONFIG_DIR", str(folder))
    return folder


@pytest.fixture(autouse=True)
def _no_copied_files(monkeypatch):
    """貼り付けの試験が、利用者の PC のクリップボードにあるファイル（エクスプローラーでコピーしたもの）に左右されないようにする
    （ファイルがあれば字より先に読むため。2026-12-06）。試すときは、試験の中で True に差し替える。"""
    from va_document import clipboard
    monkeypatch.setattr(clipboard, "has_files", lambda: False)


@pytest.fixture(autouse=True)
def _no_modal_dialogs(monkeypatch):
    """試験で差し替えていない知らせ・ファイルを選ぶ画面が出そうになったら、止まらずに試験を失敗にする（閉じる人がいないので、
    出ると試験全体がそこで止まる。2026-12-14）。"""
    from tkinter import commondialog

    def show(self, **options):
        raise AssertionError(f"差し替えていない画面が出た：{self.options.get('message') or self.options.get('title')}")
    monkeypatch.setattr(commondialog.Dialog, "show", show)


@pytest.fixture(scope="session")
def main_window(tmp_path_factory):
    """文書の画面（隠したまま。test_app.py と tests/table が使う）。Tk は試験の全体で1つだけ作る（Windows の Python では、Tk を何度も
    作り直すと、まれに初期化に失敗する。標準 02「テスト」）。"""
    import tkinter as tk
    from va_document import app, config, diagnostics
    try:
        w = app.MainWindow(cfg=config.AppConfig(vamd_folder="未使用", nav_visible=False))
    except tk.TclError as e:
        if os.name == "nt":          # Windows では、画面の試験がとばされたまま「通った」ことにしない
            raise
        pytest.skip(f"画面を表示できない環境（{e}）")
    w.withdraw()
    # 誤りの記録も、班長の %APPDATA% には書かない
    w.errors = diagnostics.ErrorLog(tmp_path_factory.mktemp("errors") / "errors.json")
    yield w
    w.destroy()
