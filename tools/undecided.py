"""圖上「待設計者決定」「待確認」那一欄，一條一條拆出來，也找出每一條在講圖上的哪裡。

規則是要人決定的事都寫在圖上，所以審圖頁直接讀圖，不用再抄一份題目。
位置先看三角形編號（三條線圍著同一個數字）；沒有畫三角形的，找圖上寫著同一個數字、說法也像的標註。"""

import re
from collections import Counter
from han import trad

HEAD = re.compile(r"待\S{0,6}(?:決定|確認|釐清|核定|答覆)|疑義|未決")
SKIP = re.compile(r"^(?:其他|其餘)?(?:項目)?(?:見|看|詳) ?\S{1,8}。?$|^三角形編號")


def heading(t):
    """這行字是不是那一欄的標題。說明裡的「級數待確認。」是一句話，不是標題。"""
    t = trad(t.strip())
    return bool(len(t) <= 40 and "。" not in t and not re.match(r"\d{1,2}[.、]|[①-⑳※]", t) and HEAD.search(t))


def boxes(R):
    """每一欄：[(標題, [那一欄的文字物件])]。標題可以是同一段字的第一行，也可以是上面另一行比較大的字。"""
    T = [r for r in R.rows("text is not null and vis = 1 and ref is null and x0 is not null and h > 0")]
    T = [r for r in T if r["kind"] in ("TEXT", "MTEXT")]
    out = []
    for r in T:
        first, _, rest = r["text"].partition("\n")
        if rest and heading(first):
            out.append((first, [{**r, "text": rest}]))
        if rest or not heading(first):
            continue
        near = sorted(
            (q for q in T if q["space"] == r["space"] and q is not r and abs(q["x0"] - r["x0"]) < 2 * r["h"]),
            key=lambda q: -q["y1"],
        )
        got, y = [], r["y0"]
        for q in (q for q in near if q["y1"] < r["y1"] - 0.3 * r["h"]):
            if y - q["y1"] > 3 * r["h"] or q["h"] > 0.95 * r["h"] or heading(q["text"].split("\n")[0]):
                break
            got.append(q)
            y = q["y0"]
        if got:
            out.append((first, got))
    return out


def grams(t):
    W = re.sub(r"[^\u4e00-\u9fff]", "", trad(t))
    return {W[i : i + 2] for i in range(len(W) - 1)}


def tokens(t):
    """認得出是哪一個的字：100.50、0K+080、E1、φ0.30。單獨的 1、20 到處都是，不算。"""
    return {x.lstrip("φØ⌀") for x in re.findall(r"\d+K\+\d+|[A-Za-z]{1,3}\d{1,3}(?![\d.])|\d+\.\d{2,}|\d{3,}", t)}


def listed(R):
    """[{no, text, sheet, id, at: [(圖名, 物件)], sure}]。同一條在好幾張圖重複寫的只算一次。沒有編號的整欄算一條。sure 是用三角形編號找到的。"""
    from read import clauses

    B = boxes(R)
    mine = {r["handle"] for _, L in B for r in L}
    tri = [r for r in R.rows("kind = 'INSERT' and length(text) < 4 and vis = 1") if len(R.bare(r)) == 3]
    side = [r for r in R.rows("kind in ('LWPOLYLINE', 'POLYLINE') and n = 3 and closed = 1 and vis = 1")]
    if side:
        for r in R.rows("kind in ('TEXT', 'MTEXT') and length(text) < 4 and vis = 1 and x0 is not null"):
            x, y, h = (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2, r["h"] or 1
            if any(q["x0"] < x < q["x1"] < q["x0"] + 9 * h and q["y0"] < y < q["y1"] for q in side):
                tri.append(r)
    heads = [r for r in R.rows("kind in ('TEXT', 'MTEXT') and vis = 1 and h > 0") if heading(r["text"])]
    key = lambda m: any(  # 圖例裡那一個不是在指圖上的地方
        r["space"] == m["space"] and abs(r["y"] - m["y"]) < 2 * r["h"] and 0 < r["x0"] - m["x"] < 9 * r["h"]
        for r in heads
    )
    tri = [m for m in tri if not key(m)]
    tags = []  # 圖上的標註：短、不是說明欄
    for r in R.rows("text is not null and vis = 1 and ref is null and length(text) < 60 and x0 is not null"):
        if r["handle"] not in mine and not heading(r["text"]) and ((k := tokens(r["text"])) | (w := grams(r["text"]))):
            tags.append((r, k, w))
    many = Counter(k for _, K, _ in tags for k in K)
    out, seen = [], set()
    for head, L in B:
        P = [(no, t, r) for r in L for no, t in clauses(r["text"])]
        if not any(no for no, *_ in P):  # 只有一條的，前面有編號就是那一條，沒有編號才整欄算一條
            t = " ".join(t for _, t, _ in P)
            m = re.match(r"\s*[（(]?(\d{1,2})[)）.、]\s*(?=\D)", t)
            P = [(m[1], t, L[0]) if m else ("", head + "：" + t, L[0])]
        for no, t, r in P:
            body = re.sub(r"^[（(]?(?:\d{1,2}|[①-⑳])[)）.、]?\s*", "", t) if no else t
            body = "".join(s for s in re.findall(r"[^。]+。?", body) if not SKIP.match(s.strip())).strip()
            if not body or (k := re.sub(r"\W", "", body)[:24]) in seen:
                continue
            seen.add(k)
            at = [(p[0], m["handle"]) for m in tri if no and m["text"].strip() == no for p in R.printed(m)]
            sure = bool(at)
            if not at:
                K, W = {k for k in tokens(body) if many[k] <= 6}, grams(body)
                C = [(2 * len(K & k) + len(W & w), len(w), r) for r, k, w in tags if K & k and W & w]
                best = max((c[0] for c in C), default=0)
                C = [c[2] for c in sorted(C, key=lambda c: (-c[0], c[1])) if c[0] >= max(3, best)]
                if not C:  # 沒有一樣的數字，就找名字：「放流溝末 3.3 m 在基地界外」→ 圖上標「放流溝」的地方
                    C = [(len(W & w), len(w), r) for r, _, w in tags if len(W & w) > max(1, 0.6 * len(w))]
                    best = max((c[0] for c in C), default=0)
                    C = [c[2] for c in sorted(C, key=lambda c: c[1]) if c[0] == best]
                at = list(dict.fromkeys((p[0], c["handle"]) for c in C for p in R.printed(c)[:1]))[:3]
            where = R.printed(r)
            out.append(
                {
                    "no": no,
                    "text": body,
                    "sheet": where[0][0] if where else "",
                    "id": r["handle"],
                    "at": at,
                    "sure": sure,
                }
            )
    return out


def ask(t):
    """一條要決定的事 → (題目, 其他的話)。題目是「什麼事」加「要決定什麼」，中間的說明放下面，一個字都不丟。"""
    S = [s.strip() for s in re.findall(r"[^。？！?]+[。？！?]*", t) if s.strip()]
    if len(t) <= 64 or len(S) < 2:
        return t, []
    last = next(
        (
            i
            for i in range(len(S) - 1, 0, -1)
            if re.search(r"[？?]|請|要不要|是否|能不能|夠不夠|會不會|沒有(?:指定|資料|給|檢核)|未指定|未查", trad(S[i]))
        ),
        0,
    )
    return S[0] + (S[last] if last else ""), ["".join(s for i, s in enumerate(S) if i not in (0, last))] if len(S) > (
        2 if last else 1
    ) else []
