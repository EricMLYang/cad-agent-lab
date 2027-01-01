"""房間裡寫的長寬（臥室 2.80×3.80 m），跟四面牆圍起來的比。slips.py 會跑。

牆是一條一條線畫的，門窗是缺口，靠牆還有衣櫃、磁磚，沒有一圈封閉的框可以量（有框的 slips.frames() 對）。
所以先找寫得對的：四面都有牆，量牆內或量牆心剛好是寫的長寬。這幾間的牆多厚，就是這張圖的牆的厚度，再照著去找其他間的牆。
看不出哪裡是牆的、有一面整個打通的，不說。"""

import math, re

import numpy as np

from handoff_check import MM, words
from names import FEET, clean, feet
from number_check import N, ulp, val

METRE = {"mm": 0.001, "公厘": 0.001, "cm": 0.01, "公分": 0.01, "m": 1, "公尺": 1}
NOT_ROOM = re.compile(
    r"孔|梁|樑|門|窗|版|鋼|筋|柱|基礎|管|床|桌|櫃|車|梯|開口|"
    r"\b(?:door|window|beam|col|column|footing|slab|pipe|duct|opening|bed|table|car|lift|elevator)s?\b",
    re.I,
)


def wrote(s):
    """字裡寫的長寬，換成公尺：(寫的字, 長, 寬, 寫到多細)。公尺和英呎都寫的，兩個都要：英呎那一個常常是隨手換算的。
    沒寫單位的，有小數點當公尺，沒有的當公分或公釐。"""
    t = clean(s).replace("”", '"')
    for m in re.finditer(rf"({FEET})\s*[×xX*]\s*({FEET})", t):
        yield m[0], feet(m[1]), feet(m[2]), 0.0254 if '"' in m[0] else 0.3048
    u = "|".join(METRE)
    for m in re.finditer(
        rf"(?<![\d.×xX*])({N})\s*({u})?\s*[×xX*]\s*({N})(?![\d'\"]|\.\d|\s*[×xX*])\s*({u})?(?![a-z²³0-9])", t
    ):
        a, b = m[1], m[3]
        for k in [METRE[m[4] or m[2]]] if m[4] or m[2] else [1] if "." in a + b else [0.01, 0.001]:
            yield m[0].strip(), val(a) * k, val(b) * k, max(ulp(a), ulp(b)) * k


def rooms(S, T, count):
    """房間裡寫的長寬（臥室 2.80×3.80 m），跟四面牆圍起來的比。牆是一條一條線畫的，不用是一圈封閉的框。
    量牆內、量牆心都算對。怎麼量都差 8 公分以上，而且這個檔有別間對得上、或這一間有一邊對得上，才請人看。"""
    L = []
    for where, model, h, s, p, e in S.txt:
        if not model or h in S.framed or len(s) > 90 or "=" in s or NOT_ROOM.search(s) or e.dxftype() == "MULTILEADER":
            continue
        if Z := [z for z in wrote(s) if 0.8 <= min(z[1:3]) and max(z[1:3]) <= 30]:
            x, y, _, _, r = (p[0], p[1], 0, 0, 0) if e.dxftype() == "INSERT" else words(e)[3]
            L.append((where, h, s, (x, y), round(math.degrees(r), 1) % 90, Z))
    if not L:
        return
    k = 1000 / MM.get(S.doc.header.get("$INSUNITS"), 1000)  # 一公尺是圖上幾個單位
    kind = {l.dxf.name.lower(): l.dxf.linetype.lower() for l in S.doc.layers}

    def real(e):
        """牆是實線；虛線是軸線、剖面線、上面的東西。"""
        n = e.dxf.linetype.lower()
        return (kind.get(e.dxf.layer.lower(), "") if n == "bylayer" else n) in ("", "continuous", "byblock")

    W = [(real(e), a, b) for e, q, shut in S.lines() for a, b in zip(q, q[1:] + q[:1] * shut)]
    solid, W = np.array([q[0] for q in W], bool), np.array([q[1:] for q in W], float).reshape(-1, 2, 2)
    turned, at, good, bad = {}, {}, {}, []
    for _, h, _, p, r, _ in L:
        c, d = math.cos(math.radians(r)), math.sin(math.radians(r))
        at[h] = p[0] * c + p[1] * d, p[1] * c - p[0] * d
        if r not in turned:  # 房子轉幾度，字多半也轉幾度：照字的方向，分成直的和橫的
            V = np.sort(W @ np.array([[c, -d], [d, c]]), 1)
            n = V[:, 1] - V[:, 0]
            A = [(np.column_stack([V[:, :, i].mean(1), V[:, :, 1 - i]]), n[:, i] < 0.002 * n[:, 1 - i]) for i in (0, 1)]
            turned[r] = [v[f & solid] for v, f in A], [v[f] for v, f in A]
    for _, h, _, _, r, Z in L:
        if isinstance(got := walled(*turned[r], at[h], Z, k), list):
            good[h] = got
    thick = [x for v in good.values() for x in v]  # 同一張圖的牆就那幾種厚：對得上的那幾間用的
    for where, h, s, _, r, Z in L:
        if h not in good and isinstance(got := walled(*turned[r], at[h], Z, k, thick), tuple):
            if not any(o != h and inside(got[-1], q) for o, q in at.items()):  # 一間寫了兩個，不知道是誰的
                bad.append((where, h, s, *got[:-1]))
    if good:
        count.hit("房間長寬", *good)
    if len(bad) > 3 * max(1, len(good)):
        return  # 大半都對不上，是這張圖寫的意思不一樣，不是哪一間寫錯
    for where, h, s, said, (a, b), (w, l), half in bad:
        if good or half:
            name = clean(s).replace("”", '"')
            for q in wrote(s):
                name = name.replace(q[0], " ")
            name = " ".join(re.sub(r"[(（]\s*[)）]", " ", name).split())
            name = f"「{name}」" if name and len(name) < 30 else ""
            count.odd.append(
                f"{name}寫 {said}{f'（{a:.2f}×{b:.2f} m）' if chr(39) in said else ''}，跟畫的對不上：牆內到牆內是 {w:.2f}×{l:.2f} m，"
                f"量牆心也不是{f'；另外 {len(good)} 間對得上' if good else ''}。是字沒跟著改，還是牆畫錯（{where}，物件 #{h}）"
            )


inside = lambda r, p: r[0] < p[0] < r[1] and r[2] < p[1] < r[3]


def joined(v):
    """同一條線上一段一段的，接得起來的接成一段：[(頭, 尾)…]。"""
    out = []
    for a, b in sorted(v):
        if out and a <= out[-1][1]:
            out[-1] = out[-1][0], max(out[-1][1], b)
        else:
            out.append((a, b))
    return out


def walls(A, p, Z, k, short=0.3):
    """p 附近直的線、橫的線：[[(位置, [(頭, 尾)…])…], […]]。不到短邊的三成的不要。"""
    far, least = (f(f(z[1:3]) for z in Z) * k for f in (max, min))
    G = []
    for i in (0, 1):
        q, g = A[i], []
        q = q[(abs(q[:, 0] - p[i]) < 1.4 * far) & (q[:, 2] > p[1 - i] - 1.4 * far) & (q[:, 1] < p[1 - i] + 1.4 * far)]
        for u, a, b in sorted(map(tuple, q)):
            if not g or u - g[-1][0] > 0.004 * k:
                g.append((u, []))
            g[-1][1].append((a, b))
        g = [(u, joined(v)) for u, v in g]
        G.append([(u, v) for u, v in g if sum(b - a for a, b in v) >= short * least])
    return G


def walled(solid, every, p, Z, k, known=()):
    """p 在哪一間、跟寫的長寬 Z 合不合。solid 是實線、every 連虛線都算，各是 [直的, 橫的]，一條是 (位置, 頭, 尾)；
    known 是這張圖的牆有哪幾種厚。對得上是 [四面牆多厚]，看不出來是 None，
    差很多的是 (寫的字, 寫的長寬, 牆內的長寬, 有沒有一邊對得上, 那一間的範圍)。"""

    def cover(v, a, b):
        """a 到 b 有幾成是這條線：門窗是缺口，開放的那一邊只有一小段牆。"""
        return sum(max(0, min(y, b) - max(x, a)) for x, y in v) / (b - a)

    stop = lambda v, i, x: any(abs(q[i] - x) < 0.02 * k for q in v)  # 線的頭（0）或尾（1）剛好停在這裡
    shut = lambda q, r, i: all(stop(v[1], i % 2, r[i]) for v in (q[2:] if i < 2 else q[:2]))  # 兩側的牆停在第 i 邊
    fit = lambda x, y, u: abs(x - y) <= 0.51 * u + 0.005 + 0.002 * y
    out = (-1, 1, -1, 1)  # 四邊：左、右、下、上，哪一個方向是外面

    def bend(q, r, i, y=None):
        """牆在這裡轉彎：旁邊那道牆走到第 i 邊停住，第 i 邊從那個角開始。y 是同一邊另外一段牆的位置：旁邊那道牆要從那一段的裡面
        一路走過來，才是同一間；隔著一道牆的是隔壁。"""
        return any(
            stop(q[i][1], j % 2, r[j])
            and any(
                abs(s[i % 2] - r[i]) < 0.02 * k and (y is None or (y - s[1 - i % 2]) * out[i] > 0.3 * k)
                for s in q[j][1]
            )
            for j in ((2, 3) if i < 2 else (0, 1))
        )

    def boxes(G, ok, loose=False):
        """圍得住 p、長寬合 ok 的框：(四邊的線, 範圍, 長, 寬, 合的那幾個)。每一邊至少蓋三成半，或缺口只有一扇門寬。
        loose 的時候可以有一邊整個打通：沒有線，但是兩側的牆停在那裡；也可以有兩邊只有一小段，是牆在那裡轉彎。"""
        if loose:
            E = [
                {round(x / k, 2) for _, v in G[1 - i] for q in v for x in q} - {round(u / k, 2) for u, _ in g}
                for i, g in enumerate(G)
            ]
            G = [g + [(x * k, []) for x in e] for g, e in zip(G, E)]
        X, Y = ([(a, b) for a in g if a[0] < p[i] for b in g if b[0] > p[i]] for i, g in enumerate(G))
        for s, m, n, u, turn in [(s, *q, u, t) for s, x, y, u in Z for *q, t in ((x, y, 1), (y, x, -1))]:
            for a, b in [q for q in X if ok((q[1][0] - q[0][0]) / k, m, u)]:
                for c, d in [q for q in Y if ok((q[1][0] - q[0][0]) / k, n, u)]:
                    r, q = (a[0], b[0], c[0], d[0]), (a, b, c, d)
                    full = cover(a[1], *r[2:]), cover(b[1], *r[2:]), cover(c[1], *r[:2]), cover(d[1], *r[:2])
                    long = [r[3] - r[2]] * 2 + [r[1] - r[0]] * 2
                    gone = [i for i, c_ in enumerate(full) if c_ < 0.35 and (c_ < 0.15 or (1 - c_) * long[i] > k)]
                    if (
                        not gone
                        or loose
                        and (
                            len(gone) == 1
                            and shut(q, r, gone[0])
                            or len(gone) < 3
                            and all(full[i] >= 0.15 and bend(q, r, i) for i in gone)
                        )
                    ):
                        yield q, r, (r[1] - r[0]) / k, (r[3] - r[2]) / k, (s, m, n, u, turn)

    def face(i, u, v):
        """可能是牆面的線：外面 7～40 公分有另一條。只有一條的是傢俱；外面隔一樣遠還有好幾條的是磁磚、樓梯
        （窗常常畫成等距的四條，很密的要六條才算）。裡面隔一樣遠有好幾條的，是牆還是最後一條磁磚，看兩側的牆有沒有停在這裡。"""
        o = 1 if u > p[i] else -1
        t = [(x - u) * o / k for x, w in G[i] if any(min(b, d) - max(a, c) > 0.3 * k for a, b in v for c, d in w)]
        run = lambda x: all(any(abs(y - n * x) < 0.004 for y in t) for n in range(2, 4 if abs(x) > 0.15 else 6))
        if any(run(x) for x in t if -0.65 <= x <= -0.04):
            tiled.add((i, u))
        return any(0.07 <= x <= 0.4 for x in t) and not any(run(x) for x in t if 0.04 <= x <= 0.65)

    def thick(i, u, o, a, b):
        """牆多厚：外面 7～40 公分，蓋得最滿的那一條線。沒有是 0。"""
        t = [(round(cover(v, a, b), 1), (u - x) * o / k) for x, v in G[i] if 0.07 <= (x - u) * o / k <= 0.4]
        t = [q for q in t if q[0] >= 0.3 and (not known or min(abs(q[1] + x) for x in known) < 0.01)]
        return -max(t, default=(0, 0))[1]

    on = lambda v, x: any(a - 0.02 * k < x < b + 0.02 * k for a, b in v)
    G, near = walls(solid, p, Z, k), []
    if max(map(len, G)) > 60:
        return None  # 畫滿了線（磁磚、炸開的填充），看不出哪一條是牆
    tiled = set()
    F = [[q for q in g if face(i, *q)] for i, g in enumerate(G)]
    for (a, b, c, d), r, w, l, (s, m, n, u, turn) in boxes(F, lambda x, y, u: 0.8 < x / y < 1.25):
        side = [r[2:], r[2:], r[:2], r[:2]]  # 每一邊從哪裡到哪裡
        t = [thick(i // 2, r[i], out[i], *side[i]) for i in range(4)]
        if any((i // 2, r[i]) in tiled and not shut((a, b, c, d), r, i) for i in range(4)):
            continue
        if not all(t) or sum(on(v[1], h[0]) and on(h[1], v[0]) for v in (a, b) for h in (c, d)) < 2:
            continue
        R = (w, l), (w + (t[0] + t[1]) / 2, l + (t[2] + t[3]) / 2)  # 牆內、牆心
        if any(fit(x, m, u) and fit(y, n, u) for x, y in R):
            return t
        wall = [
            [q for x, v in G[i // 2] if -0.004 < (x - r[i]) * out[i] / k < t[i] + 0.004 for q in v] for i in range(4)
        ]
        full = [cover(joined(v), *q) for v, q in zip(wall, side)]  # 窗不是缺口，牆裡面有窗框的線
        if all(c >= 0.7 or (1 - c) * (q[1] - q[0]) <= 1.25 * k for c, q in zip(full, side)):  # 缺口頂多一扇門
            off = min(max(abs(x - m), abs(y - n)) for x, y in R) - max(0.08, u)
            half = u <= 0.1 and (fit(w, m, 0) or fit(l, n, 0))
            if not known:  # 沒有別間可以比，牆要兩兩一樣厚
                half = half and all(sum(abs(x - y) < 0.01 for y in t) > 1 for x in t)
            neat = sum(stop(v[1], i, x) for v, q in zip((a, b, c, d), side) for i, x in enumerate(q))
            near.append(((-neat, max(abs(w - m), abs(l - n))), off, r, t, (s, (m, n)[::turn], (w, l)[::turn], half, r)))
    if not near or min(q[1] for q in near) < 0:
        return None  # 差一點點
    past = lambda q, o: [(x - y) * s / k for x, y, s in zip(q, o[2], out)]  # 每一邊比 o 那一框往外多少公尺
    near = [q for q in near if q[0][0] == min(near)[0][0]]  # 牆角收得最乾淨的；衣櫃的前緣，兩側的牆不會停在那裡
    best = [
        q
        for q in near
        if not any(o[2] != q[2] and all(-0.004 < e < t + 0.004 for e, t in zip(past(q[2], o), o[3])) for o in near)
    ]  # 量進牆裡面、量到牆外面去的不算
    best = min(best or near, key=lambda q: q[0])
    for q, r, *_ in boxes(walls(every, p, Z, k, 0.15), fit, True):
        if all(e < best[3][i] + 0.004 or bend(q, r, i, best[2][i]) for i, e in enumerate(past(r, best))):
            return None  # 這一間裡面有別的線湊得出寫的長寬（到衣櫃、到梁、牆轉折的另外那一段）：不敢說對，也不說錯
    return best[-1]
