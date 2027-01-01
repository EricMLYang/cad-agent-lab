"""房間寫的長寬跟四面牆比（tools/rooms.py）：牆是一條一條線畫的，有門有窗有衣櫃有磁磚，
寫對的要認得出來，寫錯的要量得出畫的是多少；整面打通、寫的不是房間，一句都不能說。"""

import math, re, sys, tempfile, ezdxf
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import number_check as nc, rooms, slips

T = Path(tempfile.mkdtemp())
OUT, IN = 0.2, 0.12  # 外牆、隔間多厚
W, H = [3.6, 2.85, 4.4], [3.3, 4.25]  # 三間寬、兩間深，牆內到牆內
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def ft(v):
    i = round(v / 0.0254)
    return f"{i // 12}'-{i % 12}\""


def house(unit=6, turn=0, mid=False, how="{:.2f}×{:.2f} m", wide=W, deep=H, wrote=None, gone=(), more=()):
    """兩排三間的平面圖。wrote：{第幾間: (寫的長, 寬)}，沒說的照畫的寫；mid：寫牆心到牆心；gone：哪幾道隔間整個打通；more：[(字, x, y)]。
    隔間各有一扇門，外牆各有一扇等距四條線的窗；第 0 間有衣櫃，第 1 間有層架，第 2 間鋪磁磚，隔間中間有軸線。"""
    k = {6: 1, 5: 100, 4: 1000, 1: 1 / 0.0254}[unit]
    d = ezdxf.new("R2018", setup=True, units=unit)
    m, a = d.modelspace(), math.radians(turn)
    at = lambda x, y: ((x * math.cos(a) - y * math.sin(a)) * k, (x * math.sin(a) + y * math.cos(a)) * k)
    line = lambda x0, y0, x1, y1, **q: m.add_line(at(x0, y0), at(x1, y1), dxfattribs=q)
    X, Y = [], []
    for L, S in ((wide, X), (deep, Y)):
        p = OUT
        for w in L:
            S.append((p, p + w))
            p += w + IN
    far = X[-1][1] + OUT, Y[-1][1] + OUT

    def side(flat, u, lo, hi, out, inner, open_):
        """一道牆的一面。flat 是橫的；外牆中間是窗，隔間靠頭是門。"""
        put = lambda u0, s, u1, e: line(*((s, u0, e, u1) if flat else (u0, s, u1, e)))
        if open_:
            return
        g = (lo + 0.1, lo + 1.0) if inner else ((lo + hi) / 2 - 0.6, (lo + hi) / 2 + 0.6)
        put(u, lo, u, g[0])
        put(u, g[1], u, hi)
        t = (IN if inner else OUT) * out
        for v in g:
            put(u, v, u + t, v)
        for f in () if inner else (0, 1 / 3, 2 / 3, 1):
            put(u + t * f, g[0], u + t * f, g[1])

    n, tags = len(wide), {}
    for j, (y0, y1) in enumerate(Y):
        for i, (x0, x1) in enumerate(X):
            q = j * n + i
            side(False, x0, y0, y1, -1, i > 0, (q - 1, q) in gone)
            side(False, x1, y0, y1, 1, i < n - 1, (q, q + 1) in gone)
            side(True, y0, x0, x1, -1, j > 0, (q - n, q) in gone)
            side(True, y1, x0, x1, 1, j < len(Y) - 1, (q, q + n) in gone)
            w, h = x1 - x0, y1 - y0
            if mid:
                w += ((IN if i else OUT) + (IN if i < n - 1 else OUT)) / 2
                h += ((IN if j else OUT) + (IN if j < len(Y) - 1 else OUT)) / 2
            w, h = (wrote or {}).get(q, (w, h))
            if w:
                e = m.add_mtext(
                    f"房間 {'甲乙丙丁戊己'[q]}\n" + how.format(w, h),
                    dxfattribs={"char_height": 0.15 * k, "rotation": turn, "attachment_point": 5},
                )
                e.dxf.insert = at((x0 + x1) / 2 + 0.3, (y0 + y1) / 2)
                tags[q] = e.dxf.handle
    m.add_lwpolyline([at(0, 0), at(far[0], 0), at(*far), at(0, far[1])], close=True)
    (x0, x1), (y0, y1) = X[0], Y[0]
    line(x0, y1 - 0.6, x1, y1 - 0.6)  # 衣櫃，中間一條吊桿
    line(x0, y1 - 0.3, x1, y1 - 0.3)
    if n > 1:
        line(X[1][0], y0 + 0.35, X[1][1], y0 + 0.35)  # 層架
        for i in range(n - 1):
            line(X[i][1] + IN / 2, -1, X[i][1] + IN / 2, far[1] + 1, linetype="CENTER")
    if n > 2:
        for i in range(1, int((X[2][1] - X[2][0]) / 0.3) + 1):
            line(X[2][0] + 0.3 * i, y0, X[2][0] + 0.3 * i, y1)
        for i in range(1, int((y1 - y0) / 0.3) + 1):
            line(X[2][0], y0 + 0.3 * i, X[2][1], y0 + 0.3 * i)
    for s, x, y in more:
        m.add_text(s, height=0.12 * k, rotation=turn).set_placement(at(x, y))
    return d, tags


def look(d):
    """回傳 (對過的物件, 說了什麼)。"""
    p = T / "圖.dxf"
    d.saveas(p)
    S, c = nc.Sheet(p), nc.Tally()
    bad = [*slips.frames(S, [], c)]
    [*(rooms.rooms(S, [], c) or ())]
    return {h for h, k in c.got.items() if "房間長寬" in k}, [*bad, *c.odd]


# ---- 寫對的 ----
for name, k in {
    "公尺": {},
    "公分，只寫數字": {"unit": 5, "how": "{0:.0f}×{1:.0f}", "wrote": {i: (W[i % 3] * 100, H[i // 3] * 100) for i in range(6)}},
    "公釐": {"unit": 4, "how": "{0:.0f} x {1:.0f} mm", "wrote": {i: (W[i % 3] * 1000, H[i // 3] * 1000) for i in range(6)}},
    "長寬倒過來寫": {"wrote": {i: (H[i // 3], W[i % 3]) for i in range(6)}},
    "房子轉了 17.3 度": {"turn": 17.3},
    "寫牆心到牆心": {"mid": True},
}.items():  # fmt: skip
    d, tag = house(**k)
    got, said = look(d)
    say(got == {*tag.values()} and not said, f"寫對的，六間都認得，不說話：{name}", (len(got), said))
F = [3.3528, 2.7432, 4.2672], [3.2004, 4.1148]  # 11'、9'、14'；10'-6"、13'-6"
for name, q in {"10'-6\"": "'\"", "10’-6”": "’”", "10′-6″": "′″"}.items():
    d, tag = house(1, wide=F[0], deep=F[1], how="{} x {}", wrote={i: tuple(ft(v).translate(str.maketrans("'\"", q)) for v in (F[0][i % 3], F[1][i // 3])) for i in range(6)})  # fmt: skip
    got, said = look(d)
    say(got == {*tag.values()} and not said, f"英呎英吋：{name}", (len(got), said))

B = lambda w, h, f: (f"{w:.2f}X{h:.2f}", f)  # 公尺一行、英呎一行
two = {i: B(W[i % 3], H[i // 3], f"{ft(W[i % 3] + 0.06)}X{ft(H[i // 3] - 0.09)}") for i in range(6)}
d, tag = house(how="{}\n({})", wrote=two)
got, said = look(d)
say(got == {*tag.values()} and not said, "公尺、英呎各寫一行，英呎是隨手換算的：公尺對就算對", (len(got), said))

# ---- 寫錯的 ----
d, tag = house(how="{}\n({})", wrote={**two, 4: B(2.85, 3.95, "9'-4\"X12'-11\"")})
got, said = look(d)
say(len(said) == 1 and said[0].startswith("「房間 戊」寫 2.85X3.95，跟畫的對不上：牆內到牆內是 2.85×4.25 m") and len(got) == 5, "兩種單位都寫錯：說接近的那一個，名字不帶著數字", said)  # fmt: skip
d, tag = house(wrote={4: (2.85, 3.95)})
got, said = look(d)
say(
    len(said) == 1
    and re.search(r"^「房間 戊」寫 2\.85×3\.95 m，跟畫的對不上：牆內到牆內是 2\.85×4\.25 m", said[0])
    and f"#{tag[4]}）" in said[0]
    and "另外 5 間對得上" in said[0]
    and got == {*tag.values()} - {tag[4]},
    "一間寫錯：說畫的是多少、是哪一個字，其他五間照樣對得上",
    said,
)
for q, name in ((0, "有衣櫃"), (1, "有層架"), (2, "鋪磁磚")):
    d, tag = house(wrote={q: (W[q], H[0] - 0.25)})
    got, said = look(d)
    want = f"內是 {W[q]:.2f}×{H[0]:.2f} m"
    say(len(said) == 1 and want in said[0], f"{name}的那一間寫錯，量的是牆，不是傢俱", said)
d, tag = house(wrote={0: (3.9, 3.3), 1: (2.55, 3.3), 3: (3.9, 4.25), 4: (2.55, 4.25)})
got, said = look(d)
say(len(said) == 4 and all(f"#{tag[q]}）" in " ".join(said) for q in (0, 1, 3, 4)), "牆移過、兩邊的字都沒改：每一間都說", said)  # fmt: skip
d, tag = house(turn=17.3, unit=4, wrote={5: (4.4, 3.8)})
got, said = look(d)
say(len(said) == 1 and "內是 4.40×4.25 m" in said[0], "轉過角度、單位是公釐，一樣量得出來", said)
d, tag = house(wide=[6.0], deep=[12.0], wrote={0: (6.0, 11.0)}, how="淨 {:.1f}×{:.1f} m")
got, said = look(d)
say(len(said) == 1 and "內是 6.00×12.00 m" in said[0], "只有一間，一邊對得上、另一邊差一公尺，也說", said)

# ---- 不能說的 ----
for name, k in {
    "差 5 公分，量法不同就差這麼多": {"wrote": {4: (2.85, 4.2)}},
    "整面打通的兩間，各寫各的": {"gone": {(3, 4)}},
    "打通以後，旁邊剛好有磁磚": {"gone": {(1, 2)}},
    "整張都寫得差很多，是意思不一樣": {"wrote": {i: (W[i % 3] * 0.9, H[i // 3] * 0.88) for i in range(6)}},
    "只有一間，兩邊都對不上": {"wide": [6.0], "deep": [12.0], "wrote": {0: (5.4, 11.0)}},
    "一間寫了兩個長寬": {"wrote": {4: (2.85, 3.95)}, "more": [("2.60×4.00 m", 5.0, 4.4)]},
    "梁、門、車位的大小": {
        "wrote": {4: (0, 0)},
        "more": [("G1 梁 2.8×4.0 m", 4.4, 5.0), ("門 2.6×4.0", 4.4, 5.6), ("車位 2.5×4.0 m", 4.4, 6.2)],
    },  # fmt: skip
}.items():
    d, tag = house(**k)
    got, said = look(d)
    say(not said, f"不說話：{name}", said)


def corner(cut, how, turn=0):
    """一間 4.00×3.50 m、牆不是方的：cut 是 {哪一角: (多寬, 多深)}，正的是牆往裡凸，負的深是往外凹。旁邊有一間寫對的 3.00×3.50 可以比。"""
    d = ezdxf.new("R2018", setup=True, units=6)
    m, a = d.modelspace(), math.radians(turn)
    at = lambda x, y: (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a))
    w, h, t = 4.0, 3.5, 0.2
    p = [(0, 0)] if 0 not in cut else [(0, cut[0][1]), (cut[0][0], cut[0][1]), (cut[0][0], 0)]
    p += [(w, 0)] if 1 not in cut else [(w - cut[1][0], 0), (w - cut[1][0], cut[1][1]), (w, cut[1][1])]
    p += [(w, h)] if 2 not in cut else [(w, h - cut[2][1]), (w - cut[2][0], h - cut[2][1]), (w - cut[2][0], h)]
    p += [(0, h)]
    for q in (p, [(6, 0), (9, 0), (9, h), (6, h)]):  # 這一間，和隔壁寫對的那一間
        for (x0, y0), (x1, y1) in zip(q, q[1:] + q[:1]):
            n = math.hypot(x1 - x0, y1 - y0)
            u, v = (y1 - y0) / n * t, -(x1 - x0) / n * t  # 牆的外面，往外 20 公分
            m.add_line(at(x0, y0), at(x1, y1))
            m.add_line(at(x0 + u, y0 + v), at(x1 + u, y1 + v))
    tag = []
    for s, x, y in ((f"主臥\n{how}", 2, 1.7), ("次臥\n3.00×3.50 m", 7.5, 1.7)):
        e = m.add_mtext(s, dxfattribs={"char_height": 0.15, "rotation": turn, "attachment_point": 5})
        e.dxf.insert = at(x, y)
        tag.append(e.dxf.handle)
    return d, tag


for name, cut, how in (
    ("牆往裡凸，寫的是窄的那一段", {1: (0.3, 1.0)}, "3.70×3.50 m"),
    ("牆往裡凸，寫的是寬的那一段", {1: (0.3, 2.6)}, "4.00×3.50 m"),
    ("牆往裡凸，寫的是短的那一段", {1: (1.1, 0.25)}, "4.00×3.25 m"),
    ("門口往外凹一塊，寫的有算進去", {0: (1.1, -0.6)}, "4.00×4.10 m"),
    ("兩個角都有轉折，寫的是兩邊都窄的", {1: (0.3, 1.0), 2: (0.9, 0.3)}, "3.70×3.20 m"),
):
    for turn in (0, 90, 17.3):
        d, tag = corner(cut, how, turn)
        got, said = look(d)
        say(not said and tag[1] in got, f"不說話：{name}（轉 {turn} 度）", said)
d, tag = corner({1: (0.3, 1.0)}, "3.50×3.50 m")
got, said = look(d)
say(len(said) == 1 and f"#{tag[0]}）" in said[0] and "內是 4.00×3.50 m" in said[0], "牆有轉折，哪一段都不是寫的那樣：照說", said)  # fmt: skip

d, tag = house()
for e in d.modelspace().query("LINE"):
    e.dxf.linetype = "DASHED"
got, said = look(d)
say(not got and not said, "全部是虛線的不是牆，不能說對過了", (got, said))

print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
