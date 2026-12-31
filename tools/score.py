"""答案和結果差在哪：少了什麼、哪裡不一樣、多了什麼、過不過。同一題做了好幾次，就排出哪一次最好。

    python cad.py score 答案.dxf 結果.dxf                  各畫各的兩份圖，比圖上寫的內容
    python cad.py score 答案.dxf 跑1 跑2 跑3                好幾次的結果排在一起：先過關，再比省
    python cad.py score 答案.dxf 結果.dxf --from 原圖.dxf    改圖題：該改的改了沒有，有沒有動到別的
    python cad.py score 答案資料夾 結果資料夾                 平面、縱斷面分在不同檔的，合起來比

結果旁邊會多一頁「結果_比答案.html」：左邊答案、右邊結果，差的地方標上號碼。圖檔不會動。

兩個人各畫一次，編號、圖層、排版都不會一樣，所以比的是圖上寫的字：每個數字、誰的什麼是多少、有哪些小圖。
2000 和 2.00、11.97 和 11.970、1/400 和 0.25% 算一樣。同一份檔改出來的，另外照編號一個一個物件比。
線只比題目給了坐標的（中心線、地界、池子的框），差 2 公分以上就說，圖層叫什麼不管。

評分基準寫在答案旁邊的 case.toml，不寫就照這樣：
    [score]
    must = 100       # 題目給的、答案有寫的數字，結果要有幾成
    differ = 0       # 同一個東西、數字不一樣的，最多幾個
    fix = 0          # check 說「要改」的，最多比答案多幾項
    free = []        # 本來就可以不一樣的，寫名字、數字或編號：["放流井底", "1.5 m", "#2D7"]
    by = ["usd", "turns", "sec"]     # 都過了的，照順序比哪一個省

**跟答案不一樣，不等於錯**：同一題可以有好幾種對的畫法。各畫各的，其他的線要自己看。"""

import argparse, difflib, json, re, sys
from bisect import bisect_left
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain, names
from after import DATE
from han import trad
from index import tight
from names import clean, sort_of, spoken, val
from read import Lost, Reader, clip, ours
from records import rel, spread

RULE = {"must": 100, "differ": 0, "fix": 0, "free": [], "by": ["usd", "turns", "sec"]}
LONG = {"公尺": 1, "m": 1, "公分": 0.01, "cm": 0.01, "公釐": 0.001, "mm": 0.001, "毫米": 0.001}
UNIT = {
    "m3/s": "cms", "cms": "cms", "m2": "m2", "平方公尺": "m2", "m3": "m3", "立方公尺": "m3", "m/s": "m/s", "kgf/cm2": "kgf", "kg/cm2": "kgf", "ha": "ha", "公頃": "ha", "坪": "坪",
}  # fmt: skip
ANY = "|".join(sorted(map(re.escape, (*LONG, *UNIT)), key=len, reverse=True))
RING = dict.fromkeys(range(0x2460, 0x2474), " ")  # ①②：是第幾條，不是數字。「②0K+024」不擋掉會讀成 20K+024
BAR = r"(?<![A-Za-z])(D\s?\d{1,2}|#\d{1,2})\s*@\s*(\d+(?:\.\d+)?)\s*(cm|mm|m|公分|公釐|公尺)?"
MANY = 40000  # 字比這多的圖，只看前面這些


# ---------------- 一段字裡的數字 ----------------
FRONT = rf"(?:(φ\s*|(?<![A-Za-z\d])D(?=\d\d))|(?<![\dA-Za-z+])(?<![^A-Za-z]\.)(?<!^\.)(?<![A-Za-z]-)(?<![Nn][Oo]\.))([-+±]?{names.DIGITS})"
NUMBER = re.compile(rf"{FRONT}\s*((?:{ANY})(?![A-Za-z\d/]))?(?![A-Za-z])")


def nums(text, high=False, every=False, rest=None):
    """[(哪一種, [(值, 準到多少, 單位)], 圖上的寫法)]。長度都換成公尺；沒寫單位的，公尺、公分、公釐都有可能，"*" 是照字面。
    1、2 這種太短、又沒有單位的到處都是，不算；every 是連這種也要。rest 給一個 list，就把沒認出來的字放進去。"""
    t = DATE.sub(" ", clean(trad((text or "").translate(RING))))
    t = re.sub(r"(?i)(?<![a-z])([EIGF])\.?L\.?\s*[=:]?\s*(?=[+±-]?\d)", r" \1L ", t)
    t = re.sub(r"(?<=\d)\s*[xX*]\s*(?=\d)", " × ", t)
    t = re.sub(r"(?<![A-Za-z])([A-Za-z])(?=\d+\.\d|\d{5})", r"\1 ", t)  # N2751824.721、H1.80：字母黏著數字
    out = []

    def take(rx, fn):
        nonlocal t

        def one(m):
            if r := fn(m):
                out.append((*r, " ".join(m[0].split())))
            elif rest is not None:
                rest.append(m[0])
            return " ▯ "

        t = re.sub(rx, one, t)

    dec = lambda s: 10.0 ** -len(s.partition(".")[2])
    part = lambda a, b, p=0.0: ("坡", [(a / b, max(p, 0.004 * a / b), "i")]) if a and b else None
    gap = lambda m: round(float(m[2]) * (LONG[m[3]] * 1000 if m[3] else 1 if float(m[2]) >= 50 else 10))
    take(
        r"(?<![\d.])(\d+(?:\.\d+)?)\s*[°度]\s*(?:(\d+)\s*'\s*)?(?:(\d+(?:\.\d+)?)\s*\")?",
        lambda m: ("角", [(float(m[1]) + int(m[2] or 0) / 60 + float(m[3] or 0) / 3600, 0.02, "deg")]),
    )
    take(names.FEET, lambda m: ("數", [(feet(m[0]), 0.002, "m")]))
    take(r"(\d+)\s*[Kk]\s*\+\s*(\d{3}(?:\.\d+)?)", lambda m: ("樁號", [(int(m[1]) * 1000 + float(m[2]), 0.1, "sta")]))
    take(BAR, lambda m: ("鋼筋", [(m[1].replace(" ", "").upper(), gap(m), "@")]))
    take(r"(?<![\d./])1\s*/\s*(\d+(?:\.\d+)?)(?![\d./])", lambda m: part(1, float(m[1])))
    take(r"(?<![\d.:])1\s*:\s*\d{2,}(?:\.\d+)?(?![\d.:])", lambda m: None)  # 圖的比例，小圖那邊比
    take(r"(?<![\d.:])(\d(?:\.\d+)?)\s*:\s*(\d(?:\.\d+)?)(?![\d.:])", lambda m: part(float(m[1]), float(m[2]), 1e-3))
    take(r"(?<![\d.])(\d+(?:\.\d+)?)\s*%", lambda m: ("坡", [(float(m[1]) / 100, dec(m[1]) / 100, "i")]))
    end = 0
    for m in NUMBER.finditer(t):
        raw, u = m[2], m[3]
        v, p = abs(val(raw)), dec(raw)
        left = t[: m.start(2)]
        hi = high or bool(re.search(r"\b[EIGF]L\s*$|(?:標高|高程)\s*[:=]?\s*$", left)) or raw[0] in "+±" and "." in raw
        long = "." in raw or len(re.sub(r"\D", "", raw)) >= 3
        if not (every or long or u or m[1] or hi or re.search(r"(?:=|[寬高長深厚徑距]度?)\s*$", left)):
            continue
        if u in UNIT:
            k, V = "量", [(v, p, UNIT[u])]
        elif u:
            k, V = "高程" if hi else "徑" if m[1] else "數", [(v * LONG[u], p * LONG[u], "m")]
        elif hi or v >= 1e5:
            k, V = "高程" if hi else "數", [(v, p, "m"), (v, p, "*")]
        else:
            k, V = "徑" if m[1] else "數", [(v, p, "*"), *((v * x, p * x, "m") for x in (1, 0.01, 0.001))]
        out.append((k, V, " ".join(m[0].split())))
        if rest is not None:
            rest.append(t[end : m.start()])
            end = m.end()
    if rest is not None:
        rest.append(t[end:])
    return out


def feet(t):
    """英呎英吋換成公尺：10'-6"、4 1/2"。"""
    t = t.lstrip("+±-")
    f, i = t.split("'", 1) if "'" in t else ("", t)
    n = lambda s: sum(float(a) / float(b or 1) for a, b in re.findall(r"(\d+(?:\.\d+)?)(?:/(\d+))?", s))
    return n(f) * 0.3048 + n(i) * 0.0254


def same(a, b, exact=False):
    """兩個數字算不算一樣：照位數少的那一個四捨五入，一樣就算。3.302 和 3.30 是，0.35 和 0.4 不是。高程差超過半公分就不算。
    exact：換過單位要一模一樣，拿來認「這個數字是題目給的」。"""
    if "鋼筋" in (a[0], b[0]):
        return a[0] == b[0] and a[1] == b[1]
    top = 1e9
    if "高程" in (a[0], b[0]):
        top = 0.005
        if a[0] != b[0] and (b if a[0] == "高程" else a)[1][0][1] >= 1:
            return False  # EL. 100.00 和尺寸 100
    return any(
        (u == w or "*" in (u, w) and not {u, w} & {"m", "deg", "sta"})
        and abs(x - y)
        <= ((3e-3 if u == "i" else 1e-6) * max(x, y) if exact else min(0.5 * max(p, q), top, 0.01 * max(x, y))) + 1e-9
        for x, p, u in a[1]
        for y, q, w in b[1]
    )


class Pool:
    """一堆數字，問「有沒有這個」要很快：照值排好，只看附近的。"""

    def __init__(s, L):
        s.bars = {n[1][0] for n in L if n[0] == "鋼筋"}
        P = sorted(((v[0], i) for i, n in enumerate(L) if n[0] != "鋼筋" for v in n[1]), key=lambda q: q[0])
        s.L, s.at, s.who = L, [v for v, _ in P], [i for _, i in P]

    def find(s, n, exact=False):
        """跟 n 一樣的，第幾個。"""
        if n[0] == "鋼筋":
            return [i for i, q in enumerate(s.L) if q[0] == "鋼筋" and q[1] == n[1]] if n[1][0] in s.bars else []
        out = set()
        for v, *_ in n[1]:
            d = min(0.01 * v / 0.99, 0.5) + 1e-9
            i = bisect_left(s.at, v - d)
            while i < len(s.at) and s.at[i] <= v + d:
                out.add(s.who[i])
                i += 1
        return [i for i in sorted(out) if same(n, s.L[i], exact)]


# ---------------- 一個檔寫了什麼 ----------------
def ticks(T):
    """坐標格線、高程刻度旁邊的字：排成一直線、間隔一樣、數字跟著位置一格一格加。畫幾條格線是各人的習慣，不比。"""
    G, out = defaultdict(list), set()
    grid = [
        r
        for r in T
        if (m := re.fullmatch(r"[EN]\s*[=:]?\s*(\d{5,8})(?:\.0+)?", clean(r["text"]))) and not int(m[1]) % 5
    ]
    out |= {r["id"] for r in grid} if len(grid) > 3 else set()
    for r in T:
        m = re.fullmatch(r"(?:[ENXY]\s*[=:]?\s*|EL\.?\s*)?([+-]?\d+(?:\.\d+)?)", clean(r["text"]).replace(",", ""))
        if m and r["h"] and r["x0"] is not None:
            for k, at, go in (("直", r["x0"], r["y"]), ("直", r["x1"], r["y"]), ("橫", r["y0"], r["x"])):
                G[k, r["space"], r["layer"], round(at / r["h"])].append((go, float(m[1]), r["id"]))
    for (k, *_), L in G.items():
        L = sorted(dict((q[2], q) for q in L).values())
        if len(L) < 3:
            continue
        step = min((abs(b[1] - a[1]) for a, b in zip(L, L[1:])), default=0)
        far = min((b[0] - a[0] for a, b in zip(L, L[1:])), default=0)
        if step <= 0 or far <= 0 or k == "橫" and (min(q[1] for q in L) < 1000 or step < 1):
            continue
        rate = (L[-1][1] - L[0][1]) / (L[-1][0] - L[0][0])
        if (rate > 0 or k == "橫") and all(
            abs(q[1] - L[0][1] - rate * (q[0] - L[0][0])) < 0.05 * step and abs(q[1] / step - round(q[1] / step)) < 1e-3
            for q in L
        ):
            out |= {q[2] for q in L}
    return out


def told(job):
    """一個檔寫了什麼，拆成可以比的。nums 是每個數字；names 是「誰的什麼」：{(誰, 什麼): [第幾個數字]}；figs 是小圖。"""
    import things

    path, base = job
    R = Reader(path, quiet=True)
    D = things.read(R)
    skip = list(D["skip"])
    rows = R.rows(
        f"text is not null and vis = 1 and n > 0 and x0 is not null and kind in ('TEXT', 'MTEXT', 'ATTRIB', 'DIMENSION', 'MULTILEADER') limit {MANY}"
    )
    if len(rows) == MANY:
        skip.append(f"字太多，只看了前 {MANY:,} 個")
    if R.views:
        lost = {r["id"] for r in R.unseen([r for r in rows if r["space"] == "Model"])}
        rows = [r for r in rows if r["id"] not in lost]
    cell = {
        i: (t, *map(int, k.split(","))) for t in R.tables() for k, ids in t["cells"].items() for i in ids
    }  # 這個字在哪張表的第幾列、第幾欄
    drop = ticks([r for r in rows if r["id"] not in cell and r["kind"] in ("TEXT", "MTEXT")])
    file, out, by = rel(path, base) if base else "", [], defaultdict(list)
    word = lambda c: bool(re.search(r"[\u4e00-\u9fff]|[A-Za-z]{2}|\d[Kk]\+\d", c))
    own = defaultdict(list)
    for q in names.facts(R):
        own[q["id"]].append(q)

    def put(who, what, i):
        who, what = tight(who), tight(what)
        if i not in by[who, "" if what == who else what]:
            by[who, "" if what == who else what].append(i)

    for r in rows:
        if not re.search(r"\d", r["text"]):
            continue
        t, row, head, title, kind = r["text"], "", "", "", "標註"
        if r["id"] in cell:
            q, i, j = cell[r["id"]]
            row = next((c for c in q["rows"][i][:j] if word(c)), "")
            head = next((x[j] for x in q["rows"][:i] if j < len(x) and word(x[j])), "")
            title, kind = " ".join(q["title"].split()), "表格"
        elif r["kind"] == "DIMENSION":
            kind = "尺寸"
        elif len(t) > 60 or re.search(r"。|；.+；", t):
            kind = "說明"
        for bit in re.split(r"[\n。；]", clean(trad(t.translate(RING)))) if kind == "說明" else [t]:
            say = own.get(r["id"]) or spoken(bit)
            say = [
                q for q in say if not q["who"] or q["who"].split()[0] in clean(trad(t))
            ]  # 自己講的才算，上面那一行猜的不算
            for k, v, raw in nums(bit, "高程" in (sort_of(head), sort_of(row)), every=kind == "尺寸"):
                q = next((q for q in say if q["raw"].lstrip("+±-") in raw and (q["who"] or q["label"])), None)
                who = (row or head) if kind == "表格" else q["who"] if q else ""
                what = (head if row else "") if kind == "表格" else (q["label"] or q["sort"]) if q else ""
                n = {"k": k, "v": v, "raw": raw, "id": R.tag(r), "file": file, "in": kind, "ref": bool(r["ref"])}
                n |= {"top": "#" + str(r["handle"]), "tick": r["id"] in drop}  # 圖塊裡的字，最外面是那個圖塊
                n |= {"who": clip(" ".join(who.split()), 24), "what": clip(" ".join(what.split()), 16)}
                n |= {"text": clip(bit.strip(), 44), "title": clip(title, 24)}
                out.append(n)
                size = (
                    re.escape(raw) + r"\s*[×xX*]|[×xX*]\s*" + re.escape(raw)
                )  # 15.0×8.0：哪個是長、哪個是寬，看不出來
                if q and not n["tick"] and len(q["who"]) > 1 and kind != "表格" and not re.fullmatch(names.BARE, q["who"]) and not re.search(size, clean(bit)):  # fmt: skip
                    put(q["who"], q["label"] or q["sort"], len(out) - 1)
    at = defaultdict(list)
    for i, n in enumerate(out):
        at[n["id"]].append(i)

    digits = lambda t: [float(x) for x in re.findall(r"\d+(?:\.\d+)?", clean(t).replace(",", ""))]

    def link(who, what, tag, raw):
        for i in at.get(tag, ()):  # 數字要相等才接得上：8 不是 1.80 的一部分
            if digits(raw) == digits(out[i]["raw"]) and not out[i]["tick"]:
                put(who, what, i)

    for q in names.named(R):  # 領域包認得的：0K+020 的溝底、滯洪池的滿水位
        for h, raw in q["src"]:
            link(q["node"] or q["name"], q["name"], "#" + h.lstrip("#"), raw)
    for t in D["things"]:  # 有代號、有名字的：IP1 的 E、排放孔口的直徑
        for k, L in t["values"].items():
            for v in L if t["kind"] != "設計數字" else ():
                for h in v["src"]:
                    link(t["name"], k, h, v["raw"])
    for (who, what), L in by.items():
        for i in L if who else ():
            out[i].setdefault("name", f"{who} {what}".strip())
    pages = [w for s in R.sheets for w in (s["name"], *(s.get("title") or []))]
    more = [r["text"] for r in rows if r["kind"] != "DIMENSION" and 2 <= len(r["text"]) <= 40]
    return {
        "file": file,
        "nums": out,
        "names": [[*k, L] for k, L in by.items() if k[0]],
        "figs": [{"name": g["name"], "scale": g["scale"], "id": g["tag"], "file": file} for g in D["figs"]],
        "words": sorted({tight(x) for x in [*pages, *more]}),
        "ticks": len(drop),
        "skip": skip,
    }


def book(path):
    """一份圖：一個檔，或一整個資料夾的圖合起來。"""
    p = Path(path)
    if not p.exists():
        raise Lost(f"找不到 {p}")
    F = [p]
    if p.is_dir():  # run_draw、run_edit 做出來的資料夾裡還有原圖，只看交出來的那一個
        F = [p / n for n in ("output.dxf", "edited.dxf") if (p / n).is_file()][:1] or ours(p)
    if not F:
        raise Lost(f"{p} 裡沒有圖")
    base = p.resolve() if len(F) > 1 else ""
    B = {"path": p, "by": {rel(f, base) if base else "": Path(f) for f in F}}
    B |= {"nums": [], "names": defaultdict(list), "figs": [], "words": set(), "skip": [], "ticks": 0}
    for d in spread(told, [(str(f), str(base)) for f in F]):
        n = len(B["nums"])
        B["nums"] += d["nums"]
        for who, what, L in d["names"]:
            B["names"][who, what] += [n + i for i in L]
        B["figs"] += d["figs"]
        B["words"] |= set(d["words"])
        B["skip"] += [f"{d['file']}：{x}" if d["file"] else x for x in d["skip"]]
        B["ticks"] += d["ticks"]
    return B


# ---------------- 比內容 ----------------
CORE = r"[（(【][^）)】]*[）)】]?|S\s*=.*$|\d+\s*[:：/]\s*\d+.*$"
core = lambda t: re.sub(r"(?:示意|布置|佈置)?圖(?:說)?$", "", tight(re.sub(CORE, "", clean(trad(t))))).rstrip(
    "0123456789-~"
)
KIND = "尺寸 表格 標註 說明".split()
as_num = lambda n: (n["k"], n["v"])


def pairs(t):
    """連著寫的兩個數字，都可能是一個坐標。1,234.5 是一個數字還是兩個看不出來，兩種都算。"""
    out = []
    for s in {t, re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)}:
        v = [float(x) for x in re.findall(r"[-+]?\d+(?:\.\d+)?", s)]
        out += zip(v, v[1:])
    return out


def given(need):
    """題目給了哪些數字、寫了哪些字、哪些可能是坐標：需求資料夾裡讀得到字的檔都算。
    可能的坐標是 (一對一對的, 同一行兩個對角拼出來的框角)。真的是不是，看答案有沒有線照著畫。"""
    from ledger import pages

    L, said, lost, need = [], [], [], Path(need)
    xy, box = set(), set()
    for f in sorted(need.rglob("*")) if need.is_dir() else [need]:
        if f.suffix.lower() not in (".md", ".csv", ".txt", ".docx", ".xlsx", ".pdf") or f.name.startswith(("~", ".")):
            continue
        try:
            ends = []  # E 寫一行、N 寫下一行的
            for _, t in pages(f):
                xy |= set(q := pairs(t))
                box |= {(a[0], b[1]) for a in q[:12] for b in q[:12] if a != b}
                ends += [q[0][0], q[-1][1]] if q else re.findall(r"[-+]?\d+(?:\.\d+)?", t)
                t = t.replace(",", " , ") if f.suffix.lower() == ".csv" else t
                # 沒寫單位的，照字面或公尺
                L += [(k, v[:2] if v[0][2] == "*" else v) for k, v, _ in nums(t, every=True)]
                said.append(tight(t))
            xy |= {(float(a), float(b)) for a, b in zip(ends, ends[1:])}
        except Exception as e:  # 壞掉的、有密碼的、這台電腦讀不了的
            lost.append(f"題目 {f.name} 讀不了：{str(e)[:80]}")
    return Pool(L), " ".join(said), lost, (xy, box)


def called(n):
    """這個數字叫什麼：誰的什麼。沒有名字的，把那一句話拿出來；只有一個數字的，說它是尺寸還是標註。"""
    who = " ".join(dict.fromkeys(q for q in (n["title"], n["who"], n["what"]) if q))
    return (
        who
        or n.get("name")
        or (n["in"] if tight(n["text"]) == tight(n["raw"]) or n["in"] == "尺寸" else f"「{n['text']}」")
    )


def unlike(a, b):
    """a 裡的哪些數字，b 裡沒有。一樣的只留一個。"""
    out = []
    for n in a:
        if not any(same(n, m) for m in (*b, *out)):
            out.append(n)
    return out


def spare(a, b):
    """一個配一個，配不到的：(a 剩下的, b 剩下的)。柱 400 × 400 改成 300 × 400，要看得出少了一個 400。"""
    a, b, left = list(a), list(b), []
    for n in a:
        i = next((i for i, m in enumerate(b) if same(n, m)), None)
        left.append(n) if i is None else b.pop(i)
    return left, b


def clashes(A, B, K=None):
    """同一個東西、數字不一樣：[(名字, 答案的那個, 結果的那個)]，還有兩邊各編各的代號。K 是 kin() 的結果。"""
    out, seen = [], set()

    def put(name, n, m):
        if (m["id"], m["raw"], m["file"]) not in seen:
            seen.add((m["id"], m["raw"], m["file"]))
            out.append((name, n, m))

    of = lambda S, L: [(S["nums"][i]["k"], S["nums"][i]["v"], S["nums"][i]) for i in L if not S["nums"][i]["ref"]]
    if K:  # 編號一樣，就是同一個東西
        T = defaultdict(list), defaultdict(list)
        for S, t in zip((A, B), T):
            for i, n in enumerate(S["nums"]):
                if (n["file"], n["top"]) in K["twins"]:
                    t[n["file"], n["id"]].append(i)
        for k in T[0]:
            a, b = of(A, T[0][k]), of(B, T[1].get(k, ()))
            for n, m in zip(*spare(a, b)):
                put(called(n[2]), n[2], m[2])
    both = defaultdict(list)
    for who, what in A["names"]:
        if (who, what) in B["names"]:
            both[who].append(what)
    split = []
    for who, W in both.items():
        found = []
        for what in W:
            a, b = of(A, A["names"][who, what]), of(B, B["names"][who, what])
            x, y, one = unlike(a, b), unlike(b, a), len(unlike(a, ())) == 1
            if a and y and (one or len(x) == len(y) == 1):
                found += [((who, what), (x or a)[0][2], m[2]) for m in y[:4]]
        lots = 2 * len({f[0] for f in found}) >= max(2, len(W))
        if lots and not K and re.fullmatch(r"[a-z]{1,3}-?\d{1,3}[a-z]?", who):
            split.append(who.upper())  # W1 在兩份圖是不同的窗：代號是畫的人自己編的
            continue
        for (w, t), n, m in found:
            put(called(n) if n["who"] else f"{w} {t}".strip(), n, m)
    return out, split


def compare(A, B, need=None, rule=None, K=None):
    """A 是答案、B 是結果。回傳少了什麼、哪裡不一樣、多了什麼；數字一樣的只算一個。
    need 是 given() 的結果；K 是 kin() 的結果，同一份檔改出來的才有。"""
    rule = RULE | (rule or {})
    P, said, lost, near = need or (None, "", [], None)
    edit = bool(K and K["old"])
    lines = staked(A, B, near) if not K else (0, K["lines"])
    free = [tight(x) for x in map(str, rule["free"])]
    let = [n[:2] for x in map(str, rule["free"]) if not re.fullmatch(r"\s*#[\w.|]+\s*", x) for n in nums(x, every=True)]
    ok = lambda name, n: (
        any(f and f in tight(name) or f == tight(n["id"]) for f in free) or any(same(as_num(n), q) for q in let)
    )
    let_go = lambda q: (
        any(L and {tight(h) for h in L} <= {*free} for L in (q["a"], q["b"]))
        or any(f and f in tight(q["say"]) for f in free)
    )  # 線：寫 #編號，或那一句裡有的字（圖層名）。併成一條的，每一個都寫了才算
    differ, split = clashes(A, B, K)
    pairs = [(a, b, name) for name, a, b in differ if not ok(name, a) and not ok(name, b)]
    PA, PB = (Pool([as_num(n) for n in S["nums"] if not n["tick"]]) for S in (A, B))
    drawn = Pool(
        [as_num(n) for n in B["nums"] if n["in"] != "說明" and not n["tick"]]
    )  # 把題目整段抄進說明，不算畫出來
    # 改圖題：答案改過的數字，要在結果改過的東西裡找，不然圖上別處剛好有一樣的也會算
    hot = Pool([as_num(n) for n in B["nums"] if (n["file"], n["top"]) in K["hot"]]) if edit else None

    def lack(S, other, mine, main):
        """S 有、另一份沒有的，一樣的併成一個。回傳 (每一個不同的數字, 沒有的)。"""
        G = {}
        for i, n in enumerate(S["nums"]):
            if not n["ref"] and not n["tick"]:
                G.setdefault((n["v"][0][2], n["v"][0][0], n["v"][0][1] if n["k"] == "鋼筋" else 0), []).append(i)
        out, all_ = [], []
        for L in G.values():
            want = [i for i in L if i in K["want"]] if edit and main else []
            n = S["nums"][(want or L)[0]]
            q = {**n, "n": len(L), "all": [S["nums"][i]["id"] for i in L][:8]}
            q["given"] = bool(want) if edit else bool(P and P.find(as_num(n), True))
            q["in"] = min((S["nums"][i]["in"] for i in L), key=KIND.index)
            q["told"] = any(n["id"] == m["id"] and n["raw"] == m["raw"] for m in mine)  # 上面「不一樣」說過了
            all_.append(q)
            must_draw = main and q["given"] and q["in"] != "說明"
            if not (hot if want else drawn if must_draw else other).find(as_num(n)):
                q["noted"] = must_draw and not want and bool(other.find(as_num(n)))
                out.append(q)
        return all_, out

    every, miss = lack(A, PB, [a for a, _, _ in pairs], True)
    _, more = lack(B, PA, [b for _, b, _ in pairs], False)
    miss = [q for q in miss if not ok(f"{q['who']} {q['what']} {q['text']}", q)]
    must, gone = ([q for q in L if q["given"]] for L in (every, miss))
    FA, FB = {}, {}
    for S, F in ((A, FA), (B, FB)):
        for g in S["figs"]:
            if len(c := core(g["name"])) > 1:
                F.setdefault(c, g)
    seen = [w for w in B["words"] if not re.match("詳|見|參", w)]
    figs = {"all": [g["name"] for g in FA.values()], "miss": [], "scale": []}
    for c, g in FA.items():
        if h := FB.get(c) or next((h for k, h in FB.items() if c in k or k in c), None):
            if g["scale"] and h["scale"] and g["scale"] != h["scale"]:
                figs["scale"].append(f"{g['name']} 答案 1:{g['scale']}、結果 1:{h['scale']}")
        elif not any(c in w for w in seen) and not any(f and f in c or f == tight(g["id"]) for f in free):
            figs["miss"].append({"name": g["name"], "id": g["id"], "file": g["file"], "given": c in said})
    known = lambda n: bool(P and P.find(as_num(n), True))
    return {
        "answer": str(A["path"]),
        "result": str(B["path"]),
        "how": "改圖" if edit else "同一份檔" if K else "各畫各的",
        "need": bool(P and must),  # 題目裡沒有一個數字跟答案對得上，等於沒有題目：不能算過
        "given": [len(must) - len(gone), len(must)],
        "own": [len(every) - len(must) - (len(miss) - len(gone)), len(every) - len(must)],
        "differ": [{"name": k, "a": a, "b": b, "given": known(a)} for a, b, k in pairs],
        "lines": [q for q in lines[1] if not let_go(q)],
        "staked": lines[0],
        "looks": K["looks"] if K else [],
        "note": dict(K["note"]) if K else {},
        "miss": sorted((q for q in miss if not q["told"]), key=lambda q: (not q["given"], KIND.index(q["in"]))),
        "more": [q for q in more if not q["told"]],
        "figs": figs,
        "split": split,
        "ticks": [A["ticks"], B["ticks"]],
        "skip": [
            *lost,
            *(["題目裡沒有一個數字跟答案對得上，當作沒有題目"] if P and not must else []),
            *(f"{w}：{x}" for w, S in (("答案", A), ("結果", B)) for x in S["skip"]),
            *(K["skip"] if K else ()),
            *(
                [f"格線、刻度旁邊的字：答案 {A['ticks']} 個、結果 {B['ticks']} 個。畫幾條是各人的習慣"]
                if not K and (A["ticks"] or B["ticks"])
                else []
            ),
        ],
    }


# ---------------- 同一份檔改出來的：一個物件一個物件比 ----------------
SAY = set("TEXT MTEXT ATTRIB ATTDEF MULTILEADER LEADER TOLERANCE DIMENSION ARC_DIMENSION".split())
LOOKS = set("圖層 顏色 線型 線型比例 線寬 字型 字高 高 寬 標註樣式 對齊 行距方式 行距 填充比例 填充圖樣".split())
ZHK = {"LINE": "線", "LWPOLYLINE": "聚合線", "POLYLINE": "聚合線", "CIRCLE": "圓", "ARC": "弧", "HATCH": "填充", "INSERT": "圖塊", "VIEWPORT": "視埠"}  # fmt: skip
bare = lambda t: re.sub(r"\d+[Kk](?=\+)|[\d.,:/%+\-±~\s]|" + ANY, "", clean(trad(t or "")))
stamp = lambda t: [
    *(m[0] for m in DATE.finditer(clean(trad(t or "")))),
    *(c for c in t or "" if ord(c) in RING),
]  # 日期、①②


def odd(t):
    """看得到、但不知道是什麼的數字：圖號 C-3.1、比例 1:100。"""
    rest = []
    nums(t, every=True, rest=rest)
    return [n for d in re.findall(r"\d+(?:\.\d+)?", " ".join(rest)) for n in nums(d, every=True)]


def coded(a, b):
    """圖號、編號、比例變了（C-03 → C-02、W7 → W8、1:100 → 1:200）。一般的數字不一樣，clashes 會講，這裡不重複。"""
    x, y = spare(nums(a), nums(b))
    if x or y:
        return not (x and y)  # 少寫、多寫一個數字，clashes 配不成一對
    code = lambda t: sorted(
        re.findall(r"(?<![A-Za-z\d])[A-Z]{1,4}-?\d{1,4}[A-Z]?(?![\d.])", clean(trad(t or "")).upper())
    )
    if any(any(spare(f(a), f(b))) for f in (lambda t: nums(t, every=True), odd)):
        return True
    return code(a) != code(b) and len(code(a)) == len(code(b))


def far(D):
    """線差多遠（圖上的單位），和差最多的那一點：(距離, 答案的點, 結果的點)。
    不是位置、也不只是外觀的（邊界、比例、種類），一律算差很多。"""
    import math

    import shapely
    from facts import dots

    best = 0.0, None, None
    for k, p, q in D:
        if k in LOOKS or k.islower():  # 英文的是沒有中文名稱的細節
            continue
        P, Q = dots(p), dots(q)
        if k == "移動" or k == "半徑" and p and q:
            best = max(best, (math.hypot(*q[:2]) if k == "移動" else abs(p - q), None, None), key=lambda b: b[0])
        elif P and len(P) == len(Q):
            best = max(best, *((math.dist(a, b), a, b) for a, b in zip(P, Q)), key=lambda b: b[0])
        elif len(P) > 1 and len(Q) > 1:
            for M, N in ((P, Q), (Q, P)):
                l = shapely.LineString(N)
                best = max(best, *((l.distance(shapely.Point(a)), a, a) for a in M), key=lambda b: b[0])
        else:
            return math.inf, None, None
    return best


def kin(A, B, old=None):
    """兩份是不是同一份檔改出來的。是的話照編號比；old 是原圖，看得出漏改還是多改。各畫各的回傳 None。"""
    import dxf_diff as dd

    K = {"old": bool(old), "twins": set(), "hot": set(), "want": set(), "lines": [], "looks": [], "note": Counter(), "skip": []}  # fmt: skip
    K["told"] = {(n["file"], n["top"]) for n in A["nums"]}  # 前面比過數字的；沒有印出來、圖層關掉的字不在裡面
    akin = lambda c: not c["mixed"] and c["same"] + len(c["rewritten"]) + len(c["renumbered"]) >= 0.3 * c["before"] > 0
    was, moved = defaultdict(list), False
    for n in old["nums"] if old else ():
        was[n["file"], n["id"]].append(as_num(n))
    for f in A["by"]:
        if f not in B["by"] or old and f not in old["by"]:
            K["skip"].append(f"{f}：{'原圖' if f in B['by'] else '結果'}裡沒有這個檔，沒有照編號比")
            continue
        a, b = A["by"][f], B["by"][f]
        x = dd.compare(a, b)
        one, two = (dd.compare(old["by"][f], q) for q in (a, b)) if old else (None, None)
        if one and not akin(one):
            raise Lost(f"{a} 不是從 {old['by'][f]} 改出來的，編號對不起來。--from 給對檔了嗎？")
        if not akin(two if old else x):
            if old or len(A["by"]) == 1:
                return None
            continue
        RA, RB, RO = Reader(a, quiet=True), Reader(b, quiet=True), old and Reader(old["by"][f], quiet=True)
        x = settle(x, RA, RB)
        one, two = (settle(one, RO, RA), settle(two, RO, RB)) if old else (None, None)
        moved = moved or not one or any(one[k] for k in ("changed", "deleted", "added", "settings"))
        _kin(K, f, RA, RB, x, one, two)
        if old:
            mine = {"#" + h for h in (*one["changed"], *one["added"])}
            K["hot"] |= {(f, "#" + h) for h in (*two["changed"], *two["added"])}
            K["want"] |= {
                i
                for i, n in enumerate(A["nums"])
                if n["file"] == f and n["top"] in mine and not any(same(as_num(n), o) for o in was[f, n["id"]])
            }
    if not moved and old:
        raise Lost("答案跟原圖一模一樣，沒有東西可以比。檔案給對了嗎？")
    return K


def row(R, h):
    try:
        return dict(R.tagged(h)[0])
    except Lost:
        return None


def fine(R):
    """模型裡差多少以內，印出來看不出來（圖紙上 0.25 mm）。"""
    if z := max((v["scale"] for _, v in R.views), default=0):
        return 0.25 / z
    h = sorted(q["h"] for q in R.rows("space = 'Model' and h > 0 and kind in ('TEXT', 'MTEXT')"))
    return 0.1 * h[len(h) // 2] if h else 0.005 / R.k


def settle(c, RA, RB):
    """有的編號對得上，東西卻不是同一個：表格換了一列、匯出的程式從中間開始重編。
    同一個地方有一模一樣的東西，就是它，編號不管。回傳真的改了、刪了、加了的。"""
    P = {k: r for k in (*c["changed"], *c["deleted"]) if (r := row(RA, k))}
    Q = {k: r for k in (*c["changed"], *c["added"]) if (r := row(RB, k))}
    z, G, off, on = fine(RA), defaultdict(list), set(), set()
    what = lambda r: (r["kind"], r["space"], r["layer"].lower(), r["text"])

    def close(r, q):
        if r["x0"] is None or q["x0"] is None:
            return False
        if r["text"]:
            h = r["h"] or 10 * (z if r["space"] == "Model" else 0.25)
            return abs(r["x"] - q["x"]) < 2 * h and abs(r["y"] - q["y"]) < h
        return all(abs(r[i] - q[i]) <= (z if r["space"] == "Model" else 0.25) for i in ("x0", "y0", "x1", "y1"))

    for k, q in Q.items():
        G[what(q)].append(k)
    for k, r in P.items():
        L = [q for q in G.get(what(r), ()) if q not in on and close(r, Q[q])]
        if L and k not in L:
            off.add(k), on.add(L[0])

    def other(k):
        """編號一樣，但是字完全不同、又離得很遠：是兩個東西。"""
        r, q = P.get(k), Q.get(k)
        if not r or not q or not r["text"] or not q["text"] or r["x"] is None or q["x"] is None:
            return False
        far = abs(r["x"] - q["x"]) + abs(r["y"] - q["y"]) > 5 * (r["h"] or 0)
        return far and difflib.SequenceMatcher(None, r["text"], q["text"]).ratio() < 0.4

    split = {k for k in c["changed"] if k not in off and k not in on and other(k)}
    gone, new = (on - off) & {*c["changed"]} | split, (off - on) & {*c["changed"]} | split
    return {
        "changed": {k: v for k, v in c["changed"].items() if k not in off | on | split},
        "deleted": [k for k in c["deleted"] if k not in off] + sorted(gone),
        "added": [k for k in c["added"] if k not in on] + sorted(new),
        "settings": c["settings"],
        "where": c["where"],
    }


def _kin(K, f, RA, RB, x, one, two):
    from facts import apart, say as tell

    near = {"Model": fine(RA)}

    def put(to, how, what, a=(), b=(), n=1, at=(None, None)):
        """同一件事的合成一條：7 個物件一起往右 1 公尺，是一處，不是七處。"""
        q = next((q for q in to if (q["how"], q["say"], q["file"]) == (how, what, f)), None)
        if not q:
            to.append(q := {"how": how, "say": what, "file": f, "a": [], "b": [], "n": 0, "at": at})
        q["n"] += n
        q["a"] += [f"#{h}" for h in a]
        q["b"] += [f"#{h}" for h in b]

    zh = lambda r: f"{ZHK.get(r['kind'], '字' if r['kind'] in SAY else r['kind'])}（{r['layer']}）"
    new = [], []
    for k, D in x["changed"].items():
        if one and k in one["added"] and k in two["added"]:  # 都是新加的，剛好用到同一個編號，不是同一個東西
            new[0].append(k), new[1].append(k)
            continue
        ra, rb = row(RA, k), row(RB, k)
        if not ra or not rb:
            put(K["looks"], "", f"{x['where'][k]} 裡的 #{k}：{tell(D)[:80]}")
            continue
        inside = x["where"][k].startswith("圖塊「")
        mine = {(f, "#" + r["handle"]) for r in (RA.tagged(k) if inside else (ra,))}
        K["twins"] |= mine
        a, b = (k in one["changed"], k in two["changed"]) if one else (0, 0)
        how = "" if not one else "漏改" if a and not b else "多改" if b and not a else "改得不一樣"
        if ra["kind"] in SAY or ra["kind"] == "INSERT" and ra["text"]:
            say = apart(*(" ".join((r["text"] or "").split()) for r in (ra, rb)), 30)
            say = "字不一樣：" + "、".join(f"「{h}{p}」→「{h}{q}」" for h, p, q in say[:2])
            if not mine & K["told"] and any(spare(nums(ra["text"]), nums(rb["text"]))):
                put(K["lines"], how, say + "（沒有印在圖紙上的字）", [k], [k])
            elif coded(ra["text"], rb["text"]):
                put(K["lines"], how, say, [k], [k])
            elif any(f(ra["text"]) != f(rb["text"]) for f in (bare, stamp)):
                put(K["looks"], how, say, [k], [k])
            else:
                K["note"]["標註搬了位置、換了寫法"] += 1
        elif (z := far(D))[0] <= near.get(ra["space"], 0.25):
            K["note"]["只有圖層、顏色這類外觀不一樣，或差到印出來看不出來"] += 1
        else:
            put(K["lines"], how, f"{zh(ra)}{tell(D)[:80]}", [k], [k], at=z[1:])
    for i, (L, other) in enumerate(((x["deleted"], one), (x["added"], two))):
        for k in L:
            if one and k not in other["added"]:  # 原圖就有的
                r = row((RA, RB)[i], k)
                put(K["lines"], ("多刪", "漏刪")[i], zh(r) if r else f"#{k}", *(([k], ()) if not i else ((), [k])))
            else:
                new[i].append(k)
    P, Q = ([r for k in L if (r := row(R, k))] for L, R in zip(new, (RA, RB)))
    lone, Q = [], list(Q)
    for r in P if len(P) * len(Q) < 4e6 else ():  # 兩邊各自加的，樣子差不多的配成一對
        z = near.get(r["space"], 0.25)
        box = lambda q: all(r[c] is not None and q[c] is not None and abs(r[c] - q[c]) <= z for c in ("x0", "y0", "x1", "y1"))  # fmt: skip
        q = next((q for q in Q if q["kind"] == r["kind"] and q["space"] == r["space"] and ((q["text"] == r["text"]) if r["text"] else box(q))), None)  # fmt: skip
        Q.remove(q) if q else lone.append(r)
    kinds = [{r["kind"] for r in L} for L in (lone, Q)]
    for r in lone:
        if r["kind"] in kinds[1]:
            put(K["looks"], "加得不一樣" if one else "", f"{zh(r)}兩邊都有加，位置或樣子不一樣", [r["handle"]])
        else:
            put(K["lines"], "沒加" if one else "少了", zh(r), [r["handle"]])
    for r in Q:
        if r["kind"] in kinds[0]:
            q = next((q for q in K["looks"] if q["say"].startswith(zh(r)) and "兩邊都有加" in q["say"]), None)
            if q:
                q["b"].append("#" + r["handle"])
                continue
        put(K["looks"], "自己加" if one else "多了", zh(r), (), [r["handle"]])


# ---------------- 各畫各的：題目給了坐標的線，要畫在那裡 ----------------
NEAR = 0.02  # 公尺。差這麼多以內，算同一個位置


def chains(path):
    """一份圖的線，一條一條：[(圖層, 編號, 線段 n×4)]，公尺。圖塊裡面的也算，編號是最外面那一個。"""
    import numpy as np
    import xrefs
    from flat import flat

    d, k, out = xrefs.open_ref(Path(path)), Reader(path, quiet=True).k, []
    for l, L in flat(d, d.modelspace()).seg.items():
        for S, h in L:
            S = S[np.hypot(S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]) > 0]
            cut = np.flatnonzero(np.abs(S[1:, :2] - S[:-1, 2:]).max(1) > 1e-9 * (1 + np.abs(S[1:, :2]).max(1))) + 1
            out += [(l, h, q * k) for q in np.split(S, cut) if len(q)]
    return out


def drawn(S):
    """一份圖的每一條線：[(檔, 圖層, 編號, 線段)]。好幾個結果共用一份答案，只算一次。"""
    if "drawn" not in S:
        S["drawn"] = [(f, *c) for f, p in S["by"].items() for c in chains(p)]
    return S["drawn"]


def staked(A, B, near):
    """答案照題目的坐標畫的線，結果是不是也在那裡；圖層、編號不管。near 是 given() 的坐標。回傳 (幾條, 對不上的)。
    看的是轉折點：牆開了一個口、線拆成好幾段都沒關係，轉折點跑掉才算。"""
    import numpy as np
    import shapely
    from base_diff import rest, size
    from scipy.spatial import cKDTree

    L = drawn(A) if near and near[0] else []
    if not L:
        return 0, []
    P, X = (np.array(sorted(q), float).reshape(-1, 2) for q in near)
    P = np.vstack([P, P[:, ::-1]])  # N 寫在 E 前面的
    dot, corner = cKDTree(P), cKDTree(np.vstack([P, X]))
    given = lambda tree, V: tree.query(V)[0] < 0.006
    cut = lambda S, T: rest(S, np.zeros(len(S)), T, np.zeros(len(T)), NEAR)[0]  # S 裡 T 沒有蓋到的
    row = lambda S: shapely.linestrings(S.reshape(-1, 2, 2))
    tips = [given(corner, np.array(q)) for q in ([c[3][0, :2] for c in L], [c[3][-1, 2:] for c in L])]
    n, bad, seen, T, tree = 0, [], set(), None, None
    for i in np.flatnonzero(tips[0] & tips[1]):
        f, layer, h, S = L[i]
        V = np.vstack([S[:1, :2], S[:, 2:]])
        u, w = S[:-1, 2:] - S[:-1, :2], S[1:, 2:] - S[1:, :2]
        turn = np.abs(u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) > 1e-4 * size(S[:-1]) * size(S[1:])
        C = np.unique(np.round(V[np.r_[True, turn, True]], 3), axis=0)  # 直線中間的點不用題目給
        box = len(C) == 4 and len({*C[:, 0]}) == len({*C[:, 1]}) == 2
        if len(C) < 2 or tuple(C.ravel()) in seen or not given(corner if box else dot, C).all():
            continue
        seen.add(tuple(C.ravel()))
        n += 1
        if T is None:
            T = drawn(B)
            SB = np.concatenate([c[3] for c in T]) if T else np.zeros((0, 4))
            who = np.repeat(np.arange(len(T)), [len(c[3]) for c in T])
            tree = shapely.STRtree(row(SB))
        left = cut(S, SB)
        shut, all_ = np.allclose(V[0], V[-1]), size(S).sum()
        V = V[:-1] if shut else V
        # 一個點兩邊的線都對不上，才是這個點跑掉；線的兩頭只有一邊
        side = (np.hypot(*(V[:, None] - left.reshape(-1, 2)[None]).T) <= NEAR).sum(0)
        ends = np.array([not shut and j in (0, len(V) - 1) for j in range(len(V))])
        off = np.flatnonzero(side >= np.where(ends, 1, 2))
        if not len(off) and size(left).sum() <= 0.1 * all_:
            continue
        at = V[off[0]] if len(off) else left[np.argmax(size(left))].reshape(2, 2).mean(0)
        near_ = np.unique(who[tree.query(row(S), predicate="dwithin", distance=NEAR)[1]])
        part = {j: size(cut(S, T[j][3])).sum() for j in near_}
        j = min(part, key=part.get, default=None)  # 結果裡是哪一條畫歪了：重疊最多的那條；沒有重疊就不猜
        twin = T[j] if j is not None and part[j] < 0.9 * all_ else None
        far_ = max((shapely.distance(row(twin[3]), shapely.Point(p)).min() for p in V[off]), default=0) if twin else 0
        say = f"{len(V)} 點有 {len(off)} 點對不上" if len(off) else f"有 {size(left).sum():.1f} m 沒有畫到"
        say += f"，最遠差 {far_:.2f} m" if far_ > NEAR else "" if twin else "，結果那裡沒有線"
        to = twin[0] if twin else next(iter(B["by"]))
        bad.append({"how": "線的位置不一樣", "say": f"線（{layer}），題目給了坐標：{say}", "n": 1, "file": f, "to": to})
        bad[-1] |= {"a": [f"#{h}"], "b": [f"#{twin[2]}"] if twin else []}
        k = [Reader(q["by"][g], quiet=True).k for q, g in ((A, f), (B, to))]
        bad[-1]["at"] = tuple(tuple(float(x) / z for x in at) for z in k)
    return n, bad


# ---------------- 過不過、哪一個省 ----------------
COST = {"usd": "費用", "turns": "來回", "sec": "時間", "tokens": "token"}


def rules(answer):
    """答案旁邊 case.toml 的 [score]。回傳 (基準, 他自己寫了哪幾項)。寫錯字要講，不能當作沒寫。"""
    f = domain.case(answer)
    own = domain.read(f).get("score", {}) if f else {}
    if odd := [k for k in own if k not in RULE]:
        raise Lost(f"{f} 的 [score] 看不懂 {'、'.join(odd)}。可以寫的是 {'、'.join(RULE)}")
    for k, v in own.items():
        if not isinstance(v, list if isinstance(RULE[k], list) else (int, float)):
            raise Lost(f"{f} 的 [score] {k} 寫錯了，要像 {k} = {json.dumps(RULE[k], ensure_ascii=False)}")
    if odd := [k for k in own.get("by", ()) if k not in COST]:
        raise Lost(f"{f} 的 [score] by 看不懂 {'、'.join(map(str, odd))}。可以寫的是 {'、'.join(COST)}")
    return RULE | own, set(own)


def cost(p):
    """這一次花了多少。run_draw、run_edit 跑的會記在資料夾旁邊的 .meta.json；沒有就是沒有記，不猜。"""
    p = Path(p).resolve()
    d = p if p.is_dir() else p.parent
    for f in (d.parent / f"{d.name}.meta.json", d / "meta.json"):
        if f.is_file():
            m = json.loads(f.read_text(encoding="utf-8"))
            t = m.get("tokens")
            t = sum(v for k, v in t.items() if k in ("input_tokens", "output_tokens")) if isinstance(t, dict) else t
            return {"usd": m.get("usd"), "turns": m.get("turns"), "sec": m.get("seconds", m.get("sec")), "tokens": t}
    return {}


def judge(r, rule, own=(), chk=None):
    """[(過了沒, 說什麼)]。過了沒：True、False；None 是只給你看，不算過不過。"""
    L = []
    if r["how"] == "重畫":
        L.append((False, "不是從原圖改的：編號對不起來，沒辦法證明沒有動到別的"))
    have, all_ = r["given"]
    edit, need = r["how"] in ("改圖", "重畫"), r["need"]
    if not need and not edit:  # 沒有題目：答案寫的每個數字都算，門檻要他自己寫了才比
        have, all_ = r["own"]
    what = "答案改過的數字" if edit else "題目給的、答案有寫的數字" if need else "答案寫的數字"
    if all_ and r["how"] != "重畫":
        ok = 100 * have >= rule["must"] * all_ - 1e-9 if need or edit or "must" in own else None
        L.append((ok, f"{what} {all_} 個，結果有 {have} 個（{100 * have // all_}%）" + (f"，要 {rule['must']:g}%" if ok is not None else "")))  # fmt: skip
    elif r["how"] == "改圖":
        L.append((None, "答案沒有改到數字，只比了線"))
    n = len(r["differ"]) + len(r["lines"])
    line = f"，線、編號不一樣 {len(r['lines'])} 處" if r["how"] in ("改圖", "同一份檔") else ""
    line = f"；題目給了坐標的線 {r['staked']} 條，位置不一樣 {len(r['lines'])} 條" if r["staked"] else line
    L.append((n <= rule["differ"], f"同一個東西、數字不一樣 {len(r['differ'])} 處{line}" + (f"，最多 {rule['differ']:g} 處" if rule["differ"] or n else "")))  # fmt: skip
    if r["figs"]["all"]:
        lost = r["figs"]["miss"]
        told = [g["name"] for g in lost if g["given"]]
        say = f"小圖 {len(r['figs']['all'])} 個，結果有 {len(r['figs']['all']) - len(lost)} 個"
        L.append(
            (
                not told if need else None,
                say + (f"；題目要的少了 {'、'.join(told)}" if told else "；少的題目沒說要" if lost and need else ""),
            )
        )
    if chk:
        a, b = chk
        if isinstance(b, str):
            L.append((False, f"查錯沒有跑完：{b}"))
        else:
            base = a if isinstance(a, int) else 0
            L.append((b <= base + rule["fix"], f"查錯「要改」：結果 {b} 項、答案 {a if isinstance(a, int) else '查不了'}{' 項' if isinstance(a, int) else ''}"))  # fmt: skip
    return L


def verdict(r, L, own=()):
    """True 過、False 不過、None 沒有題目也沒有門檻，不判。"""
    if r["how"] in ("改圖", "重畫") or r["need"] or own:
        return all(ok is not False for ok, _ in L)
    return False if any(ok is False for ok, _ in L) else None


def rank(D, by):
    """先過關，再比省；沒過的，比差多少。沒有記花費的排後面。"""
    pay = lambda d: tuple(v if (v := d["cost"].get(k)) is not None else 1e18 for k in by)
    have = lambda d: -d["given"][0] / max(d["given"][1], 1) if d["given"][1] else -d["own"][0] / max(d["own"][1], 1)
    near = lambda d: (sum(ok is False for ok, _ in d["judge"]), len(d["differ"]) + len(d["lines"]), have(d))
    return sorted(D, key=lambda d: (d["pass"] is not True, *((0, 0, 0) if d["pass"] else near(d)), *pay(d)))


def money(k, v):
    return "沒有記" if v is None else f"US${v:.2f}" if k == "usd" else f"{v / 60:.0f} 分" if k == "sec" and v >= 90 else f"{v:,.0f} {'秒' if k == 'sec' else '次' if k == 'turns' else ''}".strip()  # fmt: skip


# ---------------- 在圖紙上的哪裡 ----------------
def spots(S, tags):
    """{(檔, 編號, 點): (圖名, 左, 下, 右, 上)}，圖紙上的公釐。給了點就是那一點的四周。
    沒有圖紙的檔、沒有印出來的東西，直接看模型：圖名是「第 1 塊」，哪一塊都不在的是空的，坐標是模型的。"""
    out, R = {}, {}
    for f, t, at in dict.fromkeys(tags):
        if f not in S["by"]:
            continue
        if f not in R:
            R[f] = Reader(S["by"][f], quiet=True)
        r = R[f]
        try:
            q = r.tagged(t.lstrip("#"))[0]
        except Lost:
            continue
        inside = lambda v, X, Y: v["box"][0] - 1 <= X <= v["box"][2] + 1 and v["box"][1] - 1 <= Y <= v["box"][3] + 1
        if at:
            P = [(n, *r.to_paper(v, *at)) for n, v in r.views if inside(v, *r.to_paper(v, *at))]
            P = [(q["space"], *at)] if q["space"] != "Model" else P
            if P:
                n, X, Y = P[0]
                out[f, t, at] = (n, *map(float, (X - 4, Y - 4, X + 4, Y + 4)))
                continue
        P = r.printed(q)
        if q["x0"] is None:
            continue
        if not P:
            x, y = at or (q["x"], q["y"])
            on = lambda s: s["space"] == "Model" and s["box"][0] <= x <= s["box"][2] and s["box"][1] <= y <= s["box"][3]
            n, z = next((s["name"] for s in r.sheets if on(s)), ""), 16 * fine(r)
            b = (x - z, y - z, x + z, y + z) if at else (q["x0"], q["y0"], q["x1"], q["y1"])
            out[f, t, at] = (n, *map(float, b))
            continue
        n, X, Y = P[0]
        b = [q["x0"], q["y0"], q["x1"], q["y1"]]
        if q["space"] == "Model":
            v = next(v for m, v in r.views if m == n and inside(v, X, Y))
            C = [r.to_paper(v, x, y) for x in b[::2] for y in b[1::2]]
            b = [min(c[0] for c in C), min(c[1] for c in C), max(c[0] for c in C), max(c[1] for c in C)]
            b = [max(b[0], v["box"][0]), max(b[1], v["box"][1]), min(b[2], v["box"][2]), min(b[3], v["box"][3])]
        out[f, t, at] = (n, *map(float, b))
    return out


def marked(r):
    """要指給人看的，編好號碼：[{no, kind, title, say, more, a: (檔, 編號, 點), b: …}]。文字和網頁用同一組號碼。"""
    L, have = [], {}

    def put(kind, title, a=None, b=None, say="", more=""):
        L.append({"kind": kind, "title": title, "a": a, "b": b, "say": say, "more": more})
        return L[-1]

    for d in r["differ"]:
        a, b = d["a"], d["b"]
        k = a["file"], a["id"], b["file"], b["id"]
        say, more = f"{a['raw']} → {b['raw']}", "題目給的" if d["given"] else ""
        if k in have:  # 同一個字裡好幾個數字不一樣，是同一張卡
            have[k]["say"] += "、" + say
            have[k]["more"] = have[k]["more"] or more
        else:
            have[k] = put("不一樣", d["name"], (a["file"], a["id"], None), (b["file"], b["id"], None), say, more)
    for q in r["lines"]:
        t = f"，共 {q['n']} 個" if q["n"] > 1 else ""
        F = q["file"], q.get("to", q["file"])
        a, b = ((g, q[k][0], p) if q[k] else None for g, k, p in zip(F, "ab", q["at"]))
        put(q["how"] or ("不一樣" if q["say"].startswith("字") else "線不一樣"), q["say"] + t, a, b)
    for q in r["miss"]:
        if q["given"]:
            more = "答案改過的" if r["how"] == "改圖" else "題目給的"
            say = f"{q['raw']}，結果{'只寫在說明裡' if q.get('noted') else '裡找不到'}"
            put("少了", called(q), (q["file"], q["id"], None), None, say, more)
    for g in r["figs"]["miss"]:
        put(
            "少了小圖",
            g["name"],
            (g["file"], g["id"], None),
            None,
            "",
            "題目要的" if g["given"] else "題目沒說要，看需不需要補" if r["need"] else "",
        )
    return [{"no": i, **q} for i, q in enumerate(L, 1)]


# ---------------- 說給人聽 ----------------
def talk(r, most=12, every=False):
    """一個結果的報告，一行一行。"""
    most = 10**6 if every else most
    tick = {True: "✓", False: "✗", None: "－"}
    out = [f"答案　{r['answer']}", f"結果　{r['result']}", ""]
    head = {True: "過了", False: "**不過**", None: "沒有題目，也沒有寫門檻：只列差在哪，不判過不過"}[r["pass"]]
    out += [head, *(f"  {tick[ok]} {s}" for ok, s in r["judge"])]
    if r["cost"]:
        out.append("  － " + "、".join(f"{COST[k]} {money(k, r['cost'].get(k))}" for k in ("usd", "turns", "sec")))
    if r["pass"] is False and r["marks"]:
        out.append(f'  本來就可以不一樣的，寫進 {r["case"]}：[score] 底下加 free = ["名字、數字或 #編號"]')
    at = lambda q: q and f"{q[1]}" + (f"（{q[0]}）" if q[0] else "")
    G = defaultdict(list)
    for q in r["marks"]:
        G["不一樣" if q["a"] and q["b"] or q["kind"] not in ("少了", "少了小圖") else "少了"].append(q)
    if G["不一樣"]:
        out += ["", f"不一樣 {len(G['不一樣'])} 處："]
        for q in G["不一樣"][:most]:
            how = "" if q["kind"] in ("不一樣", "線不一樣") else q["kind"] + "　"
            ids = " → ".join(dict.fromkeys(filter(None, (at(q["a"]), at(q["b"])))))
            out.append(f"  {q['no']}. {how}{q['title']}{'　' + q['say'] if q['say'] else ''}　{ids}" + (f"（{q['more']}）" if q["more"] else ""))  # fmt: skip
    if G["少了"]:
        out += ["", "答案有、結果沒有的：" if r["how"] != "改圖" else "答案改了、結果沒有的："]
        for q in G["少了"][:most]:
            out.append(f"  {q['no']}. {q['kind'] + '　' if q['kind'] != '少了' else ''}{q['title']}{'　' + q['say'] if q['say'] else ''}　{at(q['a'])}" + (f"（{q['more']}）" if q["more"] else ""))  # fmt: skip
    if (n := max(len(G["不一樣"]), len(G["少了"]))) > most:
        out.append(f"  …還有，最多的一類有 {n} 處，加 --all 看全部")
    side = []
    own = [q for q in r["miss"] if not q["given"]]
    for L, w in ((own, "答案自己寫的、結果沒有"), (r["more"], "結果多寫的")):
        if L:
            T = Counter(q["title"] or q["in"] for q in L)
            say = "、".join(f"{k} {n}" for k, n in T.most_common(6)) + ("…" if len(T) > 6 else "")
            side.append(f"{w} {len(L)} 個數字：{say}" + ("。打錯的數字會落在這裡，掃一眼" if L is r["more"] else ""))
            side += [f"  {q['raw']}　{at((q['file'], q['id']))}" + ("" if tight(q["raw"]) == tight(q["text"]) else f"「{q['text']}」") for q in (L if every else L[:most] if L is r["more"] else ())]  # fmt: skip
            side += [f"  …還有 {len(L) - most} 個"] if L is r["more"] and len(L) > most else []
    side += [f"{q['how'] + '　' if q['how'] else ''}{q['say']}" + (f"，共 {q['n']} 個" if q["n"] > 1 else "") + f"　{'、'.join([*q['a'][:3], *q['b'][:1]])}" for q in r["looks"][:most]]  # fmt: skip
    side += [f"{k} {n} 個" for k, n in r["note"].items()]
    side += [f"比例不同：{x}" for x in r["figs"]["scale"]]
    side += [f"{'、'.join(r['split'])} 兩邊各編各的代號，不是同一個東西，沒有比"] if r["split"] else []
    if side:
        out += ["", "也不一樣，但不算錯：", *(f"  {x}" if x.startswith("  ") else f"  - {x}" for x in side)]
    some = (
        f"只比了題目給了坐標的 {r['staked']} 條，其他的"
        if r["staked"]
        else "兩份圖不是同一份檔改出來的，只比得出寫的字，"
    )
    skip = [] if r["how"] in ("改圖", "同一份檔") else [f"線畫在哪裡、長什麼樣：{some}**線要自己看**"]
    skip += r["skip"] + ([] if r["checked"] else ["沒有跑查錯"])
    out += ["", "沒有比的：", *(f"  - {x}" for x in skip[: most if every else 8])] if skip else []
    out += [f"  - …還有 {len(skip) - 8} 件，加 --all 看全部"] if len(skip) > 8 and not every else []
    if r.get("page"):
        out += ["", f"圖對圖的頁面（裡面有答案）：{r['page']}"]
    return out


def board(D, by):
    """好幾次的結果排成一張表。"""
    W = [("名次", *("結果 過不過 不一樣 該有的數字 少的小圖 要改".split()), *(COST[k] for k in by))]
    for i, d in enumerate(D, 1):
        a, b = d["given"] if d["given"][1] else d["own"]
        W.append((str(i), d["name"], {True: "過", False: "不過", None: "－"}[d["pass"]], str(len(d["differ"]) + len(d["lines"])), f"{a}/{b}", str(len(d["figs"]["miss"])), "沒查" if not d["checked"] else str(d["check"][1])[:12], *(money(k, d["cost"].get(k)) for k in by)))  # fmt: skip
    wide = lambda s: sum(2 if ord(c) > 0x2E7F else 1 for c in s)
    size = [max(wide(r[i]) for r in W) for i in range(len(W[0]))]
    return ["  ".join(c + " " * (n - wide(c)) for c, n in zip(r, size)).rstrip() for r in W]


# ---------------- 圖對圖的頁面 ----------------
CSS = """*{box-sizing:border-box}body{margin:0;font:16px/1.6 "Microsoft JhengHei","PingFang TC",sans-serif;color:#1c2430;background:#f4f5f7}
main{max-width:1180px;margin:auto;padding:20px 16px 60px}h1{font-size:24px;margin:0 0 4px}h2{font-size:19px;margin:32px 0 10px}
p,ul{margin:6px 0}.sub{color:#5a6573;font-size:14px;overflow-wrap:anywhere}.big{font-size:20px;font-weight:700}.no{color:#b42318}.yes{color:#1a7f37}
table{border-collapse:collapse;background:#fff;width:100%}td{border:1px solid #d9dde3;padding:6px 10px;vertical-align:top}td:first-child{width:3em;text-align:center;font-weight:700}
.one{background:#fff;border:1px solid #d9dde3;border-radius:8px;padding:12px;margin:12px 0}.one h3{font-size:17px;margin:0 0 8px;overflow-wrap:anywhere}
.tag{display:inline-block;background:#b42318;color:#fff;border-radius:4px;padding:0 7px;margin-right:6px;font-size:14px}.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}
.cap{font-size:14px;color:#5a6573;margin-bottom:4px}.cut{display:block;position:relative;height:250px;overflow:hidden;border:1px solid #c5ccd6;background-color:#fff;background-repeat:no-repeat}
.none{display:grid;place-items:center;height:250px;border:1px dashed #c5ccd6;color:#5a6573;background:#fafbfc}.ring{position:absolute;border:2px solid #e00000;border-radius:3px}
.sheet{position:relative;border:1px solid #c5ccd6;background-size:100% 100%;background-color:#fff;margin-bottom:14px}.pin{position:absolute;transform:translate(-50%,-50%);min-width:22px;height:22px;line-height:22px;padding:0 5px;border-radius:11px;background:#e00000;color:#fff;font-size:13px;text-align:center;text-decoration:none}
.pin:target,.one:target{outline:4px solid #ffb300}details{margin:10px 0}summary{cursor:pointer}@media print{.one{break-inside:avoid}}"""
EDGE = 34  # look() 的圖，左邊和下面留這麼寬寫坐標


def shot(job):
    """一張圖紙，或模型的一塊，畫成圖片：(PNG, 寬, 高, 畫了哪個範圍)。"""
    import tempfile

    from read import look

    path, sheet = job
    R = Reader(path, quiet=True)
    s = next((s for s in R.sheets if s["name"] == sheet), None)
    b = s["box"] if s else R.m["extent"]
    mm = (b[2] - b[0]) / (s.get("mm") or 1 if s and s["space"] != "Model" else 4 * fine(R))  # 印出來大概多寬
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        q = look(R, sheet or None, px=int(min(3600, max(1500, 5.2 * mm))), out=Path(d) / "x.png")
        return Path(q["png"]).read_bytes(), *q["size"], q["box"]


def page(r, A, B, out):
    """左邊答案、右邊結果，差的地方一處一處對著看。一個檔，圖片包在裡面，不用連網。"""
    import base64
    from html import escape as e

    X = [spots(S, [q[k] for q in r["marks"] if q[k]]) for S, k in ((A, "a"), (B, "b"))]
    need = [list(dict.fromkeys((f, v[0]) for (f, *_), v in x.items()))[:16] for x in X]
    for S, L in zip((A, B), need):  # 這一邊沒有要指的地方，也放第一張，才有得對
        if not L:
            f, p = next(iter(S["by"].items()))
            L += [(f, s["name"]) for s in Reader(p, quiet=True).sheets][:3]
    jobs = [(i, f, n) for i, L in enumerate(need) for f, n in L]
    pic = dict(zip(jobs, spread(shot, [(str((A, B)[i]["by"][f]), n) for i, f, n in jobs])))
    cls = {k: f"s{i}" for i, k in enumerate(pic)}
    css = "".join(f".{cls[k]}{{background-image:url(data:image/png;base64,{base64.b64encode(v[0]).decode()})}}\n" for k, v in pic.items())  # fmt: skip

    def place(i, q):
        """這一處在那張圖片上的像素框。"""
        v = q and X[i].get(q)
        k = v and (i, q[0], v[0])
        if not v or k not in pic:
            return None
        _, w, h, b = pic[k]
        z = (w - EDGE) / (b[2] - b[0])
        return k, w, h, EDGE + (v[1] - b[0]) * z, h - EDGE - (v[4] - b[1]) * z, EDGE + (v[3] - b[0]) * z, h - EDGE - (v[2] - b[1]) * z  # fmt: skip

    def cut(i, q, no):
        side = ("答案", "結果")[i]
        if not q[("a", "b")[i]]:
            return f'<div><div class="cap">{side}</div><div class="none">{side}沒有</div></div>'
        t = q[("a", "b")[i]]
        g = place(i, t)
        name = f"{side}　{t[1]}" + (f"（{t[0]}）" if t[0] else "")
        if not g:
            why = "圖太多，這一張沒有放進來" if X[i].get(t) else "這個東西沒有位置，切不出來"
            return f'<div><div class="cap">{e(name)}</div><div class="none">{why}</div></div>'
        k, w, h, x0, y0, x1, y1 = g
        W, H = 540, 250
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        ox, oy = min(max(cx - W / 2, 0), w - W), min(max(cy - H / 2, 0), h - H)
        ring = f"left:{max(x0 - ox - 5, 0):.0f}px;top:{max(y0 - oy - 5, 0):.0f}px;width:{min(x1 - x0 + 10, W):.0f}px;height:{min(y1 - y0 + 10, H):.0f}px"  # fmt: skip
        return f'<div><div class="cap">{e(name)}　{e(k[2] or "模型")}</div><a class="cut {cls[k]}" href="#p{i}-{no}" style="background-position:-{ox:.0f}px -{oy:.0f}px"><span class="ring" style="{ring}"></span></a></div>'  # fmt: skip

    sign = {True: '<td class="yes">✓</td>', False: '<td class="no">✗</td>', None: "<td>－</td>"}
    head = {True: '<p class="big yes">過了</p>', False: '<p class="big no">不過</p>', None: '<p class="big">只列差在哪，不判過不過</p>'}  # fmt: skip
    H = [
        f'<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>答案和結果差在哪</title><style>{CSS}\n{css}</style><main>',
        f'<h1>答案和結果差在哪</h1><p class="sub">答案　{e(r["answer"])}<br>結果　{e(r["result"])}</p>{head[r["pass"]]}',
        "<table>" + "".join(f"<tr>{sign[ok]}<td>{e(t)}</td></tr>" for ok, t in r["judge"]) + "</table>",
        '<p class="sub">跟答案不一樣，不等於錯。同一題可以有好幾種對的畫法。</p>',
    ]
    H.append(f"<h2>要看的 {len(r['marks'])} 處</h2>" if r["marks"] else "<h2>沒有找到不一樣的地方</h2>")
    for q in r["marks"][:60]:
        t = f"{q['title']}{'　' + q['say'] if q['say'] else ''}" + (f"（{q['more']}）" if q["more"] else "")
        H.append(f'<div class="one" id="q{q["no"]}"><h3><span class="tag">{q["no"]}　{e(q["kind"])}</span>{e(t)}</h3><div class="two">{cut(0, q, q["no"])}{cut(1, q, q["no"])}</div></div>')  # fmt: skip
    if len(r["marks"]) > 60:
        H.append(f"<p>還有 {len(r['marks']) - 60} 處沒有放進來，文字報告加 --all 看全部。</p>")
    text = talk({**r, "page": None}, every=True)
    cut_at = next((i for i, t in enumerate(text) if t.startswith(("也不一樣", "沒有比的"))), len(text))
    if text[cut_at:]:
        H.append(f'<h2>不算錯的、沒有比的</h2><details><summary>打開來看</summary><p class="sub" style="white-space:pre-wrap">{e(chr(10).join(text[cut_at:]).replace("**", ""))}</p></details>')  # fmt: skip
    H.append('<h2>整張圖</h2><div class="two">')
    for i, side in enumerate(("答案", "結果")):
        H.append(f'<div><div class="cap">{side}</div>')
        for k, (_, w, h, _) in pic.items():
            if k[0] != i:
                continue
            H.append(f'<div class="cap">{e(k[2] or "模型")}{"　" + e(k[1]) if k[1] else ""}</div><div class="sheet {cls[k]}" style="aspect-ratio:{w}/{h}">')  # fmt: skip
            for q in r["marks"][:60]:
                if (g := place(i, q[("a", "b")[i]])) and g[0] == k:
                    x, y = 100 * (g[3] + g[5]) / 2 / w, 100 * (g[4] + g[6]) / 2 / h
                    H.append(f'<a class="pin" id="p{i}-{q["no"]}" href="#q{q["no"]}" style="left:{x:.2f}%;top:{y:.2f}%">{q["no"]}</a>')  # fmt: skip
            H.append("</div>")
        H.append("</div>")
    H.append("</div></main></html>")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text("\n".join(H), encoding="utf-8")
    return str(Path(out).resolve())


# ---------------- 指令 ----------------
def score(answer, results, old=None, need=None, check=True, say=lambda t: None):
    """一份答案、好幾個結果。回傳 (排好的結果, 基準, 答案, {結果: 那一份})。"""
    rule, own = rules(answer)
    say("讀圖…")
    A, O = book(answer), book(old) if old else None
    near = need or domain.needs(answer) or domain.needs(results[0])
    if near and not Path(near).exists():
        raise Lost(f"找不到題目 {near}")
    N = given(near) if near and not old else None
    S = [book(p) for p in results]
    many = {}
    if check:
        import verify

        say("查錯…")
        F = [str(f) for q in (A, *S) for f in q["by"].values()]
        many = dict(zip(F, verify.runs(F)))

    def fixes(q):
        L = [many[str(f)] for f in q["by"].values()]
        bad = next((x for x in L if isinstance(x, Exception)), None)
        return str(bad)[:80] if bad else sum(len(x["fix"]) for x in L)

    out = []
    for p, B in zip(results, S):
        try:
            K = kin(A, B, O)
        except Lost:
            raise
        except Exception as e:  # 編號比不了的檔，還是可以比內容
            K = None
            B["skip"].append(f"照編號比不了：{str(e)[:80]}")
        r = compare(A, B, N, rule, K)
        if O and not K:
            r["how"] = "重畫"
        r["check"] = [fixes(A), fixes(B)] if check else None
        r["checked"] = check
        r["cost"] = cost(p)
        r["case"] = str(domain.case(answer) or (Path(answer) if Path(answer).is_dir() else Path(answer).parent) / "case.toml")  # fmt: skip
        r["judge"] = judge(r, rule, own, r["check"])
        r["pass"] = verdict(r, r["judge"], own)
        r["marks"] = marked(r)
        d = Path(p)
        r["name"] = d.name if d.is_dir() or d.stem not in ("output", "edited") else d.resolve().parent.name
        r["_"] = B
        out.append(r)
    return rank(out, rule["by"]), rule, A


def main(argv):
    a = argparse.ArgumentParser(
        prog="cad.py score", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("answer", metavar="答案", help="DXF、DWG，或一個資料夾")
    a.add_argument("result", nargs="+", metavar="結果", help="要比的，可以給好幾個；檔或資料夾")
    a.add_argument("--from", dest="old", metavar="原圖", help="改圖題：改之前的圖")
    a.add_argument("--need", metavar="題目", help="題目的檔或資料夾。不給就找旁邊叫 需求、input 的")
    a.add_argument("--out", help="頁面存到哪裡。好幾個結果就給資料夾")
    a.add_argument("--no-page", dest="page", action="store_false", help="不做頁面")
    a.add_argument("--no-check", dest="check", action="store_false", help="不跑查錯，比較快")
    a.add_argument("--all", action="store_true", help="全部列出來")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a = a.parse_args(argv)
    say = (lambda t: print(t, file=sys.stderr, flush=True)) if sys.stderr.isatty() else (lambda t: None)
    D, rule, A = score(a.answer, a.result, a.old, a.need, a.check, say)
    one = len(D) == 1
    if a.page:
        say("做頁面…")
        for d in D:
            f = next(iter(d["_"]["by"].values()))
            near = Path(d["result"]) / "比答案.html" if len(d["_"]["by"]) > 1 else f.with_name(f"{f.stem}_比答案.html")
            to = near if not a.out else Path(a.out) if one else Path(a.out) / f"{d['name']}_比答案.html"
            d["page"] = page(d, A, d["_"], to)
    for d in D:
        d.pop("_")
    if a.json:
        print(json.dumps(D[0] if one else D, ensure_ascii=False, default=str))
    elif one:
        print("\n".join(talk(D[0], every=a.all)))
    else:
        print(f"答案　{a.answer}\n" + "\n".join(board(D, rule["by"])))
        print(f"\n先過關，再比省（{'、'.join(COST[k] for k in rule['by'])}）。第 1 名：\n")
        print("\n".join(talk(D[0], every=a.all)[1:]))
        print("\n其他的頁面：\n" + "\n".join(f"  {d['name']}　{d['page']}" for d in D[1:]) if a.page else "")
    best = D[0]
    return 0 if best["pass"] or best["pass"] is None and not best["marks"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
