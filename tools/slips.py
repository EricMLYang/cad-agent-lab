"""手滑：同一類的其他都對、只剩一個不對，多半就是打錯、改漏。只看圖就知道，不用需求，也不用懂這一行。
樁號、坐標、圖名的比例、溝和管的長度、長寬、一行自己寫的里程和長度、分段的表、偏角。

每一項都先要有好幾個對得上，才敢說剩下那一個不對；湊不滿的不說。number_check.check() 會跑。"""

import math, re
from collections import Counter, defaultdict
from itertools import combinations, permutations

import numpy as np
from ezdxf.path import make_path

from number_check import HIGH, N, mid, profiles, same, ulp, val
from rooms import rooms

PEG = r"(?<![\d.+])(\d{1,3})\s*[Kk]?\s*\+\s*(\d{3}(?:\.\d+)?)(?![\d.])"
peg = lambda m: int(m[1]) * 1000 + float(m[2])


def size_of(e):
    t = e.dxftype()
    return (
        e.dxf.height
        if t == "TEXT"
        else e.dxf.char_height
        if t == "MTEXT"
        else getattr(e.context, "char_height", 0)
        if t == "MULTILEADER"
        else 0
    )


def pointed(S, where, V, count):
    """引線的說明寫了樁號的，箭頭指的地方投影到樁號連成的線上，里程要差不多。V：[(里程, x, y)]，單位公尺。"""
    V = V[np.argsort(V[:, 0])]
    a, b = V[:-1], V[1:]
    d, got = b[:, 1:] - a[:, 1:], []
    for w, model, h, s, p, e in S.txt:
        P = list(re.finditer(PEG, s)) if model and w == where and len(s) < 120 else []
        if len(P) != 1 or e.dxftype() != "MULTILEADER":
            continue
        q = np.array([p[0], p[1]]) / S.k - a[:, 1:]
        t = np.clip((q * d).sum(1) / np.maximum((d**2).sum(1), 1e-9), 0, 1)
        off = np.hypot(*(q - t[:, None] * d).T)
        i = int(off.argmin())
        step = b[i, 0] - a[i, 0]
        if step > 0 and off[i] < 0.75 * step:
            got.append(
                (
                    abs(a[i, 0] + t[i] * step - peg(P[0])) / step,
                    a[i, 0] + t[i] * step,
                    P[0][0],
                    h,
                    " ".join(s.split())[:14],
                )
            )
    good, bad = [q for q in got if q[0] < 0.25], [q for q in got if q[0] > 0.4]
    if len(good) >= 3 and len(bad) <= 1:
        count.hit("樁號的位置", *(q[3] for q in good))
        for _, at, said, h, t in bad:
            yield f"「{t}」的樁號寫 {said}，箭頭指的地方大約在 0K+{at:03.0f}；另外 {len(good)} 個引線都對得上（{where}，物件 #{h}）"


def pegs(S, T, count):
    """沿著一條線標的樁號：兩個樁號的直線距離不能比里程差還長，跟大家都不合的那一個就是標錯。線是彎的也對。"""
    G = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        if model and e.dxftype() in ("TEXT", "MTEXT") and (m := re.fullmatch(PEG, s.strip())):
            x, y = mid(e, s.strip()) if e.dxftype() == "TEXT" else (p[0], p[1])
            G[where, e.dxf.layer].append((peg(m), x / S.k, y / S.k, h, s.strip(), size_of(e) / S.k))
    for (where, _), L in G.items():
        L = list({(q[0], round(q[1], 2), round(q[2], 2)): q for q in L}.values())
        if not 5 <= len(L) <= 400:
            continue
        gap = 3 * max(q[5] for q in L)

        def pairs(L):
            """兩兩之間：(里程差, 直線距離, 直線比里程還長的：這兩個有一個錯)"""
            V = np.array([q[:3] for q in L], float)
            run = np.abs(V[:, None, 0] - V[None, :, 0])
            far = np.hypot(V[:, None, 1] - V[None, :, 1], V[:, None, 2] - V[None, :, 2])
            return V, run, far, far > run + gap

        V, run, far, bad = pairs(L)
        twice = {v for v, c in Counter(q[0] for q in L).items() if c == 2}  # 詳圖、比例尺旁邊又標了一次的，留合的那一個
        if 0 < len(twice) <= 2 and len(L) >= 7:
            drop = {max((i for i, q in enumerate(L) if q[0] == v), key=lambda i: bad[i].sum()) for v in twice}
            L = [q for i, q in enumerate(L) if i not in drop]
            V, run, far, bad = pairs(L)
        n = bad.sum(1)
        i = int(n.argmax())
        rest = np.delete(np.delete(bad, i, 0), i, 1)
        close = (far >= 0.8 * run - gap) & (run > 0)  # 大致是直的，里程才對得出來
        if rest.any() or not close[np.ix_(range(len(L)), range(len(L)))].any(1).mean() > 0.7:
            continue  # 不是一條線、或是放大過的，不敢說
        count.hit("樁號的位置", *(q[3] for j, q in enumerate(L) if j != i or not n[i]))
        if not n[i]:
            odd = np.abs(far - run) > gap + 0.15 * np.maximum(far, run)
            j = int(odd.sum(1).argmax())
            if len(L) >= 6 and odd[j].sum() >= len(L) - 2 and not np.delete(np.delete(odd, j, 0), j, 1).any():
                a, b = sorted(np.argsort(far[j])[1:3], key=lambda q: L[q][0])  # 別的都在一條直線上，只有它的里程太大
                yield f"樁號寫 {L[j][4]}，它的位置在 {L[a][4]} 和 {L[b][4]} 旁邊（{where}，物件 #{L[j][3]}）"
                continue
            yield from pointed(S, where, V, count)
        if n[i] >= 2:
            j = sorted((k for k in range(len(L)) if k != i), key=lambda k: far[i, k])[:2]
            a, b = sorted(L[k] for k in j)
            t = far[i, j[0]] / max(1e-9, far[i, j[0]] + far[i, j[1]])
            v = L[j[0]][0] + (L[j[1]][0] - L[j[0]][0]) * t
            yield f"樁號寫 {L[i][4]}，照它的位置應該是 {'0K' if re.search('[Kk]', L[i][4]) else '0'}+{v:03.0f} 左右，在 {a[4]} 和 {b[4]} 之間（{where}，物件 #{L[i][3]}）"


def within(S, T, count):
    """同一行字自己寫了從哪裡到哪裡，又寫了長度：0K+000～0K+120，L = 120 m。"""
    for where, _, h, s, _, _ in S.txt:
        for m in re.finditer(
            rf"{PEG}\s*[~～\-至到]\s*{PEG}\D{{0,8}}?(?:L\s*=|長|全長|共)\s*({N})\s*(?:m(?![a-z²³0-9])|公尺)", s
        ):
            d = abs(int(m[3]) * 1000 + float(m[4]) - int(m[1]) * 1000 - float(m[2]))
            count.hit("里程和長度", h)
            if not same(m[5], d, 0.5 if "." not in m[2] + m[4] + m[5] else 0.011):
                yield f"「{m[0]}」兩個樁號差 {d:g} m，長度寫 {m[5]}（{where}，物件 #{h}）"


PAIR = rf"[(（]?\s*(?:[EeXx]\s*[=:：]?\s*)?(-?{N})\s*[,，、;\s]\s*(?:[NnYy]\s*[=:：]?\s*)?(-?{N})\s*[)）]?"


def swaps(raw):
    """兩個數字對調，會變成哪些數字。開頭多一個 0 的不算，沒有人這樣打。"""
    L = {raw[:i] + raw[j] + raw[i + 1 : j] + raw[i] + raw[j + 1 :] for i, j in combinations(range(len(raw)), 2)}
    return {t for t in L - {raw} if re.fullmatch(rf"-?{N}", t) and not re.match(r"-?0\d", t)}


def typos(raw):
    """打錯一個數字的：兩個對調，或其中一個按錯。"""
    one = {raw[:i] + d + raw[i + 1 :] for i, c in enumerate(raw) if c.isdigit() for d in "0123456789" if d != c}
    return swaps(raw) | {t for t in one if not re.match(r"-?0\d", t)}


def meant(raw, want, near):
    """raw 是寫的，want 是照位置算的。差不多就照寫的；兩個數字對調就對的，說對調的那個。"""
    if abs(val(raw) - want) < near:
        return raw
    L = {t for t in swaps(raw) if abs(val(t) - want) < near}
    return L.pop() if len(L) == 1 else f"{want:.0f}"


def marks(S, T, count):
    """一點旁邊寫的坐標 (14, 22)：跟它在圖上的位置比。整張圖平移、轉過角度的（自己的坐標對 TWD97）也對得起來。"""
    G = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        t = " ".join(s.split())
        if not model or len(t) > 60 or e.dxftype() not in ("TEXT", "MTEXT", "MULTILEADER"):
            continue
        m = re.fullmatch(PAIR, t) if re.search(r"[(（,，]", t) else None
        m = m or re.search(rf"(?<![A-Za-z])[EX]\s*[=:：]?\s*(-?{N})\s*[,，、;]?\s*[NY]\s*[=:：]?\s*(-?{N})", t)
        if m and (m[1], m[2]) != ("0", "0"):
            x, y = mid(e, s.strip()) if e.dxftype() == "TEXT" else (p[0], p[1])
            G[where, bool(re.search("[A-Za-z]", m[0]))].append(
                (val(m[1]), val(m[2]), x / S.k, y / S.k, h, m[0].strip(), size_of(e) / S.k, m[1], m[2])
            )
    for (where, _), L in G.items():
        L = list({(q[0], q[1], round(q[2], 2), round(q[3], 2)): q for q in L}.values())
        if not 5 <= len(L) <= 300:
            continue
        A = np.array([complex(q[0], q[1]) for q in L])
        P = np.array([complex(q[2], q[3]) for q in L])
        near = 10 * max(q[6] for q in L) or 0.02 * np.ptp(P.real)
        best = np.zeros(len(L), bool)
        for i, j in (
            combinations(range(len(L)), 2) if len(L) <= 60 else ((i, i + d) for d in (1, 7) for i in range(len(L) - d))
        ):
            if abs(P[i] - P[j]) < 4 * near:
                continue
            r = (A[i] - A[j]) / (P[i] - P[j])
            if abs(abs(r) - 1) > 0.15:
                continue
            on = np.abs(A - A[i] - r / abs(r) * (P - P[i])) < near
            if on.sum() > best.sum():
                best, turn, base = on, r / abs(r), (A[i], P[i])
        if best.sum() < max(4, 0.75 * len(L)):
            continue
        count.hit("坐標標的位置", *(q[4] for q, ok in zip(L, best) if ok))
        V = np.array([complex(*v) / S.k for _, q, _ in S.lines() for v in q] or [np.inf])
        if abs(turn - 1) < 1e-3 and abs(base[0] - base[1]) < near:  # 圖上的坐標就是寫的坐標，不用再平移
            turn, base = 1, (0, 0)
        for q, p, ok in zip(L, P, best):
            if not ok:
                v = V[np.abs(V - p).argmin()]
                w = base[0] + turn * ((v if abs(v - p) < near / 2 else p) - base[1])
                x, y = meant(q[7], w.real, near), meant(q[8], w.imag, near)
                yield f"坐標寫 {q[5]}，照其他 {int(best.sum())} 個的位置，這裡應該是 ({x}, {y})（{where}，物件 #{q[4]}）"


def titles(S, T, count):
    """一張圖紙上有好幾種比例：圖名下面寫的，要跟它旁邊那個視埠一樣，不是這張圖紙上有就算對。"""
    V = defaultdict(list)
    for n, v, s, _, _ in S.vp:
        c, w, h = v.dxf.center, v.dxf.width / 2, v.dxf.height / 2
        V[n].append((c.x - w, c.y - h, c.x + w, c.y + h, round(1000 / S.k / s)))
    G = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        if model or len(s) > 40 or len({q[4] for q in V.get(where, ())}) < 2 or e.dxftype() not in ("TEXT", "MTEXT"):
            continue
        if m := re.search(r"(?:^|橫|S)\s*[=:]?\s*1\s*[:/]\s*(\d{1,4})(?![\d.])", s.strip()):
            far = sorted(
                (math.hypot(max(a - p[0], 0, p[0] - c), max(b - p[1], 0, p[1] - d)), k) for a, b, c, d, k in V[where]
            )
            G[where].append((int(m[1]), {k for q, k in far if q <= far[0][0] + 10}, h, s.strip()))
    for where, L in G.items():
        good = [q for q in L if q[0] in q[1]]
        if len(good) < 2 or len(L) - len(good) > len(good) / 2:
            continue
        count.hit("圖名的比例", *(q[2] for q in good))
        yield from (
            f"圖名寫 {t}，它旁邊的視埠是 {'、'.join(f'1:{k}' for k in sorted(near))}（{where}，物件 #{h}）"
            for n, near, h, t in L
            if n not in near and n in {q[4] for q in V[where]}  # 這張圖紙上根本沒有的，sheets() 已經報了
        )


def lengths(S, T, count):
    """溝、管旁邊寫的 L=58.30 m：同一張圖其他幾段都等於兩頭兩個井的距離，只有這一段不是。"""
    G = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        if model and len(s) < 80 and e.dxftype() in ("TEXT", "MTEXT"):
            for m in re.finditer(rf"(?<![A-Za-z])L\s*=\s*({N})\s*(?:m(?![a-z²³])|公尺)", s):
                if "." in m[1] and val(m[1]) > 1:
                    G[where].append(
                        (
                            h,
                            m[1],
                            p,
                            math.radians(e.get_rotation() if e.dxftype() == "MTEXT" else e.dxf.get("rotation", 0)),
                        )
                    )
    if not any(len(L) >= 3 for L in G.values()):
        return
    small = 3 * S.k
    P = [
        tuple(np.mean(q[:4], 0)) for _, q, shut in S.lines() if shut and len(q) in (4, 5) and np.ptp(q, 0).max() < small
    ]
    P += [(e.dxf.center.x, e.dxf.center.y) for e in S.msp.query("CIRCLE") if e.dxf.radius < small]
    if len(P) < 3:
        return
    P = np.unique(np.round(np.array(P, float), 3), axis=0)

    def bent(a, b):
        """兩頭在 a、b 這兩個井的線，沿著線量多長（公尺）。"""
        for e in S.msp.query("LWPOLYLINE POLYLINE ARC SPLINE"):
            q = make_path(e)
            c, d = ((v.x, v.y) for v in (q.start, q.end))
            if min(max(math.dist(a, c), math.dist(b, d)), max(math.dist(a, d), math.dist(b, c))) < small:
                v = [(w.x, w.y) for w in q.flattening(0.01 * S.k)]
                yield sum(map(math.dist, v, v[1:])) / S.k

    for where, L in G.items():
        if len(L) < 3:
            continue
        got = []
        for h, raw, p, r in L:
            u = np.array([math.cos(r), math.sin(r)])
            q = P - np.array([p[0], p[1]])
            t, d = q @ u, q @ np.array([-u[1], u[0]])
            n = val(raw) * S.k
            ok = np.abs(d) < 0.12 * n  # 跟字平行、在字旁邊的那幾個井
            a, b = np.flatnonzero(ok & (t < 0)), np.flatnonzero(ok & (t > 0))
            two = [(t[j] - t[i], i, j) for i in a for j in b if abs(d[i] - d[j]) < 0.01 * (t[j] - t[i]) + 0.05 * S.k]
            if (
                two
                and not same(raw, min(two)[0] / S.k, 0.002)
                and any(same(raw, v, 0.01) for v in bent(*P[[*min(two)[1:]]]))
            ):
                two = []  # 管是彎的，長度沿著線量；對得上，但不拿來當作直的
            got.append((h, raw, min(two)[0] / S.k if two else None))
        good = [q for q in got if q[2] and same(q[1], q[2], 0.002)]
        left = [q for q in got if q[2] and not same(q[1], q[2], 0.002)]
        if len(good) >= 2 and len(left) == 1:
            h, raw, d = left[0]
            yield f"長度寫 L={raw} m，旁邊那一段（井到井）畫的是 {d:.2f} m；同一張圖另外 {len(good)} 段都對得上（{where}，物件 #{h}）"


def frames(S, T, count):
    """框裡面寫的長寬（淨 6.0×12.0 m），要跟畫的那一框一樣。一邊對得上、另一邊差一點，才說。"""
    L = []
    for where, model, h, s, p, e in S.txt:
        if (
            not model
            or len(s) > 90
            or "=" in s
            or e.dxftype() not in ("TEXT", "MTEXT", "MULTILEADER")
            or re.search("孔|梁|樑|門|窗|版|鋼|筋", s)
        ):
            continue
        for m in re.finditer(
            rf"(?<![\d.×xX*])({N})\s*[×xX*]\s*({N})(?!\s*[×xX*\d.])\s*(mm|cm|m|公分|公厘|公尺)?(?![a-z²³0-9])", s
        ):
            L.append((where, h, m, p))
    if not L:
        return
    R = []
    for e, q, shut in S.lines():
        if len(q) == 5 and tuple(q[0]) == tuple(q[-1]):
            q, shut = q[:-1], True
        if len(q) != 4 or not shut:
            continue
        a, b, c = (np.array(v, float) for v in q[:3])
        u, v = b - a, c - b
        if abs(u @ v) < 1e-3 * np.linalg.norm(u) * np.linalg.norm(v) and np.linalg.norm(
            a + c - b - np.array(q[3])
        ) < 1e-3 * np.linalg.norm(u):
            R.append((a, u, v))
    for where, h, m, p in L:
        U = (
            [{"mm": 0.001, "公厘": 0.001, "cm": 0.01, "公分": 0.01, "m": 1, "公尺": 1}[m[3]]]
            if m[3]
            else [1, 0.01, 0.001]
        )
        p, near = np.array([p[0], p[1]], float), []
        for a, u, v in R:
            x, y = (p - a) @ u / (u @ u), (p - a) @ v / (v @ v)
            if 0 < x < 1 and 0 < y < 1:
                near.append(tuple(np.hypot(*w) / S.k for w in (u, v)))
        fits = lambda s, w, k: abs(val(s) * k - w) <= 0.51 * ulp(s) * k + 0.002 * w
        both = [r for r in near for k in U for w, d in (r, r[::-1]) if fits(m[1], w, k) and fits(m[2], d, k)]
        if both:
            count.hit("畫的長寬", h)
            S.framed.add(h)
            continue
        half = []  # 一邊對得上，另一邊差一點，或兩個數字對調就對
        for w, d, k in ((w, d, k) for r in near for k in U for w, d in (r, r[::-1])):
            for side, a, other, b in ((m[1], w, m[2], d), (m[2], d, m[1], w)):
                off = val(other) * k / b
                if fits(side, a, k) and (0.6 < off < 1.67 or any(fits(t, b, k) for t in swaps(other))):
                    half.append((abs(math.log(off)), w, d))
        if half:
            _, w, d = min(half)
            S.framed.add(h)
            yield f"寫 {m[0].strip()}，它那一框畫的是 {w:.2f}×{d:.2f} m（{where}，物件 #{h}）"


def legs(S, T, count):
    """分段的表：一列有長度、起點和終點的底高、坡度。底高差除以長度要等於坡度。寫成一個範圍（1.0～3.3）的，要在範圍裡。"""
    line = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        if e.dxftype() == "TEXT":
            x, y = mid(e, s.strip())
            line[where, model, round(y / S.k if model else y, 1)].append((x, s.strip(), h))
    KIND = (
        ("長", r"(?:長度?|段長|L)\s*[（(]?\s*(?:m|公尺)?\s*[)）]?"),
        ("起", r"(?:起點?|上游)\D{0,4}(?:底高?|高程)\D*"),
        ("終", r"(?:[終迄末]點?|下游)\D{0,4}(?:底高?|高程)\D*"),
        ("坡", r"(?:設計)?(?:坡度|坡降|縱坡)\s*[（(]?\s*%?\s*[)）]?"),
    )
    names = defaultdict(list)
    for (where, model, y), r in line.items():
        r.sort()
        col = {k: q for q in r for k, w in KIND if re.fullmatch(w, q[1])}
        if len(col) < 4:
            continue
        for (w, m, yy), o in line.items():
            if (w, m) != (where, model) or yy >= y:
                continue
            cell = {}
            for q in o:
                c = min(r, key=lambda c: abs(c[0] - q[0]))
                cell.update({k: q for k, v in col.items() if v is c})
            n = {k: re.findall(N, v[1]) for k, v in cell.items()}
            if len(cell) < 4 or any(len(n[k]) != 1 for k in "長起終") or not 1 <= len(n["坡"]) <= 2:
                continue
            far, a, b = (val(n[k][0]) for k in "長起終")
            if far <= 0:
                continue
            g, tol = (
                (a - b) / far * 100,
                (ulp(n["起"][0]) + ulp(n["終"][0])) / 2 / far * 100 + abs(a - b) / far**2 * 100 * ulp(n["長"][0]) / 2,
            )
            L = sorted(map(val, n["坡"]))
            name = next((q[1] for q in sorted(o) if re.search(r"[^\W\d_]", q[1])), "")
            names[name].append((L, cell["坡"], where))
            slack = tol + 0.51 * ulp(n["坡"][0])
            H = [cell[k][2] for k in "長起終坡"]
            if L[0] - slack <= abs(g) <= L[-1] + slack and g > -tol:
                count.hit("分段的坡度", *H)
            else:
                yield f"「{name}」由 {n['起'][0]} 到 {n['終'][0]}、長 {n['長'][0]} m，算出來是 {g:.1f}%，表上的坡度是 {cell['坡'][1]}（{where}，物件 {'、'.join('#' + h for h in H)}）"
    for where, _, h, s, _, _ in S.txt if names else ():
        m = re.search(rf"(?<![A-Za-z])i\s*=\s*({N})\s*%", s)
        R = names.get(re.split(r"[\s，,（(：:]", s.strip())[0], []) if m and len(s) < 90 else []
        if len(R) != 1:
            continue
        L, cell, there = R[0]
        u = 0.51 * max(ulp(m[1]), ulp(re.findall(N, cell[1])[0]))
        count.hit("分段的坡度", h, n=1)
        if not L[0] - u <= val(m[1]) <= L[-1] + u:
            yield f"「{' '.join(s.split())[:12]}」寫 i={m[1]}%，表上是 {cell[1]}（{where}，物件 #{h}；{there}，物件 #{cell[2]}）"


def bends(S, T, count):
    """轉折點寫的偏角，跟中心線在那一點轉的角度比。"""
    L = [
        (where, h, m[1], p)
        for where, model, h, s, p, e in S.txt
        if model and len(s) < 120
        for m in re.finditer(rf"(?:偏角|交角|I\.?A\.?)\s*[=:：]?\s*({N})\s*°(?!\s*\d)", s)
    ]
    if not L:
        return
    V = [
        (q[i], q[i - 1], q[i + 1])
        for _, q, _ in S.lines()
        for i in range(1, len(q) - 1)
        if math.dist(q[i], q[i - 1]) > S.k and math.dist(q[i], q[i + 1]) > S.k
    ]
    for where, h, raw, p in L:
        c = sorted((math.dist(v[0], (p[0], p[1])), k) for k, v in enumerate(V))[:12]
        turn = [
            abs(
                (math.degrees(math.atan2(b[1] - o[1], b[0] - o[0]) - math.atan2(o[1] - a[1], o[0] - a[0])) + 180) % 360
                - 180
            )
            for d, k in c
            if d < 0.5 * S.k
            for o, a, b in [V[k]]
        ]
        if any(same(raw, t, 0.02) for t in turn):
            count.hit("偏角", h)
        elif turn and max(turn) - min(turn) < 0.5:
            yield f"偏角寫 {raw}°，圖上這一點轉 {turn[0]:.1f}°（{where}，物件 #{h}）"


def stations(S, T, count):
    """說明裡寫了樁號和高程的（0K+120 下游溝底 EL.11.52），跟縱斷面資料表同一樁的比。同一個里程有兩條縱斷面的，不知道是哪一條，不比。"""
    at = defaultdict(list)
    for n, (where, st, R, _) in enumerate(profiles(S)):
        for head, cell in R:
            for k, w in HIGH.items():
                if re.fullmatch(rf"(?:{w}|底高)\D*", head) and (k == "底高" or "底高" not in head):
                    [at[k, round(st[i][1], 1)].append((n, [v for v, _ in q], where, q[0][1])) for i, q in cell.items()]
    for where, _, h, s, _, e in S.txt if at else ():
        P = list(re.finditer(PEG, s))
        if len(s) > 120 or len(P) != 1 or len(s.strip()) < len(P[0][0]) + 4:
            continue
        for k, w in HIGH.items():
            for m in re.finditer(rf"(?:{w})[^\d\n寬深厚長徑坡淨+=]{{0,6}}({N})", s):
                R = at.get((k, round(peg(P[0]), 1)), [])
                if len(R) != 1 or "." not in m[1] or "。" in s[P[0].end() : m.start()]:
                    continue
                _, V, there, h2 = R[0]
                count.hit("同一樁的高程", h)
                if not any(abs(val(v) - val(m[1])) <= max(ulp(v), ulp(m[1])) * 0.5001 + 1e-6 for v in V):
                    yield f"{P[0][0]} 的{k}寫 {m[1]}，縱斷面的資料表是 {'/'.join(V)}（{where}，物件 #{h}；{there}，物件 #{h2}）"


KEYED = rf"([A-Za-zφØø⌀∅\u4e00-\u9fff]+)\s*[=:：.]?\s*({N})\s*(%|‰|mm|cm|m|公分|公尺)?"


def twins(S, T, count):
    """兩張圖都寫了同一條管、同一段溝（管徑、坡度都一樣），只有一個數字的兩個字前後顛倒：L=8.52 和 L=8.25。"""
    P = defaultdict(list)
    for where, _, h, s, _, _ in S.txt:
        t = " ".join(s.split())
        if len(t) < 90 and "=" in t:
            P[h] = [{k[-1] if k[-1] in "φØø⌀∅" else k: v for k, v, _ in re.findall(KEYED, t)}, where, t]
    L = [(h, *q) for h, q in P.items() if len(q[0]) >= 2]
    seen = Counter((k, v) for _, K, _, _ in L for k, v in K.items())
    for (h1, A, w1, _), (h2, B, w2, _) in combinations(L[:400], 2):
        both = A.keys() & B.keys()
        off = [k for k in both if A[k] != B[k]]
        if w1 == w2 or len(off) != 1:
            continue
        alike = [A[k] for k in both if A[k] == B[k]]
        if len(alike) < 2 and not any(len(v.replace(".", "")) >= 3 and "." in v for v in alike):
            continue
        a, b = A[off[0]], B[off[0]]
        if (
            "." in a
            and len(a) == len(b)
            and sum(x != y for x, y in zip(a, b)) == 2
            and sorted(a) == sorted(b)
            and seen[off[0], a] == seen[off[0], b] == 1
        ):
            yield f"同一段寫了兩種：{off[0]}={a}（{w1}，物件 #{h1}）、{off[0]}={b}（{w2}，物件 #{h2}），兩個數字前後顛倒"


def grid(S):
    """圖上一列一列的字：{(哪一張, 是不是模型, y): [(x, 字, 物件)]}"""
    G = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        if e.dxftype() in ("TEXT", "MTEXT") and len(s) < 40:
            x, y = mid(e, s.strip()) if e.dxftype() == "TEXT" else (p[0], p[1])
            G[where, model, round(y / S.k if model else y, 1)].append((x, " ".join(s.split()), h))
    return {k: sorted(v) for k, v in G.items()}


CODE1 = r"[A-Z]{1,3}-?\d{1,3}[a-z]?"
ROOM = r"[\u4e00-\u9fff]{1,6}\d{0,2}[A-Z]?"


def areas(S, T, count):
    """平面圖房間名稱下面寫的面積，跟面積表同一個名字的比。"""
    G, table = grid(S), defaultdict(list)
    for (where, model, y), r in G.items():
        head = [
            q
            for q in r
            if re.search(r"面積\s*[／/（(]?\s*(?:m2)?\s*[)）]?$", q[1]) and not re.search("窗|需求|採光|基地", q[1])
        ]
        if len(head) != 1:
            continue
        if len(r) == 1:  # 只有標題，下面就是「客廳　23.27」一列一列
            for (w, m, yy), o in G.items():
                if (w, m) != (where, model) or yy >= y or len(o) != 2 or not re.fullmatch(ROOM, o[0][1]):
                    continue
                if re.fullmatch(rf"{N}(?:\s*m2)?", o[1][1]) and abs(o[0][0] - r[0][0]) < 80:
                    table[o[0][1]].append((where, re.match(N, o[1][1])[0], o[1][2]))
            continue
        for (w, m, yy), o in G.items():
            if (w, m) == (where, model) and yy < y and len(o) >= 2 and re.fullmatch(ROOM, o[0][1]):
                c = [
                    q
                    for q in o[1:]
                    if min(r, key=lambda t: abs(t[0] - q[0])) is head[0] and re.fullmatch(rf"{N}(?:\s*m2)?", q[1])
                ]
                if len(c) == 1:
                    table[o[0][1]].append((where, re.match(N, c[0][1])[0], c[0][2]))
    if len(table) < 3:
        return
    T_ = [(s, p, h, w, size_of(e)) for w, m, h, s, p, e in S.txt if m and e.dxftype() in ("TEXT", "MTEXT")]
    room, got = [(t.strip(), q, w) for t, q, _, w, _ in T_ if re.fullmatch(ROOM, t.strip())], []
    for s, p, h, w, z in T_:
        L = [q.strip() for q in s.strip().split("\n")]
        if not (m := re.fullmatch(rf"({N})\s*m2", L[-1])):
            continue
        name = L[0] if len(L) == 2 else None
        if len(L) == 1:
            near = [
                (math.dist((q[0], q[1]), (p[0], p[1])), t)
                for t, q, w2 in room
                if w2 == w and 0 < q[1] - p[1] < 3 * z and abs(q[0] - p[0]) < 6 * z
            ]
            name = min(near)[1] if near else None
        R = [q for q in table.get(name, []) if q[0] == w] or table.get(name, [])
        if len(R) == 1:
            got.append((name, m[1], h, w, *R[0]))
    good = [q for q in got if same(q[1], val(q[5])) or same(q[5], val(q[1]))]
    if len(good) < 3 or len(got) - len(good) > len(good) / 2:
        return
    count.hit("房間面積", *(h for q in good for h in (q[2], q[6])))
    yield from (
        f"「{n}」平面圖寫 {a} m²，面積表是 {b}（{w}，物件 #{h}；{w2}，物件 #{h2}）"
        for n, a, h, w, w2, b, h2 in got
        if (n, a, h, w, w2, b, h2) not in good
    )


FLOOR = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
floor = lambda t: (
    (m := re.search(r"([一二三四五六七八九])\s*[樓層]|(?<![\dA-Z])(\d)\s*(?:F|FL|樓|層)(?![A-Z])", t))
    and (FLOOR.get(m[1]) or int(m[2]))
)


def schedule(S, T, count):
    """門窗表寫的數量，跟平面圖上標的個數比。表上分樓層的一層一層比；大部分都對得上，才說不對的那幾個。"""
    G, tag = grid(S), defaultdict(Counter)
    for where, model, h, s, p, e in S.txt:
        if model and "平面" in where and re.fullmatch(CODE1, s.strip()):
            tag[s.strip()][where] += 1
    for (where, model, y), r in G.items():
        cols = [
            (q, floor(q[1])) for q in r if len(q[1]) <= 6 and (floor(q[1]) or re.search("數量|樘數|合計|小計", q[1]))
        ]
        if len(r) < 4 or not cols or not re.search("編號|代號|符號", " ".join(q[1] for q in r)):
            continue
        plans = {w for c in tag.values() for w in c}
        if any(f and not any(floor(w) == f for w in plans) for _, f in cols):
            cols = [q for q in cols if q[1]]  # 有一層的平面不在這個檔裡，合計就不能比
        got = []
        for (w, m, yy), o in G.items():
            if (
                (w, m) != (where, model)
                or yy >= y
                or not (c := next((q for q in o if re.fullmatch(CODE1, q[1])), None))
            ):
                continue
            for (x, _, _), f in cols:
                v = [q for q in o if min(r, key=lambda t: abs(t[0] - q[0]))[0] == x and re.fullmatch(r"\d{1,3}", q[1])]
                on = [w for w in plans if floor(w) == f] if f else sorted(plans)
                if len(v) == 1 and on:
                    got.append((c[1], f, int(v[0][1]), sum(tag[c[1]][w] for w in on), v[0][2]))
        good = [q for q in got if q[2] == q[3]]
        if len(good) < 4 or len(got) - len(good) > len(good) / 3:
            continue
        count.hit("門窗數量", *(q[4] for q in good))
        by = defaultdict(list)
        [by[q[0]].append(q) for q in got if q not in good]
        for c, B in by.items():
            B = [q for q in B if q[1]] or B
            yield f"{c} 表上寫 {'、'.join(f'{f}樓 {a} 個' if f else f'共 {a} 個' for _, f, a, _, _ in B)}，平面圖標了 {'、'.join(f'{b} 個' for *_, b, _ in B)}（{where}，物件 {'、'.join('#' + q[4] for q in B)}）"


KIN = lambda t: re.sub(
    r"[A-Za-z0-9一二三四五六七八九十()（）/\-\s區段]+", "", t
)  # 平面圖一、平面圖二；A 區、B 區：同一種圖


def unmarked(S, T, count):
    """表裡一個一個列出來的井、點，平面上別的都有標，只有一兩個沒標。門窗表有寫數量，schedule() 會看。"""
    rows_, marked, G = defaultdict(dict), defaultdict(set), grid(S)
    code = rf"(?<![A-Za-z0-9.\-]){CODE1}(?![A-Za-z0-9.\-])"
    count_of = lambda t: re.search("數量|樘數|合計|小計", t) or floor(t)
    heads = [(k, r) for k, r in G.items() if len(r) >= 3 and not any(re.fullmatch(N, t) for _, t, _ in r)]
    for (where, model, y), r in G.items():
        if model or len(r) < 3 or sum(bool(re.fullmatch(N, t)) for _, t, _ in r) < 2:
            continue
        over = [
            (yy, q)
            for (w, m, yy), q in heads
            if (w, m) == (where, model) and yy > y and q[0][0] <= r[0][0] + 5 <= q[-1][0]
        ]
        if over and any(count_of(t) for _, t, _ in min(over, key=lambda q: q[0])[1]):
            continue
        for x, t, h in r:
            if len(t) < 16 and (c := re.findall(code, t)):
                rows_[where, round(x / 12)].update({q: (h, t) for q in c})
    for where, model, _, s, _, e in S.txt:
        if model and len(s) < 80:
            marked[where].update(re.findall(code, s))
    for (where, _), C in rows_.items():
        seen = set().union(*(v for w, v in marked.items() if KIN(w) == KIN(where)))
        miss = [c for c in C if c not in seen]
        if len(C) >= 5 and 0 < len(miss) <= max(1, 0.2 * len(C)):
            yield (
                "表裡有 "
                + "、".join(f"「{C[c][1]}」（物件 #{C[c][0]}）" for c in miss)
                + f"，這一張的平面上沒有標 {'、'.join(miss)}；同一張表另外 {len(C) - len(miss)} 個都有標（{where}）"
            )


def drawn(S, T, count):
    """縱斷面資料表的一列，跟畫在上面的線比：別樁都在線上、只有一樁不在，就是那一格打錯。直的放大幾倍，從對得上的自己算。"""
    for where, st, R, _ in profiles(S) if any(len(q[1]) >= 4 for q in profiles(S)) else ():
        k = float(np.median([(x - y) / (v - w) for (x, v), (y, w) in combinations(st, 2) if v != w] or [0]))
        c0 = float(np.median([x - k * v for x, v in st]))  # 樁號擠在一起的字會挪開，位置照里程算才準
        X = [c0 + k * v if abs(c0 + k * v - x) < 0.02 * abs(st[-1][0] - st[0][0]) else x for x, v in st]
        slip = 0.001 * abs(st[-1][0] - st[0][0])
        L, lay = [], defaultdict(list)  # 每條線在每一樁的高度；有落差的一樁有兩個
        for e, q, shut in S.lines():
            if len(q) < 2 or min(x for x, _ in q) > X[-1] or max(x for x, _ in q) < X[0]:
                continue
            q = [*q, q[0]] if shut else q  # 溝身、牆畫成一塊的，上緣和下緣都算
            at = defaultdict(set)
            for (x0, y0), (x1, y1) in zip(q, q[1:]):
                for i, x in enumerate(X):
                    if min(x0, x1) - slip <= x <= max(x0, x1) + slip:
                        t = (x - x0) / (x1 - x0) if abs(x1 - x0) > slip else None
                        at[i] |= {y0, y1} if t is None else {y0 + (y1 - y0) * min(1, max(0, t))}
            if len(at) >= 4:
                L.append(at)
            if len(at) >= 2 and len({y for v in at.values() for y in v}) > 1:
                lay[e.dxf.layer].append(at)
        for G in lay.values():  # 一段一段畫的，同一個圖層接起來
            if 2 <= len(G) <= 6 and len(one := set().union(*G)) >= 4:
                L.append({i: set().union(*(at.get(i, set()) for at in G)) for i in one})
        rows_ = [(hd, {i: q for i, q in c.items() if all("." in v for v, _ in q)}) for hd, c in R]
        rows_ = [(hd, c) for hd, c in rows_ if len(c) >= 4 and len({val(v) for q in c.values() for v, _ in q}) >= 3]

        def on(c, at, a, b):
            """這一列有哪幾樁在這條線上：{第幾樁}"""
            return {
                i
                for i, q in c.items()
                if i in at
                and all(any(abs(y - a - b * val(v)) <= b * (0.51 * ulp(v) + 0.015) for y in at[i]) for v, _ in q)
            }

        fits = []  # (幾樁在線上, a, b)：高度 = a + b × 高程
        for _, c in rows_:
            for at in L:
                I = [i for i in c if i in at]
                P = [(val(c[i][0][0]), y) for i in I for y in at[i]]
                C = Counter()
                for (v, y), (w, z) in combinations(P, 2):
                    if abs(v - w) > 0.05 and (b := (y - z) / (v - w)) > 0:
                        C[round(y - b * v, 1 if abs(y) < 1e4 else 0), float(f"{b:.3g}")] += 1
                for (_, k), _ in C.most_common(2):
                    a = float(np.median([y - k * v for v, y in P]))
                    if (n := len(on(c, at, a, k))) >= max(4, 0.75 * len(c)):
                        fits.append((n, a, k))
        if not fits:
            continue
        # 一張縱斷面只有一個比例：挑讓最多格落在線上的那一個
        _, a, b = max((sum(max(len(on(c, at, a, b)) for at in L) for _, c in rows_), a, b) for _, a, b in set(fits))
        for hd, c in rows_:
            best = max((on(c, at, a, b) for at in L), key=len, default=set())
            at = next(q for q in L if on(c, q, a, b) == best)
            off = [i for i in c if i not in best and i in at]
            if len(best) < max(3, 0.75 * len(c)) or len(off) > max(1, 0.15 * len(c)):
                continue
            count.hit("資料列和畫的線", *(h for i in best for _, h in c[i]))
            for i in off:
                E = [(y - a) / b for y in at[i]]
                for v, h in c[i]:
                    flip = [e for e in E if any(abs(val(t) - e) < ulp(v) for t in swaps(v))]  # 對調兩個數字就在線上
                    e = min(flip or E, key=lambda e: abs(e - val(v)))
                    if abs(e - val(v)) > 0.51 * ulp(v) + 0.015:
                        d = len(v.split(".")[1])
                        yield f"資料表「{hd.strip()[:12]}」0K+{st[i][1]:03.0f} 寫 {v}，畫的線在那裡是 {e:.{d}f}；另外 {len(best)} 樁都在線上（{where}，物件 #{h}）"


def grids(S, T, count):
    """方格線寫的坐標就是它自己的位置（E 251400 寫在 X=251400）：別的都對、只有一個不對，就是打錯。"""
    G = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        m = re.fullmatch(r"([ENXY])?\s*[=:]?\s*(\d{3,8}(?:\.\d+)?)", s.strip()) if model else None
        if m and e.dxftype() in ("TEXT", "MTEXT"):
            x, y = mid(e, s.strip()) if e.dxftype() == "TEXT" else (p[0], p[1])
            v, near, px, py, x, y = val(m[2]), 3 * size_of(e) / S.k, p[0] / S.k, p[1] / S.k, x / S.k, y / S.k
            k = "x" if min(abs(v - x), abs(v - px)) < near else "y" if min(abs(v - y), abs(v - py)) < near else None
            G[where, e.dxf.layer].append((k, m[1], m[2], x, y, px, py, near, h))
    for (where, _), L in G.items():
        good = [q for q in L if q[0]]
        if len(good) < 4 or len({g[2] for g in good}) < 3:
            continue

        def kin(q):
            """跟它同一排（或都寫著 E、都寫著 N）、位數一樣的那幾個。"""
            _, pre, raw, x, y, _, _, near, _ = q
            row = lambda g: abs(g[4] - y) < near / 3 if g[0] == "x" else abs(g[3] - x) < near
            return [g for g in good if g[1] == pre and len(g[2]) == len(raw) and (pre or row(g))]

        bad = [q for q in L if not q[0] and len(kin(q)) >= 2]
        if len(bad) > max(1, 0.15 * len(good)):
            continue
        count.hit("方格坐標", *(g[-1] for g in good))
        for q in bad:
            way = kin(q)[0][0]
            at, V = (q[5] if way == "x" else q[6]), sorted({val(g[2]) for g in good if g[0] == way})
            step = min((b - a for a, b in zip(V, V[1:])), default=0)
            v = V[0] + round((at - V[0]) / step) * step if step else at
            yield f"方格坐標寫 {q[2]}，它的位置是 {v:.10g}；另外 {len(good)} 個都對（{where}，物件 #{q[-1]}）"


def lone(S, T, count):
    """E、N 分兩行寫的點坐標，圖上要真的有這個 X、這個 Y：別的都有、只有一個沒有，就是打錯。"""
    G = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        if model and (m := re.fullmatch(r"([ENXY])\s*[=:]?\s*(\d{2,8}\.\d{2,4})", s.strip())):
            G[where].append((m[1], m[2], h))
    if not any(len(L) >= 4 for L in G.values()):
        return
    P = [v for _, q, _ in S.lines() for v in q]
    P += [(c.x, c.y) for c in (e.dxf.center for e in S.msp.query("CIRCLE"))]
    P += [(c.x, c.y) for c in (e.dxf.insert for e in S.msp.query("INSERT"))]
    if not P:
        return
    V = [np.unique(np.round(np.array([p[i] for p in P], float) / S.k, 4)) for i in (0, 1)]
    for where, L in G.items():
        got = []
        for a, raw, h in L:
            hit = lambda t, W=V[a in "NY"]: float(np.abs(W - val(t)).min()) <= 0.6 * ulp(raw)
            got.append((hit(raw), a, raw, h, [t for t in swaps(raw) if hit(t)] if not hit(raw) else []))
        good, bad = [q for q in got if q[0]], [q for q in got if not q[0]]
        if len(good) < 4 or len(bad) > max(1, 0.2 * len(good)):
            continue
        count.hit("點的坐標", *(q[3] for q in good))
        for _, a, raw, h, t in bad:
            if len(t) == 1:
                yield f"坐標寫 {a} {raw}，圖上沒有這個位置，有的是 {t[0]}；另外 {len(good)} 個都對得上（{where}，物件 #{h}）"


def strange(S, T, count):
    """同一種標註裡，有一個跟其他的差太多，改一個字就合理：EL.160.00 是 106.00、INV 368.2 是 638.2。"""
    V, fam = [], defaultdict(list)
    EL = rf"(?:EL\.?|標高|高程|[HL]WL|[溝池管底頂面]高?|水位)\s*[.:：=]?\s*\+?({N})(?!\s*(?:[%‰×xX*~～]|cm|mm|公分))"
    for where, model, h, s, _, e in S.txt:
        V += [(val(m[1]), m[1], h, where) for m in re.finditer(EL, s) if "." in m[1]]
        t = s.strip()
        if model and re.fullmatch(r"\d{2,4}\.\d{1,3}|\d{3,4}", t):  # 等高線、測點上的字：一樣大、同一層
            fam[where, e.dxf.layer, round(size_of(e) / S.k, 3), len(t.split(".")[-1]) if "." in t else 0].append(
                (val(t), t, h, where)
            )
        if len(t) < 60:
            for m in re.finditer(
                r"(?<![A-Za-z\u4e00-\u9fff])([A-Za-z\u4e00-\u9fff]{2,10})[ .:：=]{0,3}(\d{2,4}\.\d{1,3})(?![\d%])",
                t,
            ):
                fam[m[1].upper(), len(m[2].split(".")[1])].append((val(m[2]), m[2], h, where))
    high = lambda t: re.search(r"EL|高|[底位]", t) and not re.search("深|差|寬|厚", t)
    for where, _, R, _ in profiles(S):
        V += [(val(v), v, h, where) for hd, c in R if high(hd) for q in c.values() for v, h in q if "." in v]
    for where, head, D in upright(S):
        for k in (k for k, t in enumerate(head) if re.search(r"EL|高程|標高|[底頂]高|水位|地面高?$", t) and high(t)):
            C = [d[k] for d in D if k in d and re.fullmatch(N, d[k][0]) and "." in d[k][0]]
            V += [(val(t), t, h, where) for t, h in C]
    done, size = set(), defaultdict(list)
    [size[len(q[1].split(".")[0])].append(q) for q in V]  # 整數幾位的分開比：水深 0.24 和標高 102.30 不是同一種
    for L in (*size.values(), *fam.values()):
        L = list({(q[2], q[0]): q for q in L}.values())
        U = sorted({q[0] for q in L})
        if len(L) < 8 or len(U) < 6:
            continue
        cut = max(2, 8 * float(np.median(np.diff(U))))
        heap = [[U[0]]]  # 差太多就斷開，看最大的一群
        for a, b in zip(U, U[1:]):
            heap.append([b]) if b - a > cut else heap[-1].append(b)
        most = max(heap, key=len)
        lo, hi = most[0], most[-1]
        far = [q for q in L if not lo <= q[0] <= hi]
        if len(far) > max(1, 0.1 * len(L)) or len(far) > 2:
            continue  # 本來就有好幾種高度，不敢說
        step = cut / 8 if cut > 2 else float(np.median(np.diff(most)))
        for v, raw, h, where in far:
            near = sorted(t for t in swaps(raw) if lo - 2 * step <= val(t) <= hi + 2 * step)
            wild = min(abs(v - lo), abs(v - hi)) > 5 * max(hi - lo, 2)  # 差得離譜的，按錯一個字也算
            if h in done or not near and not (wild and any(lo <= val(t) <= hi for t in typos(raw))):
                continue
            done.add(h)
            yield (
                f"寫 {raw}，同一種的其他 {len(L) - len(far)} 個都在 {lo:g}～{hi:g} 之間，"
                + (f"是不是 {'、'.join(near[:2])} 打反了" if near else "是不是打錯一個字")
                + f"（{where}，物件 #{h}）"
            )


def beside(S, T, count):
    """寫在線旁邊的長度（炸開的尺寸、地界每一邊的長度）：同一種字別的都等於旁邊那條線的長度，只有一個改一個字才等於。"""
    G = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        m = (
            re.fullmatch(r"(?:L\s*=\s*)?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(?:m|mm|cm|公尺|公分)?", s.strip())
            if model
            else None
        )
        if m and e.dxftype() in ("TEXT", "MTEXT") and len(re.sub(r"\D", "", m[1])) >= 2:
            c = mid(e, s.strip()) if e.dxftype() == "TEXT" else (p[0], p[1])
            r = math.radians(e.get_rotation() if e.dxftype() == "MTEXT" else e.dxf.get("rotation", 0))
            G[where, e.dxf.layer, round(size_of(e) / S.k, 3)].append((c, r, m[1].replace(",", ""), h, size_of(e)))
    G = {k: L for k, L in G.items() if 3 <= len(L) <= 3000}
    if not G:
        return
    Q = [
        (a[0], a[1], b[0], b[1])
        for _, q, shut in S.lines()
        for a, b in zip(q, [*q[1:], *([q[0]] if shut else [])])
        if a != b
    ]
    if not 3 <= len(Q) <= 200000:
        return
    A = np.array(Q, float)
    M, D = (A[:, :2] + A[:, 2:]) / 2, A[:, 2:] - A[:, :2]
    far = np.hypot(*D.T)
    U = D / far[:, None]
    for (where, *_), L in G.items():
        got = []  # 每個字旁邊、跟它平行、中點對著它的線有多長
        for c, r, raw, h, z in L:
            u = np.array([math.cos(r), math.sin(r)])
            w = M - np.array([c[0], c[1]])
            ok = (
                (np.abs(U @ u) > 0.999)
                & (np.abs(w @ np.array([-u[1], u[0]])) < 3 * z)
                & (np.abs(w @ u) < 0.2 * far + z)
            )
            if (l := sorted(set(np.round(far[ok], 6)))) and val(raw) > 0:
                got.append((raw, l[:12], h))
        C = Counter(round(math.log(v / val(raw)), 2) for raw, l, _ in got for v in l)
        if not C:
            continue
        k = math.exp(C.most_common(1)[0][0])
        fits = [v / val(raw) for raw, l, _ in got for v in l if abs(v / val(raw) / k - 1) < 0.02]
        k = float(np.median(fits))
        hit = lambda raw, l: any(abs(v - k * val(raw)) <= k * (0.51 * ulp(raw)) + 0.002 * v for v in l)
        good = [q for q in got if hit(q[0], q[1])]
        kinds, unit = len({q[0] for q in good}), abs(math.log10(k) - round(math.log10(k))) < 0.003
        sure = len(good) >= 6 and kinds >= 4  # 少的時候要更嚴：倍數剛好是單位換算（1、10、1000），而且要兩個字對調就對
        if not sure and not (unit and len(good) >= 2 and kinds >= 2) or len(good) < 0.6 * len(got):
            continue
        count.hit("線旁邊的長度", *(q[2] for q in good))
        for raw, l, h in got:
            if not hit(raw, l) and (
                T_ := [t for t in swaps(raw) if hit(t, l)] or [t for t in typos(raw) if sure and hit(t, l)]
            ):
                yield f"寫 {raw}，旁邊那條線量起來是 {T_[0]}；同一種的另外 {len(good)} 個都對得上（{where}，物件 #{h}）"


def missing(S, T, count):
    """編號連著的（B101～B120），有一個跳出去、裡面剛好缺一個，改一個字就補得上：B171 是 B117。"""
    G = defaultdict(dict)
    for where, _, h, s, _, _ in S.txt:
        if len(s) < 40:
            for m in re.finditer(r"(?<![A-Za-z0-9.\-])([A-Z]{1,6}-?)(\d{2,4})(?![A-Za-z0-9.\-])", s):
                G[m[1], len(m[2])].setdefault(m[2], (where, []))[1].append(h)
    for (pre, _), C in G.items():
        U = sorted(map(int, C))
        if len(U) < 8:
            continue
        for x in (U[0], U[-1]):
            rest = [u for u in U if u != x]
            gap = set(range(rest[0], rest[-1] + 1)) - set(rest)
            if rest[0] <= x <= rest[-1] or len(gap) > 0.25 * len(rest) or min(abs(x - rest[0]), abs(x - rest[-1])) < 3:
                continue
            raw = next(t for t in C if int(t) == x)
            fix = sorted(t for t in swaps(raw) if int(t) in gap)
            if len(fix) == 1:
                two = "寫了兩次、" if len(C[raw][1]) == 2 else ""
                yield f"編號 {pre}{raw} {two}跳出去了，其他 {len(rest)} 個在 {pre}{rest[0]}～{pre}{rest[-1]}，缺的是 {pre}{fix[0]}（{C[raw][0]}，物件 {'、'.join('#' + h for h in C[raw][1][:4])}）"


def upright(S):
    """直的表：一列表頭，下面一列一筆。[(哪一張, [欄名], [{第幾欄: (字, 物件)}])]"""
    G, out = grid(S), []
    for (where, model, y), r in G.items():
        if len(r) < 3 or any(re.fullmatch(N, t) for _, t, _ in r):
            continue
        X = [x for x, _, _ in r]
        wide = max(b - a for a, b in zip(X, X[1:]))
        below = sorted((yy for w, m, yy in G if (w, m) == (where, model) and yy < y), reverse=True)
        D, last = [], y
        for yy in below:
            o = [q for q in G[where, model, yy] if X[0] - wide <= q[0] <= X[-1] + wide]
            if D and last - yy > 2.5 * (y - last) / len(D):
                break
            cell = {}
            for q in o:
                cell[min(range(len(X)), key=lambda i: abs(X[i] - q[0]))] = (q[1], q[2])
            if sum(bool(re.match(N, t)) for t, _ in cell.values()) < 2:
                if D:
                    break
                continue
            D.append(cell)
            last = yy
        if len(D) >= 4:
            out.append((where, [t for _, t, _ in r], D))
    return out


def ledger(S, T, count):
    """表格的欄位算得攏：頂高－底高＝深、長×寬＝面積、窗面積÷淨面積＝比。別列都對、只有一列不對的，就是那一列有一格打錯。"""
    for where, head, D in upright(S):
        C = [
            {
                i: (m[1], d[k][1])
                for i, d in enumerate(D)
                if k in d and (m := re.fullmatch(rf"\+?({N})\s*(?:%|m2|m3|m|cm)?", d[k][0]))
            }
            for k in range(len(head))
        ]
        done = set()
        for (a, b, c), op in ((t, o) for t in permutations(range(len(head)), 3) if t[1] < t[2] for o in "+×"):
            I = sorted(C[a].keys() & C[b].keys() & C[c].keys())
            if len(I) < 5 or any(len({C[k][i][0] for i in I}) < 4 for k in (a, b, c)):
                continue
            ok = {}
            for i in I:
                p, q, r = (C[k][i][0] for k in (a, b, c))
                x, y, z = val(p), val(q), val(r)
                if op == "+":
                    ok[i] = abs(x - y - z) <= (ulp(p) + ulp(q) + ulp(r)) / 2 + 1e-9
                else:
                    tol = (ulp(p) + y * ulp(r) + z * ulp(q)) / 2 + 1e-9
                    ok[i] = tol < 0.08 * abs(x) + 1e-9 and abs(x - y * z) <= tol
            good = [i for i in I if ok[i]]
            if len(good) < max(4, 0.75 * len(I)) or len(I) - len(good) > 1:
                continue
            count.hit("表格欄位", *(C[k][i][1] for i in good for k in (a, b, c)))
            for i in I:
                H = [C[k][i][1] for k in (a, b, c)]
                if ok[i] or done & set(H):
                    continue
                done |= set(H)
                p, q, r = (C[k][i][0] for k in (a, b, c))
                name = next((D[i][k][0] for k in sorted(D[i]) if not re.fullmatch(N, D[i][k][0])), f"第 {i + 1} 列")
                rule = (
                    f"「{head[b]}」＋「{head[c]}」＝「{head[a]}」"
                    if op == "+"
                    else f"「{head[a]}」÷「{head[b]}」＝「{head[c]}」"
                )
                now = (
                    f"{q}＋{r} 是 {val(q) + val(r):g}，寫 {p}"
                    if op == "+"
                    else f"{p}÷{q} 是 {val(p) / val(q):.3g}，寫 {r}"
                )
                count.odd.append(
                    f"表格其他 {len(good)} 列都是{rule}，「{name[:12]}」{now}（{where}，物件 {'、'.join('#' + h for h in H)}）"
                )


def joins(S, T, count):
    """分段寫的里程要頭尾相接（0K+000～0K+120、0K+120～0K+200），也不能超出整條線；兩個數字對調就接得起來的才說。"""
    span = rf"{PEG}\s*[~～\-至到]\s*{PEG}"
    end = [
        peg(m)
        for w, model, _, s, _, e in S.txt
        if e.dxftype() in ("TEXT", "MTEXT") and (m := re.fullmatch(PEG, s.strip())) and model
    ]
    flip = lambda v: {int(t) for t in swaps(f"{v:03.0f}")} | {int(t) for t in swaps(f"{v:06.0f}".lstrip("0") or "0")}
    lane = defaultdict(list)
    for where, model, h, s, p, e in S.txt:
        for m in re.finditer(span, s):
            a, b = int(m[1]) * 1000 + float(m[2]), int(m[3]) * 1000 + float(m[4])
            size = max(size_of(e), 1e-6)
            lane[where, model, "橫", round(p[1] / size)].append((p[0], a, b, h, m[0]))
            lane[where, model, "直", round(p[0] / size)].append((-p[1], a, b, h, m[0]))
    done = set()
    for (where, *_), L in lane.items():
        L.sort()
        for (_, a0, a1, h1, t1), (_, b0, b1, h2, t2) in zip(L, L[1:]):
            if a0 < a1 and a1 != b0 and (b0 in flip(a1) or a1 in flip(b0)) and not {h1, h2} & done:
                done |= {h1, h2}
                yield f"「{t1}」和下一段「{t2}」接不起來，一個到 0K+{a1:03.0f}、一個從 0K+{b0:03.0f} 開始，有一個打反了（{where}，物件 #{h1}、#{h2}）"
        for _, a, b, h, t in L:
            if b < a and h not in done and (V := [v for v in flip(b) if v > a and (not end or v <= max(end))]):
                done.add(h)
                yield f"「{t}」終點比起點小，是不是 0K+{V[0]:03.0f} 打反了（{where}，物件 #{h}）"
    if len(end) < 5 or min(end) == max(end):
        return
    for where, _, h, s, _, e in S.txt:
        for m in re.finditer(PEG, s) if h not in done and len(s) < 160 else ():
            v = peg(m)
            if v > max(end) and (V := [w for w in flip(v) if min(end) < w <= max(end)]):
                yield f"樁號寫 {m[0]}，圖上這條線只到 0K+{max(end):03.0f}，是不是 0K+{V[0]:03.0f} 打反了（{where}，物件 #{h}）"


def strays(S, T, count):
    """圖層 0 上只有零星幾個，其他都分好圖層：多半是忘了換圖層。"""
    L = [e for e in S.msp if e.dxf.hasattr("layer") and e.dxftype() not in ("INSERT", "VIEWPORT")]
    zero = [e for e in L if e.dxf.layer == "0"]
    if zero and len(L) >= 100 and len(zero) <= max(2, 0.01 * len(L)):
        count.odd.append(
            f"圖層 0 上只有 {len(zero)} 個物件：{'、'.join('#' + e.dxf.handle for e in zero[:6])}，其他 {len(L) - len(zero)} 個都分好圖層了。是不是忘了換圖層"
        )


ALL = (
    *(pegs, within, marks, titles, lengths, frames, rooms, legs, bends, stations, twins),
    *(areas, schedule, unmarked, strays, drawn, grids, lone, strange, beside, missing, ledger, joins),
)
