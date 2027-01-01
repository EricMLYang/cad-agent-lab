"""放水：照圖上寫的數字，讓水從最上游流到出口，看它會怎樣。圖對不對，水會說。

    python cad.py pour 圖.dxf                                  六種情況各算一次：沒下雨、設計流量、池子滿、孔口塞住、外水位升高、雨停
    python cad.py pour 圖.dxf --try 孔口直徑=0.10 池底=21.23      改了會怎樣。只算，不動圖

**只用圖上寫的數字**，圖上沒有的不補，會說缺哪一個；審圖頁和 check 也用這一支。
圖上怎麼寫，照領域包 pack.toml 的 [pour] 認：照圖上的樣子寫一次，大括號裡是名字，例如 "孔口 φ{孔口直徑} 孔底 EL.{孔口底}"。只有一個案子這樣寫的，放 case.toml 的 [pour]。
算法：溝和管是穩定流，曼寧公式加能量方程一段一段推，急流變緩流的地方用動量找水躍；孔口 C·A·√(2gh)，堰 C·L·H^1.5。沒有算的：結構、抗浮、地表漫流、沖刷。"""

import argparse, json, math, re, sys
from bisect import bisect_left, bisect_right
from collections import Counter, OrderedDict
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from han import trad

G = 9.81
MM = {"mm": 0.001, "公釐": 0.001, "cm": 0.01, "公分": 0.01, "m": 1, "公尺": 1}


# ---------------- 水理 ----------------
class Rect:
    def __init__(s, b):
        s.b, s.full = b, None

    def __call__(s, y):  # 面積、濕周、水面寬、面積×形心深
        return s.b * y, s.b + 2 * y, s.b, s.b * y * y / 2


class Pipe:
    """圓管。滿了以後當成上面開一條很窄的縫，水位就是壓力水頭，明渠和滿管用同一套算。"""

    def __init__(s, d):
        s.d = s.full = d
        s.slot = 0.002 * d

    def __call__(s, y):
        d = s.d
        if y >= d:
            A = math.pi * d * d / 4
            return A + s.slot * (y - d), math.pi * d, s.slot, A * (y - d / 2)
        t = 2 * math.acos(max(-1, min(1, 1 - 2 * y / d)))
        h = t / 2
        return (
            d * d / 8 * (t - math.sin(t)),
            max(d * h, 1e-9),
            max(d * math.sin(h), s.slot),
            d**3 / 24 * (3 * math.sin(h) - math.sin(h) ** 3 - 3 * h * math.cos(h)),
        )


def root(f, a, b, n=48):
    """f 從負變正的那個點。"""
    for _ in range(n):
        m = (a + b) / 2
        a, b = (m, b) if f(m) < 0 else (a, m)
        if b - a < 2e-6:
            break
    return (a + b) / 2


def slope(Q, sec, n, y):
    A, P, *_ = sec(y)
    return (Q * n / (A * (A / P) ** (2 / 3))) ** 2


def normal(Q, i, sec, n):
    """正常水深。逆坡沒有正常水深，滿管也裝不下的都回傳 None。"""
    if i <= 1e-9:
        return None
    top = 0.94 * sec.full if sec.full else 60 * sec.b
    return root(lambda y: i - slope(Q, sec, n, y), 1e-5, top) if slope(Q, sec, n, top) < i else None


def critical(Q, sec):
    return root(lambda y: (lambda a: G * a[0] ** 3 - Q * Q * a[2])(sec(y)), 1e-5, sec.full or 60 * sec.b)


def head(Q, sec, y):
    return (Q / sec(y)[0]) ** 2 / (2 * G)


def march(X, Q, sec, n, down=None, start=None):
    """X 是由上往下的 [(距離, 底高)]，同一個距離出現兩次就是跌水。down 是下游水位。回傳每一點的水深。"""
    yc = critical(Q, sec)
    E = lambda y: y + head(Q, sec, y)
    big = (sec.full or 0) + 60 * yc + 5
    sub = [0] * len(X)
    sub[-1] = max((down if down is not None else -1e9) - X[-1][1], yc)
    for k in range(len(X) - 2, -1, -1):  # 緩流：下游管上游
        (s0, z0), (s1, z1), y1 = X[k], X[k + 1], sub[k + 1]
        dx, f1 = s1 - s0, slope(Q, sec, n, y1)
        g = lambda y: E(y) + z0 - (f1 + slope(Q, sec, n, y)) / 2 * dx - E(y1) - z1
        if dx < 1e-9:  # 跌水：下游水位淹不到上游的臨界水深，就是自由跌落
            sub[k] = max(yc, z1 + y1 - z0)
        else:
            sub[k] = yc if g(yc) >= 0 else root(g, yc, big)
    sup = [None] * len(X)
    sup[0] = min(start or yc, yc)
    for k in range(1, len(X)):  # 急流：上游管下游
        (s0, z0), (s1, z1), y0 = X[k - 1], X[k], sup[k - 1]
        dx = s1 - s0
        if y0 is None:
            i = (z0 - z1) / dx if dx > 1e-9 else 0
            yn = normal(Q, i, sec, n)
            if yn and yn < yc:
                y0 = yc
            else:
                continue
        f0 = slope(Q, sec, n, y0)
        g = lambda y: -(E(y) + z1 + (f0 + slope(Q, sec, n, y)) / 2 * dx - E(y0) - z0)
        if g(yc) < 0:  # 能量不夠再維持急流
            continue
        sup[k] = root(g, 1e-4, yc)
    M = lambda y: (lambda a: Q * Q / (G * a[0]) + a[3])(sec(y))
    return [u if u is not None and u < yc * 0.999 and M(u) > M(b) else b for u, b in zip(sup, sub)]


def circle(d, y):
    """圓孔濕掉的面積。"""
    return Pipe(d)(y)[0] if 0 < y < d else math.pi * d * d / 4 if y >= d else 0


# ---------------- 圖上的字 → 數字 ----------------
SEP = r"[\s,、。:;=()/]*"
NUM = r"(?:[\d.,x×*+\-()\s]*=\s*)?(-?\d+(?:\.\d+)?)\s*(mm|cms|cm|m3|m2|m|公釐|公分|公尺|%|公頃|ha)?(?![\d.])"


def norm(s):
    from index import norm

    return norm(s).replace(" ", "")


SIGN = {  # 符號和單位的各種寫法
    "φ": r"φ|d(?=[=:\d])|直徑|管徑|孔徑|內徑",
    "cms": r"cms|m3/s|立方公尺/秒|秒立方公尺",
    "m3": r"m3|立方公尺|立方米",
    "m2": r"m2|平方公尺|平方米",
    "i=": r"[is]=|坡度=?",
    "×": r"×|x|\*",
}
LEVEL = r"高?((?:(?:[eiw]\.?l\.?|inv\.?|標高|高程|=)[\s:;=()/]*)*)\+?"  # EL.22.60、標高 22.60、I.L.=22.60、EL=+22.60


HIGH = (-100, 4000)  # 高程，公尺
SANE = {  # 各種數字的合理範圍，單位公尺、cms、m³、%。差太多的是認錯字，不收
    "粗糙係數 放流管粗糙係數": (0.005, 0.3),
    "孔口係數": (0.3, 1),
    "堰係數": (1, 2.5),
    "孔口直徑 放流管徑": (0.02, 6),
    "溝寬 放流溝寬 進池孔寬 進池孔高 堰長 洩水孔高 最小出水高": (0.01, 100),
    "放流管長 放流溝長 池長 池寬": (0.1, 5000),
    "放流管坡度": (0.001, 100),
    "洪峰 線流量 允許放流": (0.0001, 10000),
    "需要體積 寫的體積 有效面積": (0.1, 1e7),
    "基地面積": (30, 1e8),
}
COMMA = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?![\d,])")  # 2,520.48 的千分位
RATIO = re.compile(r"([is]=|坡度=?)(?:1/(\d+(?:\.\d+)?)|(0?\.\d+)(?!\d*%))")  # i=1/100、i=0.01 都換成 i=1%


def spell(w):
    """英文縮寫中間有沒有點都算：寫 HWL，也認得 H.W.L.。"""
    return re.sub(r"[a-z]{2,}", lambda m: "".join(c + r"\.?" for c in m[0]), re.escape(norm(w).replace(".", "")))


def words(same):
    """[pour.same] → {詞: 正規式}，長的先比。"""
    S = {norm(k): "|".join(spell(w) for w in sorted({k, *v}, key=len, reverse=True)) for k, v in same.items()} | SIGN
    return sorted(S.items(), key=lambda x: -len(x[0]))


def alt(x, S):
    """一個詞 → 正規式，有別種叫法的換成「其中一種」。"""
    out, i, plain = "", 0, ""
    while i < len(x):
        k, rx = next(((k, rx) for k, rx in S if x.startswith(k, i)), ("", ""))
        if k:
            out, plain, i = f"{out}{spell(plain)}(?:{rx})", "", i + len(k)
        else:
            plain, i = plain + x[i], i + 1
    return out + spell(plain)


def pattern(p, S=()):
    """「孔口 φ{孔口直徑} 孔底 EL.{孔口底}」→ 正規式，和每個名字是哪一種：高程、照寫的、跟後面共用單位、長度。空格是隨便幾個標點。S 是 words() 的別種叫法。"""
    P = re.split(r"\{([^}]+)\}", p)
    out, names = [], []
    for i, part in enumerate(P):
        if i % 2:
            part = "" if part == "?" else part
            after = norm(P[i + 1])
            kind = (
                "高程"
                if norm(P[i - 1]).endswith("el.")
                else "照寫"
                if re.match(r"cms|m3|m2|%", after) or norm(P[i - 1]).endswith(("c=", "n=", "係數"))
                else "共用"
                if after.startswith(("x", "×"))
                else "管徑"
                if norm(P[i - 1]).endswith("φ")
                else "長度"
            )
            names.append((part, kind))
            out.append(NUM)
            continue
        w = [norm(x) for x in part.split()]
        high = bool(w) and w[-1].endswith("el.")
        w = [q for x in [*w[:-1], w[-1][:-3]] if (q := alt(x, S))] if high else [alt(x, S) for x in w]
        if i + 1 < len(P):
            w = [*w, LEVEL if high else "()"]  # 每個數字前面都有一格：有沒有寫 EL.
        out.append((SEP if part[:1].isspace() else "") + SEP.join(w) + SEP)
    return re.compile("".join(out)), names


def size(v, unit, mate, kind):
    """寫的數字 → 公尺。φ300 沒寫單位是公釐，40×30 cm 的 40 用後面那個單位。"""
    x = float(v)
    if unit in ("公頃", "ha"):
        return x * 10000
    if kind in ("高程", "照寫") or unit in ("m3", "m2", "cms", "%"):
        return x
    u = unit or (mate if kind == "共用" else None)
    if u in MM:
        return x * MM[u]
    return x if "." in v or kind != "管徑" else x / 1000 if x >= 50 else x / 100 if x >= 5 else x


class Src:
    """一樣東西在圖上寫的每一處。"""

    __slots__ = ("v", "id", "x", "y", "space", "text", "soft", "raw")

    def __init__(s, v, r, text):
        s.v, s.id, s.x, s.y, s.space, s.text = v, r["handle"], r["x"], r["y"], r["space"], text
        s.raw = ""


class At(str):
    """物件編號，再帶著是哪一樣東西、那個數字在圖上怎麼寫。審圖頁剪圖要靠它找到是哪一行。"""

    def __new__(cls, h, key="", raw=""):
        q = super().__new__(cls, h)
        q.key, q.raw = key, raw
        return q


def mix(src):
    """每一樣東西先拿一處，再拿第二處：前面幾個就看得到算式用的每一個數字。"""
    G = OrderedDict()
    for h in src:
        if h and h not in (L := G.setdefault(getattr(h, "key", ""), [])):
            L.append(h)
    return [L[i] for i in range(max(map(len, G.values()), default=0)) for L in G.values() if i < len(L)]


class Water:
    """一套圖的水路。parts 是單一的數字，lines 是溝，每一個數字都記得寫在哪。"""

    def __init__(s, path, R=None, need=None):
        import read

        s.path = Path(path)
        s.R = R = R or read.Reader(path, quiet=True)
        s.how = R.D.pour
        s.T = [
            r
            for r in R.rows(
                "text is not null and vis = 1 and ref is null and kind in ('TEXT','MTEXT','MULTILEADER','ATTRIB','LEADER')"
            )
            if r["x0"] is not None
        ]
        s.hit = set()  # 認得出來的字
        s.foot = R.m["unit"] if R.m["unit"] in ("英呎", "英吋") else ""  # 算式和規定都是公制，拿呎當公尺算會差三倍
        s.parts, s.recs = s.scan([] if s.foot else [(norm(r["text"]), r) for r in s.T])
        s.need = need = None if s.foot else need
        s.lent = s.borrow(need)
        s.lines = []
        if not s.foot:
            s.read_tables()
        s.clash = [
            (k, C) for k, L in s.parts.items() if len(C := Counter(round(q.v, 4) for q in L)) > 1 and k in ONLY
        ]  # 同一樣東西寫了兩個數字
        s.lack = []
        s.sort_out()

    # ---- 引線、說明裡的 ----
    def scan(s, texts):
        """[(字, 物件)] → {名字: [寫在哪]}，和同一句裡一起寫的那幾個。"""
        S = words(s.how["same"])
        rules, parts, recs = [pattern(p, S) for p in s.how["read"]], OrderedDict(), []
        for t, r in texts:
            if not re.search(r"\d", t):
                continue
            got, rec = s.sentence(t, r, rules)
            if "(" in t:  # 「外水位(雨水下水道設計水位):EL.21.30」：括號拿掉再認一次，只補沒認出來的
                more, rec2 = s.sentence(re.sub(r"\([^()]*\)", "", t), r, rules)
                have = {k for k, _ in got}
                got += [(k, q) for k, q in more if k not in have]
                rec = rec or rec2
            [parts.setdefault(k, []).append(q) for k, q in got]
            recs += rec
        for k, L in parts.items():  # 沒寫 EL. 的，跟寫了 EL. 的不一樣就不算
            hard = {round(q.v, 4) for q in L if not q.soft}
            parts[k] = [q for q in L if not q.soft or not hard or round(q.v, 4) in hard]
        return parts, recs

    def sentence(s, t, r, rules):
        """一段字 → [(名字, 數字)]。同一個數字好幾種寫法都對得上的，用寫得最完整的那一種。"""
        best, recs = {}, []
        t = COMMA.sub(lambda m: m[0].replace(",", ""), t)
        t = RATIO.sub(lambda m: f"{m[1]}{100 / float(m[2]) if m[2] else 100 * float(m[3]):g}%", t)
        for rx, names in rules:
            for m in rx.finditer(t):
                s.hit.add(r["handle"])
                pre = re.split(r"[\d.,、。:;()]", t[max(0, m.start() - 12) : m.start()])[-1]
                if any(w in pre for k, _ in names for a in k.split("|") for w in s.how["not"].get(a, ())):
                    continue  # 「下水道最高水位」不是池子的
                U = [m[3 * i + 3] for i in range(len(names))]
                rec = {}
                for i, (k, kind) in enumerate(names):
                    n = m[3 * i + 2]
                    soft = kind == "高程" and not m[3 * i + 1]
                    if soft and (U[i] or not re.search(r"\.\d\d", n)):  # 「低於滿水位 0.24 m」不是高程
                        continue
                    q = Src(size(n, U[i], U[i + 1] if i + 1 < len(U) else None, kind), r, m[0])
                    lo, hi = next((v for w, v in SANE.items() if k.split("|")[0] in w.split()), HIGH)
                    if k and not lo <= q.v <= hi:  # 「N=2763121」是坐標，不是粗糙係數
                        continue
                    if k == "基地面積" and U[i] not in (None, "m2", "公頃", "ha"):  # 「基地面積×0.045=113.4 m³」是體積
                        continue
                    q.soft, q.raw = soft, n
                    rec |= {a: q for a in k.split("|") if a}
                    at = m.start(3 * i + 2)
                    if len(m[0]) > best.get(at, (0,))[0]:
                        best[at] = (len(m[0]), k, q)
                if len(rec) > 1:
                    recs.append(rec)
        return [(a, q) for _, k, q in best.values() for a in k.split("|") if a], recs

    def borrow(s, need):
        """圖上沒寫、需求文件有寫的，先借來用，會講出來。"""
        s.brief = ""
        if not need:
            return {}
        import number_check

        class Odd(Counter):
            odd = []

        B = [(w, t) for w, t, _ in number_check.briefs(need, Odd())]
        s.brief = "\n".join(t for _, t in B)
        T = [(norm(x), {"handle": w, "x": 0, "y": 0, "space": w}) for w, t in B for x in re.split(r"\n|。", t)]
        got, _ = s.scan(T)
        return {k: L[0] for k, L in got.items() if k not in s.parts}

    def get(s, k, default=None):
        """最多處寫的那個值；手動給的（--try、case.toml 的 [pour.set]）先用。"""
        if k in s.how["set"]:
            return float(s.how["set"][k])
        L = s.parts.get(k)
        return Counter(round(q.v, 5) for q in L).most_common(1)[0][0] if L else s.lent[k].v if k in s.lent else default

    def land(s):
        """基地面積：(m², 寫在哪, 怎麼來的)。圖上或需求有寫的先用；沒寫，就量地界圍起來多大。底圖的地籍線常常連鄰地也畫，圍起來不只一塊就不猜。"""
        if (v := s.get("基地面積")) is not None:
            return v, s.at("基地面積"), "" if "基地面積" in s.parts else "基地面積是需求寫的"
        L = [l for l, q in s.R.layers().items() if q["is"] == "地界"]
        P = [
            r
            for r in s.R.rows(
                "closed = 1 and area > 0 and space = 'Model' and vis = 1 and kind in ('LWPOLYLINE', 'POLYLINE')"
            )
            if r["layer"] in L
        ]
        own = [r for r in P if not r["ref"]]
        r = max(own, key=lambda r: r["area"]) if own else P[0] if len(P) == 1 else None
        return (
            (r["area"] * s.R.k**2, [At(s.R.tag(r).lstrip("#"), "地界")], "基地面積沒有寫，量地界圍起來的")
            if r
            else (None, [], "")
        )

    def odd(s, most=6):
        """有高程、孔徑、流量這種數字，但認不出是什麼的字：[(物件, 字)]。缺數字的時候列出來，看一眼就知道是哪一個的別種叫法。"""
        L, near = {}, "|".join(w for k, w in LIKE.items() if s.get(k) is None) or "池|孔|堰"
        for r in s.T:
            t = norm(r["text"])
            if (
                r["handle"] not in s.hit
                and len(t) <= 40
                and re.search(r"[a-z\u4e00-\u9fff]", t)
                and re.search(r"(?<![\d.])\d{1,4}\.\d\d(?!\d)|φ\d|d=\d|\d(?:cms|m3)", t)
            ):
                k = -len(re.findall(near, t))
                L.setdefault(re.sub(r"\d+", "9", t), (k, r["handle"], " ".join(r["text"].split())))
        return [(h, t) for k, h, t in sorted(L.values(), key=lambda q: q[0]) if k][:most]

    def usual(s, k):
        """圖上和需求都沒寫的，用領域包裡有出處的常用值。用了哪幾個會記下來。"""
        v = s.get(k)
        if v is None and (a := s.how["assume"].get(k)):
            v, s.guess[k] = a["v"], a
        return v

    def at(s, *K):
        """這幾樣東西寫在圖上的哪些物件，用現在採用的那個值的。"""
        out = []
        for k in K:
            v = s.get(k)
            out += [At(q.id, CALL.get(k, k), q.raw) for q in s.parts.get(k, []) if abs(q.v - v) < 1e-4]
        return mix(out)

    # ---- 縱斷面下面的資料列 ----
    def read_tables(s):
        lab = {norm(w): k for k, W in s.how["table"].items() for w in W}
        by = {}
        for r in s.T:
            by.setdefault(r["space"], []).append((r, norm(r["text"]), (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2))
        for space, T in by.items():
            L = []
            for r, t, x, y in T:
                k = lab.get(re.sub(r"(\(?m\)?|\(el\.?\)|el\.?|:)$", "", t)) or lab.get(t)
                if k and not (r["rot"] or 0):
                    L.append((k, r, x, y, r["h"] or r["y1"] - r["y0"]))
            groups = []
            for q in sorted(L, key=lambda q: -q[3]):  # 靠左對齊或置中對齊，上下一列接一列的，是同一張表
                g = next(
                    (
                        g
                        for g in groups
                        if min(abs(g[-1][1]["x0"] - q[1]["x0"]), abs(g[-1][2] - q[2])) < 2 * q[4]
                        and 0 < g[-1][3] - q[3] < 8 * q[4]
                    ),
                    None,
                )
                g.append(q) if g else groups.append([q])
            groups = [g for g in groups if any(q[0] == "溝底" for q in g) and len(g) > 1]
            own = [[] for _ in groups]
            at = []
            for i, g in enumerate(groups):
                p = min(a[3] - b[3] for a, b in zip(g, g[1:]))
                at.append((g[-1][3] - p, g[0][3] + p, g[0][1]["x1"], g[0][2], i))
            for q in T if at else []:  # 每個字歸左邊最近的那一張表；左邊沒有表的（標題寫在中間），歸右邊那一張
                L = [(q[2] < x1, abs(q[2] - x), i) for lo, hi, x1, x, i in at if lo < q[3] < hi]
                if L:
                    own[min(L)[2]].append(q)
            names = sorted(  # 像節點名稱的字，照左右排好
                (x, y, i, r)
                for i, (r, t, x, y) in enumerate(T if groups else [])
                if 0 < len(t) <= 8
                and re.fullmatch(r"[a-z]{1,3}-?\d{0,3}[a-z]?|[\u4e00-\u9fff]{1,5}[點口井溪坑池管]", t)
            )
            N = []
            for g, Q in zip(groups, own):
                if line := s.table(g, groups, names, Q):
                    N.append(line)
            for l in sorted(N, key=lambda l: l["nodes"][0]["s"]):  # 一條溝拆成兩段畫的，接起來
                a = l["nodes"][0]
                for k in s.lines:
                    z = k["nodes"][-1]
                    if (
                        k["space"] == l["space"]
                        and a["s"] > 0
                        and abs(z["s"] - a["s"]) < 0.01
                        and abs(z["bed2"] - a["bed"]) < 0.005
                    ):
                        k["nodes"] += l["nodes"][1:]
                        k["also"] = [*k.get("also", []), l["box"]]
                        break
                else:
                    s.lines.append(l)

    def table(s, g, groups, names, Q):
        pitch = min(a[3] - b[3] for a, b in zip(g, g[1:]))
        top, low = g[0][3], g[-1][3]
        cell = {}
        for r, t, x, y in Q:
            q = min(g, key=lambda q: abs(q[3] - y))
            if abs(q[3] - y) < pitch / 2:
                cell.setdefault(q[0], []).append((x, r, t))
        two = lambda t: [float(v) for v in re.findall(r"-?\d+\.\d+", t)][:2]
        mid = g[0][2]  # 標題左邊的，只收緊鄰的那一兩欄
        R = sorted(c[0] for c in cell.get("溝底", []) if c[0] > mid and two(c[2]))
        far_ = 1.6 * min((b - a for a, b in zip(R, R[1:])), default=0)
        cell = {k: [c for c in L if c[0] > mid - far_] for k, L in cell.items()}
        base = sorted((c for c in cell.get("溝底", []) if two(c[2])), key=lambda c: c[0])
        if len(base) < 2:
            return None
        X = [c[0] for c in base]
        near = 0.45 * min(b - a for a, b in zip(X, X[1:]))
        N = [{"x": c[0], "bed": two(c[2]), "src": {"溝底": c[1]["handle"]}} for c in base]

        wide = sorted(b - a for a, b in zip(X, X[1:]))[len(X) // 2 - 1 if len(X) > 2 else 0]

        def put(k, f):
            for x, r, t in cell.get(k, []):
                if (v := f(r["text"].strip() if k == "節點" else t)) is None:
                    continue
                a, b = sorted(N, key=lambda n: abs(n["x"] - x))[:2]
                pair = (a["x"] - x) * (b["x"] - x) < 0 and k not in a and k not in b
                if abs(a["x"] - x) > near and pair and (k == "樁號" or abs(a["x"] - b["x"]) < 0.7 * wide):
                    hit = a, b  # 跌水：上下游分兩欄，只寫一個數字的寫在中間
                else:
                    hit = (a,) if abs(a["x"] - x) <= near else ()
                for n in hit:
                    n[k] = v
                    n["src"][k] = r["handle"]

        for k in ("溝頂", "設計地面", "現況地面", "溝深", "井底", "左岸", "右岸", "現況溝底", "水位"):
            put(k, lambda t: two(t) or None)
        put("樁號", station)
        put("節點", lambda t: t if len(t) <= 8 else None)
        above = min(
            (
                o[-1][3]
                for o in groups
                if o is not g and o[-1][3] > top and abs(o[0][1]["x0"] - g[0][1]["x0"]) < 50 * pitch
            ),
            default=1e18,
        )
        for n in N:
            if "節點" not in n:
                w = max(near, 0.6 * pitch)
                C = [
                    (y, r["text"].strip())
                    for x, y, _, r in names[bisect_left(names, (n["x"] - w,)) : bisect_right(names, (n["x"] + w, 1e18))]
                    if top + pitch / 2 < y < above
                ]
                n["節點"] = min(C)[1] if C else None
        named_ = sum(bool(n.get("節點")) for n in N) > len(N) / 2
        for n in N:
            k, m = divmod(n.get("樁號") or 0, 1000)
            n["name"] = n.get("節點") if named_ and n.get("節點") else f"{int(k)}K+{m:03.0f}"
        if any(n.get("樁號") is None for n in N):
            return None
        for n in N:
            n["s"] = n.pop("樁號") if "樁號" in n else 0
            bed = n["bed"]
            n["bed"], n["bed2"] = bed[0], bed[-1]
            deep = n.get("溝深")
            for a, k in (
                ("top", "溝頂"),
                ("plan", "設計地面"),
                ("now", "現況地面"),
                ("sump", "井底"),
                ("left", "左岸"),
                ("right", "右岸"),
                ("old", "現況溝底"),
                ("wl", "水位"),
            ):
                if k in n:
                    v = n.pop(k)
                    n[a], n[a + "2"] = v[0], v[-1]
            if deep:
                n["top"], n["top2"] = round(n["bed"] + deep[0], 3), round(n["bed2"] + deep[-1], 3)
            elif "top" not in n and ("plan" in n or "now" in n):
                n["top"] = n["top2"] = n.get("plan", n.get("now"))
            n["src"] = {k: At(h, f"{n['name']} {k}") for k, h in n["src"].items()}
        N.sort(key=lambda n: (n["s"], n["x"]))
        for a, b in zip(N[::-1][1:], N[::-1]):
            if a["s"] == b["s"]:  # 兩欄合成一個跌水
                a |= {k: b[k] for k in ("bed2", "top2", "plan2", "now2", "wl2", "left2", "right2", "old2") if k in b}
                b["gone"] = True
        N = [n for n in N if "gone" not in n]
        box = [min(X) - pitch, low - pitch, max(X) + pitch, min(above, top + 60 * pitch)]
        return {
            "nodes": N,
            "box": box,
            "space": g[0][1]["space"],
            "label": g[0][1]["handle"],
            "name": s.title(g[0][1], box),
        }

    def title(s, r, box):
        """縱斷面的圖名：印在同一個視埠裡，或在它正下方。"""
        for name, v in s.R.views:
            X, Y = s.R.to_paper(v, (box[0] + box[2]) / 2, (box[1] + (r["y0"] or 0)) / 2)
            b = v["box"]
            if not (b[0] - 1 <= X <= b[2] + 1 and b[1] - 1 <= Y <= b[3] + 1):
                continue
            C = [
                (abs(q["y0"] - b[1]) if q["y0"] < b[1] else 0, q["text"])
                for q in s.T
                if q["space"] == name
                and "縱斷" in trad(q["text"])
                and len(q["text"]) < 40
                and b[1] - 15 <= q["y0"] <= b[3]
                and b[0] - 5 <= q["x0"] <= b[2] + 5
            ]
            if C:
                t = min(C)[1].replace("\n", "")
                m = re.search("(設計)?縱斷", trad(t))
                return t[: m.start()].strip(" -－")
        return ""

    # ---- 誰接誰 ----
    def sort_out(s):
        g, s.guess = s.get, {}
        s.C, s.Cw = s.usual("孔口係數") if g("孔口直徑") else None, s.usual("堰係數") if g("堰長") else None
        s.n = g("粗糙係數")
        s.pool = None
        if g("池底") is not None:
            area = g("有效面積") or (g("池長") * g("池寬") if g("池長") and g("池寬") else None)
            s.pool = {
                "bed": g("池底"),
                "silt": g("沉砂面"),
                "area": area,
                "full": g("滿水位") if g("滿水位") is not None else g("堰頂"),
                "crest": g("堰頂") if g("堰頂") is not None else g("滿水位"),
                "wide": g("堰長"),
                "roof": g("頂版底"),
                "wall": g("池頂"),
                "d": g("孔口直徑"),
                "sill": g("孔口底"),
                "need": g("需要體積"),
                "allow": g("允許放流"),
            }
        s.peak = g("洪峰")
        s.tail = g("外水位")
        if "溝寬" not in s.parts:
            s.width()
        for l in s.lines:
            b = l["box"]
            Q = [
                q
                for q in s.parts.get("線流量", [])
                if q.space == l["space"] and b[0] <= q.x <= b[2] and b[1] <= q.y <= b[3]
            ]
            if not Q and "洪峰" not in s.parts and len({q.v for q in s.parts.get("線流量", [])}) == 1:
                Q = s.parts["線流量"]  # 只有一條溝，流量寫在水理表上
            l["Q"], l["Qsrc"] = (max(q.v for q in Q), [q.id for q in Q]) if Q else (s.peak, s.at("洪峰"))
            l["out"] = bool(
                s.pool
                and s.pool["sill"] is not None
                and (
                    re.search("放流|出流|排放|尾水", trad(l["name"] or ""))
                    or l["nodes"][0]["bed"] < s.pool["sill"]
                    and l["nodes"][-1]["bed"] < s.pool["sill"]
                )
            )
            l["b"], l["bk"] = (
                (g("放流溝寬") or g("溝寬"), "放流溝寬" if g("放流溝寬") else "溝寬")
                if l["out"]
                else (g("溝寬"), "溝寬")
            )
            l["Q"] = l["Q"] or (g("線流量") if len(s.lines) == 1 else None)
            l["name"] = l["name"] or (
                "放流溝"
                if l["out"]
                else "排水溝"
                if len([q for q in s.lines if not q.get("out")]) == 1
                else f"{l['nodes'][0]['name']}～{l['nodes'][-1]['name']}"
            )
        s.ups = [l for l in s.lines if not l["out"]]
        s.outs = [l for l in s.lines if l["out"]]
        s.pipe = s.chute = None
        if not s.outs and g("放流溝寬") and g("放流溝長") and g("放流井底") is not None and g("放流口底") is not None:
            s.chute = {"b": g("放流溝寬"), "z0": g("放流井底"), "z1": g("放流口底"), "L": g("放流溝長")}
        z0, z1, L, i = g("放流管起點底"), g("放流管末端底"), g("放流管長") or 0, g("放流管坡度")
        s.made = {}
        if (z0 is None) != (z1 is None) and L and i:  # 只寫一頭的高程和坡度，另一頭算得出來
            k = "放流管起點底" if z0 is None else "放流管末端底"
            z0, z1 = (z1 + i / 100 * L, z1) if z0 is None else (z0, z0 - i / 100 * L)
            s.made[k] = f"用坡度 {i:g}% 和長度 {L:g} m 算，{el(z0 if k == '放流管起點底' else z1)}"
        if g("放流管徑") and z0 is not None and z1 is not None:
            s.pipe = {"d": g("放流管徑"), "z0": z0, "z1": z1, "L": L, "n": s.usual("放流管粗糙係數") or s.n}

        if s.n is None and (s.lines or s.chute):
            s.n = s.usual("粗糙係數")

    def width(s):
        """溝寬只有尺寸標註、沒有寫字的：水理表的通水面積除以水深，再對到最接近的那個尺寸。"""
        y, A = s.beside("水深"), s.beside("通水面積")
        if not y or len(y) != len(A):
            return None
        w = sum(a / b for a, b in zip(A, y)) / len(y)
        D = [
            (abs(v - w), v, r["handle"])
            for r in s.R.rows("kind = 'DIMENSION' and val is not null")
            if abs((v := float(r["val"])) - w) < 0.02 * w
        ]
        if D:
            s.parts["溝寬"] = [Src(round(min(D)[1], 3), {"handle": min(D)[2], "x": 0, "y": 0, "space": ""}, "尺寸標註")]

    def beside(s, k):
        """水理表：標題右邊同一列的數字。"""
        W = [norm(w) for w in s.how["table"].get(k, [])]
        for r in s.T:
            if re.sub(r"\(.*\)$", "", norm(r["text"])) in W:
                y, h = (r["y0"] + r["y1"]) / 2, r["y1"] - r["y0"]
                V = [
                    (q["x0"], float(norm(q["text"])))
                    for q in s.T
                    if q["space"] == r["space"]
                    and q["x0"] > r["x1"]
                    and abs((q["y0"] + q["y1"]) / 2 - y) < h / 2
                    and re.fullmatch(r"\d+\.\d+", norm(q["text"]))
                ]
                if V:
                    return [v for _, v in sorted(V)]
        return []


ONLY = (
    "池底",
    "滿水位",
    "堰頂",
    "頂版底",
    "池頂",
    "孔口直徑",
    "孔口底",
    "外水位",
    "沉砂面",
    "堰長",
    "有效面積",
    "需要體積",
    "允許放流",
    "放流管徑",
    "放流管起點底",
    "放流管末端底",
)


SHOW = {  # 審圖頁先列出來給人對的：程式從圖上讀到的主要數字，和要怎麼寫
    "洪峰": "cms",
    "溝寬": "長",
    "建物地面": "高",
    "進池孔底": "高",
    "池底": "高",
    "沉砂面": "高",
    "孔口底": "高",
    "孔口直徑": "φ",
    "滿水位": "高",
    "堰頂": "高",
    "堰長": "長",
    "頂版底": "高",
    "池頂": "高",
    "有效面積": "m²",
    "需要體積": "m³",
    "允許放流": "cms",
    "放流管徑": "φ",
    "放流管起點底": "高",
    "放流管末端底": "高",
    "放流溝寬": "長",
    "放流井底": "高",
    "放流口底": "高",
    "外水位": "高",
    "接入底": "高",
    "接入頂": "高",
    "粗糙係數": "",
    "最小出水高": "長",
    "洩水孔高": "長",
}
CALL = {"接入底": "接的人孔底", "接入頂": "接的人孔蓋", "洪峰": "尖峰流量", "建物地面": "建物 GL±0"}  # 給人看的叫法
NAMES = {  # 領域包 [pour] 可以用的名字。寫別的程式不會用到，domain check 會說
    *ONLY,
    *SHOW,
    *"池長 池寬 寫的體積 孔口係數 堰係數 粗糙係數 放流管粗糙係數 放流管長 放流管坡度 線流量 最小出水高 洩水孔高".split(),
    *"基地面積 進池孔寬 進池孔高 進池孔頂 放流井底 放流溝寬 放流溝長 放流口底 接入底 接入頂".split(),
}
USED = {*ONLY, "孔口係數", "堰係數", "粗糙係數", "洪峰", "線流量", "溝寬", "放流溝寬", "最小出水高"}


LIKE = {
    "滿水位": r"水位|w\.?l",
    "池底": "池",
    "孔口直徑": "孔|放流|排放",
    "孔口底": "孔|放流|排放",
    "堰頂": "堰|溢",
}  # 沒讀到這一樣，就先看有這些字的


def station(t):
    m = re.search(r"(\d+)k?\+(\d+(?:\.\d+)?)", t)
    return int(m[1]) * 1000 + float(m[2]) if m else None


# ---------------- 放水 ----------------
KE = 0.5  # 方角進口的損失係數，出流管制技術手冊附Ⅱ-1-9 的平均值


class Flow:
    """同一套圖，換水位、換流量、塞住孔口，水會停在哪裡。"""

    def __init__(s, W):
        s.W, s._ch = W, None
        p = W.pool
        s.ok = bool(p and p["area"] and p["d"] and p["sill"] is not None and p["full"] is not None and W.C)
        s.base = (
            max(p["bed"], p["silt"] or -1e9, p["sill"] or -1e9) if p else None
        )  # 有效體積從出水口底部和沉砂面以上算起
        s.peak = W.peak or sum(l["Q"] or 0 for l in W.ups)
        s.qtop = 2 * max(s.peak, 0.02)
        s.inlets = {id(l): s.hole(l) for l in W.ups}

    # ---- 溝 ----
    def grid(s, l, parts=60):
        if "grid" not in l:
            N, X = l["nodes"], []
            step = max((N[-1]["s"] - N[0]["s"]) / parts, 0.05)
            for a, b in zip(N, N[1:]):
                k = max(1, round((b["s"] - a["s"]) / step))
                for i in range(k + 1):
                    if i == 0 and X and abs(a["bed"] - a["bed2"]) < 1e-9:
                        continue
                    t = i / k
                    mix = lambda u, v: None if u is None or v is None else u + (v - u) * t
                    X.append(
                        (a["s"] + (b["s"] - a["s"]) * t, mix(a["bed2"], b["bed"]), mix(a.get("top2"), b.get("top")))
                    )
            l["grid"] = X
        return l["grid"]

    def ditch(s, l, Q, down=None):
        """[(距離, 溝底, 溝頂, 水位)]。溝寬、流量或粗糙係數圖上沒有的，回傳 None。"""
        n = s.W.n
        if not (l["b"] and Q and n):
            return None
        X = s.grid(l)
        Y = march([(a, z) for a, z, _ in X], Q, Rect(l["b"]), n, down)
        return [(a, z, t, z + y) for (a, z, t), y in zip(X, Y)]

    def hole(s, l):
        """這條溝從哪個孔進池子。孔跟溝一樣寬、一樣底的，等於沒有孔。"""
        end = l["nodes"][-1]["bed2"]
        H = [r for r in s.W.recs if "進池孔底" in r and "進池孔寬" in r]
        H = [r for r in H if abs(r["進池孔底"].v - end) < 0.006] or (
            H if len({r["進池孔底"].v for r in H}) == 1 else []
        )
        if not H:
            return None
        r = max(H, key=len)
        z = r["進池孔底"].v
        top = r["進池孔頂"].v if "進池孔頂" in r else z + r["進池孔高"].v if "進池孔高" in r else None
        return {
            "b": r["進池孔寬"].v,
            "z": z,
            "top": top,
            "src": [r["進池孔底"].id],
            "same": abs(z - end) < 0.006 and r["進池孔寬"].v >= (l["b"] or 0) - 0.001,
        }

    def inlet(s, l, Q, z):
        """池水位 z 的時候，溝末端的水位。"""
        h = s.inlets.get(id(l))
        if not h or h["same"] or not Q:
            return z
        e = (Q / ((s.W.Cw or 1.7) * h["b"])) ** (2 / 3)  # 孔口沒被淹到時，像一座寬頂堰
        deep = z - h["z"]
        if deep <= 2 / 3 * e:  # 池水位還沒高過孔裡的臨界水深，頂不到上游
            return h["z"] + e
        high = (h["top"] or 1e9) - h["z"]
        loss = 1 / (s.W.C or 0.6) ** 2 if deep >= high else 1 + KE  # 整個孔淹在水裡照孔口算，還沒淹滿的照進口加出口損失
        return max(h["z"] + e, z + loss * (Q / (h["b"] * min(deep, high))) ** 2 / (2 * G))

    def tight(s, l, z=None, k=1):
        """最滿的地方：(離溝頂多少, 距離, 水位)。z 是池水位，k 是流量幾倍。"""
        Q = l["Q"] and l["Q"] * k
        P = s.ditch(l, Q, s.inlet(l, Q, z) if z is not None else None)
        return min(((t - w, a, w) for a, _, t, w in P if t is not None), default=None) if P else None

    # ---- 池子出去的路 ----
    def way(s):
        """放流的管或溝：([(距離, 底高)], 斷面, 粗糙係數)。圖上沒有的是 None。"""
        W = s.W
        if q := W.pipe if W.pipe and W.pipe["n"] else W.chute if W.chute and W.n else None:
            X = [(q["L"] * i / 12, q["z0"] + (q["z1"] - q["z0"]) * i / 12) for i in range(13)]
            return (X, Pipe(q["d"]), q["n"]) if "d" in q else (X, Rect(q["b"]), W.n)
        if W.outs and W.outs[0]["b"] and W.n:
            return [(a, z) for a, z, _ in s.grid(W.outs[0], 24)], Rect(W.outs[0]["b"]), W.n

    def start(s):
        """放流的起點底高。水退到這裡就不會再退了；圖上沒有的是 None。"""
        q = s.W.pipe or s.W.chute
        return s.W.outs[0]["nodes"][0]["bed"] if s.W.outs else q["z0"] if q else s.W.get("放流井底")

    def chamber(s, Q, tail):
        """放流量 Q 的時候，孔口外面的水位，和放流的管或溝裡五個地方的水深。"""
        down = tail if tail is not None else -1e9
        if not (w := s.way()):
            return max(down, s.start() if s.start() is not None else -1e9), []
        X, sec, n = w
        five = [round(i * (len(X) - 1) / 4) for i in range(5)]
        if Q < 1e-4:
            return max(down, X[0][1]), [max(0, down - X[i][1]) for i in five]
        Y = march(X, Q, sec, n, tail)
        return X[0][1] + Y[0] + (1 + KE) * head(Q, sec, Y[0]), [Y[i] for i in five]

    def out(s):
        """孔口外面水位的對照表：外水位 × 放流量。審圖頁也用這一張，兩邊算出來才會一樣。"""
        if s._ch is None:
            W, p = s.W, s.W.pool
            X = w[0] if (w := s.way()) else []
            knee = [v for v in (*(z for _, z in X[:1] + X[-1:]), s.start(), W.tail, p["sill"]) if v is not None]
            low, high = min(knee), s.top()
            T = sorted({round(v, 3) for v in [low + (high - low) * i / 11 for i in range(12)] + knee})
            Q = [round(s.qtop * (i / 16) ** 1.5, 5) for i in range(17)]
            R = [[s.chamber(q, t) for q in Q] for t in T]
            s._ch = (T, Q, [[round(h, 3) for h, _ in r] for r in R])
            s.wet = [[[round(y, 3) for y in Y] for _, Y in r] for r in R]
        return s._ch

    def top(s):
        """水最高會漲到哪裡：結構頂、滿水位、路上的人孔蓋，再加 30 公分。"""
        p = s.W.pool
        return (
            max(v for v in (p["crest"], p["full"], p["roof"], p["wall"], s.W.get("接入頂"), s.W.tail) if v is not None)
            + 0.3
        )

    def look(s, Q, tail):
        """放流量 Q、外水位 tail 的時候，孔口外面的水位。"""
        T, X, H = s.out()
        cell = lambda L, v: (lambda i: (i, (min(max(v, L[0]), L[-1]) - L[i]) / (L[i + 1] - L[i])))(
            max(0, min(len(L) - 2, next((k for k, x in enumerate(L[1:]) if v <= x), len(L) - 2)))
        )
        (i, u), (j, v) = cell(T, tail if tail is not None else T[0]), cell(X, Q)
        a, b = (H[k][j] + (H[k][j + 1] - H[k][j]) * v for k in (i, i + 1))
        return a + (b - a) * u

    def orifice(s, z, tail, more=0):
        """孔口放出去多少。more：同一條管還要排的溢流量。"""
        p = s.W.pool
        y = min(z - p["sill"], p["d"])
        if y <= 0:
            return 0
        A, c = circle(p["d"], y), p["sill"] + y / 2
        cap = lambda q: s.W.C * A * math.sqrt(2 * G * max(0, z - max(c, s.look(q + more, tail))))
        return root(lambda q: q - cap(q), 0, cap(0) + 1e-9, 30) if cap(0) > 0 else 0

    def weir(s, z, tail):
        """堰流量。放流井的水頂到堰頂以上，照淹沒堰折減（Villemonte）。"""
        p = s.W.pool
        h = z - (p["crest"] if p["crest"] is not None else 1e9)
        if h <= 0 or not p["wide"] or not s.W.Cw:
            return 0
        q0 = s.W.Cw * p["wide"] * h**1.5
        cut = lambda q: (1 - min(1, max(0, (s.look(q, tail) - p["crest"]) / h)) ** 1.5) ** 0.385
        return root(lambda q: q - q0 * cut(q), 0, q0, 30) if s.look(q0, tail) > p["crest"] else q0

    def over(s, Q, tail=None):
        """孔口塞住、Q 全部走堰的水位。"""
        p = s.W.pool
        if not (p and p["wide"] and p["crest"] is not None and s.W.Cw and Q):
            return None
        return root(lambda z: s.weir(z, tail) - Q, p["crest"], p["crest"] + 8, 40)

    def volume(s, z):
        return s.W.pool["area"] * max(0, z - s.base)

    def rest(s, tail):
        """雨停以後放得到的最低水位。"""
        return max(s.W.pool["sill"], s.look(0, tail))

    def steady(s, Q, tail):
        """Q 一直進來，水位會停在哪裡。"""
        lo, hi = s.rest(tail), (s.W.pool["crest"] or s.W.pool["full"]) + 5
        return root(lambda z: s.orifice(z, tail) + s.weir(z, tail) - Q, lo, hi, 30)

    def hours(s, z0, z1, tail, Q=0):
        """從 z0 到 z1 要多久（小時）。Q 是進來的流量；到不了是 None。"""
        n, t = 40, 0
        for i in range(n):
            q = Q - s.orifice(z0 + (z1 - z0) * (i + 0.5) / n, tail)
            if q * (z1 - z0) <= 0:
                return None
            t += s.W.pool["area"] * (z1 - z0) / n / q
        return t / 3600


# ---------------- 六種情況 ----------------
el = lambda z: f"EL.{z:.2f}"


def far(d):
    """長度用人習慣的說法：一公尺以下講公分。"""
    d = abs(d)
    return f"{d:.2f} m" if d >= 0.995 else f"{d * 100:.0f} cm" if d >= 0.0095 else f"{d * 1000:.0f} mm"


def wrote(v, u):
    return f"{v:.2f}" if u == "高" else far(v) if u == "長" else "φ" + far(v) if u == "φ" else f"{v:g} {u}".strip()


def tidy(t):
    """中文之間、標點旁邊不留空格。"""
    return re.sub(
        r"(?<=[\u4e00-\u9fff]) +(?=[\u4e00-\u9fff])| +(?=[，。；：（）])|(?<=[，。；：（）]) +", "", t
    ).strip()


class Trial:
    """每一種情況：水停在哪、對哪些數字、圖上有沒有講到。每一句第一個句號以前是重點，後面是說明。"""

    def __init__(s, W):
        s.W, s.F, s.scenes = W, Flow(W), []
        s.V, s.each = (
            {},
            [],
        )  # 算出來、要拿去跟規定比的：整池的 {量: (數字, 算式, 在哪)}，和每條溝的 [(哪種情況, 第幾條, {量: 數字}, 在哪, 指到哪)]
        s.notes = s.clauses()
        idle = {"洪峰"} if not W.pool and all(l["Qsrc"] for l in W.lines) else set()
        [s.lack(k, f"用需求文件的 {q.v:g}（{q.id}）") for k, q in W.lent.items() if k in USED - set(W.parts) - idle]
        [s.lack(k, f"用 {a['v']:g}，{W.R.D.cite(a)}") for k, a in W.guess.items()]
        [s.lack(k, t) for k, t in W.made.items()]
        if W.pool and W.get("滿水位") is None and W.pool["full"] is not None:
            s.lack("滿水位", f"先當作跟堰頂一樣高，{el(W.pool['full'])}")
        s.pool() if s.F.ok else s.channel()
        if W.pool and not s.F.ok:
            s.holds()
        s.limits()
        if not any(c["facts"] for c in s.scenes):  # 一件都算不出來，就是沒有跑，不要問「水是這樣走的嗎」
            s.scenes = []
        for c in s.scenes:  # 圖上沒講的排前面，同一種的排在一起
            K = list(dict.fromkeys(f["k"] for f in c["facts"]))
            c["facts"].sort(key=lambda f: (f["ok"] is True, bool(f["told"]), K.index(f["k"])))

    # ---- 圖上有沒有講到 ----
    def clauses(s):
        """說明欄一條一條拆開。"""
        from read import clauses

        return [(norm(p), r, no, p) for r in s.W.T if len(r["text"]) >= 12 for no, p in clauses(r["text"])]

    def told(s, *groups, num=(), most=None):
        """圖上哪一條講了這件事：每一組至少要有一個詞，而且寫在同一條裡。num 是 [(數字, 容許差)]，至少要寫到其中一個，免得一句不相干的話把嚴重的事蓋掉。
        most 是差最多多少公尺：那一條沒寫差多少也算講了；寫了又對不上（圖上寫最多 15 cm，現在差 55 cm），off 就是它寫的。"""
        for t, r, no, p in s.notes:
            V = (
                [float(a) / (100 if u else 1) for a, u in re.findall(r"(\d+(?:\.\d+)?)(cm(?!s)|公分)?", t)]
                if num
                else ()
            )
            if all(any(w in t for w in g) for g in groups) and (
                not num or any(abs(v - n) <= e for v in V for n, e in num)
            ):
                P = s.W.R.printed(r)
                q = {"id": r["handle"], "sheet": P[0][0] if P else r["space"], "no": no, "text": p}
                L = (
                    re.findall(r"(?:最多|高出?|差)[^\d。；]{0,4}(\d+(?:\.\d+)?)\s*(cm|公分|m|公尺)(?![\d²³])", p)
                    if most
                    else []
                )
                far = [f"{a} {u}" for a, u in L if abs(float(a) * (0.01 if u in ("cm", "公分") else 1) - most) > 0.011]
                return {**q, "off": "、".join(far)} if L and len(far) == len(L) else q

    def scene(s, key, name, ask, **state):
        s.scenes.append({"key": key, "name": name, "ask": ask, "facts": [], "skip": [], **state})

    def fact(s, k, ok, say, calc="", src=(), pin=None, told=None, see=None, rule=None, scene=None, **at):
        """at 是看這一條的時候，水要停在哪裡（跟這種情況原本的不一樣才寫）。see 是要看的那一塊 (空間, 範圍)，沒畫的東西只能看圖才知道。"""
        D = s.W.R.D
        rule = rule or next(({"say": r["say"], "cite": D.cite(r)} for r in D.rules if r.get("pour") == k), None)
        (scene or s.scenes[-1])["facts"].append(
            {
                "k": k,
                "ok": ok,
                "say": tidy(say),
                "calc": calc,
                "src": mix(src),
                "pin": pin,
                "told": None if ok or (told or {}).get("off") else told,
                "off": None if ok or not (told or {}).get("off") else told,  # 圖上講過，但寫的數字對不上
                "rule": rule,
                "at": at,
                "see": see,
            }
        )

    def lack(s, what, so, skip=False, scene=None):
        """圖上少了什麼。skip 是這種情況有一樣因此沒有算：要寫在那種情況裡，不能讓人以為過了。"""
        if (what, so) not in s.W.lack:
            s.W.lack.append((what, so))
        if skip:
            (scene or s.scenes[-1])["skip"].append(f"{so}。圖上找不到{what}")

    def holds(s):
        """孔口讀不到，放水跑不了，但裝得下多少還是算得出來。"""
        p, W = s.W.pool, s.W
        s.scene("池滿", "池子滿了", "夠裝、放得出去嗎？", q=1)
        miss = (
            ("面積", p["area"]),
            ("孔口直徑", p["d"]),
            ("孔底高", p["sill"]),
            ("滿水位", p["full"]),
            ("孔口流量係數", W.C if p["d"] else 0),
        )
        s.lack(
            "滯洪池的" + "、".join(k for k, v in miss if v is None),
            "池子放得乾不乾、放得慢不慢、塞住會不會滿出來、外水會不會倒灌、多久放乾，這五件都沒有算",
            skip=True,
        )
        if not (p["area"] and p["full"] is not None and p["need"]):
            miss = [
                k for k, v in (("有效面積", p["area"]), ("滿水位", p["full"]), ("需要體積", p["need"])) if v is None
            ]
            return s.lack("滯洪池的" + "、".join(miss), "夠不夠裝沒有算", skip=True)
        base = max(p["bed"], p["silt"] or -1e9, -1e9 if p["sill"] is None else p["sill"])
        s.fits(base, "" if p["sill"] is not None else "。孔口多高沒有讀到，從池底算起")

    def fits(s, base, note="", pin=None):
        """從 base 裝到滿水位有多少：夠不夠，跟圖上自己寫的體積一不一樣。"""
        W, p = s.W, s.W.pool
        A, full, need = p["area"], p["full"], p["need"]
        V = A * (full - base)
        src, calc = [*W.at("有效面積"), *W.at("池長"), *W.at("滿水位")], f"{A:g}×({full:.2f}－{base:.2f})＝{V:.1f}"
        s.V["體積"] = V, calc, src
        if need:
            ok = V >= need * 0.9995
            s.fact(
                "體積",
                ok,
                f"{'' if ok else '只'}裝得下 {V:.1f} m³，需要 {need:g} m³，{'多' if ok else '少'} {abs(V - need):.1f} m³{note}",
                calc,
                [*src, *W.at("需要體積")],
                pin,
                s.told(["體積", "m3"], ["少", "不足", "不夠"], num=[(V, 0.6), (abs(V - need), 0.15)]),
            )
        else:
            s.lack("需要的滯洪體積", "夠不夠裝沒有比", skip=True)
        wrote = W.get("寫的體積")
        if wrote and abs(wrote - V) > max(0.02 * V, 0.2) and "寫的體積" in W.parts:
            s.fact(
                "寫的體積",
                None,
                f"圖上寫的體積是 {wrote:g} m³，用圖上的面積和高程算是 {V:.1f} m³，差 {abs(wrote - V):.1f} m³",
                calc,
                [*W.at("寫的體積"), *src],
                pin,
                s.told(["體積", "m3"], ["差", "不同", "不一樣", "不符"], num=[(V, 0.6), (abs(V - wrote), 0.15)]),
            )

    # ---- 規定的最低標準 ----
    def limits(s):
        """圖上算出來的量，跟領域包 [[limit]] 寫的規定比。"""
        import limits as lm

        W, D = s.W, s.W.R.D
        if not D.limits or not (s.V or s.each):
            return
        hay = trad("\n".join([W.brief, *(r["text"] for r in W.T)]))
        unsure = lambda r: bool(r.get("given")) and not (r.get("sign") and re.search(r["sign"], hay))
        near = lambda r: [(r["want"], 0.01 * r["want"]), (r["gap"], 0.02 * r["gap"] + 0.05 * (r["k"] == "體積"))]
        seen = lambda r: s.told(lm.TALK[r["k"]], ["規定", "標準", "法規", "最低", "最小", "辦法", "手冊"], num=near(r))
        whole = [x for x in D.limits if lm.split(x["test"])[0] not in lm.DITCH]
        full = next((c for c in s.scenes if c["key"] == "池滿"), None)
        area, where, how = W.land() if whole and full and s.V else (None, [], "")
        V = {"基地面積": area, "洪峰": s.F.peak, **{k: v[0] for k, v in s.V.items()}}
        if full and s.V:
            R, miss = lm.weigh(whole, V)
            for k, names in miss.items():
                s.lack(k, f"規定的最低標準沒有比：{'、'.join(dict.fromkeys(names))}", skip=True, scene=full)
            src = lambda r: [
                *s.V.get(r["k"], ("", "", []))[2][:3],
                *(where if "基地面積" in lm.names(r["test"].split("=", 1)[1]) else []),
            ]
            for r in (r for r in R if not r.get("pick")):
                soft = r.get("fail") and not (r.get("least") and r["have"] < r["least"] * r["want"])
                ok = r["ok"] or (None if unsure(r) or soft else False)
                more = [] if r["ok"] else [f"{r['given']}才適用，圖上看不出來" if unsure(r) else "", r.get("fail", "")]
                say = "。".join(filter(None, [f"{r['name']}：{lm.line(r)}", *more, how]))
                s.fact(
                    "最低標準",
                    ok,
                    say,
                    r["calc"],
                    src(r),
                    {"pool": "full"},
                    seen(r),
                    rule={"say": lm.rule(r), "cite": D.cite(r)},
                    scene=full,
                )
            G = OrderedDict()
            [G.setdefault(r["pick"], OrderedDict()).setdefault(r["road"], []).append(r) for r in R if r.get("pick")]
            for pick, roads in G.items():
                good = next((k for k, L in roads.items() if all(r["ok"] for r in L)), None)
                if good:
                    L = roads[good]
                    say = f"{pick}：照「{good}」走得通。" + "；".join(f"{r['name']}{lm.line(r)}" for r in L)
                else:
                    L = [r for Q in roads.values() for r in Q if not r["ok"]]
                    one = (
                        L[0] if len({r["k"] for r in L}) == 1 else None
                    )  # 每一條路比的都是同一個量，圖上的數字說一次就好
                    say = (
                        f"{pick}，每一條路都還不夠{f'（圖上的{one["k"]}是 {lm.show(one["k"], one["have"])}）' if one else ''}："
                        + "；".join(
                            f"{r['road']}，{r['name']}{lm.line(r, not one)}"
                            + (f"（{r['fail']}）" if r.get("fail") else "")
                            for r in L
                        )
                    )
                s.fact(
                    "最低標準",
                    True if good else None,
                    say + (f"。{how}" if how else ""),
                    "；".join(r["calc"] for r in L if r["calc"]),
                    [h for r in L for h in src(r)],
                    {"pool": "full"},
                    None if good else next((t for r in L if (t := seen(r))), None),
                    rule={"say": "；".join(map(lm.rule, L)), "cite": "；".join(dict.fromkeys(map(D.cite, L)))},
                    scene=full,
                )
        for c, name, U, src, pin in s.each:
            for r in lm.weigh([x for x in D.limits if x not in whole], V | U)[0]:
                ok = r["ok"] or (None if unsure(r) or r.get("fail") else False)
                say = f"{name} 的{r['name']}：{lm.line(r)}" + (
                    f"。{r['fail']}" if not r["ok"] and r.get("fail") else ""
                )
                s.fact(
                    "溝的標準",
                    ok,
                    say,
                    r["calc"],
                    src,
                    pin,
                    seen(r),
                    rule={"say": lm.rule(r), "cite": D.cite(r)},
                    scene=c,
                )

    # ---- 溝都一樣要看的 ----
    def bends(s):
        """溝底有沒有往上爬。"""
        for i, l in enumerate(s.W.lines):
            for a, b in zip(l["nodes"], l["nodes"][1:]):
                if b["bed"] > a["bed2"] + 0.0015:
                    s.fact(
                        "逆坡",
                        False,
                        f"{l['name']} {a['name']} 到 {b['name']} 的溝底往上爬 {far(b['bed'] - a['bed2'])}。水會積在 {a['name']}",
                        f"{a['bed2']:.2f} → {b['bed']:.2f}",
                        [a["src"]["溝底"], b["src"]["溝底"]],
                        {"line": i, "s": a["s"]},
                    )

    def lines(s, z=None):
        """設計流量下每條溝滿到哪裡。"""
        need = s.W.get("最小出水高")
        for i, l in enumerate(s.W.lines):
            if l["out"] and s.W.pool:
                continue
            t = s.F.tight(l, z)
            if not t:
                has = (
                    ("溝寬", l["b"]),
                    ("流量", l["Q"]),
                    ("粗糙係數", s.W.n),
                    ("溝頂或溝深", any(n.get("top") for n in l["nodes"])),
                )
                s.lack(f"{l['name']}的{'、'.join(k for k, v in has if not v)}", "水有多深沒有算", skip=True)
                continue
            d, a, w = t
            P = s.F.ditch(l, l["Q"], s.F.inlet(l, l["Q"], z) if z is not None else None)
            v, deep = max(l["Q"] / (l["b"] * (q[3] - q[1])) for q in P), max(q[3] - q[1] for q in P)
            more = f"。過 {l['Q']:g} cms，水最深 {far(deep)}，最快 {v:.1f} m/s；最滿的地方在 {s.near(l, a)}"
            src, pin = [*l["Qsrc"], *s.W.at(l["bk"])], {"line": i, "s": a}
            calc = f"溝頂 {w + d:.2f}－水位 {w:.2f}"
            slow = min(l["Q"] / (l["b"] * (q[3] - q[1])) for q in P)
            U = {"最快流速": v, "最慢流速": slow, "水深": deep, "出水高": d, "溝寬": l["b"]}
            s.each.append((s.scenes[-1], l["name"], U, src, pin))
            if d < 0:
                s.fact("溝滿出來", False, f"{l['name']} 會滿出來，高過溝頂 {far(d)}{more}", calc, src, pin)
            elif need and d < need - 0.005:
                s.fact(
                    "出水高不夠",
                    False,
                    f"{l['name']} 離溝頂只有 {far(d)}，圖上說至少要 {far(need)}{more}",
                    calc,
                    [*src, *s.W.at("最小出水高")],
                    pin,
                )
            else:
                s.fact("溝", True, f"{l['name']} 裝得下，離溝頂還有 {far(d)}{more}", calc, src, pin)

    def near(s, l, a):
        n = min(l["nodes"], key=lambda n: abs(n["s"] - a))
        here = abs(n["s"] - a) < 0.03 * (l["nodes"][-1]["s"] - l["nodes"][0]["s"]) + 0.5
        return n["name"] if here else f"{n['name']} {'下' if a > n['s'] else '上'}游 {abs(a - n['s']):.0f} m"

    def gets_in(s):
        """旁邊的雨水進得了溝嗎：溝頂比旁邊的地高，水就進不來。"""
        gl = s.W.get("建物地面")
        for i, l in enumerate(s.W.lines):
            if l["out"]:
                continue
            N = [n for n in l["nodes"] if "top" in n]
            some = lambda k: sum(k in n for n in N) > 1
            if some("left") or some("right"):
                words = (["牆頂", "溝頂"], ["進不了", "進不來", "進水口", "地表水"])
                L = [(k, f"{name}地面", name, words) for k, name in (("left", "左岸"), ("right", "右岸")) if some(k)]
            elif gl is not None and N:
                words = (["溝頂"], ["gl±0", "建物"], ["高"], ["進不", "倒", "流向建物", "流不"])
                L = [(None, "建物旁的地面", "建物地面", words)]
            elif some("now") and all("plan" not in n for n in N):
                words = (["溝頂"], ["現況地面", "地盤", "地面"], ["回填", "進不", "墊高"])
                L = [("now", "現況地面", "現況地面", words)]
            else:
                s.lack(f"{l['name']}旁邊的地面高", "旁邊的雨水進不進得了溝沒有算", skip=True)
                continue
            hit = [
                s.higher(i, l, [(n["s"], n["top"], n.get(k) if k else gl, n) for n in N], what, key, words)
                for k, what, key, words in L
            ]
            if not any(hit):
                s.fact(
                    "進得了溝",
                    True,
                    f"{l['name']} 的溝頂沒有比{'和'.join(q[1] for q in L)}高，旁邊的雨水流得進去",
                    "",
                    [],
                    {"line": i, "s": N[0]["s"]},
                )

    def higher(s, i, l, P, what, key, words):
        P = [p for p in P if p[2] is not None]
        runs, top = [], (0, None)
        for a, b in zip(P, P[1:]):  # 每一段裡溝頂比地面高的部分
            d0, d1 = a[1] - a[2], b[1] - b[2]
            if max(d0, d1) <= 0.03:
                continue
            f = lambda t: a[0] + (b[0] - a[0]) * t
            t0 = 0 if d0 > 0 else d0 / (d0 - d1)
            t1 = 1 if d1 > 0 else d0 / (d0 - d1)
            if runs and abs(runs[-1][1] - f(t0)) < 0.01:
                runs[-1][1] = f(t1)
            else:
                runs.append([f(t0), f(t1)])
            top = max(top, (d0, a), (d1, b), key=lambda q: q[0])
        if runs:
            d, (_, z, g, n) = top
            src = [
                h
                for p in sorted(P, key=lambda p: p[2] - p[1])  # 差最多的先
                for h in (
                    p[3]["src"].get("溝頂") or p[3]["src"].get("設計地面") or p[3]["src"].get("溝深"),
                    p[3]["src"].get(key),
                )
                if h
            ][:8]
            home = key == "建物地面"
            s.fact(
                "水進不來",
                None,
                f"{l['name']} 有 {sum(b - a for a, b in runs):.0f} m 溝頂比{what}高，最多 {far(d)}（{n['name']}）。這一段的雨水流不進溝"
                + ("，會往建物流" if home else ""),
                f"{n['name']} 溝頂 {z:.2f}－{'GL±0 ' if home else what + ' '}{g:.2f}；在 "
                + "、".join(f"{a:.0f}～{b:.0f} m" for a, b in runs),
                [*(s.W.at("建物地面") if home else ()), *src],
                {"line": i, "s": runs[0][0], "s1": runs[0][1]},
                s.told(*words, most=d),
            )
        return bool(runs)

    # ---- 有滯洪池的 ----
    def pool(s):
        W, F, p = s.W, s.F, s.W.pool
        T, Qp, A = W.tail, F.peak, p["area"]
        full, rest = p["full"], F.rest(T)
        if Qp and W.peak is None:
            s.lack("尖峰流量", f"先用各條溝加起來的 {Qp:.3f} cms")
        s.scene("平常", "沒下雨", "水放得乾嗎？", z=rest, tail=T, q=0)
        s.bends()
        if p["silt"] and p["silt"] > p["sill"] + 0.005:
            d = p["silt"] - p["sill"]
            s.fact(
                "砂埋孔口",
                False,
                f"砂淤到沉砂面 {el(p['silt'])} 的時候，孔口會被埋住 {far(d)}"
                + ("，整個孔口都堵住" if d >= p["d"] else f"（孔口高 {far(p['d'])}）")
                + "。水放不出去，池子會一直是滿的",
                f"{el(p['silt'])}－孔底 {el(p['sill'])}",
                [*W.at("沉砂面"), *W.at("孔口底")],
                {"pool": "sill"},
                s.told(["孔"], ["淤", "砂"], ["埋", "低於"], num=[(p["sill"], 0.006), (d, 0.006)]),
            )
        elif p["silt"] and p["silt"] > p["bed"] + 0.005 and p["silt"] > p["sill"] - 0.005:
            s.fact(
                "砂埋孔口",
                None,
                f"砂淤滿的時候（沉砂面 {el(p['silt'])}）剛好到孔口底，沒有餘裕。清淤慢一點，孔口就會開始堵",
                f"{el(p['silt'])}－孔底 {el(p['sill'])}",
                [*W.at("沉砂面"), *W.at("孔口底")],
                {"pool": "sill"},
                s.told(["孔"], ["淤", "砂"], ["堵", "埋"]),
            )
        base = max(p["bed"], p["silt"] or -1e9)  # 沉砂面以下本來就要抽
        d = rest - base
        why, key = (
            ("孔底", "孔口底")
            if abs(rest - p["sill"]) < 0.002
            else ("外水位", "外水位")
            if T is not None and abs(rest - T) < 0.002
            else ("放流管起點", "放流管起點底")
            if W.pipe
            else ("放流溝起點", "孔口底")
        )
        src = [*W.at("池底"), *W.at(key)]
        if p["silt"] and p["silt"] > p["sill"] + 0.005:
            pass  # 孔口都埋住了，不用再說放不放得乾
        elif d < 0.005 and F.start() is None:
            s.lack("放流的起點（放流管或放流井的底高）", "孔口外面的水退不退得掉沒有算", skip=True)
        elif d < 0.005:
            under = base - p["bed"]
            s.fact(
                "放得乾",
                True,
                f"沉砂面以上放得乾。下面 {far(under)} 是沉砂深度，清淤前這 {under * A:.0f} m³ 要抽"
                if under > 0.005
                else f"放得乾。孔底 {el(p['sill'])} 跟池底同高"
                + (f"，放流管起點再低 {far(p['sill'] - W.pipe['z0'])}" if W.pipe and p["sill"] > W.pipe["z0"] else ""),
                f"{el(base)}－{el(p['bed'])}" if under > 0.005 else "",
                [*src, *W.at("沉砂面")],
                {"pool": "bed"},
            )
        else:
            s.fact(
                "放不乾",
                False,
                f"{'沉砂面以上' if p['silt'] else '池底'}會一直積 {far(d)} 的水，{d * A:.1f} m³。因為{why} {el(rest)} 比{'沉砂面' if p['silt'] else '池底'} {el(base)} 高",
                f"({rest:.2f}－{base:.2f})×{A:g}＝{d * A:.1f} m³",
                src,
                {"pool": "bed"},
                s.told(["放不乾", "積水", "排不乾", "抽"], num=[(d, 0.006), (rest, 0.006)]),
            )
        if T is None:
            s.lack("外水位", "先當作外面沒有水頂著")
        elif T > p["bed"] + 0.005:
            s.fact(
                "倒灌",
                False,
                f"外水位比池底高 {far(T - p['bed'])}。外面的水平常就會流進池子",
                f"{el(T)}－{el(p['bed'])}",
                [*W.at("外水位"), *W.at("池底")],
                {"pool": "sill"},
                s.told(["外水位"], ["倒灌", "高於池底", "逆止"]),
            )
        if W.pipe and (z := W.get("接入底")) is not None:
            d, src = W.pipe["z1"] - z, [*W.at("放流管末端底"), *W.at("接入底")]
            if d >= -0.001:
                s.fact(
                    "接得上",
                    True,
                    f"放流管接得上既有人孔。末端 {el(W.pipe['z1'])}，"
                    + (f"比人孔管底高 {far(d)}" if d >= 0.005 else "跟人孔管底一樣高"),
                    "",
                    src,
                    {"out": "end"},
                )
            else:
                s.fact(
                    "接不上",
                    False,
                    f"放流管比既有人孔的管底低 {far(d)}，流不出去",
                    f"{el(z)}－{el(W.pipe['z1'])}",
                    src,
                    {"out": "end"},
                )
        if W.pipe and W.pipe["z1"] > W.pipe["z0"] - 0.001:
            s.fact(
                "逆坡",
                False,
                f"放流管末端比起點高 {far(W.pipe['z1'] - W.pipe['z0'])}，水流不出去",
                f"{W.pipe['z0']:.2f} → {W.pipe['z1']:.2f}",
                [*W.at("放流管起點底"), *W.at("放流管末端底")],
                {"out": "start"},
            )

        s.scene("進水", "雨下最大的時候", "溝裝得下、水進得來嗎？", z=max(rest, F.base), tail=T, q=1)
        if not W.ups:
            s.lack("排水溝的縱斷面（溝底和樁號）", "溝裝不裝得下沒有算", skip=True)
        s.lines(max(rest, F.base))
        s.gets_in()

        s.scene("池滿", "池子滿了", "夠裝、放得慢、不會回堵嗎？", z=full, tail=T, q=1)
        q = F.orifice(full, T)
        s.fits(F.base, pin={"pool": "full"})
        free = W.C * circle(p["d"], p["d"]) * math.sqrt(2 * G * max(0, full - p["sill"] - p["d"] / 2))
        wet = F.look(q, T)
        back = f"。放流井水位 {el(wet)} 淹過孔口中心，所以比自由出流的 {free:.4f} 少" if q < free * 0.985 else ""
        src = [*W.at("孔口直徑"), *W.at("孔口底"), *W.at("滿水位"), *W.at("允許放流")]
        calc = f"{W.C:g}×{circle(p['d'], p['d']):.5f}×√(2×9.81×{full - max(wet, p['sill'] + p['d'] / 2):.2f})＝{q:.4f}"
        s.V["放流量"] = q, calc, src[:-1] if p["allow"] else src
        if p["allow"]:
            ok = q <= p["allow"] * 1.0005
            s.fact(
                "放流量",
                ok,
                f"孔口放出去 {q:.4f} cms，{'沒有超過' if ok else '超過'}允許的 {p['allow']:g} cms{back}",
                calc,
                src,
                {"pool": "sill"},
                s.told(["孔口"], ["太大", "大於", "超過"], num=[(q, 0.02 * q), (free, 0.02 * free)]),
            )
        else:
            s.lack("允許的放流量", "放得夠不夠慢沒有比", skip=True)
        if Qp and q >= Qp * 0.999:
            z = F.steady(Qp, T)
            s.fact(
                "沒有削洪",
                False,
                f"池子沒有削洪的作用。尖峰 {Qp:g} cms 一直進來，水只會升到 {el(z)}，因為孔口放得跟進來一樣快",
                f"滿水位放 {q:.3f} ≥ 進來 {Qp:g}",
                [*W.at("孔口直徑"), *W.at("洪峰")],
                {"pool": "sill"},
                s.told(["孔口"], ["削不到", "沒有削", "大於開發後"]),
                z=round(z, 3),
            )
        if not W.ups:
            s.lack("排水溝的縱斷面（溝底和樁號）", "水會不會從池子回堵到溝裡沒有算", skip=True)
        for i, l in enumerate(W.lines):
            if not l["out"]:
                s.backs_up(i, l, full, rest)

        z = F.over(Qp, T)
        s.scene("溢流", "孔口塞住", "水從溢流口走，會不會滿出來？", z=z if z else full, tail=T, q=1, block=True)
        if Qp:
            s.spill(z, Qp, T, rest)
        else:
            s.lack("尖峰流量", "溢流的時候水升到多高沒有算", skip=True)
        at = p["crest"] or full
        s.fact(
            "塞住",
            None,
            f"孔口只有 {far(p['d'])} 寬，塞住以後有 {F.volume(at):.0f} m³ 只能抽。{el(at)} 以下沒有別的路出去",
            "",
            W.at("孔口直徑"),
            {"pool": "sill"},
            s.told(["孔口"], ["攔污", "堵", "塞"]),
        )

        s.outside(full, T, Qp, q)

        s.scene("雨停", "雨停了", "多久放乾？趕得上下一場雨嗎？", z=rest, tail=T, q=0)
        t = F.hours(full, rest + 0.03, T)
        if p["silt"] and p["silt"] >= p["sill"] + p["d"]:
            return
        s.fact(
            "放乾" if t else "放不乾",
            (True if t <= 24 else None) if t else False,
            f"從滿水位放乾要 {t:.1f} 小時{'，超過一天' if t > 24 else ''}。放到剩 3 cm，一層一層加起來：面積×高度÷孔口流量"
            + ("" if F.way() else "。放流的管或溝沒有算，當作孔口外面沒有水頂著")
            if t
            else "從滿水位放不乾",
            "",
            [*W.at("孔口直徑"), *W.at("滿水位")],
            {"pool": "sill"},
        )

    def backs_up(s, i, l, full, rest):
        """池子滿的時候，這條溝會不會被頂住；縱斷面上有沒有畫出來。"""
        F, W = s.F, s.W
        a, b = (F.ditch(l, l["Q"], F.inlet(l, l["Q"], z)) for z in (rest, full))
        if a is None:
            return s.lack(f"{l['name']}的流量、溝寬或溝頂", "水會不會從池子回堵到溝裡沒有算", skip=True)
        end, h = l["nodes"][-1], F.inlets[id(l)]
        low = h["z"] if h else end["bed2"]
        level, line = s.drawn(l, full)
        if not level:  # 標了最高水位，看圖的人就看得出會不會回堵
            say = f"的縱斷面沒有標池子最高水位 {el(full)}。" + (
                "畫了水面線，但看不出是不是池子滿的時候算的" if line else "也沒有畫水面線，看不出會不會回堵"
            )
            s.fact(
                "水面線",
                None,
                f"{l['name']} {say}",
                "",
                [l["label"]],
                {"line": i, "s": end["s"]},
                s.told(["水面線"], ["滿水位", "最高水位"]),
                see=(l["space"], l["box"]),
            )
        t = F.tight(l, full)
        if low >= full - 0.005 or not t:
            return
        up = [q[0] for q, r in zip(b, a) if q[3] > r[3] + 0.01]
        L = end["s"] - min(up) if up else 0
        where = f"{end['name']} 的{'進池孔底' if h and not h['same'] else '溝底'}"
        say = (
            f"池子滿的時候，{l['name']} 會從 {s.near(l, t[1])} 滿出來。{where} {el(low)} 比滿水位低 {far(full - low)}"
            if t[0] < 0
            else f"池子滿的時候，{l['name']} 末段會回水 {L:.0f} m，溝裡還有 {far(t[0])}。{where} {el(low)} 比滿水位低 {far(full - low)}"
            if L > 0.5
            else f"{where} 比滿水位低 {far(full - low)}，但還沒堵到 {l['name']}。池子滿的時候進池的地方泡在水裡，溝裡還有 {far(t[0])}"
        )
        s.fact(
            "溝滿出來" if t[0] < 0 else "回水",
            False if t[0] < 0 else None,
            say,
            f"滿水位 {full:.2f}－{low:.2f}",
            [*(h["src"] if h else []), end["src"]["溝底"], *W.at("滿水位")],
            {"line": i, "s": end["s"] - L},
            s.told(
                ["滿水位"],
                ["滿出", "溢出", "漫出", "淹出"] if t[0] < 0 else ["回水", "淹到", "低於", "回堵"],
                num=[(low, 0.006), (full - low, 0.006)],
            ),
        )

    def spill(s, z, Qp, T, rest):
        """尖峰全部從溢流堰走，水會升到哪裡。"""
        W, F, p = s.W, s.F, s.W.pool
        if not z:
            return s.fact(
                "沒有溢流",
                False,
                "圖上找不到溢流的路。孔口一塞住，水就會從最低的地方滿出來（要有堰頂和堰長）",
                "",
                W.at("滿水位"),
                {"pool": "full"},
                s.told(["溢流", "溢洪"], ["沒有", "未設", "另外"]),
            )
        h = z - p["crest"]
        src = [*W.at("堰頂"), *W.at("堰長"), *W.at("洪峰")]
        for k, name in (("roof", "頂版底"), ("wall", "池頂")):
            if p[k] is None or (k == "wall" and p["roof"] is not None):
                continue
            d = p[k] - z
            s.fact(
                "溢流",
                d > 0,
                f"水升到 {el(z)}，"
                + (f"離{name}還有 {far(d)}" if d > 0 else f"頂到{name}了，高 {far(d)}")
                + f"。{Qp:g} cms 全部從堰上走",
                f"({Qp:g}/({W.Cw:g}×{p['wide']:g}))^(2/3)＝{h:.3f} m",
                [*src, *W.at(name)],
                {"pool": k},
            )
        for i, l in enumerate(W.lines):
            t = F.tight(l) if l["out"] else F.tight(l, z)
            if t and t[0] < 0 and (l["out"] or (F.tight(l, rest) or (0,))[0] >= 0):
                s.fact(
                    "溝滿出來",
                    False,
                    f"這時候 {l['name']} 會先從 {s.near(l, t[1])} 滿出來，高過溝頂 {far(t[0])}",
                    f"水位 {t[2]:.2f}，溝頂 {t[2] + t[0]:.2f}",
                    src,
                    {"line": i, "s": t[1]},
                )
        if not F.way():
            return s.lack("放流的管或溝（起點和終點的底高、斷面、長度）", "溢流的時候出口排不排得掉沒有算", skip=True)
        c = F.look(Qp, T)
        src = [*W.at("放流管徑"), *W.at("放流管起點底"), *W.at("放流溝寬"), *W.at("堰頂")]
        if c > p["crest"]:
            s.fact(
                "出口排不掉",
                False,
                f"放流的管或溝排不掉，溢流會被頂住。排 {Qp:g} cms 時，放流井的水要升到 {el(c)}，比堰頂還高",
                f"{el(c)}－{el(p['crest'])}",
                src,
                {"out": "start"},
                s.told(["放流"], ["不夠", "頂住"]),
            )
        else:
            s.fact(
                "出口",
                True,
                f"放流的管或溝排得掉，不會頂住溢流。放流井的水升到 {el(c)}，比堰頂低 {far(p['crest'] - c)}",
                "",
                src,
                {"out": "start"},
            )

    def drawn(s, l, full):
        """縱斷面上有沒有 (標池子滿的時候的水位, 畫水面線)。"""
        b = l["box"]
        out = 0.15 * (b[2] - b[0])  # 高程尺寫在圖的旁邊
        T = [
            r
            for r in s.W.T
            if r["space"] == l["space"]
            and b[0] - out <= (r["x0"] + r["x1"]) / 2 <= b[2] + out
            and b[1] <= (r["y0"] + r["y1"]) / 2 <= b[3]
        ]
        told = any(
            re.search("滿水位|最高水位|hwl", norm(r["text"]))
            or re.search(rf"(?<!\d){full:.2f}(?!\d)", r["text"])
            and not re.fullmatch(r"[\d.\s]+", r["text"])
            for r in T
        )
        return told, any("wl" in n for n in l["nodes"]) or any("水面線" in norm(r["text"]) for r in T) or s.surface(
            l, T
        )

    def surface(s, l, T):
        """縱斷面裡有沒有一條線一路走在溝底和溝頂中間，又不是地面線。高低靠旁邊的高程尺換回來。"""
        N, b, ruler = [n for n in l["nodes"] if "top" in n and "x" in n], l["box"], None
        C = {}
        for r in T:
            if re.fullmatch(r"\d+\.\d+", t := r["text"].strip()):
                C.setdefault(round(r["x"], 2), []).append((float(t), r["y"]))
        for P in C.values():  # 高程尺：同一直排的數字，值跟高度成正比
            if len(P) > 2 and len({v for v, _ in P}) == len(P):
                k, c = np.polyfit(*zip(*P), 1)
                if (
                    k > 0
                    and max(abs(y - k * v - c) for v, y in P) < 0.02 * k * (max(P)[0] - min(P)[0])
                    and (not ruler or len(P) > ruler[2])
                ):
                    ruler = k, c, len(P)
        if not ruler or len(N) < 2:
            return False
        L = {}
        for r in s.W.R.rows(
            "kind in ('LINE', 'LWPOLYLINE', 'POLYLINE', 'SPLINE') and space = ? and x1 >= ? and x0 <= ? and y1 >= ? and y0 <= ?",
            l["space"],
            b[0],
            b[2],
            b[1],
            b[3],
        ):
            L.setdefault(r["handle"] if r["kind"] != "LINE" else (r["layer"], r["color"], r["lt"]), []).append(r)
        for R in L.values():
            S = np.concatenate([s.W.R.body(r) for r in R])
            ok = 0
            for a, c in zip(N, N[1:]):  # 每一段的中間看一次，節點那裡有井和跌水會擋到
                x = (a["x"] + c["x"]) / 2
                y = [
                    p[1] + (p[3] - p[1]) * (x - p[0]) / (p[2] - p[0])
                    for p in S
                    if min(p[0], p[2]) < x < max(p[0], p[2])
                ]
                mid = lambda k, j="": (a.get(k + j, a.get(k, 1e9)) + c.get(k, 1e9)) / 2
                lo, hi = mid("bed", "2"), mid("top", "2")
                ok += any(
                    lo + 0.02 < z < hi - 0.02
                    and all(abs(z - mid(k, "2")) > 0.02 for k in ("now", "plan", "left", "right", "old"))
                    for z in ((v - ruler[1]) / ruler[0] for v in y)
                )
            if ok > 0.7 * (len(N) - 1):
                return True
        return False

    def outside(s, full, T, Qp, q):
        """外面的水漲起來。沒有寫外水位的，說漲到哪裡會出事。"""
        W, F = s.W, s.F
        lid = W.get("接入頂")
        low = max(T if T is not None else -1e9, F.chamber(0, None)[0], F.out()[0][0])
        half = root(lambda t: q / 2 - F.orifice(full, t), low, full, 26)
        s.scene("外水", "外面的水漲起來", "漲到哪裡會倒灌？", z=full, tail=round(half, 3), q=1)
        s.fact(
            "外水位",
            None if T is None else True,
            (
                f"圖上的外水位是 {el(T)}，再漲 {far(half - T)} 孔口就只剩一半的流量"
                if T is not None
                else "圖上沒有外水位"
            )
            + f"。漲到 {el(half)}，孔口流量剩一半；漲到 {el(full)} 就放不出去，再高會倒灌進池子",
            "",
            [*W.at("外水位"), *W.at("滿水位")],
            {"out": "end"},
            s.told(["外水位", "洪水位"], ["高於", "頂托", "要現場測", "沒有給"]),
        )
        if lid is None:
            return
        tops = [(n["top"], i, n) for i, l in enumerate(W.lines) if not l["out"] for n in l["nodes"] if "top" in n]
        t = min(tops, default=None, key=lambda q: q[0])
        flap = s.told(["逆止", "閘門", "閘閥", "拍門", "flap"])
        say = f"路上的人孔滿到蓋子時，水會倒灌進池子。蓋子 {el(lid)}，池子會變成滿的，一點雨水都裝不下"
        if t:
            who = f"{W.lines[t[1]]['name']} {t[2]['name']}"
            say += f"；最低的溝頂 {who} 是 {el(t[0])}，" + (
                f"還高 {far(t[0] - lid)}，不會從溝淹出來"
                if t[0] > lid
                else f"比它低 {far(t[0] - lid)}，水會從這裡淹進基地"
            )
        s.fact(
            "倒灌",
            None if not t or t[0] > lid else False,
            say + ("" if flap else "。圖上沒有逆止閥"),
            "",
            [*W.at("接入頂"), *W.at("頂版底"), *([t[2]["src"]["溝底"]] if t else [])],
            {"out": "end"},
            flap or s.told(["倒灌"]),
            z=lid,
            tail=lid,
        )

    # ---- 只有一條溝的 ----
    def channel(s):
        W, F = s.W, s.F
        if not W.lines:
            return
        s.scene("設計", "設計流量", "溝裝得下嗎？", q=1)
        s.bends()
        s.lines()
        K = []
        for i, l in enumerate(W.lines):
            t = F.tight(l)
            if t and t[0] > 0:
                k = root(lambda k: -F.tight(l, None, k)[0], 1, 30, 24)
                K.append((k, i, l, F.tight(l, None, k)))
        if K:
            k, i, l, t = min(K, key=lambda q: q[0])
            s.scene("加大", "流量再大一點", "哪裡先滿出來？", q=round(k, 3))
            s.fact(
                "先滿的地方",
                True,
                f"流量到 {l['Q'] * k:.1f} cms 才會滿出來，是設計的 {k:.1f} 倍。最先是 {l['name']} {s.near(l, t[1])}",
                "",
                [*l["Qsrc"], *W.at(l["bk"])],
                {"line": i, "s": t[1]},
            )
        s.scene("兩岸", "兩岸的雨水", "旁邊的水進得了溝嗎？", q=1)
        s.gets_in()
        s.behind()
        s.ends()
        s.scenes = [c for c in s.scenes if c["facts"] or c["skip"]]

    def behind(s):
        """洩水孔在水面下，洪水會倒灌到牆後。"""
        W, F, h = s.W, s.F, s.W.get("洩水孔高")
        if h is None and not any("洩水孔" in trad(r["text"]) for r in s.W.T):
            return
        s.scene("牆後", "牆後面的水", "洩水孔會不會倒灌？", q=1)
        if h is None:
            return s.lack("洩水孔的高度", "溝裡的水會不會灌到牆後沒有算", skip=True)
        for i, l in enumerate(W.lines):
            P = F.ditch(l, l["Q"]) or []
            wet = [q for q in P if q[3] - q[1] > h]
            if wet:
                d = max(q[3] - q[1] - h for q in wet)
                s.fact(
                    "洩水孔倒灌",
                    None,
                    f"洩水孔比設計水面低，最多低 {far(d)}。溝裡的水會從洩水孔灌到牆後，長 {wet[-1][0] - wet[0][0]:.0f} m；洩水孔在溝底上 {far(h)}",
                    "",
                    W.at("洩水孔高"),
                    {"line": i, "s": wet[0][0], "s1": wet[-1][0]},
                    s.told(["洩水孔"], ["倒灌", "逆止", "低於"]),
                )
            elif P:
                s.fact(
                    "洩水孔",
                    True,
                    f"洩水孔比設計水面高，不會倒灌。在溝底上 {far(h)}",
                    "",
                    W.at("洩水孔高"),
                    {"line": i, "s": 0},
                )

    def ends(s):
        """新溝接舊溝的地方，和新溝底跟現況溝底差多少。"""
        W = s.W
        L = [(i, l, [n for n in l["nodes"] if "old" in n]) for i, l in enumerate(W.lines)]
        if not any(N for *_, N in L) and W.get("接入底") is None:
            return
        s.scene("銜接", "跟現況接起來", "頭尾接得上、溝底踩得穩嗎？", q=1)
        for i, l, N in L:
            if not N:
                continue
            a, src = N[0], lambda n: [n["src"]["溝底"], n["src"].get("現況溝底")]
            if abs(d := a["old"] - a["bed"]) > 0.05:
                s.fact(
                    "起點有落差",
                    None if d > 0 else False,
                    f"起點 {a['name']} 的溝底" + (f"往下掉 {far(d)}" if d > 0 else f"比現況高 {far(d)}，水要往上爬"),
                    f"現況 {a['old']:.2f}，新溝底 {a['bed']:.2f}",
                    src(a),
                    {"line": i, "s": a["s"]},
                    s.told(["上游", "起點"], ["銜接", "漸變", "護坦", "差"]),
                )
            if (z := W.get("接入底")) is None:
                s.lack("下游接的地方的底高", "終點接不接得上沒有算", skip=True)
            else:
                e = l["nodes"][-1]
                d = e["bed2"] - z
                say = (
                    "終點接得上既有的入口" + (f"，高 {far(d)}" if d > 0.005 else "")
                    if d > -0.005
                    else f"終點比既有的入口低 {far(d)}，流不進去"
                )
                s.fact(
                    "接得上" if d > -0.005 else "接不上",
                    d > -0.005,
                    say,
                    f"溝底 {e['bed2']:.2f}，入口底 {z:.2f}",
                    [e["src"]["溝底"], *W.at("接入底")],
                    {"line": i, "s": e["s"]},
                )
            up = [n for n in N if max(n["bed"], n["bed2"]) - n["old"] > 0.05]
            if up:
                D = [max(n["bed"], n["bed2"]) - n["old"] for n in up]
                s.fact(
                    "溝底墊高",
                    None,
                    f"{up[0]['name']} 到 {up[-1]['name']} 新溝底比現況高 {far(min(D))} 到 {far(max(D))}。下面原本的軟泥要不要清掉、換什麼土",
                    "",
                    [h for n in up for h in src(n)][:8],
                    {"line": i, "s": up[0]["s"], "s1": up[-1]["s"]},
                    s.told(["軟泥", "淤泥", "清除", "換填", "清淤"]),
                )


def beside(path):
    import domain

    n = domain.needs(Path(path).resolve().parent)
    return n if n and n.is_dir() else None


def trial(path, given=None, W=None, need=None):
    W = W or Water(path, need=need or beside(path))
    if given:
        W.how["set"] = {**W.how["set"], **given}
        W.lack = []
        W.sort_out()
    return Trial(W)


# ---------------- 給 check 和審圖頁 ----------------
def head_of(t):
    """重點那一句。"""
    return t.split("。")[0]


def way(W):
    return " → ".join(
        [
            *(["、".join(l["name"] for l in W.ups)] if W.ups else []),
            *(["滯洪池"] if W.pool else []),
            *(["放流管"] if W.pipe else [l["name"] for l in W.outs] or (["放流溝"] if W.chute else [])),
        ]
    )


def place(q):
    from pages import short

    return f"{short(q['sheet'])}{' 第 ' + q['no'] + ' 項' if q['no'] else ''}"


UNSAID = "**圖上沒看到有寫**"  # verify.design 靠這一句認


def gap(f):
    return f"**{place(f['off'])}寫的是 {f['off']['off']}，對不上**" if f.get("off") else UNSAID


def report(t):
    """給 check 的：[(過不過, 說明)]，和審圖頁要的一包。"""
    W, F = t.W, [f for c in t.scenes for f in c["facts"]]
    if not t.scenes:
        return [], {"why": lost(W), "dry": dry(W)} if W.how["read"] and wet(W) else {}
    ids = lambda f: "（" + "、".join("#" + h for h in list(dict.fromkeys(f["src"]))[:4]) + "）" if f["src"] else ""
    new = [f for f in F if f["ok"] is not True and not f["told"]]
    old = [f for f in F if f["told"]]
    out = [
        (
            f["ok"],
            f"{f['say']}{ids(f)}。{gap(f)}"
            + (f"。{f['rule']['cite'].rsplit('，', 1)[0]}：{f['rule']['say']}" if f["rule"] else ""),
        )
        for f in new
    ]
    no, used = {}, []  # 圖上少了什麼：[所以沒有算什麼]；拿手冊的數字頂著用的。每一個的出處看 cad.py pour
    for a, b in W.lack:
        if a != "外水位" and re.search("沒有[算比]", b):
            no.setdefault(a, []).append(re.sub("沒有[算比]", "", b))
        elif a != "外水位":
            used.append(a + b.split("，")[0])
    if no:
        n = sum(map(len, no.values()))
        out.append(
            (None, f"放水有 {n} 樣沒算到：" + "；".join(f"{'、'.join(L)}（圖上沒看到{a}）" for a, L in no.items()))
        )
    if used:
        out.append((None, f"放水用了圖上沒寫的數字：{'、'.join(used)}。出處看 python cad.py pour"))
    out += [
        (
            None,
            f"{k}寫了不同的數字："
            + "、".join(
                f"{v:g}（{n} 處{'：' + '、'.join('#' + q.id for q in W.parts[k] if round(q.v, 4) == v) if i else ''}）"
                for i, (v, n) in enumerate(C.most_common())
            )
            + "，放水用最多處寫的那個",
        )
        for k, C in W.clash
    ]
    out.append(
        (
            True,
            f"放水走過 {len(t.scenes)} 種情況（{'、'.join(c['name'] for c in t.scenes)}），{sum(f['ok'] is True for f in F)} 項走得過去",
        )
    )
    if old:
        out.append(
            (
                True,
                f"放水發現、圖上已經寫了的 {len(old)} 件："
                + "；".join(f"{head_of(f['say'])}（{place(f['told'])}）" for f in old),
            )
        )
    return out, view(t)


WAY = "水路"  # 審圖頁第一題的代號。review.json 有一題就是問這個的，寫 "water": "水路"


def todo(W, scenes, have=()):
    """圖上沒講、審圖頁也還沒有題目的發現，變成要人回答的題目。同一種情況、同一種毛病合成一題。have 是已經有題目的 (第幾種情況, 種類)。"""
    out = []
    if scenes and (0, WAY) not in have:  # 先問水路：這裡錯了，後面全部不用看
        out.append(
            {
                "type": "核對",
                "kind": "水排不出去",
                "q": f"水是這樣走的嗎？{W['way']}",
                "facts": [],
                "answers": [["對", 0], ["不對", 1], ["看不出來", 0]],
                "auto": True,
                "w": [0, []],
                "handles": sorted({h for *_, H in W["read"] for h in H}),
            }
        )
    for i, c in enumerate(scenes):
        G = OrderedDict()
        for j, f in enumerate(c["facts"]):
            if f["ok"] is not True and (i, f["k"]) not in have and not (f["ok"] is None and f["told"]):
                G.setdefault(f["k"], []).append(j)
        for k, J in G.items():
            F = [c["facts"][j] for j in J]
            H = [head_of(f["say"]) for f in F]
            N = [W["lines"][f["pin"]["line"]]["n"] if "line" in (f["pin"] or {}) else "" for f in F]
            same = {
                h.removeprefix(n) for h, n in zip(H, N)
            }  # 「甲線的縱斷面…」「乙線的縱斷面…」併成「甲線、乙線的縱斷面…」
            q = "、".join(N) + same.pop() if len(H) > 1 and len(same) == 1 else "；".join(H)
            out.append(
                {
                    "type": "核對",
                    "kind": W["severe"].get(k, "水排不出去"),
                    "q": q + "。可以嗎？",
                    "facts": [f["say"] for f in F],
                    "answers": [["可以接受", 0], ["要改", 1], ["看不出來", 0]],
                    "stop": any(f["ok"] is False for f in F),
                    "auto": True,
                    "w": [i, J],
                    "handles": sorted({h for f in F for h in f["src"]}),
                }
            )
    return out


def wet(W):
    """要不要交代放水沒有跑：讀到了水理的數字、有人選了這一包，或圖上有字會讓審圖頁問水的題（條件用領域包同一條）。"""
    import domain

    D, T = W.R.D, trad("\n".join(r["text"] for r in W.T))
    K = [q for q in D.asks if q.get("by") == "放水" and q.get("when")]
    return bool(set(W.parts) - {"建物地面"}) or D.picked or any(domain.wants(q, T) and domain.whole(D, q, T) for q in K)


def dry(W):
    """放水沒有跑的原因，給看圖的人的一句話。"""
    if W.foot:
        return f"的單位是{W.foot}，放水的算式、係數和規定都是公制的，沒有算"
    if not W.pool:
        return "找不到溝的縱斷面資料列（溝底、樁號），也找不到池底"
    return "有池子，但找不到" + "、".join(
        k for k in ("有效面積", "滿水位", "孔口直徑", "孔口底", "需要體積") if W.get(k) is None
    )


def lost(W):
    """給 agent 的：缺什麼、補哪一行。"""
    if W.foot:
        return f"**放水沒有跑**：圖上{dry(W)}"
    have = "、".join(list(W.parts)[:6])
    return (
        f"**放水沒有跑**：圖上{dry(W)}"
        + (f"。只認得出{have}" if have else "")
        + ("。" + "；".join(hint(W)) if W.odd() else "。寫法特別的，照 [pour] 的格式加到 case.toml")
    )


def hint(W):
    """缺數字，圖上又有認不出來的字：列出來，並說補哪一行。"""
    L = W.odd()
    if not L:
        return []
    miss = next((k for k in LIKE if W.get(k) is None), "滿水位")
    return [
        "圖上這幾處有數字，但認不出是什麼：" + "、".join(f"「{t[:30]}」（#{h}）" for h, t in L),
        f'是哪一樣東西的別種叫法，就在案子的 case.toml 寫 [pour.same]，下一行 "{miss}" = ["圖上的叫法"]，以後都認得；只試一次用 --try {miss}=數字',
    ]


def view(t):
    """審圖頁要畫的：斷面的形狀、每個水位的水面線、孔口外面水位的對照表，和給網頁對答案的幾個值。長度是公尺，水深和對照表是公釐。"""
    W, F, p = t.W, t.F, t.W.pool
    mm = lambda L: [None if v is None else round(v * 1000) for v in L]
    r3 = lambda v: round(v, 3) if isinstance(v, float) else v
    out = {
        "way": way(W),
        "gl": W.get("建物地面"),
        "peak": r3(F.peak),
        "tail": W.tail,
        "scenes": t.scenes,
        "read": [[CALL.get(k, k), wrote(W.get(k), u), W.at(k)[:4]] for k, u in SHOW.items() if k in W.parts],
        "lack": W.lack,
        "given": given(W),
        "unrun": UNRUN,
        "severe": W.how["severe"],
        "lines": [],
    }
    if F.ok:
        top = F.top()
        low = min([(h["z"] if (h := F.inlets[id(l)]) else l["nodes"][-1]["bed2"]) for l in W.ups], default=top - 0.1)
        L = {low + (top - low) * i / 9 for i in range(10)} | {
            z for c in t.scenes for z in (c["z"], *(f["at"].get("z", 0) for f in c["facts"])) if low < z < top
        }
    else:
        k = max([1.6, *(c["q"] * 1.15 for c in t.scenes)])
        L = {k * i / 11 for i in range(1, 12)} | {c["q"] for c in t.scenes}
    out["lv"] = L = sorted({r3(v) for v in L})
    for l in W.lines:
        X, own = F.grid(l), not (l["out"] and F.ok)
        P = (
            [F.ditch(l, l["Q"], F.inlet(l, l["Q"], v)) if F.ok else F.ditch(l, l["Q"] and l["Q"] * v) for v in L]
            if own
            else []
        )
        N = [[n["name"], *(r3(n.get(k)) for k in ("s", "bed", "bed2", "top", "top2"))] for n in l["nodes"]]
        land = [
            [name, [[n["s"], n[k]] for n in l["nodes"] if k in n and n[k] != (n.get("top") if k == "plan" else None)]]
            for k, name in LAND.items()
        ]
        if own and W.get("建物地面") is not None:
            land.append(
                ["建物旁地面", [[l["nodes"][0]["s"], W.get("建物地面")], [l["nodes"][-1]["s"], W.get("建物地面")]]]
            )
        out["lines"].append(
            {
                "n": l["name"],
                "out": l["out"],
                "Q": l["Q"],
                "b": l["b"],
                "x": [round(a, 2) for a, *_ in X],
                "z": mm(z for _, z, _ in X),
                "t": mm(v for *_, v in X),
                "nodes": N,
                "land": [q for q in land if len(q[1]) > 1],
                "hole": (h := F.inlets.get(id(l))) and {k: h[k] for k in ("z", "top", "same")},
                "y": [mm(w - z for _, z, _, w in q) for q in P if q],
            }
        )
    if F.ok:
        T, Q, H = F.out()
        X = w[0] if (w := F.way()) else []
        five = [X[round(i * (len(X) - 1) / 4)] for i in range(5)] if X else []
        g = F.grid(W.outs[0]) if W.outs else []
        out["pool"] = {**{k: r3(v) for k, v in p.items()}, "C": W.C, "Cw": W.Cw}
        out["exit"] = {
            "x": [r3(a) for a, _ in five],
            "z": [r3(z) for _, z in five],
            "t": [r3(min(g, key=lambda q: abs(q[0] - a))[2]) for a, _ in five] if g else None,
            "d": W.pipe and W.pipe["d"],
            "name": "放流管" if W.pipe else "放流溝",
            "inv": W.get("接入底"),
            "lid": W.get("接入頂"),
        }
        out["tab"] = {"T": T, "Q": Q, "H": [mm(r) for r in H], "wet": [[mm(y) for y in r] for r in F.wet]}
        a, b, c = p["full"], T[0], T[len(T) // 2]
        out["test"] = [
            ["look", Q[5] * 1.1, c, F.look(Q[5] * 1.1, c)],
            *(["orifice", a, q, F.orifice(a, q)] for q in (W.tail, b, c)),
            ["over", F.peak, W.tail, F.over(F.peak, W.tail)],
            ["hours", a, W.tail, F.hours(a, F.rest(W.tail) + 0.03, W.tail)],
        ]
    return out


LAND = {"plan": "設計地面", "now": "現況地面", "left": "左岸", "right": "右岸", "old": "現況溝底"}
MARK = {True: "✓", False: "✗", None: "？"}


def given(W):
    """人或模型指定、不是從圖上讀到的數字，要講出來：「孔口直徑 φ10 cm（圖上寫 φ12 cm）」。"""
    out = []
    for k, v in W.how["set"].items():
        L, u = W.parts.get(k), SHOW.get(k, "")
        on = Counter(round(q.v, 5) for q in L).most_common(1)[0][0] if L else None
        if on is None or abs(on - float(v)) > 1e-9:
            out.append(f"{k} {wrote(float(v), u)}（{'圖上沒有讀到' if on is None else '圖上寫 ' + wrote(on, u)}）")
    return out


def say(t):
    W = t.W
    if not t.scenes:
        return lost(W).replace("**", "")
    own = given(W)
    out = [f"放水：{way(W)}。{'' if own else '只用圖上寫的數字，'}穩定流", ""]
    if own:
        out[1:1] = [f"**這些數字是指定的，不是圖上讀到的**：{'、'.join(own)}"]
    for i, c in enumerate(t.scenes, 1):
        out.append(f"{i}. {c['name']}：{c['ask']}")
        for f in c["facts"]:
            out.append(f"   {MARK[f['ok']]} {f['say']}" + (f"　{f['calc']}" if f["calc"] else ""))
            if f["ok"] is not True:
                if f["rule"]:
                    out.append(f"      依據：{f['rule']['say']}。{f['rule']['cite']}")
                out.append(
                    f"      圖上有寫：{place(f['told'])}（#{f['told']['id']}）"
                    if f["told"]
                    else f"      {gap(f)}"
                    + (f"。數字在 {'、'.join('#' + h for h in list(dict.fromkeys(f['src']))[:5])}" if f["src"] else "")
                )
        out += [f"   －　{q}" for q in c["skip"]] + [""]
    if W.clash:
        out += (
            ["同一樣東西寫了不同的數字，這次用最多處寫的那個："]
            + [f"   {k}：" + "、".join(f"{v:g}（{n} 處）" for v, n in C.most_common()) for k, C in W.clash]
            + [""]
        )
    if W.lack:
        out += ["圖上找不到，所以沒有算或先假設："] + [f"   {a}：{b}" for a, b in W.lack]
        out += [f"   {x}" for x in hint(W)] + [""]
    out.append("沒有算的：" + UNRUN + "。過了只代表照圖上的數字，水走得過去")
    return "\n".join(out)


UNRUN = "結構、抗浮、地表的水怎麼流到溝、沖刷、管線交叉"


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="cad.py pour", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("dxf", metavar="圖", help="要放水的圖，DXF 或 DWG")
    ap.add_argument(
        "--try",
        dest="given",
        nargs="+",
        default=[],
        metavar="名字=數字",
        help="換掉圖上的數字再放一次，例如 孔口直徑=0.10。長度是公尺",
    )
    ap.add_argument("--need", metavar="資料夾", help="需求資料夾。圖上沒寫的數字拿它補，會講出來。沒給就在圖旁邊找")
    ap.add_argument("--json", action="store_true", help="印成 JSON 給程式讀")
    a = ap.parse_args(argv)
    W = Water(a.dxf, need=a.need or beside(a.dxf))
    given, have = {}, {n for p in W.how["read"] for m in re.findall(r"\{([^}?]+)\}", p) for n in m.split("|")}
    for q in a.given:
        k, _, v = q.partition("=")
        if k not in have or not re.fullmatch(r"-?\d+(\.\d+)?", v):
            print(f"「{q}」看不懂。寫成 名字=數字，圖上認得的有：{'、'.join(W.parts)}", file=sys.stderr)
            return 2
        given[k] = float(v)
    t = trial(a.dxf, given, W)
    ran = any(c["facts"] for c in t.scenes)
    print(
        json.dumps(
            {
                "ran": ran,
                **({} if ran else {"why": lost(W).replace("**", "")}),
                "scenes": t.scenes,
                "lack": W.lack,
                "clash": [[k, dict(C)] for k, C in W.clash],
            },
            ensure_ascii=False,
            indent=1,
        )
        if a.json
        else say(t)
    )
    # 一件都沒算，不能回 0：照結束碼判斷的程式會當成水走得過去
    return 1 if not ran or any(f["ok"] is False and not f["told"] for c in t.scenes for f in c["facts"]) else 0


if __name__ == "__main__":
    sys.exit(main())
