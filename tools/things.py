"""圖說：圖上有哪些東西，一個東西一行。叫什麼、是哪一種、在哪、每個數字多少、寫在哪幾處、接著誰。

    python cad.py things 圖                     有哪些東西、哪些小圖、幾種圖塊、幾張表，一頁看完
    python cad.py things 圖 陰井                這一種全部列成一張表
    python cad.py things 圖 B2                  一個東西：每個數字、寫在哪幾處、接著誰
    python cad.py things 資料夾 B2              平面圖、縱斷面分在不同檔的，合起來看，兩張圖寫得不一樣會講
    python cad.py things 圖 --out 圖說.geojsonl  存成檔，一行一個東西。QGIS 拖進去就看得到，別的程式也讀得到
    python cad.py blocks 圖                     圖塊清單：幾個、在哪個圖層、哪幾張、有什麼屬性。--look 拼成一張圖來認
    python cad.py blocks 圖 TAG-DOOR            這一種的每一個：編號、位置、角度、比例、屬性、旁邊的字
    python cad.py blocks 圖 "A$C2F3" --is 馬桶    看過、知道是什麼了就記下來，以後 find 馬桶 就找得到

全部是程式從圖上讀的：引線、代號、圖塊屬性、表格、縱斷面。不用先準備東西，也不會寫回圖檔裡，圖改了就重讀，所以不會跟圖對不起來。
程式叫錯了、漏了的，寫在 case.toml：[block] 是圖塊叫什麼，[thing] 是東西是哪一種（B2 = "陰井"）。"""

import argparse, hashlib, json, math, os, re, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain, names
from han import trad
from index import CACHE, norm, tight
from names import clean, sort_of, spoken, val
from read import Lost, Reader, clip, f, files, ln, pt, short
from records import rel, spread, swap_in, wording

HAN = r"[\u3400-\u9fff]"
CODE = r"(?<![A-Za-z0-9.\-])[A-Z]{1,4}[-.]?\d{1,4}(?:-\d{1,3})?[A-Za-z]?(?![\d.A-Za-z\-])"  # B2、MH-1、W1-2、IP1、A1a
SEE = r"詳(?!圖|細)|見|看|參考|參照|比照|如圖|依照|圖號"  # 後面的代號是叫人去看別的地方
WORDS = rf"{HAN}{{2}}|[\u3040-\u30ff\uac00-\ud7af]{{2}}|[A-Za-z\u0370-\u052f]{{3}}"  # 看得出是名字的字：中日韓兩個字，英文、俄文三個字母
SPEC = r"(?<![A-Za-z])D\s?\d{1,3}\s*@\s*\d+(?:\s*(?:cm|mm|公分))?|#\d+\s*@\s*\d+(?:\s*(?:cm|mm|公分))?"  # 鋼筋：D13@200
STUFF = r"混凝土|砂漿|鋼|筋|級配|水泥|瀝青|螺栓|焊|不[鏽銹锈]|塑膠|管材|PVC|HDPE|RCP|DIP"  # 材料和規格，不是東西的代號
FIGURE = r"(?:圖|大樣|剖面|斷面|立面|平面|放大|DETAIL|SECTION|PLAN|ELEVATION)"
BIG = 30e6  # 比這大的檔，縱斷面和坐標表不逐個對
KEEP = 2  # 讀法改了就加一，舊的快取不用


# ---------------- 一段字在叫誰 ----------------
def owns(text):
    """這段字的第一行是在叫哪幾個東西：「陰井 A0、B0(起點)」→ [("A0", "陰井"), ("B0", "陰井")]。
    「詳 D-03」「D13@200」「C20混凝土」「B1～B3」「往陰井 A1」都不是。"""
    L = [q.strip() for q in clean(trad(text or "")).split("\n") if q.strip()]
    if not L:
        return []
    t = re.sub(r"[（(【\[][^）)】\]]*[）)】\]]?", " ", L[0])
    t = re.sub(names.STA, " ", t).strip()
    if re.search(SEE, t) or re.search(r"[~～。；]|^[往接至由自]", t):
        return []
    out = []
    for p in re.split(r"\s*[、,，/&]\s*|(?<=\d)\s*[和與及]\s*(?=[A-Z])", t):
        m = re.match(rf"({HAN}{{0,12}})\s*({CODE})(?!\s*@)\s*({HAN}{{0,8}})(.*)$", p)
        if not m or m[4] and not re.match(r"[\s:：=]", m[4]):
            return out if out and not m else []
        w = m[1] or m[3]
        if (
            re.search(STUFF, w)
            or re.fullmatch(r"D\d{2,3}", m[2])
            and re.search("孔|管|徑", w)
            or re.search(FIGURE, m[1] + m[3])
        ):
            return []
        out.append((m[2], "" if re.fullmatch(names.BARE, w) else w, not m[4]))
    word = next((w for _, w, _ in out if w), "")
    if not word and len(L) > 1 and re.fullmatch(rf"{HAN}{{2,10}}", L[1]) and not re.fullmatch(names.BARE, L[1]):
        word = L[1]  # 第一行是代號，第二行說是什麼
    return [(c, w or word, whole) for c, w, whole in out]


def called(text):
    """沒有代號的，叫什麼名字：「放流管 φ300 i=1%」→ 放流管、「牆外側主筋 D13@200」→ 牆外側主筋。只有數字和規格的沒有名字。"""
    t = clean(trad(text or "")).split("\n")[0].strip()
    t = re.sub(r"[（(][^）)]*[）)]?", " ", re.sub(SPEC, " ", t)).strip(" ※*•·-")
    if len(t) > 40 or re.search(r"[。；;，、,?？]", t) or not re.search(WORDS, t):
        return ""
    t = re.sub(rf"^D\d{{2,3}}\s+(?={HAN})", "", t)  # D75 洩水孔：前面是孔徑
    w = re.split(r"\s*[φØ⌀]?\s*(?:[EIGF]\.?\s?L\.?\s*)?[=:：@]?\s*[-+±]?\d", t)[0].strip(" :：、,，-")
    w = re.sub(rf"(?<=.)\s*(?:(?<=\s)(?:{names.BARE})|(?<![A-Za-z])[A-Za-z])\s*$", "", w).strip()
    if not re.search(WORDS, w):
        w = t if len(t) <= 18 else ""  # 210Kg/cm2混凝土：數字在前面，整句就是名字
    return "" if len(w) > 24 or re.fullmatch(names.BARE, w) else " ".join(w.split())


base = lambda w: re.sub(r"^(?:既有|既設|現有|現況|原有|新設|新建|擬建|計畫|設計|本案|排水)+(?=.{2})", "", w)


# ---------------- 收集 ----------------
class Things:
    """一張圖的圖說。s.L 是東西，一個一個字典；s.figs 是小圖。"""

    def __init__(s, R):
        s.R, s.L, s.skip = R, [], []
        s.T = R.rows(
            "text is not null and vis = 1 and ref is null and n > 0 and kind in ('TEXT', 'MTEXT', 'ATTRIB', 'MULTILEADER') limit 30000"
        )
        s.by = {r["id"]: r for r in s.T}
        s.tables = R.tables()
        s.at = {
            h: (n, *map(int, k.split(","))) for n, t in enumerate(s.tables) for k, v in t["cells"].items() for h in v
        }
        s.figs = figures(R, s.T, s.at, s.tables)
        s.small = {}
        code = lambda t: re.findall(CODE, clean(trad(t)))
        s.page = {c for q in R.sheets if q["space"] != "Model" for c in code(q["name"])} | {
            t for q in R.sheets for t in map(clean, q.get("title") or []) if re.fullmatch(CODE, t)
        }
        s.pages = {
            re.sub(r"[A-Z]+", "A", re.sub(r"\d", "0", c)) for c in s.page if "-" in c
        }  # 圖號長 A-00 這樣的話，D-04 也是圖號
        s.frames = s._frames()
        s.coded()
        s.named()

    # ---- 在哪 ----
    def _frames(s):
        """圖框：外框佔掉一張圖一大半的圖塊，它的屬性是圖號、日期，不是東西。"""
        R = s.R
        box = {q["name"]: q["box"] for q in R.sheets if q["space"] != "Model"}
        big = [q["box"] for q in R.sheets if q["space"] == "Model"]
        area = lambda b: max(b[2] - b[0], 0) * max(b[3] - b[1], 0)
        out = set()
        for r in R.rows("kind = 'INSERT' and x0 is not null and ref is null and parent is null"):
            a = area((r["x0"], r["y0"], r["x1"], r["y1"]))
            for b in [box[r["space"]]] if r["space"] in box else big:
                if a > 0.4 * area(b) and r["x0"] < b[2] and r["x1"] > b[0]:
                    out.add(r["id"])
        return out

    def symbols(s, sp):
        """畫得小小的符號：圖塊、圓、小框。文字旁邊有的話，那行字講的就是它。"""
        if sp not in s.small:
            L = s.R.rows(
                "space = ? and vis = 1 and ref is null and x0 is not null and (kind in ('INSERT', 'CIRCLE') or closed = 1 and kind in ('LWPOLYLINE', 'POLYLINE'))",
                sp,
            )
            s.small[sp] = L, np.array([(r["x0"], r["y0"], r["x1"], r["y1"]) for r in L], float).reshape(-1, 4)
        return s.small[sp]

    def below(s, r):
        """「陰井 B2」一行、「溝底 22.72」下一行，分成好幾個單行文字寫的：代號下面那幾行。"""
        if "_below" not in s.__dict__:
            s._below = defaultdict(list)
            for i, j in names.piles(s.R).items():
                if i in s.by and i not in s.at:
                    s._below[j["id"]].append(s.by[i])
        return s._below.get(r["id"], [])

    def anchor(s, r):
        """這行字講的東西在哪：引線指著的、屬性掛著的圖塊、旁邊的小符號；都沒有才用字自己的位置。
        回傳 (x, y, 那個物件或 None, 多確定 0～3)。"""
        R = s.R
        mid = ((r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2)
        if r["kind"] == "ATTRIB" and r["parent"]:
            p = R.get(r["parent"])
            return p["x"], p["y"], p, 3
        if R.led(r):
            T = R.tip(r)
            x = json.loads(r["extra"]) if isinstance(r["extra"], str) else r["extra"] or {}
            P = x.get("箭頭") or [(l["x"], l["y"]) for l in R.leads()[0].get(r["id"], [])]
            size = lambda c: max(c["x1"] - c["x0"], c["y1"] - c["y0"]) * R.k
            if small := [
                c for c in T if c["x0"] is not None and (c["closed"] or c["kind"] == "INSERT") and size(c) <= 4
            ]:
                c = min(small, key=size)
                return (c["x0"] + c["x1"]) / 2, (c["y0"] + c["y1"]) / 2, c, 3
            if P:
                return P[0][0], P[0][1], T[0] if T else None, 3 if T else 2
        L, B = s.symbols(r["space"])
        h = r["h"] or 1
        if len(L):
            x0, y0, x1, y1 = (
                f(q[k] for q in [r, *s.below(r)]) for f, k in ((min, "x0"), (min, "y0"), (max, "x1"), (max, "y1"))
            )
            d = np.hypot(
                np.maximum(0, np.maximum(B[:, 0] - x1, x0 - B[:, 2])),
                np.maximum(0, np.maximum(B[:, 1] - y1, y0 - B[:, 3])),
            )
            near = (d < 2 * h) & (np.maximum(B[:, 2] - B[:, 0], B[:, 3] - B[:, 1]) < 9 * h)
            if near.any():
                i = min(
                    np.flatnonzero(near),
                    key=lambda i: (
                        round(d[i] / h, 1),
                        math.dist(mid, ((B[i, 0] + B[i, 2]) / 2, (B[i, 1] + B[i, 3]) / 2)),
                    ),
                )
                return (B[i, 0] + B[i, 2]) / 2, (B[i, 1] + B[i, 3]) / 2, L[i], 2
        return *mid, None, 1

    def spot(s, r, x, y):
        """印在哪一張、是不是平面圖：(圖名, 分數)。平面圖上的位置才是真的位置，縱斷面、詳圖上的不是。"""
        R = s.R
        q = {**r, "x": x, "y": y, "n": 0}
        P = [n for n, *_ in R.printed(q)] if R.views or r["space"] != "Model" else []
        b = None if P else R.block(x, y) if r["space"] == "Model" else None
        fig = s.fig(q)
        name = lambda n: next((" ".join([q["name"], *(q.get("title") or [])]) for q in R.sheets if q["name"] == n), n)
        L = [(n, name(n)) for n in P] or ([(b["name"], name(b["name"]))] if b else [("", "")])
        rate = lambda t: (
            2 * bool(re.search("平面|配置|總圖|位置圖|PLAN", t, re.I))
            - 2 * bool(re.search("剖面|斷面|詳圖|大樣|立面|配筋|SECTION|DETAIL|ELEV|PROFILE", t, re.I))
        )
        n, t = max(L, key=lambda q: rate(q[1]))
        return n, rate(t) + (rate(fig["name"]) if fig else 0) - 4 * bool(r["space"] == "Model" and R.warp(x, y))

    def fig(s, q):
        """落在哪一個小圖裡。模型裡的東西也看它印在圖紙的哪一塊。"""
        P = [(q["space"], q["x"], q["y"])] + (s.R.printed(q) if q["space"] == "Model" and s.R.views else [])
        H = [
            g
            for sp, x, y in P
            for g in s.figs
            if g["space"] == sp and g["box"][0] <= x <= g["box"][2] and g["box"][1] <= y <= g["box"][3]
        ]
        return min(H, key=lambda g: (g["box"][2] - g["box"][0]) * (g["box"][3] - g["box"][1])) if H else None

    # ---- 有代號的 ----
    def coded(s):
        """B2、W1、MH-1：同一個代號寫在好幾處，合成一個東西。"""
        R, own, plain = s.R, defaultdict(list), Counter()
        axes = defaultdict(list)
        for b in R._bub:
            for v, t in b["ticks"]:
                axes[clean(t)].append((v, b["at"]) if b["dir"] == "V" else (b["at"], v))
        gone = Counter()  # 軸號本身。門窗表上排成一列的門 D1、D2 也像軸號，平面圖上另外有標的就不是
        for r in s.T:
            up = r
            while up["parent"] and up["kind"] == "ATTRIB":
                up = R.get(up["parent"])
            if up["id"] in s.frames or len(r["text"]) > 200:
                continue
            for c, w, whole in owns(r["text"]):
                if c in s.page or re.match("TWD|WGS|EPSG", c):
                    continue
                if not w and re.sub(r"[A-Z]+", "A", re.sub(r"\d", "0", c)) in s.pages:
                    continue
                if c in axes:
                    at = (up["x"], up["y"]) if up is not r else ((r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2)
                    if min(math.dist(at, p) for p in axes[c]) < 4 * (r["h"] or 1):
                        gone[c] += 1
                        continue
                own[c].append((r, w, whole))
                plain[c] += (r["kind"] == "ATTRIB" or whole and not w) + 2 * bool(w and s.known(w))
        for q in s.facts():
            if re.fullmatch(CODE, q["node"]) and q["node"] not in own:
                own[q["node"]] = []
        table = defaultdict(list)
        for h, (n, i, j) in s.at.items():
            if h in s.by and len(s.by[h]["text"]) <= 24:
                [table[c].append((n, i, j, h)) for c, _, whole in owns(s.by[h]["text"]) if whole]
        for c, L in own.items():
            if gone[c] > sum(r["id"] not in s.at for r, *_ in L):
                continue
            if L and not plain[c] and not any(R.led(r) and w for r, w, _ in L):
                continue  # 從來沒有單獨寫過：U30 溝、S304 不鏽鋼管，是規格
            s.L.append(s.build(c, L, table.get(c, [])))

    def known(s, w):
        """領域包認得這種東西：陰井、人孔、窗。"""
        if "_words" not in s.__dict__:
            s._words = {norm(x) for g in s.R.D.groups for x in g}
        n = norm(base(w))
        return n in s._words or any(len(x) > 1 and n.endswith(x) for x in s._words)

    def word(s, name):
        """圖塊名字裡看得出是什麼：TAG-DOOR → 門。說法照領域包的 words。"""
        t = norm(s.R.D.blocks.get(name) or name)
        if "_every" not in s.__dict__:  # 哪一種圖都可能有門窗、樹、陰井的圖塊：每一包的說法都拿來認
            s._every = s.R.D.groups + [g for f in domain.available().values() for g in domain.read(f).get("words", [])]
        for g in s._every:
            for w in map(norm, g):
                if len(w) > (2 if w.isascii() else 0) and re.search(
                    rf"(?<![a-z]){re.escape(w[:4] if w == 'window' else w)}", t
                ):
                    return next((x for x in g if re.search(HAN, x)), g[0])

    def facts(s):
        """領域包和表格認得的「誰的什麼」：names.named()。大檔不逐個對。"""
        if "_facts" not in s.__dict__:
            big = Path(s.R.I.path).stat().st_size > BIG
            if big:
                s.skip.append("檔案太大，縱斷面和坐標表的高程沒有逐個對")
            s._facts = [] if big else names.named(s.R)
        return s._facts

    def build(s, c, L, cells):
        R = s.R
        spots, kinds = [], Counter()
        for r, w, whole in L:
            if r["id"] in s.at:
                continue
            x, y, obj, sure = s.anchor(r)
            sheet, score = s.spot(r, x, y)
            spots.append({"r": r, "x": x, "y": y, "obj": obj, "sure": sure, "sheet": sheet, "score": score})
        for r, w, _ in L:
            if w:
                kinds[base(w)] += 3
            up = R.get(r["parent"]) if r["kind"] == "ATTRIB" and r["parent"] else None
            if up:
                g = R.layers().get(up["layer"], {}).get("is")
                kinds[g] += g not in (None, "不知道", "文字", "尺寸", "圖框、圖簽", "軸線", "立面、剖面、詳圖")
                kinds[s.word(R.real(up["name"]))] += 2
        fields = Fields()
        mine = {r["id"] for r, *_ in L}
        F = [q for q in s.facts() if q["node"] == c]
        label = defaultdict(Counter)  # 「底高」「地面高」是程式的叫法，圖上寫「溝底」就叫溝底
        for q in F:
            for h, raw in q["src"]:
                for t in R.tagged(h)[:1] if q["name"] in ("底高", "地面高", "現況地面高") else ():
                    label[q["name"]].update(
                        w["label"] for w in spoken(t["text"] or "") if w["raw"] == raw and len(w["label"]) > 1
                    )
        for q in F:
            k = label[q["name"]].most_common(1)
            [fields.add(k[0][0] if k else q["name"], raw, h, "") for h, raw in q["src"]]
        more = [q for r, *_ in L if r["id"] not in s.at for q in s.below(r)]
        mine |= {r["id"] for r in more}
        for r in [r for r, *_ in L] + more:
            if r["id"] in s.at or len(owns(r["text"])) > 1:
                continue
            for q in spoken(
                re.sub(rf"(?<![A-Za-z0-9]){re.escape(c)}(?![A-Za-z0-9])", " ", clean(trad(r["text"])))
            ):  # D1 不是直徑 1
                k = (
                    q["label"]
                    if len(q["label"]) > 1 and q["label"] != c and c not in q["label"]
                    else names.LONG.get(q["sort"], q["sort"])
                )
                if k and not re.search(CODE, k) and not c.startswith(k.rstrip("-. ")):
                    fields.add(k, q["raw"], R.tag(r).lstrip("#"), q["unit"], q["sym"])
        for n, i, j, h in cells:
            t = s.tables[n]
            g = lambda a, b: " ".join(t["rows"][a][b].split())
            ids = lambda a, b: next(iter(t["cells"].get(f"{a},{b}", [])), None)
            flat = sum(bool(owns(x)) for x in t["rows"][i]) > sum(
                bool(owns(x[j])) for x in t["rows"]
            )  # 代號排成一橫列的，欄位名在左邊
            if flat:
                P = [(g(a, 0), g(a, j), ids(a, j)) for a in range(len(t["rows"])) if a != i and j]
            else:
                top = next((a for a in range(i) if sum(bool(x) for x in t["rows"][a]) > 1), None)
                P = (
                    [(g(top, b), g(i, b), ids(i, b)) for b in range(len(t["rows"][i])) if b != j]
                    if top is not None
                    else []
                )
                if (
                    top is not None
                    and (w := re.sub(r"編號|代號|符號|名稱|號碼", "", g(top, j)))
                    and re.fullmatch(rf"{HAN}{{1,8}}", w)
                ):
                    kinds[base(w)] += 2
                elif t["title"] and (
                    m := re.match(rf"({HAN}{{1,8}})(?:一覽|明細|尺寸|數量|編號)?表", clean(trad(t["title"])))
                ):
                    kinds[base(m[1])] += 1
            for k, v, e in P:
                if k and v and e and v not in "-－—":
                    fields.add(clean(trad(k)), v, R.tag(s.by[e]).lstrip("#") if e in s.by else "", "", cell=True)
        spots.sort(key=lambda q: (-q["score"], -q["sure"], q["r"]["id"]))
        top = spots[0] if spots else None
        same = [q for q in spots if q["score"] == top["score"] and q["sure"] == 3] if top else []
        many = []
        for q in same:  # 同一張平面圖上好幾個地方都標這個代號：這是一種（窗 W2），不是一個
            one = 1 if q["r"]["kind"] == "ATTRIB" else 6  # 掛在圖塊上的，一個圖塊就是一個
            if all(math.dist((q["x"], q["y"]), (p["x"], p["y"])) > one * (q["r"]["h"] or 1) for p in many):
                many.append(q)
        kinds.pop(None, None)
        want = R.D.things.get(c)
        kind = want or (max(kinds, key=lambda k: (kinds[k], len(k))) if +kinds else "")
        link = []
        W = R.__dict__.get("_water")
        for l in W.lines if W else []:
            N = [d for d in l["nodes"] if d.get("name") is not None]
            if not kind and c in [str(d["name"]) for d in N]:
                kind = "溝線上的點"
            for a, b in zip(N, N[1:]):
                if c not in (str(a["name"]), str(b["name"])) or a.get("s") is None or b.get("s") is None:
                    continue
                far = b["s"] - a["s"]
                z0, z1 = a.get("bed2", a.get("bed")), b.get("bed")
                link.append(
                    {
                        "to" if c == str(a["name"]) else "from": str(b["name"] if c == str(a["name"]) else a["name"]),
                        "by": l["name"],
                        "m": round(far, 2),
                        "slope": round((z0 - z1) / far, 5) if far > 0 and None not in (z0, z1) else None,
                    }
                )
        return {
            "name": c,
            "code": True,
            "kind": kind,
            "x": top and top["x"],
            "y": top and top["y"],
            "space": top and top["r"]["space"],
            "where": s.where(top) if top else "只寫在表格裡" if cells else "",
            "sheets": list(dict.fromkeys(short(q["sheet"]) for q in spots if q["sheet"])),
            "obj": s.pointer(top["obj"]) if top and top["obj"] else None,
            "n": max(1, len(many)),
            "all": [[q["x"], q["y"], s.pointer(q["obj"]) if q["obj"] else R.tag(q["r"])] for q in many]
            if len(many) > 1
            else [],
            "each": Counter(short(q["sheet"]) for q in many).most_common() if len(many) > 1 else [],
            "values": fields.done(),
            "next": link,
            "src": [R.tag(r) for r in (s.by[h] for h in mine)][:40],
        }

    def pointer(s, r):
        return s.R.tag(r)

    def where(s, q):
        r = q["r"]
        g = s.fig({**r, "x": q["x"], "y": q["y"], "n": 0})
        w = s.R.where({**r, "x": q["x"], "y": q["y"], "n": 0})
        w = "" if "印不出來" in w and g else w
        return (f"「{g['name']}」" if g else "") + ("，" if g and w else "") + w

    # ---- 沒有代號、有名字的 ----
    def named(s):
        """滯洪池、放流管、210 混凝土：引線和旁邊的字講的東西，同名的合成一個。"""
        R, own, V = s.R, defaultdict(list), defaultdict(list)
        have = {h for t in s.L for h in t["src"]}
        fig = {g["id"] for g in s.figs}
        for q in names.facts(R):
            if q["who"] and len(q["who"]) <= 12:
                V[q["id"]].append(q)
        for r in s.T:
            if r["id"] in s.at or r["id"] in fig or R.tag(r) in have or r["kind"] == "ATTRIB":
                continue
            lead = R.led(r)
            if not lead and not any(q["who"] and q["sort"] for q in V.get(r["id"], [])):
                continue
            if w := called(r["text"]):
                own[w].append(r)
        for w, L in own.items():
            fields, spots = Fields(), []
            for r in L:
                x, y, obj, sure = s.anchor(r)
                sheet, score = s.spot(r, x, y)
                spots.append({"r": r, "x": x, "y": y, "obj": obj, "sure": sure, "sheet": sheet, "score": score})
                t = clean(trad(r["text"]))
                for m in re.findall(SPEC, t):
                    fields.add("鋼筋", "".join(m.split()), R.tag(r).lstrip("#"), cell=True)
                for q in spoken(re.sub(SPEC, " ", t)):
                    k = (
                        q["label"]
                        if len(q["label"]) > 1 and q["label"] != w and w not in q["label"]
                        else names.LONG.get(q["sort"], q["sort"])
                    )
                    if k:
                        fields.add(k, q["raw"], R.tag(r).lstrip("#"), q["unit"], q["sym"])
            spots.sort(key=lambda q: (-q["score"], -q["sure"], q["r"]["id"]))
            top = spots[0]
            s.L.append(
                {
                    "name": w,
                    "kind": R.D.things.get(w) or "",
                    "x": top["x"],
                    "y": top["y"],
                    "space": top["r"]["space"],
                    "where": s.where(top),
                    "sheets": list(dict.fromkeys(short(q["sheet"]) for q in spots if q["sheet"])),
                    "obj": s.pointer(top["obj"]) if top["obj"] else None,
                    "n": len(L),
                    "all": [[q["x"], q["y"], s.pointer(q["obj"]) if q["obj"] else R.tag(q["r"])] for q in spots]
                    if len(L) > 1
                    else [],
                    "values": fields.done(),
                    "next": [],
                    "src": [R.tag(r) for r in L][:40],
                }
            )
        for q in s.facts():  # 滿水位、池底：領域包認得、但不屬於哪一個代號
            if not q["node"]:
                t = next((t for t in s.L if t["name"] == q["name"]), None)
                if not t:
                    r = next((r for h, _ in q["src"] for r in R.tagged(h)), None)
                    s.L.append(
                        t := {
                            "name": q["name"], "kind": "設計數字", "x": r and r["x"], "y": r and r["y"], "space": r and r["space"],
                            "where": R.where(r) if r else "", "sheets": [], "obj": None, "n": 1, "all": [], "values": {}, "next": [], "src": [],
                        }
                    )  # fmt: skip
                old = t["values"].setdefault("", [])
                raw = q["src"][0][1]
                old.append({"v": q["v"], "raw": raw, "unit": "", "src": ["#" + h for h, _ in q["src"]]})


class Fields:
    """一個東西的每一種數字：同一種、同一個值的合起來，記得每一處寫在哪。"""

    def __init__(s):
        s.d, s.seen = {}, {}

    def add(s, k, raw, h, unit="", sym="", cell=False):
        k = re.sub(
            r"\s+", " ", re.sub(r"[（(](?:m|公尺|cm|mm|公分|公釐|EL\.?)[)）]|\s+(?:m|cm|mm|EL\.?)$", "", k)
        ).strip()
        one = (
            re.fullmatch(rf"[φΦ⌀∅Ø]?\s*(?:EL\.?\s*)?({names.NUM})\s*(m|cm|mm|公尺|公分|公釐|%)?", clean(raw))
            if cell
            else None
        )
        if one:
            raw, unit = one[1], one[2] or unit
        v = val(raw) if one or not cell else None
        if s.seen.get((h, raw)) not in (None, k):  # 同一處的同一個數字，已經用別的名字記過了
            return
        s.seen[h, raw] = k
        L = s.d.setdefault(k, [])
        for q in L:
            if q["v"] == v if v is not None else q["raw"] == raw:
                if h and "#" + h not in q["src"]:
                    q["src"].append("#" + h)
                return
        L.append({"v": v, "raw": sym + raw, "unit": unit, "src": ["#" + h] if h else []})

    def done(s):
        for L in s.d.values():
            L.sort(key=lambda q: -len(q["src"]))
        return s.d


# ---------------- 一張圖紙裡的小圖 ----------------
def figures(R, T, taken=(), tables=()):
    """平面、剖面、詳圖常常擠在同一張：[{name, scale, box, space, tag}]。圖名多半是下面那行字，範圍是它上面連成一片的東西。"""
    scale = lambda t: (m[1] or m[0]) if (m := re.search(r"1\s*[:：/]\s*(\d+(?:\.\d+)?)|N\.?T\.?S", t, re.I)) else ""
    out = []
    for sp in dict.fromkeys(r["space"] for r in T):
        W = [
            r for r in T if r["space"] == sp and r["kind"] in ("TEXT", "MTEXT") and r["h"] and not (r["rot"] or 0) % 90
        ]
        mine = []
        for r in W:
            t = clean(trad(r["text"])).split("\n")[0].strip()
            bare = re.sub(r"[（(【][^）)】]*[）)】]?", "", t)
            if (
                r["id"] in taken
                or len(t) > 34
                or not re.search(rf"{FIGURE}\s*(?:[（(【].*|[A-Z\d\-+~～:：/. ]*)$|^([A-Z]|\d)\s*[-－—]\s*\1$", t, re.I)
                or re.search(
                    rf"{SEE}|[。，；]|^圖|線圖|圖例|^(?:繪|製|出|附|審|校|本|底|工程|設計|施工|竣工|送審)圖", bare
                )
                or re.search(rf"[A-Z]{{1,3}}-\d+\s*{FIGURE}", bare)
                or R.led(r)
            ):
                continue
            h, a = r["h"], [r["x0"], r["y0"], r["x1"], r["y1"]]
            low = [
                u
                for u in W
                if u["id"] != r["id"]
                and len(u["text"]) < 40
                and scale(clean(u["text"]))
                and -4.5 * h < u["y0"] - r["y0"] < 1.5 * h
                and u["x0"] < r["x1"] + 6 * h
                and u["x1"] > r["x0"] - 2 * h
            ]
            s = scale(t) or next(
                (scale(clean(u["text"])) for u in sorted(low, key=lambda u: abs(u["y0"] - r["y0"]))), ""
            )
            name = re.sub(r"\s+", " ", re.sub(r"\s*1\s*[:：/]\s*\d+.*$", "", t))
            mine.append(
                {"name": name, "scale": s, "space": sp, "tag": R.tag(r), "id": r["id"], "h": h, "label": a, "box": None}
            )
        if not mine or len(mine) > 200:
            continue
        if sp != "Model":
            in_panes(mine, [v["box"] for q in R.sheets if q["name"] == sp for v in q["views"]])
        if left := [g for g in mine if not g["box"]]:
            in_pieces(R, sp, left, [t["box"] for t in tables if t["space"] == sp], alone=len(left) == len(mine))
        big = {}  # 標題欄裡、引線旁邊也寫了一次圖名：留字大的那一個
        for g in sorted(mine, key=lambda g: -g["h"]):
            t = big.setdefault(g["name"], g)
            if t is g or sp == "Model" and g["h"] > 0.85 * t["h"]:
                g["box"] = g["box"] or (g["label"] if sp == "Model" else None)
                out += [g] if g["box"] else []
    seen, same = Counter(), Counter(g["name"] for g in out)
    out.sort(key=lambda g: (g["space"], -round(g["box"][3] / (12 * g["h"])), g["box"][0]))
    for g in out:
        if same[g["name"]] > 1:
            seen[g["name"]] += 1
            g["name"] += f" {seen[g['name']]}"
    return out


def in_panes(mine, V):
    """圖紙上的圖名：寫在哪個視埠裡，或哪個視埠的正下方，那個視埠就是它的範圍。"""
    own = defaultdict(list)
    for g in mine:
        a, h = g["label"], g["h"]
        on = [b for b in V if b[0] < a[2] and b[2] > a[0]]
        area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
        H = sorted((b for b in on if b[1] < a[3] and b[3] > a[1]), key=area) or sorted(
            (b for b in on if a[3] <= b[1] < a[3] + 14 * h), key=lambda b: b[1]
        )
        if not H:
            H = sorted((b for b in on if a[1] - 5 * h < b[3] <= a[1]), key=lambda b: -b[3])  # 圖名寫在上面的
        if H:
            own[tuple(H[0])].append(g)
    for b, L in own.items():
        b = list(b)
        for v in V:  # 一張長的縱斷面分成兩個視埠接著放，圖名只寫一次
            if (
                tuple(v) not in own
                and abs(v[1] - b[1]) < 1
                and abs(v[3] - b[3]) < 1
                and (abs(v[0] - b[2]) < 1 or abs(v[2] - b[0]) < 1)
            ):
                b = [min(b[0], v[0]), b[1], max(b[2], v[2]), b[3]]
        mid = lambda g, i: (g["label"][i] + g["label"][i + 2]) / 2
        i = int(
            max(mid(g, 0) for g in L) - min(mid(g, 0) for g in L)
            < max(mid(g, 1) for g in L) - min(mid(g, 1) for g in L)
        )
        L.sort(key=lambda g: mid(g, i))
        cut = [
            b[i],
            *[(mid(p, i) + mid(q, i)) / 2 for p, q in zip(L, L[1:])],
            b[i + 2],
        ]  # 兩個圖擠在一個視埠：從中間分開
        for g, lo, hi in zip(L, cut, cut[1:]):
            g["box"] = list(b)
            g["box"][i], g["box"][i + 2] = lo, hi


def in_pieces(R, sp, mine, tables=(), alone=True):
    """模型裡的圖名：先找出一塊一塊連在一起的圖，每一塊歸它正下方的那個圖名；字、引線、尺寸跟著最近的那一塊。"""
    from scipy import ndimage
    from PIL import Image, ImageDraw

    lab = np.array([g["label"] for g in mine])
    h = float(np.median([g["h"] for g in mine]))
    x0, y0, x1, y1 = (
        lab[:, 0].min() - 200 * h,
        lab[:, 1].min() - 60 * h,
        lab[:, 2].max() + 200 * h,
        lab[:, 3].max() + 200 * h,
    )
    B = R.I.db.execute(
        "select x0, y0, x1, y1, a, n, kind from obj where space = ? and vis = 1 and n > 0 and kind not in ('VIEWPORT', 'INSERT') and x0 >= ? and x1 <= ? and y0 >= ? and y1 <= ?",
        (sp, x0, x1, y0, y1),
    ).fetchall()
    for a, b, c, d in tables:  # 旁邊的表格不是圖的一部分
        B = [q for q in B if not (q[0] > a - h and q[2] < c + h and q[1] > b - h and q[3] < d + h)]
    if not B or sum(b[5] for b in B) > 400000:
        return
    E = np.array([b[:4] for b in B])
    x0, y0, x1, y1 = E[:, 0].min(), E[:, 1].min(), E[:, 2].max(), E[:, 3].max()
    if len(mine) > 1 or not alone:  # 框住全部的圖框線、裁切線會把每個小圖連在一起
        wide = (E[:, 2] - E[:, 0] > 0.6 * (x1 - x0)) | (E[:, 3] - E[:, 1] > 0.6 * (y1 - y0))
        B = [b for b, no in zip(B, wide) if not no]
    note = {"TEXT", "MTEXT", "ATTRIB", "LEADER", "MULTILEADER", "DIMENSION", "ARC_DIMENSION", "TOLERANCE"}
    c = max(0.4 * h, (x1 - x0) / 2400, (y1 - y0) / 2400)
    im = Image.new("L", (int((x1 - x0) / c) + 3, int((y1 - y0) / c) + 3), 0)
    d = ImageDraw.Draw(im)
    for b in B:
        if b[6] not in note:
            for l in ((R.I.seg[b[4] : b[4] + b[5]] - (x0, y0, x0, y0)) / c + 1).tolist():
                d.line(l, fill=1)
    lb, _ = ndimage.label(np.asarray(im) > 0, np.ones((3, 3), int))
    P = [
        [x0 + (l[1].start - 1) * c, y0 + (l[0].start - 1) * c, x0 + (l[1].stop - 1) * c, y0 + (l[0].stop - 1) * c]
        for l in ndimage.find_objects(lb)
    ]
    side = lambda q: sorted((q[2] - q[0], q[3] - q[1]))
    main = [q for q in P if side(q)[0] > 2.5 * h and side(q)[1] > 8 * h]
    small = [q for q in P if q not in main] if len(P) < 6000 else []
    small += [b[:4] for b in B if b[6] in note and b[6] not in ("TEXT", "MTEXT", "ATTRIB")]

    M = np.array(main, float).reshape(-1, 4)
    vote = 0  # 圖名寫在圖的下面（台灣）還是上面（大陸常見）：看每個圖名離哪一邊的圖比較近
    for g in mine:
        a = g["label"]
        on = M[(M[:, 0] < a[2]) & (M[:, 2] > a[0])]
        up, down = on[:, 1] - a[3], a[1] - on[:, 3]
        near = lambda v: min((abs(x) for x in v if x > -3 * h), default=1e9)
        vote += np.sign(near(down) - near(up))
    flip = vote < 0

    def under(q):
        """這一塊的圖名：正下方最近的那一個；圖名寫在上面的圖，就找正上方的。"""
        best = None
        for g in mine:
            a = g["label"]
            dx = max(a[0] - q[2], q[0] - a[2], 0)
            below, above = q[1] - a[3], a[1] - q[3]
            ok = (q[1] + q[3]) / 2 >= a[1]
            right, wrong = (above, below) if flip else (below, above)
            dy = right if ok != flip else 3 * max(wrong, 0) + 6 * g["h"]
            cost = max(dy, 0) + 2 * dx
            if cost < 70 * g["h"] and (best is None or cost < best[0]):
                best = cost, g
        return best and best[1]

    def grow(g, q):
        if g:
            b = g["box"] or g["label"]
            g["box"] = [min(b[0], q[0]), min(b[1], q[1]), max(b[2], q[2]), max(b[3], q[3])]

    to = [under(q) for q in main]
    for q in small:
        if len(M):
            far = np.hypot(
                np.maximum(0, np.maximum(M[:, 0] - q[2], q[0] - M[:, 2])),
                np.maximum(0, np.maximum(M[:, 1] - q[3], q[1] - M[:, 3])),
            )
            i = int(far.argmin())
        grow(to[i] if len(M) and far[i] < 25 * h else under(q), q)
    for q, g in zip(main, to):
        grow(g, q)


# ---------------- 快取 ----------------
def key(R):
    """同一張圖、同一組領域包、同一版程式，讀出來就一樣。"""
    here = Path(__file__).parent
    code = [(here / f"{n}.py").stat().st_mtime_ns for n in ("things", "names", "read", "pour", "number_check")]
    packs = [json.dumps(p, sort_keys=True, default=str, ensure_ascii=False) for p, _ in R.D.packs]
    return hashlib.sha1(repr((R.I.file.stem, KEEP, code, packs)).encode()).hexdigest()[:20]


def read(R):
    """{"things": [...], "figs": [...], "tables": [...], "blocks": [...], "skip": [沒做的]}。讀過就存著。"""
    if "_things" in R.__dict__:
        return R._things
    fl = CACHE / f"{key(R)}.things"
    try:
        R._things = json.loads(fl.read_text(encoding="utf-8"))
        os.utime(fl)
        return R._things
    except (OSError, ValueError):
        pass
    T = Things(R)
    if R.untabled:
        T.skip.append("圖太大，模型裡的表格沒有先找")
    if len(T.T) >= 30000:
        T.skip.append("字太多，只看了前 30,000 個")
    R._things = {
        "things": T.L,
        "figs": [{k: v for k, v in g.items() if k not in ("id", "h", "label")} for g in T.figs],
        "tables": [
            {
                "title": " ".join(t["title"].split()),
                "head": [c for c in t["rows"][0] if c],
                "rows": len(t["rows"]),
                "box": t["box"],
                "space": t["space"],
                "tag": R.tag(R.get(next(iter(t["cells"].values()))[0])),
            }
            for t in T.tables
        ],
        "blocks": kinds_of(R),
        "axes": [
            f"{'直' if b['dir'] == 'V' else '橫'}：{'、'.join(t for _, t in b['ticks'][:20])}" for b in R._bub[:6]
        ],
        "skip": T.skip,
    }
    tmp = fl.with_suffix(f".{os.getpid()}.tmp")
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(R._things, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, fl)
    except OSError:
        tmp.unlink(missing_ok=True)
    return R._things


# ---------------- 圖塊 ----------------
def kinds_of(R):
    """每一種圖塊：[{name 真正的名字, n 幾個, inside 其中幾個在別的圖塊裡, layers, sheets, attrs, size, is 是什麼, sure}]。"""
    rows = R.rows("kind = 'INSERT' and ref is null and name is not null")
    ref = set(R.m.get("xref", {}))
    skip = lambda n: n in ref or re.match(r"\*[DTXdtx]\d|_", n)  # 標註、表格、填充自己畫的，箭頭
    top = Counter(r["name"] for r in rows if r["parent"] is None and not skip(r["name"]))
    total, todo = Counter(top), list(top.items())
    while todo:  # 圖塊裡面的圖塊：外面放幾次，裡面就有幾個
        n, k = todo.pop()
        for c, m in R.m.get("nest", {}).get(n, {}).items():
            if not skip(c) and k * m < 10**7:
                total[c] += k * m
                todo.append((c, k * m))
    G = defaultdict(list)
    [G[R.real(r["name"])].append(r) for r in rows if not skip(r["name"])]
    N = Counter()
    [N.update({R.real(n): k}) for n, k in total.items()]
    return [about(R, n, k, G.get(n, [])) for n, k in N.most_common()]


def under(R):
    """掛著的底圖裡有哪些圖塊。樹、燈、廁所多半畫在建築師的圖裡，問「有幾棵樹」不能只數自己這張。"""
    G = defaultdict(list)
    for r in R.rows("kind = 'INSERT' and ref is not null and parent is null and name is not null"):
        if not re.match(r"\*[DTXdtx]\d|_", r["name"]):
            G[r["ref"], r["name"].split("|")[-1]].append(r)
    G = sorted(G.items(), key=lambda q: -len(q[1]))
    return [{**about(R, n, len(L), L), "ref": x} for (x, n), L in G]


def about(R, n, k, L):
    """一種圖塊：叫 n，一共 k 個，L 是看得到的那幾個。"""
    lay = Counter(r["layer"] for r in L)
    A = {}
    for r in L[:2000]:
        for a, v in ((json.loads(r["extra"]) if r["extra"] else {}).get("屬性") or {}).items():
            A.setdefault(a, Counter())[v] += 1
    told = R.D.blocks.get(n)
    guess = domain.guess(R.D, n, [], Counter()) if not told else None
    by = R.layers().get(lay.most_common(1)[0][0], {}) if lay else {}
    what = told or (guess[0] if guess and guess[0] != "不知道" and guess[2] != "低" else by.get("is"))
    own = [r for r in L if r["parent"] is None and r["x0"] is not None] or [r for r in L if r["x0"] is not None]
    own.sort(key=lambda r: max(r["x1"] - r["x0"], r["y1"] - r["y0"]))
    eg = own[len(own) // 2] if own else None  # 大小在中間的那一個，不要拿縮錯的當代表
    P = Counter(short(q) for r in L[:300] for q, *_ in (R.printed(r)[:3] if R.views or r["space"] != "Model" else []))
    if not P and L:
        P = Counter(b["name"] for r in L[:300] if (b := R.block(r["x"], r["y"])))
    return {
        "name": n,
        "as": sorted({r["name"] for r in L} - {n}),
        "n": k,
        "inside": k - sum(r["parent"] is None for r in L),
        "layers": lay.most_common(4),
        "sheets": P.most_common(6),
        "attrs": {a: [v for v, _ in c.most_common(12)] + (["…"] if len(c) > 12 else []) for a, c in A.items()},
        "size": [(eg["x1"] - eg["x0"]) * R.k, (eg["y1"] - eg["y0"]) * R.k] if eg else None,
        "is": None if what == "不知道" else what,
        "told": bool(told),
        "eg": R.tag(eg) if eg else None,
    }


def instances(R, name, ref=None):
    """這一種圖塊的每一個。給 ref 就是那份底圖裡的。"""
    if ref:
        L = R.rows("kind = 'INSERT' and ref = ? and parent is null order by id", ref)
        return [r for r in L if (r["name"] or "").split("|")[-1] == name]
    return [r for r in R.rows("kind = 'INSERT' and ref is null order by id") if R.real(r["name"]) == name]


def symbols_of(R, q):
    """「喬木」「樹」：沒有編號、沒有名字，只畫成圖塊的東西。圖塊名、這是什麼、圖層都比，底圖裡的也算。"""
    W = [re.compile(domain.edge(w)) for w in (R.D.words(q) or [norm(q)])]
    hit = lambda k: any(
        w.search(norm(t or "")) for w in W for t in (k["name"], k["is"], *(l.split("|")[-1] for l, _ in k["layers"]))
    )
    return [k for k in (*kinds_of(R), *under(R)) if hit(k)]


def sheet_of(R, K, out=None, px=1092):
    """圖塊拼成一張圖，每一格寫上名字和幾個。看一次就知道每個符號是什麼。"""
    from PIL import Image, ImageDraw
    from base_map import font
    from ezdxf_fix import small

    K = [k for k in K if k["eg"]][:48]
    n = max(1, min(8, math.ceil(math.sqrt(len(K) * 1.2))))
    w, z = px // n, 2
    h = int(w * 0.92)
    im = Image.new("RGB", (n * w * z, math.ceil(len(K) / n) * h * z), "white")
    d = ImageDraw.Draw(im)
    for i, k in enumerate(K):
        r = R.tagged(k["eg"].lstrip("#"))[0]
        x, y = i % n * w * z, i // n * h * z
        G = R.body(r)
        d.rectangle((x, y, x + w * z - 2, y + h * z - 2), outline=(190, 190, 190))
        if len(G):
            b = G[:, [0, 2]].min(), G[:, [1, 3]].min(), G[:, [0, 2]].max(), G[:, [1, 3]].max()
            m, top = 8 * z, 40 * z
            q = min((w * z - 2 * m) / max(b[2] - b[0], 1e-9), (h * z - top - m) / max(b[3] - b[1], 1e-9))
            ox, oy = x + w * z / 2 - (b[0] + b[2]) / 2 * q, y + top + (h * z - top - m) / 2 + (b[1] + b[3]) / 2 * q
            for l in G[:20000]:
                d.line((ox + l[0] * q, oy - l[1] * q, ox + l[2] * q, oy - l[3] * q), fill=(30, 30, 30), width=z)
        d.text((x + 5 * z, y + 2 * z), clip(k["name"], max(6, w // 9)), fill=(200, 0, 0), font=font(13 * z))
        say = f"{k['n']} 個" + (f"　{k['is']}" if k["is"] else "")
        d.text((x + 5 * z, y + 19 * z), clip(say, max(6, w // 13)), fill=(90, 90, 90), font=font(12 * z))
    im = im.resize((im.size[0] // z, im.size[1] // z), Image.LANCZOS)
    o = Path(out) if out else CACHE / "look" / f"{int(time.time() * 1000) % 10**9}.png"
    o.parent.mkdir(parents=True, exist_ok=True)
    small(im).save(o, optimize=True)
    return {"png": str(o), "size": im.size, "tokens": math.ceil(im.size[0] / 28) * math.ceil(im.size[1] / 28)}


def note(near, table, k, v):
    """寫一行到 case.toml 的 [block] 或 [thing]。案子還沒有 case.toml 就在圖旁邊開一個。回傳寫在哪個檔。"""
    p = domain.case(near) or domain.home(near) / "case.toml"
    t = wording(p) if p.is_file() else ""
    line = f"{json.dumps(k, ensure_ascii=False)} = {json.dumps(v, ensure_ascii=False)}"
    L = t.split("\n") if t else []
    i = next((i for i, x in enumerate(L) if x.split("#")[0].strip() == f"[{table}]"), None)
    if i is None:
        L = [*L, *([""] if L and L[-1].strip() else []), f"[{table}]", line]
    else:
        end = next((j for j in range(i + 1, len(L)) if L[j].lstrip().startswith("[")), len(L))
        old = next(
            (
                j
                for j in range(i + 1, end)
                if re.match(rf"\s*(?:{re.escape(json.dumps(k, ensure_ascii=False))}|{re.escape(k)})\s*=", L[j])
            ),
            None,
        )
        if old is not None:
            L[old] = line
        else:
            L.insert(i + 1, line)
    new = "\n".join(L).rstrip("\n") + "\n"
    import tomllib

    tomllib.loads(new)  # 寫壞了就不要存
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(new, encoding="utf-8", newline="\n")
    swap_in(tmp, p)
    return p


# ---------------- 挑出來 ----------------
def pick(R, D, q, sheet=None):
    """使用者說的是哪些：先當成名字，再當成哪一種，最後名字裡有這幾個字。回傳 ("one" 或 "many", 東西…)。"""
    L = D["things"]
    if sheet:
        sh = R.sheet(sheet)
        g = next((g for g in D["figs"] if tight(g["name"]) == tight(sheet)), None)
        if not sh and not g:
            raise Lost(f"沒有「{sheet}」這張圖。有的是：{'、'.join(short(x['name']) for x in R.sheets[:20])}")
        inside = lambda t: (
            g["space"] == t["space"] and t["x"] is not None and g["box"][0] <= t["x"] <= g["box"][2] and g["box"][1] <= t["y"] <= g["box"][3]
            if g
            else short(sh["name"]) in t["sheets"]
        )  # fmt: skip
        L = [t for t in L if inside(t)]
    if not q:
        return "all", L
    k = tight(q)
    if H := [t for t in L if tight(t["name"]) == k]:
        return "one", H
    W = [re.compile(domain.edge(w)) for w in R.D.words(q)]
    hit = lambda s: any(w.search(norm(s)) for w in W)
    if H := [t for t in L if t["kind"] and hit(t["kind"])]:
        return "many", H
    if H := [t for t in L if hit(t["name"])]:
        return ("one" if len(H) == 1 else "many"), H
    near = [t["name"] for t in L if set(k) & set(tight(t["name"]))][:8]
    raise Lost(
        f"認得出來的東西裡沒有「{q}」"
        + (f"，像的有：{'、'.join(near)}" if near else "")
        + f'。只是要找字的話：find 圖 "{q}"'
    )


def clash(t):
    """同一個代號的同一種數字，寫了兩種。只有名字的（既有路邊側溝）每一段本來就不同，不比。"""
    out = []
    if not t.get("code"):
        return out
    for k, L in t["values"].items():
        V = [q for q in L if q["v"] is not None]
        if (
            re.fullmatch(r"合計|總計|小計|數量|樘數|個數|支數|總數|Q'?TY\.?|QUANTITY", k, re.I)
            and t["n"] > 1
            and len(V) == 1
            and V[0]["v"] != t["n"]
        ):
            out.append(
                (
                    k,
                    [
                        *V,
                        {"v": t["n"], "raw": f"平面圖上標了 {t['n']} 個", "unit": "", "src": [h for *_, h in t["all"]]},
                    ],
                )
            )
        unit = {q["unit"] for q in V}
        if len({q["v"] for q in V}) > 1 and len(unit) == 1 and (sort_of(k) or k in ("",)):
            out.append((k, V))
    return out


# ---------------- 說出來 ----------------
num = lambda q: q["raw"] + (f" {q['unit']}" if q["unit"] else "")


def group(L):
    """同一種的放在一起：[(種類, [東西])]。沒有種類的照代號的英文字頭。"""
    G = defaultdict(list)
    for t in L:
        G[t["kind"] or (re.match("[A-Z]+", t["name"])[0] + " 開頭的代號" if t.get("code") else "其他有名字的")].append(
            t
        )
    order = lambda k: (k == "其他有名字的", k == "設計數字", k.endswith("開頭的代號"), -len(G[k]))
    natural = lambda t: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", t["name"])]
    return [
        (k, sorted(G[k], key=lambda t: (natural(t) if G[k][0]["kind"] or "開頭" in k else [],)))
        for k in sorted(G, key=order)
    ]


def brief(R, D):
    """map 用的幾行：有哪些東西、哪些小圖、幾種圖塊、幾張表。"""
    out = []
    G = group(D["things"])
    if G:
        one = lambda k, L: f"{k} {len(L)}（{'、'.join(t['name'] for t in L[:12])}{'…' if len(L) > 12 else ''}）"
        out.append(
            "東西：" + "；".join(one(k, L) for k, L in G[:7]) + (f"；還有 {len(G) - 7} 種" if len(G) > 7 else "")
        )
    if len(D["figs"]) > 1:
        out.append(
            f"小圖 {len(D['figs'])} 個："
            + "、".join(g["name"] + (f"（1:{g['scale']}）" if g["scale"][:1].isdigit() else "") for g in D["figs"][:14])
            + ("…" if len(D["figs"]) > 14 else "")
        )
    if D["blocks"]:
        out.append(
            f"圖塊 {len(D['blocks'])} 種："
            + "、".join(f"{b['name']} {b['n']}" for b in D["blocks"][:10])
            + ("…" if len(D["blocks"]) > 10 else "")
        )
    if D["tables"]:
        out.append(
            f"表格 {len(D['tables'])} 張："
            + "、".join(clip(t["title"], 16) or f"（{clip('、'.join(t['head']), 16)}）" for t in D["tables"][:8])
        )
    return out


def tell_all(R, D, L):
    out = [f"{R.m['file']}：認得出 {len(L)} 個東西（程式從引線、代號、圖塊屬性和表格讀的）", ""]
    for k, H in group(L):
        F = Counter(x for t in H for x in t["values"] if x)
        out.append(
            f"  {k} {len(H)}：" + "、".join(t["name"] + (f"×{t['n']}" if t["n"] > 1 else "") for t in H[:24]) + ("…" if len(H) > 24 else "")
            + (f"｜有{'、'.join(x for x, _ in F.most_common(8))}" if F else "")
        )  # fmt: skip
    if D["figs"]:
        out += ["", f"小圖 {len(D['figs'])} 個："] + [
            f"  {g['name']}" + (f"　1:{g['scale']}" if g["scale"][:1].isdigit() else f"　{g['scale']}" if g["scale"] else "") + f"　框 {','.join(f(v) for v in g['box'])}"
            + (f"@{short(g['space'])}" if g["space"] != "Model" else "")
            for g in D["figs"][:40]
        ]  # fmt: skip
    if D["blocks"]:
        out += [
            "",
            f"圖塊 {len(D['blocks'])} 種，{sum(b['n'] for b in D['blocks']):,} 個："
            + "、".join(f"{b['name']} {b['n']}" for b in D["blocks"][:16])
            + ("…" if len(D["blocks"]) > 16 else ""),
        ]
    if D["tables"]:
        out += ["", f"表格 {len(D['tables'])} 張："] + [
            f"  {t['title'] or '（沒有表名）'}　{t['rows']} 列：{clip('、'.join(t['head']), 60)}　{t['tag']}"
            for t in D["tables"][:20]
        ]
    bad = [(t, k, V) for t in L for k, V in clash(t)]
    if bad:
        out += ["", "**同一個東西寫了兩種數字**："] + [f"  {told(t, k, V)}" for t, k, V in bad[:20]]
    out += [
        "",
        "看一種：things 圖 陰井；看一個：things 圖 B2；圖塊：blocks 圖；表格：table 圖 表名；存成檔：--out 圖說.geojsonl",
    ]
    return out


def whose(D, tag):
    """這個編號是哪個東西的：[(東西, [哪幾種數字])]。"""
    out = []
    for t in D["things"]:
        K = [k or "數字" for k, L in t["values"].items() if any(tag in q["src"] for q in L)]
        if K or tag in t["src"] or tag == t["obj"] or any(tag == h for *_, h in t["all"]):
            out.append((t, K))
    return out


def told(t, k, V):
    return f"{t['name']} 的{k or '數字'}：" + "、".join(
        f"{num(q)}（{len(q['src'])} 處：{'、'.join(q['src'][:4])}{'…' if len(q['src']) > 4 else ''}）" for q in V
    )


def steps(t):
    return "；".join(
        (f"往 {q['to']}" if "to" in q else f"從 {q['from']} 來")
        + f"（{q['by']}，{f(q['m'])} m" + (f"，{q['slope']:.2%}" if q["slope"] is not None else "") + "）"
        for q in t["next"]
    )  # fmt: skip


def tell_many(R, q, L):
    """一種東西一張表，一個一行。"""
    F = [k for k, _ in Counter(k for t in L for k in t["values"]).most_common(9)]
    file = any(t.get("file") for t in L)
    many = any(t["n"] > 1 for t in L)
    out = [
        f"{q or '全部'} {len(L)} 個。x、y 是圖的單位（{R.m['unit'] if R else '各檔不同'}）；數字後面的 (3) 是寫在 3 處"
    ]
    head = [
        "名稱",
        *(["哪張圖"] if file else []),
        *(["幾個"] if many else []),
        "x",
        "y",
        *(k or "數字" for k in F),
        *(["接到"] if any(t["next"] for t in L) else []),
        "在哪",
        "編號",
    ]
    out.append("｜".join(head))
    for t in L:
        cell = lambda k: (
            "／".join(num(v) + (f"({len(v['src'])})" if len(v["src"]) > 1 else "") for v in t["values"].get(k, [])[:3])
            or "－"
        )
        to = "；".join(
            f"{x['to']} {f(x['m'])} m" + (f" {x['slope']:.2%}" if x["slope"] is not None else "")
            for x in t["next"]
            if "to" in x
        )
        row = [
            t["name"],
            *([t["file"]] if file else []),
            *([str(t["n"])] if many else []),
            *(["－"] * 2 if t["x"] is None else [f(t["x"]), f(t["y"])]),
            *(clip(cell(k), 30) for k in F),
        ]
        row += [to or "－"] if any(t["next"] for t in L) else []
        out.append(
            "｜".join([*row, clip(t["where"].split("（直的")[0], 34) or "－", t["obj"] or (t["src"] or ["－"])[0]])
        )
    bad = [(t, k, V) for t in L for k, V in clash(t)]
    if bad:
        out += ["**同一個東西寫了兩種數字**："] + [f"  {told(t, k, V)}" for t, k, V in bad[:20]]
    return out


def tell_one(R, t, also=True):
    """一個東西的卡片。also：同樣的高程還寫在哪、但沒說是誰的，改的時候最容易漏。"""
    out = [
        t["name"]
        + (f"｜{t['kind']}" if t["kind"] else "")
        + (f"｜{t['file']}" if t.get("file") else "")
        + (f"｜{pt(t['x'], t['y'])}" if t["x"] is not None else "")
        + (f"｜{t['where']}" if t["where"] else "")
        + (f"｜{t['obj']}" if t["obj"] else "")
    ]
    if t["n"] > 1:
        out.append(
            f"  圖上有 {t['n']} 個"
            + (f"（{'、'.join(f'{n} {c}' for n, c in t['each'])}）" if t.get("each") else "")
            + "："
            + "、".join(f"{h} {pt(x, y)}" for x, y, h in t["all"][:12])
            + ("…" if t["n"] > 12 else "")
        )
    for k, L in t["values"].items():
        out.append(
            f"  {k or '數字'} "
            + "；".join(f"{num(q)}：{'、'.join(q['src'][:12])}{'…' if len(q['src']) > 12 else ''}" for q in L)
        )
    if R and t.get("code") and also:
        mine = {h for L in t["values"].values() for q in L for h in q["src"]} | set(t["src"])
        level = [
            q["raw"]
            for k, L in t["values"].items()
            for q in L
            if re.search("底|頂|地面|高程|水位", k) and len(k) < 8 and q["v"] is not None
        ]
        for raw in [v for v in dict.fromkeys(level) if re.search(r"\d\.\d\d", v)][:5]:
            H = [r for r in R.equal(val(raw)) if R.tag(r) not in mine and r["kind"] != "DIMENSION" and not r["ref"]]
            if H:
                out.append(
                    f"  {raw} 也寫在這幾處，沒說是不是 {t['name']} 的："
                    + "、".join(f"{R.tag(r)}「{clip(r['text'], 14)}」" for r in H[:4])
                    + (f" 等 {len(H)} 處" if len(H) > 4 else "")
                )
    if t["next"]:
        out.append("  " + steps(t))
    for k, V in clash(t):
        out.append(f"  **{k or '數字'}寫了 {len(V)} 種**，要看哪一個對")
    if t["src"] and not t["values"]:
        out.append(f"  寫在 {'、'.join(t['src'][:12])}")
    return out


# ---------------- 存成檔 ----------------
def features(R, D):
    """GeoJSON，一行一個。第一行是圖本身：哪個檔、雜湊、單位、怎麼讀出來的。"""
    yield {
        "type": "Feature", "id": "drawing", "geometry": None,
        "properties": {"kind": "圖", "file": R.m["file"], "sha": R.m["sha"][:12], "unit": R.m["unit"], "metre_per_unit": R.k, "domain": R.D.ids,
                       "sheets": [q["name"] for q in R.sheets], "not_done": D["skip"], "xy": f"圖自己的坐標，單位是{R.m['unit']}，不是經緯度", "made_by": "cad.py things，從圖上讀的，沒有人核對過"},
    }  # fmt: skip
    for t in D["things"]:
        p = {k: v for k, v in t.items() if k not in ("x", "y", "name", "space") and v not in (None, [], {}, "")}
        yield {"type": "Feature", "id": t["name"], "geometry": shape(R, t), "properties": {"name": t["name"], **p}}
    for g in D["figs"]:
        yield {
            "type": "Feature",
            "id": g["tag"],
            "geometry": ring(g["box"]) if g["space"] == "Model" else None,
            "properties": {"kind": "小圖", "name": g["name"], "scale": g["scale"], "space": g["space"]},
        }
    for t in D["tables"]:
        yield {
            "type": "Feature",
            "id": t["tag"],
            "geometry": ring(t["box"]) if t["space"] == "Model" else None,
            "properties": {
                "kind": "表格",
                "name": t["title"],
                "head": t["head"],
                "rows": t["rows"],
                "space": t["space"],
            },
        }
    for r in R.rows("kind = 'INSERT' and ref is null and parent is null and x is not null order by id limit 20000"):
        a = (json.loads(r["extra"]) if r["extra"] else {}).get("屬性")
        n = R.real(r["name"])
        p = {
            "kind": "圖塊",
            "name": n,
            "is": R.D.blocks.get(n),
            "layer": r["layer"],
            "rot": r["rot"] or None,
            "attrs": a,
            "space": r["space"] if r["space"] != "Model" else None,
        }
        yield {
            "type": "Feature",
            "id": R.tag(r),
            "geometry": point(r["x"], r["y"]) if r["space"] == "Model" else None,
            "properties": {k: v for k, v in p.items() if v},
        }


point = lambda x, y: {"type": "Point", "coordinates": [round(x, 4), round(y, 4)]}
ring = lambda b: {
    "type": "Polygon",
    "coordinates": [[[round(b[i], 4), round(b[j], 4)] for i, j in ((0, 1), (2, 1), (2, 3), (0, 3), (0, 1))]],
}


def shape(R, t):
    """引線指著的是線或範圍，就給那條線；不然給一個點。"""
    if t["x"] is None or t["space"] != "Model":
        return None
    if (
        t["obj"]
        and (r := next(iter(R.tagged(t["obj"].lstrip("#"))), None))
        and r["kind"] in ("LINE", "LWPOLYLINE", "POLYLINE")
        and 0 < r["n"] <= 200
    ):
        S = R.seg(r)
        P = [[round(v, 4) for v in p] for p in [S[0, :2].tolist(), *S[:, 2:].tolist()]]
        return (
            {"type": "Polygon", "coordinates": [P]}
            if r["closed"] and len(P) > 3
            else {"type": "LineString", "coordinates": P}
        )
    return point(t["x"], t["y"])


def save(R, D, out):
    p = Path(out)
    L = list(features(R, D))
    if p.suffix.lower() in (".geojson", ".json"):
        t = json.dumps({"type": "FeatureCollection", "features": L}, ensure_ascii=False)
    else:
        t = "\n".join(json.dumps(x, ensure_ascii=False) for x in L) + "\n"
    p.write_text(t, encoding="utf-8", newline="\n")
    return len(L)


# ---------------- 一整個資料夾 ----------------
def one_file(job):
    p, q = job
    try:
        R = Reader(p, quiet=True)
        D = read(R)
        try:
            how, L = pick(R, D, q)
        except Lost:
            how, L = "", []
        return {
            "how": how,
            "things": L,
            "n": len(D["things"]),
            "say": brief(R, D) if not q else [],
            "unit": R.m["unit"],
        }
    except Exception as e:
        return {"error": f"{type(e).__name__} {e}"[:200]}


def folder(path, q):
    F = files(path)
    if not F:
        raise Lost(f"{path} 裡沒有 DWG 或 DXF")
    got = list(spread(one_file, [(str(p), q) for p in F], least=4))
    out, L = [], []
    for p, x in zip(F, got):
        n = rel(p, path)
        if "error" in x:
            out.append(f"{n} 讀不了：{x['error']}")
        elif not q:
            out += [f"{n}　{x['n']} 個東西"] + [f"  {t}" for t in x["say"]]
        else:
            L += [{**t, "file": n} for t in x["things"]]
    if not q:
        return out, None
    if not L:
        raise Lost(f"{len(F)} 個檔裡都沒有「{q}」")
    same = defaultdict(list)
    [same[t["name"]].append(t) for t in L]
    if len(same) == 1:
        for t in L:
            out += tell_one(None, t)
    else:
        out += tell_many(None, q, sorted(L, key=lambda t: t["name"]))
    for n, H in same.items():  # 同一個代號，兩張圖寫得不一樣
        for k in dict.fromkeys(k for t in H for k in t["values"] if sort_of(k)):
            V = defaultdict(list)
            for t in H:
                for v in t["values"].get(k, []):
                    if v["v"] is not None:
                        V[v["v"]].append(f"{t['file']} {v['src'][0] if v['src'] else ''}")
            if len(V) > 1 and len({f_.split(" ")[0] for w in V.values() for f_ in w}) > 1:
                out.append(
                    f"**{n} 的{k}，兩張圖不一樣**：" + "；".join(f"{f(v)}（{'、'.join(w[:3])}）" for v, w in V.items())
                )
    return out, L


# ---------------- 指令 ----------------
def main(argv):
    a = argparse.ArgumentParser(
        prog="cad.py things", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("drawing", metavar="圖", help="DXF、DWG，或整個資料夾")
    a.add_argument("q", nargs="*", metavar="名稱或種類", help="B2、陰井、滯洪池。不給就是全部")
    a.add_argument("--in", dest="sheet", help="只看哪一張或哪一個小圖：D-01、箱涵配筋圖")
    a.add_argument("--out", help="存成檔：.geojsonl 一行一個；.geojson 整包")
    a.add_argument("--is", dest="kind", help="程式認錯了是哪一種，改正它，記在 case.toml")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a = a.parse_args(argv)
    q = " ".join(a.q)
    try:
        if Path(a.drawing).is_dir():
            say, L = folder(a.drawing, q)
            print(json.dumps(L, ensure_ascii=False) if a.json else "\n".join(say))
            return 0
        if a.kind:
            if not q:
                raise Lost("--is 要說是哪一個，例如：things 圖 B2 --is 陰井")
            p = note(a.drawing, "thing", q, a.kind)
            print(f"記下了：{q} 是{a.kind}（{p}）")
            return 0
        R = Reader(a.drawing)
        D = read(R)
        if a.out:
            n = save(R, D, a.out)
            print(f"{a.out}：{n:,} 行，一行一個。坐標照圖上的（{R.m['unit']}）")
            return 0
        try:
            how, L = pick(R, D, q, a.sheet)
        except Lost as e:
            if a.sheet or not (K := symbols_of(R, q)):
                F = R.find(q, limit=4) if q else {"hits": [], "layers": []}
                L = [R.line(r) for r in F["hits"]]
                lay = "、".join(f"{l['layer']}（{l['n']} 個物件）" for l in F["layers"][:4])
                raise Lost(
                    str(e)
                    + (f"\n圖上寫著的有 {F['total']} 處：\n  " + "\n  ".join(L) if L else "")
                    + (
                        f"\n圖層：{lay}。看上面有什麼：find 圖 --layer {F['layers'][0]['layer'].split('|')[-1]}"
                        if lay
                        else ""
                    )
                ) from None
            if a.json:
                print(json.dumps(K, ensure_ascii=False))
                return 0
            print(f"「{q}」沒有一個一個取名字或編號，畫成圖塊的有：")
            print("\n".join(tell_blocks(R, K) + [f"每一個在哪：blocks 圖 {K[0]['name']}"]))
            return 0
        if a.json:
            print(json.dumps(L if q or a.sheet else D, ensure_ascii=False))
            return 0
        if how == "all" and not a.sheet:
            out = tell_all(R, D, L)
        elif how == "one":
            out = [x for t in L for x in tell_one(R, t)]
        else:
            out = tell_many(R, q or a.sheet, L)
        print("\n".join(out + [f"**沒有做的**：{x}" for x in D["skip"]]))
        return 0
    except Lost as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False) if a.json else e)
        return 1


def main_blocks(argv):
    a = argparse.ArgumentParser(
        prog="cad.py blocks",
        description="圖塊清單，或一種圖塊的每一個",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    a.add_argument("drawing", metavar="圖", help="DXF 或 DWG")
    a.add_argument("q", nargs="*", metavar="圖塊名", help="給名字就列出每一個。動態圖塊給原來的名字")
    a.add_argument("--look", action="store_true", help="拼成一張圖，一格一種")
    a.add_argument("--is", dest="kind", help="這個圖塊是什麼。記在 case.toml，以後 find、things 都認得")
    a.add_argument("--out", help="--look 的圖存到哪裡")
    a.add_argument("--limit", type=int, default=60, help="最多列幾個")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a = a.parse_args(argv)
    q = " ".join(a.q)
    try:
        R = Reader(a.drawing)
        K = kinds_of(R)
        if q:
            H = (
                [k for k in K if tight(k["name"]) == tight(q) or q in k["as"]]
                or [k for k in K if k["is"] and tight(q) == tight(k["is"])]
                or [k for k in K if tight(q) in tight(k["name"])]
            )
            H = H or [k for k in under(R) if tight(q) in (tight(k["name"]), tight(k["is"] or ""))] or symbols_of(R, q)
            if not H:
                raise Lost(f"沒有叫「{q}」的圖塊。有的是：{'、'.join(k['name'] for k in (*K, *under(R))[:30])}")
        else:
            H = K
        if a.kind:
            if len(H) != 1:
                raise Lost(
                    "--is 要說是哪一種圖塊，例如：blocks 圖 TREE-A --is 喬木"
                    if not q
                    else f"「{q}」有 {len(H)} 種：{'、'.join(k['name'] for k in H[:10])}，一次說一種"
                )
            p = note(a.drawing, "block", H[0]["name"], a.kind)
            print(f"記下了：圖塊 {H[0]['name']} 是{a.kind}（{p}）。之後 find {a.kind} 就找得到")
            return 0
        if a.look:
            r = sheet_of(R, H, a.out)
            print(
                f"{r['png']}（{r['size'][0]}×{r['size'][1]}，約 {r['tokens']:,} token）"
                + (f"，只畫前 48 種，一共 {len(H)} 種" if len(H) > 48 else "")
            )
            return 0
        if a.json:
            print(
                json.dumps(
                    [{**H[0], "at": [R.pack(r) for r in instances(R, H[0]["name"], H[0].get("ref"))]}]
                    if q and len(H) == 1
                    else H + ([] if q else under(R)),
                    ensure_ascii=False,
                )
            )
            return 0
        if q and len(H) == 1:
            print("\n".join(tell_block(R, H[0], a.limit)))
        else:
            print("\n".join(tell_blocks(R, H) + ([] if q else tell_under(R))))
        return 0
    except Lost as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False) if a.json else e)
        return 1


def tell_blocks(R, K):
    size = lambda k: f"{ln(k['size'][0])}×{ln(k['size'][1])}" if k["size"] else "－"
    out = [
        f"{len(K)} 種圖塊，一共 {sum(k['n'] for k in K):,} 個。「？」是照名字和圖層猜的",
        "名稱｜幾個｜是什麼｜圖層｜在哪幾張｜大小｜屬性｜其中一個",
    ]
    if any(k.get("ref") for k in K):
        out[0] += "。編號有「|」的在底圖裡，要改得去底圖改"
    for k in K[:80]:
        A = "；".join(
            f"{a}={'、'.join(clip(v, 12) for v in V[:6])}{'…' if len(V) > 6 else ''}"
            for a, V in list(k["attrs"].items())[:5]
        )
        out.append(
            "｜".join(
                [
                    k["name"] + (f"（動態，{len(k['as'])} 種樣子）" if any(x.startswith("*") for x in k["as"]) else ""),
                    f"{k['n']}" + (f"（{k['inside']} 個在別的圖塊裡）" if k["inside"] > 0 else ""),
                    (k["is"] + ("" if k["told"] else "？")) if k["is"] else "－",
                    "、".join(l for l, _ in k["layers"][:2]) or "－",
                    "、".join(f"{n} {c}" for n, c in k["sheets"][:4]) or "－",
                    size(k),
                    A or "－",
                    k["eg"] or "－",
                ]
            )
        )
    if len(K) > 80:
        out.append(f"…還有 {len(K) - 80} 種，加 --json 看全部")
    if any(not k["is"] for k in K[:80]):
        out.append("不知道是什麼的：blocks 圖 --look 看長相，再用 blocks 圖 名稱 --is 馬桶 記下來")
    return out


def tell_under(R):
    """底圖裡的只列有哪些、幾個。要改的話得去底圖改。"""
    G = defaultdict(list)
    [G[k["ref"]].append(k) for k in under(R)]
    out = [
        f"底圖 {x} 裡還有 {len(K)} 種："
        + "、".join(f"{k['name']} {k['n']}" + (f"（{k['is']}？）" if k["is"] else "") for k in K[:12])
        + ("…" if len(K) > 12 else "")
        for x, K in G.items()
    ]
    return out + (["底圖裡的也可以列出每一個，例如：blocks 圖 " + next(iter(G.values()))[0]["name"]] if G else [])


def tell_block(R, k, limit=60):
    L = instances(R, k["name"], k.get("ref"))
    out = tell_blocks(R, [k])[1:3] + [
        f"每一個（{len(L)} 個"
        + (f"，列前 {limit} 個" if len(L) > limit else "")
        + "）：編號｜x｜y｜角度｜比例｜屬性｜旁邊的字｜在哪"
    ]
    T = R.rows(
        "text is not null and vis = 1 and n > 0 and kind in ('TEXT', 'MTEXT') and ref is null and length(text) <= 40 limit 30000"
    )
    P = np.array([((t["x0"] + t["x1"]) / 2, (t["y0"] + t["y1"]) / 2, t["h"] or 0) for t in T], float).reshape(-1, 3)
    sp = np.array([t["space"] for t in T])
    for r in L[:limit]:
        x = json.loads(r["extra"]) if r["extra"] else {}
        near = "－"
        if len(T) and r["x0"] is not None:
            c = (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2
            d = np.hypot(P[:, 0] - c[0], P[:, 1] - c[1]) - max(r["x1"] - r["x0"], r["y1"] - r["y0"]) / 2
            d[sp != r["space"]] = np.inf
            i = int(d.argmin())
            near = clip(T[i]["text"], 16) if d[i] < 6 * P[i, 2] else "－"
        s_ = x.get("比例")
        out.append(
            "｜".join(
                [
                    R.tag(r), f(r["x"]), f(r["y"]), f"{r['rot'] or 0:g}°",
                    "1" if not s_ else f"{s_[0]:g}" if abs(s_[0] - s_[1]) < 1e-6 else f"{s_[0]:g}×{s_[1]:g}",
                    "、".join(f"{a}={v}" for a, v in (x.get("屬性") or {}).items()) or "－", near, clip(R.where(r), 30),
                ]
            )
        )  # fmt: skip
    size = {R.tag(r): max(r["x1"] - r["x0"], r["y1"] - r["y0"]) for r in L if r["x0"] is not None}
    mid = float(np.median(list(size.values()))) if size else 0
    if odd := [h for h, v in size.items() if mid and not mid / 20 < v < mid * 20]:
        out.append(f"**{'、'.join(odd[:8])} 的大小跟別的差 20 倍以上**，可能是縮放錯了")
    if len(L) < k["n"]:
        out.append(f"另外 {k['n'] - len(L)} 個包在別的圖塊裡，跟著那個圖塊動")
    return out


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
