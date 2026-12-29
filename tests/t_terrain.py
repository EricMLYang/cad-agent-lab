"""地形零件的測試：用算得出答案的面（斜平面、平地）和滯洪池那一題的測點。"""

import io, math, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from contextlib import redirect_stdout
from pathlib import Path
import ezdxf, numpy as np
from shapely.geometry import MultiLineString, Point, Polygon

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import handoff_check as hc
from kit import Drawing
from terrain import Ground

T = Path(tempfile.mkdtemp())
r = []
rng = np.random.default_rng(7)


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


E0, N0 = 251300.0, 2751800.0
f = lambda x, y: 100 + 0.05 * (x - E0) + 0.1 * (y - N0)
XY = np.r_[rng.uniform(0, 80, (300, 2)), [(0, 0), (80, 0), (80, 80), (0, 80)]] + (E0, N0)
G = Ground(np.c_[XY, f(*XY.T)])
q = rng.uniform(5, 75, (200, 2)) + (E0, N0)
say(np.abs(G.z(*q.T) - f(*q.T)).max() < 1e-6, "TWD97 坐標的斜平面，內插誤差不到 1 微米")
say(math.isnan(G.z(E0 - 5, N0)), "測量範圍外給 nan，不外插")
a = G.along([(E0 + 5, N0 + 5), (E0 + 65, N0 + 5), (E0 + 65, N0 + 45)])
say(
    abs(a[-1][0] - 100) < 1e-6
    and all(abs(z - f(E0 + 5 + min(d, 60), N0 + 5 + max(0, d - 60))) < 1e-6 for d, z in a)
    and all(p[0] < q[0] for p, q in zip(a, a[1:])),
    "沿折線的地面：距離和高程都對",
)
C = G.contours(0.5)
say(
    all(abs(f(x, y) - z) < 1e-4 for z, p in C for x, y in p)
    and {z for z, _ in C} == {100 + 0.5 * i for i in range(25)} - ({100.0, 112.0} - {z for z, _ in C}),
    "等高線上每一點都在那個高程",
    sorted({z for z, _ in C}),
)
P = np.loadtxt(R / "cases/03_detention/input/topo.csv", delimiter=",", skiprows=1)
H = Ground.load(R / "cases/03_detention/input/topo.csv")
hit = more = 0
for i in range(40):
    Q = P.copy()
    j = rng.choice([k for k in range(len(P)) if 5 < P[k, 0] < 55 and 5 < P[k, 1] < 52])
    Q[j, 2] += rng.choice([-1, 1]) * 0.96
    o = Ground(Q).odd()
    hit += any(math.dist(p[:2], Q[j, :2]) < 1e-6 for p in o)
    more += len(o) - 1
say(not H.odd() and hit == 40 and more <= 2, "可疑的測點：正常的不報；改壞一點就抓到那一點", (H.odd(), hit, more))
F = Ground([(x, y, 10.0) for x in range(-20, 41, 4) for y in range(-20, 41, 4)])
sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
c, d = F.volume(sq, 8.0, 1.0, 1.5), F.volume(sq, 11.0, 1.0, 1.5)
say(
    abs(c[0] / (200 + 80 + 8 * math.pi / 3) - 1) < 0.005
    and c[1] == 0
    and abs(d[1] / (100 + 40 * 0.75 + 1.5**2 * math.pi / 3) - 1) < 0.005
    and d[0] == 0,
    "平地挖 2 m、填 1 m 的土方跟公式一樣",
    (c, d),
)
say(
    all(abs(s[3] - 2) < 1e-6 and s[2] for s in F.slope(sq, 8.0, 1.0, 1.5))
    and all(abs(s[3] - 1.5) < 1e-6 and not s[2] for s in F.slope(list(reversed(sq)), 11.0, 1.0, 1.5)),
    "坡頂、坡趾的水平距離對，角點順時針給也一樣",
)
m = ezdxf.readfile(R / "cases/03_detention/opus56_r2/output.dxf").modelspace()
L = MultiLineString([[p[:2] for p in e.get_points()] for e in m.query("LWPOLYLINE") if e.dxf.layer == "C-GRAD"])
box = [(14, 22), (46, 22), (46, 42), (14, 42)]
say(
    max(L.distance(Point(s[4])) for s in H.slope(box, 106.0, 1.0, 1.5)) < 0.01,
    "滯洪池那題的坡頂坡趾，跟另一個 agent 重畫的圖差不到 1 公分",
)
D = Drawing("測試", date="2026-12-28")
s = D.sheet("T-01", "地形", "1:200")
v = D.view(s, (12, 14, 256, 270), (30, 27), 200, "A")
site = np.loadtxt(R / "cases/03_detention/input/boundary.csv", delimiter=",", skiprows=1).tolist()
D.pl(site, "C-BNDY", True)
H.draw(D, v, 0.5, 2.5, inside=site)
out = io.StringIO()
with redirect_stdout(out):
    foot = H.platform(D, box, 106.0, 1.0, 1.5, inside=site)
v.note("平台 EL.106.00", (30, 32))
D.save(T / "t.dxf")
d = ezdxf.readfile(T / "t.dxf")
m = d.modelspace()
k = hc.check(T / "t.dxf")
lab = [e for e in m.query("MTEXT") if e.dxf.layer == "C-TOPO-TEXT"]
say(
    all(
        abs(Ground.z(H, *e.get_points("xy")[len(e) // 2]) - e.dxf.elevation) < 1e-3
        for e in m.query("LWPOLYLINE")
        if e.dxf.layer.startswith("C-TOPO")
    )
    and len(lab) >= 5
    and all(abs(H.z(e.dxf.insert.x, e.dxf.insert.y) - float(e.text)) < 0.02 for e in lab)
    and all(-90 < e.dxf.get("rotation", 0) <= 90 for e in lab),
    "等高線帶高程；標的數字就是那裡的高程，沒有顛倒",
    len(lab),
)
say(
    not (k["audit_errors"] or k["text_overlaps"] or k["text_struck"] or k["text_cut"] or k["text_upside_down"]),
    "字不互壓、不被線穿過",
    {a: b for a, b in k.items() if b and a.startswith("text")},
)
say(not out.getvalue() and Polygon(site).contains(foot), "坡腳在基地裡，不吭聲", out.getvalue())
with redirect_stdout(out):
    H.platform(D, box, 106.0, 1.0, 1.5, inside=[(12, 20), (48, 20), (48, 44), (12, 44)])
    H.platform(D, box, 125.0, 1.0, 1.5)
say(
    "坡腳超出基地" in out.getvalue() and "接不到原地形" in out.getvalue(),
    "坡腳超出基地、坡面接不到地形，會說",
    out.getvalue(),
)
e = ezdxf.new()
[e.modelspace().add_point((*p[:2], p[2])) for p in P[:80]]
[
    e.modelspace().add_lwpolyline([p[:2] for p in P[i : i + 2]], dxfattribs={"elevation": float(P[i, 2])})
    for i in (90, 100)
]
e.saveas(T / "p.dxf")
say(len(Ground.load(T / "p.dxf").P) == 84, "從 DXF 讀高程點和等高線")
print(f"{sum(r)}/{len(r)}")
