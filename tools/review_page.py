"""把 DXF 變成一頁審圖網頁：不用裝 CAD，手機或電腦就能看圖、回答要確認的事、標出問題，再把結果傳回來。
用法：python cad.py review 圖.dxf      什麼都不用準備。網頁存在圖旁邊，叫 圖_審圖.html
      python cad.py review 資料夾      裡面每張圖各一頁
題目程式自己從圖上出：「待設計者決定」的每一條（tools/undecided.py）、放水發現的（tools/pour.py）、改過的地方、舊數字還留在哪、沒有程式對過的數字，和領域包固定要問的。
圖旁邊有 review.json、notes.md，需求放在 需求/ 或 input/，會自己找；也可以用 --items、--notes、--brief、--need 指定。給的 -o 如果是資料夾，就拆成 index.html 和 data.json 兩個檔，放到 Claude 網頁上要這樣放。

review.json 可以不寫，只補圖上沒有、程式也查不到的。格式看 cases/03_detention/opus56_r2/review.json，一題可以有：
    type      決定（有好幾種做法，只有人能選）、核對（圖上這樣寫，對不對）、意見（請他寫一句話）。不寫就照答案的選項猜
    q、facts、sheet、box 或 handles、cite（圖上的字）、from（需求的原文）、calc（算式）
    water     這一題講的是放水（cad.py pour）的哪一種發現，像 "體積" 或 ["放流量", "沒有削洪"]，就跟水面的畫面一起問
    list      這一題就是圖上待決定的第幾條，像 ["2"]，程式就不會再問一次。不是第一張有清單的圖，寫 ["D-04 2"]
    now       現在圖上怎麼畫；stop: true 是沒決定之前不能往下做
    answers   [["加深", 0, "池底降 12 cm，放流口要跟著降"], …]：0 是沒事、1 是有問題，後面寫選了會怎樣
不能漏的東西由程式把關：
- 七種嚴重錯（checks/審圖標準.md）每一種都要有題目，或在 na 寫明為什麼不用看；少了會印警告，網頁上也會標紅。
- 題目引用的字（cite）要真的在那張圖上，來源的原文（from）要真的在那個檔裡，算式（calc）重算要對。有一個不對就停下來，不產生網頁。
- 圖上每個數字有沒有程式對過，都記下來；沒對過的在圖上標橘色，自動出一題。
- 跟上次有人看過的版本比，改過的地方自動出題，可以切換改之前、改之後；上次確認過、沒有再動的，不用再答一次。
- 圖上的物件一個一個對過編號；畫不出來、只有外框、沒附上的都會列在網頁上。
網頁是單一檔案，資料壓縮過，不連外，也不會自己把資料送出去。"""

import argparse, base64, datetime, difflib, functools, gzip, hashlib, html, json, os, random, re, shlex, shutil, subprocess, sys
import tempfile, time, traceback
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from han import trad
import ezdxf
from ezdxf import bbox
from ezdxf.addons.drawing import RenderContext, config
from ezdxf.addons.drawing.backend import Backend
from ezdxf.addons.drawing.pipeline import BackendStage2d, ClippingStage2d, LinetypeStage2d
from ezdxf.math import Vec2, Vec3
from facts import apart, say as tell_diff
from ledger import typable, squash
from records import Dxf, rel, said, spread, wording
from ezdxf.path import Command
from ezdxf.render import hatching
from ezdxf.tools.text import fast_plain_mtext
import domain, ezdxf_fix, first, form, outfit, pages, records, verify
import shapely

HERE = Path(__file__).resolve().parent
ORDER = ["查到", "交辦", "決定", "改動", "核對", "意見"]
FOUND = "程式查到的"  # 數字對不上、還沒改的，合成一題
SAW = "agent 看到的"  # agent 自己看圖看到、記下來的（cad.py found），跟程式算出來的分開
NOT_SUM = "這是 agent 看圖看到的，程式沒有算過"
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


@functools.lru_cache(None)
def legible(c):
    """黃、青、亮綠這些在黑底的 CAD 才看得清楚，這一頁是白底：同一個顏色壓暗。灰色照舊，淡的底圖本來就要淡。"""
    v = [int(c[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    if max(v) - min(v) < 0.3 or (y := 0.299 * v[0] + 0.587 * v[1] + 0.114 * v[2]) <= 0.55:
        return c
    return "#" + "".join(f"{round(x * 0.55 / y * 255):02x}" for x in v)


class Collect(Backend):
    """照物件編號收集圖形。為了讓檔案小：座標是整數（圖紙是 0.01 mm）、每一段只存跟前一點的差，虛線只存樣式不拆成小段。
    種類：0 線、1 填色、2 點、3 以上是虛線（減 3 就是 dashes 的第幾個）。"""

    def __init__(self, ox, oy, f, dashes):
        super().__init__()
        self.ox, self.oy, self.f, self.dashes, self.dash, self.out = ox, oy, f, dashes, None, []
        self.words, self.word, self.who = [], None, None  # 每一小段字 (物件, 字, 框)，一大段說明才找得到是哪一行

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
        self.word, self.who = join(self.word or box, box), pr.handle
        key = (pr.handle, pr.layer, fill, legible(pr.color[:7]), round(pr.lineweight, 2))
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
    def draw_text(self, text, transform, properties, cap_height, dxftype="TEXT"):
        self.backend.word = None
        super().draw_text(text, transform, properties, cap_height, dxftype)
        if self.backend.word:
            self.backend.words.append((self.backend.who, text, self.backend.word))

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
        if t in ("TEXT", "MTEXT"):
            return said(e)
        if t == "MULTILEADER":
            return fast_plain_mtext(e.context.mtext.default_content) if e.context.mtext else ""
        if t == "INSERT":
            return "\n".join(said(a) for a in e.attribs if a.dxf.text) or (
                "" if e.dxf.name.startswith("*") else e.dxf.name
            )
        if t == "DIMENSION":
            return "\n".join(said(v) for v in e.virtual_entities() if v.dxftype() in ("TEXT", "MTEXT"))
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


BIG = 100_000  # 不在圖紙上的東西超過這麼多，就不另外放一頁模型空間


def drawn_from(path):
    """把一個檔畫成網頁用的線條。回傳一包：doc、sheets（每張圖的線）、ents（物件）、views（每張圖上每個物件的框）…"""
    raw = Path(path).read_bytes()
    random.seed(0)  # ezdxf 會把填充的起點隨機挪一點點，固定住，同一份圖才會產生一樣的檔
    import xrefs
    from handoff_check import sized, substitute

    doc = sized(path)
    refs = xrefs.marks(path, doc)
    pages.lay_out(doc, path)  # 圖框在模型空間的，一個圖框當一張
    xrefs.load(doc, path)  # 底圖一起放進來看
    msp = doc.modelspace()
    text = {e.dxf.handle: words(e) for l in doc.layouts for e in l}
    kind = {e.dxf.handle: e.dxftype() for l in doc.layouts for e in l}
    up = {
        a.dxf.handle: e.dxf.handle for l in doc.layouts for e in l.query("INSERT") for a in e.attribs
    }  # 圖塊屬性算在圖塊上
    substitute(doc, ezdxf_fix.chinese())  # 字型和行距跟轉圖一樣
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
    pieces = {}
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
        for hd, t, b in be.words:
            pieces.setdefault((eidx[up.get(hd, hd)], len(sheets) - 1), []).append((t, b))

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
        """一個物件為什麼沒畫到：關（圖層關掉或物件隱藏）、空（沒有內容）、外（不在任何視埠裡）、缺（說不出原因，就當網頁漏了）。"""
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

    def model():
        a, b = doc.header.get("$EXTMIN", (1e20,) * 3), doc.header.get("$EXTMAX", (-1e20,) * 3)
        if a[0] >= b[0]:
            x = bbox.extents(msp, fast=True)
            a, b = x.extmin, x.extmax
        add("模型空間", msp, a[0], b[1], 8e5 / max(b[0] - a[0], b[1] - a[1]), None)

    lost, papers = [], [n for n in doc.layout_names_in_taborder() if n != "Model"]
    ports = {n: sum(v.dxf.id != 1 for v in doc.paperspace(n).query("VIEWPORT")) for n in papers}
    if not any(ports.values()) and len(msp):  # 圖紙上只有圖框、沒有視埠：先看模型空間，不要第一眼是空的
        model()
    elif any(ports.values()):  # 只有一個空圖框的那張排最後
        papers.sort(key=lambda n: not ports[n] and len(doc.paperspace(n)) < 30)
    seen = set(drawn)
    for name in papers:
        lay = doc.paperspace(name)
        x0, y0, w, h = pages.paper(lay.dxf)
        add(name, lay, x0, y0 + h, 100, [0, 0, w * 100, h * 100])
        lost += [e for e in lay if e.dxftype() != "VIEWPORT" and e.dxf.handle not in drawn and why(e, []) == "缺"]
    miss = [(e, why(e, areas)) for e in msp if e.dxf.handle not in drawn] if sheets else []
    out = [e for e in msp if e.dxf.handle in seen] if papers else []
    out += [e for e, y in miss if y == "外"]
    off = [e for e, y in miss if y == "關"]
    heavy = len(out) if sheets and not seen and len(out) > BIG else 0  # 太多了，放進來網頁會大到不好傳，只說有多少
    if not seen and not heavy and (not sheets or len(out) > 0.3 * len(msp)):  # 很多東西不在圖紙上，把模型空間也放一頁
        model()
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
        pieces=pieces,
        skips=skips,
        lost=lost,
        out=out,
        off=off,
        blind=blind,
        far=far,
        cut=cut,
        heavy=heavy,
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


def named(R):
    """工程名稱：圖簽上那一格。圖簽沒有用屬性的，找「工程名稱」那幾個字旁邊的，或每張圖都有的「…工程」。都沒有就是空的。空圖紙上留著的不算。"""
    from about import projects

    idle = R.m.get("idle", [])
    got = [t for n, L in projects(R).items() if n not in idle for t in L]
    T = [] if got else R.rows("text is not null and vis = 1 and ref is null and x0 is not null and length(text) < 60")
    got = got or [
        t
        for r in T
        if r["space"] not in idle and re.fullmatch(r"\S{3,24}(?:工程|開發案|計[畫劃])", trad(t := r["text"].strip()))
    ]
    return " ".join(Counter(got).most_common(1)[0][0].split()) if got else ""


def cards(R, eidx):
    """圖上認得的東西，點到它就把數字都列出來，點數字就能改：[[叫什麼, [[哪一種, 圖上的寫法, 單位, 寫在哪幾個物件]], 圖形是哪幾個]]。"""
    import about

    at = lambda L: list(dict.fromkeys(e for h in L if (e := eidx.get(h.lstrip("#"), eidx.get(h.lstrip("#").split(".")[0]))) is not None))  # fmt: skip
    out = []
    for t in about.book(R)["things"]:
        if t["kind"] == "設計數字":
            continue
        V = [[k, v["raw"], v["unit"], E] for k, L in t["values"].items() for v in L if (E := at(v["src"]))][:14]
        shape = at(about.rows_of(R, t))
        if V and (shape or t["src"]):
            say = t["name"] + (f"　{t['kind']}" if t["kind"] else "") + (f"　圖上 {t['n']} 個，改規格會一起變" if t["n"] > 1 and t.get("code") else "")  # fmt: skip
            out.append([say, V, [e for e in at(t["src"]) if e not in shape], shape])
    return out[:500]


def pending(R, g, items, water):
    """圖上「待設計者決定」的每一條都自動出一題，不用再抄一次。review.json 有題目講同一條的（list 寫第幾項）就用那一題。"""
    import undecided

    many = lambda v: [v] if isinstance(v, (str, int)) else v
    given = {str(x) for it in items for x in many(it.get("list", []))}
    F = [f for c in water.get("scenes", []) for f in c["facts"] if f["told"]]
    out = []
    L = undecided.listed(R)
    for q in L:
        no, sheet = q["no"], pages.short(q["sheet"])
        if no and ({f"{sheet} {no}", *([no] if q["sheet"] == L[0]["sheet"] else [])} & given):
            continue  # 只寫號碼的是第一欄的第幾項；別張圖自己的清單要連圖號一起寫
        say, more = undecided.ask(q["text"])
        same = squash(q["text"])[:20]
        K = list(dict.fromkeys(f["k"] for f in F if f["told"]["no"] == no and same in squash(f["told"]["text"])))
        spots = []
        for name, h in [*q["at"], *([] if q["sure"] else [(q["sheet"], q["id"])])]:
            si = next((i for i, s in enumerate(g.sheets) if s["n"] == name), None)
            if si is not None and (b := g.views[si][1].get(g.eidx.get(g.up.get(h, h), g.eidx.get(h)))):
                pad = 2500 if h != q["id"] else 0  # 三角形很小，旁邊 25 mm 一起看
                spots.append([si, [b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad], []])
        it = {
            "type": "決定",
            "kind": "圖上待決定的",
            "q": say,
            "facts": [
                *more,
                f"圖上寫在 {sheet or '模型空間'}" + (f"，待決定的第 {no} 條" if no else "") + f"（#{q['id']}）",
            ],
            "answers": [["照圖上這樣", 0], ["要改", 1], ["看不出來", 0]],
            "stop": any(f["ok"] is False for f in F if f["k"] in K),
            "auto": True,
            "place": spots[:4],
            "bind": [h for _, h in q["at"]],
            "line": [no, q["id"]],  # 決定了要寫回圖上的哪一條
        }
        out.append(it | ({"water": K} if K else {}))
    return out


def leftover(A, B, c, path, eidx, views, warn):
    """改了以後程式找到的兩件事，各出一題、指到圖上：舊的數字還寫在哪、動過的東西現在碰到什麼以前沒碰到的。"""
    import after

    ids = lambda T: list(dict.fromkeys(re.findall(r"#([0-9A-Fa-f]+)\b", " ".join(T))))
    at = lambda H: [[si, list(b[i]), []] for h in H for si, (_, b) in enumerate(views) if (i := eidx.get(h)) in b][:12]
    L, hit, out = after.left(A, B, c, path), after.bumps(A, B, c, path), []
    for x in [x for x in L if x.get("file") in ("review.json", "notes.md")]:  # 這是寫的人要改的，不拿去問審圖的人
        warn.append(f"{x['file']} 還寫著舊的 {x['old']}（{'、'.join(x['at'][:4])}），先改掉")
    L = [x for x in L if x.get("file") not in ("review.json", "notes.md") and x["n"] <= after.MANY]
    if L:
        near = at(ids([t for x in L if "file" not in x for t in x["at"]]))
        q = {
            "q": f"改掉的數字，舊的還寫在 {sum(x['n'] for x in L)} 處：{'、'.join(dict.fromkeys(x['old'] for x in L[:6]))}。要一起改嗎？",
            "facts": [
                f"{x['file'] + ' 的 ' if 'file' in x else ''}{x['old']}{'（已經改成 ' + x['new'] + '）' if x['new'] else ''}：{'；'.join(x['at'][:4])}"
                for x in L[:8]
            ],
            "answers": [["不用改", 0], ["要一起改", 1], ["看不出來", 0]],
        }
        out.append(q | ({"place": near} if near else {}))
    if hit:
        near = at(ids([x["hit"] for x in hit]))
        q = {
            "q": f"改了以後，有 {len(hit)} 處碰到以前沒碰到的東西。可以嗎？",
            "facts": [x["say"] for x in hit[:8]],
            "answers": [["可以", 0], ["不行", 1], ["看不出來", 0]],
        }
        out.append(q | ({"place": near} if near else {}))
    return [{"type": "改動", "kind": "跟上次看過的差別", **q} for q in out]


def usual(D, spec, V, words, again, done, base=(), sheets=()):
    """領域包裡固定要問的。words 是我們圖上的字，base 是底圖上的。有 unless 的是「圖上沒提到的事」：整套圖都找不到那些字才問。review.json 問過同一種的、圖上沒有相關的字的、程式查過沒事的，都不用問；程式查到什麼、為什麼要問，附在題目下面。"""
    why = lambda q: [f"出處：{D.cite(q)}"] if q.get("source") else []
    have = {it["kind"] for it in spec["items"]} | set(spec.get("na", {}))
    T, out = "\n".join(words), []
    A = T + "\n" + "\n".join(base)
    for q in D.asks:
        k = q["kind"]
        if not domain.whole(D, q, A):
            done.setdefault(k, "看起來只是一張詳圖，沒有問整個基地的事")
            continue
        if K := q.get("unless"):
            if domain.wants(q, A) and not domain.mentioned(K, T):
                say = f"整套圖找不到這些字：{'、'.join(K)}"
                out.append(q | {"facts": [say, *why(q)]})
            continue
        if k in have:
            continue
        if q.get("by") == "舊數字" and again:  # 有舊版可以比的，程式自己找，找到了另外出題
            done[k] = "跟舊版比過，程式找了舊的數字還寫在哪"
            continue
        if not domain.wants(q, A):
            done.setdefault(k, "圖上沒有跟這一題有關的字")
            continue
        by = q.get("by", "")
        hit = lambda x: by and (x["by"] == by or x["say"].startswith(by))
        said = [
            x["say"] + (f"。{x['who']} 看過，不改：{x['why']}" if x.get("why") else "")
            for a in ("fix", "look", "known")
            for x in V[a]
            if hit(x)
        ]
        fine = [x["say"] for x in V["ok"] if hit(x)]
        if by not in ("", "放水", "舊數字") and fine and not said:
            done[k] = f"程式查過：{fine[0]}"
            continue
        F = [re.sub(r"[，；]?物件 ?#[^；。）]*", "", s) for s in said[:6]] if by != "放水" else []
        if by == "該附的圖":
            F += [f"現在有 {len(sheets)} 張：{'、'.join(s['n'][:24] for s in sheets[:12])}"] if sheets else []
            F += [f"程式沒有查少了哪一張：{V['sheets']}"] if V.get("sheets") else []
        out.append(q | {"facts": [*q.get("facts", []), *F, *why(q)]})
    for q in out:
        done.pop(q["kind"], None)
    return out


def around(b, sheet):
    """帶人去看的地方，四周留一點，才知道是圖上的哪裡：圖紙是 3 公分，模型空間沒有紙，取整張的 7%。"""
    w = sheet["r"][2] - sheet["r"][0]
    p = 3000 if w < 3e5 else round(0.07 * w)
    return [b[0] - p, b[1] - p, b[2] + p, b[3] + p]


def misprinted(V, g, unit):
    """印錯的尺寸，做成一題放在最前面，可以一個一個點過去看。"""
    P, F, hi = [], [], []
    for t, v, h in V.get("dims", []):
        i = g.eidx.get(g.up.get(h, h))
        P += [[si, around(B[i], g.sheets[si]), []] for si, (_, B) in enumerate(g.views) if i in B][:1]
        hi += [i] if i is not None else []
        F.append(f"印「{t}」，實際 {v:g}{unit}{f'＝{v * 100:g} cm' if unit == ' m' and v < 1 else ''}（#{h}）")
    if not F:
        return []
    more = f"，…共 {len(F)} 個" if len(F) > 4 else ""
    return [
        {
            "type": "決定",
            "kind": "尺寸印錯了",
            "stop": True,
            "q": f"有 {len(F)} 個尺寸，印出來的數字跟實際畫的不一樣，照著做會做錯。要改嗎？",
            "facts": ["；".join(F[:4]) + more, *([] if P else ["這幾個在圖紙上看不到，要開 CAD 看"])],
            "answers": [["要改", 1], ["不用改，理由寫在下面", 0], ["看不出來", 0]],
            "whole": True,
            **({"place": P[:12], "hi": hi[:60]} if P else {}),
        }
    ]


LEAD = ("工程名稱", "尺寸印錯了", FOUND)


def two_projects(V):
    """圖框上寫了兩個不同的工程，做成一題排最前面。套舊圖忘了改圖框，寄出去才發現就來不及了。"""
    J = V.get("jobs", [])
    return [
        {
            "type": "決定",
            "kind": "工程名稱",
            "stop": True,
            "q": f"這個檔的圖框上寫了 {len(J)} 個不同的工程。是不是套舊圖忘了改？",
            "facts": [f"「{t}」：{'、'.join(N[:4])}{'…' if len(N) > 4 else ''}" for t, N in J[:6]],
            "answers": [["要改，對的是哪一個寫在下面", 1], ["沒錯，本來就是不同的工程", 0], ["看不出來", 0]],
            "whole": True,
        }
    ][: len(J)]


def same_cause(L, hints, text):
    """一個數字寫錯，會查出好幾條：逆坡、坡度對不上、溝深對不上。講到同一個物件、同一個數字的併成一條，看得出只要改一個地方。
    hints 是「要看一下」的，像「地面高減溝底不等於溝深」：有的話順便回推那個數字應該是多少。
    回傳 [(說明, 編號, 併了哪幾條, 原因)]，沒有併的原因是空的。"""
    N = r"\d+\.\d+"
    ids = lambda t: re.findall(r"#([0-9A-F]+(?:\.\d+)?)", t)
    seen = Counter(h for t in L for h in dict.fromkeys(ids(t)))
    out, left = [], list(L)
    for h, _ in seen.most_common():
        v = re.fullmatch(rf"[^\d%]*({N})[^\d%]*", " ".join(text.get(h, "").split()))  # 坡度不算，錯的多半是高程
        mine = [t for t in left if h in ids(t) or v and re.search(rf"(?<![\d.]){re.escape(v[1])}(?!\d)", t)]
        if not v or len(mine) < 2:
            continue
        guess = ""
        for t in hints:  # 「地面高」減「設計溝底」其他格都等於「溝深」，第 7 格 102.61 減 101.70 是 0.91，寫的是 0.43（…#29F、#2A0、#2A1）
            m = re.search(
                rf"「([^」]+)」減「([^」]+)」其他格都等於「([^」]+)」，第 \d+ 格 ({N}) 減 ({N}) 是 [-\d.]+，寫的是 ({N})",
                t,
            )
            if m and h in (at := ids(t)[:2]):
                a, b, c = map(float, m.groups()[3:])
                guess = f"。用{m[1 if at[1] == h else 2]}和{m[3]}回推，應該是 {a - c if at[1] == h else b + c:.2f}"
        line = next((m[1] for t in mine if (m := re.search(rf"畫的線在那裡是 ({N})", t))), None)
        if line and not guess:
            guess = f"。照畫的線，應該是 {line}"
        elif line and guess.endswith(line):
            guess += "，畫的線也是"
        full = lambda t: re.sub(r"（[^（）]*物件 #[^（）]*）$", "", t)  # 只有兩條的，算出來多少、標多少都留著
        brief = "／".join(dict.fromkeys(full(t) if len(mine) == 2 else re.split("[：，]", t)[0] for t in mine))
        why = f"「{v[1]}」（#{h}）跟別的對不上，{len(mine)} 條都是它{guess}"
        out.append((f"{why}（{brief}）", h, mine, why))
        left = [t for t in left if t not in mine]
    return out + [(t, next(iter(ids(t)), ""), [t], "") for t in left]


def conflicts(V, g, skip=(), text=()):
    """程式查到數字對不上的（跟需求、跟別張圖、跟畫的線），做成一題。以前收在「程式查過什麼」裡，要點開才看得到，等於沒講。
    已經說好不改的不在這裡；沒印出來的、碰撞、放水有自己的地方。"""
    L = [
        x["say"] for x in V["fix"] if x["by"] == "數字" and "沒印出來" not in x["say"] and not x["say"].startswith(skip)
    ]
    L = [t for t in L if "#" in t or "需求" in t]  # 說不出是哪一個物件的（少了哪個圖層），不是數字對不上
    L += [
        x["say"]
        for x in V["look"]
        if x["by"] != verify.EYE
        and re.search("寫了不同的數字|跟畫的對不上|一個字都沒提到|這個檔裡找不到的尺寸", x["say"])
    ]
    if not L:
        return []
    n = [t.replace("**", "") for t in L]
    twice = {
        t.split("寫")[0] for t in L if re.search("寫 .+，需求", t)
    }  # 「底版厚寫 0.30，需求是 40cm」講過了，不要再說找不到 40
    for i, t in enumerate(L):
        if m := re.match(r"(需求寫了、這個檔裡找不到的尺寸) \d+ 個：(.+?)。(.*)", t):
            X = [x for x in m[2].split("、") if x.split(" ")[0] not in twice]
            L[i] = f"{m[1]} {len(X)} 個：{'、'.join(X)}。{m[3]}" if X else ""
    L = [t for t in L if t]
    J = same_cause(L, [x["say"] for x in V["look"] if x["by"] == "數字"], dict(text))
    J.sort(key=lambda t: "需求" not in t[0])  # 跟需求不一樣的先講
    L, P, hi = [t for t, *_ in J], [], []
    for t, h, *_ in J:  # 一條看一個地方就好
        if at := next((a for x in (h, *re.findall(r"#([0-9A-F]+(?:\.\d+)?)", t)) if x and (a := seat(g, x))), None):
            hi.append(at[0])
            P.append([at[1], around(g.views[at[1]][1][at[0]], g.sheets[at[1]]), []])
    more = [f"還有 {len(L) - 10} 處，在總覽的「程式發現、還沒解決的」"] if len(L) > 10 else []
    return [
        {
            "type": "決定",
            "kind": FOUND,
            "stop": True,
            "q": f"程式查到 {len(L)} 處對不上，圖上還沒改。是畫錯了嗎？",
            "facts": [*(t.replace("**", "") for t in L[:10]), *more],
            "answers": [["對，照每一條改", 1], ["有的不用改，寫在下面", 1], ["看不出來", 0]],
            "whole": True,
            "found": n,  # 併起來以前的每一條，「還沒解決的」才不會再列一次
            "place": P[:12] or [[0, None, []]][: len(g.sheets)],
            "hi": hi[:60],
        }
    ]


def noticed(V, g):
    """agent 自己看圖看到的，一條一題，帶他到那個地方。程式沒有算過，要說清楚。"""
    out = []
    for x in V["look"]:
        if x["by"] == verify.EYE and not x.get("aside"):
            ids = re.findall(r"#([0-9A-F]+(?:\.\d+)?)", x["say"])
            at = [s for h in ids if (s := seat(g, h))]
            P = [[si, around(g.views[si][1][i], g.sheets[si]), []] for i, si in at[:12]]
            out.append(
                {
                    "type": "核對",
                    "kind": SAW,
                    "q": noid(x["say"].removeprefix(verify.SAW)),
                    "facts": [NOT_SUM],
                    "answers": [["要改", 1], ["不用改", 0], ["看不出來", 0]],  # 只按「要改」，會追問是改字還是改圖
                    "bind": ids,
                    "seen": x["say"],
                    **({"place": P, "hi": [i for i, _ in at][:60]} if P else {"whole": True}),
                }
            )
    return out


def findings(V, g, text, R):
    """拖圖進來的人要問的是「我的圖哪裡錯」：查到的一處一題，號碼跟 AutoCAD 裡打 AIN 看到的一樣。
    真的錯還是不算錯，他點一下就記下來，程式準不準也才算得出來。沒有程式對過的數字另外有一題，不在這裡。"""
    words, block = dict(text), None  # block：整塊沒有視埠照到的那一處，(第幾處, 小圖切到哪)
    said = lambda k: [x["say"] for x in V[k] if x["by"] == "數字"]
    cause = {t: why for _, _, L, why in same_cause(said("fix"), said("look"), dict(text)) for t in L if why}
    sums = {f["say"]: f["calc"] for c in V["water"].get("scenes", ()) for f in c["facts"] if f.get("calc")}
    out = []
    for kind, L in (("要改", V["fix"]), ("看一下", V["look"])):
        for x in L:
            # 不是畫錯的收在最後的提醒；設計的事，放水那邊已經出好題目，收在「要設計的人決定的」
            if x.get("aside") or x.get("design"):
                continue
            saw = x["by"] == verify.EYE
            t = plain(x["say"]).removeprefix(verify.SAW)
            q, _, more = t.partition("：")
            if (
                not more or not 5 < len(q) < 33 or re.search("[「（#]", q)
            ):  # 冒號前面不是標題的，整句都是題目，只把編號拿到下面
                tag = r"（([^（）]*#[0-9A-F][^（）]*)）"
                q, more = re.sub(tag, "", t), "；".join(s if "物件" in s else "物件 " + s for s in re.findall(tag, t))
            ids = re.findall(r"#([0-9A-F]+(?:\.\d+)?)", t)
            at = {h: s for h in ids if (s := seat(g, h))}
            at = dict(sorted(at.items(), key=lambda q: len(str(words.get(q[0], ""))) > 60))  # 一大段說明放最後看
            P = [[si, around(g.views[si][1][i], g.sheets[si]), []] for i, si in at.values()]
            P = P or points(t, g.sheets, g.views)
            how = next((c for s, c in sums.items() if x["by"] == "放水" and x["say"].startswith(s)), "")
            why, pic = x["say"] in cause and "同一個原因：" + cause[x["say"]], {}
            if x["say"].startswith(UNSEEN) and ids:
                pic, one, all_ = offsheet(R, ids, whole := x["say"].startswith(UNSEEN[0]))
                if whole:
                    block = x["n"], all_
                elif block and one and x["say"].startswith(UNSEEN[1]) and block[1].contains(one):
                    why = f"跟第 {block[0]} 處是同一件事：那一塊有視埠照到，這些字就印得出來"
            out.append(
                {
                    "type": "查到",
                    "kind": SAW if saw else kind,
                    "n": x["n"],
                    "q": noid(q),
                    "ids": "、".join(ids),  # 他看不到。上次說不算錯的，要同一個東西才算
                    "facts": [f for f in (how and f"怎麼算的：{how}", noid(more), why, saw and NOT_SUM) if f],
                    "answers": [["真的錯", 1], ["不算錯", 0], ["看不出來", 0]],
                    **pic,
                    **({"place": P[:12], "hi": [i for i, _ in at.values()][:60]} if P else {}),
                }
            )
    return out


TECH = r"(?:cad\.py|\.toml|review\.json|\[pour|(?<![\w-])--[a-z])"


def plain(t):
    """check 講給 agent 聽的，變成給拖圖的人看的：他不打指令、不改設定檔，圖層也要說是圖層。"""
    t = re.sub(
        rf"（[^（）]*{TECH}[^（）]*）|，或[^，。；]*{TECH}[^，。；]*", "", t.replace("**", "")
    )  # 只是多給一條路的，前半句留著
    t = re.sub(rf"^(?:要確認|注意)：|。?[^。；]*{TECH}[^。；]*", "", t)
    return re.sub(r"^(\S+) (跨過地界 \d+ 處：.*)。只有放流口可以", r"圖層 \1 的線\2。是放流口就沒關係", t)


def noid(t):
    """拿掉物件編號：他不認得，要看在哪裡，旁邊按「下一個」就到。"""
    ids = r"#[0-9A-F]+(?:\.\d+)?(?:、#[0-9A-F]+(?:\.\d+)?)*"
    return re.sub(rf"（(?:物件 )?{ids}）|(?:^|[，、：]|(?<=；))(?:物件 )?{ids}(?=[）；]|$)", "", t).strip("；")


UNSEEN = ("有一塊圖沒有任何視埠照到", "哪一張都印不出來的字", "剛好落在視埠外")


def offsheet(R, ids, whole=False):
    """圖紙上看不到的東西，在模型裡是什麼樣子：({小圖, 說明}, 它在哪, 小圖到哪)。圖紙上指不出來，不附圖他會以為是網頁壞了。
    whole：整塊都沒有視埠照到，旁邊連著的一起切進來。"""
    from read import look, window

    B = []
    for h in ids:
        if len(s := R.shape({"rows": R.tagged(h)})):
            B.append((s[:, [0, 2]].min(), s[:, [1, 3]].min(), s[:, [0, 2]].max(), s[:, [1, 3]].max()))
    W = [(v["scale"], shapely.Polygon(window(v))) for s in R.sheets for v in s["views"]]
    if not B or not W:
        return {}, None, None
    b = shapely.box(*B[0])
    wide = 60 / min(W, key=lambda q: q[1].distance(b))[0]  # 旁邊多留 60 mm（照最近的那個視埠的比例），看得出在哪裡
    join = lambda a, L: shapely.box(*shapely.total_bounds([a, *L]))  # 一條水平線的框沒有面積，不能用聯集
    for q in B[1:]:  # 離很遠的是別的地方，這張小圖只給第一個地方
        if (q := shapely.box(*q)).distance(b) < wide:
            b = join(b, [q])
    seen = shapely.union_all([w for _, w in W])
    for _ in range(4 if whole else 0):
        x0, y0, x1, y1 = b.bounds
        L = R.I.db.execute(
            "select x0, y0, x1, y1 from obj where space = 'Model' and vis = 1 and x1 >= ? and x0 <= ? and y1 >= ? and y0 <= ?",
            (x0 - wide, x1 + wide, y0 - wide, y1 + wide),
        )
        b = join(b, [q for q in (shapely.box(*x) for x in L) if not q.intersects(seen)])
    x0, y0, x1, y1 = b.bounds
    pad = min(wide, 0.12 * max(x1 - x0, y1 - y0)) if whole else wide
    box = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    with tempfile.TemporaryDirectory() as t:
        q = ",".join(f"{v:.6f}" for v in box)
        look(R, q, () if whole else ["#" + h for h in ids], 900, Path(t, "a.png"), edges=True)
        img = base64.b64encode(Path(t, "a.png").read_bytes()).decode()
    say = "這一塊在模型裡，沒有視埠照到" if whole else "這是模型裡的樣子：紅色的印不出來，藍色虛線是視埠的邊"
    return {"pic": "data:image/png;base64," + img, "cap": say}, shapely.box(*B[0]), shapely.box(*box)


def points(t, sheets, views):
    """一句話裡寫成 (x, y) 的坐標，在哪張圖的哪裡。"""
    P = []
    for x, y in re.findall(r"\((-?\d+(?:\.\d+)?), (-?\d+(?:\.\d+)?)\)", t):
        at = ((si, v, to(float(x), float(y))) for si, (vs, _) in enumerate(views) for v, to in vs)
        on = [(si, p) for si, v, p in at if v[0] <= p[0] <= v[2] and v[1] <= p[1] <= v[3]]
        P += [[si, around([*p, *p], sheets[si]), []] for si, p in on[:1]]
    return P


def where(q, sheets, views, ents, text):
    """固定要問的題目，要到圖上哪裡看：[[第幾張, 框, []]]，和要標黃的物件。撞到的有坐標，就到那裡。
    其他看 see（沒寫就用 when）：圖名對得上的看整張，不然看寫著那些字的地方，一張圖一處：先找畫在圖面上的，再找圖例和說明；字最短的多半是標註。都沒有就從第一張看起。"""
    spot = lambda si, b: [si, around(b, sheets[si]), []]
    P, hi = [], []
    for t in q.get("facts", []) if q.get("by") == "碰撞" else ():
        P += points(t, sheets, views)
    see = q.get("see") or q.get("when") or ""
    see = see if isinstance(see, str) else see[-1]
    if see and not P:
        P = [[si, None, []] for si, s in enumerate(sheets) if q.get("see") and re.search(see, trad(s["n"]), re.I)]
        for si, (vs, B) in enumerate(() if P else views):
            off = lambda b: (
                not any(v[0] <= (b[0] + b[2]) / 2 <= v[2] and v[1] <= (b[1] + b[3]) / 2 <= v[3] for v, _ in vs)
            )
            T = ((trad(" ".join(text.get(ents[i][0], "").split())), i) for i in B)
            if L := [(off(B[i]), len(t) - len(m[0]), i) for t, i in T if (m := re.search(see, t, re.I))]:
                hi.append(min(L)[2])
                P.append(spot(si, B[hi[-1]]))
    return P[:12] or [[0, None, []]][: len(sheets)], hi


def build(path, items=None, brief="", notes="", title="", need=None, since=None, ledger=None, find=None, others=(), mine=False):  # fmt: skip
    """需求資料夾 need 給了，才能核對來源原文和數字。since 是（舊檔的路徑, 說明），會列出跟它比改了什麼。
    others 是同一個資料夾的其他圖（檔名），有的話 review.json 是大家一起用的，不屬於這張的題目跳過，但要說。
    ledger 是審查紀錄，find(版本碼) 找得回舊檔，上次確認過又沒動到的題目就不用再問。
    mine 是畫圖的人自己拖圖進來：先一處一處講哪裡錯，要決定設計的題目整理好讓他轉給人。"""
    import dxf_diff, marks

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
    bad.pop("點", None)  # 孤立的點印出來只有針尖大，不用為它開 CAD
    names = lambda c: "、".join(f"{k} {n} 個" for k, n in c.most_common(5))
    by = lambda es: names(Counter(f"圖層「{layer_of(e)}」" for e in es))

    unit = UNITS.get(doc.header.get("$INSUNITS", 0), "")
    wrote = UNITS.get(doc.said, "沒寫") if doc.said != doc.header["$INSUNITS"] else ""  # 檔案寫的跟看起來的不一樣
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
        checks.append([False, f"有 {g.blind} 個視埠是立體角度，這一頁畫不出來"])
    if g.cut:
        checks.append([False, f"有 {len(g.cut)} 塊填充太密，只畫了一部分"])
    if g.far:
        checks.append([False, f"有 {g.far} 個物件離圖很遠，按「全圖」看不到"])
    if off:
        checks.append([False, f"有 {len(off)} 個物件所在圖層關掉了，圖上看不到（{by(off)}）"])
    empty = len(out) > 0.98 * len(doc.modelspace())  # 圖紙是空的，圖都在模型空間：先打開那一頁，交接那邊也會說
    if out and (g.heavy or not empty):
        more = "。太多了，這一頁沒有放，要看的話用 python cad.py look" if g.heavy else ""
        checks.append(
            [False, f"模型裡有 {len(out):,} 個物件印不出來：在圖紙視埠外面，或圖層在視埠裡關掉（{by(out)}）{more}"]
        )
    checks += [
        [
            bool(unit) and not wrote,
            f"單位：照圖上看是 {unit or '沒設定'}，檔案設定的卻是 {wrote}。這裡照看起來的算；插進別張圖，大小會差很多倍"
            if wrote
            else f"單位：{unit or '沒設定'}",
        ],
        [True, f"尺寸 {len(dims)} 個，手打的數字 {len(typed)} 個"],  # 手打錯的，數字那邊會說是哪一個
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
    from handoff_check import ITEMS

    asks = tuple(ITEMS[k][0] for k in ("dims_stale", "dims_coarse")) if V.get("dims") else ()
    asks += ("圖框上的工程名稱",) if V.get("jobs") else ()
    clash = [] if mine else conflicts(V, g, asks, text)
    eye = [] if mine else noticed(V, g)
    told = {t for it in clash for t in it.pop("found")} | {it.pop("seen") for it in eye}  # 做成題目了，不用再列
    if mine:
        told = {x["say"].replace("**", "") for k in ("fix", "look") for x in V[k]}
    checks += [
        [False, x["say"]] for x in V["fix"] if not x["say"].startswith(asks) and x["say"].replace("**", "") not in told
    ] + [[True, x["say"]] for x in V["ok"]]
    look = [t for x in V["look"] if verify.BARE not in x["say"] and (t := x["say"].replace("**", "")) not in told]
    if real := real_brief(ver):
        checks.insert(0, [real["ok"], real["say"]])

    D = domain.of(path, doc)
    spec = items or {"items": []}
    qs, bound = [], []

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
            if box and not it.get("whole")
            else {"*"}
        )
        if "bind" in it:  # 題目自己就把話講完的：那幾個字、旁邊的線條動了才要重看，旁邊改個數字不用
            near = {*it["bind"], "=", *("~" + h for h in near - {"*", *it["bind"]})}
        qs.append(
            {
                "id": mine and it.get("n") or max((q["id"] for q in qs), default=0) + 1,
                "type": it["type"],
                "kind": it["kind"],
                "q": it["q"],
                "facts": [x.replace("**", "") for x in it.get("facts", [])],
                "from": it.get("from", []),
                "calc": it.get("calc", []),
                "now": it.get("now", ""),
                "stop": bool(it.get("stop")),
                "cite": it.get("cite", []),
                "sheet": si,
                "box": box,
                "open": it["type"] == "意見",
                "answers": it.get("answers") or PLAIN,
                **{
                    k: it[k]
                    for k in (
                        *(
                            "nums",
                            "chg",
                            "spots",
                            "w",
                            "auto",
                            "loose",
                            "whole",
                            "told",
                            "todo",
                            "tag",
                            "pic",
                            "cap",
                            "ids",
                        ),
                        *("key", "who", "whom", "first", "fix", "line", "list"),
                    )
                    if it.get(k)
                },
            }
            | ({"hi": h} if (h := it.get("hi") or lit(it, si, box)) else {})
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
            raise Stop(f"第 {n} 題的 type「{it['type']}」不對，要寫 {'、'.join(ORDER[2:])}")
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
        if P := it.pop("place", None):  # 程式自己找到的地方，第一個是最像的
            si, box = P[0][:2]
            if len(P) > 1:
                it["spots"] = P
        elif it.get("handles"):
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
                raise Stop(f"第 {n} 題的位置不在 {it['sheet']} 的任何視埠裡")
        return it, si, box, it.get("handles", ())

    from read import Reader

    R = Reader(path, quiet=True)
    ask, wrong = [], []
    more = sorted(set(others) - {Path(k.replace("\\", "/")).stem for k in g.refs})  # 掛在底下的底圖不算另一張圖
    for n, it in enumerate(spec["items"], 1):
        if more and it.get("sheet") and not any(s["n"].startswith(it["sheet"]) for s in sheets):
            warn.append(
                f"review.json 第 {n} 題寫的是 {it['sheet']}，這張圖沒有，當作是 {'、'.join(more[:3])} 的，沒有問"
            )
            continue
        try:
            ask.append(fit(n, it))
        except Stop as e:
            wrong.append(str(e))
    lead = two_projects(V) + misprinted(V, g, {"m": " m", "mm": " mm", "cm": " cm"}.get(unit, "")) + clash
    ask += [fit(0, it) for it in (findings(V, g, text, R) if mine else [*lead, *eye])]
    ask += [fit(n, it) for n, it in enumerate(pending(R, g, spec["items"], V["water"]), len(ask) + 1)]
    early = first.load(path)
    for name, it in first.found(early):  # 初審自己加的題目：位置或引用對不起來的不放，說是哪一題
        try:
            ask.append(fit(0, it))
        except Stop as e:
            warn.append(f"{name} 自己加的「{it['q'][:30]}」沒有放進去：{str(e).splitlines()[0].replace('第 0 題', '')}")
    done = {}  # 不用再問的嚴重錯：是誰看過了
    under = [r["text"] for r in R.rows("text is not null and ref is not null")] if g.refs else []
    for it in usual(D, spec, V, [*text.values(), *layers], bool(since), done, under, sheets):
        P, hi = ([], []) if it.get("open") else where(it, sheets, views, ents, text)
        ask.append(fit(0, it | {"place": P, "hi": hi, "whole": True}))  # 帶他去看的地方只是起點，問的是整套圖
    if wrong:  # 一次講完，不要改一題跑一次
        raise Stop((f"有 {len(wrong)} 題對不起來：\n" if len(wrong) > 1 else "") + "\n".join(wrong))
    old, asked = [], ("", ())
    J, Q, did, seen_at, n_loose = marks.List(path), [], None, {}, 0  # 有人交代過要改什麼
    seen = (
        next((p for p in reversed(ledger.pages) if since and p["ver"] == side.result()[0].ver), None)
        if ledger
        else None
    )
    if since:
        was, (A, B) = side.result()[0], (Dxf.open(since[0]), Dxf.open(path))
        diff = dxf_diff.compare(A, B)
        if J.items and J.base.startswith(was.ver):
            did = marks.check(path, J, R, diff)
            Q = marks.asks(J, did)
        old, more, seen_at = changes(g, was, diff, {q["told"]: q["hits"] for q in Q if q.get("hits")})
        if did:  # 有人交代過，這些卻不在交辦單上
            for q in more:
                q[0]["facts"] = [*q[0].get("facts", []), "沒有人交代這一處，是我們自己動的"]
            n_loose = len(more)
        more += [fit(0, it) for it in leftover(A, B, diff, path, eidx, views, warn)]
        ask += more
        hot = {*diff["changed"], *diff["deleted"], *diff["added"], *diff["renumbered"]}
        since = {"say": since[1], "n": len(more) + sum(bool(q.get("hits")) for q in Q), "ver": was.ver}
        if not diff["settings"] and len(hot) <= max(8, 0.05 * len(ents)):  # 改得多的，整張圖要重新看過
            asked = (was.ver, hot)
        # 自己沒有動，但別的改了以後跟它對不起來的數字
        odd = [i for i in nums["no"] if ents[i][0] not in {*seen["orange"], *hot}] if seen and "orange" in seen else []
        if odd:
            P = [[si, list(b[i]), []] for i in odd for si, (_, b) in enumerate(views) if i in b]
            what = "、".join(dict.fromkeys(" ".join(text.get(ents[i][0], "").split())[:24] for i in odd[:6]))
            ask.append(
                fit(
                    0,
                    {
                        "type": "改動",
                        "kind": "跟上次看過的差別",
                        "q": f"改了以後，有 {len(odd)} 個沒動到的數字跟別的對不起來了：{what}。要跟著改嗎？",
                        "facts": ["上次有程式對過，這次對不起來。不一定是錯，但多半是漏了一起改"],
                        "answers": [["不用改", 0], ["要跟著改", 1], ["看不出來", 0]],
                        "place": P[:12],
                    },
                )
            )
    if J.items and not Q:
        did = marks.check(path, J, R)  # 跟收到交辦的那一版比；沒改過就沒有東西好比
        Q = marks.asks(J, did)
    ask += [asked_for(q, g, sheets, views, eidx, seen_at.get(q["told"]), Path(path).parent) for q in Q]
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
            f"底圖 {names} 跟上次有人看的時候不同。先跑 python cad.py rebase 舊底圖 新底圖 --ours {typable(Path(path).name)}，把改了哪裡寫進 review.json"
        )
    if own := V["water"].get("given"):
        checks.insert(0, [False, f"放水用了指定的數字，不是圖上讀到的：{'、'.join(own)}"])
    water = flood(V["water"], ask, g, warn, done) if V["water"].get("scenes") else None
    forms = [
        [
            form.head(f).split("：", 1),
            f["cite"],
            [
                [
                    r["n"],
                    r["part"],
                    r["q"],
                    r["state"],
                    r["say"],
                    next(filter(None, (seat(g, h.lstrip("#")) for h in r["at"])), None),
                ]
                for r in form.brief(f["rows"])
            ],
        ]
        for f in V.get("forms", [])
    ]
    if "why" in V["water"]:
        warn.append(V["water"]["why"].replace("**", ""))
    if nums["no"]:
        by_ = Counter(pages.short(sheets[i]["n"]) for i, (_, b) in enumerate(views) for k in nums["no"] if k in b)
        ask.append(
            (
                {
                    "type": "核對",
                    "kind": "沒有程式對過的數字",
                    "q": "橘色的數字，沒有任何程式對過。有看到不對的嗎？",
                    "loose": True,  # 個數變了不用重問：改到的、改了以後對不起來的，另外有題目
                    "facts": [
                        f"共 {len(nums['no'])} 個：" + "、".join(f"{k} 有 {v} 個" for k, v in by_.items()),
                        "看到不對的，直接點圖上那個數字標出來",
                    ],
                    "answers": [["沒看到不對的", 0], ["有，標在圖上或寫在下面", 1], ["沒有逐一看", 0]],
                    "nums": True,
                    **(
                        {"n": x["n"]}
                        if mine and (x := next((x for x in V["look"] if verify.BARE in x["say"]), 0))
                        else {}
                    ),
                },
                None,
                None,
                (),
            )
        )
    for q in ask if clash else ():  # 固定要問的「跟要求一樣嗎」：程式已經知道的先講，不要問空的
        if re.search("跟.{0,12}(?:要求|需求|計算書).{0,6}一樣", q[0]["q"]):
            q[0]["facts"] = [f"{clash[0]['q'].split('，')[0]}，在另外一題。這裡看它沒有查到的", *q[0].get("facts", [])]
    ask, wait = said_already(ask, J, sheets)
    if not_yet := [q["told"] for q in Q if q.get("todo") and not q.get("hits") and not q.get("tag")]:
        wait.append(f"交辦單第 {'、'.join(map(str, not_yet))} 件還沒有改。改完再給他看，不然他要多看一次")
    warn[:0] = wait
    every = [*text.values(), *under]  # 底圖的字也印得出來
    warn += first.apply(ask, early, lambda c: quoted(c, every), lambda f, t: led.quote(need, f, t), led.compute, PLAIN)
    if mine:
        for it, *_ in ask:
            it["facts"] = [f for f in map(plain, it.get("facts", [])) if f]
            if not it.get("n") and it["type"] not in ("交辦", "改動"):
                first.send(it, it["whom"] or "設計的人")
    [
        put(*q)  # 放水的照水流過的順序，排最前面
        for q in sorted(
            ask,
            key=lambda q: (
                mine and q[0]["type"] != "查到",
                mine and q[0].get("n") or 1e9,
                q[0]["type"] != "交辦",  # 他交代的排最前面，他最想先看這個
                q[0]["kind"] not in LEAD,  # 再來是圖上寫錯的：數字錯了，後面的都不用談
                (first.YOU, first.THEM, first.FINE).index(q[0]["who"]),  # 要他決定的先，照初審建議就好的最後
                q[0].get("w", [99])[0],
                q[0].get("rank", 0) if early else 0,  # 初審把要緊的寫前面
                ORDER.index(q[0]["type"]),
                not (q[0].get("stop") or q[0].get("tag")),
            ),
        )
    ]
    past = (
        ledger.past(
            list(
                zip(
                    [{**q, "sheet": led.on(q, sheets)} for q in qs],
                    map(sorted, bound),
                )
            ),
            g.raw,
            find,
            g.refs,
            asked,
        )
        if ledger and find
        else {}
    )
    for q in qs:
        q |= (
            {"past": {k: past[q["id"]][k] for k in ("by", "time", "ver", "a", "flag", "same", "rest")}}
            if q["id"] in past and q["type"] != "改動"
            else {}
        )
    na = {**done, **spec.get("na", {})}
    cover = [[k, sum(q["kind"] == k for q in qs), na.get(k, "")] for k in D.severe]
    warn += [f"「{k}」沒有題目，也沒寫為什麼不用看" for k, n, y in cover if not n and not y] + [
        f"要看一下：{x}" for x in look
    ]
    return {
        "title": spec.get("title") or title or named(R) or Path(path).stem,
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
        "things": cards(R, g.eidx),
        "sheets": sheets,
        "start": next((i for i, s in enumerate(sheets) if empty and s["n"] == "模型空間"), 0),
        "refs": g.refs,
        "items": qs,
        "lead": LEAD,
        "mine": mine,
        "read_as": measured(R.m) if mine else "",
        "read_why": why_unit(R.m) if mine else "",
        "aside": [
            plain(x["say"]) for k in ("fix", "look") for x in V[k] if x.get("aside") and verify.BARE not in x["say"]
        ]
        if mine
        else [],
        **({"tool": outfit.edition()} if mine else {}),  # 好幾個人試的時候，才知道是哪一版說的
        "cover": cover,
        "checks": [[ok, t.replace("**", "").replace("，或跑 check --real", "")] for ok, t in checks],
        "at": {
            h: at
            for t in [*(t for ok, t in checks if not ok), *look, *(f for q in qs for f in q["facts"])]
            for h in dict.fromkeys(re.findall(r"#([0-9A-F]+(?:\.\d+)?)", t))
            if (at := seat(g, h))
        },  # 說明裡提到的物件在哪一張，點編號就過去
        "look": [t.replace("，或跑 check --real", "") for t in look],
        "known": [[x["say"], f"{x['why']}（{x['who']}，{x['time']}）"] for x in V["known"]],
        "real": real and {k: real[k] for k in ("engine", "autocad", "date", "ok")},
        "nums": nums,
        "water": water,
        "dry": V["water"].get("dry"),
        "forms": forms,
        "mark": next(
            (
                m[0]
                for r in R.rows("text like '%初稿%'")
                if (m := re.search(r"初稿[，,、 ]*未經[^\s。]{2,12}審核", trad(r["text"])))
            ),
            "",
        ),
        "since": since,
        "told": tally(Q),
        "loose": f"有 {n_loose} 處沒有人交代，但是也動了，列在「改過的地方」" if n_loose else "",
        "old": old,
        "brief": md(brief),
        "notes": md(notes),
        "_bound": {q["id"]: sorted(b) for q, b in zip(qs, bound)},
        "_loose": unread(nums["no"], ents, text, sheets, views),
        "_check": V,
    }, warn


def said_already(ask, J, sheets):
    """他在審圖頁上說過要怎麼改、已經進了交辦單的那幾題，不用同一件事問兩次：改好了沒，在交辦那一題看。回傳 (剩下的題目, 要說的話)。"""
    import ledger as led

    mine, out, say = [o for o in J.items if o.get("topic")], [], []
    for q in ask:
        it, si = q[:2]
        k = led.key({**it, "sheet": "" if si is None or it.get("whole") else sheets[si]["n"]})
        o = next(
            (
                o
                for o in reversed(mine)
                if it["type"] == "決定"
                and not it.get("w")
                and (
                    o["qkey"] == k  # 改的時候把題目裡的數字也換掉了，還是同一題
                    or it["kind"] == o["tkind"]
                    and difflib.SequenceMatcher(None, squash(it["q"]), squash(o["topic"])).ratio() > 0.8
                )
            ),
            None,
        )
        if not o:
            out.append(q)
        elif o.get("done") and it.get("line"):
            no = f"第 {it['line'][0]} 條" if it["line"][0] else f"#{it['line'][1]}"
            say.append(f"圖上待決定的{no}已經決定、也處理完了，圖上還沒有改：python cad.py reply 圖 --write 會寫上去")
    return out, say


def asked_for(q, g, sheets, views, eidx, seen, folder):
    """別人交代的一件 → 審圖頁的一題：(題目, 第幾張, 框, 看的物件)。改好的附前後；要他選的，一個選項一處；其他的帶他到程式以為的那個地方。"""
    si = next((i for i, s in enumerate(sheets) if s["n"] == q["sheet"]), None)

    def at(name, ents, box):
        """這幾個物件，或圖紙上的這一塊（mm，左下角是 0,0），在頁面上的哪裡。"""
        i = next((i for i, s in enumerate(sheets) if s["n"] == name), None)
        E = [eidx.get(g.up.get(h, h), eidx.get(h.split(".")[0])) for h in (e.lstrip("#") for e in ents)]
        if i is None:
            i = next((i for i, (_, B) in enumerate(views) for e in E if e in B), None)
        if i is None:
            return None
        b = None
        for e in E:
            if c := views[i][1].get(e):
                b = join(b, c) if b else c
        if not b and box:
            r = sheets[i]["r"]
            b = [r[0] + box[0] * 100, r[3] - box[3] * 100, r[0] + box[2] * 100, r[3] - box[1] * 100]
        return b and [i, [round(b[0] - 2500), round(b[1] - 2000), round(b[2] + 2500), round(b[3] + 2000)], []]

    it = {k: q[k] for k in ("type", "kind", "told", "q", "facts", "answers", "tag", "todo") if k in q}
    if q.get("pic") and (f := folder / q["pic"]).is_file() and f.stat().st_size < 9e4:
        it["pic"] = "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode()
    P = seen or [x for o in q.get("picks", []) if (x := at(o["sheet"], o["ents"], o.get("box")))]
    P = P or ([x] if (x := at(q["sheet"], q["ents"], q["box"])) else [])
    if not P:
        return it, si, None, ()
    if len(P) > 1:
        it["spots"] = P
    if P[0][2]:
        it["chg"] = P[0][2]
    else:
        E = [eidx.get(g.up.get(h, h)) for h in (e.lstrip("#") for o in (q.get("picks") or [q]) for e in o["ents"])]
        it["hi"] = sorted({e for e in E if e is not None})[:60]
    return it, P[0][0], P[0][1], q.get("hits", ())


def unread(no, ents, text, sheets, views):
    """沒有程式對過的數字，一張圖一行：「D-03：#AA3「集水坑 50×50×30 cm」、…」。給初審一個一個看，不用自己找。"""
    out = defaultdict(list)
    for i in no:
        at = next((pages.short(sheets[k]["n"]) for k, (_, b) in enumerate(views) if i in b), "沒印出來")
        out[at].append(f"#{ents[i][0]}「{' '.join(text.get(ents[i][0], '').split())[:40]}」")
    return [f"{k}：{'、'.join(v)}" for k, v in out.items()]


def tally(Q):
    """「你交代的」那一段旁邊的一句話：幾件改好了、幾件還沒、幾件要他選。"""
    n = Counter(
        "沒有照改"
        if q["answers"][0][0] == "可以不改"
        else "改好了"
        if q.get("hits")
        else "要你說清楚"
        if q.get("tag")
        else "還沒改"
        for q in Q
    )
    return "、".join(f"{v} 件{k}" for k, v in n.items())


def seat(g, h):
    """這個物件是第幾個、在哪一張圖上最大：[第幾個, 第幾張]。哪一張都沒有就是 None。"""
    i = g.eidx.get(g.up.get(h, h), g.eidx.get(h.split(".")[0]))
    S = [((b[2] - b[0]) * (b[3] - b[1]), si) for si, (_, B) in enumerate(g.views) if (b := B.get(i))]
    return [i, max(S)[1]] if S else None


def flood(W, ask, g, warn, done):
    """放水的結果放進審圖頁：每個數字在哪張圖的哪裡；圖上沒講的自動出題。review.json 的題目寫了 water（是哪一種發現），就放到那種情況裡一起問。"""
    import pour

    K = {}
    for i, c in enumerate(W["scenes"]):
        for j, f in enumerate(c["facts"]):
            K.setdefault(f["k"], (i, []))
            if K[f["k"]][0] == i:
                K[f["k"]][1].append(j)
    have = set()
    if not any(c["skip"] for c in W["scenes"]):  # 每一種情況都算到了，領域包裡問同一件事的題目就不用再問
        gone = [q for q in ask if q[0].get("by") == "放水"]
        ask[:] = [q for q in ask if q[0].get("by") != "放水"]
        done |= {q[0]["kind"]: "放水算過了，結果在放水那一頁" for q in gone}
    for it, *_ in ask:
        if want := it.get("water"):
            if want == pour.WAY:
                it["w"] = [0, []]
                have.add((0, pour.WAY))
                continue
            hit = [K[k] for k in ([want] if isinstance(want, str) else want) if k in K]
            if hit:
                i = hit[0][0]
                it["w"] = [i, sorted({j for a, J in hit if a == i for j in J})]
                have |= {(i, W["scenes"][i]["facts"][j]["k"]) for j in it["w"][1]}
            else:
                warn.append(f"「{it['q']}」寫了 water: {want}，放水沒有這一條，當成一般的題目問")
    ask += [({**q, "bind": []}, None, None, q.pop("handles")) for q in pour.todo(W, W["scenes"], have)]

    def spot(h, nums=()):
        """這個物件是第幾個、在哪一張圖上最大。一大段說明，再加上寫著那個數字的那一行在哪。"""
        if not (q := seat(g, h)):
            return None
        i, si = q
        P = g.pieces.get((i, si), [])
        wide = lambda t: sum(1 if ord(c) > 0x2E7F else 0.55 for c in t)
        for n in filter(None, (getattr(h, "raw", ""), *nums)) if len(P) > 1 else ():
            for t, b in P:
                if m := re.search(rf"(?<!\d)(?<!\d\.){re.escape(n)}(?!\.?\d)", t):  # 最後一個是數字大概在這一行的哪裡
                    return [i, si, *b, round(b[0] + (b[2] - b[0]) * wide(t[: m.start()] + n[: len(n) // 2]) / wide(t))]
        if not P:
            return [i, si]
        same = next((k for k in range(1, len(P)) if P[k][0] == P[0][0]), len(P))  # 兩個視埠都印了的，只取一處
        B = list(zip(*(b for _, b in P[:same])))  # 只要字，不要引線和箭頭
        return [i, si, min(B[0]), min(B[1]), max(B[2]), max(B[3])]

    def region(space, box):
        """模型裡的一塊範圍，在哪一張圖紙的哪裡。印在好幾個視埠的，挑露出來最多的那一個。"""
        C = []
        for si, (vs, _) in enumerate(g.views):
            for r, to in vs if space == "Model" else ():
                P = [to(x, y) for x in box[::2] for y in box[1::2]]
                b = [min(p[0] for p in P), min(p[1] for p in P), max(p[0] for p in P), max(p[1] for p in P)]
                c = [max(b[0], r[0]), max(b[1], r[1]), min(b[2], r[2]), min(b[3], r[3])]
                if c[2] > c[0] and c[3] > c[1]:
                    C.append(((c[2] - c[0]) * (c[3] - c[1]), [None, si, *(round(v) for v in c)]))
        return max(C)[1] if C else None

    W["read"] = [[k, t, next(filter(None, map(spot, H)), None)] for k, t, H in W["read"]]
    W.pop("given", None)
    for c in W["scenes"]:
        for f in c["facts"]:
            nums = sorted(set(re.findall(r"\d+(?:\.\d+)?", f["calc"] + f["say"])), key=len, reverse=True)
            see = region(*q) if (q := f.pop("see", None)) else None
            f["src"] = [["", *see]] if see else [[getattr(h, "key", ""), *s] for h in f["src"] if (s := spot(h, nums))]
            if q := f["told"]:
                f["told"] = {"no": q["no"], "text": q["text"], "at": spot(q["id"]), "sheet": pages.short(q["sheet"])}
    return W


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
    if len(parts) > 3 or max(len(plain(v)) for v in T[1:3]) > 60:  # 整段說明只改一句：只拿那一句，前面留幾個字
        parts = [(h + x, h + y) for h, x, y in apart(plain(T[1]), plain(T[2]))]
    say = (
        "、".join(f"「{x}」改成「{y}」" if x and y else f"加了「{y}」" if y else f"拿掉「{x}」" for x, y in parts[:4])
        or "字的格式改了"
    ) + (f"，還有 {len(parts) - 4} 處，切換改之前、改之後看" if len(parts) > 4 else "")
    return (
        tuple(parts)
        if len(D) == 1 or all(d[0] in ("文字", "內容", "位置", "插入點", "對齊點", "寬度", "移動") for d in D)
        else None
    ), say


def changes(new, was, c, mine=None):
    """跟舊版比，改過的地方整理成題目。同一種改字合成一題；其他的，離得近的算一題。舊的線條另外收著，網頁上可以切換改之前、改之後。
    mine 是 {交辦第幾件: [改了哪幾個]}，那幾個不在這裡問，只回傳它們的前後：(舊的線條, 題目, {第幾件: [地方]})。"""
    old, asks = [], []
    mine, seen = mine or {}, {}
    own = {h for q in mine.values() for h in q}
    names = {s["n"]: i for i, s in enumerate(was.sheets)}
    hot = {*c["changed"], *c["deleted"], *c["added"]}
    layers = {l.dxf.name: l.description for l in new.doc.layers}
    say = {h: told(h, c, layers, {6: " m", 5: " cm", 4: " mm"}.get(new.doc.units, "")) for h in hot}
    white = {i for i, x in enumerate(was.colors) if x == "#ffffff"}
    G = []

    def spot(si, oi, L, q):
        """這幾個物件在這張圖上的一處：[第幾張, 框, [舊的線條放第幾個, [新的物件]]]。"""
        box = L[q[0]]
        for h in q:
            box = join(box, L[h])
        x, y, w, t = (
            (box[0] + box[2]) / 2,
            (box[1] + box[3]) / 2,
            max(box[2] - box[0], 4000) / 2,
            max(box[3] - box[1], 2500) / 2,
        )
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
        # 太小的，四周也留一點
        return [
            si,
            [round(v) for v in (x - w, y - t, x + w, y + t)],
            [len(old) - 1, sorted(new.eidx[h] for h in q if h in new.eidx)],
        ]

    for si, sh in enumerate(new.sheets):
        oi = names.get(sh["n"], next((i for n, i in names.items() if pages.short(n) == pages.short(sh["n"])), None))
        L = {}
        for i, b in new.views[si][1].items():
            if (h := new.ents[i][0]) in hot:
                L[h] = b
        for i, b in was.views[oi][1].items() if oi is not None else ():
            if (h := was.ents[i][0]) in hot and h not in c["added"]:
                L[h] = join(L[h], b) if h in L else b
        page = max(1, (sh["r"][2] - sh["r"][0]) * (sh["r"][3] - sh["r"][1]))
        for n, q in mine.items():
            if q := [h for h in q if h in L]:
                seen.setdefault(n, []).append(spot(si, oi, L, q))
        L = {h: b for h, b in L.items() if h not in own}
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
            k = say[q[0]][0] or frozenset(q)
            same = next((g for g in G if g[0] == k), None)
            G.append([k, list(q), [spot(si, oi, L, q)]]) if same is None else (
                same[1].extend(h for h in q if h not in same[1]),
                same[2].append(spot(si, oi, L, q)),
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
    out = [h for h in hot if h not in own and not any(h in q for _, q, _ in G)]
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
    return old, asks, seen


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


def page_of(path):
    """這張圖的審圖頁叫什麼。一個資料夾有好幾張圖的時候不會互相蓋掉，傳給人也看得出是哪一張。"""
    p = Path(path)
    return p.with_name("review.html" if p.stem == "output" else f"{p.stem}_審圖.html")


def beside(path):
    """圖旁邊有什麼就用什麼：review.json（一張圖自己的叫 圖名_審圖.json）、notes.md，需求資料夾（case.toml 寫的 brief，或叫 需求、input 的資料夾）。"""
    p = Path(path).resolve()
    d = p.parent
    need = domain.needs(d)
    M = sorted(need.rglob("*.md"), key=lambda m: (len(m.parts), m)) if need and need.is_dir() else []
    brief = next((m for m in M if m.stem in ("brief", "需求")), M[0] if len(M) == 1 else None)
    return {
        "items": next((q for q in (page_of(p).with_suffix(".json"), d / "review.json") if q.is_file()), None),
        "notes": q if (q := d / "notes.md").is_file() else None,
        "need": need,
        "brief": brief,
    }


def bases(L):
    """上次那一頁掛了哪些底圖（相對路徑）。"""
    return [
        k.replace("\\", "/") for k in (L.last_refs() or {}) if not Path(k).is_absolute() and ".." not in Path(k).parts
    ]


def beside_it(path, L, t):
    """舊版放到暫存的地方時，底圖也要在旁邊。用現在的：底圖換過會另外出一題。"""
    for k in bases(L):
        if (path.parent / k).is_file() and not Path(t, k).exists():
            Path(t, k).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(path.parent / k, Path(t, k))


def make(path, items=None, brief=None, notes=None, title="", need=None, since=None, out=None, dry=False, mine=False):
    """產生審圖頁，回傳 (檔案, 資料, 警告)。沒給的照 beside() 找；since 沒給就跟上一次有人看過或核可過的版本比，寫 "無" 就不比。
    dry：只要題目，不寫網頁也不記紀錄。mine：畫圖的人自己拖進來的；agent 準備過題目或初審的，照那一份給人看。"""
    import ledger as led, marks
    from vault import Stop as VStop, Vault

    path = Path(path).resolve()
    b = beside(path)
    pick = lambda v, k: Path(v) if v else b[k]
    read = lambda p: wording(p) if p else ""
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
    name, kept, lost = rel(path, V.dir) if V else "", led.Kept(path), ""
    back = lambda ver: (V.read(n, name) if V and (n := V.having(ver, name)) else None) or kept.read(ver)
    with tempfile.TemporaryDirectory() as t:
        if since == "無":
            since = None
        elif since and Path(since).is_file():
            since = (Path(since), f"{Path(since).name}")
        elif since:
            if not V:
                raise Stop(f"找不到 {since}：這個資料夾沒有存過版本")
            n = V.rev(since)[0]
            same = code.startswith(hashlib.sha256(V.read(n, name)).hexdigest())
            since = None if same else (V.export(n, name, t), f"v{n}")
        elif (
            (J := marks.List(path)).items
            and J.base != code
            and any(map(marks.open_, J.items))
            and (raw := marks.kept(path, J.base))
        ):
            beside_it(path, L, t)
            since = (marks.put(t, path, raw), "收到交辦的那一版")
        else:
            since = None
            seen = next((r for r in reversed(L.replies) if not code.startswith(r["ver"])), None)
            who = seen and f"{seen['time'][:10]} {seen['by'] or '有人'}看過的"
            if seen and V and (n := V.having(seen["ver"], name)):
                since = (V.export(n, name, t), f"v{n}，{who}")
            elif seen and (raw := kept.read(seen["ver"])):
                Path(t, path.name).write_bytes(raw)
                beside_it(path, L, t)
                since = (Path(t, path.name), who)
            elif seen:
                lost = f"上次看過的那一版（{seen['ver']}，{who}）沒有留底，比不出改了哪裡，每一題都要重看。手上有舊檔就加 --since 舊檔.dxf"
            if (
                not since
                and V
                and (ok := V.approved())
                and name in ok["approved"][-1]["files"]
                and ok["approved"][-1]["files"][name] != code
            ):
                since = (V.export(ok["v"], name, t), f"v{ok['v']}，{ok['approved'][-1]['by']}核可的")
        spec = json.loads(read(items)) if items else None
        others = {p.stem for p in path.parent.iterdir() if p.suffix.lower() in (".dxf", ".dwg")} - {path.stem}
        mine = mine and not spec and not first.files(path)
        data, warn = build(
            path, spec, read(brief), read(notes), title, need, since, L if L.pages else None, back, others, mine
        )
    if dry:
        return None, data, warn
    bound, _, found = data.pop("_bound"), data.pop("_loose"), data.pop("_check")
    warn += [lost] if lost else []
    size = 0
    if L.keep():
        L.page(data, bound)
        if not V or name in V.dirty():
            V and V.ignore(".審圖/")
            size = kept.save(now, code)
    out = Path(out or page_of(path))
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
            newline="\n",
        )
    else:
        out.write_text(
            page.replace("/*DATA*/", base64.b64encode(gzip.compress(raw.encode(), 9, mtime=0)).decode()),
            encoding="utf-8",
            newline="\n",  # 同一份圖，在 Windows 和 Mac 做出來的要一模一樣
        )
    return out, data | {"kept": size, "check": found}, warn


def counted(d):
    """拖圖進來的人只要知道查到幾處、幾處要改。"""
    K = Counter(q["kind"] for q in d["items"] if q["type"] == "查到")
    a, b = K["要改"], K["看一下"]
    saw = f"。agent 看圖另外看到 {K[SAW]} 處，程式沒有算過" if K[SAW] else ""
    if not a + b:
        return (
            "程式沒有查到錯" + saw if saw else "沒有查到錯"
        ) + "。它查的是字、線、數字對不對得起來，設計對不對還是要人看"
    how = f"{a} 處要改，{b} 處要看一下" if a and b else "都要改" if a else "都只是要看一下，不一定是錯"
    return f"查到 {a + b} 處：{how}{saw}"


def measured(m):
    """這張圖照什麼單位看的。m 是讀圖的概況。認錯單位，後面全部都會亂報，所以先講。"""
    if m["unit"] == "不知道":
        return "單位看不出來，長度和大小都不能信"
    odd = m["unit_said"] and m["unit_said"] != m["unit"] and not m.get("unit_saw")
    return f"單位照{m['unit']}看" + (f"（檔案寫的是{m['unit_said']}）" if odd else "")


def why_unit(m):
    """憑什麼說是這個單位，挑一句他自己對得出來的。"""
    L = [x for x in m.get("why_unit", ()) if f"是{m['unit']}" in x and not x.startswith("檔案")]
    return next((x for x in L if x.startswith("字高")), L[0] if L else "")


def plainly(out, d, warn):
    """拖圖進來的人看的：做好了、在哪裡、查到幾處、旁邊多了什麼。版本、物件個數、怎麼初審是給 agent 看的，不印。"""
    n, stop = len(d["items"]), sum(bool(q.get("stop")) for q in d["items"])
    rest = sum(q.get("who") == first.THEM for q in d["items"])
    if d.get("mine"):
        what = [
            f"{counted(d)}。"
            + "在網頁上一處一處看，真的錯還是不算錯，點一下就好。" * any(q["type"] == "查到" for q in d["items"])
        ]
        what += [f"  另外 {rest} 題要設計的人決定，不是你的就不用答。"] if rest else []
        what += (
            [f"  還有 {len(d['aside'])} 件提醒（送件要附的、出圖設定、沒有算到的），不是畫錯。"] if d["aside"] else []
        )
        what += [f"  先補這個，再拖一次：{x['say']}" for x in d["check"]["fix"] if x["say"].startswith("外部參照")]
    else:
        what = [f"要你看 {n} 題" + (f"，前面 {stop} 題最要緊" if 0 < stop < n else "") if n else "沒有要你決定的"]
    return "\n".join(
        [
            "做好了，瀏覽器會自己打開。沒有打開的話，雙擊這個檔：",
            f"  {out}",
            f"  {len(d['sheets'])} 張圖，{d['read_as'] + '，' if d.get('read_as') else ''}{what[0]}",
            *what[1:],
            *(f"  要注意：{t}" for w in warn if not re.search("^要看一下|也沒寫為什麼", w) and (t := plain(w))),  # 前一種在網頁上，後一種是講給準備題目的 agent 聽的
            *([] if d.get("acad") is None else in_acad(d["acad"], bool(d.get("mine")))),
            *(["  這張圖正開在 AutoCAD 裡：這裡看的是上次存檔的樣子，剛改的要先存檔再拖一次。"] if d.get("open") else []),
            "  你的原圖沒有動。旁邊多了這個網頁、審查紀錄.json、.審圖 資料夾"
            + ("" if d.get("acad") is None else "，和 AutoCAD 讀的 .agent 清單")
            + ("；改完存檔，再拖一次就好，說過「不算錯」的不會再問。" if d.get("mine") else "；改完再拖一次，只會問改到的。"),
        ]
    )  # fmt: skip


def in_acad(n=None, same=False):
    """拖圖進來的人多半開著 AutoCAD：跟他說在自己的圖上怎麼一處一處看。n：有幾個地方跳得過去，不寫就是沒有算；same：號碼跟網頁一樣。"""
    import acad

    if n == 0:  # 載入了才發現沒有地方可以跳，會以為是工具壞了
        return ["  這次沒有查到指得出位置的毛病，不用到 AutoCAD 裡一處一處看，看網頁就好。"]
    how = "在 AutoCAD 打開這張圖，" + ("" if acad.ready() else f"把 {acad.LSP} 拖進圖面，")
    return [
        f"  想在 AutoCAD 裡一處一處看：{how}打 AIN，按 Enter 看下一處{'，號碼跟網頁一樣' if same else ''}。整份清單打 AIL"
    ]


def tell(out, d, warn, short=False):
    """做好一頁以後印什麼。一次做好幾張的只印一行。"""
    if short == "plain":
        return plainly(out, d, warn)
    if short == "each":
        return f"{d['file']}　{counted(d).split('。')[0]}"
    kinds = Counter(q["type"] for q in d["items"])
    kept = sum(q.get("past", {}).get("same", False) for q in d["items"])
    W = d.get("water")
    head = f"{out}　{out.stat().st_size / 1e3:.0f} KB，{len(d['sheets'])} 張圖，"
    asks = f"題目 {len(d['items'])} 題：{'、'.join(f'{k} {kinds[k]}' for k in ORDER if kinds[k])}" + (
        f"，其中 {kept} 題上次確認過、沒有再動" if kept else ""
    )
    if short:
        bad = sum(not ok for ok, _ in d["checks"])
        return (
            head
            + asks
            + (f"，放水 {len(W['scenes'])} 種情況" if W else "，**放水沒有跑**" if d.get("dry") else "")
            + (f"，**{bad} 件先看**" if bad else "")
        )
    L = [f"{head}{len(d['ents'])} 個物件，版本 {d['ver']}", "  " + asks]
    L.append(
        "  分給誰看："
        + first.count(d["items"])
        + (
            ""
            if any(q.get("first") for q in d["items"])
            else "。還沒有初審，題目全部留給人；先初審：加 --first 看怎麼寫"
        )
    )
    if wrong := [q["q"] for q in d["items"] if q["kind"] in LEAD]:
        L.append(f"  **先改好再給人看**：{'；'.join(wrong)}。決定不改的，用 cad.py known 記下理由")
    if n := sum(bool(q.get("auto")) for q in d["items"]):
        L.append(f"  程式從圖上讀出來的 {n} 題：圖上「待設計者決定」的每一條、放水發現的，不用另外寫")
    if d["since"]:
        L.append(f"  跟 {d['since']['say']} 比，改了 {d['since']['n']} 個地方")
    L.append(
        f"  數字：程式對過 {len(d['nums']['ok'])} 個，CAD 自己量的 {len(d['nums']['dim'])} 個，沒有程式對過的 {len(d['nums']['no'])} 個"
    )
    if d.get("kept"):
        L.append(f"  送審的這一版留了一份在 .審圖/（{d['kept'] / 1e3:.0f} KB），下次改完再審，只會問改到的")
    from verify import few

    how = "網頁上都有，或用 cad.py check 圖 --all"
    L += few(["  注意　" + t for ok, t in d["checks"] if not ok], how=how)
    L += few(["  看一下　" + w.removeprefix("要看一下：") for w in warn], how=how)
    return "\n".join(
        [
            *L,
            f"  其他 {sum(ok for ok, _ in d['checks'])} 項程式查過沒問題"
            + (f"，{len(d['known'])} 項已知不改" if d["known"] else ""),
        ]
    )


def one(job):
    """一張圖一頁。一次做好幾張的時候，每張在自己的程序裡做；一張做不出來，別張照做。"""
    path, kw, short, domain.SET, pre, dropped = job
    try:
        out, d, warn = make(path, **kw, dry=pre, mine=dropped)
        if pre:
            return True, first.brief(path, d["items"], d["sheets"], d["_loose"]), None
        if dropped:
            import acad
            from vault import opened

            d["acad"], d["open"] = acad.after_review(path, d["check"], bool(d.get("mine"))), opened(path)
        return True, tell(out, d, warn, short), out
    except (Stop, first.Bad, domain.Bad, records.Bad, ValueError, FileNotFoundError, ezdxf.DXFError) as e:
        why = re.sub(r"，或 python cad\.py [\w -]+", "", str(e)) if dropped else e  # 拖圖進來的人不打指令
        return False, f"{path}：沒有產生審圖頁：{why}" if Path(path).exists() else f"找不到 {path}", None


def each(job):
    """一次做好幾張：有一張讓程式自己出錯，別張照做，那個錯留到最後再報。"""
    try:
        return one(job)
    except Exception as e:
        e.add_note(traceback.format_exc())  # 換程序以後只剩這一句話，從哪裡來的要自己帶著
        return e, f"{Path(job[0]).name}　沒有做出來，程式自己出錯了", None


SAMPLE = HERE.parent / "範例" / "排水溝（故意畫錯）.dxf"


def ask():
    """雙擊打開、沒有給圖的時候，請他把圖拖進視窗；什麼都沒拖就用範例。拖進來的路徑有空格，Windows 會加引號，Mac 會加反斜線。"""
    s = input(
        "把圖（DXF、DWG）或整個資料夾拖進這個視窗，再按 Enter。\n審查意見來了，就把圖和會議紀錄都拖進來。\n"
        "想先試試看，直接按 Enter，會用附的範例：\n"
    ).strip()
    return paths(s) if s else [str(SAMPLE)]


def bye(f=None):
    """用 審圖.cmd 打開的才問：看完再關視窗。只有一張圖的，單位認錯了可以在這裡改，記在圖旁邊再做一次。別的程式叫的不問，免得卡住。"""
    if not os.environ.get("CAD_DROP"):
        return 0
    U = {"1": "公釐", "2": "公分", "3": "公尺"}
    try:
        if not f:
            input("\n看完按 Enter，關掉這個視窗：")
            return 0
        from base_map import UNIT
        from index import NAMED, unit_told

        print("\n單位不對的話，打 1（公釐）、2（公分）或 3（公尺）再按 Enter，會重做一次。")
        while s := input("沒問題就直接按 Enter，關掉這個視窗：").strip().lower():
            if (s := U.get(s, s)) in NAMED:
                print(f"好，照{unit_told(f, UNIT[NAMED[s]][0])}再做一次，約十幾秒。", flush=True)
                return subprocess.run(
                    [sys.executable, str(HERE.parent / "cad.py"), "review", "--open", str(f)]
                ).returncode
            print(f"看不懂「{s}」。")
    except EOFError:  # 沒有人在鍵盤前面
        pass
    return 0


def dragged(argv):
    """檔名有 & 又沒有空格的，檔案總管不加引號，cmd 在 & 就切斷了。整行還在 CAD_DROP（審圖.cmd 留的），從那裡重新讀。"""
    rest = re.split(r'\.cmd"?\s+', os.environ.get("CAD_DROP", ""), maxsplit=1)[1:]
    if not rest or not re.search("[&^]", rest[0]):
        return argv
    s = rest[0].strip()
    return paths(s[:-1] if s.count('"') % 2 else s, True)


def paths(s, nt=os.name == "nt"):
    """拖進視窗的一個或好幾個路徑。Windows 有空格的才加引號，連拖兩個中間不會空格。"""
    s = s.strip()
    if not nt:
        return shlex.split(s)
    L = [
        x.strip().strip("\"'")
        for x in re.findall(r'"[^"]*"|(?:[A-Za-z]:[\\/]|\\\\)(?:(?!\s*"|\s*[A-Za-z]:[\\/]).)*', s)
    ]
    return [x for x in L if x] or [s.strip("\"'")]


def main(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py review", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument(
        "dxf", nargs="*", metavar="圖", help="DXF 或 DWG，可以一次給好幾張；給資料夾就把裡面的圖都做，一張一頁"
    )
    for k, m, h in (
        ("--since", "v3", "跟哪一版比（也可以是另一個檔），不寫就是上次有人看過的那一版，寫「無」就不比"),
        ("--items", "review.json", "另外要問的題目，不寫就用圖旁邊的；沒有也可以"),
        ("--notes", "notes.md", "假設和疑問，不寫就用圖旁邊的"),
        ("--need", "需求資料夾", "不寫就用圖旁邊的 需求/ 或 input/"),
        ("--brief", "需求.md", "需求說明是哪一個檔，不寫就自己在需求資料夾裡找"),
        ("--title", "名稱", "網頁的標題，不寫就用工程名稱"),
    ):
        a.add_argument(k, default="", metavar=m, help=h)
    a.add_argument("-o", "--out", metavar="網頁或資料夾", help="存到哪裡，不寫就是圖旁邊的 圖名_審圖.html")
    a.add_argument("--open", action="store_true", help="做好就用瀏覽器打開；沒有給圖會問你")
    a.add_argument("--first", action="store_true", help="給人看之前先初審：列出每一題和要寫的格式，不做網頁")
    p, a = a, a.parse_args(argv)
    from read import ours
    from records import spread
    from verify import team

    if a.open:
        a.dxf = dragged(a.dxf) or ask()
    if not a.dxf or not a.dxf[0]:
        p.error("要給一張圖，或一個資料夾")
    from comments import DOCS

    if a.open and (docs := [x for x in a.dxf if Path(x).suffix.lower() in DOCS]):  # 拖進來的有會議紀錄或回覆表
        from comments import dropped

        return dropped([x for x in a.dxf if x not in docs], docs) or bye()
    F, sets = [], {}
    for d in a.dxf:
        G = ours(d) if Path(d).is_dir() else [Path(d)]
        F, sets = F + G, sets | team(G)  # 同一個資料夾的是一套圖
    if not F:
        print(f"{'、'.join(a.dxf)} 裡面沒有圖", file=sys.stderr)
        return 1
    if len(F) > 1 and (a.items or a.out or a.title):
        print("--items、--out、--title 只能用在一張圖", file=sys.stderr)
        return 2
    kw = {k: getattr(a, k) for k in ("items", "brief", "notes", "title", "need", "since", "out")}
    how = ("each" if len(F) > 1 else "plain") if a.open else len(F) > 1
    R = spread(each if len(F) > 1 else one, [(str(f), kw, how, sets.get(f, ([], [])), a.first, a.open) for f in F])
    for ok, t, _ in R:
        print(t, file=sys.stdout if ok is True else sys.stderr)
    if a.open and len(F) > 1:
        print("每張圖旁邊多了一個同名的 _審圖.html，瀏覽器會打開前 5 個。你的原圖都沒有動。")
        print("\n".join(in_acad()))
    if a.open:
        import webbrowser

        for _, _, out in [x for x in R if x[2]][:5]:  # 一次開太多分頁反而找不到
            webbrowser.open(Path(out).resolve().as_uri())
    if e := next((ok for ok, *_ in R if isinstance(ok, Exception)), None):
        raise e
    if not all(ok for ok, *_ in R):
        return 1
    return bye(F[0] if len(F) == 1 and F[0] != SAMPLE else None) if a.open else 0


if __name__ == "__main__":
    sys.exit(main())
