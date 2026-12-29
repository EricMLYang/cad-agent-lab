"""排水溝改善工程：讀 survey.csv，產生 output.dxf（C-01 平面、C-02 縱斷面、C-03 標準斷面與配筋）。
用法：python draw.py        圖上的數字都由這裡的設計值和測量值算出來。單位：公尺。"""
import csv, math
from pathlib import Path
import ezdxf
from ezdxf.enums import TextEntityAlignment as TA
from ezdxf.math import Vec2
from ezdxf.render import mleader
from scipy.optimize import brentq

HERE = Path(__file__).resolve().parent
DATA = HERE if (HERE/"survey.csv").exists() else HERE.parent/"input"      # 測量資料放在旁邊，或在 repo 的 input/
# ───────────── 設計值（brief.md）─────────────
B, H, TW, TS, TPC, EPC = 2.00, 1.80, 0.25, 0.30, 0.10, 0.10   # 淨寬 淨高 牆厚 底版厚 PC厚 PC外伸
L_ALL, S_DROP, DROP, EL0, G1, G2, EL_BOX = 200., 120., 0.50, 12.32, 1/400, 1/160, 11.02
Q, MANN, FB_MIN, G = 6.50, 0.015, 0.30, 9.81
COVER, D13, D10, SP = 0.05, 0.013, 0.010, 0.20
WEEP_Z, WEEP_D, WEEP_SP, JOINT = 0.50, 0.075, 2.0, 20.
# 製圖假設（需求沒有給，圖上有註明）
TDROP = 0.30          # 跌水立牆厚
WORK, EXC = 0.30, 0.5  # 開挖工作空間、開挖坡 1:0.5（示意）
HOOK = 0.16           # 彎鉤（示意）
DATE = "2026-12-27"
OUT = B/2 + TW        # 牆外緣到中心線

rows = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(open(DATA/"survey.csv", encoding="utf-8-sig"))]
STA = [r["sta"] for r in rows]; CL = [Vec2(r["e"], r["n"]) for r in rows]
def inv(s, down=False):
    """設計溝底；0K+120 有上、下游兩個值"""
    if s < S_DROP or (s == S_DROP and not down): return EL0 - s*G1
    return EL0 - S_DROP*G1 - DROP - (s - S_DROP)*G2
assert abs(inv(L_ALL) - EL_BOX) < 1e-9, "溝底接不上箱涵"
for a, b, s, t in zip(CL, CL[1:], STA, STA[1:]): assert abs(a.distance(b) - (t - s)) < .005, "樁距跟座標不合"
def km(s): return f"{int(s//1000)}K+{s % 1000:03.0f}"

def hyd(slope):
    f = lambda y: B*y*(B*y/(B + 2*y))**(2/3)*math.sqrt(slope)/MANN - Q
    y = brentq(f, .05, 5); v = Q/(B*y)
    return dict(y=y, A=B*y, P=B + 2*y, R=B*y/(B + 2*y), v=v, Fr=v/math.sqrt(G*y), fb=H - y)
HY = [hyd(G1), hyd(G2)]; q = Q/B; YC = (q*q/G)**(1/3)
E1 = 1.5*YC + DROP                                     # 跌水頂臨界流、不計損失，對下游溝底的比能
Y1 = brentq(lambda y: y + q*q/(2*G*y*y) - E1, .05, YC); FR1 = q/Y1/math.sqrt(G*Y1); Y2 = Y1/2*(math.sqrt(1 + 8*FR1**2) - 1)
def ws(s, down=False): return inv(s, down) + HY[1 if s > S_DROP or down else 0]["y"]
def top(s, down=False): return inv(s, down) + H
def cross0(k):  # 牆頂開始高出地盤的里程
    for i in range(len(rows) - 1):
        a, b = rows[i][k] - top(STA[i]), rows[i+1][k] - top(STA[i+1])
        if a >= 0 > b: return STA[i] + (STA[i+1] - STA[i])*a/(a - b)
S_HIGH = min(cross0("left_bank"), cross0("right_bank"))
I120, I80 = STA.index(120.), STA.index(80.)
_f = [inv(s) - r["invert"] for s, r in zip(STA, rows)]; _i = next(i for i, v in enumerate(_f) if v > 0)      # 新溝底比現況溝底高的範圍
S_FILL = STA[_i-1] + 20*_f[_i-1]/(_f[_i-1] - _f[_i]); FILL_MAX = max(_f[:I120+1]); LOW = min((r["invert"] - (inv(s) - TS - TPC), s) for s, r in zip(STA, rows)); assert max(_f[I120+1:]) < 0
HIGH_MAX = max(top(s) - r[k] for s, r in zip(STA, rows) if s <= S_DROP for k in ("left_bank", "right_bank") if not (s == 80 and k == "right_bank"))
R80, R80I = rows[I80]["right_bank"], (rows[I80-1]["right_bank"] + rows[I80+1]["right_bank"])/2 + 1e-9

# ───────────── 圖檔、圖層、字型 ─────────────
doc = ezdxf.new("R2018", setup=False); doc.header["$INSUNITS"] = 6; doc.header["$MEASUREMENT"] = 1
doc.header["$LTSCALE"] = 1; doc.header["$PSLTSCALE"] = 1; doc.header["$LUNITS"] = 2; doc.header["$LUPREC"] = 3
msp = doc.modelspace()
for n, d, p in (("CENTER", "中心線", [8, -1.5, 1.5, -1.5]), ("DASHED", "虛線", [3, -1.5]), ("DASHDOT", "一點鏈線", [5, -1.2, .6, -1.2]), ("PHANTOM", "兩點鏈線", [8, -1.5, 1.5, -1.5, 1.5, -1.5]), ("WATER", "水面線", [6, -1.2])):
    doc.linetypes.add(n, [sum(map(abs, p))] + p, description=d)
LAY = {  # 名稱: (顏色, 線型, 線寬, 說明)
 "C-STRC": (7, "Continuous", 50, "新設構造物外輪廓"), "C-STRC-INNR": (8, "Continuous", 18, "新設構造物內緣、看到的線、PC"),
 "C-STRC-HIDN": (8, "DASHED", 18, "新設構造物隱藏線"), "C-JOIN": (6, "Continuous", 25, "伸縮縫"), "C-DRAN": (4, "Continuous", 25, "洩水孔"),
 "C-EXST": (34, "DASHED", 18, "現況：溝底、溝頂、既有箱涵、地盤"), "C-EXST-LBNK": (94, "PHANTOM", 18, "現況左岸地盤"), "C-EXST-RBNK": (30, "DASHDOT", 18, "現況右岸地盤"),
 "C-CNTR": (1, "CENTER", 13, "中心線、樁號刻度"), "C-WATR": (5, "WATER", 18, "水面線、流向"), "C-WATR-DETL": (5, "Continuous", 18, "放大圖的流向"),
 "C-EXCV": (32, "DASHDOT", 25, "開挖線（示意）"), "C-RBAR": (1, "Continuous", 35, "鋼筋"), "G-HATC": (8, "Continuous", 9, "填充"),
 "G-DIMS": (96, "Continuous", 18, "尺寸"), "G-DIMS-DETL": (96, "Continuous", 18, "放大圖尺寸"), "G-TEXT": (7, "Continuous", 18, "文字"), "G-TEXT-DETL": (7, "Continuous", 18, "放大圖文字"),
 "G-GRID": (9, "Continuous", 9, "座標格、縱斷面格線"), "G-TABL": (8, "Continuous", 13, "表格線"), "G-FRAM": (7, "Continuous", 50, "圖框、圖簽"), "G-VPRT": (8, "Continuous", 9, "視埠框，不出圖")}
for n, (c, lt, lw, d) in LAY.items(): l = doc.layers.add(n, color=c, linetype=lt, lineweight=lw); l.description = d
doc.layers.get("G-VPRT").dxf.plot = 0
st = doc.styles.add("TC", font="msjh.ttc"); st.set_extended_font_data("Microsoft JhengHei"); doc.styles.get("Standard").dxf.font = "msjh.ttc"
def dimstyle(name, k, lfac=1.):
    d = doc.dimstyles.new(name)
    for a, v in dict(dimscale=k, dimtxt=2.5, dimasz=1.8, dimexe=1., dimexo=1., dimgap=.8, dimdec=2, dimzin=0, dimlfac=lfac, dimtad=1, dimtih=0, dimtoh=0, dimtxsty="TC", dimlunit=2, dimdsep=46, dimtmove=2, dimtix=0, dimtofl=1, dimclrd=0, dimclre=0, dimclrt=0, dimadec=0).items(): d.set_dxf_attrib(a, v)
dimstyle("D-1-30", .03); dimstyle("D-1-100", .1); dimstyle("D-1-500", .5)

# ───────────── 小工具。k＝紙上 1 mm 在該空間的長度 ─────────────
def txt(sp, s, p, k=1., h=2.5, al=TA.MIDDLE_CENTER, rot=0, layer="G-TEXT"):
    return sp.add_text(s, height=h*k, rotation=rot, dxfattribs=dict(layer=layer, style="TC")).set_placement(p, align=al)
def pl(sp, pts, layer, close=False, k=None): return sp.add_lwpolyline([(p[0], p[1]) for p in pts], close=close, dxfattribs=dict(layer=layer, **({"ltscale": .6} if k else {})))
def ln(sp, a, b, layer, k=None): return sp.add_line(a, b, dxfattribs=dict(layer=layer, **({"ltscale": .6} if k else {})))
def dim(p1, p2, base, style, ang=0, layer="G-DIMS", loc=None):
    d = msp.add_linear_dim(base=base, p1=p1, p2=p2, angle=ang, dimstyle=style, dxfattribs=dict(layer=layer), location=loc); d.render(); return d
def bound(entity, pat, scale, ang=0):
    """填充綁在閉合聚合線上"""
    pts = [(x, y) for x, y in entity.get_points("xy")]; h = msp.add_hatch(dxfattribs=dict(layer="G-HATC")); h.set_pattern_fill(pat, color=256, scale=scale, angle=ang)
    for l in h.pattern.lines: l.base_point = l.base_point + Vec2(pts[0])
    h.associate(h.paths.add_polyline_path(pts, is_closed=True), [entity]); return h
LATE = []                                              # 有遮罩的字最後才畫：遮罩只蓋得住比它先畫的線
def late(f): return lambda *a, **kw: LATE.append((f, a, kw))
@late
def label(s, p, k, rot=0, layer="G-TEXT", h=2.5):
    """有遮罩的字，壓在格線上也看得清楚"""
    msp.add_mtext(s, dxfattribs=dict(layer=layer, style="TC", char_height=h*k, insert=p, attachment_point=5, rotation=rot)).set_bg_color("canvas", scale=1.15)
@late
def lead(s, tip, at, k, layer="G-TEXT", right=None):
    """多重引線：tip 箭頭，at 文字；文字有遮罩"""
    right = at[0] >= tip[0] if right is None else right; m = msp.add_multileader_mtext("Standard", dxfattribs=dict(layer=layer))
    m.set_content(s, style="TC", char_height=2.5*k, alignment=mleader.TextAlignment.left if right else mleader.TextAlignment.right)
    m.set_arrow_properties(size=1.8*k); m.set_connection_properties(landing_gap=.8*k, dogleg_length=2*k)
    m.add_leader_line(mleader.ConnectionSide.left if right else mleader.ConnectionSide.right, [Vec2(tip)]); m.build(insert=Vec2(at)); c = m.multileader.context.mtext; c.has_bg_fill = c.use_window_bg_color = 1; c.bg_scale_factor = 1.1
W = lambda c: 1.42 if ord(c) > 255 else .80       # AutoCAD 的字高是大寫字高，中文字寬約 1.4 倍
def wrap(s, mm, h=2.5, hang="　"):
    out, cur, w = [], "", 0
    for c in s:
        if w + W(c)*h > mm and c not in "，。、）；：": out.append(cur); cur, w = hang, W(hang or "a")*h*bool(hang)
        cur += c; w += W(c)*h
    return out + [cur]
def para(sp, lines, x, y, mm, h=2.5, layer="G-TEXT"):
    """一段一段的說明，回傳最底下的 y（紙空間）"""
    ls = [w for s in lines for w in wrap(s, mm, h)]
    sp.add_mtext("\\P".join(ls), dxfattribs=dict(layer=layer, style="TC", char_height=h, insert=(x, y), attachment_point=1)); return y - h*1.67*len(ls)
def head(sp, s, x, y): txt(sp, s, (x, y), h=3.5, al=TA.TOP_LEFT); return y - 6.5
def title(sp, s, scale, x, y):
    txt(sp, s, (x, y), h=5, al=TA.BOTTOM_LEFT); w = sum(W(c) for c in s)*5
    ln(sp, (x, y - 1.6), (x + w, y - 1.6), "G-FRAM"); txt(sp, scale, (x + w + 4, y), h=3, al=TA.BOTTOM_LEFT)
def table(sp, data, x, y, cols, rh=6., aligns=None):
    X = [x + sum(cols[:i]) for i in range(len(cols) + 1)]; n = len(data)
    for i in range(n + 1): ln(sp, (x, y - i*rh), (X[-1], y - i*rh), "G-TABL")
    for a in X: ln(sp, (a, y), (a, y - n*rh), "G-TABL")
    for i, r in enumerate(data):
        for j, s in enumerate(r): txt(sp, s, ((X[j] + X[j+1])/2, y - (i + .5)*rh))
    return y - n*rh

# ───────────── 圖塊 ─────────────
b = doc.blocks.new("FLOW-ARROW"); b.add_solid([(4, 0), (-4, 1.1), (-4, -1.1)], dxfattribs=dict(layer="0"))
b = doc.blocks.new("NORTH-ARROW"); b.add_lwpolyline([(0, 14), (-4, 0), (0, 3.5)], close=True, dxfattribs=dict(layer="0")); b.add_solid([(0, 14), (4, 0), (0, 3.5)], dxfattribs=dict(layer="0"))
b.add_text("N", height=4, dxfattribs=dict(layer="0", style="TC")).set_placement((0, 15.5), align=TA.BOTTOM_CENTER)
for n, s in (("EL-MARK", 1), ("EL-MARK-L", -1)):
    b = doc.blocks.new(n); b.add_lwpolyline([(0, 0), (1.2, 1.8), (-1.2, 1.8)], close=True, dxfattribs=dict(layer="0")); b.add_line((-1.2*s, 1.8), (18*s, 1.8), dxfattribs=dict(layer="0"))
    b.add_attdef("EL", text="EL. 0.00", height=2.5, dxfattribs=dict(layer="0", style="TC", prompt="高程")).set_placement((1.6*s, 2.6), align=TA.BOTTOM_LEFT if s > 0 else TA.BOTTOM_RIGHT)
b = doc.blocks.new("BREAK"); b.add_lwpolyline([(0, -8), (0, -1.5), (-1.2, -.7), (1.2, .7), (0, 1.5), (0, 8)], dxfattribs=dict(layer="0"))
b = doc.blocks.new("RBAR-D10"); h = b.add_hatch(dxfattribs=dict(layer="0", color=0)); h.set_solid_fill(color=0); h.paths.add_edge_path().add_arc((0, 0), D10/2, 0, 360); b.add_circle((0, 0), D10/2, dxfattribs=dict(layer="0"))
def el(p, v, k, left=False, layer="G-TEXT"): r = msp.add_blockref("EL-MARK-L" if left else "EL-MARK", p, dxfattribs=dict(layer=layer, xscale=k, yscale=k, zscale=k)); r.add_auto_attribs({"EL": f"EL. {v:.2f}"})
TB = doc.blocks.new("TITLE-BLOCK"); TWD, THT = 138, 42   # 左下角為插入點
TB.add_lwpolyline([(0, 0), (TWD, 0), (TWD, THT), (0, THT)], close=True, dxfattribs=dict(layer="G-FRAM"))
for y in (7, 14, 21, 32): TB.add_line((0, y), (TWD, y), dxfattribs=dict(layer="G-TABL"))
for x, y0, y1 in ((TWD/2, 7, 21), (92, 21, 32)): TB.add_line((x, y0), (x, y1), dxfattribs=dict(layer="G-TABL"))
def tl(s, x, y, h=2.5, al=TA.MIDDLE_LEFT): TB.add_text(s, height=h, dxfattribs=dict(layer="G-TEXT", style="TC")).set_placement((x, y), align=al)
def ta(tag, x, y, h=2.5, al=TA.MIDDLE_LEFT): TB.add_attdef(tag, text="", height=h, dxfattribs=dict(layer="G-TEXT", style="TC", prompt=tag)).set_placement((x, y), align=al)
ta("工程名稱", 2, 37, 3.5); tl("圖名", 2, 26.5); ta("圖名", 12, 26.5, 5); tl("圖號", 94, 26.5); ta("圖號", 105, 26.5, 5)
tl("比例", 2, 17.5); ta("比例", 12, 17.5); tl("日期", 71, 17.5); ta("日期", 81, 17.5); tl("版次", 107, 17.5); ta("版次", 117, 17.5)
tl("設計", 2, 10.5); ta("設計", 12, 10.5); tl("審核", 71, 10.5); ta("審核", 81, 10.5)
tl("單位", 2, 3.5); ta("單位", 12, 3.5); tl("初稿，未經技師或建築師審核", 71, 3.5)

RX = 272  # 右欄左緣
def sheet(name, no, ttl, scale):
    if "Layout1" in doc.layouts: doc.layouts.rename("Layout1", name); lay = doc.paperspace(name)
    else: lay = doc.layouts.new(name)
    lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm"); lay.dxf.layout_flags = 1
    lay.dxf.plot_configuration_file = "DWG To PDF.pc3"; lay.dxf.paper_size = "ISO_full_bleed_A3_(420.00_x_297.00_MM)"; lay.dxf.current_style_sheet = "monochrome.ctb"
    pl(lay, [(10, 10), (410, 10), (410, 287), (10, 287)], "G-FRAM", True)
    lay.add_blockref("TITLE-BLOCK", (RX, 10), dxfattribs=dict(layer="G-FRAM")).add_auto_attribs({"工程名稱": "排水溝改善工程", "圖名": ttl, "圖號": no, "比例": scale, "日期": DATE, "版次": "初稿", "設計": "", "審核": "", "單位": "公尺（鋼筋號數間距 mm）"})
    return lay
def view(lay, x, y, w, h, c, k, frozen=()):
    v = lay.add_viewport(center=(x + w/2, y + h/2), size=(w, h), view_center_point=c, view_height=h*k, dxfattribs=dict(layer="G-VPRT")); v.dxf.flags |= 16384; v.frozen_layers = list(frozen)
DETL = ("G-DIMS-DETL", "G-TEXT-DETL", "C-WATR-DETL", "C-DRAN", "C-STRC-HIDN")

# ═════════════ 平面（真實座標）═════════════
K = .5
def frame(s):
    i = min(int(s//20), len(CL) - 2); d = (CL[i+1] - CL[i]).normalize(); return CL[i] + d*(s - STA[i]), d
def at(s, o): p, d = frame(s); return p + d.orthogonal()*o          # o>0 是左岸
def off(o, s0=0., s1=L_ALL):
    """中心線平移 o；轉折處斜接"""
    pts = [at(s0, o)]
    for i, s in enumerate(STA):
        if not s0 < s < s1: continue
        a, c = (CL[i] - CL[i-1]).normalize(), (CL[i+1] - CL[i]).normalize(); n = (a.orthogonal() + c.orthogonal()).normalize(); pts.append(CL[i] + n*(o/n.dot(a.orthogonal())))
    i = len(CL) - 1; d = (CL[i] - CL[i-1]).normalize(); return pts + [CL[i] + d.orthogonal()*o if s1 == L_ALL else at(s1, o)]
defl = {STA[i]: math.degrees((CL[i] - CL[i-1]).angle_between(CL[i+1] - CL[i])) for i in range(1, len(CL) - 1)}; IPS = [s for s, a in defl.items() if a > 1]
pl(msp, CL, "C-CNTR", k=K)
pl(msp, off(OUT) + off(-OUT)[::-1], "C-STRC", True)
for sg in (1, -1): pl(msp, off(sg*B/2), "C-STRC-INNR"); pl(msp, off(sg*1.5), "C-EXST", k=K*.8); pl(msp, off(sg*(OUT + EPC)), "C-STRC-HIDN", k=.1)
ln(msp, at(S_DROP, OUT), at(S_DROP, -OUT), "C-STRC"); ln(msp, at(S_DROP - TDROP, B/2), at(S_DROP - TDROP, -B/2), "C-STRC-HIDN", .1)
for s in STA:
    p, d = frame(s); n = d.orthogonal()
    if s == L_ALL: p = CL[-1]
    elif s in IPS: n = (off(1.)[STA.index(s)] - p).normalize()
    ln(msp, p + n*1.9, p + n*4.5, "C-CNTR", .05); r = math.degrees(d.angle); txt(msp, km(s), p + n*6.2, K, rot=r)
    if 0 < s < L_ALL:
        for sg in (1, -1): ln(msp, p + n*sg*B/2, p + n*sg*OUT, "C-JOIN")
for i in range(1, int(L_ALL/WEEP_SP) + 1):  # 每節第一支離縫 1 m
    s = i*WEEP_SP - WEEP_SP/2
    for sg in (1, -1): ln(msp, at(s, sg*B/2), at(s, sg*OUT), "C-DRAN")
for s in (10, 30, 50, 70, 90, 110, 130, 150, 170, 190):
    p, d = frame(s); msp.add_blockref("FLOW-ARROW", p, dxfattribs=dict(layer="C-WATR", xscale=K*.8, yscale=K*.8, rotation=math.degrees(d.angle)))
for s, g in ((50, "1/400"), (107.6, "1/400"), (170, "1/160")): p, d = frame(s); label(f"流向　i = {g}", p - d.orthogonal()*4.2, K, math.degrees(d.angle))
# 上游現況土溝、下游既有箱涵（只示意位置）
p0, d0 = frame(0); p9 = CL[-1]; d9 = (CL[-1] - CL[-2]).normalize()
for sg in (1.5, -1.5): ln(msp, p0 + d0.orthogonal()*sg, p0 - d0*3 + d0.orthogonal()*sg, "C-EXST", K*.8); ln(msp, p9 + d9.orthogonal()*sg, p9 + d9*4 + d9.orthogonal()*sg, "C-EXST", K*.8)
E0, N0 = 251300, 2751800
for e in range(E0, E0 + 201, 20):
    for n in (N0, N0 + 20, N0 + 40): ln(msp, (e - 1.5, n), (e + 1.5, n), "G-GRID"); ln(msp, (e, n - 1.5), (e, n + 1.5), "G-GRID")
    txt(msp, f"E {e}", (e, N0 + 40 + 3), K)
for n in (N0, N0 + 20, N0 + 40): txt(msp, f"N {n}", (E0 - 4.5, n), K, al=TA.MIDDLE_RIGHT); txt(msp, f"N {n}", (E0 + 202.2, n), K, al=TA.MIDDLE_LEFT)
co = lambda s: "E {:.3f}\\PN {:.3f}".format(*(CL[STA.index(s)]))
lead(f"起點 {km(0)}\\P{co(0)}\\P接上游現況土溝", at(0, -OUT), (E0 + 14, N0 - 2), K)
lead(f"轉折點 IP1　{km(80)}\\P{co(80)}\\P偏角 {defl[80]:.0f}°（向右）", at(80, -OUT), CL[4] + Vec2(-2, -12), K, right=False)
lead(f"跌水 {DROP:.2f} m　{km(S_DROP)}\\P上游溝底 EL. {inv(S_DROP):.2f}\\P下游溝底 EL. {inv(S_DROP, True):.2f}", at(S_DROP, -OUT), CL[I120] + Vec2(2.5, -13), K)
lead(f"轉折點 IP2　{km(140)}\\P{co(140)}\\P偏角 {defl[140]:.0f}°（向左）", CL[7] - Vec2(0, OUT), CL[7] + Vec2(6, -10), K)
lead(f"終點 {km(200)}\\P{co(200)}\\P接既有箱涵，入口底高 EL. {EL_BOX:.2f}\\P（箱涵尺寸未提供，位置示意）", CL[-1] - d9.orthogonal()*OUT, CL[-1] + Vec2(-4, -10), K, right=False)
lead("新溝牆外緣", at(35, OUT), at(35, 0) + Vec2(-5, 15), K, right=False); lead("現況溝頂（寬約 3.0 m）", at(47, 1.5), at(47, 0) + Vec2(-4, 17.5), K, right=False)
lead("新溝牆外緣", at(172, OUT), at(172, 0) + Vec2(4, 11), K); lead("現況溝頂（寬約 3.0 m）", at(150, 1.5), at(150, 0) + Vec2(1.5, 14.5), K)
ln(msp, at(100, 9), at(100, 7.6), "G-TEXT"); ln(msp, at(100, -2.2), at(100, -9), "G-TEXT"); txt(msp, "接圖線", at(100, 11), K)
# 跌水放大（1:100）
k = .1; DL = dict(layer="G-DIMS-DETL"); r5 = math.degrees(frame(115)[1].angle)
def adim(a, b_, o, n):  # 沿 a→b 對齊的尺寸
    d = msp.add_aligned_dim(p1=a, p2=b_, distance=o, dimstyle="D-1-100", dxfattribs=dict(layer="G-DIMS-DETL")); d.render()
ss = (117., 119., 120., 121., 123.)
for a, c in zip(ss, ss[1:]): adim(at(a, OUT), at(c, OUT), .9, 0)
adim(at(123.6, -B/2), at(123.6, B/2), -.5, 0)
adim(at(123.6, -OUT), at(123.6, OUT), -1.2, 0)
TD = "G-TEXT-DETL"
lead(f"跌水面 {km(S_DROP)}\\P落差 {DROP:.2f} m，兼伸縮縫", at(120, -.5), at(120, -2.6) + Vec2(.9, 0), k, TD, True)
lead(f"跌水立牆背面（隱藏線），\\P立牆厚 {TDROP:.2f} m（假設）", at(S_DROP - TDROP, -.6), at(118.6, -2.5), k, TD, False)
lead(f"D{WEEP_D*1000:.0f} 洩水孔", at(115, OUT - .1), at(114.3, 2.5), k, TD, True); lead("PC 邊緣", at(114.6, -OUT - EPC), at(115.1, -2.2), k, TD, True)
p, d = frame(116.5); u = d.orthogonal(); msp.add_solid([p + d*.4, p - d*.4 + u*.11, p - d*.4 - u*.11], dxfattribs=dict(layer="C-WATR-DETL")); txt(msp, "流向", p + d.orthogonal()*.42, k, rot=r5, layer=TD)

# ═════════════ 縱斷面（橫 1:500、縱 1:100：縱向放大 5 倍）═════════════
PX, PY, VX, DAT = 251300., 2751600., 5., 10.
P = lambda s, z: (PX + s, PY + (z - DAT)*VX)
def slab(F, s0, s1):
    """底版（含跌水立牆）與 PC 的閉合輪廓。F 把（里程, 高程）轉成圖上座標"""
    b = lambda s, d=False: inv(s, d) - TS; xb = S_DROP - TDROP; zb = b(S_DROP, True)
    up = [(s0, inv(s0)), (S_DROP, inv(S_DROP)), (S_DROP, zb), (xb, zb), (xb, b(xb)), (s0, b(s0))]
    dn = [(S_DROP, inv(S_DROP, True)), (s1, inv(s1)), (s1, b(s1)), (S_DROP, zb)]
    pc = [(s0, b(s0)), (xb, b(xb)), (xb, zb), (S_DROP, zb), (s1, b(s1)), (s1, b(s1) - TPC), (S_DROP, zb - TPC), (xb - EPC, zb - TPC), (xb - EPC, b(xb - EPC) - TPC), (s0, b(s0) - TPC)]
    return [[F(*p) for p in q] for q in (up, dn, pc)]
HB, XL, XR = 3.5, PX - 6, PX + 206; ZT = 15.0        # 資料列高 7 mm
NAMES = ["樁號", "左岸地盤高", "右岸地盤高", "現況溝底高", "設計溝底高", "設計牆頂高", "設計水位", "坡度"]
two = lambda f, s, n: f"{f(s):.{n}f}/{f(s, True):.{n}f}" if s == S_DROP else f"{f(s):.{n}f}"
yb = PY - len(NAMES)*HB
for i in range(len(NAMES) + 1): ln(msp, (XL - 16, PY - i*HB), (XR, PY - i*HB), "G-TABL")
for x in (XL - 16, XL, XR): ln(msp, (x, yb), (x, PY), "G-TABL")
for i, n in enumerate(NAMES): txt(msp, n + ("" if i in (0, 7) else " (m)"), (XL - 8, PY - (i + .5)*HB), K)
for r in rows:
    s = r["sta"]; ln(msp, P(s, DAT), P(s, ZT), "G-GRID")
    cells = [km(s), f"{r['left_bank']:.2f}", f"{r['right_bank']:.2f}" + ("※" if s == 80 else ""), f"{r['invert']:.2f}", two(inv, s, 3), two(top, s, 3), two(ws, s, 2)]
    for i, c in enumerate(cells): txt(msp, c, (PX + s, PY - (i + .5)*HB), K)
yg = PY - 7.5*HB
for s in (0, S_DROP, L_ALL): ln(msp, (PX + s, PY - 7*HB), (PX + s, yb), "G-TABL")
for s, t in ((50, f"1/{1/G1:.0f}（{km(0)}～{km(S_DROP)}，L = {S_DROP:.0f} m）"), (110, f"1/{1/G1:.0f}"), (160, f"1/{1/G2:.0f}（{km(S_DROP)}～{km(L_ALL)}，L = {L_ALL-S_DROP:.0f} m）")): txt(msp, t, (PX + s, yg), K)
ln(msp, (XL, PY), P(-6, ZT), "G-TABL")
for z in range(int(DAT), int(ZT) + 1): ln(msp, P(-6, z), P(206, z), "G-GRID"); txt(msp, f"{z:.2f}", (XL - 1.2, P(0, z)[1] + (1 if z == DAT else 0)), K, al=TA.MIDDLE_RIGHT)
txt(msp, "高程 EL. (m)", (XL - 13.8, P(0, 12.5)[1]), K, rot=90)
for key, la in (("left_bank", "C-EXST-LBNK"), ("right_bank", "C-EXST-RBNK"), ("invert", "C-EXST")): pl(msp, [P(r["sta"], r[key]) for r in rows], la, k=K*.7)
for q_, la in zip(slab(P, 0, L_ALL), ("C-STRC", "C-STRC", "C-STRC-INNR")):
    e = pl(msp, q_, la, True)
    if la == "C-STRC": bound(e, "ANSI31", .35)
# 牆頂：兩段側牆各一個閉合輪廓
for a, c, d in ((0., S_DROP, False), (S_DROP, L_ALL, True)): pl(msp, [P(a, inv(a, d)), P(a, top(a, d)), P(c, top(c)), P(c, inv(c))], "C-STRC", True)
for a, c, d in ((0., S_DROP, False), (S_DROP, L_ALL, True)): pl(msp, [P(a, ws(a, d)), P(c, ws(c))], "C-WATR", k=K)
for s in STA[1:-1]:
    if s != S_DROP: ln(msp, P(s, inv(s)), P(s, top(s)), "C-JOIN")
el(P(0, inv(0)), inv(0), K); el(P(L_ALL, inv(L_ALL)), inv(L_ALL), K, True); el(P(S_DROP, inv(S_DROP)), inv(S_DROP), K, True)
def zr(key, s): i = min(int(s//20), len(rows) - 2); return rows[i][key] + (rows[i+1][key] - rows[i][key])*(s - STA[i])/20   # 測量線內插
lead("左岸地盤線", P(8, zr("left_bank", 8)), P(11, 14.75), K); lead("設計牆頂", P(42, top(42)), P(45, 14.75), K); lead("設計水位", P(26, ws(26)), P(29, 13.12), K)
lead("現況溝底", P(43, zr("invert", 43)), P(46, 12.65), K); lead("底版與 PC", P(24, inv(24) - TS - .05), P(27, 11.45), K)
lead(f"※ 右岸 {km(80)} 測量值 {R80:.2f}，前後樁內插約 {R80I:.2f}，\\P疑似誤測或誤記；照測量值畫，請複測", P(80, R80), P(52, 11.3), K, right=True)
lead("右岸地盤線", P(108, zr("right_bank", 108)), P(111, 14.75), K); lead(f"牆頂高於兩岸地盤（{km(round(S_HIGH))}～{km(S_DROP)}），最多 {HIGH_MAX:.2f} m", P(S_DROP, top(S_DROP)), P(125, 14.35), K)
lead(f"下游溝底 EL. {inv(S_DROP, True):.2f}", P(S_DROP, inv(S_DROP, True)), P(122.5, 12.88), K); lead(f"跌水 {DROP:.2f} m，立牆厚 {TDROP:.2f} m（假設）", P(S_DROP - .15, 11.40), P(112, 10.55), K, right=True)
lead("左岸地盤線", P(150, zr("left_bank", 150)), P(153, 13.75), K); lead("設計牆頂", P(172, top(172)), P(176, 13.75), K); lead("設計水位", P(143, ws(143)), P(146, 12.72), K)
lead("現況溝底", P(146, zr("invert", 146)), P(149, 11.95), K); lead("伸縮縫", P(160, 11.65), P(163, 11.8), K); lead("底版與 PC", P(156, inv(156) - TS - .05), P(159, 10.45), K)
lead(f"接既有箱涵，入口底高 EL. {EL_BOX:.2f}", P(L_ALL, EL_BOX), P(197, 10.35), K, right=False)

# ═════════════ 標準斷面（原點：溝底中心）═════════════
k = .03; SX, SY = 251304., 2751500.
S = lambda x, z: (SX + x, SY + z)
def U(F): return [F(*p) for p in ((-OUT, -TS), (OUT, -TS), (OUT, H), (B/2, H), (B/2, 0), (-B/2, 0), (-B/2, H), (-OUT, H))]
def PCP(F): x = OUT + EPC; return [F(*p) for p in ((-x, -TS - TPC), (x, -TS - TPC), (x, -TS), (-x, -TS))]
bound(pl(msp, U(S), "C-STRC", True), "ANSI31", .045); bound(pl(msp, PCP(S), "C-STRC-INNR", True), "ANSI37", .03)
r14 = rows[STA.index(140.)]; GL, GR = r14["left_bank"] - inv(140), r14["right_bank"] - inv(140)
zx = -TS - TPC; xw = OUT + EPC + WORK; xe = lambda z: xw + (z - zx)*EXC
for sg, gz in ((-1, GL), (1, GR)):
    pl(msp, [S(0, zx), S(sg*xw, zx), S(sg*xe(gz), gz)], "C-EXCV", k=k); ln(msp, S(sg*xe(gz), gz), S(sg*3.25, gz), "C-EXST", k); ln(msp, S(sg*1.5, gz), S(sg*xe(gz), gz), "C-EXST", k)
    x = OUT + EPC; bound(pl(msp, [S(sg*OUT, -TS), S(sg*x, -TS), S(sg*x, zx), S(sg*xw, zx), S(sg*xe(H), H), S(sg*OUT, H)], "C-STRC-INNR", True), "AR-SAND", .0016)
    for z in (WEEP_Z - WEEP_D/2, WEEP_Z + WEEP_D/2): ln(msp, S(sg*B/2, z), S(sg*OUT, z), "C-DRAN")
    ln(msp, S(sg*.88, WEEP_Z), S(sg*1.37, WEEP_Z), "C-CNTR", k*.5)
ln(msp, S(0, -.55), S(0, H + .28), "C-CNTR", k); txt(msp, "C.L.", S(0, H + .36), k)
for y, h_, t in ((0, HY[0], "上游段"), (0, HY[1], "下游段")): ln(msp, S(-B/2, h_["y"]), S(B/2, h_["y"]), "C-WATR", k); txt(msp, f"{t}正常水深 {h_['y']:.2f}", S(.08, h_["y"] + .07), k, al=TA.MIDDLE_LEFT, h=2.2)
D3 = "D-1-30"
xs = (-OUT - EPC, -OUT, -B/2, B/2, OUT, OUT + EPC)
for a, c in ((-OUT, -B/2), (-B/2, B/2), (B/2, OUT)): dim(S(a, -TS), S(c, -TS), S(0, -.66), D3)
dim(S(-OUT, -TS), S(OUT, -TS), S(0, -.90), D3); dim(S(-OUT - EPC, zx), S(OUT + EPC, zx), S(0, -1.14), D3)
dim(S(-OUT - EPC, zx), S(-OUT, zx), S(0, -.66), D3, loc=S(-OUT - .3, -.60)); dim(S(OUT, zx), S(OUT + EPC, zx), S(0, -.66), D3, loc=S(OUT + .3, -.60))
xd = -2.90
dim(S(-OUT, 0), S(-OUT, H), S(xd, 0), D3, 90); dim(S(-OUT, -TS), S(-OUT, 0), S(xd, 0), D3, 90); dim(S(-OUT - EPC, zx), S(-OUT - EPC, -TS), S(xd, 0), D3, 90, loc=S(xd - .13, zx - .1))
dim(S(-OUT - EPC, zx), S(-OUT, H), S(xd - .26, 0), D3, 90)
dim(S(B/2, 0), S(B/2, WEEP_Z), S(.72, 0), D3, 90)
lead(f"洩水孔 D{WEEP_D*1000:.0f}，兩側\\P每 {WEEP_SP:.0f} m 一支", S(1.12, WEEP_Z), S(2.38, .32), k); lead("回填\\P（材料未定）", S(1.9, 1.35), S(2.62, 1.36), k)
lead(f"開挖線（示意，\\P1:{EXC} 為假設）", S(xe(.0), .0), S(2.38, -.08), k); lead("現況地盤線\\P（以 0K+140 為例）", S(2.95, GR), S(2.40, GR + .45), k, right=False)
lead("鋼筋混凝土 210 kgf/cm²", S(-1.12, 1.6), S(-1.45, GL + .30), k, right=False)
lead("PC 140 kgf/cm²", S(1.0, -TS - .06), S(1.95, -.50), k)
txt(msp, "左岸", S(-2.98, GL + .10), k); txt(msp, "右岸", S(2.2, GR + .10), k)

# ═════════════ 配筋（原點：溝底中心）═════════════
RX0, RY0 = SX + 8, SY
R = lambda x, z: (RX0 + x, RY0 + z)
pl(msp, U(R), "C-STRC", True); pl(msp, PCP(R), "C-STRC-INNR", True)
c = COVER + D13/2; dd = COVER + D13 + D10/2; ztop = H - COVER; zb = -TS + c; zh = -TS + COVER + D13 + D10 + D13/2; ri = .04
def bar(pts, mirror=False):  # 轉角用圓弧
    out = []
    V = [Vec2(p) for p in pts]
    for i, v in enumerate(V):
        if 0 < i < len(V) - 1:
            a, b_ = (V[i-1] - v).normalize()*ri, (V[i+1] - v).normalize()*ri; cr = (v - V[i-1]).det(V[i+1] - v); out += [(*(v + a), math.tan(math.pi/8)*(1 if cr > 0 else -1)), (*(v + b_), 0)]
        else: out.append((*v, 0))
    for sg in ((1, -1) if mirror else (1,)): msp.add_lwpolyline([(*R(sg*x, z), sg*bu) for x, z, bu in out], format="xyb", dxfattribs=dict(layer="C-RBAR"))
bar([(-OUT + c, ztop), (-OUT + c, zb), (OUT - c, zb), (OUT - c, ztop)])                          # 外側主筋：U 形，兼底版下層
bar([(B/2 + c, ztop), (B/2 + c, zh), (B/2 + c - .30, zh)], True)                                  # 牆內側主筋，彎入底版
xs_ = OUT - c - D13; bar([(-xs_, -c - HOOK), (-xs_, -c), (xs_, -c), (xs_, -c - HOOK)])            # 底版上層主筋，兩端下彎
dot = lambda x, z: msp.add_blockref("RBAR-D10", R(x, z), dxfattribs=dict(layer="C-RBAR"))
zw = [round(SP*i, 3) for i in range(1, int(H/SP))] + [ztop - .02]                                 # 避開 0.50 m 的洩水孔
for sg in (1, -1):
    for z in zw: dot(sg*(OUT - dd), z); dot(sg*(B/2 + dd), z)
    dot(sg*(OUT - dd), 0.)
nx = [round(-1.1 + SP*i, 3) for i in range(12)]
for x in nx: dot(x, -dd); dot(x, -TS + dd)
for sg in (1, -1):
    for z in (WEEP_Z - WEEP_D/2, WEEP_Z + WEEP_D/2): ln(msp, R(sg*B/2, z), R(sg*OUT, z), "C-DRAN")
D13T, D10T = f"D13@{SP*1000:.0f}", f"D10@{SP*1000:.0f}"
lead(f"牆外側主筋 {D13T}\\P（連底版下層，U 形）", R(-OUT + c, 1.52), R(-1.5, 1.60), k, right=False); lead(f"牆外側水平筋 {D10T}", R(-OUT + dd, 1.0), R(-1.5, 1.0), k, right=False)
lead(f"牆內側主筋 {D13T}", R(B/2 + c, 1.52), R(.72, 1.62), k, right=False); lead(f"牆內側水平筋 {D10T}", R(B/2 + dd, 1.2), R(.72, 1.18), k, right=False)
lead(f"底版上層主筋 {D13T}", R(-.55, -c), R(-.42, .52), k, right=True)
lead(f"底版上層水平筋 {D10T}", R(-.7, -dd), R(-.62, .78), k, right=True)
lead(f"底版下層主筋 {D13T}", R(-.45, zb), R(-.25, -.62), k, right=True); lead(f"底版下層水平筋 {D10T}", R(-.7, -TS + dd), R(-.45, -.80), k, right=True)
lead(f"洩水孔 D{WEEP_D*1000:.0f}\\P（配在鋼筋之間）", R(1.2, WEEP_Z), R(1.45, .62), k)
dim(R(OUT - COVER, 1.75), R(OUT, 1.75), R(0, H + .14), D3, loc=R(OUT + .22, H + .22)); lead("保護層 5 cm，\\P量到最外層鋼筋", R(OUT - .025, .95), R(1.45, 1.20), k)
dim(R(-OUT, H), R(-B/2, H), R(0, H + .14), D3); dim(R(OUT, -TS), R(OUT, 0), R(1.62, 0), D3, 90)

# ═════════════ 跌水縱剖面（1:30，縱橫同比例）═════════════
DX, DY = SX - S_DROP + .3, SY - 6 - 11.
Z = lambda s, z: (DX + s, DY + z); s0, s1 = 117.9, 122.1
for q_, la, pt, sc in zip(slab(Z, s0, s1), ("C-STRC", "C-STRC", "C-STRC-INNR"), ("ANSI31", "ANSI31", "ANSI37"), (.045, .045, .03)): bound(pl(msp, q_, la, True), pt, sc)
for a, c_, d in ((s0, S_DROP, False), (S_DROP, s1, True)):
    ln(msp, Z(a, top(a, d)), Z(c_, top(c_)), "C-STRC-INNR"); ln(msp, Z(a, ws(a, d)), Z(c_, ws(c_)), "C-WATR", k)
ln(msp, Z(S_DROP, inv(S_DROP)), Z(S_DROP, top(S_DROP)), "C-JOIN")
for s in (119., 121.): msp.add_circle(Z(s, inv(s) + WEEP_Z), WEEP_D/2, dxfattribs=dict(layer="C-DRAN"))
for s in (s0, s1):
    a, c_ = inv(s) - TS - TPC - .06, top(s) + .08; m = (a + c_)/2; pl(msp, [Z(s, a), Z(s, m - .06), Z(s - .05, m - .03), Z(s + .05, m + .03), Z(s, m + .06), Z(s, c_)], "G-TEXT")
SD = S_DROP
el(Z(SD, top(SD)), top(SD), k, True); el(Z(SD, top(SD, True)), top(SD, True), k)
el(Z(SD, inv(SD)), inv(SD), k, True); el(Z(SD, inv(SD, True)), inv(SD, True), k)
dim(Z(SD, inv(SD, True)), Z(SD, inv(SD)), Z(120.85, 0), D3, 90)
dim(Z(SD - TDROP, 11.22), Z(SD, 11.22), Z(0, 10.92), D3)
for s, x in ((s0, s0 - .24), (s1, s1 + .28)): dim(Z(s, inv(s)), Z(s, top(s)), Z(x, 0), D3, 90); dim(Z(s, inv(s) - TS), Z(s, inv(s)), Z(x, 0), D3, 90)

lead(f"跌水立牆：厚 {TDROP:.2f} m、底與下游\\P底版同高，為製圖假設；配筋未給", Z(SD - .2, 11.45), Z(119.35, 11.25), k, right=False)
lead(f"{km(SD)} 伸縮縫", Z(SD, 13.6), Z(120.3, 13.72), k); lead("設計水位（正常水深，\\P跌水處實際水面不同）", Z(120.4, ws(120.4)), Z(120.55, 12.98), k)
lead("洩水孔 D75", Z(119, inv(119) + WEEP_Z), Z(119.2, 12.88), k, right=True); lead("PC", Z(120.5, inv(120.5) - TS - .06), Z(120.8, 10.95), k)

# ═════════════ 配置 ═════════════
def legend(lay, items, x, y, cw=68):
    for i, (la, s) in enumerate(items):
        px, py = x + (i % 2)*cw, y - (i//2)*5.6
        if la == "ARROW": lay.add_blockref("FLOW-ARROW", (px + 6, py), dxfattribs=dict(layer="C-WATR", xscale=.8, yscale=.8))
        elif la == "GRID": ln(lay, (px + 3, py), (px + 9, py), "G-GRID"); ln(lay, (px + 6, py - 2.4), (px + 6, py + 2.4), "G-GRID")
        elif isinstance(la, tuple):
            e = pl(lay, [(px, py - 2), (px + 12, py - 2), (px + 12, py + 2), (px, py + 2)], "G-TABL", True); h = lay.add_hatch(dxfattribs=dict(layer="G-HATC")); h.set_pattern_fill(la[0], color=256, scale=la[1]); h.associate(h.paths.add_polyline_path([p[:2] for p in e.get_points()], is_closed=True), [e])
        else: ln(lay, (px, py), (px + 12, py), la, .6)
        txt(lay, s, (px + 14, py), al=TA.MIDDLE_LEFT)
    return y - ((len(items) + 1)//2)*5.6
NO = "①②③④⑤⑥⑦⑧"
num = lambda ls: [NO[i] + s for i, s in enumerate(ls)]
# C-01
L = sheet("C-01 平面圖", "C-01", "平面圖", "1:500；放大 1:100")
view(L, 12, 160, 248, 118, (PX + 48.8, N0 + 16.5), K, DETL); view(L, 12, 32, 256, 112, (PX + 150.5, N0 + 18), K, DETL)
title(L, f"平面圖（一）{km(0)}～{km(100)}", "S = 1:500", 16, 153); title(L, f"平面圖（二）{km(100)}～{km(200)}", "S = 1:500", 16, 21)
L.add_blockref("NORTH-ARROW", (252, 169), dxfattribs=dict(layer="G-TEXT"))
view(L, RX, 209, 136, 74, frame(119.2)[0] + Vec2(0, 0), .1, ("G-TEXT", "G-DIMS", "C-WATR", "G-GRID", "C-CNTR"))
title(L, "跌水處平面放大", "S = 1:100", RX + 2, 201)
y = head(L, "控制點座標（TWD97，m）", RX + 2, 195)
pt = [["點", "樁號", "E", "N", "說明"]] + [[a, km(s), f"{CL[STA.index(s)].x:.3f}", f"{CL[STA.index(s)].y:.3f}", d] for a, s, d in (("BP", 0., "起點"), ("IP1", 80., f"右偏 {defl[80]:.0f}°"), ("D1", 120., "跌水"), ("IP2", 140., f"左偏 {defl[140]:.0f}°"), ("EP", 200., "終點"))]
y = table(L, pt, RX + 1, y, (13, 23, 34, 36, 30), 5.5) - 5
y = legend(L, [("C-STRC", "新溝牆外緣、跌水面"), ("C-STRC-INNR", "新溝牆內緣"), ("C-CNTR", "中心線（同現況）"), ("C-EXST", "現況溝頂、既有設施"), ("C-JOIN", "伸縮縫，每 20 m"), ("ARROW", "流向"), ("C-DRAN", "洩水孔（只在放大圖）"), ("GRID", "座標格，間距 20 m"), ("C-STRC-HIDN", "PC 邊緣、隱藏線")], RX + 2, y)
y = head(L, "說明", RX + 2, y + .5)
y = para(L, [f"1. 座標 TWD97；高程基準測量資料未註明。左右岸面向下游看。", f"2. 洩水孔每節距伸縮縫 1.00 m 起，每 {WEEP_SP:.0f} m 一支，兩側相同。"], RX + 2, y, 134) - 1.5
y = head(L, "待設計者決定", RX + 2, y)
y = para(L, num([f"上游銜接：現況溝底 {rows[0]['invert']:.2f}，新溝底 {inv(0):.2f}，差 {rows[0]['invert']-inv(0):.2f} m，土溝端要不要漸變段或護坦？", "沒有地籍與地下管線資料；開挖比現況溝頂寬，會不會超出用地？", f"IP1、IP2 是折角（{defl[80]:.0f}°、{defl[140]:.0f}°），要不要改弧形或加高牆？", "地表水從哪裡進溝？見 C-02 待設計者決定②。", "這是水溝改善，不附平面布置圖、滯洪池標準圖、體積曲線圖、入流工、出流工、鄰地銜接剖面圖；要不要提出流管制計畫？"]), RX + 2, y, 134)
print("C-01 右欄剩", round(y - 52, 1))
# C-02
L = sheet("C-02 縱斷面圖", "C-02", "縱斷面圖", "橫 1:500，縱 1:100")
hh = 112; cy = yb - .5 + hh*K/2; y1, y2 = 167, 33
view(L, 11, y1, 259, hh, (PX - 23 + 259*K/2, cy), K, DETL); view(L, 11, y2, 34.2, hh, (PX - 23 + 34.2*K/2, cy), K, DETL); view(L, 45, y2, 225, hh, (PX + 94 + 225*K/2, cy), K, DETL)
title(L, f"縱斷面圖（一）{km(0)}～{km(100)}", "橫 1:500，縱 1:100", 16, 156); title(L, f"縱斷面圖（二）{km(100)}～{km(200)}", "橫 1:500，縱 1:100", 16, 22)
y = head(L, f"水理計算（曼寧公式，Q = {Q:.2f} cms，n = {MANN}）", RX + 2, 284)
a, b_ = HY; f2 = lambda s, key, n=2: [s, f"{a[key]:.{n}f}", f"{b_[key]:.{n}f}"]
y = table(L, [["項目", f"{km(0)}～{km(120)}", f"{km(120)}～{km(200)}"], ["坡度", f"1/{1/G1:.0f}", f"1/{1/G2:.0f}"], f2("正常水深 (m)", "y"), f2("通水面積 (m²)", "A"), f2("流速 (m/s)", "v"), f2("福祿數", "Fr"), ["流況", "亞臨界", "超臨界，接近臨界"], ["臨界水深 (m)", f"{YC:.2f}", f"{YC:.2f}"], f2("出水高 (m)", "fb"), [f"出水高至少 {FB_MIN:.2f} m", "符合" if a["fb"] >= FB_MIN else "不足", "符合" if b_["fb"] >= FB_MIN else "不足"]], RX + 1, y, (40, 48, 48), 5.5) - 5
y = legend(L, [("C-EXST-LBNK", "左岸地盤"), ("C-EXST-RBNK", "右岸地盤"), ("C-EXST", "現況溝底"), ("C-STRC", "新設溝底、底版、牆頂"), ("C-WATR", "設計水位（正常水深）"), ("C-JOIN", "伸縮縫"), (("ANSI31", .7), "混凝土"), ("C-STRC-INNR", "PC")], RX + 2, y)
y = head(L, "說明", RX + 2, y + .5)
y = para(L, ["1. 設計水位是正常水深，未計入跌水、轉折、箱涵的影響。", "2. 縱向放大 5 倍，縱向距離不能直接在圖上量。", "3. 0K+120 欄的兩個值是跌水上游／下游。", "4. 設計牆頂高 = 設計溝底高 + 淨高 1.80 m。"], RX + 2, y, 134) - 1.5
y = head(L, "待設計者決定", RX + 2, y)
y = para(L, num([f"右岸 {km(80)} 測量值 {R80:.2f}，比前後樁內插低 {R80I-R80:.2f} m，請複測。",
 f"{km(round(S_HIGH))}～{km(S_DROP)} 牆頂高於地盤，最多 {HIGH_MAX:.2f} m，兩岸地表水進不了溝；要開進水口、填高兩岸或降牆頂？{km(S_DROP)} 上游水位 {ws(S_DROP):.2f} 也高於左岸地盤 {rows[I120]['left_bank']:.2f}。",
 "箱涵尺寸、通水能力、外水位都沒有資料，下游會不會頂托未查。",
 f"跌水下方估計水深 {Y1:.2f} m、流速 {q/Y1:.1f} m/s（Fr {FR1:.1f}）。若下游頂托而在此水躍，躍後水深約 {Y2:.2f} m，出水高只剩 {H-Y2:.2f} m；要不要消能或加高？",
 f"下游段 Fr {b_['Fr']:.2f} 接近臨界，水面會波動；出水高要不要加？",
 f"{km(round(S_FILL))}～{km(S_DROP)} 新溝底比現況溝底高，最多 {FILL_MAX:.2f} m；{km(LOW[1])} 的 PC 底只比現況溝底低 {LOW[0]:.2f} m，底下可能是舊溝的軟泥，要不要挖除換填？沒有地質資料。"]), RX + 2, y, 134)
print("C-02 右欄剩", round(y - 52, 1))
# C-03
L = sheet("C-03 標準斷面圖與配筋", "C-03", "標準斷面圖與配筋", "1:30")
view(L, 11, 160, 224, 126, (SX - .03, SY + .66), k, ()); view(L, 236, 160, 173, 126, (RX0 - .1, RY0 + .66), k, ()); view(L, 11, 24, 170, 118, (DX + 119.98, DY + 12.42), k, ())
title(L, "標準斷面圖", "S = 1:30", 16, 151); title(L, "配筋圖", "S = 1:30", 240, 151); title(L, "跌水縱剖面圖（0K+120）", "S = 1:30", 16, 15)
X = 186; y = head(L, "說明", X, 143)
y = para(L, ["1. 尺寸單位 m，鋼筋間距 mm。圖面高程、樁號見 C-02。", f"2. 混凝土 210 kgf/cm²，PC 140 kgf/cm²，鋼筋 fy = 4200 kgf/cm²。", f"3. 牆與底版都是雙層筋：主筋 {D13T}，水平筋 {D10T}，保護層 5 cm。", f"4. 牆身每 {JOINT:.0f} m 一道伸縮縫；洩水孔 D{WEEP_D*1000:.0f} 兩側每 {WEEP_SP:.0f} m 一支，中心在溝底以上 {WEEP_Z:.2f} m，距縫 1.00 m 起排。", "5. 主筋排在外層、水平筋在內層，彎鉤形狀和長度是示意。", "6. 現況溝底寬沒有測，不畫現況溝形。開挖線、工作空間是示意。"], X, y, 219) - 2
yl = y; y = head(L, "待設計者決定", X, y)
y = para(L, num(["沒有附結構計算；牆厚、配筋、抗浮未驗算。", "鋼筋搭接、錨定、彎鉤長度，跌水立牆配筋與基礎。", "伸縮縫寬度、填縫、止水帶；底版要不要跟牆同位置斷開。", f"洩水孔中心（{WEEP_Z:.2f} m）低於兩段正常水深（{a['y']:.2f}、{b_['y']:.2f} m），溝水會倒灌到牆背；要不要逆止、濾料，或提高位置？", "開挖坡度、擋土與施工中導水；回填材料與夯實度。"]), X, y, 219) - 3
X = 186
yy = 49
for i, (la, s) in enumerate([("C-RBAR", "鋼筋（圓點為 D10）"), ("C-EXCV", "開挖線"), ("C-EXST", "現況地盤線"), ("C-WATR", "設計水位"), ("C-DRAN", "洩水孔"), (("ANSI31", 1.5), "混凝土"), (("AR-SAND", .053), "回填"), (("ANSI37", 1.), "PC")]): legend(L, [(la, s)], X, yy - i*4.9)
print("C-03 說明底", round(y, 1))

for f, a, kw in LATE: f(*a, **kw)
doc.header["$LASTSAVEDBY"] = "draw.py"; doc.set_modelspace_vport(height=420, center=(PX + 100, 2751665))
doc.header["$DIMSTYLE"] = "D-1-30"; doc.header["$TEXTSTYLE"] = "TC"   # 接手的人直接標尺寸、打字，就跟圖上一樣
doc.saveas(HERE/"output.dxf")
print("水理", *[{k_: round(v, 4) for k_, v in h_.items()} for h_ in HY], f"yc={YC:.4f} 跌水下 y1={Y1:.3f} v={q/Y1:.2f} Fr1={FR1:.2f} y2={Y2:.3f}", sep="\n")
print("牆頂高出地盤起點", round(S_HIGH, 1), "最多", round(HIGH_MAX, 3), "偏角", {s: round(defl[s], 2) for s in IPS}, "0K+140 地盤相對溝底", GL, GR)
