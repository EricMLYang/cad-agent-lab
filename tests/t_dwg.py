"""DWG 轉檔：轉過去再讀回來要全部一樣；而且比對的程式真的抓得到掉東西。沒裝 .NET 就跳過。"""

import os, shutil, subprocess, sys, tempfile, time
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


# 從 DGN 貼過來的線型會在一個字典塞十幾萬筆零件。以前轉檔要筆數平方的時間，一張 14 MB 的圖跑不完
d = dwg.ezdxf.new("R2018")
d.modelspace().add_line((0, 0), (100, 0))
junk = d.rootdict.add_new_dict("ACAD_DGNLINESTYLECOMP")
for i in range(60000):
    junk.add_xrecord(f"樣式-{i}")
d.saveas(T / "dgn.dxf")
t0 = time.time()
c, o = run(T / "dgn.dxf", T / "dgn.dwg")
t0 = time.time() - t0
want(
    "DGN 線型的零件堆了六萬筆，也很快轉完，而且說沒有帶過去",
    t0 < 20 and "60000 筆 DGN 線型的零件" in o and (T / "dgn.dwg").exists(),
    (round(t0), o[-300:]),
)
# 上面那條看機器快慢，這一條不看：零件要先拿掉才交給轉檔程式，它讀 DXF 的字典要筆數平方的時間
many = dwg.read(T / "dgn.dxf")
rec = [sum(e.dxftype() == "XRECORD" for e in many.objects)]
cut = dwg.undgn(many)
rec.append(sum(e.dxftype() == "XRECORD" for e in many.objects))
many.saveas(T / "undgn.dxf")
want(
    "DGN 線型的零件，交給轉檔程式以前就拿掉了",
    cut == 60000 == rec[0] - rec[1]
    and dwg.DGN not in (T / "undgn.dxf").read_text(encoding="utf-8")
    and dwg.undgn(many) == 0,
    (cut, rec),
)


# 他在 AutoCAD 開著的 DWG：Windows 會擋住「不准別人寫」的開法，讀得到、收得回來才能用
def held(p):
    """像 AutoCAD 開著一張圖：自己要讀也要寫，別人只准讀。回傳放開的函式。Mac 沒有這種鎖，只看轉檔程式有沒有碰到原檔。"""
    if os.name != "nt":
        return lambda: None
    import ctypes
    from ctypes import wintypes as W

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE]
    k.CreateFileW.restype, k.CloseHandle.argtypes = W.HANDLE, [W.HANDLE]
    h = k.CreateFileW(str(p), 0x80000000 | 0x40000000, 1, None, 3, 0x80, None)  # 讀和寫；別人只准讀；檔要在
    assert h and h != W.HANDLE(-1).value, ctypes.get_last_error()
    return lambda: k.CloseHandle(h)


free, seen, real = held(T / "a.dwg"), [], dwg.convert
dwg.convert = lambda a, b, fix=None: seen.append(Path(a)) or real(a, b, fix)
try:
    _, m, d = dwg.to_dxf(T / "a.dwg", T / "開著.dxf")
    e = len(dwg.text((T / "a.dwg").read_bytes()))
finally:
    dwg.convert = real
    free()
want(
    "DWG 正開在 AutoCAD 裡，照樣讀得到、收得回來；轉檔程式不直接碰他的檔",
    m > 100 and not d and e > 1000 and T / "a.dwg" not in seen,
    (m, d, seen),
)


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


# 斜的標註（對齊標註）轉過去要還是斜的：以前 ezdxf 多寫一行角度 0，轉出來變成水平標註，3.16 印成 3.00
import ezdxf

b = ezdxf.new("R2018", setup=True)
b.units = 6
for l in (b.blocks.new("詳圖"), b.modelspace()):
    q = l.add_aligned_dim(p1=(0, 0), p2=(3, 1), distance=0.5)
    q.render()
    q.dimension.dxf.dimtype = 33
b.modelspace().add_blockref("詳圖", (10, 10))
C = T / "王小明 的圖" / "滯洪池（綉）"  # 中文的資料夾和檔名，還有一個 Big5 沒有的字
C.mkdir(parents=True)
b.saveas(C / "斜.dxf")
who = dwg.to_dwg(C / "斜.dxf", C / "斜.dwg")[-1]
want(
    "中文的檔名和資料夾：還是用 LibreDWG 讀回來比（Windows 上直接給它中文路徑，它說找不到檔，程式就當掉）",
    who == "LibreDWG" and dwg.libre(C / "斜.dwg", C / "斜回.dxf"),
    who,
)
b = dwg.read(C / "斜回.dxf")
L = [
    (e.dimtype, round(e.get_measurement(), 2))
    for l in (b.modelspace(), b.blocks.get("詳圖"))
    for e in l
    if e.dxftype() == "DIMENSION"
]
want("斜的標註：圖上的、圖塊裡的，轉成 DWG 還是斜的，數字沒變", L == [(1, 3.16)] * 2, L)
q = b.rootdict.get("ACAD_PLOTSTYLENAME")
want(
    "DWG 裡出圖樣式的預設值真的在：以前指到不存在的東西，別的 CAD 不給另存",
    q is not None and q.dxf.default in b.entitydb and "Normal" in q,
    q is not None and (q.dxf.default, list(q.keys())),
)


# 只是讀法不同的，不能說成改過：LibreDWG 會把五個圖層色號讀錯、有真彩色時不理色號；一個字在 DWG 只有一個高程；實體的識別碼不是形狀
# 2027-01-02 在 Windows 拿一份真的 DWG 試，說 55 個字、52 個 REGION、2 個圖層變了，AutoCAD 自己匯出卻都沒有變
from ezdxf.acis import api as acis
from ezdxf.render import forms


def odd():
    b = ezdxf.new("R2018", setup=True)
    b.dimstyles.get("EZ_RADIUS_INSIDE").dxf.dimatfit = 3  # 這一個真的會掉，不是誤報，這裡不看它
    m = b.modelspace()
    [b.layers.add(f"L{i}", color=i) for i in range(1, 256)]
    b.layers.get("L255").off()
    m.add_line((0, 0), (5, 5), dxfattribs={"true_color": 0x123456, "color": 3})
    for i, h in enumerate((0, 1, 2, 4)):  # 插入點有高程，對齊點寫 0：測量圖的高程字常常這樣
        m.add_text(
            f"{h}", height=2, dxfattribs={"insert": (20 * i, 7, 5.5), "halign": h, "align_point": (20 * i + 3, 8, 0)}
        )
    acis.export_dxf(m.add_region(), [acis.body_from_mesh(forms.cube())])
    return b


odd().saveas(T / "讀法.dxf")
c, o = run(T / "讀法.dxf", T / "讀法.dwg")
want("色號、真彩色、字的高程、REGION 的識別碼：只是讀法不同，不算變", c == 0 and "全部一樣" in o, o[-700:])
b = odd()  # 真的變了的，每一種都還要說得出來
b.layers.get("L30").color = 31
b.layers.get("L38").color = 176  # 不是它會讀錯的那一種
m = b.modelspace()
m.query("LINE")[0].dxf.true_color = 0x123457
t = m.query("TEXT")[1]
t.dxf.align_point = t.dxf.align_point + ezdxf.math.Vec3(1, 0, 0)
acis.export_dxf(m.query("REGION")[0], [acis.body_from_mesh(forms.cube().scale_uniform(2))])
b.saveas(T / "真的變.dxf")
L = " ".join(dwg.compare(dwg.read(T / "讀法.dxf"), dwg.read(T / "真的變.dxf"), libre=True)[0])
want(
    "真的變的照樣報：圖層色號兩個、真彩色、字的位置、REGION 的形狀",
    all(k in L for k in ("2 個 layers 的 color", "LINE 的 true_color", "TEXT 的 align_point", "REGION 的形狀資料")),
    L,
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
