# -*- coding: utf-8 -*-
"""兩層自用住宅 平面圖/剖面圖/門窗表 -> output.dxf
單位 mm，模型空間 1:1。各圖在模型空間的原點見 ORG。用法：python draw.py"""
import math
from collections import Counter
from pathlib import Path
import ezdxf
from ezdxf import units
from ezdxf.enums import TextEntityAlignment as TA
from shapely.geometry import box, Polygon, LineString
from shapely.ops import unary_union

DATE = "2026-12-27"
OUT = Path(__file__).resolve().parent / "output.dxf"

# ------------------------------------------------------------------ 設計參數
W, L = 9000, 12000
GX = {"X1": 0, "X2": 4500, "X3": 9000}
GY = {"Y1": 0, "Y2": 4000, "Y3": 8000, "Y4": 12000}
COL, TE, TI = 400, 150, 120
H1, H2, HP, SLAB, GL = 3400, 3200, 1100, 150, -450
FL2, RFL = H1, H1 + H2
TOP = RFL + HP
# 樓梯
NR, N1 = 19, 10                   # 總級數（級高數）、第一段級數
RISER, TREAD = H1 / NR, 270
LAND, FW, GAP = 1200, 1000, 100   # 平台深、梯段寬、梯井
SX0 = TE; SXL = SX0 + LAND        # 平台內緣 x
SXF = SXL + (N1 - 1) * TREAD      # 第一級起步 x
SX2 = SXL + (NR - N1 - 1) * TREAD # 二樓樓板邊 x
SY0 = 5070; SY1 = SY0 + FW; SY2 = SY1 + GAP; SY3 = SY2 + FW
ZL = N1 * RISER
CUT_Y = 5600                      # A-A 剖切位置
BW, BD = 300, 600                 # 梁（假設）
assert RISER <= 180 and TREAD >= 260 and FW >= 900 and LAND >= 900

ORG = {"1F": (0, 0), "2F": (20000, 0), "SEC": (40000, 0), "SCH": (60000, 0)}

# 門窗型式：寬, 高, 窗台高, 型式, 材質, 備註
WT = {
    "W1": (2400, 1500, 900, "橫拉窗（二扇）", "鋁框＋複層玻璃", ""),
    "W2": (1800, 1500, 900, "橫拉窗（二扇）", "鋁框＋複層玻璃", ""),
    "W3": (1500, 1500, 900, "橫拉窗（二扇）", "鋁框＋複層玻璃", ""),
    "W4": (1800, 1200, 1200, "橫拉窗（二扇）", "鋁框＋複層玻璃", "窗台高過流理台"),
    "W5": (900, 600, 1800, "推射窗", "鋁框＋霧面玻璃", "高窗，遮視線"),
    "W6": (1500, 1200, 900, "固定窗", "鋁框＋膠合玻璃", "窗台高自 2FL 起算，距梯平台 2.51 m"),
}
DT = {
    "D1": (1100, 2300, 0, "單開門（內開）", "鋼製玄關門", "大門"),
    "D2": (900, 2100, 0, "單開門（內開）", "木質門", "臥室"),
    "D3": (1000, 2100, 0, "單開門（外開）", "防水塑鋼門", "淨寬約 880，大於 800"),
    "D4": (800, 2100, 0, "單開門（內開）", "防水塑鋼門", "淨寬約 680"),
}
# 窗：型式, 牆面, 起點座標, 編號標籤沿牆偏移, 空間
WINS = {
    "1F": [("W1", "S", 1000, 0, "客廳"), ("W3", "S", 6650, 0, "孝親房"),
           ("W2", "W", 1400, 0, "客廳"), ("W2", "W", 8800, 0, "餐廳"),
           ("W2", "N", 1400, 0, "餐廳"), ("W4", "N", 5600, 0, "廚房"),
           ("W3", "E", 1400, 0, "孝親房"), ("W5", "E", 5150, 600, "浴室"), ("W5", "E", 6800, 0, "洗衣間")],
    "2F": [("W1", "S", 1000, 0, "主臥室"), ("W5", "S", 4870, 0, "主臥浴室"), ("W3", "S", 6650, 0, "臥室1"),
           ("W2", "W", 1400, 0, "主臥室"), ("W6", "W", 5370, 700, "樓梯"), ("W2", "W", 8800, 0, "臥室2"),
           ("W2", "N", 1400, 0, "臥室2"), ("W2", "N", 5600, 0, "家庭室"),
           ("W3", "E", 1400, 0, "臥室1"), ("W5", "E", 5150, 600, "共用浴室"), ("W5", "E", 6800, 0, "儲藏室"),
           ("W2", "E", 9100, 0, "家庭室")],
}
# 門：型式, 鉸鏈點, 關門時門扇方向(度), 開啟旋向(+1 逆時針/-1 順時針), 開口矩形, 標籤位置, 空間
DOORS = {
    "1F": [("D1", (5950, 150), 180, -1, (4850, 0, 5950, 150), (5050, 1450), "玄關"),
           ("D2", (6200, 4250), 270, 1, (6080, 3350, 6200, 4250), (5700, 3580), "孝親房"),
           ("D3", (6080, 5520), 270, -1, (6080, 4520, 6200, 5520), (5080, 4560), "浴室"),
           ("D4", (6200, 6450), 90, -1, (6080, 6450, 6200, 7250), (5700, 7000), "洗衣間")],
    "2F": [("D2", (4440, 3750), 270, -1, (4440, 2850, 4560, 3750), (4980, 3250), "主臥室"),
           ("D4", (4560, 2600), 270, 1, (4440, 1800, 4560, 2600), (4060, 2200), "主臥浴室"),
           ("D2", (6200, 4250), 270, 1, (6080, 3350, 6200, 4250), (5700, 3580), "臥室1"),
           ("D4", (6200, 4560), 90, -1, (6080, 4560, 6200, 5360), (5700, 4960), "共用浴室"),
           ("D4", (6200, 6450), 90, -1, (6080, 6450, 6200, 7250), (5700, 6850), "儲藏室"),
           ("D2", (4440, 8250), 90, 1, (4440, 8250, 4560, 9150), (4980, 8700), "臥室2")],
}
IW = [(150, 4950, 4560, 5070), (150, 7170, 4560, 7290), (4440, 4200, 4560, 5070), (4440, 7170, 4560, 7800),
      (6080, 150, 6200, 8060), (6200, 4340, 8850, 4460), (6200, 6160, 8850, 6280), (6080, 7940, 8850, 8060)]
WALLS = {"1F": IW + [(4440, 150, 4560, 2600)],
         "2F": IW + [(4440, 150, 4560, 3800), (4560, 2700, 6080, 2820), (4440, 8200, 4560, 11850)]}
# 房間：名稱, 範圍, 標籤位置, 需求
ROOMS = {
    "1F": [("玄關", [(4560, 150, 6080, 2600)], (5540, 2150), ""),
           ("客廳", [(150, 150, 4440, 4950)], (2900, 3480), "≥ 20"),
           ("餐廳", [(150, 7290, 4500, 11850)], (2250, 8480), ""),
           ("廚房", [(4500, 8060, 8850, 11850)], (6700, 8700), ""),
           ("孝親房", [(6200, 150, 8850, 4340)], (7700, 1150), "≥ 10"),
           ("浴室", [(6200, 4460, 8850, 6160)], (7050, 5000), "≥ 3.5"),
           ("洗衣間", [(6200, 6280, 8850, 7940)], (7650, 7400), ""),
           ("走道", [(4560, 2600, 6080, 8060), (SXF, SY0, 4560, SY3)], (5600, 6050), "")],
    "2F": [("主臥室", [(150, 150, 4440, 4950)], (2300, 1300), "≥ 14"),
           ("主臥浴室", [(4560, 150, 6080, 2700)], None, ""),
           ("臥室1", [(6200, 150, 8850, 4340)], (7700, 1150), "≥ 9"),
           ("臥室2", [(150, 7290, 4440, 11850)], (2100, 10300), "≥ 9"),
           ("共用浴室", [(6200, 4460, 8850, 6160)], None, ""),
           ("儲藏室", [(6200, 6280, 8850, 7940)], (7650, 7400), ""),
           ("家庭室", [(4560, 8060, 8850, 11850)], (6400, 8900), ""),
           ("走道", [(4560, 2820, 6080, 8060), (SX2, SY0, 4560, SY3)], (5480, 6050), "淨寬 ≥ 1.0 m")],
}
ROOMS["2F"][1] = ("主臥浴室", [(4560, 150, 6080, 2700)], (5320, 700), "")
ROOMS["2F"][4] = ("共用浴室", [(6200, 4460, 8850, 6160)], (7500, 4960), "")

# ------------------------------------------------------------------ 檔案、圖層、樣式
doc = ezdxf.new("R2018", setup=False)
doc.units = units.MM
doc.header["$MEASUREMENT"] = 1
doc.header["$LUNITS"] = 2
doc.header["$LUPREC"] = 1
doc.header["$LTSCALE"] = 100      # 線型以紙上 mm 定義 × 100，模型空間與 1:100 視埠都正確
doc.header["$PSLTSCALE"] = 0
doc.header["$LWDISPLAY"] = 1
msp = doc.modelspace()
doc.linetypes.add("CENTER", [22, 14, -3, 2, -3], description="中心線 ____ _ ____")
doc.linetypes.add("DASHED", [4.5, 3, -1.5], description="虛線 __ __ __")

LAYERS = [("A-WALL", 7, 50, 0, "牆"), ("A-COLS", 7, 50, 0, "柱"), ("A-DOOR", 30, 25, 0, "門"),
          ("A-WIND", 150, 25, 0, "窗"), ("A-STRS", 94, 25, 0, "樓梯"), ("A-FURN", 252, 13, 0, "家具、衛浴設備"),
          ("S-GRID", 1, 13, "CENTER", "軸線、軸號"), ("C-EXST", 34, 18, "DASHED", "現況地盤線"),
          ("G-HATC", 8, 9, 0, "剖面填充"), ("G-DIMS", 174, 18, 0, "尺寸"), ("G-TEXT", 7, 18, 0, "文字、引線、高程標"),
          ("G-FRAM", 7, 50, 0, "圖框、圖簽"), ("G-VPRT", 8, 9, 0, "視埠框（不出圖）"),
          # 以下為新增
          ("A-SLAB", 7, 50, 0, "剖到的樓板、梁、樓梯版（新增）"), ("A-FLOR", 8, 18, 0, "地坪線、室外平台（新增）"),
          ("A-STRS-HIDN", 94, 13, "DASHED", "剖切面以上的樓梯（新增）"), ("A-ELEV", 8, 13, 0, "剖面後方看到的線（新增）"),
          ("G-SECT", 1, 50, 0, "剖面符號（新增）"), ("G-TABL", 8, 18, 0, "表格線（新增）")]
for n, c, lw, lt, d in LAYERS:
    y = doc.layers.add(n, color=c, lineweight=lw, linetype=lt or "Continuous"); y.description = d
doc.layers.get("G-VPRT").dxf.plot = 0
for n, wd in (("MSJH", 1.0), ("MSJH-DIM", 0.85)):
    s = doc.styles.add(n, font="msjh.ttc"); s.dxf.width = wd
    s.set_extended_font_data(family="Microsoft JhengHei")
doc.header["$TEXTSTYLE"] = "MSJH"
for sc in (100, 50):
    doc.dimstyles.new(f"ARCH-{sc}", dxfattribs=dict(
        dimscale=sc, dimtxt=2.5, dimasz=1.2, dimtsz=1.0, dimexo=1.0, dimexe=1.0, dimgap=0.6, dimtad=1, dimdec=0,
        dimtih=0, dimtoh=0, dimtix=1, dimtofl=1, dimfxlon=1, dimfxl=3.0, dimdle=0, dimzin=8, dimlunit=2,
        dimtxsty="MSJH-DIM", dimclrd=256, dimclre=256, dimclrt=256, dimlwd=-1, dimlwe=-1, dimtmove=2))
doc.header["$DIMSTYLE"] = "ARCH-100"


# ------------------------------------------------------------------ 基本繪圖工具
class Pen:
    """帶原點偏移的畫筆；S = 出圖比例分母（文字用紙上 mm 指定）。"""
    def __init__(s, sp, o=(0, 0), S=100): s.sp, s.o, s.S = sp, o, S
    def p(s, q): return (q[0] + s.o[0], q[1] + s.o[1])
    def line(s, a, b, ly, **k): return s.sp.add_line(s.p(a), s.p(b), dxfattribs=dict(layer=ly, **k))
    def pl(s, pts, ly, close=False, **k):
        return s.sp.add_lwpolyline([s.p(q) for q in pts], close=close, dxfattribs=dict(layer=ly, **k))
    def rect(s, x0, y0, x1, y1, ly, **k): return s.pl([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], ly, True, **k)
    def circ(s, c, r, ly): return s.sp.add_circle(s.p(c), r, dxfattribs=dict(layer=ly))
    def text(s, t, q, h=2.5, al=TA.MIDDLE_CENTER, ly="G-TEXT", rot=0):
        return s.sp.add_text(t, height=h * s.S, rotation=rot, dxfattribs=dict(layer=ly, style="MSJH")).set_placement(s.p(q), align=al)
    def ins(s, name, q, ly, rot=0, sx=1, sy=1, **vals):
        r = s.sp.add_blockref(name, s.p(q), dxfattribs=dict(layer=ly, rotation=rot, xscale=sx, yscale=sy))
        if vals: r.add_auto_attribs(vals)
        return r
    def dim(s, a, b, base, ang=0, avoid=()):
        """avoid：文字要避開的軸線座標；壓到時把文字沿尺寸線移開（數字仍由 CAD 量）"""
        i = 1 if ang else 0
        lo, hi = sorted((a[i], b[i])); c = m = (lo + hi) / 2
        hw = 4.0 * s.S
        for g in avoid:
            if abs(c - g) < hw and lo < g < hi: c = g - hw if c <= g else g + hw
        if hi - lo < 5 * s.S: c = lo - 4.5 * s.S    # 太短：文字放到外側
        off = (0.6 + 1.25) * s.S
        loc = None if c == m else s.p((base[0] - off, c) if ang else (c, base[1] + off))
        d = s.sp.add_linear_dim(base=s.p(base), p1=s.p(a), p2=s.p(b), angle=ang, location=loc, dimstyle=f"ARCH-{s.S}",
                                dxfattribs=dict(layer="G-DIMS"))
        d.render()
        for e in d.dimension.get_geometry_block():
            if e.dxf.layer == "0": e.dxf.layer = "G-DIMS"
    def hchain(s, xs, y, yp, avoid=()):
        for a, b in zip(xs, xs[1:]): s.dim((a, yp), (b, yp), (a, y), 0, avoid)
    def vchain(s, ys, x, xp, avoid=()):
        for a, b in zip(ys, ys[1:]): s.dim((xp, a), (xp, b), (x, a), 90, avoid)
    def poly(s, g, ly, hatch=None):
        """shapely 面 -> 閉合聚合線 + 關聯填充"""
        for q in (g.geoms if hasattr(g, "geoms") else [g]):
            if q.is_empty or q.geom_type != "Polygon" or q.area < 100: continue
            q = q.simplify(0.01)
            rings = [q.exterior, *q.interiors]
            ents = [s.pl(list(r.coords)[:-1], ly, True) for r in rings]
            if hatch:
                h = s.sp.add_hatch(color=256, dxfattribs=dict(layer="G-HATC"))
                if hatch != "SOLID": h.set_pattern_fill(hatch, scale=0.3 * s.S, color=256)
                for i, (r, e) in enumerate(zip(rings, ents)):
                    path = h.paths.add_polyline_path([s.p(c) for c in list(r.coords)[:-1]], is_closed=True, flags=1 if i == 0 else 16)
                    h.associate(path, [e])


# ------------------------------------------------------------------ 圖塊
def blk(name): return Pen(doc.blocks.new(name), S=1)
def attdef(b, tag, q, h, prompt, al=TA.MIDDLE_CENTER, text=""):
    b.sp.add_attdef(tag, dxfattribs=dict(height=h, layer="G-TEXT", style="MSJH", prompt=prompt), text=text).set_placement(q, align=al)

b = blk("SYM-GRID"); b.circ((0, 0), 400, "S-GRID").dxf.linetype = "Continuous"; attdef(b, "NO", (0, 0), 280, "軸號")
b = blk("TAG-DOOR"); b.circ((0, 0), 290, "A-DOOR"); attdef(b, "NO", (0, 0), 220, "門編號")
b = blk("TAG-WIND"); b.pl([(290 * math.cos(math.radians(a)), 290 * math.sin(math.radians(a))) for a in range(0, 360, 60)], "A-WIND", True)
attdef(b, "NO", (0, 0), 220, "窗編號")
b = blk("SYM-NORTH"); b.circ((0, 0), 700, "G-TEXT"); b.pl([(0, 700), (-330, -560), (0, -330)], "G-TEXT", True); b.pl([(0, 700), (330, -560), (0, -330)], "G-TEXT", True)
h = b.sp.add_hatch(color=256, dxfattribs=dict(layer="G-TEXT")); h.paths.add_polyline_path([(0, 700), (330, -560), (0, -330)], is_closed=True)
attdef(b, "N", (0, 960), 300, "北", text="N")
b = blk("SYM-LEVEL"); b.pl([(0, 0), (-130, 200), (130, 200)], "G-TEXT", True); b.line((-130, 200), (1300, 200), "G-TEXT")
attdef(b, "LEVEL", (190, 260), 230, "高程 (m)", TA.BOTTOM_LEFT)
b = blk("SYM-SECT"); b.line((-300, 0), (300, 0), "G-SECT"); b.pl([(0, 0), (0, 420)], "G-SECT")
h = b.sp.add_hatch(color=256, dxfattribs=dict(layer="G-SECT")); h.paths.add_polyline_path([(-130, 300), (130, 300), (0, 620)], is_closed=True)
attdef(b, "NO", (0, -260), 300, "剖面編號"); attdef(b, "SHEET", (0, -640), 200, "所在圖號")
for k, v in DT.items():   # 鉸鏈在原點，關門時門扇沿 +X，逆時針開 90 度
    b = blk(f"DOOR-{k}"); w = v[0]
    b.rect(0, 0, 40, w, "A-DOOR"); b.sp.add_arc((0, 0), w, 0, 90, dxfattribs=dict(layer="A-DOOR"))
for k, v in WT.items():   # 原點在窗左下角，+X 沿牆，+Y 為牆厚
    b = blk(f"WIND-{k}"); w = v[0]
    b.rect(0, 0, w, TE, "A-WIND"); b.rect(0, 50, w, 100, "A-WIND")
    if "橫拉" in v[3]: b.line((w / 2, 50), (w / 2, 100), "A-WIND")
F = "A-FURN"
def bed(n, w):
    b = blk(n); b.rect(0, 0, w, 2000, F); b.line((0, 1450), (w, 1450), F)
    m = 2 if w > 1300 else 1
    for i in range(m): b.rect(w / m * i + 80, 1560, w / m * (i + 1) - 80, 1900, F)
bed("FURN-BED-120", 1200); bed("FURN-BED-150", 1500); bed("FURN-BED-180", 1800)
b = blk("FURN-SOFA"); b.rect(0, 0, 2400, 900, F); b.rect(200, 0, 2200, 700, F); b.line((1200, 0), (1200, 700), F)
b = blk("FURN-DINING"); b.rect(-900, -450, 900, 450, F)
for x in (-600, 0, 600):
    for s_ in (1, -1): b.rect(x - 210, s_ * 480, x + 210, s_ * 900, F)
b = blk("FURN-DESK"); b.rect(0, 0, 1200, 600, F); b.rect(380, -480, 820, -60, F)
b = blk("FURN-WC"); b.rect(-225, -200, 225, 0, F); b.sp.add_ellipse((0, -440), (0, 250), 0.72, dxfattribs=dict(layer=F))
b = blk("FURN-BASIN"); b.rect(0, -500, 650, 0, F); b.sp.add_ellipse((325, -260), (220, 0), 0.7, dxfattribs=dict(layer=F))
b = blk("FURN-WASHER"); b.rect(0, 0, 600, 600, F); b.circ((300, 300), 220, F)
b = blk("FURN-SINK"); b.rect(0, 0, 800, 460, F); b.rect(40, 40, 380, 420, F); b.rect(420, 40, 760, 420, F)
b = blk("FURN-STOVE"); b.rect(0, 0, 700, 440, F); b.circ((190, 220), 120, F); b.circ((510, 220), 120, F)

# 圖框圖簽（紙上 mm）
b = blk("TITLE-A3"); b.rect(10, 10, 410, 287, "G-FRAM"); b.line((10, 36), (410, 36), "G-FRAM")
FIELDS = [("工程名稱", "PROJECT", 10, 88), ("圖名", "TITLE", 88, 164), ("圖號", "NO", 164, 190), ("比例", "SCALE", 190, 218),
          ("單位", "UNIT", 218, 238), ("日期", "DATE", 238, 270), ("設計", "DESIGN", 270, 300), ("審核", "CHECK", 300, 330), ("版次", "REV", 330, 348)]
for lab, tag, x0, x1 in FIELDS:
    b.line((x1, 10), (x1, 36), "G-TABL")
    b.text(lab, (x0 + 2, 32), 2.0, TA.MIDDLE_LEFT)
    attdef(b, tag, ((x0 + x1) / 2, 20), 5.0 if tag == "TITLE" else 3.0, lab)
attdef(b, "STATUS1", (379, 27), 3.0, "圖面狀態"); attdef(b, "STATUS2", (379, 19), 2.5, "圖面狀態 2")

# ------------------------------------------------------------------ 幾何
def colbox(x, y):
    x0 = min(max(x - COL / 2, 0), W - COL); y0 = min(max(y - COL / 2, 0), L - COL)
    return box(x0, y0, x0 + COL, y0 + COL)
COLS = [colbox(x, y) for x in GX.values() for y in GY.values()]
COLU = unary_union(COLS)
def winrect(t, side, a):
    w = WT[t][0]
    return {"S": (a, 0, a + w, TE), "N": (a, L - TE, a + w, L), "W": (0, a, TE, a + w), "E": (W - TE, a, W, a + w)}[side]
def walls(fl):
    g = box(0, 0, W, L).difference(box(TE, TE, W - TE, L - TE)).union(unary_union([box(*r) for r in WALLS[fl]]))
    ops = [box(*winrect(t, s, a)) for t, s, a, *_ in WINS[fl]] + [box(*d[4]) for d in DOORS[fl]]
    for o in ops: assert o.intersection(COLU).area < 1, "開口碰到柱"
    return g.difference(COLU).difference(unary_union(ops))
def roomgeo(r): return unary_union([box(*q) for q in r[1]]).difference(COLU)
AREA = {fl: {r[0]: roomgeo(r).area / 1e6 for r in ROOMS[fl]} for fl in ROOMS}

# ------------------------------------------------------------------ 平面圖
def plan(fl):
    P = Pen(msp, ORG[fl])
    P.poly(walls(fl), "A-WALL", "ANSI31")
    for c in COLS: P.poly(c, "A-COLS", "SOLID")
    # 軸線
    for n, x in GX.items():
        P.line((x, -4200), (x, L + 700), "S-GRID"); P.ins("SYM-GRID", (x, -4600), "S-GRID", NO=n)
    for n, y in GY.items():
        P.line((-3900, y), (W + 700, y), "S-GRID"); P.ins("SYM-GRID", (-4300, y), "S-GRID", NO=n)
    # 窗
    for t, s, a, off, _ in WINS[fl]:
        w = WT[t][0]; m = a + w / 2 + off
        q, rot, tq = {"S": ((a, 0), 0, (m, -450)), "N": ((a, L - TE), 0, (m, L + 450)),
                      "W": ((TE, a), 90, (-450, m)), "E": ((W, a), 90, (W + 450, m))}[s]
        P.ins(f"WIND-{t}", q, "A-WIND", rot); P.ins("TAG-WIND", tq, "A-WIND", NO=t)
    # 門
    for t, hq, ang, sgn, op, tq, _ in DOORS[fl]:
        P.ins(f"DOOR-{t}", hq, "A-DOOR", ang, 1, sgn); P.ins("TAG-DOOR", tq, "A-DOOR", NO=t)
        x0, y0, x1, y1 = op   # 門檻線
        if x1 - x0 > y1 - y0: P.line((x0, y0), (x1, y0), "A-DOOR")
        else: P.line((x1 if hq[0] == x0 else x0, y0), (x1 if hq[0] == x0 else x0, y1), "A-DOOR")
    # 尺寸：外圈
    def ops(side, tot):
        v = [0, tot]
        for t, s, a, *_ in WINS[fl]:
            if s == side: v += [a, a + WT[t][0]]
        if fl == "1F" and side == "S": v += [4850, 5950]
        return sorted(v)
    gx, gy = list(GX.values()), list(GY.values())
    P.hchain(ops("S", W), -2300, 0, gx); P.hchain(gx, -3000, 0); P.hchain([0, W], -3700, 0, gx)
    P.vchain(ops("W", L), -1500, 0, gy); P.vchain([0, 5010, 7230, L], -2150, 0, gy); P.vchain(gy, -2800, 0); P.vchain([0, L], -3450, 0, gy)
    P.hchain(ops("N", W), L + 1200, L); P.hchain([0, 4500, 6140, W], L + 1900, L)
    P.vchain(ops("E", L), W + 1620, W); P.vchain([0, 4400, 6220, 8000, L], W + 2300, W)
    # 房名
    for n, _, q, _ in ROOMS[fl]:
        k = 2.0 if n == "共用浴室" else 2.5   # 空間小，用最小字高
        P.text(n, (q[0], q[1] + 190), k); P.text(f"{AREA[fl][n]:.1f} m²", (q[0], q[1] - 190), min(k, 2.2))
    # 剖面符號
    for x in (-800, W + 880): P.ins("SYM-SECT", (x, CUT_Y), "G-SECT", NO="A", SHEET="A-03")
    P.ins("SYM-NORTH", (W + 1300, L + 1300), "G-TEXT", N="N")
    stairs(P, fl); furn(P, fl)
    return P

def arrow(P, pts):
    P.pl(pts, "A-STRS")
    (x0, y0), (x1, y1) = pts[-2:]; a = math.atan2(y1 - y0, x1 - x0)
    q = [(x1 - 220 * math.cos(a + d), y1 - 220 * math.sin(a + d)) for d in (0.35, -0.35)]
    P.pl([q[0], (x1, y1), q[1]], "A-STRS")

def stairs(P, fl):
    ya, yb = (SY0 + SY1) / 2, (SY2 + SY3) / 2
    if fl == "1F":
        xb = SXF - 5.5 * TREAD       # 折斷線（約離地 1.0~1.2 m 的剖切面）
        brk = lambda y: xb - 150 + 300 * (y - SY0) / FW
        for i in range(N1):
            x = SXF - i * TREAD
            yk = SY0 + (x - xb + 150) / 300 * FW
            if yk >= SY1: P.line((x, SY0), (x, SY1), "A-STRS")
            elif yk <= SY0: P.line((x, SY0), (x, SY1), "A-STRS-HIDN")
            else: P.line((x, SY0), (x, yk), "A-STRS"); P.line((x, yk), (x, SY1), "A-STRS-HIDN")
        m = (brk(SY0) + brk(SY1)) / 2
        P.pl([(brk(SY0), SY0), (m - 25, ya - 90), (m - 130, ya + 40), (m + 130, ya - 40), (m + 25, ya + 90), (brk(SY1), SY1)], "A-STRS")
        for i in range(NR - N1): P.line((SXL + i * TREAD, SY2), (SXL + i * TREAD, SY3), "A-STRS-HIDN")
        P.pl([(SXL, SY1), (brk(SY1), SY1)], "A-STRS-HIDN"); P.pl([(SXL, SY2), (SX2, SY2)], "A-STRS-HIDN")
        P.line((brk(SY1), SY1), (SXF, SY1), "A-STRS")
        arrow(P, [(SXF + 120, ya), (xb + 250, ya)])
        P.text("上", (4120, ya + 190)); P.text(f"{NR}級", (4135, ya - 190), 2.2)
        P.hchain([SX0, SXL, SXF], 4480, SY0)
        P.vchain([SY0, SY1], 5020, SXF); P.vchain([SY2, SY3], 5020, SXF)
        P.ins("SYM-LEVEL", (4750, 7380), "G-TEXT", LEVEL="±0.00")
        # 室外平台與踏步
        P.pl([(4300, 0), (4300, -1200), (6500, -1200), (6500, 0)], "A-FLOR")
        for y in (-1500, -1800): P.pl([(4300, y + 300), (4300, y), (6500, y), (6500, y + 300)], "A-FLOR")
        arrow(P, [(6200, -1900), (6200, -900)]); P.text("上3級", (5450, -1350), 2.2)
        P.ins("SYM-LEVEL", (4720, -800), "G-TEXT", LEVEL="-0.02")
        P.ins("SYM-LEVEL", (7000, -1700), "G-TEXT", LEVEL="GL -0.45")
        P.line((4560, 2600), (6080, 2600), "A-FLOR")
    else:
        for i in range(NR - N1): P.line((SXL + i * TREAD, SY2), (SXL + i * TREAD, SY3), "A-STRS")
        for i in range(NR - N1): P.line((SXL + i * TREAD, SY0), (SXL + i * TREAD, SY1), "A-STRS")
        P.rect(SXL, SY1 + 25, SX2, SY2 - 25, "A-STRS")                  # 梯井扶手
        P.rect(SX2, SY0, SX2 + 50, SY2 - 25, "A-STRS")                  # 二樓欄杆 H=1.10
        P.line((SX2, SY2 - 25), (SX2, SY2), "A-STRS")
        xm = SX0 + LAND / 2
        arrow(P, [(SX2 + 170, yb), (xm, yb), (xm, ya), (SX2 - 150, ya)])
        P.text("下", (4000, yb + 170)); P.text(f"{NR}級", (4000, yb - 170))
        P.text("平台", (420, 5930), 2.0)
        P.ins("SYM-LEVEL", (4750, 7380), "G-TEXT", LEVEL="+3.40")

def furn(P, fl):
    R = lambda *r: P.rect(*r, F)
    # 兩層位置相同的浴室
    P.ins("FURN-BASIN", (6300, 6160), F); P.ins("FURN-WC", (7450, 6160), F)
    P.line((8080, 4460), (8080, 6160), F); P.circ((8400, 5310), 60, F)
    if fl == "1F":
        P.ins("FURN-SOFA", (1150, 1100), F, 90)
        R(1700, 1700, 2300, 2900); R(4000, 700, 4440, 2500)
        R(4560, 1700, 4910, 2560)
        P.ins("FURN-BED-120", (7350, 2300), F); R(6200, 300, 6800, 2100); P.line((6500, 300), (6500, 2100), F)
        P.line((7000, 6060), (7220, 6060), F)
        P.ins("FURN-WASHER", (8200, 6340), F); P.ins("FURN-WASHER", (7550, 6340), F)
        P.ins("FURN-DINING", (2250, 9950), F)
        P.pl([(5100, 11850), (5100, 11250), (8250, 11250), (8250, 8950), (8850, 8950)], F)
        P.ins("FURN-SINK", (6100, 11330), F); P.ins("FURN-STOVE", (8770, 9700), F, 90)
        R(8150, 8230, 8830, 8900); P.line((8210, 8230), (8210, 8900), F)
        R(5900, 9500, 7500, 10200)
    else:
        P.ins("FURN-BED-180", (1400, 2950), F); R(900, 4500, 1350, 4950); R(3250, 4500, 3700, 4950)
        R(3840, 450, 4440, 1700); P.line((4140, 450), (4140, 1700), F)
        P.line((4560, 1130), (6080, 1130), F)
        P.ins("FURN-WC", (6080, 1500), F, 270); P.ins("FURN-BASIN", (6080, 2660), F, 270)
        P.ins("FURN-BED-120", (7350, 2300), F); R(6200, 300, 6800, 2100); P.line((6500, 300), (6500, 2100), F)
        P.ins("FURN-BED-150", (2650, 9290), F, 180); R(3840, 9400, 4440, 11400); P.line((4140, 9400), (4140, 11400), F)
        P.ins("FURN-DESK", (1700, 11220), F)
        P.ins("FURN-SOFA", (7930, 11200), F, 270); R(6700, 9400, 7300, 10600); R(4560, 9400, 4960, 11400)
        P.ins("FURN-DESK", (5900, 11220), F)
        R(8250, 6330, 8850, 7700)

plan("1F"); plan("2F")

# ------------------------------------------------------------------ A-A 剖面（剖切 y=CUT_Y，向北看，圖右為東）
def section():
    P = Pen(msp, ORG["SEC"])
    B = lambda *r: box(*r)
    beams = [B(x0, z - BD, x0 + BW, z) for z in (FL2, RFL) for x0 in (0, 4500 - BW / 2, W - BW)]
    beams.append(B(SX2, FL2 - 450, SX2 + 250, FL2))
    slabs = [B(0, -SLAB, W, 0), B(SX2, FL2 - SLAB, W, FL2), B(0, RFL - SLAB, W, RFL)]
    found = [B(x0, -900, x0 + BW, -SLAB) for x0 in (0, 4500 - BW / 2, W - BW)]
    # 第一段（剖到）
    k = RISER / TREAD; t = SLAB * math.sqrt(1 + k * k)
    f1 = [(SXF, 0)]
    for i in range(N1):
        x = SXF - i * TREAD; f1.append((x, (i + 1) * RISER))
        if i < N1 - 1: f1.append((x - TREAD, (i + 1) * RISER))
    # 梯版底線：通過踏步內角連線往下 t
    zb = lambda x: (SXF - x) * k - t
    f1 += [(SX0, ZL), (SX0, ZL - SLAB)]
    xk = SXF - (ZL - SLAB + t) / k
    f1 += [(max(xk, SX0), ZL - SLAB), (SXF - t / k, 0)]
    rc = unary_union(beams + slabs + found + [Polygon(f1).buffer(0)])
    wins = [B(0, FL2 + 900, TE, FL2 + 2100)] + [B(W - TE, z + 1800, W, z + 2400) for z in (0, FL2)]
    wl = unary_union([B(0, 0, TE, TOP), B(W - TE, 0, W, TOP), B(6080, 0, 6200, RFL)]).difference(rc).difference(unary_union(wins))
    P.poly(wl, "A-WALL", "ANSI31"); P.poly(rc, "A-SLAB", "SOLID")
    cut = unary_union([rc, wl])
    for w in wins:   # 剖到的窗
        x0, z0, x1, z1 = w.bounds; P.rect(x0, z0, x1, z1, "A-WIND"); xm = (x0 + x1) / 2
        P.rect(xm - 25, z0, xm + 25, z1, "A-WIND")
    def beyond(pts, ly="A-ELEV"):
        g = LineString(pts).difference(cut)
        for q in (g.geoms if hasattr(g, "geoms") else [g]):
            if q.length > 1: P.pl(list(q.coords), ly)
    # 第二段（後方）
    n2 = NR - N1; up = [(SXL, ZL)]
    for i in range(n2):
        x = SXL + i * TREAD; up.append((x, ZL + (i + 1) * RISER))
        if i < n2 - 1: up.append((x + TREAD, ZL + (i + 1) * RISER))
    beyond(up, "A-STRS")
    beyond([(SXL, ZL - SLAB), (SX2, ZL - SLAB + (SX2 - SXL) * k)], "A-STRS")
    # 扶手 H=900、欄杆 H=1100
    a, bb = (SXF, RISER + 900), (SXL, ZL + 900)
    beyond([(SXF, 0), a, bb, (SX2, FL2 + 900), (SX2, FL2)], "A-STRS")
    beyond([(SXF, RISER + 850), (SXL, ZL + 850)], "A-STRS"); beyond([(SXL, ZL + 850), (SX2, FL2 + 850)], "A-STRS")
    beyond([(SXL, ZL), (SXL, ZL + 900)], "A-STRS")
    P.rect(SX2, FL2, SX2 + 50, FL2 + 1100, "A-STRS")
    # 後方看到的牆角、柱、Y3 開口、北窗
    for z, h in ((0, FL2 - SLAB), (FL2, RFL - SLAB)):
        beyond([(4560, z), (4560, h)]); beyond([(4700, z), (4700, h - BD + SLAB)])
        beyond([(4560, h - BD + SLAB), (6080, h - BD + SLAB)])
        sill = 1200 if z == 0 else 900
        beyond([(6080, z + sill), (5600, z + sill), (5600, z + 2400), (6080, z + 2400)], "A-WIND")
        # 浴室設備（後方立面）
        P.rect(6300, z + 550, 6950, z + 850, F); P.rect(7225, z + 400, 7675, z + 800, F); P.rect(7270, z, 7630, z + 400, F)
        beyond([(8080, z), (8080, z + 2000)], F)
    # 女兒牆後方（北側女兒牆頂）與地盤線
    P.line((TE, TOP), (W - TE, TOP), "A-ELEV")
    P.line((-2600, GL), (0, GL), "C-EXST"); P.line((W, GL), (W + 2900, GL), "C-EXST")
    # 軸線
    for n, x in GX.items():
        P.line((x, -2300), (x, TOP + 500), "S-GRID"); P.ins("SYM-GRID", (x, -2700), "S-GRID", NO=n)
    P.hchain(list(GX.values()), -1950, -900)
    # 高程標
    for z, s in ((GL, "GL -0.45"), (0, "1FL ±0.00"), (FL2, "2FL +3.40"), (RFL, "RFL +6.60"), (TOP, "女兒牆頂 +7.70")):
        if z != GL: P.line((W + 100, z), (W + 2900, z), "G-TEXT")
        P.ins("SYM-LEVEL", (W + 3050, z), "G-TEXT", LEVEL=s)
    P.ins("SYM-LEVEL", (-3900, ZL), "G-TEXT", LEVEL=f"平台 +{ZL/1000:.2f}"); P.line((-2600, ZL), (-100, ZL), "G-TEXT"); P.line((-3900, ZL), (-2600, ZL), "G-TEXT")
    # 尺寸
    P.vchain([GL, 0, FL2, RFL, TOP], W + 1500, W); P.vchain([GL, TOP], W + 2150, W, [FL2])
    P.vchain([0, 1800, 2400, FL2, FL2 + 1800, FL2 + 2400, RFL], W + 700, W)
    P.vchain([0, ZL, FL2, FL2 + 900, FL2 + 2100, RFL, TOP], -900, 0)
    P.hchain([SX0, SXL, SXF], -1250, -900)
    # 房名
    P.text("樓梯", (2300, 4750 + 1000)); P.text("走道", (5150, 1500)); P.text("走道", (5150, FL2 + 1500))
    P.text("浴室", (7100, 1500)); P.text("共用浴室", (7100, FL2 + 1500))
    P.text("屋頂", (3000, RFL + 450))
    P.text(f"第一段 {N1} 級", (1250, 480), 2.2)
    P.text(f"第二段 {NR-N1} 級", (1450, 3700), 2.2)
section()

# ------------------------------------------------------------------ 門窗立面（1:50）
def elevs():
    P = Pen(msp, ORG["SCH"], 50)
    def one(k, v, x, y, ly):
        w, h, sill = v[:3]
        P.line((x - 250, y), (x + w + 250, y), "A-FLOR")
        z = y + sill
        P.rect(x, z, x + w, z + h, ly)
        f = 50
        if ly == "A-WIND":
            P.rect(x + f, z + f, x + w - f, z + h - f, ly)
            if "橫拉" in v[3]:
                P.line((x + w / 2, z + f), (x + w / 2, z + h - f), ly)
                for a, d in ((w * .25, 1), (w * .75, -1)):
                    cx, cz = x + a, z + h / 2
                    P.pl([(cx - 170 * d, cz), (cx + 170 * d, cz)], ly); P.pl([(cx + 80 * d, cz + 50), (cx + 170 * d, cz), (cx + 80 * d, cz - 50)], ly)
            elif "推射" in v[3]: P.pl([(x + f, z + f), (x + w / 2, z + h - f), (x + w - f, z + f)], ly)
            else: P.text("FIX", (x + w / 2, z + h / 2), 2.5)
            P.vchain([y, z, z + h], x - 350, x)
        else:
            P.pl([(x + 40, z), (x + 40, z + h - 40), (x + w - 40, z + h - 40), (x + w - 40, z)], ly)
            P.pl([(x + 40, z + h - 40), (x + w - 40, z + h / 2), (x + 40, z)], ly)
            P.circ((x + w - 110, z + 1000), 25, ly)
            P.vchain([z, z + h], x - 350, x)
        P.dim((x, z + h), (x + w, z + h), (x, y + 2400 + 300))
        P.ins("TAG-WIND" if ly == "A-WIND" else "TAG-DOOR", (x + w / 2, y - 350), ly, 0, .7, .7, NO=k)
    x = 0
    for k, v in WT.items(): one(k, v, x, 0, "A-WIND"); x += v[0] + 1350
    x = 0
    for k, v in DT.items(): one(k, v, x, -4000, "A-DOOR"); x += v[0] + 1350
elevs()

# ------------------------------------------------------------------ 配置
def vp(lay, c, size, view, S):
    v = lay.add_viewport(center=c, size=size, view_center_point=view, view_height=size[1] * S, status=2)
    v.dxf.layer = "G-VPRT"; v.dxf.flags = v.dxf.get("flags", 0) | 16384   # 鎖定比例
    return v
def sheet(no, title, scale):
    lay = doc.layouts.new(f"{no} {title}")
    lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    lay.dxf.layout_flags = 0      # 此配置的 PSLTSCALE = 0
    lay.dxf.plot_configuration_file = "DWG To PDF.pc3"
    lay.dxf.paper_size = "ISO_full_bleed_A3_(420.00_x_297.00_MM)"
    lay.dxf.current_style_sheet = "monochrome.ctb"
    Q = Pen(lay, S=1)
    Q.ins("TITLE-A3", (0, 0), "G-FRAM", PROJECT="兩層自用住宅新建工程", TITLE=title, NO=no, SCALE=scale, UNIT="mm", DATE=DATE,
          DESIGN="", CHECK="", REV="0", STATUS1="初稿", STATUS2="未經技師或建築師審核")
    return Q
def dtitle(Q, t, sc, x, y):
    Q.text(t, (x, y), 5, TA.BOTTOM_CENTER); Q.line((x - 32, y - 1.5), (x + 32, y - 1.5), "G-FRAM"); Q.text(sc, (x, y - 5), 2.5)
def table(Q, x, y, title, cols, rows, rh=6.2):
    """cols = [(標題, 寬, 'c'/'l')]，y 為頂端。回傳底端 y"""
    Q.text(title, (x, y - 3), 3.5, TA.MIDDLE_LEFT); y -= 7
    n = len(rows) + 1; tw = sum(c[1] for c in cols)
    for i in range(n + 1): Q.line((x, y - i * rh), (x + tw, y - i * rh), "G-TABL")
    cx = x
    for j, (h_, w, al) in enumerate(cols):
        Q.line((cx, y), (cx, y - n * rh), "G-TABL")
        for i, r in enumerate([[c[0] for c in cols]] + rows):
            c_ = al == "c" or i == 0
            Q.text(str(r[j]), (cx + (w / 2 if c_ else 1.8), y - (i + .5) * rh), 2.5, TA.MIDDLE_CENTER if c_ else TA.MIDDLE_LEFT)
        cx += w
    Q.line((cx, y), (cx, y - n * rh), "G-TABL")
    return y - n * rh
def notes(Q, x, y, title, ls, lh=5.2):
    Q.text(title, (x, y - 3), 3.5, TA.MIDDLE_LEFT); y -= 10
    for s in ls: Q.text(s, (x, y), 2.5, TA.MIDDLE_LEFT); y -= lh
    return y

def winarea(fl, room): return sum(WT[w[0]][0] * WT[w[0]][1] for w in WINS[fl] if w[4] == room) / 1e6
def area_rows(fl):
    rows = []
    for r in ROOMS[fl]:
        n = r[0]; a = AREA[fl][n]; wa = winarea(fl, n)
        rows.append([n, f"{a:.2f}", r[3], f"{wa:.2f}" if wa else "-", f"{wa/a:.2f}" if wa and n not in ("走道",) else "-"])
        if n == "廚房":
            s = AREA[fl]["餐廳"] + a; w2 = winarea(fl, "餐廳") + wa
            rows.append(["餐廳＋廚房", f"{s:.2f}", "≥ 18", f"{w2:.2f}", f"{w2/s:.2f}"])
    return rows
ACOLS = [("空間", 38, "c"), ("淨面積 m²", 34, "c"), ("需求 m²", 36, "c"), ("開窗面積 m²", 38, "c"), ("窗地比", 28, "c")]
def legend(Q, x, y):
    Q.text("圖例", (x, y - 3), 3.5, TA.MIDDLE_LEFT); y -= 13
    P1 = Pen(Q.sp, (0, 0), 1)
    for i, (t, h_) in enumerate((("牆（剖到）", "ANSI31"), ("鋼筋混凝土柱、梁、版（剖到）", "SOLID"))):
        bx = x + i * 50
        g = box(bx, y - 2.5, bx + 10, y + 2.5); P1.poly(g, "A-WALL", None)
        hh = Q.sp.add_hatch(color=256, dxfattribs=dict(layer="G-HATC"))
        if h_ != "SOLID": hh.set_pattern_fill(h_, scale=.3, color=256)
        hh.paths.add_polyline_path(list(g.exterior.coords)[:-1], is_closed=True)
        Q.text(t, (bx + 12, y), 2.5, TA.MIDDLE_LEFT)
    y -= 9
    Q.sp.add_blockref("TAG-DOOR", (x + 5, y), dxfattribs=dict(layer="A-DOOR", xscale=.01, yscale=.01)).add_auto_attribs({"NO": "D1"})
    Q.text("門編號", (x + 12, y), 2.5, TA.MIDDLE_LEFT)
    Q.sp.add_blockref("TAG-WIND", (x + 55, y), dxfattribs=dict(layer="A-WIND", xscale=.01, yscale=.01)).add_auto_attribs({"NO": "W1"})
    Q.text("窗編號（尺寸見 A-04）", (x + 62, y), 2.5, TA.MIDDLE_LEFT)

NX = 205
for fl, no, ti in (("1F", "A-01", "一樓平面圖"), ("2F", "A-02", "二樓平面圖")):
    Q = sheet(no, ti, "1:100"); ox, oy = ORG[fl]
    vp(Q.sp, (105, 171), (180, 214), (ox + 3400, oy + 4650), 100)
    dtitle(Q, ti, "S = 1:100", 105, 54)
    y = table(Q, NX, 280, "空間面積表", ACOLS, area_rows(fl))
    com = ["1. 尺寸單位 mm，高程單位 m；一樓地坪為 ±0.00。",
           "2. 外牆厚 150、內牆厚 120、柱 400 × 400。",
           "3. 內牆尺寸標到牆中心；X2 內牆的中心對齊軸線。",
           "4. 淨面積量到牆內面，並扣除柱；未計裝修厚度。"]
    if fl == "1F":
        com += [f"5. 樓梯 {NR} 級：級高 {RISER:.1f}、級深 {TREAD}、梯段寬 {FW}。",
                "    需求寫 18 級，但 3400 ÷ 18 = 188.9，超過 180，故改 19 級。",
                "6. 樓梯虛線為剖切面以上的部分。",
                "7. 孝親房經走道到浴室，不經過客廳。",
                "8. 室外平台與 3 級踏步為建議，尺寸待基地資料確認。",
                "9. 本套照需求只有平面、剖面和門窗表。申請建造執照還要的",
                "    位置圖、配置圖、立面圖、構造詳圖沒有畫。"]
    else:
        com += ["5. 二樓牆位與一樓對齊，浴室上下相疊。",
                f"6. 走道最窄處在 X2 柱邊，淨寬 1380。",
                "7. 樓梯開口欄杆高 1100，梯段扶手高 900。",
                "8. 家庭室不在需求表內，為剩餘面積的建議用途。"]
    y = notes(Q, NX, y - 8, "圖說", com)
    legend(Q, NX, y - 4)

Q = sheet("A-03", "A-A剖面圖", "1:100"); ox, oy = ORG["SEC"]
vp(Q.sp, (107, 185), (190, 140), (ox + 5150, oy + 2600), 100)
dtitle(Q, "A-A 剖面圖", "S = 1:100", 107, 98)
y = table(Q, NX + 5, 280, "樓梯檢核表", [("項目", 44, "c"), ("需求", 38, "c"), ("本圖", 62, "c"), ("結果", 28, "c")], [
    ["一、二樓總級數", "18", f"{NR}（{N1}＋{NR-N1}）", "不同，見圖說"],
    ["級高", "≤ 180", f"3400 ÷ {NR} = {RISER:.1f}", "符合"],
    ["級深", "≥ 260", f"{TREAD}", "符合"],
    ["梯段淨寬", "≥ 900", f"{FW} － 扶手約 50 = 950", "符合"],
    ["平台深", "-", f"{LAND}（梁下 {LAND-150}）", "大於梯段寬"],
    ["2 × 級高＋級深", "-", f"{2*RISER+TREAD:.0f}", "600～640"],
    ["起步處淨高", "-", f"3400 － 450 － {RISER:.0f} = {3400-450-RISER:.0f}", "足夠"]])
y = notes(Q, NX + 5, y - 8, "圖說", [
    "1. 剖切位置在第一段梯段，向北看；圖右為東。",
    "2. 尺寸單位 mm，高程單位 m；高程為結構面，未計裝修厚度。",
    "3. 18 級時級高 188.9，超過 180；樓高 3400 是固定條件，",
    "    所以改 19 級。若一定要 18 級，樓高須降到 3240 以下。",
    "4. 梁 300 × 600、梯口梁 250 × 450、地梁與基礎深度都是假設，",
    "    需求未給，待結構設計確認。",
    "5. 西側梁底在平台上方約 1.01 m，梁突出牆面 150，",
    "    轉彎時會碰到肩膀高度，結構設計時請優先檢討。",
    "6. 女兒牆高 1100 自屋頂版面起算，未計防水與隔熱層厚度。",
    "7. 樓梯窗 W6 在二樓牆面，由平台構不到，採固定窗。"])
legend(Q, NX + 5, y - 4)

Q = sheet("A-04", "門窗表", "1:50"); ox, oy = ORG["SCH"]
cnt = {f: Counter([w[0] for w in WINS[f]] + [d[0] for d in DOORS[f]]) for f in WINS}
def loc(k):
    r = []
    for f, lab in (("1F", "一樓"), ("2F", "二樓")):
        c = Counter([w[4] for w in WINS[f] if w[0] == k] + [d[6] for d in DOORS[f] if d[0] == k])
        if c: r.append(lab + "：" + "、".join(n + (f"×{m}" if m > 1 else "") for n, m in c.items()))
    return "；".join(r)
rows = [[k, v[0], v[1], v[2] if k[0] == "W" else "-", cnt["1F"][k], cnt["2F"][k], cnt["1F"][k] + cnt["2F"][k], v[3], v[4], loc(k), v[5]]
        for k, v in {**DT, **WT}.items()]
table(Q, 14, 283, "門窗表", [("編號", 14, "c"), ("寬", 14, "c"), ("高", 14, "c"), ("窗台高", 17, "c"), ("一樓", 12, "c"), ("二樓", 12, "c"),
      ("合計", 12, "c"), ("型式", 34, "c"), ("材質（建議）", 38, "c"), ("位置", 143, "l"), ("備註", 82, "l")], rows, 5.8)
vp(Q.sp, (210, 170), (380, 78), (ox + 8400, oy + 1100), 50)
vp(Q.sp, (121, 89), (202, 78), (ox + 3950, oy - 2900), 50)
notes(Q, 232, 120, "圖說", ["1. 立面由室外側看，比例 1:50；尺寸單位 mm，為牆開口尺寸。",
      "2. 窗台高自該樓層地坪起算。",
      "3. 門淨寬 = 開口寬 － 門框 2 × 40 － 門扇厚 40。",
      "4. 一樓浴室門 D3 淨寬 880，大於需求 800。",
      "5. 型式、材質為建議；防火、氣密、隔音等級未指定。",
      "6. 門的左右開向以平面圖為準。",
      "7. 二樓窗台高 900，是否要加防墜設施請建築師確認。"])

doc.layouts.delete("Layout1")
doc.set_modelspace_vport(height=26000, center=(24000, 4500))
aud = doc.audit(); assert not aud.has_errors, aud.errors
doc.saveas(OUT)

# ------------------------------------------------------------------ 自我檢查輸出
for f in AREA:
    print(f, {k: round(v, 2) for k, v in AREA[f].items()}, "合計", round(sum(AREA[f].values()), 2))
    print("  窗地比", {r[0]: round(winarea(f, r[0]) / AREA[f][r[0]], 3) for r in ROOMS[f] if winarea(f, r[0])})
print("級高", RISER, "平台", ZL, "起步x", SXF, "二樓版邊x", SX2, "門窗", cnt)
print("層0物件", sum(1 for l in doc.layouts for e in l if e.dxf.layer == "0"),
      "塊內層0", Counter(b.name[:2] for b in doc.blocks for e in b if e.dxf.layer == "0" and not b.name.startswith("*P") and not b.name.startswith("*M")))
