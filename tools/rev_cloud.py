"""把改過的地方在每張圖上圈起來（修訂雲形），旁邊放版次三角，圖簽的版次跟著改，並列出每一圈改了什麼。
用法：python cad.py cloud 前.dxf 後.dxf 版次 [--out 圈好.dxf]      「前」也可以寫 v3；沒寫 --out 就寫進「後.dxf」
先用 cad.py prove 確認沒動到別的，再圈。只有動到的那幾張會改版次；上一版的雲形會拿掉，三角留著。
圈不了的會說：圖層和字型的設定、用了很多次的圖塊、改了大半張的圖。圖層叫 G-REVC，套事務所範本的要換成他們的名字。"""

import argparse, difflib, itertools, math, re, sys, tempfile
from collections import Counter
from pathlib import Path
import numpy as np, shapely
from ezdxf import bbox, path, revcloud
from ezdxf.enums import TextEntityAlignment as TA
from shapely import STRtree, Polygon, box, get_parts, linestrings, union_all
from shapely.geometry.polygon import orient
import pages
from dxf_diff import load, tables
from handoff_check import facing, laid, layer_of, pieces, segments, vports, words

LAY, TRI, TEXT = "G-REVC", "REV-TRI", ("TEXT", "MTEXT", "ATTRIB")
ZH = {
    "LINE": "線",
    "LWPOLYLINE": "線",
    "POLYLINE": "線",
    "HATCH": "填充",
    "INSERT": "圖塊",
    "CIRCLE": "圓",
    "ARC": "弧",
    "MULTILEADER": "引線",
    "LEADER": "引線",
    "DIMENSION": "尺寸",
}
REV = lambda tag: re.search(r"版次|版本|^REV", tag, re.I)


def frame(b):
    x, y, w, h, r = b
    c, s = math.cos(r), math.sin(r)
    return Polygon([(x + a * c - b * s, y + a * s + b * c) for a, b in ((-w, -h), (w, -h), (w, h), (-w, h))])


def shapes(e, tol, only=None):
    """一個物件佔到的地方：[(圖層, 形狀, 字)]。字是轉過的方框，線和填充的邊是線。only 是只看圖簽裡哪幾格。"""
    out = []
    for l, _, p in pieces([e]):
        if only is not None and (p.dxftype() != "ATTRIB" or p.dxf.tag not in only):
            continue
        if p.dxftype() in TEXT:
            t, _, _, b = words(p)
            out += [(l, frame(b), t)] if t else []
            continue
        g = (
            [
                (a.x, a.y, b.x, b.y)
                for q in path.from_hatch(p)
                for v in [list(q.flattening(tol))]
                for a, b in zip(v, v[1:])
            ]
            if p.dxftype() == "HATCH"
            else segments(p, tol)
        )
        if g:
            out.append((l, shapely.multilinestrings(linestrings(np.array(g).reshape(-1, 2, 2))), ""))
    if not out and only is None and (b := bbox.extents([e], fast=True)).has_data:
        out = [(layer_of(e), box(b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y), "")]
    return out


def paras(e):
    """一大段說明拆成一條一條：[(內容, 外框)]。斷行用估的；標題的字比較大，行高跟著變。"""
    p, r = e.dxf.insert, math.radians(e.get_rotation())
    c, s = math.cos(r), math.sin(r)
    out = []
    for _, L in itertools.groupby(laid(e), key=lambda q: q[5]):
        L = [q for q in L if q[0].strip()]
        if L:
            x0, x1 = min(q[3] - q[2] / 2 for q in L), max(q[3] + q[2] / 2 for q in L)
            y0, y1 = L[-1][4] - L[-1][1] / 2, L[0][4] + L[0][1] / 2
            u, v = (x0 + x1) / 2, (y0 + y1) / 2
            t = "".join(q[0] + (" " if q[0][-1] < "\u2e80" else "") for q in L).strip()  # 折行折掉的空格補回來
            out.append((t, frame((p.x + u * c - v * s, p.y + u * s + v * c, (x1 - x0) / 2, (y1 - y0) / 2, r))))
    return out


def part(a, b):
    """兩段字從哪裡開始不一樣，前後各留幾個字。"""
    k = next((i for i, (p, q) in enumerate(zip(a, b)) if p != q), min(len(a), len(b)))
    k = max(0, k - 8) if max(len(a), len(b)) > 28 else 0
    return tuple(
        "「" + ("…" if k else "") + t[k : k + 26].replace("\n", " ") + ("…" if len(t) > k + 26 else "") + "」"
        for t in (a, b)
    )


def changed(o, n, tol):
    """改過的物件只圈真的變了的地方：線是不一樣的那一段，說明是改過的那幾條，其他的字是改了或移動了的。回傳（形狀, 字怎麼改）"""
    if (
        o.dxftype() == n.dxftype() == "MTEXT"
        and (o.dxf.insert - n.dxf.insert).magnitude < tol
        and len(P := paras(n)) > 1
    ):
        Q = paras(o)
        hit = []
        say = []
        for t, i0, i1, j0, j1 in difflib.SequenceMatcher(
            None, [t for t, _ in Q], [t for t, _ in P], autojunk=False
        ).get_opcodes():
            if t == "equal":
                continue
            hit += [(layer_of(n), g, "條") for _, g in P[j0:j1]] or [(layer_of(n), P[min(j0, len(P) - 1)][1], "條")]
            X, Y = [t for t, _ in Q[i0:i1]], [t for t, _ in P[j0:j1]]
            say += (
                [" → ".join(part(x, y)) for x, y in zip(X, Y)]
                + [f"「{x[:26]}」（刪掉）" for x in X[len(Y) :]]
                + [f"「{y[:26]}」（新增）" for y in Y[len(X) :]]
            )
        if hit:
            return hit, "說明 " + "、".join(say)  # 標成「條」的，雲形貼著它畫
    A, B = shapes(o, tol), shapes(n, tol)
    near = lambda g, S, t: any(t == u and g.hausdorff_distance(q) < tol for _, q, u in S if q.geom_type == "Polygon")
    L = lambda S: union_all([g for _, g, t in S if g.geom_type != "Polygon"])
    out = [(l, g, t) for l, g, t in B if g.geom_type == "Polygon" and not near(g, A, t)]
    out += [
        (l, g, t)
        for l, g, t in A
        if g.geom_type == "Polygon" and not near(g, B, t) and all(g.distance(q) > 0 for _, q, _ in out)
    ]
    la, lb = L(A), L(B)
    out += [
        (layer_of(n), g, "") for g in (lb.difference(la.buffer(tol)), la.difference(lb.buffer(tol))) if not g.is_empty
    ]
    return out or B, ""


def windows(lay):
    """每個視窗：模型換成圖紙的算法、看得到的範圍、凍結的圖層。"""
    for v, s, _ in vports(lay):
        f, _, w = facing(v)
        c = v.dxf.center
        m = ((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)
        yield (
            (
                lambda P, f=f, c=c, m=m, s=s: (lambda q: np.c_[c.x + (q[0] - m[0]) * s, c.y + (q[1] - m[1]) * s])(
                    f(P[:, 0], P[:, 1])
                )
            ),
            box(c.x - v.dxf.width / 2, c.y - v.dxf.height / 2, c.x + v.dxf.width / 2, c.y + v.dxf.height / 2),
            set(v.frozen_layers),
        )


def place(e):
    return [
        e.dxf.get(k) for k in ("name", "insert", "xscale", "yscale", "rotation", "layer")
    ]  # 圖塊本身，不含欄位裡的字


def brief(old, new):
    e = new or old
    t = e.dxftype()
    if t == "DIMENSION":
        n = [
            f"{v:.4g}" if isinstance(v := x.get_measurement(), float) else x.dxf.get("text", "")
            for x in (old, new)
            if x
        ]
    elif t in TEXT:
        n = list(part(words(old)[0], words(new)[0])) if old and new else [part(words(e)[0], "")[0]]
    elif t == "INSERT" and e.attribs:
        a, b = ({q.dxf.tag: q.dxf.text for q in x.attribs} if x else {} for x in (old, new))
        n = ["、".join(f"{x[k]}" for k in x if a.get(k) != b.get(k))[:40] for x in (a, b) if x]
        n = [x for x in n if x]
    else:
        n = []
    return (
        ZH.get(t, "字" if t in TEXT else t)
        + " "
        + (" → ".join(dict.fromkeys(n)) if old and new else "".join(n))
        + (
            ""
            if old and new and len(set(n)) > 1
            else "（位置或樣子改了）"
            if old and new
            else "（新增）"
            if new
            else "（刪掉）"
        )
    )


def tidy(P, T, sheet):
    """靠在一起的合成一圈，盡量用方的；邊線會切到字的，把字整個包進來。"""

    def square(p):
        if p.envelope.area < 2.1 * p.area or p.envelope.area < 600:
            return p.envelope
        q = Polygon(max(get_parts(p.buffer(9).buffer(-9)), key=lambda g: g.area).exterior).simplify(1.5)
        return q.envelope if q.envelope.area < 1.6 * q.area else q  # 先把凹進去的地方補平

    P = [square(Polygon(p.exterior).simplify(0.8)) for p in P]
    tree = STRtree(T) if T else None
    for _ in range(12):
        Q = [square(Polygon(p.exterior)) for p in get_parts(union_all(P))]
        row = lambda a, b: abs(a.bounds[1] - b.bounds[1]) < 3 and abs(a.bounds[3] - b.bounds[3]) < 3
        for a in range(len(Q)):  # 隔不到 9 mm 的（表格同一列的 25 mm），合起來不會多圈太多就合
            for b in range(a + 1, len(Q)):
                if (
                    Q[a] is not None
                    and Q[b] is not None
                    and Q[a].distance(Q[b]) < (25 if row(Q[a], Q[b]) else 9)
                    and (e := union_all([Q[a], Q[b]]).envelope).area < 1.6 * (Q[a].area + Q[b].area)
                ):
                    Q[a], Q[b] = e, None
        Q = [q for q in Q if q is not None]
        if tree:
            Q = [
                square(Polygon(union_all([q, *(T[i].buffer(1.8, join_style="mitre") for i in hit)]).exterior))
                if len(hit := tree.query(q.boundary.buffer(1.3), predicate="intersects"))
                else q
                for q in Q
            ]
        if len(P) == len(Q) and all(a.equals(b) for a, b in zip(P, Q)):
            break
        P = Q
    return [q for p in P for q in get_parts(p.intersection(sheet)) if q.area > 1]


def triangle(p, others, T, L, sheet):
    """三角貼著雲形外面放，挑最空的地方，一樣空就靠右上。"""
    _, _, x1, y1 = p.bounds
    best = None
    for ring, f in (
        (p.buffer(d, join_style="mitre").exterior, f)
        for d in (5.5, 7, 8.5, 11, 14)
        for f in np.linspace(0, 1, 60, endpoint=False)
    ):
        c = ring.interpolate(f, normalized=True)
        q = box(c.x - 3.9, c.y - 2.4, c.x + 3.9, c.y + 4.4)
        bad = (
            100 * (not sheet.contains(q))
            + 20 * len(T.query(q, predicate="intersects"))
            + 20 * sum(q.intersects(o) for o in others)
            + 9 * q.intersects(p)
            + len(L.query(q, predicate="intersects"))
            + 12 * len(L.query(box(c.x - 1.6, c.y - 1.8, c.x + 1.6, c.y + 1.6), predicate="intersects"))
            + 0.02 * math.hypot(c.x - x1, c.y - y1)
        )
        if best is None or bad < best[0]:
            best = (bad, c.x, c.y, q)
    return best[1:]


def mark(a, b, rev):
    """回傳（圈好的圖, {圖名: [(哪個位置, [改了什麼])]}, 圈不了的）"""
    da, A, _ = load(a)
    db, B, _ = load(b)
    m = db.modelspace()
    skip = lambda o: layer_of(o[1]) == LAY or o[1].dxftype() == "VIEWPORT"
    note, _ = tables(da, db)
    note = [n for n in note if LAY not in n]
    items = []
    tol = {"Model": 0.005 * {4: 1000, 5: 100}.get(db.header.get("$INSUNITS"), 1)}
    for h in dict.fromkeys([*A, *B]):
        o, n = A.get(h), B.get(h)
        if o and n and o[2] == n[2] or skip(n or o):
            continue
        items.append(((n or o)[0], o and o[1], n and n[1]))
    if vp := [w for h, (w, e, s) in B.items() if e.dxftype() == "VIEWPORT" and h in A and A[h][2] != s]:
        note.append(f"視窗改了，沒有圈：{'、'.join(dict.fromkeys(vp))}")
    use = Counter(e.dxf.name for l in db.layouts for e in l.query("INSERT"))
    found = []
    for where, o, n in items:
        what = brief(o, n)
        if where.startswith("圖塊「"):
            name = where[3:-2]
            what = f"圖塊「{name}」裡的{what}"
            if not 0 < use[name] <= 5:
                note.append(f"{what}，這個圖塊用了 {use[name]} 次，沒有圈")
                continue
            found += [
                (l.name, shapes(e, tol.get(l.name, 0.1)), what)
                for l in db.layouts
                for e in l.query("INSERT")
                if e.dxf.name == name
            ]
            continue
        t = tol.get(where, 0.1)
        tags = None
        if o and n and n.dxftype() == o.dxftype() == "INSERT" and n.attribs and place(o) == place(n):
            x = {q.dxf.tag: q.dxf.text for q in o.attribs}
            tags = {
                q.dxf.tag
                for q in n.attribs
                if x.get(q.dxf.tag) != q.dxf.text and not REV(q.dxf.tag) and not re.search("日期|DATE", q.dxf.tag, re.I)
            }
            if not tags:
                continue
        if o and n and tags is None:
            S, more = changed(o, n, t)
            what = more or what
        else:
            S = shapes(n or o, t, tags)
        found.append((where, S, what))
    if LAY not in db.layers:
        db.layers.add(LAY, color=1, lineweight=25)
    if TRI not in db.blocks:
        k = db.blocks.new(TRI)
        k.add_lwpolyline([(-3.5, -2), (3.5, -2), (0, 4)], close=True, dxfattribs={"layer": "0"})
        k.add_attdef(
            "版次", (0, 0), dxfattribs={"height": 2.5, "layer": "0", "style": db.header.get("$TEXTSTYLE", "Standard")}
        ).set_placement((0, -0.1), align=TA.MIDDLE_CENTER)
    out = {}
    model = None
    old = lambda e: (
        layer_of(e) == LAY
        and (e.dxftype() == "LWPOLYLINE" or e.dxftype() == "INSERT" and any(q.dxf.text == rev for q in e.attribs))
    )
    P_ = pages.add(db, pages.find(b))  # 圖框在模型空間的：先排成圖紙來圈，圈完搬回去
    if P_:
        [m.delete_entity(e) for e in [e for e in m if old(e)]]
    for name in pages.names(b):
        lay = db.paperspace(name)
        [lay.delete_entity(e) for e in [e for e in lay if old(e)]]
        W = list(windows(lay))
        sheet = (
            box(7, 7, lay.dxf.paper_width - 7, lay.dxf.paper_height - 7)
            if lay.dxf.paper_width > 50
            else box(7, 7, 413, 290)
        )
        G = []
        for where, S, what in found:
            g = (
                [g for _, g, _ in S]
                if where == name
                else [
                    q
                    for go, see, fz in W
                    for l, g, _ in S
                    if l not in fz
                    for q in [shapely.transform(g, go).intersection(see)]
                    if not q.is_empty
                ]
                if where == "Model"
                else []
            )
            if g:
                G.append(
                    (
                        union_all(g),
                        what,
                        0.5 if any(t == "條" for *_, t in S) else 1.2 if all(t for *_, t in S) else 2.5,
                    )
                )  # 只改字的貼近一點，不要把隔壁沒改的也圈進來
        if not G:
            continue
        if model is None:
            own_ = {id(n) for _, o, n in items if o and n and n.dxftype() == "MTEXT" and len(paras(n)) > 1}
            model = [q for e in m if layer_of(e) != LAY and id(e) not in own_ for q in shapes(e, tol["Model"])]
        every = [g for e in lay if e.dxftype() != "VIEWPORT" and id(e) not in own_ for _, g, _ in shapes(e, 0.3)] + [
            q
            for go, see, fz in W
            for l, g, _ in model
            if l not in fz
            for q in [shapely.transform(g, go).intersection(see)]
            if not q.is_empty
        ]
        T = [g for g in every if g.geom_type == "Polygon"]
        L = [g for g in every if g.geom_type != "Polygon"]
        P = tidy(get_parts(union_all([g.buffer(d) for g, _, d in G]).buffer(3).buffer(-3)), T, sheet)
        x0, y0, x1, y1 = P_[name]["box"] if name in P_ else (0, 0, 0, 0)
        here = [e for e in m.query("INSERT") if x0 <= e.dxf.insert.x <= x1 and y0 <= e.dxf.insert.y <= y1]
        for e in here if name in P_ else lay.query("INSERT"):
            for q in e.attribs:
                if REV(q.dxf.tag) and e.dxf.name != TRI:
                    q.dxf.text = rev
        if sum(p.area for p in P) > 0.45 * sheet.area:
            note.append(f"{name}：改的地方佔了大半張，沒有圈，只改版次")
            out[name] = [("整張", list(dict.fromkeys(w for _, w, _ in G)))]
            continue
        rows = []
        put = list(P)
        TT, LL = (
            STRtree(
                T
                + [g for e in lay if id(e) in own_ for _, g in paras(e)]
                + [
                    q
                    for go, see, _ in W
                    for e in m
                    if id(e) in own_
                    for _, g in paras(e)
                    for q in [shapely.transform(g, go).intersection(see)]
                    if not q.is_empty
                ]
            ),
            STRtree(L),
        )
        for p in sorted(P, key=lambda p: (-round(p.centroid.y / 60), p.centroid.x)):
            revcloud.add_entity(
                lay,
                list(orient(p.segmentize(400), 1).exterior.coords)[:-1],
                4,
                calligraphy=False,
                dxfattribs={"layer": LAY},
            )
            x, y, q = triangle(p, [q for q in put if q is not p], TT, LL, sheet)
            put.append(q)
            i = lay.add_blockref(TRI, (x, y), dxfattribs={"layer": LAY})
            i.add_auto_attribs({"版次": rev})
            c = p.centroid
            for q in i.attribs:
                q.dxf.layer = LAY
            rows.append(
                (
                    "上中下"[int(min(2, 3 * (1 - c.y / sheet.bounds[3])))]
                    + "左中右"[int(min(2, 3 * c.x / sheet.bounds[2]))],
                    list(dict.fromkeys(w for g, w, _ in G if g.intersects(p))),
                )
            )
        out[name] = [("正中" if w == "中中" else w, r) for w, r in rows]
    pages.back(db, P_)
    return db, out, note


def report(out, note, rev):
    M = [f"# 版次 {rev} 改了什麼", "", "| 圖 | 圈在哪 | 改了什麼 |", "|---|---|---|"]
    for n, rows in out.items():
        M += [
            f"| {n} | {w} | {'；'.join(r[:8]).replace('|', '／')}{f'；還有 {len(r) - 8} 項' if len(r) > 8 else ''} |"
            for w, r in rows
        ]
    return (
        "\n".join(M + ([""] + [f"- {n}" for n in note] if note else [])) if out or note else "兩個檔一樣，沒有東西要圈"
    )


def cli(argv=None):
    p = argparse.ArgumentParser(
        prog="cad.py cloud", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("a", metavar="前", help="改之前的圖，或版次（v3，從這個案子存過的版本拿）")
    p.add_argument("b", metavar="後.dxf", help="改好的圖")
    p.add_argument("rev", metavar="版次", help="圖簽上要寫的版次，像 B")
    p.add_argument("--out", help="存到哪裡，不寫就寫進「後.dxf」，存過版本的會再存一版")
    p = p.parse_args(argv)
    import graft, vault

    b = Path(p.b).resolve()
    try:
        V = vault.Vault(b)
    except vault.Stop:
        V = None
    with tempfile.TemporaryDirectory() as t:
        a = p.a
        if re.fullmatch(r"v\d+", a) and not Path(a).is_file():
            if not V:
                raise vault.Stop(f"{b.name} 還沒有存過版本，沒有 {a}。改之前的圖請直接給檔名")
            a = V.export(V.rev(a)[0], str(b.relative_to(V.dir)), Path(t, "前"))
        d, out, note = mark(a, b, p.rev)
        print(report(out, note, p.rev))
        if out:
            vault.write(p.out or b, graft.save(vault.Dxf.open(b), d))
            if V and not p.out:
                print(f"存成 v{V.save(f'圈出 {p.a} 之後改的地方，版次 {p.rev}', check=False)['v']}")
    return 0


if __name__ == "__main__":
    sys.exit(cli())
