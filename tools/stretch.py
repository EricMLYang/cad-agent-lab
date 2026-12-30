"""拉伸：跟 AutoCAD 的 STRETCH 一樣。框裡的端點搬過去，框外的不動；整個在框裡的整個搬；標註重新量、重新畫。cad.py edit 的程式裡這樣用：

    stretch("-0.5,0.95,1.2,1.3", 0, 0.10)                 溝頂往上拉 0.10（模型空間的坐標和單位）
    stretch("-0.5,0.95,1.2,1.3", 0, 0.10, skip="#12A")    #12A 不要動；layer="C-*" 只動這些圖層
    remeasure("#14A,#159")                                自己改過標註的點以後，重新量、重新畫

文字、圓、圖塊看插入點（圓心）在不在框裡。弧只有一頭在框裡就停下來，整個不算，因為不知道你要哪一種弧：把框改大改小，或先 skip。
關掉、凍結、鎖住的圖層不動，會說有幾個。手打數字的標註會提醒你自己改。"""

import fnmatch, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dim_fix  # noqa: F401  載入就會補好 ezdxf 的標註取整
from ezdxf.math import Matrix44, OCSTransform, Vec2, Vec3
from records import Bad

ENDS = {0: 3, 1: 3, 2: 5, 3: 4, 4: 4, 5: 4, 6: 3}  # 每一種標註用到第幾個定義點
AT = "TEXT MTEXT ATTDEF INSERT SHAPE TOLERANCE IMAGE WIPEOUT PDFUNDERLAY DWFUNDERLAY DGNUNDERLAY".split()


AROUND = re.compile(r"(\D*?)(\d+(?:[.,]\d+)?)(\D*)")


def label(e):
    """標註畫面上的那個字。不只一個就不算。"""
    L = [x for x in e.get_geometry_block() or () if x.dxftype() in ("TEXT", "MTEXT")]
    return L[0] if len(L) == 1 else None


def remeasure(e):
    """標註的點改過以後，重新量、重新畫，畫面放回原來那個圖塊。回傳要提醒的話。"""
    o = e.override()
    was = (x := label(e)) and AROUND.fullmatch(x.plain_text())
    kind, dxf = e.dimtype, e.dxf
    if dxf.dimtype & 128 and dxf.hasattr("text_midpoint"):  # 字的位置是人搬過的，照舊
        o.set_location(Vec2(dxf.text_midpoint))
    slant = dxf.get("angle") if dxf.hasattr("angle") else None
    if kind == 1:  # 對齊標註的角度就是兩點的方向
        dxf.angle = (Vec2(dxf.defpoint3) - Vec2(dxf.defpoint2)).angle_deg
    turned = dxf.get("text_rotation") if dxf.hasattr("text_rotation") else None
    if turned == 0:  # 「轉 0 度」是照預設的方向，DWG 轉來的每個標註都寫；ezdxf 會當成「一定要水平」，直的標註字就躺下來
        dxf.discard("text_rotation")
        o = e.override()
    b = e.get_geometry_block()
    if b is None:
        o.render()
    else:
        r = o.get_renderer()
        b.delete_all_entities()
        r.render(b)
        r.finalize()
        if o.dimstyle_attribs:
            o.commit()
    now = (x := label(e)) and AROUND.fullmatch(x.plain_text())
    if was and now and was[1] + was[3] != now[1] + now[3] and dxf.get("text", "") in ("", "<>"):
        t = was[1] + now[2] + was[3]  # 原本畫面上有單位、樣式裡卻沒寫的，照原本的樣子，同一張圖才一致
        if x.dxftype() == "MTEXT":
            x.text = x.text.replace(now[0], t)
        else:
            x.dxf.text = t
    if turned == 0:
        dxf.text_rotation = 0
    if kind == 1:
        dxf.discard("angle") if slant is None else dxf.set("angle", slant)
    n = e.get_measurement()
    if isinstance(n, (int, float)):
        dxf.actual_measurement = n
        t = dxf.get("text", "")
        if o.get("dimlunit", 2) in (3, 4, 5) or o.get("dimalt", 0):
            how = "雙單位" if o.get("dimalt", 0) else "英呎英吋"
            return f"標註 #{dxf.handle} 是{how}的寫法，這裡只會印小數。**印出來的字不能用**，要在 AutoCAD 更新標註（-DIMSTYLE 的 Apply）"
        if t.strip() and "<>" not in t:
            return f"標註 #{dxf.handle} 的字是手打的「{t[:20]}」，現在量起來是 {n * o.get('dimlfac', 1):g}，要自己改"
    return ""


def pull(e, into, d):
    """一個物件。回傳 "拉"、"搬" 或 ""（不在框裡）；不會處理的回 None。"""
    t, dxf = e.dxftype(), e.dxf
    if not hasattr(e, "ocs"):
        return None  # AutoCAD 的表格、別的軟體的物件
    ocs = e.ocs()
    m = Matrix44.translate(*d)
    o = ocs.from_wcs(d) if ocs.transform else d
    out = lambda p: ocs.to_wcs(Vec3(p)) if ocs.transform else Vec3(p)
    said = lambda k, n: "" if not k else "搬" if k == n else "拉"

    def whole(P, what):
        k = sum(map(into, P))
        if 0 < k < len(P):
            raise Bad(
                f'{what} #{dxf.handle} 只有一頭在框裡，不知道要變成哪一種弧，整個沒有動。把框改大改小，或加 skip="#{dxf.handle}"'
            )
        if k:
            e.transform(m)
        return said(k, len(P))

    if t == "LINE":
        k = [into(dxf.start), into(dxf.end)]
        dxf.start, dxf.end = (p + d if q else p for p, q in zip((dxf.start, dxf.end), k))
        return said(sum(k), 2)
    if t == "LWPOLYLINE":
        z = dxf.elevation
        P = list(e.get_points("xyseb"))
        k = [into(out((p[0], p[1], z))) for p in P]
        if any(k):
            e.set_points([(p[0] + o.x, p[1] + o.y, *p[2:]) if q else p for p, q in zip(P, k)], format="xyseb")
        return said(sum(k), len(P))
    if t == "POLYLINE" and (e.is_2d_polyline or e.is_3d_polyline):
        flat = e.is_2d_polyline
        k = [into(out(v.dxf.location) if flat else v.dxf.location) for v in e.vertices]
        for v, q in zip(e.vertices, k):
            if q:
                v.dxf.location = v.dxf.location + (o if flat else d)
        return said(sum(k), len(k))
    if t in ("SOLID", "TRACE", "3DFACE"):
        N = [f"vtx{i}" for i in range(4) if dxf.hasattr(f"vtx{i}")]
        flat = t != "3DFACE"
        k = [into(out(dxf.get(n)) if flat else dxf.get(n)) for n in N]
        for n, q in zip(N, k):
            if q:
                dxf.set(n, dxf.get(n) + (o if flat else d))
        return said(sum(k), len(k))
    if t == "SPLINE":
        C, F = list(e.control_points), list(e.fit_points)
        k = [into(p) for p in (*C, *F)]
        if any(k):
            e.control_points = [Vec3(p) + d if into(p) else p for p in C]
            e.fit_points = [Vec3(p) + d if into(p) else p for p in F]
        return said(sum(k), len(k))
    if t == "LEADER":
        k = [into(p) for p in e.vertices]
        e.vertices = [Vec3(p) + d if q else p for p, q in zip(e.vertices, k)]
        return said(sum(k), len(k))
    if t == "ARC":
        return whole([e.start_point, e.end_point], "弧")
    if t == "ELLIPSE":
        round_ = abs(abs(dxf.end_param - dxf.start_param) - 6.283185307) < 1e-6
        return whole([dxf.center] if round_ else [e.start_point, e.end_point], "橢圓弧")
    if t == "CIRCLE":
        return whole([out(dxf.center)], "圓")
    if t == "POINT":
        return whole([dxf.location], "點")
    if t in ("XLINE", "RAY"):
        return whole([dxf.start], "線")
    if t in AT and dxf.hasattr("insert"):
        flat = t not in ("MTEXT", "IMAGE", "WIPEOUT", "TOLERANCE")  # 這幾種存的是世界坐標
        return whole([out(dxf.insert) if flat else dxf.insert], t)
    if t in ("HATCH", "MPOLYGON"):
        return _hatch(e, into, d, m, o, out, said)
    if t in ("DIMENSION", "ARC_DIMENSION", "LARGE_RADIAL_DIMENSION"):
        N = [
            n for i in range(1, ENDS.get(e.dimtype, 3) + 1) if dxf.hasattr(n := "defpoint" + (str(i) if i > 1 else ""))
        ]
        N = [n for n in N if e.dimtype not in (3, 4) or n in ("defpoint", "defpoint4")]
        k = [into(dxf.get(n)) for n in N]
        if all(k):
            e.transform(m)
        elif any(k):
            mid = into(out(dxf.text_midpoint)) if dxf.hasattr("text_midpoint") else False
            for n, q in zip(N, k):
                if q:
                    dxf.set(n, dxf.get(n) + d)
            if mid and dxf.dimtype & 128:
                dxf.text_midpoint = dxf.text_midpoint + o
            return "拉", remeasure(e)
        return said(sum(k), len(k))
    if t in ("MULTILEADER", "MLEADER"):
        return _mleader(e, into, d, m, said)
    return None


def _hatch(e, into, d, m, o, out, said):
    z = e.dxf.elevation.z if e.dxf.hasattr("elevation") else 0
    at = lambda p: into(out((p[0], p[1], z)))
    P = []
    for p in e.paths:
        if hasattr(p, "vertices") and not hasattr(p, "edges"):
            P += [at(v) for v in p.vertices]
        else:
            for g in p.edges:
                P += [
                    at(q) for q in (g.control_points if hasattr(g, "control_points") else (g.start_point, g.end_point))
                ]
    if P and all(P):
        e.transform(m)
        return "搬"
    if not any(P):
        return ""
    move = OCSTransform(e.dxf.extrusion, m)
    for p in e.paths:
        if hasattr(p, "vertices") and not hasattr(p, "edges"):
            p.vertices = [(v[0] + o.x, v[1] + o.y, *v[2:]) if at(v) else v for v in p.vertices]
            continue
        for g in p.edges:
            if hasattr(g, "control_points"):
                g.control_points = [Vec2(q) + Vec2(o) if at(q) else q for q in g.control_points]
                g.fit_points = [Vec2(q) + Vec2(o) if at(q) else q for q in g.fit_points]
            elif type(g).__name__ == "LineEdge":
                g.start, g.end = (Vec2(q) + Vec2(o) if at(q) else q for q in (g.start, g.end))
            elif (k := at(g.start_point) + at(g.end_point)) == 2:
                g.transform(move, z)
            elif k:
                raise Bad(
                    f'填充 #{e.dxf.handle} 的邊界有一段弧只有一頭在框裡，整個沒有動。把框改大改小，或加 skip="#{e.dxf.handle}"'
                )
    return "拉"


def _mleader(e, into, d, m, said):
    c = e.context
    V = [v for a in c.leaders for l in a.lines for v in l.vertices]
    body = c.mtext or c.block
    k, home = [into(v) for v in V], into(body.insert if body else c.base_point)
    if all(k) and home:
        e.transform(m)
        return "搬"
    if not any(k) and not home:
        return ""
    for a in c.leaders:
        for l in a.lines:
            l.vertices = [v + d if into(v) else v for v in l.vertices]
        if home:
            a.last_leader_point = a.last_leader_point + d
    if home:
        from ezdxf.math.transformtools import WCSTransform

        c.base_point = c.base_point + d
        c.plane_origin = c.plane_origin + d
        if body:
            body.transform(WCSTransform(m))
    return "拉"


def stretch(doc, path, find, notes):
    """改圖的程式裡用的 stretch(框, 往右, 往上)。find(編號) → 物件；notes 是要說給人聽的話。"""

    def go(box, dx=0.0, dy=0.0, layer=None, skip=""):
        b = [float(v) for v in (re.split(r"[,、\s]+", box.strip()) if isinstance(box, str) else box)]
        if len(b) != 4:
            raise Bad("框要四個數字：左, 下, 右, 上")
        x0, x1, y0, y1 = min(b[0], b[2]), max(b[0], b[2]), min(b[1], b[3]), max(b[1], b[3])
        into = lambda p: x0 <= p[0] <= x1 and y0 <= p[1] <= y1
        d = Vec3(dx, dy, 0)
        if not d.magnitude:
            raise Bad("往右、往上都是 0，沒有要拉")
        off = {find(t).dxf.handle for t in re.split(r"[,、\s]+", skip.strip()) if t}
        shut = {l.dxf.name.lower() for l in doc.layers if l.is_off() or l.is_frozen() or l.is_locked()}
        done, still, odd = {"拉": [], "搬": []}, [], []
        for e in list(doc.modelspace()):
            h, l = e.dxf.handle, e.dxf.layer
            if h in off or layer and not fnmatch.fnmatch(l.lower(), layer.lower()):
                continue
            if l.lower() in shut:
                still.append(h)
                continue
            r = pull(e, into, d)
            if isinstance(r, tuple):
                r, say = r
                if say:
                    notes.append(say)
            if r is None:
                odd.append(h)
            elif r:
                done[r].append(h)
        if not any(done.values()):
            raise Bad(f"框 {x0:g},{y0:g},{x1:g},{y1:g} 裡沒有東西可以拉。坐標用 find、what 或 look 看")
        tell = lambda L: "、".join(f"#{h}" for h in L[:12]) + (f" 等 {len(L)} 個" if len(L) > 12 else "")
        notes.append(
            "；".join(f"{'拉長縮短' if k == '拉' else '整個搬'} {len(L)} 個：{tell(L)}" for k, L in done.items() if L)
        )
        from read import Reader

        near = {
            r["handle"]: r["kind"]
            for r in Reader(path).rows(
                "space = 'Model' and parent is null and x0 <= ? and x1 >= ? and y0 <= ? and y1 >= ?", x1, x0, y1, y0
            )
        }
        had = {*done["拉"], *done["搬"]}
        if L := [h for h in still if h in near]:
            notes.append(f"**關掉、凍結或鎖住的圖層上還有 {len(L)} 個在框裡，沒有動**：{tell(L)}")
        if L := [h for h, k in near.items() if k == "INSERT" and h not in had and h not in off and h not in still]:
            notes.append(f"圖塊有畫到框裡，但插入點在框外，沒有動：{tell(L)}")
        if L := [h for h in odd if h in near]:
            notes.append(f"**這幾個不會拉，要自己改**：{'、'.join(f'#{h}（{near[h]}）' for h in L[:12])}")
        return done

    return go
