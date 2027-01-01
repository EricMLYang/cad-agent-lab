"""ezdxf 1.4.5 轉圖的七個毛病在這裡補，preview.py 和 review_page.py 共用。
1. 視埠裡的線型比例算反，虛線會密到像實線。
2. 文字的遮罩（跟背景同色）完全不畫，圖上會看到線穿過字，AutoCAD 裡其實不會。
3. 圖塊（包括外部參照）所在的圖層凍結時，應該整塊看不到，它照樣畫。只是關閉的話，塊裡別層的東西本來就還在。
4. 填充線的起點它會加一點亂數，同一張圖每次轉出來都差一點點，沒辦法拿畫面證明「別的都沒動」。
5. 填色時哪個圈是洞，它只比外框，「配置」「西側」「圓」的口會整個塗黑。
6. 每一個視埠都把整個模型空間重畫一次，框外看不到的也畫。大樓圖一張圖紙十幾個視埠，要等好幾分鐘。
7. 同時查圖、畫圖的時候，兩邊第一次用到同一個字，字型只讀到一半就拿去用，偶爾會當掉。"""

import copy, functools, math, threading
import numpy as np
import shapely
from ezdxf import bbox, npshapes
from ezdxf.addons.drawing.frontend import UniversalFrontend
from ezdxf.addons.drawing.pipeline import RenderPipeline2d
from ezdxf.colors import aci2rgb
from ezdxf.fonts.ttfonts import TTFontRenderer
from ezdxf.math import Vec2
from ezdxf.render import hatching
from handoff_check import words

hatching._jiggle_factor = lambda: 0.0006  # 原本是 0.0003 到 0.001 的亂數
FONT = threading.RLock()


def alone(name, seen=None):
    """第一次讀這個字的時候只准一個人讀；讀過的字不用等。"""
    old = getattr(TTFontRenderer, name)

    @functools.wraps(old)
    def f(self, *a, **k):
        if seen and a and a[0] in getattr(self, seen, ()):
            return old(self, *a, **k)
        with FONT:
            return old(self, *a, **k)

    setattr(TTFontRenderer, name, f)


alone("__init__")
alone("get_glyph_path", "_glyph_path_cache")
alone("get_glyph_width", "_glyph_width_cache")


def orient(paths):
    """每一個圈真的算它在幾個圈裡面，單數層的是洞，轉成順時針。"""
    P = npshapes.single_paths(paths)
    if len(P) < 2:
        return paths
    V = [p.np_vertices() for p in P]
    B = np.array([[*v.min(0), *v.max(0)] for v in V])
    size = (B[:, 2] - B[:, 0]) * (B[:, 3] - B[:, 1])
    deep = np.zeros(len(P), int)
    for j, v in enumerate(V):
        b = B[j]
        near = np.flatnonzero((B[:, :2] >= b[:2]).all(1) & (B[:, 2:] <= b[2:]).all(1) & (size < size[j]))
        if len(near) and len(v) > 2:
            ring = shapely.polygons(v)
            shapely.prepare(ring)
            for i in near:
                x, y = V[i][:40].T
                deep[i] += shapely.contains_xy(ring, x, y).sum() > (~shapely.intersects_xy(ring, x, y)).sum()
    return [p.clockwise() if d % 2 else p.counter_clockwise() for p, d in zip(P, deep)]


npshapes.orient_paths = orient


EVERYWHERE = (-math.inf, -math.inf, math.inf, math.inf)


def union(B):
    """好幾個外框合起來。一個都沒有是 None（什麼都不畫），有一個說不準就是說不準。"""
    B = [b for b in B if b is not None]
    return (min(b[0] for b in B), min(b[1] for b in B), max(b[2] for b in B), max(b[3] for b in B)) if B else None


def content(doc, name):
    """圖塊裡的東西最遠畫到哪，用圖塊自己的坐標。一個圖塊只算一次：插了幾千次的，不用每一次都拆開來量。"""
    got = doc.__dict__.setdefault("_contents", {})
    if name not in got:
        got[name] = EVERYWHERE  # 圖塊裡又放了自己：說不準
        got[name] = union(extent(x) for x in doc.blocks[name])
    return got[name]


def extent(e):
    """一個物件最遠畫到哪：(左, 下, 右, 上)，寧可大不要小。說不準的回整個平面，就是一定要畫。"""
    t = e.dxftype()
    try:
        if t == "LINE":
            (a, b, _), (c, d, _) = e.dxf.start, e.dxf.end
            return min(a, c), min(b, d), max(a, c), max(b, d)
        if t in ("CIRCLE", "ARC") and tuple(e.dxf.extrusion) == (0, 0, 1):
            (x, y, _), r = e.dxf.center, 1.001 * abs(e.dxf.radius)  # 畫的時候是用曲線去湊的，會凸出去萬分之三
            return x - r, y - r, x + r, y + r
        if t == "LWPOLYLINE" and tuple(e.dxf.extrusion) == (0, 0, 1) and len(e):
            P = np.array(e.get_points("xyseb"))
            far = np.hypot(*(np.roll(P[:, :2], -1, 0) - P[:, :2]).T) * abs(P[:, 4]) / 2  # 弧最多鼓出去這麼遠
            m = 1.001 * far.max() + max(e.dxf.get("const_width", 0), P[:, 2:4].max()) / 2
            (x0, y0), (x1, y1) = P[:, :2].min(0) - m, P[:, :2].max(0) + m
            return float(x0), float(y0), float(x1), float(y1)
        if t == "INSERT" and e.mcount == 1 and e.dxf.name in e.doc.blocks:
            b = content(e.doc, e.dxf.name)
            if b and not all(map(math.isfinite, b)):
                return EVERYWHERE
            C = (
                [(p.x, p.y) for p in e.matrix44().transform_vertices([(x, y, 0) for x in b[::2] for y in b[1::2]])]
                if b
                else []
            )
            return union([*((x, y, x, y) for x, y in C), *map(extent, e.attribs)]) or EVERYWHERE
        if t in ("TEXT", "MTEXT", "ATTRIB") and tuple(e.dxf.extrusion) == (0, 0, 1):
            _, h, _, (x, y, w, k, _) = words(e)  # 字寬是用估的，所以四邊各放大一倍再多兩個字高
            r = 2 * math.hypot(w, k) + 2 * h
            return x - r, y - r, x + r, y + r
        b = bbox.extents((e,), fast=True)
        if b.has_data:
            m = 0.01 * max(b.size.x, b.size.y)
            return b.extmin.x - m, b.extmin.y - m, b.extmax.x + m, b.extmax.y + m
    except Exception:
        pass
    return EVERYWHERE


def framed(doc, x0, y0, x1, y1):
    """模型空間裡，這個框看得到的物件，照原本的順序。外框一個檔只算一次，第二個視埠起就很快。"""
    L = list(doc.modelspace())
    got = doc.__dict__.get("_extents")
    if got is None or len(got) != len(L):
        got = doc.__dict__["_extents"] = np.array([extent(e) for e in L]).reshape(-1, 4)
    ok = (got[:, 0] <= x1) & (got[:, 2] >= x0) & (got[:, 1] <= y1) & (got[:, 3] >= y0)
    return [L[i] for i in np.flatnonzero(ok | np.isnan(got).any(1))]


class Pipe(RenderPipeline2d):
    """照 AutoCAD：PSLTSCALE 1 的虛線在紙上固定長度，0（follow）的跟著圖的比例縮放。"""

    follow = False

    def draw_viewport(self, vp, layout_ctx, bbox_cache=None):
        """只畫這個視埠框得到的。"""
        if vp.doc is None:
            return
        try:
            limits = vp.get_modelspace_limits()
        except ValueError:  # 視埠的比例算不出來
            return
        if self.enter_viewport(vp):
            self.draw_entities(layout_ctx.from_viewport(vp), framed(vp.doc, *limits))
            self.exit_viewport()

    def get_vp_ltype_scale(self):
        return self.current_vp_scale if self.follow else 1.0


class Masked(UniversalFrontend):
    dark = frozenset()  # 現在凍結的圖層：整張圖的，加上正在畫的這個視埠的

    def draw_layout(self, layout, *a, **k):
        self.dark = {l.dxf.name.lower() for l in layout.doc.layers if l.is_frozen()}
        super().draw_layout(layout, *a, **k)

    def draw_viewport(self, vp):
        old = self.dark
        self.dark = old | {n.lower() for n in vp.frozen_layers}
        super().draw_viewport(vp)
        self.dark = old

    def draw_entity(self, e, pr):
        if not (e.dxftype() == "INSERT" and pr.layer.lower() in self.dark):
            super().draw_entity(e, pr)

    def draw_mtext_entity(self, e, pr):
        """先畫一塊遮罩再寫字。只有比它先畫的線會被蓋住，跟 AutoCAD 一樣。"""
        s, h, mask, (x, y, w, k, r) = words(e)
        if s and mask:
            m = h * (e.dxf.get("box_fill_scale", 1.5) - 1)
            c, d = math.cos(r), math.sin(r)
            q = copy.copy(pr)
            same = e.dxf.bg_fill & 3 == 3 or not e.dxf.hasattr("bg_fill_color")
            aci = e.dxf.get("bg_fill_color", 0)  # 0 是隨圖塊、256 是隨圖層，沒有自己的顏色，當白的
            q.color = "#ffffff" if same or not 0 < aci < 256 else aci2rgb(aci).to_hex()
            self.pipeline.draw_filled_polygon(
                [
                    Vec2(x + u * c - v * d, y + u * d + v * c)
                    for u, v in ((-w - m, -k - m), (w + m, -k - m), (w + m, k + m), (-w - m, k + m))
                ],
                q,
            )
        super().draw_mtext_entity(e, pr)


def small(im, n=64):
    """圖片減到 64 色，檔案剩四分之一。PIL 預設的減色方法會把面積小的顏色併掉，洋紅的池子外框會變成灰的。
    這裡一半的位置留給最常出現的顏色，原樣保留，另一半給中間色，再一個顏色一個顏色找最近的。"""
    from PIL import Image

    im = im.convert("RGB")
    C = [c for _, c in sorted(im.getcolors(1 << 24), reverse=True)]
    keep = []
    for c in C[:3000]:
        if all(max(abs(a - b) for a, b in zip(c, k)) > 24 for k in keep):
            keep.append(c)
        if len(keep) == n // 2:
            break
    q = im.quantize(n - len(keep), method=Image.Quantize.MAXCOVERAGE, dither=Image.Dither.NONE)
    pal = np.array([*sum(keep, ()), *q.getpalette()][: 3 * n], np.int32).reshape(-1, 3)
    pack = lambda x: (x[..., 0].astype(np.int32) << 16) | (x[..., 1].astype(np.int32) << 8) | x[..., 2]
    U = np.array(C, np.int32)
    to = np.zeros(1 << 24, np.uint8)
    to[pack(U)] = np.concatenate(
        [((u[:, None] - pal) ** 2).sum(2).argmin(1) for u in np.array_split(U, len(U) // 20000 + 1)]
    )
    out = Image.fromarray(to[pack(np.asarray(im))], "P")
    out.putpalette(pal.astype(np.uint8).tobytes())
    return out


def chinese():
    """這台電腦有的中文字型。轉圖片時用來代替微軟正黑體，一套圖都用同一個。"""
    from ezdxf.fonts import fonts

    return next(
        (
            n
            for n in (
                "Arial Unicode.ttf",
                "msjh.ttc",
                "NotoSansCJK-Regular.ttc",
                "NotoSansTC-Regular.otf",
                "NotoSansTC-Regular.ttf",
                "NotoSansCJKtc-Regular.otf",
                "PingFang.ttc",
                "mingliu.ttc",
                "kaiu.ttf",
                "wqy-microhei.ttc",
            )
            if fonts.font_manager.has_font(n)
        ),
        "",
    )
