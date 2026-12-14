"""表の試験の道具（設定の置き場・画面は、tests/conftest.py のものを使う）。字・ファイルの名前はすべて架空のもの。"""
import pytest


@pytest.fixture
def cfg(tmp_path):
    from va_document import config
    (tmp_path / "構文ファイル").mkdir()
    return config.AppConfig(vamd_folder=str(tmp_path / "構文ファイル"))


@pytest.fixture
def app(main_window, cfg, tmp_path, monkeypatch):
    """白紙のテーブルのシート1つの文書を出した画面の、テーブルの欄（table.pane.TablePane。ウィンドウは app.win）。"""
    from tabledoc import TableDoc
    from va_document import config, diagnostics
    w = main_window
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "settings.json")
    w.errors = diagnostics.ErrorLog(tmp_path / "errors.json")
    cfg.nav_visible = False
    w.cfg = cfg
    w.session = TableDoc(cfg)
    w.marks_var.set(cfg.show_marks)
    w.table_pane.set_zoom(100)
    w._reset_sheets()
    w._enter_sheet()
    w.update_idletasks()
    return w.table_pane
