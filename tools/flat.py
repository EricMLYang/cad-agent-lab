"""把一張圖攤平成線段、文字和圓弧，按圖層分開，圖塊裡面的也算。底圖判讀和碰撞檢查共用。
圖塊只拆一次，之後用矩陣搬位置，三十萬個物件約十秒。"""

import math
from collections import Counter, defaultdict
import numpy as np
from ezdxf.path import from_hatch, make_path
from handoff_check import hidden, layer_of, unknown, words


class Bag:
    """seg：{圖層: [(線段 n×4, 屬於哪個物件)]}；txt：(圖層, x, y, 字高, 內容, 物件)，x、y 是插入點；box：(圖層, 字的中心 x、y, 往右的半寬 x、y, 往上的半高 x、y)；arc：(圖層, 半徑, 角度, 圓心 x, y)；n：{(圖層, 種類): 個數}。"""

    def __init__(self):
        self.seg = defaultdict(list)
        self.txt = []
        self.arc = []
        self.n = Counter()
        self.box = []

    def lines(self, layer):
        S = [s for s, _ in self.seg.get(layer, [])]
        return np.concatenate(S) if S else np.zeros((0, 4))

    def owners(self, layer):
        return [h for s, h in self.seg.get(layer, []) for _ in range(len(s))]


def chain(P):
    P = np.asarray(P, float).reshape(-1, 2)
    return np.hstack([P[:-1], P[1:]])


def bend(cx, cy, r, a, b):
    t = np.radians(np.linspace(a, b, max(3, math.ceil((b - a) / 15) + 1)))
    return chain(np.c_[cx + r * np.cos(t), cy + r * np.sin(t)])


def shape(e, t):
    """一個物件的線段。"""
    d = e.dxf
    if t == "LINE":
        return np.array([[d.start.x, d.start.y, d.end.x, d.end.y]])
    flip = d.hasattr("extrusion") and d.extrusion.z < 0
    if t in ("ARC", "CIRCLE") and not flip:
        a, b = (0, 360) if t == "CIRCLE" else (d.start_angle, d.end_angle)
        return bend(d.center.x, d.center.y, d.radius, a, b if b > a else b + 360)
    if t == "LWPOLYLINE" and not flip:
        P = np.array(e.get_points("xyb"), float).reshape(-1, 3)
        if len(P) and not P[:, 2].any():
            P = P[:, :2]
            return chain(np.vstack([P, P[:1]]) if e.closed else P)
    if t in ("SOLID", "TRACE", "3DFACE"):
        v = [d.get(f"vtx{i}") for i in (0, 1, 3, 2, 0) if d.hasattr(f"vtx{i}")]
        return chain([(p.x, p.y) for p in v])
    if t == "LEADER":
        return chain([(p[0], p[1]) for p in e.vertices])
    paths = (
        list(from_hatch(e))
        if t in ("HATCH", "MPOLYGON")
        else [make_path(e)]
        if t in ("ARC", "CIRCLE", "LWPOLYLINE", "POLYLINE", "ELLIPSE", "SPLINE")
        else []
    )
    out = []
    for p in paths:
        c = [(v.x, v.y) for v in p.control_vertices()]
        w = max((max(x) - min(x) for x in zip(*c)), default=0)
        out.append(chain([(v.x, v.y) for v in p.flattening(max(w / 200, 1e-6))]))
    return np.concatenate(out) if out else np.zeros((0, 4))


def quad(l, e):
    x, y, w, h, r = words(e)[-1]
    c, s = math.cos(r), math.sin(r)
    return l, x, y, w * c, w * s, -h * s, h * c


def flat(doc, ents):
    cache = {}

    def bag(ents, top):
        B = Bag()

        def add(name, m, lay, h):
            """把圖塊的內容搬過來；畫在 0 層的跟著圖塊的圖層。"""
            b = cache.get(name)
            if b is None:
                cache[name] = Bag()
                b = cache[name] = bag(doc.blocks.get(name) or [], False)
            o = m.transform((0, 0, 0))
            x, y = m.transform((1, 0, 0)) - o, m.transform((0, 1, 0)) - o
            A = np.array([[x.x, x.y], [y.x, y.y]])
            O = np.array([o.x, o.y])
            sx, sy = math.hypot(x.x, x.y), math.hypot(y.x, y.y)
            L = lambda l: lay if l == "0" else l
            for l, S in b.seg.items():
                S = np.concatenate([s for s, _ in S])
                B.seg[L(l)].append((np.hstack([S[:, :2] @ A + O, S[:, 2:] @ A + O]), h))
            for l, u, v, k, s, _ in b.txt:
                p = np.array([u, v]) @ A + O
                B.txt.append((L(l), p[0], p[1], k * sy, s, h))
            for l, *q in b.box:
                P = np.array(q).reshape(3, 2) @ A
                P[0] += O
                B.box.append((L(l), *P.ravel()))
            B.arc += [(L(l), r * sx, a, *(np.array([u, v]) @ A + O)) for l, r, a, u, v in b.arc]
            for (l, t), n in b.n.items():
                B.n[(L(l), t)] += n

        for e in ents:
            t = e.dxftype()
            lay = layer_of(e)
            h = e.dxf.handle if top and hasattr(e, "dxf") else None
            if t in ("ATTDEF", "VIEWPORT", "SEQEND") or hidden(e):
                continue
            B.n[(lay, "不認得" if unknown(e) and t != "ACAD_TABLE" else t)] += 1
            try:
                if t == "INSERT":
                    for i in e.multi_insert() if e.mcount > 1 else [e]:
                        add(i.dxf.name, i.matrix44(), lay, h)
                    B.txt += [
                        (
                            layer_of(a) if layer_of(a) != "0" else lay,
                            a.dxf.insert.x,
                            a.dxf.insert.y,
                            a.dxf.height,
                            a.dxf.text.strip(),
                            h,
                        )
                        for a in e.attribs
                        if a.dxf.text.strip()
                    ]
                    B.box += [
                        quad(layer_of(a) if layer_of(a) != "0" else lay, a) for a in e.attribs if a.dxf.text.strip()
                    ]
                elif t == "DIMENSION":
                    if e.dxf.get("geometry") in doc.blocks:
                        add(e.dxf.geometry, IDENT, lay, h)
                elif t == "ACAD_TABLE":  # 自己帶著一份畫好的圖塊
                    if hasattr(e, "get_block_name") and e.get_block_name() in doc.blocks:
                        add(e.get_block_name(), Matrix44.translate(*e.get_insert_location()), lay, h)
                elif t in ("TEXT", "MTEXT"):
                    s = (e.plain_text() if t == "MTEXT" else e.dxf.text).strip()
                    p = e.dxf.insert
                    if (
                        t == "TEXT"
                        and (e.dxf.get("halign", 0) or e.dxf.get("valign", 0))
                        and e.dxf.hasattr("align_point")
                    ):
                        p = e.dxf.align_point
                    if s:
                        B.txt.append((lay, p.x, p.y, e.dxf.char_height if t == "MTEXT" else e.dxf.height, s, h))
                        B.box.append(quad(lay, e))
                elif t == "MULTILEADER":
                    c = e.context
                    S = [
                        chain([(v.x, v.y) for v in [*l.vertices, r.last_leader_point] if v is not None])
                        for r in c.leaders
                        for l in r.lines
                    ]
                    if S:
                        B.seg[lay].append((np.concatenate(S), h))
                    if c.mtext and c.mtext.default_content:
                        B.txt.append(
                            (
                                lay,
                                c.mtext.insert.x,
                                c.mtext.insert.y,
                                c.char_height,
                                c.mtext.default_content.replace("\\P", "\n").strip(),
                                h,
                            )
                        )
                elif t != "POINT" and not unknown(e):
                    S = shape(e, t)
                    if len(S):
                        B.seg[lay].append((S, h))
                    if t == "ARC":
                        B.arc.append(
                            (
                                lay,
                                e.dxf.radius,
                                (e.dxf.end_angle - e.dxf.start_angle) % 360,
                                e.dxf.center.x,
                                e.dxf.center.y,
                            )
                        )
            except (ValueError, TypeError, AttributeError, KeyError, IndexError, ZeroDivisionError):
                B.n[(lay, "壞掉的 " + t)] += 1
        return B

    return bag(ents, True)


from ezdxf.math import Matrix44

IDENT = Matrix44()
