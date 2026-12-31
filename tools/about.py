"""他的話裡提到的是圖上哪一樣東西，靠圖說（things.py）認。marks 收到一句話，先問這裡四件事：
1. 不能動的：「坡度不變」「縱斷面先不要改」。記下來，改的時候避開，改完核對有沒有守住。
2. 搬東西：「B1 往右移 2 公尺」。是哪一個、搬多少、怎麼下 stretch、接著誰。
3. 換一種：「W4 改成 W1 那種」。圖上幾個、兩種差在哪裡。
4. 沒有代號的：「二樓主臥的窗」。離那幾個字最近的列出來讓他選，不自己挑。
拿不準的時候，把提到的東西整張卡片附上，看的人不用再一個一個去查。"""

import math, os, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from han import trad
from names import CODE, NUM, START, UNIT, clean, sort_of, val
from pages import short

REST = r"(?:其[他它餘]|別)的?(?:部分|地方|東西|數字|圖面?|都|全部)*|剩下的?"
SAME = r"改成|改為|換成|換為|改用|換用|變成|改|換"


def book(R):
    """這張圖的圖說。讀不出來就當作沒有，照原來的方法找。"""
    import things

    try:
        return things.read(R)
    except Exception:
        return {"things": [], "figs": [], "tables": [], "blocks": [], "axes": [], "skip": []}


def projects(R):
    """每張圖的圖簽寫的工程名稱：{哪一張: [名稱, …]}。圖簽用屬性的看屬性，沒有的找「工程名稱」那幾個字旁邊的。空圖紙上留著的也列。"""
    from template import FIELD

    like, label = re.compile(FIELD["工程名稱"], re.I), re.compile("|".join(FIELD.values()), re.I)
    T = R.rows("text is not null and vis = 1 and ref is null and x0 is not null and length(text) < 60")
    B = [(s["name"], s["box"]) for s in R.sheets if s["space"] == "Model"]
    out = {}

    def put(r, t):
        n = r["space"]
        if n == "Model":  # 圖框畫在模型空間的，看落在哪一個框裡
            n = next((n for n, b in B if b[0] <= r["x0"] <= b[2] and b[1] <= r["y0"] <= b[3]), n)
        if t := " ".join(t.split()):
            out.setdefault(n, []).append(t)

    for r in T:
        t = r["text"].strip()
        if r["kind"] == "ATTRIB" and like.fullmatch(r["name"] or ""):
            put(r, t)
        elif m := re.match(rf"(?:{like.pattern})\s*[:：]?\s*(.*)", trad(t), re.I | re.S):
            side = [
                q
                for q in T
                if q["space"] == r["space"]
                and q is not r
                and 0 < q["x0"] - r["x0"] < 40 * (r["h"] or 0)
                and abs(q["y"] - r["y"]) < 2 * r["h"]
                and not label.fullmatch(trad(q["text"].strip(" \t:：")))  # 旁邊是「圖名」，那是另一格的名稱
            ]
            if m[1] or side:
                put(r, t[m.start(1) :] if m[1] else min(side, key=lambda q: q["x0"])["text"])
    return out


def two_jobs(R):
    """圖簽上的工程名稱有兩種：[(名稱, [哪幾張])]。套舊圖忘了改圖框，是最怕的一種錯。只看像工程名稱的；多幾個字、只有後面不一樣的算同一個。"""
    got = []
    head = lambda a, b: (
        len(os.path.commonprefix([a, b])) >= 0.6 * min(len(a), len(b))
    )  # 「某社區新建工程　平面圖」「…剖面圖」
    for n, L in projects(R).items():
        for t in dict.fromkeys(L):
            c = re.sub(r"[\s()（）\-－_、,，.。:：]", "", trad(t))
            if len(c) < 5 or not re.search("工程|計[畫劃]|開發|新建|改善|整治|設施|案$", c):
                continue
            same = next((g for g in got if c in g[0] or g[0] in c or head(c, g[0])), None)
            same[2].append(n) if same else got.append((c, t, [n]))
    return [(t, list(dict.fromkeys(N))) for _, t, N in got] if len(got) > 1 else []


edge = lambda n: rf"(?<![A-Za-z0-9]){re.escape(n)}(?![0-9A-Za-z])" if re.match(r"[A-Za-z0-9]", n) else re.escape(n)


def mentioned(R, say):
    """話裡叫得出名字的東西，照講的先後。圖上叫「地下滯洪池」，他說「滯洪池」也算。"""
    t, out = clean(trad(say)), []
    page = {clean(short(s["name"])) for s in R.sheets}
    for q in sorted(book(R)["things"], key=lambda q: (q["kind"] == "設計數字", -len(q["name"]))):
        n = clean(trad(q["name"]))
        if n in page or len(n) < 2:
            continue
        m = re.search(edge(n), t)
        if not m and re.fullmatch(r"[\u4e00-\u9fff]{4,}", n):
            m = next((m for i in range(1, len(n) - 2) if len(n) - i >= len(n) / 2 and (m := re.search(n[i:], t))), None)
        if m and not any(a < m.end() and m.start() < b for a, b, _ in out):
            out.append((*m.span(), q))
    return [q for *_, q in sorted(out, key=lambda x: x[0])]


# ---- 不能動的 ----
def held(R, w):
    """「縱斷面」「坡度」「其他」「W1 的寬度」說的是什麼。聽不懂回傳 None。"""
    t = clean(trad(w)).strip()
    if re.fullmatch(REST, t):
        return {"all": True}
    core = re.sub(
        r"^(?:原[來本]的?|現在的?|整[張個]|那[張個]|圖上的?)|(?:那[張個]|這[張個]|的?部分|圖上的?|那邊|這邊)$", "", t
    )
    name = re.sub(r"圖$", "", core)
    if len(name) >= 2 and not re.fullmatch(CODE, name):
        if L := [s["name"] for s in R.sheets if name in clean(trad(s["name"])) or core == clean(short(s["name"]))]:
            return {"sheets": L}
        if L := [g for g in book(R)["figs"] if name in clean(trad(g["name"]))]:
            return {"figs": [{k: g[k] for k in ("name", "space", "box")} for g in L]}
    if s := next((s for s in R.sheets if core == clean(short(s["name"]))), None):
        return {"sheets": [s["name"]]}
    if re.fullmatch(r"位置|地方|配置", core):
        return {"sort": "位置"}
    T = mentioned(R, core)
    k = sort_of(re.sub("|".join(edge(clean(q["name"])) for q in T), "", core) if T else core)
    if k and not T and len(core) > 6:  # 前面還有聽不懂的字
        return None
    out = ({"things": [q["name"] for q in T]} if T else {}) | ({"sort": k} if k else {})
    return out or None


def within(R, g, sp, x, y):
    """這一點在不在這個小圖裡。小圖框在圖紙上的，模型裡的東西要先換到圖紙上。"""
    if x is None:
        return False
    into = lambda b, X, Y: b[0] <= X <= b[2] and b[1] <= Y <= b[3]
    if g["space"] == sp:
        return into(g["box"], x, y)
    if sp != "Model":
        return False
    return any(
        n == g["space"] and into(v["box"], *(p := R.to_paper(v, x, y))) and into(g["box"], *p) for n, v in R.views
    )


def inside(R, r, K):
    """這個物件看得到的地方，在不在他說不能動的那幾張圖上。"""
    if K.get("sheets"):
        return any(n in K["sheets"] for n, *_ in R.printed(r))
    return any(within(R, g, r["space"], r["x"], r["y"]) for g in K.get("figs", ()))


def spare(R, q):
    """要改的裡面，在他說不能動的圖上的，拿掉並記下來。"""
    q["held"] = []
    for K in q.get("keep", []):
        if not (K.get("sheets") or K.get("figs")):
            continue
        no = {t for t in dict.fromkeys([*(d[0] for d in q["do"]), *q.get("ents", [])]) for r in R.tagged(t.lstrip("#"))[:1] if inside(R, r, K)}  # fmt: skip
        if no:
            q["held"] += [t for t in sorted(no) if t not in q["held"]]
            q["do"] = [d for d in q["do"] if d[0] not in no]
            q["ents"] = [t for t in q.get("ents", []) if t not in no]
            if q.get("also"):
                q["also"] = {k: M for k, L in q["also"].items() if (M := [t for t in L if t not in no])}
    if q["held"] and not (q["do"] or q["ents"]) and not q["ask"]:
        q["ask"] = f"要改的（{'、'.join(q['held'][:4])}）都在他說不能動的地方，還是要改嗎？"


def grade(t):
    """一個東西接出去的坡度：{接到誰: 坡度}。"""
    return {q["to"]: q["slope"] for q in t["next"] if "to" in q and q["slope"] is not None}


def broken(A, B, q, hit, also, loose):
    """改完以後，他說不能動的有沒有動到。A、B 是改之前、改之後；hit、also、loose 是這一件改的、跟著改的、沒有人交代的（圖上的編號）。回傳要說的話。"""
    import things

    out = []
    row = lambda h: next(iter(B.tagged(h.split("/")[-1]) or A.tagged(h.split("/")[-1])), None)
    tag = lambda L: "、".join(dict.fromkeys("#" + h.split("/")[-1] for h in L[:6])) + (f" 等 {len(L)} 個" if len(L) > 6 else "")  # fmt: skip
    for K in q.get("keep", []):
        if K.get("all"):
            if L := [*also, *loose]:
                out.append(f"他說「{K['say']}」，可是還動了 {tag(L)}")
        elif K.get("sheets") or K.get("figs"):
            if L := [h for h in (*hit, *also, *loose) if (r := row(h)) and inside(B, r, K)]:
                out.append(f"他說「{K['say']}」，可是動到那裡的 {tag(L)}")
        else:
            P, Q = ({t["name"]: t for t in book(R)["things"]} for R in (A, B))
            mine = {t["name"] for h in (*hit, *also, *loose) for R in (A, B) for t, _ in things.whose(book(R), "#" + h.split("/")[-1])}  # fmt: skip
            # 接在兩頭的也要看：B2 的溝底改了，變的是 B1a 到 B2 那一段的坡度
            mine |= {n for n, t in P.items() if any(x in mine for x in grade(t))}
            for n in sorted(set(K.get("things") or mine) & set(P) & set(Q)):
                a, b = P[n], Q[n]
                if K.get("sort") == "位置" or not K.get("sort"):
                    if a["x"] is not None and b["x"] is not None and math.hypot(a["x"] - b["x"], a["y"] - b["y"]) * (B.k or 1) > 0.001:  # fmt: skip
                        out.append(f"他說「{K['say']}」，可是 {n} 的位置動了")
                for k in dict.fromkeys([*a["values"], *b["values"]]):
                    if K.get("sort") and sort_of(k) != K["sort"]:
                        continue
                    x, y = (sorted({v["raw"] for v in t["values"].get(k, ())}) for t in (a, b))
                    if x != y:
                        out.append(f"他說「{K['say']}」，可是 {n} 的{k or '數字'}從 {'、'.join(x) or '沒有'} 變成 {'、'.join(y) or '沒有'}")  # fmt: skip
                if K.get("sort") == "坡":
                    for to, i in grade(b).items():
                        if (j := grade(a).get(to)) is not None and abs(i - j) > 5e-4:
                            out.append(f"他說「{K['say']}」，可是 {n} 到 {to} 算出來從 {j:.2%} 變成 {i:.2%}")
    return list(dict.fromkeys(out))


def more(R, q):
    """「B2 的溝底」還寫在哪：names 認得的那幾處以外，圖說從別的表、別張圖找到的同一個數字。回傳 [(編號, 圖上的寫法)]。"""
    if not q.get("node"):
        return []
    have, out = {h for h, _ in q["src"]}, []
    for t in book(R)["things"]:
        if t["name"] != q["node"]:
            continue
        for v in (v for L in t["values"].values() for v in L if v["v"] is not None and abs(v["v"] - q["v"]) < 1e-9):
            H = [h.lstrip("#") for h in v["src"]]
            if set(H) & have:  # 至少有一處一樣，才是同一個數字，不是剛好一樣大
                for h in H:
                    text = next((r["text"] for r in R.tagged(h) if r["text"]), "")
                    if h not in have and (raw := next((x for x in re.findall(rf"{START}{NUM}", clean(text)) if abs(val(x) - q["v"]) < 1e-9), None)):  # fmt: skip
                        have.add(h)
                        out.append((h, raw))
    return out


# ---- 搬、換一種、沒有代號的 ----
def rows_of(R, t):
    """這個東西畫在哪幾個物件上（編號）。"""
    L = [h for *_, h in t["all"]] if t["all"] else [t["obj"]] if t["obj"] else []
    return [h for h in dict.fromkeys(L) if h]


def seats(R, tags):
    """這些物件印在哪一張、是那一張的第幾列。"""
    import marks

    ids = {r["id"] for h in tags for r in R.tagged(h.lstrip("#"))[:1]}
    S = next(iter(marks.homes(R, [{"id": i} for i in ids])), None) if ids else None
    return S, [i for i, (r, _) in enumerate(S.rows) if r["id"] in ids] if S else []


def each(R, t, what=""):
    """這個東西的每一個，變成讓他選的選項。"""
    import marks

    out = []
    for h in rows_of(R, t)[:8]:
        S, I = seats(R, [h])
        if S:
            o = marks.option(R, S.name, I[:1])
            out.append(o | {"say": f"{t['name']} {what}{h}　{o['say']}", "ents": [h]})
    return out


def find(R, q, h, say):
    """搬東西、換一種、「主臥的窗」：認得的話把 q 填好，回傳 (哪一張, 第幾列)；不是這三種回傳 None。"""
    T = mentioned(R, say)
    if h.get("shift"):
        L = [t for t in T if rows_of(R, t)]
        if len(L) == 1 and len(rows_of(R, L[0])) == 1:
            return seats(R, rows_of(R, L[0]))
        O = [o for t in L[:4] for o in each(R, t)]
        if not O:
            return None
        q["ask"], q["opts"] = f"要搬的是哪一個？圖上有 {len(O)} 個都像", O[:8]
        S = seats(R, O[0]["ents"])[0]
        return S, []
    if m := re.search(rf"({CODE})\s*(?:全部|全都|都|也|這[個種]|那[個種])*\s*(?:{SAME})\s*({CODE})\s*(?:那[種樣款]|這[種樣款]|[型款]|的?(?:規格|型式|形式|樣式|尺寸|做法))", clean(trad(say))):  # fmt: skip
        a, b = (next((t for t in T if clean(t["name"]) == m[i]), None) for i in (1, 2))
        if a and b and a["kind"] == b["kind"] and rows_of(R, a):
            raw = lambda t, k: t["values"][k][0]["raw"] if t["values"].get(k) else ""
            K = [k for k in dict.fromkeys([*a["values"], *b["values"]]) if k and raw(a, k) != raw(b, k) and not re.search(r"樓$|層$|合計|小計|數量|位置|備註|坐標|座標", k)]  # fmt: skip
            q["turn"] = {"from": a["name"], "to": b["name"], "n": len(rows_of(R, a)), "diff": [[k, raw(a, k), raw(b, k)] for k in K]}  # fmt: skip
            q["to"] = ""
            if len(rows_of(R, a)) > 1 and not re.search(r"全部|全都|都|所有|每一?[個樘扇]", clean(trad(say))):
                q["ask"], q["opts"] = (
                    f"圖上有 {len(rows_of(R, a))} 個 {a['name']}，要換的是哪一個？還是全部？",
                    each(R, a),
                )
                return seats(R, rows_of(R, a))[0], []
            return seats(R, rows_of(R, a))
    if not T and (L := around(R, say)):
        import marks

        aim = abs(val(h["to"])) * UNIT.get(h.get("unit"), 1) if re.fullmatch(rf"[φΦ⌀]?{NUM}", h.get("to") or "") else 0
        same = lambda t: aim and any(abs(v["v"] * k - aim) < 1e-6 * aim for K, V in t["values"].items() if sort_of(K) in ("寬", "高", "徑", "深") for v in V if v["v"] for k in (1, 0.01, 0.001))  # fmt: skip
        done = [x for x in L if same(x[1])]  # 「加大到 2.4 公尺」：本來就是 2400 的，不是他要改的
        L = [x for x in L if x not in done] or L
        q["opts"] = []
        for d, t, tag, w in L[:5]:
            S, I = seats(R, [tag])
            if S:
                o = marks.option(R, S.name, I[:1])
                size = "、".join(
                    f"{k} {v[0]['raw']}" for k, v in t["values"].items() if sort_of(k) in ("寬", "高", "徑", "深")
                )
                o |= {"say": f"{t['name']}（{size + '；' if size else ''}離「{w}」{d:.1f} m）", "ents": [tag]}
                q["opts"].append(o)
        if q["opts"]:
            q["ask"] = (
                f"他沒有說代號。{L[0][3]}的{L[0][1]['kind']}"
                + ("是這幾個，是哪一個？" if len(q["opts"]) > 1 else "，是指這個嗎？")
                + (
                    f"（{'、'.join(dict.fromkeys(x[1]['name'] for x in done))} 本來就是 {h['to']}{h.get('unit', '')}）"
                    if done and L != done
                    else ""
                )
            )
            q["to"] = ""
            return seats(R, q["opts"][0]["ents"])[0], []
    return None


def common(a, b, n=2):
    """兩段字裡最長的一段一樣的字，至少 n 個字。"""
    return max((a[i:j] for i in range(len(a)) for j in range(i + n, len(a) + 1) if a[i:j] in b), key=len, default="")


def around(R, say):
    """「二樓主臥的窗」：[(幾公尺, 東西, 編號, 旁邊寫的字)]，近的在前。"""
    D, t = book(R), clean(trad(say))
    kinds = {k for q in D["things"] if (k := q["kind"]) and k != "設計數字" and rows_of(R, q)}
    kind = max(
        (k for k in kinds if re.search(rf"(?:的|那[個扇道]|旁邊?的?|[\u4e00-\u9fff]){k}", t)), key=len, default=""
    )
    if not kind:
        return []
    figs = [
        (len(w), g) for g in D["figs"] if (w := common(re.sub("平面|立面|剖面|圖", " ", clean(trad(g["name"]))), t))
    ]
    figs = [g for n, g in figs if n == max(n for n, _ in figs)]
    said = " ".join(re.split(kind, t)[:1])  # 「主臥的窗加大」：在「窗」前面講的才是地方
    for g in figs:
        said = said.replace(common(clean(trad(g["name"])), said), " ")
    into = lambda sp, x, y: any(within(R, g, sp, x, y) for g in figs) if figs else x is not None
    two = list(
        dict.fromkeys(
            said[i : i + 2] for i in range(len(said) - 1) if re.fullmatch(r"[\u4e00-\u9fff]{2}", said[i : i + 2])
        )
    )[:12]
    P = []
    for r in R.rows(f"vis = 1 and length(text) < 24 and kind in ('TEXT', 'MTEXT', 'ATTRIB') and ({' or '.join(['text like ?'] * len(two))}) limit 400", *(f"%{w}%" for w in two)) if two else ():  # fmt: skip
        x = clean(trad(r["text"]))
        if (w := re.search(r"[\u4e00-\u9fffA-Z0-9-]*", common(x, said))[0]) and into(r["space"], r["x"], r["y"]):
            P.append((len(w), -len(x), x, r))
    if not P:
        return []
    top = max(p[:2] for p in P)  # 「主臥」：圖上有「主臥室」也有「主臥浴室」，短的那個比較像
    P = [(w, r) for *n, w, r in P if tuple(n) == top]
    if len(P) > 6:
        return []
    out = []
    for q in D["things"]:
        if q["kind"] != kind:
            continue
        for x, y, h in q["all"] or [[q["x"], q["y"], q["obj"]]]:
            if h and x is not None and into(q["space"], x, y):
                if L := [
                    (math.hypot(x - r["x"], y - r["y"]) * (R.k or 1), w) for w, r in P if r["space"] == q["space"]
                ]:
                    out.append((min(L)[0], q, h, min(L)[1]))
    out.sort(key=lambda x: x[0])
    out = [x for x in out if x[0] <= max(3 * out[0][0], 3)] if out else []
    told = [x for x in out if any(x[3] in clean(trad(v["raw"])) for k, L in x[1]["values"].items() if "位置" in k or "空間" in k for v in L)]  # fmt: skip
    return told or out  # 門窗表上寫了「位置：主臥室」的，照表


def who(R, tag):
    """這個編號叫什麼：「B1（陰井）」。"""
    import things

    t = next((t for t, _ in things.whose(book(R), tag) if t["kind"] != "設計數字"), None)
    return f"{t['name']}{'（' + t['kind'] + '）' if t['kind'] else ''}" if t else ""


def hug(R, r):
    """框住這個東西，連同接在它上面的線頭：陰井旁邊的管線，頭離井壁還有一點點，不一起拉就斷開了。"""
    b = [r["x0"], r["y0"], r["x1"], r["y1"]]
    size = max(b[2] - b[0], b[3] - b[1], 1e-6)
    g = [b[0] - size / 2, b[1] - size / 2, b[2] + size / 2, b[3] + size / 2]
    P = [(b[0], b[1]), (b[2], b[3])]
    for o in R.rows("space = 'Model' and vis = 1 and kind in ('LINE', 'LWPOLYLINE', 'POLYLINE') and ref is null and parent is null and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ? and id != ? limit 400", g[2], g[0], g[3], g[1], r["id"]):  # fmt: skip
        if o["n"] and max(o["x1"] - o["x0"], o["y1"] - o["y0"]) > size:  # 比它長的才是接上來的線
            G = R.seg(o)
            P += [
                (float(x), float(y))
                for x, y in (*G[:, :2].tolist(), *G[:, 2:].tolist())
                if g[0] <= x <= g[2] and g[1] <= y <= g[3]
            ]
    w = 0.02 * size
    return min(p[0] for p in P) - w, min(p[1] for p in P) - w, max(p[0] for p in P) + w, max(p[1] for p in P) + w


def plan(R, q, h, S, I):
    """搬多少、怎麼搬。只有指到一個東西的時候才寫得出 stretch 那一行。"""
    d, k = h["shift"], R.k or 1
    g = lambda v: f"{v:.10g}"
    q["move"] = {"dx": d["dx"], "dy": d["dy"], "say": f"往{d['way']} {g(abs(d['dx'] or d['dy']))} m"}
    r = (
        next((S.rows[i][0] for i in I if S.rows[i][0]["space"] == "Model" and S.rows[i][0]["x0"] is not None), None)
        if S
        else None
    )
    if r and len(I) == 1:
        b = ",".join(f"{v:.4f}".rstrip("0").rstrip(".") for v in hug(R, r))
        q["move"]["who"] = who(R, R.tag(r))
        q["move"]["how"] = f'stretch("{b}", {g(d["dx"] / k)}, {g(d["dy"] / k)})'


def cards(R, q, most=3):
    """提到的東西整張卡片，拿不準的時候附上。"""
    import things

    T = mentioned(R, q.get("said") or q.get("say", ""))
    if not T and not q.get("opts"):
        for e in q.get("ents", [])[:3]:
            T += [t for t, _ in things.whose(book(R), e) if t not in T]
    out = []
    for t in [t for t in T if t["kind"] != "設計數字"][:most] or T[:most]:
        L = things.tell_one(R, t)
        out += [("   ｜" if i else "   ┌ ") + x.strip()[:260] for i, x in enumerate(L[:12])]
    return out
