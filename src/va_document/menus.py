"""ボタンや右クリックで出すメニュー（tk.Menu）の、作り方と出し方。"""
import tkinter as tk

from . import theme


def new_menu(master):
    """画面の配色の、空のメニュー。"""
    return tk.Menu(master, tearoff=0, background=theme.FIELD_BG, foreground=theme.TEXT,
                   activebackground=theme.HOVER_BG, activeforeground=theme.TEXT)


def post(menu, x, y):
    """画面の位置 (x, y) にメニューを出す。"""
    try:
        menu.tk_popup(x, y)
    finally:
        menu.grab_release()


def post_below(menu, button):
    """ボタンのすぐ下にメニューを出す。"""
    post(menu, button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
