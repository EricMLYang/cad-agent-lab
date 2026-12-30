"""建築師改版了：比兩版底圖，哪裡的線和字不一樣，離我們畫的東西多遠。只看位置和內容，不靠物件編號，重新匯出的檔也能比。
用法：python cad.py rebase 舊.dwg 新.dwg [輸出資料夾] [--ours 圖.dxf] [--map 圖層對照.csv]
產生 改版說明.md 和 改版比較.png（紅：不見的，藍：新的，灰：沒變，綠：我們的）。--ours 的圖要掛著這份底圖，舊版新版都可以。
不到 1 公分的線不列。比不出來的：圖片、外部參照裡面的東西，還有「線沒動、意思變了」的事，要問建築師。"""

import argparse, csv, io, math, re, sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np, shapely
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree
from shapely import STRtree, linestrings
import domain, xrefs
from base_map import UNIT, font, guess, paint, sheets, switch, units
from ezdxf_fix import small
from flat import flat
from handoff_check import read
from records import wording

MIND = (
    "地界",
    "建築線",
    "圍牆、擋土牆",
    "地下室、開挖範圍",
    "排水",
    "其他管線、人孔",
    "河川、水體",
    "等高線、高程",
    "坡頂、坡面",
    "道路、車道",
    "建物、牆、柱",
)  # 改了會影響排水的
G = lambda S: linestrings(S.reshape(-1, 2, 2))
size = lambda S: np.hypot(S[:, 2] - S[:, 0], S[:, 3] - S[:, 1])


def load(f):
    d = xrefs.open_ref(Path(f))
    B = flat(d, d.modelspace())
    L = [l for l in B.seg if len(B.lines(l))]
    S = np.concatenate([B.lines(l) for l in L]) if L else np.zeros((0, 4))
    N = np.repeat(np.array(L, object), [len(B.lines(l)) for l in L])
    ok = size(S) > 0
    return (
        S[ok],
        N[ok],
        [(l, x, y, h, t.strip()) for l, x, y, h, t, _ in B.txt if t.strip()],
        units(d, B, S)[0] if len(S) else 0,
        {x.dxf.name for x in d.layers},
    )


def moved(a, b, tol):
    """整張圖有沒有被搬動：只出現一次的字（不夠就用長度只有一條的線），兩版位置差多少，六成以上一樣才算。"""
    once = lambda R: {k: p for k, p in R if n[k] == 1}
    for A, B in (
        ([(t[4], t[1:3]) for t in a[2]], [(t[4], t[1:3]) for t in b[2]]),
        *(
            (
                (
                    lambda S: [
                        (
                            (round(n / tol), round(math.degrees(math.atan2(s[3] - s[1], s[2] - s[0])) % 180, 1)),
                            ((s[0] + s[2]) / 2, (s[1] + s[3]) / 2),
                        )
                        for s, n in zip(S.tolist(), size(S))
                        if n > 50 * tol
                    ][:200000]
                )(q[0])
                for q in (a, b)
            ),
        ),
    ):
        n = Counter(k for k, _ in A)
        A = once(A)
        n = Counter(k for k, _ in B)
        B = once(B)
        D = np.array([np.subtract(B[k], A[k]) for k in A.keys() & B.keys()])
        if len(D) >= 5:
            m = np.median(D, 0)
            return m if (np.hypot(*(D - m).T) < 3 * tol).mean() > 0.6 and np.hypot(*m) > tol else np.zeros(2)
    return np.zeros(2)


def rest(A, N, B, NB, tol):
    """A 的線裡，B 同一個圖層沒有蓋到的部分。同一條線被拆成幾段、幾段併成一條，都不算改。"""
    if not len(A) or not len(B):
        return A, N
    g, t = G(A), G(B)
    i, j = STRtree(t).query(g, predicate="dwithin", distance=tol)
    u, w = (A[:, 2:] - A[:, :2]) / size(A)[:, None], (B[:, 2:] - B[:, :2]) / size(B)[:, None]
    k = np.abs(u[i, 0] * w[j, 1] - u[i, 1] * w[j, 0]) < 0.02
    k &= N[i] == NB[j]
    near = defaultdict(list)
    out, who = [], []
    for a, b in zip(i[k], j[k]):
        near[a].append(b)
    for a in range(len(A)):
        for p in shapely.get_parts(
            g[a].difference(shapely.union_all(t[near[a]]).buffer(tol, cap_style="flat")) if a in near else g[a]
        ):
            if p.length > 5 * tol:
                c = shapely.get_coordinates(p)
                out.append([*c[0], *c[-1]])
                who.append(N[a])
    return np.array(out, float).reshape(-1, 4), np.array(who, object)


def way(v, k):
    """位移寫成話。圖上的方向，不是方位，因為底圖可能是轉過的。"""
    x, y = v[0] * k, v[1] * k
    return "、".join(
        f"往{n} {abs(q):.2f} m"
        for q, n in ((x, "右" if x > 0 else "左"), (y, "上" if y > 0 else "下"))
        if abs(q) >= 0.005
    )


def how(old, new, k, tol):
    """不見的線和新的線是什麼關係：整個移動、平行移動，還是只有增減。"""
    a, b = size(old).sum(), size(new).sum()
    if not len(old) or not len(new):
        return f"{'新的' if len(new) else '不見了'}，線長共 {(a or b) * k:.1f} m"
    m = lambda S: (S.reshape(-1, 2, 2).mean(1) * size(S)[:, None]).sum(0) / size(S).sum()
    v = m(new) - m(old)
    if (
        abs(a - b) < 0.005 * a
        and np.hypot(*v) > tol
        and (cKDTree(new.reshape(-1, 2)).query((old + np.tile(v, 2)).reshape(-1, 2))[0] < 3 * tol).mean() > 0.9
    ):
        return f"整個{way(v, k)}"
    off = Counter()
    for s, n in zip(old, size(old)):
        d = (s[2:] - s[:2]) / n
        e = new[:, 2:] - new[:, :2]
        par = np.abs(d[0] * e[:, 1] - d[1] * e[:, 0]) < 0.02 * size(new)
        w = new[:, :2] - s[:2]
        t0, t1 = w @ d, (new[:, 2:] - s[:2]) @ d
        over = np.minimum(np.maximum(t0, t1), n) - np.maximum(np.minimum(t0, t1), 0)
        q = np.flatnonzero(par & (over > 0.5 * n))
        for p in {tuple(x) for x in ((w[q] - (w[q] @ d)[:, None] * d) * k).round(2) + 0.0}:
            off[p] += n
    if (
        off
        and (z := min(off.items(), key=lambda o: (-round(o[1] / a, 2), math.hypot(*o[0]))))[1] > 0.4 * a
        and any(z[0])
    ):
        return f"有一段平行{way(np.array(z[0]) / k, k)}"
    return f"線長從 {a * k:.1f} m 變 {b * k:.1f} m"


def words(a, b, tol, k):
    """[(原本, 現在, x, y, 圖層)]。同一個位置的字不同算改字，一樣的字換了位置算移動。"""

    def left(A, B):
        at = defaultdict(list)
        [at[t[4]].append(t[1:3]) for t in B]
        return [t for t in A if not any(math.dist(t[1:3], p) < 5 * tol for p in at[t[4]])]

    A, B, out = left(a, b), left(b, a), []
    for t in A:
        near = sorted((math.dist(t[1:3], u[1:3]), i) for i, u in enumerate(B))
        q = next((i for d, i in near if B[i][4] == t[4] and d < 20 / k), None)
        q = (
            next((i for d, i in near if d < max(2 * t[3], 0.3 / k) and B[i][0] == t[0]), None)
            if q is None or near[0][0] < 5 * tol
            else q
        )
        if q is None:
            out.append((t[4], "", *t[1:3], t[0]))
            continue
        u = B.pop(q)
        out.append(
            (t[4], u[4] if u[4] != t[4] else f"（字一樣，{way(np.subtract(u[1:3], t[1:3]), k)}）", *u[1:3], u[0])
        )
    return out + [("", t[4], *t[1:3], t[0]) for t in B]


def ours(path, stems):
    """我們畫的排水，換成底圖的坐標。"""
    d = read(path)
    mine = domain.of(path, d).mine or "(?!)"
    B = flat(d, d.modelspace())
    refs = {b.name: Path(xrefs.path_of(b)).stem for b in xrefs.blocks(d)}
    I = [e for e in d.modelspace().query("INSERT") if e.dxf.name in refs]
    hit = [e for e in I if refs[e.dxf.name] in stems] or (I if len(I) == 1 else [])
    if not hit:
        sys.exit(f"{Path(path).name} 沒有掛這份底圖，掛的是：{'、'.join(refs.values()) or '沒有外部參照'}")
    out = []
    for e in hit:
        M = e.matrix44()
        M.inverse()
        out.append(
            {
                l: np.array(
                    [(v.x, v.y) for v in M.transform_vertices([(x, y, 0) for x, y in B.lines(l).reshape(-1, 2)])]
                ).reshape(-1, 4)
                for l in B.seg
                if re.search(mine, l, re.I) and len(B.lines(l))
            }
        )
    return out


def around(text, w, n=22):
    """長的說明只給講到它的那一段，不然只看得到第一條。"""
    t = " ".join(text.split())
    i = max(t.find(w), 0)
    a = max(0, i - 8) if len(t) > n else 0
    return ("…" if a else "") + t[a : a + n] + ("…" if a + n < len(t) else "")


def cited(path, T):
    """底圖上改掉、搬走的字，我們的圖也在講的：一樓高程改了，剖面上的 1FL 要跟著看。{第幾個字: [「字」]}"""
    from after import tokens, worth
    from read import UNIT as SIZE, Reader

    R, out = Reader(path, quiet=True), {}
    known = [w for g in R.D.groups for w in g if re.search(r"[\u4e00-\u9fff]{2,}", w)]
    for i, (a, b, *_) in enumerate(T):
        still = b.startswith("（字一樣")
        same = a if still or not b else " ".join(w for w in re.findall(r"[^\s=:：]+", a) if w in b)
        x, y = tokens(a), {} if still else tokens(b)
        now = {worth(t) for t in y.values()}
        L = {}
        names = [w for w in known if w in a] or re.findall(r"(?<![A-Za-z0-9])\d?[A-Z]{2,}\d*(?![A-Za-z0-9])", same)
        for w in dict.fromkeys(names):
            L |= {r["id"]: (r, w) for r in R.find(w, limit=400)["hits"] if r["ref"] is None and r["text"]}
        for t in x.values() if not still else ():
            if isinstance(t, tuple) and worth(t) not in now and t[1] in SIZE:
                L |= {r["id"]: (r, f"{t[0]:g}") for r in R.equal(*t[:2]) if r["ref"] is None and r["text"]}
        if L:
            out[i] = [f"{R.tag(r)}「{around(r['text'], w)}」" for r, w in L.values()]
    return out


def compare(old, new, mine=None, table=None):
    switch(domain.load(near=new))
    a, b = load(old), load(new)
    table = table or {}
    k = UNIT.get(b[3], ("", 1))[1]
    tol = 0.002 / k
    r = {"unit": UNIT.get(b[3], ("不知道", 1))[0], "k": k, "shift": moved(a, b, tol)}
    T0 = [(l, x + r["shift"][0], y + r["shift"][1], h, t) for l, x, y, h, t in a[2]]
    S0, S1 = a[0] + np.tile(r["shift"], 2), b[0]
    if a[3] != b[3]:
        r["odd"] = f"兩版的單位看起來不同：{UNIT.get(a[3], ('不知道',))[0]}、{UNIT.get(b[3], ('不知道',))[0]}"
        return r

    def key(S):
        K = np.round(S / tol).astype(np.int64)
        f = (K[:, 0] > K[:, 2]) | ((K[:, 0] == K[:, 2]) & (K[:, 1] > K[:, 3]))
        K[f] = K[f][:, [2, 3, 0, 1]]
        return K

    ids = lambda *K: np.split(np.unique(np.vstack(K), axis=0, return_inverse=True)[1].ravel(), [len(K[0])])
    K0, K1 = key(S0), key(S1)
    _, n = np.unique(np.r_[a[1], b[1]].astype(str), return_inverse=True)
    i0, i1 = ids(np.c_[K0, n[: len(S0)]], np.c_[K1, n[len(S0) :]])
    g, c = ~np.isin(i0, i1), ~np.isin(i1, i0)
    r["same"] = int((~g).sum())
    if g.any() and c.any():
        p, q = np.flatnonzero(g), np.flatnonzero(c)
        j0, j1 = ids(K0[p], K1[q])
        to = dict(zip(j1.tolist(), b[1][q]))
        swap = Counter((x, to[o]) for o, x in zip(j0.tolist(), a[1][p]) if o in to)
        g[p[np.isin(j0, j1)]] = False
        c[q[np.isin(j1, j0)]] = False  # 線一樣，只是換了圖層
    else:
        swap = Counter()
    if g.sum() + c.sum() > 0.7 * (len(S0) + len(S1)):
        r["odd"] = "大部分的線都對不起來。可能轉過角度、改過比例，或不是同一張圖"
        return r
    gone, gn = rest(S0[g], a[1][g], S1, b[1], tol)
    come, cn = rest(S1[c], b[1][c], S0, a[1], tol)
    r.update(
        gone=gone,
        come=come,
        grey=S1[~c],
        layers=(sorted(b[4] - a[4]), sorted(a[4] - b[4])),
        renamed=[(x, y, n) for (x, y), n in swap.most_common() if n >= 3],
        text=words(T0, b[2], tol, k),
    )
    r["mine"] = mine = mine or []
    A = np.vstack([gone, come])
    N = np.r_[gn, cn]
    isold = np.r_[np.ones(len(gone), bool), np.zeros(len(come), bool)]
    r["spots"] = []
    if not len(A):
        return r
    on = defaultdict(list)
    [on[t[0]].append(t[4]) for t in T0 + b[2]]
    kind = lambda l: table.get(l) or guess(l, on[l], Counter())[0]
    parts = [(lo, hi, (t or [""])[0]) for _, lo, hi, t, _ in sheets(S1, b[2])[0]]
    room = lambda c: next((i for i, (lo, hi, _) in enumerate(parts) if (c >= lo).all() and (c <= hi).all()), None)
    home = [
        Counter(room(c) for c in np.vstack(list(m.values())).reshape(-1, 2, 2).mean(1)).most_common(1)[0][0]
        for m in mine
        if m
    ]
    P = shapely.get_parts(shapely.union_all(shapely.buffer(G(A), 0.3 / k, quad_segs=2)))
    at, of = STRtree(P).query(G(A), predicate="intersects")
    part = np.zeros(len(A), int)
    part[at] = of
    L = [(l, shapely.multilinestrings(G(S))) for m in mine for l, S in m.items()]
    for p in range(len(P)):
        q = part == p
        if not q.any():
            continue
        S = A[q]
        w = Counter()
        [w.update({l: n}) for l, n in zip(N[q], size(S))]
        lay = [l for l, _ in w.most_common()]
        kinds = list(dict.fromkeys(map(kind, lay)))
        X = S.reshape(-1, 2)
        lo, hi = X.min(0), X.max(0)
        shape = shapely.multilinestrings(G(S))
        here = room((lo + hi) / 2)
        near = (
            None
            if not L
            else f"在另一塊圖（{parts[here][2] or here + 1}），要疊過來才量得到"
            if here is not None and home and here not in home
            else min((shape.distance(g) * k, l) for l, g in L)
        )
        r["spots"].append(
            dict(
                old=S[isold[q]],
                new=S[~isold[q]],
                lo=lo,
                hi=hi,
                layers=lay,
                kinds=kinds,
                how=how(S[isold[q]], S[~isold[q]], k, tol),
                near=near,
                mind=any(x in MIND for x in kinds),
            )
        )
    for x in [s for s in r["spots"] if not len(s["new"])]:  # 整個搬走的：一處不見、一處新的，連成一筆
        y = next(
            (
                y
                for y in r["spots"]
                if not len(y["old"])
                and y["layers"][:1] == x["layers"][:1]
                and how(x["old"], y["new"], k, tol).startswith("整個")
            ),
            None,
        )
        if y:
            y.update(
                how=how(x["old"], y["new"], k, tol),
                old=x["old"],
                lo=np.minimum(x["lo"], y["lo"]),
                hi=np.maximum(x["hi"], y["hi"]),
            )
            r["spots"] = [s for s in r["spots"] if s is not x]
    r["spots"].sort(
        key=lambda s: (
            not s["mind"],
            s["near"][0] if isinstance(s["near"], tuple) else 0,
            -np.hypot(*(s["hi"] - s["lo"])),
        )
    )
    return r


def picture(r, f, most=6):
    """上面一張全圖，下面把最要緊的幾處放大。"""
    X = np.vstack([r["grey"], r["gone"], r["come"]]).reshape(-1, 2)
    lo, hi = np.percentile(X, 0.2, 0), np.percentile(X, 99.8, 0)
    W = 1500
    H = int(np.clip(W * (hi - lo)[1] / max((hi - lo)[0], 1e-9), 260, 900))
    show = r["spots"][:most]
    w, h = W // 3, 330
    im = Image.new("RGB", (W, H + math.ceil(len(show) / 3) * h), "white")
    d = ImageDraw.Draw(im)
    green = np.vstack([S for m in r["mine"] for S in m.values()]) if any(r["mine"]) else np.zeros((0, 4))
    layersof = (
        (r["grey"], (205, 205, 205)),
        (green, (0, 150, 70)),
        (r["gone"], (220, 0, 0)),
        (r["come"], (0, 70, 230)),
    )
    [paint(im, S, (lo, hi), (0, 0), (W, H), c) for S, c in layersof]
    z = min(W / (hi - lo)[0], H / (hi - lo)[1]) * 0.94
    o = (np.array((W, H)) - (hi - lo) * z) / 2
    for i, s in enumerate(r["spots"][:40], 1):
        p = ((s["lo"] + s["hi"]) / 2 - lo) * z + o
        d.text((p[0] + 4, H - p[1] - 26), str(i), fill=(200, 0, 0), font=font(24))
    for i, s in enumerate(show):
        c = (s["lo"] + s["hi"]) / 2
        e = max(np.max(s["hi"] - s["lo"]) * 0.75, 2 / r["k"]) * np.array((w / h, 1))
        at = (i % 3 * w, H + i // 3 * h)
        [paint(im, S, (c - e, c + e), at, (w, h), q) for S, q in layersof]
        d.rectangle((*at, at[0] + w - 1, at[1] + h - 1), outline=(120, 120, 120))
        d.text((at[0] + 6, at[1] + 4), f"{i + 1}　{s['layers'][0][:14]}", fill=(0, 0, 0), font=font(18))
    small(im).save(f, optimize=True)


def report(r, old, new, table):
    k = r["k"]
    M = ["# 底圖改了什麼", "", f"- 舊：{Path(old).name}　新：{Path(new).name}　單位：{r['unit']}"]
    if "odd" in r:
        return "\n".join(M + [f"- **{r['odd']}**。先問清楚，再決定怎麼比"]) + "\n"
    if np.hypot(*r["shift"]) > 0:
        M.append(f"- **整張圖被搬動了，{way(r['shift'], k)}**。掛底圖的位置要跟著改，下面是搬回來以後比的")
    M += [f"- 圖層{t}：{'、'.join(L[:12])}" for t, L in zip(("多了", "不見了"), r["layers"]) if L] + [
        f"- 圖層換了：{x} → {y}（{n} 條線，位置沒變）" for x, y, n in r["renamed"][:12]
    ]
    bad = [s for s in r["spots"] if s["mind"]]
    other = [s for s in r["spots"] if not s["mind"]]
    num = [t for t in r["text"] if re.search(r"\d", t[0] + ("" if t[1].startswith("（字一樣") else t[1]))]
    if not r["spots"] and not r["text"]:
        return "\n".join(M + ["- **線和字都一樣，沒有改**"]) + "\n"
    M += [
        f"- 線：{r['same']} 條一樣；改了 {len(r['spots'])} 處，會影響排水的 {len(bad)} 處",
        f"- 字：改了 {len(r['text'])} 個，有數字的 {len(num)} 個"
        + (f"；**我們的圖也在講的 {len(r['cited'])} 個，要跟著看**" if r.get("cited") else ""),
        "- 都是程式比的，圖層是什麼" + ("照對照表" if table else "用猜的，沒有人確認過"),
    ]
    row = lambda i, s: (
        f"| {i} | ({(s['lo'] + s['hi'])[0] / 2:.6g}, {(s['lo'] + s['hi'])[1] / 2:.6g}) | {(s['hi'] - s['lo'])[0] * k:.1f}×{(s['hi'] - s['lo'])[1] * k:.1f} | {'、'.join(s['kinds'][:3])}（{'、'.join(s['layers'][:3])}） | {s['how']} | {'—' if not s['near'] else '**' + s['near'] + '**' if isinstance(s['near'], str) else '碰到 ' + s['near'][1] if s['near'][0] < 0.001 else f'{s["near"][0]:.2f} m，{s["near"][1]}'} |"
    )
    for t, L, i0 in (("會影響排水的", bad, 1), ("其他", other, len(bad) + 1)):
        if L:
            M += [
                "",
                f"## {t}",
                "",
                "| # | 位置（底圖坐標） | 範圍 m | 是什麼（圖層） | 怎麼改 | 離我們畫的 |",
                "|---|---|---|---|---|---|",
                *[row(i, s) for i, s in enumerate(L[:40], i0)],
                *(["", f"還有 {len(L) - 40} 處沒列，看圖"] if len(L) > 40 else []),
            ]
    if r["text"]:
        ours_ = {r["text"][i]: L for i, L in r.get("cited", {}).items()}
        rows = num + [t for t in r["text"] if t not in num]
        rows.sort(key=lambda t: (t not in ours_, t not in num))
        M += [
            "",
            "## 字",
            "",
            "| 原本 | 現在 | 位置 | 圖層 |" + (" 我們的圖也在講 |" if "cited" in r else ""),
            "|---|---|---|---|" + ("---|" if "cited" in r else ""),
            *[
                f"| {t[0].replace(chr(10), ' ')[:40] or '（沒有）'} | {t[1].replace(chr(10), ' ')[:40] or '（刪掉了）'} | ({t[2]:.6g}, {t[3]:.6g}) | {t[4]} |"
                + (
                    f" {'、'.join(L[:6]) + (f'…共 {len(L)} 處' if len(L) > 6 else '') if (L := ours_.get(t)) else '—'} |"
                    if "cited" in r
                    else ""
                )
                for t in rows[:60]
            ],
        ]
    return (
        "\n".join(
            M
            + [
                "",
                "## 接下來",
                "",
                "1. 看 `改版比較.png`，有疑問的先問建築師是不是故意改的。",
                "2. 用新版重跑 `python cad.py clean`，換掉掛著的 DWG，再跑 `python cad.py check`；多出來的「撞到」就是這次改版造成的。",
                "3. 我們的圖照口說微調的規則改：尺寸、坐標表、高程、水理和說明一起改，改完列出改了什麼。",
            ]
        )
        + "\n"
    )


def cli(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py rebase", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("old", metavar="舊版", help="原本的底圖，DXF 或 DWG")
    a.add_argument("new", metavar="新版", help="改版後的底圖")
    a.add_argument("out", nargs="?", metavar="輸出資料夾", help="不寫就放在案子的資料夾，叫「改版」")
    a.add_argument("--ours", metavar="圖.dxf", help="我們的圖，算改的地方離它多遠")
    a.add_argument("--map", metavar="圖層對照.csv", help="base 產生、人確認過的那一份")
    a = a.parse_args(argv)
    T = {}
    if a.map:
        T = {r["原圖層"]: r["人確認"].strip() or r["看起來是"] for r in csv.DictReader(io.StringIO(wording(a.map)))}
    r = compare(a.old, a.new, ours(a.ours, {Path(a.old).stem, Path(a.new).stem}) if a.ours else None, T)
    if a.ours and r.get("text"):
        r["cited"] = cited(a.ours, r["text"])
    out = Path(a.out or domain.home(a.ours or a.new) / "改版")
    out.mkdir(parents=True, exist_ok=True)
    text = report(r, a.old, a.new, T)
    (out / "改版說明.md").write_text(text, encoding="utf-8")
    r.get("spots") and picture(r, out / "改版比較.png")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(cli())
