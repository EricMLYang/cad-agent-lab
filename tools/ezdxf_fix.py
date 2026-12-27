"""ezdxf 1.4.5 轉圖的兩個毛病在這裡補，preview.py 和 review_page.py 共用。
1. 視窗裡的線型比例算反，虛線會密到像實線。
2. 文字的遮罩（跟背景同色）完全不畫，圖上會看到線穿過字，AutoCAD 裡其實不會。"""
import copy, math
from ezdxf.addons.drawing.frontend import UniversalFrontend
from ezdxf.addons.drawing.pipeline import RenderPipeline2d
from ezdxf.colors import aci2rgb
from ezdxf.math import Vec2
from handoff_check import words

class Pipe(RenderPipeline2d):
    """照 AutoCAD：PSLTSCALE 1 的虛線在紙上固定長度，0（follow）的跟著圖的比例縮放。"""
    follow = False
    def get_vp_ltype_scale(self): return self.current_vp_scale if self.follow else 1.0

class Masked(UniversalFrontend):
    def draw_mtext_entity(self, e, pr):
        """先畫一塊遮罩再寫字。只有比它先畫的線會被蓋住，跟 AutoCAD 一樣。"""
        s, h, mask, (x, y, w, k, r) = words(e)
        if s and mask:
            m = h*(e.dxf.get("box_fill_scale", 1.5) - 1); c, d = math.cos(r), math.sin(r); q = copy.copy(pr); same = e.dxf.bg_fill & 3 == 3 or not e.dxf.hasattr("bg_fill_color")
            q.color = "#ffffff" if same else aci2rgb(e.dxf.bg_fill_color).to_hex(); self.pipeline.draw_filled_polygon([Vec2(x + u*c - v*d, y + u*d + v*c) for u, v in ((-w - m, -k - m), (w + m, -k - m), (w + m, k + m), (-w - m, k + m))], q)
        super().draw_mtext_entity(e, pr)
