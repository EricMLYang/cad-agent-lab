"""Windows 和 Mac 都要一樣好用。兩邊不同的地方：換行、路徑的斜線、字碼、開著的檔、外面的程式裝在哪。
另一種電腦才會發生的事，用假裝的方式也測得到，所以在哪一邊跑都全部跑。"""

import contextlib, hashlib, io, os, re, shutil, subprocess, sys, tempfile, types, zipfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(R / "tools"), str(R)]
import dim_fix, ezdxf, outfit, records  # noqa: F401
from records import Bad

T = Path(tempfile.mkdtemp())
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def stop(fn):
    try:
        fn()
    except Bad as e:
        return str(e)
    return ""


# ---- 換行和斜線 ----
d = ezdxf.new("R2018")
d.modelspace().add_text("甲")
d.saveas(T / "a.dxf")
say(b"\r\n" not in (T / "a.dxf").read_bytes(), "存出來的 DXF 兩邊一個位元組都不差：換行一律是 LF")
say(records.rel(T / "圖" / "剖面.dxf", T) == "圖/剖面.dxf", "給人看、給 git 的路徑一律用 /")
raw = subprocess.run(["git", "check-attr", "eol", "text", "--", "cad.py", "cases/x.dxf", "安裝.cmd"], cwd=R, capture_output=True)  # fmt: skip
raw = raw.stdout.decode("utf-8", "replace")
say(
    "cad.py: eol: lf" in raw and "cases/x.dxf: text: unset" in raw and re.search(r"cmd\"?: eol: crlf", raw),
    "git 抓下來：程式是 LF，DXF 原封不動，.cmd 是 CRLF",
    raw,
)

# ---- 字碼 ----
W = "圖層,用途\n地下室,要避開\n"
for name, b in (
    ("UTF-8", W.encode()),
    ("Excel 存的 UTF-8", b"\xef\xbb\xbf" + W.replace("\n", "\r\n").encode()),
    ("Excel、舊記事本存的 Big5", W.replace("\n", "\r\n").encode("cp950")),
    ("PowerShell 5 存的 UTF-16", b"\xff\xfe" + W.replace("\n", "\r\n").encode("utf-16-le")),
):
    (T / "表.csv").write_bytes(b)
    say(records.wording(T / "表.csv") == W, f"{name}，讀得到一樣的字", records.wording(b))
env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
go = lambda *a, **k: subprocess.run([sys.executable, *a], cwd=R, capture_output=True, **k)
q = go("-X", "utf8=0", "cad.py", env={**env, "PYTHONIOENCODING": "cp950"})
say("讀圖、改圖、查圖" in q.stdout.decode("utf-8", "replace"), "接管線時一律印 UTF-8，不看電腦設的是哪一種", q.stderr[-200:])  # fmt: skip


def feed(b):
    old, sys.stdin = sys.stdin, types.SimpleNamespace(buffer=io.BytesIO(b), read=lambda: "")
    try:
        return records.piped()
    finally:
        sys.stdin = old


say(feed('swap("#1", "甲", "乙")\r\n'.encode("cp950")) == 'swap("#1", "甲", "乙")\n', "cmd 用管線送進來的中文讀得到")
say(
    "問號" in stop(lambda: records.sure('swap("#1", "??", "??")')),
    "舊的 PowerShell 把中文變成問號，要講清楚，不能照問號去改",
)

# ---- 別的程式開著 ----
(T / "開著.dxf").write_bytes(b"old")
(T / "新的").write_bytes(b"new")
real, os.replace = os.replace, lambda *a: (_ for _ in ()).throw(PermissionError(13, "in use"))
try:
    t = stop(lambda: records.swap_in(T / "新的", T / "開著.dxf", wait=0.2))
finally:
    os.replace = real
say("AutoCAD" in t and (T / "開著.dxf").read_bytes() == b"old" and not (T / "新的").exists(), "圖被別的程式開著：說清楚，原檔不動，不留半成品", t)  # fmt: skip
(T / "新的").write_bytes(b"new")
say(not records.swap_in(T / "新的", T / "開著.dxf") and (T / "開著.dxf").read_bytes() == b"new", "沒有人開著就換得進去")


def fail(*_):
    raise PermissionError(13, "in use")


import index  # noqa: E402

(T / "索引").write_bytes(b"same")
(T / "半成品").write_bytes(b"same")
real, os.replace = os.replace, fail
try:
    index.settle(T / "半成品", T / "索引", wait=0.2)
finally:
    os.replace = real
say(
    not (T / "半成品").exists() and (T / "索引").read_bytes() == b"same",
    "兩個工作同時做好同一份、換不掉：用別人做好的那份，不當掉",
)
P = [subprocess.Popen([sys.executable, str(R / "cad.py"), "map", str(R / "cases/04_site_drainage/input/base_arch.dwg")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, "CAD_CACHE": str(T / "同時")}) for _ in range(3)]  # fmt: skip
Q = [(*p.communicate(), p.returncode) for p in P]
say(
    all(c == 0 and o == Q[0][0] for o, _, c in Q),
    "三個人同時第一次讀同一張 DWG，都讀得到，答案一樣",
    [e[-300:] for _, e, c in Q if c],
)

# ---- 從 Git Bash 叫安裝檔（Claude Code 在 Windows 就是這樣）：同名的程式會先找到 Git 帶的 ----
t = (R / "tools/setup/windows.cmd").read_text(encoding="ascii")
bare = [l for l in t.splitlines() if not l.startswith("rem") and re.search(r"(?<![\w\\.])(?:tar|curl|certutil|findstr|find|sort|where|chcp)(?:\.exe|\.com)? ", l)]  # fmt: skip
say(
    not bare and t.count('"%SYS%\\') >= 5,
    "Windows 的安裝檔指定用 Windows 自己的 tar、curl，不會叫到 Git 帶的那一支",
    bare,
)

# ---- 真的拖到 審圖.cmd 上：檔案總管就是這樣叫它的，有空格的才加引號 ----
if os.name == "nt" and os.environ.get("GITHUB_ACTIONS"):
    K = T / "拖 一次"
    K.mkdir()
    shutil.copy(R / "cases/03_detention/opus56_r2/output.dxf", K / "滯洪池.dxf")
    (K / "紀錄.txt").write_bytes("審查意見\r\n甲委員：\r\n1. W7 溝底高程請改為 102.70。\r\n2. 無意見。\r\n".encode("cp950"))  # fmt: skip
    pull = lambda *f: subprocess.run(" ".join(f'"{x}"' if " " in str(x) else str(x) for x in (R / "審圖.cmd", *f)), stdin=subprocess.DEVNULL, capture_output=True, timeout=240, env=env)  # fmt: skip
    q = pull(K / "滯洪池.dxf", K / "紀錄.txt")
    o = q.stdout.decode("utf-8", "replace") + q.stderr.decode("utf-8", "replace")
    say("2 條意見" in o and (K / "滯洪池_回覆表.docx").is_file() and (K / "滯洪池.agent").is_file(), "圖和會議紀錄拖到 審圖.cmd：中文檔名、空格、Big5 的紀錄都讀得到，回覆表寫好了", o[-900:])  # fmt: skip
    q = pull(K / "滯洪池.dxf", K / "滯洪池_回覆表.docx")
    o = q.stdout.decode("utf-8", "replace") + q.stderr.decode("utf-8", "replace")
    say("沒有回" in o and "102.70" in o, "再拖回覆表：核對得出來", o[-900:])
    q = pull(K / "滯洪池.dxf")
    o = q.stdout.decode("utf-8", "replace") + q.stderr.decode("utf-8", "replace")
    say((K / "滯洪池_審圖.html").is_file(), "只拖圖：做出審圖頁", o[-900:])
else:
    print("略過：真的拖到 審圖.cmd 上（會打開 Word 和瀏覽器，只在 GitHub 的 Windows 上跑）")

# ---- 程式自己當掉 ----
import cad  # noqa: E402

real, cad.go, cad.HERE = (cad.go, cad.HERE), lambda a: 1 / 0, T
err, sys.stderr = sys.stderr, io.StringIO()
try:
    code, t = cad.main(["what", "圖.dxf"]), sys.stderr.getvalue()
finally:
    sys.stderr, (cad.go, cad.HERE) = err, real
note = T / ".cad/上次的錯.txt"
say(code == 3 and "不是你的圖有問題" in t and "ZeroDivisionError" in note.read_text(encoding="utf-8"), "程式自己當掉：說人話，整串錯誤存成檔可以傳給幫忙的人", (code, t[-300:]))  # fmt: skip

import ezdxf, vault  # noqa: E402

d = ezdxf.new("R2018")
d.modelspace().add_text("甲", dxfattribs={"insert": (0, 0)})
d.saveas(T / "有人開.dxf")
h = d.modelspace()[0].dxf.handle
say(not vault.opened(T / "有人開.dxf"), "沒有人開著，不吭聲")
(T / "有人開.dwl").write_bytes("王小明\r\nPC-07\r\n".encode("cp950"))
with vault.edit(T / "有人開.dxf", "改字", check=False) as d:
    d.entitydb[h].dxf.text = "乙"
t = vault.say("save", d.result)
say("王小明 正在 AutoCAD 開著" in t and "改 1" in t, "有人在 AutoCAD 開著同一張圖：改得成，但要提醒他會蓋掉", t)
(T / "有人開.dwl").write_bytes(b"")
say(vault.opened(T / "有人開.dxf") == "有人", "看不出來是誰也要提醒")

# ---- 外面的程式 ----
z = T / "pack.zip"
with zipfile.ZipFile(z, "w") as f:
    f.writestr("top/bin/tool.exe", "x")
    f.writestr("top/bin/other.exe", "x")
    f.writestr("top/LICENSE", "x")
code = hashlib.sha256(z.read_bytes()).hexdigest()
got = outfit.fetch(z.as_uri(), code, T / "盒" / "tool", r"tool\.exe$|LICENSE")
have = sorted(p.relative_to(got).as_posix() for p in got.rglob("*") if p.is_file())
say(have == ["LICENSE", "bin/tool.exe"], "下載回來只留要用的，最外面那一層拿掉", have)
t = stop(lambda: outfit.fetch(z.as_uri(), "0" * 64, T / "盒" / "tool", "."))
say("不一樣" in t and (got / "bin/tool.exe").is_file(), "指紋不對就不用，原來的還在", t)
say(all(re.fullmatch(r"[0-9a-f]{64}", x[3]) and x[2].startswith("https://") for x in outfit.GET.values()), "每一個要下載的都寫了指紋")  # fmt: skip
say(all(outfit.how(n) for n in (*outfit.GET, ".NET")), "每一樣缺了都說得出這台電腦要怎麼補")
uv = [set(re.findall(r"uv/releases/download/([\d.]+)/", (R / "tools/setup" / f).read_text(encoding="utf-8"))) for f in ("windows.cmd", "mac.sh")]  # fmt: skip
say(len(uv[0]) == 1 and uv[0] == uv[1], "Windows 和 Mac 裝的 uv 是同一版", uv)

other, had = (
    T / "Git 帶的",
    os.environ["PATH"],
)  # Git for Windows 的 mingw64/bin 裡有一個同名、不同家的 pdftotext，讀中文整個不見
other.mkdir()
if outfit.WIN:
    shutil.copy(Path(os.environ["SystemRoot"], "System32/where.exe"), other / "pdftotext.exe")
else:
    (other / "pdftotext").write_text("#!/bin/sh\necho 'pdftotext version 4.00, Glyph & Cog'\n")
    (other / "pdftotext").chmod(0o755)
os.environ["PATH"] = f"{other}{os.pathsep}{had}"
outfit.pdftotext.cache_clear()
seen = outfit.works("poppler") and outfit.pdftotext()
say(shutil.which("pdftotext") and not str(seen).startswith(str(other)), "PATH 前面有別家的 pdftotext，不會拿來用", seen)
os.environ["PATH"] = str(other)
outfit.pdftotext.cache_clear()
say(outfit.works("poppler") == "", "只有別家的，算沒有裝，doctor 會叫人補")
os.environ["PATH"] = had
outfit.pdftotext.cache_clear()
zh = next(
    (f for f in ("C:/Windows/Fonts/msjh.ttc", "/System/Library/Fonts/STHeiti Medium.ttc") if Path(f).is_file()), ""
)
if zh and outfit.works("poppler"):  # 需求是 PDF 的，中文真的讀得到。以前在 Git Bash 裡只剩「B2 22.70」
    import ledger, matplotlib

    matplotlib.use("Agg")
    matplotlib.rcParams["pdf.fonttype"] = 42
    import matplotlib.pyplot as plt
    from matplotlib.font_manager import FontProperties

    p = plt.figure(figsize=(6, 3))
    p.text(0.1, 0.5, "陰井 B2 溝底高程 22.70 公尺", fontproperties=FontProperties(fname=zh), fontsize=16)
    p.savefig(T / "需求.pdf")
    os.environ["PATH"] = f"{other}{os.pathsep}{had}"
    outfit.pdftotext.cache_clear()
    t = ledger.pages(T / "需求.pdf")[0][1]
    os.environ["PATH"] = had
    say("陰井" in t and "溝底高程" in t and "22.70" in t, "PDF 需求裡的中文讀得到，不是只剩英文和數字", t[:80])
else:
    print("略過 PDF 的中文（這台電腦沒有 poppler，或沒有中文字型）")

# ---- 同時開的程序被系統終止一個（記憶體不夠） ----
(T / "dies.py").write_text("""import os, pathlib
def once(q):
    n, f = q
    if n == 2 and not pathlib.Path(f).exists():
        pathlib.Path(f).write_text("x")
        os._exit(1)
    return n * 10
""")
sys.path.insert(0, str(T))
import dies  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()) as e:
    got = records.spread(dies.once, [(n, str(T / "死過了")) for n in range(5)])
say(got == [0, 10, 20, 30, 40] and (T / "死過了").exists() and "一件一件" in e.getvalue(), "同時做的程序死了一個：自己重做，結果一樣，會說為什麼慢", (got, e.getvalue()))  # fmt: skip

old = outfit.dotnets, outfit._list
sets = {"舊的": [((8, 0, 34), "8.0.34"), ((9, 0, 23), "9.0.23")], "新的": [((10, 0, 15), "10.0.15")], "空的": []}
outfit.dotnets, outfit._list = lambda: ["空的", "舊的", "新的"], lambda p, what: sorted(sets[p], reverse=True)
outfit.runtime.cache_clear()
try:
    a = outfit.runtime()
    outfit.runtime.cache_clear()
    outfit.dotnets = lambda: ["空的", "舊的"]
    b = outfit.runtime()
finally:
    outfit.dotnets, outfit._list = old
    outfit.runtime.cache_clear()
say(a == ("新的", "10.0.15") and not outfit.old(a[1]), "有好幾個 .NET，用最新的那一個開別人的檔", a)
say(b == ("舊的", "9.0.23") and outfit.old(b[1]), "只有停止更新的，認得出來", b)
s = (R / "tools/dwg_src/dwg.csproj").read_text(encoding="utf-8")
say("<RollForward>LatestMajor</RollForward>" in s, "轉檔程式會跑在這台電腦最新的 .NET 上，不會停在編它的那一版")

# ---- 叫別的 agent ----
import json, run_draw  # noqa: E402

(T / "空 格").mkdir()
(T / "空 格/recv.py").write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
if os.name == "nt":  # npm 裝的 claude、codex 在 Windows 是 .cmd，參數會先經過 cmd 再轉手一次
    f = T / "空 格/fake.cmd"  # 內容只用英文：英文版 Windows 的 .cmd 裡寫不了中文，Python 的路徑用環境變數帶進去
    f.write_bytes(b'@ECHO off\r\n"%CAD_TEST_PY%" "%~dp0recv.py" %*\r\n')
else:
    f = T / "空 格/fake"
    f.write_text(f'#!/bin/sh\nexec "$CAD_TEST_PY" "{T}/空 格/recv.py" "$@"\n', encoding="utf-8")
    f.chmod(0o755)
for make, model in ((run_draw.claude, "claude-opus-5-6"), (run_draw.codex, "gpt-6.3-astra")):
    cmd, _ = make(T / "案子 一", model)
    q = subprocess.run([str(f), *cmd[1:]], capture_output=True, env={**os.environ, "CAD_TEST_PY": sys.executable})
    say(json.loads(q.stdout or b"[]") == cmd[1:], f"叫 {cmd[0]} 的參數（括號、引號、中文路徑）轉手以後一字不差", q.stderr[-200:])  # fmt: skip

# ---- 雙擊就能用的 ----
for n in ("安裝", "審圖"):
    w, m = (R / f"{n}.cmd").read_bytes(), (R / f"{n}（Mac）.command").read_bytes()
    say(w.isascii() and b"\r\n" in w and b"\n" not in w.replace(b"\r\n", b""), f"{n}.cmd 只用英文和 CRLF，哪一種語言的 Windows 都讀得懂")  # fmt: skip
    say(m.startswith(b"#!/bin/") and b"\r" not in m, f"{n}（Mac）.command 是 Mac 跑得起來的格式")
mode = subprocess.run(
    ["git", "ls-files", "-s", "安裝（Mac）.command", "審圖（Mac）.command"], cwd=R, capture_output=True
).stdout
say(mode.count(b"100755") == 2 or not mode, "Mac 的兩個檔在 git 裡是可以執行的", mode)

# ---- 測試分份跑 ----
sys.path.insert(0, str(R / "tests"))
import run as suite  # noqa: E402

suite.SLOW, got = T / "秒數.json", []
suite.SLOW.write_text(json.dumps({"records": 9, "missed": 5, "rules": 5}), encoding="utf-8")
for k in "123":  # 一份跑完才跑下一份，跟三台電腦、三個視窗先後開始一樣
    with contextlib.redirect_stdout(io.StringIO()) as o:
        suite.main(["records", "missed", "rules", "--part", f"{k}/3"])
    got += re.findall(r"^(?:過  |沒過) (\S+)　", o.getvalue(), re.M)
say(sorted(got) == ["missed", "records", "rules"], "測試分成幾份先後跑，每一支剛好跑到一次", got)
# ---- 編轉檔程式：.NET 的家目錄換成暫存的，它會當成第一次用，把暫存路徑寫進使用者永久的 PATH、裝一張開發用的憑證 ----
import dwg  # noqa: E402

real, saw = subprocess.run, {}
subprocess.run = lambda c, **k: saw.update(k["env"]) or type("", (), {"returncode": 1, "stdout": "", "stderr": ""})
try:
    dwg._build("dotnet")
except dwg.Bad:
    pass
finally:
    subprocess.run = real
say(
    saw.get("DOTNET_ADD_GLOBAL_TOOLS_TO_PATH") == saw.get("DOTNET_GENERATE_ASPNET_CERTIFICATE") == "0",
    "編轉檔程式不會改使用者的 PATH，也不會裝憑證",
    {k: v for k, v in saw.items() if k.startswith("DOTNET")},
)

# ---- 哪一版的工具：ZIP 是打包的時候寫好的，git 抓的問 git。回報問題才知道用的是哪一份 ----
box, ask, note = outfit.ROOT, outfit.edition.__wrapped__, T / "版本/tools/setup/version.txt"
note.parent.mkdir(parents=True)
got = []
try:
    outfit.ROOT = T / "版本"
    for x in ("abc1234 2027-01-02\n", "$Format:%h %cs$\n"):  # 第二種是沒有 git、又不是 GitHub 打包的
        note.write_text(x, encoding="utf-8")
        got.append(ask())
    note.unlink()
    got.append(ask())
finally:
    outfit.ROOT = box
say(got == ["abc1234 2027-01-02", "", ""], "說得出是哪一版的工具，看不出來就不說", got)
say(
    "tools/setup/version.txt export-subst" in (R / ".gitattributes").read_text(encoding="utf-8")
    and "工具 " in cad.which(),
    "GitHub 打包 ZIP 會寫進版本，當掉的紀錄也有",
    cad.which(),
)

print(f"{sum(r)}/{len(r)}")
