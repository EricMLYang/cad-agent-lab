"""圈出改動的測試：拿三題口說微調的前後版。改過的都要圈到，沒改的圖不要動。"""

import sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import ezdxf
from ezdxf import revcloud
from shapely import Point, Polygon, box

R = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(R / "tools"), str(R / "tests")]
import dxf_diff as dd, handoff_check as hc, rev_cloud as rc

C = ("01_window", "02_drop", "03_pond")
K = ("audit_errors", "text_overlaps", "text_struck", "text_cut", "lines_cut", "text_hidden", "text_upside_down")
rev = lambda l: next(
    (q.dxf.text for e in l.query("INSERT") if e.dxf.name != rc.TRI for q in e.attribs if rc.REV(q.dxf.tag)), None
)
clouds = lambda l: [Polygon(e.get_points("xy")) for e in l.query("LWPOLYLINE") if e.dxf.layer == rc.LAY]
tris = lambda l: [(e.attribs[0].dxf.text, e.dxf.insert) for e in l.query("INSERT") if e.dxf.name == rc.TRI]


def seen(d, e, where):
    """這個字印在哪幾張的哪裡。自己從視窗算，不用 rev_cloud 的換算。"""
    p = hc.words(e)[3][:2]
    if where != "Model":
        return [(where, p)]
    return [
        (
            n,
            (
                v.dxf.center.x + (p[0] - v.dxf.view_center_point.x) * s,
                v.dxf.center.y + (p[1] - v.dxf.view_center_point.y) * s,
            ),
        )
        for n in d.layout_names()
        if n != "Model"
        for v, s, w in hc.vports(d.paperspace(n))
        if e.dxf.layer not in v.frozen_layers and w[0] < p[0] < w[2] and w[1] < p[1] < w[3]
    ]


def h_new(e, A, B):
    h = e.dxf.handle
    return h in B and (h not in A or A[h][2] != B[h][2])


def job(c):
    T = Path(tempfile.mkdtemp())
    a, b = R / "edits" / c / "before.dxf", R / "edits" / c / "opus56/edited.dxf"
    d, out, note = rc.mark(a, b, "1")
    d.saveas(T / "x.dxf")
    d = ezdxf.readfile(T / "x.dxf")
    r = []
    say = lambda ok, name, more="": r.append((bool(ok), f"{c}：{name}", str(more)[:300]))
    _, A, _ = dd.load(a)
    db, B, _ = dd.load(b)
    word = [
        (n, p, B[h][1])
        for h in B
        if B[h][1].dxftype() == "TEXT"
        and not B[h][0].startswith("圖塊")
        and (h not in A or A[h][1].dxf.text != B[h][1].dxf.text)
        for n, p in seen(db, B[h][1], B[h][0])
    ]
    miss = [(n, e.dxf.text) for n, p, e in word if not any(q.contains(Point(p)) for q in clouds(d.paperspace(n)))]
    say(word and not miss, f"改過或新增的 {len(word)} 個字都在雲形裡", miss)
    if c == "01_window":
        q = next(
            (
                q
                for q in clouds(d.paperspace("A-04 門窗表"))
                for e in d.paperspace("A-04 門窗表").query("TEXT")
                if e.dxf.text == "0" and h_new(e, A, B) and q.contains(Point(hc.words(e)[3][:2]))
            ),
            None,
        )
        near = [
            e.dxf.text
            for e in d.paperspace("A-04 門窗表").query("TEXT")
            if q and q.contains(Point(hc.words(e)[3][:2])) and not h_new(e, A, B)
        ]
        say(q and not near, "表格裡只圈改過的那一格，隔壁沒改的不圈進來", near)
    L = [l for l in d.layouts if l.name != "Model"]
    say(
        all((rev(l) == "1") == (l.name in out) == bool(clouds(l)) for l in L),
        "動到的那幾張才有雲形、才改版次",
        [(l.name, rev(l), len(clouds(l))) for l in L],
    )
    say(
        all(revcloud.is_revcloud(e) for l in L for e in l.query("LWPOLYLINE") if e.dxf.layer == rc.LAY)
        and all(len(tris(l)) == len(clouds(l)) for l in L),
        "是 CAD 認得的雲形，一圈一個三角",
    )
    q, p = hc.check(b), hc.check(T / "x.dxf")
    say(all(p[k] <= q[k] for k in K), "圈完沒有多出字互壓、壓線、切掉", {k: (q[k], p[k]) for k in K if p[k] > q[k]})
    pt = [(l.name, box(p.x - 1.2, p.y - 1.3, p.x + 1.2, p.y + 1.1)) for l in L for _, p in tris(l)]
    hit = [
        (n, t) for n, b_ in pt for e in d.paperspace(n).query("MTEXT") for t, g in rc.paras(e) if g.intersects(b_)
    ] + [
        (n, e.dxf.text)
        for n, b_ in pt
        for e in d.paperspace(n).query("TEXT")
        if rc.frame(hc.words(e)[3]).intersects(b_)
    ]
    say(not hit, "三角沒有壓到字", hit[:3])
    f = dd.diff(b, T / "x.dxf")
    X, Y = dd.load(b)[1], dd.load(T / "x.dxf")[1]
    only = [
        h
        for h in X
        if h in Y
        and X[h][2] != Y[h][2]
        and not (
            X[h][1].dxftype() == "INSERT"
            and rc.place(X[h][1]) == rc.place(Y[h][1])
            and all(p.dxf.text == q.dxf.text or rc.REV(p.dxf.tag) for p, q in zip(X[h][1].attribs, Y[h][1].attribs))
        )
    ]
    say(
        not f["deleted"]
        and not only
        and f["changed"] == len(out)
        and not f["settings_changed"]
        and all("G-REVC" in x or "圖塊「REV-TRI」" in x for x in f["added_list"]),
        "除了雲形、三角和版次，別的都沒動",
        (
            only,
            f["changed"],
            len(out),
            f["settings_changed"][:2],
            [x for x in f["added_list"] if "G-REVC" not in x][:2],
        ),
    )
    if c == "02_drop":  # 再改一版：第一版的雲形拿掉，三角留著
        e = (
            next(e for e in d.paperspace(L[2].name).query("TEXT") if e.dxf.layer != "G-FRAM")
            if L[2].query("TEXT")
            else next(e for e in d.modelspace().query("TEXT") if e.dxf.text == "h = 0.919 m")
        )
        e.dxf.text += "（改）"
        d.saveas(T / "y.dxf")
        d2, o2, _ = rc.mark(T / "x.dxf", T / "y.dxf", "2")
        n = sum(len(tris(l)) for l in L)
        t = [x for l in d2.layouts if l.name != "Model" for x, _ in tris(l)]
        say(
            len(o2) == 1
            and sum(len(clouds(l)) for l in d2.layouts if l.name != "Model") == 1
            and t.count("1") == n
            and t.count("2") == 1,
            "第二版只剩新的雲形，第一版的三角留著",
            (o2, t),
        )
        import t_twist

        x, y = t_twist.turn(a, T / "a.dxf"), t_twist.turn(b, T / "b.dxf")
        d3, o3, _ = rc.mark(x, y, "1")
        far = (
            max(
                (
                    min(p.hausdorff_distance(q) for q in clouds(d3.paperspace(l.name)) or [Point(0, 0)])
                    for l in L
                    for p in clouds(l)
                ),
                default=99,
            )
            if [len(clouds(l)) for l in L] == [len(clouds(d3.paperspace(l.name))) for l in L]
            else 99
        )
        say(far < 0.6, "視窗轉過角度，圈的地方一樣", far)
    return r


if __name__ == "__main__":
    with ProcessPoolExecutor(3) as p:
        r = [x for q in p.map(job, C) for x in q]
    f = R / "edits/01_window/before.dxf"
    d = ezdxf.readfile(f)
    [
        q.dxf.__setattr__("text", "2027-01-05")
        for l in d.layouts
        for e in l.query("INSERT")
        for q in e.attribs
        if q.dxf.tag == "DATE"
    ]
    g = Path(tempfile.mkdtemp()) / "d.dxf"
    d.saveas(g)
    d, out, note = rc.mark(f, g, "1")
    r.append((not out and not note, "只改圖簽的日期，不圈", (out, note)))
    d, out, note = rc.mark(f, f, "1")
    r.append((not out and not note, "兩個檔一樣，不圈", (out, note)))
    t = rc.part(
        "7. 0K+080 右岸高程 12.76 疑為誤記，見 C-02，施工前須複測。",
        "7. 0K+080 右岸高程 13.76 疑為誤記，見 C-02，施工前須複測。",
    )
    r.append(("12.76" in t[0] and "13.76" in t[1], "長的說明，列得出改了哪個字", t))
    for ok, n, m in r:
        print("OK " if ok else "錯 ", n, m if not ok else "")
    print(f"{sum(x[0] for x in r)}/{len(r)}")
    sys.exit(not all(x[0] for x in r))
