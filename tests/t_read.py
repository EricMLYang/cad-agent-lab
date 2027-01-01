"""讀圖：攤平後的位置要跟 ezdxf 展開的一樣；問什麼答什麼，答案都是手算得出來的。"""

import json, math, os, shutil, subprocess, sys, tempfile, time
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

T = Path(tempfile.mkdtemp())
os.environ["CAD_CACHE"] = str(T / "cache")
R0 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R0 / "tools"))
import ezdxf, numpy as np
from ezdxf.math import Vec2
from index import Index
import domain, index, read as rd

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


near = lambda a, b, e=1e-6: a is not None and abs(a - b) <= e


def lost(fn):
    try:
        fn()
        return ""
    except rd.Lost as e:
        return str(e)


# ---------------- 一張什麼都有的圖 ----------------
x = ezdxf.new("R2018")
x.units = 6
m = x.modelspace()
[x.layers.add(n) for n in ("地界線", "樹")]
m.add_lwpolyline([(0, 0), (40, 0), (40, 30), (0, 30)], close=True, dxfattribs={"layer": "地界線"})
m.add_text("參照裡的字", height=0.5, dxfattribs={"insert": (5, 5), "layer": "樹"})
x.saveas(T / "base.dxf")
d = ezdxf.new("R2018", setup=True)
d.units = 6
m = d.modelspace()
for n, c in (
    ("C-DRAN", 5),
    ("A-WALL", 7),
    ("A-DOOR", 3),
    ("G-TEXT", 7),
    ("G-GRID", 8),
    ("關著", 1),
    ("C-BNDY", 1),
    ("G-DIMS", 2),
):
    d.layers.add(n, color=c)
d.layers.get("關著").off()
b = d.blocks.new("內")
b.add_line((0, 0), (1, 0))
b.add_circle((0, 1), 0.5)
b.add_text("內字", height=0.2).set_placement((0.2, 0.3))
o = d.blocks.new("外")
o.add_blockref("內", (2, 1), dxfattribs={"rotation": 30, "xscale": 2, "yscale": 2, "zscale": 2})
o.add_line((0, 0), (0, 3), dxfattribs={"layer": "A-WALL"})
o.add_arc((1, 1), 1, 10, 100)
o.add_lwpolyline([(0, 0, 0.5), (2, 0, 0), (2, 2, 0)], format="xyb", close=True)
o.add_mtext("多行\n字", dxfattribs={"insert": (1, 2), "char_height": 0.25})
kinds = [
    m.add_blockref("外", (100, 50), dxfattribs={"rotation": 25, "layer": "C-DRAN"}),
    m.add_blockref("外", (120, 50), dxfattribs={"xscale": -1.5, "yscale": 1.5, "zscale": 1.5}),
    m.add_blockref("外", (140, 50), dxfattribs={"xscale": 2, "yscale": 0.5}),
    m.add_blockref(
        "內",
        (100, 70),
        dxfattribs={"row_count": 2, "column_count": 3, "row_spacing": 4, "column_spacing": 5, "rotation": 10},
    ),
    *[m.add_blockref("內", (100 + 3 * i, 90)) for i in range(8)],
]
cb = d.blocks.new("CB")
cb.add_lwpolyline([(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)], close=True)
cb.add_attdef("NO", (0, 0.7), dxfattribs={"height": 0.3})
for i, (px, no) in enumerate((((0, 0), "陰井 A1"), ((20, 0), "陰井 A2"), ((20, 15), "陰井 A3"), ((35, 0), "陰井 A12"))):
    m.add_blockref("CB", px, dxfattribs={"layer": "C-DRAN"}).add_auto_attribs({"NO": no})
for y in (-0.2, 0.2):
    m.add_line((0.5, y), (19.5, y), dxfattribs={"layer": "C-DRAN"})  # 溝的兩條邊
m.add_line((20, 0.5), (20, 14.5), dxfattribs={"layer": "C-DRAN"})
m.add_lwpolyline([(20.5, 0), (28, 0), (34.5, 0)], dxfattribs={"layer": "C-DRAN"})
ring = m.add_lwpolyline([(-5, -5), (45, -5), (45, 25), (-5, 25)], close=True, dxfattribs={"layer": "C-BNDY"})
half = m.add_lwpolyline([(60, 0, 1), (64, 0, 0)], format="xyb", close=True)
m.add_line((40, 10), (50, 10), dxfattribs={"layer": "A-WALL"})
for p, q in (
    ((60, 20), (66, 20)),
    ((60, 24), (66, 24)),
    ((60, 20), (60, 24)),
    ((66, 20), (66, 21)),
    ((66, 21.9), (66, 24)),
):
    m.add_line(p, q, dxfattribs={"layer": "A-WALL"})  # 一間房，右邊開一個門
m.add_line((66, 21), (65.1, 21), dxfattribs={"layer": "A-DOOR"})
m.add_arc((66, 21), 0.9, 90, 180, dxfattribs={"layer": "A-DOOR"})
m.add_line((66, 21), (66, 21.9), dxfattribs={"layer": "A-DOOR"})
m.add_text("主臥室", height=0.3, dxfattribs={"insert": (62, 22), "layer": "G-TEXT"})
m.add_text("Ｗ１", height=0.2, dxfattribs={"insert": (62, 23.9), "layer": "G-TEXT"})
for i in range(4):
    m.add_circle((60 + 10 * i, 45), 0.8, dxfattribs={"layer": "G-GRID"})
    m.add_text("1234"[i], height=0.7, dxfattribs={"layer": "G-GRID"}).set_placement(
        (60 + 10 * i, 45), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER
    )
for i in range(3):
    m.add_circle((55, 20 + 8 * i), 0.8, dxfattribs={"layer": "G-GRID"})
    m.add_text("ABC"[i], height=0.7, dxfattribs={"layer": "G-GRID"}).set_placement(
        (55, 20 + 8 * i), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER
    )
m.add_text("看不到", height=0.3, dxfattribs={"insert": (10, 10), "layer": "關著"})
m.add_linear_dim(base=(10, -3), p1=(0, -0.5), p2=(20, -0.5), dxfattribs={"layer": "G-DIMS"}).render()
m.add_linear_dim(base=(10, -4), p1=(0, -0.5), p2=(20, -0.5), text="19.99", dxfattribs={"layer": "G-DIMS"}).render()
ml = m.add_multileader_mtext("Standard")
ml.set_content("放流口 IE.12.34", char_height=0.4)
ml.add_leader_line(ezdxf.render.mleader.ConnectionSide.left, [Vec2(34.5, 0)])
ml.build(insert=Vec2(37, 4))
m.add_text("IE.12.34", height=0.3, dxfattribs={"insert": (30, 22), "layer": "G-TEXT"})
m.add_text("0+020", height=0.3, dxfattribs={"insert": (20, 2), "layer": "G-TEXT"})
h = m.add_hatch(color=1)
h.paths.add_polyline_path([(70, 0), (80, 0), (80, 10), (70, 10)], is_closed=True, flags=1)
h.paths.add_polyline_path([(74, 4), (76, 4), (76, 6), (74, 6)], is_closed=True, flags=16)
m.add_spline([(0, 30), (3, 33), (6, 30)])
m.add_ellipse((10, 32), (2, 0), 0.5)
m.add_polyline2d([(15, 30), (18, 33)])
for i, (a, c) in enumerate((("編號", "深度"), ("A1", "1.20"), ("A2", "1.35"))):  # 一張表，最後一列是合併的格子
    for j, t in enumerate((a, c)):
        m.add_text(t, height=0.3, dxfattribs={"insert": (80.2 + 3 * j, 29.3 - i)})
m.add_text("單位公尺", height=0.3, dxfattribs={"insert": (81, 26.3)})
m.add_text("陰井深度表", height=0.4, dxfattribs={"insert": (81, 30.4)})
[m.add_line((80, 30 - i), (86, 30 - i)) for i in range(5)]
[m.add_line((v, 30), (v, 26 if v != 83 else 27)) for v in (80, 83, 86)]
q = d.add_xref_def("base.dxf", "BASE")
m.add_blockref("BASE", (200, 0), dxfattribs={"rotation": 90})
ly = d.new_layout("D-01 平面圖")
ly.page_setup(size=(420, 297), margins=(0, 0, 0, 0))
v1 = ly.add_viewport(center=(100, 100), size=(160, 120), view_center_point=(20, 10), view_height=60)
v1.dxf.view_twist_angle = 30
v1.dxf.view_target_point = (3, 4, 0)
v2 = ly.add_viewport(center=(300, 100), size=(160, 120), view_center_point=(60, 15), view_height=60)
v2.frozen_layers = ["C-DRAN"]
ly.add_text("平面圖", height=5, dxfattribs={"insert": (10, 10)})
d.saveas(T / "a.dxf")

# ---------------- 攤平對不對 ----------------
I = Index.open(T / "a.dxf")
doc = ezdxf.readfile(T / "a.dxf")


def leaves(e, M=None):
    """圖塊裡的每個物件，和從圖塊的坐標換到圖上的矩陣。ezdxf 的 virtual_entities 遇到不等比放大的圖塊會用近似的，所以自己把矩陣乘起來。"""
    for i in e.multi_insert() if e.mcount > 1 else [e]:
        A = i.matrix44() if M is None else i.matrix44() * M
        for v in doc.blocks.get(i.dxf.name):
            yield from (leaves(v, A) if v.dxftype() == "INSERT" else [(v, A)])


bad = []
for e in doc.modelspace().query("INSERT"):
    if e.dxf.name == "BASE":
        continue
    want = [
        (*A.transform(v.dxf.start).vec2, *A.transform(v.dxf.end).vec2) for v, A in leaves(e) if v.dxftype() == "LINE"
    ]
    row = I.sql("select a, n, t from obj where handle = ? and n > 0", e.dxf.handle)
    G = np.concatenate([I.seg[q["a"] : q["a"] + q["n"] - (q["t"] or 0)] for q in row])
    for w in want:
        if min(np.abs(G - w).max(1).min(), np.abs(G[:, [2, 3, 0, 1]] - w).max(1).min()) > 1e-6:
            bad.append((e.dxf.name, w))
    for v, A in leaves(e):
        if (
            v.dxftype() == "CIRCLE"
            and (
                D := max(
                    np.hypot(
                        *(
                            G[:, :2]
                            - tuple(A.transform(v.dxf.center + ezdxf.math.Vec3.from_deg_angle(a, v.dxf.radius)).vec2)
                        ).T
                    ).min()
                    for a in (0, 90, 180, 270)
                )
            )
            > 1e-6
        ):
            bad.append((e.dxf.name, "圓", D))
        if v.dxftype() == "TEXT" and not any(
            near(q["x"], A.transform(v.dxf.insert).x)
            and near(q["y"], A.transform(v.dxf.insert).y)
            and near(q["h"], v.dxf.height * A.transform_direction((0, 1, 0)).magnitude)
            for q in I.sql("select x, y, h from obj where handle = ? and kind = 'TEXT'", e.dxf.handle)
        ):
            bad.append((e.dxf.name, "字", v.dxf.insert))
say(not bad, "圖塊轉角度、鏡射、放大、排成陣列、一層包一層，位置都跟矩陣算的一樣", bad[:3])
one = lambda w, *a: I.sql(f"select * from obj where {w}", *a)
say(
    near(one("handle = ?", ring.dxf.handle)[0]["area"], 1500)
    and near(one("handle = ?", half.dxf.handle)[0]["area"], 2 * math.pi)
    and near(one("handle = ?", half.dxf.handle)[0]["len"], 2 * math.pi + 4),
    "面積和長度用公式算，有弧的也對",
    one("handle = ?", half.dxf.handle),
)
say(near(one("kind = 'HATCH'")[0]["area"], 96), "填充的面積扣掉中間的洞", one("kind = 'HATCH'")[0]["area"])
ref = one("ref = 'BASE' and text is not null")[0]
say(near(ref["x"], 195) and near(ref["y"], 5) and ref["layer"] == "BASE|樹", "外部參照照掛的角度和位置搬過來", ref)
dm = one("kind = 'DIMENSION' order by id")
say(
    near(dm[0]["val"], 20) and "手打的字" in dm[1]["extra"] and "手打的字" not in dm[0]["extra"],
    "標註量到的值，手打的認得出來",
)
say(
    all(one("kind = ?", k) for k in ("SPLINE", "ELLIPSE", "POLYLINE", "MULTILEADER", "ARC"))
    and not I.sql("select 1 from obj where extra like '%讀不出來%'"),
    "每一種物件都讀得出來",
    I.sql("select kind, extra from obj where extra like '%讀不出來%'"),
)
real, index.build = index.build, lambda *a, **k: 1 / 0  # 主機忙的時候快慢不準，直接看它有沒有去重建
try:
    Index.open(T / "a.dxf")
    again = True
except ZeroDivisionError:
    again = False
index.build = real
say(again, "第二次開不用重建")

# ---------------- 印在哪 ----------------
R = rd.Reader(T / "a.dxf", domain.load(["tw-site-drainage"]))
vp = [v for v in doc.paperspace("D-01 平面圖").query("VIEWPORT") if v.dxf.id != 1]
far = []
for v, (n, w) in zip(vp, R.views):
    M = v.get_transformation_matrix()
    for p in ((0, 0), (20, 15), (35, 0), (7, -3)):
        a, c = M.transform((*p, 0)), R.to_paper(w, *p)
        if math.hypot(a.x - c[0], a.y - c[1]) > 1e-6:
            far.append((p, a, c))
say(not far, "模型上的一點印在圖紙哪裡，跟 ezdxf 算的一樣（視埠有轉角度的也是）", far[:2])
G = lambda q: R.place(q)["rows"][0]
say(
    [n for n, *_ in R.printed(G("陰井 A1"))] == ["D-01 平面圖"]
    and not R.printed(one("text = '看不到'")[0])
    and "關著" in R.where(one("text = '看不到'")[0]),
    "圖層關掉的說印不出來",
)
w = one("layer = 'C-DRAN' and kind = 'LWPOLYLINE' and len > 13")[0]
say(
    len(R.printed(w)) == 1 and near(R.printed(w)[0][1], R.to_paper(R.views[0][1], w["x"], w["y"])[0]),
    "在視埠裡凍結的圖層，不算印在那個視埠",
)
L = {**one("handle = ?", ring.dxf.handle)[0], "x": 1e4, "y": 1e4}
say(R.printed(L), "中心在視埠外、有一段在裡面的，也算印得出來")

# ---------------- 找 ----------------
F = R.find("陰井 A1")
say(
    F["total"] == 1 and F["hits"][0]["kind"] == "INSERT" and F["hits"][0]["text"] == "陰井 A1",
    "找 A1 不會找到 A12；屬性算在圖塊身上",
    [q["text"] for q in F["hits"]],
)
say(
    [q["kind"] for q in R.find("集水井")["hits"]].count("INSERT") == 4,
    "寫集水井，也找得到陰井",
    R.find("集水井")["total"],
)
many = ezdxf.new("R2018", setup=True)
many.blocks.new("陰井").add_circle((0, 0), 0.5)
[many.modelspace().add_blockref("陰井", (3 * i, 0)) for i in range(950)]
[many.modelspace().add_text("陰井", height=0.3, dxfattribs={"insert": (3 * i, 2)}) for i in range(30)]
many.saveas(T / "很多.dxf")
F = rd.Reader(T / "很多.dxf").find("陰井")
say(
    F["total"] == 980 and F["kinds"] == {"圖塊": 950, "字": 30} and len(F["hits"]) == 30,
    "同一種圖塊插了九百多次，數量要全算，說出圖塊幾個、字幾個（以前數到 400 就停，也不說）",
    (F["total"], F["kinds"]),
)
say(R.find("W1")["total"] == 1 and R.find("ｗ１")["total"] == 1, "全形半形、大小寫都一樣")
F = R.find("陰井B9")
say(not F["total"] and any("陰井" in q for q in F["like"]), "找不到就說最像的", F.get("like"))
say(any("A-DOOR" == q["layer"] for q in R.find("門")["layers"]), "找「門」會說在哪個圖層")
say(
    R.find("", kind="圓", layer="G-GRID")["total"] == 7
    and all(
        R.find("", kind=z)["total"] == len(R.rows("kind = ?", k)) for k, z in (("MTEXT", "多行字"), ("TEXT", "單行字"))
    )
    and R.find("", kind="聚合線")["total"] >= R.find("", kind="lwpolyline")["total"] > 0
    and "可以寫：字、線" in lost(lambda: R.find("", kind="文字框"))
    and R.find("陰井", near="0+020", within=4)["total"] == 1,
    "只看某個圖層、某種物件，或在什麼附近",
)
hit = R.find("放流口")["hits"][0]
say("聚合線" in hit["points_at"][0], "引線說得出箭頭指著誰", hit["points_at"])

# ---------------- 附近、裡面、量、走線、讀表 ----------------
N = R.near("主臥室", 5)
say(N["hits"] and all(a["dist_m"] <= c["dist_m"] for a, c in zip(N["hits"], N["hits"][1:])), "附近的照距離排")
M = R.measure("10,20", "地界")
say(near(M["dist_m"], 5, 1e-3) and not M["crosses"], "量到地界線的距離，不是量到寫著地界的字", M)
say(R.measure(f"#{one('len = 10')[0]['handle']}", "地界")["crosses"], "穿過去的說穿過去")
q = R.inside(f"#{ring.dxf.handle}")
say(
    sum(c["kind"] == "INSERT" for c in q["hits"]) == 4 and any(near(c["len"], 10) for c in q["crosses"] if c["len"]),
    "範圍裡有什麼、什麼跨出去",
    (q["total"], len(q["crosses"])),
)
q = R.inside("主臥室")
say(
    near(q["rooms"][0], 24, 1.2)
    and any(c["text"] == "Ｗ１" for c in q["hits"])
    and not any(c["text"] == "A" for c in q["hits"]),
    "房間：沒有框也圍得出來，門掃過的地方也算",
    q["rooms"],
)
say("圍不起來" in lost(lambda: R.inside("150,20")), "圍不起來就說圍不起來")

# 同一個名字在平面圖、縱斷面、詳圖都會寫。真的一套圖：B2 寫在九處，只有一處一模一樣，剛好在縱斷面上
Q = rd.Reader(Path(__file__).resolve().parents[1] / "cases/04_site_drainage/opus56/output.dxf")
tag = lambda kind, layer, x, y: (
    "#"
    + Q.rows(  # 圖重畫後編號會變，照種類、圖層和位置找
        "kind = ? and layer = ? and abs(x - ?) < 0.02 and abs(y - ?) < 0.02", kind, layer, x, y
    )[0]["handle"]
)
b2, bed = (
    tag("TEXT", "G-TEXT", 423.986, 268.74),
    tag("TEXT", "G-TEXT", 423.986, 263.46),
)  # 縱斷面資料列的「B2」和「22.72」
h = Q.find("陰井", near="B2", limit=50)["hits"]
say(
    any("B2\n設計地面" in c["text"] for c in h[:4])
    and {n[:4] for c in h for n, *_ in Q.printed(c)} >= {"D-01", "D-03"},
    "「B2 旁邊的陰井」：每一處 B2 都找過",
    [c["text"] for c in h],
)
m, n = Q.measure("B2", "地下室"), Q.measure("B2", "地界")
say(
    near(m["dist_m"], 4.272, 2e-3) and near(n["dist_m"], 4.7, 2e-3) and not m.get("apart"),
    "「B2 到地下室、到地界多遠」：量引線指著的陰井，不是量字，也不是量剖面線",
    (m, n),
)
h = next(c for c in Q.find("陰井 B2")["hits"] if "設計地面" in c["text"])
say("聚合線 2.4 m［C-DRAN］" in h["points_at"][0], "箭頭在陰井裡面，剛好有剖面線穿過：指的是陰井", h["points_at"])
say(Q.what("B2")["row"]["id"] == h["id"], "問 B2 是什麼：先答引線那一個，不是縱斷面上的兩個字")
say(
    Q.measure(b2, "#DB").get("apart") and "沒有意義" in rd.say(Q, "measure", Q.measure(b2, "#DB")),
    "兩個東西不在同一張圖上：說這個距離沒有意義",
)
g = next(c for c in Q.rows("space = 'Model' and layer like 'C-DRAN%' and n > 0") if "D-02" in Q.where(c))
say(
    "直的畫成 6 倍" in Q.where(g) and "換回來實際是" in rd.say(Q, "measure", Q.measure(Q.tag(g))),
    "縱斷面直的放大過：說得出來，也換算成實際的長度",
    Q.where(g),
)
z = Q.measure("地界")
say(z["drawn"] and z["drawn"][0]["area_m2"] > 100, "「地界多大」：給畫出來的面積，不是那行字的外框", z["drawn"][:2])
z = Q.measure("滯洪池")
say(
    any("87.5 m³" in x["text"] for x in z["said"])
    and [x["area_m2"] for x in z["drawn"][:2]] == [83.16, 72]
    and "滯洪池計算" in z["tables"],
    "「滯洪池多大」：圖上寫的、畫出來的、計算表都給",
    z,
)
x = Q.measure("滯洪池", "地下室"), Q.measure("滯洪池", "地界")
say(
    abs(x[0]["dist_m"] - 1.5) < 1e-3 and 1.9 < x[1]["dist_m"] < 2.1,
    "「滯洪池離地下室多遠」：從那座池量，不是從圖名或圖框量",
    [(q["dist_m"], q["used"]) for q in x],
)
try:
    x = Q.measure("圖例", "地界")
except rd.Lost as e:
    x = str(e)
say("只寫在圖紙上" in x, "圖紙上的字不能拿來量模型裡的距離，直接說", x)
x = Q.what("滯洪池")
say(x["row"]["layer"].startswith("C-POND"), "「滯洪池是什麼」：指到那座池，不是圖名裡有這個字的圖框", x["row"])
say(Q.place("滯洪池平面、剖面圖", True).get("sheet"), "給完整的圖名就是那張圖")
say(
    "B1" not in str([q["text"] for q in Q.measure("地下室")["said"] if "福祿數" in q["text"]]),
    "B1 是陰井的時候，不當成地下室",
)
m = Q.measure(bed, b2)
say(near(m["dy_m"], 4.62, 1e-3) and near(m["real"]["dy_m"], 0.77, 1e-3), "縱斷面上直的 4.62，實際是 0.77", m)
say(
    "畫成" not in Q.where(Q.place(tag("DIMENSION", "G-DIMS", 479.61, 239.74))["rows"][0]),
    "同一張圖上的標準斷面沒有放大，不要說它有",
)
say(
    [
        len(rd.Reader(Path(rd.__file__).resolve().parents[1] / "cases" / c / "output.dxf").warps())
        for c in ("02_channel/opus56_r2", "03_detention/opus56_r2")
    ]
    == [3, 3],
    "別的圖上的縱斷面也認得出來是哪幾塊",
)
W = R.trace("陰井 A1")
say(
    near(W["total_m"], 19 + 14 + 14, 1e-3) and len(W["walk"]) + len(W["rest"]) == 3,
    "沿線走：兩條邊算一段，總長對",
    (W["total_m"], len(W["walk"]), len(W["rest"])),
)
say(
    {a for w in (*W["walk"], *W["rest"]) for a in (w["from"], w["to"])} == {"陰井 A1", "陰井 A2", "陰井 A3", "陰井 A12"}
    and W["forks"] == ["陰井 A2"],
    "每個接點叫什麼、在哪裡分岔",
    W["forks"],
)
q = R.table("陰井深度表")
say(
    q["rows"] == [["編號", "深度"], ["A1", "1.20"], ["A2", "1.35"], ["單位公尺", ""]] and q["title"] == "陰井深度表",
    "表格讀出來跟畫的一樣，合併的格子也對",
    q["rows"],
)
say(
    "2 軸" in R.axis(70, 28)
    and "B 軸" in R.axis(70, 28)
    and "1–2 軸" in R.axis(65, 20)
    and R.place("軸:3/B")["pt"] == [80, 28],
    "位置講得出軸線",
    (R.axis(70, 28), R.axis(65, 20)),
)
w = R.what("陰井 A2")
say(
    any(near(c["val"], 20) for c in w["dims"]) and len(R.what("放流口")["same"][0][1]) == 1,
    "量到它的標註、同樣的高程還寫在哪",
    (len(w["dims"]), R.what("放流口").get("same")),
)
say(
    "樁號" in R.D.name or "0+020 附近" in R.where(one("kind = 'INSERT' and text = '陰井 A2'")[0]),
    "位置會說在哪個樁號附近",
    R.where(one("kind = 'INSERT' and text = '陰井 A2'")[0]),
)
O = R.map()
say(
    O["unit"] == "公尺"
    and any("1 個標註的數字是手打的" in s for s in O["odd"])
    and O["sheets"][0]["scales"] == ["1:500"],
    "概況：單位、比例、手打的標註",
    (O["unit"], O["sheets"][0]["scales"], O["odd"]),
)

# ---------------- 小圖 ----------------
k = rd.look(R, "陰井 A2", ["陰井 A2", "陰井 A3"], out=T / "p.png")
from PIL import Image

im = Image.open(T / "p.png")
b0 = k["box"]
W_, H_ = im.size[0] - 34, im.size[1] - 34
X, Y = rd.pixel(T / "p.png", 34 + W_ / 2, H_ / 2)
say(
    abs(X - (b0[0] + b0[2]) / 2) < (b0[2] - b0[0]) / W_ and abs(Y - (b0[1] + b0[3]) / 2) < (b0[3] - b0[1]) / H_,
    "小圖上的一點換得回坐標，差不到一個像素",
    (X, Y, b0),
)
say(
    [n for n, _ in k["marks"]] == [1] and max(im.size) <= 1092,
    "看得到的才編號，大小不超過",
    k["marks"] and [n for n, _ in k["marks"]],
)
S = rd.look(R, "D-01", out=T / "s.png")
c = R.to_paper(R.views[0][1], 20, 0)
z = json.loads(Image.open(T / "s.png").info["cad"])["panes"][1]
inv = np.linalg.inv(np.array([z["back"][:3], z["back"][3:], [0, 0, 1]])) @ [20, 0, 1]
got = rd.pixel(T / "s.png", float(inv[0]), float(inv[1]))
say(math.hypot(got[0] - 20, got[1]) < 1e-6, "整張圖紙：視埠裡的一點換回模型坐標", got)
say(Path(rd.album(R, out=T / "all.png")["png"]).stat().st_size > 500, "全部的圖拼成一張")


# ---------------- 指令 ----------------
def cli(*a):
    q = subprocess.run([sys.executable, str(R0 / "tools/read.py"), *a], capture_output=True, text=True)
    return q.returncode, q.stdout, q.stderr


f = str(T / "a.dxf")
err = []
for a in (
    ("map", f),
    ("find", f, "陰井"),
    ("what", f, "陰井 A2"),
    ("what", f, "20,5"),
    ("what", f, "900,900"),
    ("near", f, "主臥室"),
    ("in", f, "D-01"),
    ("trace", f, "陰井 A1"),
    ("measure", f, "陰井 A1", "陰井 A2"),
    ("measure", f, "陰井 A1"),
    ("table", f, "陰井深度表"),
    ("look", f, "陰井 A2"),
    ("layers", f),
    ("sql", f, "select count(*) n from obj"),
):
    for more in ((), ("--json",)):
        c, o, e = cli(*a, *more)
        if c or not o.strip() or "Traceback" in e or more and not isinstance(json.loads(o), (dict, list)):
            err.append((a[0], more, e[-200:]))
say(not err, "每個指令都跑得起來，--json 讀得進去", err[:2])
c, o, e = cli("find", f, "沒有這個東西")
say("Traceback" not in e and "0 個" in o, "找不到不會當掉")
# 編號：每個物件一個，貼回來就是它自己。底圖裡的、圖塊裡的、屬性都算
A = R.rows("1 order by id")
tags = [R.tag(q) for q in A]
say(len(set(tags)) == len(tags), "每個物件的編號都不一樣", [t for t in set(tags) if tags.count(t) > 1][:5])
back = [t for t, q in zip(tags, A) if [x["id"] for x in R.place(t)["rows"]] != [q["id"]]]
say(not back, "編號貼回來找得到同一個物件", (len(back), back[:5]))
B = rd.Reader(T / "base.dxf")
say(
    any("." in t for t in tags)
    and any("|" in t for t in tags)
    and all(B.place("#" + t.split("|", 1)[1])["rows"][0]["kind"] == q["kind"] for t, q in zip(tags, A) if q["ref"]),
    "底圖裡的東西，編號跟直接打開底圖時一樣",
)
# 一整個資料夾
W = T / "一個案子"
(W / "建築").mkdir(parents=True)
(W / ".cache").mkdir()
[shutil.copy(f, W / q) for q in ("C-01.dxf", "C-01 最終.dxf", ".cache/不算.dxf")]
shutil.copy(T / "base.dxf", W / "base.dxf")
g = ezdxf.new("R2018")
g.units = 4
[g.modelspace().add_text("樓梯間", height=250, dxfattribs={"insert": (i * 900, 0)}) for i in range(9)]
g.saveas(W / "建築/A-01.dxf")
(W / "壞的.dxf").write_text("這不是圖")
c, o, e = cli("map", W)
say(
    not c and "5 個圖檔" in o and "不算" not in o and "內容一模一樣：C-01 最終.dxf、C-01.dxf" in o,
    "整個資料夾一起看：隱藏的不算，重複的說出來",
    o[-400:] + e[-200:],
)
say(
    "單位不一樣" in o and "壞的.dxf 讀不了" in o and "掛了 base.dxf" in o,
    "單位不一樣、壞檔、誰掛誰，都說出來",
    o[-400:],
)
c, o, e = cli("find", W, "樓梯間")
say(
    not c and "在 1 個檔裡有 9 個" in o and "建築/A-01.dxf　9 個" in o and "還有 4 個" in o,
    "整個資料夾一起找",
    o[-300:],
)
c, o, e = cli("find", W, "主臥室")
say(sum(l.startswith("C-01") for l in o.splitlines()) == 1, "一樣的檔只列一次", o[:300])
c, o, e = cli("look", W)
say(c == 2 and "是資料夾" in o, "資料夾不能用的指令會說")
c, o, e = cli("what", f, "#99999")
say(c == 1 and "沒有" in o, "編號錯了會說")
time.sleep(0.01)
d.modelspace().add_text("後來加的", height=0.3)
d.saveas(T / "a.dxf")
say(rd.Reader(T / "a.dxf").find("後來加的")["total"] == 1, "圖改過，索引自己重建")


# ---------------- 好幾條執行緒同時要同一張圖的索引（審圖頁會這樣） ----------------
from concurrent.futures import ThreadPoolExecutor

d = ezdxf.readfile(T / "a.dxf")
d.modelspace().add_text("一起開", height=0.5, dxfattribs={"insert": (1, 1)})
d.saveas(T / "一起.dxf")
with ThreadPoolExecutor(6) as pool:
    got = list(
        pool.map(lambda i: len(Index.open(T / "一起.dxf").sql("select 1 from obj where text = '一起開'")), range(6))
    )
say(got == [1] * 6, "六條執行緒同時開一張新圖，都開得到", got)


# ---------------- 快取不要一直長大 ----------------
def put(name, age=0, text="x"):
    p = index.CACHE / name
    p.write_text(text, encoding="utf-8")
    os.utime(p, (time.time() - age,) * 2)


z = "0" * 19
put(z + "1.db", 900)
put("a" * 16 + ".json", 900, json.dumps({"db": z + "1.db", "of": __file__}))
put(z + "2.db", 900)
put("b" * 16 + ".json", 900, json.dumps({"db": z + "2.db", "of": "/圖已經刪了.dxf"}))
put(z + "3.db")
put(z + "4.dxf.z", 15 * 86400)
put(z + "5.99.tmp", 4000)
put("別人的.json", 9e6)
index.tidy(None)
left = {p.name for p in index.CACHE.iterdir()}
say(
    {z + "1.db", z + "3.db", "別人的.json"} <= left and not left & {z + "2.db", z + "4.dxf.z", z + "5.99.tmp"},
    "快取：圖刪了的、兩週沒用的、做到一半的會清掉；別人正在建的、不是我們的不碰",
    sorted(left),
)

# ---------------- 壓在視埠上的圖名、一次列很多個 ----------------
d = ezdxf.new("R2018", setup=True, units=6)
for i in range(130):
    d.modelspace().add_text("樁", height=0.2, dxfattribs={"insert": (i % 13, i // 13)})
p = d.layouts.get("Layout1")
p.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
p.add_viewport(center=(210, 150), size=(300, 200), view_center_point=(200, 200), view_height=20)  # 看的地方是空的
p.add_text("A-A SECTION", height=14, dxfattribs={"insert": (140, 145)})
d.saveas(T / "v.dxf")
rd.look(rd.Reader(T / "v.dxf", quiet=True), "Layout1", out=T / "v.png")
im = Image.open(T / "v.png").convert("L")
w, h_ = im.size
dark = sum(im.crop((w // 3, 2 * h_ // 5, 3 * w // 4, 3 * h_ // 5)).histogram()[:128])
say(dark > 100, "視埠是透明的，寫在上面的圖名看得到", dark)
c, o, _ = cli("find", str(T / "v.dxf"), "樁", "--all")
say(
    c == 0 and sum("樁" in x and "#" in x for x in o.splitlines()) >= 130, "--all 是真的全部列出來", len(o.splitlines())
)

d = ezdxf.new("R2018", setup=True, units=6)
b = d.modelspace().add_lwpolyline([(1, 2), (5, 2), (5, 6)], close=True)
a = d.modelspace().add_line((0, 0), (3, 4))
d.saveas(T / "角.dxf")
o = [cli("what", str(T / "角.dxf"), f"#{e.dxf.handle}")[1] for e in (b, a)]
say(
    "角點：(1, 2)、(5, 2)、(5, 6)\n" in o[0] and "兩端：(0, 0)、(3, 4)" in o[1],
    "一條線的兩端、一個框的角，直接說出坐標",
    [x[:300] for x in o],
)
g = d.modelspace().add_lwpolyline([(i, i % 3) for i in range(60)])
d.saveas(T / "角.dxf")
ask = lambda *more: cli("what", str(T / "角.dxf"), f"#{g.dxf.handle}", *more)[1]
say(
    "共 60 個點" in ask()
    and "(59, 2)" not in ask()
    and "(59, 2)" in ask("--all")
    and len(json.loads(ask("--json")[ask("--json").index("{") :])["corners"]) == 60,
    "點很多的線：先列幾個、說共幾個，加 --all 或 --json 全部列出來",
    ask()[:400],
)

print(f"{sum(r)}/{len(r)}")
