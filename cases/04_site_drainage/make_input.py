"""產生第 4 題的兩份底圖：建築師的 base_arch、測量公司的 base_survey。全部是虛構的，坐標落在海上。
故意畫得像真的：單位寫錯、好幾張圖擺在一起、地下室在另一張、圖層名稱混亂、有掉了的外部參照。
用法：python make_input.py [輸出資料夾]    先存 DXF，再用 tools/dwg.py 轉成 DWG。"""
import math, sys
from pathlib import Path
import ezdxf
from ezdxf import xref
from ezdxf.enums import TextEntityAlignment as TA
from ezdxf.math import Matrix44

P = [(0, 0), (60, 0), (61.5, 41.0), (.8, 42.5)]; P3A = (61.5, 40.7)     # 地界。建築師畫的 P3 少了 30 cm
ANG, E0, N0 = 11.4, 155000.0, 2690000.0                                  # 測量坐標 = 轉 ANG 度再搬到 (E0, N0)
XG, YG = (10, 18.5, 27, 35.5, 44), (14, 24, 34); BSMT = (6, 9.5, 50, 38); TANK = (51.5, 2.0, 58.1, 14.6)
MH = (62.5, -5.0); RAMP = (6.5, 0, 12, 14)
def exist(x, y): return 23.55 + .0235*y - .0065*x + .04*math.sin(x/7)*math.cos(y/6) if y > -.2 else 23.36 - .0055*x + .012*(y + 6.5) - .0012*(y + 6.5)**2
def world(x, y): c, s = math.cos(math.radians(ANG)), math.sin(math.radians(ANG)); return E0 + x*c - y*s, N0 + x*s + y*c

def new(units, layers):
    d = ezdxf.new("R2018", setup=["linetypes"]); d.header["$INSUNITS"] = units; d.header["$MEASUREMENT"] = 1; d.styles.add("CHT", font="msjh.ttc"); d.header["$TEXTSTYLE"] = "CHT"; d.header["$DIMSTYLE"] = "Standard"
    for n, c in layers.items(): d.layers.add(n, color=c)
    return d

def arch():
    """單位公分，檔頭卻寫公釐。三張圖並排：一層兼配置、地下一層、剖面。"""
    d = new(4, {"A-WALL": 2, "A-COL": 1, "A-DOOR": 4, "A-WINDOW": 4, "A-STAIR": 3, "A-FURN": 8, "A-TEXT": 7, "A-DIM": 3, "A-GRID": 8, "A-HATCH": 8, "建築線": 1, "地界線": 6, "車道": 5, "TREE": 3, "景觀": 3, "圖框": 7, "B1-WALL": 2, "B1-CAR": 8, "E-EQUIP": 30, "P-RD": 5, "SEC": 7, "ROAD": 9, "LAYER7": 8})
    m = d.modelspace(); X0, Y0 = 11200, 21500; at = lambda x, y, k=0: (X0 + 9000*k + 100*x, Y0 + 100*y)
    def pl(p, l, k=0, close=False, **a): return m.add_lwpolyline([at(*q, k) for q in p], close=close, dxfattribs={"layer": l, **a})
    def box(x0, y0, x1, y1, l, k=0, **a): return pl([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], l, k, True, **a)
    def tx(s, x, y, l="A-TEXT", k=0, h=25, al=TA.MIDDLE_CENTER, rot=0): return m.add_text(s, height=h, rotation=rot, dxfattribs={"layer": l, "style": "CHT"}).set_placement(at(x, y, k), align=al)
    # 圖塊：門、車、樹、馬桶、洗手台。都畫在 0 層
    b = d.blocks.new("DOOR90"); b.add_line((0, 0), (0, 90)); b.add_line((4, 0), (4, 90)); b.add_arc((0, 0), 90, 0, 90)
    b = d.blocks.new("CAR"); [b.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True) for x0, y0, x1, y1 in ((0, 0, 180, 460), (15, 110, 165, 160), (15, 330, 165, 370), (8, 170, 20, 320), (160, 170, 172, 320))]; [b.add_circle((x, y), 12) for x in (25, 155) for y in (20, 440)]
    b = d.blocks.new("TREE-A"); b.add_circle((0, 0), 150); b.add_circle((0, 0), 8); [b.add_line((0, 0), (150*math.cos(a), 150*math.sin(a))) for a in [i*math.pi/8 for i in range(16)]]
    b = d.blocks.new("WC"); b.add_ellipse((0, 30), (0, 28), .65); b.add_lwpolyline([(-20, 0), (20, 0), (20, 14), (-20, 14)], close=True); b.add_arc((0, 34), 14, 0, 360)
    b = d.blocks.new("BASIN"); b.add_lwpolyline([(-30, 0), (30, 0), (30, 45), (-30, 45)], close=True); b.add_ellipse((0, 22), (22, 0), .7)
    for k, (no, name) in enumerate((("A2-1", "一層平面圖兼配置圖"), ("A2-2", "地下一層平面圖"), ("A5-1", "A-A 剖面圖"))):
        x0, y0 = -12, -15; box(x0, y0, x0 + 84.1, y0 + 59.4, "圖框", k); box(x0 + 1, y0 + 1, x0 + 83.1, y0 + 58.4, "圖框", k); pl([(x0 + 75, y0 + 1), (x0 + 75, y0 + 58.4)], "圖框", k); tx(name, x0 + 79, y0 + 6, "圖框", k, 50); tx(f"圖號 {no}　S:1/100", x0 + 79, y0 + 4, "圖框", k, 30); tx("某某集合住宅新建工程（虛構）", x0 + 79, y0 + 9, "圖框", k, 25)
    xref.define(d, "TITLE-A1", "..\\XREF\\TITLE-A1.dwg"); m.add_blockref("TITLE-A1", at(-12, -15), dxfattribs={"layer": "圖框"})
    for k in (0, 1):                                  # 軸線、柱
        for i, x in enumerate(XG): pl([(x, 11), (x, 37)], "A-GRID", k, linetype="CENTER", ltscale=30); m.add_circle(at(x, 37.6, k), 50, dxfattribs={"layer": "A-GRID"}); tx(f"X{i + 1}", x, 37.6, "A-GRID", k, 35)
        for i, y in enumerate(YG): pl([(8, y), (47, y)], "A-GRID", k, linetype="CENTER", ltscale=30); m.add_circle(at(7.4, y, k), 50, dxfattribs={"layer": "A-GRID"}); tx(f"Y{i + 1}", 7.4, y, "A-GRID", k, 35)
        for x in XG:
            for y in YG: q = box(x - .4, y - .4, x + .4, y + .4, "A-COL", k); h = m.add_hatch(dxfattribs={"layer": "A-HATCH"}); h.set_solid_fill(color=8); h.paths.add_polyline_path([(p[0], p[1]) for p in q.get_points("xy")], is_closed=True)
    # 一層
    for o in (0, .2): box(10 + o, 14 + o, 44 - o, 34 - o, "A-WALL")
    for x in (18.5, 27, 35.5):
        for y0, y1 in ((14.2, 21), (26, 33.8)): pl([(x - .075, y0), (x - .075, y1)], "A-WALL"); pl([(x + .075, y0), (x + .075, y1)], "A-WALL")
    for y in (21, 26): pl([(10.2, y), (43.8, y)], "A-WALL"); pl([(10.2, y + .15), (43.8, y + .15)], "A-WALL")
    for x in (14, 22.5, 31, 39.5):
        for y, r in ((21, 180), (26, 0)): m.add_blockref("DOOR90", at(x, y), dxfattribs={"layer": "A-DOOR", "rotation": r})
        for y in (14, 34): [pl([(x - 1.5, y + o), (x + 1.5, y + o)], "A-WINDOW") for o in (-.05, .05)]
        for y in (15.5, 32.2): m.add_blockref("WC", at(x + 2.6, y), dxfattribs={"layer": "A-FURN"}); m.add_blockref("BASIN", at(x + 1.4, y), dxfattribs={"layer": "A-FURN"})
        tx("住宅單元", x, 17.6); tx("住宅單元", x, 30.2)
    for i in range(12): pl([(24 + .28*i, 21.4), (24 + .28*i, 25.6)], "A-STAIR")
    box(28, 21.8, 30.2, 24, "A-STAIR"); pl([(28, 21.8), (30.2, 24)], "A-STAIR"); pl([(28, 24), (30.2, 21.8)], "A-STAIR"); tx("1FL +30", 33, 23.5); tx("GL ±0", 30, 10); tx("GL ±0", 4, 40, h=20)
    pl(P[:2] + [P3A, P[3]], "地界線", close=True, linetype="PHANTOM2", ltscale=60); tx("地界線", 30, 42.4, "地界線"); pl([(-6, 0), (66, 0)], "建築線", linetype="DASHDOT", ltscale=60); tx("建築線", 3, -.5, "建築線")
    pl([(-10, -12), (70, -12)], "ROAD"); tx("12M 計畫道路", 30, -6.5, "ROAD", h=40)
    x0, y0, x1, y1 = RAMP; pl([(x0, y0), (x0, y1)], "車道"); pl([(x1, y0), (x1, y1)], "車道"); [pl([(x0, 2 + i*1.2), (x1, 2 + i*1.2)], "車道") for i in range(10)]; tx("汽車坡道 1:8 下", 9.25, 6, "車道", rot=90)
    for x, y in ((RAMP[0] - 4.5, 4), (16, 3.5), (21, 3.5), (26, 3.5), (31, 3.5), (36, 3.5), (41, 3.5), (53.2, 4.2), (56.6, 4.2), (53.2, 8.2), (56.6, 8.2), (53.2, 12.2), (56.6, 12.2), (54, 24), (54, 29), (54, 34)): m.add_blockref("TREE-A", at(x, y), dxfattribs={"layer": "TREE", "xscale": .9, "yscale": .9})
    tx("喬木 ⌀3 m", 54.9, 6.2, "TREE", h=20); box(14, 8.6, 44, 9.2, "景觀"); tx("花台", 29, 8.9, "景觀", h=20); box(52, 20, 56, 36, "景觀"); tx("草坪", 54, 26.5, "景觀")
    box(.6, 14, 2.6, 17, "E-EQUIP"); pl([(.6, 14), (2.6, 17)], "E-EQUIP"); tx("台電亭置式變壓器", 1.6, 13.4, "E-EQUIP", h=20)   # 剛好擋在西側溝要走的地方
    for x in (12, 24, 33, 42):
        for y in (13.6, 34.4): m.add_circle(at(x, y), 8, dxfattribs={"layer": "P-RD"}); tx("RD ⌀100", x + 1, y + (.5 if y > 20 else -.5), "P-RD", h=18)
    ds = {"dimtxt": 25, "dimasz": 15, "dimexe": 10, "dimexo": 20, "dimgap": 8, "dimtad": 1, "dimdec": 0, "dimtxsty": "CHT"}
    for a, b_ in zip(XG, XG[1:]): m.add_linear_dim(base=at(0, 39.4), p1=at(a, 37), p2=at(b_, 37), override=ds, dxfattribs={"layer": "A-DIM"}).render()
    for a, b_ in zip(YG, YG[1:]): m.add_linear_dim(base=at(5.2, 0), p1=at(8, a), p2=at(8, b_), angle=90, override=ds, dxfattribs={"layer": "A-DIM"}).render()
    m.add_linear_dim(base=at(0, -1.6), p1=at(0, 0), p2=at(60, 0), override=ds, dxfattribs={"layer": "A-DIM"}).render(); m.add_linear_dim(base=at(0, 7), p1=at(44, 7), p2=at(60.2, 7), text="約<>", override=ds, dxfattribs={"layer": "A-DIM"}).render()
    # 地下一層
    x0, y0, x1, y1 = BSMT; box(x0, y0, x1, y1, "B1-WALL", 1); box(x0 + .4, y0 + .4, x1 - .4, y1 - .4, "B1-WALL", 1); tx("地下一層外牆線", 14, 38.7, "B1-WALL", 1); tx("B1FL -350", 30, 24, k=1); tx("停車場", 30, 26, k=1, h=40)
    for i in range(12):
        for y in (10.4, 32.6): m.add_blockref("CAR", at(14.5 + 2.6*i, y, 1), dxfattribs={"layer": "B1-CAR"}); box(14.2 + 2.6*i, y - .3, 16.7 + 2.6*i, y + 5.0, "B1-CAR", 1)
    pl([(6.5, 9.5), (6.5, 32), (12, 32)], "車道", 1); pl([(12, 9.5), (12, 26)], "車道", 1); tx("汽車坡道 1:8 上", 9.2, 18, "車道", 1, rot=90)
    # 剖面：尺寸是炸開的
    for y, s in ((-4, "B1FL -350"), (0, "GL ±0"), (.3, "1FL +30"), (3.6, "2FL +360"), (6.8, "3FL +680"), (10, "4FL +1000"), (13.2, "RFL +1320")): pl([(8, 8 + y), (46, 8 + y)], "SEC", 2); tx(s, 49, 8 + y, "SEC", 2)
    for x in XG: [pl([(x + o, 4), (x + o, 21.2)], "SEC", 2) for o in (-.4, .4)]
    pl([(-4, 8), (66, 8)], "SEC", 2); tx("GL ±0 = EL. 24.05", 57, 9, "SEC", 2, 30); tx("A-A 剖面圖", 27, 1, "SEC", 2, 50)
    for a, b_ in ((4, 8), (8, 11.6), (11.6, 14.8), (14.8, 18), (18, 21.2)): m.add_line(at(5, a, 2), at(5, b_, 2), dxfattribs={"layer": "LAYER7"}); m.add_line(at(4.8, a, 2), at(5.2, a, 2), dxfattribs={"layer": "LAYER7"}); tx(f"{(b_ - a)*100:.0f}", 4.6, (a + b_)/2, "LAYER7", 2, rot=90)
    return d

def survey():
    """單位公尺，坐標像 TWD97。圖層照臺北市的官方編碼，管線是另外加的。"""
    d = new(6, {"91520_界樁": 1, "地籍線": 6, "98120_獨立標高點": 3, "95117_小水溝": 5, "96924_雨水下水道人孔": 5, "雨水幹管": 5, "自來水管": 4, "96230_瓦斯管": 30, "93110_永久性房屋": 2, "93211_圍牆": 8, "94230_人行道": 9, "道路邊線": 7, "96914_路燈": 8, "文字註記": 7})
    m = d.modelspace(); M = Matrix44.chain(Matrix44.z_rotate(math.radians(ANG)), Matrix44.translate(E0, N0, 0)); b = d.blocks.new("SPOT"); b.add_line((-.15, 0), (.15, 0)); b.add_line((0, -.15), (0, .15))
    def pl(p, l, close=False): return m.add_lwpolyline(p, close=close, dxfattribs={"layer": l})
    def tx(s, x, y, l, h=.4, rot=0): return m.add_text(s, height=h, rotation=rot, dxfattribs={"layer": l, "style": "CHT"}).set_placement((x, y), align=TA.MIDDLE_LEFT)
    for i, (x, y) in enumerate(P, 1): m.add_circle((x, y), .25, dxfattribs={"layer": "91520_界樁"}); e, n = world(x, y); tx(f"P{i}　N {n:.3f}　E {e:.3f}", x + .5, y + (.7 if y > 5 else -13.6 - .7*(i == 2)), "91520_界樁")
    pl(P, "地籍線", True)
    for x in range(-6, 73, 6):
        for y in [-10, -7.5, -3.2, *range(3, 46, 6)]:
            if not (y > 0 and (x < 0 or x > 60)): z = exist(x, y); m.add_blockref("SPOT", (x, y, z), dxfattribs={"layer": "98120_獨立標高點"}); tx(f"{z:.2f}", x + .3, y + .35, "98120_獨立標高點", .35)
    for y in (-.15, -.30, -.80, -.95): pl([(-8, y), (72, y)], "95117_小水溝")
    for x in (-6, 20, 45, 68): tx(f"溝頂 {exist(x, -.9):.2f}　溝底 {22.45 - .005*(x + 8):.2f}", x, -1.35, "95117_小水溝", .35)
    for x, n in ((22.5, "MH-0"), (MH[0], "MH-1")): m.add_circle((x, MH[1]), .5, dxfattribs={"layer": "96924_雨水下水道人孔"}); m.add_circle((x, MH[1]), .35, dxfattribs={"layer": "96924_雨水下水道人孔"}); tx(f"{n} 雨水人孔 框蓋 EL.{exist(x, MH[1]):.2f} 管底 EL.{20.80 + (MH[0] - x)*.003:.2f} RCP⌀800", x - 13, MH[1] - .9, "96924_雨水下水道人孔")
    pl([(-8, MH[1]), (72, MH[1])], "雨水幹管"); tx("RCP⌀800 → 往東", 40, MH[1] + .5, "雨水幹管")
    pl([(-8, -2.4), (72, -2.4)], "自來水管"); tx("自來水 ⌀200 管頂 EL.21.90", 30, -2.0, "自來水管"); pl([(-8, -1.7), (72, -1.7)], "96230_瓦斯管"); tx("瓦斯 ⌀100 管頂 EL.22.35", 5, -2.0, "96230_瓦斯管")
    for y in (-1.0, -12.0): pl([(-8, y), (72, y)], "道路邊線")
    pl([(-8, -10.5), (72, -10.5)], "94230_人行道"); [m.add_circle((x, -11.3), .15, dxfattribs={"layer": "96914_路燈"}) for x in (5, 35, 65)]
    for q in ([(2, 44.2), (22, 44.2), (22, 54), (2, 54)], [(27, 44), (52, 44), (52, 55), (27, 55)], [(-13, 6), (-1.6, 6), (-1.6, 36), (-13, 36)], [(63.5, 8), (76, 8), (76, 38), (63.5, 38)]): pl(q, "93110_永久性房屋", True); tx("鄰房 5R", q[0][0] + 4, (q[0][1] + q[2][1])/2, "文字註記")
    pl([(.9, 42.65), (61.6, 41.15)], "93211_圍牆"); tx("既有磚圍牆 H=1.8 m", 24, 43.0, "93211_圍牆"); tx("12 M 計畫道路", 28, -8.6, "文字註記", .8); tx("坐標：TWD97 二度分帶（虛構）　高程：TWVD2001", -6, 58, "文字註記", .6)
    for e in list(m): e.transform(M)
    return d

if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent/"input"); out.mkdir(parents=True, exist_ok=True)
    for n, f in (("base_arch", arch), ("base_survey", survey)): d = f(); d.saveas(out/f"{n}.dxf"); print(n, len(d.modelspace()), "個物件", d.audit().errors)
