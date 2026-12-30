"""管線在平面上交叉，不等於撞到：兩邊都寫了高程，要自己算上下隔多少；沒寫的要說是哪一邊沒寫，不能猜。
順便看「陰井 B2」一行、「溝底 22.72」下一行，分成兩個單行文字寫的，讀不讀得懂。"""

import contextlib, io, os, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

T = Path(tempfile.mkdtemp())
os.environ["CAD_CACHE"] = str(T / "cache")
R0 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R0 / "tools"))
import ezdxf
import clash_check as cc, names, number_check as nc, read as rd, things as th, verify

SAMPLE = R0 / "cases/04_site_drainage/opus56/output.dxf"
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


# ── 小圖：一條管或一條溝，跟一條瓦斯管交叉 ──
def plan(name, *F, title="基地排水平面圖"):
    d = ezdxf.new("R2018", setup=True)
    d.units = 6
    d.styles.get("Standard").dxf.font = "msjh.ttc"
    m, p = d.modelspace(), d.layout("Layout1")
    d.layouts.rename("Layout1", f"D-01 {title}")
    p.add_viewport((200, 150), (400, 280), (30, 20), 84)
    put = lambda s, at, layer="G-TEXT", h=0.75: m.add_text(s, height=h, dxfattribs={"layer": layer}).set_placement(at)
    line = lambda layer, *P: m.add_lwpolyline(P, dxfattribs={"layer": layer})
    box = lambda layer, x, y, q=0.6: m.add_lwpolyline(
        [(x - q, y - q), (x + q, y - q), (x + q, y + q), (x - q, y + q)], close=True, dxfattribs={"layer": layer}
    )
    put(f"{title} 1:300", (20, -12), h=1.5)
    for f in F:
        f(put, line, box)
    d.saveas(T / f"{name}.dxf")
    return T / f"{name}.dxf"


def pipe(put, line, box):  # 兩頭是人孔，代號一行、管底下一行；管徑寫在管子旁邊
    line("C-DRAN-PIPE", (0, 0), (60, 0))
    put("φ300 RCP i=1% L=60.00 m", (10, 0.6))
    for n, x, z in (("MH-1", 0, "21.90"), ("MH-2", 60, "21.30")):
        box("C-DRAN", x, 0)
        put(n, (x - 2, 3))
        put(f"管底 EL.{z}", (x - 2, 2))


def ditch(put, line, box):
    line("C-DRAN", (0, 0), (60, 0))
    for n, x, z in (("A1", 0, "23.40"), ("A2", 60, "22.80")):
        box("C-DRAN-SUMP", x, 0)
        put(f"陰井 {n}", (x - 2, 3))
        put(f"溝底 {z}", (x - 2, 2))


def gas(top, layer="瓦斯管", at=(30.5, 10)):
    def f(put, line, box):
        line("瓦斯管", (30, -15), (30, 20))
        put(f"瓦斯 φ100 {top}".strip(), at, layer)

    return f


def crossed(name, *F, **k):
    bad, ask, *_ = cc.check(plan(name, *F, **k))
    return " ".join(q for q in bad if "交叉" in q or "跨過" in q), " ".join(q for q in ask if "交叉" in q)


bad, ask = crossed("above", pipe, gas("管頂 EL.22.85"))
say(
    not bad and "上下約隔 0.85 m" in ask and "MH-1～MH-2 在下面" in ask,
    "瓦斯管在上面 85 公分：要確認，不說撞到",
    (bad, ask),
)
say("沒有算管壁的厚度" in ask and "問管線單位" in ask, "沒算管壁要講；最少隔多少沒有出處，叫人去問，不自己編", ask)
bad, ask = crossed("under", pipe, gas("管頂 EL.20.90"))
say(not bad and "上下約隔 0.70 m" in ask and "MH-1～MH-2 在上面" in ask, "瓦斯管在下面 70 公分", (bad, ask))
bad, ask = crossed("hit", pipe, gas("管頂 EL.21.70"))
say("高程也碰在一起" in bad and not ask, "高程重疊：真的撞到", (bad, ask))
bad, ask = crossed("blank", pipe, gas(""))
say("上下隔多少算不出來：瓦斯管 沒有寫高程" in bad, "瓦斯管沒寫高程：照樣要改，說是哪一邊沒寫", (bad, ask))
bad, ask = crossed("ditch", ditch, gas("管頂 EL.22.35"))
say(not bad and "上下約隔 0.75 m" in ask, "明溝在上面：溝底減管頂", (bad, ask))
bad, ask = crossed("through", ditch, gas("管頂 EL.23.30"))
say("瓦斯管比溝底高，會從溝裡穿過" in bad, "管子從溝裡穿過去：撞到", (bad, ask))
bad, ask = crossed("other", pipe, gas("管頂 EL.22.85", "TEXT", (30.3, 6)))
say(not bad and "上下約隔 0.85 m" in ask, "高程寫在文字圖層、貼著管線的，也讀得到", (bad, ask))
bad, ask = crossed("far", pipe, gas("管頂 EL.22.85", "TEXT", (45, 15)))
say("沒有寫高程" in bad, "離管線很遠、又不同圖層的字，不拿來湊", (bad, ask))
bad, ask = crossed(
    "equip", pipe, lambda put, line, box: (box("台電變壓器", 30, 0, 1.2), put("台電變壓器", (31, 2), "台電變壓器"))
)
say("跨過 台電變壓器" in bad and "上下" not in bad, "變壓器不是管線：照樣是撞到，不扯上下隔多少", (bad, ask))
bad, ask = crossed("section", pipe, gas("管頂 EL.22.85"), title="A-A 剖面圖")
say(bad and "上下約隔" not in bad + ask, "剖面圖上直的就是高低，畫在一起就是碰到", (bad, ask))

# ── 量兩樣東西，也要說上下隔多少 ──
R = rd.Reader(T / "above.dxf", quiet=True)
q = R.measure("C-DRAN-PIPE", "瓦斯管")
say(q["crosses"] and q["levels"] and abs(q["levels"]["gap"][0] - 0.85) < 0.01, "measure 也算", q)
R = rd.Reader(SAMPLE, quiet=True)
q = R.measure("放流管", "瓦斯管")["levels"]
say(0.64 <= q["gap"][0] <= 0.70 and "#SURVEY|1D9" in q["src"], "範例的放流管和瓦斯管：0.66 m（圖上含管壁標 0.64）", q)
q = R.measure("放流管", "自來水管")["levels"]
say(0.08 <= q["gap"][0] <= 0.13, "範例的放流管和自來水管：約 0.10 m", q)
o = io.StringIO()
with contextlib.redirect_stdout(o):
    rd.main(["measure", str(SAMPLE), "放流管", "瓦斯管"])
say("平面上的交叉。上下約隔 0.66 m" in o.getvalue(), "印出來的話裡有", o.getvalue())
v = verify.run(SAMPLE)
say(not any("管" in q["say"][:30] and "撞到" in q["say"] for q in v["fix"]), "範例圖不會再說撞到瓦斯管", v["fix"])

# ── 代號一行、數字下一行 ──
W = lambda *L: [("Model", x, x + 2, y, 0.75, t) for x, y, t in L]
D = names.piled(W((0, 10, "陰井 B2"), (0, 9, "溝底 22.72"), (0, 8, "井頂 24.10")))
say(D == {1: 0, 2: 0}, "三行疊在一起，都算 B2 的", D)
D = names.piled([("Model", 0.3, 2, 10, 0.75, "MH-1"), ("Model", -1, 2, 9, 0.75, "管底 EL.21.90")])
say(D == {1: 0}, "置中對齊的也算", D)
D = names.piled(W((0, 10, "MH-1"), (0, 9, "（既有人孔）"), (0, 8, "管底 EL.21.90")))
say(D == {2: 0}, "中間夾一行說明，照樣連得起來", D)
D = names.piled(W((0, 10, "B2"), (0, 6, "溝底 22.72")))
say(not D, "隔開好幾行的，不是同一個標註", D)
D = names.piled(W((0, 10, "A1"), (0, 9, "A2"), (0, 8, "A3"), (0, 7, "23.40")))
say(not D, "一排代號、光一個數字，不亂連", D)
D = names.piled(W((0, 10, "詳 D-03"), (0, 9, "溝底 22.72"), (6, 10, "EL-350"), (6, 9, "t=25")))
say(not D, "「詳 D-03」「EL-350」不是代號", D)
R = rd.Reader(T / "ditch.dxf", quiet=True)
t = next(t for t in th.read(R)["things"] if t["name"] == "A1")
say(
    t["values"]["溝底"][0]["raw"] == "23.40" and t["kind"] == "陰井" and t["x"] == 0,
    "things A1：溝底 23.40，位置是那個方框",
    t,
)


def twice(put, line, box):
    ditch(put, line, box)
    line("0", (-5, -20), (70, -20))
    put("陰井 A1", (0, -16))
    put("溝底 23.04", (0, -17))
    put("MH-9", (20, -16))
    put("進流管底 22.50", (20, -17))
    put("管底(進) 22.10", (40, -17))
    put("管底(出) 22.00", (40, -18))
    put("MH-8", (40, -16))


G = nc.points(nc.Sheet(plan("twice", twice)))
say(sorted(v[0][0] for v in G["A1", "底高"]) == ["23.04", "23.40"], "兩處的 A1 溝底都讀到，才比得出不一樣", dict(G))
say(
    ("MH-9", "底高") not in G and ("MH-8", "底高") not in G,
    "進流管底、一進一出兩個管底：不知道是哪一個，不拿來比",
    dict(G),
)
v = verify.run(T / "twice.dxf")
say(
    any("A1" in q["say"] and "23.04" in q["say"] for q in v["fix"]),
    "check 說得出 A1 兩處寫得不一樣",
    [q["say"] for q in v["fix"]],
)

print(f"{sum(r)}/{len(r)}")
