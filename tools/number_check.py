"""圖上的數字互相對得起來嗎？拿說明、表格、標註、幾何和原始資料互相比，只報「有兩個值可以對、而且對不上」的。
平常跑 cad.py check 就會查；只跑這一項：python tools/number_check.py 圖.dxf [需求資料夾]，有對不上的，結束碼是 1

認不出來的寫法會跳過，不硬猜。所以**沒有報錯不等於數字都對**：最後一行會寫實際對過幾個。"""

import argparse, csv, math, re, sys, unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from itertools import combinations, product
from pathlib import Path
from statistics import median
import numpy as np
from ezdxf.tools.text import fast_plain_mtext

sys.path.insert(0, str(Path(__file__).resolve().parent))
from han import trad
import domain, pages
from handoff_check import beside, hidden, layer_of, measured, seen_by, sized, times, unscaled, vports, words
from records import said, wording
from names import CODE, START, piled, spoken

N = r"\d+(?:,\d{3})*(?:\.\d+)?"
val = lambda s: float(s.replace(",", ""))
ulp = lambda s: 10.0 ** -len(s.partition(".")[2])  # 印出來的最後一位代表多少
same = lambda s, v, more=0.0: (
    abs(val(s) - v) <= ulp(s) * 0.5001 + 1e-6 + more
)  # 印的數字 s 跟算出來的 v，四捨五入後一樣嗎
nfkc = lambda s: trad(unicodedata.normalize("NFKC", s)).replace("−", "-").replace("㎡", "m2")
SIZE = {4: 1000, 5: 100, 6: 1}  # 圖的 1 公尺是幾個單位


class Tally(Counter):
    """對過幾個、是哪些物件（got），還有看起來怪、但不敢說錯的（odd）。審圖頁用它標出「沒有任何程式對過的數字」。"""

    def __init__(self, *a):
        super().__init__(*a)
        self.got = defaultdict(set)
        self.odd = []
        self.real = {}  # 差一點點、不敢說錯的標高，量起來是多少。改圖前後拿來比的時候才講

    def hit(self, kind, *handles, n=None):
        self[kind] += len(handles) if n is None else n
        for h in handles:
            self.got[h].add(kind)


def spot(e):
    """單行文字放在哪：指定過對齊的（置中、靠右）看對齊點。它的插入點是 CAD 每次存檔自己重算的左下角，拿來用的話，同一張圖存過一次答案就不一樣。"""
    d = e.dxf
    return d.align_point if (d.halign or d.valign) and d.halign not in (3, 5) and d.hasattr("align_point") else d.insert


class Sheet:
    """讀進來的圖：每個看得到字的物件、它的位置，還有它印在哪一張。"""

    def __init__(self, path):
        self.path = path
        self.doc = d = sized(path)
        pages.lay_out(d, path)
        self.msp = d.modelspace()
        self.k = SIZE.get(d.header.get("$INSUNITS"), 1)
        self.vp = []
        self.txt = []
        self.dims = []
        self.paths = None
        self.tables = None  # profiles() 讀到的縱斷面資料表
        self.axes = []  # scales() 找到的高程軸：(哪一張, 直的畫成橫的幾倍)
        self.framed = set()  # 寫的長寬 slips.frames() 對過框了，rooms() 不用再對
        for name in d.layout_names_in_taborder():
            if name != "Model":
                self.vp += [
                    (name, v, s, w, {l.lower() for l in v.frozen_layers}) for v, s, w in vports(d.paperspace(name))
                ]
        for lay in d.layouts:
            for e in lay:
                t = e.dxftype()
                if hidden(e) or layer_of(e).startswith("*"):
                    continue  # 藏起來的，和動態圖塊的約束，都不是圖上的東西
                if t == "DIMENSION":
                    self.dims.append((lay.name, e))
                for a, s, p in self.read(e):
                    if s.strip():
                        self.txt.append(
                            (
                                lay.name if lay.name != "Model" else self.on(p, e.dxf.layer),
                                lay.name == "Model",
                                a.dxf.handle or e.dxf.handle,
                                nfkc(s),
                                p,
                                e,
                            )
                        )

    @staticmethod
    def read(e):
        t = e.dxftype()
        if t == "TEXT":
            yield e, said(e), spot(e)
        elif t == "MTEXT":
            yield e, e.plain_text(), e.dxf.insert
        elif t == "INSERT":
            yield from ((a, said(a), e.dxf.insert) for a in e.attribs)
        elif t == "MULTILEADER" and e.context.mtext:  # 位置用箭頭指到的點
            tip = [v for l in e.context.leaders for n in l.lines for v in n.vertices[:1]]
            yield e, fast_plain_mtext(e.context.mtext.default_content), tip[0] if tip else e.context.mtext.insert

    def on(self, p, layer):
        return next(
            (
                n
                for n, v, _, w, f in self.vp
                if w[0] <= p[0] <= w[2]
                and w[1] <= p[1] <= w[3]
                and layer.lower() not in f
                and (not v.dxf.get("view_twist_angle", 0) or seen_by(v, p[0], p[1]))
            ),
            "沒印出來",
        )

    def lines(self):
        """模型空間的線：[(物件, 頂點, 有沒有閉合)]。讀一次就記著，大圖不用每一種檢查都重讀。"""
        if self.paths is None:
            self.paths = []
            for e in self.msp:
                t = e.dxftype()
                if t == "LWPOLYLINE":
                    self.paths.append((e, [(x, y) for x, y in e.get_points("xy")], e.closed))
                elif t == "POLYLINE":
                    self.paths.append((e, [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices], e.is_closed))
                elif t == "LINE":
                    self.paths.append((e, [(v.x, v.y) for v in (e.dxf.start, e.dxf.end)], False))
        return self.paths


def tables(need):
    """需求資料夾裡的 csv 和 Excel：[檔名, 列數, {欄名: [數字]}]"""
    for f in sorted(Path(need).rglob("*")) if need else []:
        x = f.suffix.lower()
        if x == ".csv":
            T = {f.name: list(csv.reader(wording(f).splitlines()))}
        elif x == ".xlsx" and not f.name.startswith("~"):
            import ledger

            T = defaultdict(list)
            try:
                [T[f"{f.name} 第 {i} 張表"].append(r) for i, _, r in ledger.cells(f)]
            except Exception:
                continue  # 讀不了的 Excel，briefs 會說
        else:
            continue
        for name, rows in T.items():
            rows = [r for r in rows if any(c.strip() for c in r)]
            number = lambda c: re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", c)
            top = next(  # 表頭：下一列有數字、自己沒有的那一列，前面可能還有標題
                (
                    i
                    for i, (a, b) in enumerate(zip(rows, rows[1:]))
                    if not any(map(number, a)) and sum(bool(number(c)) for c in b) >= 2
                ),
                0,
            )
            cols = {}
            for i, h in enumerate(rows[top] if rows else []):
                try:
                    cols[h.strip().lower()] = [float(r[i]) for r in rows[top + 1 :]]
                except (ValueError, IndexError):
                    pass
            if rows:
                yield name, len(rows) - 1 - top, cols


LONG = 20000  # 需求比這多字的（整本計算書、規範）不拿來對：數字一多，碰巧一樣的會被當成對過


def briefs(need, count):
    """需求資料夾裡的文件：[(在哪, 字, 準不準)]。md、txt 一整份算一段；PDF、Word 一頁一段，字是程式抽的，不敢說一定對。
    規則和 agent 自己寫的不算需求。讀不到、太長的，寫進 count.odd，不要讓人以為對過了。"""
    import ledger

    out = []
    for f in sorted(Path(need).rglob("*")) if need else []:
        x = f.suffix.lower()
        if f.name in (
            "AGENTS.md",
            "CLAUDE.md",
            "README.md",
            "cad-standard.md",
            "notes.md",
            "changes.md",
        ) or f.parent.parts[-2:] == ("docs", "agent"):
            continue
        if x in (".md", ".txt"):
            out.append((f.name, wording(f).replace("*", ""), True))
        elif x in (".pdf", ".docx") and not f.name.startswith("~"):
            try:
                L = ledger.pages(f)
            except Exception as e:
                count.odd.append(f"需求 {f.name} 讀不到字，圖上的數字**沒有跟它對**：{str(e)[:80]}")
                continue
            if sum(len(re.sub(r"\s", "", s)) for _, s in L) > LONG:
                count.odd.append(f"需求 {f.name} 太長，圖上的數字**沒有跟它對**，重要的自己核對")
                continue
            out += [(f"{f.name} {w}", s, False) for w, s in L if s.strip()]
        elif x in (".doc", ".xls", ".odt", ".hwp"):
            count.odd.append(f"需求 {f.name} 這種格式讀不了，圖上的數字**沒有跟它對**。請對方另存成 PDF 或 {x[1:]}x")
    return out


def foot(p, pts):
    """點到折線最近的地方：(距離, 沿線里程, 那一段的方向角)"""
    best, s = (math.inf, 0, 0), 0
    for a, b in zip(pts, pts[1:]):
        n = math.dist(a, b)
        if n < 1e-9:
            continue
        u = min(max(((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / n**2, 0), 1)
        q = math.dist((p[0], p[1]), (a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])))
        if q < best[0]:
            best = (q, s + u * n, math.atan2(b[1] - a[1], b[0] - a[0]))
        s += n
    return best


def around(pts, r):
    """折線的外框，往外放 r。"""
    X, Y = [p[0] for p in pts], [p[1] for p in pts]
    return min(X) - r, min(Y) - r, max(X) + r, max(Y) + r


def finder(items, at):
    """給一個框，找出落在裡面的東西，照原本的順序。先照 x 排好，圖很大時不用每一條線都跟每一個比。"""
    L = sorted((at(q)[0], i) for i, q in enumerate(items))
    X = [x for x, _ in L]
    return lambda x0, y0, x1, y1: [
        items[i]
        for i in sorted(i for _, i in L[bisect_left(X, x0) : bisect_right(X, x1)])
        if y0 <= at(items[i])[1] <= y1
    ]


def as_drawn(t, m):
    """手打的尺寸 t 跟量到的 m 一不一樣：公尺、公分、公釐都算。"""
    return any(same(n, m * u) for n in figures(nfkc(t)) for u in (1, 1000, 100, 0.01, 0.001))


LEAST = rf"(?:[≥≧>]=?|不(?:得)?[小少]於|至少|最小|\bMIN\.?)\s*[:：]?\s*({N})|({N})\s*(?:mm|cm|m|公[釐分尺])?\s*\(?\s*(?:MIN\b|以上|最小)"
MOST = rf"(?:[≤≦<]=?|不(?:得)?[大多]於|不(?:得)?超過|至多|最大|\bMAX\.?)\s*[:：]?\s*({N})|({N})\s*(?:mm|cm|m|公[釐分尺])?\s*\(?\s*(?:MAX\b|以下|以內|最大)"


def within(t, m, k, fixed=False):
    """「≥60」「60 以上」「MAX.30」只說界線，不是說它就是這麼長：量到的在界線的那一邊就對。不是這種寫法是 None。
    k 是圖的 1 公尺幾個單位。界線不會剛好等於量到的，單位要另外猜：有一個單位讓兩邊差不多大（三倍以內）就照它比，沒有就寬一點，哪個單位成立都算對。"""
    way, hit = next(((w, x) for w, p in ((1, LEAST), (-1, MOST)) if (x := re.search(p, t, re.I))), (0, None))
    if not hit:
        return None
    n = val(hit[1] or hit[2])
    L = [m * u for u in ({1} if fixed else {1, 1 / k, 100 / k, 1000 / k})]
    L = [v for v in L if n and 1 / 3 <= v / n <= 3] or L
    return any(way * (v - n) >= -1e-6 for v in L)


def figures(t):
    """尺寸的字裡面，是尺寸的那幾個數字。「A1 W=1.000 m」的 1 是橋台的名字，不算。"""
    return re.findall(rf"(?<![A-Za-z\d.,]){N}", t) or re.findall(N, t)


def scaled(off):
    """好幾個不一樣長的尺寸，手打的跟量到的都差同一個倍數：那一塊是照別的比例畫的，不是每一個都打錯。
    回傳 ([(倍數, 哪幾個)], 剩下的)。差不到一成的不算，那比較像真的打錯。"""
    G, rest = [], []
    for q in off:
        _, t, m, _, ns = q
        r = val(ns[0]) / m if len(ns) == 1 and m else 0
        loose = ulp(ns[0]) / 2 / max(val(ns[0]), 1e-9) + 0.001  # 印的字只到小數幾位，倍數也就只準到這裡
        g = r and abs(r - 1) > 0.1 and next((g for g in G if g[0] == q[0] and abs(r / g[1] - 1) <= loose + g[2]), None)
        if g:
            g[3].append(q)
        elif r and abs(r - 1) > 0.1:
            G.append((q[0], r, loose, [q]))
        else:
            rest.append(q)
    same_ = [(r, L) for _, r, _, L in G if len({val(q[4][0]) for q in L}) > 1]
    used = {id(q) for _, L in same_ for q in L}
    return same_, [q for q in off if id(q) not in used]


def typed_dims(S, T, count):
    """尺寸的數字是手打的，跟量到的不一樣。"""
    off = []  # [(哪一張, 手打的字, 量到的, 物件, 裡面的數字)]
    loose = {}  # 寫了不按比例的小圖：{哪一張: [(手打的字, 量到的, 差幾倍, 物件)]}
    for where, e in S.dims:
        t = nfkc(fast_plain_mtext(e.dxf.get("text", "")))
        ns = re.findall(N, t)
        if t.strip() == "<>":
            t = ""  # 沒有手打，CAD 自己量的
        if e.dimtype in (2, 5) or re.search(r"\d\s*['\"′″]", t) or t and (not ns or "<>" in t):  # 呎吋的分數不比
            continue
        free = lambda: unscaled(  # 沒有手打的，張數多才需要看，字多的圖不要每個尺寸都找一次
            [(s, p[0], p[1]) for w, m, _, s, p, _ in S.txt if (m if where == "Model" else w == where)], e.dxf.defpoint
        )
        if not ns:
            loose.setdefault(where, []).append(("", 0, 1, e, free))
            continue
        m = e.get_measurement() * times(e)
        if free():
            if len(ns) == 1 and m:
                loose.setdefault(where, []).append((t, m, val(ns[0]) / m, e, None))
            continue  # 圖名寫了 N.T.S.，量出來的長度本來就不算數。沒有對過，照樣標橘色
        count.hit("手打的尺寸", e.dxf.handle)
        ok = within(t, m, S.k or 1, times(e) != 1) if len(figures(t)) == 1 else None
        if not (as_drawn(t, m) if ok is None else ok):
            off.append((where, t, m, e, figures(t)))
    on = lambda w, e: S.on(e.dxf.defpoint, e.dxf.layer) if w == "Model" else w
    some, off = scaled(off)
    for r, L in some:
        count.odd.append(
            f"有 {len(L)} 個手打的尺寸，都是量到的 {r:.3g} 倍，看起來那一塊是照別的比例畫的，沒有當成錯；應該照實際大小畫的話就是畫錯了："
            + "、".join(f"寫 {t}、畫的是 {m:.4g}（{on(w, e)}，#{e.dxf.handle}）" for w, t, m, e, _ in L[:4])
            + "…" * (len(L) > 4)
        )
    for w, t, m, e, _ in off:
        yield f"尺寸寫 {t}，實際量是 {m:.4g}（{on(w, e)}，物件 #{e.dxf.handle}）"
    for (
        L
    ) in loose.values():  # 說是不按比例，其實多半還是照比例畫的：同一張圖差不多倍數都一樣，只有幾個不一樣，那幾個要看
        if not any(t for t, *_ in L):
            continue
        L = [x for x in L if x[4] is None or x[4]()]
        r = Counter(float(f"{x[2]:.2g}") for x in L).most_common(1)[0][0]
        same_ = [x for x in L if abs(x[2] / r - 1) < 0.03]
        odd = [x for x in L if x[0] and x not in same_]
        if len(same_) >= 5 and 0 < len(odd) <= 0.3 * len(L):
            count.odd.append(
                f"寫了不按比例的圖上，{len(same_)} 個尺寸都"
                + ("跟畫的一樣" if r == 1 else f"是畫的 {r:g} 倍")
                + f"，有 {len(odd)} 個跟畫的對不上："
                + "、".join(f"寫 {t}、畫的是 {m * r:.4g}（#{e.dxf.handle}）" for t, m, _, e, _ in odd[:6])
                + "…" * (len(odd) > 6)
            )


def sums(S, T, count):
    """寫在圖上的算式和大小比較，重算一次。"""
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(rf"{START}(?<![A-Za-z])({N}(?:\s*[×*÷/+@-]\s*{N})+)\s*[=≒≈]\s*({N})", s):
            f = lambda q: eval(re.sub(r"[×@]", "*", q).replace("÷", "/").replace(",", ""))  # 只會有數字和 + - * /
            parts = re.split(rf"({N})", m[1])
            try:
                v = f(m[1])
                slack = sum(
                    abs(f("".join(parts[:i] + [str(val(parts[i]) + ulp(parts[i]) / 2)] + parts[i + 1 :])) - v)
                    for i in range(1, len(parts), 2)
                    if "." in parts[i]
                )
            except (ZeroDivisionError, SyntaxError):
                continue
            count.hit("算式", h)
            if not same(m[2], v, slack):
                yield f"算式「{m[0]}」算出來是 {v:.4g}（{where}，物件 #{h}）"
        for m in re.finditer(rf"({N})\s*([a-zA-Z%/]*[23]?)\s*([≥≧≤≦<>])\s*({N})\s*([a-zA-Z%/]*[23]?)", s):
            if m[2] and m[5] and m[2] != m[5]:
                continue
            a, b = val(m[1]), val(m[4])
            count.hit("大小比較", h)
            if not (a >= b if m[3] in "≥≧" else a <= b if m[3] in "≤≦" else a < b if m[3] == "<" else a > b):
                yield f"「{m[0]}」不成立（{where}，物件 #{h}）"


def survey(S, T, count):
    """說明寫的測點數、界線和中心線的點、座標標註，跟測量檔對。"""
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(r"(\d+)\s*個?\s*測點|測點\s*(?:共|數)?\s*(\d+)\s*[個點]", s):
            n = int(m[1] or m[2])
            rows = [(f, r) for f, r, _ in T]
            if rows:
                count.hit("測點數", h)
            if rows and n not in [r for _, r in rows]:
                f, r = min(rows, key=lambda x: abs(x[1] - n))
                yield f"說明寫 {n} 個測點，{f} 有 {r} 個（{where}，物件 #{h}）"
    paths = (
        [
            (e, q, shut, (min(x for x, _ in q), min(y for _, y in q), max(x for x, _ in q), max(y for _, y in q)))
            for e, q, shut in S.lines()
            if q
        ]
        if T
        else []
    )
    known = []
    for f, _, c in T:
        x, y = c.get("x", c.get("e")), c.get("y", c.get("n"))
        if not x or not y or len(x) < 3:
            continue
        known += zip(x, y)
        pts = [(a * S.k, b * S.k) for a, b in zip(x, y)]
        near = [
            q
            for q in paths
            if len(q[1]) > 2
            and sum(q[3][0] - S.k <= a <= q[3][2] + S.k and q[3][1] - S.k <= b <= q[3][3] + S.k for a, b in pts)
            >= len(pts) / 2
        ]
        best = max(
            (
                (sum(foot(p, q + q[:1] if shut else q)[0] < 0.01 * S.k for p in pts), e, q + q[:1] if shut else q)
                for e, q, shut, _ in near
            ),
            key=lambda r: r[0],
            default=(0, None, None),
        )
        if best[0] < len(pts) / 2:
            if re.search("bound|界", f):
                yield f"圖上找不到跟 {f} 一樣的線"
            continue
        count["測量點"] += len(pts)
        for i, p in enumerate(pts, 1):
            g = foot(p, best[2])[0]
            if g >= 0.01 * S.k:
                q = min(best[2], key=lambda v: math.dist(v, p))
                yield f"{f} 第 {i} 點 ({p[0] / S.k:.10g}, {p[1] / S.k:.10g}) 不在圖上的線上，離 {g / S.k:.2f} m，最近的頂點是 ({q[0] / S.k:.2f}, {q[1] / S.k:.2f})（{S.on(p, best[1].dxf.layer)}，物件 #{best[1].dxf.handle}）"
    if not known:
        return
    for where, model, h, s, p, e in S.txt:
        m = re.fullmatch(rf"\(\s*({N})\s*,\s*({N})\s*\)", s.strip())
        if m and model:
            count.hit("座標標註", h)
            q = (val(m[1]), val(m[2]))
            if (
                e.dxftype() in ("TEXT", "MTEXT")
                and math.dist((q[0] * S.k, q[1] * S.k), (p[0], p[1])) > 12 * words(e)[1]
            ):
                yield f"座標標註 {m[0]} 標在 ({p[0] / S.k:.1f}, {p[1] / S.k:.1f}) 旁邊，離那個座標很遠（{where}，物件 #{h}）"
            elif q not in known and not any(
                math.dist((q[0] * S.k, q[1] * S.k), v) < 0.01 * S.k for _, vs, _, _ in paths for v in vs
            ):
                yield f"座標標註 {m[0]} 的位置沒有點（{where}，物件 #{h}）"
        for a in re.findall(r"\d{5,}\.\d{2,}", s):
            count.hit("座標標註", h)
            near = min((v for q in known for v in q), key=lambda v: abs(v - val(a)))
            if not same(a, near) and abs(near - val(a)) < 1:
                yield f"座標寫 {a}，測量檔最近的是 {near}（{where}，物件 #{h}）"
            elif abs(near - val(a)) >= 1 and (
                v := next(
                    (
                        v
                        for q in known
                        for v in (f"{c:.{len(a.split('.')[1])}f}" for c in q)
                        if len(v) == len(a) and sum(x != y for x, y in zip(v, a)) == 1
                    ),
                    None,
                )
            ):
                yield f"座標寫 {a}，跟測量檔的 {v} 只差一個字，像是抄錯（{where}，物件 #{h}）"


POINT = r"溝底|溝頂|渠底|渠頂|管底|管頂|井底|地面|地盤|高程|標高|現況|設計|計曲線|等高線"  # 每個位置本來就不同，不能拿同名的比


def names(s):
    """從一段字裡拿出（名稱, 種類, 數字字串, 單位）。同一句裡沒寫主詞的，接前面的主詞。"""
    for line in re.split(r"[。;\n]", nfkc(s)):
        who = ""
        for part in re.split(r"[、,](?!\d{3}\b)", line):
            m = re.search(rf"([\u4e00-\u9fffA-Z ()]*?)\s*(?:是|為|約|高程)?\s*EL\.?\s*({N})", part)
            if m and (n := re.sub(r"\(.*?\)|[ ()]", "", m[1])) and not re.search(POINT, n):
                yield n, "高程", m[2], "m"
            m = re.search(
                rf"([\u4e00-\u9fffA-Z ()]*?)(厚|淨寬|淨深|淨高|寬|高|外伸|直徑)\s*(?:度|是|為|約|[HBDTφ])?\s*=?\s*({N})\s*(mm|cm|m|公分|公尺)?(?![\d:×/%])",
                part,
            )
            if m:
                n = re.sub(r"\(.*?\)|[ ()]", "", m[1])
                n = re.sub(r"^.*(?:的|處)", "", n)
                who = n or who
                if who or m[2] in ("淨寬", "淨高"):
                    yield who, m[2], m[3], m[4] or ""  # 沒寫是誰的，只跟需求裡也沒寫的比


UNIT = {"mm": 0.001, "cm": 0.01, "公分": 0.01, "m": 1, "公尺": 1}
scale = lambda u: [UNIT[u]] if u else UNIT.values()  # 沒寫單位的，每一種都可能
_U = "mm|cm|m|公分|公尺"
_ONE = rf"{N}(?:\s*(?:{_U}))?"
TIMES = re.compile(rf"(?<![\d.×xX*])({_ONE}(?:\s*[×xX*]\s*{_ONE}){{1,2}})(?!\s*[×xX*]?\s*[\d.:/%])")


def named(S, need, count):
    """同一個名稱（像池底、底版厚）在各張圖和需求寫的值要一樣。"""
    meters = lambda t, u: {round(val(t) * f, 5) for f in scale(u)}
    got = defaultdict(list)
    for where, _, h, s, _, _ in S.txt:
        [got[n, k].append((t, meters(t, u), f"{where}，物件 #{h}", h)) for n, k, t, u in names(s)]
    told = defaultdict(list)
    for at, text, sure in need:
        [told[n, k].append((t + u, meters(t, u), "" if sure else at)) for n, k, t, u in names(text)]
    for key, g in got.items():
        n = key[0] + ("" if key[1] == "高程" else key[1])
        want = told.get(key, [])
        if want and all(w[1] & want[0][1] for w in want):
            count.hit("同名的值", *(a[3] for a in g))
            if not any(a[1] & want[0][1] for a in g):
                at = next((w[2] for w in want if w[2]), "") if all(w[2] for w in want) else ""
                more = "、".join(f"#{a[3]}" for a in g[1:7])
                bad = f"{n}寫 {'、'.join(sorted({a[0] for a in g}))}，需求{f'（{at}）' if at else ''}是 {want[0][0]}（{g[0][2]}{f'；還有 {more}' if more else ''}）"
                if at:
                    count.odd.append(bad)
                else:
                    yield bad
                continue
        if len(g) < 3 or not key[0]:
            continue
        top = max(g, key=lambda a: sum(bool(a[1] & b[1]) for b in g))
        odd = [a for a in g if not a[1] & top[1]]
        count.hit("同名的值", *(a[3] for a in g), n=0 if want else None)
        if len(odd) == 1:
            yield f"{n}這裡寫 {odd[0][0]}，另外 {len(g) - 1} 處寫 {top[0]}（{odd[0][2]}）"


def boxes(s):
    """寫成連乘的大小：（什麼東西, 幾個數字, 單位, 原文）。「集水坑 50×50×30 cm」「60 × 60 × 30 cm 的集水坑」「設 1.0 × 1.0 m 集水坑」。"""
    for line in re.split(r"[。;\n|]", nfkc(s)):
        for m in TIMES.finditer(line):
            a = re.search(r"([\u4e00-\u9fff]{2,8})\s*[:(]?\s*$", line[: m.start()])
            b = re.match(r"\s*(的)?\s*([\u4e00-\u9fff]{2,8})", line[m.end() :])
            after = b and (b[1] or not a or re.search("[設有和與及為是作做挖留開用]$", a[1]))
            n = re.sub("[淨內外]$", "", b[2] if after else a[1] if a else "")
            if len(n) > 1 and not re.match("[既現原]有", n):
                yield n, re.findall(N, m[1]), (re.findall(_U, m[1]) or [""])[-1], m[0]


def sizes(S, need, count):
    """寫成「集水坑 50×50×30 cm」的，跟需求寫的一樣大嗎。圖上有好幾種大小的，有一個對得起來就不說。"""
    told, got = defaultdict(list), defaultdict(list)
    for at, text, sure in need:
        for n, v, u, raw in boxes(text):
            told[n].append((v, u, raw, "" if sure else at))
    for where, _, h, s, _, _ in S.txt if told else []:
        for n, v, u, raw in boxes(s):
            [got[k].append((v, u, raw, where, h)) for k in told if n.endswith(k) or k.endswith(n)]
    each = lambda q: {tuple(sorted(round(val(x) * f, 4) for x in q[0])) for f in scale(q[1])}
    for k, G in got.items():
        W = told[k]
        if ok := [g[4] for g in G if any(each(g) & each(w) for w in W)]:
            count.hit("同名的值", *ok)
            continue
        _, _, raw, where, h = G[0]
        at = W[0][3] if all(w[3] for w in W) else ""
        bad = f"{k}寫 {raw}，需求{f'（{at}）' if at else ''}是 {W[0][2]}（{where}，物件 #{h}）"
        if at:
            count.odd.append(bad)
        else:
            yield bad


def lacking(S, need, count):
    """需求寫了名字和尺寸（牆厚 35 cm），圖上從頭到尾沒標的。表格裡光一個數字的不算有標，除非整張圖都沒有標註物件。"""
    told = nfkc("\n".join(text for _, text, _ in need))
    want = dict.fromkeys(q for q in names(told) if q[0])
    want = [q for q in want if not re.search(rf"{START}{re.escape(q[2])}\s*{q[3]}\s*以[上下內]", told)]
    if not want:
        return
    have, bare = set(), set()  # 都換成公尺，到公釐
    for *_, s, _, _ in S.txt:
        put = bare if S.dims and re.fullmatch(rf"\s*[-+±]?{N}\s*", s) else have
        for m in re.finditer(rf"{START}({N})\s*({_U})?(?![a-zA-Z\d%/:])", s):
            put.update(round(val(m[1]) * f, 3) for f in scale(m[2]))
    for _, e in S.dims:
        t = nfkc(fast_plain_mtext(e.dxf.get("text", "")))
        have.update(round(val(m[1]) * f, 3) for m in re.finditer(rf"({N})\s*({_U})?", t) for f in scale(m[2]))
        if v := measured(e):
            have.update(round(v * f, 3) for f in UNIT.values())
    lost = [
        f"{n}{'' if k == '高程' else k} {'EL.' if k == '高程' else ''}{t}{'' if k == '高程' or not u else ' ' + u}"
        for n, k, t, u in want
        if not {round(val(t) * f, 3) for f in scale(u)} & (have | bare if k == "高程" else have)
    ]
    if len(lost) > 8 and 2 * len(lost) > len(want):
        count.odd.append(
            f"需求寫的 {len(want)} 個尺寸，有 {len(lost)} 個這個檔裡找不到，像是別張圖或計算書裡的，**沒有一個一個對**：{'、'.join(lost[:3])}…"
        )
    elif lost:
        count.odd.append(f"需求寫了、這個檔裡找不到的尺寸 {len(lost)} 個：{'、'.join(lost)}。沒有標，還是畫成別的？")
    return ()


def absent(S, need, count):
    """需求寫了要設、要有的東西（「池內設爬梯一處」「要有孔口、欄杆」），這個檔從頭到尾一個字都沒有提到。"""
    from han import trad

    told = trad(nfkc("\n".join(text for _, text, _ in need)))
    size = rf"(?:{N}\s*[×xX*]\s*)*{N}\s*{_U}?\s*的?"
    many = r"[一二兩三四五六七八九十\d]+\s*[處座支個道組台樘]"
    want = [
        m[1] or m[2]
        for m in re.finditer(
            rf"(?:增設|加設|設置|裝設|(?<![建假預])設(?![計定施備想]))\s*(?:(?:{many}|{size})\s*([\u4e00-\u9fff]{{2,6}})|([\u4e00-\u9fff]{{2,6}}?)\s*{many})",
            told,
        )
    ]
    for m in re.finditer(r"(?:要|需|應|須)(?:標|畫|有|包括|包含)(?:出|明)?([^。；;\n]{4,120})", told):
        s = re.sub(r"[（(][^）)]*[）)]", "", m[1])
        want += (
            [q for q in re.split(r"[、,，和與及]", s) if re.fullmatch(r"[\u4e00-\u9fff]{2,5}", q)] if "、" in s else []
        )
    if not want:
        return ()
    way = "[圖標線針]|尺寸|比例|流向|高程|水位|說明|所有|各|位置|範圍|編號|方向|[剖平斷立]面|單位|日期|名稱|數量|面積|坡度|間距|[厚寬長深高]度|計算"
    want = [q for q in want if not re.search(way, q)]  # 要怎麼畫、怎麼標的，不是要蓋的東西
    have = re.sub(r"\s", "", trad(nfkc("".join(s for *_, s, _, _ in S.txt))))
    if len(have) < 60:  # 圖上幾乎沒有字，沒得比
        return ()
    lost = [q for q in dict.fromkeys(want) if q not in have and not (len(q) > 2 and q[-2:] in have)]
    if lost and len(lost) <= max(3, 0.4 * len(set(want))):  # 大半都沒有，是別的檔的事
        count.odd.append(f"需求寫了要有、這個檔一個字都沒提到的：{'、'.join(lost[:8])}。是沒畫，還是圖上換了名字？")
    return ()


def flow(S, T, count):
    """沿著溝或管：流向箭頭要從高的底高指到低的底高。箭頭圖塊原本朝哪邊，由多數決定。"""
    inv = [
        (p, val(m[2]), m[1] == "井")
        for _, model, _, s, p, e in S.txt
        if model and e.dxftype() == "MULTILEADER" and (m := re.search(rf"(溝|管|渠|井)底[^\d]{{0,12}}?({N})", s))
    ]  # 井底有沉泥，比溝底低，兩種不能互相比
    arrows = [
        e
        for e in S.msp.query("INSERT")
        if re.search("flow|arrow|流向", e.dxf.name, re.I) and "north" not in e.dxf.name.lower()
    ]
    seen = []
    if len(inv) < 2 or not arrows:
        return
    low, some = finder(inv, lambda q: q[0]), finder(arrows, lambda a: a.dxf.insert)
    for e, pts, shut in S.lines():
        if shut or len(pts) < 2:
            continue
        box = around(pts, 0.35 * S.k)
        both = sorted((g[1], z, pit) for p, z, pit in low(*box) if (g := foot(p, pts))[0] < 0.35 * S.k)
        on = max(([q[:2] for q in both if q[2] == pit] for pit in (False, True)), key=len)
        if len(on) < 2:
            continue
        for a in some(*box):
            d, s, ang = foot(a.dxf.insert, pts)
            lo, hi = [q for q in on if q[0] < s - 1e-6], [q for q in on if q[0] > s + 1e-6]
            if d < 0.1 * S.k and lo and hi and lo[-1][1] != hi[0][1]:
                seen.append(
                    (
                        a,
                        round(math.degrees(ang + (math.pi if lo[-1][1] < hi[0][1] else 0)) - a.dxf.rotation) % 360,
                        lo[-1],
                        hi[0],
                        e,
                    )
                )
    if len(seen) < 4:
        return
    count.hit("流向箭頭", *(a.dxf.handle for a, *_ in seen))
    base = Counter(round(r / 90) % 4 for _, r, *_ in seen).most_common(1)[0][0]
    bad = defaultdict(list)
    total = Counter((lo, hi) for _, _, lo, hi, _ in seen)
    for a, r, lo, hi, e in seen:
        if round(r / 90) % 4 != base:
            bad[lo, hi, e.dxf.layer].append(a)
    for (lo, hi, layer), g in bad.items():
        up, dn = (hi, lo) if lo[1] < hi[1] else (lo, hi)
        p = g[0].dxf.insert
        far = (hi[0] - lo[0]) / S.k
        yield (
            f"流向箭頭往高處指：這一段底高由 {up[1]:.2f} 降到 {dn[1]:.2f}（長 {far:.1f} m），箭頭指反方向"
            + ("，整段都是，也可能是底高標錯而變成逆坡" if len(g) == total[lo, hi] else "")
            + f"（{S.on(p, g[0].dxf.layer)}，物件 {'、'.join('#' + a.dxf.handle for a in g)}）"
        )


def contour(S, T, count):
    """圖例寫的等高線間距，跟線上的高程對。"""
    z = defaultdict(set)
    for e in S.msp.query("LWPOLYLINE POLYLINE"):
        h = e.dxf.elevation if e.dxftype() == "LWPOLYLINE" else e.dxf.elevation.z
        if abs(h) > 1e-6:
            z[e.dxf.layer].add(round(h / S.k, 3))
    z = {l: sorted(v) for l, v in z.items() if len(v) >= 4}
    if not z:
        return
    gap = lambda v: min(round(b - a, 3) for a, b in zip(v, v[1:]))
    fine = gap(sorted(set().union(*z.values())))
    each = {gap(v) for v in z.values()}
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(rf"(等高線|計曲線|首曲線)\s*(?:間距)?\s*\(?\s*({N})\s*m", s):
            count.hit("等高線間距", h)
            if not (val(m[2]) in each if m[1] == "計曲線" else val(m[2]) == fine):
                yield f"寫「{m[1]} {m[2]} m」，圖上畫的間距是 {'、'.join(f'{g:g}' for g in sorted(each | {fine}))} m（{where}，物件 #{h}）"


def lanes(L):
    """[(橫向位置, 沿線位置, 數字, 物件, 字, 字高)] 分成一排一排。照間距分，不用四捨五入，才不會差一點點就分到兩排。"""
    out = []
    for q in sorted(L):
        if out and q[0] - out[-1][0][0] <= q[-1] and q[0] - out[-1][-1][0] <= q[-1] / 2:
            out[-1].append(q)
        else:
            out.append([q])
    return [[q[1:] for q in r] for r in out]


def scales(S, T, count):
    """一排刻度（樁號、方格坐標、高程軸）：數字要跟位置成比例，有一個不在線上就是標錯或標錯地方。"""
    g = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        t = s.strip()
        if e.dxftype() not in ("TEXT", "MTEXT") or not (
            m := re.fullmatch(
                rf"(?P<k>\d+)[Kk]?\+(?P<m>\d{{3}}(?:\.\d+)?)|(?P<a>[ENXY])\s*=?\s*(?P<n>{N})|(?P<v>\d{{1,4}}(?:\.\d+)?)",
                t,
            )
        ):
            continue
        size = e.dxf.height if e.dxftype() == "TEXT" else e.dxf.char_height
        x, y = mid(e, t) if e.dxftype() == "TEXT" else (p[0], p[1])
        q = 5 * size
        rot = round(e.get_rotation() if e.dxftype() == "MTEXT" else e.dxf.get("rotation", 0)) % 180
        v = int(m["k"]) * 1000 + float(m["m"]) if m["k"] else val(m["n"] or m["v"])
        kind = "樁" if m["k"] else m["a"] or "數"
        it = (v, h, t, size)
        if kind != "數":
            g[where, model, e.dxf.layer, kind, "橫", rot].append((y, x, *it))
        g[where, model, e.dxf.layer, kind, "直", rot].append((x, y, *it))
    for (where, model, _, kind, way, _), L in ((k, r) for k, v in g.items() for r in lanes(v)):
        L = sorted(set(L))
        size = L[0][4]
        while 4 <= len(L) <= 120 and len({q[1] for q in L}) >= 4:  # 上下兩個縱斷面的高程軸會排成一排，一條一條拿掉
            best, a, b = [], 0, 0
            for p, q in combinations(L, 2):  # 找最多刻度落在上面的那條線：數字 = a × 位置 + b
                if abs(q[0] - p[0]) < size or p[1] == q[1]:
                    continue
                m = (q[1] - p[1]) / (q[0] - p[0])
                on = [r for r in L if abs(r[1] - p[1] - m * (r[0] - p[0])) < abs(m) * size]
                if len(on) > len(best):
                    best, a, b = on, m, p[1] - m * p[0]
            if len(best) < 4 or kind != "數" and len(best) < 0.75 * len(L):
                break
            off = [q for q in L if q not in best and abs(q[1] - a * q[0] - b) > 2.5 * abs(a) * size]
            more = kind == "數"
            L = [q for q in L if q not in best] if more else []
            if more:  # 高程軸：每一格要一樣大。中間剛好少一格、那裡又有一個別的數字，才說它標錯
                step = [round(q[1] - p[1], 6) for p, q in zip(best, best[1:])]
                low = min(step, key=abs)
                if not low:  # 同一個數字連著出現，不是高程軸
                    continue
                gap = [round(p[1] + low, 6) for p, q in zip(best, best[1:]) if abs(q[1] - p[1] - 2 * low) < 1e-6]
                if (
                    any(abs(t / low - round(t / low)) > 1e-3 for t in step)
                    or len(set(step)) > 2
                    or "." not in best[0][3]
                    and len(best) < 5
                ):
                    continue
                off = [q for q in off if any(abs(a * q[0] + b - v) < abs(a) * size * 0.5 for v in gap)]
            count.hit("刻度", *(q[2] for q in best))
            if more and model and way == "直" and a > 0:
                S.axes.append((where, S.k / a))
            yield from (
                f"刻度「{q[3]}」標的位置，照同一排其他的算應該是 {a * q[0] + b:.6g}（{where}，物件 #{q[2]}）"
                for q in off
                if more or len(off) <= 0.25 * (len(best) + len(off))
            )


def levels_on(S, T, count):
    """等高線上寫的高程，要跟那條線的 Z 一樣。"""
    L = [
        (e, q, (e.dxf.elevation if e.dxftype() == "LWPOLYLINE" else e.dxf.elevation.z) / S.k)
        for e, q, _ in S.lines()
        if e.dxftype() in ("LWPOLYLINE", "POLYLINE")
    ]
    L = [
        (e, q, z, (min(x for x, _ in q), min(y for _, y in q), max(x for x, _ in q), max(y for _, y in q)))
        for e, q, z in L
        if abs(z) > 1e-6 and len(q) > 2
    ]
    if len({round(z, 3) for _, _, z, _ in L}) < 4:
        return
    for where, model, h, s, p, e in S.txt:
        if not model or e.dxftype() not in ("TEXT", "MTEXT") or not re.fullmatch(r"\d{1,4}(?:\.\d{1,3})?", s.strip()):
            continue
        size = e.dxf.height if e.dxftype() == "TEXT" else e.dxf.char_height
        t = s.strip()
        c = mid(e, t) if e.dxftype() == "TEXT" else (p[0], p[1])
        r = 3 * size
        D = sorted(
            (foot(c, q)[0], z, o.dxf.layer)
            for o, q, z, w in L
            if w[0] - r <= c[0] <= w[2] + r and w[1] - r <= c[1] <= w[3] + r
        )
        D = [d for d in D if d[0] < r]
        if not D:
            continue
        if any(same(t, z) for _, z, _ in D):
            count.hit("等高線註記", h)
        elif D[0][0] < size and re.search("CONT|TOPO|等高|曲線", e.dxf.layer + D[0][2], re.I):
            count.hit("等高線註記", h)
            yield f"等高線上寫 {t}，那條線的高程是 {D[0][1]:g}（{where}，物件 #{h}）"


def corners(S, T, count):
    """坐標表裡的坐標，圖上（或掛著的底圖上）真的有那個點。只認有的，沒有的不敢說錯，留給人看。"""
    big = [
        (h, a)
        for _, _, h, s, _, _ in S.txt
        for a in re.findall(r"(?<![\d.])\d{5,7}\.\d{2,3}(?!\d)", s)
        if not count.got.get(h)
    ]
    if not big:
        return
    import bisect, xrefs

    V = [np.array([p for _, q, _ in S.lines() for p in q] or np.zeros((0, 2)), float) / S.k]  # 一組一組的 (x, y)，公尺

    own = np.array(
        [p for _, q, _ in S.lines() for p in q]
        + [(e.dxf.insert.x, e.dxf.insert.y) for e in S.msp.query("INSERT")]
        + [(e.dxf.center.x, e.dxf.center.y) for e in S.msp.query("CIRCLE")]
        + [tuple(np.mean(q[:4], 0)) for _, q, shut in S.lines() if shut and len(q) in (4, 5)]
    )  # 陰井的坐標是框的中心
    for e in S.msp.query("INSERT"):  # 圖是自己的坐標、底圖是 TWD97：把我們畫的點換算過去
        if e.dxf.name in {b.name for b in xrefs.blocks(S.doc)} and len(own):
            m = e.matrix44()
            try:
                m.inverse()
            except ZeroDivisionError:
                continue
            q = np.array([m.transform((x, y, 0)) for x, y in own])[:, :2]
            if (np.abs(q[:, 1]) > 1e5).mean() > 0.5:
                V.append(q)
    for f in {xrefs.find(S.path, b) for b in xrefs.blocks(S.doc)} - {None}:
        try:
            d = xrefs.open_ref(f)
        except Exception:
            continue
        k = SIZE.get(d.header.get("$INSUNITS"), 1)
        q = [
            (p[0] / k, p[1] / k)
            for e in d.modelspace().query("LINE LWPOLYLINE POINT CIRCLE INSERT")
            for p in (
                [e.dxf.start, e.dxf.end]
                if e.dxftype() == "LINE"
                else e.get_points("xy")
                if e.dxftype() == "LWPOLYLINE"
                else [e.dxf.location]
                if e.dxftype() == "POINT"
                else [e.dxf.center]
                if e.dxftype() == "CIRCLE"
                else [e.dxf.insert]
            )
        ]
        V.append(np.array(q or np.zeros((0, 2)), float))
    V = np.unique(np.round(np.vstack(V), 3), axis=0)
    A = np.unique(V).tolist()
    for h, a in big:
        i = bisect.bisect(A, val(a))
        u = 0.51 * ulp(a)
        if any(abs(A[j] - val(a)) <= u for j in (i - 1, i) if 0 <= j < len(A)):
            count.hit("坐標表", h)
    # 一列兩個坐標，圖上有一個點對得上其中一個、另一個只差一兩個數字：就是抄錯。大部分的列要都對得上才敢說
    near = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        L = re.findall(r"(?<![\d.])\d{5,7}\.\d{2,3}(?!\d)", s)
        if len(L) == 2:
            near[where, h].append((L[0], h, s))
            near[where, h].append((L[1], h, s))
        elif len(L) == 1:
            y = level(e, s, p)
            near[where, model, round(y / S.k if model else y, 1)].append((L[0], h, s, p[0]))
    close = lambda a, b: (
        len(a) == len(b)
        and (
            sum(x != y for x, y in zip(a, b)) <= 1 or sum(x != y for x, y in zip(a, b)) == 2 and sorted(a) == sorted(b)
        )
    )
    good, bad = 0, []
    for key, L in near.items():
        L.sort(key=lambda q: q[3:])
        for (a, ha, *_), (b, hb, *_) in zip(L[::2], L[1::2]):
            for x, y, hx, hy in ((a, b, ha, hb), (b, a, hb, ha)):  # (N, E) 和 (E, N) 都有人寫
                i, j = np.abs(V[:, 0] - val(x)) <= 0.51 * ulp(x), np.abs(V[:, 1] - val(y)) <= 0.51 * ulp(y)
                if (i & j).any():
                    good += 1
                    break
                W = [(x, f"{v:.{len(x.partition('.')[2])}f}", hx) for v in V[j & ~i, 0]] + [
                    (y, f"{v:.{len(y.partition('.')[2])}f}", hy) for v in V[i & ~j, 1]
                ]
                if W := {q for q in W if close(q[0], q[1])}:
                    bad.append((key[0], W))
    if good >= 3 and len(bad) <= good / 3:
        for where, W in bad:
            if len({q[2] for q in W}) == 1:
                yield f"坐標寫 {next(iter(W))[0]}，圖上那個點是 {'、'.join(sorted(q[1] for q in W)[:3])}；其他 {good} 個點都對得上（{where}，物件 #{next(iter(W))[2]}）"


def rows(S, T, count):
    """圖下方的資料列：跟測量檔同一欄對，兩列相減應該固定的也對，三列有加減關係的（地面高－溝底高＝深度）也對。"""
    grid = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        if e.dxftype() == "TEXT":
            y = level(e, s, p)
            grid[where, model, round(y / S.k if model else y, 1)].append((round(p[0] / S.k, 2), s.strip(), h))
    band, short = [], []
    for (where, _, _), g in grid.items():
        g.sort()
        head = " ".join(t for _, t, _ in g if not re.match(rf"[-+]?{N}\D?$", t))[:14]
        v = [(x, re.match(N, t)[0], h) for x, t, h in g if re.match(rf"{N}\D?$", t)]
        if len(v) >= 5:
            band.append((where, head, v))
        elif len(v) >= 3 and re.search(r"[^\W\d_]", head):  # 只有三、四格的，湊巧相等的機會大，列名寫著深或差才對
            short.append((where, head, v))
    for where, head, v in band:
        for f, _, c in T:
            for k, col in c.items():
                if len(col) != len(v):
                    continue
                hit = [same(t, q) for (_, t, _), q in zip(v, col)]
                if sum(hit) < 0.6 * len(v):
                    continue
                count.hit("資料列", *(h for *_, h in v))
                yield from (
                    f"資料列「{head}」第 {i} 格寫 {t}，{f} 的 {k} 是 {q:g}（{where}，物件 #{h}）"
                    for i, ((_, t, h), q, ok) in enumerate(zip(v, col, hit), 1)
                    if not ok
                )
    for (w1, h1, a), (w2, h2, b) in combinations(band, 2):
        if (
            w1 != w2
            or len(a) != len(b)
            or any(abs(p[0] - q[0]) > 0.5 for p, q in zip(a, b))
            or len({t for _, t, _ in a}) < 4
        ):
            continue
        d = [round(val(p[1]) - val(q[1]), 3) for p, q in zip(a, b)]
        top, n = Counter(d).most_common(1)[0]
        if n < 0.75 * len(d) or top == 0:
            continue
        count.hit("資料列", *(p[2] for p in (*a, *b)), n=len(d))
        if n < len(d):
            yield from (
                f"「{h1}」減「{h2}」其他格都是 {top:g}，第 {i} 格是 {x:g}（{w1}，物件 #{a[i - 1][2]}、#{b[i - 1][2]}）"
                for i, x in enumerate(d, 1)
                if x != top
            )
    G = defaultdict(list)
    [G[w, len(v)].append((h, v)) for w, h, v in (*band, *short)]
    deep = lambda t: bool(re.search("深|差", t))
    done = set()
    for (where, n), B in G.items():
        for (ha, a), (hb, b), (hc, c) in (
            ((x, y, z) for x, z in combinations(B, 2) for y in B if y is not x and y is not z) if len(B) <= 24 else []
        ):  # 加起來等於第三列：y = x + z
            if n < 5 and (deep(ha) + deep(hc) != 1 or deep(hb)):
                continue
            if any(abs(p[0] - q[0]) > 1.5 or abs(p[0] - r[0]) > 1.5 for p, q, r in zip(a, b, c)):
                continue
            ok = [
                abs(val(p[1]) + val(r[1]) - val(q[1])) <= (ulp(p[1]) + ulp(q[1]) + ulp(r[1])) / 2 + 1e-6
                for p, q, r in zip(a, b, c)
            ]
            most = (
                0.6 if deep(ha) + deep(hc) == 1 and not deep(hb) else 0.75
            )  # 列名就寫著深、差的，不用那麼多格都對才敢信
            if sum(ok) < (max(4, most * n) if n > 4 else n - 1) or min(
                len({val(q[1]) for q in v}) for v in (a, c)
            ) < min(3, n - 1):
                continue
            count.hit("資料列相加", *(q[2] for v in (a, b, c) for q, g in zip(v, ok) if g))
            low, dep = (a, c) if val(a[0][1]) > val(c[0][1]) else (c, a)
            for i, (p, q, r, g) in enumerate(zip(low, b, dep, ok), 1):
                if not g and q[2] not in done:
                    done.add(q[2])
                    count.odd.append(
                        f"「{hb}」減「{ha if low is a else hc}」其他格都等於「{hc if low is a else ha}」，第 {i} 格 {q[1]} 減 {p[1]} 是 {val(q[1]) - val(p[1]):.2f}，寫的是 {r[1]}（{where}，物件 #{q[2]}、#{p[2]}、#{r[2]}）"
                    )


NICE = [m * 10**p for p in range(4) for m in (1, 1.2, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 8)]  # 圖上會用的比例


def sheets(S, T, count):
    """說明提到的圖號要真的有；圖名寫的比例要跟視埠一樣；有內容的一整塊圖不能沒印出來。"""
    no_, one = r"[A-Z]{1,2}-\d{1,3}", r"\D{0,6}?1\s*[:/]\s*(\d{1,4})(?![\d.])"
    have = " ".join(nfkc(n) for n in S.doc.layout_names_in_taborder())
    if not re.search(no_, have):  # 圖都畫在模型空間的，圖號寫在圖簽裡
        have += " " + " ".join(s.strip() for *_, s, _, _ in S.txt if re.fullmatch(no_, s.strip()))
    if domain.SET[1]:  # 同一套圖分好幾個檔，「見 D-02」的 D-02 可能在別的檔
        names, lines = beside(domain.SET[1])
        have += " " + nfkc(" ".join([*names, *(l for l in lines if re.fullmatch(no_, l.strip()))]))
    scale = defaultdict(set)
    for n, _, s, _, _ in S.vp:
        scale[n].add(round(1000 / S.k / s))
    own = {(a, len(b)) for a, b in re.findall(r"(?<![A-Z])([A-Z]{1,2})-(\d{1,3})(?!\d)", have)}
    tall = {}  # 哪一張: [(橫, 縱, 物件)]
    for where, model, h, s, _, e in S.txt:
        for verb, those in re.findall(
            rf"(見|詳|如|參照|參考|參閱|看|查|依|同|接|在|到|至)\s*(?:圖\s*)?({no_}(?!\d)(?:\s*[、,和及與~]\s*{no_}(?!\d))*)",
            s,
        ):
            for no in dict.fromkeys(re.findall(no_, those)):
                a, b = no.split("-")
                if verb not in ("見", "詳", "如", "參照", "參考", "參閱") and (a, len(b)) not in own:
                    continue  # 「接 MH-1」講的是人孔。跟自己的圖號長得一樣的才當成圖號
                count.hit("圖號", h)
                if no not in have:
                    yield f"寫「{verb} {no}」，沒有這張圖（{where}，物件 #{h}）"
        if (H := re.search(rf"(?:橫|水平){one}", s)) and (V := re.search(rf"(?:縱(?!斷|剖)|垂直|直){one}", s)):
            tall.setdefault(where, {})[int(H[1]), int(V[1])] = h
        if (
            not model
            and where in scale
            and (m := re.fullmatch(r"\s*(?:S\s*=\s*)?(橫)?\s*1\s*:\s*(\d{1,4})\s*(?:[;,、]?\s*(?:縱|放大).*)?", s))
        ):  # 圖簽和圖名下面的比例
            count.hit("比例", h)
            if int(m[2]) not in scale[where]:
                yield f"比例寫 {s.strip()}，這張圖的視埠是 {'、'.join(f'1:{q}' for q in sorted(scale[where]))}（{where}，物件 #{h}）"
        elif not model and not re.search("縱|V", s):
            for x in re.findall(r"S\s*=\s*1\s*[:/]\s*(\d+)", s):
                count.hit("比例", h)
                if where in scale and int(x) not in scale[where]:
                    yield f"圖名寫 S = 1:{x}，這張圖的視埠是 {'、'.join(f'1:{q}' for q in sorted(scale[where]))}（{where}，物件 #{h}）"
    for where, wrote in tall.items():  # 縱斷面直的放大幾倍，用高程軸量
        axes = [k for n, k in S.axes if n == where]
        for (a, b), h in wrote.items():
            fit = [a / k for k in axes if any(abs(a / k / n - 1) < 0.02 for n in NICE)]
            count.hit("縱比例", h, n=int(bool(fit)))
            if fit and len(axes) >= len(wrote) and not any(abs(v / b - 1) < 0.02 for v in fit):
                yield f"寫「橫 1:{a}，縱 1:{b}」，照高程軸量是縱 {'、'.join(f'1:{v:.0f}' for v in sorted(set(map(round, fit))))}（{where}，物件 #{h}）"
    no = {
        n: m[0] for n in S.doc.layout_names_in_taborder() if (m := re.match(r"[A-Z]{1,3}-?\d{1,3}(?!\d)", nfkc(n)))
    }  # 配置名開頭的圖號
    for n in no:
        said = {
            s.strip(): h for where, model, h, s, _, _ in S.txt if where == n and not model and s.strip() in no.values()
        }
        count.hit("圖簽圖號", *said.values(), n=int(bool(said)))
        if said and not any(no[n] in s for where, model, _, s, _, _ in S.txt if where == n and not model):
            q = next(iter(said))
            yield f"圖簽的圖號寫 {q}，這張的配置名是 {no[n]}（{n}，物件 #{said[q]}）"
    if not S.vp:
        return
    lost, n = [], 0
    at = {id(q): p for _, _, _, _, p, q in S.txt}
    for e in S.msp:
        p = at.get(id(e)) or (
            e.dxf.defpoint
            if e.dxftype() == "DIMENSION"
            else e.dxf.start
            if e.dxftype() == "LINE"
            else e.get_points("xy")[0]
            if e.dxftype() == "LWPOLYLINE" and len(e)
            else e.dxf.get("insert")
            if e.dxftype() in ("INSERT", "TEXT", "MTEXT")
            else None
        )
        n += p is not None
        if p is not None and not any(
            w[0] - 1e-6 <= p[0] <= w[2] + 1e-6 and w[1] - 1e-6 <= p[1] <= w[3] + 1e-6 for _, _, _, w, _ in S.vp
        ):
            lost.append((p[0], p[1], e))
    if len(lost) == n:  # 圖紙上什麼都沒有，交接那邊講過了
        return
    lost.sort(key=lambda q: q[0])
    group = []
    for q in lost + [None]:
        if q and (not group or q[0] - group[-1][0] < 8 * S.k):
            group.append(q)
            continue
        ids = {id(g[2]) for g in group}
        says = [(t.replace("\n", " ").strip(), h) for _, _, h, t, _, o in S.txt if id(o) in ids]
        solid = sum(g[2].dxftype() in ("LINE", "LWPOLYLINE", "HATCH", "DIMENSION") for g in group)
        if solid >= 5 and any(re.search(rf"EL|{N}", t) for t, _ in says):
            yield f"有一塊圖沒有任何視埠照到，印不出來：裡面寫著{'、'.join(f'「{t[:16]}」（#{h}）' for t, h in says[:4])}，一共 {len(group)} 個物件，在模型 X {group[0][0] / S.k:.0f}～{group[-1][0] / S.k:.0f}"
        group = [q] if q else []


def twice(S, T, count):
    """沒有代號的地方（北入池口的溝底、滿水位），同一個名字、同一種高程寫在好幾處：只有一處不一樣，多半是改漏了。
    有代號的歸 levels；名字一樣、每一處都不一樣的（地界外），本來就是好幾個地方。"""
    G = defaultdict(dict)
    for where, _, h, s, _, _ in S.txt:
        if len(s) > 120 or not re.search(r"\d\.\d", s):
            continue
        for q in spoken(s):
            who = re.sub(r"[（(].*", "", q["who"])
            if q["sort"] == "高程" and "." in q["raw"] and re.search(r"[^\W\d_]{3}", who) and not re.search(CODE, who):
                G[who, q["label"]].setdefault(h, (val(q["raw"].strip("±")), q["raw"], where))
    for (who, what), L in G.items():
        (top, n), *rest = Counter(v for v, *_ in L.values()).most_common()
        if n < 2:
            continue
        count.hit("同名的高程", *(h for h, q in L.items() if q[0] == top))
        if len(rest) == 1 and rest[0][1] == 1 and abs(rest[0][0] - top) < 2:
            h, (_, raw, where) = next((h, q) for h, q in L.items() if q[0] != top)
            most = next(q[1] for q in L.values() if q[0] == top)
            count.odd.append(
                f"「{who}{'' if what in who else ' ' + what}」這裡寫 {raw}，另外 {n} 處都是 {most}（{where}，物件 #{h}；{'、'.join('#' + k for k, q in L.items() if q[0] == top)}）。講的是同一個地方就要一樣"
            )
    return ()


DAY = r"(?:(?:19|20)\d\d|1[0-4]\d|[6-9]\d)(?:\s*(?P<c>[-/.])\s*\d{1,2}\s*(?P=c)\s*\d{1,2}|\s*年\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?)"


def dated(S, T, count):
    """圖簽同一格的日期，只有一兩張跟別張不一樣：多半是忘了改。那一張的版次也不一樣，就是只改了它，不用說。"""
    at, one = [], Counter(n for n, *_ in S.vp)
    for where, model, h, s, p, e in S.txt:
        if not (m := re.fullmatch(rf"\s*(?:[\u4e00-\u9fff]{{0,2}}日\s*期|DATE)?\s*[:.]?\s*({DAY})\s*", s, re.I)):
            continue
        a = S.doc.entitydb.get(h)
        x, y, *_ = spot(a) if a is not None and a.dxftype() == "ATTRIB" else p
        if model:  # 圖框畫在模型空間的，換成在那個框裡的位置
            w = next((w for n, _, _, w, _ in S.vp if n == where), None)
            if w is None or one[where] != 1:
                continue
            x, y = (x - w[0]) / (w[2] - w[0]) * 420, (y - w[1]) / (w[3] - w[1]) * 297
        day = [int(q) for q in re.findall(r"\d+", m[1])]
        day[0] += 1911 if day[0] < 200 else 0
        rev = [q.dxf.text for q in getattr(e, "attribs", ()) if re.search("REV|版", q.dxf.tag, re.I)]
        at.append((where, x, y, tuple(day), m[1], h, rev))
    while at:
        _, x, y, *_ = at[0]
        same = {q[0]: q for q in at if abs(q[1] - x) < 4 and abs(q[2] - y) < 3}
        at = [q for q in at if q not in same.values() and q is not at[0]]
        if len(same) < 3:
            continue
        (top, n), *_ = Counter(q[3] for q in same.values()).most_common(1)
        rest = next(q for q in same.values() if q[3] == top)
        odd = [q for q in same.values() if q[3] != top and q[6] == rest[6]]
        if odd and n >= 2 * len(odd):
            count.odd.append(
                f"圖簽日期：{'、'.join(f'{pages.short(q[0])} 寫 {q[4]}' for q in odd[:4])}，其他 {n} 張都是 {rest[4]}（物件 {'、'.join('#' + q[5] for q in odd[:4])}）。只重出這一張的話不用管"
            )
    return ()


def asked(S, need, count):
    """需求列了要交哪幾張圖（表頭有「圖號」和「圖名」的表），圖裡要都有。"""
    row = re.compile(r"[\s|]*([A-Z]{1,3}-?\d{1,3})(?!\d)[\s|]+([^|\s][^|]*?)(?:\s{2,}.*|\|.*)?$")
    head = re.compile(r"圖\s*號.*圖\s*名")
    want, on = {}, False
    for at, text, _ in need:
        for l in nfkc(text).split("\n"):
            if head.search(l):
                on = True
            elif on and (m := row.match(l)):
                want.setdefault(m[1], (m[2].strip(), at))
            elif on and l.strip(" |-:\t"):
                on = False  # 表結束了
    if not want:
        return
    plain = lambda s: re.sub(r"[\s（）()、・\-—_]", "", s)
    have = [nfkc(n) for n in S.doc.layout_names_in_taborder()[1:]]
    have += [nfkc(s) for where, model, _, s, _, _ in S.txt if not model and domain.title(s)]
    names = [plain(h) for h in have]
    lost = []
    for no, (name, at) in want.items():
        bare = plain(re.sub(r"[（(].*", "", name))
        if any(re.search(rf"(?<![A-Z]){no}(?!\d)", h) for h in have) or any(bare and bare in h for h in names):
            count.hit("需求列的圖", n=1)
        else:
            lost.append(f"{no} {name}")
    if lost and len(lost) == len(want):
        count.odd.append(
            f"需求列的 {len(want)} 張圖，這個檔一張都對不到：{'、'.join(lost[:8])}。是別的檔，還是圖號改過？"
        )
    elif lost:
        yield f"需求列了要交的圖，這個檔沒有：{'、'.join(lost)}（{next(iter(want.values()))[1]}）"


def profiles(S):
    """縱斷面的資料表：一條樁號列配它的資料列，讀一次就記著。一張圖並排好幾條也分得開。
    [(哪一張, [(橫向位置, 里程)], [(列名, {第幾樁: [(數字, 物件)]})], 這個位置的字是不是標在它上面)]"""
    if S.tables is not None:
        return S.tables
    row = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        row[where, model, round(level(e, s, p) / S.k, 1)].append((p[0], s.strip(), h))
    pegs = {
        k: sorted(
            (x, int(m[1]) * 1000 + float(m[2]))
            for x, t, _ in g
            if (m := re.fullmatch(r"(\d+)[Kk]?\+(\d+(?:\.\d+)?)", t))
        )
        for k, g in row.items()
    }
    named_ = {k for k, g in row.items() if any(re.search("樁號|里程|測站", t) for _, t, _ in g)}
    pegs = {k: v for k, v in pegs.items() if len(v) >= (2 if k in named_ else 4)}  # 寫了「樁號」的，短短一段也算
    span = {k: (v[0][0] - (e := 0.03 * (v[-1][0] - v[0][0])), v[-1][0] + e) for k, v in pegs.items()}

    def mine(k, x, y, up=False):
        """這個位置的東西屬於哪一條樁號列：左右要在那一條的範圍裡，要在同一個視埠，再找上下最近的；標在圖上的字（up）找它下面那一條。"""
        if not span[k][0] <= x <= span[k][1]:
            return False
        w = [
            v
            for n, _, _, v, _ in S.vp
            if k[1] and n == k[0] and v[1] <= k[2] * S.k <= v[3] and v[0] <= span[k][1] and span[k][0] <= v[2]
        ]
        c = [q for q in pegs if q[:2] == k[:2] and span[q][0] <= x <= span[q][1]]
        return (not w or any(v[1] <= y <= v[3] for v in w)) and min(
            [q for q in c if up and q[2] * S.k <= y] or c, key=lambda q: abs(q[2] * S.k - y)
        ) == k

    S.tables = []
    for key, st in pegs.items():
        rows_ = []
        for (w2, _, yr), r in row.items():
            if w2 != key[0]:
                continue
            word = sorted((x, t) for x, t, _ in r if re.search("[\u4e00-\u9fff]", t))
            left = [t for x, t in word if x <= span[key][0]]
            head = (
                left[-1] if left else " ".join(t for x, t in word if x <= span[key][1])
            )  # 列名在左邊，並排時是最近的那一個
            cells = [
                q
                for q in sorted(r)
                if span[key][0] <= q[0] <= span[key][1] and re.fullmatch(rf"{N}(?:\s*/\s*{N})?", q[1])
            ]
            if not head or not cells or not mine(key, median(x for x, *_ in cells), yr * S.k):
                continue
            at = defaultdict(list)
            for x, t, h in cells:
                at[min(range(len(st)), key=lambda i: abs(st[i][0] - x))] += [(q, h) for q in re.findall(N, t)]
            rows_.append((head, at))
        S.tables.append((key[0], st, rows_, lambda x, y, k=key: mine(k, x, y, True)))
    return S.tables


def slopes(S, T, count):
    """縱斷面的資料列：相鄰兩樁的設計溝底不能逆坡，算出來的坡度要跟圖上標的一樣。"""
    for where, st, rows_, on in profiles(S):
        for head, at in rows_:
            if not re.search("(溝|渠|管)底", head) or "現況" in head or "既有" in head or len(at) < min(4, len(st)):
                continue
            says = [
                (f"1/{m[1]}" if m[1] else f"{m[2]}%", 1 / val(m[1]) if m[1] else val(m[2]) / 100, h, p[0])
                for w3, _, h, t, p, _ in S.txt
                if w3 == where and len(t) < 60 and st[0][0] - 1e-6 <= p[0] <= st[-1][0] + 1e-6 and on(p[0], p[1])
                for m in re.finditer(rf"(?<![\d.])1\s*/\s*({N})|({N})\s*%", t)
            ]
            seen, miss = set(), []
            for i in range(len(st) - 1):
                if i not in at or i + 1 not in at:
                    continue
                (a, ha), (b, hb), L = at[i][-1], at[i + 1][0], st[i + 1][1] - st[i][1]
                g1 = (val(a) - val(b)) / L
                tol = (ulp(a) + ulp(b)) / 2 / L + 1e-6
                seg = f"0K+{st[i][1]:03.0f}～0K+{st[i + 1][1]:03.0f}"
                count.hit("各段坡度", ha, hb, n=1)
                if g1 < -tol:
                    yield f"逆坡：{seg} 設計溝底由 {a} 升到 {b}（{where}，物件 #{ha}、#{hb}）"
                    continue
                fit = [q for q in says if abs(q[1] - g1) <= tol + 0.01 * q[1]]
                seen |= {q[2] for q in fit}
                if says and not fit:
                    miss.append((seg, a, b, g1, ha, hb))
            left = [(q[0], q[2]) for q in says if q[2] not in seen]
            one = len(miss) == 1 and len({t for t, _ in left}) == 1  # 剛好一段對不上、剩一個坡度沒有人要：就是標它的
            for seg, a, b, g1, ha, hb in miss:
                said_ = left[0][0] if one else "、".join(sorted({q[0] for q in says}))
                h = f"#{ha}、#{hb}" + (f"、#{left[0][1]}" if one else "")
                d = len(m[1]) if (m := re.fullmatch(r"\d+\.(\d+)%", said_)) else 1  # 小數幾位跟圖上標的一樣，才好比
                yield (
                    f"{seg} 由 {a} 到 {b}，算出來是 1/{1 / g1:.0f}（{g1 * 100:.{d}f}%），圖上標的是 {said_}（{where}，物件 {h}）"
                    if g1 > 0
                    else f"{seg} 設計溝底是平的（{a}），圖上標的坡度是 {said_}（{where}，物件 {h}）"
                )
            for t, _, h, x in (q for q in says if not one and q[2] not in seen):
                i = next(
                    (i for i in range(len(st) - 1) if st[i][0] <= x <= st[i + 1][0] and i in at and i + 1 in at), None
                )
                if i is None:
                    yield f"標的坡度 {t} 跟資料列算出來的都不一樣（{where}，物件 #{h}）"
                    continue
                (a, _), (b, _) = at[i][-1], at[i + 1][0]
                g1 = (val(a) - val(b)) / (st[i + 1][1] - st[i][1])
                d = len(m[1]) if (m := re.fullmatch(r"\d+\.(\d+)%", t)) else 1
                yield f"標的坡度 {t} 對不上：0K+{st[i][1]:03.0f}～0K+{st[i + 1][1]:03.0f} 由 {a} 到 {b}，算出來是 {f'1/{1 / g1:.0f}' if t[1] == '/' and g1 > 0 else f'{g1 * 100:.{d}f}%'}（{where}，物件 #{h}）"


def reaches(S, T, count):
    """同一段溝或管（長度一樣），平面圖和縱斷面標的坡度也要一樣。長度沒有小數的可能是剛好一樣長，不比。"""
    g = defaultdict(list)
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(rf"[iIS]\s*=\s*(1\s*/\s*{N}|{N}\s*%)[\s,，、]*L\s*=\s*({N})\s*m\b", s):
            if "." in m[2]:
                g[m[2]].append((re.sub(r"\s", "", m[1]), where, h))
    for L, v in g.items():
        if len({w for _, w, _ in v}) > 1:
            count.hit("同一段的坡度", *(h for *_, h in v))
            if len({i for i, _, _ in v}) > 1:
                yield f"同一段（長 {L} m）標的坡度不一樣：" + "、".join(f"{i}（{w}，物件 #{h}）" for i, w, h in v)


NODE = r"(?<![A-Za-z0-9.\-])([A-Z]{1,3}-?\d{1,3}[a-z]?|BP|EP)(?![A-Za-z0-9.\-])"  # A1、B1a、MH-1、IP2
HIGH = {
    "地面高": r"設計(?:地面|地盤|地坪)高?",
    "現況地面高": r"(?:現況|原)(?:地面|地盤)高?",
    "井底": r"(?:陰)?井底高?",
    "底高": r"(?<![況有進出入流])(?:設計)?(?:溝|渠|管)底高?|(?<![\u4e00-\u9fff])底高",
}

ANY = re.compile("|".join([*HIGH.values(), "底高"]))  # 圖上連一個都沒有，points() 就一定是空的，不用讀


def mid(e, s):
    """字的中心。同一欄有靠左有置中、同一列有貼底有置中（列名貼底、數字置中很常見），看中心才對得起來。"""
    q, d = spot(e), e.dxf
    w = sum(1.4 if ord(c) > 255 else 0.75 for c in s) * d.height
    flat = abs(d.get("rotation", 0)) < 1 and d.halign != 4 and d.valign != 2
    return (
        q.x + (w / 2 if d.halign == 0 else -w / 2 if d.halign == 2 else 0),
        q.y + ((-0.5 if d.valign == 3 else 0.5) * d.height if flat else 0),
    )


def level(e, s, p):
    """這段字排在多高：單行字看中心，其他的看它的位置 p。"""
    return mid(e, s.strip())[1] if e.dxftype() == "TEXT" else p[1]


def below(S):
    """分成好幾個單行文字寫的標註：[(數字那一行的編號, 那一行的字, 代號那一行)]。同一堆裡同一種高程寫了兩個的（進、出），不知道是哪一個，不算。"""
    T = [
        (q, (q[0], q[1]), *((e.dxf.insert.x, mid(e, q[3].strip())[0]) if e.dxf.halign == 0 else (mid(e, q[3].strip())[0],) * 2), mid(e, q[3])[1], e.dxf.height, q[3])
        for q in S.txt
        if (e := q[5]).dxftype() == "TEXT" and abs(e.dxf.get("rotation", 0)) < 1
    ]  # fmt: skip
    G = defaultdict(list)
    for i, j in piled([q[1:] for q in T]).items():
        G[j].append(i)
    out = []
    for j, I in G.items():
        n = Counter(k for i in I for k, r in HIGH.items() if re.search(rf"(?:{r})[^\d\n]{{0,6}}{N}", T[i][0][3]))
        out += [
            (T[i][0][2], T[i][0][3], T[j][0])
            for i in I
            if all(n[k] < 2 for k, r in HIGH.items() if re.search(rf"(?:{r})", T[i][0][3]))
        ]
    return out


def points(S):
    """圖上每個點（陰井、轉折點、人孔）寫的地面高和底高：{(名稱, 種類): [([數字], 哪一張, 物件編號)]}。"""
    g, line, sheet = (
        defaultdict(list),
        defaultdict(list),
        {m[0] for n in S.doc.layout_names_in_taborder() if (m := re.match(r"[A-Z]{1,3}-?\d{1,3}(?!\d)", nfkc(n)))},
    )

    def put(name, kind, s, where, h):
        if name not in sheet and (v := re.findall(N, s)):
            g[name, kind].append((v, where, h))

    def names(
        s, part=""
    ):  # 「W2～W6」是一段：起點看前面那一個，終點看後面那一個（支溝接進來可以比較高，所以兩頭要是同一條線），沒說是哪一頭就不算
        a, to, b = re.match(r"([^~→至到]*)([~→至到]?)(.*)", s, re.S).groups()
        find = lambda t: [m[1] for m in re.finditer(NODE, t)]
        return (
            (find(a) if to else [])
            if part == "起"
            else [n for n in find(b) if any(n[0] == q[0] for q in find(a))]
            if part == "終"
            else []
            if to and find(a)
            else find(s)
        )

    for where, model, h, s, p, e in S.txt:
        if e.dxftype() == "TEXT":
            x, y = mid(e, s.strip())
            line[where, model, round(y / S.k if model else y, 1)].append((x, s.strip(), h))
        a = s.split("\n")[0]
        if len(s) < 80 and (q := names(a)):  # 長的說明會提到很多點，不猜
            for k, r in HIGH.items():
                for m in re.finditer(rf"(?:{r})[^\d\n]{{0,6}}({N})", s[a.rindex(q[-1]) + len(q[-1]) :]):
                    [put(n, k, m[1], where, h) for n in q]
    for h, s, q in below(S):  # 代號一行、數字下一行，分開寫的
        for k, r in HIGH.items():
            v = re.findall(rf"(?:{r})[^\d\n]{{0,6}}({N})", s)
            if len(set(v)) == 1 and len(n := names(q[3].split("\n")[0])) == 1:
                put(n[0], k, v[0], q[0], h)
    near = lambda c, X: min(c, key=lambda q: abs(q[0] - X), default=None)
    for (where, model, y), r in line.items():
        r.sort()
        cols = [
            (q, k, q[1][:1] if q[1][0] in "起終" else "")
            for q in r
            for k, p in HIGH.items()
            if re.fullmatch(rf"(?:起點|終點)?(?:{p}|底高)\D*", q[1]) and (k == "底高" or "底高" not in q[1])
        ]
        if not cols:
            continue
        if len(r) >= 3 and not any(
            re.fullmatch(rf"{N}\D?", t) for _, t, _ in r
        ):  # 表頭：往下每一列是一個點，到下一個表頭為止
            low = max(
                (
                    yy
                    for (w, m, yy), o in line.items()
                    if (w, m) == (where, model)
                    and yy < y
                    and len(o) >= 3
                    and not any(re.fullmatch(rf"{N}\D?", t) for _, t, _ in o)
                    and sum(bool(re.search(r"[\u4e00-\u9fff]", t)) for _, t, _ in o) >= 3
                ),
                default=-math.inf,
            )
            for (w, m, yy), o in line.items():
                if (w, m) != (where, model) or not low < yy < y:
                    continue
                cell = lambda c: near([q for q in o if near(r, q[0]) is c], c[0])
                for c, k, part in cols:
                    a, b = (
                        cell(
                            max(
                                (
                                    q
                                    for q in r
                                    if q[0] < c[0] and re.search("位置|節點|點號|編號|名稱|人孔|陰井|溝段|^點$", q[1])
                                ),
                                default=r[0],
                            )
                        ),
                        cell(c),
                    )
                    if a and b and a is not b and re.match(rf"(?:EL\.?\s*)?{N}", b[1]):
                        [put(n, k, b[1], where, b[2]) for n in names(a[1], part)]
        elif len(cols) == 1 and cols[0][0] is r[0]:  # 縱斷面的資料列：找最近的、寫著點名的那一列
            top = min(
                (
                    (abs(yy - y), o)
                    for (w, m, yy), o in line.items()
                    if (w, m) == (where, model)
                    and sum(bool(re.fullmatch(NODE, t)) for _, t, _ in o) >= 2
                    and min(q[0] for q in o) < r[-1][0]
                    and max(q[0] for q in o) > r[0][0]
                ),
                default=(0, []),
                key=lambda q: q[0],
            )[1]
            for c in top:
                if re.fullmatch(NODE, c[1]) and (b := near([q for q in r[1:] if near(top, q[0]) is c], c[0])):
                    put(c[1], cols[0][1], b[1], where, b[2])
    return g


near_enough = lambda a, b: any(
    abs(val(s) - val(t)) <= max(ulp(s), ulp(t)) * 0.5001 + 1e-6 for s in a[0] for t in b[0]
)  # 兩處寫的，有一組四捨五入後一樣


def nodes(S, T, count):
    """同一個點（陰井、轉折點、人孔）的地面高和底高，平面圖的引線、坐標表、縱斷面資料列要一樣。"""
    ok = near_enough
    for (name, kind), v in points(S).items():
        v = list({(q[2], *q[0]): q for q in v}.values())
        if len(v) < 2:
            continue
        count.hit("同一個點的高程", *(b[2] for b in v))
        top = max(v, key=lambda a: sum(ok(a, b) for b in v))
        odd = [b for b in v if not ok(top, b)]
        if odd:
            yield (
                f"{name} 的{kind}寫得不一樣：{'/'.join(top[0])}（{'、'.join(dict.fromkeys(b[1] for b in v if ok(top, b)))}），"
                + "，".join(f"{'/'.join(b[0])}（{b[1]}，物件 #{b[2]}）" for b in odd)
            )


def told_by(path):
    """跨檔比的時候，一個檔要交出來的東西。讀不了就是空的，那個檔自己的檢查會說。"""
    try:
        return dict(points(Sheet(path)))
    except Exception:
        return {}


def across(paths, got):
    """平面圖和縱斷面分在不同檔的時候，同一個點的高程兩邊要一樣。got 是每個檔的 told_by。同一個檔裡面不一樣的，那個檔自己會報。"""
    n, out = 0, []
    all_ = defaultdict(list)
    for p, g in zip(paths, got):
        for key, v in g.items():
            all_[key].append((Path(p).name, v))
    for (name, kind), F in all_.items():
        if len(F) < 2:
            continue
        n += 1
        fits = lambda a, b: any(near_enough(x, y) for x in a[1] for y in b[1])
        top = max(F, key=lambda a: sum(fits(a, b) for b in F))
        if odd := [b for b in F if not fits(top, b)]:
            show = lambda f: f"{'/'.join(f[1][0][0])}（{f[0]} {f[1][0][1]}，物件 #{f[1][0][2]}）"
            out.append(f"{name} 的{kind}，兩個檔寫得不一樣：{show(top)}，" + "，".join(map(show, odd)))
    return n, out


def levels(S, T, count):
    """剖面和縱斷面上，標高寫的數字要跟它在圖上的高度一致；引線指的那一點要真的有線。"""

    def z(s):  # 引線的第一行除了名稱和高程還有別的（像「孔口 φ0.30」），指的是整個構件，不比
        s = re.sub(NODE, "點", s)
        m = (
            re.match(rf"[^\d\n]*EL\.?\s*({N})\s*(?:\n|$)", s)
            or re.fullmatch(r"[\u4e00-\u9fff]{2,6}\s*(\d{2,4}\.\d{2,3})", s.strip())
            or re.search(r"(?:^|\s)([±+-]\d+\.\d+)$", s.strip())
        )
        return m and float(m[1].replace("±", "").replace(",", ""))

    marks = [
        (p, z(s), h, " ".join(s.split()), e)
        for _, model, h, s, p, e in S.txt
        if model and e.dxftype() in ("INSERT", "MULTILEADER") and z(s) is not None
    ]
    paths = [q + q[:1] if shut else q for _, q, shut in S.lines() if q]
    box = np.array([around(q, 0.02 * S.k) for q in paths]).reshape(-1, 4)
    hit = lambda p: np.nonzero((box[:, :2] <= p[:2]).all(1) & (box[:, 2:] >= p[:2]).all(1))[0]  # 外框碰得到的才細算
    bare = lambda p: bool(paths) and all(foot(p, paths[i])[0] > 0.02 * S.k for i in hit((p[0], p[1])))
    view = defaultdict(list)
    for name, _, s, w, frozen in S.vp:
        view[name, round(w[1] / S.k, 1), round(w[3] / S.k, 1), round(s, 6)] += [
            m
            for m in marks
            if w[0] <= m[0][0] <= w[2] and w[1] <= m[0][1] <= w[3] and m[4].dxf.layer.lower() not in frozen
        ]  # 一條縱斷面常拆成幾個視埠
    for (name, _, _, scale), g in view.items():
        if "平面" in name and not re.search("剖面|斷面|立面", name):
            continue  # 平面圖的高程跟圖上的高度無關，山坡地會剛好湊得起來
        g = list({m[2]: m for m in g}.values())
        best, k, c = [], 1, 0
        for r, a in product(
            (1, 2, 2.5, 4, 5, 10, 20), g[:200]
        ):  # 「高度＝倍率×高程＋常數」，垂直放大都是整齊的倍數；找最多標高落在上面的那一條，紙上容許 0.6 mm
            q = r * S.k
            on = [m for m in g if abs(m[0][1] - a[0][1] - q * (m[1] - a[1])) * scale < 0.6]
            if len(on) > len(best) and max(m[1] for m in on) - min(m[1] for m in on) > 0.2:
                best, k, c = on, q, median(m[0][1] - q * m[1] for m in on)
        if len(best) < 3 or len(best) < 0.6 * len(g):
            continue
        count.hit("標高的位置", *(m[2] for m in best))
        for p, v, h, t, e in g:
            off = abs((p[1] - c) / k - v)
            lead = e.dxftype() == "MULTILEADER"
            if off * k * scale >= 0.6:
                count.real[h] = f"{'箭頭指的地方' if lead else '標的位置'}量起來是 {(p[1] - c) / k:.2f}"
            # 紙上差 1 mm 左右的是引線指在構件中間，不算；差超過 1 m 的，多半是同一個視埠裡的另一個剖面
            if off < 1 and off * k * scale > 1.2 or off >= 1 and len(best) == len(g) - 1 >= 4:
                yield f"標高「{t}」標的位置差了 {off:.2f} m，跟同一張圖的其他標高對不起來（{name}，物件 #{h}）"
            elif lead and off < 0.005 and bare(p):
                yield f"標高「{t}」的引線指到的地方沒有線，構造物可能沒有畫在這個高度（{name}，物件 #{h}）"


def specs(S, need, count):
    """鋼筋規格跟需求一樣嗎；流量、體積、面積有沒有把數字寫顛倒。"""
    told = " ".join(nfkc(s) for _, s, _ in need)
    bar = r"D\d\d\s*@\s*\d{3}"
    kind = "主筋|水平筋|縱向筋|箍筋|溫度筋"
    tidy = lambda t: re.sub(r"\s", "", t)
    want = {tidy(b) for b in re.findall(bar, told)}
    each = {k: {tidy(b) for b in re.findall(rf"{k}\s*({bar})", told)} for k in kind.split("|")}
    unit = r"(cms|m3/s|m3|m2)(?![a-zA-Z0-9/])"
    has = defaultdict(set)
    for a, u in re.findall(rf"({N})\s*{unit}", told):
        has[u].add(a)
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(bar, s) if want else []:
            b = tidy(m[0])
            count.hit("鋼筋規格", h)
            k = re.findall(kind, tidy(s[: m.start()]))
            must = each.get(k[-1]) if k else None  # 前面最近的那一種筋
            if b not in (must or want):
                yield f"鋼筋寫 {b}，需求的{k[-1] if must else '規格'}是 {'、'.join(sorted(must or want))}（{where}，物件 #{h}）"
        for a, u in re.findall(rf"({N})\s*{unit}", s):
            if has[u]:
                count.hit("流量體積", *([h] if a in has[u] else []), n=1)  # 跟需求一樣的才算對過
            if a not in has[u] and len(a) > 3 and (q := next((x for x in has[u] if sorted(x) == sorted(a)), None)):
                yield f"寫 {a} {u}，需求是 {q} {u}，像是數字寫顛倒（{where}，物件 #{h}）"


# 不用核對的數字。拿不準的不要放進來：多標一個橘色，比藏掉一個真的數字好
LABEL = re.compile(
    "|".join(
        (
            r"[A-Z]{1,3}-?\d{1,3}(?![\d.])",  # 圖號、點名
            r"^\s*\d{1,2}\s*$",  # 軸號、表格的列號
            r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}",  # 日期
            r"(?:TEL|FAX|電話|傳真)\s*[:.]?\s*[-\d()#\s]+",
            r"(?:CNS|GB/T|ASTM|ACI|JIS|AASHTO|ISO|TWVD|TWD)\s*[A-Z]?\d+(?:[-.]\d+)*",  # 規範和坐標系統的編號
            r"^\s*\d{1,2}(?:-\d{1,2})?\s*[.、)]\s*(?=[^\d\s])",  # 條列的「3. 」
            r"\d{1,2}-\d{1,2}(?=\s*(?:剖面|斷面|\S{0,6}剖面))",  # 1-1 剖面
            r"第\s*\d+(?:\s*[、,~-]\s*\d+)*\s*[張頁項條版次期]|共\s*\d+\s*[張頁]",
            r"(?:比例尺?|SCALE|橫|縱)\s*:?\s*1\s*[:/]\s*\d{2,5}(?![\d.])",
            r"(?<![A-Za-z])[cmk]?m[23](?!\d)",  # 單位 m2、m3 裡的 2 和 3
            r"(?<=[室房廳棟戶])\d{1,2}(?![\d.]|\s*(?:[cmk]?m|坪|人|%))",  # 臥室1
        )
    )
)


def covered(S, count):
    """圖上有數字的字和尺寸，哪些程式對過、哪些是 CAD 自己量的、哪些沒有人對過：{物件編號: "對過" 或 "量的" 或 "沒對過"}。
    「對過」是這段字裡至少有一個數字跟別處或需求對得起來，不是說它一定對。"""
    out = {}
    for _, _, h, s, _, e in S.txt:
        if re.search(r"\d", LABEL.sub("", s)):
            out[h] = "對過" if count.got.get(h) else "沒對過"
    for _, e in S.dims:
        t = e.dxf.get("text", "")
        out[e.dxf.handle] = (
            "量的" if "<>" in t or not re.search(r"\d", t) else "對過" if count.got.get(e.dxf.handle) else "沒對過"
        )
    return out


G = 9.81
HYD = {
    "y": "(?:正常|設計)?水深",
    "V": "(?:平均)?流速|V",
    "F": "福祿數|Fr",
    "Q": "(?:設計|尖峰|洪峰)?流量|Q",
    "i": "(?:溝底|渠底|設計)?坡度|i",
}  # 表格的欄名
SAY = {
    "y": rf"(?<!臨界)水深[約\s=:]*({N}(?:\s*cm)?)",
    "V": rf"(?:流速[約\s=:]*|(?<![A-Za-z])V\s*=\s*)({N})\s*m/s",
    "F": rf"(?:福祿數|(?<![A-Za-z])Fr)[約\s=:]*({N})",
    "Q": rf"(?:流量|洪峰|(?<![A-Za-z])Q)[約\s=:]*({N})\s*(?:cms|m3/s)",
    "i": rf"(?<![A-Za-z])i\s*=\s*({N}\s*%|1\s*/\s*{N})",
}  # 寫在一段字裡的


def amount(k, t):
    """一格的 (字, 值, 四捨五入可能差多少)。"""
    t = t.strip()
    if k == "i" and (m := re.fullmatch(rf"1\s*[/:]\s*({N})", t)):
        return t, 1 / val(m[1]), 0.001 / val(m[1])
    m = re.match(rf"({N})\s*(%|cm(?!s))?", t)
    u = 0.01 if m and m[2] else 1
    return (t, val(m[1]) * u, ulp(m[1]) * u / 2) if m and (k != "i" or m[2] == "%") else None


def hydraulics(S, T, count):
    """水深、流速、流量、坡度、福祿數互相對得起來嗎（矩形溝）。溝寬和 n 值從圖上找，找不到就不比。"""
    R, line, flows, wide, rough = [], defaultdict(list), defaultdict(set), set(), set()
    for where, model, h, s, p, e in S.txt:
        got = sorted((m.start(), k, m[1]) for k, r in SAY.items() for m in re.finditer(r, s))
        row = {}
        for _, k, t in got:
            if k in row:
                R.append((where, h, row))
                row = {}
            row[k] = amount(k, t)
        R.append((where, h, row))
        flows[where] |= {amount("Q", t) for _, k, t in got if k == "Q"}
        rough |= {float(a) for a in re.findall(r"(?<![A-Za-z])n\s*=\s*(0\.\d+)", s)}
        wide |= {
            val(m[2]) * {"cm": 0.01, "mm": 0.001}.get(m[3], 1)
            for m in re.finditer(
                rf"(陰井|人孔|門|走道|梯|池|孔|箱涵)?[^,。;:、\n]{{0,4}}淨寬[\s=:]*({N})\s*(cm|mm|m)?", s
            )
            if not m[1]
        } | {int(a) / 100 for a in re.findall(r"(?<![A-Za-z])U(\d{2,3})\s*型?溝", s)}
        if e.dxftype() == "TEXT":
            x, y = mid(e, s.strip())
            line[where, model, round(y / S.k if model else y, 1)].append((x, s.strip(), h))
    kind = lambda t: next(
        (
            k
            for k, p in HYD.items()
            if re.fullmatch(rf"(?:{p})(?:\s*[a-zA-Z]{{1,2}})?\s*\(?\s*(?:m/s|m3/s|cms|m|%)?\s*\)?", t)
        ),
        None,
    )
    near = lambda c, X: min(c, key=lambda q: abs(q[0] - X), default=None)
    for (where, model, y), r in line.items():
        r.sort()
        H = {k: q[0] for q in r if (k := kind(q[1]))}
        if "V" not in H:
            continue
        same_sheet = [(yy, sorted(o)) for (w, m, yy), o in line.items() if (w, m) == (where, model) and yy != y]
        if len(H) >= 2:  # 表頭在上面，一列是一段溝
            for yy, o in sorted(same_sheet, reverse=True):
                if yy > y:
                    continue
                row = {
                    k: (c, amount(k, c[1]))
                    for k, X in H.items()
                    if (c := near([q for q in o if min(H, key=lambda j: abs(H[j] - q[0])) == k], X))
                }
                if "V" not in row or not row["V"][1]:
                    break
                R.append((where, row["V"][0][2], {k: a for k, (_, a) in row.items() if a}))
        elif kind(r[0][1]) == "V":  # 名稱在左邊，一欄是一段溝
            gap = min((abs(yy - y) for yy, _ in same_sheet), default=0)
            for c in r[1:]:
                row = {"V": amount("V", c[1])}
                for yy, o in same_sheet:
                    if abs(yy - y) < 9 * gap and (k := kind(o[0][1])) and len(o) == len(r):
                        row[k] = amount(k, near(o[1:], c[0])[1])
                if row["V"]:
                    R.append((where, c[2], {k: a for k, a in row.items() if a}))
    R = [(w, h, r) for w, h, r in R if r.get("y") and r.get("V") and r["y"][1] > 0]
    done = set()

    def meets(f, v, *a):
        q = [f(*z) for z in product(*[(x - d, x + d) for _, x, d in a])]
        return v[1] + v[2] >= min(q) * 0.995 and v[1] - v[2] <= max(q) * 1.005

    speed = lambda q, b, y: q / (b * y)
    manning = lambda i, y, b, n: (b * y / (b + 2 * y)) ** (2 / 3) * math.sqrt(max(i, 0)) / n

    def judge(rows, ok, tell):  # 至少一半對得上，才相信公式用對了；對不上的才報
        good = [ok(w, r) for w, _, r in rows]
        if not any(good) or sum(good) < len(good) / 2:
            return
        count.hit("水深流速", *(h for (_, h, _), g in zip(rows, good) if g), n=len(rows))
        for (w, h, r), g in zip(rows, good):
            if not g and h not in done and (t := tell(w, r)):
                done.add(h)
                yield f"{t}（{w}，物件 #{h}）"

    Q = lambda w, r: [r["Q"]] if r.get("Q") else list(flows[w])
    best = lambda v, c: min(c, key=lambda q: abs(q - v))
    other = lambda w, r: (
        r.get("i")
        and any(
            meets(lambda i, y, q, v: manning(i, y, q / (v * y), n), r["V"], r["i"], r["y"], q, r["V"])
            for q in Q(w, r)
            for n in rough
        )
    )  # 是另一種寬度的溝，自己對得起來

    def off(w, r):
        return (
            None
            if other(w, r)
            else f"流速寫 {r['V'][0]}，用流量、溝寬和水深 {r['y'][0]} 算是 {best(r['V'][1], [speed(q[1], b, r['y'][1]) for q in Q(w, r) for b in wide]):.3g} m/s"
        )

    yield from judge(
        [x for x in R if Q(x[0], x[2]) and wide],
        lambda w, r: any(meets(lambda q, y: speed(q, b, y), r["V"], q, r["y"]) for q in Q(w, r) for b in wide),
        off,
    )
    yield from judge(
        [x for x in R if x[2].get("F")],
        lambda w, r: meets(lambda v, y: v / math.sqrt(G * y), r["F"], r["V"], r["y"]),
        lambda w, r: (
            f"流速 {r['V'][0]}、水深 {r['y'][0]}、福祿數 {r['F'][0]} 對不起來，照流速和水深算是 {r['V'][1] / math.sqrt(G * r['y'][1]):.3g}"
        ),
    )
    yield from judge(
        [x for x in R if x[2].get("i") and wide and rough],
        lambda w, r: any(meets(lambda i, y: manning(i, y, b, n), r["V"], r["i"], r["y"]) for b in wide for n in rough),
        lambda w, r: (
            None
            if other(w, r)
            else f"坡度 {r['i'][0]}、水深 {r['y'][0]}、流速 {r['V'][0]} 對不起來，照曼寧公式流速是 {best(r['V'][1], [manning(r['i'][1], r['y'][1], b, n) for b in wide for n in rough]):.3g} m/s"
        ),
    )


def holes(S, T, count):
    """斷面上的鋼筋點，有沒有落在洩水孔或套管裡面。孔的大小照圖上寫的 D75、φ75 去認。"""
    size = {
        int(a) / 1000 * S.k
        for _, _, _, s, _, _ in S.txt
        if "孔" in s or "套管" in s
        for a in re.findall(r"[DφØø⌀]\s*(\d{2,3})(?![\d.@])", s)
    }
    bar = lambda e: re.search("R-?E?BAR|鋼筋", e.dxf.layer, re.I)
    is_size = lambda d: any(abs(d - q) < 0.03 * q for q in size)
    box = []
    for e, q, shut in S.lines():
        if shut and len(q) in (4, 5) and not bar(e):
            x, y = zip(*q)
            d = min(max(x) - min(x), max(y) - min(y))
            box += [(min(x), min(y), max(x), max(y), e, d)] * is_size(d)
    box += [
        (c.x - r * 0.9, c.y - r * 0.9, c.x + r * 0.9, c.y + r * 0.9, e, 2 * r)
        for e in S.msp.query("CIRCLE")
        if not bar(e) and is_size(2 * (r := e.dxf.radius))
        for c in [e.dxf.center]
    ]
    dots = [
        ((e.dxf.insert if e.dxftype() == "INSERT" else e.dxf.center), e) for e in S.msp.query("INSERT CIRCLE") if bar(e)
    ]
    for x0, y0, x1, y1, e, size in box if dots else []:
        d = 0.05 * size
        hit = [b.dxf.handle for p, b in dots if x0 + d < p.x < x1 - d and y0 + d < p.y < y1 - d]
        count.hit("鋼筋和孔", e.dxf.handle)
        if hit:
            yield f"有 {len(hit)} 根鋼筋從 {size / S.k * 1000:.0f} mm 的孔裡穿過去（{S.on((x0, y0), e.dxf.layer)}，物件 {'、'.join('#' + x for x in hit[:4])}）"


def north(S, T, count):
    """指北針的角度。圖是國家坐標（領域包的 grid），正北就朝上；是自己的坐標，就跟著國家坐標的底圖轉；視埠轉過角度，畫在圖紙上的再跟著轉。都不是就不比。"""
    tw = lambda x, y: domain.grid(S.D, x, y)
    want = defaultdict(list)
    for name, v, _, w, _ in S.vp:
        c = ((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)
        t = v.dxf.get("view_twist_angle", 0)
        if tw(c[0] / S.k, c[1] / S.k):
            want[name].append((0.0, t))
        else:
            for e in S.msp.query("INSERT"):
                m = e.matrix44()
                try:
                    m.inverse()
                except ZeroDivisionError:
                    continue
                q = m.transform((*c, 0))
                if tw(q.x, q.y):
                    want[name].append((e.dxf.rotation, t))
                    break
    for lay in S.doc.layouts:
        for e in lay.query("INSERT"):
            where = S.on(e.dxf.insert, e.dxf.layer) if lay.name == "Model" else lay.name
            if not re.search("NORTH|指北|方位", e.dxf.name, re.I) or not want.get(where):
                continue
            count.hit("指北針", e.dxf.handle)
            ok = [
                a if lay.name == "Model" else a + t for a, t in want[where]
            ]  # 一張圖有好幾個視埠的，對得上其中一個就好
            if all(abs((e.dxf.rotation - a + 180) % 360 - 180) > 0.6 for a in ok):
                yield f"指北針轉了 {e.dxf.rotation:.1f}°，照圖上的坐標（{S.D.grids[0]['name']}）應該是 {(ok[0] + 180) % 360 - 180:.1f}°（{where}，物件 #{e.dxf.handle}）"


def spans(S, T, count):
    """溝、管旁邊寫的 L=49.86 m，是不是兩頭兩個點（陰井、人孔、折點）的距離。對得到的記下來，對不到的不敢說錯：可能是彎的、斜的。
    記下來就夠用：改圖以後從對得到變成對不到，edit 會說。"""
    L = [
        (h, m[1], p)
        for _, model, h, s, p, _ in S.txt
        if model and len(s) < 80
        for m in re.finditer(rf"(?<![A-Za-z])L\s*=\s*({N})\s*(?:m(?![a-z²³])|公尺)", s)
        if "." in m[1] and val(m[1]) > 1
    ]
    if not L:
        return
    small = 3 * S.k  # 陰井、人孔的符號不會比 3 公尺大
    P = [(e.dxf.insert.x, e.dxf.insert.y) for e in S.msp.query("INSERT")]
    P += [(e.dxf.center.x, e.dxf.center.y) for e in S.msp.query("CIRCLE") if e.dxf.radius < small]
    P += [
        tuple(np.mean(q[:4], 0)) for _, q, shut in S.lines() if shut and len(q) in (4, 5) and np.ptp(q, 0).max() < small
    ]
    P = np.unique(np.round(np.array(P or np.zeros((0, 2)), float), 6), axis=0)
    W = np.array([(*q[0], *q[-1]) for _, q, shut in S.lines() if not shut and len(q) > 1] or np.zeros((0, 4)), float)
    size = np.hypot(*(W[:, 2:] - W[:, :2]).T)

    def beside(a, b, p, n):  # 字要寫在這一段旁邊
        t = (p - a) @ (b - a) / n**2
        return 0 <= t <= 1 and np.linalg.norm(p - a - t * (b - a)) < 0.15 * n

    for h, raw, p in L:
        n, p = val(raw) * S.k, np.array([p[0], p[1]], float)
        near = lambda d: np.flatnonzero(np.abs(d - n) <= (0.51 * ulp(raw) + 0.002) * S.k)
        if any(beside(W[i, :2], W[i, 2:], p, n) for i in near(size)):  # 就是這條線畫的長度
            count.hit("標的長度", h)
            continue
        Q = P[np.abs(P - p).max(1) <= 1.05 * n] if len(P) else P  # 井中心到井中心
        if len(Q) <= 3000 and any(beside(Q[i], Q[i + 1 + j], p, n) for i in range(len(Q) - 1) for j in near(np.hypot(*(Q[i + 1 :] - Q[i]).T))):  # fmt: skip
            count.hit("標的長度", h)


def bores(S, T, count):
    """引線寫 φ12 cm，箭頭指著的（或字旁邊的）圓，是不是真的畫 12 cm。對得到的記下來；對不到的可能是詳圖放大畫的，不敢說錯。
    記下來就夠用：字改成 φ10、圓沒有跟著改，edit 會說本來對得起來、現在對不上。"""
    L = [
        (h, float(m[1]) * {"mm": 0.001, "公厘": 0.001, "cm": 0.01, "公分": 0.01, "m": 1, "公尺": 1}[m[2]] * S.k, p, e)
        for _, model, h, s, p, e in S.txt
        if model and len(s) < 80
        for m in re.finditer(r"[φØø⌀∅]\s*(\d+(?:\.\d+)?)\s*(mm|cm|m|公分|公厘|公尺)(?![a-z²³])", s)
    ]
    O = [(e.dxf.center.x, e.dxf.center.y, e.dxf.radius) for e in S.msp.query("CIRCLE")] if L else []
    if not O:
        return
    O = np.array(O, float)
    for h, d, p, e in L:
        far = np.hypot(O[:, 0] - p[0], O[:, 1] - p[1])
        reach = 1.5 if e.dxftype() == "MULTILEADER" else 8  # 箭頭會指在圓上；字只會寫在旁邊
        if np.any((np.abs(2 * O[:, 2] - d) < 0.01 * d) & (far < reach * O[:, 2])):
            count.hit("畫的口徑", h)


def safe(f, *a):
    """跑一項。這一項當掉，前面查到的和其他項都照算；當掉的那一項說沒查，不能裝作過了。"""
    out = []
    try:
        out.extend(f(*a) or ())
    except Exception as e:
        what = ((f.__doc__ or f.__name__).strip().splitlines()[0]).split("：")[0].split("。")[0]
        out.append(
            f"「{what[:40]}」這一項跑不完，**等於沒查**：{type(e).__name__} {str(e)[:120]}（{f.__module__}.{f.__name__}）"
        )
    return out


def once(L):
    """一個錯常常兩條規則都看得到。講的是同一個物件就併成一條，人只要看一次。
    「同一段寫了兩種」是沒有別條認得出來才用的，已經講到其中一個的就不用再講。"""
    ids = lambda t: frozenset(re.findall(r"#([0-9A-F]+(?:\.\d+)?)", t))
    weak = "同一段寫了兩種"
    said = [ids(t) for t in L if not t.startswith(weak)]
    tail = re.compile(r"（[^（）]*物件 #[^（）]*）$")
    out = {}
    for t in dict.fromkeys(L):
        k = ids(t)
        if t.startswith(weak) and any(k & q for q in said):
            continue
        if len(k) == 1 and tail.search(t) and k in out:
            end = tail.search(out[k])[0]
            out[k] = f"{out[k].removesuffix(end)}；{tail.sub('', t)}{end}"
        else:
            out[k if len(k) == 1 and tail.search(t) else t] = t
    return list(out.values())


def check(path, need=None, D=None):
    """回傳（對不上的清單, 各種各對過幾個；.got 是對過的物件）。哪一種圖都要對的一定跑；專業的（水流、縱斷面、等高線…）看領域包寫了哪些。"""
    S, T, count, out = Sheet(path), list(tables(need)), Tally(), []
    S.D, count.sheet = (D := D or domain.of(path, S.doc)), S  # 要看哪些數字對過的，不用再讀一次圖
    import slips  # 它要用這支的東西，放上面會繞圈

    for f in (
        typed_dims,
        sums,
        levels,
        levels_on,
        scales,
        rows,
        sheets,
        dated,
        twice,
        north,
        corners,
        spans,
        bores,
        *slips.ALL,
        *(f for _, f in D.checks()),
    ):
        out += safe(f, S, T, count)
    B = briefs(need, count)
    for f in (named, sizes, lacking, absent, specs, asked):
        out += safe(f, S, B, count)
    return once(out), count


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("dxf")
    a.add_argument("need", nargs="?")
    a = a.parse_args()
    bad, count = check(a.dxf, a.need)
    for b in bad:
        print("對不上：" + b)
    for b in count.odd:
        print("要看一下：" + b)
    print(
        "對過："
        + ("、".join(f"{k} {v} 個" for k, v in count.items() if v) or "沒有認得出來、可以對的數字")
        + "。其他的數字這支程式沒有對。"
    )
    sys.exit(bool(bad))
