"""視埠轉過角度的圖（把斜的基地轉正）。整張模型轉一個角度、視埠再轉回來，印出來跟原本一樣，檢查的結果也要一樣。"""

import math, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import ezdxf, numpy as np
from scipy.spatial import cKDTree

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import handoff_check as hc, number_check as nc
from flat import flat

A = 23.0
KEYS = (
    "text_below_2mm",
    "text_overlaps",
    "text_hidden",
    "lines_cut",
    "text_cut",
    "text_upside_down",
    "text_struck",
    "lines_leader_hidden",
)
C = (
    "01_house/opus56",
    "02_channel/opus56",
    "03_detention/gpt63",
    "01_house/gpt63",
    "02_channel/gpt63",
    "03_detention/opus56_r2",
)
E = ("01_window", "02_drop")


def turn(src, dst, back=True):
    d = ezdxf.readfile(src)
    [e.rotate_z(math.radians(A)) for e in d.modelspace()]
    for l in d.layouts:
        for v in l.query("VIEWPORT") if l.name != "Model" and back else ():
            v.dxf.view_twist_angle = 360 - A
    d.saveas(dst)
    return dst


def job(c):
    f = R / "cases" / c / "output.dxf" if "/" in c else R / "edits" / c / "before.dxf"
    t = Path(tempfile.mkdtemp()) / "t.dxf"
    a, b = hc.check(f), hc.check(turn(f, t))
    return (
        c,
        {k: a[k] for k in KEYS},
        {k: b[k] for k in KEYS},
        [l["texts"] for l in a["layouts"]] == [l["texts"] for l in b["layouts"]],
        sorted(map(str, a["text_struck_examples"])) == sorted(map(str, b["text_struck_examples"])),
    )


def fig(a, dst):
    """同一張圖：模型斜 a 度、用 TWD97 的大坐標，視埠用 along=a 轉正。a=0 是正著畫的，拿來當答案。"""
    from kit import Drawing
    from terrain import Ground as Terrain

    c, q = math.cos(math.radians(a)), math.sin(math.radians(a))
    P = lambda x, y: (250000 + x * c - y * q, 2650000 + x * q + y * c)
    g = np.random.default_rng(5)
    D = Drawing("測試工程", date="2026-12-28")
    s = D.sheet("T-01", "斜的基地", "1:200")
    v = D.view(s, (12, 60, 240, 200), P(20, 15), 200, "A", along=a)
    X = lambda *p: tuple(v.to(P(*p)))
    D.pl([P(*p) for p in ((2, 2), (38, 2), (38, 28), (2, 28))], "C-BNDY", True)
    D.pl([P(*p) for p in ((8, 8), (30, 8), (30, 22), (8, 22))], "C-STRC", True)
    D.ln(P(4, 25), P(36, 24), "C-DRAN")
    for i, p in enumerate(((8, 8), (30, 8), (30, 22), (8, 22), (20.3, 24.49), (36, 24))):
        v.note(f"第 {i} 點的說明\n高程 {20 + i * 0.1:.2f}", P(*p))
    v.note("固定位置", P(8, 15), at=P(3.5, 17))
    v.dim(P(8, 8), P(30, 8), P(8, 5), a)
    v.dim(P(30, 8), P(30, 22), P(33, 8), a + 90)
    v.dim(P(2, 2), P(38, 2), P(2, 0.5))
    v.chain([X(x, 0)[0] for x in (8, 8.6, 14, 30)], X(0, 22)[1], X(0, 23)[1])
    v.chain([X(0, y)[1] for y in (8, 13, 22)], X(8, 0)[0], X(5.5, 0)[0], True)
    v.el(P(12, 18), 21.35)
    v.el(P(28, 18), 21.05, left=True)
    v.water(P(12, 10), P(26, 10), "WL.20.80")
    v.flow(P(16, 24.6), a - 2)
    v.bubble(1, P(34, 26))
    v.warn(2, P(36, 10))
    v.cut("A", P(19, 4.5), P(19, 27), a)
    v.label("斜著的字", P(24, 14), rot=a + 100)
    v.text("平的字", P(10, 12))
    v.north((240, 245))
    t = Terrain(
        [
            (*P(x, y), 20 + 0.06 * x + 0.04 * y + 0.3 * math.sin(x / 9))
            for x, y in g.uniform((-2, -4), (43, 34), (150, 2))
        ]
    )
    t.draw(D, v, 0.5, 1.0, every=60)
    D.save(dst)
    return v


def on_paper(f):
    """視埠裡每個字、每條線印在紙上的位置（mm）。"""
    d = ezdxf.readfile(f)
    l = d.paperspace(d.layout_names_in_taborder()[1])
    v = next(v for v in l.query("VIEWPORT") if v.dxf.id != 1)
    f, r, w = hc.facing(v)
    k = v.dxf.height / v.dxf.view_height
    at = lambda x, y: ((f(x, y)[0] - w[0]) * k, (f(x, y)[1] - w[1]) * k)
    T, G = [], []
    for _, _, e in hc.pieces(d.modelspace()):
        if e.dxftype() in ("TEXT", "MTEXT", "ATTRIB"):
            b = hc.words(e)[-1]
            T.append((hc.words(e)[0], *at(*b[:2]), b[2] * k, b[3] * k, (b[4] + r + 1e-6) % (2 * math.pi)))
    for s in flat(d, d.modelspace()).seg.values():
        G += [
            (*at(*q[i : i + 2]), *at(*q[2 - i : 4 - i])) for z, _ in s for q in z.tolist() for i in (0, 2)
        ]  # 兩個方向都放，比的時候不分頭尾
    return sorted(T, key=lambda t: (t[0], round(t[1]), round(t[2]))), np.array(G).reshape(-1, 4)


if __name__ == "__main__":
    r = []

    def say(ok, name, more=""):
        r.append(bool(ok))
        print("OK " if ok else "錯 ", name, more if not ok else "")

    with ProcessPoolExecutor(4) as p:
        out = list(p.map(job, C + E))
    for c, a, b, n, s in out:
        say(
            a == b and n and s,
            f"{c}：轉 {A:g}° 再轉回來，八種檢查和字數都一樣",
            {k: (a[k], b[k]) for k in KEYS if a[k] != b[k]} or (n, s),
        )
    say(
        sum(v for _, a, *_ in out for v in a.values()) > 20,
        "拿來比的圖本來就有毛病，不是 0 對 0",
        [a for _, a, *_ in out],
    )
    T = Path(tempfile.mkdtemp())
    f = R / "cases/03_detention/opus56_r2/output.dxf"
    q = hc.check(turn(f, T / "no.dxf", back=False))
    say(q["text_hidden"] + q["text_cut"] > 20, "視埠沒轉回來的，要報", (q["text_hidden"], q["text_cut"]))
    # 上下顛倒和切一半：基地斜 200°，視埠轉 -200° 看成正的。字跟著基地轉的才讀得順
    d = ezdxf.new("R2018")
    d.header["$INSUNITS"] = 6
    m = d.modelspace()
    a = math.radians(200)
    at = lambda x, y: (250000 + x * math.cos(a) - y * math.sin(a), 2750000 + x * math.sin(a) + y * math.cos(a))
    d.layers.add("T")
    for t, x, y, rot in (
        ("順的", 10, 10, 200),
        ("顛倒的", 10, 20, 0),
        ("被切一半的字", 38, 5, 200),
        ("外面的", 60, 5, 200),
    ):
        m.add_text(t, height=1, rotation=rot, dxfattribs={"layer": "T", "insert": at(x, y)})
    c = at(20, 15)
    t = -a
    v = d.paperspace("Layout1").add_viewport(
        center=(150, 150),
        size=(200, 150),
        view_center_point=(c[0] * math.cos(t) - c[1] * math.sin(t), c[0] * math.sin(t) + c[1] * math.cos(t)),
        view_height=30,
    )
    v.dxf.view_twist_angle = 160
    d.saveas(T / "up.dxf")
    q = hc.check(T / "up.dxf")
    say(
        [x[1] for x in q["text_upside_down_examples"]] == ["顛倒的"]
        and [x[1] for x in q["text_cut_examples"]] == ["被切一半的字"]
        and [x[0] for x in q["text_hidden_examples"]] == ["外面的"],
        "轉過的視埠裡，顛倒、切一半、在外面的字各報一個",
        (q["text_upside_down_examples"], q["text_cut_examples"], q["text_hidden_examples"]),
    )

    # 哪些物件印不出來，是用外框一次篩的，要跟一個一個算的一樣。視埠轉過、沒轉回來的都要對
    from read import Reader

    turn(f, T / "yes.dxf")
    for n in ("up.dxf", "no.dxf", "yes.dxf"):
        s = Reader(T / n, quiet=True)
        L = s.rows("space = 'Model' and vis = 1 and x is not null")
        a, b = [x["handle"] for x in s.unseen(L)], [x["handle"] for x in L if not s.printed(x)]
        say(a == b and 0 < len(a) < len(L), f"{n}：{len(L)} 個物件裡 {len(a)} 個印不出來，跟一個一個算的一樣", (a, b))

    # 審圖頁和轉圖只畫視埠框得到的，跟每個視埠都把整個模型空間畫一次要一模一樣，視埠轉過的也是
    import ezdxf_fix, review_page as rp

    def lines(f):
        g = rp.drawn_from(f)
        D = [("虛", *k) for k in g.dashes]  # 虛線的編號跟畫的順序有關，換回樣式本身再比
        L = [
            (s["n"], s["r"], [[p[0], D[p[1] - 3] if p[1] > 2 else p[1], *p[2:]] for p in s["g"]], s["vp"])
            for s in g.sheets
        ]
        return L, g.ents, *(sorted(e.dxf.handle for e in x) for x in (g.lost, g.off, g.out))

    odd = ezdxf.readfile(R / "cases/04_site_drainage/opus56/output.dxf")  # 說不出外框的、轉過軸向的，一定要畫
    v = next(v for v in odd.paperspace("D-01 基地排水平面配置圖").query("VIEWPORT") if v.dxf.id != 1)
    x0, y0, x1, y1 = v.get_modelspace_limits()
    x, y = (x0 + x1) / 2, (y0 + y1) / 2
    mir = {"extrusion": (0, 0, -1)}
    odd.modelspace().add_text("鏡射的字", height=2, dxfattribs=mir | {"insert": (-x, y)})
    odd.modelspace().add_circle((-x, y), 5, dxfattribs=mir)
    odd.modelspace().add_lwpolyline([(x0 - 9, y, 0, 0, -3), (x0 - 1, y)], format="xyseb")  # 頂點都在框外，弧凸進來
    odd.saveas(T / "odd.dxf")
    for n in ("up.dxf", "no.dxf", "yes.dxf", "odd.dxf"):
        few, keep = lines(T / n), ezdxf_fix.framed
        ezdxf_fix.framed = lambda doc, *_: list(doc.modelspace())
        every = lines(T / n)
        ezdxf_fix.framed = keep
        k = sum(len(s[2]) for s in few[0])
        say(
            few == every and k >= 3, f"{n}：只畫視埠框得到的，{k} 筆線跟全部都畫一模一樣", [len(s[2]) for s in every[0]]
        )

    # 指北針：TWD97 坐標，視埠轉 -23°，圖紙上的指北針也要轉 -23°
    def compass(rot, n):
        d = ezdxf.new("R2018")
        d.header["$INSUNITS"] = 6
        b = d.blocks.new("NORTH")
        b.add_line((0, 0), (0, 10))
        m = d.modelspace()
        m.add_line((250000, 2750000), (250050, 2750020))
        l = d.paperspace("Layout1")
        t = math.radians(-A)
        x, y = 250025, 2750010
        v = l.add_viewport(
            center=(150, 150),
            size=(200, 150),
            view_center_point=(x * math.cos(t) - y * math.sin(t), x * math.sin(t) + y * math.cos(t)),
            view_height=60,
        )
        v.dxf.view_twist_angle = -A
        l.add_blockref("NORTH", (240, 250), dxfattribs={"rotation": rot})
        d.saveas(T / n)
        return [x for x in nc.check(T / n)[0] if "指北針" in x], nc.check(T / n)[1]["指北針"]

    good, bad = compass(-A, "n1.dxf"), compass(0, "n2.dxf")
    say(
        good == ([], 1) and len(bad[0]) == 1 and "-23.0" in bad[0][0],
        "視埠轉過的圖，指北針跟著轉的不報，沒轉的報",
        (good, bad),
    )
    # 零件庫直接畫斜的基地：紙上每個字、每條線都要跟正著畫的一樣
    fig(0, T / "f0.dxf")
    (t0, g0) = on_paper(T / "f0.dxf")
    q0 = hc.check(T / "f0.dxf")
    for a in (23, -37, 118, 200):
        fig(a, T / "fa.dxf")
        t, g = on_paper(T / "fa.dxf")
        far = max(max(map(abs, np.subtract(x[1:5], y[1:5]))) for x, y in zip(t0, t))
        turn_ = max(abs((x[5] - y[5] + math.pi) % (2 * math.pi) - math.pi) for x, y in zip(t0, t))
        near = max(cKDTree(g0).query(g)[0].max(), cKDTree(g).query(g0)[0].max())
        q = hc.check(T / "fa.dxf")
        b, n = nc.check(T / "fa.dxf")
        say(
            [x[0] for x in t0] == [x[0] for x in t]
            and len(g) == len(g0)
            and far < 0.02
            and turn_ < 1e-3
            and near < 0.02
            and all(q[k] == q0[k] for k in KEYS)
            and not b
            and n["指北針"] == 1,
            f"零件庫畫斜 {a}° 的基地：{len(t)} 個字、{len(g) // 2} 條線在紙上都在同一個位置，檢查結果也一樣，指北針對",
            (
                len(t0),
                len(t),
                len(g0),
                len(g),
                far,
                turn_,
                near,
                {k: (q0[k], q[k]) for k in KEYS if q[k] != q0[k]},
                b,
                n["指北針"],
            ),
        )
    print(f"{sum(r)}/{len(r)}")
    sys.exit(sum(r) != len(r))
