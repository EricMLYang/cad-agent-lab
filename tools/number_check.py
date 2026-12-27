"""圖上的數字互相對得起來嗎？拿說明、表格、標註、幾何和原始資料互相比，只報「有兩個值可以對、而且對不上」的。
用法：python tools/number_check.py 圖.dxf [需求資料夾]    有對不上的，結束碼是 1

認不出來的寫法會跳過，不硬猜。所以**沒有報錯不等於數字都對**：最後一行會寫實際對過幾個。"""
import argparse, csv, math, re, sys, unicodedata
from collections import Counter, defaultdict
from itertools import combinations, product
from pathlib import Path
from statistics import median
import ezdxf
from ezdxf.tools.text import fast_plain_mtext
sys.path.insert(0, str(Path(__file__).resolve().parent))
from handoff_check import seen_by, vports, words

N = r"\d+(?:,\d{3})*(?:\.\d+)?"
val = lambda s: float(s.replace(",", ""))
ulp = lambda s: 10.0 ** -len(s.partition(".")[2])  # 印出來的最後一位代表多少
same = lambda s, v, more=0.0: abs(val(s) - v) <= ulp(s) * .5001 + 1e-6 + more  # 印的數字 s 跟算出來的 v，四捨五入後一樣嗎
nfkc = lambda s: unicodedata.normalize("NFKC", s).replace("−", "-").replace("㎡", "m2")
SIZE = {4: 1000, 5: 100, 6: 1}  # 圖的 1 公尺是幾個單位


class Sheet:
    """讀進來的圖：每個看得到字的物件、它的位置，還有它印在哪一張。"""
    def __init__(self, path):
        self.doc = d = ezdxf.readfile(path); self.msp = d.modelspace(); self.k = SIZE.get(d.header.get("$INSUNITS"), 1); self.vp = []; self.txt = []; self.dims = []
        for name in d.layout_names_in_taborder():
            if name != "Model": self.vp += [(name, v, s, w, {l.lower() for l in v.frozen_layers}) for v, s, w in vports(d.paperspace(name))]
        for lay in d.layouts:
            for e in lay:
                t = e.dxftype()
                if t == "DIMENSION": self.dims.append((lay.name, e))
                for a, s, p in self.read(e):
                    if s.strip(): self.txt.append((lay.name if lay.name != "Model" else self.on(p, e.dxf.layer), lay.name == "Model", a.dxf.handle or e.dxf.handle, nfkc(s), p, e))

    @staticmethod
    def read(e):
        t = e.dxftype()
        if t == "TEXT": yield e, e.dxf.text, e.dxf.insert
        elif t == "MTEXT": yield e, e.plain_text(), e.dxf.insert
        elif t == "INSERT": yield from ((a, a.dxf.text, e.dxf.insert) for a in e.attribs)
        elif t == "MULTILEADER" and e.context.mtext:  # 位置用箭頭指到的點
            tip = [v for l in e.context.leaders for n in l.lines for v in n.vertices[:1]]; yield e, fast_plain_mtext(e.context.mtext.default_content), tip[0] if tip else e.context.mtext.insert

    def on(self, p, layer): return next((n for n, v, _, w, f in self.vp if w[0] <= p[0] <= w[2] and w[1] <= p[1] <= w[3] and layer.lower() not in f and (not v.dxf.get("view_twist_angle", 0) or seen_by(v, p[0], p[1]))), "沒印出來")
    def lines(self):
        for e in self.msp:
            t = e.dxftype()
            if t == "LWPOLYLINE": yield e, [(x, y) for x, y in e.get_points("xy")], e.closed
            elif t == "POLYLINE": yield e, [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices], e.is_closed
            elif t == "LINE": yield e, [(v.x, v.y) for v in (e.dxf.start, e.dxf.end)], False


def tables(need):
    """需求資料夾裡的 csv：[檔名, 列數, {欄名: [數字]}]"""
    for f in sorted(Path(need).rglob("*.csv")) if need else []:
        rows = [r for r in csv.reader(open(f, encoding="utf-8-sig")) if any(c.strip() for c in r)]; cols = {}
        for i, h in enumerate(rows[0]):
            try: cols[h.strip().lower()] = [float(r[i]) for r in rows[1:]]
            except (ValueError, IndexError): pass
        yield f.name, len(rows) - 1, cols


def briefs(need): return [f for f in sorted(Path(need).rglob("*.md")) if f.name not in ("AGENTS.md", "CLAUDE.md", "README.md", "cad-standard.md", "notes.md", "changes.md")] if need else []  # 規則和 agent 自己寫的不算需求


def foot(p, pts):
    """點到折線最近的地方：(距離, 沿線里程, 那一段的方向角)"""
    best, s = (math.inf, 0, 0), 0
    for a, b in zip(pts, pts[1:]):
        n = math.dist(a, b)
        if n < 1e-9: continue
        u = min(max(((p[0]-a[0])*(b[0]-a[0]) + (p[1]-a[1])*(b[1]-a[1])) / n**2, 0), 1); q = math.dist((p[0], p[1]), (a[0] + u*(b[0]-a[0]), a[1] + u*(b[1]-a[1])))
        if q < best[0]: best = (q, s + u*n, math.atan2(b[1]-a[1], b[0]-a[0]))
        s += n
    return best


def typed_dims(S, T, count):
    """尺寸的數字是手打的，跟量到的不一樣。"""
    for where, e in S.dims:
        t = nfkc(fast_plain_mtext(e.dxf.get("text", ""))); ns = re.findall(N, t)
        if not ns or "<>" in t or e.dimtype in (2, 5): continue
        m = e.get_measurement() * e.override().get("dimlfac", 1); count["手打的尺寸"] += 1
        if not any(same(n, m * u) for n in ns for u in (1, 1000, 100, .01, .001)): yield f"尺寸寫 {t}，實際量是 {m:.4g}（{S.on(e.dxf.defpoint, e.dxf.layer) if where == 'Model' else where}，物件 {e.dxf.handle}）"


def sums(S, T, count):
    """寫在圖上的算式和大小比較，重算一次。"""
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(rf"(?<![\d.A-Za-z])({N}(?:\s*[×*÷/+@-]\s*{N})+)\s*[=≒≈]\s*({N})", s):
            f = lambda q: eval(re.sub(r"[×@]", "*", q).replace("÷", "/").replace(",", ""))  # 只會有數字和 + - * /
            parts = re.split(rf"({N})", m[1])
            try: v = f(m[1]); slack = sum(abs(f("".join(parts[:i] + [str(val(parts[i]) + ulp(parts[i])/2)] + parts[i+1:])) - v) for i in range(1, len(parts), 2) if "." in parts[i])
            except (ZeroDivisionError, SyntaxError): continue
            count["算式"] += 1
            if not same(m[2], v, slack): yield f"算式「{m[0]}」算出來是 {v:.4g}（{where}，物件 {h}）"
        for m in re.finditer(rf"({N})\s*([a-zA-Z%/]*[23]?)\s*([≥≧≤≦<>])\s*({N})\s*([a-zA-Z%/]*[23]?)", s):
            if m[2] and m[5] and m[2] != m[5]: continue
            a, b = val(m[1]), val(m[4]); count["大小比較"] += 1
            if not (a >= b if m[3] in "≥≧" else a <= b if m[3] in "≤≦" else a < b if m[3] == "<" else a > b): yield f"「{m[0]}」不成立（{where}，物件 {h}）"


def survey(S, T, count):
    """說明寫的測點數、界線和中心線的點、座標標註，跟測量檔對。"""
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(r"(\d+)\s*個?\s*測點|測點\s*(?:共|數)?\s*(\d+)\s*[個點]", s):
            n = int(m[1] or m[2]); rows = [(f, r) for f, r, _ in T]
            if rows: count["測點數"] += 1
            if rows and n not in [r for _, r in rows]: f, r = min(rows, key=lambda x: abs(x[1] - n)); yield f"說明寫 {n} 個測點，{f} 有 {r} 個（{where}，物件 {h}）"
    paths = [(e, q, shut, (min(x for x, _ in q), min(y for _, y in q), max(x for x, _ in q), max(y for _, y in q))) for e, q, shut in S.lines() if q] if T else []; known = []
    for f, _, c in T:
        x, y = c.get("x", c.get("e")), c.get("y", c.get("n"))
        if not x or not y or len(x) < 3: continue
        known += zip(x, y); pts = [(a*S.k, b*S.k) for a, b in zip(x, y)]; near = [q for q in paths if len(q[1]) > 2 and sum(q[3][0] - S.k <= a <= q[3][2] + S.k and q[3][1] - S.k <= b <= q[3][3] + S.k for a, b in pts) >= len(pts)/2]
        best = max(((sum(foot(p, q + q[:1] if shut else q)[0] < .01*S.k for p in pts), e, q + q[:1] if shut else q) for e, q, shut, _ in near), key=lambda r: r[0], default=(0, None, None))
        if best[0] < len(pts) / 2:
            if re.search("bound|界", f): yield f"圖上找不到跟 {f} 一樣的線"
            continue
        count["測量點"] += len(pts)
        for i, p in enumerate(pts, 1):
            g = foot(p, best[2])[0]
            if g >= .01*S.k: q = min(best[2], key=lambda v: math.dist(v, p)); yield f"{f} 第 {i} 點 ({p[0]/S.k:.10g}, {p[1]/S.k:.10g}) 不在圖上的線上，離 {g/S.k:.2f} m，最近的頂點是 ({q[0]/S.k:.2f}, {q[1]/S.k:.2f})（{S.on(p, best[1].dxf.layer)}，物件 {best[1].dxf.handle}）"
    if not known: return
    for where, model, h, s, p, e in S.txt:
        m = re.fullmatch(rf"\(\s*({N})\s*,\s*({N})\s*\)", s.strip())
        if m and model:
            count["座標標註"] += 1; q = (val(m[1]), val(m[2]))
            if e.dxftype() in ("TEXT", "MTEXT") and math.dist((q[0]*S.k, q[1]*S.k), (p[0], p[1])) > 12*words(e)[1]: yield f"座標標註 {m[0]} 標在 ({p[0]/S.k:.1f}, {p[1]/S.k:.1f}) 旁邊，離那個座標很遠（{where}，物件 {h}）"
            elif q not in known and not any(math.dist((q[0]*S.k, q[1]*S.k), v) < .01*S.k for _, vs, _, _ in paths for v in vs): yield f"座標標註 {m[0]} 的位置沒有點（{where}，物件 {h}）"
        for a in re.findall(r"\d{5,}\.\d{2,}", s):
            count["座標標註"] += 1; near = min((v for q in known for v in q), key=lambda v: abs(v - val(a)))
            if not same(a, near) and abs(near - val(a)) < 1: yield f"座標寫 {a}，測量檔最近的是 {near}（{where}，物件 {h}）"
            elif abs(near - val(a)) >= 1 and (v := next((v for q in known for v in (f"{c:.{len(a.split('.')[1])}f}" for c in q) if len(v) == len(a) and sum(x != y for x, y in zip(v, a)) == 1), None)): yield f"座標寫 {a}，跟測量檔的 {v} 只差一個字，像是抄錯（{where}，物件 {h}）"


POINT = r"溝底|溝頂|渠底|渠頂|管底|管頂|井底|地面|地盤|高程|標高|現況|設計|計曲線|等高線"  # 每個位置本來就不同，不能拿同名的比
def names(s):
    """從一段字裡拿出（名稱, 種類, 數字字串, 單位）。同一句裡沒寫主詞的，接前面的主詞。"""
    for line in re.split(r"[。;\n]", nfkc(s)):
        who = ""
        for part in re.split(r"[、,](?!\d{3}\b)", line):
            m = re.search(rf"([\u4e00-\u9fffA-Z ()]*?)\s*(?:是|為|約|高程)?\s*EL\.?\s*({N})", part)
            if m and (n := re.sub(r"\(.*?\)|[ ()]", "", m[1])) and not re.search(POINT, n): yield n, "高程", m[2], "m"
            m = re.search(rf"([\u4e00-\u9fffA-Z ()]*?)(厚|淨寬|淨深|淨高|寬|高|外伸|直徑)\s*(?:度|是|為|約|[HBDTφ])?\s*=?\s*({N})\s*(mm|cm|m|公分|公尺)?(?![\d:×/%])", part)
            if m:
                n = re.sub(r"\(.*?\)|[ ()]", "", m[1]); n = re.sub(r"^.*(?:的|處)", "", n); who = n or who
                if who or m[2] in ("淨寬", "淨高"): yield who, m[2], m[3], m[4] or ""  # 沒寫是誰的，只跟需求裡也沒寫的比


def named(S, need, count):
    """同一個名稱（像池底、底版厚）在各張圖和需求寫的值要一樣。"""
    U = {"mm": .001, "cm": .01, "公分": .01, "m": 1, "公尺": 1}; meters = lambda t, u: {round(val(t)*f, 5) for f in ([U[u]] if u else U.values())}; got = defaultdict(list)
    for where, _, h, s, _, _ in S.txt: [got[n, k].append((t, meters(t, u), f"{where}，物件 {h}")) for n, k, t, u in names(s)]
    told = defaultdict(list)
    for f in briefs(need): [told[n, k].append((t + u, meters(t, u))) for n, k, t, u in names(f.read_text(encoding="utf-8").replace("*", ""))]
    for key, g in got.items():
        n = key[0] + ("" if key[1] == "高程" else key[1]); want = told.get(key, [])
        if want and all(w[1] & want[0][1] for w in want):
            count["同名的值"] += len(g)
            if not any(a[1] & want[0][1] for a in g): yield f"{n}寫 {'、'.join(sorted({a[0] for a in g}))}，需求是 {want[0][0]}（{g[0][2]}）"; continue
        if len(g) < 3 or not key[0]: continue
        top = max(g, key=lambda a: sum(bool(a[1] & b[1]) for b in g)); odd = [a for a in g if not a[1] & top[1]]; count["同名的值"] += 0 if want else len(g)
        if len(odd) == 1: yield f"{n}這裡寫 {odd[0][0]}，另外 {len(g) - 1} 處寫 {top[0]}（{odd[0][2]}）"


def flow(S, T, count):
    """沿著溝或管：流向箭頭要從高的底高指到低的底高。箭頭圖塊原本朝哪邊，由多數決定。"""
    inv = [(p, val(m[1])) for _, model, _, s, p, e in S.txt if model and e.dxftype() == "MULTILEADER" and (m := re.search(rf"(?:溝|管|渠|井)底[^\d]{{0,12}}?({N})", s))]; arrows = [e for e in S.msp.query("INSERT") if re.search("flow|arrow|流向", e.dxf.name, re.I) and "north" not in e.dxf.name.lower()]; seen = []
    if len(inv) < 2 or not arrows: return
    for e, pts, shut in S.lines():
        if shut or len(pts) < 2: continue
        on = sorted((foot(p, pts)[1], z) for p, z in inv if foot(p, pts)[0] < .35*S.k)
        if len(on) < 2: continue
        for a in arrows:
            d, s, ang = foot(a.dxf.insert, pts); lo, hi = [q for q in on if q[0] < s - 1e-6], [q for q in on if q[0] > s + 1e-6]
            if d < .1*S.k and lo and hi and lo[-1][1] != hi[0][1]: seen.append((a, round(math.degrees(ang + (math.pi if lo[-1][1] < hi[0][1] else 0)) - a.dxf.rotation) % 360, lo[-1], hi[0], e))
    if len(seen) < 4: return
    count["流向箭頭"] += len(seen); base = Counter(round(r/90) % 4 for _, r, *_ in seen).most_common(1)[0][0]; bad = defaultdict(list); total = Counter((lo, hi) for _, _, lo, hi, _ in seen)
    for a, r, lo, hi, e in seen:
        if round(r/90) % 4 != base: bad[lo, hi, e.dxf.layer].append(a)
    for (lo, hi, layer), g in bad.items():
        up, dn = (hi, lo) if lo[1] < hi[1] else (lo, hi); p = g[0].dxf.insert; far = (hi[0] - lo[0]) / S.k
        yield f"流向箭頭往高處指：這一段底高由 {up[1]:.2f} 降到 {dn[1]:.2f}（長 {far:.1f} m），箭頭指反方向" + ("，整段都是，也可能是底高標錯而變成逆坡" if len(g) == total[lo, hi] else "") + f"（{S.on(p, g[0].dxf.layer)}，物件 {'、'.join(a.dxf.handle for a in g)}）"


def contour(S, T, count):
    """圖例寫的等高線間距，跟線上的高程對。"""
    z = defaultdict(set)
    for e in S.msp.query("LWPOLYLINE POLYLINE"):
        h = e.dxf.elevation if e.dxftype() == "LWPOLYLINE" else e.dxf.elevation.z
        if abs(h) > 1e-6: z[e.dxf.layer].add(round(h/S.k, 3))
    z = {l: sorted(v) for l, v in z.items() if len(v) >= 4}
    if not z: return
    gap = lambda v: min(round(b - a, 3) for a, b in zip(v, v[1:])); fine = gap(sorted(set().union(*z.values()))); each = {gap(v) for v in z.values()}
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(rf"(等高線|計曲線|首曲線)\s*(?:間距)?\s*\(?\s*({N})\s*m", s):
            count["等高線間距"] += 1
            if not (val(m[2]) in each if m[1] == "計曲線" else val(m[2]) == fine): yield f"寫「{m[1]} {m[2]} m」，圖上畫的間距是 {'、'.join(f'{g:g}' for g in sorted(each | {fine}))} m（{where}，物件 {h}）"


def rows(S, T, count):
    """圖下方的資料列：跟測量檔同一欄對，兩列相減應該固定的也對。"""
    grid = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        if e.dxftype() == "TEXT": grid[where, model, round(p[1]/S.k if model else p[1], 1)].append((round(p[0]/S.k, 2), s.strip(), h))
    band = []
    for (where, _, _), g in grid.items():
        g.sort(); head = " ".join(t for _, t, _ in g if not re.match(rf"[-+]?{N}\D?$", t))[:14]; v = [(x, re.match(N, t)[0], h) for x, t, h in g if re.match(rf"{N}\D?$", t)]
        if len(v) >= 5: band.append((where, head, v))
    for where, head, v in band:
        for f, _, c in T:
            for k, col in c.items():
                if len(col) != len(v): continue
                hit = [same(t, q) for (_, t, _), q in zip(v, col)]
                if sum(hit) < .6*len(v): continue
                count["資料列"] += len(v); yield from (f"資料列「{head}」第 {i} 格寫 {t}，{f} 的 {k} 是 {q:g}（{where}，物件 {h}）" for i, ((_, t, h), q, ok) in enumerate(zip(v, col, hit), 1) if not ok)
    for (w1, h1, a), (w2, h2, b) in combinations(band, 2):
        if w1 != w2 or len(a) != len(b) or any(abs(p[0] - q[0]) > .5 for p, q in zip(a, b)) or len({t for _, t, _ in a}) < 4: continue
        d = [round(val(p[1]) - val(q[1]), 3) for p, q in zip(a, b)]; top, n = Counter(d).most_common(1)[0]
        if n < .75*len(d) or top == 0: continue
        count["資料列"] += len(d)
        if n < len(d): yield from (f"「{h1}」減「{h2}」其他格都是 {top:g}，第 {i} 格是 {x:g}（{w1}，物件 {a[i-1][2]}、{b[i-1][2]}）" for i, x in enumerate(d, 1) if x != top)


def sheets(S, T, count):
    """說明提到的圖號要真的有；圖名寫的比例要跟視窗一樣；有內容的一整塊圖不能沒印出來。"""
    have = " ".join(nfkc(n) for n in S.doc.layout_names_in_taborder()); size = 1000/S.k if S.k else 1000; scale = defaultdict(set)
    for n, _, s, _, _ in S.vp: scale[n].add(round(1000 / S.k / s))
    for where, model, h, s, _, e in S.txt:
        for no in set(re.findall(r"(?:見|詳|如|參照|參考)\s*(?:圖\s*)?([A-Z]{1,2}-\d{1,3})", s)):
            count["圖號"] += 1
            if no not in have: yield f"寫「見 {no}」，沒有這張圖（{where}，物件 {h}）"
        if not model and not re.search("縱|V", s):
            for x in re.findall(r"S\s*=\s*1\s*[:/]\s*(\d+)", s):
                count["比例"] += 1
                if where in scale and int(x) not in scale[where]: yield f"圖名寫 S = 1:{x}，這張圖的視窗是 {'、'.join(f'1:{q}' for q in sorted(scale[where]))}（{where}，物件 {h}）"
    no = {n: m[0] for n in S.doc.layout_names_in_taborder() if (m := re.match(r"[A-Z]{1,3}-?\d{1,3}(?!\d)", nfkc(n)))}  # 配置名開頭的圖號
    for n in no:
        said = {s.strip(): h for where, model, h, s, _, _ in S.txt if where == n and not model and s.strip() in no.values()}; count["圖簽圖號"] += bool(said)
        if said and not any(no[n] in s for where, model, _, s, _, _ in S.txt if where == n and not model): q = next(iter(said)); yield f"圖簽的圖號寫 {q}，這張的配置名是 {no[n]}（{n}，物件 {said[q]}）"
    if not S.vp: return
    lost = []; at = {id(q): p for _, _, _, _, p, q in S.txt}
    for e in S.msp:
        p = at.get(id(e)) or (e.dxf.defpoint if e.dxftype() == "DIMENSION" else e.dxf.start if e.dxftype() == "LINE" else e.get_points("xy")[0] if e.dxftype() == "LWPOLYLINE" and len(e) else e.dxf.get("insert") if e.dxftype() in ("INSERT", "TEXT", "MTEXT") else None)
        if p is not None and not any(w[0] - 1e-6 <= p[0] <= w[2] + 1e-6 and w[1] - 1e-6 <= p[1] <= w[3] + 1e-6 for _, _, _, w, _ in S.vp): lost.append((p[0], p[1], e))
    lost.sort(key=lambda q: q[0]); group = []
    for q in lost + [None]:
        if q and (not group or q[0] - group[-1][0] < 8*S.k): group.append(q); continue
        ids = {id(g[2]) for g in group}; says = [t.replace("\n", " ").strip() for _, _, _, t, _, o in S.txt if id(o) in ids]; solid = sum(g[2].dxftype() in ("LINE", "LWPOLYLINE", "HATCH", "DIMENSION") for g in group)
        if solid >= 5 and any(re.search(rf"EL|{N}", t) for t in says): yield f"有一塊圖沒有任何視窗照到，印不出來：模型 X {group[0][0]/S.k:.0f}～{group[-1][0]/S.k:.0f}，{len(group)} 個物件，裡面寫著 {'、'.join(f'「{t[:16]}」' for t in says[:4])}"
        group = [q] if q else []


def slopes(S, T, count):
    """縱斷面的資料列：相鄰兩樁的設計溝底不能逆坡，算出來的坡度要跟圖上標的一樣。"""
    row = defaultdict(list)
    for where, model, h, s, p, e in S.txt: row[where, model, round(p[1]/S.k, 1)].append((p[0], s.strip(), h))
    pegs = {k: sorted((x, int(m[1])*1000 + float(m[2])) for x, t, _ in g if (m := re.fullmatch(r"(\d+)[Kk]?\+(\d+(?:\.\d+)?)", t))) for k, g in row.items()}; pegs = {k: v for k, v in pegs.items() if len(v) >= 4}
    def mine(k, y, up=False):
        """一張圖有幾條縱斷面時，這個高度的東西屬於哪一條樁號列：要在同一個視窗，再找最近的；標在圖上的字（up）找它下面那一條。"""
        w = [v for n, _, _, v, _ in S.vp if n == k[0] and v[1] <= k[2]*S.k <= v[3]] if k[1] else []; c = [q for q in pegs if q[:2] == k[:2]]
        return (not w or any(v[1] <= y <= v[3] for v in w)) and min([q for q in c if up and q[2]*S.k <= y] or c, key=lambda q: abs(q[2]*S.k - y)) == k
    for key, st in pegs.items():
        where = key[0]
        for (w2, _, yr), r in row.items():
            if w2 != where or not mine(key, yr*S.k): continue
            head = " ".join(t for _, t, _ in r if re.search("[\u4e00-\u9fff]", t))
            if not re.search("(溝|渠|管)底", head) or "現況" in head or "既有" in head: continue
            at = defaultdict(list)
            for x, t, h in sorted(r):
                if re.fullmatch(rf"{N}(?:\s*/\s*{N})?", t): i = min(range(len(st)), key=lambda i: abs(st[i][0] - x)); at[i] += [(q, h) for q in re.findall(N, t)]
            if len(at) < 4: continue
            says = [(f"1/{m[1]}" if m[1] else f"{m[2]}%", 1/val(m[1]) if m[1] else val(m[2])/100, h) for w3, _, h, t, p, _ in S.txt if w3 == where and len(t) < 60 and mine(key, p[1], True) and st[0][0] - 1e-6 <= p[0] <= st[-1][0] + 1e-6 for m in re.finditer(rf"(?<![\d.])1\s*/\s*({N})|({N})\s*%", t)]; seen = set()
            for i in range(len(st) - 1):
                if i not in at or i + 1 not in at: continue
                (a, ha), (b, hb), L = at[i][-1], at[i+1][0], st[i+1][1] - st[i][1]; g1 = (val(a) - val(b)) / L; tol = (ulp(a) + ulp(b)) / 2 / L + 1e-6; seg = f"0K+{st[i][1]:03.0f}～0K+{st[i+1][1]:03.0f}"; count["各段坡度"] += 1
                if g1 < -tol: yield f"逆坡：{seg} 設計溝底由 {a} 升到 {b}（{where}，物件 {ha}、{hb}）"; continue
                fit = [q for q in says if abs(q[1] - g1) <= tol + .01*q[1]]; seen |= {q[2] for q in fit}
                if says and not fit: yield f"{seg} 由 {a} 到 {b}，算出來是 1/{1/g1:.0f}，圖上標的是 {'、'.join(sorted({q[0] for q in says}))}（{where}，物件 {ha}、{hb}）" if g1 > 0 else f"{seg} 設計溝底是平的（{a}），圖上標的坡度是 {'、'.join(sorted({q[0] for q in says}))}（{where}，物件 {ha}、{hb}）"
            yield from (f"標的坡度 {t} 跟資料列算出來的都不一樣（{where}，物件 {h}）" for t, _, h in says if h not in seen)


def reaches(S, T, count):
    """同一段溝或管（長度一樣），平面圖和縱斷面標的坡度也要一樣。長度沒有小數的可能是剛好一樣長，不比。"""
    g = defaultdict(list)
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(rf"[iIS]\s*=\s*(1\s*/\s*{N}|{N}\s*%)[\s,，、]*L\s*=\s*({N})\s*m\b", s):
            if "." in m[2]: g[m[2]].append((re.sub(r"\s", "", m[1]), where, h))
    for L, v in g.items():
        if len({w for _, w, _ in v}) > 1:
            count["同一段的坡度"] += len(v)
            if len({i for i, _, _ in v}) > 1: yield f"同一段（長 {L} m）標的坡度不一樣：" + "、".join(f"{i}（{w}，物件 {h}）" for i, w, h in v)


NODE = r"(?<![A-Za-z0-9.\-])([A-Z]{1,3}-?\d{1,3}[a-z]?|BP|EP)(?![A-Za-z0-9.\-])"  # A1、B1a、MH-1、IP2
HIGH = {"地面高": r"設計(?:地面|地盤|地坪)高?", "現況地面高": r"(?:現況|原)(?:地面|地盤)高?", "井底": r"(?:陰)?井底高?", "底高": r"(?<![況有進出入流])(?:設計)?(?:溝|渠|管)底高?|(?<![\u4e00-\u9fff])底高"}


def mid(e, s):
    """字的中心，靠左、置中、靠右的欄才對得起來。"""
    c = e.dxf.halign or e.dxf.valign; q = e.dxf.align_point if c and e.dxf.hasattr("align_point") else e.dxf.insert; w = sum(1.4 if ord(c) > 255 else .75 for c in s)*e.dxf.height; return q.x + (w/2 if e.dxf.halign == 0 else -w/2 if e.dxf.halign == 2 else 0), q.y

def nodes(S, T, count):
    """同一個點（陰井、轉折點、人孔）的地面高和底高，平面圖的引線、坐標表、縱斷面資料列要一樣。"""
    g, line, sheet = defaultdict(list), defaultdict(list), {m[0] for n in S.doc.layout_names_in_taborder() if (m := re.match(r"[A-Z]{1,3}-?\d{1,3}(?!\d)", nfkc(n)))}
    def put(name, kind, s, where, h):
        if name not in sheet and (v := re.findall(N, s)): g[name, kind].append((v, where, h))
    def names(s, part=""):  # 「W2～W6」是一段：起點看前面那一個，終點看後面那一個（支溝接進來可以比較高，所以兩頭要是同一條線），沒說是哪一頭就不算
        a, to, b = re.match(r"([^~→至到]*)([~→至到]?)(.*)", s, re.S).groups(); find = lambda t: [m[1] for m in re.finditer(NODE, t)]
        return (find(a) if to else []) if part == "起" else [n for n in find(b) if any(n[0] == q[0] for q in find(a))] if part == "終" else [] if to and find(a) else find(s)
    for where, model, h, s, p, e in S.txt:
        if e.dxftype() == "TEXT": x, y = mid(e, s.strip()); line[where, model, round(y/S.k if model else y, 1)].append((x, s.strip(), h))
        a = s.split("\n")[0]
        if len(s) < 80 and (q := names(a)):  # 長的說明會提到很多點，不猜
            for k, r in HIGH.items():
                for m in re.finditer(rf"(?:{r})[^\d\n]{{0,6}}({N})", s[a.rindex(q[-1]) + len(q[-1]):]): [put(n, k, m[1], where, h) for n in q]
    near = lambda c, X: min(c, key=lambda q: abs(q[0] - X), default=None)
    for (where, model, y), r in line.items():
        r.sort(); cols = [(q, k, q[1][:1] if q[1][0] in "起終" else "") for q in r for k, p in HIGH.items() if re.fullmatch(rf"(?:起點|終點)?(?:{p}|底高)\D*", q[1]) and (k == "底高" or "底高" not in q[1])]
        if not cols: continue
        if len(r) >= 3 and not any(re.fullmatch(rf"{N}\D?", t) for _, t, _ in r):  # 表頭：往下每一列是一個點，到下一個表頭為止
            low = max((yy for (w, m, yy), o in line.items() if (w, m) == (where, model) and yy < y and len(o) >= 3 and not any(re.fullmatch(rf"{N}\D?", t) for _, t, _ in o) and sum(bool(re.search(r"[\u4e00-\u9fff]", t)) for _, t, _ in o) >= 3), default=-math.inf)
            for (w, m, yy), o in line.items():
                if (w, m) != (where, model) or not low < yy < y: continue
                cell = lambda c: near([q for q in o if near(r, q[0]) is c], c[0])
                for c, k, part in cols:
                    a, b = cell(max((q for q in r if q[0] < c[0] and re.search("位置|節點|點號|編號|名稱|人孔|陰井|溝段|^點$", q[1])), default=r[0])), cell(c)
                    if a and b and a is not b and re.match(rf"(?:EL\.?\s*)?{N}", b[1]): [put(n, k, b[1], where, b[2]) for n in names(a[1], part)]
        elif len(cols) == 1 and cols[0][0] is r[0]:  # 縱斷面的資料列：找最近的、寫著點名的那一列
            top = min(((abs(yy - y), o) for (w, m, yy), o in line.items() if (w, m) == (where, model) and sum(bool(re.fullmatch(NODE, t)) for _, t, _ in o) >= 2 and min(q[0] for q in o) < r[-1][0] and max(q[0] for q in o) > r[0][0]), default=(0, []), key=lambda q: q[0])[1]
            for c in top:
                if re.fullmatch(NODE, c[1]) and (b := near([q for q in r[1:] if near(top, q[0]) is c], c[0])): put(c[1], cols[0][1], b[1], where, b[2])
    ok = lambda a, b: any(abs(val(s) - val(t)) <= max(ulp(s), ulp(t))*.5001 + 1e-6 for s in a[0] for t in b[0])
    for (name, kind), v in g.items():
        v = list({(q[2], *q[0]): q for q in v}.values())
        if len(v) < 2: continue
        count["同一個點的高程"] += len(v); top = max(v, key=lambda a: sum(ok(a, b) for b in v)); odd = [b for b in v if not ok(top, b)]
        if odd: yield f"{name} 的{kind}寫得不一樣：{'/'.join(top[0])}（{'、'.join(dict.fromkeys(b[1] for b in v if ok(top, b)))}），" + "，".join(f"{'/'.join(b[0])}（{b[1]}，物件 {b[2]}）" for b in odd)


def levels(S, T, count):
    """剖面和縱斷面上，標高寫的數字要跟它在圖上的高度一致；引線指的那一點要真的有線。"""
    def z(s):  # 引線的第一行除了名稱和高程還有別的（像「孔口 φ0.30」），指的是整個構件，不比
        s = re.sub(NODE, "點", s); m = re.match(rf"[^\d\n]*EL\.?\s*({N})\s*(?:\n|$)", s) or re.fullmatch(rf"[\u4e00-\u9fff]{{2,6}}\s*(\d{{2,4}}\.\d{{2,3}})", s.strip()) or re.search(r"(?:^|\s)([±+-]\d+\.\d+)$", s.strip())
        return m and float(m[1].replace("±", "").replace(",", ""))
    marks = [(p, z(s), h, " ".join(s.split()), e) for _, model, h, s, p, e in S.txt if model and e.dxftype() in ("INSERT", "MULTILEADER") and z(s) is not None]; view = defaultdict(list)
    for name, _, s, w, frozen in S.vp: view[name, round(w[1]/S.k, 1), round(w[3]/S.k, 1), round(s, 6)] += [m for m in marks if w[0] <= m[0][0] <= w[2] and w[1] <= m[0][1] <= w[3] and m[4].dxf.layer.lower() not in frozen]  # 一條縱斷面常拆成幾個視窗
    for (name, _, _, scale), g in view.items():
        if "平面" in name and not re.search("剖面|斷面|立面", name): continue  # 平面圖的高程跟圖上的高度無關，山坡地會剛好湊得起來
        g = list({m[2]: m for m in g}.values()); best, k, c = [], 1, 0
        for r, a in product((1, 2, 2.5, 4, 5, 10, 20), g[:200]):  # 「高度＝倍率×高程＋常數」，垂直放大都是整齊的倍數；找最多標高落在上面的那一條，紙上容許 0.6 mm
            q = r*S.k; on = [m for m in g if abs(m[0][1] - a[0][1] - q*(m[1] - a[1]))*scale < .6]
            if len(on) > len(best) and max(m[1] for m in on) - min(m[1] for m in on) > .2: best, k, c = on, q, median(m[0][1] - q*m[1] for m in on)
        if len(best) < 3 or len(best) < .6*len(g): continue
        count["標高的位置"] += len(best)
        for p, v, h, t, e in g:
            off = abs((p[1] - c)/k - v); lead = e.dxftype() == "MULTILEADER"
            # 紙上差 1 mm 左右的是引線指在構件中間，不算；差超過 1 m 的，多半是同一個視窗裡的另一個剖面
            if off < 1 and off*k*scale > 1.2 or off >= 1 and len(best) == len(g) - 1 >= 4: yield f"標高「{t}」標的位置差了 {off:.2f} m，跟同一張圖的其他標高對不起來（{name}，物件 {h}）"
            elif lead and off < .005 and min((foot(p, q + q[:1] if shut else q)[0] for _, q, shut in S.lines()), default=0) > .02*S.k: yield f"標高「{t}」的引線指到的地方沒有線，構造物可能沒有畫在這個高度（{name}，物件 {h}）"


def specs(S, need, count):
    """鋼筋規格跟需求一樣嗎；流量、體積、面積有沒有把數字寫顛倒。"""
    told = " ".join(nfkc(f.read_text(encoding="utf-8")) for f in briefs(need)); bar = r"D\d\d\s*@\s*\d{3}"; kind = "主筋|水平筋|縱向筋|箍筋|溫度筋"; tidy = lambda t: re.sub(r"\s", "", t)
    want = {tidy(b) for b in re.findall(bar, told)}; each = {k: {tidy(b) for b in re.findall(rf"{k}\s*({bar})", told)} for k in kind.split("|")}; unit = r"(cms|m3/s|m3|m2)(?![a-zA-Z0-9/])"; has = defaultdict(set)
    for a, u in re.findall(rf"({N})\s*{unit}", told): has[u].add(a)
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(bar, s) if want else []:
            b = tidy(m[0]); count["鋼筋規格"] += 1; k = re.findall(kind, tidy(s[:m.start()])); must = each.get(k[-1]) if k else None  # 前面最近的那一種筋
            if b not in (must or want): yield f"鋼筋寫 {b}，需求的{k[-1] if must else '規格'}是 {'、'.join(sorted(must or want))}（{where}，物件 {h}）"
        for a, u in re.findall(rf"({N})\s*{unit}", s):
            if has[u]: count["流量體積"] += 1
            if a not in has[u] and len(a) > 3 and (q := next((x for x in has[u] if sorted(x) == sorted(a)), None)): yield f"寫 {a} {u}，需求是 {q} {u}，像是數字寫顛倒（{where}，物件 {h}）"


G = 9.81
HYD = {"y": "(?:正常|設計)?水深", "V": "(?:平均)?流速|V", "F": "福祿數|Fr", "Q": "(?:設計|尖峰|洪峰)?流量|Q", "i": "(?:溝底|渠底|設計)?坡度|i"}  # 表格的欄名
SAY = {"y": rf"(?<!臨界)水深[約\s=:]*({N}(?:\s*cm)?)", "V": rf"(?:流速[約\s=:]*|(?<![A-Za-z])V\s*=\s*)({N})\s*m/s", "F": rf"(?:福祿數|(?<![A-Za-z])Fr)[約\s=:]*({N})", "Q": rf"(?:流量|洪峰|(?<![A-Za-z])Q)[約\s=:]*({N})\s*(?:cms|m3/s)", "i": rf"(?<![A-Za-z])i\s*=\s*({N}\s*%|1\s*/\s*{N})"}  # 寫在一段字裡的
def amount(k, t):
    """一格的 (字, 值, 四捨五入可能差多少)。"""
    t = t.strip()
    if k == "i" and (m := re.fullmatch(rf"1\s*[/:]\s*({N})", t)): return t, 1/val(m[1]), .001/val(m[1])
    m = re.match(rf"({N})\s*(%|cm(?!s))?", t); u = .01 if m and m[2] else 1
    return (t, val(m[1])*u, ulp(m[1])*u/2) if m and (k != "i" or m[2] == "%") else None

def hydraulics(S, T, count):
    """水深、流速、流量、坡度、福祿數互相對得起來嗎（矩形溝）。溝寬和 n 值從圖上找，找不到就不比。"""
    R, line, flows, wide, rough = [], defaultdict(list), defaultdict(set), set(), set()
    for where, model, h, s, p, e in S.txt:
        got = sorted((m.start(), k, m[1]) for k, r in SAY.items() for m in re.finditer(r, s)); row = {}
        for _, k, t in got:
            if k in row: R.append((where, h, row)); row = {}
            row[k] = amount(k, t)
        R.append((where, h, row)); flows[where] |= {amount("Q", t) for _, k, t in got if k == "Q"}; rough |= {float(a) for a in re.findall(r"(?<![A-Za-z])n\s*=\s*(0\.\d+)", s)}
        wide |= {val(m[2])*{"cm": .01, "mm": .001}.get(m[3], 1) for m in re.finditer(rf"(陰井|人孔|門|走道|梯|池|孔|箱涵)?[^,。;:、\n]{{0,4}}淨寬[\s=:]*({N})\s*(cm|mm|m)?", s) if not m[1]} | {int(a)/100 for a in re.findall(r"(?<![A-Za-z])U(\d{2,3})\s*型?溝", s)}
        if e.dxftype() == "TEXT": x, y = mid(e, s.strip()); line[where, model, round(y/S.k if model else y, 1)].append((x, s.strip(), h))
    kind = lambda t: next((k for k, p in HYD.items() if re.fullmatch(rf"(?:{p})(?:\s*[a-zA-Z]{{1,2}})?\s*\(?\s*(?:m/s|m3/s|cms|m|%)?\s*\)?", t)), None)
    near = lambda c, X: min(c, key=lambda q: abs(q[0] - X), default=None)
    for (where, model, y), r in line.items():
        r.sort(); H = {k: q[0] for q in r if (k := kind(q[1]))}
        if "V" not in H: continue
        same_sheet = [(yy, sorted(o)) for (w, m, yy), o in line.items() if (w, m) == (where, model) and yy != y]
        if len(H) >= 2:  # 表頭在上面，一列是一段溝
            for yy, o in sorted(same_sheet, reverse=True):
                if yy > y: continue
                row = {k: (c, amount(k, c[1])) for k, X in H.items() if (c := near([q for q in o if min(H, key=lambda j: abs(H[j] - q[0])) == k], X))}
                if "V" not in row or not row["V"][1]: break
                R.append((where, row["V"][0][2], {k: a for k, (_, a) in row.items() if a}))
        elif kind(r[0][1]) == "V":  # 名稱在左邊，一欄是一段溝
            gap = min((abs(yy - y) for yy, _ in same_sheet), default=0)
            for c in r[1:]:
                row = {"V": amount("V", c[1])}
                for yy, o in same_sheet:
                    if abs(yy - y) < 9*gap and (k := kind(o[0][1])) and len(o) == len(r): row[k] = amount(k, near(o[1:], c[0])[1])
                if row["V"]: R.append((where, c[2], {k: a for k, a in row.items() if a}))
    R = [(w, h, r) for w, h, r in R if r.get("y") and r.get("V") and r["y"][1] > 0]; done = set()
    def meets(f, v, *a): q = [f(*z) for z in product(*[(x - d, x + d) for _, x, d in a])]; return v[1] + v[2] >= min(q)*.995 and v[1] - v[2] <= max(q)*1.005
    speed = lambda q, b, y: q/(b*y); manning = lambda i, y, b, n: (b*y/(b + 2*y))**(2/3)*math.sqrt(max(i, 0))/n
    def judge(rows, ok, tell):  # 至少一半對得上，才相信公式用對了；對不上的才報
        good = [ok(w, r) for w, _, r in rows]
        if not any(good) or sum(good) < len(good)/2: return
        count["水深流速"] += len(rows)
        for (w, h, r), g in zip(rows, good):
            if not g and h not in done and (t := tell(w, r)): done.add(h); yield f"{t}（{w}，物件 {h}）"
    Q = lambda w, r: [r["Q"]] if r.get("Q") else list(flows[w]); best = lambda v, c: min(c, key=lambda q: abs(q - v))
    other = lambda w, r: r.get("i") and any(meets(lambda i, y, q, v: manning(i, y, q/(v*y), n), r["V"], r["i"], r["y"], q, r["V"]) for q in Q(w, r) for n in rough)  # 是另一種寬度的溝，自己對得起來
    def off(w, r): return None if other(w, r) else f"流速寫 {r['V'][0]}，用流量、溝寬和水深 {r['y'][0]} 算是 {best(r['V'][1], [speed(q[1], b, r['y'][1]) for q in Q(w, r) for b in wide]):.3g} m/s"
    yield from judge([x for x in R if Q(x[0], x[2]) and wide], lambda w, r: any(meets(lambda q, y: speed(q, b, y), r["V"], q, r["y"]) for q in Q(w, r) for b in wide), off)
    yield from judge([x for x in R if x[2].get("F")], lambda w, r: meets(lambda v, y: v/math.sqrt(G*y), r["F"], r["V"], r["y"]), lambda w, r: f"流速 {r['V'][0]}、水深 {r['y'][0]}、福祿數 {r['F'][0]} 對不起來，照流速和水深算是 {r['V'][1]/math.sqrt(G*r['y'][1]):.3g}")
    yield from judge([x for x in R if x[2].get("i") and wide and rough], lambda w, r: any(meets(lambda i, y: manning(i, y, b, n), r["V"], r["i"], r["y"]) for b in wide for n in rough), lambda w, r: None if other(w, r) else f"坡度 {r['i'][0]}、水深 {r['y'][0]}、流速 {r['V'][0]} 對不起來，照曼寧公式流速是 {best(r['V'][1], [manning(r['i'][1], r['y'][1], b, n) for b in wide for n in rough]):.3g} m/s")


def holes(S, T, count):
    """斷面上的鋼筋點，有沒有落在洩水孔或套管裡面。孔的大小照圖上寫的 D75、φ75 去認。"""
    size = {int(a)/1000*S.k for _, _, _, s, _, _ in S.txt if "孔" in s or "套管" in s for a in re.findall(r"[DφØø⌀]\s*(\d{2,3})(?![\d.@])", s)}; bar = lambda e: re.search("R-?E?BAR|鋼筋", e.dxf.layer, re.I); is_size = lambda d: any(abs(d - q) < .03*q for q in size); box = []
    for e, q, shut in S.lines():
        if shut and len(q) in (4, 5) and not bar(e): x, y = zip(*q); d = min(max(x) - min(x), max(y) - min(y)); box += [(min(x), min(y), max(x), max(y), e, d)]*is_size(d)
    box += [(c.x - r*.9, c.y - r*.9, c.x + r*.9, c.y + r*.9, e, 2*r) for e in S.msp.query("CIRCLE") if not bar(e) and is_size(2*(r := e.dxf.radius)) for c in [e.dxf.center]]
    dots = [((e.dxf.insert if e.dxftype() == "INSERT" else e.dxf.center), e) for e in S.msp.query("INSERT CIRCLE") if bar(e)]
    for x0, y0, x1, y1, e, size in box if dots else []:
        d = .05*size; hit = [b.dxf.handle for p, b in dots if x0 + d < p.x < x1 - d and y0 + d < p.y < y1 - d]; count["鋼筋和孔"] += 1
        if hit: yield f"有 {len(hit)} 根鋼筋從 {size/S.k*1000:.0f} mm 的孔裡穿過去（{S.on((x0, y0), e.dxf.layer)}，物件 {'、'.join(hit[:4])}）"


def north(S, T, count):
    """指北針的角度。圖是 TWD97 坐標，正北就朝上；是自己的坐標，就跟著 TWD97 的底圖轉；視窗轉過角度，畫在圖紙上的再跟著轉。都不是就不比。"""
    tw = lambda x, y: 1.4e5 < x < 3.6e5 and 2.4e6 < y < 2.85e6; want = defaultdict(list)
    for name, v, _, w, _ in S.vp:
        c = ((w[0] + w[2])/2, (w[1] + w[3])/2); t = v.dxf.get("view_twist_angle", 0)
        if tw(c[0]/S.k, c[1]/S.k): want[name].append((0.0, t))
        else:
            for e in S.msp.query("INSERT"):
                m = e.matrix44()
                try: m.inverse()
                except ZeroDivisionError: continue
                q = m.transform((*c, 0))
                if tw(q.x, q.y): want[name].append((e.dxf.rotation, t)); break
    for lay in S.doc.layouts:
        for e in lay.query("INSERT"):
            where = S.on(e.dxf.insert, e.dxf.layer) if lay.name == "Model" else lay.name
            if not re.search("NORTH|指北|方位", e.dxf.name, re.I) or not want.get(where): continue
            count["指北針"] += 1; ok = [a if lay.name == "Model" else a + t for a, t in want[where]]   # 一張圖有好幾個視窗的，對得上其中一個就好
            if all(abs((e.dxf.rotation - a + 180) % 360 - 180) > .6 for a in ok): yield f"指北針轉了 {e.dxf.rotation:.1f}°，照圖上的 TWD97 坐標應該是 {(ok[0] + 180) % 360 - 180:.1f}°（{where}，物件 {e.dxf.handle}）"


def check(path, need=None):
    """回傳（對不上的清單, 各種各對過幾個）"""
    S, T, count, out = Sheet(path), list(tables(need)), Counter(), []
    for f in (typed_dims, sums, survey, flow, slopes, reaches, nodes, levels, contour, rows, sheets, hydraulics, holes, north): out += f(S, T, count)
    for f in (named, specs): out += f(S, need, count)
    return list(dict.fromkeys(out)), count


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("dxf"); a.add_argument("need", nargs="?"); a = a.parse_args(); bad, count = check(a.dxf, a.need)
    for b in bad: print("對不上：" + b)
    print("對過：" + ("、".join(f"{k} {v} 個" for k, v in count.items() if v) or "沒有認得出來、可以對的數字") + "。其他的數字這支程式沒有對。"); sys.exit(bool(bad))
