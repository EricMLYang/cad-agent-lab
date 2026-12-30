"""建築基地排水（第 4 題）：讀三份清好的底圖，產生 output.dxf。
用法：python draw.py        單位公尺，坐標跟建築師的圖一樣（公分 × 0.01）。圖上的數字都由這裡算出來。"""
import math, sys
from pathlib import Path
import numpy as np
from ezdxf.math import Vec2
from scipy.interpolate import LinearNDInterpolator
from scipy.optimize import brentq
from shapely import LineString, Point, Polygon
HERE = Path(__file__).resolve().parent; sys.path.insert(0, next(str(p/"tools") for p in HERE.parents if (p/"tools/kit.py").exists()))
from base_clean import odd_one
from handoff_check import read
from kit import FR, RX, Drawing, profile, wid

# ═══════ 底圖和坐標 ═══════
D = Drawing("某某集合住宅新建工程（虛構）", unit="公尺，高程 TWVD2001", date="2026-12-29", layers={
    "G-XREF-ARCH": (8, 13, "Continuous", "外部參照：建築師一層平面"), "G-XREF-B1": (8, 13, "Continuous", "外部參照：地下一層外牆"), "G-XREF-SURV": (8, 13, "Continuous", "外部參照：測量圖"),
    "C-DRAN-WALL": (5, 13, "Continuous", "溝和陰井的外緣"), "C-DRAN-GRAT": (5, 13, "Continuous", "格柵蓋"), "C-POND": (210, 50, "Continuous", "地下滯洪池外緣"), "C-POND-VIEW": (210, 25, "DASHED", "滯洪池內緣、隔牆（地下）"), "C-UTIL": (30, 25, "Continuous", "既有管線（剖面用）")})
arch, surv = read(HERE/"base_arch.dxf"), read(HERE/"base_survey.dxf")
ring = lambda d, l: [p[:2] for p in next(e for e in d.modelspace().query("LWPOLYLINE") if e.dxf.layer == l and e.closed).get_points("xy")]
LA = [(x*.01, y*.01) for x, y in ring(arch, "地界線")]; LS = ring(surv, "地籍線"); BAD, GAP, (SHIFT, ROT) = odd_one([(*s, *a) for s, a in zip(LS, LA)], 1)   # 哪一個角對不起來、差多少
_c, _s = math.cos(math.radians(ROT)), math.sin(math.radians(ROT))
def here(p): return p[0]*_c - p[1]*_s + SHIFT[0], p[0]*_s + p[1]*_c + SHIFT[1]     # 測量坐標 → 圖上
def tw(p): x, y = p[0] - SHIFT[0], p[1] - SHIFT[1]; return x*_c + y*_s, -x*_s + y*_c   # 圖上 → TWD97（E, N）
BA, _, _ = D.attach(HERE, "ARCH", "base_arch.dwg", scale=.01, layer="G-XREF-ARCH")
BB, _, _ = D.attach(HERE, "B1F", "base_b1.dwg", insert=(-90, 0), scale=.01, layer="G-XREF-B1")     # 地下室畫在右邊 90 m 的另一張，用軸線 X1–Y1 對過
BS, _, _ = D.attach(HERE, "SURVEY", "base_survey.dwg", insert=SHIFT, rotation=ROT, layer="G-XREF-SURV")
SITE = Polygon([here(p) for p in LS]); O = Vec2(SITE.exterior.coords[0]); at = lambda x, y: (O.x + x, O.y + y)      # 以 P1 為原點，x 往東、y 往北
spot = [(*here(e.dxf.insert), e.dxf.insert.z) for e in surv.modelspace().query("INSERT") if e.dxf.name == "SPOT"]; EX = LinearNDInterpolator([p[:2] for p in spot], [p[2] for p in spot])
BSMT = Polygon(BB.lines("B1-WALL").reshape(-1, 2)).convex_hull; TREES = [(e.dxf.insert.x*.01, e.dxf.insert.y*.01, 1.5*e.dxf.xscale) for e in arch.modelspace().query("INSERT") if e.dxf.layer == "TREE"]
RD = [(e.dxf.center.x*.01, e.dxf.center.y*.01) for e in arch.modelspace().query("CIRCLE") if e.dxf.layer == "P-RD"]; POWER = Polygon([(x*.01, y*.01) for x, y in ring(arch, "E-EQUIP")])

# ═══════ 技師給的數字（brief.md）═══════
GIVEN = {"A0": (24.20, 23.80), "A1": (23.95, 23.43), "A2": (23.40, 22.75), "B0": (24.20, 23.80), "B1": (23.60, 23.10), "B2": (23.30, 22.72)}   # 設計地面、溝底
W, T, N, IMIN, QA, QB = .30, .12, .015, .006, .045, .042; Q = QA + QB
TW, TS, TB, PC = .30, .25, .30, .10; BED, HWL, SOFF, CREST = 21.35, 22.60, 22.85, 22.60; NEED, QALLOW = 82., .036; COVER = .20
CH, CW, OD, CD = 1.2, .20, .12, .6; PD, PT, PIE, PI = .30, .03, 21.33, .01; MH_IE, TWL, MAIN = 20.80, 21.30, .80
TKO = (*at(51.5, 2.0), *at(51.5 + 6.6, 2.0 + 12.6)); TKI = (TKO[0] + TW, TKO[1] + TW, TKO[2] - TW, TKO[3] - TW)      # 池外緣、內緣
GL0 = 24.05; FL1, B1F = GL0 + .30, GL0 - 3.50     # 建築圖第 3 塊（A-A 剖面圖）寫 GL ±0 = EL. 24.05，1FL +30、B1FL -350
WATER = ("自來水管", 21.90, .20); GAS = ("瓦斯管", 22.35, .10)
# 製圖假設（需求沒給，圖上有註明）
PIT, PITW, SILT = .60, .12, .15                    # 陰井淨寬、壁厚、沉砂深
IN_W, IN_H, IN_Z = .40, .30, 22.50                 # 進池孔：寬、高、孔底

# ═══════ 路線和水理 ═══════
ins = SITE.buffer(-1.2, join_style="mitre").exterior.coords[:-1]; c1, c2, c3, c4 = (min(ins, key=lambda q: Point(q).distance(Point(p))) for p in SITE.exterior.coords[:-1])
PO = PIT/2 + PITW; on = lambda a, b, y=None, x=None: (a[0] + (b[0] - a[0])*(y - a[1])/(b[1] - a[1]), y) if y is not None else (x, a[1] + (b[1] - a[1])*(x - a[0])/(b[0] - a[0]))
A2 = ((TKO[0] + TKO[2])/2, TKO[3] + PO); B2 = (TKO[0] - PO, TKO[1] + 3.0); RA = {"A0": c4, "A1": c3, "A1a": on(c3, c2, y=A2[1]), "A2": A2}; RB = {"B0": c4, "B1": c1, "B1a": on(c1, c2, x=B2[0]), "B2": B2}
def line(route):
    """回傳 [(名稱, 樁號, 設計地面, 溝底)]，沒給高程的轉角照距離內插。"""
    n = list(route); st = np.r_[0, np.cumsum([math.dist(route[a], route[b]) for a, b in zip(n, n[1:])])]; known = [i for i, k in enumerate(n) if k in GIVEN]; z = [np.interp(st, st[known], [GIVEN[n[i]][j] for i in known]) for j in (0, 1)]; return [(k, float(s), float(a), float(b)) for k, s, a, b in zip(n, st, *z)]
LNA, LNB = line(RA), line(RB); NODE = {k: (g, b) for k, _, g, b in LNA + LNB}
def manning(q, i):
    y = brentq(lambda y: W*y*(W*y/(W + 2*y))**(2/3)*math.sqrt(i)/N - q, .005, 3); return y, q/W/y
def segs(L, q): return [(a[0], b[0], b[1] - a[1], (a[3] - b[3])/(b[1] - a[1]), *manning(q, (a[3] - b[3])/(b[1] - a[1])), min(a[2] - a[3], b[2] - b[3])) for a, b in zip(L, L[1:])]   # 起、迄、長、坡度、水深、流速、最小溝深
SA, SB = segs(LNA, QA), segs(LNB, QB); assert min(s[3] for s in SA + SB) >= IMIN, "有一段比計算書的最小坡度還緩"
AREA = (TKI[2] - TKI[0])*(TKI[3] - TKI[1]); ACH = (CH + CW)**2; ANET = AREA - ACH; DEPTH = HWL - BED; VOL = ANET*DEPTH; assert VOL >= NEED
QO = CD*math.pi/4*OD**2*math.sqrt(2*9.81*(DEPTH - OD/2)); assert QO <= QALLOW; CB = 1.7; HOV = (Q/(CB*2*CH))**(2/3); WLO = CREST + HOV     # 隔牆厚 20 cm，照寬頂堰
mh = min(((e.dxf.center.x, e.dxf.center.y) for e in surv.modelspace().query("CIRCLE") if e.dxf.layer.startswith("96924") and e.dxf.radius > .4), key=lambda p: math.dist(here(p), (TKO[2], TKO[1]))); MH = Vec2(here(mh)); MR = .5
CI = (TKI[2] - CH, TKI[1], TKI[2], TKI[1] + CH); P0 = Vec2((CI[0] + CI[2])/2, TKI[1]); PU = (MH - P0).normalize(); PL = (MH - P0).magnitude - MR; P9 = P0 + PU*PL; pz = lambda s: PIE - PI*s; END = pz(PL)   # 放流管起點（內牆面）到人孔內壁
QP = math.pi*PD**2/4*(PD/4)**(2/3)*math.sqrt(PI)/.013
def part(a): r = PD/2; A = r*r/2*(a - math.sin(a)); return A*(A/(r*a))**(2/3)*math.sqrt(PI)/.013   # 圓管沒流滿，水面張角 a
YP = PD/2*(1 - math.cos(brentq(lambda a: part(a) - QO, .2, 5)/2)); WELL = PIE + YP                # 放流管流孔口流量時的水深、放流井水位
OUT = PL - LineString([P0, P9]).intersection(SITE).length; _r = BA.lines("車道").reshape(-1, 2); RAMP = (*_r.min(0), *_r.max(0)); assert RAMP[1] < O.y + .1   # 放流管在地界外多長；汽車坡道的範圍
FR1, FR2 = (SB[i][5]/math.sqrt(9.81*SB[i][4]) for i in (0, 1)); assert FR1 > 1 > FR2; JUMP = SB[0][4]/2*(math.sqrt(1 + 8*FR1**2) - 1)   # 乙線在 B1 由急流變緩流，水躍後的水深
def hit(layer):
    """放流管在哪裡跨過這條既有管線：回傳（離起點多遠, 位置）。"""
    g = LineString([P0, P9]); p = next(q for q in (g.intersection(LineString(s.reshape(-1, 2))) for s in BS.lines(layer)) if not q.is_empty); p = p if p.geom_type == "Point" else p.centroid; return math.dist(P0, (p.x, p.y)), Vec2(p.x, p.y)
XW, XG = hit("自來水管"), hit("96230_瓦斯管"); top = lambda s: pz(s) + PD + PT; GAPW = WATER[1] - WATER[2] - top(XW[0]); GAPG = GAS[1] - GAS[2] - top(XG[0])
XD = hit("95117_小水溝"); ditch = lambda x: 22.44 + (22.07 - 22.44)/(68 + 6)*(x - O.x + 6); DZ = ditch(XD[1].x); GAPD = DZ - top(XD[0])      # 既有側溝溝底：用測量圖兩端的數字內插
INTREE = [t for t in TREES if TKO[0] < t[0] < TKO[2] and TKO[1] < t[1] < TKO[3]]; g0 = lambda L, q: float(np.interp(q, [n[1] for n in L], [n[2] for n in L]))
def higher(L, c, d, u):
    """沿一條邊，鄰地（地界外 2 m）比溝頂高多少：最小、最大。"""
    c, d = Vec2(c), Vec2(d); z = [float(EX(*(c.lerp(d, i/40) + Vec2(u)*3.2))) - g0(L, L[1][1]*i/40) for i in range(2, 39)]; z = [q for q in z if q == q]; return min(z), max(z)
NN, NW = higher(LNA, c4, c3, (0, 1)), higher(LNB, c4, c1, (-1, 0))

OVER = [float(np.interp(-GL0, [-n[2] for n in L], [n[1] for n in L])) for L in (LNA, LNB)]      # 兩條溝的前幾公尺，溝頂比建物旁的地面高
HIN = {k: (q/(1.7*IN_W))**(2/3) for k, q in (("A2", QA), ("B2", QB))}; WIN = {k: IN_Z + h for k, h in HIN.items()}; assert all(HWL - IN_Z <= 2/3*h for h in HIN.values())   # 進池孔像寬頂堰；池滿時還沒淹過孔裡的臨界水深，陰井水位不受池水影響
WOV = {k: max(WIN[k], WLO + 1.5*(q/IN_W/(WLO - IN_Z))**2/19.62) for k, q in (("A2", QA), ("B2", QB))}; assert all(WOV[k] < NODE[k][1] for k in WOV)   # 溢流時：池水位加進口、出口損失（0.5＋1）

# ═══════ 要設計者決定的（圖上的三角形編號）═══════
ASK = [
    f"第 {BAD + 1} 個界樁（東北角 P{BAD + 1}）：建築圖跟測量圖差 {GAP*100:.0f} cm，其他三個角都對得上。這套圖照測量圖畫，請確認哪一份對。",
    f"乙線照指示離地界 1.2 m，會穿過台電亭置式變壓器。變壓器要移，還是溝要繞到它東側（多兩處轉角陰井）？",
    f"建築圖有 {len(INTREE)} 棵喬木種在滯洪池正上方，池頂覆土只有 {COVER*100:.0f} cm。請建築師移位。",
    f"進池孔：溝底到頂版底只剩 {(SOFF - NODE['A2'][1])*100:.0f}～{(SOFF - NODE['B2'][1])*100:.0f} cm，乙線水深就有 {SB[-1][4]*100:.0f} cm，直接開孔會卡住。先畫成在進池前陰井降下去，用 {IN_W*100:.0f}×{IN_H*100:.0f} cm 的孔、孔底 EL. {IN_Z:.2f} 進池。孔底低於滿水位，池滿時會淹到，請確認。",
    f"放流管末端管底 EL. {END:.2f}，低於外水位 EL. {TWL:.2f}（差 {(TWL - END)*100:.0f} cm）。就算外水位低，放流管流 {QO:.3f} cms 時水深也有 {YP*100:.0f} cm，放流井水位約 EL. {WELL:.2f}，會淹過孔口中心 EL. {BED + OD/2:.2f}。孔口流量是用自由出流算的，請確認。",
    f"放流管跨過 φ200 自來水管，上下只隔 {GAPW*100:.0f} cm。最小間距沒有給，要問自來水單位，並先試挖確認高程。",
    f"鄰地地面比溝頂高：北側 {NN[0]*100:.0f}～{NN[1]*100:.0f} cm、西側最多 {NW[1]*100:.0f} cm（地界外 2 m）。要不要做擋土或截水，沒有資料。",
    f"落水管的橫管會經過地下室頂版上方。建築剖面只有 1FL EL. {FL1:.2f}、B1FL EL. {B1F:.2f}，沒有室外頂版的高程，不知道覆土夠不夠。",
    f"孔口開在 {CW*100:.0f} cm 厚的隔牆上，孔長是孔徑的 {CW/OD:.1f} 倍，不是薄板。流量係數 {CD} 是薄板孔口的值，厚牆會比較大；只要超過 {CD*QALLOW/QO:.2f}，放流量就超過允許的 {QALLOW} cms。請確認係數，或改用薄鋼板開孔。",
    f"汽車坡道（{RAMP[2] - RAMP[0]:.1f}×{RAMP[3] - RAMP[1]:.1f} m，露天，往下進地下室）上的雨水流不到這兩條溝，會流進地下室。要在坡道底另外截水、抽水，這套圖沒有。",
    f"孔口只有 φ{OD*100:.0f} cm，開在池底，沒有攔污柵，計算書也沒有給淤砂深度。樹葉、泥沙堵住就排不掉，要不要加攔污柵、把孔墊高？（標在 D-03）",
    f"放流管有 {OUT:.1f} m 在地界外的道路上，要挖路、接既有雨水人孔。要跟誰申請、能不能接這裡，請確認。",
    "沒有給地下水位，池體剖面沒有標。地下水位高的時候，空的池子會不會浮起來（抗浮），這套圖沒有檢核。（標在 D-03）",
    f"甲線前 {OVER[0]:.0f} m、乙線前 {OVER[1]:.0f} m 的溝頂比建物旁地面 GL±0（EL. {GL0:.2f}）高，最多 {(NODE['A0'][0] - GL0)*100:.0f} cm，雨水流不進溝，會往建物流。溝頂要降低，還是地面墊高？",
    f"道路人孔水滿到框蓋 EL. {float(EX(MH.x, MH.y)):.2f} 時，會從放流管倒灌進池子。要不要在出口加逆止閥？（標在 D-02）",
    f"基地 {SITE.area:,.0f} m²。如果是在都市計畫區內新建，滯洪體積規定要 {SITE.area*.052:.1f} m³（每公頃 520 m³，出流管制技術手冊 Ⅲ-1-9），不提計畫書、用貯留設施送備查的要 {SITE.area*.0675:.1f} m³（每公頃 675 m³，出流管制審監辦法第 2-1 條）。計算書只要 {NEED:.0f} m³，請確認用哪一條。",
    f"進池孔底 EL. {IN_Z:.2f} 到池底 EL. {BED:.2f} 落差 {IN_Z - BED:.2f} m，計算書沒有給池底怎麼防沖。要不要加消能或鋪面？",
]
AT = [Vec2(SITE.exterior.coords[BAD]) + Vec2(-3.2, 2.2), Vec2(POWER.centroid.x, POWER.centroid.y) + Vec2(3.4, 1.6), Vec2(TKO[2] - 1.2, TKO[3] - 1.6), Vec2(A2) + Vec2(2.2, 2.5), P9 + Vec2(-1.2, -2.6), XW[1] + Vec2(-3.6, -1.0), Vec2(at(21, 41.6)) + Vec2(0, 2.4), Vec2(at(37.6, 11.8)), Vec2(CI[0] - 1.9, CI[1] + .9), Vec2(at(4.2, 8.0)), None, Vec2(at(64.7, -2.3)), None, Vec2(at(-2.4, 38.4)), None, Vec2(at(47.8, 13.2)), None]     # None：不標在 D-01，標在 D-02、D-03、D-05

def ditch_plan(route, skip=()):
    """溝：兩條內緣（水走的寬度）和兩條外緣，在陰井處斷開。"""
    n = list(route)
    for a, b in zip(n, n[1:]):
        p, q = Vec2(route[a]), Vec2(route[b]); u = (q - p).normalize(); v = u.orthogonal(); p0, q0 = p + u*PO, q - u*PO
        for o, l in ((W/2, "C-DRAN"), (W/2 + T, "C-DRAN-WALL")): [D.ln(p0 + v*o*g, q0 + v*o*g, l) for g in (1, -1)]
def pit(c, turn=0):
    u = Vec2.from_deg_angle(turn); w = u.orthogonal()
    for r, l in ((PIT/2, "C-DRAN"), (PO, "C-DRAN-WALL")): D.pl([Vec2(c) + u*r*a + w*r*b for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], l, True)
heading = lambda a, b: (Vec2(b) - Vec2(a)).angle_deg

def plan():
    """模型裡的平面，各張圖共用。"""
    D.pl(SITE.exterior.coords[:-1], "C-BNDY", True)
    for R in (RA, RB): ditch_plan(R)
    for k, c in {**RA, **RB}.items():
        if k != "B0": n = RA if k in RA else RB; q = list(n); i = q.index(k); pit(c, heading(n[q[max(i - 1, 0)]], n[q[max(i, 1)]]))
    x0, x1 = at(6.5, 0)[0], at(12, 0)[0]; y = lambda x: on(c1, c2, x=x)[1]                                       # 坡道口的格柵
    for x in np.arange(x0, x1 + .01, .25): D.ln((x, y(x) - W/2 - .06), (x, y(x) + W/2 + .06), "C-DRAN-GRAT")
    for b, l in ((TKO, "C-POND"), (TKI, "C-POND-VIEW")): D.box(*b, l)
    D.pl([(CI[0], TKI[1]), (CI[0], CI[3]), (TKI[2], CI[3])], "C-POND-VIEW"); D.pl([(CI[0] - CW, TKI[1]), (CI[0] - CW, CI[3] + CW), (TKI[2], CI[3] + CW)], "C-POND-VIEW")
    w = PU.orthogonal(); [D.ln(P0 + w*g*(PD/2 + PT) + PU*TW*.9, P9 + w*g*(PD/2 + PT), "C-DRAN-PIPE") for g in (1, -1)]
    for x, y_ in RD:                                                                                            # 落水管橫管
        north = y_ > at(0, 24)[1]; r = (c4, c3) if north else (c1, c2); s = 1.0 if not north and x - O.x < 12.5 else 0
        D.pl([(x, y_), (x + s, y_), on(*r, x=x + s)] if s else [(x, y_), on(*r, x=x)], "C-DRAN-PIPE")

def d01():
    sh = D.sheet("D-01", "基地排水平面配置圖", "1:300", color=True); v = D.view(sh, (11, 64, 259, 222), at(31.5, 17.5), 300, "D01", freeze=("C-DRAN-WALL",)); k = v.k
    for L, R in ((LNA, RA), (LNB, RB)):
        for (a, s0, *_), (b, s1, *_) in zip(L, L[1:]):
            p, q = Vec2(R[a]), Vec2(R[b]); u = (q - p).normalize(); m = max(1, round((s1 - s0)/11))
            if s1 - s0 > 8: [v.flow(p.lerp(q, (i + .5)/m), u.angle_deg, 1.3) for i in range(m)]
    for (a, b, l, i, y, vel, d), R, side in [(SA[0], RA, -1), (SA[1], RA, -1), (SB[0], RB, 1), (SB[1], RB, 1)]:
        p, q = Vec2(R[a]), Vec2(R[b]); u = (q - p).normalize(); r = u.angle_deg; r = r + 180 if 90 < r <= 270 else r; c = p.lerp(q, {"A0": .62, "A1": .42, "B0": .3, "B1": .33}[a]) + u.orthogonal()*side*1.5; v.label(f"U30 溝　i={i:.2%}　L={l:.2f} m", c, 2.3, r)
    name = lambda n, extra="": f"{n}\n設計地面 {NODE[n][0]:.2f}\n溝底 {NODE[n][1]:.2f}{extra}"
    v.note(f"陰井 A0、B0（起點，分水）\n設計地面 {NODE['A0'][0]:.2f}\n溝底 {NODE['A0'][1]:.2f}", c4); [v.note("陰井 " + name(n), {**RA, **RB}[n]) for n in ("A1", "A1a", "A2", "B1", "B1a", "B2")]
    v.note("坡道口用格柵蓋", at(9.2, c1[1] - O.y)); g = next(p for p in RD if p[1] > at(0, 24)[1] and p[0] > at(30, 0)[0]); v.note("φ150 PVC 接落水管，i≥1%（8 處）", (g[0], g[1] + 3.4))
    c = Vec2((TKO[0] + TKO[2])/2, (TKO[1] + TKO[3])/2); v.label(f"地下滯洪池\\P淨 {TKI[2] - TKI[0]:.1f}×{TKI[3] - TKI[1]:.1f} m\\P有效 {VOL:.1f} m³\\PHWL EL.{HWL:.2f}", c + Vec2(0, 1.6), 2.2)
    v.note(f"放流井\n溢流堰頂 EL.{CREST:.2f}\n孔口 φ{OD*100:.0f} cm\n孔底 EL.{BED:.2f}", (CI[0] + .3, CI[3] - .4)); v.note(f"放流管 φ{PD*1000:.0f} RCP\ni={PI:.0%}　L={PL:.2f} m", P0 + PU*3.2); v.note(f"既有雨水人孔 MH-1\n管底 EL.{MH_IE:.2f}　外水位 EL.{TWL:.2f}", MH)
    v.label("地下一層外牆線", (BSMT.bounds[0] + 7, BSMT.bounds[3] + .9), 2.2)
    for i, p in enumerate(SITE.exterior.coords[:-1], 1): D.circ(p, .3, "C-BNDY"); v.text(f"P{i}", Vec2(p) + Vec2(-2.4 if i in (1, 4) else .7, .9 if i != 2 else -1.0), 2.5)
    [v.warn(i, p) for i, p in enumerate(AT, 1) if p]
    p, q = Vec2(at(45, 0)), Vec2(at(45, 0)); q = Vec2(on(c1, c2, x=p.x)); v.dim(p, q, (p.x, p.y), 90, (p.x + 2.2, q.y + 1.5)); q = Vec2(on(c4, c1, y=O.y + 37.9)); u = (Vec2(c1) - Vec2(c4)).normalize().orthogonal(); u = u if u.x < 0 else -u; v.dim(q + u*1.2, q, q, u.angle_deg, q + Vec2(2.6, 0))   # 溝中心離地界
    v.cut("1", at(30, -13.2), at(30, 48.4), 180); v.cut("2", at(-3.2, 25), at(66.2, 25), 90)
    D.ins("NORTH", (248, 268), 1, "G-TEXT", ROT, sp=sh); D.title(sh, "基地排水平面配置圖", "1:300", 14, 66)
    row = lambda n, p, g, b: (n, f"{g:.2f}" if g else "—", f"{b:.2f}" if b else "—", *(f"{x:.3f}" for x in tw(p)[::-1]))
    H = ("位置", "設計地面", "底高 EL.", "N（TWD97）", "E（TWD97）"); C = (27, 17, 17, 28, 28)
    D.table(sh, 14, 58, C, [H, row("A0／B0 陰井", c4, *NODE["A0"])] + [row(f"{n} 陰井", {**RA, **RB}[n], *NODE[n]) for n in ("A1", "A1a", "A2", "B1", "B1a", "B2")], left=(0,))
    D.table(sh, 141, 58, C, [H] + [row(f"池{n}角（外緣）", p, 0, BED) for n, p in (("西南", TKO[:2]), ("東南", (TKO[2], TKO[1])), ("東北", TKO[2:]), ("西北", (TKO[0], TKO[3])))] + [row("放流管起點", P0, 0, PIE), row("放流管末端", P9, 0, END), row("MH-1（既有）", MH, 0, MH_IE)], left=(0,))
    y = D.legend(sh, RX + 3, 283, [("C-BNDY", "地界（照測量圖）"), ("C-DRAN", "新設 U 型溝、陰井"), ("C-DRAN-PIPE", "新設暗管"), ("FLOW", "流向"), ("C-POND", "地下滯洪池"), ("G-XREF-ARCH", "底圖（建築、測量）"), ("G-SECT", "剖面線"), ("WARN", "待設計者決定")])
    y = D.para(sh, "說明", ["1. 底圖是外部參照：base_arch（建築）、base_b1（地下室）、base_survey（測量），三個 DWG 要跟這個檔放在一起。", f"2. 圖面坐標跟建築圖一樣（公分換成公尺）。測量圖用 P1、P2、P4 對位，轉 {abs(ROT):.2f}°。TWD97 坐標看左下表。", "3. 建築圖的檔頭寫公釐，實際是公分；地下室畫在另一張，用軸線疊上來。", f"4. 滯洪池淨面積扣掉放流井 {ACH:.2f} m²，{ANET:.2f}×{DEPTH:.2f}={VOL:.1f} m³，需要 {NEED:.0f} m³。", "5. 溝中心線離地界 1.2 m，四邊一樣。A1a、B1a 是配合轉角加的陰井，高程照前後兩點內插。", "6. 溝、陰井、池的細部看 D-02～D-05。D-03 的剖面用 1:50，1:100 看不清楚陰井和孔口。", "7. 沒有集水分區圖，尖峰流量照計算書。"], RX + 3, y - 1.5)
    D.para(sh, "待設計者決定（圖上的三角形）", [f"{i}. {t}" for i, t in enumerate(ASK[:16], 1)], RX + 3, y - 1, layer="G-TEXT")
    return sh

def d02():
    sh = D.sheet("D-02", "排水縱斷面圖", "如圖示"); VE = 6
    for (L, SG, name, qx, y0m, paper, extra) in ((LNA, SA, "甲線", QA, 300., 198, []), (LNB, SB, "乙線", QB, 270., 108, [(6.5 - 1.2, 12 - 1.2, "汽車坡道口，格柵蓋")])):
        x0 = 330.; zlo, zhi = 22.0, 24.5; end = L[-1][1]; v = D.view(sh, (11, paper - 1.5, 398, 89.5), (x0 - 8.1 + 59.7, y0m + 3.175), 300); P = lambda s: Vec2(RA[L[0][0]] if name == "甲線" else RB[L[0][0]])
        R = list((RA if name == "甲線" else RB).values()); g = LineString(R); st = np.linspace(0, end, 60); ex = [(float(q), float(EX(*g.interpolate(q).coords[0]))) for q in st]; ex = [(q, z) for q, z in ex if z == z]
        wl = [p for (a, b, l, i, y, vel, d), m, n in zip(SG, L, L[1:]) for p in ((m[1], m[3] + y), (n[1], n[3] + y))]; f = lambda x: f"{x:.2f}"; pit = lambda k, b: IN_Z - SILT if k in ("A2", "B2") else b - SILT   # 陰井底
        rows = [("節點", 5, [(q, k, 0) for k, q, *_ in L]), ("樁號", 5, [(q, f"0+{q:06.2f}", 0) for k, q, *_ in L]), ("設計地面", 5, [(q, f(z), 0) for k, q, z, _ in L]), ("現況地面", 5, [(q, f(float(EX(*R[i]))), 0) for i, (k, q, *_) in enumerate(L)]), ("溝底", 5, [(q, f(b), 0) for k, q, _, b in L]), ("溝深", 5, [(q, f(z - b), 0) for k, q, z, b in L]), ("陰井底", 5, [(q, f(pit(k, b)), 0) for k, q, _, b in L])]; rows = [(a, 4.4, c) for a, _, c in rows]
        X, Y, yb = profile(v, x0, y0m, zlo, zhi, VE, [(q, k) for k, q, *_ in L], rows, end, .5, ex, [(q, b) for _, q, _, b in L], [(q, z) for _, q, z, _ in L], wl)
        for (a, b, l, i, y, vel, d), m, n in zip(SG, L, L[1:]):
            if l > 10: v.label(f"i={i:.2%}　L={l:.2f} m\\PQ={qx:.3f} cms　水深 {y:.2f}　V={vel:.2f} m/s", (X((m[1] + n[1])/2), Y((m[3] + n[3])/2) - (5.4 + 22*i*VE)*v.k), 2.2, 0)
            else: v.note(f"i={i:.2%}　L={l:.2f} m", (X((m[1] + n[1])/2), Y((m[3] + n[3])/2)))
        for k, q, z, b in L: D.box(X(q) - PIT/2, Y(pit(k, b)), X(q) + PIT/2, Y(z), "C-DRAN")
        for a, b, t in extra: y1 = Y(24.0); s0 = L[1][1]; D.ln((X(s0 + a), y1), (X(s0 + b), y1), "C-DRAN-GRAT"); [D.ln((X(s0 + c), y1 - .4), (X(s0 + c), y1 + .4), "C-DRAN-GRAT") for c in (a, b)]; v.text(t, (X(s0 + (a + b)/2), y1 + 1.5*v.k), 2.3, "BC")
        if name == "乙線": q = LineString(R).project(POWER.centroid); r = 1.5; [D.ln((X(q + c), Y(23.36)), (X(q + c), Y(24.2)), "G-WARN") for c in (-r, r)]; v.warn(2, (X(q), Y(24.2) + 3*v.k)); v.text("台電變壓器", (X(q) + 4*v.k, Y(24.2) + 2.4*v.k), 2.3)
        i = len(ex)//2; v.note("現況地面", (X(ex[8][0]), Y(ex[8][1]))); v.note("設計地面（溝頂）", (X(end*.45), Y(np.interp(end*.45, [p[1] for p in L], [p[2] for p in L]))))
        e = X(end) + PIT/2; v.water((e, Y(HWL)), (e + 11.5, Y(HWL)), f"滯洪池滿水位 EL.{HWL:.2f}", (e + 1.2, Y(HWL)))
        D.title(sh, f"{name}縱斷面", "橫 1:300，縱 1:50", 352, paper + 70, True)
    # 放流管：橫縱都用 1:50，管和人孔才看得出真的形狀
    x0, y0 = 330., 230.; v = D.view(sh, (11, 12, 260, 92), (x0 + 4.95, y0 + 21.95), 50); X = lambda s: x0 + s; Y = lambda z: y0 + z
    gl = lambda s: NODE["B2"][0] if P0.y + PU.y*s > O.y else float(EX(*(P0 + PU*s))); G = [(s, gl(s)) for s in np.linspace(TW, PL - .02, 40)]; inx = PL + 2*MR
    [D.hatch(D.box(X(a), Y(b), X(c), Y(d), "C-STRC"), 50) for a, b, c, d in ((0, BED - TB, TW, PIE - PT), (0, PIE + PD + PT, TW, SOFF), (-CH - CW, BED - TB, 0, BED), (-CH - CW, BED + OD, -CH, CREST), (-CH - CW, SOFF, TW, SOFF + TS))]
    for o, l in ((0, "C-STRC-VIEW"), (PD, "C-STRC-VIEW"), (-PT, "C-STRC"), (PD + PT, "C-STRC")): D.ln((X(0), Y(pz(0) + o)), (X(PL), Y(pz(PL) + o)), l)
    D.pl([(X(s), Y(z)) for s, z in G if s < LineString([P0, P9]).intersection(SITE).length], "C-STRC-VIEW"); D.pl([(X(s), Y(z)) for s, z in G if s > LineString([P0, P9]).intersection(SITE).length], "C-EXST")
    zt = float(EX(MH.x, MH.y)); [D.box(X(a), Y(MH_IE - .15), X(a + .15), Y(zt - .1), "C-EXST") for a in (PL - .15, inx)]; D.ln((X(PL), Y(MH_IE)), (X(inx), Y(MH_IE)), "C-EXST"); D.circ((X(PL + MR), Y(MH_IE + MAIN/2)), MAIN/2, "C-EXST"); D.box(X(PL - .1), Y(zt - .1), X(inx + .1), Y(zt), "C-EXST")
    for (nm, t, d), (s, _), dy in ((WATER, XW, -1), (GAS, XG, 1)): D.circ((X(s), Y(t - d/2)), d/2, "C-UTIL"); v.note(f"{nm} φ{d*1000:.0f}\n管頂 EL.{t:.2f}", (X(s) + d/2*.7, Y(t - d/2*.3)), (X(s + (.2 if dy < 0 else .25)), Y(22.42 if dy < 0 else 22.82)))
    s = XD[0]; D.pl([(X(s - .3), Y(gl(s))), (X(s - .3), Y(DZ)), (X(s + .3), Y(DZ)), (X(s + .3), Y(gl(s)))], "C-EXST"); v.note(f"既有路邊側溝\n溝底 EL.{DZ:.2f}（測量圖內插）", (X(s - .3), Y(DZ + .5)))
    sb = LineString([P0, P9]).intersection(SITE).length; D.ln((X(sb), Y(20.9)), (X(sb), Y(23.6)), "C-BNDY"); v.text("地界", (X(sb) - 1.2*v.k, Y(23.45)), 2.5, "MR")
    v.dim((X(XW[0]), Y(top(XW[0]))), (X(XW[0]), Y(WATER[1] - WATER[2])), (X(XW[0] + .55), Y(21.6)), 90, (X(XW[0] + .72), Y(21.88))); v.dim((X(s), Y(top(s))), (X(s), Y(DZ)), (X(s + .12), Y(21.9)), 90)
    v.water((X(PL - 1.7), Y(TWL)), (X(inx + 1.6), Y(TWL)), f"外水位 EL.{TWL:.2f}", (X(inx + .45), Y(TWL))); v.warn(5, (X(PL - .55), Y(20.98))); v.warn(6, (X(XW[0] + 1.15), Y(21.88))); v.warn(12, (X(PL - OUT + .45), Y(20.95))); v.warn(15, (X(PL - 1.35), Y(20.95)))
    v.el((X(1.1), Y(gl(1.0))), gl(1.0)); v.note(f"起點管底 EL.{PIE:.2f}", (X(.5), Y(pz(.5)))); v.note(f"末端管底 EL.{END:.2f}", (X(PL - .02), Y(END))); v.note(f"溢流堰頂\nEL.{CREST:.2f}", (X(-CH - CW/2), Y(CREST)), (X(-CH + .22), Y(22.5))); v.note(f"孔口 φ{OD*100:.0f} cm，孔底 EL.{BED:.2f}", (X(-CH - CW/2), Y(BED + OD/2)))
    v.label(f"φ{PD*1000:.0f} RCP　i={PI:.0%}　L={PL:.2f} m", (X(4.7), Y(pz(4.7) - .17)), 2.3); v.note(f"MH-1\n既有雨水人孔\n框蓋 EL.{zt:.2f}\n管底 EL.{MH_IE:.2f}", (X(inx + .15), Y(22.3)), (X(inx + .42), Y(22.75))); v.text("放流井", (X(-CH/2), Y(22.0)), 2.5, "MC")
    D.title(sh, "放流管縱斷面", "1:50", 14, 97)
    D.para(sh, "說明", [f"1. 溝：淨寬 {W*100:.0f} cm，n={N}，水深用尖峰流量照曼寧公式算。溝頂跟設計地面齊平。", f"2. 陰井底比溝底低 {SILT*100:.0f} cm 沉砂，是製圖假設；A2、B2 要降下去進池，井底 EL.{IN_Z - SILT:.2f}，看 D-04。", "3. 管線高程照測量圖，施工前要試挖確認。", f"4. 乙線到 B1 由陡變緩（福祿數 {FR1:.2f} 變 {FR2:.2f}），水躍後水深 {JUMP:.2f} m，B1 溝深 {NODE['B1'][0] - NODE['B1'][1]:.2f} m，夠深。", f"5. 池子滿水位 EL.{HWL:.2f} 時，陰井 A2、B2 的水位是 EL.{WIN['A2']:.2f}、{WIN['B2']:.2f}，都比溝底低，不會回堵到溝裡，看 D-05。", "6. 三角形編號看 D-01「待設計者決定」。"], RX + 3, 98)

def d03():
    sh = D.sheet("D-03", "滯洪池平面、剖面圖", "如圖示"); cx, cy = (TKO[0] + TKO[2])/2, (TKO[1] + TKO[3])/2; GA, GB = NODE["A2"][0], NODE["B2"][0]; gl = lambda y: np.interp(y, (B2[1], TKO[3]), (GB, GA))
    v = D.view(sh, (11, 100, 116, 186), (cx + .23, cy + .1), 100, "D03", freeze=("G-XREF", "G-XREF-ARCH", "G-XREF-SURV", "C-FLOW", "G-WARN", "G-SECT")); k = v.k
    SUMP = ((CI[0] + CI[2])/2 - .25, CI[3] + CW + .25); D.box(*SUMP, SUMP[0] + .5, SUMP[1] + .5, "C-POND-VIEW"); M1 = ((CI[0] + CI[2])/2, (CI[1] + CI[3])/2); M2 = (TKI[0] + .35, TKI[3] - .75); [D.circ(m, .3, "C-POND-VIEW") for m in (M1, M2)]
    for g in (1, -1): D.ln((A2[0] + g*IN_W/2, TKI[3]), (A2[0] + g*IN_W/2, TKO[3]), "C-POND-VIEW"); D.ln((TKO[0], B2[1] + g*IN_W/2), (TKI[0], B2[1] + g*IN_W/2), "C-POND-VIEW")
    v.chain([TKO[0], CI[0] - CW, TKO[2]], TKO[1], TKO[1] - 1.25); v.chain([TKO[0], TKO[2]], TKO[3], TKO[3] + 2.0); v.chain([O.y, TKO[1], TKO[3]], TKO[2], TKO[2] + .9, True)   # 牆厚和放流井的尺寸在剖面和放流井平面圖，不重複標
    v.chain([TKO[0], A2[0], TKO[2]], TKO[3], TKO[3] + 1.3); v.chain([TKO[1], B2[1]], TKO[0], TKO[0] - 1.2, True)
    bx = BSMT.bounds[2]; ex = SITE.exterior.intersection(LineString([(TKO[2], TKO[1]), (TKO[2] + 5, TKO[1])])).x; v.dim((bx, TKO[3] - 2.4), (TKO[0], TKO[3] - 2.4), (bx, TKO[3] - 2.4)); v.dim((TKO[2], TKO[1]), (ex, TKO[1]), (ex, TKO[1] - .5), 0, (TKO[2] + 1.45, TKO[1] - .305)); v.text("地下室外牆", (bx + .27, TKO[3] - 3.7), 2.3, "MC", 90)
    v.note(f"進池孔\n{IN_W*100:.0f}×{IN_H*100:.0f} cm\n孔底 EL.{IN_Z:.2f}", (A2[0] + .1, TKO[3] - .2), (A2[0] + .4, TKO[3] - 1.0)); v.note("人孔 φ60、爬梯", (M2[0] + .3, M2[1]), (M2[0] + .7, M2[1] - 1.4)); v.note("人孔 φ60\n（放流井上方）", (M1[0] - .3, M1[1]), (M1[0] - .93, M1[1] + .12)); v.note("集水坑 50×50×30 cm", (SUMP[0], SUMP[1] + .4)); v.note(f"孔口 φ{OD*100:.0f} cm", (M1[0], CI[3] + CW/2), (M1[0] - .9, M1[1] + 1.42)); v.note(f"隔牆頂（溢流堰）\nEL.{CREST:.2f}", (CI[0] - CW/2, CI[1] + .8), (M1[0] - .93, M1[1] + .98)); v.note("放流管 φ300", P0 + PU*.9)
    v.label(f"池底 EL.{BED:.2f}\\P淨 {TKI[2] - TKI[0]:.2f}×{TKI[3] - TKI[1]:.2f} m", (cx - .6, cy + 2.4), 2.5); v.text("地界", (TKO[0] - 2.1, O.y + .22), 2.5); v.text("陰井 A2", (A2[0] - .55, A2[1] + .05), 2.3, "MR"); v.label("陰井\\PB2", (B2[0], B2[1] + .95), 2.3)
    v.D.layer("G-SECT-D03", 1, 35, "CENTER", "剖面線（D03 專用）"); v.own.add("G-SECT-D03")
    def cut(no, a, b, side):
        n = len(D.msp); v.cut(no, a, b, side); [e.dxf.set("layer", "G-SECT-D03") for e in list(D.msp)[n:]]; [t.dxf.set("layer", "G-SECT-D03") for e in list(D.msp)[n:] if e.dxftype() == "INSERT" for t in e.attribs]
    cut("A", (M1[0], TKO[1] - 2.2), (M1[0], TKO[3] + 2.35), 180); cut("B", (TKO[0] - 1.62, B2[1]), (TKO[2] + 2.08, B2[1]), 90)
    D.title(sh, "滯洪池平面圖", "1:100", 14, 96)

    # A-A：從東往西看，左邊是南
    x0, y0 = 330., 180.; w = D.view(sh, (128, 194, 281, 92), (x0 + 6.42, y0 + 22.05), 50); X = lambda y: x0 + y - TKO[1]; Y = lambda z: y0 + z; k = w.k; L = TKO[3] - TKO[1]
    def cutout(pts): e = D.pl([(X(a), Y(b)) for a, b in pts], "C-STRC", True); D.hatch(e, 50); return e
    def slab(X_, a, b, holes):
        """頂版，人孔的地方空出來；井筒接到地面。"""
        q = [a] + [h + g for h in sorted(holes) for g in (-.3, .3)] + [b]
        for u, w_ in zip(q[::2], q[1::2]): D.hatch(D.box(X_(u), Y(SOFF), X_(w_), Y(SOFF + TS), "C-STRC"), 50)
    s0, s1 = SUMP[1], SUMP[1] + .5; D.pl([(X(q), Y(z)) for q, z in ((TKO[1] - .1, BED - TB), (s0 - .3, BED - TB), (s0 - .3, BED - .6), (s1 + .3, BED - .6), (s1 + .3, BED - TB), (TKO[3] + .1, BED - TB), (TKO[3] + .1, BED - TB - PC), (s1 + .4, BED - TB - PC), (s1 + .4, BED - .6 - PC), (s0 - .4, BED - .6 - PC), (s0 - .4, BED - TB - PC), (TKO[1] - .1, BED - TB - PC))], "C-STRC-VIEW", True)
    cutout([(TKO[1], BED - TB), (s0 - .3, BED - TB), (s0 - .3, BED - .6), (s1 + .3, BED - .6), (s1 + .3, BED - TB), (TKO[3], BED - TB), (TKO[3], SOFF), (TKI[3], SOFF), (TKI[3], BED), (s1, BED), (s1, BED - .3), (s0, BED - .3), (s0, BED), (TKI[1], BED), (TKI[1], PIE + 0), (TKO[1], PIE + 0)])
    cutout([(TKO[1], PIE + PD), (TKI[1], PIE + PD), (TKI[1], SOFF), (TKO[1], SOFF)]); cutout([(CI[3], BED + OD), (CI[3] + CW, BED + OD), (CI[3] + CW, CREST), (CI[3], CREST)]); slab(X, TKO[1], TKO[3], [M1[1]])
    for m in (M1[1],): [D.hatch(D.box(X(m + g*.3), Y(SOFF + TS), X(m + g*.45), Y(gl(m) - .06), "C-STRC"), 50) for g in (1, -1)]; D.box(X(m - .4), Y(gl(m) - .06), X(m + .4), Y(gl(m)), "C-STRC")
    for z in (PIE, PIE + PD): D.ln((X(TKO[1] - .8), Y(z - .008)), (X(TKO[1]), Y(z)), "C-STRC-VIEW")
    D.pl([(X(TKO[1] - 1.1), Y(GB)), (X(TKO[1]), Y(GB)), (X(M1[1] - .4), Y(gl(M1[1])))], "C-STRC-VIEW"); D.pl([(X(M1[1] + .4), Y(gl(M1[1]))), (X(B2[1]), Y(GB)), (X(TKO[3]), Y(GA)), (X(TKO[3] + .8), Y(GA))], "C-STRC-VIEW")
    for i in range(5): D.ln((X(M2[1] - .2), Y(BED + .2 + .3*i)), (X(M2[1] + .2), Y(BED + .2 + .3*i)), "C-STRC-VIEW")   # 爬梯在後面看得到
    [D.ln((X(M2[1] + g*.2), Y(BED + .05)), (X(M2[1] + g*.2), Y(SOFF)), "C-STRC-VIEW") for g in (1, -1)]
    D.box(X(B2[1] - IN_W/2), Y(IN_Z), X(B2[1] + IN_W/2), Y(IN_Z + IN_H), "C-STRC-VIEW"); w.note("進池孔（乙線）", (X(B2[1] + IN_W/2), Y(IN_Z + .06)), (X(B2[1] + .55), Y(22.2)))   # 西牆上的孔，往西看得到
    w.water((X(TKI[1]), Y(HWL)), (X(TKI[3]), Y(HWL)), f"滿水位、溢流堰頂 EL.{HWL:.2f}", (X(TKO[1] + 5.4), Y(HWL)))
    w.chain([X(q) for q in (TKO[1], TKI[1], CI[3], CI[3] + CW, TKI[3], TKO[3])], Y(BED - TB - PC), Y(BED - 1.02)); w.chain([Y(z) for z in (BED - TB - PC, BED - TB, BED, HWL, SOFF, SOFF + TS)], X(TKO[3]), X(TKO[3] + .5), True)
    w.el((X(TKI[1] + 7.6), Y(BED)), BED); w.note(f"池頂 EL.{SOFF + TS:.2f}，覆土 {COVER*100:.0f}～{(GA - SOFF - TS)*100:.0f} cm", (X(TKO[1] + 8.6), Y(SOFF + TS)), (X(TKO[1] + 8.8), Y(23.75)))
    w.text(f"設計地面 EL.{GB:.2f}（南）～{GA:.2f}（北）", (X(TKO[1] + 4.4), Y(gl(TKO[1] + 4.4) + .12)), 2.5, "BL")
    w.note(f"孔口 φ{OD*100:.0f} cm\n孔底 EL.{BED:.2f}", (X(CI[3] + CW), Y(BED + OD/2))); w.note(f"放流管 φ300\n管底 EL.{PIE:.2f}", (X(TKO[1] + .15), Y(PIE + .12)), (X(TKI[1] - .10), Y(21.95))); w.note("集水坑", (X(s1 - .1), Y(BED - .28)), (X(s1 + .4), Y(20.72))); w.note(f"頂版底 EL.{SOFF:.2f}", (X(TKO[1] + 9.0), Y(SOFF))); w.text("放流井", (X((TKI[1] + CI[3])/2), Y(22.35)), 2.5, "MC"); w.note("爬梯", (X(M2[1] + .2), Y(21.9))); w.note(f"PC 厚 {PC*100:.0f} cm", (X(TKO[1] + 9.6), Y(BED - TB - PC/2)))
    w.warn(13, (X(TKO[1] + 4.0), Y(20.72))); w.text("地下水位沒有給，池體會不會上浮沒有檢核", (X(TKO[1] + 4.3), Y(20.72)), 2.5)
    D.title(sh, "A-A 剖面圖", "1:50", 132, 196)

    # B-B：從南往北看，左邊是西
    x0b, y0b = 330., 130.; u = D.view(sh, (128, 104, 171, 86), (x0b + 3.075, y0b + 22.0), 50); X = lambda x: x0b + x - TKO[0]; Y = lambda z: y0b + z; yb = float(gl(B2[1])); D.box(X(TKO[0] - .1), Y(BED - TB - PC), X(TKO[2] + .1), Y(BED - TB), "C-STRC-VIEW")
    cutout([(TKO[0], BED - TB), (TKO[2], BED - TB), (TKO[2], SOFF), (TKI[2], SOFF), (TKI[2], BED), (TKI[0], BED), (TKI[0], IN_Z), (TKO[0], IN_Z)]); cutout([(TKO[0], IN_Z + IN_H), (TKI[0], IN_Z + IN_H), (TKI[0], SOFF), (TKO[0], SOFF)]); slab(X, TKO[0], TKO[2], [])
    pb = NODE["B2"][1]; r = PIT/2; c = B2[0]; cutout([(c - PO, IN_Z - SILT - PITW), (TKO[0], IN_Z - SILT - PITW), (TKO[0], IN_Z), (c + r, IN_Z), (c + r, IN_Z - SILT), (c - r, IN_Z - SILT), (c - r, yb), (c - PO, yb)]); cutout([(c + r, IN_Z + IN_H), (TKO[0], IN_Z + IN_H), (TKO[0], yb), (c + r, yb)])
    D.pl([(X(c - .15), Y(yb)), (X(c - .15), Y(pb)), (X(c + .15), Y(pb)), (X(c + .15), Y(yb))], "C-STRC-HIDN"); D.ln((X(c + r), Y(yb)), (X(TKO[2] + .7), Y(yb)), "C-STRC-VIEW"); D.ln((X(c - PO - .6), Y(yb)), (X(c - PO), Y(yb)), "C-STRC-VIEW")
    u.water((X(TKI[0]), Y(HWL)), (X(TKI[2]), Y(HWL)), f"HWL EL.{HWL:.2f}", (X(TKO[0] + 4.4), Y(HWL))); u.water((X(TKO[0] - 1.18), Y(TWL)), (X(TKO[0]), Y(TWL)), f"EL.{TWL:.2f}", (X(TKO[0] - 1.0), Y(TWL))); u.text("外水位", (X(TKO[0] - .89), Y(TWL) + 6.4*u.k), 2.5); u.chain([X(q) for q in (TKO[0], TKI[0], TKI[2], TKO[2])], Y(BED - TB - PC), Y(BED - .97)); u.chain([Y(z) for z in (BED - TB, BED, SOFF, SOFF + TS, yb)], X(TKO[2]), X(TKO[2] + .45), True)
    u.el((X(TKO[0] + 3.4), Y(BED)), BED); u.note(f"進池孔 {IN_W*100:.0f}×{IN_H*100:.0f} cm\n孔底 EL.{IN_Z:.2f}", (X(TKO[0] + .2), Y(IN_Z + .1)), (X(TKI[0] + .3), Y(22.25))); D.box(X(A2[0] - IN_W/2), Y(IN_Z), X(A2[0] + IN_W/2), Y(IN_Z + IN_H), "C-STRC-VIEW"); u.note("進池孔（甲線）", (X(A2[0] + IN_W/2), Y(IN_Z + .06)), (X(A2[0] + .6), Y(22.2))); D.ln((X(TKI[0] + .15), Y(BED + .05)), (X(TKI[0] + .15), Y(SOFF)), "C-STRC-VIEW"); [D.ln((X(TKI[0]), Y(BED + .2 + .3*i)), (X(TKI[0] + .15), Y(BED + .2 + .3*i)), "C-STRC-VIEW") for i in range(4)]; u.note("爬梯", (X(TKI[0] + .15), Y(BED + .3)), (X(TKI[0] + .45), Y(BED + .15)))   # 北牆的孔、西牆的爬梯，往北看得到
    u.note(f"乙線溝底 EL.{pb:.2f}\n（虛線：在剖面前方）", (X(c + .1), Y(pb)), (X(c + .55), Y(yb + .3))); u.note(f"陰井 B2 井底 EL.{IN_Z - SILT:.2f}", (X(c + .1), Y(IN_Z - SILT)), (X(TKI[0] + .3), Y(21.75))); u.text(f"設計地面 EL.{yb:.2f}", (X(TKO[0] + 4.6), Y(yb) + 1.2*u.k), 2.5, "BL"); u.warn(4, (X(TKO[0] + 2.75), Y(22.18)))
    D.title(sh, "B-B 剖面圖", "1:50", 132, 106)
    D.para(sh, "滯洪池計算", [f"1. 淨面積 {TKI[2] - TKI[0]:.2f}×{TKI[3] - TKI[1]:.2f}={AREA:.2f} m²，扣放流井和隔牆 {CH + CW:.2f}×{CH + CW:.2f}={ACH:.2f} m²，剩 {ANET:.2f} m²。", f"2. 有效水深 {HWL:.2f}-{BED:.2f}={DEPTH:.2f} m，體積 {ANET:.2f}×{DEPTH:.2f}={VOL:.1f} m³，需要 {NEED:.0f} m³。",
        f"3. 孔口流量 {CD}×{math.pi/4*OD**2:.5f}×√(2×9.81×{DEPTH - OD/2:.2f})={QO:.4f} cms，允許 {QALLOW} cms。", f"4. 溢流：隔牆厚 {CW*100:.0f} cm，照寬頂堰算（係數 {CB}）。堰長 2×{CH}={2*CH:.1f} m，過 {Q:.3f} cms 時水深 {HOV:.2f} m，水位 EL.{WLO:.2f}，離頂版底 {SOFF - WLO:.2f} m。", f"5. 放流管滿管流量 {QP:.3f} cms（n=0.013），大於尖峰 {Q:.3f} cms。"], RX + 28, 186, FR[2] - RX - 32)
    D.para(sh, "製圖假設（計算書沒有給）", [f"1. 進池孔 {IN_W*100:.0f}×{IN_H*100:.0f} cm、孔底 EL.{IN_Z:.2f}；陰井淨寬 {PIT*100:.0f} cm、壁厚 {PITW*100:.0f} cm、沉砂深 {SILT*100:.0f} cm。", "2. 集水坑離隔牆 25 cm，對齊孔口；第二個人孔在西北角，離北牆 75 cm，爬梯在西牆。放流井要不要也設爬梯，沒有交代。", "3. 陰井 A2 的做法跟 B2 一樣。鋼筋沒有畫，結構要另外設計。", "4. 孔口沒有攔污柵。三角形編號看 D-01「待設計者決定」。"], RX + 28, 122, FR[2] - RX - 32)
    outlet(sh)

def outlet(sh):
    """D-03 左下：放流井平面，和從池裡往南看隔牆的 C-C。1:30。"""
    x0, y0 = 330., 80.; v = D.view(sh, (11, 12, 258, 78), (x0 + 3.62, y0 + 22.02), 30); k = v.k; yy = 20.98   # 平面放左邊，C-C 放右邊
    X = lambda x: x0 + 1.65 + x - (CI[0] - CW); Y = lambda y: y0 + yy + y - TKO[1]; e, n = TKO[2], CI[3] + CW; w = CI[0] - CW
    outer = Polygon([(w - .35, TKO[1]), (e, TKO[1]), (e, n + .18), (TKI[2], n + .18), (TKI[2], TKI[1]), (w - .35, TKI[1])]).difference(LineString([P0 - PU*.2, P0 + PU*1.2]).buffer(PD/2, cap_style="flat"))   # 在孔口高度剖開，放流管的地方是空的
    for g in outer.geoms: D.hatch(D.pl([(X(a), Y(b)) for a, b in g.exterior.coords[:-1]], "C-STRC", True), 30)
    m = (CI[0] + CI[2])/2; r = OD/2
    D.hatch(D.pl([(X(w), Y(TKI[1])), (X(CI[0]), Y(TKI[1])), (X(CI[0]), Y(CI[3])), (X(m - r), Y(CI[3])), (X(m - r), Y(n)), (X(w), Y(n))], "C-STRC", True), 30); D.hatch(D.box(X(m + r), Y(CI[3]), X(TKI[2]), Y(n), "C-STRC"), 30)
    q = PU.orthogonal(); [D.ln((X((P0 + q*g*PD/2 + PU*a).x), Y((P0 + q*g*PD/2 + PU*a).y)), (X((P0 + q*g*PD/2 + PU*b).x), Y((P0 + q*g*PD/2 + PU*b).y)), "C-DRAN") for g in (1, -1) for a, b in ((TW/abs(PU.y), .62),)]
    v.chain([X(t) for t in (w, CI[0], m, TKI[2], e)], Y(n + .18), Y(n + .3)); v.chain([Y(t) for t in (TKO[1], TKI[1], CI[3], n)], X(w - .35), X(w - .55), True); v.text("放流井", (X(m), Y(CI[1] + .62)), 2.5, "MC")
    v.note(f"孔口 φ{OD*100:.0f} cm", (X(m), Y(CI[3] + CW/2)), (X(m + .1), Y(CI[1] + .95))); v.note(f"放流管 φ{PD*1000:.0f}\n管底 EL.{PIE:.2f}", (X((P0 + PU*.45).x), Y((P0 + PU*.45).y)), (X(e + .12), Y(TKO[1] + .1)))
    D.layer("G-SECT-C", 1, 35, "CENTER", "剖面線（放流井詳圖專用）"); v.own.add("G-SECT-C"); c = len(D.msp); v.cut("C", (X(w - .25), Y(n + .09)), (X(e + .15), Y(n + .09)), 270); [t.dxf.set("layer", "G-SECT-C") for i in list(D.msp)[c:] for t in (i, *(i.attribs if i.dxftype() == "INSERT" else ()))]
    D.title(sh, "放流井平面圖", "1:30", 14, 83, True)
    # C-C：往南看，左邊是東
    X = lambda x: x0 + 4.75 + e - x; Z = lambda z: y0 + z; W0 = w - .5
    D.hatch(D.pl([(X(e), Z(BED - TB)), (X(W0), Z(BED - TB)), (X(W0), Z(BED)), (X(TKI[2]), Z(BED)), (X(TKI[2]), Z(SOFF)), (X(W0), Z(SOFF)), (X(W0), Z(SOFF + TS)), (X(e), Z(SOFF + TS))], "C-STRC", True), 30)
    D.box(X(TKI[2]), Z(BED), X(w), Z(CREST), "C-STRC-VIEW"); D.circ((X(m), Z(BED + r)), r, "C-STRC-VIEW"); D.pl([(X(W0), Z(SOFF + TS + .12)), (X(W0), Z(22.1)), (X(W0 + .06), Z(22.05)), (X(W0 - .06), Z(21.95)), (X(W0), Z(21.9)), (X(W0), Z(BED - TB - .1))], "C-STRC-VIEW")
    v.water((X(TKI[2]), Z(HWL)), (X(W0), Z(HWL)), f"滿水位 EL.{HWL:.2f}", (X(TKI[2] - .12), Z(HWL))); v.chain([X(t) for t in (e, TKI[2], w)], Z(BED - TB), Z(BED - TB - .14)); v.chain([Z(z) for z in (BED - TB, BED, CREST, SOFF, SOFF + TS)], X(e), X(e) - .2, True)
    v.note(f"溢流堰頂 EL.{CREST:.2f}\n堰長 2×{CH:.1f}={2*CH:.1f} m", (X(TKI[2] - .25), Z(CREST)), (X(TKI[2] - .32), Z(22.25))); v.note(f"孔口 φ{OD*100:.0f} cm\n孔底 EL.{BED:.2f}", (X(m) - r*.6, Z(BED + r*1.8)), (X(m) - .02, Z(BED + .47))); v.warn(9, (X(m) - .44, Z(BED + .3))); v.warn(11, (X(m) - .2, Z(BED + .3)))
    D.title(sh, "C-C 剖面圖", "1:30", 256, 72, True)

def across(sh, no, a, b, ends, x0, y0, paper):
    """鄰地銜接剖面：這條線在底圖上碰到什麼就畫什麼。橫 1:300，縱 1:100。"""
    a, b = Vec2(a), Vec2(b); g = LineString([a, b]); n = g.length; X = lambda s: x0 + s; Y = lambda z: y0 + (z - 22)*3
    def at_(segs): return sorted({round(g.project(p), 3) for q in segs for p in [g.intersection(LineString(np.asarray(q, float).reshape(-1, 2)))] if p.geom_type == "Point"})
    v = D.view(sh, (11, paper, 259, 60), (x0 + n/2 - 1.2, y0 + 6.7), 300); k = v.k; E = list(SITE.exterior.coords); s0, s1 = at_(zip(E, E[1:])); wall = at_(BA.lines("A-WALL")); w0, w1 = min(wall), max(wall)
    for z in (22, 23, 24, 25): D.ln((X(0), Y(z)), (X(n), Y(z)), "G-GRID"); v.text(f"{z:.2f}", (X(0) - k, Y(z)), 2.2, "MR")
    ex = [(s, float(EX(*g.interpolate(s).coords[0]))) for s in np.linspace(0, n, 200)]; ex = [(s, z) for s, z in ex if z == z]; D.pl([(X(s), Y(z)) for s, z in ex], "C-EXST"); old = lambda s: float(np.interp(s, *zip(*ex)))
    for R, L, nm in ((RA, LNA, "甲線"), (RB, LNB, "乙線")):
        q = LineString(list(R.values())); p = g.intersection(q)
        if p.geom_type != "Point": continue
        s, t = g.project(p), q.project(p); gz, bz = (float(np.interp(t, [i[1] for i in L], [i[j] for i in L])) for j in (2, 3)); o, r = W/2 + T, W/2; left = s < n/2; bd, bw = (s0, w0) if left else (s1, w1); out = bd + (-2 if left else 2)
        D.hatch(D.pl([(X(s + x), Y(z)) for x, z in ((-o, gz), (-o, bz - T), (o, bz - T), (o, gz), (r, gz), (r, bz), (-r, bz), (-r, gz))], "C-STRC", True), 300, "SOLID"); [D.ln((X(u), Y(gz)), (X(w), Y(gz)), "C-STRC") for u, w in ((min(bd, s - o), s - o) if left else (s + o, max(bd, s + o)), (s + o, bw) if left else (bw, s - o))]
        dz = old(out) - gz; v.note(f"{nm}　溝頂 {gz:.2f}　溝底 {bz:.2f}", (X(s), Y(bz)), (X(s + (2.5 if left else -2.5)), Y(22.35))); v.note(f"地界外 2 m　EL.{old(out):.2f}\n比溝頂{'高' if dz > 0 else '低'} {abs(dz)*100:.0f} cm", (X(out), Y(old(out))), (X(out + (1.5 if left else -1.5)), Y(26.95)))
        D.ln((X(bd), Y(22.3)), (X(bd), Y(25.9)), "C-BNDY"); v.text("地界", (X(bd), Y(22.3) - .8*k), 2.3, "TC")
        if dz > .15: v.warn(7, (X(out + (-1.4 if left else 1.4)), Y(old(out)) - 5*k))
        D.pl([(X(bw), Y(gz)), (X(bw), Y(25.6))], "C-STRC-VIEW")
    D.ln((X(w0), Y(25.6)), (X(w1), Y(25.6)), "C-STRC-HIDN"); D.ln((X(w0), Y(FL1)), (X(w1), Y(FL1)), "C-STRC-VIEW"); v.label(f"新建集合住宅\\P1FL EL.{FL1:.2f}", (X((w0 + w1)/2), Y(24.95)), 2.3)
    m = (w0 + w1)/2; v.note("現況地面", (X(m), Y(old(m))), (X(m + 2), Y(old(m) - .5))); q = s0 + 2.2; z = next(g0(L, LineString(list(R.values())).project(g.intersection(LineString(list(R.values()))))) for R, L in ((RB, LNB),)); v.note("設計地面", (X(q), Y(z)), (X(q + .6), Y(z + .5)))
    for i, s in enumerate(at_(BB.lines("B1-WALL"))[::3]): D.ln((X(s), Y(22.1)), (X(s), Y(23.55)), "C-STRC-HIDN"); v.note("地下室外牆" + ("" if i else f"（B1FL EL.{B1F:.2f}）"), (X(s), Y(23.2)), (X(s + (2 if not i else -2)), Y(22.95)))
    for s in at_(BS.lines("93110_永久性房屋")): D.ln((X(s), Y(old(s))), (X(s), Y(25.9)), "C-EXST"); v.text("鄰房", (X(s) + (-1.2*k if s < n/2 else 1.2*k), Y(25.4)), 2.3, "MR" if s < n/2 else "ML")
    for s in at_(BS.lines("93211_圍牆")): D.ln((X(s), Y(old(s))), (X(s), Y(old(s) + 1.8)), "C-EXST"); v.note("既有磚圍牆 H=1.8 m", (X(s), Y(old(s) + 1.0)), (X(s - 5), Y(25.95)))
    for s in [np.mean(q) for q in [at_(BS.lines("95117_小水溝"))] if q]: z = ditch(g.interpolate(s).x); D.pl([(X(s + x), Y(q)) for x, q in ((-.3, old(s - .3)), (-.3, z), (.3, z), (.3, old(s + .3)))], "C-EXST"); v.note(f"既有路邊側溝 溝底 {z:.2f}", (X(s - .3), Y(z + .4)), (X(s - 1.6), Y(22.55)))
    [v.text(t, (X(s), Y(26.4)), 3, al) for t, s, al in ((ends[0], 0, "ML"), (ends[1], n, "MR"))]
    D.title(sh, f"{no}-{no} 鄰地銜接剖面", "橫 1:300，縱 1:100（位置看 D-01）", 14, paper - 3)

def conc(pts, sc=20): e = D.pl(pts, "C-STRC", True); D.hatch(e, sc, "AR-CONC"); return e
def d04():
    sh = D.sheet("D-04", "標準斷面、鄰地銜接剖面、體積曲線", "如圖示"); x0 = 480.
    across(sh, 1, at(30, -9), at(30, 45.6), ("南", "北"), x0, 300., 226); across(sh, 2, at(-3.2, 25), at(65.2, 25), ("西", "東"), x0, 270., 157); r, o = W/2, W/2 + T; HA = NODE["A1"][0] - NODE["A1"][1]
    # U 型溝
    X0, Y0 = x0, 240.; v = D.view(sh, (11, 92, 84, 57), (X0 + .06, Y0 - .33), 20); k = v.k; conc([(X0 + x, Y0 + y) for x, y in ((-o, 0), (-o, -HA - T), (o, -HA - T), (o, 0), (r, 0), (r, -HA), (-r, -HA), (-r, 0))]); [D.ln((X0 + g*o, Y0), (X0 + g*(o + .4), Y0), "C-STRC-VIEW") for g in (1, -1)]
    y = SA[0][4]; v.water((X0 - r, Y0 - HA + y), (X0 + r, Y0 - HA + y), "", (X0, Y0 - HA + y)); v.note(f"設計水深 {y:.2f} m", (X0 + .1, Y0 - HA + y), (X0 + o + .04, Y0 - HA + y + .02)); v.chain([X0 + x for x in (-o, -r, r, o)], Y0 - HA - T, Y0 - HA - T - .12); v.dim((X0 - o, Y0), (X0 - o, Y0 - HA), (X0 - o - .16, Y0), 90, text="H"); v.dim((X0 - o, Y0 - HA), (X0 - o, Y0 - HA - T), (X0 - o - .16, Y0), 90, (X0 - o - .199, Y0 - HA - T - .095))
    dep = [z - b for L in (LNA, LNB) for _, _, z, b in L]; v.note(f"H={min(dep):.2f}～{max(dep):.2f} m\n各節點看 D-02", (X0 + r + .06, Y0 - .1), (X0 + o + .04, Y0 - .1)); D.title(sh, "U 型溝標準斷面", "1:20", 14, 89)
    # 坡道口格柵蓋
    X0 = x0 + 10; q = LNB[1][1] + 9.25 - 1.2; zt, zb = (float(np.interp(q, [i[1] for i in LNB], [i[j] for i in LNB])) for j in (2, 3)); h = zt - zb; v = D.view(sh, (96, 92, 84, 57), (X0 + .06, Y0 - .33), 20); GT = GS = .05
    conc([(X0 + x, Y0 + y) for x, y in ((-o, 0), (-o, -h - T), (o, -h - T), (o, 0), (r + GS, 0), (r + GS, -GT), (r, -GT), (r, -h), (-r, -h), (-r, -GT), (-r - GS, -GT), (-r - GS, 0))]); [D.ln((X0 + g*o, Y0), (X0 + g*(o + .4), Y0), "C-STRC-VIEW") for g in (1, -1)]
    D.box(X0 - r - GS + .005, Y0 - GT, X0 + r + GS - .005, Y0, "C-DRAN-GRAT"); [D.ln((X0 + x, Y0 - GT), (X0 + x, Y0), "C-DRAN-GRAT") for x in np.arange(-r - GS + .035, r + GS - .01, .03)]
    y = SB[1][4]; v.water((X0 - r, Y0 - h + y), (X0 + r, Y0 - h + y), "", (X0, Y0 - h + y)); v.note(f"設計水深 {y:.2f} m", (X0 + .1, Y0 - h + y), (X0 + o + .04, Y0 - h + y - .04)); v.chain([X0 + x for x in (-o, -r, r, o)], Y0 - h - T, Y0 - h - T - .12); v.chain([Y0, Y0 - GT, Y0 - h, Y0 - h - T], X0 - o, X0 - o - .16, True); v.note(f"格柵蓋厚 {GT*100:.0f} cm\n承座 {GS*100:.0f} cm\n載重等級沒給", (X0 + .1, Y0 - .02), (X0 + o + .04, Y0 - .1)); D.title(sh, "坡道口格柵蓋斷面", "1:20", 99, 89)
    # 轉角陰井，沿水流方向展開
    X0 = x0 + 20; l, i = .78, PIT/2; v = D.view(sh, (181, 92, 89, 57), (X0 + .1, Y0 - .42), 20); conc([(X0 + x, Y0 + y) for x, y in ((-l, -HA), (-l, -HA - T), (-PO, -HA - T), (-PO, -HA - SILT - PITW), (PO, -HA - SILT - PITW), (PO, -HA - T), (l, -HA - T), (l, -HA), (i, -HA), (i, -HA - SILT), (-i, -HA - SILT), (-i, -HA))])
    D.ln((X0 - l, Y0), (X0 + l, Y0), "C-STRC-VIEW"); [D.ln((X0 + g*i, Y0 - HA), (X0 + g*i, Y0), "C-STRC-VIEW") for g in (1, -1)]; v.chain([X0 + x for x in (-PO, -i, i, PO)], Y0 - HA - SILT - PITW, Y0 - HA - SILT - PITW - .1); v.chain([Y0, Y0 - HA, Y0 - HA - SILT, Y0 - HA - SILT - PITW], X0 + l, X0 + l + .1, True)
    v.flow((X0 - .55, Y0 - HA + .1), 0, 1.2); v.flow((X0 + .4, Y0 - HA + .1), 0, 1.2); v.text(f"溝底 {NODE['A1'][1]:.2f}", (X0 - l + .04, Y0 - HA + .22), 2.3); v.text("沉砂", (X0, Y0 - HA - .08), 2.3, "MC"); D.title(sh, "轉角陰井 A1 斷面", "1:20", 184, 89)
    # 進池前陰井 B2
    gz, pb = NODE["B2"]; X0, Y0 = x0 + PO, 215. - 22; Y = lambda z: Y0 + z; t = PO; v = D.view(sh, (11, 18.5, 165, 67), (X0 + .95, Y(22.675)), 20); T1 = t + .95
    conc([(X0 + a, Y(b)) for a, b in ((-PO, IN_Z - SILT - PITW), (t, IN_Z - SILT - PITW), (t, 22.17), (t + TW, 22.17), (t + TW, IN_Z), (i, IN_Z), (i, IN_Z - SILT), (-i, IN_Z - SILT), (-i, gz), (-PO, gz))]); conc([(X0 + a, Y(b)) for a, b in ((i, IN_Z + IN_H), (t + TW, IN_Z + IN_H), (t + TW, SOFF), (T1, SOFF), (T1, SOFF + TS), (t, SOFF + TS), (t, gz), (i, gz))])
    D.pl([(X0 - r, Y(gz)), (X0 - r, Y(pb)), (X0 + r, Y(pb)), (X0 + r, Y(gz))], "C-STRC-HIDN"); D.ln((X0 + t, Y(gz)), (X0 + T1, Y(gz)), "C-STRC-VIEW"); D.ln((X0 - PO - .3, Y(gz)), (X0 - PO, Y(gz)), "C-STRC-VIEW")
    v.water((X0 + t + TW, Y(HWL)), (X0 + T1, Y(HWL)), f"滿水位 EL.{HWL:.2f}", (X0 + t + TW + .2, Y(HWL))); v.chain([Y(z) for z in (IN_Z - SILT - PITW, IN_Z - SILT, IN_Z, pb, gz)], X0 - PO, X0 - PO - .14, True)
    v.note(f"乙線溝底 EL.{pb:.2f}\n（A2 是 {NODE['A2'][1]:.2f}；虛線在剖面前方）", (X0 + .05, Y(pb)), (X0 + T1 + .08, Y(23.22))); v.note(f"頂版底 EL.{SOFF:.2f}", (X0 + T1 - .12, Y(SOFF)), (X0 + T1 + .08, Y(22.9))); v.note(f"進池孔 寬 {IN_W*100:.0f}×高 {IN_H*100:.0f} cm\n孔底 EL.{IN_Z:.2f}", (X0 + t + .2, Y(IN_Z + .06)), (X0 + t + TW + .08, Y(22.42))); v.warn(4, (X0 + T1 + .62, Y(22.62))); D.title(sh, "入流工（陰井 B2）斷面", "1:20（A2 一樣）", 14, 12.8)
    # 同一個陰井的平面，北邊朝上
    X0, Y0 = x0 + 10, 215.; w = IN_W/2; L = .64; v = D.view(sh, (178, 18.5, 92, 67), (X0 + .26, Y0), 20)
    conc([(X0 + a, Y0 + b) for a, b in ((-r, -L), (-o, -L), (-o, -PO), (-PO, -PO), (-PO, PO), (t, PO), (t, PO + .05), (t + TW, PO + .05), (t + TW, w), (i, w), (i, i), (-i, i), (-i, -i), (-r, -i))]); conc([(X0 + a, Y0 + b) for a, b in ((r, -L), (r, -i), (i, -i), (i, -w), (t + TW, -w), (t + TW, -PO - .2), (t, -PO - .2), (t, -PO), (o, -PO), (o, -L))])
    v.flow((X0, Y0 - .5), 90, 1.2); v.flow((X0 + t + .05, Y0), 0, 1.2); v.text("池內", (X0 + t + TW + .25, Y0), 2.5); v.text("乙線", (X0 - o - .04, Y0 - .58), 2.5, "MR"); v.chain([X0 + x for x in (-PO, -i, i, t, t + TW)], Y0 + PO + .05, Y0 + PO + .14); v.dim((X0 + t + TW, Y0 - w), (X0 + t + TW, Y0 + w), (X0 + t + TW + .16, Y0), 90); D.title(sh, "入流工（陰井 B2）平面", "1:20", 184, 12.8)
    # 體積–深度–面積
    ox, oy, my = 292, 206, 46; px = lambda q: ox + q; py = lambda z: oy + (z - BED)*my; tt = lambda t, x, y, h=2.3, al="MC", rot=0: D.text(t, (x, y), 1, h, al, rot, sp=sh); mk = lambda t, x, y, al=4: sh.add_mtext(t, dxfattribs={"layer": "G-TEXT", "style": "TC", "char_height": 2.3, "insert": (x, y), "attachment_point": al}).set_bg_color("canvas", scale=1.15)
    D.box(ox, oy, ox + 100, py(SOFF), "G-TABL", sh); [(D.ln((px(q), oy), (px(q), py(SOFF)), "G-GRID", sh), tt(f"{q}", px(q), oy - 3)) for q in range(0, 101, 20)]; [(D.ln((ox, py(z)), (ox + 100, py(z)), "G-GRID", sh), tt(f"{z:.2f}", ox - 1.5, py(z), 2.3, "MR")) for z in np.arange(BED, SOFF + .01, .25)]
    D.ln((px(0), py(BED)), (px(VOL), py(HWL)), "C-STRC", sh); D.ln((px(ANET), py(BED)), (px(ANET), py(HWL)), "C-STRC-HIDN", sh); D.ln((ox, py(HWL)), (ox + 100, py(HWL)), "C-WATR", sh); zn = BED + NEED/ANET; D.pl([(px(NEED), oy), (px(NEED), py(zn)), (ox, py(zn))], "C-CNTR", sp=sh)
    mk(f"體積（到滿水位 {VOL:.1f} m³）", px(4), py(BED + .9)); mk(f"面積 {ANET:.2f} m²", px(ANET) - 1.5, py(BED + .12), 6); mk(f"需要 {NEED:.0f} m³", px(NEED) + 1, py(BED + .12)); mk(f"滿水位 EL.{HWL:.2f}", px(2), py(HWL) + 2.8); tt("體積（m³）、面積（m²）", ox + 50, oy - 7.5, 2.5); tt("水位 EL.（m）", ox - 13.5, (oy + py(SOFF))/2, 2.5, "MC", 90)
    D.title(sh, "滯洪池體積-深度-面積", "", 282, 189); qh = lambda h: 0 if h <= OD else CD*math.pi/4*OD**2*math.sqrt(2*9.81*(h - OD/2)); y = D.table(sh, 282, 184, (22, 22, 24, 26, 28), [("水位 EL.", "水深 m", "面積 m²", "體積 m³", "孔口流量 cms")] + [(f"{BED + h:.2f}", f"{h:.2f}", f"{ANET:.2f}", f"{ANET*h:.1f}", f"{qh(h):.4f}") for h in np.arange(0, DEPTH + .01, .25)])
    D.para(sh, "說明", [f"1. 池牆是直的，面積不隨水深變。需要的 {NEED:.0f} m³ 在 EL.{zn:.2f}，離滿水位還有 {(HWL - zn)*100:.0f} cm。", "2. 孔口流量用自由出流算，看 D-01 第 5、9 項。", "3. 剖面的現況地面用測量圖的高程點內插，看不到兩點之間的高低。", "4. 建物和溝之間的設計地面沒有給，照溝頂畫平。1FL、B1FL 用建築剖面的 GL ±0=EL. 24.05 換算；地下室頂版高程沒有給。", "5. 三角形編號看 D-01「待設計者決定」。"], RX + 10, y - 5, FR[2] - RX - 14)
    D.para(sh, "製圖假設（計算書沒有給）", ["1. 坡道口以外的溝和陰井沒有交代要不要加蓋，先畫沒有蓋的。", f"2. 格柵厚 {GT*100:.0f} cm、承座 {GS*100:.0f} cm；陰井淨寬 {PIT*100:.0f} cm、壁厚 {PITW*100:.0f} cm、沉砂 {SILT*100:.0f} cm；進池孔的大小和高度。", "3. 鋼筋、墊層沒有給，沒有畫。"], RX + 10, y - 40, FR[2] - RX - 14)

def d05():
    """入流工縱剖面：從最後一段溝、進池前陰井，畫到池子裡。沿水流展開，橫縱都是 1:30。"""
    sh = D.sheet("D-05", "入流工縱剖面圖", "1:30"); x0 = 330.; IN = 1.9                                          # 池裡畫 1.9 m
    for L, SG, k, q, y0, paper, name in ((LNA, SA, "A2", QA, 80., 158, "甲線"), (LNB, SB, "B2", QB, 50., 24, "乙線")):
        (a, sa, ga, ba), (_, sb, gb, bb) = L[-2:]; n = sb - sa; y = SG[-1][4]; i, h = PIT/2, (q*q/9.81/W**2)**(1/3)   # h 是溝末端跌下去的臨界水深
        X = lambda s: x0 + s; Y = lambda z: y0 + z - 21; w = n + PO; o = w + TW + IN; v = D.view(sh, (11, paper, 259, 122), (x0 + (PO + o)/2 + .1, y0 + 1.3), 30); K = v.k; bed = lambda s: ba + (bb - ba)*s/n; gl = lambda s: ga + (gb - ga)*s/n
        def cut(P): D.hatch(D.pl([(X(s), Y(z)) for s, z in P], "C-STRC", True), 30)
        e = n - PO; cut([(PO, bed(PO)), (PO, bed(PO) - T), (e, bed(e) - T), (e, IN_Z - SILT - PITW), (w, IN_Z - SILT - PITW), (w, BED - TB), (o, BED - TB), (o, BED), (w + TW, BED), (w + TW, IN_Z), (n + i, IN_Z), (n + i, IN_Z - SILT), (n - i, IN_Z - SILT), (n - i, bb), (e, bed(e))])
        cut([(n + i, IN_Z + IN_H), (w + TW, IN_Z + IN_H), (w + TW, SOFF), (o, SOFF), (o, SOFF + TS), (w, SOFF + TS), (w, gb), (n + i, gb)])
        D.ln((X(PO), Y(gl(PO))), (X(n - i), Y(gb)), "C-STRC-VIEW"); D.ln((X(n - i), Y(bb)), (X(n - i), Y(gb)), "C-STRC-VIEW"); D.ln((X(w), Y(gb)), (X(o), Y(gb)), "C-STRC-VIEW")
        for s, z0, z1 in ((PO, bed(PO) - T, gl(PO)), (o, BED - TB, SOFF + TS)):                                                  # 折斷線：後面還有，沒有畫
            m = (z0 + z1)/2; D.pl([(X(s), Y(z0 - .08)), (X(s), Y(m - .06)), (X(s - .06), Y(m - .02)), (X(s + .06), Y(m + .02)), (X(s), Y(m + .06)), (X(s), Y(z1 + .08))], "C-STRC-VIEW")
        near = max(.4, 4*h); D.pl([(X(PO), Y(bed(PO) + y)), (X(n - i - near), Y(bed(n - i - near) + y)), (X(n - i), Y(bb + min(h, y)))], "C-WATR"); v.water((X(n - i), Y(WIN[k])), (X(w), Y(WIN[k])), "", (X(n + .08), Y(WIN[k])))
        v.water((X(w + TW), Y(HWL)), (X(o), Y(HWL)), f"池子滿水位 EL.{HWL:.2f}", (X(w + TW + .45), Y(HWL)))
        v.note(f"池滿時陰井水位 EL.{WIN[k]:.2f}\n比溝底低 {(bb - WIN[k])*100:.0f} cm，不會回堵", (X(n - .12), Y(WIN[k])), (X(e - .5), Y(21.95))); v.note(f"{name}　設計水深 {y:.2f} m\nQ={q:.3f} cms", (X(n*.42), Y(bed(n*.42) + y)), (X(n*.42 + .3), Y(gl(n*.42) + .3)))
        v.note(f"進池孔 寬 {IN_W*100:.0f}×高 {IN_H*100:.0f} cm\n孔底 EL.{IN_Z:.2f}", (X(w + TW - .05), Y(IN_Z + .02)), (X(w + TW + .3), Y(22.22))); v.note(f"溝底 EL.{bb:.2f}", (X(n - i - .02), Y(bb)), (X(n - 1.35), Y(bb + .36))); v.note(f"頂版底 EL.{SOFF:.2f}", (X(w + TW + .75), Y(SOFF)), (X(w + TW + .95), Y(gb + .2)))
        v.el((X(w + TW + 1.2), Y(BED)), BED); v.text(f"設計地面 EL.{gb:.2f}", (X(w + .06), Y(gb) + .8*K), 2.5, "BL"); v.text(f"陰井 {k}", (X(n), Y(gb) + .8*K), 2.5, "BC"); v.text("滯洪池", (X(w + TW + .95), Y(21.82)), 3, "MC"); v.text(f"往陰井 {a}", (X(PO + .05), Y(gl(PO)) + .8*K), 2.5, "BL"); v.flow((X(n*.25), Y(bed(n*.25) + .05)), math.degrees(math.atan((bb - ba)/n)), 1.2)
        v.chain([Y(z) for z in (BED - TB, BED, IN_Z, IN_Z + IN_H, SOFF, SOFF + TS)], X(o), X(o + .22), True); v.chain([X(s) for s in (e, n - i, n + i, w, w + TW)], Y(BED - TB), Y(BED - TB - .16)); v.warn(4, (X(w + TW + 1.62), Y(22.2))); v.warn(17, (X(w + TW + .22), Y(BED + .2)))
        D.title(sh, f"{name}入流工縱剖面（{a}→{k}→池內）", "1:30，沿水流展開", 14, paper - 4)
    f2 = lambda F: tuple(F(L, k, q) for L, k, q in ((LNA, "A2", QA), (LNB, "B2", QB)))
    y = D.table(sh, RX + 4, 282, (52, 22, 22), [("進池前陰井", "甲線 A2", "乙線 B2"), ("流量 cms", *f2(lambda L, k, q: f"{q:.3f}")), ("溝底 EL.", *f2(lambda L, k, q: f"{L[-1][3]:.2f}")), ("過孔水深 m", *f2(lambda L, k, q: f"{HIN[k]:.2f}")), (f"池子滿水位 {HWL:.2f} 時，陰井水位 EL.", *f2(lambda L, k, q: f"{WIN[k]:.2f}")), (f"溢流 {WLO:.2f} 時，陰井水位 EL.", *f2(lambda L, k, q: f"{WOV[k]:.2f}")), ("溢流時比溝底低 cm", *f2(lambda L, k, q: f"{(L[-1][3] - WOV[k])*100:.0f}"))], left=(0,))
    y = D.para(sh, "說明", ["1. 沿水流展開：溝轉彎進陰井，再穿過池牆進池子。陰井的平面和斷面看 D-04，池體、頂版、放流井看 D-03。", f"2. 進池孔照寬頂堰算，過孔水深 H 是 Q/(1.7×{IN_W:.2f}) 的 2/3 次方。滿水位只比孔底高 {(HWL - IN_Z)*100:.0f} cm，不到 H 的 2/3，頂不到陰井的水位。", "3. 溢流時的水位是池水位加上進口和出口的損失（係數 0.5＋1）。", "4. 溝的末端水會跌進陰井，水面往下掉到臨界水深，最後這一小段是示意。", "5. 陰井寬 60 cm、沉砂 15 cm、進池孔的大小和高度是製圖假設，看 D-03。鋼筋沒有畫，結構要另外設計。".replace("60 cm", f"{PIT*100:.0f} cm").replace("15 cm", f"{SILT*100:.0f} cm")], RX + 3, y - 7)
    D.para(sh, "待設計者決定（接 D-01）", [f"17. {ASK[16]}", "三角形 4 看 D-01。"], RX + 3, y - 3)

def main():
    plan(); d01(); d02(); d03(); d04(); d05(); D.save(HERE/"output.dxf")

if __name__ == "__main__":
    print(f"地界 {SITE.area:.0f} m²；第 {BAD + 1} 點差 {GAP:.2f}；轉 {ROT:.3f}°"); [print(f"{a}→{b} L={l:.1f} i={i:.2%} y={y:.3f} v={v:.2f} 最小溝深 {d:.2f}") for a, b, l, i, y, v, d in SA + SB]
    print(f"V={VOL:.1f}（要 {NEED}） Qo={QO:.4f} 溢流水位 {WLO:.2f} 放流管 L={PL:.2f} 末端 {END:.3f}（外水位 {TWL}） 滿管 {QP:.3f}"); print(f"離自來水 {GAPW:.3f}、瓦斯 {GAPG:.2f}、側溝底 {GAPD:.2f}；池上的樹 {len(INTREE)} 棵；鄰地高 北 {NN[0]:.2f}～{NN[1]:.2f} 西 {NW[0]:.2f}～{NW[1]:.2f}；進池溝底到頂版底 {SOFF - NODE['A2'][1]:.2f}、{SOFF - NODE['B2'][1]:.2f}")
    main()
