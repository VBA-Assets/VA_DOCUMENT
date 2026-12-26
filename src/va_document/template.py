"""テンプレート（.vamt）の書き出し・読み込み（2026-12-27 班長決定。仕様.md の9.4）。

・決まった文言・決まった形の表を、何度も使うためのファイル。文書のすべてのシートを、1つのファイルに書く（UTF-8）。
・中身は、テンプレート用の AI への指示、シートごとの区切りの行（構文ファイルと同じ項目。文書ID と版は書かない）と、記号入りの
  中身。書き方は構文ファイル（vamd.py・table/syntax.py）と同じ。
・仮名化した語は、実名に戻さず、記号のまま書く。開くと、記号は仮名リストに「（未入力）」と出て、実名の記入欄になる。
・画像のデータは入らない。画像の印（[IMAGE 1]{30}）は、画像の記入欄として残す。
"""
from . import vamd
from .doctypes import TABLE_SHEET, TEXT_SHEET
from .sheets import DocSheet, new_name
from .table import syntax

EXTENSION = ".vamt"
FOLDER = "テンプレート"           # はじめの保存先（ドキュメント\\VA Document\\テンプレート）
SEPARATOR_RE = vamd.TEMPLATE_SEPARATOR_RE

_HEAD = """このファイルは、ツール「VA Document」のテンプレート（決まった文言や決まった形の表を、何度も使うためのもの）である。最初の「==== VA Document テンプレート」の行（区切りの行）より上は AI への指示、下はテンプレートの中身である。

1　状況
VA Document でこのファイルを開くと、同じ中身の新しい文書ができる。区切りの行はシートごとに1つあり、文書の種類・ページ番号などの設定と、シートの順番・内容（テキストかテーブル）・名前が書いてある。区切りの行の下が、そのシートの中身である。
〔人名Ａ〕〔法人Ｘ〕〔番号契約番号〕〔その他契約日〕のような記号（〔 〕の中は、種別〔人名・法人・地名・番号・その他〕の後に、英字・数字・漢字などの字）は、文書を作るときに名前・番号・日付などを入れる記入欄である。同じ記号の所には、同じ語が入る。
"""
_TEXT = "テキストのシートの中身は、次の記号を使うマークダウンである。\n"
_TASK = """
2　任務
VA Document で開くだけで正しい書式の文書になるよう、区切りの行・記号・書き方の決まりを守ったまま、私の依頼に応じてテンプレートを直す。

3　実行
必ず達成すること：
・区切りの行は、一字も変えず、消さず、順番も変えない。
・記入欄の記号は、括弧と中の字を含めて一字も変えずに残す。新しく作るのは、私が求めたときだけとし、同じ形（〔種別＋字〕）で書く。
・記入欄に、名前・日付・金額などを推測して入れない。
・依頼した箇所以外の字を変えない（要約・言い換えをしない）。
"""
_END = """最終状態：VA Document で開くと、すべてのシートが元の並びと書式で開き、記入欄がすべて残っている。

4　使えるもの・制約
・同じフォルダにあるほかのファイルは、別のテンプレートである。私が渡したもの以外は、開いたり、内容を参考にしたりしない。
・記入欄や書き方について確かめたいことがあれば、直す前に質問すること。

5　成果物・報告
・ファイルを直接直せるときは、このファイルを直し、この指示の部分も残すこと。
・直接直せないときは、最初の区切りの行からファイルの最後までの全体を、1つのコードブロックに入れて出力すること。コードブロックの前後の説明は短くする。
"""


class NotTemplate(ValueError):
    """テンプレートの区切りの行が見つからない。"""


def prompt(sheets):
    """AI への指示。書き方の説明は、あるシートの種類の分だけを書く。"""
    kinds = {s.kind for s in sheets}
    text, table = TEXT_SHEET in kinds, TABLE_SHEET in kinds
    return (_HEAD + (_TEXT + vamd.TEXT_SYNTAX if text else "") + (syntax.TABLE_SYNTAX if table else "") + _TASK
            + (vamd.TEXT_RULES if text else "") + (syntax.TABLE_RULES if table else "") + _END)


def build(settings, sheets):
    """テンプレートの中身を作る。sheets は DocSheet の並び（名前と中身は記号入り）。"""
    out = [prompt(sheets)]
    for order, s in enumerate(sheets, start=1):
        items = vamd.separator_items(settings, s.info(order, len(sheets)))
        out.append(f"==== VA Document テンプレート {items} ====\n{s.body().rstrip()}\n")
    return "\n".join(out)


def parse(text):
    """(設定〔読めなければ None〕, DocSheet の並び, 読めなかった表の行, 書いてあったシートの数) を返す。区切りの行がなければ
    NotTemplate。シート番号は、文書の順に振り直す。"""
    lines = text.lstrip("\ufeff").splitlines()
    starts = [k for k, ln in enumerate(lines) if SEPARATOR_RE.match(ln)]
    if not starts:
        raise NotTemplate("テンプレートの区切りの行（「==== VA Document テンプレート …」の行）が見つかりません。\n"
                          "ファイルが途中で切れているか、区切りの行が書き換えられています。")
    # AI の回答で上書きしたファイルは、コードブロックに入っている（閉じの記号から下は AI の結び）。そうでなければ、``` は本文の字
    inner = 0 if vamd.fence_count(lines[:starts[0]]) else None
    settings, sheets, unknown, total = None, [], [], len(starts)
    for a, b in zip(starts, starts[1:] + [len(lines)]):
        found, info = vamd.parse_items(SEPARATOR_RE.match(lines[a]).group(1))
        settings, total = settings or found, max(total, info.total)
        info.number = len(sheets) + 1
        body, _ = vamd.body_lines(lines[a + 1:b], inner)
        sheet, bad = DocSheet.from_content(vamd.Content("", 0, found, body, sheet=info))
        if not sheet.name or sheet.name in {s.name for s in sheets}:
            sheet.name = new_name(sheets)
        sheets.append(sheet)
        unknown += bad
    return settings, sheets, unknown, total
