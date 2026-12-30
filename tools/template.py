"""讀事務所的範本（DWG、DWT、DXF），讓我們的圖用他們的圖框、圖簽、圖層、字型和標註樣式。原檔不動。
    python cad.py template 範本.dwg work/案子/範本           # 產生 範本.dxf、範本對照.csv、範本說明.md、圖框.png
    python cad.py template --check 圖.dxf work/案子/範本     # 圖上用了範本沒有的圖層、字型、標註樣式，或圖簽空著
對照表是猜的，給人確認過再畫：kit.Drawing("工程名稱", template="work/案子/範本")。存檔時會換成範本的名稱。
圖簽的位置有三種寫法：屬性的標籤（圖名）、換掉原本的字（#物件編號）、寫在空格裡（@x,y,字高，紙上 mm）。"""

import argparse, csv, io, math, re, shutil, sys, tempfile
from collections import Counter
from pathlib import Path
import numpy as np
from ezdxf.enums import TextEntityAlignment as TA
from ezdxf.math import Matrix44
from base_map import frames
from domain import same
from flat import flat
from handoff_check import pieces, read, words
from records import gone, wording

ROLE = {  # 我們的圖層: 範本的圖層名稱或說明像什麼
    "C-BNDY": r"地界|基地(界|線|範圍)|境界|計畫範圍|BNDY|BOUND|PROP",
    "C-EXST": r"現況|既有|既設|原有|EXIST|EXST",
    "C-STRC-HIDN": r"隱藏|虛線|HIDD?E?N",
    "C-STRC-VIEW": r"細線|可見|看線|THIN",
    "C-STRC": r"結構|構造|輪廓|粗線|STRC|STRUC",
    "C-DRAN-PIPE": r"暗管|排水管|雨水管|PIPE",
    "C-DRAN": r"溝|排水|陰井|DRAI?N|DITCH",
    "C-CNTR": r"中心線|CEN(TE?R?)?(?![A-Z])|CNTR|(?<![A-Z])CL(?![A-Z])",
    "C-WATR": r"水位|水面|WATE?R|(?<![A-Z])WL(?![A-Z])",
    "C-FLOW": r"流向|FLOW",
    "C-TOPO-MAJR": r"計曲線|MAJOR|INDEX",
    "C-TOPO-TEXT": r"(等高線|高程)(文?字|標註|值)",
    "C-TOPO": r"等高線|首曲線|CONTOUR|TOPO|MINOR",
    "C-GRAD": r"坡[頂趾腳]|整地|平台|GRAD",
    "C-SLOP": r"示坡|坡面|SLOP",
    "C-RBAR": r"鋼筋|配筋|RE?BAR",
    "G-HATC": r"填充|網底|HATCH?",
    "G-SECT": r"剖面(符號|記號|位置|線)|剖線|SECT",
    "G-DIMS": r"尺寸|標註|DIM",
    "G-TEXT": r"文字|註記|TEXT|TXT|NOTE|ANNO",
    "G-GRID": r"格線|網格|GRID",
    "G-TABL": r"表格|TABL",
    "G-FRAM": r"圖框|圖[簽籤]|FRAM|TITL|BORDER",
    "G-WARN": r"待(確認|決定)|修正|雲形|REV|CLOUD",
    "G-VPRT": r"視埠|視窗|VPORT|VPRT|VIEWPORT",
}
FIELD = {
    "工程名稱": r"工程名稱|計[畫劃]名稱|案名|PROJ\w*",
    "圖名": r"圖名|圖面名稱|(DWG|SHEET|DRAWING)?[ _.-]*(TITLE|NAME)",
    "圖號": r"圖號|圖面編號|張號|(DWG|SHEET|DRAWING)[ _.-]*NO",
    "比例": r"比例尺?|SCALE",
    "日期": r"日期|DATE",
    "版次": r"版次|版本|REV\w*",
    "設計": r"設計者?|DESIGN\w*",
    "審核": r"審核|[校複]核|CHECK\w*",
    "單位": r"單位|UNITS?",
}
NOTE = "初稿，未經技師或建築師審核"
PAPER = {"A3": (420, 297), "A1": (841, 594), "A2": (594, 420), "A0": (1189, 841), "A4": (297, 210)}
own = lambda e, k: e.dxf.get(k) if e.dxf.hasattr(k) else None  # 有些物件沒有圖層或字型
tidy = lambda s: re.sub(r"[\s:：()（）]", "", same(s)).upper()


def paper(l):
    w, h = l.dxf.get("paper_width", 0), l.dxf.get("paper_height", 0)
    k = 25.4 if l.dxf.get("plot_paper_units", 1) == 0 and max(w, h) < 60 else 1
    return ((h, w) if l.dxf.get("plot_rotation", 0) in (1, 3) else (w, h)) if max(w, h) * k > 100 else (420, 297)


def lines(doc, ents):
    """線段，和每個字的（圖層, 中心 x, 中心 y, 字高, 內容, 物件編號）。"""
    ents = list(ents)
    B = flat(doc, ents)
    S = [B.lines(l) for l in B.seg]
    return (np.concatenate(S) if S else np.zeros((0, 4))), [
        (l, b[0], b[1], h, t, (o or e).dxf.handle)
        for l, o, e in pieces(ents)
        if e.dxftype() in ("TEXT", "MTEXT", "ATTRIB")
        for t, h, _, b in [words(e)]
        if t
    ]


def fit(w, h, tall):
    """模型空間裡的圖框是哪一種紙、放大幾倍。留白要在 0～30 mm，倍數要是整數比例；同時說得通就選最小、字又不會小於 2 mm 的紙。"""
    best = []
    for n, (W, H) in PAPER.items():
        for m in (1, 2, 2.5, 3, 4, 5, 6, 7.5):
            for e in range(-4, 4):
                k = m * 10.0**e
                a, b = W - w / k, H - h / k
                if -0.5 < a < 60 and -0.5 < b < 60:
                    best.append((tall / k < 2 if tall else 0, W, abs(a) + abs(b), k, n))
    return min(best)[4:2:-1] if best else None


def find(doc):
    """圖框在哪裡：先看配置，都是空的再看模型空間。回傳 [(名稱, 物件, 搬到紙上的矩陣, 紙寬, 紙高, 說明)]。"""
    out = []
    for n in doc.layout_names_in_taborder():
        if n == "Model":
            continue
        l = doc.paperspace(n)
        E = [e for e in l if e.dxftype() != "VIEWPORT"]
        w, h = paper(l)
        if E:
            out.append((n, E, None, w, h, f"配置「{n}」，紙張 {w:.0f}×{h:.0f} mm"))
    if out or not len(doc.modelspace()):
        return out
    m = doc.modelspace()
    S, T = lines(doc, m)
    if not len(S):
        return out
    lo, hi = np.minimum(S[:, :2], S[:, 2:]).min(0), np.maximum(S[:, :2], S[:, 2:]).max(0)
    for i, (x0, y0, x1, y1) in enumerate(frames(S, lo, hi), 1):
        k = fit(x1 - x0, y1 - y0, np.median([t[3] for t in T if x0 < t[1] < x1 and y0 < t[2] < y1] or [0]))
        pad = 0.002 * (x1 - x0)
        if not k:
            continue
        W, H = PAPER[k[0]]
        M = (
            Matrix44.translate(-(x0 + x1) / 2, -(y0 + y1) / 2, 0)
            @ Matrix44.scale(1 / k[1])
            @ Matrix44.translate(W / 2, H / 2, 0)
        )
        E = []
        for e in m:
            s, t = lines(doc, [e])
            P = np.concatenate([s.reshape(-1, 2), np.array([q[1:3] for q in t], float).reshape(-1, 2)])
            if len(P) and (P >= (x0 - pad, y0 - pad)).all() and (P <= (x1 + pad, y1 + pad)).all():
                E.append(e)
        out.append((f"模型{i}", E, M, W, H, f"模型空間第 {i} 個框，看起來是 {k[0]}，模型的 {k[1]:g} 個單位是紙上 1 mm"))
    return out


def cell(S, x, y):
    """(x, y) 所在的格子：往左、下、右、上碰到的第一條線。"""
    V, H = S[abs(S[:, 0] - S[:, 2]) < 0.05], S[abs(S[:, 1] - S[:, 3]) < 0.05]
    v = V[(V[:, [1, 3]].min(1) <= y) & (V[:, [1, 3]].max(1) >= y), 0]
    h = H[(H[:, [0, 2]].min(1) <= x) & (H[:, [0, 2]].max(1) >= x), 1]
    return (
        max(v[v < x], default=-9e9),
        max(h[h < y], default=-9e9),
        min(v[v > x], default=9e9),
        min(h[h > y], default=9e9),
    )


def free(S, T, w, h):
    """圖框裡最大的一塊空白（紙上 mm）：左下 x、y，右上 x、y。"""
    from kit import wid

    ink = np.zeros((int(h) + 1, int(w) + 1), bool)
    for x0, y0, x1, y1 in S:
        n = int(max(abs(x1 - x0), abs(y1 - y0)) * 2) + 2
        X, Y = np.linspace(x0, x1, n), np.linspace(y0, y1, n)
        ok = (X >= 0) & (Y >= 0) & (X < w) & (Y < h)
        ink[Y[ok].astype(int), X[ok].astype(int)] = True
    for _, x, y, z, t, _ in T:
        q = wid(t) * z / 2
        ink[max(0, int(y - z)) : int(y + z) + 1, max(0, int(x - q)) : int(x + q) + 1] = True
    up = np.zeros(ink.shape[1] + 1, int)
    best = (0,)
    for r in range(ink.shape[0]):
        up[:-1] = np.where(ink[r], 0, up[:-1] + 1)
        st = []
        for c, u in enumerate(up):
            s = c
            while st and st[-1][1] >= u:
                s, z = st.pop()
                best = max(best, (z * (c - s), s, r - z + 1, c, r + 1))
            st.append((s, u))
    _, a, b, c, d = best
    return a + 2, b + 2, c - 2, d - 2


def fields(doc, E, S, T, M):
    """圖簽每一格要填在哪裡。先找屬性；沒有就找「圖名」這種標題，填旁邊的空格，旁邊已經有字就換掉它。"""
    out = {}
    tags = [
        (
            a.dxf.tag,
            (
                doc.blocks.get(e.dxf.name).get_attdef(a.dxf.tag).dxf.get("prompt", "")
                if doc.blocks.get(e.dxf.name) and doc.blocks.get(e.dxf.name).get_attdef(a.dxf.tag)
                else ""
            ),
        )
        for e in E
        if e.dxftype() == "INSERT"
        for a in e.attribs
    ]
    for f, pat in FIELD.items():
        hit = (
            next((t for t, _ in tags if re.fullmatch(pat, tidy(t))), None)
            or next((t for t, p in tags if re.search(pat, tidy(p))), None)
            or next((t for t, _ in tags if re.search(pat, tidy(t))), None)
        )
        if hit:
            out[f] = (hit, "屬性的標籤", "高")
            continue
        for l, x, y, h, t, who in T:
            if tags or not re.fullmatch(pat, tidy(t)):
                continue
            from kit import wid

            q = wid(t) * h / 2
            a, b, c, d = cell(S, x, y)
            inside = lambda r: [u for u in T if r[0] < u[1] < r[2] and r[1] < u[2] < r[3] and u[4] != t]
            here = inside((a, b, c, d))
            if here:
                out[f] = (f"#{here[0][5]}", f"「{t}」同一格裡的字「{here[0][4][:12]}」", "中")
                break
            if c - (x + q) > 1.2 * 2 * q and c < 9e8:
                out[f] = (f"@{x + q + 1.5:.1f},{y:.1f},{h:.2f}", f"「{t}」右邊的空位", "中")
                break
            for r in (cell(S, c + 0.6, y), cell(S, x, b - 0.6)):
                if r[2] - r[0] > 4 * h and r[2] < 9e8 and r[3] - r[1] > 1.2 * h and r[3] < 9e8:
                    who = inside(r)
                    out[f] = (
                        (f"#{who[0][5]}", f"「{t}」隔壁格的字「{who[0][4][:12]}」", "中")
                        if who
                        else (f"@{r[0] + 1.5:.1f},{(r[1] + r[3]) / 2:.1f},{h:.2f}", f"「{t}」隔壁的空格", "中")
                    )
                    break
            if f in out:
                break
    return out


def solid(d, m):
    """我們畫虛線、中心線，範本那一層卻是實線的。看不到的線變成實線會看錯圖，所以線型改設在物件上。"""
    from kit import LAYERS

    return [
        a
        for a, b in m.items()
        if a in LAYERS
        and LAYERS[a][2] != "Continuous"
        and b in d.layers
        and d.layers.get(b).dxf.linetype.upper() in ("CONTINUOUS", "BYLAYER", "")
    ]


def chinese(st):
    return bool(st.dxf.get("bigfont")) or bool(
        re.search(
            r"kaiu|msjh|ming|simsun|simhei|noto.*(tc|cjk)|標楷|細明|正黑",
            st.dxf.get("font", "") + "".join(st.get_extended_font_data()[:1]),
            re.I,
        )
    )


def guess(doc, E):
    """圖層、字型、標註樣式各猜一個。範本的一個圖層只給一個用途，不然虛線、實線會混在一起。"""
    L = {l.dxf.name: l for l in doc.layers if l.dxf.name not in ("0", "Defpoints") and "|" not in l.dxf.name}
    left = dict(L)
    R = []
    for ours in sorted(ROLE, key=lambda n: (n not in L,)):
        hit = (
            [ours]
            if ours in left
            else sorted((n for n in left if re.search(ROLE[ours], same(n), re.I)), key=len)
            or sorted((n for n, l in left.items() if re.search(ROLE[ours], same(l.description or ""), re.I)), key=len)
        )
        if hit:
            left.pop(hit[0])
        R.append(
            (
                "圖層",
                ours,
                hit[0] if hit else "",
                ""
                if not hit
                else "名稱一樣"
                if hit[0] == ours
                else f"名稱像；也可能是 {'、'.join(hit[1:4])}"
                if hit[1:]
                else "名稱像",
                "高" if hit and hit[0] == ours else "中" if hit else "",
            )
        )
    R.sort(key=lambda r: list(ROLE).index(r[1]))
    used = Counter(e.dxf.get("style", "Standard") for e in E if e.dxftype() in ("TEXT", "MTEXT")) + Counter(
        a.dxf.get("style", "Standard") for e in E if e.dxftype() == "INSERT" for a in e.attribs
    )
    st = sorted(
        doc.styles, key=lambda s: (not chinese(s), -used[s.dxf.name], s.dxf.name != doc.header.get("$TEXTSTYLE"))
    )
    st = [s for s in st if s.dxf.name and chinese(s)]
    R.append(
        (
            "字型",
            "文字",
            st[0].dxf.name if st else "",
            f"{st[0].dxf.font} {st[0].dxf.get('bigfont', '')}".strip() if st else "找不到有中文的字型樣式",
            "中" if st else "",
        )
    )
    now = doc.header.get("$DIMSTYLE", "")
    ds = [s.dxf.name for s in doc.dimstyles]
    pick = (
        now
        if now in ds and now not in ("Standard", "ISO-25")
        else next((n for n in ds if n not in ("Standard", "ISO-25", "Annotative")), "")
    )
    R.append(
        (
            "標註",
            "尺寸",
            pick,
            "檔頭目前用的樣式" if pick and pick == now else "第一個不是預設的樣式" if pick else "只有預設的樣式",
            "中" if pick else "",
        )
    )
    return R


class Template:
    """畫圖時用：從範本開檔，每張圖複製一次圖框、填圖簽，存檔前換成範本的名稱。"""

    def __init__(s, folder):
        s.folder = Path(folder)
        rows = list(csv.DictReader(io.StringIO(wording(s.folder / "範本對照.csv"))))
        s.map = {
            k: {r["我們的"]: r["範本的"].strip() for r in rows if r["項目"] == k and r["範本的"].strip()}
            for k in ("圖層", "圖簽", "字型", "標註", "圖框")
        }
        d = s.doc = read(s.folder / "範本.dxf")
        F = find(d)
        want = s.map["圖框"].get("圖框")
        f = next((x for x in F if x[0] == want), None)
        if not f:
            sys.exit(f"範本裡找不到圖框「{want}」，有：{'、'.join(x[0] for x in F) or '沒有'}")
        s.name, s.items, s.M, s.w, s.h, _ = f
        s.free = tuple(map(float, s.map["圖框"]["可用範圍"].split(",")))
        s.page = {
            k: v
            for k, v in (d.paperspace(s.name).dxf.all_existing_dxf_attribs() if s.M is None else {}).items()
            if k
            not in ("handle", "owner", "name", "taborder", "block_record_handle", "viewport_handle", "layout_flags")
        }
        for e in s.items:
            (d.paperspace(s.name) if s.M is None else d.modelspace()).unlink_entity(e)
        d.modelspace().delete_all_entities()
        names = [n for n in d.layout_names_in_taborder() if n != "Model"]
        [d.layouts.delete(n) for n in names[1:]]
        d.paperspace(names[0]).delete_all_entities()
        s.first = names[0]
        s.ds = {}
        s.S = np.zeros((0, 4))

    def sheet(s, l, values):
        if s.M is None:
            [l.dxf.set(k, v) for k, v in s.page.items()]
        else:
            style = s.doc.modelspace().dxf.get("current_style_sheet", "")
            l.page_setup(size=(s.w, s.h), margins=(0, 0, 0, 0), units="mm")
            l.dxf.plot_configuration_file = "DWG To PDF.pc3"
            l.dxf.current_style_sheet = style or "monochrome.ctb"
        new = {}
        [v.dxf.set("layer", "0") for v in l.query("VIEWPORT")]
        for e in s.items:
            try:
                c = e.copy()
            except Exception:
                print(f"圖框裡的 {e.dxftype()} 帶不過來，要在 AutoCAD 補")
                continue
            if s.M is not None:
                c.transform(s.M)
            l.add_entity(c)
            new[e.dxf.handle] = c
        S, _ = lines(s.doc, new.values())
        att = {a.dxf.tag: a for c in new.values() if c.dxftype() == "INSERT" for a in c.attribs}
        for f, v in values.items():
            to = s.map["圖簽"].get(f)
            if not to or not v:
                continue
            if to.startswith("@"):
                x, y, h = map(float, to[1:].split(","))
                e = l.add_text(v, height=h, dxfattribs={"layer": "G-TEXT", "style": "TC"}).set_placement(
                    (x, y), align=TA.MIDDLE_LEFT
                )
            else:
                e = new.get(to[1:]) if to.startswith("#") else att.get(to)
                if e is None:
                    print(f"圖簽「{f}」要填的 {to} 不在圖框裡")
                    continue
                if e.dxftype() == "MTEXT":
                    e.text = v
                else:
                    e.dxf.text = v
            squeeze(e, S)
        x0, _, _, y1 = s.free
        l.add_text(NOTE, height=3.5, dxfattribs={"layer": "G-TEXT", "style": "TC"}).set_placement(
            (x0, y1), align=TA.TOP_LEFT
        )
        return l

    def dim(s, sc, k):
        """範本的標註樣式，照這個視埠的比例複製一個。長相照範本，數字一律公尺、兩位小數。"""
        base = s.map["標註"].get("尺寸")
        if not base:
            return None
        name = f"{base}-1-{sc:g}"
        if name not in s.doc.dimstyles:
            d = s.doc.dimstyles.duplicate_entry(base, name).dxf
            t = d.get("dimtxt", 2.5)
            f = 1 if 1.5 <= t <= 5 else 2.5 / t  # 字高不像紙上的 mm，就整組縮到 2.5
            for a, z in (
                ("dimtxt", 2.5),
                ("dimasz", 1.8),
                ("dimexe", 1),
                ("dimexo", 1),
                ("dimgap", 0.7),
                ("dimtsz", 0),
            ):
                d.set(a, d.get(a, z) * f)
            for a, z in dict(
                dimscale=k,
                dimlfac=1,
                dimdec=2,
                dimrnd=0,
                dimzin=0,
                dimdsep=46,
                dimlunit=2,
                dimpost="",
                dimtad=1,
                dimtih=0,
                dimtoh=0,
                dimtix=0,
                dimtmove=2,
                dimtofl=1,
                dimtfill=1,
            ).items():
                d.set(a, z)
        return name

    def finish(s, extra=()):
        """換成範本的名稱。extra 是視埠專用的圖層（G-TEXT-A），長相照範本的那一層複製。"""
        d, m = s.doc, dict(s.map["圖層"])
        for n in extra:
            base = next((k for k in sorted(m, key=len, reverse=True) if n.startswith(k + "-")), None)
            if base:
                new = f"{m[base]}{n[len(base) :]}"
                new in d.layers or d.layers.duplicate_entry(m[base], new)
                m[n] = new
        dash = {a: d.layers.get(a).dxf.linetype for a in solid(d, m)}
        m = {a: b for a, b in m.items() if a != b}
        st = s.map["字型"].get("文字")
        font = d.styles.get(st) if st else None
        h = font.dxf.handle if font else None
        [e.destroy() for e in s.items]
        s.items = []
        for e in list(d.entitydb.values()):
            if not e.is_alive:
                continue
            if own(e, "layer") in dash and e.dxftype() != "LAYER" and not e.dxf.hasattr("linetype"):
                e.dxf.linetype = dash[e.dxf.layer]
            if own(e, "layer") in m:
                e.dxf.layer = m[e.dxf.layer]
            if e.dxftype() == "VIEWPORT":
                e.frozen_layers = sorted({m.get(n, n) for n in e.frozen_layers})
            if font and own(e, "dimtxsty") == "TC":
                e.dxf.dimtxsty = st
            if font and own(e, "style") == "TC":
                e.dxf.style = st
                if e.dxftype() in ("TEXT", "ATTRIB", "ATTDEF"):
                    e.dxf.width = font.dxf.get("width", 1) or 1
            if font and e.dxftype() in ("MULTILEADER", "MLEADER"):
                e.dxf.text_style_handle = h
                e.context.mtext and setattr(e.context.mtext, "style_handle", h)
        [d.layers.remove(a) for a in m if a in d.layers]
        if font:
            d.styles.remove("TC")
        return st or "TC"


def squeeze(e, S):
    """字比格子寬就壓扁，最多壓到七成；還是放不下再縮小。"""
    _, h, _, (x, y, w, _, r) = words(e)
    if abs(math.sin(r)) > 0.1:
        return
    a, _, c, _ = cell(S, x - w + 0.3, y)
    room = c - max(a, x - w) - 1.2
    if c > 9e8 or 2 * w <= room:
        return
    q = room / (2 * w)
    if e.dxftype() == "MTEXT":
        e.dxf.char_height *= q
    else:
        e.dxf.width = e.dxf.get("width", 1) * max(q, 0.7)
        e.dxf.height *= min(1, q / 0.7)


def make(src, out):
    from preview import render

    out = Path(out)
    if not Path(src).is_file():  # 檔名打錯，不要留下空的資料夾
        raise FileNotFoundError(2, "沒有這個檔", str(src))
    out.mkdir(parents=True, exist_ok=True)
    to = out / "範本.dxf"
    if Path(src).suffix.lower() in (".dwg", ".dwt"):
        import dwg

        with tempfile.TemporaryDirectory() as t:
            shutil.copy(src, f"{t}/a.dwg")
            dwg.convert(f"{t}/a.dwg", to)
    elif Path(src).resolve() != to.resolve():
        shutil.copy(src, to)
    doc = read(to)
    F = find(doc)
    ask = []
    if not F:
        sys.exit("找不到圖框：配置是空的，模型空間也沒有像 A0～A4 的框")
    size = lambda f: abs(f[3] - 420) + abs(f[4] - 297)
    F.sort(key=size)
    name, E, M, w, h, said = F[0]
    E2 = []
    for e in E:
        try:
            c = e.copy()
        except Exception:
            ask.append(f"圖框裡有 {e.dxftype()}（可能是公司標誌），帶不過來，要在 AutoCAD 補")
            continue
        if M is not None:
            c.transform(M)
        c.dxf.handle = e.dxf.handle
        E2.append(c)
    S, T = lines(doc, E2)
    fr = free(S, T, w, h)
    fd = fields(doc, E2, S, T, M)
    rows = [
        ("圖框", "圖框", name, said, "高" if len(F) == 1 else "中"),
        (
            "圖框",
            "可用範圍",
            ",".join(f"{v:.0f}" for v in (*fr[:3], fr[3] - 0)),
            "圖框裡最大的一塊空白：左、下、右、上，紙上 mm",
            "中",
        ),
    ]
    rows += [("圖簽", f, *fd.get(f, ("", "找不到這一格", ""))) for f in FIELD]
    rows += guess(doc, E)
    with (out / "範本對照.csv").open("w", newline="", encoding="utf-8-sig") as f:
        c = csv.writer(f)
        c.writerow(("項目", "我們的", "範本的", "怎麼猜的", "多確定"))
        c.writerows(rows)
    if len(F) > 1:
        ask.append(f"有 {len(F)} 個圖框（{'、'.join(f[0] for f in F)}），先選「{name}」，對不對？")
    lost = [r[1] for r in rows if r[0] == "圖層" and not r[2]]
    from kit import LAYERS

    if lost:
        ask.append("這些東西範本沒有對應的圖層，要放哪一層：" + "、".join(f"{LAYERS[n][3]}（{n}）" for n in lost))
    flat_ = solid(doc, {r[1]: r[2] for r in rows if r[0] == "圖層" and r[2]})
    if flat_:
        ask.append(
            "這幾層在範本是實線，我們要畫虛線或鏈線，線型會直接設在物件上："
            + "、".join(f"{LAYERS[n][3].split('：')[0]}（{next(r[2] for r in rows if r[1] == n)}）" for n in flat_)
        )
    if (w, h) != (420, 297):
        ask.append(
            f"圖框是 {w:.0f}×{h:.0f} mm，零件庫的字高 2.2～2.5 mm 是照 A3 設的，縮印成 A3 會太小。實際用哪一種紙出圖？"
        )
    if [r for r in rows if r[0] == "圖簽" and not r[2]]:
        ask.append("圖簽找不到這幾格：" + "、".join(r[1] for r in rows if r[0] == "圖簽" and not r[2]))
    ctb = (doc.paperspace(name) if M is None else doc.modelspace()).dxf.get("current_style_sheet", "")
    ask.append(
        f"出圖型式是 {ctb}，線寬由它決定，要跟對方拿這個檔"
        if ctb and ctb.lower() not in ("monochrome.ctb", "acad.ctb", "grayscale.ctb")
        else "範本沒有指定出圖型式（ctb），線寬用什麼決定？"
        if not ctb
        else f"出圖型式是 {ctb}，AutoCAD 內建的"
    )
    u = {1: "英寸", 4: "公釐", 5: "公分", 6: "公尺"}.get(doc.header.get("$INSUNITS", 0), "沒寫")
    ask.append(f"範本的單位是{u}；我們的模型用公尺，尺寸寫公尺、兩位小數。對方要公分或公釐，要先說")
    odd = [s.dxf.name for s in doc.styles if s.dxf.get("font", "").lower().endswith(".shx") or s.dxf.get("bigfont")]
    if odd:
        ask.append(f"字型樣式 {'、'.join(odd[:5])} 用 SHX 字型，對方沒附字型檔的話，別台電腦看到的字會不一樣")
    (out / "範本說明.md").write_text(
        "# 範本說明\n\n"
        + f"- 圖框：{said}\n- 可用範圍：x {fr[0]:.0f}～{fr[2]:.0f}、y {fr[1]:.0f}～{fr[3]:.0f} mm，左上角會放「{NOTE}」，視埠請從 y {fr[3] - 6:.0f} 以下開始排\n- 圖層 {len(doc.layers)} 個，對上 {len(ROLE) - len(lost)}／{len(ROLE)}\n\n看 `圖框.png`，再改 `範本對照.csv` 的「範本的」那一欄。都是猜的，沒有人確認過。\n\n## 要問\n\n"
        + "\n".join(f"- {a}" for a in dict.fromkeys(ask))
        + "\n",
        encoding="utf-8",
    )
    t = Template(out)
    l = t.doc.paperspace(t.first)
    t.doc.styles.new("TC", dxfattribs={"font": "msjh.ttc"})
    t.sheet(l, {f: f"〔{f}〕" for f in FIELD})
    x0, y0, x1, y1 = t.free
    l.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"color": 1})
    t.doc.saveas(out / "t.dxf")
    p = render(out / "t.dxf", out, 100)[0]
    Path(p).replace(out / "圖框.png")
    gone(out / "t.dxf")
    print((out / "範本說明.md").read_text(encoding="utf-8"))
    return rows


def check(dxf, folder):
    """圖上用了哪些範本沒有的東西。視埠專用的圖層（文字-A）算範本的。"""
    d, t = read(dxf), read(Path(folder) / "範本.dxf")
    L, S, D = ({x.dxf.name for x in q} for q in (t.layers, t.styles, t.dimstyles))
    used = {"圖層": Counter(), "字型": Counter(), "標註樣式": Counter()}
    tail = lambda n, H: n in H or any(n.startswith(h + "-") for h in H if h not in ("0", "Standard"))
    for b in d.blocks:
        for e in b:
            for q in (e, *getattr(e, "attribs", ())):
                used["圖層"][q.dxf.get("layer", "0")] += 1
                if q.dxftype() in ("TEXT", "MTEXT", "ATTRIB", "ATTDEF"):
                    used["字型"][q.dxf.get("style", "Standard")] += 1
                if q.dxftype() == "DIMENSION":
                    used["標註樣式"][q.dxf.get("dimstyle", "Standard")] += 1
    out = {k: {n: c for n, c in u.items() if n != "0" and not tail(n, H)} for (k, u), H in zip(used.items(), (L, S, D))}
    tpl = Template(folder)
    out["圖簽空著"] = {}
    for n in d.layout_names_in_taborder()[1:]:
        att = {a.dxf.tag: a.dxf.text for e in d.paperspace(n).query("INSERT") for a in e.attribs}
        for f, to in tpl.map["圖簽"].items():
            if to in att and not att[to].strip():
                out["圖簽空著"].setdefault(n, []).append(f)
    return out


def cli(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py template", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("src", metavar="範本或圖", help="事務所的範本；加 --check 時是畫好的圖")
    a.add_argument("folder", metavar="範本資料夾", help="產生的東西放哪裡；加 --check 時是之前產生的那個")
    a.add_argument("--check", action="store_true", help="查圖上有沒有用到範本沒有的東西，圖簽有沒有空著")
    a = a.parse_args(argv)
    if not a.check:
        make(a.src, a.folder)
        return 0
    r = check(a.src, a.folder)
    [print(f"{k}：{v or '沒有問題'}") for k, v in r.items()]
    return int(any(r[k] for k in ("圖層", "字型", "標註樣式")))


if __name__ == "__main__":
    sys.exit(cli())
