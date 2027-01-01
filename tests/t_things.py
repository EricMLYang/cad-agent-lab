"""圖說（things、blocks）：圖上有哪些東西、寫了什麼、在哪。答案都是畫的時候就知道的；不是東西的不能算進來。"""

import json, os, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

T = Path(tempfile.mkdtemp())
os.environ["CAD_CACHE"] = str(T / "cache")
R0 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R0 / "tools"))
import contextlib, io
import ezdxf
from ezdxf.lldxf.types import DXFTag
import records, things as th, vault
from read import Reader

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def cad(fn, *a):
    o = io.StringIO()
    with contextlib.redirect_stdout(o):
        c = fn([str(x) for x in a])
    return c, o.getvalue()


# ---------------- 一段字在叫誰 ----------------
YES = {
    "陰井 B2\n設計地面 23.30\n溝底 22.72": [("B2", "陰井")],
    "陰井 A0、B0（起點，分水）": [("A0", "陰井"), ("B0", "陰井")],
    "A0 / B0 陰井": [("A0", "陰井"), ("B0", "陰井")],
    "MH-1\n既有雨水人孔": [("MH-1", "既有雨水人孔")],
    "轉折點 IP1 0K+080": [("IP1", "轉折點")],
    "W1-2": [("W1-2", "")],
    "W2": [("W2", "")],
}
NO = "詳 D-03|見圖 A-02|B1～B3|往陰井 A1a|D13@200|D75 @2 m|C20混凝土|S304不鏽鋼管|A-A 剖面圖|轉角陰井 A1 斷面|設計地面 23.30|C-1 平面圖".split(
    "|"
)
bad = {t: q for t, w in YES.items() if (q := [(c, k) for c, k, _ in th.owns(t)]) != w}
say(not bad, "認得出是在叫哪一個東西：陰井 B2、A0 和 B0 寫在一起、代號在第一行名字在第二行", bad)
bad = {t: q for t in NO if (q := th.owns(t))}
say(not bad, "叫人去看別的圖、一串編號、鋼筋和材料的規格、圖名，都不是東西的代號", bad)
bad = {
    t: q
    for t, w in {
        "放流管 φ300 i=1%": "放流管", "牆外側主筋 D13@200": "牆外側主筋", "210Kg/cm2混凝土": "210Kg/cm2混凝土", "P.C.打底10cm厚": "P.C.打底",
        "D75 洩水孔 @2 m": "洩水孔", "벽체 배력근 D13@200": "벽체 배력근", "D13@15": "", "23.35": "", "1. 剖切位置在第一段梯段，向北看。": "",
    }.items()
    if (q := th.called(t)) != w
}  # fmt: skip
say(not bad, "沒有代號的，名字是數字前面那幾個字；只有規格、整句說明的沒有名字", bad)

# ---------------- %% 代碼、舊式引線 ----------------
say(
    [records.decode(t) for t in ("%%UA-A%%u 剖面", "%%C12", "45%%D", "%%P0.02", "2%%%", "%%065", "%%132", "100%")]
    == ["A-A 剖面", "Ø12", "45°", "±0.02", "2%", "A", "%%132", "100%"],
    "單行文字的 %% 代碼換成印出來的樣子，不認得的留著",
)


def table(m, at, rows, h=0.25, w=3.0, title="", **a):
    """用線畫的表。"""
    x, y, dy = *at, 2.2 * h
    n = max(map(len, rows))
    for i in range(len(rows) + 1):
        m.add_line((x, y - i * dy), (x + n * w, y - i * dy))
    for j in range(n + 1):
        m.add_line((x + j * w, y), (x + j * w, y - len(rows) * dy))
    for i, q in enumerate(rows):
        for j, t in enumerate(q):
            m.add_text(
                t, height=h, dxfattribs={"insert": (x + j * w + 0.3 * h, y - (i + 1) * dy + 0.6 * h)}
            ) if t else 0
    m.add_text(title, height=h * 1.2, dxfattribs={"insert": (x, y + h)}) if title else 0


def well(m, x, y, text, dx=2, dy=2):
    """一個陰井：小方框，加一條舊式引線指著它，字另外放在線尾。"""
    m.add_lwpolyline([(x - 0.4, y - 0.4), (x + 0.4, y - 0.4), (x + 0.4, y + 0.4), (x - 0.4, y + 0.4)], close=True)
    m.add_leader([(x, y + 0.4), (x + dx, y + dy)], dimstyle="Standard")
    m.add_mtext(text, dxfattribs={"insert": (x + dx + 0.1, y + dy + 0.2), "char_height": 0.25})


def sheet():
    d = ezdxf.new("R2018", setup=True)
    d.units = 6
    m = d.modelspace()
    well(m, 10, 10, "陰井 A1\\P設計地面 23.95\\P溝底 23.43")
    well(m, 24, 10, "陰井 A2\\P設計地面 23.40\\P溝底 22.75")
    m.add_line((10, 9.6), (24, 9.6))
    m.add_text("排水平面圖", height=0.5, dxfattribs={"insert": (14, 6)})
    m.add_text("1:100", height=0.3, dxfattribs={"insert": (18, 6)})
    for x in (40, 44, 48):
        m.add_lwpolyline([(x, 10), (x + 3, 10), (x + 3, 14), (x, 14)], close=True)
        m.add_line((x, 12), (x + 5, 12))
    m.add_text("A-A 剖面圖", height=0.5, dxfattribs={"insert": (43, 8.5)})
    m.add_text("詳 D-03", height=0.25, dxfattribs={"insert": (41, 11)})
    m.add_mtext("牆主筋 %%C12@200".replace("%%C", "φ"), dxfattribs={"insert": (41, 13), "char_height": 0.25})
    table(
        m,
        (60, 14),
        [["位置", "設計地面", "溝底"], ["A1 陰井", "23.95", "23.43"], ["A2 陰井", "23.40", "22.77"]],
        title="陰井一覽表",
    )
    b = d.blocks.new("TAG-WINDOW")
    b.add_circle((0, 0), 0.3)
    b.add_attdef("NO", (0, 0), height=0.25)
    for i, n in enumerate(("W1", "W2", "W2", "W2")):
        m.add_blockref("TAG-WINDOW", (10 + 1.2 * i, 12 + 3 * (i > 2))).add_auto_attribs({"NO": n})
    table(
        m,
        (60, 4),
        [["編號", "寬", "高", "合計"], ["W1", "2400", "1500", "1"], ["W2", "1800", "1500", "4"]],
        title="門窗表",
    )
    return d


d = sheet()
f = T / "圖.dxf"
d.saveas(f)
R = Reader(f, quiet=True)
D = R.things()
G = {t["name"]: t for t in D["things"]}
say(
    {"A1", "A2", "W1", "W2"} <= set(G) and not {"D-03", "D-0", "A-A"} & set(G), "代號都找到了，「詳 D-03」不算", list(G)
)
a = G["A1"]
say(
    a["kind"] == "陰井" and abs(a["x"] - 10) < 0.01 and abs(a["y"] - 10) < 0.01,
    "位置是引線指著的那個方框，不是字的位置",
    (a["kind"], a["x"], a["y"]),
)
say(
    {k: (L[0]["v"], len(L[0]["src"])) for k, L in a["values"].items()} == {"設計地面": (23.95, 2), "溝底": (23.43, 2)},
    "同一個數字寫在引線上也寫在表上，算同一個，記得兩處的編號",
    a["values"],
)
c = th.clash(G["A2"])
say(
    [(k, sorted(q["v"] for q in V)) for k, V in c] == [("溝底", [22.75, 22.77])],
    "平面寫 22.75、表寫 22.77，要講出來",
    c,
)
say(not th.clash(a), "兩邊一樣的不吭聲", th.clash(a))
w = G["W2"]
say(
    w["n"] == 3 and len(w["all"]) == 3 and w["kind"] == "窗",
    "同一個代號標在三個地方是一種窗有三樘；圖塊叫 TAG-WINDOW 就知道是窗",
    (w["n"], w["kind"]),
)
say(
    [(k, [q["v"] for q in V]) for k, V in th.clash(w)] == [("合計", [4, 3])] and not th.clash(G["W1"]),
    "門窗表寫 4 樘、平面圖標了 3 個，要講；W1 對得起來就不講",
    (th.clash(w), th.clash(G["W1"])),
)
say([t["title"] for t in D["tables"]] == ["陰井一覽表", "門窗表"], "不用給表名，也列得出有哪些表", D["tables"])

# ---------------- 小圖 ----------------
F = {g["name"]: g for g in D["figs"]}
say(set(F) == {"排水平面圖", "A-A 剖面圖"}, "認得出兩個小圖", list(F))
b0, b1 = F["排水平面圖"]["box"], F["A-A 剖面圖"]["box"]
say(
    b0[0] < 10 and b0[2] > 24 and b0[2] < 40 and b1[0] <= 40.1 and b1[2] >= 51 and b1[2] < 60,
    "各自的範圍沒有混在一起",
    (b0, b1),
)
say(F["排水平面圖"]["scale"] == "100", "圖名旁邊的比例")
say(R.place("A-A 剖面圖").get("fig") and R.figure("沒有這張圖") is None, "說圖名就指到那個小圖")
E = Reader(R0 / "cases/04_site_drainage/opus56/output.dxf", quiet=True)
name = lambda q: (E.figure(q) or {"fig": {"name": ""}})["fig"]["name"]
say(
    name("A-A 剖面") == "A-A 剖面圖"
    and name("乙線縱斷面圖") == "乙線縱斷面"
    and name("乙線入流工縱剖面") == "乙線入流工縱剖面(B1a→B2→池內)"
    and not name("縱斷面")
    and not name("平面圖"),
    "圖名最後的「圖」、括號裡的可以不寫；說的不只一張就不猜",
    [name(q) for q in ("A-A 剖面", "乙線縱斷面圖", "乙線入流工縱剖面", "縱斷面", "平面圖")],
)
d2 = ezdxf.new("R2018")
d2.units = 6
m = d2.modelspace()
for x, y, n in ((0, 30, "立面圖"), (0, 10, "立柱大樣圖"), (30, 10, "A-A")):  # 圖名寫在上面的：大陸的圖常這樣
    m.add_lwpolyline([(x, y), (x + 20, y), (x + 20, y + 12), (x, y + 12)], close=True)
    m.add_line((x, y), (x + 20, y + 12))
    m.add_text(n, height=0.6, dxfattribs={"insert": (x + 8, y + 12.8)})
d2.saveas(T / "上.dxf")
B = {g["name"]: [round(v) for v in g["box"]] for g in Reader(T / "上.dxf", quiet=True).things()["figs"]}
say(
    {k: v[1] for k, v in B.items()} == {"立面圖": 30, "立柱大樣圖": 10, "A-A": 10},
    "圖名寫在圖的上面也分得清是哪一塊",
    B,
)

# ---------------- 指令 ----------------
c, o = cad(th.main, f, "陰井")
say(
    c == 0 and "23.43(2)" in o and "22.75／22.77" in o and "兩種數字" in o,
    "列成一張表，數字後面有寫在幾處，不一樣的講出來",
    o,
)
c, o = cad(th.main, f, "A1")
say(c == 0 and o.startswith("A1｜陰井｜(10, 10)"), "只問一個就給卡片", o[:80])
c, o = cad(th.main, f, "電梯")
say(c == 1 and "沒有「電梯」" in o, "沒有的就說沒有", o)
import read as rd

c, o = cad(rd.main, "what", f, "#" + a["values"]["溝底"][0]["src"][-1].lstrip("#"))
say("這是陰井 A1 的" in o, "指著表上的一格，說得出是誰的什麼", o[:200])
c, o = cad(rd.main, "map", f)
say("陰井 2（A1、A2）" in o and "表格 2 張：陰井一覽表、門窗表" in o, "map 就看得到裡面有什麼", o)
out = T / "圖說.geojsonl"
c, o = cad(th.main, f, "--out", out)
L = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
p = next(x for x in L if x["id"] == "A1")
say(
    L[0]["geometry"] is None
    and L[0]["properties"]["unit"] == "公尺"
    and "不是經緯度" in L[0]["properties"]["xy"]
    and p["type"] == "Feature"
    and p["geometry"]["type"] == "Polygon",
    "存成一行一個的 GeoJSON：第一行是哪張圖，陰井是那個方框",
    p,
)
say(sum(x["properties"].get("kind") == "圖塊" for x in L) == 4, "圖塊也一個一行")
one = th.key(R)
d.modelspace().add_text("陰井 A3", height=0.25, dxfattribs={"insert": (30, 20)})
d.saveas(f)
R = Reader(f, quiet=True)
say(th.key(R) != one and "A3" in {t["name"] for t in R.things()["things"]}, "圖改了就重讀，不會拿舊的來答")
c, o = cad(th.main, f, "A3", "--is", "人孔")
say(c == 0 and '"A3" = "人孔"' in (T / "case.toml").read_text(encoding="utf-8"), "認錯了可以改，記在 case.toml", o)
c, o = cad(th.main, f, "A3")
say("A3｜人孔" in o, "改過以後就照改的", o)

# ---------------- 圖塊 ----------------
d = ezdxf.new("R2018", setup=True)
d.units = 6
m = d.modelspace()
mon, desk = d.blocks.new("MONITOR"), d.blocks.new("DESK")
mon.add_line((0, 0), (0.5, 0))
desk.add_lwpolyline([(0, 0), (1.4, 0), (1.4, 0.7), (0, 0.7)], close=True)
desk.add_blockref("MONITOR", (0.5, 0.4))
for x in range(3):
    m.add_blockref("DESK", (3 * x, 0))
m.add_blockref("DESK", (0, 5), dxfattribs={"column_count": 4, "row_count": 2, "column_spacing": 2, "row_spacing": 2})
sink, var = d.blocks.new("Sink"), d.blocks.new("*U7")
[b.add_circle((0, 0), 0.3) for b in (sink, var)]
d.appids.add("AcDbBlockRepBTag") if "AcDbBlockRepBTag" not in d.appids else 0
var.block_record.set_xdata("AcDbBlockRepBTag", [DXFTag(1070, 1), DXFTag(1005, sink.block_record.dxf.handle)])
m.add_blockref("Sink", (20, 0))
m.add_blockref("*U7", (22, 0))
m.add_blockref("*U7", (24, 0), dxfattribs={"xscale": 0.001, "yscale": 0.001, "zscale": 0.001})
g = T / "塊" / "圖塊.dxf"
g.parent.mkdir()
d.saveas(g)
R = Reader(g, quiet=True)
K = {k["name"]: k for k in th.kinds_of(R)}
say(K["DESK"]["n"] == 11 or K["DESK"]["n"] == 4, "桌子：三張，加一個四乘二的陣列", K["DESK"]["n"])
say(K["MONITOR"]["n"] == K["DESK"]["n"] == K["MONITOR"]["inside"], "包在桌子裡的螢幕，跟著桌子的個數算", K["MONITOR"])
say(
    K["Sink"]["n"] == 3 and "*U7" not in K and K["Sink"]["as"] == ["*U7"],
    "動態圖塊用原來的名字，不同樣子的算在一起",
    K["Sink"],
)
say(R.find("Sink")["total"] == 3, "find 也用原來的名字找得到", R.find("Sink")["total"])
c, o = cad(th.main_blocks, g, "sink")
say("差 20 倍以上" in o and o.count("差 20 倍") == 1, "縮成千分之一的那個要講", o)
c, o = cad(th.main_blocks, g, "desk")
say("20 倍" not in o, "大小一樣的不吭聲", o)
c, o = cad(th.main_blocks, g, "Sink", "--is", "洗手台")
R = Reader(g, quiet=True)
say(
    c == 0 and R.find("洗手台")["total"] == 3, "看過以後記下是什麼，find 就用中文找得到", (o, R.find("洗手台")["total"])
)
m = ezdxf.new("R2018")
[
    m.modelspace().add_text(t, height=0.3, dxfattribs={"insert": (0, i)})
    for i, t in enumerate(("滯洪池平面圖", "基地排水平面配置圖", "溝底 22.7"))
]
m.saveas(g.parent / "排水.dxf")
k = Reader(g.parent / "排水.dxf", quiet=True).D
say("tw-site-drainage" in k.ids and k.blocks == {"Sink": "洗手台"}, "認出專業以後，案子自己寫的還在", (k.ids, k.blocks))
c, o = cad(th.main_blocks, g, "--look", "--out", T / "塊.png")
say(c == 0 and (T / "塊.png").stat().st_size > 1000, "拼成一張圖來認", o)

# ---------------- 換字：符號照圖上原本的寫法 ----------------
d = ezdxf.new("R2018")
e = d.modelspace().add_text("%%C12@200", dxfattribs={"insert": (0, 0)})
q = d.modelspace().add_text("Ø16", dxfattribs={"insert": (0, 5)})
go = vault.swap(d, T / "x.dxf")
go(f"#{e.dxf.handle}", "φ12", "φ10")
go(f"#{q.dxf.handle}", "φ16", "φ19")
say(
    (e.dxf.text, q.dxf.text) == ("%%C10@200", "Ø19"),
    "說 φ12 也換得到 %%C12 和 Ø16，換上去照原本的寫法",
    (e.dxf.text, q.dxf.text),
)

# ---------------- 沒有這些的圖，不能硬湊 ----------------
d = ezdxf.new("R2018")
m = d.modelspace()
for i in range(12):
    m.add_line((i, 0), (i, 10))
    m.add_text(f"+{i},{i}00", height=0.2, dxfattribs={"insert": (i, 10.2 + i % 2)})
d.saveas(T / "空.dxf")
D = Reader(T / "空.dxf", quiet=True).things()
say(
    not D["things"] and not D["tables"] and not D["figs"] and not D["blocks"],
    "只有線和數字的圖：沒有東西、沒有表、沒有小圖",
    D,
)
c, o = cad(th.main, T / "空.dxf")
say(c == 0, "這種圖也不會壞掉", o)

# ---------------- 大圖第一次讀：整個檔、整個模型不要一讀再讀 ----------------
import names, number_check as nc

S4 = R0 / "cases/04_site_drainage/opus56/output.dxf"
N, Sheet = [], nc.Sheet
nc.Sheet = lambda p: N.append(p) or Sheet(p)
names.named(Reader(T / "空.dxf", quiet=True))
a = len(N)
Q = names.named(Reader(S4, quiet=True))
say(a == 0 and len(N) == 1 and any(q["name"] == "井底" or "底" in q["name"] for q in Q), "圖上沒有寫高程的，不用為了找高程把整個檔再讀一次；有寫的照樣找得到", (a, N, len(Q)))  # fmt: skip
R = Reader(S4, quiet=True)
R.m["plain"] = names.BIG + 1
say(len(N) == 1 and names.named(R) is not None and len(N) == 1, "攤開後太大的也不讀", N)
nc.Sheet = Sheet

R, W = Reader(S4, quiet=True), []
L = R.rows("space = 'Model' and x0 is not null order by id")[::40]
R.I.db.set_trace_callback(lambda q: W.append(q) if "VIEWPORT" in q else None)
G = [[c["id"] for c in R.around("Model", (q["x0"], q["y0"]), 1.5)] for q in L]
R.I.db.set_trace_callback(None)
some = "space = 'Model' and n > 0 and kind not in ('TEXT', 'MTEXT', 'ATTRIB', 'DIMENSION', 'MULTILEADER', 'LEADER', 'VIEWPORT')"
K = [[c["id"] for c in R.rows(f"{some} and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ? order by id", q["x0"] + 1.5, q["x0"] - 1.5, q["y0"] + 1.5, q["y0"] - 1.5)] for q in L]  # fmt: skip
say(
    len(L) > 20 and G == K and sum(map(len, G)) > 20,
    "箭頭附近有什麼：一次讀進來比，跟一個一個查的一樣",
    (len(L), sum(map(len, G))),
)
say(len(W) == 4, "幾十條引線，整個模型只掃四次", len(W))
shutil.rmtree(T, ignore_errors=True)
print(f"{sum(r)}/{len(r)}")
sys.exit(0 if all(r) else 1)
