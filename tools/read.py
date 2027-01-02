"""讀圖：問一句、答一句，不用把整張圖讀進來。第一次會先建索引（107 MB 的圖約 6 秒），之後每一問不到一秒。DXF、DWG 都收。

    python cad.py map 圖.dwg                          全圖概況：單位、有幾張圖、各叫什麼、圖層是什麼、有什麼怪的
    python cad.py find 圖.dwg 陰井 --in D-01 --near 車道 --within 5
    python cad.py what 圖.dwg "#2D7"                  這是什麼：誰指著它、誰標它、在哪個範圍裡、接著什麼、同樣的字還在哪
    python cad.py near 圖.dwg "#2D7" --within 3       附近有什麼，近的在前
    python cad.py in 圖.dwg "#90"                     這個範圍裡面有什麼，什麼跨出去了
    python cad.py trace 圖.dwg "#2D7"                 沿著線走到底：經過哪些、總長、每個接點叫什麼
    python cad.py measure 圖.dwg "#2D7" "#90"         離多遠、最近的兩點、面積、坡度
    python cad.py table 圖.dwg 一覽表                  把圖上的表格讀成表，不是看圖抄的
    python cad.py look 圖.dwg "#2D7" --mark 陰井       切一張小圖來看：有坐標尺，找到的標上號碼。--all 是全部的圖拼成一張
    python cad.py sql 圖.dwg "select kind, count(*) from obj group by 1"

位置的寫法：#2D7（物件的編號，就是 CAD 自己的編號，改過圖也不會變；圖塊裡面的第 3 個是 #2D7.3）、12.5,30（坐標）、0,0,50,30（框）、D-01 或 第3塊（哪一張）、軸:3/B（軸線交點，指定哪一張就寫 軸:3/B@第6塊）、300,10,410,60@D-01（那張圖紙上的一塊，單位是公釐，原點在左下角）、小圖.png@512,300（切出來的小圖上的一點），其他的當成字去找。
坐標一律是圖的單位，長度和面積換成公尺。"""

import argparse, difflib, fnmatch, json, math, re, sqlite3, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain, xrefs
from han import trad
from index import CACHE, SCHEMA, Index, norm, tight
from records import Bad, gone, rel

ZH = {
    "ACAD_TABLE": "表格",
    "LINE": "線",
    "LWPOLYLINE": "聚合線",
    "POLYLINE": "聚合線",
    "CIRCLE": "圓",
    "ARC": "弧",
    "ELLIPSE": "橢圓",
    "SPLINE": "曲線",
    "TEXT": "字",
    "MTEXT": "多行字",
    "ATTRIB": "圖塊裡的字",
    "DIMENSION": "標註",
    "MULTILEADER": "引線",
    "LEADER": "引線箭頭",
    "INSERT": "圖塊",
    "HATCH": "填充",
    "SOLID": "填色",
    "POINT": "點",
    "VIEWPORT": "視埠",
    "IMAGE": "圖片",
    "WIPEOUT": "遮罩",
}
KINDS = {
    "字": ("TEXT", "MTEXT", "ATTRIB", "MULTILEADER"),
    "線": ("LINE", "LWPOLYLINE", "POLYLINE", "ARC", "SPLINE", "ELLIPSE"),
    "聚合線": ("LWPOLYLINE", "POLYLINE"),
    "圓": ("CIRCLE",),
    "弧": ("ARC",),
    "圖塊": ("INSERT",),
    "標註": ("DIMENSION",),
    "填充": ("HATCH", "SOLID"),
    "引線": ("MULTILEADER", "LEADER"),
    "單行字": ("TEXT",),
}
TEXTS = ("TEXT", "MTEXT", "ATTRIB")


def kinds(k):
    """「多行字」「線」「LWPOLYLINE」→ CAD 的種類。我們自己印出來的名字都要收；看不懂的要說，不能當作圖上沒有。"""
    if K := KINDS.get(k) or tuple(x for x, z in ZH.items() if z == k):
        return K
    from ezdxf.entities import factory

    if k.upper() in ZH or k.upper() in factory.ENTITY_CLASSES:
        return (k.upper(),)
    raise Lost(
        f"沒有「{k}」這一種。可以寫：{'、'.join(dict.fromkeys([*KINDS, *ZH.values()]))}，或 CAD 的名稱 LWPOLYLINE"
    )


CODED = re.compile(r"^\d+[_-]")  # 測量圖的圖層前面有分類碼：96230_瓦斯管
TAG = r"(?:[^#,、|]+\|)*[0-9A-Fa-f]+(?:\.\d+)?"  # 2D7、2D7.3、ARCH|46、ARCH|5F.3
PATHS = ("LINE", "LWPOLYLINE", "POLYLINE", "ARC", "SPLINE", "ELLIPSE")
f = lambda v: f"{v:.3f}".rstrip("0").rstrip(".") if abs(v) < 1e5 else f"{v:.2f}".rstrip("0").rstrip(".")
ln = lambda v: f"{v * 1000:.5g} mm" if 0 < abs(v) < 0.1 else f"{f(v)} m"  # 零件、詳圖上的小尺寸，寫成公尺會被四捨五入掉
sq = lambda v: f"{v * 1e6:.5g} mm²" if 0 < abs(v) < 0.01 else f"{f(v)} m²"
wh = lambda a, b: f"{a * 1000:.5g}×{b * 1000:.5g} mm" if 0 < max(a, b) < 0.1 else f"{f(a)}×{f(b)} m"
fine = lambda v, n=3: round(v, n if abs(v) >= 0.1 else 7)
pt = lambda x, y: f"({f(x)}, {f(y)})"
short = lambda n: (
    m[0] if (m := re.match(r"[A-Z]{1,3}\d?-?\d{1,3}(?:[-.]\d+)?(?![A-Za-z0-9])", n)) else clip(n, 18)
)  # 圖名太長，講圖號就好
clip = lambda t, n=40: (t := " ".join(t.split()))[:n] + ("…" if len(t) > n else "")


UNIT = {"": 1, "m": 1, "公尺": 1, "cm": 0.01, "公分": 0.01, "mm": 0.001, "公釐": 0.001, "毫米": 0.001}
AMOUNT = re.compile(
    r"(?<![a-z0-9])(?<!\d\.)(\d+(?:\.\d+)?)(?: ?(mm|cm|m|公釐|毫米|公分|公尺)(?![a-z0-9])|(?![0-9a-z]|\.\d))"
)


SIZE = re.compile(
    r"\d\s*(?:m[²³23]?|cm|mm|㎡|公尺|公分|公釐|公頃|平方公尺|立方公尺|坪|ha)(?![a-z])|\d\s*[x×*]\s*\d", re.I
)  # 寫了多大的字：87.5 m³、6.0×12.0


def amounts(t):
    """字裡的每一個數字和單位：「溝深 0.90 m」→ [(0.9, "m")]。"""
    return [(float(a), u) for a, u in AMOUNT.findall(t)]


def amount(q):
    """整句就是一個數字的話，(數字, 單位)；EL. 不算。"""
    t = re.sub(r"^el\.?\s*", "", norm(q))
    return amounts(t)[0] if (m := AMOUNT.match(t)) and m[0] == t else None


class Lost(Exception):
    """找不到，原因和建議寫在裡面。"""


# ---------------- 幾何 ----------------
def p2s(P, S):
    """每個點到每條線段多遠：(點數, 線段數)。"""
    d = S[:, 2:] - S[:, :2]
    L = np.maximum((d**2).sum(1), 1e-30)
    v = P[:, None] - S[None, :, :2]
    t = np.clip((v * d).sum(2) / L, 0, 1)
    return np.linalg.norm(v - t[..., None] * d, axis=2)


def cross(A, B):
    """A 的每條跟 B 的每條有沒有交叉。"""
    o = lambda p, q, r: (
        (q[..., 0] - p[..., 0]) * (r[..., 1] - p[..., 1]) - (q[..., 1] - p[..., 1]) * (r[..., 0] - p[..., 0])
    )
    a, b, c, d = A[:, None, :2], A[:, None, 2:], B[None, :, :2], B[None, :, 2:]
    return (o(a, b, c) * o(a, b, d) < 0) & (o(c, d, a) * o(c, d, b) < 0)


def gap(A, B):
    """B 的每條線段離 A（好幾條合起來）多近。"""
    out = np.full(len(B), np.inf)
    for i in range(0, len(A), 200):
        for j in range(0, len(B), 20000):
            a, b = A[i : i + 200], B[j : j + 20000]
            d = np.minimum(
                p2s(np.vstack([a[:, :2], a[:, 2:]]), b).min(0),
                np.minimum(p2s(b[:, :2], a).min(1), p2s(b[:, 2:], a).min(1)),
            )
            d[cross(a, b).any(0)] = 0
            out[j : j + 20000] = np.minimum(out[j : j + 20000], d)
    return out


def odd(P, S):
    """每個點在不在這些線段圍起來的範圍裡（數穿過幾次；有洞也對）。"""
    if not len(S):
        return np.zeros(len(P), bool)
    y0, y1 = S[:, 1], S[:, 3]
    up = (y0[None] > P[:, 1:2]) != (y1[None] > P[:, 1:2])
    x = S[:, 0] + (P[:, 1:2] - y0) * (S[:, 2] - S[:, 0]) / np.where(y1 == y0, 1, y1 - y0)
    return ((up & (x > P[:, :1])).sum(1) % 2).astype(bool)


def nearest(A, B):
    """兩堆線段最近的兩點。"""
    best = (np.inf, None, None)
    for S, T, flip in ((A, B, 0), (B, A, 1)):
        P = np.vstack([S[:, :2], S[:, 2:]])
        for i in range(0, len(P), 400):
            D = p2s(P[i : i + 400], T)
            a, b = np.unravel_index(D.argmin(), D.shape)
            if D[a, b] < best[0]:
                p, q = P[i + a], T[b]
                d = q[2:] - q[:2]
                t = np.clip(((p - q[:2]) @ d) / max(d @ d, 1e-30), 0, 1)
                r = q[:2] + t * d
                best = (float(D[a, b]), *((r, p) if flip else (p, r)))
    return best


class Reader:
    def __init__(s, path, D=None, quiet=False):
        s.path = Path(path)
        s.I = Index.open(path, log=None if quiet else lambda t: print(t, file=sys.stderr))
        s.m = {**s.I.meta, "file": Path(path).name}  # 內容一樣的檔共用一份索引，檔名要用現在這個
        s.k = s.m["k"]
        s.sheets = s.m["sheets"]
        s.D = D or domain.fit(
            path,
            lambda: (
                [q["name"] for q in s.sheets]
                + [
                    t.replace("\n", "")
                    for (t,) in s.I.db.execute(
                        "select distinct text from obj where kind in ('TEXT', 'MTEXT') and ref is null and length(text) <= 40"
                    )
                ]
            ),
            lambda: [l for (l,) in s.I.db.execute("select distinct layer from obj where ref is null")],
        )
        s.views = [(sh["name"], v) for sh in s.sheets for v in sh["views"]]
        s._bub = s.m.get("grid_rows", [])
        s._mark = s._warp = s._at = s._leads = s._tables = None
        s._on = {}
        s.untabled = False
        s._ruled = {}
        s._boxes = {}

    def rows(s, where="1", *a):
        return s.I.sql(f"select * from obj where {where}", *a)

    def get(s, i):
        r = s.rows("id = ?", i)
        return r[0] if r else None

    def seg(s, r):
        return s.I.seg[r["a"] : r["a"] + r["n"]]

    def bare(s, r):
        return s.I.seg[r["a"] : r["a"] + r["n"] - (r["t"] or 0)]  # 只有線，不算字的外框

    def body(s, r):
        """這個物件全部的線段；拆開的圖塊要把裡面的都算進來。"""
        if r["n"] or r["kind"] != "INSERT":
            return (
                s.seg(r)
                if r["n"]
                else np.array([[r["x"], r["y"], r["x"], r["y"]]])
                if r["x"] is not None
                else np.zeros((0, 4))
            )
        S = [
            s.I.seg[a : a + n]
            for a, n in s.I.db.execute(
                "with recursive t(i) as (select ? union all select id from obj, t where parent = i) select a, n from obj where id in (select i from t) and n > 0",
                (r["id"],),
            )
        ]
        return np.concatenate(S) if S else np.zeros((0, 4))

    # ---- 在哪裡，用人說得出口的方式 ----
    def to_paper(s, v, x, y):
        t = math.radians(v["twist"])
        c, n = math.cos(t), math.sin(t)
        X, Y = x - v["target"][0], y - v["target"][1]
        b = v["box"]
        return (b[0] + b[2]) / 2 + v["scale"] * (X * c - Y * n - v["center"][0]), (b[1] + b[3]) / 2 + v["scale"] * (
            X * n + Y * c - v["center"][1]
        )

    def printed(s, r):
        """印在哪幾張：[(圖名, 圖紙 x, y)]。中心不在視埠裡，但有一段在裡面的也算，位置用看得到的那一段。"""
        if r["space"] != "Model":
            return [(r["space"], r["x"], r["y"])] if r["x"] is not None else []
        out = []
        own = r["layer"].lower()
        for n, v in s.views:
            if r["x"] is None or not r["vis"] or own in (l.lower() for l in v["frozen"]):
                continue
            X, Y = s.to_paper(v, r["x"], r["y"])
            b = v["box"]
            if n in [o[0] for o in out]:
                continue
            if b[0] <= X <= b[2] and b[1] <= Y <= b[3]:
                out.append((n, X, Y))
                continue
            if r["x0"] is None or not r["n"]:
                continue
            G = s.seg(r)[:20000]
            A = np.c_[s.to_paper(v, G[:, 0], G[:, 1])]
            B = np.c_[s.to_paper(v, G[:, 2], G[:, 3])]
            d = B - A
            t0, t1 = np.zeros(len(A)), np.ones(len(A))
            for i, lo, hi in ((0, b[0], b[2]), (1, b[1], b[3])):  # 每條線段留在視埠裡的那一段
                z = np.where(abs(d[:, i]) < 1e-12, 1e-12, d[:, i])
                p, q = (lo - A[:, i]) / z, (hi - A[:, i]) / z
                t0, t1 = np.maximum(t0, np.minimum(p, q)), np.minimum(t1, np.maximum(p, q))
            if (k := np.flatnonzero(t1 - t0 > 1e-9)).size:
                P = A[k[0]] + d[k[0]] * (t0[k[0]] + t1[k[0]]) / 2
                out.append((n, float(P[0]), float(P[1])))
        return out

    def unseen(s, rows):
        """模型裡的這些物件，哪些每個視埠都印不出來。外框離每個視埠都遠的一次算完，碰得到視埠的才一個一個細看：27 萬個物件從一分多鐘變成一兩秒，答案一樣。"""
        if not rows:
            return []
        P = np.array(
            [
                (r["x"], r["y"], *((r["x"], r["y"]) * 2 if r["x0"] is None else (r["x0"], r["y0"], r["x1"], r["y1"])))
                for r in rows
            ],
            float,
        )
        lo, hi, near = np.minimum(P[:, :2], P[:, 2:4]), np.maximum(P[:, :2], P[:, 4:]), np.zeros(len(P), bool)
        sure, on = np.zeros(len(P), bool), np.array([bool(r["vis"]) for r in rows])
        layer = np.array([r["layer"].lower() for r in rows])
        for _, v in s.views:
            X, Y = s.to_paper(v, P[:, 0], P[:, 1])  # 中心就在視埠裡、圖層也開著的，一定印得出來，不用細看
            w = v["box"]
            sure |= (
                on
                & (w[0] <= X)
                & (X <= w[2])
                & (w[1] <= Y)
                & (Y <= w[3])
                & ~np.isin(layer, [l.lower() for l in v["frozen"]])
            )
            b, (cx, cy), k, t = v["box"], v["center"], v["scale"], math.radians(v["twist"])
            u = np.array([(x, y) for x in (b[0] - b[2], b[2] - b[0]) for y in (b[1] - b[3], b[3] - b[1])]) / 2 / k + (
                cx,
                cy,
            )
            c, n = math.cos(t), math.sin(t)  # 視埠四個角在模型裡的位置，跟 to_paper 反過來
            q = np.c_[u[:, 0] * c + u[:, 1] * n, u[:, 1] * c - u[:, 0] * n] + v["target"][:2]
            near |= ((lo <= q.max(0) + 1e-6) & (hi >= q.min(0) - 1e-6)).all(1)
        return [r for r, k, yes in zip(rows, near, sure) if not yes and (not k or not s.printed(r))]

    @staticmethod
    def side(x, y, b):
        i, j = ((3 * (v - lo) / max(hi - lo, 1e-9)) for v, lo, hi in ((x, b[0], b[2]), (y, b[1], b[3])))
        a, c = "左" if i < 1 else "右" if i > 2 else "", "下" if j < 1 else "上" if j > 2 else ""
        return a + c + "方" if a + c else "中間"

    def scales(s, sh):
        """這張圖紙每個視埠的比例，1 比多少。"""
        return [1000 * s.k / (v["scale"] * sh.get("mm", 1)) for v in sh["views"]]

    def block(s, x, y):
        return min(
            (
                sh
                for sh in s.sheets
                if sh["space"] == "Model" and sh["box"][0] <= x <= sh["box"][2] and sh["box"][1] <= y <= sh["box"][3]
            ),
            key=lambda sh: (sh["box"][2] - sh["box"][0]) * (sh["box"][3] - sh["box"][1]),
            default=None,
        )

    def axis(s, x, y):
        """離哪條軸線最近，或在哪兩條之間。"""
        out = []
        for d, u, w in (("V", x, y), ("H", y, x)):
            R = [
                b
                for b in s._bub
                if b["dir"] == d
                and b["ticks"][0][0] - 0.15 * (q := b["ticks"][-1][0] - b["ticks"][0][0])
                <= u
                <= b["ticks"][-1][0] + 0.15 * q
                and abs(b["at"] - w) < 6 * q
            ]
            if not R:
                continue
            t = min(R, key=lambda b: abs(b["at"] - w))["ticks"]
            i = min(range(len(t)), key=lambda i: abs(t[i][0] - u))
            step = min((abs(t[j][0] - t[i][0]) for j in (i - 1, i + 1) if 0 <= j < len(t)), default=1)
            j = i + (1 if u > t[i][0] else -1)
            out.append(
                f"{t[i][1]} 軸"
                if abs(t[i][0] - u) < 0.12 * step or not 0 <= j < len(t)
                else f"{t[min(i, j)][1]}–{t[max(i, j)][1]} 軸"
            )
        return "、".join(out)

    def marks(s):
        """樁號這種可以拿來講位置的字。"""
        if s._mark is None:
            p = [re.compile(x) for x in s.D.landmarks]
            s._mark = (
                [
                    (r["x"], r["y"], r["text"].strip(), r["h"] or 0)
                    for r in s.I.sql(
                        "select x, y, h, text from obj where space = 'Model' and text is not null and length(text) < 14 and kind in ('TEXT', 'MTEXT', 'ATTRIB')"
                    )
                    if any(q.search(tight(r["text"])) for q in p)
                ]
                if p
                else []
            )
        return s._mark

    def where(s, r):
        if r["x"] is None:
            return "沒有位置"
        if r["space"] != "Model":
            sh = next((q for q in s.sheets if q["name"] == r["space"]), None)
            return f"{short(r['space'])} 圖紙{s.side(r['x'], r['y'], sh['box']) if sh else ''}"
        P = s.printed(r) if s.views else []
        b = None if P else s.block(r["x"], r["y"])
        if s.views and not b:
            w = (
                "印在 "
                + "、".join(
                    f"{short(n)} {s.side(X, Y, next(q['box'] for q in s.sheets if q['name'] == n))}"
                    for n, X, Y in P[:4]
                )
                if P
                else "圖層關著，印不出來"
                if not r["vis"]
                else "**印不出來**（在每個視埠外面，或圖層被凍結）"
            )
        else:
            w = (
                (f"{b['name']}「{clip(b['title'][0], 16)}」" if b.get("title") else b["name"])
                + s.side(r["x"], r["y"], b["box"])
                if b
                else "不在任何一塊圖裡"
            )
            w += "" if r["vis"] else "，圖層關著"
        w += f"（直的畫成 {k:g} 倍）" if (k := s.warp(r["x"], r["y"])) else ""
        a = s.axis(r["x"], r["y"])
        m = None
        if M := s.marks():
            if s._at is None:
                s._at = np.array([q[:2] for q in M], float)
            d = np.hypot(*(s._at - (r["x"], r["y"])).T)
            i = int(d.argmin())  # 樁號有好幾千個，一個一個算太慢
            m = float(d[i]), *M[i][2:]
        return (
            w
            + (f"，{a}" if a else "")
            + (f"，{m[1]} 附近" if m and m[0] < max(12 * m[2], 5 / s.k) and m[1] != (r["text"] or "").strip() else "")
        )

    # ---- 位置的寫法 → 物件、範圍 ----
    def things(s):
        """這張圖的圖說（tools/things.py）：有哪些東西、小圖、圖塊、表。"""
        import things

        return things.read(s)

    def figure(s, q):
        """說的是一張圖紙裡的哪個小圖：「A-A 剖面圖」、「箱涵配筋圖 2」、「平面圖@D-03」。不是就回 None。"""
        q, _, on = q.partition("@")
        if not re.search(r"圖|剖面|斷面|立面|平面|大樣|放大|^(\w)-\1$|(?i:plan|section|detail|elev)", trad(q)):
            return None
        sh = s.sheet(on) if on else None
        full = lambda t: tight(trad(t))
        bare = lambda t: re.sub(
            r"圖$", "", full(re.sub(r"[（(][^（()）]*[）)]", "", t))
        )  # 「(B1a→B2)」和最後的「圖」可以不寫
        F = [g for g in s.things()["figs"] if not sh or g["space"] == sh["name"]]
        H = next((L for f in (full, bare) if f(q) and (L := [g for g in F if f(q) == f(g["name"])])), [])
        if len(H) != 1:
            return None
        g = H[0]
        if g["space"] == "Model":
            return {"rows": [], "box": list(g["box"]), "say": f"小圖「{g['name']}」", "fig": g}
        sh = next(x for x in s.sheets if x["name"] == g["space"])
        return {
            "rows": [],
            "sheet": sh,
            "paper": list(g["box"]),
            "say": f"{sh['name']} 的小圖「{g['name']}」",
            "fig": g,
        }

    def place(s, q, geo=False):
        """{"rows": 物件, "pt" 或 "box" 或 "sheet", "say": 是什麼}。geo：要的是實際的線不是字，說「地界」就給地界線。"""
        q = q.strip()
        if q in ("選的", "畫面"):  # 他在 AutoCAD 選起來的、畫面上看到的（tools/acad.py）
            import acad

            return acad.place(s, q)
        if re.fullmatch(rf"#{TAG}([\s,、]+#?{TAG})*", q):
            R = [r for h in re.split(r"[\s,、]+", q) for r in s.tagged(h.lstrip("#"))]
            return {"rows": R, "say": "、".join(map(s.name, R[:3]))}
        if m := re.fullmatch(r"(.+\.png)@(\d+),(\d+)", q):
            x, y = pixel(m[1], int(m[2]), int(m[3]))
            return s.place(f"{x},{y}")
        n = [float(v) for v in q.split(",")] if re.fullmatch(r"\s*-?\d+(\.\d+)?\s*(,\s*-?\d+(\.\d+)?\s*)+", q) else []
        if len(n) == 2:
            return {"rows": [], "pt": n, "say": pt(*n)}
        if len(n) == 4:
            b = [min(n[0], n[2]), min(n[1], n[3]), max(n[0], n[2]), max(n[1], n[3])]
            return {"rows": [], "box": b, "say": f"框 {pt(*b[:2])}–{pt(*b[2:])}"}
        if m := re.fullmatch(r"軸[:：]\s*([^/／]+)[/／]([^@]+)(?:@(.+))?", q):
            T = {
                d: [
                    (b["at"], v)
                    for b in s._bub
                    if b["dir"] == d
                    for v, t in b["ticks"]
                    if t.lower() == w.strip().lower()
                ]
                for d, w in (("V", m[1]), ("H", m[2]))
            }
            if not T["V"] or not T["H"]:
                T = {
                    d: [
                        (b["at"], v)
                        for b in s._bub
                        if b["dir"] == d
                        for v, t in b["ticks"]
                        if t.lower() == w.strip().lower()
                    ]
                    for d, w in (("V", m[2]), ("H", m[1]))
                }
            if not T["V"] or not T["H"]:
                raise Lost(
                    "找不到這兩條軸線。有的是："
                    + "；".join(
                        f"{'直' if b['dir'] == 'V' else '橫'}的 {'、'.join(t for _, t in b['ticks'])}"
                        for b in s._bub[:4]
                    )
                    if s._bub
                    else "這張圖認不出軸號"
                )
            P = sorted({(round(x, 3), round(y, 3)) for _, x in T["V"] for _, y in T["H"] if s.views or s.block(x, y)})
            if m[3] and (sh := s.sheet(m[3])):
                P = (
                    [c for c in P if sh["box"][0] <= c[0] <= sh["box"][2] and sh["box"][1] <= c[1] <= sh["box"][3]]
                    if sh["space"] == "Model"
                    else [
                        c
                        for c in P
                        if any(
                            n == sh["name"]
                            for n, *_ in s.printed(
                                {"space": "Model", "x": c[0], "y": c[1], "layer": "", "vis": 1, "x0": None, "n": 0}
                            )
                        )
                    ]
                )
            if not P:
                raise Lost(f"{m[3] or '每一張圖'}裡沒有 {m[1]} 軸和 {m[2]} 軸的交點")
            return {
                "rows": [],
                "pt": list(P[0]),
                "pts": P,
                "say": f"{m[1]} 軸和 {m[2]} 軸交點 {pt(*P[0])}" + (f"（共 {len(P)} 處）" if len(P) > 1 else ""),
            }
        if (m := re.fullmatch(r"((?:-?[\d.]+\s*,\s*){3}-?[\d.]+)\s*@\s*(.+)", q)) and (sh := s.sheet(m[2].strip())):
            a, b, c, d = map(float, m[1].split(","))
            v = [min(a, c), min(b, d), max(a, c), max(b, d)]
            say = f"{sh['name']} 圖紙上 ({v[0]:g}, {v[1]:g})～({v[2]:g}, {v[3]:g}) mm"
            if sh["space"] != "Model":
                return {"rows": [], "sheet": sh, "paper": [x / sh["mm"] for x in v], "say": say}
            B, n = sh["box"], sh["scale"] / 1000 / s.k
            at = [(B[i % 2] + B[i % 2 + 2]) / 2 + (x - sh["size"][i % 2] / 2) * n for i, x in enumerate(v)]
            return {"rows": [], "box": at, "say": say}
        if g := s.figure(q):
            return g
        if (sh := s.sheet(q)) and not (geo and tight(q) != tight(sh["name"]) and s.loose(sh, q)):
            return {"rows": [], "sheet": sh, "say": sh["name"]}
        if geo:
            W = s.alike(q)
            L = [
                l
                for l, i in s.layers().items()
                if W
                & {tight(c) for c in (*re.split("[、，]", i["is"]), l.split("|")[-1], CODED.sub("", l.split("|")[-1]))}
            ]
            R = (
                s.rows(
                    f"layer in ({', '.join('?' * len(L))}) and n > 0 and kind in ('LINE', 'LWPOLYLINE', 'POLYLINE', 'ARC', 'CIRCLE', 'SPLINE', 'INSERT') and space = 'Model' limit 3000",
                    *L,
                )
                if L
                else []
            )
            if R:
                return {"rows": R, "say": f"{q}（圖層 {'、'.join(L[:3])}，{len(R)} 個物件）"}
        F = s.find(q, limit=400)
        R = F["hits"]
        lay = s.drawn(F) if geo else []
        if not R and lay:
            return {
                "rows": lay,
                "aim": lay,
                "say": f"{q}（圖層 {'、'.join(sorted({r['layer'] for r in lay})[:3])}，{len(lay)} 個物件）",
            }
        if not R:
            raise Lost(f"找不到「{q}」" + (f"，最像的是{'、'.join(f'「{x}」' for x in w)}" if (w := s.like(q)) else ""))
        best = min(r["rank"] for r in R)
        same = [r for r in R if r["rank"] == best]
        if not geo:
            return {"rows": same, "say": f"「{q}」{len(same)} 處", "text": True}
        # 要量、要找旁邊的：同一個名字在平面圖、縱斷面、詳圖都會寫，每一處都算。只是提到它的長說明不算
        if best < 3:
            brief = lambda t: len(t) <= 100 and len(t.split("\n")[0]) <= 24  # 第一行是名字，下面是尺寸
            short_ = [r for r in R if r["rank"] < 3 and (r["kind"] not in TEXTS or brief(r["text"] or ""))]
            same = short_ or same
        same = [r for r in same if r["space"] == "Model"] or same  # 圖框、圖紙上的說明不能拿來量模型裡的東西
        aim, lead, words = {}, [], []
        for r in same:
            if s.led(r) and (T := s.tip(r)):  # 引線講的是它指著的東西，不是那行字
                aim |= {c["id"]: c for c in T}
                lead.append(r)
            elif s.word(r):
                words.append(r)
            else:
                aim[r["id"]] = r
        if not aim and best >= 0:
            aim = {r["id"]: r for r in lay}
        return {
            "rows": [*aim.values(), *(r for r in words if r["id"] not in aim)],
            "aim": [*aim.values()],
            "lay": lay,
            "lead": lead,
            "say": f"「{q}」{len(same)} 處",
            "text": True,
        }

    def word(s, r):
        """只是字，不是東西：文字物件，和畫在文字、尺寸圖層上的標高、圖名圖塊。"""
        return r["kind"] in TEXTS or (
            r["kind"] == "INSERT"
            and bool(r["text"])
            and s.layers().get(r["layer"], {}).get("is") in ("文字", "尺寸", "圖框、圖簽", "軸線")
        )

    def on(s, x, y):
        """這一點印在哪幾張圖上。"""
        if s.views:
            return {
                n for n, *_ in s.printed({"space": "Model", "x": x, "y": y, "layer": "", "vis": 1, "x0": None, "n": 0})
            }
        return {b["name"]} if (b := s.block(x, y)) else set()

    def warps(s):
        """直的放大過的那幾塊：{第幾個視埠，或圖塊名: 幾倍}。縱斷面常畫成「橫 1:300，縱 1:50」，直的量出來不是真的高差。
        同一張圖上還有平面、詳圖，只算橫的比例對得上、離這行字最近的那一塊；寫在圖框裡的算整張。"""
        if s._warp is None:
            s._warp, s._zoom = {}, 1
            one = r"\D{0,8}?1\s*[:：/]\s*(\d+)"
            for r in s.rows("text like '%1%' and (text like '%縱%' or text like '%直%' or text like '%V%')"):
                h = re.search(rf"(?:橫|水平|(?<![A-Za-z])H(?:OR[A-Z.]*)?){one}", r["text"], re.I)
                v = re.search(rf"(?:縱(?!斷|剖)|直|(?<![A-Za-z])V(?:ERT[A-Z.]*)?){one}", r["text"], re.I)
                if not (h and v and h[1] != v[1] and int(v[1]) and int(h[1])):
                    continue
                k = int(h[1]) / int(v[1])
                if not s.views:
                    if b := s.block(r["x"], r["y"]):
                        s._warp[b["name"]] = k
                        s._zoom = int(h[1]) if s.m.get("page") else 1  # 照紙的大小畫的，還要乘上橫的比例才是實際的
                    continue
                for n, x, y in s.printed(r):
                    C = []
                    for i, (m, w) in enumerate(s.views):
                        if m == n and abs(w["scale"] * int(h[1]) / (1000 * s.k) - 1) < 0.02:
                            a = w["box"]
                            d = math.hypot(max(a[0] - x, 0, x - a[2]), max(a[1] - y, 0, y - a[3]))
                            C.append((d + 20 * (y > a[3]), i))  # 圖名和比例寫在圖的下面，先看上面那一塊
                    s._warp |= {i: k for _, i in (C if r["kind"] in ("INSERT", "ATTRIB") else sorted(C)[:1])}
        return s._warp

    def paper(s):
        """整張照紙的大小畫的圖，要提醒看的人的一句話。"""
        N = list(
            dict.fromkeys(
                m
                for r in s.rows("text like '%1%'")
                for m in re.findall(r"(?<![\d.])1\s*[:：/]\s*\d{1,5}(?![\d.])", r["text"])
            )
        )
        return f"整張照紙的大小畫的（{s.m['page']}）：量到的是紙上的長度，要乘圖上寫的比例才是實際的" + (
            f"。圖上寫著 {'、'.join(N[:5])}" if N else "，但圖上沒有寫比例"
        )

    def warp(s, x, y):
        """這一點那裡直的畫成幾倍，沒有放大就是 None。"""
        for i, k in s.warps().items():
            if isinstance(i, int):
                w = s.views[i][1]
                X, Y = s.to_paper(w, x, y)
                if w["box"][0] <= X <= w["box"][2] and w["box"][1] <= Y <= w["box"][3]:
                    return k
            elif (b := s.block(x, y)) and b["name"] == i:
                return k

    def sheet(s, q):
        m = re.fullmatch(r"第\s*(\d+)\s*[塊張]", q)
        n = tight(q)
        if m:
            return next((x for x in s.sheets if x["name"] == f"第 {int(m[1])} 塊"), None) or (
                s.sheets[int(m[1]) - 1] if 0 < int(m[1]) <= len(s.sheets) and s.views else None
            )
        H = (
            [x for x in s.sheets if tight(x["name"]) == n]
            or [x for x in s.sheets if tight(x["name"]).startswith(n) and re.match(r"[a-z]*-?\d", n)]
            or [x for x in s.sheets if any(tight(t) == n for t in x.get("title") or [])]
            or [x for x in s.sheets if len(n) > 2 and n in tight(x["name"])]
            or [x for x in s.sheets if len(n) > 2 and any(n in tight(t) for t in x.get("title") or [])]
        )
        return H[0] if len(H) == 1 or H and len(n) > 3 else None

    def loose(s, sh, q):
        """「滯洪池」剛好是圖名「滯洪池平面、剖面圖」的一部分：量東西、問東西的時候，要的是那座池，不是那張圖。"""
        n = tight(q)
        return (
            not re.match(r"[a-z]*-?\d|第\d", n)
            and all(tight(t) != n for t in sh.get("title") or [])
            and any(n in norm(r["text"] or "") and r["kind"] != "INSERT" for r in s.find(q, limit=400)["hits"])
        )

    def shape(s, p):
        """一個位置的線段。"""
        if p["rows"]:
            return np.concatenate([s.body(r) for r in p["rows"]])
        if "pt" in p:
            return np.array([[*q, *q] for q in p.get("pts", [p["pt"]])], float)
        x0, y0, x1, y1 = p["box"] if "box" in p else p["sheet"]["box"]
        return np.array([[x0, y0, x1, y0], [x1, y0, x1, y1], [x1, y1, x0, y1], [x0, y1, x0, y0]], float)

    def member(s, p):
        """一個範圍 → 判斷一列在不在裡面的函式。"""
        if "sheet" in p:
            sh = p["sheet"]
            if "paper" in p:
                a, b, c, d = p["paper"]
                return lambda r: any(n == sh["name"] and a <= x <= c and b <= y <= d for n, x, y in s.printed(r))
            if sh["space"] != "Model":
                return lambda r: (
                    r["space"] == sh["space"]
                    or r["space"] == "Model"
                    and any(n == sh["name"] for n, *_ in s.printed(r))
                )
            p = {**p, "box": sh["box"]}
        if "box" in p:
            b = p["box"]
            return lambda r: (
                r["x"] is not None and r["space"] == "Model" and b[0] <= r["x"] <= b[2] and b[1] <= r["y"] <= b[3]
            )
        if "pt" in p or p["rows"] and p["rows"][0]["kind"] in TEXTS:  # 房間名稱、一個點：找它所在的那一圈牆
            Q = [
                q
                for r in ([{"x": x, "y": y} for x, y in p.get("pts", [p["pt"]])] if "pt" in p else p["rows"][:12])
                if (q := s.room(r["x"], r["y"]))
            ]
            if not Q:
                raise Lost(f"{p['say']} 旁邊的線圍不起來，不能說「在裡面」。可以改用 near")

            def inn(r):
                if r["x"] is None or r["space"] != "Model":
                    return False
                for q in Q:
                    i, j = int((r["x"] - q["at"][0]) / q["cell"]), int((r["y"] - q["at"][1]) / q["cell"])
                    if 0 <= j < q["mask"].shape[0] and 0 <= i < q["mask"].shape[1] and q["mask"][j, i]:
                        return True
                return False

            inn.rooms = Q
            return inn
        R = [r for r in p["rows"] if r["closed"] or r["kind"] == "INSERT"]
        if not R:
            raise Lost(f"{p['say']} 不是一個圍起來的範圍，不能說「在裡面」。可以改用 near")
        S = [s.body(r) for r in R]
        return lambda r: (
            r["x"] is not None
            and r["space"] == R[0]["space"]
            and r["id"] not in [q["id"] for q in R]
            and any(odd(np.array([[r["x"], r["y"]]]), g)[0] for g in S)
        )

    OPEN = (
        "尺寸",
        "軸線",
        "文字",
        "填充",
        "植栽、景觀",
        "圖框、圖簽",
        "等高線、高程",
        "水面、流向",
        "表格",
        "立面、剖面、詳圖",
    )  # 這些線不會把空間隔開

    def room(s, x, y, most=60):
        """這一點在哪個房間：從這裡往外填，碰到牆、門、窗就停。回傳 {area_m2, box, mask（往外多算一點，牆上的門窗也算進來）}，圍不起來就是 None。"""
        from PIL import Image, ImageDraw
        from scipy import ndimage

        skip = {l for l, i in s.layers().items() if i["is"] in s.OPEN}
        wall = {
            l
            for l in s.layers()
            if s.D.walls and re.search(s.D.walls, domain.same(l.split("|")[-1]), re.I) and l not in skip
        }
        cell = 0.025 / s.k
        for only, reach in [
            (w, r) for w in (True, False) for r in (8, 20, most / 2)
        ]:  # 先只用牆、柱、門、窗圍；圍不起來再用全部的線
            r = reach / s.k
            a, b = x - r, y - r
            n = int(2 * r / cell)
            n, c = (n, cell) if n <= 1600 else (1600, 2 * r / 1600)
            G = s.I.db.execute(
                "select a, n - coalesce(t, 0), layer from obj where space = 'Model' and vis = 1 and n > 0 and kind in ('LINE', 'LWPOLYLINE', 'POLYLINE', 'ARC', 'CIRCLE', 'ELLIPSE', 'SPLINE', 'INSERT', 'SOLID') and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ?",
                (x + r, x - r, y + r, y - r),
            ).fetchall()
            G = [g for g in G if g[1] > 0 and (g[2] in wall if only else g[2] not in skip)]
            if not G:
                continue
            S = s.I.seg[np.concatenate([np.arange(i, i + m) for i, m, _ in G])]
            im = Image.new("L", (n, n), 0)
            d = ImageDraw.Draw(im)
            X = (S - [a, b, a, b]) / c
            X = X[
                (np.maximum(X[:, 0], X[:, 2]) >= 0)
                & (np.minimum(X[:, 0], X[:, 2]) <= n)
                & (np.maximum(X[:, 1], X[:, 3]) >= 0)
                & (np.minimum(X[:, 1], X[:, 3]) <= n)
            ]
            [d.line(l, fill=255, width=2) for l in np.clip(X, -4 * n, 5 * n).tolist()]
            free = np.asarray(im) == 0
            lab, _ = ndimage.label(free)
            q = n // 2
            w = max(2, int(0.3 / s.k / c))
            near = lab[q - w : q + w, q - w : q + w]
            ids = np.bincount(near.ravel(), minlength=2)[1:] if near.size else []
            if not len(ids) or not ids.any():
                continue
            at = np.bincount(lab.ravel())
            best = max(np.unique(near[near > 0]), key=lambda i: at[i])
            m = lab == best
            if m[0].any() or m[-1].any() or m[:, 0].any() or m[:, -1].any():
                continue  # 漏出去了，範圍放大再試
            door = {l for l in wall if s.layers()[l]["is"] == "門窗、室內、樓梯"}
            box3 = np.ones((3, 3), bool)
            m0 = m
            if only and door:  # 門片掃過的那一小塊，被門片和弧線隔開了，要併回來：跟房間相鄰的邊超過一半的就是
                K = s.I.seg[np.concatenate([np.arange(i, i + k) for i, k, l in G if l in door] or [np.zeros(0, int)])]
                im = Image.new("L", (n, n), 0)
                d = ImageDraw.Draw(im)
                [d.line(l, fill=255, width=2) for l in np.clip((K - [a, b, a, b]) / c, -4 * n, 5 * n).tolist()]
                D = np.asarray(im) > 0
                size = at * (c * s.k) ** 2
                for t in np.unique(lab[ndimage.binary_dilation(m0, box3, 5) & (lab > 0) & ~m0]):
                    if not 0.03 < size[t] < 1.8:
                        continue
                    sl = ndimage.find_objects((lab == t).astype(int))[0]
                    sl = tuple(slice(max(0, q.start - 8), q.stop + 8) for q in sl)
                    g = lab[sl] == t
                    rim = (ndimage.binary_dilation(g, box3) & ~g).sum()
                    band = ndimage.binary_dilation(g, box3, 4) & ndimage.binary_dilation(m0[sl], box3, 4) & D[sl]
                    if band.sum() / 2 > 0.45 * rim:
                        m = m | ndimage.binary_dilation(lab == t, box3, 3)
            m = ndimage.binary_fill_holes(m)
            area = float(m.sum()) * (c * s.k) ** 2
            j, i = np.nonzero(m)
            grow = ndimage.binary_dilation(m, iterations=max(1, int(0.35 / s.k / c)))
            return {
                "area_m2": round(area, 2),
                "box": [a + i.min() * c, b + j.min() * c, a + i.max() * c, b + j.max() * c],
                "mask": grow,
                "at": (a, b),
                "cell": c,
            }
        return None

    # ---- 編號 ----
    def tag(s, r):
        return "#" + s.I.tag(r)

    def tagged(s, h):
        """編號 → 那幾列。寫的是圖塊定義裡面那個物件的編號時，插在圖上的每一個都算。"""
        if "|" in h:
            ref, x = h.split("|", 1)
            if R := s.rows("ref = ? and sub in (?, ?) order by id limit 50", ref, x, x.upper()):
                return R
            raise Lost(f"底圖 {ref} 裡沒有 #{x}")
        h, _, n = h.partition(".")
        for x in dict.fromkeys((h, h.upper(), h.lower())):
            if i := s.I.first(x):
                r = s.get(i + int(n or 0))
                if r and r["handle"] == x:
                    return [r]
                raise Lost(
                    f"#{x} 是「{s.get(i)['kind']}」，裡面沒有第 {n} 個"
                    if s.get(i)["kind"] == "INSERT"
                    else f"#{x} 是單獨一個物件，沒有 .{n}"
                )
            if not n and (R := s.rows("sub = ? order by id limit 50", x)):
                return R
        raise Lost(f"沒有 #{h} 這個物件。可能已經刪掉了，或是別張圖的編號")

    def real(s, n):
        """圖塊真正的名字：動態圖塊存檔時叫 *U48，圖塊表的附註記著原來叫什麼。"""
        return s.m.get("real", {}).get(n, n)

    # ---- 說出來 ----
    def name(s, r, more=True):
        z = "表格" if (r["name"] or "").startswith("*T") else ZH.get(r["kind"], r["kind"])
        x = r.get("extra") or {}
        x = json.loads(x) if isinstance(x, str) else x
        return (
            f"{s.tag(r)} {z}"
            + (
                f" {r['name']}" + (f"（{n}）" if (n := s.real(r["name"])) != r["name"] else "")
                if r["kind"] == "INSERT" and not r["name"].startswith("*T")
                else ""
            )
            + (f"「{clip(r['text'])}」" if r["text"] else "")
            + (f" {ln(r['len'] * s.k)}" if more and r["kind"] in PATHS and r["len"] else "")
            + (f" 半徑 {ln(r['r'] * s.k)}" if more and r["kind"] == "CIRCLE" and r["r"] else "")
            + f"［{r['layer']}］"
        )

    def line(s, r, extra=""):
        return s.name(r) + (f" {pt(r['x'], r['y'])}" if r["x"] is not None else "") + f"｜{s.where(r)}" + extra

    def pack(s, r):
        """給程式用的一列。"""
        x = json.loads(r["extra"]) if isinstance(r.get("extra"), str) else r.get("extra")
        return {
            k: v
            for k, v in {
                "id": s.tag(r),
                "handle": r["handle"],
                "sub": r["sub"] if r["sub"] != r["handle"] else None,
                "kind": r["kind"],
                "layer": r["layer"],
                "name": r["name"],
                "text": r["text"],
                "x": r["x"],
                "y": r["y"],
                "box": [r["x0"], r["y0"], r["x1"], r["y1"]] if r["x0"] is not None else None,
                "len_m": r["len"] * s.k if r["len"] else None,
                "area_m2": r["area"] * s.k**2 if r["area"] else None,
                "r_m": r["r"] * s.k if r["r"] else None,
                "val": r["val"],
                "z": r["z"],
                "space": r["space"],
                "ref": r["ref"],
                "where": s.where(r),
                "extra": x,
                **{k: v for k, v in r.items() if k in ("dist_m", "points_at", "rank")},
            }.items()
            if v is not None
        }

    # ---- 找 ----
    def leads(s):
        """舊式引線（LEADER）只是一條線，字是另外一個物件，檔案裡多半沒寫誰配誰：線尾旁邊最近的那個字就是它的。
        回傳 ({字的 id: [引線…]}, {引線的 id: 字})。"""
        if s._leads is None:
            s._leads = {}, {}
            of = defaultdict(list)
            [of[l["space"]].append(l) for l in s.rows("kind = 'LEADER' and n > 0")]
            for sp, L in of.items():
                T = s.rows("space = ? and kind in ('TEXT', 'MTEXT') and n > 0 and h > 0 and vis = 1", sp)
                if not T:
                    continue
                B = np.array([(t["x0"], t["y0"], t["x1"], t["y1"], t["h"]) for t in T], float).T
                for l in L:
                    x, y = s.seg(l)[-1, 2:]
                    d = np.hypot(
                        np.maximum(0, np.maximum(B[0] - x, x - B[2])), np.maximum(0, np.maximum(B[1] - y, y - B[3]))
                    )
                    if d[i := int((d / B[4]).argmin())] <= 1.2 * B[4][i]:
                        s._leads[0].setdefault(T[i]["id"], []).append(l)
                        s._leads[1][l["id"]] = T[i]
        return s._leads

    def around(s, space, p, t):
        """p 附近 t 以內的線、圖塊（不算字、標註、引線），照順序排。
        一張圖常有幾十條引線，每條都把整個模型掃過一次，大圖要多等好幾秒。所以問到第四次，就把外框一次讀進來比。"""
        some = "space = ? and n > 0 and kind not in ('TEXT', 'MTEXT', 'ATTRIB', 'DIMENSION', 'MULTILEADER', 'LEADER', 'VIEWPORT')"
        x0, y0, x1, y1 = p[0] - t, p[1] - t, p[0] + t, p[1] + t
        B = s._boxes.get(space, 0)
        if isinstance(B, int) and B < 3:
            s._boxes[space] = B + 1
            return s.rows(f"{some} and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ? order by id", space, x1, x0, y1, y0)
        if isinstance(B, int):
            q = s.I.db.execute(f"select id, x0, y0, x1, y1 from obj where {some} and x0 is not null", (space,))
            B = s._boxes[space] = np.array([tuple(r) for r in q], float).reshape(-1, 5).T
        I = B[0][(B[1] <= x1) & (B[3] >= x0) & (B[2] <= y1) & (B[4] >= y0)]
        return s.rows(f"id in ({', '.join(str(int(i)) for i in I)}) order by id") if len(I) else []

    def led(s, r):
        """有引線的字：引線自己帶著字，或旁邊有一條舊式引線。"""
        return r["kind"] in ("MULTILEADER", "LEADER") or r["id"] in s.leads()[0]

    def tip(s, r):
        """引線箭頭指著誰。不會印在同一張圖上的不算；剖面線、軸線、尺寸剛好穿過去的，有別的就不選。"""
        if r["kind"] in TEXTS:
            return list({c["id"]: c for l in s.leads()[0].get(r["id"], []) for c in s.tip(l)}.values())
        if r["kind"] == "LEADER" and (t := s.leads()[1].get(r["id"])):
            r = {**r, "h": t["h"]}
        x = json.loads(r["extra"]) if isinstance(r["extra"], str) else r["extra"] or {}
        P = x.get("箭頭") or ([[r["x"], r["y"]]] if r["kind"] == "LEADER" else [])
        out = []
        mine = {n for n, *_ in s.printed(r)} if s.views and r["space"] == "Model" else set()
        marks = ("立面、剖面、詳圖", "軸線", "尺寸", "文字", "圖框、圖簽", "表格")

        runs = lambda t: re.findall(r"[\u4e00-\u9fff]+|[a-z]{3,}", norm(t or ""))
        name = next(iter(runs(r["text"])), "")

        def kin(c):
            """引線寫「放流管」，箭頭旁邊有管也有溝：是管的那一層先。名字對得上 0，同一種東西 1（自己畫的先），看不出來 2。"""
            L = runs(c["layer"].split("|")[-1]) + runs(s.layers().get(c["layer"], {}).get("note")) + runs(c["name"])
            if not name or not L:
                return 2, 0
            if any(name in w or w in name and len(w) > 1 for w in L):
                return 0, 0
            return (1, bool(c["ref"])) if name[-1] >= "\u4e00" and any(w[-1] == name[-1] for w in L) else (2, 0)

        def far(p, c, g):
            """離箭頭多遠。箭頭落在一個小東西（陰井、人孔）裡面，就是指它。"""
            if c["closed"] and c["x0"] is not None and max(c["x1"] - c["x0"], c["y1"] - c["y0"]) * s.k <= 3:
                if odd(np.array([p], float), g)[0]:
                    return 0.0
            return p2s(np.array([p], float), g).min()

        for p in P[:4]:
            t = max(1.5 * (r["h"] or 0), 0.02 / s.k)
            C = s.around(r["space"], p, t)
            if not C:
                continue
            D = [
                (s.layers().get(c["layer"], {}).get("is") in marks, kin(c), d, c["kind"] == "HATCH", c["len"] or 1e9, c)
                for c in C
                if len(g := s.bare(c))
                and (d := far(p, c, g)) <= t
                and (not mine or mine & {n for n, *_ in s.printed(c)})
            ]
            if D:
                out.append(min(D, key=lambda q: (q[0], q[1], round(q[2] / t, 1), q[3], q[4]))[5])
        return out

    def find(s, q="", layer=None, kind=None, inside=None, near=None, within=None, side=None, limit=30, all_=False):
        """字、圖塊名、屬性、標註的數字、圖層都找。同義詞由領域包給。"""
        on = layer and s.onlayer(layer)
        W = s.D.words(q) if q else []
        P = [re.compile(domain.edge(w)) for w in W]
        hits = {}
        rank = lambda t: min(
            (
                (0 if t == w else 1 if t.startswith(w) else 2) + (0 if i == 0 else 3)
                for i, (w, p) in enumerate(zip(W, P))
                if p.search(t)
            ),
            default=None,
        )
        if q:
            for i in range(0, len(W), 40):
                for r in s.rows(
                    "norm is not null and ("
                    + " or ".join(["replace(norm, ' ', '') like ? escape '\\'"] * len(W[i : i + 40]))
                    + ")",
                    *(f"%{re.sub(r'([%_\\])', r'\\\1', w.replace(' ', ''))}%" for w in W[i : i + 40]),
                ):
                    if (k := rank(r["norm"])) is not None:
                        hits[r["id"]] = {**r, "rank": k, "by": "字"}
            for (n,) in s.I.db.execute("select distinct name from obj where kind = 'INSERT'").fetchall():
                L = [
                    rank(norm(w)) for w in (n and s.real(n), s.D.blocks.get(s.real(n))) if w
                ]  # 名字，和看過以後記下來的「這是馬桶」
                if (k := min((v for v in L if v is not None), default=None)) is not None:
                    [
                        hits.setdefault(r["id"], {**r, "rank": k + 1, "by": "圖塊名"})
                        for r in s.rows("kind = 'INSERT' and name = ?", n)
                    ]
            for r in [h for h in hits.values() if h["kind"] == "ATTRIB" and h["parent"]]:  # 屬性算在它的圖塊身上
                p = hits.get(r["parent"]) or s.get(r["parent"])
                hits[p["id"]] = {**p, "rank": min(r["rank"], p.get("rank", 9)), "by": f"屬性 {r['name']}"}
                del hits[r["id"]]
            R = list(hits.values())
        elif not layer and not kind:
            raise Lost("要找什麼？給字、--layer 或 --kind")
        else:
            K = kinds(kind) if kind else ()
            R = [
                {**r, "rank": 0}
                for r in s.rows(
                    " and ".join(
                        [f"{c} in ({', '.join('?' * len(V))})" for c, V in (("layer", on or ()), ("kind", K)) if V]
                    ),
                    *(on or ()),
                    *K,
                )
            ]
        if on:
            R = [r for r in R if r["layer"] in on]
        if kind:
            K = kinds(kind)
            R = [r for r in R if r["kind"] in K]
        lays = []
        if q:
            for l, info in s.layers().items():
                c = info["is"]
                if any(p.search(norm(t)) for p in P for t in (l.split("|")[-1], info["note"] or "")) or any(
                    w in norm(c) for w in W
                ):
                    lays.append({"layer": l, "is": c, "n": info["n"]})
        if inside:
            inn = s.member(s.place(inside))
            R = [r for r in R if inn(r)]
        if side:
            R = [r for r in R if side in s.where(r).split("，")[0]]
        if near:
            G = s.shape(s.place(near, True))
            lim = (within or 5) / s.k
            b = G[:, [0, 2]].min() - lim, G[:, [1, 3]].min() - lim, G[:, [0, 2]].max() + lim, G[:, [1, 3]].max() + lim
            keep = []
            for r in R:
                if (
                    r["x0"] is None
                    or r["x0"] > b[2]
                    or r["x1"] < b[0]
                    or r["y0"] > b[3]
                    or r["y1"] < b[1]
                    or r["space"] != "Model"
                ):
                    continue
                d = float(gap(G, s.body(r)).min())
                if d <= lim:
                    keep.append({**r, "dist_m": fine(d * s.k)})
            R = sorted(keep, key=lambda r: r["dist_m"])
        else:
            R.sort(key=lambda r: (r["rank"], not r["vis"], r["space"] == "Model", r["id"]))
        sort = Counter("字" if r["kind"] in KINDS["字"] else ZH.get(r["kind"], r["kind"]) for r in R)
        out = {
            "q": q,
            "words": W[1:8],
            "total": len(R),
            "kinds": dict(sort.most_common()),
            "hits": R[: None if all_ else limit],
            "layers": lays[:8],
        }
        if q and (v := amount(q)) and not (layer or kind or inside or near or side):
            had = {r["id"] for r in R}
            out["alike"] = [r for r in s.equal(*v) if r["id"] not in had]
        for r in out["hits"][:40]:
            if s.led(r):
                r["points_at"] = [s.name(c) for c in s.tip(r)]
        if not R and q:
            out["like"] = s.like(q)
        return out

    def equal(s, v, unit=""):
        """寫著同一個數字的字，不管寫 0.9、0.90、90 cm 還是 900 mm。沒寫單位的當公尺。"""
        m = v * UNIT[unit]
        core = {f"{x:.6f}".rstrip("0").rstrip(".") for x in (v, m, m * 100, m * 1000)}
        ok = lambda a, u: abs(a - v) < 1e-9 if u == unit or not u or not unit else False
        out = {}
        for r in s.rows(
            "norm is not null and (" + " or ".join(["norm like ?"] * len(core)) + ")", *(f"%{c}%" for c in core)
        ):
            if any(ok(a, u) or abs(a * UNIT[u] - m) < 1e-9 * max(1, m) for a, u in amounts(r["norm"])):
                r = s.get(r["parent"]) if r["kind"] == "ATTRIB" and r["parent"] else r
                out[r["id"]] = r
        return list(out.values())

    def like(s, q):
        """沒找到的時候，最像的字。"""
        g = lambda t: {t[i : i + 2] for i in range(len(t) - 1)} or {t}
        a = g(norm(q))
        S = [
            (len(a & g(t)) / len(a | g(t)), x)
            for t, x in s.I.db.execute(
                "select distinct norm, text from obj where norm is not null and length(norm) < 40"
            )
        ]
        return [clip(x, 24) for v, x in sorted(S, reverse=True)[:6] if v > 0.15]

    def layers(s):
        """{圖層: {n, is 是什麼, note, on, kinds}}"""
        if not hasattr(s, "_lay"):
            s._lay = {}
            dark = {  # 底圖裡凍結的圖層，這張圖沒有記的
                r["layer"]
                for r in s.I.sql("select layer from obj where ref is not null group by layer having max(vis) = 0")
            }
            for l, q in s.m["stats"].items():
                i = s.m["layers"].get(l, {})
                g = domain.guess(s.D, l.split("|")[-1], q["texts"], Counter(q["kinds"]))
                s._lay[l] = {
                    "n": sum(q["kinds"].values()),
                    "is": g[0],
                    "why": g[1],
                    "sure": g[2],
                    "note": i.get("note"),
                    "on": i.get("on", l not in dark),
                    "kinds": dict(list(q["kinds"].items())[:3]),
                }
        return s._lay

    def alike(s, q):
        """這個說法和它的別種說法：「樹」也是「喬木」。像 B1 這種編號只照字面，它是地下室，也可能是陰井。"""
        return {tight(w) for w in ([q] if re.search(r"[a-z]-?\d", norm(q)) else s.D.words(q) or [q])}

    def onlayer(s, q):
        """--layer 寫的是哪幾層：圖層名稱（可以用 *，底圖的不用寫前面的「ARCH|」），或圖層是什麼（喬木、地界）；好幾個用逗號或 | 分開。
        一層都對不上就說沒有，不能回 0 個，看起來像查過了。"""
        if q not in s._on:
            every = {r[0] for r in s.I.db.execute("select distinct layer from obj where layer is not null")}
            bare = lambda l: CODED.sub("", l.split("|")[-1])

            def one(p):
                p = p.strip().lower()
                fit = lambda t: fnmatch.fnmatchcase(t.lower(), p)
                kind = lambda l: {tight(c) for c in re.split("[、，（）]", s.layers().get(l, {}).get("is") or "") if c}
                return {l for l in every if fit(l) or fit(l.split("|")[-1]) or fit(bare(l))} or {
                    l for l in every if s.alike(p) & kind(l)
                }

            hit = one(q)
            if not hit:
                parts = [w for w in re.split(r"[|,，、]", q) if w.strip()]
                got = {w: one(w) for w in parts} if len(parts) > 1 else {q: set()}
                if miss := [w for w, L in got.items() if not L]:
                    has = Counter(l.split("|")[-1] for l in every)
                    like = difflib.get_close_matches(miss[0], has, 3, 0.4) or [l for l, _ in has.most_common(6)]
                    raise Lost(
                        f"沒有哪個圖層叫「{'」「'.join(miss)}」，也沒有哪一層是這種東西。最像的是 {'、'.join(like)}；map 會列出全部的圖層"
                    )
                hit = set().union(*got.values())
            s._on[q] = hit
        return s._on[q]

    # ---- 這是什麼 ----
    def what(s, q):
        if re.fullmatch(rf"#{TAG}([\s,、]+#?{TAG})+", q := q.strip()):  # 一次問好幾個：每一個都要答
            return {"many": [s.what(f"#{h.lstrip('#')}") for h in re.split(r"[\s,、]+", q)]}
        p = s.place(q)
        if "sheet" in p and "sheet" not in (w := s.place(q, True)):  # 圖名裡也有這個字：問的是東西，不是那張圖
            p = {**w, "rows": w.get("lead") or w["rows"]}
        if not p["rows"]:
            if "pt" not in p:
                raise Lost("what 要指到一個東西或一點")
            N, (x, y) = s.near(q, 1.0, 8)["hits"], p["pt"]
            return {
                "at": p["pt"],
                "where": s.where(
                    {k: v for k, v in zip(("x", "y", "x0", "y0", "x1", "y1"), (x, y) * 3)}
                    | {"id": "", "space": "Model", "ref": None, "vis": 1, "layer": "", "text": None, "a": 0, "n": 0}
                ),
                "inside": s.holds(*p["pt"]),
                "near": N,
            }
        r = p["rows"][0]
        if p.get("text") and s.word(r) and (lead := s.place(q, True).get("lead")):
            r, p = lead[0], {**p, "rows": lead[:1]}  # 問名字的時候，引線寫得最全，也知道指著誰
        x = json.loads(r["extra"]) if isinstance(r["extra"], str) else r["extra"] or {}
        G = s.body(r)
        tol = max(0.005 / s.k, 1e-6)
        L = s.layers().get(r["layer"], {})
        out = {"row": r, "others": len(p["rows"]) - 1, "layer": L, "extra": x}
        import things

        T = s.things()
        if card := [t for t in T["things"] if tight(t["name"]) == tight(q)]:
            out["thing"] = card
        elif not r["ref"]:
            out["whose"] = things.whose(T, s.tag(r))[:4]
        if r["parent"] and not r["ref"]:
            out["uses"] = s.I.db.execute(
                "select count(*) from obj where kind = 'INSERT' and ref is null and name = ?",
                (s.get(r["parent"])["name"],),
            ).fetchone()[0]
        if len(G):
            b = (
                [r["x0"], r["y0"], r["x1"], r["y1"]]
                if r["x0"] is not None
                else [G[:, [0, 2]].min(), G[:, [1, 3]].min(), G[:, [0, 2]].max(), G[:, [1, 3]].max()]
            )
            t = 0.05 / s.k
            if r["kind"] in ("LINE", "LWPOLYLINE", "POLYLINE"):
                P = [G[0, :2], *G[:, 2:]]
                out["corners"] = [[round(float(a), 4) for a in c] for c in (P[:-1] if r["closed"] else P)]
            if r["kind"] not in (*TEXTS, "DIMENSION", "MULTILEADER", "LEADER"):
                out["labels"] = [
                    s.leads()[1].get(c["id"], c)
                    for c in s.rows("space = ? and kind in ('MULTILEADER', 'LEADER')", r["space"])
                    for T in [json.loads(c["extra"]).get("箭頭") if c["extra"] else [[c["x"], c["y"]]]]
                    if T
                    and any(
                        b[0] - 9 * t <= a[0] <= b[2] + 9 * t
                        and b[1] - 9 * t <= a[1] <= b[3] + 9 * t
                        and p2s(np.array([a], float), G).min() < max(t, 0.8 * (c["h"] or 0))
                        for a in T
                    )
                ]
                D = []
                for c in s.rows(
                    "space = ? and kind = 'DIMENSION' and extra like '%量的兩點%'", r["space"]
                ):  # 尺寸線離量的點有一段空，不能用外框找
                    Q = json.loads(c["extra"])["量的兩點"]
                    if any(b[0] - t <= a[0] <= b[2] + t and b[1] - t <= a[1] <= b[3] + t for a in Q) and (
                        n := sum(p2s(np.array([a], float), G).min() < tol * 2 for a in Q)
                    ):
                        D.append({**c, "both": n == 2})
                out["dims"] = sorted(D, key=lambda c: not c["both"])
                if r["kind"] in PATHS and not r["closed"]:
                    E = np.array([G[0, :2], G[-1, 2:]])
                    C = s.rows(
                        "space = ? and id != ? and n > 0 and kind not in ('TEXT', 'MTEXT', 'ATTRIB', 'DIMENSION', 'MULTILEADER', 'LEADER', 'HATCH', 'VIEWPORT') and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ? limit 4000",
                        r["space"],
                        r["id"],
                        b[2] + t,
                        b[0] - t,
                        b[3] + t,
                        b[1] - t,
                    )
                    out["joins"] = [
                        (i, c)
                        for i, e in enumerate(E)
                        for c in C
                        if len(g := s.bare(c)) and p2s(e[None], g).min() < tol
                    ][:12]
            if r["kind"] in (*TEXTS, "MULTILEADER"):
                out["points_at"] = s.tip(r)
            if r["kind"] == "DIMENSION" and x.get("量的兩點"):
                out["between"] = [s.touch(a, r["space"], tol * 2) for a in x["量的兩點"]]
            if r["kind"] not in TEXTS:
                out["texts"] = [
                    c
                    for c in s.near(s.tag(r), max(0.5, 8 * (s.text_h(r["space"]) * s.k)), 60)["hits"]
                    if c["kind"] in TEXTS and c["id"] != r["id"]
                ][:4]
        if r["kind"] in TEXTS and r["space"] == "Model" and (q := s.room(r["x"], r["y"])) and q["area_m2"] < 2000:
            out["room"] = q["area_m2"]
        if r["x"] is not None and r["space"] == "Model":
            out["inside"] = [c for c in s.holds(r["x"], r["y"]) if c["id"] != r["id"]][:3]
        t = r["text"] or next(
            (c["text"] for c in out.get("labels", []) if c["text"]), ""
        )  # 自己沒有字的，用指著它的引線上的代號
        if len(norm(t)) >= 2:
            out["same"] = s.again({**r, "text": t}, {c["id"] for c in out.get("labels", [])})
        if r["kind"] == "INSERT":
            out["count"] = s.I.sql("select count(*) n from obj where kind = 'INSERT' and name = ?", r["name"])[0]["n"]
        return out

    def text_h(s, space):
        h = s.I.sql(
            "select h from obj where space = ? and h > 0 and kind in ('TEXT', 'MTEXT') order by h limit 1 offset (select count(*)/2 from obj where space = ? and h > 0 and kind in ('TEXT', 'MTEXT'))",
            space,
            space,
        )
        return h[0]["h"] if h else 0

    def touch(s, p, space, tol):
        C = s.rows(
            "space = ? and n > 0 and kind not in ('TEXT', 'MTEXT', 'ATTRIB', 'DIMENSION', 'MULTILEADER', 'LEADER', 'HATCH', 'VIEWPORT') and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ? limit 3000",
            space,
            p[0] + tol,
            p[0] - tol,
            p[1] + tol,
            p[1] - tol,
        )
        return next(
            (
                c
                for c in sorted(C, key=lambda c: c["len"] or 1e9)
                if len(g := s.bare(c)) and p2s(np.array([p], float), g).min() <= tol
            ),
            None,
        )

    def holds(s, x, y):
        """包著這一點的範圍，小的在前。"""
        C = s.rows(
            "space = 'Model' and closed = 1 and n > 2 and area > 0 and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ?",
            x,
            x,
            y,
            y,
        )
        return sorted((c for c in C if odd(np.array([[x, y]], float), s.seg(c))[0]), key=lambda c: c["area"])[:5]

    def again(s, r, skip=()):
        """同樣的代號或數字，還寫在哪裡。改一個的時候，這些多半要一起看。"""
        T = [
            t
            for t in dict.fromkeys(re.findall(r"[a-z]{1,4}-?\d+[a-z]?|\d+\.\d+|φ\d+(?!\.?\d)", norm(r["text"])))
            if len(t) >= 2
        ][:4]
        out = []
        for t in T:
            R = [
                c
                for c in (
                    s.equal(float(t))
                    if re.fullmatch(r"\d+\.\d+", t)
                    else [
                        c
                        for c in s.rows("norm like ? limit 400", f"%{t}%")
                        if re.search(rf"(?<![a-z0-9])(?<!\d\.){re.escape(t)}(?![0-9a-z]|\.\d)", c["norm"])
                    ]
                )
                if c["id"] != r["id"]
                and c["id"] not in skip
                and c["parent"] != r["id"]
                and c["id"] != r["parent"]
                and not (c["kind"] == "ATTRIB" and c["parent"])
            ]
            if R:
                out.append((t, R))
        return out

    # ---- 附近、裡面、沿線、量 ----
    def near(s, q, within=3.0, limit=30, kind=None, layer=None):
        p, on = s.place(q, True), layer and s.onlayer(layer)
        if p.get("text") and len(p["rows"]) > 1:  # 同一個名字寫在好幾張圖上：每一處的旁邊都看
            H = {}
            for r in p["rows"][:40]:
                for h in s.near(s.tag(r), within, 10**6, kind, layer)["hits"]:
                    if h["id"] not in H or h["dist_m"] < H[h["id"]]["dist_m"]:
                        H[h["id"]] = h
            me = {r["id"] for r in (*p["rows"], *p["lead"])}
            H = sorted((h for i, h in H.items() if i not in me and h["parent"] not in me), key=lambda h: h["dist_m"])
            return {"of": p["say"], "within": within, "total": len(H), "hits": H[:limit]}
        G = s.shape(p)
        lim = within / s.k
        b = G[:, [0, 2]].min() - lim, G[:, [1, 3]].min() - lim, G[:, [0, 2]].max() + lim, G[:, [1, 3]].max() + lim
        sp = p["rows"][0]["space"] if p["rows"] else "Model"
        me = {r["id"] for r in p["rows"]}
        R = [
            r
            for r in s.rows(
                "space = ? and n > 0 and kind != 'VIEWPORT' and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ?",
                sp,
                b[2],
                b[0],
                b[3],
                b[1],
            )
            if r["id"] not in me
            and r["parent"] not in me
            and (not kind or r["kind"] in kinds(kind))
            and (not on or r["layer"] in on)
        ]
        if not R:
            return {"of": p["say"], "within": within, "total": 0, "hits": []}
        d = gap(G, np.concatenate([s.seg(r) for r in R]))
        d = np.minimum.reduceat(d, np.r_[0, np.cumsum([r["n"] for r in R])[:-1]])
        H = sorted(({**r, "dist_m": fine(float(v) * s.k)} for r, v in zip(R, d) if v <= lim), key=lambda r: r["dist_m"])
        H, parts = whole(H)
        return {"of": p["say"], "within": within, "total": len(H), "parts": parts, "hits": H[:limit]}

    def inside(s, q, limit=60, kind=None, layer=None):
        p, on = s.place(q), layer and s.onlayer(layer)
        inn = s.member(p)
        w = p.get("box") or (p["sheet"]["box"] if "sheet" in p and p["sheet"]["space"] == "Model" else None)
        Q = getattr(inn, "rooms", None)
        if Q:
            B = np.array([q["box"] for q in Q])
            w = [*(B[:, :2].min(0) - 0.4 / s.k), *(B[:, 2:].max(0) + 0.4 / s.k)]
        elif p["rows"]:
            G = s.shape(p)
            w = [G[:, [0, 2]].min(), G[:, [1, 3]].min(), G[:, [0, 2]].max(), G[:, [1, 3]].max()]
        R = [
            r
            for r in s.rows(
                "x is not null and kind != 'VIEWPORT'" + (" and x between ? and ? and y between ? and ?" if w else ""),
                *map(float, (w[0], w[2], w[1], w[3]) if w else ()),
            )
            if (not kind or r["kind"] in kinds(kind)) and (not on or r["layer"] in on) and inn(r)
        ]
        me = {r["id"] for r in p["rows"]}
        R = [r for r in R if r["parent"] not in me or p["rows"] and p["rows"][0]["kind"] == "INSERT"]
        R, parts = whole(R)
        over = []
        if p["rows"] and p["rows"][0]["closed"]:
            G = s.shape(p)
            b = G[:, [0, 2]].min(), G[:, [1, 3]].min(), G[:, [0, 2]].max(), G[:, [1, 3]].max()
            for r in s.rows(
                "space = ? and n > 0 and kind in ('LINE', 'LWPOLYLINE', 'POLYLINE', 'CIRCLE', 'ARC', 'SPLINE', 'INSERT') and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ?",
                p["rows"][0]["space"],
                b[2],
                b[0],
                b[3],
                b[1],
            ):
                if (
                    r["id"] not in me
                    and len(over) < 200
                    and any(cross(G, s.bare(r)[i : i + 2000]).any() for i in range(0, r["n"], 2000))
                ):
                    over.append(r)
        return {
            "of": p["say"],
            "total": len(R),
            "parts": parts,
            "hits": sorted(R, key=lambda r: (r["text"] is None, r["layer"], r["id"]))[:limit],
            "by_layer": Counter(r["layer"] for r in R).most_common(12),
            "crosses": over,
            "rooms": [q["area_m2"] for q in Q or []],
        }

    def trace(s, q, any_layer=False, most=300):
        """從一條線或一個符號出發，端點碰在一起、或碰到同一個小符號（陰井、圓）就算接著。"""
        p = s.place(q)
        if not p["rows"]:
            h = s.near(q, 1.0, 1, kind="線")["hits"]
            p = {"rows": h}
        if not p["rows"]:
            raise Lost("這附近沒有線可以走")
        r = p["rows"][0]
        if s.led(r) and (t := s.tip(r)):
            r = t[0]
        tol = 0.02 / s.k
        lay = r["layer"]
        R = [
            c
            for c in s.rows(
                f"space = ? and n > 0 and kind in {PATHS}" + ("" if any_layer else " and layer = ?"),
                *([r["space"]] if any_layer else [r["space"], lay]),
            )
            if not c["closed"]
        ]
        small = 4 / s.k
        if r["kind"] not in PATHS or r["closed"]:  # 從符號出發：先找碰到它的線
            N = [c for c in s.near(s.tag(r), 0.3, 200, kind="線")["hits"] if not c["closed"]]
            if not N:
                raise Lost(f"{s.name(r)} 旁邊沒有接著的線")
            N.sort(key=lambda c: (c["layer"] != r["layer"], c["dist_m"]))
            lay = N[0]["layer"]
            R = [
                c
                for c in s.rows(
                    f"space = ? and n > 0 and kind in {PATHS}" + ("" if any_layer else " and layer = ?"),
                    *([r["space"]] if any_layer else [r["space"], lay]),
                )
                if not c["closed"]
            ]
            r = N[0]
        E = np.array([[*s.I.seg[c["a"], :2], *s.I.seg[c["a"] + c["n"] - 1, 2:]] for c in R])
        P = E.reshape(-1, 2)
        node = list(range(len(P)))

        def top(i):
            while node[i] != i:
                node[i] = node[node[i]]
                i = node[i]
            return i

        from scipy.spatial import cKDTree

        T = cKDTree(P)
        [node.__setitem__(top(i), top(j)) for i, j in T.query_pairs(tol)]
        sym = {}
        for c in s.rows(
            "space = ? and x0 is not null and (kind = 'INSERT' or n > 0 and (kind = 'CIRCLE' or closed = 1 and kind in ('LWPOLYLINE', 'POLYLINE'))) and x1 - x0 < ? and y1 - y0 < ? and x0 >= ? and x1 <= ? and y0 >= ? and y1 <= ? order by kind != 'INSERT', id",
            r["space"],
            small,
            small,
            P[:, 0].min() - small,
            P[:, 0].max() + small,
            P[:, 1].min() - small,
            P[:, 1].max() + small,
        ):
            m = np.array([(c["x0"] + c["x1"]) / 2, (c["y0"] + c["y1"]) / 2])
            k = [
                i
                for i in T.query_ball_point(m, math.hypot(c["x1"] - c["x0"], c["y1"] - c["y0"]) / 2 + tol)
                if c["x0"] - tol <= P[i, 0] <= c["x1"] + tol and c["y0"] - tol <= P[i, 1] <= c["y1"] + tol
            ]
            for i in k:
                sym.setdefault(i, c)
                node[top(i)] = top(k[0])
        at = defaultdict(list)
        [at[top(i)].append(i // 2) for i in range(len(P))]
        start = next((i for i, c in enumerate(R) if c["id"] == r["id"]), None)
        if start is None:
            raise Lost(f"{s.name(r)} 是圍起來的，沒有起點和終點")
        seen, todo, order = {start}, [start], []
        while todo and len(order) < most:
            i = todo.pop(0)
            order.append(i)
            for n in (top(2 * i), top(2 * i + 1)):
                [(seen.add(j), todo.append(j)) for j in at[n] if j not in seen]
        ends = Counter(n for i in order for n in (top(2 * i), top(2 * i + 1)))
        tips = [n for n, c in ends.items() if c == 1]
        first = next((i for i in order if top(2 * i) in tips or top(2 * i + 1) in tips), order[0])
        cur, used = tips[0] if tips else top(2 * first), set()
        if tips:
            cur = min(tips, key=lambda n: (P[n][0], P[n][1]))
        nodes = {
            n: s.called(P[n], next((sym[i] for i in range(len(P)) if i in sym and top(i) == n), None)) for n in ends
        }
        walk = []
        while True:  # 從一端走到另一端；有分岔就先走長的，剩下的另外列
            nx = max((j for j in at[cur] if j in seen and j not in used), key=lambda j: R[j]["len"] or 0, default=None)
            if nx is None:
                break
            o = top(2 * nx + 1) if top(2 * nx) == cur else top(2 * nx)
            two = [
                j
                for j in at[cur]
                if j in seen
                and j not in used
                and j != nx
                and {top(2 * j), top(2 * j + 1)} == {cur, o}
                and abs((R[j]["len"] or 0) - (R[nx]["len"] or 0)) < 0.03 * (R[nx]["len"] or 1)
            ]
            used.update([nx, *two])
            walk.append({"from": nodes[cur], "row": R[nx], "to": nodes[o], "pair": [s.tag(R[j]) for j in two]})
            cur = o  # 一條溝畫成兩條邊，算一段
        rest = []
        for j in order:
            if j in used:
                continue
            ab = {top(2 * j), top(2 * j + 1)}
            two = [
                i
                for i in order
                if i not in used
                and i != j
                and {top(2 * i), top(2 * i + 1)} == ab
                and abs((R[i]["len"] or 0) - (R[j]["len"] or 0)) < 0.03 * (R[j]["len"] or 1)
            ]
            used.update([j, *two])
            rest.append(
                {
                    "from": nodes[top(2 * j)],
                    "row": R[j],
                    "to": nodes[top(2 * j + 1)],
                    "pair": [s.tag(R[i]) for i in two],
                }
            )
        return {
            "layer": lay,
            "walk": walk,
            "rest": rest,
            "total_m": round(sum(w["row"]["len"] or 0 for w in (*walk, *rest)) * s.k, 3),
            "walk_m": round(sum(w["row"]["len"] or 0 for w in walk) * s.k, 3),
            "forks": [
                nodes[n] for n in ends if len({frozenset((top(2 * j), top(2 * j + 1))) for j in at[n] if j in seen}) > 2
            ],
            "cut": len(order) >= most,
        }

    def called(s, p, sym=None):
        """一個接點叫什麼：指著它的引線、符號的屬性、最近的短字。"""
        t = max(3 * s.text_h("Model"), 0.3 / s.k)
        b = [sym["x0"], sym["y0"], sym["x1"], sym["y1"]] if sym else [*p, *p]
        if sym and sym["text"]:
            return clip(sym["text"], 24)
        for c in s.rows("space = 'Model' and kind = 'MULTILEADER' and extra like '%箭頭%'"):
            if any(
                b[0] - t / 3 <= a[0] <= b[2] + t / 3 and b[1] - t / 3 <= a[1] <= b[3] + t / 3
                for a in json.loads(c["extra"])["箭頭"]
            ):
                return clip(c["text"], 24)
        for i, L in s.leads()[0].items():
            if any(b[0] - t / 3 <= l["x"] <= b[2] + t / 3 and b[1] - t / 3 <= l["y"] <= b[3] + t / 3 for l in L):
                return clip(s.get(i)["text"], 24)
        C = [
            (max(c["x0"] - b[2], b[0] - c["x1"], c["y0"] - b[3], b[1] - c["y1"], 0), c["text"])
            for c in s.rows(
                "space = 'Model' and kind in ('TEXT', 'MTEXT', 'ATTRIB') and text is not null and length(text) < 30 and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ?",
                b[2] + t,
                b[0] - t,
                b[3] + t,
                b[1] - t,
            )
        ]
        return clip(min(C)[1], 24) if C else pt(*p)

    def drawn(s, F):
        """跟這個字有關的圖層上，畫在模型裡的線。F 是 find 的結果。"""
        no = ("文字", "尺寸", "圖框、圖簽", "表格", "填充", "軸線")
        L = [l["layer"] for l in F["layers"] if l["is"] not in no]
        return (
            s.rows(
                f"layer in ({', '.join('?' * len(L))}) and space = 'Model' and vis = 1 and n > 0 and kind in ('LINE', 'LWPOLYLINE', 'POLYLINE', 'ARC', 'CIRCLE', 'ELLIPSE', 'SPLINE') limit 5000",
                *L,
            )
            if L
            else []
        )

    def ways(s, p):
        """量的時候要用哪些東西：引線指著的優先，再來是同名圖層上的線，最後才是寫著字的地方。"""
        aim, lay = p.get("aim"), p.get("lay")
        return (
            ([{**p, "rows": aim}] if aim and len(aim) < len(p["rows"]) else [])
            + ([{**p, "rows": lay}] if lay else [])
            + [p]
        )

    def owner(s, p, e):
        """量到的那一點是哪個物件的。東西太多就不找。"""
        if not p["rows"] or len(p["rows"]) > 400:
            return None
        P = np.array([e], float)
        return min(p["rows"], key=lambda r: p2s(P, G).min() if len(G := s.body(r)) else math.inf)

    def size(s, q):
        """「滯洪池多大」：圖上寫的和畫出來的都給，兩邊對不上才看得出來。"""
        F = s.find(q, limit=400)
        W = {norm(q)} | {w for w in map(norm, F["words"]) if not re.search(r"[a-z]\d", w)}  # B1 是地下室，也是陰井
        T = [r for r in F["hits"] if r["vis"] and r["text"] and r["kind"] in (*TEXTS, "MULTILEADER", "INSERT")]
        said, tables, names, near = [], [], [], {}

        def sizes(space):  # 寫著大小的短字，一張圖只查一次：同樣的名字有四百個的時候，一個一個查要半分鐘
            if space not in near:
                L = [
                    t
                    for t in s.rows(
                        "space = ? and vis = 1 and kind in ('TEXT', 'MTEXT', 'ATTRIB') and y is not null and x0 is not null and length(text) <= 40",
                        space,
                    )
                    if SIZE.search(t["text"])
                ]
                near[space] = L, np.array([[t["y"], t["x0"], t["x1"]] for t in L], float).reshape(-1, 3)
            return near[space]

        for r in T:
            own = [l.strip() for l in re.split(r"[\n。；;]", r["text"]) if SIZE.search(l)]
            if len(r["text"]) > 60:  # 長的說明只挑提到它的那幾句
                own = [l for l in own if any(w in norm(l) for w in W)]
            elif own:
                own = [r["text"].strip()]
            if not own and len(r["text"]) <= 24 and r["rank"] < 3 and r["x0"] is not None:
                names.append(r)
                if re.search("表|計算|檢核|檢討", r["text"]):
                    tables.append(r["text"].strip())
                h = r["h"] or r["y1"] - r["y0"]
                L, A = sizes(r["space"])
                hit = (
                    (A[:, 0] >= r["y"] - 4.5 * h)
                    & (A[:, 0] <= r["y"] + 1.2 * h)
                    & (A[:, 1] <= r["x1"] + 3 * h)
                    & (A[:, 2] >= r["x0"])
                )
                own = [  # 名字和大小常常是分開的兩行字
                    f"{r['text'].strip()} {L[i]['text'].strip()}" for i in np.flatnonzero(hit) if L[i]["id"] != r["id"]
                ][:2]
            said += [{"id": s.tag(r), "text": "；".join(own[:3]), "where": s.where(r)}] if own else []
        R = s.drawn(F)
        R += [
            r
            for r in s.place(q, True).get("aim", [])
            if r["kind"] in (*PATHS, "CIRCLE") and r["id"] not in {x["id"] for x in R}
        ]
        drawn, lines = [], defaultdict(lambda: [0, 0.0])
        big = {r["id"] for r in sorted(R, key=lambda r: -(r["area"] or 0))[:60]}  # 好幾千塊的時候，只有大的才說在哪裡
        for r in R:
            if r["area"] and r["closed"]:
                k = s.warp(r["x"], r["y"]) or 1
                drawn.append(
                    {
                        "id": s.tag(r),
                        "layer": r["layer"],
                        "area_m2": fine(r["area"] * s.k**2 / k),
                        "box_m": [fine((r["x1"] - r["x0"]) * s.k), fine((r["y1"] - r["y0"]) * s.k / k)],
                        "where": s.where(r) if r["id"] in big else "",
                    }
                    | ({"warp": k} if k != 1 else {})
                )
            elif r["len"]:
                g = lines[r["layer"]]
                g[0], g[1] = g[0] + 1, g[1] + r["len"] * s.k
        m2 = {
            x["id"]: float(v[0])
            for x in said
            if (v := re.findall(r"(\d+(?:\.\d+)?)\s*(?:m[²2]|㎡|平方公尺)", x["text"]))
        }
        if m2:  # 寫 5.64 m² 的樓梯，圖層上那些 0.02 m² 的小方塊是符號
            drawn = [x for x in drawn if x["area_m2"] > 0.05 * min(m2.values())]
        rooms = []
        for r in names[:4] if not drawn else []:
            if r["space"] == "Model" and (m := s.room(r["x"], r["y"])):
                a, w = m["area_m2"], m2.get(s.tag(r))
                rooms.append(
                    {"id": s.tag(r), "text": r["text"].strip(), "area_m2": a, "where": s.where(r)}
                    | ({"wrote_m2": w} if w and abs(a / w - 1) > 0.15 else {})
                )
        if not (said or drawn or lines or rooms):
            raise Lost(
                f"「{q}」圖上有 {len(T)} 處，但沒有寫多大，也找不到它的線。用 what 看它在哪，再用 look 看"
                if T
                else f"找不到「{q}」" + (f"，最像的是{'、'.join(f'「{x}」' for x in w)}" if (w := s.like(q)) else "")
            )
        return {
            "a": f"「{q}」",
            "said": said,
            "drawn": sorted(drawn, key=lambda x: -x["area_m2"]),
            "lines": [{"layer": l, "n": n, "len_m": fine(m)} for l, (n, m) in lines.items()],
            "rooms": rooms,
            "tables": list(dict.fromkeys(tables)),
        }

    def measure(s, a, b=None):
        if b is None and not re.match(r"\s*(#|軸[:：]|-?\d+(\.\d+)?\s*,)|.*(@|\.png)", a):
            return s.size(a)
        p = s.place(a, b is not None)
        out = {"a": p["say"]}
        r = p["rows"][0] if p["rows"] else None
        if r is not None and b is None:
            out |= {
                "len_m": r["len"] * s.k if r["len"] else None,
                "area_m2": r["area"] * s.k**2 if r["area"] else None,
                "box_m": [(r["x1"] - r["x0"]) * s.k, (r["y1"] - r["y0"]) * s.k] if r["x0"] is not None else None,
            }
            if r["space"] == "Model" and r["x"] is not None and (k := s.warp(r["x"], r["y"])):
                G, z = s.seg(r), s._zoom
                out |= {"warp": k, "real": {}}
                if r["len"] and len(G):
                    out["real"]["len_m"] = float(np.hypot(G[:, 2] - G[:, 0], (G[:, 3] - G[:, 1]) / k).sum() * s.k * z)
                if r["area"]:
                    out["real"]["area_m2"] = r["area"] * s.k**2 / k * z * z
                if r["x0"] is not None:
                    out["real"]["box_m"] = [out["box_m"][0] * z, out["box_m"][1] / k * z]
            return out
        if b is None:
            raise Lost("量距離要給兩個位置")
        q = s.place(b, True)
        sp = [
            {r["space"] for r in x["rows"]} or {x["sheet"]["space"] if "sheet" in x and "box" not in x else "Model"}
            for x in (p, q)
        ]
        if not sp[0] & sp[1]:
            w = next(x["say"] for x, y in zip((p, q), sp) if "Model" not in y)
            raise Lost(f"{w} 只寫在圖紙上，跟模型裡的東西不能量距離。用 find 找它在模型裡的線，再用編號量")
        got = None
        for x, y in ((x, y) for x in s.ways(p) for y in s.ways(q)):  # 先用引線指著的東西，不同張圖才退回用字的位置
            A, B = s.shape(x), s.shape(y)
            d, u, v = nearest(A, B)
            m, n = s.on(*u), s.on(*v)
            apart = bool(m and n and not m & n)
            if got is None or not apart:
                got = A, B, d, u, v, apart, x, y
            if not apart:
                break
        A, B, d, u, v, apart, p, q = got
        hit = bool(
            any(
                cross(A[i : i + 300], B[j : j + 5000]).any()
                for i in range(0, len(A), 300)
                for j in range(0, len(B), 5000)
            )
        )
        out |= {
            "b": q["say"],
            "dist_m": 0.0 if hit else fine(d * s.k, 4),
            "crosses": hit,
            "from": u.tolist(),
            "to": v.tolist(),
            "dx_m": fine(float(v[0] - u[0]) * s.k, 4),
            "dy_m": fine(float(v[1] - u[1]) * s.k, 4),
            "used": [s.line(o) if (o := s.owner(z, e)) else None for z, e in ((p, u), (q, v))],
        }
        if hit and not apart:
            out["levels"] = s.over(p, q, A, B)
        if apart:
            out["apart"] = True
        elif k := s.warp(*u) or s.warp(*v):
            dx, dy = float(v[0] - u[0]) * s.k * s._zoom, float(v[1] - u[1]) * s.k / k * s._zoom
            out |= {"warp": k, "real": {"dy_m": round(dy, 4), "dist_m": round(math.hypot(dx, dy), 4)}}
            out["real"] |= {"dx_m": round(dx, 4)} if s._zoom > 1 else {}
        z = [x["rows"][0]["z"] if x["rows"] else None for x in (p, q)]
        if None not in z and d:
            out |= {"dz": z[1] - z[0], "slope": (z[1] - z[0]) / (d * s.k)}
        return out

    def over(s, p, q, A, B):
        """兩條線在平面上交叉：上下隔多少。印在剖面、縱斷面裡的，直的就是高低，不用再算。"""
        import depth

        X = depth.crossing(A, B)
        if not X or depth.upright(s, X[0]):
            return None
        on = lambda R: sorted((r for r in R if r["n"]), key=lambda r: p2s(np.array([X[0]], float), s.bare(r)).min())
        a, b = on(p["rows"]), on(q["rows"])
        return (
            depth.between(s, a[:3], b[0], X[0]) if a and b and all(depth.linear(s, r) for r in (a[0], b[0])) else None
        )

    # ---- 表格 ----
    def table(s, q):
        """圖上用線畫的表：先找框線，再把字放回格子裡。沒有格線、只是排整齊的，照字的位置讀。給表名、表裡的任何一個字，或一個框。"""
        p = s.place(q)
        sp = p["rows"][0]["space"] if p["rows"] else p["sheet"]["space"] if "sheet" in p else "Model"
        best = None
        for r in p["rows"][:6] or [None]:
            b = (
                p.get("box") or (p["sheet"]["box"] if "sheet" in p else None)
                if r is None
                else [r["x0"], r["y0"], r["x1"], r["y1"]]
            )
            h = (r["h"] if r and r["h"] else s.text_h(sp)) or 1
            t = s._table(sp, b, h, r is None)
            if t and (best is None or len(t["cells"]) > len(best["cells"])):
                best = t
        # 沒有格線的表，框到的會是圖框：表名那一格裡塞了好幾行字
        r = next((r for r in p["rows"][:6] if r["text"]), None)
        crowd = best and r and max((len(v) for v in best["cells"].values() if r["id"] in v), default=0)
        frame = crowd and crowd >= 5 and crowd > 0.5 * sum(map(len, best["cells"].values()))
        if r and r["h"] and (not best or frame) and (t := s._listed(r)):
            return t
        if frame:
            raise Lost(f"{p['say']} 不在表格裡，它外面只有圖框。要看那一塊寫什麼，用 look 或 near")
        if not best:
            raise Lost(f"{p['say']} 附近找不到表格，用線畫的、排整齊的都沒有")
        return best

    def _listed(s, r):
        """沒有格線的表：一行一行對齊的字。表名是上面比較大的那個字；給的是表裡的字，就往上找表名。"""
        T = [
            t
            for t in s.rows(
                "space = ? and text is not null and n > 0 and kind in ('TEXT', 'MTEXT') and vis = 1", r["space"]
            )
            if t["h"] and "\n" not in t["text"].strip()
        ]
        mid = lambda t: (t["y0"] + t["y1"]) / 2
        T.sort(key=lambda t: -mid(t))
        near = lambda a, b, h: a["x0"] < b["x1"] + 30 * h and b["x0"] < a["x1"] + 30 * h

        def lines(top, h):
            """從 top 往下，一行一行，遇到大字或空太多就停。"""
            out, y, step = [], mid(top), None
            for t in T:
                if t["id"] == top["id"] or mid(t) >= mid(top) - 0.5 * h or not near(t, top, h):
                    continue
                if out and abs(mid(t) - y) < 0.5 * h:
                    out[-1].append(t)
                    continue
                gap = y - mid(t)
                if t["h"] > 1.15 * h or gap > (4.5 * h if step is None else 1.7 * step):
                    break
                step = gap if out else None
                out.append([t])
                y = mid(t)
            return out

        small = lambda t: next((u["h"] for u in T if mid(u) < mid(t) - 0.3 * t["h"] and near(u, t, t["h"])), t["h"])
        head = r if small(r) < 0.9 * r["h"] else None
        if not head:  # 給的是表裡的字：往上最近、比較大的那個
            up = [t for t in T if mid(t) > mid(r) and t["h"] > 1.15 * r["h"] and near(t, r, r["h"])]
            head = up[-1] if up else None
        if not head:
            return None
        h = small(head)
        L = lines(head, h)
        if not any(r["id"] == t["id"] for x in ([head], *L) for t in x):
            return None
        if len(L) < 2:
            return None
        k, c = Counter(map(len, L)).most_common(1)[0]
        if k >= 2 and c >= 0.6 * len(L):  # 大多數的行都一樣多格，照順序就是欄
            full = [sorted(l, key=lambda t: t["x0"]) for l in L if len(l) == k]
            X = [(min(l[j]["x0"] for l in full), max(l[j]["x1"] for l in full)) for j in range(k)]
        else:  # 不一樣多，看左邊對齊在哪
            G = []
            for t in sorted((t for l in L for t in l), key=lambda t: t["x0"]):
                if not G or t["x0"] - G[-1][-1]["x0"] > 1.2 * h:
                    G.append([])
                G[-1].append(t)
            X = [(min(t["x0"] for t in g), max(t["x1"] for t in g)) for g in G if len(g) >= max(2, 0.4 * len(L))]
        if len(X) < 2:
            return None
        rows, cells = [], {}
        for i, l in enumerate(L):
            q = [[] for _ in X]
            for t in sorted(l, key=lambda t: t["x0"]):
                m = (t["x0"] + t["x1"]) / 2
                j = min(range(len(X)), key=lambda j: (max(X[j][0] - m, m - X[j][1], 0), abs(t["x0"] - X[j][0])))
                q[j].append(t["text"].strip())
                cells.setdefault(f"{i},{j}", []).append(t["id"])
            rows.append([" ".join(c) for c in q])
        A = [t for l in L for t in l]
        return {
            "title": head["text"],
            "rows": rows,
            "cells": cells,
            "box": [
                min(t["x0"] for t in A),
                min(t["y0"] for t in A),
                max(t["x1"] for t in A),
                max(head["y1"], *(t["y1"] for t in A)),
            ],
            "space": r["space"],
            "loose": True,
        }

    def ruled(s, sp):
        """這個空間裡畫得出表格的線，一次讀好：(外框 4 欄, [(從第幾條, 幾條)])。一個字一個字問是不是在表格裡，才不會每次都掃整張圖。"""
        if sp not in s._ruled:
            L = s.I.db.execute(
                "select x0, y0, x1, y1, a, n from obj where space = ? and n > 0 and kind in ('LINE', 'LWPOLYLINE', 'POLYLINE', 'INSERT') and x0 is not null",
                (sp,),
            ).fetchall()
            s._ruled[sp] = np.array([l[:4] for l in L], float).reshape(-1, 4), [l[4:] for l in L]
        return s._ruled[sp]

    def _table(s, sp, b, h, whole):
        pad = 0 if whole else 60 * h
        B, at = s.ruled(sp)
        near = (B[:, 0] <= b[2] + pad) & (B[:, 2] >= b[0] - pad) & (B[:, 1] <= b[3] + pad) & (B[:, 3] >= b[1] - pad)
        if not near.any():
            return None
        S = np.concatenate([s.I.seg[a : a + n] for a, n in (at[i] for i in np.flatnonzero(near))])
        c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        far = lambda x0, y0, x1, y1: max(x0 - c[0], c[0] - x1, y0 - c[1], c[1] - y1, 0)
        G = [(far(*box), hh, vv, box) for hh, vv, box in s._frames(S, h)]
        G = [g for g in G if g[0] < 14 * h]
        return s._cells(sp, h, *min(G, key=lambda g: g[0])[1:]) if G else None

    @staticmethod
    def _frames(S, h):
        """這些線段裡，碰在一起的橫線和直線算同一張表：[(橫線, 直線, 外框)]。h 是字高，長短和碰不碰得到都跟它比。"""
        dx, dy = abs(S[:, 2] - S[:, 0]), abs(S[:, 3] - S[:, 1])
        e = 0.05 * h
        H = S[(dy < e) & (dx > 2 * h)]
        V = S[(dx < e) & (dy > 0.8 * h)]
        if len(H) < 3 or len(V) < 2:
            return []
        H = np.c_[(H[:, 1] + H[:, 3]) / 2, np.minimum(H[:, 0], H[:, 2]), np.maximum(H[:, 0], H[:, 2])]
        V = np.c_[(V[:, 0] + V[:, 2]) / 2, np.minimum(V[:, 1], V[:, 3]), np.maximum(V[:, 1], V[:, 3])]
        e = 0.3 * h
        n = len(H)
        par = list(range(n + len(V)))  # 碰在一起的橫線和直線算同一張表

        def top(i):
            while par[i] != i:
                par[i] = par[par[i]]
                i = par[i]
            return i

        for j, (x, y0, y1) in enumerate(V):
            for i in np.flatnonzero(
                (H[:, 0] >= y0 - e) & (H[:, 0] <= y1 + e) & (H[:, 1] <= x + e) & (H[:, 2] >= x - e)
            ):
                par[top(n + j)] = top(i)
        G, out = defaultdict(list), []
        [G[top(i)].append(i) for i in range(n + len(V))]
        for g in G.values():
            hh, vv = H[[i for i in g if i < n]], V[[i - n for i in g if i >= n]]
            if len(hh) >= 3 and len(vv) >= 2:
                out.append((hh, vv, (hh[:, 1].min(), hh[:, 0].min(), hh[:, 2].max(), hh[:, 0].max())))
        return out

    def _cells(s, sp, h, hh, vv, box):
        """框線 → 一格一格的字。"""
        e = 0.3 * h
        uniq = lambda v: [float(a[0]) for a in np.split(np.sort(v), np.flatnonzero(np.diff(np.sort(v)) > e) + 1)]
        X, Y = uniq(np.r_[vv[:, 0], box[0], box[2]]), uniq(hh[:, 0])[::-1]
        T = s.rows(
            "space = ? and text is not null and kind in ('TEXT', 'MTEXT', 'ATTRIB') and x0 >= ? and x1 <= ? and y0 >= ? and y1 <= ?",
            sp,
            box[0] - h,
            box[2] + h,
            box[1] - h,
            box[3] + h,
        )
        cells = defaultdict(list)
        wall = lambda x, y: bool(((abs(vv[:, 0] - x) < e) & (vv[:, 1] <= y + e) & (vv[:, 2] >= y - e)).any())
        for t in T:
            x, y = (t["x0"] + t["x1"]) / 2, (t["y0"] + t["y1"]) / 2
            i, j = sum(y < v for v in Y) - 1, sum(x > v for v in X) - 1
            if not (0 <= i < len(Y) - 1 and 0 <= j < len(X) - 1):
                continue
            while j > 0 and not wall(X[j], y):
                j -= 1  # 合併的格子，算在最左邊那格
            cells[i, j].append((-t["y1"], t["x0"], t["text"].replace("\n", " "), t["id"]))
        many = sum(map(len, cells.values()))
        told = lambda C: (
            f"（圖面，{len(C)} 個字）"
            if len(C) >= 12 and len(C) > 0.4 * many  # 圖框最大那一格是圖，不是表的內容
            else " ".join(q[2] for q in sorted(C))
        )
        rows = [[told(cells.get((i, j), [])) for j in range(len(X) - 1)] for i in range(len(Y) - 1)]
        keep = [j for j in range(len(X) - 1) if any(r[j] for r in rows)]
        line = [i for i, r in enumerate(rows) if any(r)]
        rows = [[rows[i][j] for j in keep] for i in line]
        if len(rows) < 2 or len(keep) < 2:
            return None
        up = s.rows(
            "space = ? and kind in ('TEXT', 'MTEXT') and text is not null and y0 >= ? and y0 <= ? and x1 >= ? and x0 <= ? order by y0 limit 12",
            sp,
            box[3],
            box[3] + 6 * h,
            box[0],
            box[2],
        )
        said = [u for u in up if re.search(r"[\u3400-\u9fff]{2}|[A-Za-z]{4}", u["text"])] or up[
            :1
        ]  # 表名旁邊的圖號「D-04」不是表名
        title = min(said, key=lambda u: (round((u["y0"] - box[3]) / (2 * h)), -(u["h"] or 0)))["text"] if said else ""
        if re.search(r"圖\s*$|(?i:PLAN|SECTION|ELEVATION)\s*$", title):  # 上面剛好是一張圖的圖名
            title = ""
        first = 0
        if not title and len(rows) > 2 and sum(map(bool, rows[0])) == 1 and sum(map(bool, rows[1])) > 1:
            title, first = next(filter(None, rows[0])), 1  # 表名寫在第一列，整列併成一格
        return {
            "title": title,
            "rows": rows[first:],
            "cells": {  # 空的列和欄拿掉了，編號要跟著 rows 走
                f"{line.index(i) - first},{keep.index(j)}": [q[3] for q in v]
                for (i, j), v in cells.items()
                if i in line[first:] and j in keep
            },
            "box": list(map(float, box)),
            "space": sp,
        }

    def tables(s):
        """圖上用線畫的表，全部找出來，不用先知道表名。標題欄、平面圖上剛好圍成格子的線不算。"""
        if s._tables is not None:
            return s._tables
        s._tables = []
        for (sp,) in s.I.db.execute("select distinct space from obj where text is not null and ref is null").fetchall():
            T = s.I.db.execute(
                "select h, (x0 + x1) / 2, (y0 + y1) / 2 from obj where space = ? and h > 0 and vis = 1 and ref is null and kind in ('TEXT', 'MTEXT', 'ATTRIB') and x0 is not null",
                (sp,),
            ).fetchall()
            _, at = s.ruled(sp)
            if len(T) < 4 or not at:
                continue
            T = np.array([tuple(t) for t in T], float)
            S = np.concatenate([s.I.seg[a : a + n] for a, n in at])
            S = S[(abs(S[:, 2] - S[:, 0]) < 0.05 * T[:, 0].max()) ^ (abs(S[:, 3] - S[:, 1]) < 0.05 * T[:, 0].max())]
            if len(S) > 40000:
                s.untabled = True  # 太大，一張一張找要很久
                continue
            sizes = []
            for h in np.sort(T[:, 0]):  # 差不多大的字算同一種，一種找一次
                if not sizes or h > 1.35 * sizes[-1]:
                    sizes.append(float(h))
            for h in sizes[:8]:
                for hh, vv, box in s._frames(S, h):
                    x0, y0, x1, y1 = box
                    n = int(((T[:, 1] > x0) & (T[:, 1] < x1) & (T[:, 2] > y0) & (T[:, 2] < y1)).sum())
                    if n < 4 or any(
                        t["space"] == sp and max(abs(a - b) for a, b in zip(t["box"], box)) < 2 * h for t in s._tables
                    ):
                        continue
                    if (t := s._cells(sp, h, hh, vv, box)) and s._real(t):
                        s._tables.append(t)
        s._tables.sort(key=lambda t: (t["space"] == "Model", -t["box"][3], t["box"][0]))
        return s._tables

    @staticmethod
    def _real(t):
        """是真的表：大半的格子有字，一格只有一兩個字，也不是圖框的標題欄。"""
        n = [len(v) for v in t["cells"].values()]
        full = [sum(map(bool, r)) / len(r) for r in t["rows"]]
        said = " ".join(c for r in t["rows"] for c in r)
        title = sum(
            w in said.replace(" ", "")
            for w in ("工程名稱", "圖名", "圖號", "比例", "設計", "繪圖", "審核", "校核", "日期", "業主")
        )
        return (
            len(n) >= 4
            and len(n) >= 0.45 * len(t["rows"]) * len(t["rows"][0])
            and sum(k > 4 for k in n) <= 0.2 * len(n)
            and max(full) == 1
            and sum(bool(re.search(r"[^\W\d_]", c)) for r in t["rows"] for c in r)
            > 1  # 全是數字的：標高排成兩欄，不是表
            and sum(p >= 0.5 for p in full) >= 0.6 * len(full)
            and title < 3
        )

    # ---- 全圖 ----
    def map(s, q=None):
        L = s.layers()
        n = s.I.sql("select count(*) n, sum(parent is null) t from obj")[0]
        kinds = Counter(
            {
                ZH.get(r["kind"], r["kind"]): r["n"]
                for r in s.I.sql("select kind, count(*) n from obj where parent is null group by 1")
            }
        )
        out = {
            "file": s.m["file"],
            "mb": round(s.m["bytes"] / 1e6, 1),
            "sha": s.m["sha"][:12],
            "version": s.m["version"],
            "unit": s.m["unit"],
            "why_unit": s.m["why_unit"],
            "objects": n["n"],
            "top": n["t"],
            "kinds": kinds.most_common(8),
            "domain": s.D.name
            + (
                ""
                if s.D.picked
                else "（圖上的字像，沒有人選過）"
                if len(s.D.ids) > 1
                else "（認不出是哪一種圖，只做共通的檢查；知道的話加 --domain）"
            ),
            "sheets": [],
            "layers": defaultdict(list),
            "odd": [],
        }
        for sh in s.sheets:
            if q and s.sheet(q) is not sh:
                continue
            if (
                sh["space"] != "Model"
                and not sh["views"]
                and not s.I.sql("select 1 from obj where space = ? limit 1", sh["name"])
            ):
                continue  # 空的配置
            if sh["space"] == "Model":
                inn = "space = 'Model' and x between ? and ? and y between ? and ?"
                a = (sh["box"][0], sh["box"][2], sh["box"][1], sh["box"][3])
            else:
                inn, a = "space = ?", (sh["name"],)
            T = s.I.sql(
                f"select text, h from obj where {inn} and text is not null and kind in ('TEXT', 'MTEXT', 'ATTRIB', 'INSERT') and length(text) between 2 and 60 order by h desc limit 60",
                *a,
            )
            v = [f"1:{n:.0f}" if abs(n - round(n)) < 0.02 else f"1:{n:.1f}" for n in s.scales(sh)]
            if sh["space"] == "Model" and (sh["paper"] or sh["sure"]):
                v = [
                    f"像{' ' + sh['paper'] if sh['paper'] else '是'} 1:{sh['scale']}"
                    + ("" if sh["sure"] else "（沒把握）")
                ]
            w = sh["box"]
            out["sheets"].append(
                {
                    "name": sh["name"],
                    "title": sh.get("title") or [],
                    "n": s.I.sql(f"select count(*) n from obj where {inn}", *a)[0]["n"],
                    "size": [
                        round(d * (s.k if sh["space"] == "Model" else sh["mm"]), 1) for d in (w[2] - w[0], w[3] - w[1])
                    ],
                    "scales": list(dict.fromkeys(v)),
                    "box": w,
                    "says": list(dict.fromkeys(clip(t["text"], 18) for t in T))[:8],
                }
            )
        for l, i in L.items():
            out["layers"][i["is"]].append((l, i["n"], i["sure"], i["on"]))
        for name, x in s.m["xref"].items():
            out["odd"].append(
                f"外部參照 {name}（{x['path']}）讀進來了" if x["file"] else xrefs.missing(s.I.path, name, x["path"])
            )
        if saw := s.m.get("unit_saw"):
            wrote = f"檔案寫的是{s.m['unit_said']}，" if s.m["unit_said"] else ""
            out["odd"].append(f"單位照指定的：{s.m['unit']}（{wrote}程式自己看是{saw}）")
        elif s.m["unit"] == "不知道":
            out["odd"].append("**單位判斷不出來，下面的公尺都不能信**。看圖知道是什麼的話，加 --unit 公釐")
        elif (said := s.m["unit_said"]) and said != s.m["unit"]:
            out["odd"].append(
                f"**檔案寫的單位是{said}，看起來是{s.m['unit']}**，下面照{s.m['unit']}算。開始畫之前要問清楚"
            )
        if s.m.get("page"):
            out["odd"].append(f"**{s.paper()}**")
        elif s.m["unit"] in ("英呎", "英吋"):
            out["odd"].append(f"圖是用{s.m['unit']}畫的，下面的長度和面積都換算成公制了，圖上的字照原文")
        if h := s.I.sql("select handle from obj where extra like '%壞座標%'"):
            out["odd"].append(
                f"{len(h)} 個物件的座標是壞的（不是數字），畫不出來：{'、'.join(dict.fromkeys('#' + x['handle'] for x in h[:8]))}"
            )
        if u := s.I.sql(
            "select kind, count(*) n from obj where extra like '%不認得%' or extra like '%讀不出來%' group by 1"
        ):
            out["odd"].append("讀不出內容的物件：" + "、".join(f"{x['kind']} {x['n']}" for x in u))
        if h := s.I.sql("select count(*) n from obj where kind = 'DIMENSION' and extra like '%手打的字%'")[0]["n"]:
            out["odd"].append(
                f"{h} 個標註的數字是手打的，不會跟著圖變：find --kind 標註，或 sql 查 extra like '%手打%'"
            )
        if s.m.get("far"):
            out["odd"].append(f"{s.m['far']} 條線離圖很遠")
        if not q:
            import things

            out["things"] = things.brief(s, T := s.things())
            seen = {tight(g["name"]) for g in T["figs"]}  # 下面會列小圖，上面就不用再寫一次
            for x in out["sheets"]:
                x["says"] = [t for t in x["says"] if tight(t) not in seen and tight(t) not in tight(x["name"])]
        if h := [l for l, i in L.items() if not i["on"]]:
            out["odd"].append(f"關著或凍結的圖層 {len(h)} 個：{'、'.join(h[:5])}")
        inner = "space = 'Model' and vis = 1 and parent is null and ref is null and x is not null"
        if o := sum(not s.block(r["x"], r["y"]) for r in s.unseen(s.rows(inner))) if s.views else 0:
            out["odd"].append(f"模型裡有 {o} 個物件印不出來（在每個視埠外面，或圖層在視埠裡凍結）")
        L = [b["box"] for b in s.sheets if b["space"] == "Model"]
        if L and not s.views and (h := s.rows(inner + " and x0 is not null")):
            C = np.array([((r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2) for r in h])
            away = [r for r, no in zip(h, ~np.any([((C >= b[:2]) & (C <= b[2:])).all(1) for b in L], 0)) if no]
            if away:
                t = [f"「{' '.join(r['text'].split())[:16]}」" for r in away if r["text"]][:4]
                out["odd"].append(
                    f"有 {len(away)} 個東西在圖框外面，沒有算進任何一塊圖"
                    + (f"，裡面有字：{'、'.join(t)}" if t else "")
                )
        for i, n in s.m.get("unseen", ()):
            out["odd"].append(
                f"**看起來還有 {n} 張圖的圖框沒認到**：框外面有 {n} 份圖簽的字"
                if not i
                else f"**第 {i} 塊裡看起來有 {n} 張圖**：圖簽的字有 {n} 份，圖框沒有全部認到"
            )
            out["odd"][-1] += "。用 look 看過，把框寫進 case.toml 的 [frames]"
        if s._bub:
            out["axes"] = [
                f"{'直' if b['dir'] == 'V' else '橫'}：{'、'.join(t for _, t in b['ticks'][:14])}" for b in s._bub[:6]
            ]
        return out


# ---------------- 切小圖 ----------------
def pixel(png, x, y):
    """小圖上的一點 → 圖的坐標。換算寫在 PNG 裡，檔案自己帶著。"""
    from PIL import Image

    t = Image.open(png).info.get("cad")
    if not t:
        raise Lost(f"{png} 不是 look 切出來的")
    for b in reversed(json.loads(t)["panes"]):
        if b["at"][0] <= x <= b["at"][2] and b["at"][1] <= y <= b["at"][3]:
            m = b["back"]
            return m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5]
    raise Lost("這一點不在圖的範圍裡")


ACI = {
    1: (215, 0, 0),
    2: (150, 130, 0),
    3: (0, 140, 0),
    4: (0, 140, 150),
    5: (0, 0, 220),
    6: (190, 0, 190),
    7: (0, 0, 0),
    8: (110, 110, 110),
    9: (140, 140, 140),
}


def ink(c):
    if c in ACI:
        return ACI[c]
    if not 10 <= c <= 249:
        return (90, 90, 90)
    import colorsys

    h, v = (c // 10 - 1) / 24, (1, 0.8, 0.6, 0.5, 0.3)[c % 10 // 2]
    r = colorsys.hsv_to_rgb(h, 0.5 if c % 2 else 1, v)
    k = min(1, 0.62 / max(0.299 * r[0] + 0.587 * r[1] + 0.114 * r[2], 0.01))
    return tuple(int(255 * x * k) for x in r)


def window(v):
    """這個視埠照到模型的哪一塊：四個角的坐標。"""
    t, s, b = math.radians(v["twist"]), v["scale"], v["box"]
    c, n, (tx, ty) = math.cos(t), math.sin(t), v["target"][:2]
    out = []
    for x, y in ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])):
        p = (x - (b[0] + b[2]) / 2) / s + v["center"][0] + c * tx - n * ty
        q = (y - (b[1] + b[3]) / 2) / s + v["center"][1] + n * tx + c * ty
        out.append((c * p + n * q, c * q - n * p))
    return out


def look(R, q=None, mark=(), px=1092, out=None, pad=None, gray=False, edges=False):
    """切一張小圖。q 是位置（不給就是全圖）；給圖名就照圖紙的樣子畫。mark 的每一個會標上紅色號碼。edges：模型上畫出每個視埠的邊（藍色虛線）。"""
    from PIL import Image, ImageChops, ImageDraw
    from PIL.PngImagePlugin import PngInfo
    from base_map import font
    from ezdxf_fix import small

    p = R.place(q) if q else None
    sh = p["sheet"] if p and "sheet" in p else None
    M = [r for m in mark for r in R.place(m)["rows"][:40]]
    if not M and p and p["rows"]:
        M = p["rows"][:40]
    if sh and sh["space"] != "Model" or p and p["rows"] and p["rows"][0]["space"] != "Model":
        name = sh["name"] if sh else p["rows"][0]["space"]
        sh = next(x for x in R.sheets if x["name"] == name)
        box = p.get("paper") or sh["box"] if not p["rows"] else around(R, p, pad or 15, 1)
        panes = [(name, None)] + [(name, v) for v in sh["views"]]
    else:
        box = R.m["extent"] if p is None else sh["box"] if sh else around(R, p, pad if pad is not None else None, R.k)
        panes = [("Model", None)]
    w, h = max(box[2] - box[0], 1e-9), max(box[3] - box[1], 1e-9)
    edge = 34
    z = 2
    k = min((px - edge) / w, (px * 0.75 - edge if w > h else px - edge) / h)
    W, H = int(w * k), int(h * k)
    im = Image.new("RGB", ((W + edge) * z, (H + edge) * z), "white")
    d = ImageDraw.Draw(im)
    info = []
    lay = R.m["layers"]
    low = {n.lower(): v for n, v in lay.items()}
    fonts = {}
    seg = R.I.seg

    def draw(space, v):
        """一個視埠（或模型本身）。A 是坐標 → 像素。"""
        if v is None:
            A = np.array([[k * z, 0, (edge - box[0] * k) * z], [0, -k * z, (H + box[1] * k) * z]])
            rect = (edge * z, 0, (edge + W) * z, H * z)
        else:
            t = math.radians(v["twist"])
            c, n, s_ = math.cos(t), math.sin(t), v["scale"]
            b = v["box"]
            P = np.array(
                [
                    [
                        s_ * c,
                        -s_ * n,
                        (b[0] + b[2]) / 2 - s_ * v["center"][0] - s_ * (c * v["target"][0] - n * v["target"][1]),
                    ],
                    [
                        s_ * n,
                        s_ * c,
                        (b[1] + b[3]) / 2 - s_ * v["center"][1] - s_ * (n * v["target"][0] + c * v["target"][1]),
                    ],
                    [0, 0, 1],
                ]
            )
            A = np.array([[k * z, 0, (edge - box[0] * k) * z], [0, -k * z, (H + box[1] * k) * z]]) @ P
            q0, q1 = (
                ((edge + (b[0] - box[0]) * k) * z, (H - (b[3] - box[1]) * k) * z),
                ((edge + (b[2] - box[0]) * k) * z, (H - (b[1] - box[1]) * k) * z),
            )
            rect = (max(q0[0], edge * z), max(q0[1], 0), min(q1[0], (edge + W) * z), min(q1[1], H * z))
        if rect[2] - rect[0] < 2 or rect[3] - rect[1] < 2:
            return
        C = np.linalg.inv(np.vstack([A, [0, 0, 1]]))
        info.append(
            {
                "at": [round(x / z) for x in rect],
                "back": [C[0, 0] * z, C[0, 1] * z, C[0, 2], C[1, 0] * z, C[1, 1] * z, C[1, 2]],
            }
        )
        corner = (C @ np.array([[rect[0], rect[0], rect[2], rect[2]], [rect[1], rect[3], rect[1], rect[3]], [1] * 4]))[
            :2
        ]
        lo, hi = corner.min(1), corner.max(1)
        froze = {l.lower() for l in v["frozen"]} if v else set()
        part = Image.new("RGB", (int(rect[2] - rect[0]) + 1, int(rect[3] - rect[1]) + 1), "white") if v else im
        e = ImageDraw.Draw(part)
        off = np.array([rect[0], rect[1]] if v else [0, 0], float)
        big = abs(np.linalg.det(A[:, :2])) ** 0.5
        G = R.I.db.execute(
            "select a, n - coalesce(t, 0), layer, kind, color, closed, name, id from obj where space = ? and vis = 1 and n > 0 and kind not in ('TEXT', 'MTEXT', 'ATTRIB', 'VIEWPORT', 'WIPEOUT') and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ?",
            (space if v is None else "Model", hi[0], lo[0], hi[1], lo[1]),
        ).fetchall()
        G = [g for g in G if g[2].lower() not in froze]
        by = defaultdict(list)
        for a, n, l, kd, c, cl, nm, i in G:
            if kd == "HATCH":
                Q = seg[a : a + n] @ np.zeros((4, 1)) if False else seg[a : a + n]
                cuts = np.flatnonzero(np.abs(Q[1:, :2] - Q[:-1, 2:]).sum(1) > 0) + 1
                for q_ in np.split(Q, cuts):
                    if len(q_) > 2:
                        e.polygon(
                            [tuple(x) for x in ((np.c_[q_[:, :2], np.ones(len(q_))] @ A.T) - off).tolist()],
                            fill=(228, 228, 228) if nm != "實心" else (196, 196, 196),
                        )
                continue
            col = (
                "#888888"
                if gray
                else c
                if c and c.startswith("#")
                else ink(int(c))
                if c
                else ink(low.get(l.lower(), {}).get("color", 7))
            )
            by[col].append((a, n))
        for col, L in by.items():
            I = np.concatenate([np.arange(a, a + n) for a, n in L])
            Q = seg[I]
            X = np.c_[np.c_[Q[:, :2], np.ones(len(Q))] @ A.T - off, np.c_[Q[:, 2:], np.ones(len(Q))] @ A.T - off]
            m = max(part.size) * 2
            X = X[
                (np.maximum(X[:, 0], X[:, 2]) >= 0)
                & (np.minimum(X[:, 0], X[:, 2]) <= part.size[0])
                & (np.maximum(X[:, 1], X[:, 3]) >= 0)
                & (np.minimum(X[:, 1], X[:, 3]) <= part.size[1])
            ]
            X = np.unique(np.clip(X, -m * 4, m * 4).round().astype(int), axis=0)
            [e.line(x, fill=col, width=z if len(X) < 60000 else 1) for x in X.tolist()]
        for x, y, h_, rot, t, l, x0, y0, x1, y1, a, n, nt, more in R.I.db.execute(
            "select x, y, h, rot, text, layer, x0, y0, x1, y1, a, n, t, extra from obj where space = ? and vis = 1 and text is not null and kind in ('TEXT', 'MTEXT', 'ATTRIB', 'MULTILEADER', 'DIMENSION') and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ?",
            (space if v is None else "Model", hi[0], lo[0], hi[1], lo[1]),
        ).fetchall():
            if l.lower() in froze or not h_:
                continue
            if nt and nt < n:
                Q = seg[a + n - nt : a + n]
                x0, y0, x1, y1 = (
                    Q[:, [0, 2]].min(),
                    Q[:, [1, 3]].min(),
                    Q[:, [0, 2]].max(),
                    Q[:, [1, 3]].max(),
                )  # 引線和標註：字在字框的位置，不是整個物件的中間
            write(
                part,
                e,
                R,
                A,
                off,
                big,
                t,
                h_,
                (rot or 0) + (v["twist"] if v else 0),
                x0,
                y0,
                x1,
                y1,
                fonts,
                font,
                l,
                x,
                y,
                json.loads(more)["行"] if more and '"行"' in more else None,
            )
        if v:  # 視埠跟 CAD 一樣是透明的：壓在上面的圖名、隔壁的視埠都還看得到
            x, y = int(rect[0]), int(rect[1])
            im.paste(ImageChops.darker(im.crop((x, y, x + part.size[0], y + part.size[1])), part), (x, y))

    [draw(sp, v) for sp, v in panes]
    for v in (v for s in R.sheets for v in s["views"]) if edges and panes[0][0] == "Model" else ():
        C = [((edge + (x - box[0]) * k) * z, (H - (y - box[1]) * k) * z) for x, y in window(v)]
        for (x0, y0), (x1, y1) in zip(C, C[1:] + C[:1]):  # 只畫看得到的那一段：視埠可以比這張小圖大一百倍
            far = math.hypot(x1 - x0, y1 - y0)
            u = np.linspace(0, 1, int(min(far, 4e5) / (6 * z)) + 2)
            X = np.c_[x0 + (x1 - x0) * u[:-1], y0 + (y1 - y0) * u[:-1], x0 + (x1 - x0) * u[1:], y0 + (y1 - y0) * u[1:]]
            X = X[::2][(X[::2, :2] >= 0).all(1) & (X[::2, 0] <= im.size[0]) & (X[::2, 1] <= im.size[1])]
            [d.line(q_, fill=(30, 90, 220), width=2 * z) for q_ in X.tolist()]
    tags = []
    f1 = font(15 * z)
    paper = panes[0][0] != "Model"
    n = 0
    for r in M:  # 標號碼
        fresh = True
        for A, rect in [
            (
                np.linalg.inv(
                    np.array(
                        [
                            [b["back"][0], b["back"][1], b["back"][2]],
                            [b["back"][3], b["back"][4], b["back"][5]],
                            [0, 0, 1],
                        ]
                    )
                ),
                b["at"],
            )
            for b in (info[1:] if paper and r["space"] == "Model" else info[:1])
        ]:
            S = R.body(r)
            if not len(S):
                continue
            X = np.c_[np.c_[S[:, :2], np.ones(len(S))] @ A[:2].T, np.c_[S[:, 2:], np.ones(len(S))] @ A[:2].T] * z
            X = X[
                (np.maximum(X[:, 0], X[:, 2]) >= rect[0] * z)
                & (np.minimum(X[:, 0], X[:, 2]) <= rect[2] * z)
                & (np.maximum(X[:, 1], X[:, 3]) >= rect[1] * z)
                & (np.minimum(X[:, 1], X[:, 3]) <= rect[3] * z)
            ]
            if not len(X):
                continue
            n += fresh
            fresh = False
            [d.line(x, fill=(230, 0, 0), width=2 * z) for x in np.unique(X.round().astype(int), axis=0).tolist()]
            cx, cy = (
                np.clip(X[:, 2].max() + 4 * z, edge * z, (edge + W - 22) * z),
                np.clip(X[:, 1].min() - 20 * z, 0, (H - 20) * z),
            )
            t = str(n)
            tw = d.textlength(t, font=f1)
            d.rectangle((cx, cy, cx + tw + 6 * z, cy + 18 * z), fill=(230, 0, 0))
            d.text((cx + 3 * z, cy), t, fill="white", font=f1)
            tags.append((n, r))
    d.rectangle((0, 0, edge * z - 1, (H + edge) * z), fill="white")
    d.rectangle((0, H * z, (W + edge) * z, (H + edge) * z), fill="white")
    d.rectangle((edge * z, 0, (edge + W) * z - 1, H * z), outline=(120, 120, 120))
    f2 = font(11 * z)
    step = next(v for e_ in range(-6, 12) for m in (1, 2, 5) if (v := m * 10.0**e_) * k > 90)
    for i in range(math.ceil(box[0] / step), math.floor(box[2] / step) + 1):
        x = (edge + (i * step - box[0]) * k) * z
        d.line((x, H * z, x, (H + 5) * z), fill=(60, 60, 60))
        d.text((x + 2 * z, (H + 5) * z), f(i * step), fill=(60, 60, 60), font=f2)
    for i in range(math.ceil(box[1] / step), math.floor(box[3] / step) + 1):
        y = (H - (i * step - box[1]) * k) * z
        t = Image.new("RGB", (int(d.textlength(f(i * step), font=f2)) + 2, 14 * z), "white")
        ImageDraw.Draw(t).text((0, 0), f(i * step), fill=(60, 60, 60), font=f2)
        t = t.rotate(90, expand=True)
        d.line(((edge - 5) * z, y, edge * z, y), fill=(60, 60, 60))
        im.paste(t, ((edge - 22) * z, int(max(0, y - t.size[1] - 2 * z))))
    im = small(im.resize((W + edge, H + edge), Image.LANCZOS))
    o = Path(out) if out else CACHE / "look" / f"{int(time.time() * 1000) % 10**9}.png"
    o.parent.mkdir(parents=True, exist_ok=True)
    meta = PngInfo()
    meta.add_text("cad", json.dumps({"file": R.m["file"], "sha": R.m["sha"][:12], "panes": info}))
    im.save(o, optimize=True, pnginfo=meta)
    if not out:
        [
            gone(x) for x in sorted(o.parent.glob("*.png"), key=lambda x: -x.stat().st_mtime)[60:]
        ]  # 自己切的只留最近 60 張
    seen = {}
    [seen.setdefault(n, r) for n, r in tags]
    return {
        "png": str(o),
        "size": im.size,
        "tokens": math.ceil(im.size[0] / 28) * math.ceil(im.size[1] / 28),
        "box": list(map(float, box)),
        "marks": list(seen.items()),
        "unit": "圖紙 mm" if paper else R.m["unit"],
    }


def album(R, px=1092, out=None):
    """全部的圖拼成一張，每一張寫上名字。"""
    import tempfile
    from PIL import Image, ImageDraw
    from base_map import font
    from ezdxf_fix import small

    L = [
        x
        for x in R.sheets
        if x["space"] == "Model" or x["views"] or R.I.sql("select 1 from obj where space = ? limit 1", x["name"])
    ][:36]
    n = math.ceil(math.sqrt(len(L) * 1.15))
    w = px // max(n, 1)
    T = []
    with tempfile.TemporaryDirectory() as t:
        for i, x in enumerate(L):
            f_ = Path(t, f"{i}.png")
            look(R, x["name"], px=max(w * 2, 400), out=f_)
            im = Image.open(f_).convert("RGB")
            T.append(
                (
                    x,
                    im.crop((34, 0, im.size[0], im.size[1] - 34)).resize(
                        (w - 6, max(1, int((im.size[1] - 34) * (w - 6) / (im.size[0] - 34)))), Image.LANCZOS
                    ),
                )
            )
    h = min(max(i.size[1] for _, i in T), int(1.2 * w)) + 22
    im = Image.new("RGB", (n * w, math.ceil(len(T) / n) * h), "white")
    d = ImageDraw.Draw(im)
    for i, (x, q) in enumerate(T):
        a, b = i % n * w, i // n * h
        q.thumbnail((w - 6, h - 24))
        im.paste(q, (a + 3, b + 21))
        d.rectangle((a, b, a + w - 2, b + h - 2), outline=(170, 170, 170))
        d.text(
            (a + 4, b + 2),
            clip(
                (short(x["name"]) if x["space"] != "Model" else x["name"])
                + (" " + x["title"][0] if x.get("title") else ""),
                18,
            ),
            fill=(200, 0, 0),
            font=font(14),
        )
    o = Path(out) if out else CACHE / "look" / f"{int(time.time() * 1000) % 10**9}.png"
    o.parent.mkdir(parents=True, exist_ok=True)
    small(im).save(o, optimize=True)
    return {
        "png": str(o),
        "size": im.size,
        "tokens": math.ceil(im.size[0] / 28) * math.ceil(im.size[1] / 28),
        "box": [],
        "marks": [],
        "unit": "—",
    }


def around(R, p, pad, k):
    if "box" in p:
        return p["box"]
    S = R.shape(p)
    b = S[:, [0, 2]].min(), S[:, [1, 3]].min(), S[:, [0, 2]].max(), S[:, [1, 3]].max()
    w = max(b[2] - b[0], b[3] - b[1])
    m = pad / k if pad else max(0.35 * w, 25 * (R.text_h("Model") or 0), 2 / k)
    return [b[0] - m, b[1] - m, b[2] + m, b[3] + m]


def whole(R):
    """圖塊已經列出來的，裡面沒有字的線就不再一條一條列。回傳（剩下的, 省掉幾條）。"""
    ids = {r["id"] for r in R}
    keep = [r for r in R if r["parent"] not in ids or r["text"]]
    return keep, len(R) - len(keep)


def write(im, d, R, A, off, big, t, h, rot, x0, y0, x1, y1, fonts, font, l, x, y, folded=None):
    """把字畫上去；小到看不清的畫一條灰線代替。folded 是折過行的多行字：一行一行照位置畫。"""
    from PIL import Image, ImageDraw

    n = h * big
    P = lambda a, b: (A @ np.array([a, b, 1])) - off
    if n < 7:
        a, b = P(x0, (y0 + y1) / 2), P(x1, (y0 + y1) / 2)
        d.line((*a, *b), fill=(190, 190, 190), width=max(1, int(n * 0.6)))
        return
    if folded:
        c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        for q, k, w, u, v in folded:
            a, b = x + (u * c - v * s) * h, y + (u * s + v * c) * h
            w, k = w * h / 2, k * h
            write(im, d, R, A, off, big, q, k, rot, a - w, b - k / 2, a + w, b + k / 2, fonts, font, l, a, b)
        return
    s = min(int(n * 1.25), 1500)
    fo = fonts.get(s) or fonts.setdefault(s, font(s))
    c = ink(R.m["layers"].get(l, {}).get("color", 7))
    L = t.split("\n")
    c0 = P((x0 + x1) / 2, (y0 + y1) / 2)
    wd = max(d.textlength(q, font=fo) for q in L)
    lh = ((y1 - y0) * big - n) / (len(L) - 1) if len(L) > 1 and abs(rot % 360) < 1 else n * 1.67
    wide = abs(math.cos(math.radians(rot))) * (x1 - x0) + abs(math.sin(math.radians(rot))) * (y1 - y0)
    fit = wide * big
    if abs(rot % 360) < 1 or abs(rot % 360) > 359:
        if len(L) == 1 and 0 < fit < wd * 0.92:
            s2 = max(6, int(s * max(fit / wd, 0.6)))
            fo = fonts.get(s2) or fonts.setdefault(s2, font(s2))
            wd = d.textlength(t, font=fo)
        for i, q in enumerate(L):
            d.text(
                (P(x0, 0)[0] if len(L) > 1 else c0[0] - wd / 2, c0[1] + (i - len(L) / 2) * lh + (lh - n * 1.45) / 2),
                q,
                fill=c,
                font=fo,
            )
        return
    b = Image.new("L", (int(wd) + 4, int(lh * len(L)) + 6), 0)
    e = ImageDraw.Draw(b)
    [e.text((2, i * lh), q, fill=255, font=fo) for i, q in enumerate(L)]
    b = b.rotate(rot, expand=True, resample=Image.BILINEAR)
    im.paste(Image.new("RGB", b.size, c), (int(c0[0] - b.size[0] / 2), int(c0[1] - b.size[1] / 2)), b)


# ---------------- 印出來給人（和 agent）看 ----------------
def say(R, verb, r):
    k = R.k
    out = []
    L = lambda q, n=None: (
        [
            f"  {R.line(x, f'｜{ln(x["dist_m"])}' if 'dist_m' in x else '')}"
            + ("".join(f"\n      箭頭指著 {t}" for t in x.get("points_at", [])))
            for x in q[:n]
        ]
        + ([f"  …還有 {len(q) - n} 個"] if n and len(q) > n else [])
    )
    if verb == "map":
        out += [
            f"{r['file']}（{r['mb']} MB，{r['version']}，雜湊 {r['sha']}）單位：{r['unit']}。{r['objects']:,} 個物件（圖塊拆開後），最上層 {r['top']:,}："
            + "、".join(f"{a} {b:,}" for a, b in r["kinds"]),
            f"為什麼說是{r['unit']}：" + "；".join(r["why_unit"][:4]) if r["why_unit"] else "",
            f"領域包：{r['domain']}",
            "",
            f"有 {len(r['sheets'])} 張圖：",
        ]
        out += [
            f"  {x['name']}"
            + (f"「{'／'.join(clip(t, 24) for t in x['title'])}」" if x["title"] else "")
            + f"：{x['n']:,} 個物件，{x['size'][0]}×{x['size'][1]} {'m' if x['name'].startswith('第 ') else 'mm'}"
            + (f"，{'、'.join(x['scales'])}" if x["scales"] else "")
            + (f"｜{'、'.join(x['says'])}" if x["says"] else "")
            for x in r["sheets"]
        ]
        if r.get("axes"):
            out += ["", "軸線：" + "；".join(r["axes"])]
        if r.get("things"):
            out += ["", "裡面有什麼（細節用 things、blocks、table 看）："] + [f"  {x}" for x in r["things"]]
        out += ["", "圖層是什麼（程式猜的，「？」是沒把握）："] + [
            f"  {c}："
            + "、".join(
                f"{l}{'？' if s in ('低', '') and c != '不知道' else ''}{'' if on else '（關）'} {n:,}"
                for l, n, s, on in v[:8]
            )
            + (f" 等 {len(v)} 個圖層" if len(v) > 8 else "")
            for c, v in sorted(r["layers"].items(), key=lambda x: (x[0] == "不知道", -sum(a[1] for a in x[1])))
        ]
        if r["odd"]:
            out += ["", "要注意："] + [f"  {x}" for x in r["odd"]]
    elif verb == "find":
        out += [
            f"「{r['q']}」{r['total']} 個"
            + (f"（{'、'.join(f'{k} {n}' for k, n in r['kinds'].items())}）" if len(r["kinds"]) > 1 else "")
            + (f"，也找了：{'、'.join(r['words'])}" if r["words"] else "")
            if r["q"]
            else f"{r['total']} 個"
        ] + L(r["hits"])
        if r["total"] > len(r["hits"]):
            out.append(f"  …還有 {r['total'] - len(r['hits'])} 個，加 --in、--near、--layer 縮小，或 --all")
        if r.get("alike"):
            out += [f"同樣的數字，寫法不同，還有 {len(r['alike'])} 個："] + L(r["alike"][:20])
            if len(r["alike"]) > 20:
                out.append(f"  …還有 {len(r['alike']) - 20} 個")
        if r["layers"]:
            out.append(
                "相關的圖層："
                + "、".join(f"{x['layer']}（{x['is']}，{x['n']:,} 個）" for x in r["layers"])
                + "。要列出來用 --layer"
            )
        if r.get("like"):
            out.append("最像的字：" + "、".join(f"「{x}」" for x in r["like"]))
    elif verb == "what" and "many" in r:
        return "\n\n".join(say(R, verb, x | {"all": r.get("all")}) for x in r["many"])
    elif verb == "what" and "row" not in r:
        out += (
            [f"{pt(*r['at'])}｜{r['where']}"]
            + ([f"在 {R.name(x)} {sq(x['area'] * k * k)} 裡面" for x in r["inside"][:3]])
            + ["附近："]
            + L(r["near"])
        )
    elif verb == "what":
        x = r["row"]
        o = r["layer"]
        import things

        for t in r.get("thing", []):
            out += [*things.tell_one(R, t, also=False), ""]
        out += [
            R.line(x),
        ]
        for t, K in r.get("whose", []):
            out.append(
                f"  這是{t['kind'] if t['kind'] != '設計數字' else ''} {t['name']} 的"
                + (f"：{'、'.join(K[:6])}" if K else "").rstrip()
            )
        up = R.get(x["parent"]) if x["parent"] else None
        if x["ref"]:
            out.append(f"  在底圖 {x['ref']} 裡，這張圖改不到，要去原檔改")
        elif up and x["kind"] == "ATTRIB":
            out.append(f"  圖塊 {R.name(up)} 的屬性，單獨改它不會動到別的圖塊")
        elif up:
            out.append(
                f"  圖塊 {R.name(up)} 裡面的，圖塊定義裡是 #{x['sub']}。改它，用到這個圖塊的 {r['uses']} 處都會變"
            )
        if r["others"] > 0:
            out.append(f"  還有 {r['others']} 個一樣的，這是第一個")
        if x["text"] and clip(x["text"]).endswith("…"):  # 上面那行只放得下前 40 個字
            out.append("  全文：" + x["text"].strip().replace("\\P", "\n").replace("\n", "\n    "))
        out.append(
            "  圖層"
            + f" {x['layer']}：{o.get('is', '？')}（{o.get('why') or '看不出來'}）"
            + ("，關著" if not x["vis"] else "")
        )
        G = [
            f"長 {ln(x['len'] * k)}" if x["len"] else "",
            f"面積 {sq(x['area'] * k * k)}" if x["area"] else "",
            f"半徑 {ln(x['r'] * k)}" if x["r"] else "",
            f"高程 Z {f(x['z'])}" if x["z"] else "",
            f"字高 {f(x['h'])}" if x["h"] else "",
            f"線型 {x['lt']}" if x["lt"] else "",
            f"量到 {f(x['val'])}（圖的單位）" if x["val"] is not None else "",
        ]
        out.append("  " + "、".join(g for g in G if g)) if any(G) else 0
        if C := r.get("corners"):
            few = C if len(C) <= 12 or r.get("all") else C[:6]
            out.append(
                f"  {'兩端' if x['kind'] == 'LINE' else '角點'}：{'、'.join(pt(*c) for c in few)}"
                + (f"…共 {len(C)} 個點，加 --all 看全部；有弧的地方是切成小段的點" if len(few) < len(C) else "")
            )
        e = r["extra"]
        out += [f"  屬性：{'、'.join(f'{a}={b}' for a, b in e['屬性'].items())}"] if e.get("屬性") else []
        out += [f"  **數字是手打的**：「{e['手打的字']}」"] if e.get("手打的字") else []
        out += [f"  標註上寫的是「{e['標註的字']}」"] if e.get("標註的字") else []
        out += [f"  同名的圖塊共 {r['count']} 個"] if r.get("count", 0) > 1 else []
        for t, key in (
            ("指著它的引線", "labels"),
            ("量到它的標註", "dims"),
            ("箭頭指著", "points_at"),
            ("旁邊的字", "texts"),
            ("在這些範圍裡", "inside"),
        ):
            out += (
                [
                    f"  {t}："
                    + "；".join(R.name(c) + ("（量它本身）" if c.get("both") else "") for c in r[key][:6])
                    + (f" 等 {len(r[key])} 個" if len(r[key]) > 6 else "")
                ]
                if r.get(key)
                else []
            )
        if r.get("room"):
            out.append(
                f'  所在的空間約 {r["room"]} m²（從這裡往外填到牆、門、窗算出來的）。裡面有哪些門窗、設備：in 圖 "{R.tag(r["row"])}"'
            )
        if r.get("between"):
            out.append(
                "  量的是：" + " 到 ".join(R.name(c) if c else "空的地方（沒有碰到任何線）" for c in r["between"])
            )
        for i in (0, 1):
            out += (
                [f"  {'起點' if not i else '終點'}接著：" + "；".join(R.name(c) for j, c in r["joins"] if j == i)]
                if any(j == i for j, _ in r.get("joins", []))
                else []
            )
        for t, S in r.get("same", []):
            out.append(
                f"  「{t}」還寫在 {len(S)} 處："
                + "；".join(
                    f"{R.name(c)}（{'、'.join(short(n) for n, *_ in R.printed(c)[:2]) or R.where(c).split('，')[0]}）"
                    for c in S[: 8 if len(S) <= 8 else 3]
                )
                + ("…" if len(S) > 8 else "")
            )
    elif verb in ("near", "in"):
        out += (
            [
                f"{r['of']}"
                + (
                    f" {r['within']} m 內有 {r['total']} 個"
                    if verb == "near"
                    else (f"（圍起來約 {'、'.join(map(str, r['rooms'][:4]))} m²）" if r.get("rooms") else "")
                    + f" 裡面有 {r['total']} 個："
                    + "、".join(f"{a} {b}" for a, b in r["by_layer"])
                )
            ]
            + L(r["hits"])
            + ([f"  …還有 {r['total'] - len(r['hits'])} 個"] if r["total"] > len(r["hits"]) else [])
            + ([f"  （上面圖塊裡面的 {r['parts']:,} 條線沒有一條一條列）"] if r.get("parts") else [])
        )
        out += [f"跨過邊界的 {len(r['crosses'])} 個："] + L(r["crosses"], 12) if r.get("crosses") else []
    elif verb == "trace":
        out += (
            [
                f"沿 {r['layer']} 走，一共 {r['total_m']} m，主線 {len(r['walk'])} 段 {r['walk_m']} m"
                + (f"，有 {len(r['forks'])} 個分岔：{'、'.join(r['forks'][:6])}" if r["forks"] else "，沒有分岔")
                + ("（太長，只走了一部分）" if r["cut"] else "")
            ]
            + [
                f"  {w['from']} → {w['to']}：{R.tag(w['row'])}{''.join(f'、{i}' for i in w['pair'])} {ln(w['row']['len'] * k)}"
                for w in r["walk"][:60]
            ]
            + (
                ["  支線："]
                + [
                    f"  {w['from']} → {w['to']}：{R.tag(w['row'])}{''.join(f'、{i}' for i in w['pair'])} {ln(w['row']['len'] * k)}"
                    for w in r["rest"][:40]
                ]
                if r["rest"]
                else []
            )
        )
    elif verb == "measure":
        if "b" in r:
            out.append(
                f"{r['a']} 到 {r['b']}："
                + (
                    "**互相交叉**"
                    if r["crosses"]
                    else f"最近 {ln(r['dist_m'])}，從 {pt(*r['from'])} 到 {pt(*r['to'])}（橫 {ln(r['dx_m'])}、直 {ln(r['dy_m'])}）"
                )
                + (f"，高差 {f(r['dz'])}，坡度 {100 * r['slope']:.3g}%" if "dz" in r else "")
            )
            if r.get("levels"):
                out.append(
                    f"  這是平面上的交叉。{r['levels']['say']}"
                    + (f"（{'、'.join(r['levels']['src'])}）" if r["levels"]["src"] else "")
                )
            if r.get("apart"):
                out.append("  **這兩個不在同一張圖上，這個距離沒有意義。** 用 what 看它還寫在哪，再用編號指定")
            out += [f"  {k}：{t}" for k, t in zip(("從", "到"), r["used"]) if t]
        elif "said" in r:
            out.append(f"{r['a']}多大：")
            if r["said"]:
                out += ["圖上寫的："] + [
                    f"  {x['id']}「{x['text'].replace(chr(10), ' ')}」｜{x['where']}" for x in r["said"][:8]
                ]
                out += [f"  還有 {len(r['said']) - 8} 處"] if len(r["said"]) > 8 else []
            else:
                out.append("圖上沒有寫多大")
            if r["drawn"] or r["lines"] or r["rooms"]:
                out.append("畫出來的（程式量的）：")
            big = [x for x in r["drawn"] if x["area_m2"] > 0.01 * r["drawn"][0]["area_m2"]][:6]
            out += [
                f"  {x['id']}［{x['layer']}］面積 {sq(x['area_m2'])}，外框 {wh(*x['box_m'])}"
                + (f"（直的畫成 {x['warp']:g} 倍，已經換回來）" if "warp" in x else "")
                + f"｜{x['where']}"
                for x in big
            ]
            if n := len(r["drawn"]) - len(big):
                out.append(f"  還有 {n} 塊比較小的")
            out += [
                f"  {x['id']}「{x['text']}」從字往外找，圍起來是 {sq(x['area_m2'])}"
                + (
                    f"，**跟寫的 {f(x['wrote_m2'])} m² 差很多，先不要用**：可能是門口沒有線，或牆的圖層認不出來，用 look 看"
                    if "wrote_m2" in x
                    else ""
                )
                + f"｜{x['where']}"
                for x in r["rooms"]
            ]
            out += [f"  ［{x['layer']}］{x['n']} 條線，共長 {ln(x['len_m'])}" for x in r["lines"][:6]]
            if r["tables"]:
                out.append("計算和表格用 table 讀：" + "、".join(f"「{t}」" for t in r["tables"][:4]))
        else:
            out.append(
                f"{r['a']}："
                + "、".join(
                    x
                    for x in (
                        f"長 {ln(r['len_m'])}" if r["len_m"] else "",
                        f"面積 {sq(r['area_m2'])}" if r["area_m2"] else "",
                        f"外框 {wh(*r['box_m'])}" if r["box_m"] else "",
                    )
                    if x
                )
            )
        if r.get("warp"):
            t = {
                "dist_m": "距離 {} m",
                "dy_m": "直 {} m",
                "dx_m": "橫 {} m",
                "len_m": "長 {} m",
                "area_m2": "面積 {} m²",
                "box_m": "外框 {} m",
            }
            g = lambda v: "×".join(f(x) for x in v) if isinstance(v, list) else f(v)
            out.append(
                f"  **這一塊直的畫成 {r['warp']:g} 倍**，換回來實際是："
                + "、".join(t[k].format(g(v)) for k, v in r["real"].items())
            )
        if R.m.get("page") and "said" not in r:
            out.append(f"  **{R.paper()}**" if not r.get("warp") else f"  {R.paper()}（上面實際的已經乘好了）")
    elif verb == "table" and "tables" in r:
        out.append(f"{len(r['tables'])} 張用線畫的表" + ("（看一張：table 圖 表名或編號）" if r["tables"] else ""))
        for t in r["tables"]:
            head = "、".join(clip(c, 12) for c in t["rows"][0] if c)
            one = R.get(next(iter(t["cells"].values()))[0])
            out.append(
                f"  {clip(t['title'], 30) or '（沒有表名）'}　{len(t['rows'])} 列 {len(t['rows'][0])} 欄：{clip(head, 70)}｜{R.where(one).split('，')[0]}｜{R.tag(one)}"
            )
        if r["big"]:
            out.append("  這張圖太大，模型裡的表**沒有先找**；知道表名的話直接給：table 圖 表名")
    elif verb == "table":
        out += (
            (
                [r["title"].strip() + ("（這張表沒有格線，照字的位置排的）" if r.get("loose") else "")]
                if r["title"]
                else []
            )
            + ["| " + " | ".join(c.replace("|", "／") for c in r["rows"][0]) + " |", "|" + "---|" * len(r["rows"][0])]
            + ["| " + " | ".join(c.replace("|", "／") for c in x) + " |" for x in r["rows"][1:]]
        )
    elif verb == "look":
        out += (
            [f"{r['png']}（{r['size'][0]}×{r['size'][1]}，約 {r['tokens']:,} token，坐標單位：{r['unit']}）"]
            + [f"  {n}：{R.line(x)}" for n, x in r["marks"]]
            + ['  要知道圖上某一點是什麼：what 圖 "' + r["png"] + '@x,y"']
        )
    elif verb == "sql":
        out += [json.dumps(x, ensure_ascii=False) for x in r[:200]] + ([f"…共 {len(r)} 列"] if len(r) > 200 else [])
    elif verb == "layers":
        out += [
            f"{l}：{i['n']:,} 個，{i['is']}（{i['why'] or '看不出來'}）{'' if i['on'] else '，關著'}"
            for l, i in r.items()
        ]
    return "\n".join(x for x in out if x is not None)


def plain(R, r):
    """給程式用的：物件的列縮成一小包。"""
    if isinstance(r, dict):
        return R.pack(r) if "norm" in r and "handle" in r else {k: plain(R, v) for k, v in r.items()}
    if isinstance(r, (list, tuple)):
        return [plain(R, v) for v in r]
    return r.item() if isinstance(r, np.generic) else r


# ---------------- 說明欄 ----------------
def clauses(text):
    """一段說明拆成一條一條：[(編號, 內容)]。沒有編號的整段算一條，編號是空的。一句話斷成兩行的接回去。"""
    P = re.split(r"(?:^|(?<=[\s。？?]))(?=(?:\d{1,2}[.、](?!\d)|[①-⑳]|[（(]\d{1,2}[)）]))", text)
    wide = r"[^\x00-\x7F]"
    P = [re.sub(r"\s+", " ", re.sub(rf"(?<={wide})\s*\n\s*(?={wide})", "", p)).strip() for p in P]
    P = [p for p in P if p]
    return [(m[1] if (m := re.match(r"[（(]?(\d{1,2}|[①-⑳])", p)) and len(P) > 1 else "", p) for p in P]


# ---------------- 一整個資料夾 ----------------
BIG = 3e6  # 比這大的檔，建索引時自己就會用好幾個核心，一個一個來


def files(folder):
    """資料夾裡的圖。同名的 DWG 和 DXF 只讀 DXF；隱藏的資料夾（版本庫、快取）不算。"""
    F = [
        p
        for p in sorted(Path(folder).rglob("*"))
        if p.suffix.lower() in (".dwg", ".dxf")
        and p.is_file()
        and not any(x.startswith((".", "~")) for x in p.relative_to(folder).parts)
    ]
    dxf = {p.with_suffix("") for p in F if p.suffix.lower() == ".dxf"}
    return [p for p in F if p.suffix.lower() == ".dxf" or p.with_suffix("") not in dxf]


def ours(folder):
    """案子裡我們自己的圖：對方的原檔、交出去的、判讀底圖和範本時產生的不算，掛在別張圖底下的底圖、別人圈過寄回來的也不算。"""
    import domain

    folder = Path(folder).resolve()
    need = domain.needs(folder)
    no = {"需求", "交付", "判讀", "範本"}
    F = [
        p
        for p in files(folder)
        if not no & set(p.relative_to(folder).parts) and not (need and p.is_relative_to(need.resolve()))
    ]
    under = set()
    for f in folder.rglob("*_交辦.json"):  # 收進交辦單的檔，是意見，不是我們的圖
        try:
            back = {x["name"] for x in json.loads(f.read_text(encoding="utf-8"))["files"]}
        except (ValueError, KeyError, TypeError, OSError):
            continue
        F = [p for p in F if p.name not in back or p.parent != f.parent]
    for p in F:
        try:
            under |= {Path(x["path"].replace("\\", "/")).stem.lower() for x in Reader(p, quiet=True).m["xref"].values()}
        except Exception:
            pass  # 讀不了的，真的要查那一張的時候會說
    return [p for p in F if p.stem.lower() not in under]


def called(x):
    """一張圖叫什麼：切出來的用圖名；配置名太短（D-01）就補上圖裡最大的字。"""
    more = [t for t in x["says"] if t.rstrip("…") not in x["name"]][:2] if len(x["name"]) < 8 else []
    return "／".join(x["title"][:2]) or "、".join(more)


def one_file(job):
    """資料夾裡的一個檔：map 是概況，find 是找到的東西。"""
    p, verb, ask = job
    try:
        R = Reader(p, quiet=True)
        if verb == "find":
            r = R.find(**ask)
            return {
                "sha": R.m["sha"],
                "total": r["total"],
                "lines": [R.line(x) for x in r["hits"]],
                "hits": plain(R, r["hits"]),
            }
        r = R.map()
        return {
            "unit": r["unit"],
            "sha": r["sha"],
            "objects": r["objects"],
            "grid": bool(R.m["grid"]),
            "sheets": [{"name": x["name"], "title": called(x), "scales": x["scales"]} for x in r["sheets"]],
            "xref": {n: x["path"] for n, x in R.m["xref"].items()},
            "missing": [x["path"] for x in R.m["xref"].values() if not x["file"]],
        }
    except Exception as e:  # 一個壞檔不能擋住其他的
        bad = "not a DXF file" in str(e)
        return {"error": "不是 DXF，或是檔案壞了" if bad else f"{type(e).__name__} {e}"[:200]}


def folder(path, verb, ask, limit=5):
    """整個資料夾一起看（map）或一起找（find）。"""
    from records import spread

    F = files(path)
    if not F:
        raise Lost(f"{path} 裡沒有 DWG 或 DXF")
    big = [p for p in F if p.stat().st_size > BIG]
    small = [p for p in F if p not in big]
    jobs = lambda P: [(str(p), verb, ask) for p in P]
    got = dict(zip(big, map(one_file, jobs(big)))) | dict(zip(small, spread(one_file, jobs(small), least=4)))
    out = {"folder": str(path), "files": [{"file": rel(p, path), **got[p]} for p in F], "notes": []}
    ok = [x for x in out["files"] if "error" not in x]
    S = defaultdict(list)
    [S[x["sha"]].append(x) for x in ok]
    out["notes"] += [f"內容一模一樣：{'、'.join(x['file'] for x in v)}" for v in S.values() if len(v) > 1]
    if verb == "find":  # 一樣的檔只列一次
        for x in (x for v in S.values() for x in v[1:]):
            x.update(same_as=S[x["sha"]][0]["file"], total=0, lines=[], hits=[])
    if verb == "map":
        U = defaultdict(list)
        [U[x["unit"]].append(x["file"]) for x in ok]
        if len(U) > 1:
            out["notes"].append(
                "單位不一樣，疊圖要放大縮小："
                + "；".join(f"{u} {len(v)} 個（{'、'.join(v[:4])}{'…' if len(v) > 4 else ''}）" for u, v in U.items())
            )
        G = [x["file"] for x in ok if x["grid"]]
        if G and len(G) < len(ok):
            out["notes"].append(
                f"用二度分帶坐標畫的只有 {'、'.join(G[:6])}{'…' if len(G) > 6 else ''}，其他的要另外找共同點才疊得起來"
            )
        out["notes"] += [f"{x['file']} 掛的底圖不在旁邊：{'、'.join(x['missing'])}" for x in ok if x["missing"]]
    out["notes"] += [f"{x['file']} 讀不了：{x['error']}" for x in out["files"] if "error" in x]
    return out


def tell(r, verb, ask, limit=5):
    F = [x for x in r["files"] if "error" not in x]
    if verb == "map":
        out = [f"{r['folder']}：{len(r['files'])} 個圖檔，{sum(x['objects'] for x in F):,} 個物件", ""]
        for x in F:
            T = [f"{s['name']} {s['title']}".strip() for s in x["sheets"]]
            out.append(
                f"  {x['file']}　{x['unit']}　{x['objects']:,} 個物件　{len(T)} 張"
                + (f"：{'｜'.join(clip(t, 40) for t in T[:limit])}{'｜…' if len(T) > limit else ''}" if T else "")
                + (f"　掛了 {'、'.join(x['xref'].values())}" if x["xref"] else "")
            )
    else:
        H = sorted((x for x in F if x["total"]), key=lambda x: -x["total"])
        out = [f"「{ask['q']}」在 {len(H)} 個檔裡有 {sum(x['total'] for x in H):,} 個，一共看了 {len(r['files'])} 個檔"]
        for x in H:
            out += ["", f"{x['file']}　{x['total']} 個"] + ["  " + l for l in x["lines"]]
            if x["total"] > len(x["lines"]):
                out.append(f"  …還有 {x['total'] - len(x['lines'])} 個")
    return "\n".join(out + ([""] + r["notes"] if r["notes"] else []))


WHAT = {  # 指令：要給什麼、一句話
    "map": ("[哪一張]", "全圖概況：單位、有幾張圖、圖層是什麼、有什麼怪的。給一個資料夾就是全部的檔一起看"),
    "find": (
        "[要找的字]",
        "找字、圖塊名、屬性、標註的數字。同義詞也會找；不給字就列出 --layer、--kind 篩到的。給一個資料夾就是每個檔都找",
    ),
    "what": ("位置", "這是什麼：誰指著它、誰標它、在哪個範圍裡、接著什麼、同樣的字還寫在哪"),
    "near": ("位置", "附近有什麼，近的在前"),
    "in": ("範圍", "這個範圍裡面有什麼、什麼跨出去了"),
    "trace": ("位置", "沿著線走到底：經過哪些、總長、每個接點叫什麼"),
    "measure": ("位置 [位置]", "一個：多大，圖上寫的和畫出來的都給；兩個：離多遠、最近的兩點、坡度"),
    "table": ("[表名或表裡的字]", "把圖上的表格讀成表。不給表名就列出有哪些表"),
    "look": ("[位置]", "切一張小圖來看，有坐標尺"),
    "layers": ("", "每個圖層有幾個物件、是什麼"),
    "sql": ('"select …"', "直接查索引。只有一張表 obj，一列一個物件。畫面上最多列 200 列，要全部就加 --json"),
}
VERBS = tuple(WHAT)
OPTIONS = {  # 選項：哪些指令能用、說明、其他設定
    "--in": ("find", "只看哪一張或哪個範圍：D-01、第3塊、#90、0,0,50,30", {}),
    "--near": ("find", "只留這個位置附近的，近的排前面", {}),
    "--within": ("find near", "多近才算，公尺（near 不寫就是 3）", {"type": float}),
    "--side": ("find", "只留圖的哪一邊：左上、右方、下…", {}),
    "--layer": ("find near in", "只看這個圖層，可以用 *，也可以寫它是什麼：地界", {}),
    "--kind": ("find near in", "只看這一種：" + "、".join(KINDS) + "，或 CAD 的名稱 LWPOLYLINE", {}),
    "--limit": ("find near in", "最多列幾個", {"type": int}),
    "--all": (
        "find what look",
        "find：全部列出來；what：每一個角點都列；look：全部的圖拼成一張",
        {"action": "store_true"},
    ),
    "--any-layer": ("trace", "換圖層也繼續走", {"action": "store_true"}),
    "--mark": ("look", "把找到的標上紅色號碼，可以給好幾次", {"action": "append", "default": []}),
    "--pad": ("look", "四周多留幾公尺", {"type": float}),
    "--px": ("look", "長邊幾個像素。不寫是 1092，約 1,500 token", {"type": int, "default": 1092}),
    "--out": ("look", "圖存到哪裡，不寫就放暫存區", {}),
}


def options(argv):
    """每個指令只收它用得到的選項，--help 也只列那幾個。"""
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subs = top.add_subparsers(dest="verb", required=True, metavar="指令")
    where = __doc__[__doc__.index("位置的寫法") :]
    for verb, (needs, say_) in WHAT.items():
        more = "欄位：" + "；".join(f"{k} {v}" for k, v in SCHEMA.items()) if verb == "sql" else where
        a = subs.add_parser(
            verb,
            help=say_,
            description=say_,
            epilog=more,
            usage=f"cad.py {verb} 圖 {needs} [選項]",
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        a.add_argument("drawing", metavar="圖", help="DXF 或 DWG。map 和 find 也可以給資料夾")
        a.add_argument(
            "q", nargs="*", metavar=needs.split()[0].strip("[]") if needs else "（不用給）", help=argparse.SUPPRESS
        )
        a.set_defaults(**{k[2:].replace("-", "_"): x.get("default") for k, (_, _, x) in OPTIONS.items()})
        for k, (verbs, tell, x) in OPTIONS.items():
            if verb in verbs.split():
                a.add_argument(k, help=tell, **x)
        a.add_argument("--json", action="store_true", help="給程式讀的")
    return top.parse_args(argv)


def main(argv):
    a = options(argv)
    v = vars(a)
    q = " ".join(a.q)
    try:
        if a.verb in ("what", "near", "in", "trace", "measure", "sql") and not q:
            raise Lost(
                f"{a.verb} 後面要給{WHAT[a.verb][0].split()[0]}，例如 #2D7。看用法：python cad.py {a.verb} --help"
            )
        if a.verb == "sql" and not re.match(r"\s*(select|with)\b", q, re.I):
            raise Lost("sql 只能查，要用 select 開頭。要改圖用 python cad.py edit")
        lim = {"limit": a.limit} if a.limit else {}
        if Path(a.drawing).is_dir():
            if a.verb not in ("map", "find"):
                raise Lost(f"{a.drawing} 是資料夾。資料夾只能用 map 和 find，{a.verb} 要給一個檔")
            ask = (
                {"q": q, "layer": a.layer, "kind": a.kind, "all_": a.all, "limit": a.limit or 5}
                if a.verb == "find"
                else {}
            )
            r = folder(a.drawing, a.verb, ask)
            print(json.dumps(r, ensure_ascii=False) if a.json else tell(r, a.verb, ask, a.limit or 5))
            return 0 if a.verb == "map" or any(x.get("total") for x in r["files"]) else 1
        R = Reader(a.drawing)
        r = {
            "map": lambda: R.map(q or None),
            "find": lambda: R.find(q, a.layer, a.kind, v["in"], a.near, a.within, a.side, all_=a.all, **lim),
            "what": lambda: R.what(q) | ({"all": True} if a.all else {}),
            "near": lambda: R.near(q, a.within or 3, kind=a.kind, layer=a.layer, **lim),
            "in": lambda: R.inside(q, kind=a.kind, layer=a.layer, **lim),
            "trace": lambda: R.trace(q, a.any_layer),
            "measure": lambda: R.measure(*a.q[:2]),
            "table": lambda: R.table(q) if q else {"tables": R.tables(), "big": R.untabled},
            "look": lambda: album(R, a.px, a.out) if a.all else look(R, q or None, a.mark, a.px, a.out, a.pad),
            "layers": R.layers,
            "sql": lambda: R.I.sql(q),
        }[a.verb]()
    except (Lost, Bad, FileNotFoundError, domain.Bad, sqlite3.Error) as e:
        t = str(e)
        if isinstance(e, sqlite3.Error) and a.verb == "sql":
            t = f"SQL 跑不動：{e}。只有一張表 obj，欄位：{'、'.join(SCHEMA)}。每一欄是什麼：python cad.py sql --help"
        print(json.dumps({"error": t}, ensure_ascii=False) if a.json else t)
        return 1 if isinstance(e, Lost) and q else 2  # 1 是沒找到，2 是用法不對或檔有問題
    print(json.dumps(plain(R, r), ensure_ascii=False) if a.json else say(R, a.verb, r))
    return int(a.verb == "find" and not r["total"])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
