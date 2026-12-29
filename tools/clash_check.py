"""新畫的排水有沒有撞到別的東西：坡面、建物、地下室、圍牆、建築線、其他管線，有沒有跑出地界。
平常跑 cad.py check 就會查；只跑這一項：python tools/clash_check.py 圖.dxf [--map 圖層對照.csv] [--new 圖層名稱的一部分,…]
底圖掛成外部參照的，會自己照掛的位置和比例讀進來；圖層是什麼看 --map，以「人確認」那一欄為準。
報「撞到」的要改圖，或在圖上寫清楚為什麼可以；「要確認」的一處一處看。只比平面，不管高低。"""

import argparse, csv, re, sys
from collections import defaultdict
from pathlib import Path
import numpy as np
import domain, xrefs
from shapely import (
    STRtree,
    contains_xy,
    get_coordinates,
    intersection,
    linestrings,
    polygonize,
    shortest_line,
    union_all,
)
from base_map import KIND, by_name, switch
from flat import flat
from handoff_check import sized


def load(path, table, mine=None):
    """回傳新設排水 [(圖層, 線段, 物件)]、要比的東西 {類別: [(名稱, 線段)]}（都換成我們這張圖的坐標），和用到的領域包。
    哪些圖層是我們畫的（mine）、什麼要避開，都寫在領域包裡。"""
    doc = sized(path)
    D = domain.of(path, doc)
    switch(D)
    HIT = [k for k, v in KIND.items() if v[0] == "要避開"]
    MINE, JOIN = mine or D.mine or "(?!)", D.joins
    m = doc.modelspace()
    B = flat(doc, m)
    other = defaultdict(list)
    path = Path(path)
    new = {l: (B.lines(l), B.owners(l)) for l in B.seg if re.search(MINE, domain.same(l), re.I)}
    for l in B.seg:
        k = by_name(l)
        if l not in new and (k == "地界" or k in HIT):
            other[k].append((l, B.lines(l)))
    refs = {b.name: xrefs.find(path, b) for b in xrefs.blocks(doc)}
    miss = [n for n, f in refs.items() if f is None]
    for e in m.query("INSERT"):
        if e.dxf.name not in refs:
            continue
        f = refs[e.dxf.name]
        if f is None:
            continue
        d = xrefs.open_ref(f)
        C = flat(d, d.modelspace())
        M = e.matrix44()
        for l in C.seg:
            k = table.get(l) or by_name(l)
            if k == "地界" or k in HIT or k in JOIN:
                S = C.lines(l)
                P = np.array([(v.x, v.y) for v in M.transform_vertices([(x, y, 0) for x, y in S.reshape(-1, 2)])])
                other[k].append((f"{f.stem}:{l}", P.reshape(-1, 4)))
    return new, other, D, miss


def spots(P, gap=2.0):
    """靠在一起的點算同一處。"""
    out = []
    for p in P:
        q = next((g for g in out if any(np.hypot(*(p - x)) < gap for x in g)), None)
        q.append(p) if q else out.append([p])
    return [tuple(np.mean(g, 0).round(1).tolist()) for g in out]


def check(path, table=None, mine=None):
    """回傳：撞到的、要確認的、最近的、地界、新設的排水、比了什麼、讀不到的底圖（沒有比，不能當成沒撞到）。"""
    new, other, D, miss = load(path, table or {}, mine)
    bad, ask, near = [], [], []
    G = lambda S: linestrings(S.reshape(-1, 2, 2))
    rings = (
        [g for g in polygonize([union_all(G(np.vstack([s for _, s in other["地界"]])))]).geoms]
        if other.get("地界")
        else []
    )
    site = max(rings, key=lambda g: g.area, default=None)
    if site is not None:
        x0, y0, x1, y1 = site.bounds
        pad = 0.1 * max(x1 - x0, y1 - y0)
        box = lambda S: (
            (S[:, [0, 2]].max(1) > x0 - pad)
            & (S[:, [0, 2]].min(1) < x1 + pad)
            & (S[:, [1, 3]].max(1) > y0 - pad)
            & (S[:, [1, 3]].min(1) < y1 + pad)
        )  # 剖面、詳圖畫在別的地方，不要拿來比
    else:
        box = lambda S: np.ones(len(S), bool)
    N = {l: (S[k], [h for h, q in zip(o, k) if q]) for l, (S, o) in new.items() if (k := box(S)).any()}
    at = lambda P: "、".join(f"({x:g}, {y:g})" for x, y in P[:6]) + ("…" if len(P) > 6 else "")
    for l, (S, own) in N.items():
        g = G(S)
        mid = (S[:, :2] + S[:, 2:]) / 2
        for k, L in other.items():
            for name, T in L:
                T = T[box(T)]
                if not len(T):
                    continue
                t = G(T)
                i, j = STRtree(t).query(g, predicate="intersects")
                P = spots(get_coordinates(intersection(g[i], t[j]))) if len(i) else []
                W = [f"#{h}" for h in dict.fromkeys(own[q] for q in i if own[q])]
                who = "、".join(W[:8]) + (f" 等 {len(W)} 個" if len(W) > 8 else "")
                if k == "地界":
                    if P:
                        (bad if len(P) > 1 else ask).append(
                            f"{l} 跨過地界 {len(P)} 處：{at(P)}。只有放流口可以"
                            + (f"（物件 {who}）" if len(P) > 1 else "")
                        )
                elif k in D.joins:
                    ask += [f"{l} 碰到既有的 {name} {len(P)} 處：{at(P)}。確認是要接進去，不是交叉"] if P else []
                elif P:
                    bad.append(f"{l} 跨過 {name}（{k}）{len(P)} 處：{at(P)}，物件 {who}")
                else:
                    s = shortest_line(union_all(g), union_all(t))
                    near.append(
                        (
                            s.length,
                            f"{l} 離 {name}（{k}）{s.length:.2f}，在 ({s.coords[0][0]:.1f}, {s.coords[0][1]:.1f})",
                        )
                    )
                if k in D.inside and not P:
                    A = [r for r in polygonize([union_all(t)]).geoms if r.area > 2]
                    n = sum(bool(contains_xy(r, *mid.T).any()) for r in A)
                    if n:
                        bad.append(f"{l} 有一部分在 {name}（{k}）圍起來的範圍裡面")
        if site is not None:
            out = ~contains_xy(site, *mid.T)
            if out.all():
                bad.append(f"{l} 整個在地界外面")
    bad, ask = list(dict.fromkeys(bad)), list(dict.fromkeys(ask))  # 建築圖、測量圖都有地界線，同一句不用講三次
    return bad, ask, sorted(near), site, N, {k: [n for n, _ in v] for k, v in other.items()}, miss


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("dxf")
    a.add_argument("--map")
    a.add_argument("--new")
    a = a.parse_args()
    T = {}
    mine = "|".join(re.escape(x) for x in a.new.split(",")) if a.new else None
    if a.map:
        for r in csv.DictReader(open(a.map, encoding="utf-8-sig")):
            T[r["原圖層"]] = r["人確認"].strip() or r["看起來是"]
        if not any(r["人確認"].strip() for r in csv.DictReader(open(a.map, encoding="utf-8-sig"))):
            print("注意：圖層對照表還沒有人確認過，下面是照程式猜的比")
    bad, ask, near, site, N, other, miss = check(a.dxf, T, mine)
    print(f"新設排水的圖層：{'、'.join(N) or '沒找到，用 --new 指定'}")
    print(
        "比了："
        + (
            "；".join(f"{k}（{'、'.join(v[:4])}）" for k, v in other.items())
            or "沒有可以比的東西，圖上沒有地界、坡面或建物的圖層"
        )
    )
    print(f"地界圍起來 {site.area:,.0f} 平方單位" if site is not None else "沒有圍起來的地界，跑出去看不出來")
    if miss:
        print(f"沒有比：底圖 {'、'.join(miss)} 不在圖旁邊，有沒有撞到它們不知道")
    for t, L in (("撞到", bad), ("要確認", ask), ("最近", [n for _, n in near[:5]])):
        [print(f"{t}：{x}") for x in L]
    sys.exit(bool(bad or miss))
