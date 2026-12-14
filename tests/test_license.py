"""MIT License で配るための確かめ（Ver300、2026-11-14 班長決定）。

・配るプログラム（src\\va_document）は PyMuPDF（AGPL-3.0）を読み込まない。読み込むと、exe に入り、全体を AGPL で配る
  ことになる（仕様.md の 11）。PyMuPDF を使ってよいのは、開発のときのスクリプト（scripts\\make_icons.py）と試作だけ。
・アイコンの PNG（scripts\\make_icons.py で作るもの）が、今の SVG・配色から作ったものであること。
・配るプログラムが読み込む外の部品は、RUNTIME_PACKAGES に書いたものだけで、どれも MIT License と両立し、
  THIRD_PARTY_NOTICES.txt に載っていること。部品を足したら、RUNTIME_PACKAGES に書き足し、
  python scripts\\make_notices.py で作り直す。
"""
import ast
import importlib.metadata as metadata
import json
import subprocess
import sys
from pathlib import Path

from va_document import drawn_icons, icons, theme

ROOT = Path(__file__).resolve().parents[1]

# 配るプログラムが読み込む外の部品：{import の名前: 配布の名前}。標準ライブラリ（tkinter を含む）は書かない
RUNTIME_PACKAGES = {"reportlab": "reportlab", "pypdf": "pypdf", "pdfplumber": "pdfplumber", "pypdfium2": "pypdfium2",
                    "fontTools": "fonttools", "PIL": "pillow", "openpyxl": "openpyxl",
                    "tkinterdnd2": "tkinterdnd2"}

# MIT License と両立するライセンス（配布の情報の License・Classifier に、どれかの語が入っていること）
COMPATIBLE = ("MIT", "BSD", "Apache", "PSF", "Python Software Foundation", "ISC", "HPND", "MIT-CMU", "Zlib")


def _imported_top_modules():
    found = set()
    for path in (ROOT / "src" / "va_document").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module.split(".")[0])
    return found - set(sys.stdlib_module_names) - {"va_document"}


def test_only_listed_packages_are_imported():
    imported = _imported_top_modules()
    assert not imported & {"fitz", "pymupdf"}
    assert imported <= set(RUNTIME_PACKAGES), f"RUNTIME_PACKAGES にない部品：{sorted(imported - set(RUNTIME_PACKAGES))}"


def test_runtime_packages_are_mit_compatible_and_noticed():
    notices = (ROOT / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
    for module, dist in RUNTIME_PACKAGES.items():
        meta = metadata.metadata(dist)
        text = " ".join([meta.get("License", "") or "", meta.get("License-Expression", "") or ""]
                        + [c for c in meta.get_all("Classifier") or [] if c.startswith("License")])
        assert any(word in text for word in COMPATIBLE), f"{dist} のライセンスを確かめる：{text}"
        assert "GPL" not in text.replace("LGPL", ""), f"{dist} は GPL"
        assert dist.lower() in notices.lower() or module.lower() in notices.lower(), f"{dist} が THIRD_PARTY_NOTICES.txt にない"


def test_program_does_not_import_pymupdf():
    src = ROOT / "src" / "va_document"
    for path in src.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "import fitz" not in text and "import pymupdf" not in text, path.name
    # 画面を含め、すべてのモジュールを読み込んでも、PyMuPDF が読み込まれない
    code = ("import pkgutil, importlib, sys, va_document\n"
            "for m in pkgutil.walk_packages(va_document.__path__, 'va_document.'):\n"
            "    m.name.endswith('__main__') or importlib.import_module(m.name)\n"
            "print('fitz' in sys.modules or 'pymupdf' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                         env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")})
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "False"


def test_icon_png_is_up_to_date():
    """PNG を作ったときの色が theme.py と同じで、使うアイコンがすべて入っている（違えば
    python scripts\\make_icons.py で作り直す）。"""
    index = json.loads((icons.PNG_DIR / "index.json").read_text(encoding="utf-8"))
    assert index["colors"] == {"TEXT": theme.TEXT, "ICON_TINT": theme.ICON_TINT, "DISABLED_TEXT": theme.DISABLED_TEXT,
                               "ICON_TINT_DISABLED": theme.ICON_TINT_DISABLED}
    svgs = sorted(p.stem for p in icons.ICON_DIR.glob("*.svg") if not p.stem.endswith(("_filled", "_large")))
    assert index["normal"] == index["disabled"] == svgs
    assert index["large"] == sorted(p.stem[:-6] for p in icons.ICON_DIR.glob("*_large.svg"))
    assert set(icons.BUTTON_ICONS.values()) <= set(svgs) | set(drawn_icons.NAMES)     # 罫線などは、その場で描く
    for kind, sizes in (("normal", icons.SMALL_SIZES + (icons.BASE_SMALL,)),
                        ("disabled", icons.SMALL_SIZES + (icons.BASE_SMALL,)),
                        ("large", icons.LARGE_SIZES + (icons.BASE_LARGE,))):
        for size in sizes:
            from PIL import Image
            with Image.open(icons.PNG_DIR / f"{kind}_{size}.png") as im:
                assert im.size == (size * len(index[kind]), size), (kind, size)
    # 描いておいた大きさはそのまま、ほかの大きさは縮めて、どれも指定の大きさになる
    for size in (16, 18, 24, 30, 32, 44, 128, 150):
        assert icons.icon_image("save", size).size == (size, size)
        assert icons.icon_image("save", size, large=True).size == (size, size)
    assert icons.icon_image("print", 32, large=True) is None        # 色付きのアイコンのないもの
