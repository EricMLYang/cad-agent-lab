"""改圖之後要提醒的兩件事，cad.py edit 每次改完會自己列：
1. left：舊的數字和代號還寫在哪裡沒改到。溝深改了，表格的總高沒跟著改，是改圖最容易漏的。
2. bumps：搬過、拉過、新加的東西，現在碰到了什麼以前沒碰到的。陰井往東 50 公分，就撞進滯洪池的牆。
只是提醒，要不要一起改由你判斷：同一個數字可能本來就是兩回事，溝接進池子本來就要穿過牆。"""

import json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import domain
from index import flatten, norm
from read import AMOUNT, UNIT, Reader, cross, short

CODE = re.compile(r"(?<![a-z0-9])[a-z]{1,4}-?\d+[a-z]?(?![a-z0-9])")
YEAR = r"(?<![\d.])(?:(?:19|20)\d\d|1[0-4]\d|[6-9]\d)"  # 西元或民國
DATE = re.compile(
    rf"{YEAR}([-/.])\d{{1,2}}\1\d{{1,2}}(?![\d.])|{YEAR}\s*年(?:\s*\d{{1,2}}\s*月)?(?:\s*\d{{1,2}}\s*日)?"
)
TEXTY = {"TEXT", "MTEXT", "ATTDEF", "INSERT", "DIMENSION", "ARC_DIMENSION", "MULTILEADER"}
MANY = 12
DRAWN = ("LINE", "LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE", "INSERT")
PAPER = {  # 這些線不是地上的東西，碰到了沒關係
    "文字",
    "尺寸",
    "軸線",
    "圖框、圖簽",
    "填充",
    "表格",
    "立面、剖面、詳圖",
    "等高線、高程",
    "水面、流向",
}


def written(e):
    """這個物件上看得到的字。標註是印出來的那個數字。"""
    t = e.dxftype()
    if t == "INSERT":
        return " ".join(a.plain_text() for a in e.attribs)
    if t in ("DIMENSION", "ARC_DIMENSION"):
        from stretch import label

        return x.plain_text() if (x := label(e)) else ""
    if t == "MULTILEADER":
        from ezdxf.tools.text import plain_mtext

        return plain_mtext(e.context.mtext.default_content) if e.context.mtext else ""
    return e.plain_text()


def tokens(s):
    """{怎麼寫: (數字, 單位) 或 代號}。1、2 這種太短的不算，到處都是，前面有 φ 的才算；日期也不算，每張圖都有。"""
    s = DATE.sub(" ", norm(s))
    T = {}
    for m in AMOUNT.finditer(s):
        if "." in m[1] or len(m[1]) >= 3:
            T[m[0].strip()] = (float(m[1]), m[2] or "")
        elif s[: m.start()].rstrip().endswith("φ"):
            T["φ" + m[0].strip()] = (float(m[1]), m[2] or "", "φ")
    return T | {m[0]: m[0] for m in CODE.finditer(s)}


worth = lambda t: t if isinstance(t, str) else (*t[2:], round(t[0] * UNIT[t[1]], 9))  # 0.3 m 和 30 cm 是同一個數


def left(a, b, c, path):
    """a、b 是前後兩版（Dxf），c 是比對的結果。回傳 [{"old", "new", "by", "n", "at": [哪一個（在哪）]}]。"""
    K = [k for k in c["changed"] if c["card"].get(k, {}).get("kind") in TEXTY][:400]
    if not K:
        return []
    A, B = a.doc(K).entitydb, b.doc(K).entitydb
    gone = {}
    for k in K:
        if A.get(k) is None or B.get(k) is None:
            continue
        x, y = tokens(written(A[k])), tokens(written(B[k]))
        had, now = {worth(t) for t in x.values()}, {worth(t) for t in y.values()}
        new = [w for w, t in y.items() if worth(t) not in had]
        for w, t in x.items():
            if worth(t) not in now:
                gone.setdefault(worth(t), (w, t, new[0] if len(new) == 1 else "", k))
    if not gone:
        return []
    out = search(Reader(path), gone, {*c["changed"], *c["added"]})
    for f in beside(path):  # 平面圖和縱斷面常常是不同的檔
        out += [{**x, "file": f.name} for x in search(Reader(f, quiet=True), gone, set()) if x["n"] <= MANY]
    return out + papers(path, gone)


def papers(path, gone):
    """審圖題目和說明裡，還寫著舊數字的地方。算式自己沒算錯，但用的是舊的數字，審的人看不出來。"""
    out = []
    for name in ("review.json", "notes.md"):
        f = Path(path).with_name(name)
        if not f.is_file():
            continue
        s = f.read_text(encoding="utf-8")
        try:
            L = (
                [(f"第 {n} 行", l) for n, l in enumerate(s.splitlines(), 1)]
                if f.suffix == ".md"
                else [
                    (f"第 {n} 題", json.dumps(x, ensure_ascii=False)) for n, x in enumerate(json.loads(s)["items"], 1)
                ]
            )
        except (ValueError, KeyError, TypeError):
            continue  # 題目檔寫壞了，做審圖頁的時候會說
        L = [(at, {worth(t) for t in tokens(l).values()}) for at, l in L]
        for v, (w, _, new, k) in gone.items():
            if at := [at for at, have in L if v in have]:
                out.append({"old": w, "new": new, "by": f"#{k}", "n": len(at), "at": at[:MANY], "file": name})
    return out


def beside(path):
    """同一個案子的其他圖。太大的不看，不然改一個字要等很久。"""
    from read import ours

    p = Path(path).resolve()
    top = f.parent if (f := domain.case(p.parent)) else p.parent
    return [f for f in ours(top) if f.stem != p.stem and f.stat().st_size < 8e6][:12]


def search(R, gone, mine):
    """gone 裡的每一個舊字，這張圖還寫在哪裡；mine 是這次改的，不算。"""
    out = []
    for w, t, new, k in gone.values():
        L = (
            [x for _, X in R.again({"text": t, "id": -1, "parent": -1}) for x in X]
            if isinstance(t, str)
            else R.equal(*t[:2])
        )
        if len(t) == 3 and not isinstance(t, str):  # φ12：別的 12 cm 不是在講孔徑
            L = [x for x in L if worth(t) in {worth(v) for v in tokens(x["text"] or "").values()}]
        L = [x for x in L if x["handle"] not in mine and x["sub"] not in mine]
        L = list({x["sub"]: x for x in L}.values())  # 同一個圖塊插很多次，只算一次
        if L:
            at = lambda x: "、".join(short(n) for n, *_ in R.printed(x)[:2]) or R.where(x).split("，")[0]
            out.append(
                {"old": w, "new": new, "by": f"#{k}", "n": len(L), "at": [f"{R.name(x)}（{at(x)}）" for x in L[:MANY]]}
            )
    return out


def bumps(a, b, c, path):
    """[{"hit", "how", "by": [動過的], "say"}]：動過的東西現在碰到、或跑進去的，以前沒有的才算。一起搬的不算。"""
    K = [k for k in (*c["changed"], *c["added"]) if c["card"].get(k, {}).get("kind") in DRAWN][:200]
    if not K:
        return []
    rows, S = flatten((a.pick([k for k in K if k in c["changed"]]), set()))
    was = {r["sub"]: S[r["a"] : r["a"] + r["n"] - r["t"]] for r in rows if not r.get("parent")}
    R, seen, out = Reader(path), set(), []
    real = lambda r: R.layers().get(r["layer"], {}).get("is") not in PAPER
    hits = lambda G, H: any(
        cross(G[i : i + 300], H[j : j + 5000]).any() for i in range(0, len(G), 300) for j in range(0, len(H), 5000)
    )
    mid = lambda G: (
        float(G[:, [0, 2]].min() + G[:, [0, 2]].max()) / 2,
        float(G[:, [1, 3]].min() + G[:, [1, 3]].max()) / 2,
    )
    for n in (
        r for k in K for r in R.rows("handle = ? and ref is null and parent is null and space = 'Model' and vis = 1", k)
    ):
        G, W = R.bare(n) if n["n"] else R.body(n), was.get(n["handle"], np.zeros((0, 4)))
        if not real(n) or not len(G) or len(G) == len(W) and np.allclose(G, W):
            continue
        for o in R.rows(
            f"space = 'Model' and vis = 1 and n > 0 and handle != ? and kind in ({', '.join('?' * len(DRAWN))}) and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ?",
            n["handle"],
            *DRAWN,
            *map(float, (G[:, [0, 2]].max(), G[:, [0, 2]].min(), G[:, [1, 3]].max(), G[:, [1, 3]].min())),
        ):
            if (key := frozenset((n["id"], o["id"]))) in seen or not real(o):
                continue
            H = R.bare(o)
            if hits(G, H) and not (len(W) and hits(W, was.get(o["handle"], H) if not o["ref"] else H)):
                seen.add(key)
                out.append((n, o, "碰到"))
        had = {o["id"] for o in R.holds(*mid(W))} if len(W) else set()
        for o in R.holds(*mid(G)):
            key = frozenset((n["id"], o["id"]))
            if o["id"] not in had and o["handle"] not in was and o["id"] != n["id"] and real(o) and key not in seen:
                seen.add(key)
                out.append((n, o, "跑進"))
    T = {}
    for n, o, how in out:  # 一個被碰到的東西一條，大的在前
        n, o = (o, n) if o["handle"] in was and n["handle"] not in was else (n, o)
        T.setdefault(o["id"], (o, how, []))[2].append(R.tag(n))
    big = lambda o: (o["area"] or 0, o["len"] or 0)
    return [
        {
            "hit": R.tag(o),
            "how": how,
            "by": list(dict.fromkeys(by)),
            "say": f"{'、'.join(dict.fromkeys(by))} {how} {R.name(o)}（{R.layers()[o['layer']]['is']}）",
        }
        for o, how, by in sorted(T.values(), key=lambda x: big(x[0]), reverse=True)
    ]


def tell(L, B=()):
    out = []
    if B:
        out.append(
            f"  **改了以後才碰到的 {len(B)} 個東西**："
            + "；".join(x["say"] for x in B[:6])
            + (f"；還有 {len(B) - 6} 個比較小的" if len(B) > 6 else "")
        )
    for x in L:
        head = f"  **舊的「{x['old']}」{'在 ' + x['file'] + ' ' if 'file' in x else ''}還寫在 {x['n']} 處**（{x['by']} {'已經改成 ' + x['new'] if x['new'] else '已經不是了'}）："
        more = f"；還有 {x['n'] - 6} 處，用 find 看" if x["n"] > 6 else ""
        out.append(
            head
            + (
                "；".join(x["at"][:6]) + more
                if x["n"] <= MANY
                else "太多了，多半是別的東西，用 find 看有沒有要一起改的"
            )
        )
    return out
