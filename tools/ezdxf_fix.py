"""ezdxf 1.4.5 轉圖的五個毛病在這裡補，preview.py 和 review_page.py 共用。
1. 視窗裡的線型比例算反，虛線會密到像實線。
2. 文字的遮罩（跟背景同色）完全不畫，圖上會看到線穿過字，AutoCAD 裡其實不會。
3. 圖塊（包括外部參照）所在的圖層凍結時，應該整塊看不到，它照樣畫。只是關閉的話，塊裡別層的東西本來就還在。
4. 填充線的起點它會加一點亂數，同一張圖每次轉出來都差一點點，沒辦法拿畫面證明「別的都沒動」。
5. 填色時哪個圈是洞，它只比外框，「配置」「西側」「圓」的口會整個塗黑。"""

import copy, math
import numpy as np
import shapely
from ezdxf import npshapes
from ezdxf.addons.drawing.frontend import UniversalFrontend
from ezdxf.addons.drawing.pipeline import RenderPipeline2d
from ezdxf.colors import aci2rgb
from ezdxf.math import Vec2
from ezdxf.render import hatching
from handoff_check import words

hatching._jiggle_factor = lambda: 0.0006  # 原本是 0.0003 到 0.001 的亂數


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


class Pipe(RenderPipeline2d):
    """照 AutoCAD：PSLTSCALE 1 的虛線在紙上固定長度，0（follow）的跟著圖的比例縮放。"""

    follow = False

    def get_vp_ltype_scale(self):
        return self.current_vp_scale if self.follow else 1.0


class Masked(UniversalFrontend):
    dark = frozenset()  # 現在凍結的圖層：整張圖的，加上正在畫的這個視窗的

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
            q.color = "#ffffff" if same else aci2rgb(e.dxf.bg_fill_color).to_hex()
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
