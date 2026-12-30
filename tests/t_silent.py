"""繪圖員隨口問的，不能不出聲就答錯：「有幾棵樹」「放流管離瓦斯管多遠」「B2 旁邊有沒有地界」。
每一題的答案都在圖上量過。沒有的要說沒有哪一樣，不能回 0 個，看起來像查過了。"""

import contextlib, io, json, os, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

T = Path(tempfile.mkdtemp())
os.environ["CAD_CACHE"] = str(T / "cache")
R0 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R0 / "tools"))
import domain, read as rd, things as th

F = R0 / "cases/04_site_drainage/opus56/output.dxf"
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def cli(fn, *a):
    o = io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
        c = fn([str(x) for x in a])
    return c, o.getvalue()


def lost(fn):
    try:
        fn()
        return ""
    except rd.Lost as e:
        return str(e)


R = rd.Reader(F, quiet=True)
tags = lambda q: [R.tag(x) for x in q["hits"]]

# ── 量的是管子，不是旁邊的溝，也不是那行字 ──
q = R.measure("放流管", "瓦斯")
say(q["crosses"] and "#F8 " in q["used"][0] and "瓦斯管" in q["used"][1], "放流管到瓦斯：量的是兩支管子，會交叉", q)
q = R.measure("放流管", "自來水")
say(q["crosses"] and "#SURVEY|1D6" in q["used"][1], "放流管到自來水：也是管子對管子", q)
a = next(x for x in R.rows("kind = 'MULTILEADER' and text like '放流管 φ300%'"))
say(
    [R.tag(x) for x in R.tip(a)] in (["#F8"], ["#F9"]),
    "引線寫放流管，箭頭旁邊有管也有溝：指的是管",
    [R.tag(x) for x in R.tip(a)],
)
q = R.measure("B1", "B2")
say(45 < q["dist_m"] < 55, "B1 是陰井，不會因為地下室也叫 B1 就量到地下室", q)
q = R.measure("陰井", "樹")
say("TREE-A" in q["used"][1] and 0 < q["dist_m"] < 2, "說「樹」也量得到底圖裡的喬木", q)

# ── --layer 可以寫是什麼，三個指令都一樣 ──
A = [set(tags(R.near("B2", 3, 99, layer=l))) for l in ("喬木", "樹", "TREE", "ARCH|TREE", "tr*")]
say(len(A[0]) == 3 and all(x == A[0] for x in A), "圖層寫「喬木」「樹」「TREE」都是同一層", A)
n = [R.inside("D-01", 999, layer=l)["total"] for l in ("喬木", "地界", "喬木|地界", "喬木,地界")]
say(n[0] and n[1] and n[2] == n[3] == n[0] + n[1], "一次給兩種：加起來，不是 0", n)
say(R.find("", layer="C-DRAN*")["total"] > R.find("", layer="C-DRAN")["total"] > 0, "用 * 的照舊")
say(R.find("", layer="瓦斯管")["total"] == 2, "測量圖的圖層前面有分類碼，只寫後面也找得到")
E = [
    lost(f)
    for f in (
        lambda: R.find("", layer="沒這層"),
        lambda: R.near("B2", layer="沒這層"),
        lambda: R.inside("D-01", layer="沒這*"),
    )
]
say(all("沒有哪個圖層叫" in e and "最像的" in e for e in E), "沒有那一層：說沒有，列出最像的，不是回 0 個", E)

# ── 一次問好幾個 ──
for q in ("#28F,#A8E", "#28F #A8E", "#28F、A8E"):
    c, o = cli(rd.main, "what", F, *q.split(" "))
    say(c == 0 and o.count("這是陰井 B2 的") == 2, f"一次問兩個編號，兩個都答：{q}", o[:300])

# ── 沒有編號、畫在底圖裡的 ──
c, o = cli(th.main, F, "喬木")
c2, o2 = cli(th.main, F, "樹")
say(c == c2 == 0 and "一共 16 個" in o and "一共 16 個" in o2, "有幾棵樹：16 棵，連底圖裡的都算", o2)
c, o = cli(th.main_blocks, F)
say("底圖 ARCH 裡還有" in o and "TREE-A 16" in o, "圖塊清單會說底圖裡還有哪些", o[-400:])
c, o = cli(th.main_blocks, F, "TREE-A")
say(c == 0 and o.count("#ARCH|") >= 16, "底圖裡的圖塊也列得出每一個", o[:300])
c, o = cli(th.main_blocks, F, "--json")
say({"TREE-A", "WARN"} <= {k["name"] for k in json.loads(o)}, "給程式讀的也有")
c, o = cli(th.main, F, "路燈")
say(c == 1 and "96914_路燈" in o, "不是圖塊、也沒有字的：說在哪一層", o)
c, o = cli(th.main, F, "沒有的東西")
say(c == 1 and "圖層：" not in o, "真的沒有，就說沒有", o)
W = domain.load().words("樹")
say("喬木" in W and not any("木木" in w for w in W), "換個說法不會換出怪字", W)

# ── 選項寫在哪裡都可以 ──
run = lambda *a: subprocess.run(
    [sys.executable, str(R0 / "cad.py"), *map(str, a)], capture_output=True, text=True, encoding="utf-8"
)
A = [run("find", F, "樹", "--layer", "喬木", "--json"), run("find", F, "--layer", "喬木", "樹", "--json")]
say(
    A[0].returncode == A[1].returncode == 0 and A[0].stdout == A[1].stdout,
    "要找的字寫在選項後面也收",
    A[1].stderr[-300:],
)
a = run("find", F, "--沒這個", "樹")
say(a.returncode == 2 and "--沒這個" in a.stderr, "真的沒有的選項還是會說", a.stderr[-200:])

# ── 存到哪裡：每個指令都收 -o 和 --out，不用記哪個收哪個 ──
O = Path(tempfile.mkdtemp())
got = [
    run("look", F, "B2", "-o", O / "a.png"),
    run("preview", F, "--only", "D-02", "--dpi", 20, "-o", O / "b"),
    run("preview", F, O / "c", "--only", "D-02", "--dpi", 20),
]
say(
    all(a.returncode == 0 for a in got) and (O / "a.png").exists() and all(list((O / k).glob("*.png")) for k in "bc"),
    "look、preview 都收 -o；preview 照舊寫資料夾也可以",
    [a.stderr[-200:] for a in got],
)

print(f"{sum(r)}/{len(r)}")
