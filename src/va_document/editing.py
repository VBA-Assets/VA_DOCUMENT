"""編集中の印（共有フォルダで、同じ文書を2人が同時に編集しないための備え。2026-12-14 班長決定。Ver500）。

文書を開いている間（新しい文書は、はじめて保存したときから）、構文ファイルのフォルダに <文書ID>.lock を置き、閉じるときに消す。
・中身は1行で、パソコンを見分ける値・プロセスの番号と始まった時刻・開いた日時・印ごとの乱数だけ。実名・文書の名前・フォルダの
  パス・パソコンや利用者の名前は書かない（パソコンの名前は、文書ID と合わせて元に戻せない値にする）。
・異常終了で残った印：同じパソコンのものは、プロセスがもう動いていなければ、黙って外す。ほかのパソコンのものは、動いているかが
  分からないので、利用者が外せるようにする（dialogs.InUseDialog）。
・印を書けないフォルダ（読み取り専用など）では、印なしで続ける。印が働かなかったときは、保存するときに PDF の版で気づく
  （session.saved_elsewhere）。
"""
import hashlib
import os
import platform
import re
import secrets
from datetime import datetime
from pathlib import Path

EXTENSION = ".lock"
_LINE_RE = re.compile(r"VA Document 編集中 パソコン (\w+) プロセス (\d+)-(\d+) 日時 ([\d-]+ [\d:]+) 印 (\w+)")


class InUse(Exception):
    """文書が、ほかで編集中。here は、このパソコンの別の VA Document か、since は開いた日時（datetime）。"""

    def __init__(self, here, since):
        super().__init__("編集中")
        self.here, self.since = here, since


class Mark:
    """置いた印。"""

    def __init__(self, path, line):
        self.path, self.line = path, line

    def release(self):
        """印を消す（ほかの人が外して置き直した印は、消さない）。"""
        try:
            if self.path.read_text(encoding="utf-8") == self.line:
                self.path.unlink()
        except (OSError, ValueError):
            pass


def take(folder, doc_id, force=False):
    """文書 doc_id の印を folder に置いて Mark を返す。書けなければ None。ほかで編集中なら InUse（force なら、その印を外す）。"""
    path = Path(folder) / (doc_id + EXTENSION)
    pc = _pc(doc_id)
    pid, started = os.getpid(), _started(os.getpid()) or 0
    line = (f"VA Document 編集中 パソコン {pc} プロセス {pid}-{started} 日時 {datetime.now():%Y-%m-%d %H:%M} "
            f"印 {secrets.token_hex(8)}")
    for _ in range(2):
        try:
            with open(path, "x", encoding="utf-8", newline="") as f:     # ほかの人と同時に置いても、どちらか1つだけが成り立つ
                f.write(line)
            return Mark(path, line)
        except FileExistsError:
            if not force:
                _check(path, pc, pid)
            try:
                path.unlink(missing_ok=True)
            except OSError:
                return None
        except OSError:
            return None
    return None


def _check(path, pc, me):
    """置いてある印が、ほかで編集中のものなら InUse を出す。自分のもの・残ったもの・読めないものなら何もしない。"""
    try:
        m = _LINE_RE.fullmatch(path.read_text(encoding="utf-8"))
        since = datetime.strptime(m.group(4), "%Y-%m-%d %H:%M")
    except (OSError, ValueError, AttributeError):
        return
    pid, started = int(m.group(2)), int(m.group(3))
    if m.group(1) != pc:
        raise InUse(False, since)
    if pid != me and _started(pid) in (started, 0):
        raise InUse(True, since)


def _pc(doc_id):
    return hashlib.sha256(f"{doc_id} {platform.node()}".encode("utf-8")).hexdigest()[:16]


def _started(pid):
    """プロセスの始まった時刻を表す値。動いていなければ None、動いていても時刻が分からなければ 0。"""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        except OSError:
            pass
        return 0
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    handle = kernel.OpenProcess(0x1000, False, pid)             # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return 0 if ctypes.get_last_error() == 5 else None      # 5：ほかの利用者のプロセス
    try:
        code, times = wintypes.DWORD(), [wintypes.FILETIME() for _ in range(4)]
        if kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value != 259:     # 259：動いている
            return None
        if not kernel.GetProcessTimes(handle, *map(ctypes.byref, times)):
            return 0
        return times[0].dwHighDateTime << 32 | times[0].dwLowDateTime
    finally:
        kernel.CloseHandle(handle)
