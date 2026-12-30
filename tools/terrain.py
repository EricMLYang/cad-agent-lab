"""地形：測點連成三角網，內插高程，畫等高線、現況地面線、整地的坡頂坡趾，算土方。單位公尺，線性內插，測量範圍外給 nan，不外插。
from terrain import Ground
G = Ground.load("topo.csv")                      # CSV 要有 x、y、z（或 E、N、高程）；DXF 讀有高程的點、圖塊和等高線
G.odd()                                          # 跟四周差太多的測點 [(x, y, z, 四周內插)]：可能是誤測，寫在圖上請人複測，不要自己改
G.z(x, y)；G.along([(x0, y0), (x1, y1)])          # 高程；沿線 [(距離, 高程)]，可以直接給 kit.profile 的 ground
G.draw(D, v, .5, 2.5, inside=基地邊界)            # 等高線（帶高程）和計曲線的數字
edge = G.platform(D, 四角, 106.0, 1.0, 1.5)       # 平台、坡頂坡趾線、示坡線；1.0、1.5 是每升降 1 m 的水平距離。回傳坡腳圍起來的範圍
G.volume(四角, 106.0, 1.0, 1.5)                   # （挖方, 填方）m³，沒算鬆方和壓實"""

import csv, io, math, re
from pathlib import Path
import numpy as np, shapely
from scipy.spatial import Delaunay
from shapely.geometry import LineString, Polygon
from records import wording

HEAD = {
    "x": r"x|e|東.*|橫坐標|e.?坐標|東坐標",
    "y": r"y|n|北.*|縱坐標|n.?坐標|北坐標",
    "z": r"z|h|el\.?|elev.*|高程|標高|地面高.*",
}


class Ground:
    def __init__(s, P, reach=None):
        """P：每列 x、y、z。reach：三角形的邊最長多少，太長的不算（測區邊緣又長又扁的）；不給就用中位數的 8 倍。"""
        P = np.asarray(P, float)[:, :3]
        P = P[np.isfinite(P).all(1)]
        _, i = np.unique(P[:, :2].round(3), axis=0, return_index=True)
        s.twice = len(P) - len(i)
        s.P = P = P[np.sort(i)]
        s.o = P[:, :2].mean(0)
        s.Q = P[:, :2] - s.o
        s.D = Delaunay(s.Q)
        T = s.D.simplices
        L = np.stack([np.hypot(*(s.Q[T[:, a]] - s.Q[T[:, b]]).T) for a, b in ((0, 1), (1, 2), (2, 0))]).max(0)
        s.ok = L <= (reach or 8 * np.median(L))
        s.T = T[s.ok]  # 先減掉中心，TWD97 的大數字才不會吃掉精度

    @classmethod
    def load(c, f, **k):
        if Path(f).suffix.lower() in (".dxf", ".dwg"):
            return c(from_dxf(f), **k)
        R = list(csv.reader(io.StringIO(wording(f))))
        H = [h.strip().lower() for h in R[0]]
        col = [next((i for i, h in enumerate(H) if re.fullmatch(HEAD[a], h)), None) for a in "xyz"]
        if None in col:
            raise ValueError(f"{f} 找不到 x、y、z 欄，標題是 {R[0]}")
        return c([[float(r[i]) for i in col] for r in R[1:] if r and all(r[i].strip() for i in col)], **k)

    def z(s, x, y):
        q = np.stack(np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float)), -1)
        one = q.ndim == 1
        q = np.atleast_2d(q) - s.o
        i = s.D.find_simplex(q, tol=1e-9)
        M = s.D.transform[i]
        b = np.einsum("nij,nj->ni", M[:, :2], q - M[:, 2])
        b = np.c_[b, 1 - b.sum(1)]
        z = np.where((i >= 0) & s.ok[i], (b * s.P[s.D.simplices[i], 2]).sum(1), np.nan)
        return float(z[0]) if one else z

    def along(s, line):
        """沿線的地面：每跨過一條三角形的邊就取一點，所以跟三角網完全一致。"""
        A = np.unique(np.sort(np.concatenate([s.T[:, [0, 1]], s.T[:, [1, 2]], s.T[:, [2, 0]]]), 1), axis=0)
        a, b = s.Q[A[:, 0]], s.Q[A[:, 1]]
        out = []
        far = 0
        R = [np.array(p[:2], float) for p in getattr(line, "coords", line)]
        for p, q in zip(R, R[1:]):
            n = math.dist(p, q)
            d, e = q - p, b - a
            c = d[0] * e[:, 1] - d[1] * e[:, 0]
            w = a - (p - s.o)
            g = np.abs(c) > 1e-12
            t = (w[g, 0] * e[g, 1] - w[g, 1] * e[g, 0]) / c[g]
            u = (w[g, 0] * d[1] - w[g, 1] * d[0]) / c[g]
            t = np.unique(np.r_[0, t[(t > 0) & (t < 1) & (u >= 0) & (u <= 1)], 1].round(9))
            X = p + t[:, None] * d
            out += list(zip((far + t * n).tolist(), np.atleast_1d(s.z(X[:, 0], X[:, 1])).tolist()))
            far += n
        return [r for i, r in enumerate(out) if r[1] == r[1] and (not i or r[0] - out[i - 1][0] > 1e-6)]

    def miss(s):
        """每個測點用四周的點配一個平面，回傳平面在那裡的高程；測區邊上的點一側沒有鄰居，不猜。"""
        nb = [set() for _ in s.P]
        [nb[a].update((b, c)) or nb[b].update((a, c)) or nb[c].update((a, b)) for a, b, c in s.T.tolist()]
        r = np.full(len(s.P), np.nan)
        for i, n in enumerate(nb):
            if len(n) < 4:
                continue
            n = sorted(n)
            t = np.sort(np.arctan2(*(s.Q[n] - s.Q[i]).T))
            if np.diff(np.r_[t, t[0] + 2 * math.pi]).max() < math.pi - 0.2:
                r[i] = np.linalg.lstsq(np.c_[s.Q[n] - s.Q[i], np.ones(len(n))], s.P[n, 2], rcond=None)[0][2]
        return r

    def odd(s, k=6, least=0.3, most=20):
        """跟四周差太多的測點，最離譜的先挑出來、拿掉再看，免得連累鄰居。擋土牆、坎邊也會被列，所以只說可疑。"""
        out, g = [], s
        while len(out) < most:
            r = g.miss()
            d = np.abs(g.P[:, 2] - r)
            if np.isnan(d).all() or np.nanmax(d) <= max(least, k * np.nanmedian(d)):
                break
            i = int(np.nanargmax(d))
            out.append((*map(float, g.P[i]), round(float(r[i]), 2)))
            g = Ground(np.delete(g.P, i, 0))
        return out

    def contours(s, step):
        """[(高程, [(x, y)…])]，三角網上的直線段，不磨圓：磨圓會讓等高線互相碰到，也跟斷面對不起來。"""
        out = []
        Z = s.P[:, 2]
        T = s.T
        for n in range(math.ceil(Z.min() / step - 1e-9), math.floor(Z.max() / step + 1e-9) + 1):
            z = n * step
            V = np.where(np.abs(Z - z) < 1e-7, z + 1e-6, Z) - z
            hit = T[(V[T].min(1) < 0) & (V[T].max(1) > 0)]
            nb, pt = {}, {}
            for t in hit.tolist():
                e = [(min(a, b), max(a, b)) for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])) if V[a] * V[b] < 0]
                for a, b in e:
                    pt[a, b] = s.P[a, :2] + V[a] / (V[a] - V[b]) * (s.P[b, :2] - s.P[a, :2])
                nb.setdefault(e[0], []).append(e[1])
                nb.setdefault(e[1], []).append(e[0])
            left = dict.fromkeys(nb)
            while left:
                p = [next((k for k in left if len(nb[k]) == 1), next(iter(left)))]
                del left[p[0]]
                while (m := next((q for q in nb[p[-1]] if q in left), None)) is not None:
                    p.append(m)
                    del left[m]
                if len(p) > 2 and p[0] in nb[p[-1]]:
                    p.append(p[0])  # 封閉的（山頭、窪地）
                if len(p) > 1:
                    out.append((round(z, 6), [tuple(map(float, pt[k])) for k in p]))
        return out

    def draw(s, D, v, step=0.5, major=2.5, inside=None, every=110, h=2.2):
        """等高線畫在模型空間，帶高程；計曲線每隔 every mm（紙上）標一次，字順著線走。計曲線太少就每條都標。"""
        big = lambda z: abs(z / major - round(z / major)) < 1e-6
        C = []
        k = v.k
        a0, b0, a1, b1 = v.win
        W = Polygon(
            [
                tuple(v.back(p))
                for p in (
                    (a0 + 7 * k, b0 + 4 * k),
                    (a1 - 7 * k, b0 + 4 * k),
                    (a1 - 7 * k, b1 - 4 * k),
                    (a0 + 7 * k, b1 - 4 * k),
                )
            ]
        )
        W = W.intersection(Polygon(inside).buffer(-4 * k)) if inside is not None else W
        dec = max(0, len(f"{step:g}".partition(".")[2]))
        seen = []
        for z, p in s.contours(step):
            D.pl(p, "C-TOPO-MAJR" if big(z) else "C-TOPO", elevation=z)
            C.append((z, LineString(p)))
        few = sum(big(z) and g.intersects(W) for z, g in C) < 3
        for z, g in sorted(C, key=lambda c: (not big(c[0]), c[0])):
            if not (big(z) or few):
                continue
            for q in shapely.get_parts(g.intersection(W)):
                if q.geom_type != "LineString" or q.length < 16 * k:
                    continue
                for i in range(max(1, int(q.length / k // every))):
                    n = max(1, int(q.length / k // every))
                    at = q.length * (i + 0.5) / n
                    c = q.interpolate(at)
                    if any(c.distance(o) < 9 * k for o in seen):
                        continue  # 陡的地方等高線很密，字會疊在一起
                    a, b = q.interpolate(at - 3 * k), q.interpolate(at + 3 * k)
                    seen.append(c)
                    v.label(
                        f"{z:.{dec}f}",
                        (c.x, c.y),
                        h,
                        math.degrees(math.atan2(b.y - a.y, b.x - a.x)),
                        layer="C-TOPO-TEXT",
                    )
        return C

    def slope(s, corners, z0, cut, fill, step=0.5, far=60):
        """平台邊每一點往外找坡面接到原地形的地方：[(邊上的點, 往外的方向, 是挖方嗎, 水平距離, 接到的點)]。凸角用放射狀，所以坡腳轉角是圓的。"""
        p = Polygon(corners)
        p = shapely.geometry.polygon.orient(p)
        c = list(p.exterior.coords)[:-1]
        E = []
        for i, a in enumerate(c):
            b, d = c[(i + 1) % len(c)], c[(i + 2) % len(c)]
            n = math.dist(a, b)
            ux, uy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
            m = max(1, round(n / step))
            E += [((a[0] + ux * n * j / m, a[1] + uy * n * j / m), (uy, -ux)) for j in range(m + 1)]
            t0, t1 = math.atan2(-ux, uy), math.atan2(-(d[0] - b[0]), d[1] - b[1])
            turn = (t1 - t0) % (2 * math.pi)
            E += (
                [(b, (math.cos(t0 + turn * j / 10), math.sin(t0 + turn * j / 10))) for j in range(1, 10)]
                if turn < math.pi
                else []
            )
        out = []
        R = np.arange(0, far + 0.1, 0.1)
        for e, n in E:
            g = s.z(e[0] + n[0] * R, e[1] + n[1] * R)
            up = g[0] > z0
            f = (g - z0 - R / cut) if up else (z0 - R / fill - g)
            i = next((i for i in range(len(R)) if not f[i] > 0), None)
            if i is None or f[i] != f[i]:
                out.append((e, n, up, math.nan, (math.nan, math.nan)))
                continue
            d = 0.0 if i == 0 else float(R[i - 1] + 0.1 * f[i - 1] / (f[i - 1] - f[i]))
            out.append((e, n, up, d, (e[0] + n[0] * d, e[1] + n[1] * d)))
        return out

    def platform(s, D, corners, z0, cut=1.0, fill=1.5, inside=None, gap=None):
        """畫平台邊、坡頂線、坡趾線、示坡線（從高往低，一長一短）。接不到原地形、超出基地都會說。"""
        R = s.slope(corners, z0, cut, fill)
        lost = sum(r[3] != r[3] for r in R)
        R = [r for r in R if r[3] == r[3]]
        D.pl(corners, "C-GRAD", True)
        lost and print(f"坡面有 {lost} 處接不到原地形（超出測量範圍），那一段沒畫")
        i0 = next((i for i in range(len(R)) if R[i][2] != R[i - 1][2]), 0)
        run = [R[i0:][0]] if R else []
        ring = R[i0:] + R[:i0]
        same = len({r[2] for r in R}) < 2
        run = []
        for r in [*ring, None]:
            if r is None or run and r[2] != run[-1][2]:
                len(run) > 1 and D.pl([q[4] for q in run], "C-GRAD", same and not lost)
                run = []
            if r:
                run.append(r)
        last = None
        n = 0
        gap = gap or max(0.8, math.sqrt(Polygon(corners).area) / 30)
        for e, u, up, d, p in ring:
            m = (e[0] + u[0] * d * 0.6, e[1] + u[1] * d * 0.6)
            if d < 0.25 or last and math.dist(m, last) < gap:
                continue
            last = m
            n += 1
            a, b = (p, e) if up else (e, p)
            f = 1 if n % 2 else 0.45
            D.ln(a, (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), "C-SLOP")
        foot = Polygon([r[4] for r in ring]).buffer(0).union(Polygon(corners)) if len(ring) > 2 else Polygon(corners)
        if inside is not None and (o := foot.difference(Polygon(inside))).area > 0.01:
            print(
                f"坡腳超出基地 {o.area:.1f} m²，最遠 {max(Polygon(inside).distance(shapely.Point(p)) for q in shapely.get_parts(o) for p in q.exterior.coords):.2f} m"
            )
        return foot

    def volume(s, corners, z0, cut=1.0, fill=1.5, cell=None):
        """（挖方, 填方）m³。平台外照坡度往外接；用小格子加總。測量範圍外的格子不算，碰到會說。"""
        p = Polygon(corners)
        h = max(abs(np.nanmax(s.P[:, 2]) - z0), abs(z0 - np.nanmin(s.P[:, 2]))) * max(cut, fill)
        x0, y0, x1, y1 = p.buffer(h).bounds
        c = cell or max(0.1, math.sqrt((x1 - x0) * (y1 - y0) / 4e5))
        X, Y = (q.ravel() for q in np.meshgrid(np.arange(x0 + c / 2, x1, c), np.arange(y0 + c / 2, y1, c)))
        d = shapely.distance(p, shapely.points(X, Y))
        g = s.z(X, Y)
        if np.isnan(g[d < c]).any():
            print("平台有一部分在測量範圍外，土方少算了")
        a, b = np.nan_to_num(g - z0 - d / cut, nan=0), np.nan_to_num(z0 - d / fill - g, nan=0)
        return float(a[a > 0].sum() * c * c), float(b[b > 0].sum() * c * c)


def from_dxf(f):
    """有高程的點、圖塊、等高線、3D 線。都沒有才用寫著數字的字，位置是字的插入點，會差一點。"""
    import xrefs

    d = xrefs.open_ref(Path(f))
    m = d.modelspace()
    P = [e.dxf.location for e in m.query("POINT")] + [e.dxf.insert for e in m.query("INSERT")]
    P = [(p.x, p.y, p.z) for p in P if abs(p.z) > 1e-6]
    for e in m.query("LWPOLYLINE"):
        P += [(x, y, e.dxf.elevation) for x, y in e.get_points("xy")] if abs(e.dxf.get("elevation", 0)) > 1e-6 else []
    for e in m.query("POLYLINE"):
        P += [(q.x, q.y, q.z) for q in e.points() if abs(q.z) > 1e-6]
    if len(P) < 3:
        P = [
            (e.dxf.insert.x, e.dxf.insert.y, float(e.dxf.text))
            for e in m.query("TEXT")
            if re.fullmatch(r"\s*\d{1,4}\.\d{1,3}\s*", e.dxf.text)
        ]
        print(f"{Path(f).name} 的點沒有高程，改用圖上 {len(P)} 個數字，位置是字的插入點，會差一點")
    return P
