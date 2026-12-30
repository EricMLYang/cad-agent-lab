"""手滑的檢查（tools/slips.py）：同一類的其他都對、只剩一個不對，要報，而且要說對的是多少；
看起來像錯、其實是對的（彎的管、放大的詳圖、兩條路線、只給一層平面…），一句都不能說。"""

import re, sys, tempfile, ezdxf
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import number_check as n, slips
from records import spread

T = Path(tempfile.mkdtemp())
MINE = "|".join(["手滑", *(f.__name__ for f in slips.ALL)])
HOUSE, CHANNEL, POND, SITE = (
    f"cases/{c}/output.dxf"
    for c in ("01_house/opus56", "02_channel/opus56_r2", "03_detention/opus56_r2", "04_site_drainage/opus56")
)


def every(d):
    for l in d.layouts:
        for e in l:
            yield l.name, e


def said(e):
    k = e.dxftype()
    return (
        e.dxf.text
        if k == "TEXT"
        else e.text
        if k == "MTEXT"
        else e.context.mtext.default_content
        if k == "MULTILEADER" and e.context.mtext
        else ""
    )


def put(e, s):
    if e.dxftype() == "TEXT":
        e.dxf.text = s
    elif e.dxftype() == "MTEXT":
        e.text = s
    else:
        e.context.mtext.default_content = s


def swap(where, old, new, has="", i=0):
    """where 那一張（或 Model）第 i 個寫著 old、也寫著 has 的字，改一個地方。照內容找，圖重畫過也找得到。"""

    def go(d):
        L = [e for l, e in every(d) if l.startswith(where) and old in said(e) and has in said(e)]
        put(L[i], said(L[i]).replace(old, new, 1))

    return go


def drop(where, has):
    def go(d):
        L = [(l, e) for l, e in every(d) if l.startswith(where) and re.search(has, said(e))]
        d.layouts.get(L[0][0]).delete_entity(L[0][1])

    return go


def stray(d):
    next(e for e in d.modelspace().query("LINE LWPOLYLINE") if e.dxf.layer.startswith("C-DRAN")).dxf.layer = "0"


def door(d):
    m = d.modelspace()
    m.delete_entity(next(e for e in m.query("INSERT") if any(a.dxf.text == "D3" for a in e.attribs)))


def window(d):
    L = [a for e in d.modelspace().query("INSERT") for a in e.attribs if a.dxf.text == "W2"]
    L[0].dxf.text = "W3"


# (哪一種, 圖, 改什麼, 要說的話：要有對的那個數字)
WRONG = [
    ("平面的樁號打錯", CHANNEL, swap("Model", "0K+040", "0K+050"), r"0K\+050.*應該是 0K\+0(39|40|41)"),
    ("引線寫的樁號打錯", CHANNEL, swap("Model", "0K+120", "0K+130", "跌水 0.50"), r"0K\+130.*大約在 0K\+1(19|20|21)"),
    ("里程和長度對不起來", CHANNEL, swap("Model", "L = 120 m", "L = 150 m"), r"差 120 m，長度寫 150"),
    ("偏角打錯", CHANNEL, swap("Model", "偏角 11°", "偏角 17°"), r"偏角寫 17°.*轉 11"),
    ("下游溝底打反", CHANNEL, swap("Model", "11.52", "11.25", "下游溝底"), r"11\.25.*資料表是 [\d./]*11\.52"),
    ("界點坐標打反", POND, swap("Model", "(14, 22)", "(41, 22)"), r"\(41, 22\).*應該是 \(14, 22\)"),
    ("分段的表長度打反", POND, swap("D-01", "29.2", "22.9"), r"長 22\.9 m，算出來是 24\.9%"),
    ("說明的坡度跟表不一樣", POND, swap("Model", "i=7.3%", "i=3.7%", "放流溝"), r"i=3\.7%，表上是 7\.1"),
    ("並排的縱斷面坡度打錯", POND, swap("Model", "3.3%", "2.3%"), r"2\.3%.*算出來是 3\.3%"),
    ("圖名的比例打錯", SITE, swap("D-03", "1:50", "1:100"), r"圖名寫.*1:100.*視埠是 1:50"),
    ("管長打反", SITE, swap("Model", "L=58.30", "L=53.80", "U30"), r"L=53\.80.*畫的是 58\.\d"),
    ("池子尺寸沒跟著改", SITE, swap("Model", "6.0×12.0", "6.0×11.0"), r"6\.0×11\.0.*畫的是 6\.00×12\.00"),
    ("兩張圖同一段管長打反", SITE, swap("Model", "L=8.52", "L=8.25", "RCP"), r"L=8\.25.*L=8\.52.*前後顛倒"),
    ("坐標表打反", SITE, swap("D-01", "2690012.140", "2690021.140"), r"2690021\.140.*是 2690012\.140"),
    ("少一個陰井的說明", SITE, drop("Model", r"陰井 A2\\P"), r"A2 陰井.*平面上沒有標 A2；.*另外 7 個"),
    ("溝線放錯圖層", SITE, stray, r"圖層 0 上只有 1 個物件"),
    ("資料表跟畫的線不一樣", CHANNEL, swap("Model", "13.25", "13.52"), r"左岸.*寫 13\.52，畫的線在那裡是 13\.25"),
    ("分段接不起來", CHANNEL, swap("C-02", "0K+120", "0K+210"), r"接不起來.*0K\+210.*0K\+120"),
    ("方格坐標打反", CHANNEL, swap("Model", "N 2751820", "N 2751280"), r"寫 2751280，它的位置是 2751820"),
    (
        "E、N 分兩行的坐標",
        "cases/02_channel/opus56/output.dxf",
        swap("Model", "251495.528", "251945.528"),
        r"有的是 251495\.528",
    ),
    ("標高差太多", SITE, swap("Model", "EL.21.35", "EL.12.35"), r"寫 12\.35.*21\.35 打反"),
    ("表格一列算不攏", HOUSE, swap("A-01", "0.13", "0.31"), r"廚房.*2\.16÷16\.31 是 0\.132，寫 0\.31"),
    ("房間面積打反", HOUSE, swap("Model", "10.9 m²", "19.0 m²"), r"19\.0 m².*面積表是 10\.94"),
    ("少一扇門", HOUSE, door, r"D3 表上寫 1樓 1 個，平面圖標了 0 個"),
    ("窗號打錯", HOUSE, window, r"W2 表上寫 1樓 3 個，平面圖標了 2 個"),
]


def case(i):
    name, f, change, want = WRONG[i]
    d = ezdxf.readfile(R / f)
    change(d)
    p = T / f"w{i}.dxf"
    d.saveas(p)
    bad, c = n.check(p)
    L = [x for x in (*bad, *c.odd) if re.search(want, x)]
    return bool(L), name, L[:1] or [x[:120] for x in bad[:3]]


def plan(name, *views, size=(420, 297)):
    """一個新的檔：單位公尺，一張圖紙，views 是 (圖紙上的中心, 寬高, 看哪裡, 比例)。回傳 (doc, 模型, 圖紙)。"""
    d = ezdxf.new("R2018", setup=True, units=6)
    p = d.layouts.new(name)
    p.page_setup(size=size, margins=(0, 0, 0, 0), units="mm")
    for c, (w, h), at, s in views:
        p.add_viewport(center=c, size=(w, h), view_center_point=at, view_height=h * s / 1000)
    return d, d.modelspace(), p


def note(m, s, at, tip, h=0.25):
    from ezdxf.math import Vec2
    from ezdxf.render import mleader

    q = m.add_multileader_mtext("Standard")
    q.set_content(s, char_height=h)
    q.add_leader_line(mleader.ConnectionSide.left, [Vec2(tip)])
    q.build(insert=Vec2(at))


def text(m, s, at, h=0.25, **k):
    m.add_text(s, height=h, dxfattribs=k).set_placement(at)


def two_roads():
    """兩條路線的樁號在同一個圖層，都從 0+000 起。"""
    d, m, _ = plan("D-01 平面圖", ((200, 150), (400, 280), (50, 30), 500))
    for y in (0, 40):
        for x in range(0, 101, 20):
            text(m, f"0+{x:03d}", (x, y))
    return d


def zoomed():
    """詳圖放大三倍畫，樁號還是寫真的。"""
    d, m, _ = plan("D-01 詳圖", ((200, 150), (400, 280), (50, 30), 500))
    for x in range(0, 101, 20):
        text(m, f"0+{x:03d}", (x * 3, 0))
    return d


def hairpin():
    """路線轉回頭：里程差 80，直線只差 10。"""
    d, m, _ = plan("D-01 平面圖", ((200, 150), (400, 280), (30, 10), 300))
    for i, (x, y) in enumerate([(0, 0), (20, 0), (40, 0), (60, 0), (60, 10), (40, 10), (20, 10), (0, 10)]):
        text(m, f"0+{(i * 20 if i < 4 else i * 20 - 10):03d}", (x, y))
    return d


def curved(wrong=False):
    """四段管，最後一段是彎的，寫的長度是沿著管量的，比井到井長。wrong：彎的那一段寫錯。"""
    d, m, _ = plan("D-01 平面圖", ((200, 150), (400, 280), (45, 10), 300))
    P = [(0, 0), (20.5, 0), (41.25, 0), (60, 0), (84, 0)]
    for p in P:
        m.add_circle(p, 0.6)
    for i, (a, b) in enumerate(zip(P, P[1:])):
        far = b[0] - a[0]
        if i == 3:
            e = m.add_lwpolyline([(*a, 0.4), (*b, 0)], format="xyb")
            from ezdxf.path import make_path

            q = [(v.x, v.y) for v in make_path(e).flattening(0.001)]
            far = sum(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 for (x1, y1), (x2, y2) in zip(q, q[1:]))
            far += 3 * wrong
        else:
            m.add_line(a, b)
        text(m, f"D300 L={far:.2f} m", ((a[0] + b[0]) / 2 - 2, 0.4))
    return d


def beam():
    """框裡寫的 30×60 是梁的斷面，不是那一框的長寬；孔口、門窗也一樣。"""
    d, m, _ = plan("S-01 平面圖", ((200, 150), (400, 280), (5, 3), 50))
    m.add_lwpolyline([(0, 0), (0.6, 0), (0.6, 8), (0, 8)], close=True)
    text(m, "G1 梁 60×90 cm", (0.1, 4), 0.1)
    m.add_lwpolyline([(2, 0), (6, 0), (6, 3), (2, 3)], close=True)
    text(m, "預留孔 4.0×0.5 m", (2.5, 1), 0.1)
    return d


def scales():
    """一張圖紙三種比例，圖名各寫各的，有一個是 N.T.S.。"""
    d, m, p = plan(
        "D-03 詳圖",
        ((80, 200), (120, 80), (0, 0), 50),
        ((220, 200), (120, 80), (50, 0), 100),
        ((350, 200), (100, 80), (90, 0), 20),
    )
    m.add_line((0, 0), (90, 0))
    for x, s in ((40, "S=1:50"), (180, "S=1:100"), (320, "N.T.S.")):
        text(p, s, (x, 150), 3)
    return d


def curve_ip():
    """圓曲線的 IP 在兩條切線的交點，不在中心線上；中心線只有弧，沒有折點。"""
    d, m, _ = plan("D-01 平面圖", ((200, 150), (400, 280), (0, 0), 500))
    m.add_line((-40, 0), (-10, 0))
    m.add_arc((-10, 30), 30, 270, 300)
    note(m, "IP1 偏角 30°", (-5, -8), (-1.96, 0))
    return d


def one_floor():
    """門窗表寫了一樓、二樓、合計，這個檔只有一樓平面圖。"""
    d, m, p = plan("A-01 一樓平面圖", ((120, 200), (200, 150), (5, 5), 100))
    for i, c in enumerate(["D1", "D2", "D2", "W1", "W1", "W1", "W2"]):
        text(m, c, (i, 5))
    X = (260, 290, 320, 350, 380)
    for x, s in zip(X, ("編號", "型式", "一樓", "二樓", "合計")):
        text(p, s, (x, 260), 3)
    for j, r in enumerate([("D1", 1, 0), ("D2", 2, 3), ("W1", 3, 4), ("W2", 1, 2), ("W3", 0, 2)]):
        for x, s in zip(X, (r[0], "推開", r[1], r[2], r[1] + r[2])):
            text(p, str(s), (x, 252 - 8 * j), 3)
    return d


def two_plans(lost=False):
    """陰井表列了七個，兩個畫在另一張平面圖上。lost：有一個兩張都沒標。"""
    d, m, p = plan("D-01 平面圖一", ((120, 150), (200, 200), (10, 0), 200))
    q = d.layouts.new("D-02 平面圖二")
    q.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    q.add_viewport(center=(200, 150), size=(300, 200), view_center_point=(110, 0), view_height=40)
    for i in range(1, 8):
        if not (lost and i == 3):
            text(m, f"陰井 A{i}", (i * 2, 0) if i < 6 else (100 + i * 2, 0))
    for x, s in ((260, "編號"), (300, "頂高"), (340, "底高")):
        text(p, s, (x, 260), 3)
    for i in range(1, 8):
        for x, s in ((260, f"A{i}"), (300, f"{24 - i * 0.1:.2f}"), (340, f"{23 - i * 0.1:.2f}")):
            text(p, s, (x, 260 - 8 * i), 3)
    return d


def same_rooms():
    """面積表有兩間「臥室」，不知道是哪一間，不能亂比。"""
    d, m, p = plan("A-02 二樓平面圖", ((120, 200), (200, 150), (10, 5), 100))
    for i, (s, a) in enumerate(
        [("主臥室", "18.2"), ("臥室", "12.1"), ("臥室", "10.4"), ("浴室", "4.5"), ("書房", "8.8")]
    ):
        text(m, s, (i * 4, 5), 0.3)
        text(m, f"{a} m²", (i * 4, 4.5), 0.25)
    for x, s in ((260, "空間"), (320, "淨面積 m²")):
        text(p, s, (x, 260), 3)
    for j, (s, a) in enumerate([("主臥室", 18.21), ("臥室", 10.4), ("臥室", 12.1), ("浴室", 4.5), ("書房", 8.8)]):
        text(p, s, (260, 252 - 8 * j), 3)
        text(p, f"{a:.2f}", (320, 252 - 8 * j), 3)
    return d


def zero():
    """整張圖都畫在圖層 0，或本來就有一堆在圖層 0，那是習慣，不是手滑。"""
    d, m, _ = plan("D-01 平面圖", ((200, 150), (400, 280), (50, 30), 500))
    for i in range(120):
        m.add_line((i, 0), (i, 5), dxfattribs={"layer": "0" if i % 3 else "WALL"})
    return d


def other_ground():
    """地面線是用別的測點畫的，跟資料表本來就差一點，不能說表錯。"""
    d, m, _ = plan("D-02 縱斷面圖", ((200, 150), (400, 280), (50, 15), 300))
    st, z = range(0, 101, 20), (12.31, 12.05, 11.92, 11.74, 11.48, 11.30)
    m.add_lwpolyline([(x * 1.0, v * 2 + (0.3 if i % 2 else -0.25)) for i, (x, v) in enumerate(zip(st, z))])
    text(m, "樁號", (-12, 0))
    text(m, "地面高", (-12, -2))
    for x, v in zip(st, z):
        text(m, f"0+{x:03d}", (x, 0))
        text(m, f"{v:.2f}", (x, -2))
    return d


def shifted():
    """圖平移過，方格寫的是大地坐標，每一個都跟自己的位置不一樣。"""
    d, m, _ = plan("D-01 平面圖", ((200, 150), (400, 280), (50, 30), 500))
    for i in range(6):
        text(m, f"E {251300 + i * 20}", (i * 20, 0))
        text(m, f"N {2751800 + i * 10}", (0, i * 10 + 3))
    return d


def benchmark():
    """水準點、河床比其他的標高低很多，本來就是這樣。"""
    d, m, _ = plan("D-01 平面圖", ((200, 150), (400, 280), (50, 30), 500))
    for i, v in enumerate((12.15, 12.20, 12.31, 12.37, 12.44, 12.50, 12.58, 12.62, 10.30)):
        text(m, f"EL.{v:.2f}", (i * 8, 5))
    return d


def two_storeys():
    """門牌 B101～B110、B201～B210 是兩層樓，不是跳號。"""
    d, m, _ = plan("A-01 平面圖", ((200, 150), (400, 280), (50, 30), 500))
    for i in range(1, 11):
        text(m, f"B1{i:02d}", (i * 8, 5))
        text(m, f"B2{i:02d}", (i * 8, 25))
    return d


def exploded(wrong=None):
    """炸開的尺寸，旁邊還有版厚、門寬這種不是在量那條線的字。wrong：一個尺寸打反。"""
    d, m, _ = plan("A-01 平面圖", ((200, 150), (400, 280), (9, 5), 50))
    x = 0
    for i, w in enumerate((3.35, 2.75, 1.2, 4.1, 3.35, 0.9, 2.05)):
        m.add_line((x, 0), (x + w, 0))
        t = wrong if wrong and i == 3 else f"{w * 100:.0f}"
        text(m, t, (x + w / 2 - 0.75 * 0.2 * len(t) / 2, 0.1), 0.2)
        x += w
    m.add_line((0, 3), (6, 3))
    text(m, "15", (2.9, 3.1), 0.2)
    return d


def odd_row():
    """表格有一列是另外指定的，兩列以上不合就是規則不對，不要說。"""
    d, m, p = plan("D-01 平面圖", ((120, 200), (200, 150), (10, 5), 100))
    R = [
        (24.1, 23.5, 0.6),
        (23.9, 23.2, 0.7),
        (23.6, 22.8, 0.9),
        (23.4, 22.6, 0.8),
        (23.2, 22.1, 1.0),
        (23.0, 21.8, 1.5),
    ]
    for x, s in zip((240, 280, 320, 360), ("井號", "頂高", "底高", "深")):
        text(p, s, (x, 260), 3)
    for j, r in enumerate(R):
        text(p, f"第{j + 1}井", (240, 252 - 8 * j), 3)
        for x, v in zip((280, 320, 360), r):
            text(p, f"{v:.2f}", (x, 252 - 8 * j), 3)
    return d


RIGHT = [
    (f.__doc__.strip().splitlines()[0][:36], f)
    for f in (
        two_roads,
        zoomed,
        hairpin,
        curved,
        beam,
        scales,
        curve_ip,
        one_floor,
        two_plans,
        same_rooms,
        zero,
        other_ground,
        shifted,
        benchmark,
        two_storeys,
        exploded,
        odd_row,
    )
]


def quiet(i):
    name, f = RIGHT[i]
    p = T / f"r{i}.dxf"
    f().saveas(p)
    S, c, L = n.Sheet(p), n.Tally(), []
    for g in slips.ALL:
        L += g(S, [], c) or ()
    return not (L or c.odd), "不吭聲：" + name, [*L, *c.odd][:2]


def sample(f):
    S, c, L = n.Sheet(R / f), n.Tally(), []
    for g in slips.ALL:
        L += g(S, [], c) or ()
    return not (L or c.odd), "範例圖不吭聲：" + f.split("/output")[0], [*L, *c.odd][:3] or dict(c)


def broken(_):
    """有一項當掉：其他的照算，當掉的那一項要說沒查，不能裝作過了。"""

    def boom(S, T, count):
        """故意當掉的。"""
        yield "當掉之前查到的"
        raise RuntimeError("壞了")

    keep = slips.ALL
    slips.ALL = (boom, *keep)
    try:
        bad, c = n.check(T / "w0.dxf") if (T / "w0.dxf").exists() else n.check(R / CHANNEL)
    finally:
        slips.ALL = keep
    ok = "當掉之前查到的" in bad and any("等於沒查" in b and "故意當掉的" in b for b in bad) and c["樁號的位置"] > 5
    return ok, "一項當掉，其他的照查，當掉的說沒查", bad[:3]


ALSO = [
    ("彎的管寫錯，照樣報", lambda: curved(True), r"L="),
    ("兩張平面都沒標的井，照樣報", lambda: two_plans(True), r"沒有標 A3"),
    ("炸開的尺寸打反", lambda: exploded("140"), r"寫 140，旁邊那條線量起來是 410"),
    ("編號跳出去、中間缺一個", lambda: coded(), r"編號 B171 跳出去了.*缺的是 B117"),
    ("INV 離群", lambda: inverts(), r"寫 368\.2.*638\.2 打反"),
    ("直的路線，里程打得太大", lambda: straight(), r"0\+400.*在 0\+020 和 0\+060 旁邊"),
]


def coded():
    d, m, _ = plan("E-01 PLAN", ((200, 150), (400, 280), (80, 30), 500))
    for i in range(1, 21):
        text(m, "B171" if i == 17 else f"B1{i:02d}", (i * 8, 5))
    return d


def inverts():
    d, m, _ = plan("C-01 PLAN", ((200, 150), (400, 280), (80, 30), 500))
    for i, v in enumerate((640.1, 639.6, 639.0, 368.2, 637.9, 637.3, 636.8, 636.4, 635.9)):
        text(m, f"INV {v}", (i * 12, 5))
    return d


def straight():
    d, m, _ = plan("C-01 PLAN", ((200, 150), (400, 280), (80, 30), 500))
    for i in range(0, 161, 20):
        text(m, "0+400" if i == 40 else f"0+{i:03d}", (i, 5))
    return d


def also(k):
    """放寬過的地方，真的錯還是要抓得到；不是範例圖的圖，也要抓得到。"""
    name, f, want = ALSO[k]
    p = T / f"a{k}.dxf"
    f().saveas(p)
    S, c, L = n.Sheet(p), n.Tally(), []
    for g in slips.ALL:
        L += g(S, [], c) or ()
    return any(re.search(want, x) for x in L), name, L[:2]


def once(_):
    """同一個物件的錯只講一次，兩條規則說的都留著；不同物件的不可以併。"""
    a = "長度寫 53.80，旁邊那一段畫的是 58.30（D-01 平面圖，物件 #A76）"
    b = "標的位置差了 0.30 m（D-01 平面圖，物件 #A76）"
    c = "同一段寫了兩種：L=53.80（D-01，物件 #A76）、L=58.30（D-02，物件 #A7C），兩個數字前後顛倒"
    d = "長度寫 12.00，旁邊那一段畫的是 21.00（D-01 平面圖，物件 #A80）"
    e = "同一段寫了兩種：L=8.52（D-01，物件 #B1）、L=8.25（D-02，物件 #B2），兩個數字前後顛倒"
    want = [f"{a.split('（')[0]}；{b}", d, e, "沒有物件的照舊"]
    got = n.once([a, b, c, d, e, "沒有物件的照舊", "沒有物件的照舊"])
    return got == want, "同一個物件的錯併成一條，不同物件的不併", got


def job(j):
    return globals()[j[0]](j[1])


if __name__ == "__main__":
    J = [("case", i) for i in range(len(WRONG))] + [("quiet", i) for i in range(len(RIGHT))]
    J += [("sample", str(p.relative_to(R).as_posix())) for p in sorted(R.glob("cases/*/*/output.dxf"))]
    J += [*(("also", k) for k in range(len(ALSO))), ("broken", 0), ("once", 0)]
    got = list(spread(job, J))
    for ok, name, show in got:
        print("OK " if ok else "錯 ", name, "｜", show)
    good = sum(bool(g[0]) for g in got)
    print(f"{good}/{len(got)}")
    sys.exit(good != len(got))
