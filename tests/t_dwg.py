"""DWG 轉檔：轉過去再讀回來要全部一樣；而且比對的程式真的抓得到掉東西。沒裝 .NET 就跳過。"""

import os, shutil, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp())
os.environ["CAD_CACHE"] = str(T / "cache")
sys.path[:0] = [str(R), str(R / "tools")]
import dwg

if not shutil.which("dotnet") or not shutil.which("dwg2dxf"):
    print("沒裝 .NET 或 LibreDWG，跳過\n0/0")
    sys.exit()
ok = n = 0


def want(name, cond, show=""):
    global ok, n
    n += 1
    ok += bool(cond)
    print("OK " if cond else "錯 ", name, show)


def run(src, out):
    q = subprocess.run(
        [sys.executable, str(R / "tools" / "dwg.py"), str(src), "-o", str(out)], capture_output=True, text=True
    )
    return q.returncode, q.stdout + q.stderr


D = R / "cases/03_detention/opus56_r2/output.dxf"
c, o = run(D, T / "a.dwg")
want("新的滯洪池：全部一樣，多重引線都在", c == 0 and "全部一樣" in o, o[-200:])
want("DWG 比 DXF 小一半以上", (T / "a.dwg").stat().st_size < D.stat().st_size / 2)
c, o = run(R / "cases/02_channel/opus56/output.dxf", T / "b.dwg")
want("舊排水溝：舊式引線的箭頭留著，檔頭指錯會換掉並回報", c == 0 and "全部一樣" in o and "ISO-25" in o, o[-300:])
c, o = run(T / "a.dwg", T / "c.dxf")
a = dwg.read(D)
bad, _ = dwg.compare(a, dwg.read(T / "c.dxf"))
want("DWG 轉回 DXF：兩套程式讀到的數量一樣，內容跟原檔一樣", c == 0 and "都一樣" in o and not bad, (o[-160:], bad[:3]))


# 別人拿我們的 DWG 去改再傳回來：沒改的東西，比對時要說沒改
sys.path.insert(0, str(R / "tools"))
import dxf_diff
from records import Dxf

for f in (
    D,
    *(R / "cases" / c / "output.dxf" for c in ("01_house/opus56", "02_channel/opus56_r2", "04_site_drainage/opus56")),
):
    w = T / (f.parents[1].name + ".dwg")
    dwg.to_dwg(f, w)
    d = dxf_diff.compare(Dxf.open(f), Dxf.open(w))
    want(
        f"{f.parents[1].name} 的 DWG 直接跟原本的 DXF 比，一個都沒變",
        not (d["changed"] or d["deleted"] or d["added"] or d["settings"]),
        [d["say"][k] for k in list(d["changed"])[:3]] + list(d["changed"].values())[:2] + d["settings"][:3],
    )


# 使用的人手上多半是 DWG：讀的指令直接吃得下，結果跟 DXF 一樣；要改的說清楚先轉檔
import contextlib, io
import cad, preview, verify

W = T / "直接給"
W.mkdir()
shutil.copy(T / "03_detention.dwg", W / "圖.dwg")
shutil.copy(D, W / "圖.dxf")
from concurrent.futures import ThreadPoolExecutor

import index

cache, index.CACHE = index.CACHE, T / "同時"  # 空的快取，才會真的一起轉
with ThreadPoolExecutor(4) as pool:
    got = list(pool.map(lambda _: dwg.text((W / "圖.dwg").read_bytes(), "圖.dwg"), range(4)))
want(
    "四條線同時讀同一張 DWG：都讀得到，內容一樣",
    len({len(Dxf(g).units) for g in got}) == 1 and len(got[0]) > 1e5,
    [len(g) for g in got],
)
index.CACHE = cache
x, y = (verify.run(W / f"圖.{k}") for k in ("dwg", "dxf"))
say_ = lambda r: sorted(q["say"] for k in ("fix", "look", "ok") for q in r[k])
want("直接查 DWG：結果跟查 DXF 一模一樣", say_(x) == say_(y), [q for q in say_(x) if q not in say_(y)][:3])
p, q = (Path(preview.render(W / f"圖.{k}", W / k, 60, only="D-03")[0]).read_bytes() for k in ("dwg", "dxf"))
want("直接轉 DWG：圖跟 DXF 轉的一個點都不差", p == q)


def do(*a, text=""):
    o, old = io.StringIO(), sys.stdin
    sys.stdin = io.StringIO(text)
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
        c = cad.main([str(x) for x in a])
    sys.stdin = old
    return c, o.getvalue()


was = (W / "圖.dwg").read_bytes()
c, o = do("edit", W / "圖.dwg", "-", "-m", "試", text='obj("#2D7")')
want(
    "改 DWG：旁邊已經有 DXF，就說改那一份，DWG 不動",
    c == 2 and "圖.dxf" in o and (W / "圖.dwg").read_bytes() == was,
    o[-200:],
)


def broken(f):
    b = dwg.read(D)
    f(b)
    b.saveas(T / "x.dxf")
    return dwg.compare(a, dwg.read(T / "x.dxf"))[0]


M = lambda b: b.modelspace()


def swap(b):
    l = b.paperspace(b.layout_names_in_taborder()[1])
    e = l.query("MTEXT")[0]
    l.unlink_entity(e)
    l.add_entity(e)


for name, f, word in (
    ("少一條多重引線", lambda b: M(b).delete_entity(M(b).query("MULTILEADER")[3]), "MULTILEADER 不見"),
    (
        "屬性字的靠右不見",
        lambda b: next(x for i in M(b).query("INSERT") for x in i.attribs if x.dxf.halign == 2).dxf.set("halign", 0),
        "halign",
    ),
    ("引線文字變純黑", lambda b: setattr(M(b).query("MULTILEADER")[0].context.mtext, "color", -1040187392), "字的顏色"),
    ("引線的線變成跟著圖層", lambda b: M(b).query("MULTILEADER")[0].dxf.set("leader_line_color", 3), "線的顏色"),
    ("尺寸換了樣式", lambda b: M(b).query("DIMENSION")[0].dxf.set("dimstyle", "D20"), "dimstyle"),
    ("圖層顏色變了", lambda b: b.layers.get("排水設施").dxf.set("color", 7), "color"),
    ("上下順序變了", swap, "上下順序"),
    (
        "視埠少凍結一個圖層",
        lambda b: setattr(
            next(v for v in b.paperspace(b.layout_names_in_taborder()[1]).query("VIEWPORT") if v.frozen_layers),
            "frozen_layers",
            [],
        ),
        "凍結圖層",
    ),
):
    r = broken(f)
    want("抓得到：" + name, len(r) >= 1 and any(word in x for x in r), r[:2])
print(f"{ok}/{n}")
