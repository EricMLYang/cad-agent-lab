"""排水溝改善工程：讀 survey.csv，產生 output.dxf（C-01、C-02、C-03）。
用法：python draw.py          設計參數都在下面「設計條件」一節。"""
import csv, math, re
from pathlib import Path
import ezdxf
from ezdxf.enums import TextEntityAlignment as TA
from ezdxf.math import Vec2

HERE = Path(__file__).resolve().parent
# ───────── 設計條件 ─────────
B, H, TW, TS, TPC, PCX = 2.00, 1.80, 0.25, 0.30, 0.10, 0.10   # 淨寬 淨高 牆厚 底版厚 PC厚 PC外伸
INV0, S1, S2, DROP_STA, DROP, L = 12.32, 1/400, 1/160, 120.0, 0.50, 200.0
CULVERT = 11.02
Q, N, G = 6.50, 0.015, 9.81
COVER, D13, D10, SP = 0.05, 0.013, 0.010, 0.20
WEEP_D, WEEP_H = 0.075, 0.50
DWALL = 0.30                       # 假設：跌水牆厚
WORK, SLOPE, GL = 0.50, 0.5, 1.70  # 假設：施工空間、開挖坡（垂直1:水平0.5）、示意地盤高（溝底起算）
DATE = "2026-12-27"
OUT = B/2 + TW                     # 牆外緣距中心
SURV = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(open(HERE/"survey.csv", encoding="utf-8-sig"))]
SUSPECT = 80.0                     # 右岸高程疑似誤記的樁號


def inv(s, side="u"):
    """設計溝底高；跌水樁號處 side='u' 為上游側、'd' 為下游側"""
    if s < DROP_STA or (s == DROP_STA and side == "u"): return INV0 - s*S1
    return INV0 - DROP_STA*S1 - DROP - (s-DROP_STA)*S2
assert abs(inv(L) - CULVERT) < 1e-6, "終點溝底與箱涵入口不符"


def normal(S):
    f = lambda y: B*y*(B*y/(B+2*y))**(2/3)*S**.5/N - Q
    a, b = 0.01, 20.0
    for _ in range(100):
        m = (a+b)/2
        a, b = (m, b) if f(m) < 0 else (a, m)
    v = Q/(B*a)
    return dict(y=a, V=v, Fr=v/math.sqrt(G*a), fb=H-a, A=B*a, P=B+2*a, R=B*a/(B+2*a), E=a+v*v/2/G)
HU, HD = normal(S1), normal(S2)
YC = ((Q/B)**2/G)**(1/3)
def wl(s, side="u"): return inv(s, side) + (HU if s < DROP_STA or (s == DROP_STA and side == "u") else HD)["y"]
def sta(s): return f"{int(s//1000)}K+{int(round(s % 1000)):03d}"

# ───────── 檔案、圖層、字型 ─────────
doc = ezdxf.new("R2018", setup=False)
for k, v in {"$INSUNITS": 6, "$MEASUREMENT": 1, "$LUNITS": 2, "$LUPREC": 3, "$LTSCALE": 1.0, "$PSLTSCALE": 1, "$LWDISPLAY": 1}.items():
    doc.header[k] = v
# 線型以紙上 mm 定義；PSLTSCALE=1 時每個視埠都會印成同樣長度
for n, d, p in [("DASHED", "虛線", [4.5, 3, -1.5]), ("DASHED_S", "短虛線", [2.4, 1.4, -1.0]),
                ("DASHDOT2", "一長兩短", [9, 5, -1, .8, -.6, .8, -.8]), ("CENTER", "中心線", [12, 8, -1.5, 1, -1.5]),
                ("PHANTOM", "兩點鏈線", [16, 9, -1.5, 1, -1.5, 1, -2])]:
    doc.linetypes.add(n, p, description=d)
LAY = {  # 名稱: (顏色, 線寬, 線型, 說明)
 "C-EXST": (8, 18, "DASHED", "現況"), "C-EXST-LBNK": (34, 18, "DASHED", "左岸地盤線"),
 "C-EXST-RBNK": (30, 18, "DASHDOT2", "右岸地盤線"), "C-EXST-INVT": (8, 18, "DASHED_S", "現況溝底"),
 "C-STRC": (7, 50, "Continuous", "新設構造物"), "C-STRC-PCC": (7, 25, "Continuous", "PC 墊底"),
 "C-STRC-JONT": (6, 25, "Continuous", "伸縮縫"), "C-STRC-HOLE": (7, 25, "Continuous", "洩水孔、濾料"),
 "C-EXCV": (32, 18, "DASHED", "開挖線"),
 "C-CNTR": (1, 13, "CENTER", "中心線、樁號"), "C-WATR": (5, 18, "DASHED", "水面線、流向"),
 "C-RBAR": (1, 35, "Continuous", "鋼筋"), "C-GRID": (9, 9, "Continuous", "座標格網、縱斷面格線"),
 "C-MTCH": (6, 25, "PHANTOM", "接圖線"), "G-HATC": (8, 9, "Continuous", "剖面填充"),
 "G-DIMS": (3, 18, "Continuous", "尺寸"), "G-TEXT": (7, 18, "Continuous", "文字、引線、高程標"),
 "G-TABL": (7, 13, "Continuous", "表格線"), "G-FRAM": (7, 50, "Continuous", "圖框、圖簽"),
 "G-VPRT": (9, 9, "Continuous", "視埠框（不出圖）")}
for n, (c, w, t, d) in LAY.items():
    la = doc.layers.add(n, color=c, lineweight=w, linetype=t); la.description = d
doc.layers.get("G-VPRT").dxf.plot = 0
doc.layers.get("G-DIMS").rgb = (0, 110, 60)
st = doc.styles.add("MSJH", font="msjh.ttc"); st.set_extended_font_data("Microsoft JhengHei")
doc.header["$TEXTSTYLE"] = "MSJH"

SC = {"P": 1.0, "500": .5, "50": .05, "30": .03, "10": .01}   # 紙上 1 mm = 幾個圖面單位
for k in ("500", "50", "30", "10"):
    ds = doc.dimstyles.new(f"DIM-{k}")
    ds.dxf.dimscale = SC[k]
    for a, v in dict(dimtxt=2.2, dimasz=1.6, dimexe=1.2, dimexo=1.0, dimgap=.7, dimtad=1, dimdec=0, dimlfac=1000,
                     dimtih=0, dimtoh=0, dimtxsty="MSJH", dimzin=8, dimtix=1, dimlunit=2, dimdle=0,
                     dimclrd=256, dimclre=256, dimclrt=256, dimlwd=-1, dimlwe=-1).items(): ds.dxf.set(a, v)
    ds.set_arrows(blk="ARCHTICK", ldrblk="")
msp = doc.modelspace()

# ───────── 繪圖小工具 ─────────
AL = dict(L=TA.LEFT, C=TA.CENTER, R=TA.RIGHT, ML=TA.MIDDLE_LEFT, MC=TA.MIDDLE_CENTER, MR=TA.MIDDLE_RIGHT)
def T(sp, s, x, y, h=2.5, k="P", al="ML", rot=0, layer="G-TEXT"):
    return sp.add_text(s, height=h*SC[k], rotation=rot, dxfattribs=dict(layer=layer, style="MSJH")).set_placement((x, y), align=AL[al])
def MT(sp, s, x, y, w, h=2.5, ls=1.0):
    """多行文字：先依字寬估算斷好行（中英混排時各軟體自動換行不一致），續行縮排"""
    out = []
    for para in s.split("\\P"):
        line, used = "", 0.0
        for c in re.findall(r"[\x21-\x7e]+|.", para):     # 英數字串不拆開
            cw = h*(1.4 if ord(c[0]) > 0x2E00 else .78*len(c))
            if used+cw > w and c not in "，。、；）」":
                out.append(line); line, used = "\u3000", h*1.4
            line += c; used += cw
        out.append(line)
    return sp.add_mtext("\\P".join(out), dxfattribs=dict(layer="G-TEXT", style="MSJH", char_height=h, insert=(x, y), width=0, line_spacing_factor=ls, attachment_point=1))
def PL(sp, pts, layer, close=False): return sp.add_lwpolyline(pts, close=close, dxfattribs=dict(layer=layer))
def LN(sp, a, b, layer): return sp.add_line(a, b, dxfattribs=dict(layer=layer))
def HA(outer, pat, scale, holes=()):
    h = msp.add_hatch(dxfattribs=dict(layer="G-HATC"))
    h.set_pattern_fill(pat, scale=scale, color=256)          # 256 = ByLayer
    for i, e in enumerate([outer, *holes]):
        p = h.paths.add_polyline_path([(q[0], q[1]) for q in e.get_points("xy")], is_closed=True, flags=1 if i == 0 else 16)
        h.associate(p, [e])
    return h
def DIM(p1, p2, base, k, ang=0, loc=None):
    d = msp.add_linear_dim(base=base, p1=p1, p2=p2, angle=ang, dimstyle=f"DIM-{k}", dxfattribs=dict(layer="G-DIMS"), location=loc)
    d.render(); return d
def LD(pts, lines, k, side="R", h=2.2):
    """引線＋文字：pts[0] 是箭頭，最後一點接文字"""
    msp.add_leader(pts, dimstyle=f"DIM-{k}", override=dict(dimldrblk="", dimasz=1.8), dxfattribs=dict(layer="G-TEXT"))
    x, y = pts[-1]; g = .8*SC[k]
    for i, s in enumerate(lines):
        T(msp, s, x + (g if side == "R" else -g), y - i*h*1.7*SC[k], h, k, "ML" if side == "R" else "MR")

# ───────── 圖塊 ─────────
b = doc.blocks.new("NORTH_ARROW")
b.add_lwpolyline([(0, 9), (-3, -5), (0, -2.5)], close=True, dxfattribs=dict(layer="G-TEXT"))
b.add_lwpolyline([(0, 9), (3, -5), (0, -2.5)], close=True, dxfattribs=dict(layer="G-TEXT"))
b.add_hatch(color=256, dxfattribs=dict(layer="G-TEXT")).paths.add_polyline_path([(0, 9), (3, -5), (0, -2.5)], is_closed=True)
b.add_text("N", height=4, dxfattribs=dict(layer="G-TEXT", style="MSJH")).set_placement((0, 10.5), align=TA.CENTER)
for nm, sg in (("EL_MARK", 1), ("EL_MARK_L", -1)):
    b = doc.blocks.new(nm)
    b.add_lwpolyline([(0, 0), (-1.2, 2), (1.2, 2)], close=True, dxfattribs=dict(layer="G-TEXT"))
    b.add_line((0, 2), (sg*17, 2), dxfattribs=dict(layer="G-TEXT"))
    b.add_attdef("EL", (0, 0), dxfattribs=dict(layer="G-TEXT", style="MSJH", height=2.2, prompt="高程")).set_placement((sg*1.6, 2.7), align=TA.LEFT if sg > 0 else TA.RIGHT)
def EL(x, y, val, k, side="R", sp=msp):
    i = sp.add_blockref("EL_MARK" if side == "R" else "EL_MARK_L", (x, y), dxfattribs=dict(layer="G-TEXT", xscale=SC[k], yscale=SC[k], zscale=SC[k]))
    i.add_auto_attribs({"EL": f"EL. {val:.3f}"}); return i
b = doc.blocks.new("FLOW_ARROW")
b.add_lwpolyline([(0, .5), (13, .5), (13, 1.8), (18, 0), (13, -1.8), (13, -.5), (0, -.5)], close=True, dxfattribs=dict(layer="C-WATR", linetype="Continuous"))
b = doc.blocks.new("WATER_MARK")
b.add_lwpolyline([(0, 0), (-1.2, 2), (1.2, 2)], close=True, dxfattribs=dict(layer="C-WATR", linetype="Continuous"))
for yy, w in ((-.7, 1.4), (-1.3, .7)): b.add_line((-w, yy), (w, yy), dxfattribs=dict(layer="C-WATR", linetype="Continuous"))
def WM(x, y, k): msp.add_blockref("WATER_MARK", (x, y), dxfattribs=dict(layer="C-WATR", xscale=SC[k], yscale=SC[k], zscale=SC[k]))
b = doc.blocks.new("REBAR_D10")
b.add_circle((0, 0), D10/2, dxfattribs=dict(layer="C-RBAR"))
b.add_hatch(color=256, dxfattribs=dict(layer="C-RBAR")).paths.add_edge_path().add_arc((0, 0), D10/2, 0, 360)
b = doc.blocks.new("STA_TICK")
b.add_line((0, -5), (0, 5), dxfattribs=dict(layer="C-CNTR", linetype="Continuous"))

TBW, TBH = 98, 52
b = doc.blocks.new("TITLE_BLOCK")
b.add_lwpolyline([(0, 0), (TBW, 0), (TBW, TBH), (0, TBH)], close=True, dxfattribs=dict(layer="G-FRAM"))
def tb(tag, label, x, y, w, h, th=2.5):
    b.add_lwpolyline([(x, y), (x+w, y), (x+w, y+h), (x, y+h)], close=True, dxfattribs=dict(layer="G-TABL"))
    b.add_text(label, height=2, dxfattribs=dict(layer="G-TEXT", style="MSJH")).set_placement((x+1.2, y+h/2), align=TA.MIDDLE_LEFT)
    b.add_attdef(tag, (0, 0), dxfattribs=dict(layer="G-TEXT", style="MSJH", height=th, prompt=label)).set_placement((x+15, y+h/2), align=TA.MIDDLE_LEFT)
tb("PROJECT", "工程名稱", 0, 44, 98, 8, 3); tb("TITLE", "圖名", 0, 34, 98, 10, 5)
tb("NO", "圖號", 0, 26, 40, 8); tb("SCALE", "比例", 40, 26, 58, 8, 2.2)
tb("DATE", "日期", 0, 18, 40, 8); tb("UNIT", "單位", 40, 18, 58, 8, 2.2)
tb("DESIGN", "設計", 0, 8, 40, 10); tb("CHECK", "審核", 40, 8, 58, 10)
tb("REV", "版次", 0, 0, 40, 8)
b.add_attdef("STATUS", (0, 0), dxfattribs=dict(layer="G-TEXT", style="MSJH", height=2.2, prompt="狀態")).set_placement((69, 4), align=TA.MIDDLE_CENTER)

def sheet(no, title, scale, unit):
    lay = doc.layouts.new(f"{no} {title}")
    lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm", device="DWG To PDF.pc3")
    lay.dxf.paper_size = "ISO_full_bleed_A3_(420.00_x_297.00_MM)"
    lay.dxf.current_style_sheet = "monochrome.ctb"
    PL(lay, [(20, 10), (410, 10), (410, 287), (20, 287)], "G-FRAM", True)
    i = lay.add_blockref("TITLE_BLOCK", (312, 10), dxfattribs=dict(layer="G-FRAM"))
    i.add_auto_attribs(dict(PROJECT="排水溝改善工程", TITLE=title, NO=no, SCALE=scale, UNIT=unit, DATE=DATE, DESIGN="", CHECK="",
                            REV="A（初稿）", STATUS="初稿，未經技師或建築師審核"))
    return lay
def VP(lay, x, y, w, h, cx, cy, k_or_sc, freeze=()):
    s = SC.get(k_or_sc, k_or_sc)
    v = lay.add_viewport(center=(x+w/2, y+h/2), size=(w, h), view_center_point=(cx, cy), view_height=h*s, status=2, dxfattribs=dict(layer="G-VPRT"))
    v.dxf.flags = v.dxf.get("flags", 0) | 0x4000                 # 鎖住比例
    if freeze: v.frozen_layers = list(freeze)
    return v
def VT(lay, x, y, name, scale):
    """圖名（5 mm）加比例"""
    T(lay, name, x, y, 5, al="C"); w = sum(6.6 if ord(c) > 255 else 3.3 for c in name)
    LN(lay, (x-w/2-2, y-2), (x+w/2+2, y-2), "G-TEXT"); T(lay, scale, x+w/2+5, y, 2.5, al="L")
def table(sp, x, y, widths, rows, rh=6, h=2.2):
    W = sum(widths); n = len(rows)
    for i in range(n+1): LN(sp, (x, y-i*rh), (x+W, y-i*rh), "G-TABL")
    cx = x
    for j, w in enumerate([*widths, 0]):
        LN(sp, (cx, y), (cx, y-n*rh), "G-TABL")
        if w:
            for i, r in enumerate(rows): T(sp, r[j], cx+w/2, y-(i+.5)*rh, h, al="MC")
        cx += w

# ═════════ C-01 平面 ═════════
CL = [Vec2(r["e"], r["n"]) for r in SURV]; STA = [r["sta"] for r in SURV]
DIRS = [(b_-a_).normalize() for a_, b_ in zip(CL, CL[1:])]
def at(s, off=0.0):
    """樁號 s、偏距 off（左正右負）→ 座標；轉折點取角平分線（斜接）"""
    if s in STA:
        i = STA.index(s)
        d0, d1 = DIRS[max(i-1, 0)], DIRS[min(i, len(DIRS)-1)]
        if i == 0: d0 = d1
        m = (d0+d1).normalize(); return CL[i] + m.orthogonal()*(off/m.dot(d0))
    i = min(max(sum(1 for t in STA if t < s)-1, 0), len(DIRS)-1)
    r = (s-STA[i])/(STA[i+1]-STA[i])
    return CL[i] + (CL[i+1]-CL[i])*r + DIRS[i].orthogonal()*off
def ang(s): return (at(s, 1)-at(s, 0)).angle_deg - 90
IPS = []
for i in range(1, len(CL)-1):
    d = (DIRS[i].angle_deg - DIRS[i-1].angle_deg + 180) % 360 - 180
    if abs(d) > .5: IPS.append((STA[i], d))
print("轉折點", IPS)
def dms(a): m = round(abs(a)*60); return f"{m//60}°{m%60:02d}'"

PL(msp, CL, "C-CNTR").dxf.flags = 128
for sg in (1, -1):                                           # 牆：閉合聚合線
    PL(msp, [at(s, sg*B/2) for s in STA] + [at(s, sg*OUT) for s in reversed(STA)], "C-STRC", True)
    PL(msp, [at(0, sg*1.5) - DIRS[0]*10] + [at(s, sg*1.5) for s in STA], "C-EXST")     # 現況溝頂（寬約 3 m）
for s in STA:
    a = ang(s)
    msp.add_blockref("STA_TICK", at(s), dxfattribs=dict(layer="C-CNTR", rotation=a, xscale=.5, yscale=.5, zscale=.5))
    p = at(s, 4.6); T(msp, sta(s), p.x, p.y, 2.5, "500", "MC", a, "C-CNTR")
    if 0 < s < L and s != DROP_STA:
        for sg in (1, -1): LN(msp, at(s, sg*B/2), at(s, sg*OUT), "C-STRC-JONT")
LN(msp, at(DROP_STA, OUT), at(DROP_STA, -OUT), "C-STRC"); LN(msp, at(DROP_STA-DWALL, B/2), at(DROP_STA-DWALL, -B/2), "C-STRC")
# 既有箱涵（尺寸不詳，僅示意位置）
d = DIRS[-1]; n_ = d.orthogonal(); e = CL[-1]
PL(msp, [e+n_*1.6, e+n_*1.6+d*11, e-n_*1.6+d*11, e-n_*1.6], "C-EXST", True)
for s, o in ((30, -1), (165.5, 1)):
    msp.add_blockref("FLOW_ARROW", at(s, o*4.5), dxfattribs=dict(layer="C-WATR", rotation=ang(s), xscale=.5, yscale=.5, zscale=.5))
    p = at(s+4.5, o*7.0); T(msp, "流向", p.x, p.y, 2.5, "500", "MC", ang(s))
def call(s, dx, dy, lines, side):
    p = at(s); q_ = p + Vec2(dx, dy); LD([p, q_, q_ + Vec2(2 if side == "R" else -2, 0)], lines, "500", side, 2.5)
def en(s): p = at(s); return [f"N {p.y:.3f}", f"E {p.x:.3f}"]
call(0, -4, -7.5, ["起點 0K+000（上游）", f"溝底 EL. {inv(0):.3f}", *en(0)], "R")
call(IPS[0][0], -6, -12, [f"轉折點 IP1 {sta(IPS[0][0])}", f"右偏 {dms(IPS[0][1])}", *en(IPS[0][0])], "L")
call(DROP_STA, -4, -10, ["跌水 0K+120　落差 0.50 m", f"溝底 EL. {inv(DROP_STA):.3f} → {inv(DROP_STA, 'd'):.3f}", *en(DROP_STA)], "R")
call(IPS[1][0], 3, -8, [f"轉折點 IP2 {sta(IPS[1][0])}", f"左偏 {dms(IPS[1][1])}", *en(IPS[1][0])], "R")
call(L, -3, -11, ["終點 0K+200（接既有箱涵）", f"箱涵入口底高 EL. {CULVERT:.2f}", *en(L)], "L")
p = e + d*6.5 - n_*3.4; T(msp, "既有箱涵", p.x, p.y, 2.5, "500", "MC", ang(190))
p = at(0, 4) - DIRS[0]*8.5; T(msp, "現況土溝", p.x, p.y, 2.5, "500", "MC", ang(0))
p = at(50, -OUT); LD([p, p+Vec2(-3, -17), p+Vec2(-1, -17)], ["新設 U 型溝", "淨寬 2.00 m、外寬 2.50 m"], "500", "R", 2.5)
p = at(56, 1.5); LD([p, p+Vec2(-4, 10), p+Vec2(-6, 10)], ["現況溝頂（寬約 3.0 m）"], "500", "L", 2.5)
MS = 100.0
LN(msp, at(MS, 12.8), at(MS, 6.6), "C-MTCH"); LN(msp, at(MS, -3), at(MS, -15), "C-MTCH")
p = at(MS, 14.2); T(msp, "接圖線", p.x, p.y, 2.5, "500", "MC")
GE, GN = range(251280, 251521, 20), range(2751780, 2751861, 20)
for ex in GE:
    for ny in GN:
        LN(msp, (ex-1.5, ny), (ex+1.5, ny), "C-GRID"); LN(msp, (ex, ny-1.5), (ex, ny+1.5), "C-GRID")

s1 = sheet("C-01", "平面圖", "1:500", "m（座標 TWD97）")
VPW, VPH = 240, 112
for (x, y, cx, cy, name, rng) in [(30, 168, 251343, 2751811, "平面圖（一）", "0K+000～0K+100"), (30, 34, 251449, 2751823, "平面圖（二）", "0K+100～0K+200")]:
    VP(s1, x, y, VPW, VPH, cx, cy, "500")
    PL(s1, [(x, y), (x+VPW, y), (x+VPW, y+VPH), (x, y+VPH)], "G-TABL", True)
    for ex in GE:
        X = x + VPW/2 + (ex-cx)/.5
        if x+8 < X < x+VPW-8:
            LN(s1, (X, y), (X, y+2), "G-TABL"); LN(s1, (X, y+VPH), (X, y+VPH-2), "G-TABL"); T(s1, f"E {ex}", X, y-2.8, 2.2, al="MC")
    for ny in GN:
        Y = y + VPH/2 + (ny-cy)/.5
        if y+8 < Y < y+VPH-8:
            LN(s1, (x, Y), (x+2, Y), "G-TABL"); LN(s1, (x+VPW, Y), (x+VPW-2, Y), "G-TABL"); T(s1, f"N {ny}", x-3.2, Y, 2.2, al="MC", rot=90)
    VT(s1, x+VPW/2, y-13, name, f"S = 1:500　{rng}")
s1.add_blockref("NORTH_ARROW", (292, 30), dxfattribs=dict(layer="G-TEXT"))
T(s1, "座標北", 292, 20, 2.2, al="MC")
T(s1, "控制點座標表（TWD97，m）", 278, 280, 3)
rows = [["點位", "樁號", "N", "E", "偏角"]]
for nm, s, dv in [("起點", 0, "－"), ("IP1", IPS[0][0], "右 "+dms(IPS[0][1])), ("跌水", DROP_STA, "－"), ("IP2", IPS[1][0], "左 "+dms(IPS[1][1])), ("終點", L, "－")]:
    p = at(s); rows.append([nm, sta(s), f"{p.y:.3f}", f"{p.x:.3f}", dv])
table(s1, 278, 275, [18, 24, 33, 31, 24], rows)
T(s1, "索引圖　S = 1:2000", 278, 231, 3)
VP(s1, 280, 198, 126, 28, 251400, 2751812, 2.0, ["G-TEXT", "C-CNTR", "C-GRID", "C-WATR", "C-MTCH", "C-STRC-JONT"])
kx = lambda e_: 343 + (e_-251400)/2
ky = lambda n__: 212 + (n__-2751812)/2
for s, t, dy in [(0, "0K+000", 5), (80, "IP1", 5), (120, "跌水", -5), (140, "IP2", 5), (200, "0K+200", 5)]:
    p = at(s); T(s1, t, kx(p.x), ky(p.y)+dy, 2.0, al="MC")
T(s1, "圖例", 278, 190, 3)
for i, (la, t) in enumerate([("C-STRC", "新設 U 型溝牆面線（內、外緣）"), ("C-CNTR", "新溝中心線（同現況中心線）"), ("C-EXST", "現況溝頂線、既有構造物（示意）"), ("C-STRC-JONT", "伸縮縫（牆身，每 20 m）"), ("C-MTCH", "接圖線")]):
    y = 183-i*6; LN(s1, (280, y), (302, y), la); T(s1, t, 306, y, 2.5)
T(s1, "說明", 278, 150, 3)
MT(s1, "\\P".join(["1. 單位：m；座標系統 TWD97；圖上方向為座標北。",
  "2. 新溝中心線同現況；轉折點採折角斜接，未設圓弧。",
  "3. 現況溝頂線依「寬約 3.0 m」由中心線兩側各 1.5 m 繪製，非實測邊線。",
  "4. 既有箱涵只有入口底高資料，圖示寬度及長度為示意，須現場補測。",
  "5. 伸縮縫位於 0K+020 起每 20 m；0K+120 與跌水同一位置。",
  "6. 洩水孔 D75 左右兩側每 2 m 一支，自 0K+001 起（單側 100 支，全線 200 支），本圖比例過小未逐支繪出。",
  "7. 0K+080 右岸高程 12.76 疑為誤記，見 C-02，施工前須複測。"]), 278, 145, 128, 2.5)

# ═════════ C-02 縱斷面（橫 1:1，縱放大 5 倍）═════════
PX0, PY0, DAT, VE = 251300.0, 2751500.0, 10.0, 5.0
P = lambda s, el: (PX0+s, PY0+(el-DAT)*VE)
RH = 3.5; XH, XT, XR = -27.5, -5.0, 212.0
for el in range(10, 16):
    LN(msp, P(XT, el), P(XR, el), "C-GRID"); T(msp, f"{el:.1f}", P(XT-1, el)[0], P(0, el+(.17 if el == 10 else 0))[1], 2.2, "500", "MR")
T(msp, "EL.（m）", P(XT-1, 0)[0], P(0, 15.45)[1], 2.2, "500", "MR")
LN(msp, P(XT, 10), P(XT, 15.2), "G-TABL")
for s in STA: LN(msp, P(s, 10), P(s, 15), "C-GRID")
PL(msp, [P(r["sta"], r["left_bank"]) for r in SURV], "C-EXST-LBNK"); PL(msp, [P(r["sta"], r["right_bank"]) for r in SURV], "C-EXST-RBNK")
PL(msp, [P(r["sta"], r["invert"]) for r in SURV], "C-EXST-INVT")
D = DROP_STA; iu, idn = inv(D), inv(D, "d")
def slabs(F, a0=0.0, a1=L):
    """底版（含跌水牆）與 PC 的縱向輪廓：F 是座標轉換，a0～a1 是樁號範圍"""
    a = D-DWALL
    return ([F(a0, inv(a0)), F(D, iu), F(D, idn-TS), F(a, idn-TS), F(a, inv(a)-TS), F(a0, inv(a0)-TS)],
            [F(D, idn), F(a1, inv(a1)), F(a1, inv(a1)-TS), F(D, idn-TS)],
            [F(a0, inv(a0)-TS), F(a, inv(a)-TS), F(a, inv(a)-TS-TPC), F(a0, inv(a0)-TS-TPC)],
            [F(a-PCX, idn-TS), F(D, idn-TS), F(a1, inv(a1)-TS), F(a1, inv(a1)-TS-TPC), F(D, idn-TS-TPC), F(a-PCX, idn-TS-TPC)])
for i, pts in enumerate(slabs(P)): PL(msp, pts, "C-STRC" if i < 2 else "C-STRC-PCC", True)
PL(msp, [P(0, inv(0)), P(0, inv(0)+H), P(D, iu+H), P(D, iu)], "C-STRC"); PL(msp, [P(D, idn+H), P(L, inv(L)+H), P(L, inv(L))], "C-STRC")
LN(msp, P(0, wl(0)), P(D, wl(D)), "C-WATR"); LN(msp, P(D, wl(D, "d")), P(L, wl(L)), "C-WATR")
for s in STA:
    if 0 < s < L and s != D: LN(msp, P(s, inv(s)), P(s, inv(s)+H), "C-STRC-JONT")
LN(msp, P(L, CULVERT), P(XR, CULVERT), "C-EXST")
for s, t in [(0, "起點"), (80, "IP1（右偏 "+dms(IPS[0][1])+"）"), (120, "跌水 0.50 m"), (140, "IP2（左偏 "+dms(IPS[1][1])+"）"), (200, "終點、既有箱涵")]:
    T(msp, t, P(s, 0)[0]+(2 if s == 200 else 4 if s == 140 else 0), P(0, 15.3)[1], 2.2, "500", "MC")
EL(*P(8, inv(8)), inv(0), "500"); EL(*P(D-1.6, inv(D-1.6)), iu, "500", "L"); EL(*P(D+6, inv(D+6)), idn, "500"); EL(*P(L-1.5, inv(L-1.5)), CULVERT, "500", "L")
for s, t in [(50, "S = 1/400"), (170, "S = 1/160")]: T(msp, t, P(s, 0)[0], P(0, inv(s)+.55)[1], 2.5, "500", "MC")
for s in (30, 109, 150): WM(*P(s, wl(s)), "500")
for s, t in [(30, f"設計水位（正常水深）"), (150, f"設計水位（正常水深）")]:
    T(msp, t, P(s, 0)[0], P(0, wl(s)-(.42 if s == 30 else .5))[1], 2.2, "500", "MC")
T(msp, "設計牆頂", *P(170, inv(170)+H-.28), 2.2, "500", "MC"); T(msp, "底版厚 0.30、PC 厚 0.10", *P(30, 11.35), 2.2, "500", "MC")
p = P(SUSPECT, 12.76); LD([p, (p[0]-5, P(0, 11.2)[1]), (p[0]-7, P(0, 11.2)[1])], ["※右岸 12.76 疑為誤記，須複測"], "500", "L", 2.2)
ROWS = ["樁號", "左岸地盤高", "右岸地盤高", "現況溝底高", "設計溝底高", "設計牆頂高", "設計水位", "坡度"]
f3 = lambda v: f"{v:.3f}"
for j in range(9): LN(msp, (PX0+XH, PY0-j*RH), (PX0+XR, PY0-j*RH), "G-TABL")
for xx in (XH, XT, XR): LN(msp, (PX0+xx, PY0), (PX0+xx, PY0-8*RH), "G-TABL")
for j, n in enumerate(ROWS): T(msp, n+("" if j in (0, 7) else "（m）"), PX0+(XH+XT)/2, PY0-(j+.5)*RH, 2.5, "500", "MC")
LN(msp, (PX0+D, PY0-4*RH), (PX0+D, PY0-8*RH), "G-TABL")
def cell(s, j, t, dx=0): T(msp, t, PX0+s+dx, PY0-(j+.5)*RH, 2.5, "500", "MC")
for r in SURV:
    s = r["sta"]
    LN(msp, (PX0+s, PY0), (PX0+s, PY0-.4), "G-TABL")
    cell(s, 0, sta(s)); cell(s, 1, f"{r['left_bank']:.2f}"); cell(s, 2, f"{r['right_bank']:.2f}"+("※" if s == SUSPECT else "")); cell(s, 3, f"{r['invert']:.2f}")
    for j, fn in ((4, inv), (5, lambda *a: inv(*a)+H), (6, wl)):
        if s == D: cell(s, j, f3(fn(s, "u")), -4.4); cell(s, j, f3(fn(s, "d")), 4.4)
        else: cell(s, j, f3(fn(s)))
for x, t in [(50, "1/400（0K+000～0K+120）"), (110, "1/400"), (160, "1/160（0K+120～0K+200）")]: cell(x, 7, t)

s2 = sheet("C-02", "縱斷面圖", "橫 1:500，縱 1:100", "m；詳圖尺寸 mm")
vh = 114
VP(s2, 24, 166, 265, vh, PX0+XH+132.5/2, PY0, "500"); VT(s2, 130, 156, "縱斷面圖（一）", "橫 1:500　縱 1:100　0K+000～0K+100")
x0 = 96.0; w2 = (XR-x0)*2
VP(s2, 69, 38, w2, vh, PX0+(x0+XR)/2, PY0, "500"); VT(s2, 130, 27, "縱斷面圖（二）", "橫 1:500　縱 1:100　0K+100～0K+200")
yb = 38+vh/2
for j in range(9): LN(s2, (24, yb-j*7), (69, yb-j*7), "G-TABL")
for xx in (24, 69): LN(s2, (xx, yb), (xx, yb-56), "G-TABL")
for j, n in enumerate(ROWS): T(s2, n+("" if j in (0, 7) else "（m）"), 46.5, yb-(j+.5)*7, 2.5, al="MC")
for el in range(10, 16): T(s2, f"{el:.1f}", 67, yb+(el-10)*10+(1.7 if el == 10 else 0), 2.2, al="MR")
T(s2, "EL.（m）", 67, yb+54.5, 2.2, al="MR"); LN(s2, (69, yb), (69, yb+52), "G-TABL")

# 跌水詳圖 1:50（不變形）
DX, DY = 251460.0, 2751400.0
F = lambda s, el: (DX+s-D, DY+el-idn)
aL, aR = D-1.75, D+1.55
for i, pts in enumerate(slabs(F, aL, aR)):
    HA(PL(msp, pts, "C-STRC" if i < 2 else "C-STRC-PCC", True), "AR-CONC" if i < 2 else "ANSI37", .0012 if i < 2 else .012)
PL(msp, [F(aL, inv(aL)+H), F(D, iu+H), F(D, idn+H), F(aR, inv(aR)+H)], "C-STRC"); LN(msp, F(D, iu), F(D, idn+H), "C-STRC-JONT")
LN(msp, F(aL, wl(aL)), F(D, wl(D)), "C-WATR"); LN(msp, F(D, wl(D, "d")), F(aR, wl(aR)), "C-WATR")
WM(*F(D-.3, wl(D-.3)), "50"); WM(*F(D+1.25, wl(D+1.25)), "50")
EL(*F(D-.12, inv(D-.12)), iu, "50", "L"); EL(*F(D+.55, inv(D+.55)), idn, "50")
T(msp, "正常水深", *F(D-1.2, wl(D)-.13), 2, "50", "MC"); T(msp, "正常水深", *F(D+.75, wl(D, "d")-.13), 2, "50", "MC")
DIM(F(D, idn), F(D, iu), F(D+.32, 0), "50", 90); DIM(F(D-DWALL, idn-TS), F(D, idn-TS), F(0, idn-TS-.38), "50")
DIM(F(aR, inv(aR)-TS), F(aR, inv(aR)), F(aR+.2, 0), "50", 90)
DIM(F(aL, inv(aL)-TS), F(aL, inv(aL)), F(aL-.18, 0), "50", 90); DIM(F(aL, inv(aL)), F(aL, inv(aL)+H), F(aL-.18, 0), "50", 90)
DIM(F(aR, inv(aR)), F(aR, inv(aR)+H), F(aR+.2, 0), "50", 90)
LD([F(D, idn+H-.1), F(D+.3, iu+H-.12), F(D+.4, iu+H-.12)], ["伸縮縫＋止水帶"], "50", "R", 2)
VP(s2, 312, 210, 96, 74, *F(D, 12.42), "50")
VT(s2, 345, 203, "跌水詳圖", "S = 1:50（尺寸 mm）")
T(s2, "水理計算成果（Q = 6.50 cms，n = 0.015）", 312, 194, 2.5)
table(s2, 312, 190, [27, 17, 17, 16, 19], [["區段", "水深 m", "流速 m/s", "福祿數", "出水高 m"]] +
      [[t, f3(h["y"]), f3(h["V"]), f3(h["Fr"]), f3(h["fb"])] for t, h in (("0K+000～120", HU), ("0K+120～200", HD))], 6, 2.0)
T(s2, "圖例", 312, 166, 3)
for i, (la, t) in enumerate([("C-EXST-LBNK", "左岸地盤線"), ("C-EXST-RBNK", "右岸地盤線"), ("C-EXST-INVT", "現況溝底線"), ("C-STRC", "設計牆頂、溝底、底版"), ("C-WATR", "設計水位（正常水深）"), ("C-STRC-JONT", "伸縮縫")]):
    y = 160-i*5.2; LN(s2, (314, y), (336, y), la); T(s2, t, 340, y, 2.5)
T(s2, "說明", 312, 126, 3)
MT(s2, "\\P".join(["1. 縱斷面圖縱向放大 5 倍繪製（圖面 Y＝高程差×5），高程以資料列為準，勿直接量取。",
  "2. 水面線為正常水深，未計跌水、轉折及箱涵迴水影響。",
  "3. 左右岸為面向下游。0K+120 資料列左為跌水上游、右為下游。",
  "4. ※ 0K+080 右岸 12.76 較相鄰樁低約 1 m，照測量值繪製，疑為 13.76 之誤，須複測。",
  "5. 跌水牆厚 300 為假設，配筋比照牆身雙層筋，待結構確認。",
  "6. 0K+060～0K+120（跌水上游側）設計溝底高於現況溝底，牆頂高出地盤。"]), 312, 121, 95, 2.3, ls=.95)

# ═════════ C-03 標準斷面 1:30 ═════════
AX, AY = 251300.0, 2751400.0
A = lambda x, y: (AX+x, AY+y)
def U(F): return PL(msp, [F(-OUT, H), F(-B/2, H), F(-B/2, 0), F(B/2, 0), F(B/2, H), F(OUT, H), F(OUT, -TS), F(-OUT, -TS)], "C-STRC", True)
def PCC(F): return PL(msp, [F(-OUT-PCX, -TS), F(OUT+PCX, -TS), F(OUT+PCX, -TS-TPC), F(-OUT-PCX, -TS-TPC)], "C-STRC-PCC", True)
uo = U(A); pc = PCC(A); holes = []
r = WEEP_D/2; xb = OUT+PCX+WORK; bot = -TS-TPC; xt = xb+(GL-bot)*SLOPE
for sg in (1, -1):
    holes.append(PL(msp, [A(sg*B/2, WEEP_H-r), A(sg*OUT, WEEP_H-r), A(sg*OUT, WEEP_H+r), A(sg*B/2, WEEP_H+r)], "C-STRC-HOLE", True))
    LN(msp, A(sg*(B/2-.06), WEEP_H), A(sg*(OUT+.06), WEEP_H), "C-CNTR")
    flt = PL(msp, [A(sg*OUT, WEEP_H-.15), A(sg*(OUT+.3), WEEP_H-.15), A(sg*(OUT+.3), WEEP_H+.15), A(sg*OUT, WEEP_H+.15)], "C-STRC-HOLE", True)
    HA(flt, "GRAVEL", .008)
    bf = PL(msp, [A(sg*OUT, GL), A(sg*OUT, -TS), A(sg*(OUT+PCX), -TS), A(sg*(OUT+PCX), bot), A(sg*xb, bot), A(sg*xt, GL)], "C-EXCV", True)
    HA(bf, "AR-SAND", .0022, [flt])
    LN(msp, A(sg*xt, GL), A(sg*3.75, GL), "C-EXST")
HA(uo, "AR-CONC", .0012, holes); HA(pc, "ANSI37", .01)
PL(msp, [A(-1.5, GL), A(-.6, .15), A(.6, .15), A(1.5, GL)], "C-EXST")
LN(msp, A(0, -.55), A(0, H+.2), "C-CNTR"); T(msp, "中心線", *A(0, H+.28), 2.2, "30", "MC")
for h, t in ((HU, "0K+000～120 正常水深"), (HD, "0K+120～200 正常水深")):
    LN(msp, A(-B/2, h["y"]), A(B/2, h["y"]), "C-WATR"); WM(*A(-.12, h["y"]), "30")
    T(msp, t, *A(.06, h["y"]+.13), 2, "30", "L")
    T(msp, f"h = {h['y']:.3f} m", *A(.06, h["y"]+.03), 2, "30", "L")
DIM(A(B/2, 0), A(B/2, WEEP_H), A(.9, 0), "30", 90)
xs = [-xb, -OUT-PCX, -OUT, -B/2, B/2, OUT, OUT+PCX, xb]
for a_, b_ in zip(xs, xs[1:]): DIM(A(a_, bot), A(b_, bot), A(0, bot-.27), "30", loc=A(math.copysign(OUT+PCX+.09, a_), bot-.335) if b_-a_ < .15 else None)
DIM(A(-OUT, bot), A(OUT, bot), A(0, bot-.51), "30"); DIM(A(-OUT-PCX, bot), A(OUT+PCX, bot), A(0, bot-.75), "30")
DV = -3.35
for y0_, y1_, xx in ((bot, -TS, -OUT-PCX), (-TS, 0, -OUT), (0, H, -OUT)): DIM(A(xx, y0_), A(xx, y1_), A(DV, 0), "30", 90, loc=A(DV+.065, y0_-.09) if y1_-y0_ < .15 else None)
DIM(A(-OUT-PCX, bot), A(-OUT, H), A(DV-.25, 0), "30", 90)
LD([A(2.05, 1.25), A(3.0, 1.38), A(3.05, 1.38)], ["回填（分層夯實）"], "30")
LD([A(xb+(.95-bot)*SLOPE, .95), A(3.0, .95), A(3.05, .95)], ["開挖線（示意）", "垂直 1：水平 0.5"], "30")
LD([A(OUT+.27, WEEP_H+.05), A(3.0, .5), A(3.05, .5)], ["濾料 300×300×300", "外包不織布（示意）"], "30")
LD([A(1.12, WEEP_H), A(1.9, .12), A(3.0, .12), A(3.05, .12)], ["洩水孔 D75 @2 m（兩側）"], "30")
LD([A(1.2, -.18), A(1.9, -.18), A(3.0, -.18), A(3.05, -.18)], ["混凝土 210 kgf/cm²"], "30")
LD([A(1.31, -.35), A(1.6, -.52), A(3.0, -.52), A(3.05, -.52)], ["PC 140 kgf/cm²，厚 100"], "30")
LD([A(3.3, GL), A(3.15, GL+.28), A(3.05, GL+.28)], ["現況地盤線（高程見 C-02）"], "30", "L")
LD([A(-1.38, 1.4933), A(-1.75, GL+.28), A(-1.85, GL+.28)], ["現況土溝（示意）"], "30", "L")

# 配筋
BX = 251320.0
R_ = lambda x, y: (BX+x, AY+y)
U(R_); PCC(R_)
c1 = COVER+D13/2; c2 = COVER+D13+D10/2; t0 = H-COVER          # 主筋、水平筋中心距混凝土面；牆筋頂高
xo, xi = OUT-c1, B/2+c1; yb_, yt_ = -TS+c1, -c1
RB = .045
def rb(pts, rad=RB):
    """鋼筋聚合線，內角加彎曲半徑"""
    out = [(*pts[0], 0)]
    for a_, b_, c_ in zip(pts, pts[1:], pts[2:]):
        a_, b_, c_ = Vec2(a_), Vec2(b_), Vec2(c_); d1, d2 = (a_-b_).normalize(), (c_-b_).normalize()
        half = math.acos(max(-1, min(1, d1.dot(d2))))/2; t_ = rad/math.tan(half)
        bl = math.tan((math.pi-2*half)/4)*(1 if (b_-a_).det(c_-b_) > 0 else -1)
        p1, p2 = b_+d1*t_, b_+d2*t_; out += [(p1.x, p1.y, bl), (p2.x, p2.y, 0)]
    out.append((*pts[-1], 0))
    return msp.add_lwpolyline(out, format="xyb", dxfattribs=dict(layer="C-RBAR"))
rb([R_(-xo, t0), R_(-xo, yb_), R_(xo, yb_), R_(xo, t0)])                       # 牆外側主筋＋底版下層主筋
hk = xo-.03
rb([R_(-hk, yt_-.16), R_(-hk, yt_), R_(hk, yt_), R_(hk, yt_-.16)])             # 底版上層主筋
yk = yb_+D13+D10
for sg in (1, -1): rb([R_(sg*xi, t0), R_(sg*xi, yk), R_(sg*(xi-.30), yk)])     # 牆內側主筋
def dot(x, y): msp.add_blockref("REBAR_D10", R_(x, y), dxfattribs=dict(layer="C-RBAR"))
for y in [i*SP for i in range(9)] + [t0-.015]:
    for sg in (1, -1): dot(sg*(OUT-c2), y); dot(sg*(B/2+c2), y)
for x in [i*SP for i in range(-5, 6)]: dot(x, -TS+c2); dot(x, -c2)
for sg in (1, -1): dot(sg*(OUT-c2-.03), -TS+c2); dot(sg*(OUT-c2-.03), -c2)
LX, RX = -1.95, 1.95
LD([R_(-xo, 1.5), R_(LX+.1, 1.5), R_(LX, 1.5)], ["牆外側主筋 D13@200"], "30", "L", 2.5)
LD([R_(-(OUT-c2), 1.0), R_(LX+.1, 1.12), R_(LX, 1.12)], ["牆外側水平筋 D10@200"], "30", "L", 2.5)
LD([R_(-.4, yb_), R_(-.55, -.66), R_(LX, -.66)], ["底版下層主筋 D13@200", "（與牆外側主筋連續）"], "30", "L", 2.5)
LD([R_(-.8, -TS+c2), R_(-.95, -.49), R_(LX, -.49)], ["底版下層縱向筋 D10@200"], "30", "L", 2.5)
LD([R_(xi, 1.5), R_(RX-.1, 1.5), R_(RX, 1.5)], ["牆內側主筋 D13@200", "（底部彎入底版 300）"], "30", "R", 2.5)
LD([R_(B/2+c2, 1.0), R_(RX-.1, 1.05), R_(RX, 1.05)], ["牆內側水平筋 D10@200"], "30", "R", 2.5)
LD([R_(-.7, yt_), R_(-.7, .5), R_(-.6, .5)], ["底版上層主筋 D13@200"], "30", "R", 2.5)
LD([R_(-.2, -c2), R_(-.62, .25), R_(-.52, .25)], ["底版上層縱向筋 D10@200"], "30", "R", 2.5)
DIM(R_(-OUT, H), R_(-B/2, H), R_(0, H+.18), "30"); DIM(R_(B/2, H), R_(OUT, H), R_(0, H+.18), "30"); DIM(R_(-B/2, H), R_(B/2, H), R_(0, H+.18), "30")
DIM(R_(B/2+c2, .8), R_(B/2+c2, 1.0), R_(.8, 0), "30", 90)
DIM(R_(OUT, -TS), R_(OUT, 0), R_(OUT+.3, 0), "30", 90); DIM(R_(OUT, 0), R_(OUT, H), R_(OUT+.3, 0), "30", 90)

# 洩水孔詳圖 1:10
WX = 251340.0
W = lambda x, y: (WX+x, AY+y)
PL(msp, [W(0, .3), W(TW, .3), W(TW, .76), W(0, .76)], "C-STRC", True)
PL(msp, [W(0, WEEP_H-r), W(TW, WEEP_H-r), W(TW, WEEP_H+r), W(0, WEEP_H+r)], "C-STRC-HOLE", True)
fl = PL(msp, [W(TW, WEEP_H-.15), W(TW+.3, WEEP_H-.15), W(TW+.3, WEEP_H+.15), W(TW, WEEP_H+.15)], "C-STRC-HOLE", True)
HA(fl, "GRAVEL", .006)
LN(msp, W(-.05, WEEP_H), W(TW+.05, WEEP_H), "C-CNTR")
for xx in (c2, TW-c2):
    for yy in (.4, .6): msp.add_blockref("REBAR_D10", W(xx, yy), dxfattribs=dict(layer="C-RBAR"))
for xx in (c1, TW-c1):                                        # 主筋在孔的前後，被孔遮住的一段不畫
    LN(msp, W(xx, .3), W(xx, WEEP_H-r), "C-RBAR"); LN(msp, W(xx, WEEP_H+r), W(xx, .76), "C-RBAR")
DIM(W(0, .3), W(COVER, .3), W(0, .25), "10"); DIM(W(0, .76), W(TW, .76), W(0, .82), "10"); DIM(W(0, WEEP_H-r), W(0, WEEP_H+r), W(-.07, 0), "10", 90)
DIM(W(c2, .4), W(c2, .6), W(-.14, 0), "10", 90)
DIM(W(TW, WEEP_H-.15), W(TW+.3, WEEP_H-.15), W(0, .27), "10")
DIM(W(TW+.3, WEEP_H-.15), W(TW+.3, WEEP_H+.15), W(TW+.36, 0), "10", 90)
T(msp, "溝內側", *W(-.13, .72), 2.2, "10", "MC"); T(msp, "回填側", *W(.42, .72), 2.2, "10", "MC")

s3 = sheet("C-03", "標準斷面圖與配筋", "1:30（洩水孔詳圖 1:10）", "尺寸 mm；高程、水深 m")
VP(s3, 24, 160, 284, 122, *A(.18, .55), "30"); VT(s3, 150, 153, "標準斷面圖", "S = 1:30（尺寸 mm）")
VP(s3, 24, 30, 284, 112, *R_(.18, .69), "30"); VT(s3, 150, 20, "配筋斷面圖", "S = 1:30（尺寸 mm）")
VP(s3, 314, 218, 94, 66, *W(.19, .54), "10"); VT(s3, 345, 210, "洩水孔詳圖", "S = 1:10（尺寸 mm）")
T(s3, "說明", 314, 199, 3)
MT(s3, "\\P".join(["1. 本圖尺寸、鋼筋間距單位 mm；高程、水深單位 m。",
  "2. 混凝土 fc' = 210 kgf/cm²；PC 墊底 140 kgf/cm²；鋼筋 fy = 4200 kgf/cm²。",
  "3. 牆與底版皆雙層筋，主筋 D13@200，水平筋（底版為縱向筋）D10@200。",
  "4. 保護層 50，量至最外層鋼筋（主筋）表面；主筋在外、水平筋在內。",
  "5. 洩水孔 D75，中心在溝底以上 500，兩側每 2 m 一支，自 0K+001 起，避開伸縮縫。水平筋排在孔中心上、下各 100，主筋排在孔中心前、後各 100，孔不切筋。",
  "6. 牆身伸縮縫每 20 m 一道，水平筋於縫處斷開；縫寬、填縫材、止水帶及底版是否同位置設縫待設計確認。",
  "7. 開挖坡 1:0.5、施工空間 500、濾料尺寸及現況土溝斷面為示意假設，須依地質調查及現場確認；開挖深度超過 1.5 m，須檢討擋土安全。",
  "8. 地盤線為示意：實際牆頂較地盤低 0.20 m 至高 0.44 m（不含 0K+080 右岸疑誤點），逐樁見 C-02。",
  "9. 鋼筋搭接、彎鉤及錨定長度依結構規範，待技師核定。"]), 314, 194, 94, 2.5)

# 模型空間分區說明（不在任何視埠內）
for x, y, h, t in [(251280, 2751880, 3, "【模型空間】C-01 平面圖：TWD97 真實座標，1 單位 = 1 m"),
                   (251272, 2751535, 3, "【模型空間】C-02 縱斷面：X = 251300＋樁號，Y = 2751500＋（高程－10）×5，非 TWD97 位置"),
                   (251294, 2751406, .6, "【模型空間】C-03 斷面、配筋、洩水孔與 C-02 跌水詳圖：1:1，1 單位 = 1 m，標註以 mm 顯示（DIMLFAC=1000）")]:
    msp.add_text(t, height=h, dxfattribs=dict(layer="G-TEXT", style="MSJH", insert=(x, y)))

doc.layouts.delete("Layout1")
doc.set_modelspace_vport(420, (251400, 2751640))
doc.layouts.set_active_layout("C-01 平面圖")
aud = doc.audit(); print("audit 錯誤", len(aud.errors), "修正", len(aud.fixes))
doc.saveas(HERE/"output.dxf")
for n, h in (("上游段", HU), ("下游段", HD)): print(n, {k: round(v, 4) for k, v in h.items()})
# 跌水下游側估算（臨界水深過堰、不計損失）
E1 = 1.5*YC+DROP; a, b = .05, YC
for _ in range(80):
    m = (a+b)/2; a, b = (m, b) if m+(Q/B)**2/2/G/m**2 > E1 else (a, m)
F1 = Q/B/a/math.sqrt(G*a); print("yc", round(YC, 3), "y1", round(a, 3), "F1", round(F1, 2), "y2", round(a/2*(math.sqrt(1+8*F1**2)-1), 3))
