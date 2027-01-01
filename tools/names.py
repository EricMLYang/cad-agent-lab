"""圖上每個數字叫什麼：「西入池口的溝底是 102.35，寫在四個地方」。

別人說「孔口改 10 公分」，要先知道圖上哪幾個數字是孔口。名字從三個地方來：
    領域包認得的（陰井 B2 的溝底、池子的滿水位），縱斷面、坐標表、平面都算
    字自己講的：「西入池口 寬 0.40 m／溝底 EL.102.35」
    表格的列名和欄名：「溢洪口」那一列的「寬 3.00」
哪一行的圖都一樣，不用設定。找到好幾個都像的，全部回傳，由問的人決定，這裡不猜。"""

import math, re, unicodedata

from han import trad

BIG = 30e6  # 攤開成 DXF 比這大的檔，縱斷面和坐標表不逐個對
TEXTS_ = ("TEXT", "MTEXT", "ATTRIB")
FLAT = str.maketrans(
    {"，": "\ue000", "−": "-", "″": '"', "′": "'", "’": "'"} | dict.fromkeys("Φ⌀∅Øø", "φ")
)  # 同一個意思的寫法，換成同一個


def clean(t):
    """寫法統一：全形變半形、⌀ 和 Ø 都是 φ、英呎英吋用 ' 和 "。中文的逗號留著：變成半形的話，「寬 200，150 厚」會看成二十萬。"""
    t = unicodedata.normalize("NFKC", (t or "").translate(FLAT)).replace("\ue000", "，")
    return re.sub(r"(?<=\d)''", '"', re.sub(r"[ \t　]+", " ", t)).strip()


FEET = r"""[-+±]?(?:\d+'(?:\s*-?\s*\d+(?:\s+\d+/\d+|\.\d+)?")?|\d+(?:\s+\d+/\d+|\.\d+|/\d+)?")"""  # 10'-6"、4 1/2"


def feet(t):
    """英呎英吋換成公尺：10'-6"、4 1/2"。"""
    t = t.lstrip("+±-")
    f, i = t.split("'", 1) if "'" in t else ("", t)
    n = lambda s: sum(float(a) / float(b or 1) for a, b in re.findall(r"(\d+(?:\.\d+)?)(?:/(\d+))?", s))
    return n(f) * 0.3048 + n(i) * 0.0254


DIGITS = r"(?:(?<!\()\d{1,3}(?:,\d{3})+(?!\d|,\d)(?:\.\d+)?|\d+(?:\.\d+)?)"  # 1200、1,200、22.70；(300,150) 是坐標，不是三十萬
NUM = rf"[-+±]?{DIGITS}"
START = r"(?<!\d)(?<![^A-Za-z]\.)(?<!^\.)(?<![Nn][Oo]\.)"  # 放在數字前面：不是別的數字的後半段。EL.102.06 的點是縮寫，數字從 102 開始；No.3 是編號
val = lambda x: float(re.sub(r"[,+±\s]", "", x))


def style(v, raw, n=0):
    """數字照圖上原本的寫法寫：幾位小數、有沒有千分位、前面有沒有 +。"""
    n = max(n, len(raw.partition(".")[2]))
    s = f"{abs(v):,.{n}f}" if "," in raw else f"{abs(v):.{n}f}"
    zero = not re.search("[1-9]", s)
    return ("±" if raw[0] == "±" and zero else "-" if v < 0 and not zero else "+" if raw[0] in "+±" else "") + s


SAME = r"改成|改為|改到|換成|換為|變成|修正為|更正為|調整為|訂為|應為|應該是|應改為|should be|change(?:d)? to|to|->|→|=>|改|換"
UNIT = {"公尺": 1, "m": 1, "公分": 0.01, "cm": 0.01, "公釐": 0.001, "mm": 0.001}
LIKEWISE = r"[，,、\s]*(?:的?(?:做法|作法|形式|型式|尺寸|畫法|格式|樣式|規格|寫法))?\s*(?:比照|參照|參考|依照|照(?!片|明)|同(?!時|意|一)|跟|和(?=.{1,20}一樣))\s*(?=.)"  # 「E6 也加集水井，做法同 E7」：後面是照誰的


CODE = r"[A-Z]{1,3}-?\d{1,3}[a-z]?(?![\d.A-Za-z])"
STA = r"\d+[Kk]\+\d{3}(?:\.\d+)?"  # 樁號
SORT = (  # 數字前後的字，說的是哪一種量。圖上和話裡講法不同，種類一樣就算同一種
    ("高程", r"(?i:\bE\.?L\b|\bI\.?L\b|\bG\.?L\b|\bF\.?L\b)|標高|高程|底高|頂高|水位|[底頂面]$"),
    ("徑", r"徑|[φΦ⌀∅]|\bD$"),
    ("坡", r"坡|斜率|\b[Si]\s*$"),
    ("寬", r"寬|\b[WB]\s*$"),
    ("厚", r"厚|\bt\s*$"),
    ("深", r"深"),
    ("長", r"長|\bL\s*$"),
    ("高", r"高|\bH\s*$"),
    ("距", r"間距|中距|@$"),
)
LONG = {"徑": "直徑", "寬": "寬度", "厚": "厚度", "深": "深度", "長": "長度", "高": "高度", "坡": "坡度", "距": "間距"}


def sort_of(w):
    """這幾個字說的是哪一種量。提到兩種的，看最後面、最靠近數字的那一個：「溝淨寬、壁厚」是厚。"""
    L = [(max(m.end() for m in M), -i, k) for i, (k, p) in enumerate(SORT) if (M := list(re.finditer(p, w)))]
    return max(L)[2] if L else ""


NAME = r"[\u4e00-\u9fff]{2,}|^[A-Z]{1,3}-?\d{1,3}[a-z]?$|^(?!EL$|GL$|IL$|FL$)[A-Z]{2,4}$"  # 東西的名字：兩個字以上的詞、A2 這種代號、PC 這種簡稱


BARE = r"(?:淨|外|內|總|全|最大|最小|設計|現況|完成)*(?:[寬高長深厚徑距坡]度?|直徑|內徑|外徑|孔徑|管徑|間距|中距|標高|高程|地面高?|[溝管井孔渠底頂][底頂]高?程?)"  # 只是在說哪一種量，不是東西的名字


def spoken(text):
    """一段字裡每個數字叫什麼：「西入池口 寬 0.40 m／溝底 EL.102.35」→ 西入池口的寬、西入池口的溝底。
    回傳 [{"who", "sort", "sym", "raw", "unit"}]；看不出是誰的 who 是空的。"""
    t = re.sub(r"(?i)(?<![a-z])([EIGF])\.?L\.?\s*[=:]?\s*(?=[+±-]?\d)", r" \1L ", clean(trad(text or "")))
    if re.fullmatch(r"[A-Za-z][A-Za-z ./&-]*[ -]\d{1,3}|[\u4e00-\u9fff]{1,6} ?\d{1,2}", t) and not sort_of(
        re.sub(r"\d+$", "", t).strip()
    ):
        return []  # OUTFALL 1、LOT 12、陰井 3：是第幾個，不是多少
    t = re.sub(FEET, "▯", t)  # 英呎英吋不拆開讀，照字面換
    out, who = [], ""
    named_ = lambda L: [w for w in L if re.search(NAME, w) and not re.fullmatch(BARE, w)]
    for part in re.split(r"[\n；;。]|[，、,](?!\d)", t):
        at = 0
        for m in re.finditer(
            rf"([φΦ⌀∅]|(?<![A-Za-z])D(?=\d))?(?<![\d.A-CE-Za-z+])(?<![A-Za-z]D)({NUM})\s*(公尺|公分|公釐|cm|mm|m(?![a-z²³23])|%)?(?![A-Za-z])",
            part,
        ):
            before = part[at : m.start()]
            left = re.sub(r"[=:：~～@(（×xX*+-]+\s*$", "", before).strip()
            at = m.end()
            if m[2][0] in "+-±" and re.match(r"[A-Za-z0-9]", part[max(0, m.start(2) - 1) :]):
                continue  # A-01、0K+020
            high = re.search(r"\b[EIGF]L\s*$", left)
            # 「10cm厚」：說是哪一種的字在後面。「30cm 高 50cm」的高是下一個數字的
            tell = re.match(r"\s*([厚寬高深長])(?!\s*度?\s*[=:：]?\s*\d)", part[m.end() :]) if m[3] != "%" else None
            W = [w for w in re.split(r"\s+", re.sub(r"\b[EIGF]L\b", " ", left)) if w]
            name, tail = named_(W), W[-1] if W else ""
            kind = (
                tell[1]
                if tell
                else "距"
                if re.search(r"@\s*$", before)
                else "高程"
                if high
                else sort_of(left)
                or ("徑" if m[1] else "")
                or ("坡" if m[3] == "%" else "")
                or ("高程" if m[2][0] in "+-±" and "." in m[2] else "")
            )
            if name and (len(name) > 1 or not who or name[-1] != tail):  # 前面是東西，最後那個詞是量；有代號的連代號
                who = " ".join(dict.fromkeys([name[0], *(w for w in name[1:] if re.fullmatch(CODE, w))]))
            out.append(
                {
                    "who": who,
                    "label": tell[1] if tell else tail,
                    "sort": kind,
                    "sym": m[1] or "",
                    "raw": m[2],
                    "unit": (m[3] or "").lower(),
                }
            )
        if at == 0 and not who:  # 「排放孔口」自己一行，數字在下一行
            who = next(iter(named_(re.split(r"\s+", part.strip()))), "")
    return out


def tabular(T):
    """這些格子是不是真的表格：一格通常只有一兩個字。平面圖的邊界加幾條長線也圍得出格子，裡面散著十幾個字，那不是表格。"""
    n = [len(ids) for ids in T["cells"].values() if ids]
    return bool(n) and sum(k > 4 for k in n) <= 0.2 * len(n)


def grid(R, r):
    """這個字在哪張表的第幾列、第幾欄：(表, 列, 欄)；不在表格裡就是 None。"""
    from read import Lost as Gone

    keep = R.__dict__.setdefault("_grid", {})
    if r["id"] not in keep:
        keep[r["id"]] = None
        try:
            T = R.table(R.tag(r))
        except (Gone, ValueError, IndexError):
            return None
        if not tabular(T):
            keep |= {h: None for ids in T["cells"].values() for h in ids}
            return None
        for at, ids in T["cells"].items():  # 一次把整張表記起來
            i, j = map(int, at.split(","))
            keep |= {h: (T, i, j) for h in ids}
    return keep[r["id"]]


def cell(R, r):
    """表格裡的一格叫什麼：(同一列左邊第一個有字的, 這一欄最上面有字的)。"""
    if not (g := grid(R, r)):
        return "", ""
    T, i, j = g
    word = lambda c: bool(re.search(r"[\u4e00-\u9fff]|[A-Za-z]{1,3}-?\d", c))
    row = next((c for c in T["rows"][i][:j] if word(c)), "")
    head = next((q[j] for q in T["rows"][:i] if j < len(q) and word(q[j])), "")
    return clean(trad(row)).strip(), clean(trad(head)).strip()


def labels(R):
    """圖上短的、不是數字的字：(裡面有哪些代號, {名字: [物件…]})。"""
    if "_labels" not in R.__dict__:
        codes, L = set(), {}
        for r in R.rows(
            "text is not null and vis = 1 and kind in ('TEXT', 'MTEXT', 'ATTRIB', 'MULTILEADER', 'LEADER') and n > 0 and length(text) between 2 and 60 limit 30000"
        ):
            w = clean(trad(r["text"])).strip()
            codes.update(re.findall(CODE, w))
            if len(w) <= 20 and r["kind"] in ("TEXT", "MTEXT") and not re.search(r"\d\.\d|^[\d.,+-]+$", w):
                L.setdefault(w, []).append(r)
        R._labels = codes, L
    return R._labels


def lane(R, r):
    """表格裡這個名字的那一列（它是列名），或那一欄（它是欄名）的數字，各叫什麼。不在表格裡就是空的。"""
    if not (g := grid(R, r)):
        return []
    out = []
    for at, ids in g[0]["cells"].items():
        i, j = map(int, at.split(","))
        if i == g[1] and j > g[2] or j == g[2] and i > g[1] and g[2] > 0:
            for c in R.rows(f"id in ({','.join(map(str, ids))}) and text is not null"):
                x = clean(trad(c["text"]))
                head = cell(R, c)[1 if i == g[1] else 0]
                for q in spoken(x) if len(x) <= 24 else []:
                    out.append(
                        {
                            **q,
                            "sort": q["sort"] or sort_of(head),
                            "head": head,
                            "id": c["id"],
                            "tag": R.tag(c),
                            "bare": bool(re.fullmatch(rf"[φΦ⌀∅]?\s*{NUM}\s*[a-z²%]*", x)),
                        }
                    )
    return out


def piled(L):
    """分成好幾個單行文字寫的同一個標註：最上面「陰井 B2」，下面「溝底 22.72」，再下面「井頂 24.10」。
    L 是 [(哪一張, 左邊的 x, 中間的 x, y, 字高, 字)]，回傳 {第幾個: 代號是第幾個}。
    字一樣高、靠左或置中對齊、一行接一行才算；中間隔著別的句子，就不是同一個標註。"""
    from things import owns

    spot, head, good = {}, set(), []
    for i, (w, x, c, y, h, t) in enumerate(L):
        t = t.strip()
        if not h or not t or "\n" in t or len(t) > 40:
            continue
        o = owns(t)
        if len(o) == 1 and o[0][2] and not re.match("[EGFI]L", o[0][0]):  # EL-350 是標高，不是代號
            head.add(i)
        elif o or not (
            any(len(q["label"]) > 1 or q["sort"] for q in spoken(t)) if re.search(r"\d", t) else len(clean(t)) <= 8
        ):
            continue
        else:
            good.append(i)
        for k, v in (("左", x), ("中", c)):
            spot.setdefault((w, k, round(v / h)), []).append(i)
    up = {}
    for i in good:
        w, x, c, y, h, _ = L[i]
        N = {
            j
            for k, v, n in (("左", x, 1), ("中", c, 2))
            for d in (-1, 0, 1)
            for j in spot.get((w, k, round(v / h) + d), ())
            if 0 < L[j][3] - y < 2.4 * h and abs(L[j][n] - v) < 0.5 * h and abs(L[j][4] - h) < 0.1 * h
        }
        if N:
            up[i] = min(N, key=lambda j: L[j][3])
    out = {}
    for i in good:
        j = i
        while j in up:  # 一定越走越上面，不會繞圈
            j = up[j]
        if j in head and re.search(r"\d", L[i][5]):
            out[i] = j
    return out


def piles(R):
    """{第幾列字: 它上面寫著代號的那一列}。"""
    if "_piles" not in R.__dict__:
        T = R.rows(
            "kind in ('TEXT', 'MTEXT') and vis = 1 and n > 0 and h > 0 and x0 is not null and text is not null and abs(coalesce(rot, 0)) < 1 limit 30000"
        )
        D = piled([((r["space"], r["ref"]), r["x0"], (r["x0"] + r["x1"]) / 2, r["y0"], r["h"], r["text"]) for r in T])
        R._piles = {T[i]["id"]: T[j] for i, j in D.items()}
    return R._piles


def facts(R):
    """整套圖上「誰的什麼是多少」：引線和標示裡的字自己講的；自己沒有講是誰的，看上面寫代號的那一行，再看正上方那一行。
    長的說明不算，那些是在講別的事。"""
    if "_facts" in R.__dict__:
        return R._facts
    out = []
    T = R.rows(
        "text is not null and vis = 1 and kind in ('TEXT', 'MTEXT', 'ATTRIB', 'MULTILEADER', 'LEADER') and n > 0 limit 30000"
    )
    up = {}
    for r in T:  # 左邊對齊、疊在一起的幾行字
        if (
            r["kind"] in TEXTS_
            and r["h"]
            and not re.search(r"\d\.\d", r["text"])
            and re.search(NAME, clean(trad(r["text"])))
        ):
            up.setdefault((r["space"], round(r["x0"] / r["h"])), []).append(r)
    for r in T:
        t = r["text"].strip()
        if len(t) > 60 or not re.search(r"\d", t):
            continue
        L = spoken(t)
        if (j := piles(R).get(r["id"])) and not any(q["who"] for q in L):
            L = [{**q, "who": clean(trad(j["text"])).strip()} for q in L]
        if r["h"] and any(not q["who"] for q in L):
            k = round(r["x0"] / r["h"])
            near = [
                u
                for d in (-1, 0, 1)
                for u in up.get((r["space"], k + d), [])
                if 0 < u["y0"] - r["y0"] < 2.4 * r["h"] and abs(u["x0"] - r["x0"]) < 0.8 * r["h"]
            ]
            w = clean(trad(min(near, key=lambda u: u["y0"])["text"])).strip() if near else ""
            L = [q if q["who"] else {**q, "who": w or (q["label"] if len(q["label"]) > 1 else "")} for q in L]
        out += [{**q, "id": r["id"], "tag": R.tag(r)} for q in L]
    R._facts = out
    return out


def common(a, b):
    """兩段字最長有幾個字一樣。只比中文詞和英文單字，數字、單位、標點不算。
    英文要整個字一樣，或前面五個字母以上一樣（MANHOLE、MANHOLES）：CLEARANCE 和 change 都有 AN，不算像。"""
    B = {w.lower() for w in re.findall(r"[A-Za-z]{2,}", b)}
    head = lambda w, x: next((i for i, (p, q) in enumerate(zip(w, x)) if p != q), min(len(w), len(x)))
    return max(
        [
            k
            for w in re.findall(r"[\u4e00-\u9fff]{2,}", a)
            for k in range(len(w), 1, -1)
            if any(w[i : i + k] in b for i in range(len(w) - k + 1))
        ]
        + [
            len(w) if w in B else max((h for x in B if (h := head(w, x)) >= 5), default=0)
            for w in map(str.lower, re.findall(r"[A-Za-z]{2,}", a))
        ],
        default=0,
    )


def others(R, w, mine):
    """圖上還有哪些東西的名字也有這幾個字：話裡說「排水溝」，圖上有東側、西側兩條，就不能自己挑。"""
    if "_names" not in R.__dict__:
        R._names = {q["who"] for q in facts(R) if q["who"]} | {
            clean(trad(r["text"])).strip()
            for r in R.rows(
                "text is not null and vis = 1 and kind in ('TEXT', 'MTEXT', 'ATTRIB') and length(text) between 2 and 12 limit 30000"
            )
            if not re.search(r"\d", r["text"])
        }
    return [n for n in R._names if w in n and not any(n in m or m in n for m in mine)]


def wanted(t, h):
    """他講的是哪一種量：寬、深、高程……看數字前面最後講到的那一個。"""
    w = re.sub(rf"(?:{SAME}).*$|請?由?\s*(?<![A-Za-z\d.+-]){NUM}.*$", "", t).strip()
    return sort_of(w) or ("徑" if re.match("[φΦ⌀∅]", h.get("to") or "") else "")


def told(R, say, h, where=False):
    """不靠領域包，照圖上的字找「誰的什麼」。回傳跟 named() 一樣的寫法，同樣的數字算同一件；找不到就是空的。
    只對到半個名字、圖上又有別的也這樣叫的，"rivals" 會列出來：那就要問，不能自己挑。
    where：他沒說要改成多少，只是要知道他在講哪裡，名字和哪一種量都要對得上才算。"""
    t = clean(trad(re.split(LIKEWISE, say)[0]))
    want = wanted(t, h)
    new, old = re.search(NUM, h.get("to") or ""), re.search(NUM, h.get("was") or "")
    if re.search(FEET, clean(h.get("to") or "")) or not (new or h.get("step") or where and want):
        return []
    u = UNIT.get(h.get("unit"), 0)
    aim = val(new[0]) * (u or 1) if new else None
    from pages import short

    page = {clean(short(s["name"])) for s in R.sheets}  # 「D-02 欄杆高度」：D-02 是哪一張，不是東西的代號
    codes = [c for c in dict.fromkeys(re.findall(CODE, t)) if c in labels(R)[0] and c not in page]
    sta = {x.upper() for x in re.findall(STA, t)}

    def who(w):
        """這個名字跟話裡講的像不像：代號、樁號對上最準；「E6～E7」是在講一段，差一點。"""
        if sta and (m := re.findall(STA, w)):
            return 12 if sta & {x.upper() for x in m} else 0
        for c in codes:
            if m := re.search(rf"(?<![A-Za-z0-9]){re.escape(c)}(?![0-9A-Za-z])", w):
                span = re.search(r"[~～至到]\s*$", w[: m.start()]) or re.match(r"\s*[~～至到]", w[m.end() :])
                return 7 if span else 12
        return 0 if codes or re.search(CODE, w) and re.search(CODE, t) else min(12, common(w, t))

    F = [(who(q["who"]), {**q, "bare": False}) for q in facts(R) if q["who"]]
    for w, L in labels(R)[1].items():  # 表格：名字對得上的，那一列或那一欄的數字都是它的
        if who(w) >= 2:
            for r in L:
                F += [(who(w), {**q, "who": w}) for q in lane(R, r)]
    F = [(s, q) for s, q in F if s >= 2]
    weak = not F and not codes  # 名字圖上沒有，只有「溝底」這種量對得上：找得到就給他看，但是要問
    if weak:
        F = [
            (common(q["label"], t), {**q, "bare": False}) for q in facts(R) if q["sort"] and common(q["label"], t) >= 2
        ]
    if want:
        F = [(s, q) for s, q in F if q["sort"] == want]
    if h.get("unit") and h["unit"] != "%":  # 他說公分、公尺：講的不是高程，也不是坡度
        F = [(s, q) for s, q in F if q["sort"] not in ("高程", "坡") or want]
    if old:
        was = val(old[0])
        same = lambda q: (
            abs(val(q["raw"]) - was) < 1e-9
            or (
                u
                and any(
                    abs(val(q["raw"]) * k - was * u) < 1e-9
                    for k in ([UNIT[q["unit"]]] if q["unit"] in UNIT else (1, 0.01, 0.001))
                )
            )
        )
        F = [(s, q) for s, q in F if same(q)]
    top = max((s for s, _ in F), default=0)
    F = [
        (s, q) for s, q in F if s == top or not codes and any(w in t for w in bits(q["who"]))
    ]  # 名字整個出現在話裡，或最像的
    out = {}
    for s, q in F:
        k, v, far = UNIT.get(q["unit"], 0), val(q["raw"]), 0
        if new and not old:  # 新的數字跟它差太多，講的不是它
            gap = lambda a, b: abs(math.log(max(abs(a), 1e-9) / max(abs(b), 1e-9)))
            if not k and u:
                k = min((1, 0.01, 0.001), key=lambda x: gap(aim, v * x))
            if (
                not u and q["sort"] in tuple("徑寬厚深長高距") and gap(aim, v * (k or 1)) > 1.2
            ):  # 圖上寫 0.30，他說改 350：講的是公釐
                far = 3
                k = v and min((100, 1000), key=lambda x: gap(aim, v * x)) * 1.0
            if gap(aim, v * (k or 1)) > 1.2 or abs(aim - v * (k or 1)) < 1e-9:
                continue
            k = UNIT.get(q["unit"], 0) or 1 if far else k
        k = k or 1
        g = out.setdefault(
            (round(v * k, 5), q["sort"]),
            {"name": q["sort"], "node": q["who"], "v": v * k, "src": [], "best": 0, "of": set()},
        )
        if (q["tag"][1:], q["raw"]) not in g["src"]:
            g["src"].append((q["tag"][1:], q["raw"]))
        g["of"].add(q["who"])
        g.setdefault("by", {}).setdefault(q["who"], []).append((q["tag"][1:], q["raw"]))
        s += (
            2 * common(q["label"], t)
            + 2 * common(q.get("head", ""), t)
            + 3 * bool(q["bare"] and q["sort"] == want)
            - far
        )
        if s > g["best"]:
            say_ = q["label"] or q.get("head", "")
            g["best"], g["node"], g["name"] = s, q["who"], say_ if len(say_) > 1 and say_ != q["who"] else q["sort"]
    L = sorted(out.values(), key=lambda g: (-g["best"], -len(g["src"])))
    for g in L:
        g["name"] = LONG.get(g["name"], g["name"])
        g["call"] = [g["name"]]
        if weak:
            g["rivals"] = []
        elif not codes and not any(w in t for n in g["of"] for w in bits(n)):
            n = max(g["of"], key=lambda n: common(n, t))
            c = common(n, t)
            part = next((n[i : i + c] for i in range(len(n)) if n[i : i + c].lower() in t.lower()), n)
            if L_ := others(R, part, g["of"]):
                g["rivals"] = L_
    L = [g for g in L if g["best"] == L[0]["best"]]
    if len(L) > 1 and (near := beside(R, t, L)):
        L = near
    if len(L) == 1 and not weak and (two := apart(L[0], t)):
        return two
    if len(L) > 1 and new and not any("rivals" in g and not weak for g in L):
        d = sorted(L, key=lambda g: abs(g["v"] - aim))
        L = d[:1] if abs(d[0]["v"] - aim) * 3 < abs(d[1]["v"] - aim) else d
    return L


def apart(g, t):
    """「入池口的溝底」：圖上有西入池口、北入池口，數字剛好一樣。兩個東西不能當成一個，分開列出來問。他說「兩個」「都」就不用。"""
    if re.search(r"[兩二三四]個|都|各|全部|每|所有|both|all|each", t, re.I):
        return []
    P = {}
    for n in g["of"]:
        for w in bits(n):
            c = common(w, t)
            at = next((i for i in range(len(w)) if c >= 2 and w[i : i + c] in t), None)
            if at and not w[:at].isspace():
                P.setdefault(w[:at], set()).add(n)
    if len(P) < 2 or any(p in t for p in P):
        return []
    out = []
    for p, N in P.items():
        src = list(dict.fromkeys(x for n in N for x in g["by"].get(n, [])))
        out.append(
            {**g, "node": next(w for n in N for w in bits(n) if w.startswith(p)), "of": N, "src": src} | {"rivals": []}
        )
    return out


def beside(R, t, L):
    """「OUTFALL 1 的 INV」：INV 有好幾個，離 OUTFALL 1 這幾個字最近的那一個。差不多近的不算，還是要問。"""
    mine = {w for g in L for n in g["of"] for w in bits(n)}  # 東西自己的名字不算，要另外一個代號
    names_ = [
        r
        for w, Q in labels(R)[1].items()
        if len(w) > 2 and w in t and not any(w in m or m in w for m in mine)
        for r in Q
    ]
    if not names_:
        return []
    D = []
    for g in L:
        P = [r for h, _ in g["src"] for r in R.tagged(h)]
        d = min(
            (
                math.hypot(r["x0"] - q["x0"], r["y0"] - q["y0"])
                for r in P
                for q in names_
                if r["space"] == q["space"] and r["id"] != q["id"] and None not in (r["x0"], q["x0"])
            ),
            default=None,
        )
        if d is not None:
            D.append((d, id(g), g))
    D.sort(key=lambda q: q[:2])
    return [D[0][2]] if D and (len(D) == 1 or D[0][0] * 1.6 < D[1][0]) else []


def which(R, say, h):
    """話裡講的是哪一個數字：領域包認得的名字，加上圖上的字自己講的。兩邊講的是同一件就合起來。"""
    where = not h.get("to") and not h.get("step")
    T, G = thing(R, say, h), told(R, say, h, where)
    want = wanted(clean(trad(re.split(LIKEWISE, say)[0])), h)
    if G and want and T and all(sort_of(q["name"]) not in ("", want) for q in T):  # 領域包認到的是寬，他講的是厚
        T = []
    if len(T) == 1:
        root = lambda h: next((r["parent"] or r["id"] for r in R.tagged(h)), h)  # 圖塊和它裡面的字算同一個
        for g in G:
            if abs(g["v"] - T[0]["v"]) < 1e-6:
                have = {root(x) for x, _ in T[0]["src"]}
                T = [{**T[0], "src": [*T[0]["src"], *(x for x in g["src"] if root(x[0]) not in have)]}]
        return T
    return G if len(G) == 1 or not T else T


bits = lambda w: {x for x in re.split(r"[\s~～、/至到]+", w) if len(x) >= 2}  # 「W7～西入池口」裡的一個一個名字


def twins(R, r, raw):
    """這一處的數字，別的地方也寫了、講的又是同一樣東西：同一個名字、同一種量。回傳 [(編號, 寫法)]。
    名字對不上、只是數字一樣的不在這裡。"""

    alike_ = lambda A, B: any(a == b or min(len(a), len(b)) >= 3 and (a in b or b in a) for a in A for b in B)

    def about(q, c):
        who, kind = q["who"], q["sort"]
        if not who or not kind:
            row, head = cell(R, c)
            who, kind = who or row, kind or sort_of(head) or sort_of(row)
        return bits(who), kind

    eq = lambda x: abs(val(x) - val(raw)) < 1e-9
    mine = [about(q, r) for q in spoken(r["text"]) if eq(q["raw"])]
    if not mine or not mine[0][0]:
        return []
    (who, kind), out = mine[0], []
    for c in R.equal(abs(val(raw))):
        for c in (
            R.rows("parent = ? and kind = 'ATTRIB' and text is not null", c["id"]) if c["kind"] == "INSERT" else [c]
        ):
            t = (c["text"] or "").strip()
            if c["id"] == r["id"] or c["kind"] not in (*TEXTS_, "MULTILEADER", "LEADER") or not c["vis"] or len(t) > 60:
                continue
            own = next((q for q in facts(R) if q["id"] == c["id"] and eq(q["raw"])), None) or next(
                (q for q in spoken(t) if eq(q["raw"])), None
            )
            if own:
                w, k = about(own, c)
                if alike_(who, w) and (k == kind or not k or not kind):
                    out.append((R.tag(c).lstrip("#"), own["raw"]))
    return out


# ---- 有名字的數字：B2 的溝底、孔口直徑 ----
def named(R):
    """圖上認得出是什麼的數字，各寫在哪幾處：[{"name": "底高", "node": "B2", "v": 22.72, "src": [(編號, 圖上的寫法)]}]。看不懂的圖就是空的。"""
    if "_named" in R.__dict__:
        return R._named
    out, same = [], {}
    try:
        import pour

        W = R._water = pour.Water(R.I.path)
        same = W.how.get("same", {})
        for n, L in W.parts.items():
            G = {}
            [G.setdefault(round(q.v, 4), []).append((q.id, q.raw)) for q in L if q.raw and not q.soft]
            out += [{"name": n, "node": "", "v": v, "src": list(dict.fromkeys(H))} for v, H in G.items()]
        for l in W.lines:
            for d in l["nodes"]:
                for k, h in d["src"].items():
                    r = next(iter(R.tagged(h)), None)
                    if (
                        r is not None
                        and k not in ("節點", "樁號")
                        and (m := re.search(NUM, r["text"] or ""))
                        and d.get("name")
                    ):
                        out.append({"name": k, "node": str(d["name"]), "v": val(m[0]), "src": [(h, m[0])]})
    except Exception:  # 不是排水的圖，或數字讀不出來：沒有名字可以對，後面照字找
        pass
    try:
        import number_check as nc

        # 整個檔要再讀一次，大圖要好幾秒：太大的不讀，圖上沒有寫高程的也不用讀
        said = (t for (t,) in R.I.db.execute("select text from obj where text is not null"))
        if R.m.get("plain", R.m["bytes"]) < BIG and any(nc.ANY.search(nc.nfkc(t)) for t in said):
            for (node, kind), L in nc.points(
                nc.Sheet(R.I.path)
            ).items():  # 平面的引線、坐標表、縱斷面、詳圖，同一個點的同一個高程
                G = {}
                for v, _, h in L:
                    for x in v[-1:]:
                        G.setdefault(float(x), []).append((h, x))
                for v, H in G.items():
                    old = next(  # 同一段引線會寫好幾個高程，編號一樣不夠，數字也要一樣
                        (
                            q
                            for q in out
                            if q["node"] == node and abs(q["v"] - v) < 1e-6 and q["src"][0][0] in {h for h, _ in H}
                        ),
                        None,
                    )
                    if old:
                        old["src"] = list(dict.fromkeys([*old["src"], *H]))
                        old["rx"] = nc.HIGH[kind]
                    else:
                        out.append(
                            {"name": kind, "node": node, "v": v, "src": list(dict.fromkeys(H)), "rx": nc.HIGH[kind]}
                        )
    except Exception:
        pass
    for q in out:
        q["call"] = [q["name"]] + [q["name"].replace(k, w) for k, L in same.items() if k in q["name"] for w in L]
    R._named = out
    return out


def thing(R, say, h):
    """這句話講的是哪一個有名字的數字。回傳最像的幾個（同一樣東西算一個），沒有就是空的。"""
    t = clean(trad(say))
    out, dia = [], bool(re.match("[φΦ⌀∅]", h.get("to") or ""))
    for q in named(R):
        if dia and sort_of(q["name"]) != "徑":  # 「孔口改 φ10」：講的是孔徑，不是孔底高
            continue
        if q["node"] and not re.search(rf"(?<![A-Za-z0-9]){re.escape(q['node'])}(?![0-9A-Za-z])", t):
            continue
        s = max(
            2 * len(w) if w in t else max((k for k in range(2, len(w)) if w[:k] in t), default=0) for w in q["call"]
        )
        s = max(s, 2 * len(m[0]) if q.get("rx") and (m := re.search(q["rx"], t)) else 0)
        if (
            h.get("deep")
            and not q["node"]
            and re.fullmatch("[池井溝渠坑]底", q["name"])
            and re.search(rf"[\u4e00-\u9fff]{q['name'][0]}", t)
        ):
            s = max(s, 4)  # 「滯洪池加深 20 公分」：變的是池底
        if not s and not (q["node"] and h.get("to")):
            continue
        s += 4 * bool(q["node"]) + (q["name"][-1] in "寬深長高厚徑" and q["name"][-1] in t)
        if h.get("was"):
            m = re.search(NUM, h["was"])
            if not m or all(m[0] != raw for _, raw in q["src"]) and abs(val(m[0]) - q["v"]) > 1e-6:
                continue
            s += 3
        if h.get("to") and (m := re.search(NUM, h["to"])):
            if abs(q["v"] - val(m[0])) < 1e-9:
                continue  # 已經是這個數字的，不是他要改的
            v = abs(val(m[0])) * (UNIT.get(h.get("unit"), 0) or 1)
            near = min(
                (
                    abs(math.log(max(v * k, 1e-9) / max(abs(q["v"]), 1e-9)))
                    for k in ((1,) if h.get("unit") else (1, 0.01, 0.001))
                ),
                default=9,
            )
            s += (1 if near < 0.8 else -3) + 3 * dia
        out.append((s, q))
    if not out:
        return []
    top = max(s for s, _ in out)
    L = [q for s, q in out if s == top] if top >= 4 else []
    if len(L) > 1 and h.get("to") and (m := re.search(NUM, h["to"])):  # 「B2 改 22.70」：最接近的那一個
        L.sort(key=lambda q: abs(q["v"] - val(m[0])))
        if abs(L[0]["v"] - val(m[0])) * 3 < abs(L[1]["v"] - val(m[0])):
            L = L[:1]
    return L


def write(q, src, h):
    """新的數字照圖上那一處的寫法寫：圖上寫 φ12 cm，他說 0.10，就是 10。回傳 (舊, 新)，算不出來回傳 (舊, None)。"""
    raw = src[1]
    n = len(raw.partition(".")[2])
    k = q["v"] / val(raw) if val(raw) else 1  # 圖上的 1 是幾公尺
    v = None
    if h.get("step"):
        v = q["v"] + h["step"] * (-1 if h["down"] or h["deep"] and re.search("[底頂位面]$", q["name"]) else 1)
    elif h.get("to") and (m := re.search(NUM, h["to"])):
        v = val(m[0])
        if h.get("unit") in UNIT:
            v *= UNIT[h["unit"]]
        elif not 0.4 < abs(v / (q["v"] or 1)) < 2.5:  # 沒說單位：0.12 改 10，講的是公分
            v = min(
                (v * u for u in (1, 0.01, 0.001, 100, 1000)),
                key=lambda x: abs(math.log(max(abs(x), 1e-9) / max(abs(q["v"]), 1e-9))),
            )
    if v is None:
        return raw, None
    x = v / k
    n = max(n, next((d for d in range(5) if abs(round(x, d) - x) < 1e-7), n))
    return raw, style(x, raw, n)


def slopes(R, say):
    """「甲線坡度改 1%」：坡度是兩頭的高程和距離算出來的，只換字會對不起來。
    回傳 [{"say", "ents"}]：好幾段的先問哪一段；只有一段、又知道要多少的，算好動上游或下游各要變成多少（帶 was、to）。"""
    if not re.search(r"坡度|斜率|slope", say, re.I):
        return []
    named(R)
    W, t = R.__dict__.get("_water"), clean(trad(say))
    L = [l for l in (W.lines if W else []) if len(l["nodes"]) > 1]
    L = (
        [l for l in L if l["name"] in t]
        or [
            l
            for l in L
            if any(
                d.get("name") and re.search(rf"(?<![A-Za-z0-9]){re.escape(str(d['name']))}(?![0-9A-Za-z])", t)
                for d in l["nodes"]
            )
        ]
        or L
    )
    out = []
    for l in L:
        N = [d for d in l["nodes"] if d.get("s") is not None and d.get("src", {}).get("溝底")]
        seg = [(a, b) for a, b in zip(N, N[1:]) if b["s"] > a["s"]]
        both = [
            (a, b)
            for a, b in seg
            if all(re.search(rf"(?<![A-Za-z0-9]){re.escape(str(d.get('name')))}(?![0-9A-Za-z])", t) for d in (a, b))
        ]
        for a, b in both or seg:
            i = (a.get("bed2", a["bed"]) - b["bed"]) / (b["s"] - a["s"])
            z0, z1, n = a.get("bed2", a["bed"]), b["bed"], b["s"] - a["s"]
            out.append(
                {
                    "say": f"{l['name']} {a.get('name')}～{b.get('name')}，現在 {i:.2%}（{z0:.2f} 到 {z1:.2f}，{n:.2f} m）",
                    "ents": ["#" + a["src"]["溝底"], "#" + b["src"]["溝底"]],
                    "seg": (a, b, z0, z1, n),
                }
            )
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", t) or re.search(r"1\s*[:/]\s*(\d+(?:\.\d+)?)", t)
    if len(out) == 1 and m:
        a, b, z0, z1, n = out[0]["seg"]
        i = float(m[1]) / 100 if "%" in m[0] else 1 / float(m[1])
        out = [
            {
                "say": f"動{w}：{d.get('name')} 溝底 {z:.2f} 改成 {v:.2f}",
                "ents": ["#" + d["src"]["溝底"]],
                "was": f"{z:.2f}",
                "to": f"{v:.2f}",
            }
            for w, d, z, v in (("下游", b, z1, z0 - i * n), ("上游", a, z0, z1 + i * n))
        ]
    return out
