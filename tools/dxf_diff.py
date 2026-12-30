"""兩版 DXF 差在哪：哪些沒動、改了、刪了、新增，圖塊裡面的、圖層和出圖設定也比。
案子裡的兩版用 cad.py diff；手上兩個不相干的檔：python tools/dxf_diff.py 前.dxf 後.dxf [--protect handles.json] [--json out.json]
分兩步：先比原文，一個位元組都沒變的就是沒動；剩下的才解析，比實際畫出來的樣子（facts.py）。
所以大檔也快，別的 CAD 開了再存的檔也不會誤報：只是寫法不同的另外算，不算改過。"""

import argparse, json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from facts import XYZ, ZH, differ, dots, look, plain, same, say as tell_diff, show, tidy
from handoff_check import layer_of, read
from records import NAME, Dxf, hits, parse, said, spread

TABLES = {"layers": "圖層", "styles": "字型樣式", "dimstyles": "標註樣式", "linetypes": "線型"}
HEADER = {
    "$INSUNITS": "單位",
    "$MEASUREMENT": "公制或英制",
    "$LTSCALE": "線型比例",
    "$PSLTSCALE": "圖紙的線型比例",
    "$MSLTSCALE": "模型的線型比例",
    "$DIMSCALE": "標註比例",
}
BIG = 3e6  # 要解析的超過這麼大，就分開同時做


class Look:
    """一個物件的樣子，用到才算。== 是「看起來一樣」。"""

    def __init__(s, e):
        s.e, s.v = e, None

    @property
    def x(s):
        s.v = look(s.e) if s.v is None else s.v
        return s.v

    def __eq__(s, o):
        return s.e.dxftype() == o.e.dxftype() and not differ(s.x, o.x)

    __hash__ = None


def load(p):
    """整份讀進來：(圖, {編號: (在哪, 物件, 樣子)}, 每個圖塊用了幾次)。要物件本身才用，不然用 compare()。"""
    d = read(p)
    o = {}
    used = Counter()

    def add(where, e):
        o[e.dxf.handle] = (where, e, Look(e))
        if e.dxftype() == "INSERT":
            used[e.dxf.name] += 1

    for l in d.layouts:
        for e in l:
            add(l.name, e)
    for b in d.blocks:
        if b.is_any_layout or b.name.upper().startswith("*D"):
            continue  # 標註的畫面算在標註身上
        for e in b:
            add(f"圖塊「{b.name}」裡", e)
    return d, o, +used


def tell(e):
    """一個物件的簡介。"""
    t = e.dxftype()
    s = (
        said(e)
        if t in ("TEXT", "MTEXT", "ATTDEF", "ATTRIB")
        else e.dxf.name + str({a.dxf.tag: said(a) for a in e.attribs})
        if t == "INSERT"
        else e.context.mtext.default_content
        if t == "MULTILEADER" and e.context.mtext
        else ""
    )
    return f"{t} {layer_of(e)} {s[:50]!r}"


def card(e, x):
    """一個物件的小卡：種類、圖層、字、大概在哪（x0, y0, x1, y1）。"""
    P = [p for k in x if k in XYZ for p in dots(x[k])]
    r = x.get("radius", 0)
    b = (
        tuple(
            round(v, 4)
            for v in (
                min(p[0] for p in P) - r,
                min(p[1] for p in P) - r,
                max(p[0] for p in P) + r,
                max(p[1] for p in P) + r,
            )
        )
        if P
        else None
    )
    c = {"kind": e.dxftype(), "layer": layer_of(e), "text": tell(e).split(" ", 2)[2].strip("'\""), "box": b}
    return c | (
        {"own": [a.dxf.handle for a in e.attribs]} if e.dxftype() == "INSERT" and e.attribs else {}
    )  # 屬性跟著圖塊走


def words_of(v):
    return "是" if v is True else "否" if v is False else show(v) if isinstance(v, (float, tuple, str)) else v


def state(e):
    """圖層換成看得懂的說法。其他設定只留跟預設不同的。"""
    if e.dxftype() != "LAYER":
        return {
            k: v
            for k, v in plain(e, {"flags", "last_height"}).items()
            if not k.endswith("_handle") and not (k == "dimtxsty" and str(v).lower() == "standard")
        }  # 沒寫字型就是 Standard
    return {
        "顏色": abs(e.dxf.color),
        "真彩色": e.dxf.get("true_color"),
        "線型": e.dxf.linetype.lower(),
        "線寬": e.dxf.get("lineweight", -3),
        "關掉": e.is_off(),
        "凍結": e.is_frozen(),
        "鎖住": e.is_locked(),
        "出圖": bool(e.dxf.get("plot", 1)),
    }


def tables(da, db):
    """圖層、字型、標註樣式、線型、單位：改了不會動到物件，但整張圖看起來會不一樣。回傳（[說明], {表: [新增的名稱]}）。"""
    out, added = [], {}
    for k, name in TABLES.items():
        a, b = ({e.dxf.name.lower(): e for e in getattr(d, k)} for d in (da, db))
        added[k] = [b[n].dxf.name for n in b if n not in a]
        out += [f"{name}「{a[n].dxf.name}」被刪掉" for n in a if n not in b]
        for n in a:
            if n in b:
                p, q = state(a[n]), state(b[n])
                if D := [
                    f"{ZH.get(v, v)} {words_of(p.get(v))} → {words_of(q.get(v))}"
                    for v in dict.fromkeys((*p, *q))
                    if not same(p.get(v), q.get(v))
                ]:
                    out.append(f"{name}「{a[n].dxf.name}」的設定改了：{'、'.join(D[:4])}")
                if (
                    k == "linetypes"
                    and not D
                    and not same(*(tuple(v for c, v in e.pattern_tags.tags if c == 49) for e in (a[n], b[n])))
                ):
                    out.append(f"{name}「{a[n].dxf.name}」的樣子改了")
    out += [
        f"{name} {h} {da.header.get(h, 1)} → {db.header.get(h, 1)}"
        for h, name in HEADER.items()
        if not same(da.header.get(h, 1), db.header.get(h, 1))
    ]  # 沒寫就是 1
    for l in da.layouts:
        if l.name not in db.layout_names():
            out.append(f"配置「{l.name}」被刪掉")
            continue
        if l.name == "Model":
            continue
        p, q = l.dxf, db.layout(l.name).dxf
        D = [
            f"{t} {p.get(k)} → {q.get(k)}"
            for k, t in (
                ("paper_size", "紙張"),
                ("paper_width", "紙寬"),
                ("paper_height", "紙高"),
                ("plot_configuration_file", "印表機"),
                ("current_style_sheet", "出圖型式"),
                ("plot_rotation", "轉向"),
                ("scale_numerator", "比例"),
                ("scale_denominator", "比例"),
            )
            if not same(p.get(k), q.get(k))
        ]
        if D:
            out.append(f"配置「{l.name}」的出圖設定改了：{'、'.join(D)}")
    out += [f"多了配置「{n}」" for n in db.layout_names_in_taborder() if n not in da.layout_names()]
    X = lambda d: {
        b.name.lower(): (b.name, b.block.dxf.get("xref_path", ""), tidy(b.block.dxf.get("base_point", (0, 0, 0))))
        for b in d.blocks
        if b.block is not None and not b.name.startswith("*")
    }
    a, b = X(da), X(db)
    for n in a:
        if n in b and not same(a[n][1:], b[n][1:]):
            out.append(
                f"圖塊「{a[n][0]}」的{'外部參照路徑' if a[n][1] != b[n][1] else '基準點'}改了：{words_of(a[n][1] or a[n][2])} → {words_of(b[n][1] or b[n][2])}"
            )
    return out, added


def places(d):
    """圖塊名 → 給人看的位置。*Paper_Space0 換成配置的名字。"""
    rec = {u.key: n for u in d.units if u.kind == "BLOCK_RECORD" and (n := d.name_of(u))}
    out = {"Model": "Model", "*Model_Space": "Model"}
    for i, u in enumerate(d.units):
        if u.kind == "LAYOUT":
            T = d.tags(i)
            k = next((j for j, (c, v) in enumerate(T) if c == 100 and v.strip() == "AcDbLayout"), 0)
            name = next((v for c, v in T[k:] if c == 1), "")
            h = [v.strip().upper().lstrip("0") for c, v in T[k:] if c == 330]
            for x in h:
                if x in rec:
                    out[rec[x]] = name
                    out.update({"Paper": name} if rec[x].lower() == "*paper_space" else {})
    return lambda home: (
        out.get(home) or next((v for k, v in out.items() if k.lower() == home.lower()), None) or f"圖塊「{home}」裡"
    )


def _pair(job):
    a, b, keys = job
    A, B = parse(a), parse(b)
    out = {}
    for k in keys:
        p, q = A.entitydb.get(k), B.entitydb.get(k)
        if p is None or q is None:
            out[k] = ([("內容", None, None)], k, k, {})
            continue
        x, y = look(p), look(q)
        D = [("種類", p.dxftype(), q.dxftype())] if p.dxftype() != q.dxftype() else differ(x, y)
        out[k] = (D, tell(p), tell(q), card(q, y)) if D else ([], "", "", {})
    return out


def _one(job):
    b, keys = job
    D = parse(b)
    out = {}
    for k in keys:
        e = D.entitydb.get(k)
        x = look(e) if e is not None else {}
        out[k] = (
            (tell(e), e.dxftype() + str(sorted((k, str(rough(v))) for k, v in x.items() if k != "引線")), card(e, x), x)
            if e is not None
            else (k, k, {}, {"讀不到": k})
        )
    return out


def rough(v):
    """差不多一樣的東西要得到同一個值。進位的界線挪到圖上不會剛好出現的地方，2.675 這種才不會一邊進、一邊捨。"""
    return (
        round(v + 0.00137, 2) + 0.0
        if isinstance(v, float)
        else tuple(rough(x) for x in v)
        if isinstance(v, tuple)
        else {k: rough(x) for k, x in v.items()}
        if isinstance(v, dict)
        else v
    )


def anonymous(A, B, OA, OB):
    """匿名圖塊（*U17、*T15，動態圖塊和表格用的）沒有自己的名字，CAD 每次存檔都可能重新編號，內容沒變。
    回傳 {後面那份的名字（小寫）: 前面那份的名字}：同一筆圖塊記錄，或裝的是同一批物件，就是同一個。"""
    no_name = re.compile(r"\*[a-ce-z]\d+$", re.I).match  # *D 是標註的畫面，另外算
    rec = lambda D: {u.key: n for u in D.units if u.kind == "BLOCK_RECORD" and (n := D.name_of(u)) and no_name(n)}
    a, b = rec(A), rec(B)
    out = {b[h].lower(): a[h] for h in b if h in a and a[h].lower() != b[h].lower()}
    if a and b:
        for k, u in OB.items():
            if no_name(u.home) and k in OA and no_name(OA[k].home) and u.home.lower() != OA[k].home.lower():
                out.setdefault(u.home.lower(), OA[k].home)
    return out


def named(v, back):
    """把匿名圖塊的新名字換回舊的，再比內容。"""
    if isinstance(v, str):
        return back.get(v.lower(), v).lower() if v.startswith("*") else v
    return tuple(named(x, back) for x in v) if isinstance(v, (tuple, list)) else v


def jobs(D, keys):
    n = sum(D.units[D.at[k]].b - D.units[D.at[k]].a for k in keys)
    return D.split(keys, min(8, 1 + int(n / BIG))) if keys else []


_SAME = []  # 上一次比的兩份大檔和結果。改一次圖，同樣的兩份會比兩次


def compare(a, b):
    """a、b 是路徑、位元組或 Dxf。回傳：
    same 原文一模一樣的編號數；rewritten 寫法不同但看起來一樣的編號；renumbered 樣子一樣、只是換了編號的 {舊: 新}
    mixed 整份重新編過號時，同編號卻不同種類的有幾個（0 是編號對得起來）
    changed {編號: [(屬性, 前, 後)]}；deleted、added [編號]；settings [說明]；new_names {表: [名稱]}；say {編號: (前的簡介, 後的簡介)}；where {編號: 在哪}"""
    a, b = (x if isinstance(x, Dxf) else Dxf(x) if isinstance(x, bytes) else Dxf.open(x) for x in (a, b))
    if _SAME and _SAME[0] == a.data and _SAME[1] == b.data:
        return dict(_SAME[2])
    c = _compare(a, b)
    if len(a.data) > 3e6:
        _SAME[:] = a.data, b.data, dict(c)
    return c


def _compare(A, B):
    pa, pb = places(A), places(B)
    raw = lambda D, u: D.data[u.a : u.b]
    dim = lambda u: u.sec == "BLOCKS" and u.home.upper().startswith("*D")  # 標註的畫面，算在標註身上
    (OA, PA), (OB, PB) = (
        ({u.key: u for u in U if not dim(u)}, {u.key: u for u in U if dim(u)})
        for U in ([D.units[i] for i in D.objects()] for D in (A, B))
    )
    back = anonymous(A, B, OA, OB)
    pb_, pb = pb, lambda home: pa(back[home.lower()]) if home.lower() in back else pb_(home)
    low = set()  # 哪些標註的畫面變了
    for k, u in PA.items():
        v = PB.get(k)
        if v is None or u.home != v.home or raw(A, u) != raw(B, v):
            low |= {u.home.lower(), *([v.home.lower()] if v else [])}
    low |= {v.home.lower() for k, v in PB.items() if k not in PA}
    both = [k for k in OA if k in OB]
    cand = [k for k in both if OA[k].home != OB[k].home or raw(A, OA[k]) != raw(B, OB[k])]
    have = set(cand)
    if low:
        for D, O in ((A, OA), (B, OB)):
            for k in both:
                u = O[k]
                if (
                    k not in have
                    and u.kind.endswith("DIMENSION")
                    and any(D.text(m[1].strip()).lower() in low for m in hits(NAME, D.data, u.a, u.b))
                ):
                    cand.append(k)
                    have.add(k)
    odd = {k for k in cand if OA[k].kind != OB[k].kind}
    mixed = len(odd) > max(5, 0.05 * len(both))  # 整份重新編過號（貼到新檔、別的軟體另存），編號對不起來，要看樣子
    full = {}
    for r in spread(_pair, [(A.pick(K), B.pick(K), K) for K in jobs(A, [k for k in cand if k not in odd])]):
        full |= r
    for k in full:
        if back and full[k][0]:
            full[k][0][:] = [
                d for d in full[k][0] if d[0] not in ("圖塊", "內容") or named(d[1], {}) != named(d[2], back)
            ]
        if OA[k].home.lower() != OB[k].home.lower() and pa(OA[k].home) != pb(OB[k].home):
            full[k][0].append(("所在的圖", pa(OA[k].home), pb(OB[k].home)))
    loose = odd | ({k for k in full if full[k][0]} if mixed else set())
    gone = [k for k in OA if k not in OB or k in loose]
    new = [k for k in OB if k not in OA or k in loose]
    g, n = {}, {}
    [g.update(r) for r in spread(_one, [(A.pick(K), K) for K in jobs(A, gone)])]
    [n.update(r) for r in spread(_one, [(B.pick(K), K) for K in jobs(B, new)])]
    # 圖紙自己的畫面（facts.look 給空的）：第一次點開那張圖紙，CAD 才寫進檔裡，不算圖上的東西
    view = lambda L, q, O: {k for k in L if O[k].kind == "VIEWPORT" and not q[k][3]}
    off, on = view(gone, g, OA), view(new, n, OB)
    gone, new = [k for k in gone if k not in off], [k for k in new if k not in on]
    twin = defaultdict(list)
    pair = {}
    for k in new:
        twin[(pb(OB[k].home), n[k][1])].append(k)
    for k in gone:  # 換了編號、樣子一模一樣的，不算改過
        L = twin.get((pa(OA[k].home), g[k][1]), [])
        if q := next((q for q in L if not differ(g[k][3], n[q][3])), None):
            pair[k] = q
            L.remove(q)
    swap = set(pair.values())
    gone, new = [k for k in gone if k not in pair], [k for k in new if k not in swap]
    stay = set(gone) & set(new)  # 找不到一樣的，就當作同一個編號的東西換掉了
    gone, new = [k for k in gone if k not in stay], [k for k in new if k not in stay]
    full = {k: v for k, v in full.items() if k not in loose or k in stay} | {
        k: ([("種類", OA[k].kind, OB[k].kind)], g[k][0], n[k][0], n[k][2]) for k in stay & odd
    }
    changed = {k: v[0] for k, v in full.items() if v[0]}
    note, names = tables(parse(A.pick([])), parse(B.pick([])))
    order = {k: i for i, k in enumerate(OB)}
    flip = Counter(
        pa(OA[k].home) for k, q in zip(both, both[1:]) if OA[k].home == OA[q].home and order[k] > order[q] and not mixed
    )
    note += [f"{w} 有物件的上下順序變了，互相蓋住的地方會不一樣" for w in flip]
    return {
        "before": len(OA) - len(off),
        "same": len(both) - len(cand),
        "rewritten": [k for k, v in full.items() if not v[0]],
        "renumbered": pair,
        "mixed": len(odd) if mixed else 0,  # 幾個同編號的東西連種類都不同
        "changed": changed,
        "deleted": gone,
        "added": new,
        "settings": note,
        "new_names": names,
        "card": {k: v[3] for k, v in full.items() if v[0]} | {k: g[k][2] for k in gone} | {k: n[k][2] for k in new},
        "say": {k: v[1:3] for k, v in full.items() if v[0]}
        | {k: (g[k][0], "") for k in gone}
        | {k: ("", n[k][0]) for k in new},
        "where": {k: pa(OA[k].home) for k in (*changed, *gone)} | {k: pb(OB[k].home) for k in new},
        "used": uses(B),
    }


def uses(D):
    """每個圖塊被插入幾次。"""
    return Counter(n for u in D.units if u.kind == "INSERT" and u.sec in ("ENTITIES", "BLOCKS") and (n := D.name_of(u)))


def diff(a, b, protect=()):
    r = compare(a, b)
    inside = lambda ks: sum(r["where"][k].startswith("圖塊「") for k in ks)
    D = a if isinstance(a, Dxf) else Dxf(a) if isinstance(a, bytes) else Dxf.open(a)
    pa = places(D)
    names = r["new_names"]
    times = lambda w: f"（這個圖塊用了 {r['used'][w[3:-2]]} 次）" if w.startswith("圖塊「") else ""
    W, S = r["where"], r["say"]
    return {
        "before": r["before"],
        "untouched": r["before"] - len(r["changed"]) - len(r["deleted"]),
        "changed": len(r["changed"]),
        "deleted": len(r["deleted"]),
        "added": len(r["added"]),
        "byte_same": r["same"],
        "rewritten": len(r["rewritten"]),
        "renumbered": len(r["renumbered"]),
        "in_blocks": {
            "before": sum(
                pa(D.units[i].home).startswith("圖塊「")
                for i in D.objects()
                if not D.units[i].home.upper().startswith("*D")
            ),
            "changed": inside(r["changed"]),
            "deleted": inside(r["deleted"]),
            "added": inside(r["added"]),
        },
        "settings_changed": r["settings"],
        "layers_added": names["layers"],
        "styles_added": names["styles"] + names["dimstyles"] + names["linetypes"],
        "protected_broken": [h for h in protect if h in r["deleted"] or h in r["changed"]],
        "protected": len(protect),
        "changed_list": [
            f"{W[h]} {h} {S[h][0]} → {S[h][1]}{times(W[h])}：{tell_diff(d)}" for h, d in r["changed"].items()
        ],
        "deleted_list": [f"{W[h]} {h} {S[h][0]}" for h in r["deleted"]],
        "added_list": [f"{W[h]} {h} {S[h][1]}{times(W[h])}" for h in r["added"]],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--protect")
    p.add_argument("--json")
    p = p.parse_args()
    r = diff(p.a, p.b, json.loads(Path(p.protect).read_text(encoding="utf-8")) if p.protect else ())
    Path(p.json).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8") if p.json else None
    print(
        json.dumps(
            {k: v for k, v in r.items() if not k.endswith("_list") and k != "settings_changed"}, ensure_ascii=False
        )
    )
    [print("  設定", x) for x in r["settings_changed"][:40]]
    for k, n in (("changed_list", "改了"), ("deleted_list", "刪了"), ("added_list", "新增")):
        for x in r[k][:60]:
            print(f"  {n}", x)
        if len(r[k]) > 60:
            print(f"  {n}……還有 {len(r[k]) - 60} 個，用 --json 看全部")
