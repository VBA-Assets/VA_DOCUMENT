"""表の行の高さ・列の幅を、セルの字に合わせる。画面の字（記号）と PDF の字（実名）の両方が入る値にする。"""
from .layout import auto_row_heights, fit_col_widths, fit_row_heights


def _variants(sheet, dictionary):
    """(行, 列) のセルの字の並び：記号入りの字と、実名の字。"""
    def variants(r, c):
        text = sheet.cells[(r, c)]
        return {text, dictionary.restore(text)[0]}
    return variants


def fit_rows(sheet, rows, dictionary):
    """rows の行の高さを、折り返した字・改行した字が入るように広げる。広げた行の数を返す。"""
    return fit_row_heights(sheet, rows, _variants(sheet, dictionary))


def fit_all_rows(sheet, dictionary):
    """取り込んだ表の、字のあるすべての行を確かめる。広げた行の数を返す。"""
    return fit_rows(sheet, {r for r, _ in sheet.cells}, dictionary)


def autofit_sizes(sheet, axis, lines, dictionary):
    """列の幅（axis="col"）・行の高さ（"row"）を字に合わせると変わる列・行を {番号: mm} で返す（表は変えない）。"""
    fit, sizes = (fit_col_widths, sheet.col_widths) if axis == "col" else (auto_row_heights, sheet.row_heights)
    return {k: v for k, v in fit(sheet, lines, _variants(sheet, dictionary)).items() if sizes[k] != v}
