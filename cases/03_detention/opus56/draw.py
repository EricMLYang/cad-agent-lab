"""山坡地滯洪沉砂池與排水配置：由 topo.csv、boundary.csv 產生 output.dxf。
用法：python draw.py

模型空間（單位 m，1:1）分區
  平面     真實座標 X、Y（D-01 與 D-02 共用同一份幾何，靠視埠凍結圖層分開註記）
  A-A 剖面 圖面 x = X + 100，圖面 y = 高程 EL
  B-B 剖面 圖面 x = 220 - Y（左為北），圖面 y = 高程 EL
  放流溝縱斷面 圖面 x = 240 + 里程，圖面 y = 高程 EL
  水溝斷面詳圖 x = 300 起
"""
import math
import re
from pathlib import Path
import contourpy
import ezdxf
import numpy as np
from ezdxf.enums import TextEntityAlignment as TA
from ezdxf.math import Vec2
from ezdxf.render import mleader
from scipy.interpolate import CloughTocher2DInterpolator
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, Point, Polygon, box
from shapely.ops import unary_union

HERE = Path(__file__).parent

# ───────────── 設計值（改這裡） ─────────────
PLAT, EL_PLAT = (14, 22, 46, 42), 106.00
N_CUT, N_FILL = 1.0, 1.5
PX0, PY0, PX1, PY1 = 30.0, 6.0, 45.0, 14.0          # 內牆角
T, TB, OH, TPC = 0.30, 0.40, 0.30, 0.10             # 牆、底版、外伸、墊層
EL_BOT, EL_SED, EL_FULL, EL_TOP = 100.00, 100.50, 102.30, 103.00
YC = 10.0                                           # 孔口、溢洪口中心
D_ORI, W_WEIR, H_RAIL = 0.30, 3.0, 1.10
SUMP, D_SUMP = 1.0, 0.5
EL_IN = 102.40                                      # 入池口溝底（假設）
Y_WIN, X_NIN = 13.0, 34.0                           # 西、北入池口中心（自定）
X_LAD, W_LAD = 40.0, 0.40                           # 爬梯（自定）
BX = (45.3, 8.3, 46.8, 11.7)                        # 消能箱內淨（自定）
TBX, EL_BXF, EL_BXT = 0.20, 100.20, 101.30
DW, DH, DT = 0.40, 0.40, 0.12                       # 截水溝、側溝
OW, ODH, ODT = 0.60, 0.60, 0.15                     # 放流溝（淨深、壁厚為假設）
# 溝中心線與溝底高程 (x, y, 溝底 EL)，順流向
DITCH_W = [(36, 46.87, 109.35), (20, 46.33, 108.88), (10.2, 46.44, 108.83), (10.2, 40, 107.50),
           (10.2, 28, 104.90), (10.2, 17, 103.00), (27.5, Y_WIN, 102.42), (PX0 - T, Y_WIN, EL_IN)]
DITCH_E = [(36, 46.87, 109.35), (50.4, 47.47, 109.28), (50.4, 40, 108.05), (50.4, 28, 104.95),
           (50.4, 20, 103.00), (50.4, 16.3, 102.50), (X_NIN, 16.3, 102.42), (X_NIN, PY1 + T, EL_IN)]
OUTLET = [(47.0, 8.8, 100.20), (50.0, 8.8, None), (59.2, 4.84, 99.20)]
STREAM = [(60.9, 62), (60.4, 45), (60.7, 30), (60.0, 15), (60.0, 4.5), (60.2, -4)]
EL_STREAM, W_STREAM = 99.00, 1.6
QIN, QOUT, V_REQ, VS_REQ = 0.182, 0.098, 230.0, 55.0

# ───────────── 地形 ─────────────
P = np.loadtxt(HERE / "topo.csv", delimiter=",", skiprows=1)
BND = np.loadtxt(HERE / "boundary.csv", delimiter=",", skiprows=1)
surf = CloughTocher2DInterpolator(P[:, :2], P[:, 2])
gz = lambda x, y: float(surf(x, y))

_L = math.hypot(9.2, 3.96)
S1, S2 = 3.0, 3.0 + _L
SLOPE_OUT = (OUTLET[0][2] - OUTLET[2][2]) / S2
OUTLET[1] = (50.0, 8.8, OUTLET[0][2] - S1 * SLOPE_OUT)

# ───────────── 文件、圖層、樣式 ─────────────
doc = ezdxf.new("R2018")
doc.header["$INSUNITS"] = 6
doc.header["$MEASUREMENT"] = 1
doc.header["$LUNITS"] = 2
doc.header["$LUPREC"] = 3
doc.header["$LTSCALE"] = 1.0
doc.header["$PSLTSCALE"] = 0
doc.header["$LWDISPLAY"] = 1
msp = doc.modelspace()
for n, d, pat in [("DASHED", "虛線 - - -", [0.45, 0.30, -0.15]),
                  ("CENTER", "中心線 -- - --", [1.6, 1.0, -0.2, 0.2, -0.2]),
                  ("PHANTOM", "兩點鏈線 -- - - --", [2.0, 1.0, -0.2, 0.2, -0.2, 0.2, -0.2])]:
    doc.linetypes.add(n, pat, description=d)
LAYERS = [  # 名稱, 色, 線型, 線寬(1/100mm), 說明
    ("C-TOPO", 8, "CONTINUOUS", 13, "原地形等高線（首曲線）"),
    ("C-TOPO-MAJR", 34, "CONTINUOUS", 30, "原地形計曲線"),
    ("C-BNDY", 1, "PHANTOM", 50, "基地界線"),
    ("C-EXST", 94, "DASHED", 18, "現況地盤線、既有野溪"),
    ("C-STRC", 7, "CONTINUOUS", 50, "新設構造物剖面與主要輪廓"),
    ("C-STRC-VIEW", 7, "CONTINUOUS", 25, "構造物可見線（非剖切）"),
    ("C-STRC-HIDN", 8, "DASHED", 18, "構造物隱藏線"),
    ("C-STRC-RAIL", 30, "CONTINUOUS", 18, "欄杆、爬梯"),
    ("C-DRAN", 5, "CONTINUOUS", 25, "截水溝、側溝、放流溝"),
    ("C-GRAD", 7, "CONTINUOUS", 35, "平台邊線、坡頂坡趾線"),
    ("C-GRAD-SLOP", 42, "CONTINUOUS", 13, "示坡線"),
    ("C-CNTR", 6, "CENTER", 13, "中心線"),
    ("C-WATR", 150, "DASHED", 18, "水面線"),
    ("C-WATR-FLOW", 150, "CONTINUOUS", 18, "流向箭頭、水位符號"),
    ("G-HATC", 8, "CONTINUOUS", 9, "剖面填充"),
    ("G-DIMS", 7, "CONTINUOUS", 18, "尺寸（1:100、1:20 圖用）"),
    ("G-TEXT", 7, "CONTINUOUS", 18, "文字（1:100、1:20 圖用與圖紙空間）"),
    ("G-DIMS-PLAN", 7, "CONTINUOUS", 18, "尺寸（1:200 配置平面圖用）"),
    ("G-TEXT-PLAN", 7, "CONTINUOUS", 18, "文字（1:200 配置平面圖用）"),
    ("G-FRAM", 7, "CONTINUOUS", 50, "圖框、圖簽"),
    ("G-FRAM-THIN", 7, "CONTINUOUS", 18, "圖簽、表格細線"),
    ("G-VPRT", 9, "CONTINUOUS", 9, "視埠框（不出圖）"),
]
for n, c, lt, lw, desc in LAYERS:
    ly = doc.layers.add(n, color=c, linetype=lt, lineweight=lw)
    ly.description = desc
doc.layers.get("G-VPRT").dxf.plot = 0
FONT = "JHENGHEI"
doc.styles.add(FONT, font="msjh.ttc")
doc.styles.get("Standard").dxf.font = "msjh.ttc"

for sc in (200, 100, 20):
    ds = doc.dimstyles.duplicate_entry("Standard", f"DIM-{sc}")
    for k, v in dict(dimscale=sc / 1000, dimtxt=2.5, dimasz=2.0, dimexe=1.2, dimexo=1.0, dimgap=0.7, dimdec=2,
                     dimzin=0, dimlfac=1.0, dimtad=1, dimtih=0, dimtoh=0, dimtxsty=FONT, dimlunit=2, dimdsep=ord("."),
                     dimclrd=256, dimclre=256, dimclrt=256, dimtofl=1, dimtix=1).items():
        ds.dxf.set(k, v)
    ms = doc.mleader_styles.duplicate_entry("Standard", f"ML-{sc}")
    ms.dxf.char_height = 2.5 * sc / 1000

# ───────────── 圖塊 ─────────────
def attdef(b, tag, at, h, val="", align=TA.LEFT, prompt=None):
    a = b.add_attdef(tag, text=val, height=h, dxfattribs=dict(style=FONT, layer="0", prompt=prompt or tag))
    a.set_placement(at, align=align)

b = doc.blocks.new("LEVEL")            # 高程標，單位 = 紙面 mm，插入比例 = 比例/1000
b.add_lwpolyline([(0, 0), (-1.4, 2.2), (1.4, 2.2)], close=True, dxfattribs=dict(layer="0"))
b.add_line((-2.5, 0), (4, 0), dxfattribs=dict(layer="0"))
attdef(b, "EL", (2.2, 0.8), 2.5, "EL. 0.00", prompt="高程與說明")
b = doc.blocks.new("LEVEL_L")          # 文字在左
b.add_lwpolyline([(0, 0), (-1.4, 2.2), (1.4, 2.2)], close=True, dxfattribs=dict(layer="0"))
b.add_line((-4, 0), (2.5, 0), dxfattribs=dict(layer="0"))
attdef(b, "EL", (-2.2, 0.8), 2.5, "EL. 0.00", TA.RIGHT, "高程與說明")
b = doc.blocks.new("WATER_LEVEL")      # 水位符號
b.add_lwpolyline([(0, 0), (-1.4, 2.2), (1.4, 2.2)], close=True, dxfattribs=dict(layer="0"))
b.add_line((-2, -0.8), (2, -0.8), dxfattribs=dict(layer="0"))
b.add_line((-1, -1.5), (1, -1.5), dxfattribs=dict(layer="0"))
attdef(b, "EL", (2.2, 0.8), 2.5, "EL. 0.00", prompt="水位")
b = doc.blocks.new("FLOW")             # 流向，朝 +x
b.add_line((-4, 0), (0.5, 0), dxfattribs=dict(layer="0"))
b.add_solid([(3, 0), (0.5, 0.9), (0.5, -0.9)], dxfattribs=dict(layer="0"))
b = doc.blocks.new("NORTH")
b.add_circle((0, 0), 8, dxfattribs=dict(layer="0"))
b.add_lwpolyline([(0, 8), (-3, -6), (0, -3)], close=True, dxfattribs=dict(layer="0"))
b.add_lwpolyline([(0, 8), (3, -6), (0, -3)], close=True, dxfattribs=dict(layer="0"))
b.add_solid([(0, 8), (3, -6), (0, -3)], dxfattribs=dict(layer="0"))
b.add_text("N", height=4, dxfattribs=dict(style=FONT, layer="0")).set_placement((0, 9.2), align=TA.BOTTOM_CENTER)
b = doc.blocks.new("SECTION_MARK")     # 剖切符號：圓＋編號，箭頭朝 +y 為視向
b.add_circle((0, 0), 3.2, dxfattribs=dict(layer="0"))
b.add_solid([(-2.6, 3.4), (2.6, 3.4), (0, 6.6)], dxfattribs=dict(layer="0"))
attdef(b, "NO", (0, 0), 3.0, "A", TA.MIDDLE_CENTER, "剖面編號")
b = doc.blocks.new("VIEW_TITLE")
attdef(b, "TITLE", (0, 1.6), 5, "圖名", TA.BOTTOM_CENTER)
attdef(b, "SCALE", (0, -1.4), 3, "S = 1:100", TA.TOP_CENTER)
b.add_line((-38, 0), (38, 0), dxfattribs=dict(layer="0", lineweight=50))

TBW, TBH = 85.0, 78.0
b = doc.blocks.new("TITLEBLOCK")       # 圖簽，插入點為左下角
b.add_lwpolyline([(0, 0), (TBW, 0), (TBW, TBH), (0, TBH)], close=True, dxfattribs=dict(layer="G-FRAM"))
rows = [0, 9, 18, 27, 36, 45, 60, 71]
for y in rows[1:]:
    b.add_line((0, y), (TBW, y), dxfattribs=dict(layer="G-FRAM-THIN"))
b.add_line((42.5, 0), (42.5, 45), dxfattribs=dict(layer="G-FRAM-THIN"))
def lab(t, x, y, h=2.0):
    b.add_text(t, height=h, dxfattribs=dict(style=FONT, layer="G-TEXT")).set_placement((x, y), align=TA.MIDDLE_LEFT)
lab("初稿，未經技師或建築師審核", 14, 74.5, 3.5)
lab("工程", 1.5, 65.5); lab("圖名", 1.5, 52.5)
for t, x, y in [("圖號", 1.5, 40.5), ("版次", 44, 40.5), ("比例", 1.5, 31.5), ("單位", 44, 31.5),
                ("日期", 1.5, 22.5), ("紙張", 44, 22.5), ("設計", 1.5, 13.5), ("（簽章）", 11, 13.5),
                ("審核", 44, 13.5), ("（簽章）", 53.5, 13.5), ("座標", 1.5, 4.5), ("檔案", 44, 4.5)]:
    lab(t, x, y)
for tag, x, y, h, v in [("工程名稱", 11, 65.5, 3, "山坡地小型開發 滯洪沉砂池與排水配置"), ("圖號", 11, 40.5, 4, ""),
                        ("版次", 53.5, 40.5, 3, ""), ("比例", 11, 31.5, 2.8, ""), ("單位", 53.5, 31.5, 2.5, "公尺 (m)"),
                        ("日期", 11, 22.5, 2.8, ""), ("紙張", 53.5, 22.5, 2.5, "A3 橫式"),
                        ("設計", 24, 13.5, 2.5, ""), ("審核", 66.5, 13.5, 2.5, ""),
                        ("座標", 11, 4.5, 2.2, "假設座標系，Y 向北"), ("檔案", 53.5, 4.5, 2.5, "output.dxf")]:
    attdef(b, tag, (x, y), h, v, TA.MIDDLE_LEFT)
attdef(b, "圖名1", (48, 56), 5, "", TA.MIDDLE_CENTER, "圖名第一行")
attdef(b, "圖名2", (48, 49), 5, "", TA.MIDDLE_CENTER, "圖名第二行")

# ───────────── 繪圖小工具 ─────────────
def pl(pts, layer, close=False, sp=None, **kw):
    return (sp or msp).add_lwpolyline([(p[0], p[1]) for p in pts], close=close, dxfattribs=dict(layer=layer, **kw))

def ln(p, q, layer, sp=None, **kw):
    return (sp or msp).add_line(p, q, dxfattribs=dict(layer=layer, **kw))

def rect(x0, y0, x1, y1, layer):
    return pl([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], layer, True)

OUTL = {}
def poly(g, layer):
    for p in getattr(g, "geoms", [g]):
        OUTL[p.wkt] = pl(list(p.exterior.coords)[:-1], layer, True)
        for r in p.interiors:
            pl(list(r.coords)[:-1], layer, True)

def hatch(g, pattern, scale, angle=0):
    for p in getattr(g, "geoms", [g]):
        h = msp.add_hatch(dxfattribs=dict(layer="G-HATC"))
        h.set_pattern_fill(pattern, color=256, scale=scale, angle=angle)
        e = OUTL[p.wkt]                      # 輪廓須先用 poly() 畫好，填充邊界與它關聯
        h.paths.add_polyline_path([(v[0], v[1]) for v in e.get_points()], is_closed=True, flags=1)
        h.associate(h.paths.paths[0], [e])

GAPS = []
class Ann:
    """某一出圖比例的註記工具；h 以紙面 mm 計。"""
    def __init__(s, scale, suffix=""):
        s.k, s.sc = scale / 1000, scale
        s.tl, s.dl = "G-TEXT" + suffix, "G-DIMS" + suffix

    def text(s, t, at, h=2.5, rot=0, mask=False, ap=5, layer=None):
        m = msp.add_mtext(t, dxfattribs=dict(layer=layer or s.tl, style=FONT, char_height=h * s.k,
                                             attachment_point=ap, insert=at, rotation=rot))
        s.reg(t, at, h, rot, ap)
        if mask:
            m.set_bg_color("canvas", scale=1.15)
        return m

    def reg(s, t, at, h, rot=0, ap=5):
        ls = t.split("\\P")
        w = max(sum(1.42 if ord(c) > 0x2E80 else 0.8 for c in l) for l in ls) * h * s.k + 0.8 * s.k
        H = (len(ls) - 1) * h * 1.667 * s.k + h * s.k * 1.5
        x0 = -w * ((ap - 1) % 3) / 2; y1 = H * ((ap - 1) // 3) / 2
        g = affinity.rotate(box(x0, y1 - H, x0 + w, y1), rot, origin=(0, 0))
        GAPS.append(affinity.translate(g, at[0], at[1])) if s.sc == 200 else None

    def block(s, name, at, layer=None, rot=0, **att):
        r = msp.add_blockref(name, at, dxfattribs=dict(layer=layer or s.tl, xscale=s.k, yscale=s.k, zscale=s.k, rotation=rot))
        if att:
            r.add_auto_attribs(att)
            for a in r.attribs:
                a.dxf.layer = layer or s.tl
        return r

    def level(s, at, t, left=False, water=False):
        s.block("WATER_LEVEL" if water else ("LEVEL_L" if left else "LEVEL"), at,
                layer="C-WATR-FLOW" if water else None, EL=t)

    def call(s, t, target, at, h=2.5):
        """引線標註（MULTILEADER）：at 為引線轉折點，文字往外側放。"""
        tg, at = Vec2(target), Vec2(at)
        right = at.x >= tg.x
        dog = Vec2((1.5 if right else -1.5) * s.k, 0)
        mb = msp.add_multileader_mtext(f"ML-{s.sc}", dxfattribs=dict(layer=s.tl))
        mb.set_content(t, char_height=h * s.k, style=FONT,
                       alignment=mleader.TextAlignment.left if right else mleader.TextAlignment.right)
        mb.set_arrow_properties(size=2.0 * s.k)
        mb.set_connection_properties(landing_gap=0.8 * s.k, dogleg_length=1.5 * s.k)
        mb.add_leader_line(mleader.ConnectionSide.left if right else mleader.ConnectionSide.right, [tg])
        nl = t.count("\\P") + 1
        s.reg(t, at + dog * 1.5, h, 0, 4 if right else 6)
        mb.build(insert=at + dog + Vec2((0.8 if right else -0.8) * s.k, h * s.k * (0.5 + 0.83 * (nl - 1))))
        c = mb.multileader.context.mtext
        c.has_bg_fill, c.use_window_bg_color, c.bg_scale_factor = 1, 1, 1.15

    def dim(s, p, q, off, ang=0, shift=None):
        """off：尺寸線的絕對座標（ang=0 給 y、ang=90 給 x）；shift：文字位移（紙面 mm，沿線、垂直線）。"""
        base = (p[0], off) if ang == 0 else (off, p[1])
        d = msp.add_linear_dim(base=base, p1=p, p2=q, angle=ang, dimstyle=f"DIM-{s.sc}", dxfattribs=dict(layer=s.dl))
        if shift:
            d.shift_text(shift[0] * s.k, shift[1] * s.k)
        d.render()

    def chain(s, vals, off, ang=0, at=None, shifts=None):
        shifts = shifts or {}
        at = off if at is None else at
        for i, (a, c) in enumerate(zip(vals, vals[1:])):
            p, q = ((a, at), (c, at)) if ang == 0 else ((at, a), (at, c))
            s.dim(p, q, off, ang, shifts.get(i))

A2, A1, A20 = Ann(200, "-PLAN"), Ann(100), Ann(20)

# ═════════════ 平面幾何 ═════════════
wall_o, wall_i = box(PX0 - T, PY0 - T, PX1 + T, PY1 + T), box(PX0, PY0, PX1, PY1)
base_o = box(PX0 - T - OH, PY0 - T - OH, PX1 + T + OH, PY1 + T + OH)
bx_i = box(*BX)
bx_o = box(BX[0], BX[1] - TBX, BX[2] + TBX, BX[3] + TBX)
bnd = Polygon(BND)

# 等高線（挖掉池體與消能箱）
gx, gy = np.arange(-5.5, 69.6, 0.5), np.arange(-5.5, 64.1, 0.5)
GX, GY = np.meshgrid(gx, gy)
GZ = np.ma.masked_invalid(surf(GX, GY))
cg = contourpy.contour_generator(gx, gy, GZ)
major, contours, slopes = {}, [], []
for i in range(int(2 * 97), int(2 * 115)):
    lev = i / 2
    is_m = i % 5 == 0
    for c in cg.lines(lev):
        g = LineString(c).simplify(0.015).difference(unary_union([wall_o, bx_o]))
        for q in getattr(g, "geoms", [g]):
            if q.length < 1.0:
                continue
            contours.append((q, lev, is_m))
            if is_m:
                major.setdefault(lev, []).append(q)

pl(BND, "C-BNDY", True, ltscale=3)

# 平台與坡面：沿平台周邊向外射線求與原地形交點（角隅為圓錐坡）
def daylight(x, y, ux, uy):
    s = np.arange(0, 9, 0.01)
    g = surf(x + ux * s, y + uy * s) - EL_PLAT
    k = g - s / (1 / N_CUT) if g[0] > 0 else -g - s / N_FILL
    return float(s[np.argmax(k <= 0)]), g[0] > 0

X0, Y0, X1, Y1 = PLAT
rays = []
def edge(p, q, nx, ny):
    for t in np.arange(0, 1.0001, 0.5 / math.dist(p, q)):
        rays.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, nx, ny, False))
def fan(x, y, a0):
    for a in np.linspace(a0, a0 + 90, 13)[1:-1]:
        rays.append((x, y, math.cos(math.radians(a)), math.sin(math.radians(a)), True))
edge((X0, Y0), (X1, Y0), 0, -1); fan(X1, Y0, 270)
edge((X1, Y0), (X1, Y1), 1, 0); fan(X1, Y1, 0)
edge((X1, Y1), (X0, Y1), 0, 1); fan(X0, Y1, 90)
edge((X0, Y1), (X0, Y0), -1, 0); fan(X0, Y0, 180)
runs, cur, prev = [], [], None
day = []
for r in rays:
    d, cut = daylight(*r[:4])
    day.append((r, d, cut, (r[0] + r[2] * d, r[1] + r[3] * d)))
st = next(i for i in range(len(day)) if day[i][2] != day[i - 1][2])
day = day[st:] + day[:st]
for it in day:
    if it[2] != prev:
        runs.append((it[2], [])); prev = it[2]
    runs[-1][1].append(it[3])
def cross_pt(x):        # 平台東西邊挖填交界（地面 = 平台高程）
    a, c = Y0, Y1
    for _ in range(50):
        m = (a + c) / 2
        a, c = (m, c) if gz(x, m) < EL_PLAT else (a, m)
    return (x, a)
CE, CW = cross_pt(X1), cross_pt(X0)
crest = toe = None
for cut, pts in runs:
    e = [CE] + pts + [CW] if cut else [CW] + pts + [CE]
    ls = LineString(e).simplify(0.02)
    pl(ls.coords, "C-GRAD")
    crest, toe = (ls, toe) if cut else (crest, ls)
rect(X0, Y0, X1, Y1, "C-GRAD")
for i, (r, d, cut, end) in enumerate(day):   # 示坡線：由高側畫起，長短相間
    if d < 0.35:
        continue
    if r[4]:
        step = i % 3
        if step: continue
        long = True
    else:
        j = round(((r[0] - X0) if r[2] == 0 else (r[1] - Y0)) / 0.5)
        if j % 2: continue
        long = j % 4 == 0
    hi, lo = (Vec2(end), Vec2(r[0], r[1])) if cut else (Vec2(r[0], r[1]), Vec2(end))
    slopes.append(LineString([hi, hi.lerp(lo, 1.0 if long else 0.45)]))

# 溝（外緣、內緣皆為閉合聚合線）
def ditch(cl, w, t, layer="C-DRAN"):
    L = LineString([(p[0], p[1]) for p in cl])
    for hw in (w / 2 + t, w / 2):
        g = L.buffer(hw, cap_style=2, join_style=2)
        poly(g, layer)
    return L.buffer(w / 2 + t, cap_style=2, join_style=2)
main = [(p[0], p[1], p[2]) for p in DITCH_W[::-1]] + DITCH_E[1:]
dz = ditch(main, DW, DT)
oz = ditch(OUTLET, OW, ODT)
for cl in (DITCH_W, DITCH_E, OUTLET):
    pl(cl, "C-CNTR")
def flows(cl, stations):
    L = LineString([(p[0], p[1]) for p in cl])
    for s in stations:
        a, c = L.interpolate(s), L.interpolate(s + 0.05)
        A2.block("FLOW", (a.x, a.y), "C-WATR-FLOW", math.degrees(math.atan2(c.y - a.y, c.x - a.x)))
LW, LE = [LineString([(p[0], p[1]) for p in c]).length for c in (DITCH_W, DITCH_E)]
flows(DITCH_W, [4, 11, 18, 23, 30, 37, 44, 51, 59, 66]); flows(DITCH_E, [4, 11, 19, 27, 34, 40, 50, 57])
flows(OUTLET, [1.4, 5, 11.4])

# 野溪（示意）
sL = LineString(STREAM)
for off in (W_STREAM / 2, -W_STREAM / 2):
    pl(sL.offset_curve(off).coords, "C-EXST", ltscale=2)
for y in (40, 22, 0.0):
    p = sL.interpolate(sL.project(Point(60, y)))
    A2.block("FLOW", (p.x, p.y), "C-WATR-FLOW", 270)
rip = Polygon([(59.25, 5.5), (60.75, 5.5), (60.75, 3.2), (59.25, 3.2)])
poly(rip, "C-DRAN"); hatch(rip, "GRAVEL", 0.02)

# 池體
poly(wall_o, "C-STRC"); poly(wall_i, "C-STRC")
poly(base_o, "C-STRC-HIDN")
pl([(BX[0], BX[1] - TBX), (BX[2] + TBX, BX[1] - TBX), (BX[2] + TBX, BX[3] + TBX), (BX[0], BX[3] + TBX)], "C-STRC", True)
rect(*BX, "C-STRC-VIEW")
yw0, yw1 = YC - W_WEIR / 2, YC + W_WEIR / 2
for y in (yw0, yw1):
    ln((PX1, y), (PX1 + T, y), "C-STRC-VIEW")
for s in (-1, 1):
    ln((PX1, YC + s * D_ORI / 2), (PX1 + T, YC + s * D_ORI / 2), "C-STRC-HIDN")
    ln((PX0 - T, Y_WIN + s * DW / 2), (PX0, Y_WIN + s * DW / 2), "C-STRC-VIEW")
    ln((X_NIN + s * DW / 2, PY1), (X_NIN + s * DW / 2, PY1 + T), "C-STRC-VIEW")
    ln((BX[2], 8.8 + s * OW / 2), (BX[2] + TBX, 8.8 + s * OW / 2), "C-STRC-VIEW")
ln((PX1 - 0.9, YC), (BX[2] + 0.5, YC), "C-CNTR")
rect(PX0, PY0, PX0 + SUMP, PY0 + SUMP, "C-STRC-VIEW")
ln((PX0, PY0), (PX0 + SUMP, PY0 + SUMP), "C-STRC-VIEW"); ln((PX0, PY0 + SUMP), (PX0 + SUMP, PY0), "C-STRC-VIEW")
# 爬梯
lx0, lx1 = X_LAD - W_LAD / 2, X_LAD + W_LAD / 2
rect(lx0, PY1 - 0.20, lx1, PY1 - 0.15, "C-STRC-RAIL")
for x in (lx0, lx1):
    ln((x, PY1 - 0.20), (x, PY1), "C-STRC-RAIL")
# 欄杆（牆頂中心線），爬梯處留 0.8 m 活動門
rx0, ry0, rx1, ry1 = PX0 - T / 2, PY0 - T / 2, PX1 + T / 2, PY1 + T / 2
G0, G1 = X_LAD - 0.4, X_LAD + 0.4
pl([(G0, ry1), (rx0, ry1), (rx0, ry0), (rx1, ry0), (rx1, ry1), (G1, ry1)], "C-STRC-RAIL")
ln((G0, ry1), (G0 + 0.55, ry1 + 0.55), "C-STRC-RAIL")   # 活動門（向外開）
XN = [rx0, 31.7, 33.5, 34.5, 36.2, 37.9, G0, G1, 42.1, 43.7, rx1]          # 北牆立柱
XS = list(np.linspace(rx0, rx1, 10))
YW = [ry0, 7.6, 9.3, 11.0, 12.5, 13.5, ry1]
YE = [ry0, 7.1, yw0 - 0.15, yw1 + 0.15, 12.9, ry1]
posts = {(round(x, 3), ry1) for x in XN} | {(round(x, 3), ry0) for x in XS} | \
        {(round(rx0, 3), y) for y in YW} | {(round(rx1, 3), y) for y in YE}
for p in sorted(posts):
    msp.add_circle(p, 0.03, dxfattribs=dict(layer="C-STRC-RAIL"))

# ═════════════ D-01 註記（1:200） ═════════════
for lev, (at) in {100.0: [(37, 0)], 102.5: [(5, 0), (55.5, 0)], 105.0: [(5, 0), (54, 0)], 107.5: [(5.5, 0), (54.0, 0)],
                  110.0: [(27, 0), (54, 0)], 112.5: [(14, 0), (52, 0)]}.items():
    for x, _ in at:
        for q in major.get(lev, []):
            hit = q.intersection(LineString([(x, -6), (x, 64)]))
            if hit.is_empty: continue
            p = hit if hit.geom_type == "Point" else list(hit.geoms)[0]
            s = q.project(p); a, c = q.interpolate(max(s - .8, 0)), q.interpolate(s + .8)
            ang = math.degrees(math.atan2(c.y - a.y, c.x - a.x))
            ang = ang - 180 if ang > 90 else ang + 180 if ang < -90 else ang
            A2.text(f"{lev:.1f}", (p.x, p.y), 2.0, ang, True)
            break
A2.text("整地平台\\PEL. 106.00", (30, 34), 3.5, mask=True)
A2.text("挖方坡面 1:1.0", (30, 43.7), 2.5, mask=True)
A2.text("填方坡面 1:1.5", (22, 20.1), 2.5, mask=True)
A2.text("滯洪沉砂池\\P池頂 EL. 103.00\\P池底 EL. 100.00", (37.3, 10.1), 2.5)
A2.dim((X0, Y0), (X1, Y0), 24.2)
A2.dim((X0, Y0), (X0, Y1), 17.0, 90)
A2.dim((PX0, PY0), (PX1, PY0), 7.1)
A2.dim((PX0, PY0), (PX0, PY1), 32.4, 90)
A2.text("(14, 42)", (14.4, 41.6), 2.0, ap=1, mask=True); A2.text("(46, 22)", (45.6, 22.4), 2.0, ap=9, mask=True)
for (x, y), at, ap in zip(BND, [(2.6, 2.5), (56.4, 1.6), (57.4, 29.6), (53.3, 55.2), (6.6, 57.2), (1.7, 32.4)], [7, 9, 6, 3, 1, 4]):
    A2.text(f"({x:g}, {y:g})", at, 2.0, ap=ap, mask=True)
n = {k: gz(*k) for k in [(10.2, 46.44)]}
A2.call("分水點 溝底 EL. 109.35", (36, 46.87), (37.5, 50.2))
A2.call("溝底 EL. 108.83", (10.2, 46.44), (12.5, 49.0))
A2.call("溝底 EL. 109.28", (50.4, 47.47), (48.2, 52.4))
A2.call("溝底 EL. 103.00", (10.2, 17), (8.6, 14.6))
A2.call("溝底 EL. 102.50", (50.4, 16.3), (51.6, 13.9))
A2.call("西入池口\\P溝底 EL. 102.40", (29.7, 13), (26.8, 10.2))
A2.call("北入池口\\P溝底 EL. 102.40", (34, 14.6), (27.4, 17.0), 2.0)
A2.call("消能箱（溢洪口寬 3.0、孔口 φ0.30）", (46.2, 9.2), (41.5, 4.3))
A2.call("放流溝 U 0.60×0.60\\PL = 13.02, i = 7.7%", (50.6, 8.55), (44.5, 2.55))
A2.call("放流口\\P溝底 EL. 99.20", (59.2, 4.84), (57.6, 9.3))
A2.call("截水溝 U 0.40×0.40", (24, 46.48), (22.5, 51.8))
A2.text("西側排水溝 U 0.40×0.40", (8.7, 30), 2.5, 90, True)
A2.text("東側排水溝 U 0.40×0.40", (52.0, 30), 2.5, 90, True)
A2.text("既有野溪（位置示意，待測）", (59.0, 38), 2.5, 90, True)
A2.text("溪底約 EL. 99.0", (62.0, 9.5), 2.0, 90, True)
A2.text("基地界線", (57.0, 20), 2.5, 88, True)
# 坡頂到溝的淨距
q = crest.interpolate(crest.project(Point(39.5, 45.6)))
yt = dz.exterior
hit = LineString([(q.x, q.y), (q.x, 50)]).intersection(dz).bounds[1]
A2.dim((q.x, q.y), (q.x, hit), 40.0, 90, (11, 0))

GAPS += [box(29.0, 24.3, 31.1, 25.2), box(16.0, 31, 16.95, 33.2), box(39.1, 47.6, 40.1, 49.4)]   # 尺寸數字
gap = unary_union(GAPS)
for q, lev, is_m in contours:           # 等高線遇註記斷開
    g = q.difference(gap)
    for p in getattr(g, "geoms", [g]):
        if p.length > 0.3:
            pl(p.coords, "C-TOPO-MAJR" if is_m else "C-TOPO", elevation=lev)
for q in slopes:
    g = q.difference(gap)
    for p in getattr(g, "geoms", [g]):
        if p.length > 0.1:
            ln(p.coords[0], p.coords[-1], "C-GRAD-SLOP")

# ═════════════ D-02 註記（1:100） ═════════════
xs = [PX0 - T - OH, PX0 - T, PX0, PX1, PX1 + T, PX1 + T + OH]
ys = [PY0 - T - OH, PY0 - T, PY0, PY1, PY1 + T, PY1 + T + OH]
sm = {0: (-6, 0), 1: (0, -4.8), 3: (0, -4.8), 4: (6, 0)}
A1.chain(xs, 4.5, at=ys[0], shifts=sm)
A1.dim((xs[0], ys[0]), (xs[5], ys[0]), 3.5)
A1.chain(ys, 28.4, 90, at=xs[0], shifts=sm)
A1.dim((xs[0], ys[0]), (xs[0], ys[5]), 27.0, 90)
A1.chain([PX0, X_NIN - DW / 2, X_NIN + DW / 2, lx0, lx1, PX1], 12.0, at=PY1, shifts={0: (-9, 0), 1: (0, -4.8), 3: (0, -4.8), 4: (-6, 0)})
A1.chain([PY0, Y_WIN - DW / 2, Y_WIN + DW / 2, PY1], 32.2, 90, at=PX0, shifts={1: (0, -4.8)})
A1.chain([PY0, yw0, yw1, PY1], 44.2, 90, at=PX1, shifts={1: (6, 0)})
A1.chain([PY0, YC, PY1], 43.2, 90, at=PX1, shifts={1: (-9, 0)})
A1.dim((PX0, PY0 + SUMP), (PX0 + SUMP, PY0 + SUMP), 7.5)
A1.dim((PX0 + SUMP, PY0), (PX0 + SUMP, PY0 + SUMP), 31.4, 90)
A1.chain([BX[0], BX[2], BX[2] + TBX], 12.5, at=BX[3] + TBX, shifts={1: (5, 0)})
A1.chain([BX[1] - TBX, BX[1], BX[3], BX[3] + TBX], 48.4, 90, at=BX[2] + TBX, shifts={0: (-5, 0), 2: (5, 0)})
PLV = [((36.5, 10.6), "池底 EL. 100.00")]
PLV.append(((36.5, 9.5), "沉砂面 EL. 100.50"))
PLV.append(((36.5, 8.4), "滯洪滿水位 EL. 102.30"))
PLV.append(((36.5, 7.3), "池頂（牆頂）EL. 103.00"))
PLV.append(((49.4, 12.2), "消能箱頂 EL. 101.30"))
PLV.append(((49.4, 11.3), "消能箱底 EL. 100.20"))
A1.call("集水坑 1.0×1.0×0.5\\P坑底 EL. 99.50", (30.95, 6.95), (33.6, 6.6))
A1.call("排放孔口 φ0.30\\P孔底 EL. 100.50", (45.1, 9.95), (47.9, 13.8))
A1.call("溢洪口 寬 3.00\\P堰頂 EL. 102.30", (45.15, 11.2), (46.3, 15.3))
A1.call("爬梯（寬 0.40，不銹鋼）\\P欄杆留活動門", (X_LAD, 13.83), (41.3, 18.0))
A1.call("欄杆 H = 1.10", (42.1, ry1), (42.5, 15.2))
A1.call("北入池口 溝底 EL. 102.40", (X_NIN, 14.15), (34.9, 17.5))
A1.call("西入池口\\P溝底 EL. 102.40", (29.85, Y_WIN), (26.7, 11.6))
A1.call("底版外緣（外伸 0.30）", (39, ys[0]), (40.0, 2.7))
A1.call("放流溝 淨寬 0.60\\P接既有野溪", (49.4, 8.8), (49.9, 6.4))
A1.call("消能箱（壁厚 0.20）", (46.9, 8.2), (47.3, 4.6))
for x, d in ((25.1, 1), (49.6, -1)):
    ln((x + d * .35, YC), (x + d * 1.1, YC), "G-TEXT")
for y, d in ((2.6, 1), (17.4, -1)):
    ln((PX0 + 0.5, y + d * .35), (PX0 + 0.5, y + d * 1.1), "G-TEXT")
MARKS = [((25.1, YC), 0, "A"), ((49.6, YC), 0, "A"), ((PX0 + .5, 2.6), 270, "B"), ((PX0 + .5, 17.4), 270, "B")]

# 水溝斷面詳圖（1:20）
def usec(x, w, h, t, name):
    y = 100.0
    c = [(x, y), (x + w + 2 * t, y), (x + w + 2 * t, y + t + h), (x + w + t, y + t + h), (x + w + t, y + t),
         (x + t, y + t), (x + t, y + t + h), (x, y + t + h)]
    poly(Polygon(c), "C-STRC"); hatch(Polygon(c), "ANSI31", 0.0125)
    poly(box(x - .05, y - .10, x + w + 2 * t + .05, y), "C-STRC-VIEW"); hatch(box(x - .05, y - .10, x + w + 2 * t + .05, y), "AR-SAND", 0.0012)
    for a, c2 in ((x - .28, x), (x + w + 2 * t, x + w + 2 * t + .28)):
        ln((a, y + t + h), (c2, y + t + h), "C-EXST")
    A20.chain([x, x + t, x + t + w, x + 2 * t + w], y + t + h + .12, at=y + t + h)
    A20.chain([y - .10, y, y + t, y + t + h], x + w + 2 * t + .20, 90, at=x + w + 2 * t + .05, shifts={0: (-6, 0), 1: (0, -4.8)})
    A20.text("溝底", (x + t + w / 2, y + t + .05), 2.5)
    A20.call("PC 墊層厚 0.10", (x + .1, y - .05), (x - .10, y - .20))
usec(300.75, DW, DH, DT, "")
usec(303.6, OW, ODH, ODT, "")

# ═════════════ A-A 剖面（y = 10，向北看） ═════════════
ax = lambda X: X + 100
EB, EP = EL_BOT - TB, EL_BOT - TB - TPC
ori0, ori1 = EL_SED, EL_SED + D_ORI
rc = unary_union([box(ax(xs[0]), EB, ax(xs[5]), EL_BOT), box(ax(xs[1]), EL_BOT, ax(PX0), EL_TOP), box(ax(PX1), EL_BOT, ax(xs[4]), ori0)])
rc2 = box(ax(PX1), ori1, ax(xs[4]), EL_FULL)
bxs = unary_union([box(ax(BX[0]), EL_BXF - .20, ax(BX[2] + TBX), EL_BXF), box(ax(BX[2]), EL_BXF, ax(BX[2] + TBX), EL_BXT)])
bxs = bxs.difference(rc.union(rc2))
pc = box(ax(xs[0]), EP, ax(xs[5]), EB)
for g in (rc, rc2, bxs):
    poly(g, "C-STRC"); hatch(g, "ANSI31", 0.05)
poly(pc, "C-STRC-VIEW"); hatch(pc, "AR-SAND", 0.005)
# 遠處可見：北牆頂、溢洪口側緣、北入池口、爬梯、欄杆
ln((ax(PX0), EL_TOP), (ax(X_NIN - .2), EL_TOP), "C-STRC-VIEW"); ln((ax(X_NIN + .2), EL_TOP), (ax(xs[4]), EL_TOP), "C-STRC-VIEW")
pl([(ax(X_NIN - .2), EL_TOP), (ax(X_NIN - .2), EL_IN), (ax(X_NIN + .2), EL_IN), (ax(X_NIN + .2), EL_TOP)], "C-STRC-VIEW")
ln((ax(PX1), EL_FULL), (ax(PX1), EL_TOP), "C-STRC-VIEW"); ln((ax(xs[4]), EL_FULL), (ax(xs[4]), EL_TOP), "C-STRC-VIEW")
ln((ax(BX[0]), EL_BXT), (ax(BX[2]), EL_BXT), "C-STRC-VIEW")
def rail_elev(us, fu, gap=None):
    for u in us:
        ln((fu(u), EL_TOP), (fu(u), EL_TOP + H_RAIL), "C-STRC-RAIL")
    seg = [(us[0], us[-1])] if gap is None else [(us[0], gap[0]), (gap[1], us[-1])]
    for a, c in seg:
        for h in (H_RAIL, 0.70, 0.35):
            ln((fu(a), EL_TOP + h), (fu(c), EL_TOP + h), "C-STRC-RAIL")
rail_elev(XN, ax, (G0, G1))
for x in (lx0, lx1):
    ln((ax(x), EL_BOT + .15), (ax(x), EL_TOP), "C-STRC-RAIL")
for z in np.arange(EL_BOT + .30, EL_TOP, .30):
    ln((ax(lx0), z), (ax(lx1), z), "C-STRC-RAIL")
# 西入池溝（y=13，遠處可見）與集水坑投影（視線後方）
pl([(ax(27.5), 102.82), (ax(xs[1]), 102.80)], "C-STRC-VIEW"); pl([(ax(27.5), 102.42 - DT), (ax(xs[1]), EL_IN - DT)], "C-STRC-VIEW")
ln((ax(27.5), 102.82), (ax(27.5), 102.42 - DT), "C-STRC-VIEW")
pl([(ax(PX0), EL_BOT), (ax(PX0), EL_BOT - D_SUMP), (ax(PX0 + SUMP), EL_BOT - D_SUMP), (ax(PX0 + SUMP), EL_BOT)], "C-STRC-HIDN")
ln((ax(PX0), EL_SED), (ax(PX1), EL_SED), "C-WATR"); ln((ax(PX0), EL_FULL), (ax(PX1), EL_FULL), "C-WATR")
ln((ax(PX1) - .5, EL_SED + .15), (ax(xs[4]) + .5, EL_SED + .15), "C-CNTR")
def ground(us, fu, xy):
    pl([(fu(u), gz(*xy(u))) for u in us], "C-EXST")
ground(np.arange(23.5, xs[1] + .01, .62), ax, lambda u: (u, YC)); ground(np.linspace(BX[2] + TBX, 52.5, 12), ax, lambda u: (u, YC))
# 尺寸
A1.chain([ax(x) for x in xs], 98.3, at=EP, shifts=sm); A1.dim((ax(xs[0]), EP), (ax(xs[5]), EP), 97.4)
A1.chain([EL_BOT, EL_SED, EL_FULL, EL_TOP], ax(36.2), 90, at=ax(36.2), shifts={0: (0.8, -4.8)})
A1.dim((ax(37.4), EL_BOT), (ax(37.4), EL_TOP), ax(37.4), 90)
A1.chain([EP, EB, EL_BOT], ax(28.7), 90, at=ax(xs[0]), shifts={0: (-5, 0), 1: (5.5, 0)})
A1.dim((ax(rx0), EL_TOP), (ax(rx0), EL_TOP + H_RAIL), ax(29.0), 90)
A1.chain([ori0, ori1], ax(44.3), 90, at=ax(PX1), shifts={0: (5, 0)})
A1.chain([ax(BX[0]), ax(BX[2]), ax(BX[2] + TBX)], 99.2, at=EL_BXF - .2, shifts={1: (5, 0)})
# 高程
A1.level((ax(41.0), EL_BOT), "池底 100.00")
A1.level((ax(41.0), EL_SED), "沉砂面 100.50")
A1.level((ax(41.0), EL_FULL), "滿水位 102.30", water=True)
A1.level((ax(28.0), EL_TOP), "池頂 EL. 103.00", left=True)
ln((ax(28.2), EL_TOP), (ax(xs[1]) - .1, EL_TOP), "G-TEXT")
A1.level((ax(27.6), EL_BOT), "池底 EL. 100.00", left=True)
A1.call("底版底 EL. 99.60", (ax(xs[0]), EB), (ax(27.9), 99.3))
A1.call("PC 墊層厚 0.10，底 EL. 99.50", (ax(38.6), EP + .05), (ax(39.2), 98.95))
A1.call("溢洪口堰頂 EL. 102.30\\P寬 3.00", (ax(45.2), EL_FULL), (ax(46.6), 103.3))
A1.call("孔口 φ0.30\\P孔底 EL. 100.50", (ax(45.32), EL_SED + .05), (ax(49.0), 100.35))
A1.call("消能箱頂 EL. 101.30", (ax(46.9), EL_BXT), (ax(47.9), 102.0))
A1.call("箱底 EL. 100.20", (ax(46.3), EL_BXF), (ax(49.0), 99.25))
A1.call("北入池口（後方）\\P溝底 EL. 102.40", (ax(X_NIN + .15), EL_IN), (ax(33.1), 101.5))
A1.call("爬梯", (ax(lx1), 101.6), (ax(41.3), 101.6))
A1.call("欄杆 H = 1.10", (ax(42.8), EL_TOP + H_RAIL), (ax(43.6), 104.7))
A1.call("集水坑（投影）", (ax(PX0 + SUMP), 99.55), (ax(32.4), 98.9))
A1.call("RC 牆厚 0.30", (ax(29.75), 100.9), (ax(28.5), 100.85))
A1.text("西入池溝", (ax(28.6), 102.55), 2.3)
A1.text("現況地盤線", (ax(25.0), gz(25, 10) - .32), 2.5); A1.text("現況地盤線", (ax(50.6), gz(50.6, 10) + .3), 2.5)

# ═════════════ B-B 剖面（x = 30.5，向東看，左為北） ═════════════
by = lambda Y: 220 - Y
R = lambda y0, z0, y1, z1: box(min(by(y0), by(y1)), z0, max(by(y0), by(y1)), z1)
EST, ESB = EL_BOT - D_SUMP, EL_BOT - D_SUMP - TB
ys_n = PY0 + SUMP + T
rc = unary_union([R(ys[0], EB, ys[5], EL_BOT), R(ys[1], EL_BOT, PY0, EL_TOP), R(PY1, EL_BOT, ys[4], EL_TOP), R(ys[0], ESB, ys_n, EL_BOT)])
rc = rc.difference(R(PY0, EST, PY0 + SUMP, EL_BOT))
pc = unary_union([R(ys_n, EP, ys[5], EB), R(ys[0], ESB - TPC, ys_n, ESB)])
poly(rc, "C-STRC"); hatch(rc, "ANSI31", 0.05)
poly(pc, "C-STRC-VIEW"); hatch(pc, "AR-SAND", 0.005)
pl([(by(PY1), EL_TOP), (by(yw1), EL_TOP), (by(yw1), EL_FULL), (by(yw0), EL_FULL), (by(yw0), EL_TOP), (by(PY0), EL_TOP)], "C-STRC-VIEW")
msp.add_circle((by(YC), EL_SED + D_ORI / 2), D_ORI / 2, dxfattribs=dict(layer="C-STRC-VIEW"))
ln((by(YC), 100.3), (by(YC), 104.4), "C-CNTR"); ln((by(YC) - .35, 100.65), (by(YC) + .35, 100.65), "C-CNTR")
rail_elev(YE, by)
# 爬梯側視（北牆，後方）
ln((by(PY1 - .18), EL_BOT + .15), (by(PY1 - .18), EL_TOP), "C-STRC-RAIL")
for z in np.arange(EL_BOT + .30, EL_TOP, .60):
    ln((by(PY1 - .18), z), (by(PY1), z), "C-STRC-RAIL")
ln((by(PY1), EL_SED), (by(PY0), EL_SED), "C-WATR"); ln((by(PY1), EL_FULL), (by(PY0), EL_FULL), "C-WATR")
xb = PX0 + .5
ground(np.linspace(ys[4], 17.6, 8), by, lambda u: (xb, u)); ground(np.linspace(2.4, ys[1], 8), by, lambda u: (xb, u))
A1.chain([by(y) for y in ys[::-1]], 98.0, at=EP, shifts=sm); A1.dim((by(ys[5]), EP), (by(ys[0]), EP), 97.2)
A1.chain([by(PY0 + SUMP), by(PY0)], 100.2, at=EL_BOT, shifts={0: (0, -4.0)})
A1.chain([ESB - TPC, ESB, EST, EL_BOT], by(4.1), 90, at=by(ys[0]), shifts={0: (-5, 0), 1: (0, -4.8)})
A1.chain([EL_BOT, EL_SED, EL_FULL, EL_TOP], by(11.85), 90, at=by(11.85), shifts={0: (0.8, -4.8)})
A1.dim((by(rx1 * 0 + ry0), EL_TOP), (by(ry0), EL_TOP + H_RAIL), by(5.0), 90)
A1.dim((by(yw1), EL_TOP), (by(yw0), EL_TOP), 104.7)
A1.dim((by(PY1 + T), EL_BOT), (by(PY1 + T), EL_TOP), by(15.2), 90, (-6, 0))
A1.level((by(7.3), EL_FULL), "", water=True)
A1.call("滿水位 EL. 102.30", (by(9.5), EL_FULL), (by(9.2), 101.95))
A1.level((by(9.3), EL_SED), "沉砂面 100.50")
A1.call("孔口 φ0.30\\P孔底 EL. 100.50", (by(9.9), 100.75), (by(9.2), 101.32))
A1.text("溢洪口", (by(YC) + .8, 102.75), 2.5)
A1.call("爬梯", (by(13.82), 101.6), (by(13.5), 101.6))
A1.call("池頂 103.00", (by(14.2), EL_TOP), (by(15.1), 104.0))
A1.level((by(11.2), EL_BOT), "池底 100.00")
A1.call("集水坑底 EL. 99.50", (by(6.5), EST), (by(8.0), 98.75))
A1.call("底版底 99.60", (by(ys[5]), EB), (by(14.9), 99.2))
A1.text("現況\\P地盤線", (by(16.7), gz(xb, 16.7) - .55), 2.5); A1.text("現況\\P地盤線", (by(3.0), gz(xb, 3.0) + .55), 2.5)
A1.text("北", (by(17.3), 105.1), 3.5); A1.text("南", (by(2.6), 105.1), 3.5)

# ═════════════ 放流溝縱斷面（展開） ═════════════
sx = lambda s: 243 + s
inv = lambda s: OUTLET[0][2] - s * SLOPE_OUT
oL = LineString([(p[0], p[1]) for p in OUTLET])
def at_s(s):
    p = oL.interpolate(min(s, oL.length))
    if s > S2:
        d = Vec2(9.2, -3.96).normalize(s - S2); return (p.x + d.x, p.y + d.y)
    return (p.x, p.y)
floor = Polygon([(sx(-1.7), 100.0), (sx(0), 100.0), (sx(0), inv(0) - ODT), (sx(S2), inv(S2) - ODT), (sx(S2), inv(S2)), (sx(0), inv(0)), (sx(-1.7), inv(0))])
poly(floor, "C-STRC"); hatch(floor, "ANSI31", 0.05)
ln((sx(0), inv(0) + ODH), (sx(S2), inv(S2) + ODH), "C-STRC-VIEW"); ln((sx(S2), inv(S2)), (sx(S2), inv(S2) + ODH), "C-STRC-VIEW")
pl([(sx(-1.7), EL_BXF), (sx(-1.7), EL_BXT), (sx(0), EL_BXT), (sx(0), inv(0))], "C-STRC-VIEW")
ln((sx(-.2), EL_BXF), (sx(-.2), EL_BXT), "C-STRC-VIEW")
ground(np.linspace(0, S2, 14), sx, at_s)
pl([(sx(S2), gz(*at_s(S2))), (sx(S2) + .15, EL_STREAM), (sx(S2) + 1.55, EL_STREAM), (sx(S2) + 1.75, gz(*at_s(S2 + 1.75)))], "C-EXST")
sb = oL.project(oL.intersection(bnd.exterior))
ln((sx(sb), 98.9), (sx(sb), 101.6), "C-BNDY"); A1.text("基地界線", (sx(sb), 101.85), 2.5)
A1.dim((sx(0), 100), (sx(S1), 99.8), 98.0); A1.dim((sx(S1), 99.8), (sx(S2), 99.05), 98.0)
A1.call("溝底 EL. 100.20", (sx(0.05), 100.20), (sx(1.0), 101.9))
A1.call(f"轉折 溝底 EL. {OUTLET[1][2]:.2f}", (sx(S1), OUTLET[1][2]), (sx(3.7), 101.35))
A1.call("溝底 EL. 99.20", (sx(S2), 99.20), (sx(11.6), 98.55))
A1.text("溪底約\\P99.0", (sx(S2) + .85, 98.5), 2.5)
A1.text("消能箱", (sx(-.85), 101.6), 2.5)
A1.text("現況地盤線", (sx(8.3), 100.75), 2.5); A1.text(f"i = {SLOPE_OUT * 100:.1f}%", (sx(6.2), 99.1), 2.5)
A1.block("FLOW", (sx(6.5), inv(6.5) + .25), "C-WATR-FLOW", -math.degrees(math.atan(SLOPE_OUT)))

# ═════════════ 圖紙空間 ═════════════
COLX = 330.0
def wrap(t, h=2.3, w=77.0):
    """依估計字寬先斷行，避免中英混排在不同軟體折行不一。"""
    out = []
    for para in t.split("\\P"):
        if para.startswith("{"):
            out.append(para); continue
        toks = re.findall(r"[\x21-\x7e²³φ×]+[，。、；）]?| |.[，。、；）]?", para)
        cur, cw = "", 0
        for k in toks:
            kw = sum(1.42 if ord(c) > 0x2E80 else 0.42 if c in " .,:;()/" else 0.8 for c in k) * h
            if cw + kw > w and cur:
                out.append(cur); cur, cw = "    ", 0.42 * h * 4
                if k == " ": continue
            cur += k; cw += kw
        out.append(cur)
    return "\\P".join(out)

def sheet(name, vps, att, notes, ytop, column):
    lay = doc.layouts.new(name)
    lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    lay.dxf.layout_flags = 0 if lay.dxf.hasattr("layout_flags") else None
    lay.dxf.paper_size = "ISO_full_bleed_A3_(420.00_x_297.00_MM)"
    pl([(5, 5), (415, 5), (415, 292), (5, 292)], "G-FRAM", True, lay)
    ln((COLX, 5), (COLX, 292), "G-FRAM", lay)
    for (x0, y0, x1, y1), ctr, sc, frz in vps:
        vh = (y1 - y0) * sc / 1000
        v = lay.add_viewport(((x0 + x1) / 2, (y0 + y1) / 2), (x1 - x0, y1 - y0), ctr, vh, dxfattribs=dict(layer="G-VPRT"))
        v.dxf.flags = v.dxf.flags | 16384            # 鎖定視埠比例
        v.frozen_layers = frz
    r = lay.add_blockref("TITLEBLOCK", (COLX, 5), dxfattribs=dict(layer="G-FRAM"))
    r.add_auto_attribs(dict(工程名稱="山坡地小型開發 滯洪沉砂池與排水配置", 版次="A（初稿）", 單位="公尺 (m)", 日期="2026-12-27",
                            紙張="A3 橫式", 設計="", 審核="", 座標="假設座標系，Y 向北", 檔案="output.dxf", **att))
    for a in r.attribs:
        a.dxf.layer = "G-TEXT"
        if a.dxf.tag == "圖名1" and not att["圖名2"]:
            a.set_placement((COLX + 48, 5 + 52.5), align=TA.MIDDLE_CENTER)
    column(lay)
    m = lay.add_mtext(wrap(notes), dxfattribs=dict(layer="G-TEXT", style=FONT, char_height=2.3, attachment_point=1, insert=(COLX + 3, ytop), width=84))
    m.dxf.line_spacing_factor = 1.0
    return lay

def ptxt(lay, t, at, h=2.5, al=TA.MIDDLE_LEFT):
    lay.add_text(t, height=h, dxfattribs=dict(layer="G-TEXT", style=FONT)).set_placement(at, align=al)

def title(lay, t, s, at):
    r = lay.add_blockref("VIEW_TITLE", at, dxfattribs=dict(layer="G-TEXT"))
    r.add_auto_attribs(dict(TITLE=t, SCALE=s))
    for a in r.attribs: a.dxf.layer = "G-TEXT"

AREA = (PX1 - PX0) * (PY1 - PY0)
V_DET, V_SED = AREA * (EL_FULL - EL_SED), AREA * (EL_SED - EL_BOT)

def col1(lay):
    lay.add_blockref("NORTH", (COLX + 14, 273), dxfattribs=dict(layer="G-TEXT"))
    ptxt(lay, "圖例", (COLX + 33, 285), 3.5)
    y0 = 278
    items = [("C-TOPO", "原地形等高線（0.5 m）"), ("C-TOPO-MAJR", "計曲線（2.5 m）"), ("C-BNDY", "基地界線"),
             ("C-GRAD", "平台、坡頂、坡趾線"), ("slope", "示坡線（長端接低側）"), ("ditch", "U 型溝與流向"),
             ("C-STRC", "新設構造物"), ("C-STRC-HIDN", "底版外緣（隱藏線）"), ("C-EXST", "既有野溪（示意）")]
    for i, (l, t) in enumerate(items):
        y = y0 - i * 6
        a, c = COLX + 33, COLX + 47
        if l == "slope":
            for j in range(6):
                ln((a + 1 + j * 2.4, y + 2), (a + 1 + j * 2.4, y + (-2 if j % 2 == 0 else .2)), "C-GRAD-SLOP", lay)
            t = "示坡線（由高側畫起）"
        elif l == "ditch":
            for d in (-1.6, -1, 1, 1.6): ln((a, y + d), (c, y + d), "C-DRAN", lay)
            lay.add_blockref("FLOW", (a + 7.5, y), dxfattribs=dict(layer="C-WATR-FLOW"))
        else:
            ln((a, y), (c, y), l, lay, ltscale=8)
        ptxt(lay, t, (c + 2, y), 2.3)

N1 = ("{\\H3.5;說明}\\P"
      "1. 單位 m；假設座標系，Y 向上為北；高程同 topo.csv。\\P"
      "2. 等高線由 154 個測點內插；平台與坡面範圍內仍畫原地形。\\P"
      "3. 坡面 挖方 1:1.0、填方 1:1.5，坡頂坡趾為與原地形交線，角隅為圓錐坡。\\P"
      "4. 截水溝外緣距挖方坡頂淨距 1.0 m 以上。\\P"
      "5. 截水溝、側溝淨寬 0.40、淨深 0.40、壁厚 0.12；放流溝淨寬 0.60，淨深 0.60、壁厚 0.15 為假設。\\P"
      "6. 既有野溪未在測點中，位置與溪底高程待補測。放流溝 x > 57 段在界外，須取得同意。\\P"
      "{\\H3.5;待設計者決定}\\P"
      f"A. 滯洪體積 {V_DET:.0f} m³ < 需要 230 m³，不足 {V_REQ - V_DET:.0f} m³。\\P"
      "B. 孔口 φ0.30 滿水位出流 0.241 cms，大於開發前 0.098 cms。\\P"
      "本圖依指定尺寸繪製，未自行更改，詳 notes.md。")
FZ_PLAN = ["G-TEXT", "G-DIMS"]
FZ_DET = ["G-TEXT-PLAN", "G-DIMS-PLAN", "C-TOPO", "C-TOPO-MAJR", "C-BNDY", "C-GRAD", "C-GRAD-SLOP"]
sheet("D-01 排水與水土保持設施配置平面圖", [((5, 5, COLX, 292), (30.5, 29.5), 200, FZ_PLAN)],
      dict(圖號="D-01", 比例="1:200", 圖名1="排水與水土保持設施", 圖名2="配置平面圖"), N1, 219, col1)

VC2 = (39.0, 9.6)
def col2(lay):
    lay.add_blockref("NORTH", (COLX + 42, 272), dxfattribs=dict(layer="G-TEXT"))
    title(lay, "滯洪沉砂池平面圖", "S = 1:100", (150, 103))
    title(lay, "截水溝、側溝斷面", "S = 1:20", (62, 16))
    title(lay, "放流溝斷面", "S = 1:20", (212, 16))
    ln((5, 93), (COLX, 93), "G-FRAM-THIN", lay)
    m2p = lambda p: (167.5 + (p[0] - VC2[0]) * 10, 192.5 + (p[1] - VC2[1]) * 10)   # 模型座標換到本圖紙面
    for at, t in PLV:
        lay.add_blockref("LEVEL", m2p(at), dxfattribs=dict(layer="G-TEXT")).add_auto_attribs(dict(EL=t))
    for at, rot, no in MARKS:
        r = lay.add_blockref("SECTION_MARK", m2p(at), dxfattribs=dict(layer="G-TEXT", rotation=rot))
        r.add_auto_attribs(dict(NO=no)); r.attribs[0].dxf.rotation = 0
    for r in lay.query("INSERT"):
        for a in r.attribs: a.dxf.layer = "G-TEXT"
N2 = ("{\\H3.5;說明}\\P"
      "1. 單位 m；座標與配置平面圖相同。\\P"
      "2. 內淨 15.00×8.00；內牆角 (30, 6)、(45, 14)。\\P"
      "3. 入池口為牆頂缺口，寬 0.40，溝底 EL. 102.40，高於滿水位 0.10 m。\\P"
      "4. 溢洪口上方欄杆連續，不得加密網以免阻水。\\P"
      "5. 消能箱、放流溝淨深與壁厚為本圖假設，配筋與穩定分析未包含。\\P"
      "{\\H3.5;容量檢核}\\P"
      f"池內淨面積 = 15.0×8.0 = {AREA:.0f} m²\\P"
      f"沉砂 {AREA:.0f}×0.50 = {V_SED:.0f} m³ ≥ 55 m³　可\\P"
      f"滯洪 {AREA:.0f}×1.80 = {V_DET:.0f} m³ < 230 m³　不足 14 m³\\P"
      "{\\H3.5;出流檢核}\\P"
      "孔口 φ0.30（C = 0.6，水頭 1.65）\\PQ = 0.241 cms > 0.098 cms　不符\\P"
      "溢洪口 0.182 cms（C = 1.84）\\P堰上水深 0.10 m，剩餘出水高 0.60 m　可\\P"
      "不符項目待設計者決定，詳 notes.md。")
sheet("D-02 滯洪沉砂池平面圖", [((5, 93, COLX, 292), VC2, 100, FZ_DET), ((5, 5, COLX, 93), (303.25, 100.18), 20, [])],
      dict(圖號="D-02", 比例="1:100、1:20", 圖名1="滯洪沉砂池平面圖", 圖名2=""), N2, 254, col2)

def col3(lay):
    title(lay, "A-A 剖面圖", "S = 1:100", (150, 166))
    title(lay, "B-B 剖面圖", "S = 1:100", (85, 20))
    title(lay, "放流溝縱斷面圖", "S = 1:100（縱橫同比例）", (248, 20))
    ptxt(lay, "材料圖例", (COLX + 3, 118), 3.5)
    for y, t, pat, sc in ((104, "鋼筋混凝土", "ANSI31", 0.5), (92, "PC 墊層", "AR-SAND", 0.05)):
        q = [(COLX + 4, y), (COLX + 24, y), (COLX + 24, y + 8), (COLX + 4, y + 8)]
        e = pl(q, "C-STRC-VIEW", True, lay)
        h = lay.add_hatch(dxfattribs=dict(layer="G-HATC")); h.set_pattern_fill(pat, color=256, scale=sc)
        h.associate(h.paths.add_polyline_path(q, is_closed=True, flags=1), [e])
        ptxt(lay, t, (COLX + 28, y + 4))
N3 = ("{\\H3.5;說明}\\P"
      "1. 單位 m；高程同 topo.csv 基準。\\P"
      "2. A-A 切 y = 10（孔口與溢洪口中心），向北看；B-B 切 x = 30.5（集水坑），向東看。剖切位置見 D-02。\\P"
      "3. 底版厚 0.40、牆厚 0.30、底版外伸 0.30、PC 墊層 0.10。\\P"
      "4. 集水坑處底版降低，坑壁厚 0.30、坑底版厚 0.40（假設）。\\P"
      "5. 沉砂面 EL. 100.50 與孔底同高；滯洪滿水位 EL. 102.30 與堰頂同高。\\P"
      "6. 欄杆高 1.10 m；爬梯由池頂至池底，踏階間距 0.30（假設）。\\P"
      "7. 放流溝縱斷面沿溝中心展開；野溪斷面為示意。\\P"
      "8. 配筋、抗浮與土壓穩定分析未包含。")
sheet("D-03 A-A、B-B 剖面圖", [((5, 155, COLX, 292), (138.2, 101.4), 100, []), ((5, 5, 164, 155), (210.1, 100.6), 100, []),
                          ((164, 5, COLX, 155), (sx(6.55), 100.2), 100, [])],
      dict(圖號="D-03", 比例="1:100", 圖名1="A-A、B-B 剖面圖", 圖名2=""), N3, 284, col3)
doc.layouts.delete("Layout1")
doc.header["$TILEMODE"] = 0
doc.layouts.set_active_layout("D-01 排水與水土保持設施配置平面圖")
doc.set_modelspace_vport(height=75, center=(30, 30))

# ═════════════ 檢核數字（抄到 notes.md） ═════════════
def report():
    g = 9.81
    q = lambda d, wl: 0.6 * math.pi * d * d / 4 * math.sqrt(2 * g * (wl - EL_SED - d / 2))
    print(f"滯洪 {V_DET:.1f}/{V_REQ}  沉砂 {V_SED:.1f}/{VS_REQ}  需要滯洪深 {V_REQ / AREA:.3f}")
    print("孔口滿水位出流", {d: round(q(d, EL_FULL), 4) for d in (.30, .20, .19, .18)})
    print("φ0.30 出流 0.182 時水位", EL_SED + .15 + (QIN / (0.6 * math.pi * .09 / 4)) ** 2 / 2 / g,
          " 0.098 時", EL_SED + .15 + (QOUT / (0.6 * math.pi * .09 / 4)) ** 2 / 2 / g)
    print("堰上水深", (QIN / 1.84 / W_WEIR) ** (2 / 3))
    def man(Q, w, S, n=0.015):
        a, c = 0, 3
        for _ in range(60):
            m = (a + c) / 2; A = w * m
            a, c = (m, c) if A * (A / (w + 2 * m)) ** (2 / 3) * S ** .5 / n < Q else (a, m)
        return a, Q / w / a
    for nme, cl, w, dep in (("西溝", DITCH_W, DW, DH), ("東溝", DITCH_E, DW, DH), ("放流溝", OUTLET, OW, ODH)):
        for a, c in zip(cl, cl[1:]):
            L = math.dist(a[:2], c[:2]); S = (a[2] - c[2]) / L; y, v = man(QIN, w, S)
            print(f"{nme} {a}->{c} L={L:.2f} i={S * 100:.2f}% 水深={y:.2f} v={v:.1f} 地面 {gz(*a[:2]):.2f}->{gz(*c[:2]):.2f} 溝頂 {a[2] + dep:.2f}->{c[2] + dep:.2f}")
    print("坡頂-溝淨距", crest.distance(dz), " 坡趾-溝", toe.distance(dz), " 坡趾-池", toe.distance(wall_o))
    print("最大淨距(北段)", max(Point(p).distance(dz) for p in crest.coords if p[1] > 44))
    print("界內?", bnd.contains(dz), bnd.contains(base_o), "坡頂在界內", bnd.contains(crest), "出界里程", sb, at_s(sb), S2)
    # 土方（0.1 m 網格）
    h = .1; X, Y = np.meshgrid(np.arange(8, 53, h) + h / 2, np.arange(15, 48, h) + h / 2)
    D = np.hypot(np.maximum(np.maximum(X0 - X, X - X1), 0), np.maximum(np.maximum(Y0 - Y, Y - Y1), 0))
    Z = surf(X, Y) - EL_PLAT
    print("挖方", np.maximum(Z - D / N_CUT, 0).sum() * h * h, "填方", np.maximum(-Z - D / N_FILL, 0).sum() * h * h)

if __name__ == "__main__":
    report()
    a = doc.audit()
    print("audit errors", len(a.errors), "fixes", len(a.fixes))
    doc.saveas(HERE / "output.dxf")
