"""測試開的暫存資料夾都放進同一個，跑完自己收掉，不要留在使用者的電腦裡。每支測試開頭 import 就好。
Windows 和 Mac 不一樣的地方也集中在這裡：開著的檔刪不掉、git 的檔是唯讀的、沒有 fork。"""

import atexit, gc, os, shutil, sqlite3, stat, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_all_start_methods, get_context
from pathlib import Path

HERE = str(Path(tempfile.mkdtemp(prefix="cadtest_")).resolve())  # Windows 的暫存區可能寫成 LO5634~1，先換成全名
tempfile.tempdir = os.environ["TMPDIR"] = os.environ["TEMP"] = os.environ["TMP"] = HERE


def wipe(*F):
    """刪檔案或整個資料夾。自己還開著的索引先關掉，唯讀的先解開。"""
    gc.collect()
    for c in [c for c in gc.get_objects() if type(c) is sqlite3.Connection]:
        c.close()

    def again(do, f, _):
        os.chmod(f, stat.S_IRWXU)
        do(f)

    for f in map(Path, F):
        shutil.rmtree(f, onexc=again) if f.is_dir() else f.unlink(missing_ok=True)


def pool(n):
    """n 個程序，跑 tools/ 裡的函式。沒有 fork 的時候，新程序會把整支測試從頭再跑一次，所以先把它藏起來。"""
    if "fork" in get_all_start_methods():
        return ProcessPoolExecutor(n, mp_context=get_context("fork"))
    m = sys.modules["__main__"]
    m.__spec__ = None
    m.__dict__.pop("__file__", None)
    return ProcessPoolExecutor(n)


@atexit.register
def last():
    os.chdir(os.path.dirname(HERE))
    try:
        wipe(HERE)
    except OSError:  # 還有別的程序開著，留給系統清
        pass
