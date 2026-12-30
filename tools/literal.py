"""照字面找、照字面換：「BEDROOM 2 改成 STUDY」「圖號 02 OF 07 應為 02 OF 08」「CEILING +10'-6" 改成 +10'-0"」。

names.py 認的是「誰的什麼是多少」。這裡不管那是什麼意思，只看他引的字圖上有沒有，再把同一種寫法的那一段換掉：
數字對數字、英呎對英呎、單一個字母對單一個字母，其他的字要一樣。英文的圖、版次、圖名、尺寸都靠這個。
一樣的字有好幾處，或他可能不是在講字（「放流口改成東側」），就問，不自己決定。"""

import difflib, math, re, unicodedata

from han import trad
from names import CODE, DIGITS, FEET, FLAT, LIKEWISE, TEXTS_, cell, clean, common, val

WORDS = (*TEXTS_, "MULTILEADER", "LEADER", "TABLE")
TOK = re.compile(rf"{FEET}|{DIGITS}|[A-Za-z]+|[\u4e00-\u9fff]|\s+|.", re.S)
TO = [
    re.compile(rf"\s*[，,]?\s*(?:{p})\s*[:：]?\s*", re.I)
    for p in (
        r"改成|改為|換成|換為|變成|修正為|更正為|調整為|訂為|應改為|應為|應該是|更名為|改名(?:為|叫|成)|改叫(?:做|作)?|(?:請|應|該|要)?改用|(?:應該|應|該|要|請)(?:寫|叫|稱)(?:為|成|做|作)?|(?:統一|一律)(?:叫|稱|寫)(?:為|成|做|作)?|正確(?:的)?(?:是|為)|should be|->|→|=>",
        r"改(?![用到寬高深長大小善名掉])|換(?![到掉])",
        r"(?:(?<=\s)|(?<=^change )|(?<=^changed ))to(?=\s)",
    )
]  # 前面的先看：「to +11.70 高程改為 11.44」的 to 是名字的一部分
STYLE = r"[紅黃藍綠白黑灰青紫橘洋]+色|粗|細|虛線|實線|中心線|字高|字型|圖層|往|靠[左右上下邊]|置中|對齊|(?:公分|公釐|公尺|單位)$"  # 講的是樣子，不是字
TITLES = r"(?:圖\s*名|圖\s*號|圖\s*別|張\s*號|頁\s*次|比\s*例(?:尺)?|日\s*期|設\s*計|審\s*核|核\s*定|繪\s*圖|製\s*圖|校\s*核|校\s*對|業\s*主|案\s*名|工\s*程(?:名稱)?|版\s*次|單\s*位|檔\s*案|座\s*標|紙\s*張|(?:(?:sheet|drawing|project|dwg\.?|job|plot|issue)\s*)?(?:title|name|no\.?|number|date|size|status)|sheet|scale|project|drawing|rev(?:ision|\.)?(?: no\.?)?|(?:drawn|checked|approved|designed)(?: by)?|client|owner|units?)\s*[:：]?"
ABOUT = r"字|名稱|圖名|標題|標示|寫|叫|title|label|rename|text|name"  # 他講的就是圖上的字


WRITE = (
    r"^(.{0,30}?(?:加註|補註|註明|加寫|補寫|寫上|[加補]上?一?句|[加補]上?一?行字?)\s*[:：])\s*([^「」\n]{2,60}?)\s*$"
)


def quotes(t):
    """直的引號有兩種意思：括住一段字，或是英吋。括住的換成「」，英吋留著。"""
    t = re.sub(r"[“『]", "「", re.sub(r"[”』]", "」", clean(t)))
    out, at = [], None
    for i, c in enumerate(t):
        if c != '"':
            out.append(c)
            continue
        inch = i > 0 and t[i - 1].isdigit()
        if at is None and not inch:
            at = len(out)
            out.append("「")
        elif at is not None and not (
            inch and '"' in t[i + 1 :] and (re.search(r"\d'", "".join(out[at:])) or t[i + 1] == '"')
        ):
            out.append("」")
            at = None
        else:
            out.append(c)
    if at is not None:
        out[at] = '"'
    t = "".join(out)
    # 「加註：需配合既有管線調整」沒有打引號：冒號後面整段都是要寫上去的字，不是要「調整」什麼
    return t if "「" in t else re.sub(WRITE, r"\1「\2」", t, count=1)


def cut(s):
    return [(m[0], m.start(), m.end()) for m in TOK.finditer(s) if not m[0].isspace()]


def kind(t):
    if re.fullmatch(FEET, t):
        return "'"
    if re.fullmatch(DIGITS, t):
        return "9"
    if t in ("x", "X", "×", "*"):
        return "×"
    return "A" if re.fullmatch("[A-Z]", t) else t.casefold()


def size(t):
    """一段數字多大：英呎換成英吋。"""
    if re.fullmatch(FEET, t):
        f, _, i = t.lstrip("+-±").partition("'") if "'" in t else ("0", "", t.lstrip("+-±"))
        part = lambda x: float(x.split("/")[0]) / float(x.split("/")[1]) if "/" in x else float(x)
        return float(f) * 12 + sum(part(x) for x in re.findall(r"\d+/\d+|\d+(?:\.\d+)?", i))
    return abs(val(t))


def runs(x, b):
    """b 這種寫法在 x 裡是哪一段。回傳 [(差多少, 頭, 尾)]，最像的在前面；一模一樣的不算。"""
    X, B = cut(x), cut(b)
    if not any(kind(t) in ("9", "'", "A") for t, *_ in B):
        return []
    out = []
    for i in range(len(X) - len(B) + 1):
        P = list(zip(X[i : i + len(B)], B))
        if any(kind(p[0]) != kind(q[0]) for p, q in P) or all(p[0] == q[0] for p, q in P):
            continue
        far = 0
        for (p, *_), (q, *_) in P:
            if kind(p) in ("9", "'"):
                far += abs(math.log(max(size(p), 1e-6) / max(size(q), 1e-6))) + 0.35 * (
                    len(p.partition(".")[2]) != len(q.partition(".")[2])
                )
        out.append((far, P[0][0][1], P[-1][0][2]))
    return sorted(out)


def within(a, x):
    """a 這一段有沒有整段出現在 x 裡：200 不會對到 1200，REV 不會對到 REVISION。"""
    if not a or a.casefold() not in x.casefold():
        return False
    l = r"(?<![A-Za-z0-9])(?<!\d[.,])" if re.match(r"[A-Za-z0-9]", a) else ""
    r = r"(?![A-Za-z0-9]|[.,]\d)" if re.search(r"[A-Za-z0-9]$", a) else ""
    return bool(re.search(l + re.escape(a) + r, x, re.I))


def worth(s):
    """這段字夠不夠特別：單單一個數字、一個代號到處都是，不能只靠它。"""
    T = cut(s)
    return (
        len(s) >= 3
        and not re.fullmatch(CODE, s)
        and (len(T) > 1 or not re.fullmatch(rf"{DIGITS}|[+±-]?{DIGITS}", s))
        and (bool(re.search(r"[A-Za-z]{2,}|[\u4e00-\u9fff]{2,}|'", s)) or len(T) > 2)
    )


def raw_of(raw, old, new):
    """整理過的字換回圖上原本的寫法：全形、⌀、兩個空格、簡體，圖上怎麼寫就怎麼寫。找不到就照給的。"""
    if old in raw:
        return old, new
    flat, at = [], []
    t = trad(raw)  # 整句一起看才知道是不是簡體；換過以後一個字還是一個字
    for i, c in enumerate(t if len(t) == len(raw) else raw):
        for d in "，" if c == "，" else unicodedata.normalize("NFKC", c.translate(FLAT)):
            flat.append(d)
            at.append(i)
    m = next(
        (
            m
            for o in dict.fromkeys((old, trad(old)))
            if o.split() and (m := re.search(r"\s+".join(map(re.escape, o.split())), "".join(flat)))
        ),
        None,
    )
    if not m:
        return old, new
    a = raw[at[m.start()] : at[m.end() - 1] + 1]
    if (o := re.search("[Φ⌀∅Øø]", a)) and "φ" in new:
        new = new.replace("φ", o[0])
    return a, new


def typed(say, y):
    """認字的時候簡體先換成繁體；要寫到圖上的，還他原本打的字。"""
    s = clean(say)
    i = trad(s).find(y) if len(trad(s)) == len(s) else -1
    return s[i : i + len(y)] if y and i >= 0 else y


def split(say):
    """一句話拆成（要動的、變成什麼、有沒有用引號框起來）。沒有「改成」這種字就是 None。"""
    t = quotes(trad(say))
    veil = re.sub(
        r"「[^」]*」", lambda q: "「" + "▯" * (len(q[0]) - 2) + "」", t
    )  # 「加註「可改作書房」」的改不是在說要改
    m = next((m for p in TO if (m := p.search(veil))), None)
    if not m:
        return None
    a, b = t[: m.start()], t[m.end() :]
    if q := re.match(r"「([^」]+)」", b):
        return a, q[1].strip(), True
    b = re.split(r"[，。；;]|\s*(?:才對|即可|就好|就可以|謝謝|較妥|為宜)", b)[0].strip(" .")
    return a, b, False


plain = lambda b: bool(
    re.fullmatch(rf"[φ]?[-+±]?{DIGITS}\s*(?:公尺|公分|公釐|cm|mm|m|%)?(?:左右|以上|以下)?|1\s*[:/]\s*{DIGITS}", b, re.I)
)  # 單單一個數字
wordy = lambda b: bool(re.search(r"[A-Za-z]{2,}|[\u4e00-\u9fff]{2,}|[A-Za-z]-?\d", b)) and not plain(b)


single = lambda b: bool(
    plain(b)
    or re.fullmatch(FEET, b)
    or re.fullmatch(
        rf"(?:[A-Za-z.]{{1,3}}|[\u4e00-\u9fff]{{1,4}})?\s*[=:]?\s*φ?[-+±]?{DIGITS}\s*(?:[A-Za-z%]{{1,3}}\d?|[\u4e00-\u9fff]{{1,4}})?\s*(?:\([^)]*\))?",
        b,
    )
)  # 只有一個數字，前後帶一點字：EL. 99.30、3.5 公尺寬、DN250


def value(b):
    """這是一個量，不是一個名字：0+058.30、U 0.50×0.40、1:200。"""
    t = re.sub(
        r"(?i)(?<![a-z])(?:EL|IL|GL|FL|STA|DN|cm|mm|cms|kg|sc|rc|rcp|pvc|ft|m[23]?)(?![a-z])|公尺|公分|公釐|平方|立方|以上|以下|左右",
        "",
        b,
    )
    return bool(re.search(r"\d", b)) and not re.search(r"[A-Za-z]{2,}|[\u4e00-\u9fff]{2,}", t)


FIRM = r"應|正為|名|should|->|→|=>"  # 「應為」「修正為」「更名為」：講的是字寫錯了；「改成」可能是東西要改
SIDE = r"[東西南北左右上下前後內外][側邊方面端角]|位置|旁|對面|附近|[往靠移]"
MORE = r"\s*(?:並|且|另|其他|其它|其餘|同時|請|也|因|以|才|再|要|不|一起|跟|和|與|這樣|圖上|全部|所有|每|凡|整[套份張]|有寫|通通|統統|一律|兩[邊側岸]|各|麻煩|謝|否則|目前|原本|現在|比較|較|都|該|and\b|please|also|because|the rest|others?\b|same)"
TASK = r"改|換|刪|拿掉|加|補|移|修正|更正|調整|應|確認|檢討|->|→|=>|[A-Za-z]{1,3}-?\d|change|delete|remove|add|move|revise|verify|check"  # 分號後面有這種字，是另外一件事
NICE = r"(?:\s*[，,。.；;]?\s*(?:謝謝.*|感謝.*|麻煩了|即可|就好|就可以了?|才對|較妥|為宜|please|thanks?|thank you))+\s*[。.!！]?$"


def exact(R, say):
    """他照著圖上的一整行字唸，後面接「改成…」：那一段就是圖上的字，不要再從裡面找圖號、數字、逗號。
    回傳 {"rows": [哪幾行], "old", "new", "rest": 句子剩下的, "sure", "opts": [(舊, 新)] 有兩種讀法時}；不是這樣講的就是 None。"""
    t = " ".join(quotes(trad(say)).split())
    at = [i for i, c in enumerate(t) if c != " "]
    low = "".join(t[i] for i in at).casefold()
    if len(low) != len(at):
        return None
    best, rows = None, []
    for r, x in lines(R):
        k = "".join(x.split()).casefold()
        if len(k) < 2 or best and len(k) < best[0] or k not in low:
            continue
        i = low.find(k)
        while i >= 0:
            a, b = at[i], at[i + len(k) - 1] + 1
            edge = not (a and re.match(r"[A-Za-z0-9]", t[a]) and re.match(r"[A-Za-z0-9.]", t[a - 1]))
            m = edge and next(
                (
                    m
                    for p in TO
                    if (
                        m := re.compile(
                            r"\s*[」)]?\s*(?:這幾個字|這行字|這一行|這行|那行|的字|字樣|文字|標示|字)?" + p.pattern,
                            re.I,
                        ).match(t, b)
                    )
                ),
                None,
            )
            if m and t[m.end() :].strip(" 。.") and not re.fullmatch(TITLES, x, re.I):
                if not best or len(k) > best[0]:
                    best, rows = (len(k), a, b, m), []
                rows.append((r, x))
                break
            i = low.find(k, i + 1)
    if not best:
        return None
    _, a, b, m = best
    same = [(r, x) for r, x in rows if "".join(x.split()) == "".join(t[a:b].split())]  # 大小寫也一樣的先
    rows = same or rows
    x, y, q1 = rows[0][1], t[m.end() :].strip(), t[a - 1 : a] == "「"
    rest, opts = t[:a].rstrip("「"), []
    if q := re.match(r"「(.+?)」", y):
        y, rest, q2 = q[1].strip(), rest + " " + y[q.end() :], True
    else:
        q2, y = False, re.sub(NICE, "", y, flags=re.I)
        p = re.search(r"[，；;。](?=.)", y)
        if p and (
            not re.search(r"[，；;。]", x) or difflib.SequenceMatcher(None, x, y).ratio() < 0.5
        ):  # 舊的那行本來就有逗號、新的又很像，是整句重講
            head, tail = y[: p.start()].strip(), y[p.end() :]
            if re.match(MORE, tail, re.I) or p[0] in "；;" and re.search(TASK, tail, re.I):
                y, rest = head, rest + " " + tail
            else:  # 「REV B，2026/01」：逗號後面是新的字，還是在說別的
                opts = [(x, head), (x, y)]
        y = y.strip() if x.endswith(("。", ".")) else y.strip().rstrip("。")
        if (
            y.endswith(".")
            and not x.endswith(".")
            and re.match(r"(?:please\s+)?(?:change|revise|replace|rename|update|correct)", t, re.I)
            and not re.search(r"(?:^|[\s.])[A-Z]{1,5}\.$", y)
        ):
            y = y[:-1]  # 整句是英文，最後那一點是句點
    number = (
        plain(y) and q1 and q2 and not re.search(r"\d", x)
    )  # 「FAN」改成「4200 mm」：兩邊都引了，可是字換成數字很怪，要問
    if not y or plain(y) and not number or y == x or re.search(LIKEWISE, y):
        return None
    val_ = (
        value(y) and not re.search(r"\d", x) and not (q1 and q2)
    )  # 「放流口改成 0+059」：多半是那個東西的位置，不是名字
    G, old = runs(x, y), x
    if G and len(cut(y)) < len(cut(x)):  # 他只說了會變的那一段：DN200 WATER 改成 DN250
        part = x[G[0][1] : G[0][2]]
        if q1 and q2 or len(G) > 1:
            opts = [(part, y), (x, y)]
        else:
            old = part
    upper = lambda w: bool(re.search("[A-Z]{2,}", w)) and w == w.upper()
    sure = not (opts or number) and (
        q1
        and q2
        or bool(G)
        or bool(re.search(FIRM, m[0], re.I))
        or bool(re.search(ABOUT, t[:a] + t[b : m.end()], re.I))
        or upper(x)
        and upper(y)
        or difflib.SequenceMatcher(None, x, y).ratio() >= 0.5
        or not re.search(f"{SIDE}|{STYLE}", y)
    )
    return {"rows": rows, "old": old, "new": y, "rest": rest, "sure": sure, "opts": opts, "value": val_}


def lines(R):
    if "_lines" not in R.__dict__:
        R._lines = [
            (r, " ".join(clean(trad(r["text"])).split()))
            for r in R.rows(
                f"text is not null and vis = 1 and kind in {WORDS} and length(text) between 1 and 400 limit 40000"
            )
        ]
    return R._lines


def swap(x, p, b, q=False):
    """x 這一行裡，他引的是 p，要變成 b：換掉哪一段。回傳 (舊, 新, 有沒有把握)；套不上去就是 None。"""
    G = runs(x, b)
    if G:
        i = x.casefold().find(p.casefold()) if p else -1
        same = [g for g in G if i >= 0 and g[1] >= i and g[2] <= i + len(p)]  # 他引的那一段裡面就有
        G = same or G
        clear = len(G) == 1 or G[0][0] * 3 < G[1][0] or G[0][0] + 0.6 < G[1][0]
        return x[G[0][1] : G[0][2]], b, clear
    if (
        not wordy(b)
        or not q
        and re.search(STYLE, b)
        or p
        and p != x
        and not re.search(r"[A-Za-z]{2,}|[\u4e00-\u9fff]{2,}|[A-Za-z]-?\d", p)
    ):
        return None
    if p.casefold() == b.casefold():
        return None
    return p, b, True


def find(R, say, sheets=()):
    """一句話裡引了圖上的字，要換成別的字。回傳 [{"r", "x", "old", "new", "sure", "why"}]，一樣好的全部給；沒有就是空的。"""
    if not (P := split(say)) or not P[1] or re.search(LIKEWISE, P[1]):
        return []
    a, b, quoted = P
    Q = re.findall(r"「([^」]+)」", a)
    was = (
        re.split(r"(?<![A-Za-z])(?:由|從|from)(?![A-Za-z])", a)[-1].strip() if re.search(r"由|從|from", a, re.I) else ""
    )
    a_ = re.sub(r"^(?:請|麻煩|把|將|幫我|the |change |revise |update |replace |rename |\s)+", "", a, flags=re.I).strip(
        " ：:的"
    )
    a_ = re.sub(r"\s*(?:的|這個|那個)?(?:字|文字|標示)$", "", a_)
    ids = {r["id"] for S in sheets for r, _ in S.rows}
    out = []
    for r, x in lines(R):
        if ids and r["id"] not in ids:
            continue
        hit = None
        if Q:
            hit = max(((10 + 4 * (q.casefold() == x.casefold()), q) for q in Q if within(q, x)), default=None)
        elif x.casefold() == a_.casefold() and (worth(x) or wordy(b)):
            hit = 14, x
        elif worth(x) and within(x, a_):
            hit = 4 + 8 * len(x) / len(a_), x
        elif worth(a_) and within(a_, x):
            hit = 9, a_
        elif was and worth(was) and within(was, x):
            hit = 8, was
        if not hit:
            continue
        if re.fullmatch(TITLES, hit[1], re.I) and not runs(
            x, b
        ):  # 「圖名改成…」：圖名兩個字是格子的名字，要改的是旁邊那一格
            continue
        if not (s := swap(x, hit[1], b, quoted)):
            continue
        old, new, clear = s
        upper = lambda w: bool(re.search("[A-Z]{2,}", w)) and w == w.upper()
        sure = clear and (
            bool(runs(x, b))
            or quoted
            or bool(Q)
            or bool(re.search(ABOUT, a, re.I))
            or upper(old)
            and upper(b)
            or difflib.SequenceMatcher(None, old, b).ratio() >= 0.5
        )
        out.append({"r": r, "x": x, "old": old, "new": new, "sure": sure, "clear": clear, "p": hit[0]})
    if not out:
        return []
    top = max(o["p"] for o in out)
    out = [o for o in out if o["p"] > top - 0.5]
    if len(out) > 1:  # 表格裡同樣的字有好幾格：他說了列名或欄名，就是那一格
        t = clean(trad(say))
        G = [sum(bool(w) and within(w, t) for w in cell(R, o["r"])) for o in out]
        if max(G):
            out = [o for o, g in zip(out, G) if g == max(G)]
    return out


def field(R, say, S):
    """「圖名改成一樓平面圖」：圖名是格子的名字，要改的是它右邊或下面那一格。回傳 (那一格, 新的)。"""
    if not S or not (P := split(say)) or not P[1]:
        return None
    a = re.sub(r"^(?:請|把|將|\s)+|[的\s]+$", "", P[0])
    m = re.search(rf"({TITLES})$", a, re.I)
    if not m:
        return None
    lab = re.sub(r"[\s:：]", "", m[1]).casefold()
    W = [
        (i, " ".join(clean(trad(r["text"])).split()))
        for i, (r, _) in enumerate(S.rows)
        if r["text"] and r["kind"] in TEXTS_
    ]
    best = None
    for i, x in W:
        if re.sub(r"[\s:：]", "", x).casefold() != lab:
            continue
        a0, h = S.box[i], max(S.box[i][3] - S.box[i][1], 0.5)
        for j, y in W:
            if j == i or re.fullmatch(TITLES, y, re.I):
                continue
            b = S.box[j]
            right = b[0] >= a0[2] - 0.5 * h and min(a0[3], b[3]) - max(a0[1], b[1]) > -0.3 * h
            below = b[3] <= a0[1] + 0.5 * h and min(a0[2], b[2]) - max(a0[0], b[0]) > -h
            d = b[0] - a0[2] if right else a0[1] - b[3] + 2 * h if below else 1e9
            if d < 30 and (best is None or d < best[0]):
                best = d, j, y
    return best and (best[1], best[2], P[1])


def here(rows, say, whole=True):
    """地方已經知道（圈起來、點到的那幾行字），他寫「改成 REV B」。rows 是 [(第幾列, 字)]。
    回傳 [(第幾列, 舊, 新)]：剛好一個就是它，好幾個就是要問，沒有就是空的。
    whole=False：地方是照他的話猜的，不是他指的，只換寫法一樣的那一段，不可以整行換掉。"""
    P = split(say)
    b, quoted = (P[1], P[2]) if P else (quotes(trad(say)).strip(" 。."), False)
    if not b or plain(b) or re.search(LIKEWISE, b):
        return []
    X = [(i, " ".join(clean(trad(t)).split())) for i, t in rows if t and t.strip()]
    if P and (Q := re.findall(r"「([^」]+)」", P[0])) and any(within(q, x) for q in Q for _, x in X):
        return [(i, *s[:2]) for q in Q for i, x in X if within(q, x) and (s := swap(x, q, b, quoted))]
    a = re.sub(r"^\s*(?:請|麻煩)?\s*[把將]\s*", "", P[0]).strip(" 。.,，") if P else ""
    if len(a) > 1 and (L := [(i, *q[:2]) for i, x in X if within(a, x) and (q := swap(x, a, b, quoted))]):
        return L  # 他寫了舊的是哪一段，就只換那一段
    G = [(g[0], i, x[g[1] : g[2]]) for i, x in X if (g := next(iter(runs(x, b)), None))]
    if G:
        G.sort()
        near = [g for g in G if g[0] <= G[0][0] * 3 + 0.05]
        return [(i, old, b) for _, i, old in near]
    if not whole or not P or not wordy(b) or not quoted and re.search(STYLE, b):
        return []
    like = [(i, x) for i, x in X if x.casefold() != b.casefold()]
    if len(like) > 1:
        L = sorted(((difflib.SequenceMatcher(None, x, b).ratio(), common(x, b), i, x) for i, x in like), reverse=True)
        if L[0][0] >= 0.5 and L[0][0] > L[1][0] + 0.2:
            like = [(L[0][2], L[0][3])]
    return [(i, x, b) for i, x in like]
