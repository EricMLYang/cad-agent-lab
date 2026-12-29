"""滯洪沉砂池與排水配置：由 topo.csv、boundary.csv 和 brief.md 的尺寸產生 output.dxf。
用法：python draw.py        （模型空間單位 m，1:1；圖上的數字都由這裡的幾何算出來）"""
import math
from pathlib import Path
import ezdxf
import numpy as np
from ezdxf.enums import TextEntityAlignment as TA
from ezdxf.math import Vec2
from ezdxf.render import mleader
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import Delaunay
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

HERE = Path(__file__).resolve().parent
DATA = HERE if (HERE/"topo.csv").exists() else HERE.parent/"input"      # 測量資料放在旁邊，或在 repo 的 input/
TOPO = np.loadtxt(DATA/"topo.csv", delimiter=",", skiprows=1)
BND = [tuple(map(float, r)) for r in np.loadtxt(DATA/"boundary.csv", delimiter=",", skiprows=1)]
TIN = Delaunay(TOPO[:, :2]); _g = LinearNDInterpolator(TIN, TOPO[:, 2])
G = lambda x, y: float(_g(x, y))
DATE = "2026-12-29"

# ───────── 需求給的尺寸（brief.md）─────────
PX0, PY0, PX1, PY1, PZ = 14., 22., 46., 42., 106.0            # 平台
CUT, FILL = 1.0, 1.5                                          # 每升 1 m 的水平距離
IX0, IY0, IX1, IY1 = 30., 6., 45., 14.                        # 池內牆角
ZB, SAND, DET, FREE, ZT = 100.0, .50, 1.80, .70, 103.0
TW, TS, TOE, PC = .30, .40, .30, .10
OD, OZ, WW, WZ = .30, 100.50, 3.0, 102.30
RAIL, SUMP, SUMPD = 1.10, 1.0, .50
DW, DH, DT = .40, .40, .12                                    # 截水溝、排水溝
CLR = 1.0; OW = .60; STX, STZ = 60., 99.0                     # 坡頂淨距；放流溝淨寬；野溪
Q25, Q10, VREQ, SREQ = .182, .098, 230., 55.
# ───────── 需求沒給、製圖暫擬 ─────────
OH, OT = .60, .15                                             # 放流溝最小淨深、壁厚
CBI, CBT, CBS = .80, .12, .30                                 # 集水井內淨、壁厚、沉泥深
BXL, BXW, BXT, BXS, BXZ, BXTOP = 1.50, 3.60, .20, .30, 100.10, 101.30  # 出口消能井
LADX, LADW, RUNG = 33.0, .40, .30                             # 爬梯
CO, CWEIR, MAN = .60, 1.70, .015                              # 孔口、堰、曼寧係數
CY = (IY0+IY1)/2; ZS = ZB+SAND; ZW = ZS+DET
OX0, OY0, OX1, OY1 = IX0-TW, IY0-TW, IX1+TW, IY1+TW
SX0, SY0, SX1, SY1 = OX0-TOE, OY0-TOE, OX1+TOE, OY1+TOE
assert abs(ZW-WZ) < 1e-9 and abs(ZW+FREE-ZT) < 1e-9 and abs(ZS-OZ) < 1e-9

# ───────── 計算 ─────────
AREA = (IX1-IX0)*(IY1-IY0); VDET, VSAND = AREA*DET, AREA*SAND; DNEED = VREQ/AREA
AO = math.pi*OD**2/4; qo = lambda wl, d=OD: CO*math.pi*d*d/4*math.sqrt(2*9.81*(wl-OZ-d/2))
QFULL = qo(ZW); wl_at = lambda q: OZ+OD/2+(q/(CO*AO))**2/(2*9.81)
WL10, WL25 = wl_at(Q10), wl_at(Q25)
lo, hi = .05, .30
for _ in range(60): lo, hi = ((lo+hi)/2, hi) if qo(ZW, (lo+hi)/2) < Q10 else (lo, (lo+hi)/2)
DMAX = lo; HW = (Q25/(CWEIR*WW))**(2/3); WLW = WZ+HW


def manning(q, b, s):
    lo, hi = 1e-4, 5.
    for _ in range(80):
        y = (lo+hi)/2; a = b*y; v = (a/(b+2*y))**(2/3)*math.sqrt(s)/MAN
        lo, hi = (y, hi) if a*v < q else (lo, y)
    return y, q/(b*y)


def daylight(x, y, nx, ny):
    """從平台邊緣沿 (nx,ny) 找挖填坡面碰到原地形的點"""
    cut = G(x, y) > PZ; s, r = (1, CUT) if cut else (-1, FILL)
    f = lambda d: s*(PZ+s*d/r-G(x+nx*d, y+ny*d))
    lo, hi = 0., 15.
    for _ in range(50): lo, hi = ((lo+hi)/2, hi) if f((lo+hi)/2) < 0 else (lo, (lo+hi)/2)
    return cut, lo, (x+nx*lo, y+ny*lo)


def perimeter(step=.5, astep=9):
    """沿平台邊逆時針，回傳 (邊緣點, 外向法線)；轉角用放射狀"""
    c = [(PX0, PY0), (PX1, PY0), (PX1, PY1), (PX0, PY1)]
    for i in range(4):
        a, b = c[i], c[(i+1) % 4]; n = math.dist(a, b); ux, uy = (b[0]-a[0])/n, (b[1]-a[1])/n
        for k in range(int(n/step)+1): yield (a[0]+ux*k*step, a[1]+uy*k*step), (uy, -ux)
        t = math.atan2(-ux, uy)
        for k in range(1, int(90/astep)): q = t+math.radians(k*astep); yield b, (math.cos(q), math.sin(q))


RING = [(e, n, *daylight(*e, *n)) for e, n in perimeter()]
DAY = [r[4] for r in RING]; DAYP = Polygon(DAY)

# ───────── 溝的路線：(x, y, 溝底高, 名稱) 名稱有 * 的放集水井 ─────────
YN = lambda x: float(np.interp(x, [10.1, 20, 50.4], [46.75, 46.39, 47.39]))     # 截水溝中心線，見 check_routes 的淨距
XS = 38.0; YJ = 16.9
ROUTE_W = [(XS, YN(XS), 109.50, "分水點"), (20, YN(20), 108.90, "W1"), (10.1, YN(10.1), 108.80, "W2*"), (10.1, 40, 107.53, "W3"), (10.1, 31, 105.52, "W4"),
           (10.1, 24, 104.23, "W5"), (10.1, 17.5, 103.10, "W6*"), (28.5, 17.2, 102.75, "W7*"), (28.5, 12.8, 102.40, "W8*"), (IX0, 12.8, 102.35, "西入池口")]
ROUTE_E = [(XS, YN(XS), 109.50, "分水點"), (50.4, YN(50.4), 109.37, "E1*"), (50.4, 40, 108.03, "E2"), (50.4, 31, 105.72, "E3"), (50.4, 24, 103.98, "E4"),
           (50.4, 18.6, 102.65, "E5"), (48.3, 16.4, 102.18, "E6*"), (36, YJ, 102.08, "E7*"), (36, IY1, 102.06, "北入池口")]
SPUR = [(29.7, 17.18, 102.75, "支溝起點"), (36, YJ, 102.54, "E7*")]
INN_TOP, INW_TOP = 102.70, 102.75                                                # 入池口開孔頂
BXX = OX1+BXL+BXT
OUT = [(BXX-BXT, CY, BXZ, "出口消能井"), (48.2, CY, None, "O1"), (STX, 3.0, STZ, "野溪")]
xy = lambda r: [(p[0], p[1]) for p in r]
def chain(r):
    s = [0.]
    for a, b in zip(r, r[1:]): s.append(s[-1]+math.dist(a[:2], b[:2]))
    return s
_c = chain(OUT); OUT[1] = (*OUT[1][:2], round(BXZ+(STZ-BXZ)*_c[1]/_c[2], 2), "O1")
def bed_at(r, s): return float(np.interp(s, chain(r), [p[2] for p in r]))
LW, LE, LO, LP = (LineString(xy(r)) for r in (ROUTE_W, ROUTE_E, OUT, SPUR))
SITE = Polygon(BND)
XB = LO.intersection(SITE.exterior); LOUTSIDE = LO.length-LO.project(XB)


def check_routes():
    crest = LineString([r[4] for r in RING if r[2] and r[0][1] == PY1 and r[1][1] == 1.])
    nd = [LineString([(x, YN(x)) for x in (10.1, 20, 50.4)]).distance(Point(p))-DW/2-DT for p in crest.coords]
    print(f"截水溝外緣到坡頂淨距 {min(nd):.2f}～{max(nd):.2f} m")
    for n, r, l in (("W", ROUTE_W, LW), ("E", ROUTE_E, LE), ("支溝", SPUR, LP), ("放流", OUT, LO)):
        ds = [(G(*l.interpolate(s).coords[0])-bed_at(r, s), s) for s in np.arange(0, l.length, .25)]
        c = chain(r); sl = [(a[3]+"→"+b[3], round((a[2]-b[2])/(q-p)*100, 2)) for a, b, p, q in zip(r, r[1:], c, c[1:])]
        print(n, f"長 {l.length:.1f}；地面減溝底 最小 {min(ds)[0]:.2f}@{min(ds)[1]:.1f} 最大 {max(ds)[0]:.2f}@{max(ds)[1]:.1f}；離坡趾坡頂線 {l.distance(DAYP)-DW/2-DT:.2f}", sl)
        assert all(s > 0 for _, s in sl), "逆坡"
    return min(nd), max(nd)


CLRN = check_routes()

# ───────── DXF 基本設定 ─────────
doc = ezdxf.new("R2018", setup=False); doc.header["$INSUNITS"] = 6; doc.header["$MEASUREMENT"] = 1; doc.header["$LTSCALE"] = 1; doc.header["$PSLTSCALE"] = 1
msp = doc.modelspace()
doc.styles.add("TJH", font="msjh.ttc")
for n, d, p in [("DASHED", "虛線 __ __", [3.0, 2.0, -1.0]), ("CENTER", "中心線 ____ _ ____", [12.0, 8.0, -1.5, 1.0, -1.5]), ("PHANTOM", "兩點鏈線 ____ _ _ ____", [16.0, 10.0, -1.5, 1.0, -1.0, 1.0, -1.5])]:
    doc.linetypes.add(n, p, description=d)
for n, c, lw, lt in [("C-TOPO", 8, 13, 0), ("C-TOPO-MAJR", 33, 30, 0), ("C-TOPO-TEXT", 33, 18, 0), ("計畫範圍", 10, 50, 0), ("排水設施", 5, 25, 0), ("滯洪沉砂池", 210, 25, 0), ("C-EXST", 94, 18, "DASHED"), ("C-STRC", 7, 50, 0),
                     ("C-STRC-HIDN", 7, 18, "DASHED"), ("C-STRC-THIN", 7, 25, 0), ("C-DRAN", 150, 25, 0), ("C-PROF", 7, 50, 0), ("C-CNTR", 6, 13, "CENTER"), ("C-WATR", 5, 18, "DASHED"),
                     ("C-GRAD", 30, 35, 0), ("C-SLOP", 30, 13, 0), ("C-RAIL", 3, 18, 0), ("G-HATC", 9, 9, 0), ("G-DIMS", 2, 18, 0), ("G-DIMS-D02", 2, 18, 0), ("G-TEXT", 7, 18, 0),
                     ("G-TEXT-D02", 7, 18, 0), ("G-SECT", 1, 35, "CENTER"), ("G-FRAM", 7, 50, 0), ("G-TABL", 7, 18, 0), ("G-VPRT", 8, 9, 0)]:
    if c == 2: c = 26
    doc.layers.add(n, color=c, lineweight=lw, linetype=lt or "Continuous")
doc.layers.get("G-VPRT").dxf.plot = 0
for sc in (200, 100, 20, 50, 250):
    k = sc/1000
    doc.dimstyles.new(f"D{sc}", dxfattribs=dict(dimtxsty="TJH", dimtxt=2.5 if sc != 20 else 2.5, dimasz=2.0, dimexe=1.2, dimexo=1.0, dimgap=.7, dimscale=k, dimdec=2, dimtad=1, dimzin=0, dimdsep=ord("."), dimtih=0, dimtoh=0, dimlunit=2, dimtix=0, dimclrt=256, dimclrd=256, dimclre=256, dimtmove=2, dimtofl=1, dimtfill=1))


def wid(s): return sum(1.4 if ord(c) > 255 else .95 if c.isupper() else .4 if c in " .,:;'|/()-ijlt" else .77 for c in s)   # 字高是大寫字高，中文字寬約 1.4 倍
LATE = []                                                     # 尺寸、有遮罩的字、引線最後才畫：遮罩只蓋得住比它先畫的線
def late(rank):
    def deco(f):
        def g(*a, **k): LATE.append((rank, f, a, k))
        return g
    return deco
def pl(pts, layer, closed=False, sp=msp, **kw): return sp.add_lwpolyline(pts, close=closed, dxfattribs={"layer": layer, **kw})
def ln(a, b, layer, sp=msp): return sp.add_line(a, b, dxfattribs={"layer": layer})
def circ(c, r, layer): return msp.add_circle(c, r, dxfattribs={"layer": layer})
def tx(s, p, h, layer="G-TEXT", al=TA.LEFT, rot=0, sp=msp):
    t = sp.add_text(s, height=h, rotation=rot, dxfattribs={"layer": layer, "style": "TJH"}); t.set_placement(p, align=al); return t
def mt(s, p, h, layer="G-TEXT", att=1, rot=0, sp=msp, mask=False, ls=1.0):
    if mask and mask != "now": LATE.append((1, mt, (s, p, h, layer, att, rot, sp, "now", ls), {})); return
    m = sp.add_mtext(s, dxfattribs={"layer": layer, "style": "TJH", "char_height": h, "insert": p, "attachment_point": att, "rotation": rot, "line_spacing_factor": ls, "line_spacing_style": 2})   # 行距用固定，真 CAD 印出來才不會撐開
    if mask: m.set_bg_color("canvas", scale=1.15)
    return m
def hatch(poly, pat, scale, angle=0, holes=(), layer="G-HATC", sp=msp):
    h = sp.add_hatch(color=256, dxfattribs={"layer": layer}); h.set_pattern_fill(pat, color=256, scale=scale, angle=angle) if pat != "SOLID" else h.set_solid_fill(color=256)
    p = h.paths.add_polyline_path([tuple(v[:2]) for v in poly.get_points("xy")], is_closed=True, flags=1); h.associate(p, [poly])
    for q in holes:
        p = h.paths.add_polyline_path([tuple(v[:2]) for v in q.get_points("xy")], is_closed=True, flags=16); h.associate(p, [q])
    return h
@late(0)
def dim(a, b, base, sc, layer="G-DIMS", ang=0, sp=msp, loc=None):
    d = sp.add_linear_dim(base=base, p1=a, p2=b, angle=ang, dimstyle=f"D{sc}", dxfattribs={"layer": layer}, location=loc); d.render(); return d
def dimchain(vals, fixed, base, sc, layer="G-DIMS", vert=False):
    """一排連續尺寸。放不下數字的窄段：頭尾的數字移到外側；中間的移到尺寸線沒有延伸線的那一側，跟前一個會疊就往外一排"""
    k = sc/1000; free = 1 if base > fixed else -1; up = -1 if vert else 1; n = len(vals)-1; used = {}
    for i, (a, b) in enumerate(zip(vals, vals[1:])):
        w, t, m, loc = abs(b-a)/k, wid(f"{abs(b-a):.2f}")*2.5, (a+b)/2, None
        if w < t:
            if i in (0, n-1): m += (1 if b > a else -1)*(1 if i else -1)*(w+t+2)/2*k; o = up*1.95
            else:
                row = next(r for r in range(9) if r not in used or abs(m-used[r])/k > t+.6); used[row] = m; o = free*(2.95+3.2*row)
            loc = (base+o*k, m) if vert else (m, base+o*k)
        dim((fixed, a) if vert else (a, fixed), (fixed, b) if vert else (b, fixed), (base, a) if vert else (a, base), sc, layer, 90 if vert else 0, loc=loc)
@late(2)
def lead(s, tip, pos, sc, layer="G-TEXT", h=2.5, right=None):
    k = sc/1000; b = msp.add_multileader_mtext("Standard", dxfattribs={"layer": layer}); right = pos[0] >= tip[0] if right is None else right
    b.set_content(s, style="TJH", char_height=h*k, alignment=mleader.TextAlignment.left if right else mleader.TextAlignment.right)
    b.set_leader_properties(color=256, linetype="BYLAYER", lineweight=-1); b.set_arrow_properties(size=1.8*k); b.set_connection_properties(landing_gap=.8*k, dogleg_length=2*k)
    b.add_leader_line(mleader.ConnectionSide.left if right else mleader.ConnectionSide.right, [Vec2(tip)]); b.build(insert=Vec2(pos)); e = b.multileader; e.dxf.layer = layer
    c = e.context.mtext; c.has_bg_fill = c.use_window_bg_color = 1; c.bg_scale_factor = 1.1

# ───────── 圖塊 ─────────
B = doc.blocks
def blk(n): return B.new(n)
b = blk("FLOW_ARROW"); b.add_line((-1.6, 0), (.4, 0), dxfattribs={"layer": "0"}); b.add_solid([(1.6, 0), (.4, .55), (.4, -.55)], dxfattribs={"layer": "0"})
b = blk("NORTH"); b.add_circle((0, 0), 7, dxfattribs={"layer": "0"}); b.add_lwpolyline([(0, 9), (-3, -5.5), (0, -2.5), (3, -5.5)], close=True, dxfattribs={"layer": "0"})
b.add_solid([(0, 9), (0, -2.5), (3, -5.5)], dxfattribs={"layer": "0"}); b.add_text("N", height=4, dxfattribs={"layer": "0", "style": "TJH"}).set_placement((0, 10), align=TA.BOTTOM_CENTER)
for n, l in (("LEVEL", "0"),):
    b = blk(n); b.add_lwpolyline([(0, 0), (-1.3, 1.8), (1.3, 1.8)], close=True, dxfattribs={"layer": l}); b.add_line((-2.5, 0), (4, 0), dxfattribs={"layer": l})
    b.add_attdef("EL", (1.8, .7), dxfattribs={"height": 2.5, "style": "TJH", "layer": l})
b = blk("LEVEL_L"); b.add_lwpolyline([(0, 0), (-1.3, 1.8), (1.3, 1.8)], close=True, dxfattribs={"layer": "0"}); b.add_line((2.5, 0), (-4, 0), dxfattribs={"layer": "0"})
b.add_attdef("EL", (-1.8, .7), dxfattribs={"height": 2.5, "style": "TJH", "layer": "0"}).set_placement((-1.8, .7), align=TA.RIGHT)
b = blk("WATER"); b.add_solid([(0, 0), (-1.3, 2), (1.3, 2)], dxfattribs={"layer": "0"}); b.add_line((-1.4, -.7), (1.4, -.7), dxfattribs={"layer": "0"}); b.add_line((-.8, -1.4), (.8, -1.4), dxfattribs={"layer": "0"})
b.add_attdef("EL", (2.0, .7), dxfattribs={"height": 2.5, "style": "TJH", "layer": "0"})
b = blk("SECT_MARK"); b.add_circle((0, 0), 3.2, dxfattribs={"layer": "G-SECT", "linetype": "Continuous"}); b.add_attdef("NO", (0, 0), dxfattribs={"height": 3, "style": "TJH", "layer": "G-SECT"}).set_placement((0, 0), align=TA.MIDDLE_CENTER)
b.add_solid([(3.2, -2), (3.2, 2), (6.2, 0)], dxfattribs={"layer": "G-SECT"})
def ins(n, p, k=1., layer="G-TEXT", rot=0, sp=msp, **att):
    e = sp.add_blockref(n, p, dxfattribs={"xscale": k, "yscale": k, "zscale": k, "rotation": rot, "layer": layer})
    if att: e.add_auto_attribs(att)
    for a in e.attribs: a.dxf.layer = layer
    return e

# ───────── 模型：配置平面（真實座標）─────────
def contours():
    zs = np.arange(math.ceil(TOPO[:, 2].min()*2)/2, TOPO[:, 2].max(), .5); out = []
    for z in zs:
        z = float(z); segs = []; zz = TOPO[:, 2]+np.where(abs(TOPO[:, 2]-z) < 1e-9, 1e-7, 0)
        for t in TIN.simplices:
            hit = []
            for i, j in ((0, 1), (1, 2), (2, 0)):
                a, b = sorted((int(t[i]), int(t[j])))
                if (zz[a]-z)*(zz[b]-z) < 0: u = (z-zz[a])/(zz[b]-zz[a]); hit.append((tuple(np.round(TOPO[a, :2]+u*(TOPO[b, :2]-TOPO[a, :2]), 6)), (a, b)))
            if len(hit) == 2: segs.append(hit)
        nb = {}; pt = {}
        for (p, k), (q, m) in segs: pt[k] = p; pt[m] = q; nb.setdefault(k, []).append(m); nb.setdefault(m, []).append(k)
        left = set(nb)
        while left:
            s = next((k for k in left if len(nb[k]) == 1), next(iter(left))); path = [s]; left.discard(s)
            while (n := next((m for m in nb[path[-1]] if m in left), None)) is not None: path.append(n); left.discard(n)
            if len(path) > 1: out.append((z, [tuple(map(float, pt[k])) for k in path]))
    return out


CONT = contours()
def ismaj(z): return abs(z/2.5-round(z/2.5)) < 1e-6
for z, p in CONT:
    pl(p, "C-TOPO-MAJR" if ismaj(z) else "C-TOPO", elevation=z)
    l = LineString(p)
    for x, on in ((6.6, True), (53.6, ismaj(z))):
        c = l.intersection(LineString([(x, 1.2), (x, 57.5)]))
        if not on or c.is_empty: continue
        c = c if c.geom_type == "Point" else c.geoms[0]
        if x > 50 and c.y < 9 or not SITE.buffer(-.8).contains(c): continue
        s = l.project(c); a, q = l.interpolate(max(s-1, 0)), l.interpolate(s+1); r = math.degrees(math.atan2(q.y-a.y, q.x-a.x)); r = r-180 if r > 90 else r+180 if r < -90 else r
        mt(f"{z:.1f}", (c.x, c.y), .5 if ismaj(z) else .42, "C-TOPO-TEXT", 5, r, mask=True)
pl(BND, "計畫範圍", True)
for (x, y), d, a in zip(BND, [(.8, .5), (-.8, .5), (-.8, 0), (-.6, -.8), (2.6, -.6), (.9, .3)], [7, 9, 6, 3, 1, 4]): mt(f"({x:g}, {y:g})", (x+d[0], y+d[1]), .5, "G-TEXT", a, mask=True)
pl([(PX0, PY0), (PX1, PY0), (PX1, PY1), (PX0, PY1)], "C-GRAD", True)
# 坡頂線、坡趾線：依挖填分段
runs = []; cur = []
start = next(i for i in range(len(RING)) if RING[i][2] != RING[i-1][2]); ring = RING[start:]+RING[:start]
for r in ring:
    if cur and r[2] != cur[-1][2]: runs.append(cur); cur = []
    cur.append(r)
runs.append(cur)
for r in runs: pl([q[4] for q in r], "C-GRAD")
i = 0; last = None
for (e, n, cut, d, p) in RING:       # 示坡線：從高的一側畫向低的一側，一長一短
    m = ((e[0]+n[0]*d*.6), (e[1]+n[1]*d*.6))
    if d < .25 or last and math.dist(m, last) < .85: continue
    last = m; i += 1; top, bot = (p, e) if cut else (e, p); f = 1 if i % 2 else .45
    ln(top, (top[0]+(bot[0]-top[0])*f, top[1]+(bot[1]-top[1])*f), "C-SLOP")

# 溝、集水井
POOL_O = box(OX0, OY0, OX1, OY1); OBOX = box(OX1, CY-BXW/2-BXT, BXX, CY+BXW/2+BXT)
def sq(x, y, h): return box(x-h, y-h, x+h, y+h)
NODES = [(n, r) for r in (ROUTE_W, ROUTE_E) for n in r if n[3].endswith("*")]
CBO = unary_union([sq(n[0], n[1], CBI/2+CBT) for n, _ in NODES])
def polys(g): return [g] if g.geom_type == "Polygon" else list(getattr(g, "geoms", []))
def draw_ditch(line, w, t, skip, cl=True):
    for h in (w/2+t, w/2):
        for q in polys(line.buffer(h, cap_style=2, join_style=2).difference(skip)): pl(list(q.exterior.coords)[:-1], "排水設施", True)
    if cl: pl(list(line.coords), "C-CNTR")
SK = unary_union([CBO, POOL_O])
for l in (LW, LE, LP): draw_ditch(l, DW, DT, SK)
draw_ditch(LO, OW, OT, OBOX)
for n, _ in NODES:
    for h in (CBI/2+CBT, CBI/2): pl(list(sq(n[0], n[1], h).exterior.coords)[:-1], "排水設施", True)
K2 = .2
def arrows(line, r, every):
    c = chain(r)
    for a, b, s0, s1 in zip(r, r[1:], c, c[1:]):
        if s1-s0 < 2.0: continue
        for k in range(max(1, round((s1-s0)/every))):
            u = (k+.5)/max(1, round((s1-s0)/every)); ins("FLOW_ARROW", (a[0]+u*(b[0]-a[0]), a[1]+u*(b[1]-a[1])), K2*.8, "排水設施", math.degrees(math.atan2(b[1]-a[1], b[0]-a[0])))
for l, r in ((LW, ROUTE_W), (LE, ROUTE_E), (LP, SPUR), (LO, OUT)): arrows(l, r, 7)
# 野溪（示意）
for dx in (-.5, .5): pl([(STX+dx, y) for y in (1, 14)], "C-EXST")
ins("FLOW_ARROW", (STX, 9.5), K2*.8, "C-EXST", -90)

# 池體（D-01、D-02 共用同一份幾何）
inner = pl([(IX0, IY0), (IX1, IY0), (IX1, IY1), (IX0, IY1)], "C-STRC", True); outer = pl([(OX0, OY0), (OX1, OY0), (OX1, OY1), (OX0, OY1)], "C-STRC", True)
hatch(outer, "ANSI31", .06, holes=[inner])
pl([(SX0, SY0), (SX1, SY0), (SX1, SY1), (SX0, SY1)], "C-STRC-HIDN", True)
pl([(IX0, IY0), (IX0+SUMP, IY0), (IX0+SUMP, IY0+SUMP), (IX0, IY0+SUMP)], "C-STRC-THIN", True); ln((IX0, IY0), (IX0+SUMP, IY0+SUMP), "C-STRC-THIN"); ln((IX0, IY0+SUMP), (IX0+SUMP, IY0), "C-STRC-THIN")
pl([(SX0, SY0), (IX0+SUMP+TS, SY0), (IX0+SUMP+TS, IY0+SUMP+TS), (SX0, IY0+SUMP+TS)], "C-STRC-HIDN", True)
for s in (-1, 1): ln((IX1, CY+s*WW/2), (OX1, CY+s*WW/2), "C-STRC-THIN"); ln((IX1, CY+s*OD/2), (OX1, CY+s*OD/2), "C-STRC-HIDN"); ln((36+s*DW/2, IY1), (36+s*DW/2, OY1), "C-STRC-THIN"); ln((OX0, 12.8+s*DW/2), (IX0, 12.8+s*DW/2), "C-STRC-THIN")
pl([(LADX-LADW/2, IY1-.15), (LADX+LADW/2, IY1-.15), (LADX+LADW/2, IY1), (LADX-LADW/2, IY1)], "C-RAIL", True)
rx0, ry0, rx1, ry1 = IX0-TW/2, IY0-TW/2, IX1+TW/2, IY1+TW/2
pl([(rx0, ry0), (rx1, ry0), (rx1, ry1), (rx0, ry1)], "C-RAIL", True)
POSTX = np.linspace(rx0, rx1, 11); POSTY = [ry0, 7.2, CY-WW/2-.1, CY+WW/2+.1, 12.8+.6, ry1]
for x in POSTX: circ((x, ry0), .04, "C-RAIL"); circ((x, ry1), .04, "C-RAIL")
for y in POSTY[1:-1]: circ((rx1, y), .04, "C-RAIL"); circ((rx0, y), .04, "C-RAIL")
pl([(OX1, CY-BXW/2-BXT), (BXX, CY-BXW/2-BXT), (BXX, CY+BXW/2+BXT), (OX1, CY+BXW/2+BXT)], "排水設施", True)
pl([(OX1, CY-BXW/2), (BXX-BXT, CY-BXW/2), (BXX-BXT, CY+BXW/2), (OX1, CY+BXW/2)], "排水設施", True)
# 配置圖上的池子：照水保署格式畫在「滯洪沉砂池」圖層，只在 D-01 看得到；細部在 D-02
POOL = "滯洪沉砂池"; pin = pl([(IX0, IY0), (IX1, IY0), (IX1, IY1), (IX0, IY1)], POOL, True); pl([(OX0, OY0), (OX1, OY0), (OX1, OY1), (OX0, OY1)], POOL, True); pl([(IX0, IY0), (IX0+SUMP, IY0), (IX0+SUMP, IY0+SUMP), (IX0, IY0+SUMP)], POOL, True)
hatch(pin, "CROSS", .12, layer=POOL)

# D-01 文字與尺寸
mt(f"整地平台 EL.{PZ:.2f}\n{PX1-PX0:.0f} × {PY1-PY0:.0f} m", (30, 34.6), .7, att=5, mask=True)
mt("挖方邊坡 1:1.0（垂直比水平）", (30, 43.35), .5, att=5, mask=True); mt("填方邊坡 1:1.5（垂直比水平）", (24, 20.3), .5, att=5, mask=True)
for (x, y), a, d in (((PX0, PY0), 7, (.4, .5)), ((PX1, PY0), 9, (-.4, .5)), ((PX1, PY1), 3, (-.4, -1.9)), ((PX0, PY1), 1, (.4, -1.9))): mt(f"({x:g}, {y:g})", (x+d[0], y+d[1]), .5, att=a)
dim((PX0, PY1), (PX1, PY1), (PX0, 40.9), 200); dim((PX1, PY0), (PX1, PY1), (41.0, PY0), 200, ang=90)
crestpt = max((r for r in RING if r[2] and r[1] == (0, 1) or r[2] and abs(r[1][1]-1) < 1e-9), key=lambda r: -abs(r[0][0]-26))[4]
dim(crestpt, (crestpt[0], YN(26)-DW/2-DT), (27.2, crestpt[1]), 200, ang=90, loc=(26.55, 45.75))
lead("截水溝 U 型 淨寬 40 cm、淨深 40 cm\n壁厚 12 cm（溝深隨地面加深，見 D-04）", (32, YN(32)+.32), (24, 53.6), 200)
SHORT = lambda n: n.rstrip("*")
LBL = {"分水點": (39.5, 50.6), "W2*": (11.8, 49.6), "W6*": (11.5, 15.6), "W7*": (15.5, 14.2), "西入池口": (15.5, 11), "E1*": (43.5, 53.6), "E6*": (51.2, 14.9), "E7*": (38.2, 18.9)}
for r in (ROUTE_W, ROUTE_E):
    for x, y, z, n in r:
        if n in LBL and not (n == "分水點" and r is ROUTE_E): p = LBL.pop(n); lead(f"{SHORT(n)} 溝底 EL.{z:.2f}", (x, y), p, 200)
lead(f"北入池口 溝底 EL.{ROUTE_E[-1][2]:.2f}", (36, 14.6), (38.2, 15.25), 200, h=2.2)
for x, y, z, n in ROUTE_W[1:2]+ROUTE_W[3:6]: mt(n, (x+.55, y) if n != "W1" else (x, y-.9), .42, att=4, mask=True)
for x, y, z, n in ROUTE_E[2:6]: mt(n, (x-.55, y), .42, att=6, mask=True)
mt("西側排水溝", (8.9, 34.5), .5, att=5, rot=90, mask=True); mt("東側排水溝", (51.7, 34.5), .5, att=5, rot=90, mask=True)
mt("滯洪沉砂池", (37.8, 11.6), .6, att=5, mask=True); mt(f"內淨 {IX1-IX0:.1f} × {IY1-IY0:.1f} m，見 D-02", (37.8, 8.6), .45, att=5, mask=True)
lead(f"出口消能井（暫擬）井底 EL.{BXZ:.2f}", (46.5, 8.6), (44, 3.9), 200)
lead(f"放流溝 U 型 淨寬 {OW*100:.0f} cm\n溝底 EL.{BXZ:.2f} 至 EL.{STZ:.2f}", (47.6, CY+.1), (48.0, 13.1), 200)
lead(f"放流口 溝底 EL.{STZ:.2f}", (STX, 3.0), (52.5, 3.35), 200, h=2.2)
mt("既有野溪（示意，位置與溝底高待測）", (58.75, 14), .44, att=5, rot=90, mask=True)
lead("計畫範圍", (57.75, 26.2), (55.9, 24.2), 200)
for q, x, y in (("坡頂線", 15.4, 45.55), ("坡趾線", 18.3, 18.75), ("支溝", 31.6, 17.65), ("W8", 26.6, 12.6)): mt(q, (x, y), .42, att=7, mask=True)

# ───────── D-02 專用標註（凍結在 D-01）─────────
T2, M2 = "G-TEXT-D02", "G-DIMS-D02"
dimchain([SX0, OX0, IX0, IX1, OX1, SX1], SY0, 4.3, 100, M2); dim((SX0, SY0), (SX1, SY0), (SX0, 3.5), 100, M2)
dimchain([SY0, OY0, IY0, IY1, OY1, SY1], SX0, 28.35-1.0, 100, M2, vert=True); dim((SX0, SY0), (SX0, SY1), (26.6, SY0), 100, M2, 90, loc=(26.4, 12.0))
dimchain([IX0, LADX, 36, IX1], IY1, 12.3, 100, M2); dimchain([IX0, IX0+SUMP], IY0+SUMP, 7.8, 100, M2); dim((IX0+SUMP, IY0), (IX0+SUMP, IY0+SUMP), (31.75, IY0), 100, M2, 90)
dimchain([IY0, CY-WW/2, CY+WW/2, IY1], IX1, 43.2, 100, M2, vert=True); dim((IX1, IY0), (IX1, CY), (44.1, IY0), 100, M2, 90)
dim((IX0, 12.8), (IX0, IY1), (30.6, 12.8), 100, M2, 90)
dimchain([OX1, BXX-BXT, BXX], CY+BXW/2+BXT, 12.8, 100, M2); dimchain([CY-BXW/2-BXT, CY-BXW/2], BXX, 49.0, 100, M2, vert=True); dimchain([CY+BXW/2+BXT, CY+BXW/2], BXX, 49.0, 100, M2, vert=True); dim((BXX, CY-BXW/2), (BXX, CY+BXW/2), (49.0, CY), 100, M2, 90, loc=(48.805, CY+1.05))   # 數字避開放流溝
def lv(x, y, s, sc=100, layer="G-TEXT", left=False): return ins("LEVEL_L" if left else "LEVEL", (x, y), sc/1000, layer, EL=s)
mt(f"池體 內淨 {IX1-IX0:.2f} × {IY1-IY0:.2f} m\n沉砂深 {SAND:.2f} m\n滯洪深 {DET:.2f} m\n出水高 {FREE:.2f} m", (35.6, 10.2), .25, T2, 1)
dimchain([CY-BXW/2, CY-OW/2, CY+OW/2, CY+BXW/2], BXX-BXT, 46.4, 100, M2, vert=True)   # 放流溝在消能井東牆的開口
lead(f"集水坑 {SUMP:.1f} × {SUMP:.1f} × {SUMPD:.1f} m\n坑底 EL.{ZB-SUMPD:.2f}，底版局部加深", (30.9, 6.85), (32.5, 7.2), 100, T2)
lead("爬梯（北牆）寬 0.40 m", (LADX+.1, IY1-.15), (33.7, 11.75), 100, T2)
lead(f"北入池口 寬 {DW:.2f} m\n溝底 EL.{ROUTE_E[-1][2]:.2f}、孔頂 EL.{INN_TOP:.2f}", (36.1, 14.15), (37.3, 15.75), 100, T2); lead(f"西入池口 寬 {DW:.2f} m\n溝底 EL.{ROUTE_W[-1][2]:.2f}、孔頂 EL.{INW_TOP:.2f}", (29.85, 12.85), (29.95, 15.9), 100, T2)
lead(f"排放孔口 φ{OD:.2f} m\n孔底 EL.{OZ:.2f}", (45.1, CY), (42.4, 10.9), 100, T2)
lead(f"溢洪口 寬 {WW:.2f} m\n堰頂 EL.{WZ:.2f}", (45.2, 9.1), (42.4, 8.85), 100, T2)
lead(f"出口消能井（暫擬）\n井底 EL.{BXZ:.2f}\n井頂 EL.{BXTOP:.2f}", (46.3, 11.5), (46.8, 14.9), 100, T2)
lead(f"放流溝 淨寬 {OW:.2f} m\n往東南接野溪", (48.45, 9.5), (48.6, 6.7), 100, T2)
lead(f"欄杆 高 {RAIL:.2f} m，沿牆頂一圈", (37.4, ry1), (37.75, 13.05), 100, T2); lead("底版外緣（虛線）", (38.5, SY0), (39.6, 4.75), 100, T2)
for c, d, a in (((IX0, IY0), (.12, -1.05), 1), ((IX1, IY1), (-.1, .72), 9)): mt(f"({c[0]:g}, {c[1]:g})", (c[0]+d[0], c[1]+d[1]), .25, T2, 7 if a == 1 else 9, mask=True)
tx("坡趾線", (45.0, 17.6), .25, T2); tx("東側排水溝末段", (43.2, 15.85), .25, T2, rot=-2); lead("西側排水溝末段", (28.3, 16.0), (27.4, 16.3), 100, T2)
SX = "G-SECT"
AAX = (25.1, 51.7); BBX1, BBX2, BBS = 36., 30.5, 7.5
V2 = (7., 112., 298., 178., 38.4, 10.9)             # D-02 視埠：左、下、寬、高、模型中心
def to_d02(x, y): return V2[0]+V2[2]/2+(x-V2[4])*10, V2[1]+V2[3]/2+(y-V2[5])*10
def smark(lay, p, rot, no):
    e = ins("SECT_MARK", to_d02(*p), 1, SX, rot, sp=lay, NO=no)
    for a in e.attribs: a.dxf.rotation = 0
for p in ([(AAX[0], CY), (AAX[0]+.7, CY)], [(AAX[1]-1.0, CY), (AAX[1], CY)], [(BBX1, 18.4), (BBX1, 17.75)], [(BBX1, BBS+.7), (BBX1, BBS), (BBX1-.7, BBS)], [(BBX2+.7, BBS), (BBX2, BBS), (BBX2, BBS-.35)], [(BBX2, 3.2), (BBX2, 3.9)]): pl(p, SX)

# ───────── D-03 剖面（X = 位移 + 里程，Y = 高程）─────────
AX = 100.; a_ = lambda x, z: (AX+x, z); BY0 = 200.; b_ = lambda y, z: (BY0-y, z); K1 = .1
def strc(pts, pat="ANSI31", s=.06, layer="C-STRC", ang=0): p = pl(pts, layer, True); hatch(p, pat, s, ang); return p
def rail(f, u0, u1, n, gap=None):
    for h in (RAIL, RAIL/2): ln(f(u0, ZT+h), f(u1, ZT+h), "C-RAIL")
    for u in np.linspace(u0, u1, n): ln(f(u, ZT), f(u, ZT+RAIL), "C-RAIL")
def ground(f, at, us): pl([f(u, at(u)) for u in us], "C-EXST")
def wl(f, u0, u1, z, name, u): ln(f(u0, z), f(u1, z), "C-WATR"); ins("WATER", f(u, z), K1, "G-TEXT", EL=f"{name} EL.{z:.2f}")
def sand(f, us):
    p = pl([f(us[0], ZB), f(us[1], ZB), f(us[1], ZS), f(us[0], ZS)], "C-STRC-THIN", True); hatch(p, "DOTS", .1)   # 沉砂面不是水面，不用水面線
# A-A
strc([a_(*p) for p in [(SX0, ZB-TS), (SX1, ZB-TS), (SX1, ZB), (OX1, ZB), (OX1, OZ), (IX1, OZ), (IX1, ZB), (IX0, ZB), (IX0, ZT), (OX0, ZT), (OX0, ZB), (SX0, ZB)]])
strc([a_(IX1, OZ+OD), a_(OX1, OZ+OD), a_(OX1, WZ), a_(IX1, WZ)])
strc([a_(SX0, ZB-TS-PC), a_(SX1, ZB-TS-PC), a_(SX1, ZB-TS), a_(SX0, ZB-TS)], "ANSI37", .04, "C-STRC-THIN")
zo = OUT[1][2]; bxs = BXZ-BXS
strc([a_(OX1, ZB), a_(OX1, BXZ), a_(BXX-BXT, BXZ), a_(48.2, zo), a_(48.2, zo-OT), a_(BXX, BXZ-BXS+.05), a_(BXX, bxs), a_(SX1, bxs), a_(SX1, ZB)], layer="C-STRC-THIN")
pl([a_(BXX-BXT, BXZ), a_(BXX, BXZ-.012), a_(BXX, BXTOP), a_(BXX-BXT, BXTOP)], "C-STRC-THIN", True); ln(a_(OX1, BXTOP), a_(BXX-BXT, BXTOP), "C-STRC-THIN")
ln(a_(BXX, zo+1.02), a_(48.2, zo+.98), "C-STRC-THIN")
ln(a_(IX0, ZT), a_(OX1, ZT), "C-STRC-THIN"); ln(a_(OX1, WZ), a_(OX1, ZT), "C-STRC-THIN"); ln(a_(IX1, WZ), a_(IX1, ZT), "C-STRC-THIN")
pl([a_(36-DW/2, ROUTE_E[-1][2]), a_(36+DW/2, ROUTE_E[-1][2]), a_(36+DW/2, INN_TOP), a_(36-DW/2, INN_TOP)], "C-STRC-THIN", True)
for s in (-1, 1): ln(a_(LADX+s*LADW/2, ZB+.2), a_(LADX+s*LADW/2, ZT+RAIL), "C-RAIL")
for z in np.arange(ZB+RUNG, ZT+.01, RUNG): ln(a_(LADX-LADW/2, z), a_(LADX+LADW/2, z), "C-RAIL")
rail(a_, rx0, rx1, 11); sand(a_, (IX0, IX1)); wl(a_, IX0, IX1, ZW, "滯洪滿水位", 39.0); ins("LEVEL", a_(39.0, ZS), K1, "G-TEXT", EL=f"沉砂面 EL.{ZS:.2f}")
ground(a_, lambda x: G(x, CY), np.linspace(25.6, 49.8, 40))
def achain(us, f, zfix, zbase): dimchain([f(u, 0)[0] for u in us], zfix, zbase, 100)
achain([SX0, OX0, IX0, IX1, OX1, SX1], a_, 99.5, 98.85); dim(a_(SX0, 99.5), a_(SX1, 99.5), a_(SX0, 98.2), 100)
achain([OX1, BXX-BXT, BXX], a_, BXTOP, 101.75)
Z5 = [ZB-TS-PC, ZB-TS, ZB, ZS, ZW, ZT, ZT+RAIL]
dimchain(Z5, a_(SX0, 0)[0], a_(28.3, 0)[0], 100, vert=True); dim(a_(SX0, ZB-TS-PC), a_(OX0, ZT), a_(27.5, 99), 100, ang=90)
lv(*a_(34.6, ZB), f"池底 EL.{ZB:.2f}"); lv(*a_(OX1-.1, ZT), f"池頂 EL.{ZT:.2f}")
lead(f"孔口 φ{OD:.2f} 孔底 EL.{OZ:.2f}", a_(45.15, OZ), a_(48.4, 102.0), 100); lead(f"溢洪口 堰頂 EL.{WZ:.2f}\n寬 {WW:.2f} m，中心對齊孔口", a_(45.2, WZ), a_(48.4, 103.0), 100)
lead(f"消能井底 EL.{BXZ:.2f}（暫擬）", a_(46.2, BXZ), a_(48.4, 99.2), 100)
lead("爬梯", a_(LADX+LADW/2, 101.7), a_(34.0, 101.45), 100); lead(f"北入池口（遠處）溝底 EL.{ROUTE_E[-1][2]:.2f}", a_(36, ROUTE_E[-1][2]), a_(37.0, 101.45), 100)
lead(f"欄杆 高 {RAIL:.2f} m", a_(38.0, ZT+RAIL), a_(39.0, 104.6), 100); lead("現況地盤線", a_(26.9, G(26.9, CY)), a_(26.0, 102.9), 100)
lead(f"底版厚 {TS:.2f} m", a_(31.6, 99.8), a_(32.3, 99.15), 100) ; lead(f"PC 墊層厚 {PC:.2f} m", a_(40.2, 99.55), a_(41.0, 99.15), 100)
lead(f"牆厚 {TW:.2f} m", a_(29.85, 101.2), a_(30.8, 101.45), 100)
# B-B（左北右南，往東看；y ≥ 7.5 剖在 x=36，y < 7.5 剖在 x=30.5）
zi = ROUTE_E[-1][2]; sb = ZB-SUMPD; st = IY0+SUMP+TS
strc([b_(*p) for p in [(SY1, ZB-TS), (SY1, ZB), (OY1, ZB), (OY1, zi), (IY1, zi), (IY1, ZB), (IY0+SUMP, ZB), (IY0+SUMP, sb), (IY0, sb), (IY0, ZT), (OY0, ZT), (OY0, ZB), (SY0, ZB), (SY0, sb-TS), (st, sb-TS), (st, ZB-TS)]])
strc([b_(OY1, INN_TOP), b_(OY1, ZT), b_(IY1, ZT), b_(IY1, INN_TOP)])
strc([b_(*p) for p in [(SY1, ZB-TS-PC), (SY1, ZB-TS), (st, ZB-TS), (st, sb-TS), (SY0, sb-TS), (SY0, sb-TS-PC), (st+PC, sb-TS-PC), (st+PC, ZB-TS-PC)]], "ANSI37", .04, "C-STRC-THIN")
zj = ROUTE_E[-2][2]; j0, j1 = YJ-CBI/2, YJ+CBI/2; zc = zj-CBS; zg = G(36, YJ)
strc([b_(OY1, zi), b_(j0, zj), b_(j0, zc), b_(j1, zc), b_(j1, zg), b_(j1+CBT, zg), b_(j1+CBT, zc-CBT), b_(j0-CBT, zc-CBT), b_(j0-CBT, zj-DT), b_(OY1, zi-DT)], layer="C-STRC-THIN", s=.04)
ln(b_(OY1, INN_TOP), b_(j0, zg), "C-STRC-THIN"); ln(b_(j0, zj), b_(j0, zg), "C-STRC-THIN"); ln(b_(j0, zg), b_(j1, zg), "C-STRC-THIN")
ln(b_(IY1, ZT), b_(CY+WW/2, ZT), "C-STRC-THIN"); pl([b_(CY+WW/2, ZT), b_(CY+WW/2, WZ), b_(CY-WW/2, WZ), b_(CY-WW/2, ZT)], "C-STRC-THIN"); ln(b_(CY-WW/2, ZT), b_(IY0, ZT), "C-STRC-THIN")
circ(b_(CY, OZ+OD/2), OD/2, "C-STRC-THIN"); pl([b_(CY, OZ-.35), b_(CY, ZT+.2)], "C-CNTR")
for h in (RAIL, RAIL/2): ln(b_(ry1, ZT+h), b_(ry0, ZT+h), "C-RAIL")
for y in POSTY: ln(b_(y, ZT if abs(y-CY) > WW/2 else WZ), b_(y, ZT+RAIL), "C-RAIL")
p = pl([b_(IY1, ZB), b_(IY0+SUMP, ZB), b_(IY0+SUMP, sb), b_(IY0, sb), b_(IY0, ZS), b_(IY1, ZS)], "C-STRC-THIN", True); hatch(p, "DOTS", .1)
ln(b_(IY1, ZW), b_(IY0, ZW), "C-WATR"); ins("WATER", b_(13.4, ZW), K1, "G-TEXT"); lead(f"滯洪滿水位 EL.{ZW:.2f}", b_(13.1, ZW), b_(13.6, 101.45), 100, right=True); ins("LEVEL", b_(13.6, ZS), K1, "G-TEXT", EL=f"沉砂面 EL.{ZS:.2f}")
ground(b_, lambda y: G(36, y), np.linspace(19.8, BBS, 30)); ground(b_, lambda y: G(30.5, y), np.linspace(BBS, 3.0, 15))
toe = next(r for r in RING if r[0] == (36., PY0))[4]; pl([b_(toe[1], G(*toe)), b_(19.8, PZ-(PY0-19.8)/FILL)], "C-GRAD")
achain([SY1, OY1, IY1, IY0, OY0, SY0], b_, 99.0, 98.45); dim(b_(SY1, 99.0), b_(SY0, 99.0), b_(SY1, 97.8), 100)
dim(b_(CY+WW/2, WZ), b_(CY-WW/2, WZ), b_(CY, 101.85), 100); dim(b_(IY0+SUMP, sb), b_(IY0, sb), b_(6.5, 101.55), 100)   # 放在地盤線上方：虛線剛好露在數字左邊會看成負號

XR = b_(3.9, 0)[0]
dimchain([sb-TS-PC, sb-TS, sb, ZB, ZS, ZW, ZT, ZT+RAIL], b_(SY0, 0)[0], XR, 100, vert=True); dim(b_(SY0, sb-TS-PC), b_(OY0, ZT), (XR+.8, 99), 100, ang=90)
lv(*b_(OY1-.1, ZT), f"池頂 EL.{ZT:.2f}", left=True); lv(*b_(13.3, ZB), f"池底 EL.{ZB:.2f}")
lead(f"孔口 φ{OD:.2f}\n孔底 EL.{OZ:.2f}", b_(CY-.12, OZ+.03), b_(9.45, 101.5), 100); lead(f"溢洪口 堰頂 EL.{WZ:.2f}", b_(8.9, WZ), b_(8.4, 104.5), 100)
lead(f"集水坑底 EL.{sb:.2f}", b_(6.5, sb), b_(8.1, 99.25), 100, right=False) ; lead(f"北入池口 溝底 EL.{zi:.2f}", b_(14.15, zi), b_(15.4, 100.55), 100)
lead(f"E7 集水井（暫擬）\n井底 EL.{zc:.2f}", b_(YJ, zc), b_(17.7, 101.45), 100); lead("現況地盤線", b_(18.6, G(36, 18.6)), b_(19.2, 102.2), 100)
lead("填方坡面 1:1.5", b_(18.9, PZ-(PY0-18.9)/FILL), b_(18.3, 104.8), 100); lead(f"欄杆 高 {RAIL:.2f} m", b_(13.2, ZT+RAIL), b_(13.4, 104.5), 100, right=False)

# ───────── D-04 縱斷面：X = 位移 + 里程，Y = 基準 + (高程−底) × 放大 ─────────
def profile(r, l, x0, y0, zlo, zhi, ve, sc, top_min):
    """回傳視埠範圍。資料列由上往下：地面高、設計溝底、溝深、坡度、樁號"""
    k = sc/1000; c = chain(r); L = c[-1]; X = lambda s: x0+s; Y = lambda z: y0+(z-zlo)*ve; h = 2.0*k; rows_ = [("地面高", 9.2), ("設計溝底", 9.2), ("溝深", 8), ("坡度", 8.5), ("樁號", 11)]; hx = x0-24*k
    top = lambda s, g: max(g, bed_at(r, s)+top_min, INN_TOP if r is ROUTE_E and s >= c[-2]-1e-6 else 0)
    gs = [(s, G(*l.interpolate(s).coords[0])) for s in np.unique(np.r_[np.arange(0, L, 1.), c])]
    pl([(X(s), Y(g)) for s, g in gs], "C-EXST"); pl([(X(s), Y(p[2])) for s, p in zip(c, r)], "C-PROF")
    pl([(X(s), Y(top(s, g))) for s, g in gs], "C-DRAN")
    for z in np.arange(math.ceil(zlo), zhi+.01, 1 if zhi-zlo < 4 else 2): ln((x0-1.5*k, Y(z)), (X(L), Y(z)), "G-HATC"); tx(f"{z:.0f}", (x0-2.2*k, Y(z)), h, al=TA.MIDDLE_RIGHT)
    y = y0-2*k; ln((hx, y), (X(L)+3*k, y), "G-TABL")
    mk = {}
    for name, hh in rows_:
        mk[name] = y-hh*k/2; tx(name, (hx+1*k, y-hh*k/2), 2.4*k, al=TA.MIDDLE_LEFT); y -= hh*k; ln((hx, y), (X(L)+3*k, y), "G-TABL")
    prev = -9
    for i, (s, p) in enumerate(zip(c, r)):
        g = G(p[0], p[1]); ln((X(s), y0-2*k), (X(s), Y(max(g, p[2]))), "C-CNTR")
        for name, t in (("地面高", f"{g:.2f}"), ("設計溝底", f"{p[2]:.2f}"), ("溝深", f"{top(s, g)-p[2]:.2f}"), ("樁號", f"{int(s//1000)}+{s%1000:05.1f}")):
            tx(t, (X(s), mk[name]), h, al=TA.MIDDLE_CENTER, rot=90)
        up = Y(max(g, p[2]+top_min))+1.2*k
        mt(SHORT(p[3]), (X(s), up), 2.2*k, att=4, rot=90, mask=True)
        if i: tx(f"{(r[i-1][2]-p[2])/(s-c[i-1])*100:.1f}%", ((X(s)+X(c[i-1]))/2, mk["坡度"]), h, al=TA.MIDDLE_CENTER, rot=90)
    return hx, y, X(L)+4*k
XW, XE, XO = 230., 340., 430.
PW = profile(ROUTE_W, LW, XW, 100., 102., 110., 2, 300, DH); PE = profile(ROUTE_E, LE, XE, 50., 102., 110., 2, 300, DH); PO = profile(OUT, LO, XO, 100., 98.6, 101.4, 2, 200, OH)
for x0, y0, l, wid_ in ((XW, 100., LW, 13), (XE, 50., LE, 17.5)):
    ln((x0+l.length-wid_, y0+2*(ZW-102)), (x0+l.length, y0+2*(ZW-102)), "C-WATR"); mt(f"滯洪滿水位 EL.{ZW:.2f}", (x0+l.length-wid_-.4, y0+2*(ZW-102)), .66, att=6, mask=True)
# 典型斷面 1:20
def usec(x, y, w, h, t, ht=None):
    o = w/2+t; strc([(x-o, y-t), (x+o, y-t), (x+o, y+h), (x+w/2, y+h), (x+w/2, y), (x-w/2, y), (x-w/2, y+h), (x-o, y+h)], s=.012)
    dimchain([x-o, x-w/2, x+w/2, x+o], y-t, y-t-.13, 20); dimchain([y-t, y, y+h], x-o, x-o-.22, 20, vert=True)
usec(300, 61.3, DW, DH, DT); usec(300, 60, OW, OH, OT)

# ───────── 配置 ─────────
FX0, FY0, FX1, FY1, CX = 4., 4., 416., 293., 309.
b = blk("TITLE_BLOCK"); W = FX1-CX; H = 50.
for y in (0, 8, 16, 24, 32, 42, 50): b.add_line((0, y), (W, y), dxfattribs={"layer": "0"})
for x, y0, y1 in ((18, 8, 42), (53.5, 8, 32), (71.5, 8, 32)): b.add_line((x, y0), (x, y1), dxfattribs={"layer": "0"})
for s, x, y in (("圖名", 2, 37), ("圖號", 2, 28), ("比例", 55.5, 28), ("單位", 2, 20), ("日期", 55.5, 20), ("設計", 2, 12), ("審核", 55.5, 12)): b.add_text(s, height=2.5, dxfattribs={"layer": "0", "style": "TJH"}).set_placement((x, y), align=TA.MIDDLE_LEFT)
b.add_text("初稿，未經技師或建築師審核", height=3.5, dxfattribs={"layer": "0", "style": "TJH"}).set_placement((2, 4), align=TA.MIDDLE_LEFT)
b.add_text("版次", height=2.5, dxfattribs={"layer": "0", "style": "TJH"}).set_placement((84, 4), align=TA.MIDDLE_LEFT)
def att(tag, x, y, h):
    a = b.add_attdef(tag, (x, y), dxfattribs={"height": h, "style": "TJH", "layer": "0"}); a.set_placement((x, y), align=TA.MIDDLE_LEFT)
for t, x, y, h in (("PROJECT", 2, 46, 3), ("TITLE", 20, 37, 4), ("NO", 20, 28, 3.5), ("SCALE", 73.5, 28, 2.5), ("UNIT", 20, 20, 2.5), ("DATE", 73.5, 20, 2.5), ("DESIGN", 20, 12, 2.5), ("CHECK", 73.5, 12, 2.5), ("REV", 95, 4, 2.5)): att(t, x, y, h)


def wrap(s, n):
    """依紙面字寬斷行；英數字不拆開"""
    out, cur = [], ""; toks = []; w = ""
    for c in s:
        if ord(c) < 256 and c != " ": w += c; continue
        if w: toks.append(w); w = ""
        toks.append(c)
    if w: toks.append(w)
    for t in toks:
        if wid(cur+t) > n and t not in "，。；、）": out.append(cur); cur = "   " + t.lstrip()
        else: cur += t
    return out+[cur]
def note(lay, title, items, x, y, w, h=2.3, ls=1.0):
    """回傳寫完後的 y"""
    tx(title, (x, y-3), 3, al=TA.LEFT, sp=lay); L = [q for i in items for q in wrap(i, w/h)]
    mt("\n".join(L), (x, y-5.2), h, sp=lay, ls=ls); return y-5.2-len(L)*h*1.67*ls-1.5
def table(lay, x, y, cols, rows_, h=2.2, rh=4.3):
    for i, r in enumerate(rows_):
        xx = x
        for w, c in zip(cols, r): tx(str(c), (xx+w/2, y-(i+.5)*rh), h, al=TA.MIDDLE_CENTER, sp=lay); xx += w
    for i in range(len(rows_)+1): ln((x, y-i*rh), (x+sum(cols), y-i*rh), "G-TABL", lay)
    xx = x
    for w in (0, *cols): xx += w; ln((xx, y), (xx, y-len(rows_)*rh), "G-TABL", lay)
    return y-len(rows_)*rh
def sheet(no, title, scale):
    lay = doc.layouts.new(f"{no} {title}"); lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm"); lay.dxf.plot_configuration_file = "DWG To PDF.pc3"; lay.dxf.paper_size = "ISO_full_bleed_A3_(420.00_x_297.00_MM)"; lay.dxf.current_style_sheet = "acad.ctb" if no == "D-01" else "monochrome.ctb"   # 配置圖照規定用色，出彩色
    pl([(FX0, FY0), (FX1, FY0), (FX1, FY1), (FX0, FY1)], "G-FRAM", True, lay); ln((CX, FY0), (CX, FY1), "G-FRAM", lay)
    ins("TITLE_BLOCK", (CX, FY0), 1, "G-FRAM", sp=lay, PROJECT="山坡地小型開發：滯洪沉砂池與排水配置", TITLE=title, NO=no, SCALE=scale, UNIT="m（另註者除外）", DATE=DATE, DESIGN="", CHECK="", REV="0")
    return lay
def vp(lay, x, y, w, h, sc, cx, cy, freeze=()):
    v = lay.add_viewport(center=(x+w/2, y+h/2), size=(w, h), view_center_point=(cx, cy), view_height=h*sc/1000, dxfattribs={"layer": "G-VPRT"}); v.frozen_layers = list(freeze); v.dxf.flags |= 16384; v.dxf.status = 2; return v
def vtitle(lay, s, sc, x, y): tx(s, (x, y), 5, sp=lay); tx(sc, (x+wid(s)*5+4, y), 3, sp=lay); ln((x, y-1.6), (x+wid(s)*5+4+wid(sc)*3, y-1.6), "G-FRAM", lay)

COLX, COLW = CX+3, FX1-CX-6
gap = VREQ-VDET
collect = SITE.intersection(Polygon([(10.1, 17.5), (28.5, 17.2), (48.3, 16.4), (50.4, 18.6), (50.4, 60), (10.1, 60)])).area; pool_a = POOL_O.area; miss = SITE.area-collect-pool_a
DEC = [
    f"1. 滯洪體積不足：{IX1-IX0:.2f} × {IY1-IY0:.2f} × {DET:.2f} = {VDET:.1f} m3，需要 {VREQ:.0f} m3，少 {gap:.1f} m3。同一池面積，滯洪深要 {DNEED:.2f} m 才夠。加深、加大或重算需要量，請決定。",
    f"2. 孔口太大：φ{OD:.2f} 在滿水位時出流 {QFULL:.3f} cms（C={CO:.2f}），大於開發前 {Q10} cms，也大於開發後洪峰 {Q25} cms，池子削不到需要的流量。滿水位時不超過 {Q10} cms，孔徑約要 {math.floor(DMAX*100)/100:.2f} m 以下。",
    f"3. 孔底和沉砂面同高（EL.{OZ:.2f}）：淤滿時孔口容易堵。攔污設施、清淤方式和機具進出路線未指定。",
    f"4. 北入池口溝底 EL.{zi:.2f}，低於滿水位 {ZW-zi:.2f} m，末段溝會回水（水面仍在溝內）。要不要抬高，請決定。",
    f"5. 野溪：測點內插在 (60, 10) 的地面是 EL.{G(60, 10):.2f}，看不出溝底 EL.{STZ:.1f} 的溪溝；放流溝因此往東南接到地面較低的 (60, 3)。溪的位置、溝底高和洪水位要現場測。外水位高於孔底 EL.{OZ:.2f} 時，孔口就不是自由出流。",
    f"6. 放流溝末 {LOUTSIDE:.1f} m 在基地界外，要取得同意；放流口防沖刷的形式和尺寸未指定。",
    f"7. 平台只給單一高程，沒給排水坡向。南側坡頂要不要加截水和跌水，請決定；目前平台水沿填方坡面流到坡趾溝。",
    f"8. 這套圖沒有集水分區圖。截水溝和側溝範圍外約 {miss:.0f} m2（基地 {SITE.area:.0f} m2）的地面水不進池，洪峰和放流量有沒有算到，請確認。",
    "9. 座標：現在是假設座標。水土保持計畫核定時要交 TWD97 坐標的 CAD 或 DXF 檔，要補控制點才能轉。計畫範圍暫用基地界線，有沒有包含界外的放流溝，請決定。",
    "10. 邊坡植生、擋土設施、土方暫置區和施工中的臨時防災設施沒有指定，圖上沒畫。",
    "11. 圖名照交辦的寫，不是水土保持計畫格式的統一圖名；格式也要求設計圖的比例不小於 1/200，排水溝縱斷面現在是 1:300。送水土保持計畫前要改。"]
FZ1 = ["G-TEXT-D02", "G-DIMS-D02", "G-SECT", "C-STRC", "C-STRC-HIDN", "C-STRC-THIN", "C-RAIL", "G-HATC"]; FZ2 = ["G-TEXT", "G-DIMS", "C-TOPO", "C-TOPO-MAJR", "C-TOPO-TEXT", POOL]
# D-01
L1 = sheet("D-01", "排水與水土保持設施配置平面圖", "1:200"); vp(L1, FX0, FY0, CX-FX0, FY1-FY0, 200, 30.9, 29.5, FZ1)
ins("NORTH", (CX+94, 278), .75, "G-TEXT", sp=L1)
tx("圖例", (COLX, 287), 3, sp=L1)
LG = [("C-TOPO-MAJR", "計曲線（間距 2.5 m）"), ("C-TOPO", "等高線（間距 0.5 m）"), ("計畫範圍", "計畫範圍（暫用基地界線）"), ("C-GRAD", "平台邊、坡頂線、坡趾線"), ("slope", "示坡線（由高往低）"), ("ditch", "排水設施：U 型溝、中心線、流向"), ("cb", "排水設施：集水井（暫擬）"), ("pool", "滯洪沉砂池（細部見 D-02）"), ("C-EXST", "既有野溪（示意）")]
for i, (l, s) in enumerate(LG):
    y = 282.5-i*4.6; x0, x1 = COLX, COLX+16
    if l == "slope":
        ln((x0, y+1.4), (x1, y+1.4), "C-GRAD", L1); [ln((x0+2*j, y+1.4), (x0+2*j, y-(1.6 if j % 2 else -.1)), "C-SLOP", L1) for j in range(9)]
    elif l == "ditch":
        [ln((x0, y+d), (x1, y+d), "排水設施", L1) for d in (-1.6, -1, 1, 1.6)]; ln((x0, y), (x1, y), "C-CNTR", L1); ins("FLOW_ARROW", (x0+8, y), .8, "排水設施", sp=L1)
    elif l == "cb": [pl([(x0+8-h, y-h), (x0+8+h, y-h), (x0+8+h, y+h), (x0+8-h, y+h)], "排水設施", True, L1) for h in (1.1, 1.8)]
    elif l == "pool": q = pl([(x0+2, y-1.7), (x1-2, y-1.7), (x1-2, y+1.7), (x0+2, y+1.7)], POOL, True, L1); hatch(q, "CROSS", .5, layer=POOL, sp=L1)
    else: ln((x0, y), (x1, y), l, L1)
    tx(s, (x1+3, y), 2.3, al=TA.MIDDLE_LEFT, sp=L1)
tx("溝段一覽（溝底高見 D-04 縱斷面）", (COLX, 232), 3, sp=L1)
def seg(r, i, j):
    c = chain(r); return f"{c[j]-c[i]:.1f}", f"{r[i][2]:.2f}", f"{r[j][2]:.2f}", (f"{min((r[k][2]-r[k+1][2])/(c[k+1]-c[k])*100 for k in range(i, j)):.1f}", f"{max((r[k][2]-r[k+1][2])/(c[k+1]-c[k])*100 for k in range(i, j)):.1f}")
rows1 = [("溝段", "長 m", "起點底高", "終點底高", "坡度 %")]
for n, r, i, j in (("截水溝 往西", ROUTE_W, 0, 2), ("西側溝 W2～W6", ROUTE_W, 2, 6), ("坡趾溝 W6～W7", ROUTE_W, 6, 7), ("W7～西入池口", ROUTE_W, 7, 9), ("截水溝 往東", ROUTE_E, 0, 1), ("東側溝 E1～E6", ROUTE_E, 1, 6), ("坡趾溝 E6～E7", ROUTE_E, 6, 7), ("E7～北入池口", ROUTE_E, 7, 8), ("支溝～E7", SPUR, 0, 1), ("放流溝", OUT, 0, 2)):
    L, a, c, s = seg(r, i, j); rows1.append((n, L, a, c, s[0] if s[0] == s[1] else f"{s[0]}～{s[1]}"))
ye = table(L1, COLX, 230, (32, 13, 18, 18, 20), rows1, 2.2, 4.2)
ye = note(L1, "待設計者決定（圖照需求文件畫，沒有自行改掉）", DEC, COLX, ye-3, COLW, 2.1, .93)
print("D-01 右欄剩", round(ye-54, 1), "mm")
ye = note(L1, "說明", [f"座標為假設座標系，單位 m；{len(TOPO)} 個測點，以三角網線性內插。集水井、消能井、坡趾溝位置為製圖暫擬。"], COLX, ye, COLW, 2.1, .93); print("說明後", round(ye-54, 1))
# D-02
L2 = sheet("D-02", "滯洪沉砂池平面圖", "1:100"); vp(L2, *V2[:4], 100, *V2[4:], FZ2)
for q, rot, no in (((AAX[0]-.3, CY), 90, "A"), ((AAX[1]+.3, CY), 90, "A"), ((BBX1, 18.7), 0, "B"), ((BBX2, 2.9), 0, "B")): smark(L2, q, rot, no)
ins("LEVEL", to_d02(32.4, 10.6), sp=L2, EL=f"池底 EL.{ZB:.2f}"); ins("LEVEL", to_d02(32.4, 9.4), sp=L2, EL=f"池頂 EL.{ZT:.2f}")
vtitle(L2, "滯洪沉砂池平面圖", "S = 1:100", 120, 104)
ins("NORTH", (CX+94, 275), .75, "G-TEXT", sp=L2)
y = note(L2, "說明", ["1. 尺寸單位 m。平面座標與 D-01 相同；內牆角 (30, 6)、(45, 14) 放樣。", "2. 鋼筋混凝土池體。配筋、抗浮、牆身結構和基礎承載不在這套圖內，由技師計算。", "3. 集水坑處底版局部加深，維持底版厚 0.40 m。", f"4. 爬梯在北牆，踏步間距 {RUNG:.2f} m、寬 {LADW:.2f} m；欄杆在爬梯處要留可關閉的開口。位置與細部為製圖暫擬。", "5. 入池口位置為製圖決定；兩處都離孔口 9 m 以上，避免短流。", "6. A-A、B-B 剖面見 D-03；B-B 在 y = 7.5 轉折。"], COLX, 262, COLW)
y = note(L2, "待設計者決定", [DEC[0], DEC[1], DEC[2], DEC[3], "其他項目見 D-01。"], COLX, y-3, COLW); print("D-02 右欄剩", round(y-54, 1))
tx("池體尺寸與高程", (14, 90), 3, sp=L2)
table(L2, 14, 87, (34, 30, 40, 38), [("項目", "尺寸 m", "高程 EL.", "備註"), ("池底", f"{IX1-IX0:.2f} × {IY1-IY0:.2f}", f"{ZB:.2f}", "內淨"), ("沉砂面", f"深 {SAND:.2f}", f"{ZS:.2f}", "同孔底"), ("滯洪滿水位", f"深 {DET:.2f}", f"{ZW:.2f}", "同堰頂"), ("池頂", f"出水高 {FREE:.2f}", f"{ZT:.2f}", f"欄杆頂 {ZT+RAIL:.2f}"),
      ("牆", f"厚 {TW:.2f}", "", ""), ("底版", f"厚 {TS:.2f}", f"{ZB-TS:.2f}（底面）", f"外伸 {TOE:.2f}"), ("PC 墊層", f"厚 {PC:.2f}", f"{ZB-TS-PC:.2f}（底面）", ""), ("集水坑", f"{SUMP:.1f} × {SUMP:.1f} × {SUMPD:.1f}", f"{sb:.2f}（坑底）", "西南角"), ("排放孔口", f"φ{OD:.2f}", f"{OZ:.2f}（孔底）", "東牆中央"), ("溢洪口", f"寬 {WW:.2f}", f"{WZ:.2f}（堰頂）", "中心對齊孔口")], 2.4, 6)
tx("體積與出流檢核", (162, 90), 3, sp=L2)
CALC = [("項目", "算式", "結果", "需要／比較", "判定"), ("滯洪體積", f"{IX1-IX0:.2f} × {IY1-IY0:.2f} × {DET:.2f} = {VDET:.1f}", f"{VDET:.1f} m3", f"{VREQ:.0f} m3", f"不足 {gap:.1f}"), ("沉砂體積", f"{IX1-IX0:.2f} × {IY1-IY0:.2f} × {SAND:.2f} = {VSAND:.1f}", f"{VSAND:.1f} m3", f"{SREQ:.0f} m3", "足夠"),
        ("孔口滿水位出流", f"C·A·√(2g·{ZW-OZ-OD/2:.2f})", f"{QFULL:.3f} cms", f"{Q10} cms", "超過"), (f"出流達 {Q10} cms", "反算水位", f"EL.{WL10:.2f}", f"堰頂 EL.{WZ:.2f}", "太早超過"), ("溢洪堰上水深", f"({Q25}/({CWEIR:.2f}·{WW:.2f})) 的 2/3 次方", f"{HW:.2f} m", f"出水高 {FREE:.2f} m", f"剩 {ZT-WLW:.2f} m")]
table(L2, 162, 87, (29, 46, 20, 27, 20), CALC, 2.0, 6)
mt(f"孔口係數 C = {CO:.2f}、堰係數 {CWEIR:.2f} 為製圖假設；溢洪檢核假設孔口全堵、\n洪峰 {Q25} cms 全由溢洪口排出。放流量標準只用需求給的開發前 10 年洪峰。", (165, 47), 2.3, sp=L2)
# D-03
L3 = sheet("D-03", "A-A、B-B 剖面圖", "1:100"); vp(L3, FX0+5, 198, 298, 84, 100, 138.9, 101.6); vtitle(L3, "A-A 剖面圖（東西向，往北看）", "S = 1:100", 85, 188)
vp(L3, FX0+5, 72, 192, 88, 100, 188.4, 101.35); vtitle(L3, "B-B 剖面圖（南北向，往東看）", "S = 1:100", 40, 60)
mt("剖面說明\n1. A-A 剖在 y = 10，通過孔口與\n    溢洪口中心。\n2. B-B 轉折剖：y > 7.5 剖在 x = 36\n    （北入池口），y < 7.5 剖在 x = 30.5\n    （集水坑），現況地盤線在轉折處\n    有一個小落差。\n3. 現況地盤線由測點三角網內插。\n4. 池周回填後的地面高未指定，\n    圖上只畫現況。\n5. 東側和南側牆頂高出現況地面約\n    " + f"{ZT-G(45.3, 10):.1f}～{ZT-G(45.3, 5.7):.1f} m。\n6. 西入池口不在剖面線上，\n    見 D-02、D-04。\n7. 尺寸單位 m。", (206, 158), 2.5, sp=L3)
y = note(L3, "水位與出流", [f"沉砂面 EL.{ZS:.2f}；滯洪滿水位 EL.{ZW:.2f}（同堰頂）。", f"孔口全堵、洪峰 {Q25} cms 全走溢洪口時，堰上水深 {HW:.2f} m，水面 EL.{WLW:.2f}，離池頂 {ZT-WLW:.2f} m。", f"消能井底 EL.{BXZ:.2f} 比孔底低 {OZ-BXZ:.2f} m，讓孔口自由出流；前提是野溪水位不頂托。"], COLX, 288, COLW)
y = note(L3, "待設計者決定", [DEC[0], DEC[1], DEC[2], DEC[3], DEC[4], "其他項目見 D-01。"], COLX, y-2, COLW)
y = note(L3, "施工提醒", ["池體開挖深度在北側約 " + f"{G(37, 14.6)-(ZB-TS-PC):.1f} m，離填方坡趾只有 {toe[1]-SY1:.1f} m：先做池、回填後再填坡，或另做擋土，由技師決定。"], COLX, y-2, COLW); print("D-03 右欄剩", round(y-54, 1))
# D-04
L4 = sheet("D-04", "排水溝縱斷面及標準斷面圖", "如圖示")
def vfit(lay, x, ytop, p, ztop, sc, x1=None): k = sc/1000; x0 = p[0]-1*k; X1 = x1 or p[2]; w = (X1-x0)/k; yb = p[1]-1*k; h = (ztop-yb)/k; vp(lay, x, ytop-h, w, h, sc, (x0+X1)/2, (ztop+yb)/2); return ytop-h, w
yb, _ = vfit(L4, 6, 291, PW, 100+2*8+5.0, 300); vtitle(L4, "西路縱斷面（截水溝往西～西入池口）", "S 橫 = 1:300、縱 = 1:150", 40, yb-5.5)
yb2, _ = vfit(L4, 6, yb-8.5, PE, 50+2*8+5.0, 300); vtitle(L4, "東路縱斷面（截水溝往東～北入池口）", "S 橫 = 1:300、縱 = 1:150", 10, yb2-5.5)
print("西路底", yb, "東路底", yb2)
yb3, w3 = vfit(L4, CX+2, 291, PO, 109.2, 200); vtitle(L4, "放流溝縱斷面", "S 橫 = 1:200、縱 = 1:100", CX+5, yb3-6); print("放流底", yb3, w3)
vp(L4, 238, 46, 68, 110, 20, 299.89, 60.72)
tx("截水溝、排水溝  S = 1:20", (246, 106.5), 2.5, sp=L4); tx("放流溝  S = 1:20", (252, 40.5), 2.5, sp=L4); tx("（淨深、壁厚暫擬）", (250, 36.5), 2.5, sp=L4)
YH, VH = manning(Q25, DW, .0069), manning(Q25, DW, max((a[2]-b[2])/math.dist(a[:2], b[:2]) for r in (ROUTE_W, ROUTE_E) for a, b in zip(r, r[1:])))
YO = manning(Q25, OW, (BXZ-STZ)/LO.length)
mt(f"溝頂齊地面；地面較高的地方溝牆加高，淨深不小於標準斷面。\n水深用全部洪峰 {Q25} cms 走單側的保守算法（n = {MAN}）：最緩段 0.7%：水深 {YH[0]:.2f} m、流速 {YH[1]:.1f} m/s；\n最陡段：水深 {VH[0]:.2f} m、流速 {VH[1]:.1f} m/s；放流溝：水深 {YO[0]:.2f} m、流速 {YO[1]:.1f} m/s。", (10, yb2-10.5), 2.3, sp=L4)
y = note(L4, "說明", ["1. 本張是補充圖，需求沒有列；用來交代每段溝的底高和坡度。", "2. 圖線：虛線＝現況地面，粗線＝設計溝底，細線＝溝頂。縱向放大 2 倍。", f"3. 截水溝外緣到坡頂淨距 {CLRN[0]:.2f}～{CLRN[1]:.2f} m。", f"4. 分水點放在 x = {XS:.0f}：北側地面在 x = 20 附近最低、往東升高，溝要逆著地面往東流，所以 E1 和 W2 溝深約 {G(50.4, YN(50.4))-109.37:.2f}、{G(10.1, YN(10.1))-108.8:.2f} m，比 0.40 m 深。", "5. 溝底高指溝的流水面；集水井內淨 0.80 × 0.80 m，井底另低 0.30 m 沉泥。", "6. W8 到西入池口、E7 到北入池口的溝頂高出現況地面，兩側要回填。", "7. 支溝由 x = 29.7 往東流入 E7，底高 " + f"{SPUR[0][2]:.2f}～{SPUR[1][2]:.2f}。"], COLX, yb3-14, COLW)
y = note(L4, "待設計者決定", [f"1. 側溝陡、流速到 {VH[1]:.1f} m/s：要不要階梯溝、跌水或加糙，請決定。", f"2. 放流口流速約 {YO[1]:.1f} m/s，防沖刷形式和尺寸未指定。", "3. 兩側的流量分配沒有資料，請依集水分區確認。", DEC[4][0:0]+"其他項目見 D-01。"], COLX, y-2, COLW); print("D-04 右欄剩", round(y-54, 1))

# ───────── D-05 入流工、出流工（X = 位移 + 沿水流的距離，Y = 高程）─────────
def snap(f, u, z0, z1, k):
    """折斷線：後面還有，沒有畫。"""
    m = (z0+z1)/2; pl([f(u, z0-2*k), f(u, m-1.5*k), f(u-1.5*k, m-.5*k), f(u+1.5*k, m+.5*k), f(u, m+1.5*k), f(u, z1+2*k)], "C-STRC-THIN")
def inlet(x0, n, end, uo, g, otop, name):
    """入流工縱剖面：集水井 → 短溝 → 池牆開孔 → 池內。u 從集水井外壁量起。"""
    f = lambda u, z: (x0+u, z); k = .05; uc = CBT+CBI/2; ui = uo+TW; o = ui+2.2; e = CBT+CBI; w = e+CBT; zc = n[2]-CBS
    bed = lambda u: float(np.interp(u, (uc, ui), (n[2], end[2]))); top = lambda u: max(g(u), bed(u)+DH, otop)
    strc([f(*p) for p in [(uo-TOE, ZB-TS), (o, ZB-TS), (o, ZB), (ui, ZB), (ui, end[2]), (uo, bed(uo)), (uo, ZB), (uo-TOE, ZB)]], s=.03); strc([f(*p) for p in [(uo, otop), (uo, ZT), (ui, ZT), (ui, otop)]], s=.03)
    strc([f(*p) for p in [(uo-TOE, ZB-TS-PC), (o, ZB-TS-PC), (o, ZB-TS), (uo-TOE, ZB-TS)]], "ANSI37", .02, "C-STRC-THIN")
    strc([f(*p) for p in [(0, top(0)), (0, zc-CBT), (w, zc-CBT), (w, bed(w)-DT), (uo, bed(uo)-DT), (uo, bed(uo)), (e, bed(e)), (e, zc), (CBT, zc), (CBT, top(0))]], layer="C-STRC-THIN", s=.03)
    pl([f(u, top(u)) for u in np.linspace(CBT, uo, 12)], "C-STRC-THIN"); ln(f(e, bed(e)), f(e, top(e)), "C-STRC-THIN"); pl([f(u, g(u)) for u in np.linspace(-.9, uo, 18)], "C-EXST")
    q = pl([f(ui, ZB), f(o, ZB), f(o, ZS), f(ui, ZS)], "C-STRC-THIN", True); hatch(q, "DOTS", .05); snap(f, o, ZB-TS-PC, ZT-.2, k)
    y, v = manning(Q25, DW, (bed(uc)-bed(ui))/(ui-uc)); back = ZW > bed(ui)
    ln(f(CBT if back else ui, ZW), f(o, ZW), "C-WATR"); ins("WATER", f(ui+.25, ZW), k, "G-TEXT", EL=f"滯洪滿水位 EL.{ZW:.2f}")
    if not back: ln(f(e, bed(e)+y), f(ui, bed(ui)+y), "C-WATR")
    ins("LEVEL", f(ui+.35, ZS), k, "G-TEXT", EL=f"沉砂面 EL.{ZS:.2f}"); ins("LEVEL_L", f(uo+TW/2, ZT), k, "G-TEXT", EL=f"池頂 EL.{ZT:.2f}")
    dimchain([ZB-TS-PC, ZB-TS, ZB, ZS, end[2], otop, ZT], f(o, 0)[0], f(o+.35, 0)[0], 50, vert=True); dimchain([f(u, 0)[0] for u in (0, CBT, e, w, uo)], zc-CBT, zc-CBT-.25, 50)
    lead(f"{name} 寬 {DW:.2f} m\n溝底 EL.{end[2]:.2f}\n孔頂 EL.{otop:.2f}", f(uo+TW/2, bed(uo+TW/2)), f(ui+.4, ZT+.72), 50); lead(f"{SHORT(n[3])} 集水井（暫擬）\n井底 EL.{zc:.2f}", f(uc, zc), f(.12, ZT+.72), 50, right=True); lead("現況地盤線", f(-.6, g(-.6)), f(-1.35, g(-.6)+.42), 50, right=True)
    ins("FLOW_ARROW", f((w+uo)/2, bed((w+uo)/2)+.05), k*.8, "排水設施", math.degrees(math.atan((bed(uo)-bed(w))/(uo-w))))
    return x0-1.55, x0+o+.8, y, v
WI = inlet(500., ROUTE_W[-2], ROUTE_W[-1], OX0-(28.5-CBI/2-CBT), lambda u: G(28.5-CBI/2-CBT+u, 12.8), INW_TOP, "西入池口"); NI = inlet(515., ROUTE_E[-2], ROUTE_E[-1], YJ+CBI/2+CBT-OY1, lambda u: G(36, YJ+CBI/2+CBT-u), INN_TOP, "北入池口")
# 出流工：池牆 → 消能井 → 沿放流溝展開到野溪
f6 = lambda x, z: (530.+x-44.0, z); g6 = lambda s, z: f6(BXX-BXT+s, z); cO = chain(OUT); LB = LO.project(XB); gO = lambda s: G(*LO.interpolate(s).coords[0]); bO = lambda s: bed_at(OUT, s); tO = lambda s: max(gO(s), bO(s)+OH)
strc([f6(*p) for p in [(44., ZB-TS), (SX1, ZB-TS), (SX1, ZB), (OX1, ZB), (OX1, OZ), (IX1, OZ), (IX1, ZB), (44., ZB)]]); strc([f6(*p) for p in [(IX1, OZ+OD), (OX1, OZ+OD), (OX1, WZ), (IX1, WZ)]]); strc([f6(*p) for p in [(44., ZB-TS-PC), (SX1, ZB-TS-PC), (SX1, ZB-TS), (44., ZB-TS)]], "ANSI37", .04, "C-STRC-THIN")
strc([f6(OX1, ZB), f6(OX1, BXZ), g6(0, BXZ), g6(cO[1], bO(cO[1])), g6(cO[2], STZ), g6(cO[2], STZ-OT), g6(cO[1], bO(cO[1])-OT), f6(BXX, BXZ-BXS+.05), f6(BXX, bxs), f6(SX1, bxs), f6(SX1, ZB)], layer="C-STRC-THIN")
pl([g6(0, BXZ), f6(BXX, bO(BXT)), f6(BXX, BXTOP), g6(0, BXTOP)], "C-STRC-THIN", True); ln(f6(OX1, BXTOP), g6(0, BXTOP), "C-STRC-THIN"); pl([f6(IX1, WZ), f6(IX1, ZT), f6(OX1, ZT), f6(OX1, WZ)], "C-STRC-THIN"); snap(f6, 44., ZB-TS-PC, ZT-.4, .1)
pl([g6(s, tO(s)) for s in np.linspace(BXT, cO[2], 60)], "C-STRC-THIN"); pl([f6(x, G(x, CY)) for x in np.linspace(OX1, BXX, 6)]+[g6(s, gO(s)) for s in np.linspace(BXT, cO[2], 60)], "C-EXST"); pl([g6(cO[2], gO(cO[2])), g6(cO[2], STZ), g6(cO[2]+1, STZ), g6(cO[2]+1, G(STX+1, 3.0))], "C-EXST")
pl([g6(s, bO(s)+YO[0]) for s in (.6, cO[1], cO[2])], "C-WATR"); ln(f6(44., ZW), f6(IX1, ZW), "C-WATR"); ln(g6(LB, 98.7), g6(LB, 101.9), "計畫範圍"); mt("計畫範圍", g6(LB, 102.1), .25, att=5, mask=True)
dimchain([ZB-TS-PC, ZB-TS, ZB, OZ, OZ+OD, WZ, ZT], f6(44., 0)[0], f6(43.5, 0)[0], 100, vert=True); dimchain([f6(x, 0)[0] for x in (IX1, OX1, BXX-BXT, BXX)], bxs, 99.1, 100); dimchain([g6(0, 0)[0], g6(LB, 0)[0], g6(cO[2], 0)[0]], 98.2, 97.7, 100)
lead(f"溢洪口 堰頂 EL.{WZ:.2f}，寬 {WW:.2f} m", f6(45.2, WZ), f6(46.6, 103.5), 100); lead(f"排放孔口 φ{OD:.2f} m，孔底 EL.{OZ:.2f}", f6(45.25, OZ+.03), f6(46.9, 102.85), 100); lead(f"出口消能井（暫擬）井底 EL.{BXZ:.2f}、井頂 EL.{BXTOP:.2f}", f6(46.75, BXTOP-.1), f6(47.6, 102.2), 100)
lead(f"放流溝 淨寬 {OW:.2f} m，i={(BXZ-STZ)/LO.length:.1%}\n{Q25} cms 時水深 {YO[0]:.2f} m、流速 {YO[1]:.1f} m/s", g6(1.6, bO(1.6)+YO[0]), g6(2.6, 98.95), 100, right=True); lead(f"既有野溪（示意）\n溝底 EL.{STZ:.2f}", g6(cO[2]+.6, STZ), g6(cO[2]+2.0, 100.5), 100, right=True); lead("現況地盤線", g6(8.2, gO(8.2)), g6(8.8, 101.35), 100, right=True)
for z, d in ((102.0, -.5), (98.6, .25)): pl([f6(46.05, z), f6(46.05, z+d)], "G-SECT")
# C-C：剖在消能井，往西看池牆（左南右北）
f7 = lambda y, z: (580.+y-CY, z); hb = BXW/2
strc([f7(CY+a, z) for a, z in [(-hb-BXT, bxs), (hb+BXT, bxs), (hb+BXT, BXTOP), (hb, BXTOP), (hb, BXZ), (-hb, BXZ), (-hb, BXTOP), (-hb-BXT, BXTOP)]], layer="C-STRC-THIN", s=.03); circ(f7(CY, OZ+OD/2), OD/2, "C-STRC-THIN"); pl([f7(CY, OZ-.2), f7(CY, WZ+.2)], "C-CNTR")
pl([f7(CY+a, z) for a, z in [(-hb-BXT-.2, ZT), (-WW/2, ZT), (-WW/2, WZ), (WW/2, WZ), (WW/2, ZT), (hb+BXT+.2, ZT)]], "C-STRC-THIN"); [snap(f7, CY+a, BXTOP, ZT, .05) for a in (-hb-BXT-.2, hb+BXT+.2)]
dimchain([f7(CY+a, 0)[0] for a in (-hb-BXT, -hb, hb, hb+BXT)], bxs, bxs-.25, 50); dim(f7(CY-WW/2, ZT), f7(CY+WW/2, ZT), f7(CY, ZT+.2), 50); dimchain([bxs, BXZ, BXTOP, WZ, ZT], f7(CY+hb+BXT+.2, 0)[0], f7(CY+hb+BXT+.8, 0)[0], 50, vert=True)
lead(f"溢洪口\n堰頂 EL.{WZ:.2f}", f7(CY-.9, WZ), f7(CY-1.1, 101.85), 50, right=True); lead(f"排放孔口\nφ{OD:.2f} m\n孔底 EL.{OZ:.2f}", f7(CY+OD/2*.7, OZ+OD/2*1.7), f7(CY+.36, 101.45), 50); ins("LEVEL", f7(CY-1.35, BXZ), .05, "G-TEXT", EL=f"井底 EL.{BXZ:.2f}")

# ───────── D-06 鄰地銜接剖面（X = 位移 + 水平距離，Y = 高程；沒有放大）─────────
def across(x0, pt, a, b, no, ends, name):
    """a、b 是剖面線兩端的坐標。沒有測點的地方不畫。回傳兩側的 (方位, 地界地面, 界外地面, 界外多遠, 整地邊離地界)。"""
    line = LineString([a, b]); S = [(s, G(*line.interpolate(s).coords[0])) for s in np.arange(0, line.length+.01, .25)]; S = [(s, z) for s, z in S if z == z]; f = lambda s, z: (x0+s, z); g = lambda s: float(np.interp(s, *zip(*S)))
    pl([f(s, z) for s, z in S], "C-EXST"); B0, B1 = sorted(line.project(p) for p in line.intersection(SITE.exterior).geoms); D0, D1 = sorted(line.project(p) for p in line.intersection(DAYP.exterior).geoms); P0, P1 = sorted(line.project(p) for p in line.intersection(box(PX0, PY0, PX1, PY1).exterior).geoms)
    pl([f(D0, g(D0)), f(P0, PZ), f(P1, PZ), f(D1, g(D1))], "C-GRAD", lineweight=50); mt(f"整地平台 EL.{PZ:.2f}", f(P0+(P1-P0)*.3, PZ+(-.95 if g(P0+(P1-P0)*.3) > PZ+.5 else .95)), .625, att=5, mask=True)
    for r, l, nm in ((ROUTE_W, LW, "西側"), (ROUTE_E, LE, "東側")):
        c = line.intersection(l)
        for p in polys(c) if c.geom_type == "Polygon" else getattr(c, "geoms", [c]) if not c.is_empty else []:
            if p.geom_type != "Point": continue
            s, z = line.project(p), bed_at(r, l.project(p)); t = max(g(s), z+DH); h = DW/2; strc([f(s+u, q) for u, q in [(-h-DT, z-DT), (h+DT, z-DT), (h+DT, t), (h, t), (h, z), (-h, z), (-h, t), (-h-DT, t)]], "SOLID", 1); lead(f"{'截水溝' if p.y > PY1 else nm+'排水溝'}\n溝底 EL.{z:.2f}", f(s, z), f(s+(1.5 if s < line.length/2 else -1.5), g(s)+(-5.2 if p.y > PY1 else -3.2 if p.y < PY0 else 3.4)), 250)
    c = line.intersection(POOL_O)
    if not c.is_empty:
        q0, q1 = sorted(line.project(Point(p)) for p in c.coords); strc([f(*p) for p in [(q0-TOE, ZB-TS), (q1+TOE, ZB-TS), (q1+TOE, ZB), (q1, ZB), (q1, ZT), (q1-TW, ZT), (q1-TW, ZB), (q0+TW, ZB), (q0+TW, ZT), (q0, ZT), (q0, ZB), (q0-TOE, ZB)]], "SOLID", 1); ln(f(q0+TW, ZW), f(q1-TW, ZW), "C-WATR"); lead(f"滯洪沉砂池\n池頂 EL.{ZT:.2f}", f(q0+TW/2, ZT-.2), f(q0+1.5, ZT+4.2), 250)
    out = []
    for i, (s, e, d) in enumerate(((B0, S[0][0], D0), (B1, S[-1][0], D1))):
        sg = -1 if i == 0 else 1; m = min(5., abs(e-s)-.01); u = s+sg*m; ln(f(s, g(s)-3.2), f(s, g(s)+4.2), "計畫範圍"); mt("計畫範圍", f(s, g(s)+4.8), .625, att=5, mask=True); out.append((ends[i], g(s), g(u), m, abs(d-s)))
        mt(f"{ends[i]}側鄰地", f(s+sg*2.6, g(s)+2.9), .625, att=5, mask=True); ln(f(u, g(u)-.5), f(u, g(u)+.5), "C-STRC-THIN")
        dim(f(s, g(s)-3.2), f(d, g(d)-.3), f(s, min(g(s), g(d))-(2.9 if i == 0 else 4.2)), 250)
    lead("現況地盤線", f((P0+P1)/2+5, g((P0+P1)/2+5)), f((P0+P1)/2+7.5, max(PZ, g((P0+P1)/2+5))+2.2), 250); ends_ = (f(S[0][0], 0)[0], f(S[-1][0], 0)[0]); return out, ends_, (min(z for _, z in S), max(z for _, z in S))
A1, E1, Z1 = across(600., None, (40., 63.), (40., -5.), "1", ("北", "南"), "1-1"); A2, E2, Z2 = across(700., None, (-5., 27.), (69., 27.), "2", ("西", "東"), "2-2")
print("鄰地", [(n, round(a, 2), round(b, 2), round(m, 1), round(d, 2)) for n, a, b, m, d in A1+A2], E1, E2, Z1, Z2)

# D-05
L5 = sheet("D-05", "入流工、出流工、池體積曲線圖", "如圖示"); CP = lambda x, y: (6+150+(x-(530.+13.4))*10, 225+32+(y-100.65)*10)
vp(L5, 6, 225, 300, 64, 100, 530.+13.4, 100.65); vtitle(L5, "出流工縱剖面圖", "S = 1:100（消能井以後沿放流溝展開）", 12, 217)
for z, d in ((102.0, 3.2), (98.6, -3.2)): e = ins("SECT_MARK", (CP(576.05-44., z)[0], CP(0, z)[1]+d), 1, "G-SECT", 180, sp=L5, NO="C"); [q.dxf.set("rotation", 0) for q in e.attribs]
px = 6
for (x0, x1, *_), nm in ((WI, "西入流工縱剖面圖"), (NI, "北入流工縱剖面圖")): vp(L5, px, 112, (x1-x0)*20, 100, 50, (x0+x1)/2, 101.5); vtitle(L5, nm, "S = 1:50", px+20, 104); px += (x1-x0)*20+6
vp(L5, 172, 14, 118, 82, 50, 580.2, 101.42); vtitle(L5, "C-C 剖面圖", "S = 1:50（剖在消能井，往西看）", 180, 8)
# 體積-深度-面積：畫在圖紙上。直的是水位，橫的同一把尺量體積和面積
cx0, cy0, cw, ch = 24., 28., 122., 68.; vmax = 280.; px5 = lambda v: cx0+v*cw/vmax; py5 = lambda z: cy0+(z-ZB)*ch/(ZT-ZB); V5 = lambda z: AREA*max(z-ZS, 0)
pl([(cx0, cy0), (cx0+cw, cy0), (cx0+cw, cy0+ch), (cx0, cy0+ch)], "G-TABL", True, L5)
for v in range(0, 281, 40): ln((px5(v), cy0), (px5(v), cy0+ch), "G-HATC", L5); tx(str(v), (px5(v), cy0-3.2), 2.2, al=TA.MIDDLE_CENTER, sp=L5)
for z in np.arange(ZB, ZT+.01, .5): ln((cx0, py5(z)), (cx0+cw, py5(z)), "G-HATC", L5); tx(f"{z:.2f}", (cx0-1.5, py5(z)), 2.2, al=TA.MIDDLE_RIGHT, sp=L5)
pl([(px5(0), py5(ZS)), (px5(VDET), py5(ZW))], "C-STRC", sp=L5); pl([(px5(VDET), py5(ZW)), (px5(V5(ZT)) if V5(ZT) < vmax else px5(vmax), py5(ZS+min(V5(ZT), vmax)/AREA))], "C-STRC-HIDN", sp=L5); ln((px5(AREA), cy0), (px5(AREA), cy0+ch), "C-STRC-HIDN", L5); ln((cx0, py5(ZW)), (cx0+cw, py5(ZW)), "C-WATR", L5)
ZN = ZS+VREQ/AREA; pl([(px5(VREQ), cy0), (px5(VREQ), py5(ZN)), (cx0, py5(ZN))], "C-CNTR", sp=L5)
for t, p, at in ((f"滯洪體積（到滿水位 {VDET:.1f} m³）", (px5(60), py5(101.45)), 4), (f"面積 {AREA:.1f} m²", (px5(AREA)+1.5, py5(100.25)), 4), (f"需要 {VREQ:.0f} m³", (px5(VREQ)-1.5, py5(100.75)), 6), (f"滿水位 EL.{ZW:.2f}", (px5(4), py5(ZW)-2.8), 4), (f"需要的水位 EL.{ZN:.2f}", (px5(4), py5(ZN)+2.6), 4), (f"沉砂 {VSAND:.1f} m³，不算滯洪", (px5(4), py5(ZB+SAND/2)), 4)): mt(t, p, 2.2, att=at, sp=L5, mask="now")
tx("體積（m³）、面積（m²）", (cx0+cw/2, cy0-7.5), 2.4, al=TA.MIDDLE_CENTER, sp=L5); tx("水位 EL.（m）", (cx0-14, cy0+ch/2), 2.4, al=TA.MIDDLE_CENTER, rot=90, sp=L5)
vtitle(L5, "滯洪池體積-深度-面積曲線圖", "", 24, 9)
lv5 = [ZS, 101.0, 101.5, 102.0, ZW, 102.5, ZT]; q5 = lambda z: 0. if z <= OZ+OD/2 else qo(z); ov = lambda z: CWEIR*WW*(z-WZ)**1.5 if z > WZ else 0.
y = note(L5, "說明", ["1. 本張是補充圖，需求沒有列。平面位置看 D-02，整座池的剖面看 D-03。", f"2. 西入池口溝底比滿水位高 {(ROUTE_W[-1][2]-ZW)*100:.0f} cm，池子滿了也不會回水；北入池口溝底比滿水位低 {(ZW-zi)*100:.0f} cm，水會回到 E7 集水井。", f"3. 西入池口的水深用全部洪峰 {Q25} cms 走這一側算：{WI[2]:.2f} m、流速 {WI[3]:.1f} m/s。", f"4. 出流工縱剖面畫到既有野溪，放流溝全長 {LO.length:.1f} m，最後 {LOUTSIDE:.1f} m 在計畫範圍外。", "5. 集水井、消能井、入池口開孔的尺寸是製圖暫擬。鋼筋沒有畫，結構要另外設計。"], COLX, 288, COLW)
y = note(L5, "待設計者決定", [f"1. 入池的水從溝底跌到沉砂面，西邊 {ROUTE_W[-1][2]-ZS:.2f} m、北邊 {zi-ZS:.2f} m。池底怎麼防沖沒有指定。", f"2. 溢洪時水從堰頂跌到消能井底 {WZ-BXZ:.2f} m。消能井的大小是暫擬的，消能沒有檢核。", f"3. 需要 {VREQ:.0f} m³ 的水位是 EL.{ZN:.2f}，比堰頂高 {(ZN-WZ)*100:.0f} cm，還沒蓄滿就溢流了。看 D-01 第 1 項。", f"4. 孔口沒有攔污柵，孔底和沉砂面同高。看 D-01 第 3 項。", "其他項目見 D-01。"], COLX, y-2, COLW)
tx("滯洪池水位、體積和出流", (COLX, y-5), 3, sp=L5)
y = table(L5, COLX, y-8, (17, 14, 16, 16, 19, 19), [("水位 EL.", "水深 m", "面積 m²", "體積 m³", "孔口 cms", "溢洪口 cms")]+[(f"{z:.2f}", f"{z-ZS:.2f}", f"{AREA:.1f}", f"{V5(z):.1f}", f"{q5(z):.3f}", f"{ov(z):.3f}" if ov(z) else "—") for z in lv5], 2.2, 4.6)
y = note(L5, "", [f"水深、體積從沉砂面 EL.{ZS:.2f} 算起。孔口係數 {CO:.2f}、堰係數 {CWEIR:.2f} 是製圖假設；孔口用自由出流算。"], COLX, y+3, COLW); print("D-05 右欄剩", round(y-54, 1))
# D-06
L6 = sheet("D-06", "鄰地銜接剖面圖", "1:250")
def neigh(E, z0, z1, ytop, t, sc): h = (z1-z0)*4; vp(L6, 6, ytop-h, 300, h, 250, (E[0]+E[1])/2, (z0+z1)/2); vtitle(L6, t, sc, 40, ytop-h-7); return ytop-h-7
y6 = neigh(E1, Z1[0]-4.6, Z1[1]+4.2, 290, "1-1 鄰地銜接剖面圖", "S = 1:250（x = 40，往東看）"); y7 = neigh(E2, Z2[0]-5.6, Z2[1]+6.0, y6-6, "2-2 鄰地銜接剖面圖", "S = 1:250（y = 27，往北看）"); print("D-06 兩個標題", round(y6, 1), round(y7, 1))
flow6 = lambda a, b: "往基地流" if b > a+.005 else "往鄰地流" if b < a-.005 else "平的"
table(L6, 40, y7-8, (20, 34, 34, 34, 34, 40), [("方位", "計畫範圍線上 EL.", "範圍外 EL.", "量到範圍外 m", "高差 m", "地面水")]+[(n, f"{a:.2f}", f"{b:.2f}", f"{m:.1f}", f"{b-a:+.2f}", flow6(a, b)) for n, a, b, m, d in A1+A2], 2.3, 5)
y = note(L6, "說明", ["1. 本張是補充圖，需求沒有列。剖面線的位置：1-1 在 x = 40，2-2 在 y = 27，看 D-01。", "2. 現況地盤線由測點三角網內插，只畫到有測點的地方。橫、縱比例一樣，沒有放大。", f"3. 整地的坡頂、坡趾都在計畫範圍內，離範圍線最近 {DAYP.exterior.distance(SITE.exterior):.1f} m。範圍線上沒有動土，跟鄰地照原來的地面銜接，沒有高差。", "4. 溝、池的細部看 D-02～D-05。"], COLX, 288, COLW)
up6 = [q for q in A1+A2 if q[2] > q[1]+.005]
y = note(L6, "待設計者決定", [f"1. {'、'.join(q[0] for q in up6)}側鄰地比較高，外面的地面水會流進基地。測量只到範圍外 {min(q[3] for q in up6):.0f} m 左右，看不出上面還有多大一片。{Q25} cms 的洪峰有沒有算到這些水，請確認。", "2. 鄰地的使用情形、既有排水和地上物沒有資料，圖上沒畫。", "其他項目見 D-01。"], COLX, y-2, COLW); print("D-06 右欄剩", round(y-54, 1))

# D-01 補剖面線的記號（畫在圖紙上，跟平面圖對齊）
to1 = lambda x, y: ((FX0+CX)/2+(x-30.9)*5, (FY0+FY1)/2+(y-29.5)*5)
for (x, y), r, no, (dx, dy) in (((40, 55.7), 0, "1", (0, -1)), ((40, 2.6), 0, "1", (0, 1)), ((2.9, 27), 90, "2", (1, 0)), ((55.7, 27), 90, "2", (-1, 0))):
    p = to1(x, y); e = ins("SECT_MARK", p, 1, "G-SECT", r, sp=L1, NO=no); [q.dxf.set("rotation", 0) for q in e.attribs]; pl([(p[0]+dx*3.2, p[1]+dy*3.2), (p[0]+dx*9, p[1]+dy*9)], "G-SECT", sp=L1)

for _, f, a, k in sorted(LATE, key=lambda v: v[0]): f(*a, **k)
if "Layout1" in doc.layout_names(): doc.layouts.delete("Layout1")
doc.layouts.set_active_layout(L1.name) if hasattr(doc.layouts, "set_active_layout") else None
msp.reset_extents() if hasattr(msp, "reset_extents") else None
doc.set_modelspace_vport(height=70, center=(31, 29.5))
doc.header["$DIMSTYLE"] = "D100"; doc.header["$TEXTSTYLE"] = "TJH"   # 接手的人直接標尺寸、打字，就跟圖上一樣
doc.saveas(HERE/"output.dxf")

# 給 notes.md 的數字
gx, gy = np.meshgrid(np.arange(8, 53, .25)+.125, np.arange(14, 50, .25)+.125); cut = fill = 0.
for x, y in zip(gx.ravel(), gy.ravel()):
    d = math.hypot(max(PX0-x, 0, x-PX1), max(PY0-y, 0, y-PY1)); g = G(x, y)
    if g > PZ+d/CUT: cut += (g-PZ-d/CUT)*.0625
    elif g < PZ-d/FILL: fill += (PZ-d/FILL-g)*.0625
print(f"面積 {SITE.area:.0f} 收集 {collect:.0f} 池 {pool_a:.0f} 不進池 {miss:.0f}；挖 {cut:.0f} 填 {fill:.0f}；Vdet {VDET} Q滿 {QFULL:.3f} Dmax {DMAX:.3f} WL10 {WL10:.2f} WL25 {WL25:.2f} HW {HW:.3f}；出界點 ({XB.x:.2f},{XB.y:.2f}) 界外 {LOUTSIDE:.1f}")
print("水深流速", YH, VH, YO)
