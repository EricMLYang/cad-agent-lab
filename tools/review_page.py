"""把 DXF 變成一頁審圖網頁：不用裝 CAD，手機或電腦就能看圖、回答要確認的事、標出問題，再把結果傳回來。
用法：python cad.py review 圖.dxf [--since v3] [-o review.html]
圖旁邊有 review.json、notes.md，需求放在 需求/ 或 input/，會自己找；也可以用 --items、--notes、--brief、--need 指定。給的 -o 如果是資料夾，就拆成 index.html 和 data.json 兩個檔，放到 Claude 網頁上要這樣放。

review.json 由畫圖的 agent 寫：notes.md 裡要人決定的事都變成題目，格式看 cases/03_detention/opus56_r2/review.json；沒給就用領域包的通用題。一題可以有：
    type      決定（有好幾種做法，只有人能選）、核對（圖上這樣寫，對不對）、意見（請他寫一句話）。不寫就照答案的選項猜
    q、facts、sheet、box 或 handles、cite（圖上的字）、from（需求的原文）、calc（算式）
    now       現在圖上怎麼畫；stop: true 是沒決定之前不能往下做
    answers   [["加深", 0, "池底降 12 cm，放流口要跟著降"], …]：0 是沒事、1 是有問題，後面寫選了會怎樣
不能漏的東西由程式把關：
- 七種嚴重錯（checks/審圖標準.md）每一種都要有題目，或在 na 寫明為什麼不用看；少了會印警告，網頁上也會標紅。
- 題目引用的字（cite）要真的在那張圖上，來源的原文（from）要真的在那個檔裡，算式（calc）重算要對。有一個不對就停下來，不產生網頁。
- 圖上每個數字有沒有程式對過，都記下來；沒對過的在圖上標橘色，自動出一題。
- 跟上次有人看過的版本比，改過的地方自動出題，可以切換改之前、改之後；上次確認過、沒有再動的，不用再答一次。
- 圖上的物件一個一個對過編號；畫不出來、只有外框、沒附上的都會列在網頁上。
網頁是單一檔案，資料壓縮過，不連外，也不會自己把資料送出去。"""

import argparse, base64, datetime, difflib, gzip, hashlib, html, json, random, re, sys, tempfile, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ezdxf
from ezdxf import bbox
from ezdxf.addons.drawing import RenderContext, config
from ezdxf.addons.drawing.backend import Backend
from ezdxf.addons.drawing.pipeline import BackendStage2d, ClippingStage2d, LinetypeStage2d
from ezdxf.math import Vec2, Vec3
from facts import say as tell_diff
from ledger import squash
from records import spread
from ezdxf.path import Command
from ezdxf.render import hatching
from ezdxf.tools.text import fast_plain_mtext
import domain, ezdxf_fix, pages

HERE = Path(__file__).resolve().parent
ORDER = ["決定", "改動", "核對", "意見"]
PLAIN = [["沒問題", 0], ["有問題", 1], ["看不出來", 0]]  # 先問只有人能決定的
CHECKS = {
    "沒問題",
    "有問題",
    "看不出來",
    "夠",
    "不夠",
    "沒有",
    "有",
    "這樣夠了",
    "還缺",
    "有算到",
    "沒算到",
}  # 答案都是這些的，算核對；有別的選項就是要人決定


class Stop(Exception):
    """題目或圖有問題，不產生審圖頁。原因寫在裡面。"""


TYPES = {
    "LINE": "線",
    "LWPOLYLINE": "線",
    "POLYLINE": "線",
    "CIRCLE": "圓",
    "ARC": "弧",
    "ELLIPSE": "橢圓",
    "SPLINE": "曲線",
    "TEXT": "文字",
    "MTEXT": "文字",
    "DIMENSION": "尺寸",
    "MULTILEADER": "引線說明",
    "LEADER": "引線",
    "INSERT": "圖塊",
    "HATCH": "填充",
    "SOLID": "填色",
    "POINT": "點",
}
FRAME = {
    "IMAGE": "圖片",
    "OLE2FRAME": "嵌入的表格或文件",
    "PDFUNDERLAY": "PDF 底圖",
    "DWFUNDERLAY": "DWF 底圖",
    "DGNUNDERLAY": "DGN 底圖",
}  # 頂多畫得出外框
UNITS = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}


class Collect(Backend):
    """照物件編號收集圖形。為了讓檔案小：座標是整數（圖紙是 0.01 mm）、每一段只存跟前一點的差，虛線只存樣式不拆成小段。
    種類：0 線、1 填色、2 點、3 以上是虛線（減 3 就是 dashes 的第幾個）。"""

    def __init__(self, ox, oy, f, dashes):
        super().__init__()
        self.ox, self.oy, self.f, self.dashes, self.dash, self.out = ox, oy, f, dashes, None, []

    def put(self, pr, fill, cmds):
        f, d, dots, box, s, zero, X, Y = self.f, [], [], None, None, False, 0, 0
        for c, *pts in [*cmds, ("M", None)]:
            if c == "M":
                if d and d[-1][0] == "M":  # 前一段沒有長度：線型和填充裡的「點」，或小到看不見
                    d.pop()
                    if zero:
                        dots.append((X, Y))
                if pts[0] is None:
                    break
                s, zero, x, y = pts[0], False, 0, 0
                X, Y = round((s.x - self.ox) * f), round((self.oy - s.y) * f)
                d.append(f"M{X} {Y}")
                box = join(box or [X, Y, X, Y], [X, Y, X, Y])
                continue
            q = [(round((p.x - s.x) * f), round((s.y - p.y) * f)) for p in pts]
            if c == "L" and q[0] == (x, y):
                zero = True
                continue
            d.append(c.lower() + " ".join(f"{u - x} {v - y}" for u, v in q))
            x, y = q[-1]
            for u, v in q:
                box = join(box, [X + u, Y + v, X + u, Y + v])
        if self.dash and fill == 0:
            fill = 3 + self.dashes.setdefault(tuple(round(v * f, 2) for v in self.dash), len(self.dashes))
        if d:
            self.add(pr, fill, "".join(d).replace(" -", "-"), box)
        if dots and (fill != 1 or not d):
            self.add(pr, 2, "".join(f"M{x} {y}h1" for x, y in dots), box)

    def add(self, pr, fill, d, box):
        key = (pr.handle, pr.layer, fill, pr.color[:7], round(pr.lineweight, 2))
        if self.out and self.out[-1][0] == key:
            o = self.out[-1]
            o[1].append(d)
            o[2] = join(o[2], box)
        else:
            self.out.append([key, [d], box])

    @staticmethod
    def walk(path):
        yield ("M", path.start)
        for c in path.commands():
            if c.type == Command.LINE_TO:
                yield ("L", c.end)
            elif c.type == Command.CURVE3_TO:
                yield ("Q", c.ctrl, c.end)
            elif c.type == Command.CURVE4_TO:
                yield ("C", c.ctrl1, c.ctrl2, c.end)
            else:
                yield ("M", c.end)

    @staticmethod
    def chain(lines):
        last = None
        for a, b in lines:
            if last is None or not a.isclose(last):
                yield ("M", a)
            yield ("L", b)
            last = b

    def draw_point(self, pos, pr):
        self.put(pr, 0, [("M", pos), ("L", pos)])

    def draw_line(self, a, b, pr):
        self.put(pr, 0, [("M", a), ("L", b)])

    def draw_solid_lines(self, lines, pr):
        self.put(pr, 0, self.chain(lines))

    def draw_path(self, path, pr):
        self.put(pr, 0, self.walk(path))

    def draw_filled_paths(self, paths, pr):
        self.put(pr, 1, (c for p in paths for c in self.walk(p)))

    def draw_filled_polygon(self, pts, pr):
        self.put(pr, 1, [("L" if i else "M", p) for i, p in enumerate(pts.vertices())])

    def draw_image(self, image, pr):
        pass  # 圖片另外在 FRAME 列出來

    def clear(self):
        pass

    def set_background(self, color):
        pass


class Dashes(LinetypeStage2d):
    """不把虛線拆成小段，只把樣式記下來，網頁畫的時候才套。"""

    def go(self, draw, p, *shape):
        out = self.next_stage.backend
        out.dash = self.pattern(p) if len(p.linetype_pattern) > 1 else None
        draw(*shape, p)
        out.dash = None

    def draw_line(self, s, e, p):
        self.go(self.next_stage.draw_line, p, Vec2(s), Vec2(e))

    def draw_path(self, path, p):
        self.go(self.next_stage.draw_path, p, path)


class Pipe(ezdxf_fix.Pipe):
    def build_render_pipeline(self):
        return ClippingStage2d(
            self.config,
            self.clipping_portal,
            next_stage=Dashes(
                self.config,
                get_ltype_scale=self.get_vp_ltype_scale,
                next_stage=BackendStage2d(self.backend, converter=self.get_backend_properties),
            ),
        )


class Page(ezdxf_fix.Masked):
    """記下每一個沒畫出來的東西。ezdxf 平常只寫一行訊息就跳過。"""

    def __init__(self, ctx, out, cfg, follow):
        self.skips, self.views, self.blind, self.blank, self.cut, self.out = [], [], [], set(), set(), out
        pipe = Pipe(out)
        pipe.follow = follow
        super().__init__(ctx, pipe, cfg)

    def skip_entity(self, e, msg):
        self.skips.append((e.dxf.handle, msg, e.dxftype()))

    def log_message(self, m):
        pass

    def draw_viewport(self, vp):
        (self.views if vp.is_top_view and vp.dxf.view_height else self.blind).append(vp)
        super().draw_viewport(vp)

    def draw_hatch_pattern(self, polygon, paths, properties):
        """跟 ezdxf 一樣算出每一條填充線，但一條只存一次加上虛線樣式，不拆成小段。拆開的話，一塊填充就可以到 22 MB。"""
        if polygon.pattern is None or not polygon.pattern.lines:
            return
        ocs, z, t0, seen = polygon.ocs(), polygon.dxf.elevation.z, time.perf_counter(), False
        properties.linetype_pattern = ()
        hd = polygon.dxf.handle
        to = lambda ls: [(ocs.to_wcs((a.x, a.y, z)), ocs.to_wcs((b.x, b.y, z))) for a, b in ls] if ocs.transform else ls

        def late():
            return time.perf_counter() - t0 > 20 and not self.cut.add(hd)  # 太密的填充只畫一部分，要記下來

        for base in hatching.pattern_baselines(
            polygon, min_hatch_line_distance=self.config.min_hatch_line_distance, jiggle_origin=True
        ):
            whole, part = [], []
            for line in hatching.hatch_paths(base, paths, late):
                s, e, r = line.start, line.end, base.pattern_renderer(line.distance)
                L, u = r.pattern_length, r.direction
                if L < 1e-9:
                    whole.append((s, e))
                    continue
                if u.dot(e - s) < 0:
                    s, e = e, s
                i, o = divmod(u.dot(s - r.origin), L)
                n = u.dot(e - s)  # 從樣式的一半開始的那一小段另外畫，剩下的就能從頭套樣式
                part += r.render_offset_to_offset(i, o, min(o + n, L))
                if o + n > L:
                    whole.append((s + u * (L - o), e))
            seen = seen or whole or part
            k = self.pipeline.current_vp_scale
            self.out.dash = [v * k for v in on_off(base.line_pattern)] if base.line_pattern else None
            self.pipeline.draw_solid_lines(to(whole), properties)
            self.out.dash = None
            self.pipeline.draw_solid_lines(to(part), properties)
        if not seen:
            self.blank.add(hd)


def on_off(pattern):
    """填充的正負數列（正畫、負空、0 是點）換成 畫、空、畫、空……；開頭就是空的，前面補一段看不見的畫。"""
    out = []
    for v in pattern:
        if (v >= 0) == (len(out) % 2 == 0):
            out.append(abs(v))
        elif out:
            out[-1] += abs(v)
        else:
            out += [1e-6, abs(v)]
    return out + [0] * (len(out) % 2)


def words(e):
    """物件上看得到的字，用來點選時顯示，也用來核對題目引用的字。"""
    t = e.dxftype()
    try:
        if t == "MTEXT":
            return e.plain_text()
        if t == "TEXT":
            return e.dxf.text
        if t == "MULTILEADER":
            return fast_plain_mtext(e.context.mtext.default_content) if e.context.mtext else ""
        if t == "INSERT":
            return "\n".join(a.dxf.text for a in e.attribs if a.dxf.text) or (
                "" if e.dxf.name.startswith("*") else e.dxf.name
            )
        if t == "DIMENSION":
            return "\n".join(
                v.plain_text() if v.dxftype() == "MTEXT" else v.dxf.text
                for v in e.virtual_entities()
                if v.dxftype() in ("TEXT", "MTEXT")
            )
    except Exception:
        pass
    return ""


def layer_of(e):
    """ezdxf 不認得的物件（像 Civil 3D 的管線）沒有 dxf.layer，要另外拿。"""
    try:
        return e.dxf.layer
    except (AttributeError, ezdxf.DXFError):
        try:
            return e.graphic_properties().get("layer", "0")
        except Exception:
            return "0"


def join(a, b):
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def quoted(c, texts):
    """引用的字在不在圖上。數字前後不能再接數字，8.00 不能算在 108.00 裡。"""
    c = squash(c)
    p = re.compile(
        (r"(?<!\d)(?<!\d\.)" if c[0].isdigit() else "") + re.escape(c) + (r"(?!\d|\.\d)" if c[-1].isdigit() else "")
    )
    return any(p.search(squash(t)) or any(p.search(squash(l)) for l in t.split("\n")) for t in texts)


def affine(fn):
    """網頁座標換成模型座標的六個係數：X = a x + c y + e，Y = b x + d y + f。"""
    o, i, j = fn(0, 0), fn(1e4, 0), fn(0, 1e4)
    return [(i[0] - o[0]) / 1e4, (i[1] - o[1]) / 1e4, (j[0] - o[0]) / 1e4, (j[1] - o[1]) / 1e4, o[0], o[1]]


def extent(boxes, base=None):
    """「全圖」要看到的範圍。離圖很遠的零星物件不算，不然整張圖會縮成一個點。"""
    if base is None:
        xs, ys = sorted((b[0] + b[2]) / 2 for b in boxes), sorted((b[1] + b[3]) / 2 for b in boxes)
        k = len(xs) // 200
        base = [xs[k], ys[k], xs[-1 - k], ys[-1 - k]]
    m = 0.3 * max(base[2] - base[0], base[3] - base[1])
    near = [
        b for b in boxes if b[0] >= base[0] - m and b[1] >= base[1] - m and b[2] <= base[2] + m and b[3] <= base[3] + m
    ]
    r = base
    for b in near:
        r = join(r, b)
    return [round(v) for v in r], len(boxes) - len(near)


def drawn_from(path):
    """把一個檔畫成網頁用的線條。回傳一包：doc、sheets（每張圖的線）、ents（物件）、views（每張圖上每個物件的框）…"""
    raw = Path(path).read_bytes()
    random.seed(0)  # ezdxf 會把填充的起點隨機挪一點點，固定住，同一份圖才會產生一樣的檔
    import xrefs
    from handoff_check import read

    doc = read(path)
    refs = xrefs.marks(path, doc)
    pages.lay_out(doc, path)  # 圖框在模型空間的，一個圖框當一張
    xrefs.load(doc, path)  # 底圖一起放進來看
    msp = doc.modelspace()
    text = {e.dxf.handle: words(e) for l in doc.layouts for e in l}
    kind = {e.dxf.handle: e.dxftype() for l in doc.layouts for e in l}
    up = {
        a.dxf.handle: e.dxf.handle for l in doc.layouts for e in l.query("INSERT") for a in e.attribs
    }  # 圖塊屬性算在圖塊上
    fonts = lambda s: re.sub(r"\\[fF][^;]*;", "", s)  # 跟 preview.py 一樣用替代字型
    for st in doc.styles:
        if not getattr(st, "is_shape_file", False):
            st.dxf.font = ezdxf_fix.chinese() or st.dxf.font
            st.dxf.discard("bigfont")
    for m in doc.query("MTEXT"):
        m.text = fonts(m.text)
    for m in doc.query("MULTILEADER"):
        if m.context.mtext:
            m.context.mtext.default_content = fonts(m.context.mtext.default_content)
    ents, eidx, layers, colors, dashes, sheets, drawn, skips, views, areas, blank, cut = (
        [],
        {},
        {},
        {},
        {},
        [],
        set(),
        [],
        [],
        [],
        set(),
        set(),
    )
    blind = far = 0
    follow = doc.header.get("$PSLTSCALE", 1) == 0
    cfg = config.Configuration(
        min_dash_length=1e-6, background_policy=config.BackgroundPolicy.WHITE, color_policy=config.ColorPolicy.COLOR
    )

    def add(name, lay, ox, oy, f, base):
        nonlocal blind, far
        be = Collect(ox, oy, f, dashes)
        fe = Page(RenderContext(doc), be, cfg, follow)
        fe.draw_layout(lay, finalize=False)
        g, boxes, vp, vs = [], {}, [], []
        blind += len(fe.blind)
        skips.extend(fe.skips)
        blank.update(fe.blank)
        cut.update(fe.cut)
        if not be.out:
            return
        for (hd, layer, fill, color, lw), d, b in be.out:
            hd = up.get(hd, hd)
            drawn.add(hd)
            if hd not in eidx:
                eidx[hd] = len(ents)
                ents.append(
                    [
                        hd,
                        TYPES.get(kind.get(hd), kind.get(hd, "物件")),
                        layers.setdefault(layer, len(layers)),
                        re.sub(r"\s+", " ", text.get(hd, "")).strip()[:80],
                    ]
                )
            i = eidx[hd]
            g.append(
                [i, fill, colors.setdefault(color, len(colors)), lw, layers.setdefault(layer, len(layers)), "".join(d)]
            )
            boxes[i] = join(boxes[i], b) if i in boxes else b
        r, n = extent(list(boxes.values()), base)
        far += n
        for v in fe.views:
            M = v.get_transformation_matrix()
            I = M.copy()
            I.inverse()
            c, W, H = v.dxf.center, v.dxf.width / 2, v.dxf.height / 2
            rect = [round((c.x - W) * f), round((oy - c.y - H) * f), round((c.x + W) * f), round((oy - c.y + H) * f)]
            back = lambda x, y, I=I: I.transform(Vec3(x / f, oy - y / f, 0))
            to = lambda x, y, M=M: (lambda p: (p.x * f, (oy - p.y) * f))(M.transform(Vec3(x, y, 0)))
            q = [back(x, y) for x in rect[::2] for y in rect[1::2]]
            areas.append(
                (
                    min(p.x for p in q),
                    min(p.y for p in q),
                    max(p.x for p in q),
                    max(p.y for p in q),
                    {l.lower() for l in v.frozen_layers},
                )
            )
            vp.append(rect + affine(back))
            vs.append((rect, to))
        if lay is msp:
            vp = [r + affine(lambda x, y: (x / f + ox, oy - y / f))]
            vs = [(r, lambda x, y: ((x - ox) * f, (oy - y) * f))]
        sheets.append({"n": name, "r": r, "vp": vp, "g": g})
        views.append((vs, boxes))

    dark = {l.dxf.name.lower() for l in doc.layers if l.is_off() or l.is_frozen()}
    hidden = lambda e: layer_of(e).lower() in dark or (e.dxf.is_supported("invisible") and e.dxf.get("invisible", 0))

    def inside(name, seen=()):
        return any(
            not hidden(x)
            and x.dxftype() != "ATTDEF"
            and (x.dxftype() != "INSERT" or (x.dxf.name not in (*seen, name) and inside(x.dxf.name, (*seen, name))))
            for x in doc.blocks.get(name) or ()
        )  # 圖塊裡有沒有看得到的東西

    def why(e, areas):
        """一個物件為什麼沒畫到：關（圖層關掉或物件隱藏）、空（沒有內容）、外（不在任何視窗裡）、缺（說不出原因，就當網頁漏了）。"""
        l = layer_of(e).lower()
        if hidden(e) or (areas and all(l in a[4] for a in areas)):
            return "關"
        if e.dxftype() in ("TEXT", "MTEXT") and not words(e).strip() or e.dxf.handle in blank:
            return "空"
        if e.dxftype() == "INSERT" and not inside(e.dxf.name):
            return "關" if len(doc.blocks.get(e.dxf.name) or ()) else "空"
        b = bbox.extents([e], fast=True) if areas else None
        return (
            "外"
            if b
            and b.has_data
            and not any(
                l not in a[4]
                and b.extmin.x <= a[2]
                and b.extmax.x >= a[0]
                and b.extmin.y <= a[3]
                and b.extmax.y >= a[1]
                for a in areas
            )
            else "缺"
        )

    lost = []
    for name in doc.layout_names_in_taborder():
        if name == "Model":
            continue
        lay = doc.paperspace(name)
        w, h = lay.dxf.paper_width, lay.dxf.paper_height
        w, h = (h, w) if lay.dxf.plot_rotation in (1, 3) else (w, h)
        w, h = (w, h) if w > 10 else (420, 297)
        x0, y0 = (-lay.dxf.left_margin, -lay.dxf.bottom_margin) if lay.dxf.plot_rotation == 0 else (0, 0)
        add(name, lay, x0, y0 + h, 100, [0, 0, w * 100, h * 100])
        lost += [e for e in lay if e.dxftype() != "VIEWPORT" and e.dxf.handle not in drawn and why(e, []) == "缺"]
    miss = [(e, why(e, areas)) for e in msp if e.dxf.handle not in drawn] if sheets else []
    out = [e for e, y in miss if y == "外"]
    off = [e for e, y in miss if y == "關"]
    if not sheets or len(out) > 0.3 * len(msp):  # 沒有配置頁，或很多東西不在圖紙上，就把模型空間也放一頁
        a, b = doc.header.get("$EXTMIN", (1e20,) * 3), doc.header.get("$EXTMAX", (-1e20,) * 3)
        if a[0] >= b[0]:
            x = bbox.extents(msp, fast=True)
            a, b = x.extmin, x.extmax
        add("模型空間", msp, a[0], b[1], 8e5 / max(b[0] - a[0], b[1] - a[1]), None)
        miss = [(e, why(e, [])) for e in msp if e.dxf.handle not in drawn]
        off = [e for e, y in miss if y == "關"]
    lost += [e for e, y in miss if y == "缺"]
    if not sheets:
        raise Stop("這個檔沒有畫得出來的東西")
    return SimpleNamespace(
        raw=raw,
        doc=doc,
        refs=refs,
        text=text,
        up=up,
        ents=ents,
        eidx=eidx,
        layers=layers,
        colors=colors,
        dashes=dashes,
        sheets=sheets,
        views=views,
        skips=skips,
        lost=lost,
        out=out,
        off=off,
        blind=blind,
        far=far,
        cut=cut,
    )


def slim(path):
    g = drawn_from(path)
    return SimpleNamespace(
        ver=hashlib.sha256(g.raw).hexdigest()[:8],
        sheets=g.sheets,
        ents=g.ents,
        eidx=g.eidx,
        colors=list(g.colors),
        views=[(None, b) for _, b in g.views],
    )  # 舊版只要線條，在另一個程序畫


def build(path, items=None, brief="", notes="", title="", need=None, since=None, ledger=None, find=None):
    """需求資料夾 need 給了，才能核對來源原文和數字。since 是（舊檔的路徑, 說明），會列出跟它比改了什麼。
    ledger 是審查紀錄，find(版本碼) 找得回舊檔，上次確認過又沒動到的題目就不用再問。"""
    import verify

    T = ThreadPoolExecutor(2)
    found = T.submit(verify.run, path, need)
    side = T.submit(spread, slim, [since[0]], 1) if since else None
    g = drawn_from(path)  # 查、畫舊版、畫新版同時做
    doc, text, ents, eidx, layers, sheets, views, lost, out, off = (
        g.doc,
        g.text,
        g.ents,
        g.eidx,
        g.layers,
        g.sheets,
        g.views,
        g.lost,
        g.out,
        g.off,
    )
    warn = []
    ver = hashlib.sha256(g.raw).hexdigest()
    use, todo = {}, [e for l in doc.layouts for e in l.query("INSERT")]  # 有用到的圖塊，包含圖塊裡的圖塊
    while todo:
        n = todo.pop().dxf.name
        if n not in use and n in doc.blocks:
            use[n] = 1
            todo += doc.blocks[n].query("INSERT")
    every = [e for p in [*doc.layouts, *(doc.blocks[n] for n in use)] for e in p]
    frame = Counter(FRAME[e.dxftype()] for e in every if e.dxftype() in FRAME)
    dims = [e.dxf.get("text", "") for e in every if e.dxftype() == "DIMENSION"]
    typed = [t for t in dims if "<>" not in t and any(c.isdigit() for c in t)]
    xref = sorted(n for n in use if doc.blocks[n].block.is_xref or doc.blocks[n].block.is_xref_overlay)
    known = {e.dxf.handle for e in lost}
    bad = Counter(
        TYPES.get(e.dxftype(), e.dxftype())
        for e in lost
        if e.dxftype() not in FRAME and not (e.dxftype() == "INSERT" and e.dxf.name in xref)
    )
    bad += Counter(
        TYPES.get(t, t)
        for h, t in dict.fromkeys((h, t) for h, m, t in g.skips if m != "invisible")
        if t not in FRAME and h not in known
    )
    names = lambda c: "、".join(f"{k} {n} 個" for k, n in c.most_common(5))
    by = lambda es: names(Counter(layer_of(e) for e in es))

    unit = UNITS.get(doc.header.get("$INSUNITS", 0), "")
    gone = "、".join(
        f"「{re.sub(chr(10), ' ', words(e)).strip()[:20]}」" for e in lost if e.dxftype() in ("TEXT", "MTEXT")
    )[:120]
    gone = f"，內容是{gone}" if gone else ""
    checks = [
        [
            not bad,
            f"有物件這一頁畫不出來，要開 CAD 看：{names(bad)}{gone}"
            if bad
            else f"看得到的物件都在這一頁：{len(ents)} 個",
        ]
    ]
    if frame:
        checks.append([False, f"只看得到外框，內容要開 CAD 看：{names(frame)}"])
    if xref:
        checks.append(
            [
                False,
                f"外部參考檔沒有附上，這一頁看不到：{'、'.join(xref[:5])}{f' 等 {len(xref)} 個' if len(xref) > 5 else ''}",
            ]
        )
    if g.blind:
        checks.append([False, f"有 {g.blind} 個視窗是立體角度，這一頁畫不出來"])
    if g.cut:
        checks.append([False, f"有 {len(g.cut)} 塊填充太密，只畫了一部分"])
    if g.far:
        checks.append([False, f"有 {g.far} 個物件離圖很遠，按「全圖」看不到"])
    if off:
        checks.append([False, f"有 {len(off)} 個物件所在圖層關掉了，圖上看不到（{by(off)}）"])
    if out:
        checks.append([False, f"模型裡有 {len(out)} 個物件在圖紙視窗外，印不出來（{by(out)}）"])
    checks += [
        [bool(unit), f"單位：{unit or '沒設定'}"],
        [
            not typed,
            f"尺寸 {len(dims)} 個，手打的數字 {len(typed)} 個"
            + (f"（像 {'、'.join(dict.fromkeys(typed[:9]))}）" if typed else ""),
        ],
    ]

    import ledger as led
    from verify import brief as real_brief

    V = found.result()
    state = {}  # 哪些數字有程式對過
    for h, v in V["cover"].items():
        if (k := eidx.get(g.up.get(h, h))) is not None and (state.get(k) != "沒對過"):
            state[k] = v
    nums = {
        n: sorted(k for k, v in state.items() if v == w) for n, w in (("ok", "對過"), ("dim", "量的"), ("no", "沒對過"))
    }
    checks += [[False, x["say"]] for x in V["fix"]] + [[True, x["say"]] for x in V["ok"]]
    look = [x["say"] for x in V["look"] if "**沒有程式對過的" not in x["say"]]
    if real := real_brief(ver):
        checks.insert(0, [real["ok"], real["say"]])

    D = domain.of(path, doc)
    spec = items or {"items": D.asks}
    qs, bound = [], []  # 嚴重錯的種類和通用的題目，寫在領域包裡

    def sheet_of(n, it):
        if not it.get("sheet"):
            return None
        si = next((i for i, s in enumerate(sheets) if s["n"].startswith(it["sheet"])), None)
        if si is None:
            raise Stop(f"第 {n} 題找不到圖紙 {it['sheet']}")
        return si

    def put(it, si, box, more=()):
        """放進題目清單，順便記下這一題看的是哪些物件：框裡的；沒有框就是整張圖。"""
        near = (
            {
                ents[i][0]
                for i, b in views[si][1].items()
                if b[0] <= box[2] and b[2] >= box[0] and b[1] <= box[3] and b[3] >= box[1]
            }
            | set(more)
            if box
            else {"*"}
        )
        qs.append(
            {
                "id": len(qs) + 1,
                "type": it["type"],
                "kind": it["kind"],
                "q": it["q"],
                "facts": it.get("facts", []),
                "from": it.get("from", []),
                "calc": it.get("calc", []),
                "now": it.get("now", ""),
                "stop": bool(it.get("stop")),
                "cite": it.get("cite", []),
                "sheet": si,
                "box": box,
                "open": it["type"] == "意見",
                "answers": it.get("answers") or PLAIN,
                **{k: it[k] for k in ("nums", "chg", "spots") if k in it},
            }
            | ({"hi": h} if (h := lit(it, si, box)) else {})
        )
        bound.append(near if len(near) < 600 else {"*"})

    def lit(it, si, box):
        """引用的字在哪幾個物件上，圖上會標黃色。有框就只標框裡的。"""
        L = (
            [
                (
                    i,
                    text[ents[i][0]],
                    not box or b[0] <= box[2] and b[2] >= box[0] and b[1] <= box[3] and b[3] >= box[1],
                )
                for i, b in views[si][1].items()
                if text.get(ents[i][0])
            ]
            if si is not None
            else []
        )
        out = []
        for c in it.get("cite", []):
            q = [(i, near) for i, t, near in L if quoted(c, [t])]
            out += ([i for i, near in q if near] or [i for i, _ in q])[:6]
        return sorted(set(out))

    def fit(n, it):
        """一題的位置、引用、來源和算式都對得起來，才放進審圖頁。"""
        si = sheet_of(n, it)
        box = None
        it = dict(it)
        it["type"] = it.get("type") or (
            "意見"
            if it.get("open")
            else "決定"
            if it.get("answers") and not {a[0] for a in it["answers"]} <= CHECKS
            else "核對"
        )
        if it["type"] not in ORDER:
            raise Stop(f"第 {n} 題的 type「{it['type']}」不對，要寫 {'、'.join(ORDER)}")
        if si is None and any(it.get(k) for k in ("cite", "handles", "box")):
            raise Stop(f"第 {n} 題有引用或位置，但沒寫是哪張圖紙（sheet）")
        if gone := [c for c in it.get("cite", []) if not quoted(c, [text.get(ents[i][0], "") for i in views[si][1]])]:
            raise Stop(
                f"第 {n} 題引用的「{'、'.join(gone)}」不在 {it['sheet']} 上了：{it['q']}\n"
                "  圖改過，這一題也要跟著改：看現在圖上寫什麼（cad.py find），改 review.json 的 cite 和題目，再重做一次"
            )
        if it.get("from") and not need:
            raise Stop(f"第 {n} 題寫了來源，但沒有給需求的資料夾（--brief 或 --need），核對不了")
        bad = []

        def each(k, f):
            out = []
            for q in it.get(k, []):
                try:
                    out.append(f(q))
                except led.Wrong as e:
                    bad.append(str(e))
            return out

        it["from"], it["calc"] = each("from", lambda q: led.quote(need, *q)), each("calc", led.compute)
        if bad:
            raise Stop(f"第 {n} 題附的根據不對：{'；'.join(bad)}")
        if it.get("handles"):
            bs = [b for i, b in views[si][1].items() if ents[i][0] in it["handles"]]
            if len(bs) < len(set(it["handles"])):
                raise Stop(f"第 {n} 題指定的物件有些不在 {it['sheet']} 上")
            box = [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
        elif it.get("box"):
            x0, y0, x1, y1 = it["box"]
            for v, to in views[si][0]:
                q = [to(x, y) for x in (x0, x1) for y in (y0, y1)]
                p = [min(a for a, _ in q), min(b for _, b in q), max(a for a, _ in q), max(b for _, b in q)]
                if v[0] <= (p[0] + p[2]) / 2 <= v[2] and v[1] <= (p[1] + p[3]) / 2 <= v[3]:
                    box = [
                        round(max(p[0], v[0])),
                        round(max(p[1], v[1])),
                        round(min(p[2], v[2])),
                        round(min(p[3], v[3])),
                    ]
                    break
            else:
                raise Stop(f"第 {n} 題的位置不在 {it['sheet']} 的任何視窗裡")
        return it, si, box, it.get("handles", ())

    ask, wrong = [], []
    for n, it in enumerate(spec["items"], 1):
        try:
            ask.append(fit(n, it))
        except Stop as e:
            wrong.append(str(e))
    if wrong:  # 一次講完，不要改一題跑一次
        raise Stop((f"有 {len(wrong)} 題對不起來：\n" if len(wrong) > 1 else "") + "\n".join(wrong))
    old = []
    if since:
        import dxf_diff

        was = side.result()[0]
        old, more = changes(g, was, dxf_diff.compare(since[0], path))
        ask += more
        since = {"say": since[1], "n": len(more), "ver": was.ver}
    if ledger and (seen := ledger.last_refs()) is not None and seen != g.refs:
        names = "、".join(
            Path(k.replace("\\", "/")).name for k in sorted({*seen, *g.refs}) if seen.get(k) != g.refs.get(k)
        )
        ask.append(
            (
                {
                    "type": "改動",
                    "stop": True,
                    "kind": "跟上次看過的差別",
                    "q": f"底圖換過了（{names}），跟我們畫的還對得起來嗎？",
                    "facts": ["上次看的時候掛的是另一份。以前的回答都要再看一次"],
                },
                None,
                None,
                (),
            )
        )
        warn.append(
            f"底圖 {names} 跟上次有人看的時候不同。先跑 python cad.py rebase 舊底圖 新底圖 --ours {Path(path).name}，把改了哪裡寫進 review.json"
        )
    if nums["no"]:
        by_ = Counter(sheets[i]["n"].split()[0] for i, (_, b) in enumerate(views) for k in nums["no"] if k in b)
        ask.append(
            (
                {
                    "type": "核對",
                    "kind": "沒有程式對過的數字",
                    "q": f"橘色的 {len(nums['no'])} 個數字，沒有任何程式對過。有看到不對的嗎？",
                    "facts": [
                        "、".join(f"{k} 有 {v} 個" for k, v in by_.items()),
                        "看到不對的，直接點圖上那個數字標出來",
                    ],
                    "answers": [["沒看到不對的", 0], ["有，標在圖上了", 1], ["沒有逐一看", 0]],
                    "nums": True,
                },
                None,
                None,
                (),
            )
        )
    [put(*q) for q in sorted(ask, key=lambda q: (ORDER.index(q[0]["type"]), not q[0].get("stop")))]
    past = (
        ledger.past(
            list(
                zip(
                    [{**q, "sheet": sheets[q["sheet"]]["n"] if q["sheet"] is not None else ""} for q in qs],
                    map(sorted, bound),
                )
            ),
            g.raw,
            find,
            g.refs,
        )
        if ledger and find
        else {}
    )
    for q in qs:
        q |= (
            {"past": {k: past[q["id"]][k] for k in ("by", "time", "ver", "a", "same")}}
            if q["id"] in past and q["type"] != "改動"
            else {}
        )
    na = spec.get("na", {})
    cover = [[k, sum(q["kind"] == k for q in qs), na.get(k, "")] for k in D.severe]
    warn += [f"「{k}」沒有題目，也沒寫為什麼不用看" for k, n, y in cover if not n and not y] + [
        f"要看一下：{x}" for x in look
    ]
    return {
        "title": spec.get("title") or title or Path(path).stem,
        "file": Path(path).name,
        "ver": ver[:8],
        "q": hashlib.sha256(json.dumps([qs, g.refs] if g.refs else qs, ensure_ascii=False).encode()).hexdigest()[
            :6
        ],  # 底圖換了也算另一頁，舊的回覆才不會被當成看過新的底圖
        "date": datetime.date.today().isoformat(),
        "domain": D.name,
        "unit": unit,
        "layers": [[l, doc.layers.get(l).description if l in doc.layers else ""] for l in layers],
        "colors": list(g.colors),
        "dash": list(g.dashes),
        "ents": ents,
        "sheets": sheets,
        "refs": g.refs,
        "items": qs,
        "cover": cover,
        "checks": checks,
        "look": look,
        "known": [[x["say"], f"{x['why']}（{x['who']}，{x['time']}）"] for x in V["known"]],
        "real": real and {k: real[k] for k in ("engine", "autocad", "date", "ok")},
        "nums": nums,
        "since": since,
        "old": old,
        "brief": md(brief),
        "notes": md(notes),
        "_bound": {q["id"]: sorted(b) for q, b in zip(qs, bound)},
    }, warn


def told(h, c, layers, unit=""):
    """一個物件改了什麼，寫成一句。回傳 (同一種改動的代號, 句子)；只有改字的才有代號，好幾處一樣的改法就合成一題。"""
    q = c["card"].get(h, {})
    what = TYPES.get(q.get("kind"), q.get("kind", "物件"))
    at = layers.get(q.get("layer", "")) or q.get("layer", "")
    D = c["changed"].get(h)
    from ezdxf.tools.text import plain_mtext

    plain = lambda v: " ".join(plain_mtext(v or "").split())
    if D is None:
        t = plain(q.get("text", "").replace("\\\\", "\\"))
        return None, f"{'刪掉' if h in c['deleted'] else '加了'}{what}" + (f"「{t[:40]}」" if t else f"（{at}）")
    T = next(
        (d for d in D if d[0] in ("文字", "內容", "標註的字") and isinstance(d[1], str) and isinstance(d[2], str)), None
    )
    if len(D) == 1 and D[0][0] == "移動" and len(D[0][2]) > 1:
        x, y = D[0][2][:2]
        return None, f"{what}（{at}）" + "、".join(
            f"往{w} {abs(v):.3f}".rstrip("0").rstrip(".")
            for v, w in ((x, "右" if x > 0 else "左"), (y, "上" if y > 0 else "下"))
            if abs(v) > 5e-4
        ) + unit
    if not T:
        return None, f"{what}（{at}）{tell_diff(D)}"
    a, b = (re.findall(r"[φ⌀∅Ø]?\d+(?:\.\d+)?|[A-Za-z]+|\S", plain(v)) for v in T[1:3])
    parts = [
        ("".join(a[i:j]), "".join(b[k:l]))
        for o, i, j, k, l in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
        if o != "equal"
    ]
    if len(parts) > 3:
        parts = [(plain(T[1])[:60], plain(T[2])[:60])]
    say = (
        "、".join(f"「{x}」改成「{y}」" if x and y else f"加了「{y}」" if y else f"拿掉「{x}」" for x, y in parts)
        or "字的格式改了"
    )
    return (
        tuple(parts)
        if len(D) == 1 or all(d[0] in ("文字", "內容", "位置", "插入點", "對齊點", "寬度", "移動") for d in D)
        else None
    ), say


def changes(new, was, c):
    """跟舊版比，改過的地方整理成題目。同一種改字合成一題；其他的，離得近的算一題。舊的線條另外收著，網頁上可以切換改之前、改之後。"""
    old, asks = [], []
    names = {s["n"]: i for i, s in enumerate(was.sheets)}
    hot = {*c["changed"], *c["deleted"], *c["added"]}
    layers = {l.dxf.name: l.description for l in new.doc.layers}
    say = {h: told(h, c, layers, {6: " m", 5: " cm", 4: " mm"}.get(new.doc.units, "")) for h in hot}
    white = {i for i, x in enumerate(was.colors) if x == "#ffffff"}
    G = []
    for si, sh in enumerate(new.sheets):
        oi = names.get(sh["n"], next((i for n, i in names.items() if n.split()[0] == sh["n"].split()[0]), None))
        L = {}
        for i, b in new.views[si][1].items():
            if (h := new.ents[i][0]) in hot:
                L[h] = b
        for i, b in was.views[oi][1].items() if oi is not None else ():
            if (h := was.ents[i][0]) in hot and h not in c["added"]:
                L[h] = join(L[h], b) if h in L else b
        page = max(1, (sh["r"][2] - sh["r"][0]) * (sh["r"][3] - sh["r"][1]))
        alone = {h for h, b in L.items() if say[h][0] or (b[2] - b[0]) * (b[3] - b[1]) > 0.2 * page}
        N = [[h] for h in alone]
        for h in sorted(set(L) - alone, key=lambda h: L[h]):  # 離 5 mm 以內的算同一塊
            near = [
                q
                for q in N
                if q[0] not in alone
                and any(
                    L[h][0] - 500 <= L[k][2]
                    and L[h][2] + 500 >= L[k][0]
                    and L[h][1] - 500 <= L[k][3]
                    and L[h][3] + 500 >= L[k][1]
                    for k in q
                )
            ]
            N = [q for q in N if q not in near] + [sum(near, [h])]
        if sum(q[0] not in alone for q in N) > 8:
            N = [q for q in N if q[0] in alone] + [[h for q in N if q[0] not in alone for h in q]]  # 太碎就整張一起看
        for q in N:
            box = L[q[0]]
            for h in q:
                box = join(box, L[h])
            x, y, w, t = (
                (box[0] + box[2]) / 2,
                (box[1] + box[3]) / 2,
                max(box[2] - box[0], 4000) / 2,
                max(box[3] - box[1], 2500) / 2,
            )
            box = [x - w, y - t, x + w, y + t]  # 太小的，四周也留一點
            ids = {was.eidx[h] for h in q if h in was.eidx}
            old.append(
                [
                    [p[1] if p[1] < 3 else 0, p[3], p[5]]
                    for p in was.sheets[oi]["g"]
                    if p[0] in ids and not (p[1] == 1 and p[2] in white)
                ]
                if oi is not None
                else []
            )
            spot = [si, [round(v) for v in box], [len(old) - 1, sorted(new.eidx[h] for h in q if h in new.eidx)]]
            k = say[q[0]][0] or frozenset(q)
            same = next((g for g in G if g[0] == k), None)
            G.append([k, list(q), [spot]]) if same is None else (
                same[1].extend(h for h in q if h not in same[1]),
                same[2].append(spot),
            )
    for k, q, spots in G:
        n = {t: sum(h in c[t] for h in q) for t in ("changed", "deleted", "added")}
        many = f"，{len(spots)} 處" if len(spots) > 1 else ""
        t = (
            say[q[0]][1]
            if len(q) == 1 or isinstance(k, tuple)
            else "這一塊"
            + "、".join(
                f"{w} {n[t]} 個物件" for t, w in (("changed", "改了"), ("deleted", "刪掉"), ("added", "加了")) if n[t]
            )
        )
        lines = (
            [f"改之後：{x}" for x in dict.fromkeys(new.text.get(h, "").replace("\n", " ").strip()[:90] for h in q) if x]
            if isinstance(k, tuple)
            else [say[h][1] for h in q]
            if len(q) > 1
            else []
        )
        asks.append(
            (
                {
                    "type": "改動",
                    "kind": "跟上次看過的差別",
                    "q": f"{t}{many}，這樣改對嗎？",
                    "facts": lines[:6] + ([f"還有 {len(lines) - 6} 個"] if len(lines) > 6 else []),
                    "chg": spots[0][2],
                    "spots": spots,
                },
                spots[0][0],
                spots[0][1],
                q,
            )
        )
    out = [h for h in hot if not any(h in q for _, q, _ in G)]
    note = [f"設定：{x}" for x in c["settings"]] + (
        [f"有 {len(out)} 個改動的物件不在任何一張圖上：" + "、".join(say[h][1] for h in out[:4])] if out else []
    )
    if note:
        asks.append(
            (
                {
                    "type": "改動",
                    "kind": "跟上次看過的差別",
                    "q": f"圖面上看不出來的改動有 {len(note)} 項，可以嗎？",
                    "facts": note[:8],
                },
                None,
                None,
                out,
            )
        )
    return old, asks


def md(s):
    """夠用就好的 Markdown：標題、粗體、清單、表格。內容一律先跳脫。"""
    out, tab = [], []
    inline = lambda x: re.sub(r"`([^`]+)`", r"\1", re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(x)))

    def flush():
        if tab:
            out.append(
                "<table>"
                + "".join(
                    "<tr>" + "".join(f"<td>{inline(c.strip())}</td>" for c in r.strip("|").split("|")) + "</tr>"
                    for r in tab
                    if not re.fullmatch(r"[|\s:-]+", r)
                )
                + "</table>"
            )
            tab.clear()

    for l in s.splitlines():
        if l.startswith("|"):
            tab.append(l)
            continue
        flush()
        if m := re.match(r"#+\s*(.+)", l):
            out.append(f"<h3>{inline(m[1])}</h3>")
        elif m := re.match(r"(\s*)[-*]\s+(.+)", l):
            out.append(f'<p class="li" style="margin-left:{len(m[1]) * 0.5 + 1}em">{inline(m[2])}</p>')
        elif l.strip():
            out.append(f"<p>{inline(l)}</p>")
    flush()
    return "".join(out)


def beside(path):
    """圖旁邊有什麼就用什麼：review.json、notes.md，需求資料夾（case.toml 寫的 brief，或叫 需求、input 的資料夾）。"""
    d = Path(path).resolve().parent
    need = domain.needs(d)
    M = sorted(need.rglob("*.md"), key=lambda m: (len(m.parts), m)) if need and need.is_dir() else []
    brief = next((m for m in M if m.stem in ("brief", "需求")), M[0] if len(M) == 1 else None)
    return {
        "items": q if (q := d / "review.json").is_file() else None,
        "notes": q if (q := d / "notes.md").is_file() else None,
        "need": need,
        "brief": brief,
    }


def make(path, items=None, brief=None, notes=None, title="", need=None, since=None, out=None):
    """產生審圖頁，回傳 (檔案, 資料, 警告)。沒給的照 beside() 找；since 沒給就跟上一次有人看過或核可過的版本比，寫 "無" 就不比。"""
    import ledger as led
    from vault import Stop as VStop, Vault

    path = Path(path).resolve()
    b = beside(path)
    pick = lambda v, k: Path(v) if v else b[k]
    read = lambda p: Path(p).read_text(encoding="utf-8") if p else ""
    items, brief, notes = pick(items, "items"), pick(brief, "brief"), pick(notes, "notes")
    if not need:  # 需求可能放在子資料夾，要給最外面那一層，別的檔才找得到
        need = (
            b["need"]
            if b["need"] and (not brief or brief.resolve().is_relative_to(b["need"]))
            else brief and brief.parent
        )
    need = need and Path(need)
    L = led.Ledger(path)
    now = path.read_bytes()
    code = hashlib.sha256(now).hexdigest()
    try:
        V = Vault(path.parent)
    except VStop:
        V = None
    name = str(path.relative_to(V.dir)) if V else ""
    back = (lambda ver: V.read(n, name) if (n := V.having(ver, name)) else None) if V else (lambda ver: None)
    with tempfile.TemporaryDirectory() as t:
        if since == "無":
            since = None
        elif since and Path(since).is_file():
            since = (Path(since), f"{Path(since).name}")
        elif V:
            n = V.rev(since)[0] if since else None
            who = ""
            if (
                n is None
                and (seen := [r for r in L.replies if not code.startswith(r["ver"])])
                and (n := V.having(seen[-1]["ver"], name))
            ):
                who = f"，{seen[-1]['time'][:10]} {seen[-1]['by'] or '有人'}看過的"
            if (
                n is None
                and (ok := V.approved())
                and name in ok["approved"][-1]["files"]
                and ok["approved"][-1]["files"][name] != code
            ):
                n = ok["v"]
                who = f"，{ok['approved'][-1]['by']}核可的"
            since = (
                (V.export(n, name, t), f"v{n}{who}")
                if n and not code.startswith(hashlib.sha256(V.read(n, name)).hexdigest())
                else None
            )
        elif since:
            raise Stop(f"找不到 {since}：這個資料夾沒有存過版本")
        spec = json.loads(read(items)) if items else None
        data, warn = build(path, spec, read(brief), read(notes), title, need, since, L if L.pages else None, back)
    bound = data.pop("_bound")
    if L.keep():
        L.page(data, bound)
    out = Path(out or path.with_name("review.html"))
    page = read(HERE / "review_page.html")
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if out.is_dir():
        (out / "data.json").write_text(raw, encoding="utf-8")
        out /= "index.html"
        out.write_text(
            page.replace("/*DATA*/", "").replace(
                "<title>審圖</title>", f"<title>審圖：{html.escape(data['title'])}</title>"
            ),
            encoding="utf-8",
        )
    else:
        out.write_text(
            page.replace("/*DATA*/", base64.b64encode(gzip.compress(raw.encode(), 9, mtime=0)).decode()),
            encoding="utf-8",
        )
    return out, data, warn


def main(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py review", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("dxf", metavar="圖.dxf", help="要給人審的圖")
    for k, m, h in (
        ("--since", "v3", "跟哪一版比（也可以是另一個檔），不寫就是上次有人看過的那一版，寫「無」就不比"),
        ("--items", "review.json", "題目，不寫就用圖旁邊的"),
        ("--notes", "notes.md", "假設和疑問，不寫就用圖旁邊的"),
        ("--need", "需求資料夾", "不寫就用圖旁邊的 需求/ 或 input/"),
        ("--brief", "需求.md", "需求說明是哪一個檔，不寫就自己在需求資料夾裡找"),
        ("--title", "名稱", "網頁的標題，不寫就用工程名稱"),
    ):
        a.add_argument(k, default="", metavar=m, help=h)
    a.add_argument("-o", "--out", metavar="網頁或資料夾", help="存到哪裡，不寫就是圖旁邊的 review.html")
    a = a.parse_args(argv)
    try:
        out, d, warn = make(a.dxf, a.items, a.brief, a.notes, a.title, a.need, a.since, a.out)
    except Stop as e:
        print(f"沒有產生審圖頁：{e}", file=sys.stderr)
        return 1
    kinds = Counter(q["type"] for q in d["items"])
    kept = sum(q.get("past", {}).get("same", False) for q in d["items"])
    print(
        f"{out}　{out.stat().st_size / 1e3:.0f} KB，{len(d['sheets'])} 張圖，{len(d['ents'])} 個物件，版本 {d['ver']}\n  題目：{'、'.join(f'{k} {kinds[k]}' for k in ORDER if kinds[k])}"
        + (f"，其中 {kept} 題上次確認過、沒有再動" if kept else "")
        + (f"\n  跟 {d['since']['say']} 比，改了 {d['since']['n']} 個地方" if d["since"] else "")
        + f"\n  數字：程式對過 {len(d['nums']['ok'])} 個，CAD 自己量的 {len(d['nums']['dim'])} 個，沒有程式對過的 {len(d['nums']['no'])} 個"
    )
    [print("  注意　" + t) for ok, t in d["checks"] if not ok]
    [print("  看一下　" + w.removeprefix("要看一下：")) for w in warn]
    print(
        f"  其他 {sum(ok for ok, _ in d['checks'])} 項程式查過沒問題"
        + (f"，{len(d['known'])} 項已知不改" if d["known"] else "")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
