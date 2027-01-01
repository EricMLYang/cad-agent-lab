"""比對有沒有漏報：每一種物件的每一個屬性都改一次，全部要報出來。報不出來的，要在 QUIET 寫得出理由。
也反過來測：只是寫法不同的（CAD 另存會做的事），一個都不能報。"""

import sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ezdxf, dxf_diff as dd, facts
from ezdxf.math import Vec2, Vec3
from ezdxf.render import mleader

T = Path(tempfile.mkdtemp())
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


QUIET = {  # 改了也看不出來，所以不報
    "TEXT": {"align_point"},  # 靠左下的字用不到對齊點；置中的字在下面另外測
    "MULTILEADER": {"scale"},  # 只是紀錄，實際大小看字高和箭頭大小
}


def make():
    d = ezdxf.new("R2018", setup=True)
    d.units = 6
    m = d.modelspace()
    d.layers.add("L1", color=3)
    d.layers.add("L2", color=4)
    b = d.blocks.new("B1")
    b.add_line((0, 0), (1, 1))
    b.add_attdef("NO", (0, 2), dxfattribs={"height": 0.5})
    d.blocks.new("B2").add_circle((0, 0), 1)
    A = {"layer": "L1"}
    m.add_line((0, 0), (5, 5), dxfattribs=A)
    m.add_circle((10, 0), 2, dxfattribs=A)
    m.add_arc((20, 0), 2, 10, 80, dxfattribs=A)
    m.add_ellipse((30, 0), (3, 0), 0.5, 0, 3, dxfattribs=A)
    m.add_point((40, 0), dxfattribs=A)
    m.add_text("字", height=1, dxfattribs={**A, "insert": (50, 0)})
    m.add_mtext(
        "多行",
        dxfattribs={
            **A,
            "insert": (60, 0),
            "char_height": 1,
            "width": 5,
            "bg_fill": 1,
            "bg_fill_color": 2,
            "box_fill_scale": 1.5,
        },
    )
    m.add_lwpolyline([(70, 0), (75, 0), (75, 5)], dxfattribs=A)
    m.add_polyline2d([(80, 0), (85, 0)], dxfattribs=A)
    m.add_spline([(90, 0), (92, 3), (95, 0)], dxfattribs=A)
    m.add_blockref("B1", (100, 0), dxfattribs=A).add_auto_attribs({"NO": "1"})
    h = m.add_hatch(color=2, dxfattribs=A)
    h.set_pattern_fill("ANSI31", scale=1)
    h.paths.add_polyline_path([(110, 0), (115, 0), (115, 5)], is_closed=True)
    m.add_solid([(120, 0), (125, 0), (120, 5)], dxfattribs=A)
    m.add_linear_dim(base=(135, 5), p1=(130, 0), p2=(140, 0), dxfattribs=A).render()
    m.add_leader([(150, 0), (152, 3), (155, 3)], dxfattribs=A)
    m.add_3dface([(160, 0), (165, 0), (165, 5), (160, 5)], dxfattribs=A)
    q = m.add_multileader_mtext("Standard", dxfattribs=A)
    q.set_content("引線", char_height=1)
    q.add_leader_line(mleader.ConnectionSide.left, [Vec2(170, 0)])
    q.build(insert=Vec2(175, 5))
    P = d.layout("Layout1")
    P.page_setup(size=(420, 297), margins=(0, 0, 0, 0))
    P.add_viewport(center=(200, 150), size=(380, 250), view_center_point=(90, 2), view_height=130)
    return d


def other(v, k):
    """換成一個明顯不同、又合法的值。"""
    if k == "layer":
        return "L2"
    if k == "linetype":
        return "DASHED"
    if k in ("style", "dimstyle"):
        return "OpenSans" if k == "style" else "EZDXF"
    if k == "name":
        return "B2"
    if k in ("leader_line_color", "text_color"):
        return 0xC3000005 - (1 << 32)  # 指定成 5 號色
    if isinstance(v, bool):
        return not v
    if isinstance(v, int):
        return v + 1
    if isinstance(v, float):
        return v + 0.7
    if isinstance(v, (Vec2, Vec3)):
        return v + type(v)(0.7, 0.3) if k not in ("extrusion",) else Vec3(0, 0, -1)
    return str(v) + "改"


d = make()
d.saveas(T / "a.dxf")
base = ezdxf.readfile(T / "a.dxf")
todo = {}
kinds = {}
for e in [*base.modelspace(), *[v for v in base.layout("Layout1").query("VIEWPORT") if v.dxf.id != 1]]:
    kinds.setdefault(e.dxftype(), e)
for t, e in kinds.items():
    known = {k: v for sub in type(e).DXFATTRIBS._attribs.values() for k, v in [(sub.name, sub)]}
    L = []
    for k, a in known.items():
        if k in facts.SAFE or k in QUIET.get(t, ()) or a.xtype and a.xtype.name == "callback":
            continue
        v = e.dxf.get(k, a.default)
        if v is None:
            v = {5: "0", 6: "BYLAYER", 7: "Standard", 8: "0", 1: "", 2: "", 3: ""}.get(
                a.code,
                0
                if 60 <= a.code < 80
                or 90 <= a.code < 100
                or 170 <= a.code < 180
                or 270 <= a.code < 290
                or a.code >= 420
                else Vec3(0, 0, 0)
                if 10 <= a.code < 19 or 110 <= a.code < 113 or 210 <= a.code < 220
                else 0.0,
            )
        L.append((k, v))
    todo[t] = L
n = max(map(len, todo.values()))
missed = []
tried = 0
files = []
for i in range(n):  # 每一份檔，每種物件各改一個屬性
    g = ezdxf.readfile(T / "a.dxf")
    did = {}
    for t, L in todo.items():
        if i >= len(L):
            continue
        k, v = L[i]
        e = g.entitydb[kinds[t].dxf.handle]
        w = g.layers.get("0").dxf.handle if k.endswith("_handle") else other(v, k)  # 指到別的東西的，要真的有那個東西
        try:
            e.dxf.set(k, w)
            did[e.dxf.handle] = (t, k, v, w)
        except Exception:
            continue
    g.saveas(T / f"m{i}.dxf")
    c = dd.compare(T / "a.dxf", T / f"m{i}.dxf")
    back = ezdxf.readfile(T / f"m{i}.dxf")
    for h, (t, k, v, w) in did.items():
        x = back.entitydb.get(h)
        if x is None or x.dxf.get(k) is None or str(x.dxf.get(k)) == str(kinds[t].dxf.get(k)):
            continue  # 這個版本存不進去的屬性
        tried += 1
        if h not in c["changed"]:
            missed.append((t, k, v, w))
say(tried > 200 and not missed, f"{len(todo)} 種物件、{tried} 個屬性，每個都改一次都報得出來", missed)


# ---- 不是屬性的部分：頂點、邊界、引線內容、圖塊屬性、標註的樣式覆寫 ----
def pts(e, i=1):
    P = [list(p) for p in e.get_points("xyseb")]
    P[i][0] += 0.5
    e.set_points(P, format="xyseb")


def bulge(e):
    P = [list(p) for p in e.get_points("xyseb")]
    P[0][4] = 0.3
    e.set_points(P, format="xyseb")


def width(e):
    P = [list(p) for p in e.get_points("xyseb")]
    P[0][2] = P[0][3] = 0.4
    e.set_points(P, format="xyseb")


def ctx(k, v):
    return lambda e: setattr(e.context, k, v)


def mt(k, v):
    return lambda e: setattr(e.context.mtext, k, v)


def dov(k, v):
    return lambda e: (lambda o: (o.__setitem__(k, v), o.commit()))(e.override())


def hp(e):
    e.paths.paths[0].vertices[0] = (111, 1, 0)


def pat(e):
    e.set_pattern_fill("ANSI32", scale=2)


def leadv(e):
    e.context.leaders[0].lines[0].vertices[0] = Vec3(171, 1, 0)


SHAPE = {
    "LWPOLYLINE": [("一個頂點", pts), ("弧度", bulge), ("線的寬度", width), ("封閉", lambda e: e.close(True))],
    "POLYLINE": [
        ("頂點", lambda e: e.vertices[0].dxf.set("location", (80, 1, 0))),
        ("多一個頂點", lambda e: e.append_vertices([(88, 3)])),
    ],
    "SPLINE": [("通過點", lambda e: setattr(e, "fit_points", [(90, 0, 0), (92, 5, 0), (95, 0, 0)]))],
    "HATCH": [
        ("邊界", hp),
        ("圖樣", pat),
        ("多一個洞", lambda e: e.paths.add_polyline_path([(112, 1), (113, 1), (113, 2)], is_closed=True)),
        ("改成實心", lambda e: e.set_solid_fill(color=2)),
    ],
    "LEADER": [("頂點", lambda e: e.set_vertices([(150, 0), (152, 4), (155, 3)]))],
    "INSERT": [
        ("屬性的字", lambda e: e.attribs[0].dxf.set("text", "2")),
        ("屬性的位置", lambda e: e.attribs[0].dxf.set("insert", (101, 5))),
        ("屬性隱藏", lambda e: setattr(e.attribs[0], "is_invisible", True)),
        ("少了屬性", lambda e: e.delete_attrib("NO")),
    ],
    "MULTILEADER": [
        ("字", mt("default_content", "別的")),
        ("箭頭", leadv),
        ("箭頭大小", ctx("arrow_head_size", 9.0)),
        ("字高", ctx("char_height", 2.0)),
        ("間距", ctx("landing_gap_size", 5.0)),
        ("遮罩", mt("has_bg_fill", 1)),
        ("行距方式", mt("line_spacing_style", 2)),
        ("字的位置", mt("insert", Vec3(176, 6, 0))),
        ("轉角", mt("rotation", 0.5)),
        ("對齊", mt("alignment", 3)),
        ("寬", mt("width", 7.0)),
        ("字型", lambda e: setattr(e.context.mtext, "style_handle", e.doc.styles.get("OpenSans").dxf.handle)),
        ("平台長", lambda e: setattr(e.context.leaders[0], "dogleg_length", 3.0)),
        ("線的顏色", lambda e: setattr(e.context.leaders[0].lines[0], "color", 0xC3000001 - (1 << 32))),
    ],
    "DIMENSION": [
        ("手打的字", lambda e: e.dxf.set("text", "9")),
        ("小數位", dov("dimdec", 0)),
        ("字高", dov("dimtxt", 9.0)),
        ("字的顏色", dov("dimclrt", 1)),
        ("箭頭", dov("dimblk", "DOT")),
    ],
    "VIEWPORT": [("凍結圖層", lambda e: setattr(e, "frozen_layers", ["L2"]))],
    "MTEXT": [("字型代碼", lambda e: setattr(e, "text", "{\\C1;多行}"))],
}
gap = []
k = 0
for t, L in SHAPE.items():
    for name, fn in L:
        g = ezdxf.readfile(T / "a.dxf")
        e = g.entitydb[kinds[t].dxf.handle]
        fn(e)
        g.saveas(T / "s.dxf")
        c = dd.compare(T / "a.dxf", T / "s.dxf")
        k += 1
        if e.dxf.handle not in c["changed"] or not c["changed"][e.dxf.handle]:
            gap.append((t, name))
say(not gap, f"頂點、邊界、引線內容、屬性、標註樣式這 {k} 種改法都報得出來", gap)


# ---- 填充的邊界：寫法不同、形狀一樣的不算改 ----
def hatch(*rings):
    """每一圈是一串點（聚合線），或一串 ('線', 起, 迄)、('弧', 圓心, 半徑, 起始角, 結束角)。"""
    e = ezdxf.new("R2018").modelspace().add_hatch(color=2)
    for r in rings:
        if isinstance(r[0][0], str):
            p = e.paths.add_edge_path()
            [p.add_line(*g[1:]) if g[0] == "線" else p.add_arc(*g[1:]) for g in r]
        else:
            e.paths.add_polyline_path(r, is_closed=True)
    return facts.look(e)


Q = [(2700000, 300), (2700100, 300), (2700100, 350), (2700000, 350)]  # 坐標很大也要對
SEG = [("線", a, b) for a, b in zip(Q, Q[1:] + Q[:1])]
HOLE = [(2700010, 310), (2700020, 310), (2700020, 320)]
moon = [(0, 0, 1), (5000, 0, 0), (2500, -900, 0)]
one = [hatch(r, HOLE) for r in (Q, Q + Q[:1], Q[2:] + Q[:2], Q[::-1], [Q[0], (2700040, 300), *Q[1:]], SEG, SEG[::-1])]
two = [
    hatch([(0, 0, 1), (5000, 0, 1)]),
    hatch([("弧", (2500, 0), 2500, 0, 360)]),
    hatch([("弧", (2500, 0), 2500, 30, 200), ("弧", (2500, 0), 2500, 200, 390)]),
]
three = [
    hatch(moon),
    hatch([("弧", (2500, 0), 2500, 180, 360), ("線", (5000, 0), (2500, -900)), ("線", (2500, -900), (0, 0))]),
]
wrong = [
    (i, j, facts.differ(a, b))
    for L in (one, two, three)
    for i, a in enumerate(L)
    for j, b in enumerate(L)
    if facts.differ(a, b)
]
say(not wrong, "填充的邊界換起點、反過來走、頭尾重複、多切一刀、改用線和弧寫：形狀一樣就不算改", wrong[:2])
far = [
    hatch([(x + (0.01 if i == 2 else 0), y) for i, (x, y) in enumerate(Q[::-1])], HOLE),  # 一個角動了 1 公分
    hatch([Q[0], Q[2], Q[1], Q[3]], HOLE),  # 四個角都在，連的順序不一樣
    hatch(Q),  # 少一個洞
    hatch(Q, [(x + 1, y) for x, y in HOLE]),
]
say(
    all(facts.differ(one[0], b) for b in far)
    and facts.differ(two[0], hatch([("弧", (2500, 0), 2500.5, 0, 360)]))
    and facts.differ(two[0], hatch([("弧", (2500, 0), 2500, 0, 359)]))
    and facts.differ(three[0], hatch([(0, 0, -1), *moon[1:]])),
    "真的動過的照樣報：一個角、連的順序、少一個洞、洞移位、半徑、弧沒有繞滿、弧往另一邊鼓",
)
many = [v for v in c["changed"]]
say(len(many) == 1, "改一個就報一個，不會連累別的", many)


# ---- 圖層、圖塊、圖紙設定 ----
def settle(fn, word):
    g = ezdxf.readfile(T / "a.dxf")
    fn(g)
    g.saveas(T / "s.dxf")
    c = dd.compare(T / "a.dxf", T / "s.dxf")
    return any(word in s for s in c["settings"]), c


S = [
    ("圖層關掉", lambda g: g.layers.get("L1").off(), "L1"),
    ("圖層凍結", lambda g: g.layers.get("L1").freeze(), "L1"),
    ("圖層顏色", lambda g: setattr(g.layers.get("L1"), "color", 1), "L1"),
    ("圖層線寬", lambda g: g.layers.get("L1").dxf.set("lineweight", 50), "L1"),
    ("圖層不出圖", lambda g: g.layers.get("L1").dxf.set("plot", 0), "L1"),
    ("字型換掉", lambda g: g.styles.get("OpenSans").dxf.set("font", "x.ttf"), "OpenSans"),
    ("標註樣式", lambda g: g.dimstyles.get("EZDXF").dxf.set("dimtxt", 9), "EZDXF"),
    ("單位", lambda g: setattr(g, "units", 4), "INSUNITS"),
    ("紙張", lambda g: g.layout("Layout1").dxf.set("paper_width", 594), "Layout1"),
    ("刪掉配置", lambda g: (g.layouts.new("L9"), g.layouts.delete("Layout1")), "Layout1"),
]
gap = [n for n, fn, w in S if not settle(fn, w)[0]]
say(not gap, f"圖層、字型、標註樣式、單位、紙張、配置，{len(S)} 種設定改了都報", gap)
_, c = settle(lambda g: g.blocks.get("B1")[0].dxf.set("end", (2, 2)), "x")
say(
    len(c["changed"]) == 1 and "圖塊「B1」" in next(iter(c["where"][k] for k in c["changed"])),
    "圖塊裡面的線改了，報在圖塊裡",
)


# ---- 只是寫法不同，不能報 ----
def same(fn):
    g = ezdxf.readfile(T / "b.dxf")
    fn(g)
    g.saveas(T / "s.dxf")
    c = dd.compare(T / "b.dxf", T / "s.dxf")
    return [*c["changed"], *c["deleted"], *c["added"], *c["settings"]]


g = make()
m = g.modelspace()
mid = m.add_text("置中", height=1, dxfattribs={"layer": "L1"})
mid.set_placement((200, 0), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
g.saveas(T / "b.dxf")
H = mid.dxf.handle
first = lambda g, t: g.modelspace().query(t)[0]
Q = [
    ("置中的字，左下角插入點由 CAD 重算", lambda g: g.entitydb[H].dxf.set("insert", (198, -1))),
    ("角度多轉一圈", lambda g: first(g, "TEXT").dxf.set("rotation", 360)),
    ("圖層名的大小寫", lambda g: first(g, "LINE").dxf.set("layer", "l1")),
    (
        "把預設值寫出來",
        lambda g: [
            first(g, "LINE").dxf.set(k, v)
            for k, v in (("lineweight", -1), ("ltscale", 1.0), ("linetype", "ByLayer"), ("color", 256))
        ],
    ),
    ("多行字的角度寫成方向", lambda g: first(g, "MTEXT").dxf.set("text_direction", (1, 0, 0))),
    ("座標差 0.00001", lambda g: first(g, "CIRCLE").dxf.set("center", (10.00001, 0))),
    (
        "沒寫字型和標註樣式，補成 STANDARD",
        lambda g: [first(g, t).dxf.set(k, "STANDARD") for t, k in (("TEXT", "style"), ("MTEXT", "style"))],
    ),
    ("什麼都沒改", lambda g: None),
]
bad = [(n, x) for n, fn in Q if (x := same(fn))]
say(not bad, f"只是寫法不同的 {len(Q)} 種，一個都不報", bad)
g = ezdxf.readfile(T / "b.dxf")
g.entitydb[H].dxf.set("align_point", (201, 0))
g.saveas(T / "s.dxf")
say(H in dd.compare(T / "b.dxf", T / "s.dxf")["changed"], "置中的字真的移動了會報")
A = "1. 界樁 P3：建築圖跟測量圖差 30 cm，這套圖照測量圖畫，請確認哪一份對。\\P2. 孔口只有 φ12 cm，開在池底，樹葉泥沙堵住就排不掉。\\P3. 道路人孔水滿時會倒灌進池子。要不要在出口加逆止閥？"
x = facts.say([("文字", A, A.replace("要不要在出口加逆止閥？", "決定：照現在的圖，不加。"))])
say(
    "倒灌進池子。要不要在出口加逆止閥？」 → " in x
    and "倒灌進池子。決定：照現在的圖，不加。」" in x
    and "界樁" not in x,
    "整段說明只改最後一句：講的是那一句，不是兩個一樣的開頭",
    x,
)
x = facts.say([("文字", A, A.replace("30 cm", "35 cm").replace("φ12", "φ10"))])
say(x.count("→") == 2 and "差 30" in x and "差 35" in x and "φ10" in x, "改了兩處，兩處都講", x)
say(facts.say([("文字", "溝底 22.72", "溝底 22.70")]) == "文字 「溝底 22.72」 → 「溝底 22.70」", "短的照樣整段寫")
print(f"{sum(r)}/{len(r)}")
