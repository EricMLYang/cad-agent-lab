"""把 DXF 變成一頁審圖網頁：不用裝 CAD，手機或電腦就能看圖、回答要確認的事、標出問題，再把結果傳回來。
用法：python tools/review_page.py 圖.dxf [--items review.json] [--brief brief.md] [--notes notes.md] [-o review.html]
給的 -o 如果是資料夾，就拆成 index.html 和 data.json 兩個檔，放到 Claude 網頁上要這樣放。

review.json 由畫圖的 agent 寫：notes.md 裡要人決定的事都變成題目，格式看 cases/03_detention/opus56_r2/review.json；沒給就用通用題。
不能漏的東西由程式把關：
- 七種嚴重錯（checks/審圖標準.md）每一種都要有題目，或在 na 寫明為什麼不用看；少了會印警告，網頁上也會標紅。
- 題目引用的字（cite）要真的在那張圖上，不然直接停下來，避免圖改了、題目還是舊的。
- 圖上的物件一個一個對過編號；畫不出來、只有外框、沒附上的都會列在網頁上。
網頁是單一檔案，資料壓縮過，不連外，也不會自己把資料送出去。"""
import argparse, base64, gzip, hashlib, html, json, random, re, sys, time
from collections import Counter
from pathlib import Path
import ezdxf
from ezdxf import bbox, recover
from ezdxf.addons.drawing import RenderContext, config
from ezdxf.addons.drawing.backend import Backend
from ezdxf.addons.drawing.pipeline import BackendStage2d, ClippingStage2d, LinetypeStage2d
from ezdxf.math import Vec2, Vec3
from ezdxf.path import Command
from ezdxf.render import hatching
from ezdxf.tools.text import fast_plain_mtext
import ezdxf_fix

HERE = Path(__file__).resolve().parent
KINDS = ["單位或地界錯", "水排不出去", "圖跟計算書不同", "算出來不達標", "跟別的東西打架", "少了該附的圖", "改版後留著舊數字"]
TYPES = {"LINE": "線", "LWPOLYLINE": "線", "POLYLINE": "線", "CIRCLE": "圓", "ARC": "弧", "ELLIPSE": "橢圓", "SPLINE": "曲線", "TEXT": "文字", "MTEXT": "文字",
         "DIMENSION": "尺寸", "MULTILEADER": "引線說明", "LEADER": "引線", "INSERT": "圖塊", "HATCH": "填充", "SOLID": "填色", "POINT": "點"}
FRAME = {"IMAGE": "圖片", "OLE2FRAME": "嵌入的表格或文件", "PDFUNDERLAY": "PDF 底圖", "DWFUNDERLAY": "DWF 底圖", "DGNUNDERLAY": "DGN 底圖"}  # 頂多畫得出外框
UNITS = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
GENERIC = [
    {"kind": "單位或地界錯", "q": "基地界線、主要構造物的位置和單位，看起來對嗎？"},
    {"kind": "水排不出去", "q": "水從哪裡進、從哪裡出？高程和流向接得起來嗎？"},
    {"kind": "圖跟計算書不同", "q": "圖上的尺寸和高程，跟計算書或原本的要求一樣嗎？"},
    {"kind": "算出來不達標", "q": "算出來的數字夠嗎？像體積、放出去的水量、出水高。", "answers": [["夠", 0], ["不夠", 1], ["看不出來", 0]]},
    {"kind": "跟別的東西打架", "q": "有沒有穿過建物、地下室、柱，或超出地界？", "answers": [["沒有", 0], ["有", 1], ["看不出來", 0]]},
    {"kind": "少了該附的圖", "q": "還缺什麼一定要附的圖？", "answers": [["這樣夠了", 0], ["還缺", 1], ["看不出來", 0]]},
    {"kind": "改版後留著舊數字", "q": "如果這是改過的圖，有沒有哪裡還留著舊的數字？", "answers": [["沒有", 0], ["有", 1], ["看不出來", 0]]},
    {"kind": "整體", "q": "哪裡一看就不像你們會交的圖？", "open": True},
]


class Collect(Backend):
    """照物件編號收集圖形。為了讓檔案小：座標是整數（圖紙是 0.01 mm）、每一段只存跟前一點的差，虛線只存樣式不拆成小段。
    種類：0 線、1 填色、2 點、3 以上是虛線（減 3 就是 dashes 的第幾個）。"""
    def __init__(self, ox, oy, f, dashes): super().__init__(); self.ox, self.oy, self.f, self.dashes, self.dash, self.out = ox, oy, f, dashes, None, []

    def put(self, pr, fill, cmds):
        f, d, dots, box, s, zero = self.f, [], [], None, None, False
        for c, *pts in [*cmds, ("M", None)]:
            if c == "M":
                if d and d[-1][0] == "M":  # 前一段沒有長度：線型和填充裡的「點」，或小到看不見
                    d.pop()
                    if zero: dots.append((X, Y))
                if pts[0] is None: break
                s, zero, x, y = pts[0], False, 0, 0; X, Y = round((s.x - self.ox) * f), round((self.oy - s.y) * f); d.append(f"M{X} {Y}"); box = join(box or [X, Y, X, Y], [X, Y, X, Y]); continue
            q = [(round((p.x - s.x) * f), round((s.y - p.y) * f)) for p in pts]
            if c == "L" and q[0] == (x, y): zero = True; continue
            d.append(c.lower() + " ".join(f"{u - x} {v - y}" for u, v in q)); x, y = q[-1]
            for u, v in q: box = join(box, [X + u, Y + v, X + u, Y + v])
        if self.dash and fill == 0: fill = 3 + self.dashes.setdefault(tuple(round(v * f, 2) for v in self.dash), len(self.dashes))
        if d: self.add(pr, fill, "".join(d).replace(" -", "-"), box)
        if dots and (fill != 1 or not d): self.add(pr, 2, "".join(f"M{x} {y}h1" for x, y in dots), box)

    def add(self, pr, fill, d, box):
        key = (pr.handle, pr.layer, fill, pr.color[:7], round(pr.lineweight, 2))
        if self.out and self.out[-1][0] == key: o = self.out[-1]; o[1].append(d); o[2] = join(o[2], box)
        else: self.out.append([key, [d], box])

    @staticmethod
    def walk(path):
        yield ("M", path.start)
        for c in path.commands():
            if c.type == Command.LINE_TO: yield ("L", c.end)
            elif c.type == Command.CURVE3_TO: yield ("Q", c.ctrl, c.end)
            elif c.type == Command.CURVE4_TO: yield ("C", c.ctrl1, c.ctrl2, c.end)
            else: yield ("M", c.end)

    @staticmethod
    def chain(lines):
        last = None
        for a, b in lines:
            if last is None or not a.isclose(last): yield ("M", a)
            yield ("L", b); last = b

    def draw_point(self, pos, pr): self.put(pr, 0, [("M", pos), ("L", pos)])
    def draw_line(self, a, b, pr): self.put(pr, 0, [("M", a), ("L", b)])
    def draw_solid_lines(self, lines, pr): self.put(pr, 0, self.chain(lines))
    def draw_path(self, path, pr): self.put(pr, 0, self.walk(path))
    def draw_filled_paths(self, paths, pr): self.put(pr, 1, (c for p in paths for c in self.walk(p)))
    def draw_filled_polygon(self, pts, pr): self.put(pr, 1, [("L" if i else "M", p) for i, p in enumerate(pts.vertices())])
    def draw_image(self, image, pr): pass  # 圖片另外在 FRAME 列出來
    def clear(self): pass
    def set_background(self, color): pass


class Dashes(LinetypeStage2d):
    """不把虛線拆成小段，只把樣式記下來，網頁畫的時候才套。"""
    def go(self, draw, p, *shape):
        out = self.next_stage.backend; out.dash = self.pattern(p) if len(p.linetype_pattern) > 1 else None; draw(*shape, p); out.dash = None
    def draw_line(self, s, e, p): self.go(self.next_stage.draw_line, p, Vec2(s), Vec2(e))
    def draw_path(self, path, p): self.go(self.next_stage.draw_path, p, path)


class Pipe(ezdxf_fix.Pipe):
    def build_render_pipeline(self):
        return ClippingStage2d(self.config, self.clipping_portal, next_stage=Dashes(self.config, get_ltype_scale=self.get_vp_ltype_scale, next_stage=BackendStage2d(self.backend, converter=self.get_backend_properties)))


class Page(ezdxf_fix.Masked):
    """記下每一個沒畫出來的東西。ezdxf 平常只寫一行訊息就跳過。"""
    def __init__(self, ctx, out, cfg, follow):
        self.skips, self.views, self.blind, self.blank, self.cut, self.out = [], [], [], set(), set(), out; pipe = Pipe(out); pipe.follow = follow; super().__init__(ctx, pipe, cfg)
    def skip_entity(self, e, msg): self.skips.append((e.dxf.handle, msg, e.dxftype()))
    def log_message(self, m): pass
    def draw_viewport(self, vp): (self.views if vp.is_top_view and vp.dxf.view_height else self.blind).append(vp); super().draw_viewport(vp)

    def draw_hatch_pattern(self, polygon, paths, properties):
        """跟 ezdxf 一樣算出每一條填充線，但一條只存一次加上虛線樣式，不拆成小段。拆開的話，一塊填充就可以到 22 MB。"""
        if polygon.pattern is None or not polygon.pattern.lines: return
        ocs, z, t0, seen = polygon.ocs(), polygon.dxf.elevation.z, time.perf_counter(), False; properties.linetype_pattern = (); hd = polygon.dxf.handle
        to = lambda ls: [(ocs.to_wcs((a.x, a.y, z)), ocs.to_wcs((b.x, b.y, z))) for a, b in ls] if ocs.transform else ls
        def late(): return time.perf_counter() - t0 > 20 and not self.cut.add(hd)  # 太密的填充只畫一部分，要記下來
        for base in hatching.pattern_baselines(polygon, min_hatch_line_distance=self.config.min_hatch_line_distance, jiggle_origin=True):
            whole, part = [], []
            for line in hatching.hatch_paths(base, paths, late):
                s, e, r = line.start, line.end, base.pattern_renderer(line.distance); L, u = r.pattern_length, r.direction
                if L < 1e-9: whole.append((s, e)); continue
                if u.dot(e - s) < 0: s, e = e, s
                i, o = divmod(u.dot(s - r.origin), L); n = u.dot(e - s)  # 從樣式的一半開始的那一小段另外畫，剩下的就能從頭套樣式
                part += r.render_offset_to_offset(i, o, min(o + n, L))
                if o + n > L: whole.append((s + u * (L - o), e))
            seen = seen or whole or part; k = self.pipeline.current_vp_scale; self.out.dash = [v * k for v in on_off(base.line_pattern)] if base.line_pattern else None
            self.pipeline.draw_solid_lines(to(whole), properties); self.out.dash = None; self.pipeline.draw_solid_lines(to(part), properties)
        if not seen: self.blank.add(hd)


def on_off(pattern):
    """填充的正負數列（正畫、負空、0 是點）換成 畫、空、畫、空……；開頭就是空的，前面補一段看不見的畫。"""
    out = []
    for v in pattern:
        if (v >= 0) == (len(out) % 2 == 0): out.append(abs(v))
        elif out: out[-1] += abs(v)
        else: out += [1e-6, abs(v)]
    return out + [0] * (len(out) % 2)


def words(e):
    """物件上看得到的字，用來點選時顯示，也用來核對題目引用的字。"""
    t = e.dxftype()
    try:
        if t == "MTEXT": return e.plain_text()
        if t == "TEXT": return e.dxf.text
        if t == "MULTILEADER": return fast_plain_mtext(e.context.mtext.default_content) if e.context.mtext else ""
        if t == "INSERT": return "\n".join(a.dxf.text for a in e.attribs if a.dxf.text) or ("" if e.dxf.name.startswith("*") else e.dxf.name)
        if t == "DIMENSION": return "\n".join(v.plain_text() if v.dxftype() == "MTEXT" else v.dxf.text for v in e.virtual_entities() if v.dxftype() in ("TEXT", "MTEXT"))
    except Exception: pass
    return ""


def layer_of(e):
    """ezdxf 不認得的物件（像 Civil 3D 的管線）沒有 dxf.layer，要另外拿。"""
    try: return e.dxf.layer
    except (AttributeError, ezdxf.DXFError):
        try: return e.graphic_properties().get("layer", "0")
        except Exception: return "0"


def join(a, b): return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
def squash(s): return re.sub(r"\s+", "", s)


def quoted(c, texts):
    """引用的字在不在圖上。數字前後不能再接數字，8.00 不能算在 108.00 裡。"""
    c = squash(c); p = (r"(?<!\d)(?<!\d\.)" if c[0].isdigit() else "") + re.escape(c) + (r"(?!\d|\.\d)" if c[-1].isdigit() else "")
    return any(re.search(p, squash(t)) or any(re.search(p, squash(l)) for l in t.split("\n")) for t in texts)


def affine(fn):
    """網頁座標換成模型座標的六個係數：X = a x + c y + e，Y = b x + d y + f。"""
    o, i, j = fn(0, 0), fn(1e4, 0), fn(0, 1e4)
    return [(i[0] - o[0]) / 1e4, (i[1] - o[1]) / 1e4, (j[0] - o[0]) / 1e4, (j[1] - o[1]) / 1e4, o[0], o[1]]


def extent(boxes, base=None):
    """「全圖」要看到的範圍。離圖很遠的零星物件不算，不然整張圖會縮成一個點。"""
    if base is None:
        xs, ys = sorted((b[0] + b[2]) / 2 for b in boxes), sorted((b[1] + b[3]) / 2 for b in boxes); k = len(xs) // 200; base = [xs[k], ys[k], xs[-1 - k], ys[-1 - k]]
    m = .3 * max(base[2] - base[0], base[3] - base[1]); near = [b for b in boxes if b[0] >= base[0] - m and b[1] >= base[1] - m and b[2] <= base[2] + m and b[3] <= base[3] + m]; r = base
    for b in near: r = join(r, b)
    return [round(v) for v in r], len(boxes) - len(near)


def build(path, items=None, brief="", notes="", title=""):
    raw = Path(path).read_bytes(); random.seed(0)  # ezdxf 會把填充的起點隨機挪一點點，固定住，同一份圖才會產生一樣的檔
    try: doc = ezdxf.readfile(path)
    except ezdxf.DXFStructureError: doc = recover.readfile(path)[0]
    sys.path.insert(0, str(HERE)); import xrefs; xrefs.load(doc, path)   # 底圖一起放進來看
    msp = doc.modelspace(); warn = []; text = {e.dxf.handle: words(e) for l in doc.layouts for e in l}; kind = {e.dxf.handle: e.dxftype() for l in doc.layouts for e in l}
    up = {a.dxf.handle: e.dxf.handle for l in doc.layouts for e in l.query("INSERT") for a in e.attribs}  # 圖塊屬性算在圖塊上
    fonts = lambda s: re.sub(r"\\[fF][^;]*;", "", s)  # 跟 preview.py 一樣用替代字型
    for st in doc.styles:
        if not getattr(st, "is_shape_file", False): st.dxf.font = "Arial Unicode.ttf"; st.dxf.discard("bigfont")
    for m in doc.query("MTEXT"): m.text = fonts(m.text)
    for m in doc.query("MULTILEADER"):
        if m.context.mtext: m.context.mtext.default_content = fonts(m.context.mtext.default_content)
    ents, eidx, layers, colors, dashes, sheets, drawn, skips, views, areas, blank, cut = [], {}, {}, {}, {}, [], set(), [], [], [], set(), set(); blind = far = 0; follow = doc.header.get("$PSLTSCALE", 1) == 0
    cfg = config.Configuration(min_dash_length=1e-6, background_policy=config.BackgroundPolicy.WHITE, color_policy=config.ColorPolicy.COLOR)

    def add(name, lay, ox, oy, f, base):
        nonlocal blind, far
        be = Collect(ox, oy, f, dashes); fe = Page(RenderContext(doc), be, cfg, follow); fe.draw_layout(lay, finalize=False); g, boxes, vp, vs = [], {}, [], []
        blind += len(fe.blind); skips.extend(fe.skips); blank.update(fe.blank); cut.update(fe.cut)
        if not be.out: return
        for (hd, layer, fill, color, lw), d, b in be.out:
            hd = up.get(hd, hd); drawn.add(hd)
            if hd not in eidx: eidx[hd] = len(ents); ents.append([hd, TYPES.get(kind.get(hd), kind.get(hd, "物件")), layers.setdefault(layer, len(layers)), re.sub(r"\s+", " ", text.get(hd, "")).strip()[:80]])
            i = eidx[hd]; g.append([i, fill, colors.setdefault(color, len(colors)), lw, layers.setdefault(layer, len(layers)), "".join(d)]); boxes[i] = join(boxes[i], b) if i in boxes else b
        r, n = extent(list(boxes.values()), base); far += n
        for v in fe.views:
            M = v.get_transformation_matrix(); I = M.copy(); I.inverse(); c, W, H = v.dxf.center, v.dxf.width / 2, v.dxf.height / 2
            rect = [round((c.x - W) * f), round((oy - c.y - H) * f), round((c.x + W) * f), round((oy - c.y + H) * f)]
            back = lambda x, y, I=I: I.transform(Vec3(x / f, oy - y / f, 0)); to = lambda x, y, M=M: (lambda p: (p.x * f, (oy - p.y) * f))(M.transform(Vec3(x, y, 0)))
            q = [back(x, y) for x in rect[::2] for y in rect[1::2]]; areas.append((min(p.x for p in q), min(p.y for p in q), max(p.x for p in q), max(p.y for p in q), {l.lower() for l in v.frozen_layers}))
            vp.append(rect + affine(back)); vs.append((rect, to))
        if lay is msp: vp = [r + affine(lambda x, y: (x / f + ox, oy - y / f))]; vs = [(r, lambda x, y: ((x - ox) * f, (oy - y) * f))]
        sheets.append({"n": name, "r": r, "vp": vp, "g": g}); views.append((vs, boxes))

    dark = {l.dxf.name.lower() for l in doc.layers if l.is_off() or l.is_frozen()}
    hidden = lambda e: layer_of(e).lower() in dark or (e.dxf.is_supported("invisible") and e.dxf.get("invisible", 0))
    def inside(name, seen=()): return any(not hidden(x) and x.dxftype() != "ATTDEF" and (x.dxftype() != "INSERT" or (x.dxf.name not in (*seen, name) and inside(x.dxf.name, (*seen, name)))) for x in doc.blocks.get(name) or ())  # 圖塊裡有沒有看得到的東西
    def why(e, areas):
        """一個物件為什麼沒畫到：關（圖層關掉或物件隱藏）、空（沒有內容）、外（不在任何視窗裡）、缺（說不出原因，就當網頁漏了）。"""
        l = layer_of(e).lower()
        if hidden(e) or (areas and all(l in a[4] for a in areas)): return "關"
        if e.dxftype() in ("TEXT", "MTEXT") and not words(e).strip() or e.dxf.handle in blank: return "空"
        if e.dxftype() == "INSERT" and not inside(e.dxf.name): return "關" if len(doc.blocks.get(e.dxf.name) or ()) else "空"
        b = bbox.extents([e], fast=True) if areas else None
        return "外" if b and b.has_data and not any(l not in a[4] and b.extmin.x <= a[2] and b.extmax.x >= a[0] and b.extmin.y <= a[3] and b.extmax.y >= a[1] for a in areas) else "缺"

    lost = []
    for name in doc.layout_names_in_taborder():
        if name == "Model": continue
        lay = doc.paperspace(name); w, h = lay.dxf.paper_width, lay.dxf.paper_height; w, h = (h, w) if lay.dxf.plot_rotation in (1, 3) else (w, h); w, h = (w, h) if w > 10 else (420, 297)
        x0, y0 = (-lay.dxf.left_margin, -lay.dxf.bottom_margin) if lay.dxf.plot_rotation == 0 else (0, 0); add(name, lay, x0, y0 + h, 100, [0, 0, w * 100, h * 100])
        lost += [e for e in lay if e.dxftype() != "VIEWPORT" and e.dxf.handle not in drawn and why(e, []) == "缺"]
    miss = [(e, why(e, areas)) for e in msp if e.dxf.handle not in drawn] if sheets else []; out = [e for e, y in miss if y == "外"]; off = [e for e, y in miss if y == "關"]
    if not sheets or len(out) > .3 * len(msp):  # 沒有配置頁，或很多東西不在圖紙上，就把模型空間也放一頁
        a, b = doc.header.get("$EXTMIN", (1e20,) * 3), doc.header.get("$EXTMAX", (-1e20,) * 3)
        if a[0] >= b[0]: x = bbox.extents(msp, fast=True); a, b = x.extmin, x.extmax
        add("模型空間", msp, a[0], b[1], 8e5 / max(b[0] - a[0], b[1] - a[1]), None); miss = [(e, why(e, [])) for e in msp if e.dxf.handle not in drawn]; off = [e for e, y in miss if y == "關"]
    lost += [e for e, y in miss if y == "缺"]
    if not sheets: sys.exit("這個檔沒有畫得出來的東西")
    use, todo = {}, [e for l in doc.layouts for e in l.query("INSERT")]  # 有用到的圖塊，包含圖塊裡的圖塊
    while todo:
        n = todo.pop().dxf.name
        if n not in use and n in doc.blocks: use[n] = 1; todo += doc.blocks[n].query("INSERT")
    every = [e for p in [*doc.layouts, *(doc.blocks[n] for n in use)] for e in p]; frame = Counter(FRAME[e.dxftype()] for e in every if e.dxftype() in FRAME); dims = [e.dxf.get("text", "") for e in every if e.dxftype() == "DIMENSION"]; typed = [t for t in dims if "<>" not in t and any(c.isdigit() for c in t)]; xref = sorted(n for n in use if doc.blocks[n].block.is_xref or doc.blocks[n].block.is_xref_overlay)
    known = {e.dxf.handle for e in lost}; bad = Counter(TYPES.get(e.dxftype(), e.dxftype()) for e in lost if e.dxftype() not in FRAME and not (e.dxftype() == "INSERT" and e.dxf.name in xref))
    bad += Counter(TYPES.get(t, t) for h, t in dict.fromkeys((h, t) for h, m, t in skips if m != "invisible") if t not in FRAME and h not in known)
    names = lambda c: "、".join(f"{k} {n} 個" for k, n in c.most_common(5)); by = lambda es: names(Counter(layer_of(e) for e in es))

    sys.path.insert(0, str(HERE)); from handoff_check import check
    try:
        r = check(path)
    except Exception as e: r = None; warn.append(f"handoff_check.py 跑不完：{type(e).__name__} {e}")
    unit = UNITS.get(doc.header.get("$INSUNITS", 0), "")
    gone = "、".join(f"「{re.sub(chr(10), ' ', words(e)).strip()[:20]}」" for e in lost if e.dxftype() in ("TEXT", "MTEXT"))[:120]; gone = f"，內容是{gone}" if gone else ""
    checks = [[not bad, f"有物件這一頁畫不出來，要開 CAD 看：{names(bad)}{gone}" if bad else f"看得到的物件都在這一頁：{len(ents)} 個"]]
    if frame: checks.append([False, f"只看得到外框，內容要開 CAD 看：{names(frame)}"])
    if xref: checks.append([False, f"外部參考檔沒有附上，這一頁看不到：{'、'.join(xref[:5])}{f' 等 {len(xref)} 個' if len(xref) > 5 else ''}"])
    if blind: checks.append([False, f"有 {blind} 個視窗是立體角度，這一頁畫不出來"])
    if cut: checks.append([False, f"有 {len(cut)} 塊填充太密，只畫了一部分"])
    if far: checks.append([False, f"有 {far} 個物件離圖很遠，按「全圖」看不到"])
    if off: checks.append([False, f"有 {len(off)} 個物件所在圖層關掉了，圖上看不到（{by(off)}）"])
    if out: checks.append([False, f"模型裡有 {len(out)} 個物件在圖紙視窗外，印不出來（{by(out)}）"])
    checks += [[bool(unit), f"單位：{unit or '沒設定'}"], [not typed, f"尺寸 {len(dims)} 個，手打的數字 {len(typed)} 個" + (f"（像 {'、'.join(dict.fromkeys(typed[:9]))}）" if typed else "")]]
    if not r: checks.append([False, "檔案結構、太小或壓到的字都沒查到：檢查程式跑不完"])
    else: checks += [[r["audit_errors"] == 0, f"檔案結構錯誤 {r['audit_errors']} 個"], [r["text_below_2mm"] == 0, f"印出來小於 2 mm 的字 {r['text_below_2mm']} 個"], [r["text_overlaps"] == 0, f"互相壓到的字 {r['text_overlaps']} 組"], [r["text_cut"] == 0, f"被視窗的邊切掉一部分的字 {r['text_cut']} 個" + (f"（{'、'.join(f'{n[:4]}「{t}」' for n, t in r['text_cut_examples'][:6])}）" if r["text_cut"] else "")], [r["text_struck"] == 0, f"被線穿過的字 {r['text_struck']} 個" + (f"（{'、'.join(f'{n[:4]}「{t[:10]}」' for n, t, _ in r['text_struck_examples'][:6])}）" if r["text_struck"] else "")], [not (r["text_upside_down"] or r["text_hidden"] or r["lines_cut"]), f"上下顛倒的字 {r['text_upside_down']} 個、哪一張都印不出來的字 {r['text_hidden']} 個、剛好落在視窗外的線 {r['lines_cut']} 條"]]
    if r: checks += [[not r["current_styles"], "接著標尺寸、打字會用到的樣式：" + ("；".join(r["current_styles"]) or "跟圖上一樣")], [not r["plot_setup"], "出圖設定：" + (r["plot_setup"][0] + (f" 等 {len(r['plot_setup'])} 項" if len(r["plot_setup"]) > 1 else "") if r["plot_setup"] else "紙張和出圖型式都有設")]]
    if r and r["swc_format"] is not None: checks.append([not r["swc_format"], "水保配置圖的圖層和色號：" + ("；".join(r["swc_format"]) or "照水保署格式")])

    spec = items or {"items": GENERIC}; qs = []
    for n, it in enumerate(spec["items"], 1):
        si = next((i for i, s in enumerate(sheets) if s["n"].startswith(it["sheet"])), None) if it.get("sheet") else None; box = None
        if it.get("sheet") and si is None: sys.exit(f"第 {n} 題找不到圖紙 {it['sheet']}")
        if si is None and any(it.get(k) for k in ("cite", "handles", "box")): sys.exit(f"第 {n} 題有引用或位置，但沒寫是哪張圖紙（sheet）")
        if gone := [c for c in it.get("cite", []) if not quoted(c, [text.get(ents[i][0], "") for i in views[si][1]])]: sys.exit(f"第 {n} 題引用的「{'、'.join(gone)}」不在 {it['sheet']} 上，題目可能是舊的：{it['q']}")
        if it.get("handles"):
            bs = [b for i, b in views[si][1].items() if ents[i][0] in it["handles"]]
            if len(bs) < len(set(it["handles"])): sys.exit(f"第 {n} 題指定的物件有些不在 {it['sheet']} 上")
            box = [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
        elif it.get("box"):
            x0, y0, x1, y1 = it["box"]
            for v, to in views[si][0]:
                q = [to(x, y) for x in (x0, x1) for y in (y0, y1)]; p = [min(a for a, _ in q), min(b for _, b in q), max(a for a, _ in q), max(b for _, b in q)]
                if v[0] <= (p[0] + p[2]) / 2 <= v[2] and v[1] <= (p[1] + p[3]) / 2 <= v[3]: box = [round(max(p[0], v[0])), round(max(p[1], v[1])), round(min(p[2], v[2])), round(min(p[3], v[3]))]; break
            else: sys.exit(f"第 {n} 題的位置不在 {it['sheet']} 的任何視窗裡")
        qs.append({"id": n, "kind": it["kind"], "q": it["q"], "facts": it.get("facts", []), "sheet": si, "box": box, "open": bool(it.get("open")), "answers": it.get("answers") or [["沒問題", 0], ["有問題", 1], ["看不出來", 0]]})
    na = spec.get("na", {}); cover = [[k, sum(q["kind"] == k for q in qs), na.get(k, "")] for k in KINDS]
    warn += [f"「{k}」沒有題目，也沒寫為什麼不用看" for k, n, y in cover if not n and not y]
    return {"title": spec.get("title") or title or Path(path).stem, "file": Path(path).name, "ver": hashlib.sha256(raw).hexdigest()[:8], "q": hashlib.sha256(json.dumps(qs, ensure_ascii=False).encode()).hexdigest()[:6],
            "unit": unit, "layers": [[l, doc.layers.get(l).description if l in doc.layers else ""] for l in layers], "colors": list(colors), "dash": list(dashes), "ents": ents, "sheets": sheets,
            "items": qs, "cover": cover, "checks": checks, "brief": md(brief), "notes": md(notes)}, warn


def md(s):
    """夠用就好的 Markdown：標題、粗體、清單、表格。內容一律先跳脫。"""
    out, tab = [], []; inline = lambda x: re.sub(r"`([^`]+)`", r"\1", re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(x)))
    def flush():
        if tab: out.append("<table>" + "".join("<tr>" + "".join(f"<td>{inline(c.strip())}</td>" for c in r.strip("|").split("|")) + "</tr>" for r in tab if not re.fullmatch(r"[|\s:-]+", r)) + "</table>"); tab.clear()
    for l in s.splitlines():
        if l.startswith("|"): tab.append(l); continue
        flush()
        if m := re.match(r"#+\s*(.+)", l): out.append(f"<h3>{inline(m[1])}</h3>")
        elif m := re.match(r"(\s*)[-*]\s+(.+)", l): out.append(f'<p class="li" style="margin-left:{len(m[1]) * .5 + 1}em">{inline(m[2])}</p>')
        elif l.strip(): out.append(f"<p>{inline(l)}</p>")
    flush(); return "".join(out)


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("dxf")
    for k in ("--items", "--brief", "--notes", "--title"): a.add_argument(k, default="")
    a.add_argument("-o", "--out"); a = a.parse_args(); read = lambda p: Path(p).read_text(encoding="utf-8") if p else ""
    data, warn = build(a.dxf, json.loads(read(a.items)) if a.items else None, read(a.brief), read(a.notes), a.title); out = Path(a.out or Path(a.dxf).with_name("review.html"))
    if a.brief:  # 需求旁邊的測量資料也拿來對
        sys.path.insert(0, str(HERE)); from number_check import check as numbers
        bad, n = numbers(a.dxf, Path(a.brief).parent); data["checks"] += [[False, b] for b in bad] + [[True, f"程式對過的數字：{'、'.join(f'{k} {v} 個' for k, v in n.items() if v) or '沒有'}。其他的沒有對"]]
    page = read(HERE / "review_page.html"); raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if out.is_dir(): (out / "data.json").write_text(raw, encoding="utf-8"); out /= "index.html"; out.write_text(page.replace("/*DATA*/", "").replace("<title>審圖</title>", f"<title>審圖：{html.escape(data['title'])}</title>"), encoding="utf-8")
    else: out.write_text(page.replace("/*DATA*/", base64.b64encode(gzip.compress(raw.encode(), 9, mtime=0)).decode()), encoding="utf-8")
    print(f"{out}　{out.stat().st_size / 1e3:.0f} KB，{len(data['sheets'])} 張圖，{len(data['ents'])} 個物件，{len(data['items'])} 題，版本 {data['ver']}")
    for ok, t in data["checks"]: print("  ", "OK  " if ok else "注意", t)
    for w in warn: print("   警告", w)
