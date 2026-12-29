"""測試開的暫存資料夾都放進同一個，跑完自己收掉，不要留在使用者的電腦裡。每支測試開頭 import 就好。"""

import atexit, os, shutil, tempfile

HERE = tempfile.mkdtemp(prefix="cadtest_")
tempfile.tempdir = os.environ["TMPDIR"] = HERE
atexit.register(shutil.rmtree, HERE, ignore_errors=True)
