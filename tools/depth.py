"""兩條管、溝在平面上交叉，上下隔多少。平面上交叉不等於撞到，要看高低。
高程照圖上寫的算：這條管自己寫的管底、管頂、管徑、坡度，底圖同一層上的字（「瓦斯 φ100 管頂 EL.22.35」），或沿線陰井的溝底。
哪一邊沒有寫就說是哪一邊，不猜。check 的碰撞、measure 的「互相交叉」都問這一支，說的才會一樣。"""

import math, re
import numpy as np
from shapely import LineString, Point, STRtree, box, get_coordinates, intersection, linestrings
from index import norm, tight
from names import common

EL = r"\s*(?:高程|標高|高)?\s*(?:e\.?\s?l\.?)?\s*[:=]?\s*(-?\d{1,4}\.\d{1,3})(?![\d.])"
LINES = ("LINE", "LWPOLYLINE", "POLYLINE", "SPLINE", "ARC")
HAN = r"[\u4e00-\u9fff]"
BORE = r"φ\s*(\d+(?:\.\d+)?\s*(?:mm|cm|公釐|公分)?)"
NEAR = 1.5  # 陰井離線多遠還算在這條線上（公尺）
CLOSE = 2.5  # 字的中心離線幾個字高以內，算是寫給這條線的
LONG = 5  # 比這短的多半是設備的框，不是管線（公尺）


def metre(raw, unit=""):
    """φ300 是公釐、φ30 cm 是公分；φ12 這種沒寫單位又看不出來的不猜。"""
    m = re.search(r"(\d+(?:\.\d+)?)\s*(mm|cm|m(?![a-z])|公釐|公分|公尺)?", norm(raw))
    if not m:
        return None
    v, u = float(m[1]), m[2] or norm(unit or "")
    k = {"mm": 1e-3, "公釐": 1e-3, "cm": 1e-2, "公分": 1e-2, "m": 1, "公尺": 1}.get(u)
    return v * k if k else v / 1000 if v >= 50 else None


def along(g, q):
    """這行字是不是順著這條線寫的：離線幾個字高，方向差不多才算。不是的回 None。"""
    p = Point((q["x0"] + q["x1"]) / 2, (q["y0"] + q["y1"]) / 2)
    s, e = g.project(p), min(q["h"], g.length / 4)
    a, b = g.interpolate(max(s - e, 0)), g.interpolate(min(s + e, g.length))
    turn = (math.degrees(math.atan2(b.y - a.y, b.x - a.x)) - (q["rot"] or 0) + 90) % 180 - 90
    return d if (d := g.distance(p) / q["h"]) <= CLOSE and abs(turn) < 15 else None


def plain(r):
    """圖層名字拿掉測量編碼和底圖的名字：SURVEY|96230_瓦斯管 → 瓦斯管。"""
    return re.sub(r"^\d+[_-]", "", r["layer"].split("|")[-1])


def span(R, r):
    S = R.bare(r)
    return LineString(np.vstack([S[:, :2], S[-1:, 2:]])) if len(S) else None


def linear(R, r):
    """是一條線（管、溝），不是圍起來的設備、人孔。"""
    return r["kind"] in LINES and not r["area"] and (r["len"] or 0) * R.k > LONG


def same(R, word):
    return {tight(w) for w in R.D.words(word)}


def values(R, t, word):
    """一樣東西的某一種數字：[(值, 叫什麼, [寫在哪])]。"""
    W = same(R, word)
    return [(q["v"], k, q["src"]) for k, L in t["values"].items() if tight(k) in W for q in L if q["v"] is not None]


def both_ends(R, T, name):
    """兩頭各寫一個的：「放流管起點底」「放流管末端底」。"""
    out = []
    for w in ("起|首|上游|始", "末|終|尾|下游"):
        for t in T:
            if re.fullmatch(rf"{re.escape(tight(name))}(?:{w})(?:端|點|側)?(?:管|溝)?底?", tight(t["name"])):
                V = values(R, t, "管底") or [(q["v"], "管底", q["src"]) for q in t["values"].get("", ())]
                if len({v for v, *_ in V}) == 1:
                    out.append(V[0])
                    break
    return out if len(out) == 2 else []


def own(R, T, r, g, s):
    """這條管自己寫的。沒說是哪一頭的，兩個方向都算，給一個範圍。"""
    me = R.tag(r)
    t = next((t for t in T if t["obj"] == me or any(h == me for *_, h in t["all"])), None)
    if not t:
        return None
    D = [d for q in t["values"].get("直徑", ()) if (d := metre(q["raw"], q["unit"]))]
    V, top = both_ends(R, T, t["name"]) or values(R, t, "管底"), values(R, t, "管頂")
    d, src = D[0] if D else None, [h for *_, S in V or top for h in S]
    if not V and not (top and d):
        return None
    N = sorted({v for v, *_ in V}) or [top[0][0] - d]
    said = "～".join(f"{v:.2f}" for v in reversed(N)) if V else f"{top[0][0]:.2f}"
    if len(N) > 1:
        low = sorted(N[-1] + (N[0] - N[-1]) * x for x in (s, 1 - s))
    else:
        i = next((q for q in t["values"].get("坡度", ()) if q["v"]), None)
        i = 0 if not i else i["v"] / 100 if i["unit"] == "%" else 1 / i["v"] if "/" in i["raw"] else 0
        drop = abs(i) * g.length * R.k * max(s, 1 - s)
        low = [N[0] - drop, N[0] + drop]
    word = V[0][1] if V else "管頂"
    return {
        "name": t["name"],
        "low": low,
        "d": d,
        "open": bool(re.search("溝|渠", word)),
        "say": f"{t['name']} {word} {said}" + (f"、φ{d * 1000:.0f}" if d else ""),
        "src": src,
    }


def beside(R, r, g, at):
    """底圖的管線，高程多半寫在同一層的字裡；另外放文字圖層的，要貼著線寫才算。離交叉點最近的兩個都算。"""
    W = {k: "|".join(sorted(map(re.escape, R.D.words(w)), key=len, reverse=True)) for k, w in PAIR.items()}
    L = []
    for q in R.rows(
        "space = ? and vis = 1 and h > 0 and text is not null and x0 is not null and n >= 0 and kind in ('TEXT', 'MTEXT', 'ATTRIB', 'MULTILEADER')",
        r["space"],
    ):
        t = norm(q["text"])
        F = {k: re.findall(rf"(?:{w}){EL}", t) for k, w in W.items()}
        if not any(F.values()) or any(len(v) > 1 for v in F.values()):
            continue
        same_ = q["layer"] == r["layer"] and q["ref"] == r["ref"]
        if not same_ and (
            common(t, norm(plain(r))) < 2 or g.distance(box(q["x0"], q["y0"], q["x1"], q["y1"])) > CLOSE * q["h"]
        ):
            continue
        d = re.search(BORE, t)
        d = metre(d[1]) if d else None
        low = float(F["low"][0]) if F["low"] else float(F["top"][0]) - d if d else None
        L.append((not same_, np.hypot(q["x"] - at[0], q["y"] - at[1]), low, d, F, t, R.tag(q)))
    L = [x[1:] for x in sorted(L, key=lambda x: x[:2]) if x[0] == min(L, key=lambda x: x[0])[0]][:2]
    if not L:
        return None
    name = plain(r)
    if not re.search(HAN, name) and (m := re.search(f"{HAN}+", L[0][4])):
        name = m[0]
    key = "low" if L[0][3]["low"] else "top"
    word = next(w for w in sorted(R.D.words(PAIR[key]), key=len, reverse=True) if w in L[0][4])
    low = [x[1] for x in L if x[1] is not None]
    d = L[0][2]
    return {
        "name": name,
        "low": sorted((low * 2)[:2]) if low else None,
        "over": [float(v) for x in L for v in x[3]["top"]],
        "d": d,
        "open": bool(re.search("溝|渠", word)),
        "say": f"{name} {word} {'、'.join(dict.fromkeys(v for x in L for v in x[3][key]))}" + (f"、φ{d * 1000:.0f}" if d else ""),
        "src": [x[5] for x in L],
    }  # fmt: skip


PAIR = {"low": "管底", "top": "管頂"}
gap = lambda s: s + " " * s[-1:].isascii()  # 「MH-2 在下面」「瓦斯管在下面」


def nodes(R, T, r, g, at):
    """沿線前後兩個陰井的溝底，照距離內插。"""
    here, L = g.project(Point(at)), []
    for t in T:
        if t["space"] != r["space"] or t["x"] is None or not (V := values(R, t, "管底")) or len({v for v, *_ in V}) > 1:
            continue
        for x, y in {(t["x"], t["y"]), *((x, y) for x, y, *_ in t["all"])}:
            if g.distance(p := Point(x, y)) * R.k <= NEAR:
                L.append((g.project(p), *V[0], t["name"]))
    a = max((x for x in L if x[0] <= here + 1e-6), default=None, key=lambda x: x[0])
    b = min((x for x in L if x[0] >= here - 1e-6), default=None, key=lambda x: x[0])
    if not a or not b or a[4] == b[4]:
        return None
    v = a[1] + (b[1] - a[1]) * (here - a[0]) / max(b[0] - a[0], 1e-9)
    return {
        "name": f"{a[4]}～{b[4]}",
        "low": [v, v],
        "d": None,
        "open": bool(re.search("溝|渠", a[2])),
        "say": f"{a[4]} {a[2]} {a[1]:.2f}、{b[4]} {b[1]:.2f}，這裡是 {v:.2f}",
        "src": [*a[3], *b[3]],
    }


def bore(R, r, g):
    """沿著管線寫的管徑：貼著線、寫著 φ 的字，最近的那一個。"""
    L = []
    for q in R.rows(
        "space = ? and vis = 1 and h > 0 and x0 is not null and norm like '%φ%' and kind in ('TEXT', 'MTEXT')",
        r["space"],
    ):
        if any(tight(w) in tight(q["text"]) for w in PAIR.values()):  # 「瓦斯 φ100 管頂 22.35」是別條管的
            continue
        if (d := along(g, q)) is not None and (m := re.search(BORE, q["norm"])) and (v := metre(m[1])):
            L.append((d, v))
    return min(L)[1] if L else None


def level(R, T, r, at):
    g = span(R, r)
    if g is None or not g.length:
        return None
    x = own(R, T, r, g, g.project(Point(at), normalized=True)) or beside(R, r, g, at) or nodes(R, T, r, g, at)
    if x and not x["d"] and not x["open"] and (d := bore(R, r, g)):
        x |= {"d": d, "say": f"{x['say']}、φ{d * 1000:.0f}"}
        if not x["low"]:
            x["low"] = [min(x["over"]) - d, max(x["over"]) - d]
    return x


def between(R, A, B, at):
    """A、B 兩條線（索引裡的列；A 可以是好幾條，像管的兩邊）在 at 交叉。
    回傳 {"gap": (最少, 最多) 或 None, "hit": 高程也碰在一起, "say": 一句話, "src": [憑哪幾個編號]}。"""
    import things

    T = things.read(R)["things"]
    A = A if isinstance(A, list) else [A]
    a, b = next((x for r in A if (x := level(R, T, r, at))), None), level(R, T, B, at)
    if not a or not b:
        miss = "、".join(dict.fromkeys(plain(r) for r, x in ((A[0], a), (B, b)) if not x))
        return {
            "gap": None,
            "hit": False,
            "say": f"上下隔多少算不出來：{miss} 沒有寫高程，補了才知道會不會碰到",
            "src": [],
        }
    src = list(dict.fromkeys([*a["src"][:3], *b["src"][:3]]))
    top = lambda x: [v + x["d"] for v in x["low"]] if x["low"] and x["d"] else x.get("over") or None
    out = {"gap": None, "hit": False, "src": src}
    for up, down, word in ((b, a, "下"), (a, b, "上")):
        if up["low"] and (H := top(down)):
            lo, hi = min(up["low"]) - max(H), max(up["low"]) - min(H)
            if lo > -0.005:
                far = f"{max(lo, 0):.2f}" if hi - lo < 0.015 else f"{max(lo, 0):.2f}～{hi:.2f}"
                thick = "、".join(dict.fromkeys("溝底版" if x["open"] else "管壁" for x in (a, b)))
                return out | {
                    "gap": (max(lo, 0), hi),
                    "say": f"上下約隔 {far} m，{gap(a['name'])}在{word}面（{a['say']}；{b['say']}），沒有算{thick}的厚度",
                }
    thin = [x["name"] for x in (a, b) if not x["d"] and not x["open"]]
    if thin or not a["low"] or not b["low"]:
        return out | {"say": f"上下隔多少算不出來：{'、'.join(thin) or b['name']} 沒有寫管徑（{a['say']}；{b['say']}）"}
    for x, y in ((a, b), (b, a)):  # 明溝沒有頂：比溝底高的，就是從溝裡穿過去
        if x["open"] and not y["open"]:
            return out | {"hit": True, "say": f"**{gap(y['name'])}比溝底高，會從溝裡穿過**（{a['say']}；{b['say']}）"}
    return out | {"hit": True, "say": f"**高程也碰在一起**（{a['say']}；{b['say']}）"}


def crossing(P, Q):
    """兩堆線段交叉在哪：[(x, y)]。"""
    a, b = linestrings(P.reshape(-1, 2, 2)), linestrings(Q.reshape(-1, 2, 2))
    i, j = STRtree(b).query(a, predicate="intersects")
    return [tuple(p) for p in get_coordinates(intersection(a[i], b[j]))]


def upright(R, at):
    """這一點印在剖面、縱斷面、立面圖裡：那裡直的就是高低，畫在一起就是真的碰到，不用再算。"""
    import things

    point = {"space": "Model", "x": at[0], "y": at[1], "layer": "", "vis": 1, "x0": None, "n": 0}
    P = [("Model", *at), *((R.sheet(n)["space"], x, y) for n, x, y in R.printed(point))]
    G = [
        re.search("剖面|斷面|立面|SECTION|PROFILE|ELEVATION", g["name"], re.I)
        for g in things.read(R)["figs"]
        for sp, x, y in P
        if g["space"] == sp and g["box"][0] <= x <= g["box"][2] and g["box"][1] <= y <= g["box"][3]
    ]
    return bool(G) and all(G)


def across(R, A, layer, ref, P, near=3.0):
    """我們的物件 A（編號）跟底圖這一層的管線，在 P 這幾點交叉：每一點上下隔多少。
    底圖那邊不是一條長的線（變壓器、人孔的框）就不用看高低，回 []。"""
    A = [r for h in A for r in R.tagged(h.lstrip("#"))[:1] if r["n"]]
    B = [r for r in R.rows("layer = ? and ref is ? and n > 0", layer, ref) if linear(R, r)]
    out = []
    for p in P:
        if B and upright(R, p):
            return []
        for a in A:
            hit = [
                (b, x) for b in B for x in crossing(R.bare(a), R.bare(b)) if np.hypot(x[0] - p[0], x[1] - p[1]) < near
            ]
            if hit:
                b, x = min(hit, key=lambda q: np.hypot(q[1][0] - p[0], q[1][1] - p[1]))
                out.append(between(R, [a, *(q for q in A if q is not a)], b, x))
                break
    return out if len(out) == len(P) else []
