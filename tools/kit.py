"""圖面零件庫：新畫一套圖從這裡開始，圖框、尺寸、標高、引線、表格、縱斷面都有，不要每次重寫。照 common/cad-standard.md 做。
    from kit import Drawing
    D = Drawing("工程名稱", date="2026-12-28")                       # 模型單位公尺，畫真實尺寸
    s = D.sheet("D-01", "平面配置圖", "1:300")                       # 一張 A3，圖框圖簽自動加
    v = D.view(s, (10, 60, 258, 220), (142, 235), 300)               # 紙上的位置大小、看模型的哪裡、比例
    D.pl(點, "C-DRAN", close=True); v.dim(a, b, base); v.note("引線說明", 箭頭); D.save("output.dxf")
要用事務所的圖框和圖層：先跑 python cad.py template，再給 template="資料夾"。視埠要排在 D.free（紙上 mm：左、下、右、上）裡面。
基地是斜的（例如用 TWD97 坐標畫）：D.view(..., along=模型裡要變成水平的方向)，視埠轉正，字、尺寸、引線、記號自動正過來；v.chain 給轉正以後的坐標 v.to(點)；指北針用 v.north(紙上的點)。
字和尺寸掛在視埠（v）上：大小照比例算，放在自己的圖層，別的視埠自動看不到。
note() 不用給位置，save() 時會自己找空位，躲開字和線；要固定位置就給 at=。"""

import math
from bisect import bisect_right
from pathlib import Path
import ezdxf, numpy as np
from ezdxf.enums import TextEntityAlignment as TA
from ezdxf.math import UCS, Vec2, Vec3
from ezdxf.render import mleader
import dim_fix  # noqa: F401  載入就會補好 ezdxf 的標註取整
from handoff_check import around, on_line, pieces, words
from flat import flat

FONT = "TC"
ALIGN = {
    "ML": TA.MIDDLE_LEFT,
    "MC": TA.MIDDLE_CENTER,
    "MR": TA.MIDDLE_RIGHT,
    "BL": TA.BOTTOM_LEFT,
    "BC": TA.BOTTOM_CENTER,
    "BR": TA.BOTTOM_RIGHT,
    "TL": TA.TOP_LEFT,
    "TC": TA.TOP_CENTER,
    "TR": TA.TOP_RIGHT,
}
LAYERS = {  # 名稱: (顏色, 線寬 1/100 mm, 線型, 說明)
    "C-BNDY": (1, 50, "PHANTOM", "基地界線"),
    "C-EXST": (34, 18, "DASHED", "現況：地盤、既有構造"),
    "C-STRC": (7, 50, "Continuous", "新設構造物外輪廓、剖到的線"),
    "C-STRC-VIEW": (7, 25, "Continuous", "看到的線"),
    "C-STRC-HIDN": (8, 18, "DASHED", "看不到的線"),
    "C-DRAN": (5, 35, "Continuous", "新設溝、管、陰井"),
    "C-DRAN-PIPE": (5, 25, "DASHED", "新設暗管"),
    "C-CNTR": (6, 13, "CENTER", "中心線"),
    "C-WATR": (4, 18, "DASHED", "水面線"),
    "C-TOPO": (8, 13, "Continuous", "等高線"),
    "C-TOPO-MAJR": (36, 30, "Continuous", "計曲線"),
    "C-TOPO-TEXT": (36, 18, "Continuous", "等高線的高程"),
    "C-GRAD": (30, 35, "Continuous", "平台邊、坡頂線、坡趾線"),
    "C-SLOP": (30, 13, "Continuous", "示坡線"),
    "C-FLOW": (5, 18, "Continuous", "流向"),
    "C-RBAR": (1, 35, "Continuous", "鋼筋"),
    "G-HATC": (8, 9, "Continuous", "填充"),
    "G-SECT": (1, 35, "CENTER", "剖面線"),
    "G-TEXT": (7, 18, "Continuous", "文字"),
    "G-DIMS": (96, 18, "Continuous", "尺寸"),
    "G-GRID": (9, 9, "Continuous", "格線"),
    "G-TABL": (8, 13, "Continuous", "表格線"),
    "G-FRAM": (7, 50, "Continuous", "圖框、圖簽"),
    "G-WARN": (1, 35, "Continuous", "待設計者決定的地方"),
    "G-VPRT": (8, 9, "Continuous", "視埠框，不出圖"),
}
RX, FR = 272, (10, 10, 410, 287)  # 右欄左緣；圖框
EXACT = {"line_spacing_style": 2}  # 行距用「固定」。預設的「至少」遇到中文，真 CAD 印出來會高一成，把下面的字蓋住


def wid(s):
    return sum(
        1.4 if ord(c) > 255 else 0.95 if c.isupper() else 0.4 if c in " .,:;'|/()-ijlt" else 0.77 for c in s
    )  # 幾倍字高


def wrap(s, mm, h=2.3, hang=""):
    """照紙上寬度斷行，英數字不拆開，標點不放行首。"""
    out, cur, t, toks = [], "", "", []
    for c in s:
        if ord(c) < 256 and c != " ":
            t += c
            continue
        if t:
            toks.append(t)
            t = ""
        toks.append(c)
    for t in toks + [t] * bool(t):
        if wid(cur + t) * h > mm and t not in "，。；、）：」":
            out.append(cur)
            cur = hang + t.lstrip()
        else:
            cur += t
    return out + [cur]


class Drawing:
    def __init__(s, project, unit="公尺", date="", layers=None, template=None):
        import template as T

        s.tpl = T.Template(template) if template else None
        d = s.doc = s.tpl.doc if template else ezdxf.new("R2018", setup=False)
        s.free = (*s.tpl.free[:3], s.tpl.free[3] - 6) if template else (FR[0], FR[1], RX, FR[3])
        s.msp = d.modelspace()
        s.project, s.unit, s.date = project, unit, date
        s.late = []
        s.notes = []
        s.views = []
        s.under = []
        s.words = np.zeros((0, 4))
        s.sheets = {}
        for k, v in {
            "$INSUNITS": 6,
            "$MEASUREMENT": 1,
            "$LTSCALE": 1,
            "$PSLTSCALE": 1,
            "$LUNITS": 2,
            "$LUPREC": 3,
        }.items():
            d.header[k] = v
        for n, t, p in (
            q
            for q in (
                ("CENTER", "中心線 ____ _ ____", [8, -1.5, 1.5, -1.5]),
                ("DASHED", "虛線 __ __ __", [3, -1.5]),
                ("PHANTOM", "兩點鏈線 ____ _ _ ____", [10, -1.5, 1.5, -1.5, 1.5, -1.5]),
            )
            if q[0] not in d.linetypes
        ):
            d.linetypes.add(n, [sum(map(abs, p))] + p, description=t)
        st = d.styles.add(FONT, font="msjh.ttc")
        st.set_extended_font_data("Microsoft JhengHei")
        if not template:
            d.styles.get("Standard").dxf.font = "msjh.ttc"
        for n, v in {**LAYERS, **(layers or {})}.items():
            s.layer(n, *v)
        d.layers.get("G-VPRT").dxf.plot = 0
        s._blocks()

    def layer(s, name, color=7, lw=18, lt="Continuous", note=""):
        if name not in s.doc.layers:
            s.doc.layers.add(name, color=color, lineweight=lw, linetype=lt).description = note
        return name

    # ── 線和面（模型空間；sp 給圖紙就畫在紙上）──
    def pl(s, pts, layer, close=False, sp=None, **kw):
        return (sp or s.msp).add_lwpolyline([(p[0], p[1]) for p in pts], close=close, dxfattribs={"layer": layer, **kw})

    def ln(s, a, b, layer, sp=None):
        return (sp or s.msp).add_line(tuple(a)[:2], tuple(b)[:2], dxfattribs={"layer": layer})

    def circ(s, c, r, layer, sp=None):
        return (sp or s.msp).add_circle(tuple(c)[:2], r, dxfattribs={"layer": layer})

    def box(s, x0, y0, x1, y1, layer, sp=None):
        return s.pl([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], layer, True, sp)

    def hatch(s, edge, sc, pat="ANSI31", ang=0, holes=(), size=1.0, layer="G-HATC"):
        """填充綁在閉合聚合線上。size 是紙上的疏密。混凝土用 AR-CONC、土 EARTH、級配 GRAVEL、實心 SOLID。"""
        h = s.msp.add_hatch(dxfattribs={"layer": layer})
        if pat == "SOLID":
            h.set_solid_fill(color=256)
        else:
            h.set_pattern_fill(pat, color=256, scale=size * sc / 1000 * (0.05 if pat == "AR-CONC" else 1), angle=ang)
        p = h.paths.add_polyline_path([q[:2] for q in edge.get_points("xy")], is_closed=True, flags=1)
        h.associate(p, [edge])
        for q in holes:
            h.associate(h.paths.add_polyline_path([r[:2] for r in q.get_points("xy")], is_closed=True, flags=16), [q])
        return h

    def text(s, t, p, k, h=2.5, al="ML", rot=0, layer="G-TEXT", sp=None):
        return (
            (sp or s.msp)
            .add_text(t, height=h * k, rotation=rot, dxfattribs={"layer": layer, "style": FONT})
            .set_placement(tuple(p)[:2], align=ALIGN[al])
        )

    def ins(s, name, p, k=1.0, layer="G-TEXT", rot=0, sp=None, **att):
        e = (sp or s.msp).add_blockref(
            name, tuple(p)[:2], dxfattribs={"layer": layer, "xscale": k, "yscale": k, "zscale": k, "rotation": rot}
        )
        if att:
            e.add_auto_attribs({a: str(v) for a, v in att.items()})
        for a in e.attribs:
            a.dxf.layer = layer
        return e

    def _blocks(s):
        B = s.doc.blocks
        L = {"layer": "0"}
        att = lambda b, tag, p, h, al: b.add_attdef(
            tag, text="", height=h, dxfattribs={**L, "style": FONT, "prompt": tag}
        ).set_placement(p, align=ALIGN[al])
        b = B.new("FLOW")
        b.add_line((-2.4, 0), (0.6, 0), dxfattribs=L)
        b.add_solid([(2.4, 0), (0.4, 0.75), (0.4, -0.75)], dxfattribs=L)
        b = B.new("NORTH")
        b.add_circle((0, 0), 7, dxfattribs=L)
        b.add_lwpolyline([(0, 9), (-3, -5.5), (0, -2.5), (3, -5.5)], close=True, dxfattribs=L)
        b.add_solid([(0, 9), (0, -2.5), (3, -5.5)], dxfattribs=L)
        b.add_text("N", height=4, dxfattribs={**L, "style": FONT}).set_placement((0, 10), align=TA.BOTTOM_CENTER)
        for n, q in (("EL", 1), ("EL-L", -1)):
            b = B.new(n)
            b.add_lwpolyline([(0, 0), (1.2, 1.8), (-1.2, 1.8)], close=True, dxfattribs=L)
            b.add_line((-1.2 * q, 1.8), (16 * q, 1.8), dxfattribs=L)
            att(b, "EL", (1.8 * q, 2.5), 2.5, "BL" if q > 0 else "BR")
        for n, q in (("WL", 1), ("WL-L", -1)):
            b = B.new(n)
            b.add_solid([(0, 0), (-1.3, 2), (1.3, 2)], dxfattribs=L)
            [b.add_line((-x, -y), (x, -y), dxfattribs=L) for x, y in ((1.4, 0.7), (0.8, 1.4))]
            att(b, "EL", (2.2 * q, 0.8), 2.5, "BL" if q > 0 else "BR")
        b = B.new("BUBBLE")
        b.add_circle((0, 0), 3.4, dxfattribs=L)
        att(b, "NO", (0, 0), 2.5, "MC")
        b = B.new("SECT")
        b.add_circle((0, 0), 3.2, dxfattribs={**L, "linetype": "Continuous"})
        b.add_solid([(3.2, -2), (3.2, 2), (6.4, 0)], dxfattribs=L)
        att(b, "NO", (0, 0), 3, "MC")
        b = B.new("WARN")
        b.add_lwpolyline([(0, 3.6), (-3.4, -2.2), (3.4, -2.2)], close=True, dxfattribs=L)
        att(b, "NO", (0, -0.3), 2.5, "MC")
        b = B.new("TITLE-BLOCK")
        W, H = FR[2] - RX, 42
        F, T = {"layer": "G-FRAM"}, {"layer": "G-TABL"}
        b.add_lwpolyline([(0, 0), (W, 0), (W, H), (0, H)], close=True, dxfattribs=F)
        for y in (7, 14, 21, 32):
            b.add_line((0, y), (W, y), dxfattribs=T)
        for x, y0, y1 in ((69, 7, 21), (98, 21, 32)):
            b.add_line((x, y0), (x, y1), dxfattribs=T)
        tx = lambda t, x, y, h=2.5: b.add_text(
            t, height=h, dxfattribs={"layer": "G-TEXT", "style": FONT}
        ).set_placement((x, y), align=TA.MIDDLE_LEFT)
        for t, x, y in (
            ("圖名", 2, 26.5),
            ("圖號", 100, 26.5),
            ("比例", 2, 17.5),
            ("日期", 71, 17.5),
            ("版次", 107, 17.5),
            ("設計", 2, 10.5),
            ("審核", 71, 10.5),
            ("單位", 2, 3.5),
        ):
            tx(t, x, y)
            att(b, t, (x + 10, y), {"圖名": 4, "圖號": 4.5}.get(t, 2.5), "ML")
        att(b, "工程名稱", (2, 37), 3.5, "ML")
        tx("初稿，未經技師或建築師審核", 71, 3.5)

    def attach(s, folder, name, dwg, insert=(0, 0), scale=1.0, rotation=0.0, layer="G-XREF"):
        """掛底圖（DWG），引線找空位時會躲開底圖的線和字。回傳攤平的底圖，坐標已經換成我們的。"""
        import xrefs

        e = xrefs.attach(s.doc, name, dwg, insert, scale, rotation, layer)
        d = xrefs.open_ref((Path(folder) / dwg).with_suffix(".dxf"))
        B = flat(d, d.modelspace())
        M = e.matrix44()
        off = {l.dxf.name for l in d.layers if l.is_frozen() or l.is_off()}
        to = lambda P: (
            np.array([(v.x, v.y) for v in M.transform_vertices([(x, y, 0) for x, y in np.asarray(P).reshape(-1, 2)])])
            if len(P)
            else np.zeros((0, 2))
        )
        for l in B.seg:
            B.seg[l] = [(to(q).reshape(-1, 4), h) for q, h in B.seg[l]]
            s.under += [(q, 0.35) for q, _ in B.seg[l]] if l not in off else []
        B.txt = [(l, *to([(x, y)])[0], h * scale, t, o) for l, x, y, h, t, o in B.txt]
        T = to(
            [
                [x - a + r * c, y - b + r * q, x + a + r * c, y + b + r * q]
                for l, x, y, a, b, c, q in B.box
                if l not in off
                for r in (-0.8, 0, 0.8)
            ]
        ).reshape(-1, 4)
        s.under.append((T, 3))
        s.words = np.vstack([s.words, T])
        return B, d, to  # 底圖的字比底圖的線更不能壓

    # ── 圖紙 ──
    def sheet(s, no, title, scale, color=False):
        """一張 A3 橫式。color=True 出彩色（底圖淡灰、設施分色時用），不然出黑白。"""
        name = f"{no} {title}"
        d = s.doc
        if not s.sheets:
            d.layouts.rename(s.tpl.first if s.tpl else "Layout1", name)
            l = d.paperspace(name)
        else:
            l = d.layouts.new(name)
        s.sheets[no] = l
        put = {
            "工程名稱": s.project,
            "圖名": title,
            "圖號": no,
            "比例": scale,
            "日期": s.date,
            "版次": "初稿",
            "設計": "",
            "審核": "",
            "單位": s.unit,
        }
        if s.tpl:
            return s.tpl.sheet(l, put)
        l.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
        l.dxf.layout_flags = 1
        l.dxf.plot_configuration_file = "DWG To PDF.pc3"
        l.dxf.paper_size = "ISO_full_bleed_A3_(420.00_x_297.00_MM)"
        l.dxf.current_style_sheet = "acad.ctb" if color else "monochrome.ctb"
        s.box(*FR, "G-FRAM", l)
        s.ins("TITLE-BLOCK", (RX, FR[1]), 1, "G-FRAM", sp=l, **put)
        for e in l.query("INSERT"):
            for a in e.attribs:  # 圖名太長就縮小，不要壓到圖號
                if a.dxf.tag == "圖名":
                    a.dxf.height = max(2.5, min(4, 84 / wid(title)))
        return l

    def view(s, sheet, box, center, sc, tag=None, freeze=(), along=0):
        v = View(s, sheet, box, center, sc, tag, freeze, along)
        s.views.append(v)
        return v

    def title(s, sheet, t, scale, x, y, below=False):
        """視埠標題。below=True 把比例寫在下面一行。"""
        s.text(t, (x, y), 1, 4.5, "BL", sp=sheet)
        w = wid(t) * 4.5
        s.ln((x, y - 1.4), (x + w, y - 1.4), "G-FRAM", sheet)
        s.text(scale, (x, y - 6.4) if below else (x + w + 4, y), 1, 3, "BL", sp=sheet)

    def para(s, sheet, head, items, x, y, w=FR[2] - RX - 9, h=2.3, layer="G-TEXT"):
        """一段說明：標題和一條一條的字，照寬度斷行。回傳最底下的 y。"""
        if head:
            s.text(head, (x, y), 1, 3.2, "TL", sp=sheet, layer=layer)
            y -= 5.6
        L = [q for i in items for q in wrap(i, w, h, "　")]
        sheet.add_mtext(
            "\\P".join(L),
            dxfattribs={
                "layer": layer,
                "style": FONT,
                "char_height": h,
                "insert": (x, y),
                "attachment_point": 1,
                **EXACT,
            },
        )
        return y - h * 1.67 * len(L) - 1.6

    def table(s, sheet, x, y, cols, rows, h=2.2, rh=4.6, left=()):
        """表格。left 是靠左的欄。回傳最底下的 y。"""
        X = [x + sum(cols[:i]) for i in range(len(cols) + 1)]
        for i in range(len(rows) + 1):
            s.ln((x, y - i * rh), (X[-1], y - i * rh), "G-TABL", sheet)
        for a in X:
            s.ln((a, y), (a, y - rh * len(rows)), "G-TABL", sheet)
        for i, r in enumerate(rows):
            for j, t in enumerate(r):
                if str(t):
                    l = j in left and i
                    s.text(
                        str(t),
                        (X[j] + 1.2 if l else (X[j] + X[j + 1]) / 2, y - (i + 0.5) * rh),
                        1,
                        h,
                        "ML" if l else "MC",
                        sp=sheet,
                    )
        return y - rh * len(rows)

    def storage(s, sheet, x, y, levels, hwl, need=None, outlet=None, w=100, h=70, step=None):
        """滯洪池的體積-深度-面積曲線圖和表格，畫在圖紙上。(x, y) 是圖框左上角。
        levels 是由低到高的 [(水位, 那個水位的淨面積)]：直牆池給池底和池頂兩筆；有邊坡的每 0.5 m 和每個轉折都給一筆（中間用稜台公式算，給太少體積會差一點）。
        hwl 滿水位，need 需要的體積，outlet 給水深回傳放流量的函式。回傳（算體積的函式, 表格最底下的 y）。"""
        L = sorted(levels)
        z0 = L[0][0]
        top = L[-1][0]
        if not z0 < hwl <= top:
            raise ValueError(f"滿水位 {hwl} 不在 {z0}～{top} 之間")

        def area(z):
            i = max(0, min(len(L) - 2, bisect_right([q[0] for q in L], z) - 1))
            (a, A), (b, B) = L[i : i + 2]
            t = (z - a) / (b - a)
            return (A**0.5 + (B**0.5 - A**0.5) * t) ** 2

        def vol(z):
            Z = [z0, *(q[0] for q in L if z0 < q[0] < z), z]
            return sum(
                (b - a) / 3 * (P + Q + (P * Q) ** 0.5) for a, b in zip(Z, Z[1:]) for P, Q in [(area(a), area(b))]
            )

        nice = lambda v: next(m * 10**e for e in range(-3, 7) for m in (1, 2, 5) if m * 10**e >= v)
        V = vol(hwl)
        far = max(V, area(hwl), need or 0) * 1.12
        g = nice(far / 7)
        far = math.ceil(far / g) * g
        dz = step or nice((top - z0) / 7)
        oy = y - h
        X = lambda q: x + q / far * w
        Y = lambda z: oy + (z - z0) / (top - z0) * h
        tx = lambda t, a, b, al="MC", rot=0, k=2.3: s.text(t, (a, b), 1, k, al, rot, sp=sheet)
        for i in range(round(far / g) + 1):
            s.ln((X(i * g), oy), (X(i * g), y), "G-GRID", sheet)
            tx(f"{i * g:g}", X(i * g), oy - 3)
        for i in range(int((top - z0) / dz + 1e-6) + 1):
            z = z0 + i * dz
            s.ln((x, Y(z)), (x + w, Y(z)), "G-GRID", sheet)
            tx(f"{z:.2f}", x - 1.5, Y(z), "MR")
        s.box(x, oy, x + w, y, "G-TABL", sheet)
        Q = np.linspace(z0, hwl, 25 if len({q[1] for q in L}) > 1 else 2)
        s.pl([(X(vol(z)), Y(z)) for z in Q], "C-STRC", sp=sheet)
        s.pl([(X(area(z)), Y(z)) for z in Q], "C-STRC-HIDN", sp=sheet)
        s.ln((x, Y(hwl)), (x + w, Y(hwl)), "C-WATR", sheet)
        R = [[(X(vol(z)), Y(z)) for z in Q], [(X(area(z)), Y(z)) for z in Q], [(x, Y(hwl)), (x + w, Y(hwl))]]
        if need:
            zz = np.linspace(z0, top, 400)
            zn = float(np.interp(need, [vol(z) for z in zz], zz))
            R.append([(X(need), oy), (X(need), Y(zn)), (x, Y(zn))])
            s.pl(R[-1], "C-CNTR", sp=sheet)
        P = np.array(
            [
                (a[0] + (b[0] - a[0]) * k / 60, a[1] + (b[1] - a[1]) * k / 60)
                for r in R
                for a, b in zip(r, r[1:])
                for k in range(61)
            ]
        )
        put = []
        e = 2.4 * (top - z0) / h

        def tag(t, spots):  # 每個位置試一次，挑不壓線、不壓別的字、不超出圖框的
            n = wid(t) * 2.3
            box = lambda a, b, al: (a - n * (al == 6) - 0.5, b - 1.8, a + n * (al == 4) + 0.5, b + 1.8)

            def bad(q):
                B = box(*q)
                return (
                    np.sum((P[:, 0] > B[0]) & (P[:, 0] < B[2]) & (P[:, 1] > B[1]) & (P[:, 1] < B[3]))
                    + 999 * (B[0] < x or B[2] > x + w or B[3] > y)
                    + 999 * sum(B[0] < o[2] and o[0] < B[2] and B[1] < o[3] and o[1] < B[3] for o in put)
                )

            q = min(spots, key=bad)
            put.append(box(*q))
            sheet.add_mtext(
                t,
                dxfattribs={
                    "layer": "G-TEXT",
                    "style": FONT,
                    "char_height": 2.3,
                    "insert": q[:2],
                    "attachment_point": q[2],
                    **EXACT,
                },
            ).set_bg_color("canvas", scale=1.1)

        beside = lambda f, F: [
            q
            for k in F
            for z in [z0 + k * (hwl - z0)]
            for q in (
                (X(min(f(max(z - e, z0)), f(min(z + e, hwl)))) - 1.2, Y(z), 6),
                (X(max(f(max(z - e, z0)), f(min(z + e, hwl)))) + 1.2, Y(z), 4),
            )
        ]
        tag(
            f"滿水位 EL.{hwl:.2f}", [(a, Y(hwl) + b, 4) for b in (2.6, -2.6) for a in (x + 2, x + w * 0.3, x + w * 0.6)]
        )
        tag(f"體積（到滿水位 {V:.1f} m³）", beside(vol, (0.7, 0.6, 0.5, 0.4, 0.8, 0.3, 0.2, 0.1)))
        tag("面積", beside(area, (0.3, 0.2, 0.4, 0.5, 0.6, 0.7, 0.1)))
        if need:
            tag(
                f"需要 {need:g} m³" + ("，不夠" if need > V else ""),
                [(X(need) + a, oy + b, al) for b in (3, 8, 14, 20) for a, al in ((1.2, 4), (-1.2, 6))],
            )
        tx("體積（m³）、面積（m²）", x + w / 2, oy - 7.5, k=2.5)
        tx("水位 EL.（m）", x - 13.5, y - h / 2, rot=90, k=2.5)
        Z = [z0 + i * dz for i in range(int((hwl - z0) / dz - 1e-6) + 1)] + [hwl]
        return vol, s.table(
            sheet,
            x - 16,
            oy - 12,
            (22, 20, 24, 24) + (26,) * bool(outlet),
            [("水位 EL.", "水深 m", "面積 m²", "體積 m³") + ("放流量 cms",) * bool(outlet)]
            + [
                (f"{z:.2f}", f"{z - z0:.2f}", f"{area(z):.2f}", f"{vol(z):.1f}")
                + ((f"{outlet(z - z0):.4f}",) if outlet else ())
                for z in Z
            ],
        )

    def legend(s, sheet, x, y, items, w=62, rh=5.2):
        """圖例：(圖層或圖塊名稱, 說明)。圖塊給 ("FLOW", 說明)。"""
        s.text("圖例", (x, y), 1, 3.2, "TL", sp=sheet)
        y -= 8
        for i, (l, t) in enumerate(items):
            px, py = x + (i % 2) * w, y - i // 2 * rh
            if l in s.doc.blocks:
                s.ins(
                    l,
                    (px + 6, py),
                    1 if l == "FLOW" else 0.82,
                    {"FLOW": "C-FLOW", "WARN": "G-WARN"}.get(l, "G-TEXT"),
                    sp=sheet,
                    **({"NO": "A1"} if l == "BUBBLE" else {"NO": "1"} if l == "WARN" else {}),
                )
            else:
                s.ln((px, py), (px + 12, py), l, sheet)
            s.text(t, (px + 14.5, py), 1, 2.3, sp=sheet)
        return y - ((len(items) + 1) // 2) * rh

    def save(s, path):
        """先畫尺寸和固定的字，再替引線找空位，最後凍結別的視埠的字。"""
        for f in s.late:
            f()
        off = {l for v in s.views for l in v.own}
        for v in s.views:
            v.vp.frozen_layers = sorted({*v.freeze, *(off - v.own)})
        for v in s.views:
            v.settle()
        used = [e.dxf.dimstyle for e in s.msp.query("DIMENSION")]
        s.doc.header["$DIMSTYLE"] = max(set(used), key=used.count) if used else "Standard"
        s.doc.header["$TEXTSTYLE"] = s.tpl.finish(off) if s.tpl else FONT
        s.doc.header["$CLAYER"] = "0"
        s.doc.set_modelspace_vport(
            max((v.win[3] - v.win[1] for v in s.views), default=10), s.views[0].mid if s.views else (0, 0)
        )
        s.doc.saveas(path)
        return Path(path)


class View:
    """圖紙上的一個視埠。k 是紙上 1 mm 等於模型多少公尺。along 是模型裡的一個方向（度），視埠會轉到它在紙上是水平的；to() 把模型的點換成轉正以後的坐標，back() 換回來。"""

    def __init__(s, D, sheet, box, center, sc, tag=None, freeze=(), along=0):
        s.D, s.sc, s.k, s.mid, s.sheet, s.along = D, sc, sc / 1000, center, sheet, along
        c, q = s.ax = math.cos(math.radians(along)), math.sin(math.radians(along))
        s.to = lambda p: Vec2(p[0] * c + p[1] * q, p[1] * c - p[0] * q)
        s.back = lambda p: Vec2(p[0] * c - p[1] * q, p[1] * c + p[0] * q)
        s.ucs = UCS(ux=Vec3.from_deg_angle(along), uz=Vec3(0, 0, 1)) if along else None
        center = tuple(s.to(center))
        x, y, w, h = s.box = box
        k = s.k
        s.win = (center[0] - w * k / 2, center[1] - h * k / 2, center[0] + w * k / 2, center[1] + h * k / 2)
        s.freeze = set(freeze)
        s.want = []
        t = f"-{tag}" if tag else ""
        s.TX, s.DM = (
            D.layer(f"{n}{t}", *LAYERS[n][:3], f"{LAYERS[n][3]}{f'（{tag} 專用）' if tag else ''}")
            for n in ("G-TEXT", "G-DIMS")
        )
        s.own = {s.TX, s.DM} if tag else set()
        v = s.vp = sheet.add_viewport(
            center=(x + w / 2, y + h / 2),
            size=(w, h),
            view_center_point=center,
            view_height=h * k,
            dxfattribs={"layer": "G-VPRT", "view_twist_angle": -along % 360},
        )
        v.dxf.flags |= 16384
        s.style = D.tpl and D.tpl.dim(sc, k) or f"D-1-{sc:g}"
        if s.style not in D.doc.dimstyles:
            D.doc.dimstyles.new(
                s.style,
                dxfattribs=dict(
                    dimtxsty=FONT,
                    dimtxt=2.5,
                    dimasz=1.8,
                    dimexe=1.0,
                    dimexo=1.0,
                    dimgap=0.7,
                    dimscale=k,
                    dimdec=2,
                    dimtad=1,
                    dimzin=0,
                    dimdsep=46,
                    dimtih=0,
                    dimtoh=0,
                    dimlunit=2,
                    dimtix=0,
                    dimtmove=2,
                    dimtofl=1,
                    dimclrt=256,
                    dimclrd=256,
                    dimclre=256,
                    dimtfill=1,
                ),
            )

    def paper(s, p):
        p = s.to(p)
        return s.box[0] + (p[0] - s.win[0]) / s.k, s.box[1] + (p[1] - s.win[1]) / s.k

    def text(s, t, p, h=2.5, al="ML", rot=None, layer=None):
        """rot 是模型裡的角度，不給就是紙上水平。"""
        return s.D.text(t, p, s.k, h, al, s.along if rot is None else rot, layer or s.TX)

    def label(s, t, p, h=2.5, rot=None, al=5, layer=None):
        """有遮罩的字，壓在線上也看得清楚。al 是九宮格位置，5 是正中間。"""
        rot = s.along if rot is None else rot
        s.D.late.append(
            lambda: s.D.msp.add_mtext(
                t,
                dxfattribs={
                    "layer": layer or s.TX,
                    "style": FONT,
                    "char_height": h * s.k,
                    "insert": tuple(p)[:2],
                    "attachment_point": al,
                    "rotation": upright(rot - s.along) + s.along if al == 5 else rot,
                    **EXACT,
                },
            ).set_bg_color("canvas", scale=1.15)
        )

    def dim(s, a, b, base, ang=None, loc=None, text="<>"):
        """ang 是量的方向在模型裡的角度，不給就是紙上水平。"""
        q = lambda p: p and tuple(s.to(p))
        s._dim(q(a), q(b), q(base), 0 if ang is None else ang - s.along, q(loc), text)

    def _dim(s, a, b, base, ang, loc=None, text="<>"):
        s.D.late.insert(
            0,
            lambda: s.D.msp.add_linear_dim(
                text=text,
                base=base,
                p1=a,
                p2=b,
                angle=upright(ang),
                dimstyle=s.style,
                location=loc,
                dxfattribs={"layer": s.DM},
            ).render(ucs=s.ucs),
        )

    def chain(s, vals, fixed, base, vert=False):
        """一排連續尺寸。fixed 是被量的線的位置，base 是尺寸線。放不下數字的窄段，數字會移到旁邊。視埠轉過的，坐標用 v.to(點) 換算。"""
        k = s.k
        free = 1 if base > fixed else -1
        up = -1 if vert else 1
        n = len(vals) - 1
        used = {}
        for i, (a, b) in enumerate(zip(vals, vals[1:])):
            w, t, m, loc = abs(b - a) / k, wid(f"{abs(b - a):.2f}") * 2.5, (a + b) / 2, None
            if w < t:
                if i in (0, n - 1):
                    m += (1 if b > a else -1) * (1 if i else -1) * (w + t + 2) / 2 * k
                    o = up * 1.95
                else:
                    row = next(r for r in range(9) if r not in used or abs(m - used[r]) / k > t + 0.6)
                    used[row] = m
                    o = free * (2.95 + 3.2 * row)
                loc = (base + o * k, m) if vert else (m, base + o * k)
            s._dim(
                (fixed, a) if vert else (a, fixed),
                (fixed, b) if vert else (b, fixed),
                (base, a) if vert else (a, base),
                90 if vert else 0,
                loc,
            )

    def el(s, p, z, left=False, pre="EL."):
        return s.D.ins("EL-L" if left else "EL", p, s.k, s.TX, s.along, EL=z if isinstance(z, str) else f"{pre}{z:.2f}")

    def water(s, a, b, t, at=None, left=False):
        s.D.ln(a, b, "C-WATR")
        s.D.ins("WL-L" if left else "WL", at or a, s.k, s.TX, s.along, EL=t)

    def flow(s, p, ang, size=1.0):
        return s.D.ins("FLOW", p, s.k * size, "C-FLOW", ang)

    def bubble(s, no, p):
        return s.D.ins("BUBBLE", p, s.k, s.TX, s.along, NO=no)

    def warn(s, no, p):
        """三角記號。壓到底圖的字就往旁邊挪，最多 8 mm。"""
        W, k = s.D.words, s.k
        q = (
            min(
                ((r, a) for r in (0, 2, 4, 6, 8) for a in range(0, 360, 45)),
                key=lambda t: (
                    len(
                        inside(
                            W,
                            (
                                *(Vec2(p) + Vec2.from_deg_angle(t[1], t[0] * k) - Vec2(3.6 * k, 2.6 * k)),
                                *(Vec2(p) + Vec2.from_deg_angle(t[1], t[0] * k) + Vec2(3.6 * k, 3.8 * k)),
                            ),
                        )
                    )
                    > 0,
                    t[0],
                ),
            )
            if len(W)
            else (0, 0)
        )
        return s.D.ins("WARN", Vec2(p) + Vec2.from_deg_angle(q[1], q[0] * k), k, "G-WARN", s.along, NO=no)

    def north(s, p, k=1.0, true=0):
        """指北針，p 是紙上的位置。true 是真北離模型 +Y 幾度（逆時針）。"""
        return s.D.ins("NORTH", p, k, "G-TEXT", true - s.along, sp=s.sheet)

    def cut(s, no, a, b, side):
        """剖面線：兩端各一個圈，箭頭指向看的方向（side 是角度）。"""
        a, b = Vec2(a), Vec2(b)
        u = (b - a).normalize()
        s.D.ln(a, b, "G-SECT")
        [s.D.ins("SECT", p + u * q * 3.2 * s.k, s.k, "G-SECT", side, NO=no) for p, q in ((a, -1), (b, 1))]
        [t.dxf.set("rotation", s.along) for i in s.D.msp.query("INSERT")[-2:] for t in i.attribs]

    def note(s, t, tip, at=None, far=1.0, layer=None):
        s.want.append((t, Vec2(tip), Vec2(at) if at else None, far, layer or s.TX))

    # ── 引線自己找空位 ──
    def settle(s):
        if not s.want:
            return
        # 視埠轉過的，字、線、引線全部先換成轉正以後的坐標再找空位
        D, k = s.D, s.k
        fz = set(s.vp.frozen_layers)
        x0, y0, x1, y1 = s.win
        fr = lambda e: (lambda b: around((*s.to(b), *b[2:4], b[4] - math.radians(s.along))))(words(e)[-1])
        c, q = s.ax
        turn = lambda a: (
            np.column_stack(
                [
                    a[:, 0] * c + a[:, 1] * q,
                    a[:, 1] * c - a[:, 0] * q,
                    a[:, 2] * c + a[:, 3] * q,
                    a[:, 3] * c - a[:, 2] * q,
                ]
            )
            if s.along and len(a)
            else a
        )
        near = lambda b: b[2] > x0 and b[0] < x1 and b[3] > y0 and b[1] < y1
        words_ = [fr(e) for l, o, e in pieces(D.msp) if l not in fz and e.dxftype() in ("TEXT", "MTEXT", "ATTRIB")]
        T = [b for b in words_ if near(b)]
        B = flat(D.doc, D.msp)
        S = [(B.lines(l), 15.0 if l == "C-BNDY" else 1.0) for l in B.seg if l not in fz] + D.under  # 地界線不能被字蓋掉
        W = np.concatenate([np.full(len(a), w) for a, w in S])
        S = turn(np.concatenate([a for a, _ in S]))
        q = (
            (S[:, [0, 2]].max(1) > x0)
            & (S[:, [0, 2]].min(1) < x1)
            & (S[:, [1, 3]].max(1) > y0)
            & (S[:, [1, 3]].min(1) < y1)
        )
        S, W = S[q], W[q]
        L = []
        aims = [s.to(n[1]) for n in s.want]  # 每一條要指的點：先放的字蓋住了，後面的引線怎麼繞都會穿過它
        for t, tip, at, far, layer in sorted(s.want, key=lambda n: (n[2] is None, -len(n[0]))):
            tip = s.to(tip)
            at = at and s.to(at)
            rows = t.split("\n")
            w, h = max(map(wid, rows)) * 2.5 * k, 2.5 * k * (1 + 1.67 * (len(rows) - 1))
            best = None
            if at:
                right = at.x >= tip.x
                best = (0, at, right)
            else:
                for r in (6, 8, 10.5, 13.5, 17, 21, 26, 32, 40, 50):
                    if best and best[0] < r * 0.55 * far:
                        break
                    for a in range(0, 360, 15):
                        p = tip + Vec2.from_deg_angle(a, r * k)
                        right = math.cos(math.radians(a)) >= -0.01
                        b0 = p.x + 2.8 * k if right else p.x - 2.8 * k - w
                        b = (b0, p.y - h + 1.25 * k, b0 + w, p.y + 1.25 * k)
                        pad = 0.8 * k
                        c = (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)
                        if b[0] < x0 + 2 * k or b[2] > x1 - 2 * k or b[1] < y0 + 2 * k or b[3] > y1 - 2 * k:
                            continue
                        if c[0] < tip.x < c[2] and c[1] < tip.y < c[3]:
                            continue  # 字不能蓋住自己指的東西
                        hit = sum(
                            max(0, min(c[2], u[2]) - max(c[0], u[0])) * max(0, min(c[3], u[3]) - max(c[1], u[1])) > 0
                            for u in T
                        )
                        t0 = tip + Vec2.from_deg_angle(a, 0.3 * k)
                        lead = np.array(
                            [[t0.x, t0.y, p.x, p.y]]
                        )  # 從箭頭退一點再算，指著的那條線才不會有時算跨過、有時不算
                        score = (
                            r * 0.5 * far
                            + hit * 300
                            + 2.2 * W[inside(S, c)].sum()
                            + sum(len(inside(lead, (u[0] + pad, u[1] + pad, u[2] - pad, u[3] - pad))) for u in T) * 120
                            + sum(cross(lead[0], g) for g in L) * 60
                            + sum(c[0] < g.x < c[2] and c[1] < g.y < c[3] for g in aims) * 120
                            + len(inside(np.array(L, float).reshape(-1, 4), c))
                            * 120  # 別人的引線不能從這個字後面穿過去
                            + 0.5 * min(6, len(crossed(S, lead[0])) and np.minimum(W[crossed(S, lead[0])], 1).sum())
                        )
                        score = round(
                            score + 40 * (on_line(S, lead[0], 0.5 * k) > 0.4), 6
                        )  # 引線不能疊在別的線上；取到小數六位，同分時才不會看運氣
                        if best is None or score < best[0]:
                            best = (score, p, right)
                if best is None:
                    print(f"引線「{rows[0][:16]}」放不進視埠，箭頭在 ({s.back(tip).x:.1f}, {s.back(tip).y:.1f})")
                    continue
                if best[0] > 250:
                    print(f"引線「{rows[0][:16]}」找不到夠大的空位，會壓到別的字")
            _, p, right = best
            m = D.msp.add_multileader_mtext("Standard", dxfattribs={"layer": layer})
            m.set_content(
                t.replace("\n", "\\P"),
                style=FONT,
                char_height=2.5 * k,
                alignment=mleader.TextAlignment.left if right else mleader.TextAlignment.right,
            )
            m.context.mtext.line_spacing_style = 2
            m.set_leader_properties(color=256, linetype="BYLAYER", lineweight=-1)
            m.set_arrow_properties(size=1.8 * k)
            m.set_connection_properties(landing_gap=0.8 * k, dogleg_length=2 * k)
            m.add_leader_line(mleader.ConnectionSide.left if right else mleader.ConnectionSide.right, [tip])
            m.build(insert=Vec2(p.x + (2.8 if right else -2.8) * k, p.y + 1.25 * k), ucs=s.ucs)
            e = m.multileader
            e.dxf.layer = layer
            c = e.context.mtext
            c.has_bg_fill = c.use_window_bg_color = 1
            c.bg_scale_factor = 1.1
            T += [fr(e_) for l, o, e_ in pieces([e]) if e_.dxftype() in ("TEXT", "MTEXT")]
            L.append((tip.x, tip.y, p.x, p.y))


def inside(S, b):
    """哪幾條線段碰到這個框。"""
    if not len(S) or b[0] >= b[2] or b[1] >= b[3]:
        return np.zeros(0, int)
    t0, t1 = np.zeros(len(S)), np.ones(len(S))
    for i, (lo, hi) in ((0, (b[0], b[2])), (1, (b[1], b[3]))):
        a = S[:, i]
        d = S[:, i + 2] - a
        d = np.where(np.abs(d) < 1e-12, 1e-12, d)
        p, q = (lo - a) / d, (hi - a) / d
        t0, t1 = np.maximum(t0, np.minimum(p, q)), np.minimum(t1, np.maximum(p, q))
    return np.flatnonzero(t0 < t1)


def crossed(S, g):
    """哪幾條線段跟這條引線交叉。"""
    a, b = S[:, :2], S[:, 2:]
    p, q = np.array(g[:2]), np.array(g[2:])
    c = lambda u, v, w: (
        (v[..., 0] - u[..., 0]) * (w[..., 1] - u[..., 1]) - (v[..., 1] - u[..., 1]) * (w[..., 0] - u[..., 0])
    )
    return np.flatnonzero((c(p, q, a) * c(p, q, b) < 0) & (c(a, b, p) * c(a, b, q) < 0))


def cross(g, h):
    return bool(len(crossed(np.array([h], float), g)))


upright = lambda a: 90 - (90 - a) % 180  # 字的角度轉成從下面或右邊看得順的方向：-90 < 角度 <= 90


def spread(xs, gap):
    """一排字太擠時往兩邊推開，保持順序，每個至少隔 gap（可以給一串，照左到右每兩個之間的距離）。"""
    x = np.array(xs, float)
    o = np.argsort(x)
    y = x[o]
    for _ in range(200):
        d = gap - np.diff(y)
        d[d < 0] = 0
        if d.max(initial=0) < 1e-6:
            break
        y[:-1] -= d / 2
        y[1:] += d / 2
    out = np.empty_like(y)
    out[o] = y
    return out


def profile(v, x0, y0, zlo, zhi, ve, nodes, rows, length=None, grid=0.5, ground=None, bed=None, top=None, water=None):
    """縱斷面：橫向真實長度，縱向放大 ve 倍，左下角 (x0, y0) 是樁號 0、高程 zlo。
    nodes：[(樁號, 名稱)]；rows：[(列名, 列高 mm, [(樁號, 字, 直寫嗎)])]；ground、bed、top、water：[(樁號, 高程)]。回傳 X、Y 兩個換算函式和最底下的 y。"""
    D, k = v.D, v.k
    X = lambda q: x0 + q
    Y = lambda z: y0 + (z - zlo) * ve
    end = length or max(q for q, _ in nodes)
    hx = x0 - 25 * k
    for z in np.arange(math.ceil(zlo / grid - 1e-6) * grid, zhi + 1e-6, grid):
        D.ln((x0 - 1.5 * k, Y(z)), (X(end), Y(z)), "G-GRID")
        v.text(f"{z:.2f}", (x0 - 2.2 * k, Y(z)), 2.2, "MR")
    D.ln((x0, Y(zlo)), (x0, Y(zhi)), "G-TABL")
    v.text("EL.", (x0 - 2.2 * k, Y(zhi) + 3 * k), 2.2, "MR")
    for P, l in ((ground, "C-EXST"), (top, "C-STRC-VIEW"), (bed, "C-STRC"), (water, "C-WATR")):
        if P:
            D.pl([(X(a), Y(z)) for a, z in P], l)
    big = lambda q: max(
        [2.2 * (1.4 if up else wid(t)) for _, _, cells in rows for p, t, up in cells if p == q], default=2.6
    )  # 這一欄最寬的字
    w = [big(q) for q in sorted(q for q, _ in nodes)]
    xs = spread([X(q) for q, _ in nodes], np.array([(a + b) / 2 + 1.6 for a, b in zip(w, w[1:])]) * k)
    y = y0 - 2 * k
    rx = max(X(end) + 7 * k, xs.max() + (w[-1] / 2 + 1.2) * k)
    D.ln((hx, y), (rx, y), "G-TABL")
    for (q, n), x in zip(nodes, xs):
        D.ln((X(q), y0 - 2 * k), (X(q), Y(zhi)), "C-CNTR")
    at = dict(zip([q for q, _ in nodes], xs))
    for name, hh, cells in rows:
        v.text(name, (hx + 1 * k, y - hh * k / 2), 2.4)
        for q, t, up in cells:
            v.text(t, (at.get(q, X(q)), y - hh * k / 2), 2.2, "MC", 90 if up else 0)
        y -= hh * k
        D.ln((hx, y), (rx, y), "G-TABL")
    D.ln((hx, y0 - 2 * k), (hx, y), "G-TABL")
    D.ln((rx, y0 - 2 * k), (rx, y), "G-TABL")
    return X, Y, y
