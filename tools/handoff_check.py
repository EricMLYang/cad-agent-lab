"""交接檢查：這個 DXF 交給用 AutoCAD 的人，改不改得動？只查檔案事實，不評設計好壞。
用法：python handoff_check.py 圖.dxf [--json 輸出.json]
要 DWG 用 dwg.py 轉，它會自己比對有沒有掉東西。"""

import argparse, json, math, re, sys
from collections import Counter
from pathlib import Path
import ezdxf
import numpy as np, shapely
from ezdxf import const, recover
from ezdxf.entities import DXFTagStorage
from ezdxf.math import Vec3
from ezdxf.path import make_path
from ezdxf.tools.text import MTextContext, MTextParser, TokenType, plain_mtext

sys.path.insert(0, str(Path(__file__).resolve().parent))
from han import trad
from records import said
import domain, pages


def read(p):
    """讀圖，DXF、DWG 都可以。"""
    from records import Dxf, as_text, lame, parse, sniff

    b = Path(p).read_bytes()
    sniff(b, Path(p).name)
    if b[:2] == b"AC":
        return parse(as_text(Path(p)))
    if lame(b):  # 少了標記的，補好再讀
        return parse(b)
    try:
        if b"\\U+" in b and not b.startswith(b"AutoCAD Binary"):
            from records import sound

            return sound(b)  # 舊檔的罕見字
        d = Dxf.__new__(Dxf)
        d.data = b
        code = None if b.startswith(b"AutoCAD Binary") else d.codec  # 檔頭沒寫字碼的，ezdxf 一律當成西歐的
        del b, d
        return ezdxf.readfile(p, encoding=code)
    except (ezdxf.DXFStructureError, UnicodeDecodeError):
        return recover.readfile(p)[0]  # 別的軟體存壞的檔


def sized(p):
    """讀圖，單位照判斷過的（人指定的最先，見 index.forced）：檔案自己寫的常常是錯的，每一支檢查要用同一個。檔案寫的放在 doc.said。"""
    from index import Index

    doc = read(p)
    doc.said = doc.header.get("$INSUNITS", 0)
    try:
        doc.header["$INSUNITS"] = Index.open(p).code or doc.said
    except (ValueError, OSError):
        pass  # 索引建不起來，照檔案寫的
    return doc


def prop(e, k, other=None):
    """圖層、顏色這類屬性。ezdxf 不認得的物件（像 Civil 3D 的管線）要從原始資料拿。"""
    try:
        return e.dxf.get(k, other)
    except ezdxf.DXFError:
        try:
            return e.graphic_properties().get(k, other)
        except Exception:
            return other


def layer_of(e):
    return prop(e, "layer", "0")


def hidden(e):
    """單獨藏起來的：動態圖塊沒用到的樣子（門開右邊的、馬桶朝北的都在裡面）、用 HIDEOBJECTS 藏的。看不到也印不出來。"""
    return bool(prop(e, "invisible", 0))


def annotative(e):
    """「可註解」的字和標註：同一個物件存了好幾種大小，CAD 照視埠的比例自己換。這裡只讀得到其中一種。"""
    try:
        return e.has_extension_dict and "AcDbContextDataManager" in e.get_extension_dict().dictionary
    except Exception:
        return False


def unknown(e):
    return isinstance(e, DXFTagStorage) or e.dxftype() == "ACAD_PROXY_ENTITY"


def pieces(ents, own=None):
    """展開圖塊、尺寸和引線，給 (圖層, 屬於哪個物件, 零件)。圖塊裡畫在 0 層的，跟著圖塊的圖層。"""
    for e in ents:
        if hidden(e):
            continue
        t = e.dxftype()
        lay = layer_of(e)
        lay = own[0] if own and lay == "0" else lay
        src = own[1] if own else e
        if t in ("INSERT", "DIMENSION", "MULTILEADER", "LEADER"):
            if t == "INSERT":
                yield from ((lay, src, a) for a in e.attribs if not a.is_invisible)
            try:
                yield from pieces(list(e.virtual_entities()), (lay, src))
            except Exception:
                pass
        elif t != "ATTDEF":
            yield lay, src, e


def wide(l):
    return sum(
        1.4 if ord(c) > 255 else 0.95 if c.isupper() else 0.4 if c in " .,:;'|/()-ijlt" else 0.77 for c in l
    )  # 一行字的寬，單位是字高


def pitch(s, style=1, factor=1.0):
    """多行字兩行之間隔幾個字高。行距設「固定」（2）就是 1.667 倍；設「至少」（1，AutoCAD 的預設）遇到中文會撐開，在 OpenCAD Studio 印出來量到 1.842 倍。"""
    return (factor or 1) * (5 / 3 if style == 2 or not any(ord(c) > 0x2E7F for c in s) else 1.842)


def drawn_at(doc):
    """「可註解」的東西現在照哪個比例畫：模型裡的大小是紙上的幾倍（CANNOSCALE）。1:50、單位公尺的圖是 0.05。沒有設就是 1。"""
    try:
        name = doc.rootdict["AcDbVariableDictionary"]["CANNOSCALE"].dxf.value
        for k, v in doc.rootdict["ACAD_SCALELIST"].items():
            t = {c: x for tags in v.xtags.subclasses for c, x in tags}
            if name in (k, t.get(300)):
                return t[141] / t[140]
    except (KeyError, AttributeError, ZeroDivisionError, const.DXFError):
        pass
    return 1


def substitute(doc, font):
    """換成這台電腦有的字型，行距「至少」的中文照真 CAD 撐開，可註解的引線箭頭照現在的比例。轉圖和審圖頁都用這一個，看到的才會一樣。"""
    k = drawn_at(doc)
    for e in doc.query("LEADER"):
        if (o := e.override()).get("dimscale") == 0 and k != 1:  # 0 是「照註解比例」，ezdxf 當成 1 倍，箭頭會大幾十倍
            o["dimscale"] = k
            o.commit()
        P = [Vec3(p) for p in e.vertices[:2]]
        if len(P) == 2 and P[0].distance(P[1]) < 2 * o.get("dimasz", 2.5) * (o.get("dimscale", 1) or 1):
            e.dxf.has_arrowhead = 0  # 第一段比兩個箭頭短，AutoCAD 就不畫箭頭
    plain = lambda s: re.sub(r"\\[fF][^;]*;", "", s)
    for st in doc.styles:
        if not getattr(st, "is_shape_file", False):
            st.dxf.font = font or st.dxf.font
            st.dxf.discard("bigfont")
    wide = lambda s, k: min(4, pitch(s, 1, k) * 0.6)
    for m in doc.query("MTEXT"):
        if m.dxf.get("line_spacing_style", 1) == 1:
            m.dxf.line_spacing_factor = wide(m.text, m.dxf.get("line_spacing_factor", 1))
        m.text = plain(m.text)
    for m in (e.context.mtext for e in doc.query("MULTILEADER") if e.context.mtext):
        if m.line_spacing_style == 1:
            m.line_spacing_factor = wide(m.default_content, m.line_spacing_factor)
        m.default_content = plain(m.default_content)


def times(e):
    """量到的長度乘幾倍才是印的數字（DIMLFAC）。負的只管畫在圖紙上的標註，畫在模型裡的當作沒有乘。"""
    try:
        k = e.override().get("dimlfac", 1) or 1
    except const.DXFTableEntryError:  # 標註樣式不在檔裡（別的程式寫的），就是沒有乘
        k = 1
    return k if k > 0 else -k if e.dxf.get("paperspace", 0) else 1


def measured(e):
    """標註量到的數字；角度、算不出來的是 None。"""
    try:
        v = e.get_measurement()
        return round(v * times(e), 4) if isinstance(v, (int, float)) else None
    except Exception:
        return None


def printed(e):
    """自己量長度的標註：(印的字, 裡面的數字, 量到的, 量到的可以差多少)。手打的、角度、上下限、呎吋的是 None。"""
    o = e.override().get
    if e.dimtype not in (0, 1, 3, 4) or e.dxf.get("text", "") not in ("", "<>") or o("dimlunit", 2) not in (2, 6):
        return None
    if o("dimlim", 0) or not (L := [x for x in e.get_geometry_block() or () if x.dxftype() in ("TEXT", "MTEXT")]):
        return None
    if (v := measured(e)) is None:
        return None
    s = " ".join(x.plain_text() for x in L)
    N = [abs(float(n.replace(",", "."))) for n in re.findall(r"\d+(?:[.,]\d+)?|(?<!\d)[.,]\d+", s)]
    tol = max(0.5 * 10 ** -o("dimdec", 2), (o("dimrnd", 0) or 0) / 2) * 1.02 + 1e-4
    return (flat_line(s), N, v, tol) if N else None


def stale(e):
    """標註印出來的數字跟量到的對不上：回傳 (印的字, 量到的)，沒問題是 None。
    CAD 打開時照存好的畫面印，不會重算，所以別的程式畫錯、或點被改過沒更新，印出來就是錯的。"""
    q = printed(e)
    return None if not q or any(abs(n - abs(q[2])) <= q[3] for n in q[1]) else (q[0], q[2])


def coarse(e):
    """小數位數不夠，四捨五入掉太多：0.3 印成 0、0.7 印成 1。差兩成以上才算。回傳 (印的字, 量到的, 標註樣式)，沒問題是 None。"""
    q = printed(e)
    if not q or stale(e) or not (v := abs(q[2])) or min(abs(n - v) for n in q[1]) <= 0.2 * v:
        return None
    return q[0], q[2], e.dxf.get("dimstyle", "")


SCALE = re.compile(r"(N\s?\.?\s?T\s?\.?\s?S\b|[不未]按比例|無比例)|1\s*[:：/]\s*\d{1,4}(?!\d)", re.I)


def unscaled(notes, p):
    """這一點所在的小圖是不是寫了「N.T.S.」（不按比例）。notes 是 [(字, x, y)]；圖名和比例多半寫在圖的下面，所以往下找最近的。"""
    L = [
        (abs(x - p[0]) + (p[1] - y if y <= p[1] else 10 * (y - p[1])), not m[1])
        for t, x, y in notes
        if (m := SCALE.search(t))
    ]
    return bool(L) and not min(L)[1]


MM = {1: 25.4, 2: 304.8, 4: 1, 5: 10, 6: 1000}  # 圖的一個單位是幾公釐
UNIT = re.compile(r"[\u2e80-\uffff]|[^\s\u2e80-\uffff]+\s*|\s+")  # 可以折行的最小單位：中文一個字，英文一個詞


def pieces_of(e):
    """多行字拆成一段一段，每段是 [字, 字高, 寬度倍數] 的串；還有這一段靠左、置中還是靠右（沒寫是 None）。"""
    if not re.search(r"\\[HWp]", e.text):
        return [([(l, e.dxf.char_height, 1)], None) for l in e.plain_text(split=True)] or [([], None)]
    ctx = MTextContext()
    ctx.cap_height = e.dxf.char_height
    out = [([], None)]
    for t in MTextParser(e.text, ctx):
        c = t.ctx
        side = {"LEFT": 0, "CENTER": 1, "RIGHT": 2}.get(c.paragraph.align.name)
        if t.type in (TokenType.NEW_PARAGRAPH, TokenType.NEW_COLUMN):
            if not out[-1][0]:
                out[-1][0].append(("", c.cap_height, 1))  # 空行也佔高度
            out.append(([], side))
            continue
        q = (
            t.data
            if t.type == TokenType.WORD
            else "".join(map(str, t.data))
            if t.type == TokenType.STACK
            else " "
            if t.type in (TokenType.SPACE, TokenType.NBSP, TokenType.TABULATOR)
            else ""
        )
        out[-1] = (out[-1][0] + [(q, c.cap_height, c.width_factor)], side if out[-1][1] is None else out[-1][1])
    return out


def laid(e):
    """多行字印出來是哪幾行：[(字, 字高, 寬, 中間離插入點多遠 u, v, 第幾段)]，還沒轉角度。
    照欄寬折行（英文在空格折，中文每個字都能折），換過大小的照各自的大小。字寬是估的，差一點點不算折行。"""
    cw = e.dxf.get("width", 0)
    a = e.dxf.get("attachment_point", 1) - 1
    gap = lambda s: pitch(s, e.dxf.get("line_spacing_style", 1), e.dxf.get("line_spacing_factor", 1))
    L = []  # [字, 字高, 寬, 靠哪邊, 第幾段]
    for n, (run, side) in enumerate(pieces_of(e)):
        side = a % 3 if side is None else side
        q = ["", 0, 0, side, n]
        for t, h, f in run:
            for u in UNIT.findall(t) or [t]:
                w = wide(u) * h * f
                if cw and q[2] and q[2] + wide(u.rstrip()) * h * f > cw * (1.001 if u[:1] > "\u2e7f" else 1.08):
                    L.append(q)
                    q = ["", 0, 0, side, n]
                    if not u.strip():
                        continue
                q[0] += u
                q[1] = max(q[1], h) if u.strip() or not q[1] else q[1]
                q[2] += w
        L.append(q)
    L = [[t.rstrip(), k or e.dxf.char_height, w - (len(t) - len(t.rstrip())) * 0.4 * k, d, n] for t, k, w, d, n in L]
    W = cw or max(q[2] for q in L)
    left = -W * (a % 3) / 2
    every = "".join(q[0] for q in L)
    y, out = -L[0][1], []
    for i, (t, k, w, d, n) in enumerate(L):
        y -= k * gap(every) if i else 0
        out.append([t, k, w, left + (w / 2, W / 2, W - w / 2)[d], y + k / 2, n])
    lift = (0, -y / 2, -y)[a // 3]
    for q in out:
        q[4] += lift
    return out


def words(e):
    """文字物件的內容、字高、有沒有遮罩、外框（中心 x、y、半寬、半高、角度）。字寬用估的：CAD 的字高是大寫字母的高度，所以中文寬約 1.4 倍、大寫 0.95、標點 0.4、其他 0.77。"""
    if e.dxftype() == "MTEXT":
        s = "\n".join(e.plain_text(split=True))
        h = e.dxf.char_height
        L = laid(e)
        T = [q for q in L if q[0].strip()] or L
        x0, x1 = min(q[3] - q[2] / 2 for q in T), max(q[3] + q[2] / 2 for q in T)
        y0, y1 = L[-1][4] - L[-1][1] / 2, L[0][4] + L[0][1] / 2
        w, H, x, y = x1 - x0, y1 - y0, (x0 + x1) / 2, (y0 + y1) / 2
        r = math.radians(e.get_rotation())
        p = e.dxf.insert
    else:
        s = said(e)
        h = H = e.dxf.height
        w = wide(s) * h * e.dxf.get("width", 1)
        r = math.radians(e.dxf.get("rotation", 0))
        al, p, to = e.get_placement()
        v = al.name
        if v in ("FIT", "ALIGNED") and to is not None and (gap := math.hypot(to.x - p.x, to.y - p.y)):
            w, r = gap, math.atan2(to.y - p.y, to.x - p.x)  # 「調整」對齊：CAD 會把字拉寬或壓窄，剛好放進兩點之間
        x = -w / 2 if "RIGHT" in v else 0 if "CENTER" in v or v == "MIDDLE" else w / 2
        y = -h / 2 if v.startswith("TOP") else 0 if v.startswith("MIDDLE") else h / 2
    c, d = math.cos(r), math.sin(r)
    return (
        s.strip(),
        h,
        e.dxftype() == "MTEXT" and bool(e.dxf.get("bg_fill", 0) & 3),
        (p.x + x * c - y * d, p.y + x * d + y * c, w / 2, H / 2, r),
    )


def tall(b, s, h):
    """中文字比字高還高：上面多 0.2、下面多 0.14 個字高。算有沒有疊到時要用這個框。"""
    if not any(ord(c) > 0x2E7F for c in s):
        return b
    x, y, w, k, r = b
    return x - 0.03 * h * math.sin(r), y + 0.03 * h * math.cos(r), w, k + 0.17 * h, r


def rows(e, b):
    """一行一行的外框，寫法跟整段的外框 b 一樣。多行文字每行長短不同，整段的外框會把沒字的地方也算進去。"""
    L = [q for q in laid(e) if q[0].strip()] if e.dxftype() == "MTEXT" else []
    if len(L) < 2:
        s, h, *_ = words(e)
        return [tall(b, s, h)]
    p, r = e.dxf.insert, b[4]
    c, d = math.cos(r), math.sin(r)
    return [tall((p.x + u * c - v * d, p.y + u * d + v * c, w / 2, k / 2, r), t, k) for t, k, w, u, v, _ in L]


def around(b):
    """轉過的外框，正著框起來的範圍。"""
    x, y, w, h, r = b
    c, s = abs(math.cos(r)), abs(math.sin(r))
    u, v = w * c + h * s, w * s + h * c
    return x - u, y - v, x + u, y + v


def segments(e, tol):
    t = e.dxftype()
    if t == "LINE":
        return [(e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y)]
    if t not in ("LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE"):
        return []
    try:
        v = list(make_path(e).flattening(tol))
        return [(a.x, a.y, b.x, b.y) for a, b in zip(v, v[1:])]
    except Exception:
        return []


class Near:
    """這個範圍碰得到哪幾條線段。線多的時候先把位置排好，不用每個字都把全部的線掃一遍。"""

    def __init__(s, S):
        s.S = S
        s.lo, s.hi = np.minimum(S[:, :2], S[:, 2:]), np.maximum(S[:, :2], S[:, 2:])
        s.tree = shapely.STRtree(shapely.box(*s.lo.T, *s.hi.T)) if len(S) > 3000 else None

    def __call__(s, b):
        i = np.arange(len(s.S)) if s.tree is None else np.sort(s.tree.query(shapely.box(*b)))
        return i[(s.lo[i] < (b[2], b[3])).all(1) & (s.hi[i] > (b[0], b[1])).all(1)]


def through(N, b, h):
    """N（Near）裡哪幾條線段穿過這個字，只碰到一角的不算。"""
    near, far, k = inside(N, b, h)
    return near[far > 0.25 * k]


def inside(N, b, h):
    """N（Near）裡碰到這個字的線段，各有多長在字裡面：(第幾條, 多長, 框的半高)。框先往內縮一點，貼著字邊的底線不算。"""
    near = N(around(b))
    S = N.S[near]
    cx, cy, w, k, r = b
    w, k = w - 0.22 * h, k - 0.22 * h
    c, s = math.cos(r), math.sin(r)
    if w <= 0 or not len(S):
        return near[:0], np.zeros(0), k
    X, Y = S[:, [0, 2]] - cx, S[:, [1, 3]] - cy
    t0, t1 = np.zeros(len(S)), np.ones(len(S))
    for A, m in ((X * c + Y * s, w), (Y * c - X * s, k)):
        a, d = A[:, 0], A[:, 1] - A[:, 0]
        d = np.where(np.abs(d) < 1e-12, 1e-12, d)
        lo, hi = (-m - a) / d, (m - a) / d
        t0, t1 = np.maximum(t0, np.minimum(lo, hi)), np.minimum(t1, np.maximum(lo, hi))
    return near, np.maximum(t1 - t0, 0) * np.hypot(S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]), k


def on_line(S, g, tol):
    """線段 g 有多少比例疊在 S 的線上：方向差不多，又離不到 tol。引線疊在牆線或管線上，箭頭就看不見。"""
    a, b = np.array(g[:2], float), np.array(g[2:], float)
    n = np.hypot(*(b - a))
    lo, hi = np.minimum(a, b) - tol, np.maximum(a, b) + tol
    if n < 1e-9 or not len(S):
        return 0.0
    S = S[
        (S[:, [0, 2]].min(1) < hi[0])
        & (S[:, [0, 2]].max(1) > lo[0])
        & (S[:, [1, 3]].min(1) < hi[1])
        & (S[:, [1, 3]].max(1) > lo[1])
    ]
    d = S[:, 2:] - S[:, :2]
    m = np.hypot(d[:, 0], d[:, 1])
    q = (m > 1e-9) & (np.abs(d[:, 0] * (b - a)[1] - d[:, 1] * (b - a)[0]) < 0.12 * m * n)
    S, d, m = S[q], d[q], m[q]
    if not len(S):
        return 0.0
    w = (a + (b - a) * np.linspace(0.1, 0.9, 9)[:, None])[:, None] - S[None, :, :2]
    t = np.clip((w * d).sum(2) / m**2, 0, 1)[..., None]
    return float((np.hypot(*np.moveaxis(w - t * d, 2, 0)) < tol).any(1).mean())


def facing(v):
    """視埠轉過角度時（把斜的基地轉正），模型的點在視埠裡的位置。回傳（換算, 弧度, 視埠範圍）；範圍是換算以後的。"""
    r = math.radians(v.dxf.get("view_twist_angle", 0))
    c, s = math.cos(r), math.sin(r)
    t = v.dxf.get("view_target_point", (0, 0, 0))
    q = v.dxf.view_center_point
    h = v.dxf.view_height / 2
    w = h * v.dxf.width / v.dxf.height
    return (
        lambda x, y: ((x - t[0]) * c - (y - t[1]) * s, (x - t[0]) * s + (y - t[1]) * c),
        r,
        (q[0] - w, q[1] - h, q[0] + w, q[1] + h),
    )


def seen_by(v, x, y):
    f, _, w = facing(v)
    x, y = f(x, y)
    return w[0] <= x <= w[2] and w[1] <= y <= w[3]


def vports(lay):
    """（視埠, 比例, 看到模型的範圍）。轉過角度的視埠，範圍是正著框起來的，會大一點；要準就用 seen_by。"""
    for v in lay.query("VIEWPORT"):
        if v.dxf.id == 1 or not v.dxf.view_height:
            continue
        _, r, w = facing(v)
        t = v.dxf.get("view_target_point", (0, 0, 0))
        c, s = math.cos(r), math.sin(r)
        X, Y = zip(*((x * c + y * s + t[0], y * c - x * s + t[1]) for x in w[::2] for y in w[1::2]))
        yield v, v.dxf.height / v.dxf.view_height, (min(X), min(Y), max(X), max(Y))


def turned(m, v):
    """把模型的字和線換成視埠看到的方向，後面就能當作沒轉過來比。"""
    f, r, w = facing(v)
    T, G = m
    g = lambda b: (*f(*b[:2]), *b[2:4], b[4] + r)
    return (
        w,
        [(*t[:5], g(t[5]), t[6], [g(b) for b in t[7]]) for t in T],
        [(l, o, (*f(*g[:2]), *f(*g[2:]))) for l, o, g in G],
    )


class Ready:
    """一個視埠要看的字和線，先算好各在哪裡。凍結的圖層一樣的視埠共用一份，大圖才不會每個視埠都重算整張。"""

    def __init__(s, T, G):
        s.T, s.G = T, [g for g in G if g[0] != "G-REVC"]  # 修訂雲形本來就會跨過別的東西，不算
        s.A = np.array([g for *_, g in s.G], float).reshape(-1, 4)
        s.B = np.array([around(t[5]) for t in T], float).reshape(-1, 4)
        ids, s.sign = {}, {}
        s.k = np.array([ids.setdefault(id(g[1]), len(ids)) for g in s.G], int)
        s.own = [None] * len(ids)
        for i, g in enumerate(s.G):
            s.own[s.k[i]] = g[1]
            if g[1].dxftype() == "INSERT" and g[1].attribs:
                s.sign.setdefault(id(g[1]), []).append(i)  # 剖面記號、標高這類有字的符號

    def within(s, w):
        """只留這個視埠碰得到的：字、線、線的查詢。w 是 None 就全部。"""
        t, i = range(len(s.T)), range(len(s.G))
        if w:
            t = np.flatnonzero((s.B[:, :2] < w[2:]).all(1) & (s.B[:, 2:] > w[:2]).all(1))
            i = np.flatnonzero(
                (np.minimum(s.A[:, :2], s.A[:, 2:]) < w[2:]).all(1)
                & (np.maximum(s.A[:, :2], s.A[:, 2:]) > w[:2]).all(1)
            )
        return [s.T[j] for j in t], [s.G[j] for j in i], Near(s.A[list(i)])


def near_miss(name, P, w, e, drawn, miss):
    """整個物件都在視埠外，但離邊不到 e，左右（或上下）又對得上的，多半是視埠開太小。剛好壓在視埠邊上的線也算，印不印得出來看運氣。看得到的記進 drawn。"""
    k, own, A = P.k, P.own, P.A
    B = np.full((4, len(own)), np.inf)
    [
        np.minimum.at(B[j], k, q)
        for j, q in enumerate((A[:, [0, 2]].min(1), -A[:, [0, 2]].max(1), A[:, [1, 3]].min(1), -A[:, [1, 3]].max(1)))
    ]
    x0, x1, y0, y1 = B[0], -B[1], B[2], -B[3]
    z = e * 0.02
    seen = (x0 <= w[2] - z) & (x1 >= w[0] + z) & (y0 <= w[3] - z) & (y1 >= w[1] + z)
    drawn.update(id(own[i]) for i in np.flatnonzero(seen))
    inx, iny = (x0 >= w[0]) & (x1 <= w[2]), (y0 >= w[1]) & (y1 <= w[3])
    for i in np.flatnonzero(
        ~seen & (x0 <= w[2] + e) & (x1 >= w[0] - e) & (y0 <= w[3] + e) & (y1 >= w[1] - e) & (inx | iny)
    ):
        o = own[i]
        from read import ZH

        kind = ZH.get(o.dxftype(), o.dxftype())
        what = f"「{o.dxf.name}」" if o.dxftype() == "INSERT" and not o.dxf.name.startswith("*") else ""
        miss.setdefault(id(o), (name, f"{kind}{what}（圖層 {layer_of(o)}，#{o.dxf.handle}）"))


def hit(p, q, h):
    """兩行字有沒有疊到：蓋掉半個字，或疊到的地方超過小的那行 12%。h 是小的字高。"""
    x, y = min(p[2], q[2]) - max(p[0], q[0]), min(p[3], q[3]) - max(p[1], q[1])
    return (
        x > 0.3
        and y > 0.3
        and (
            x > 0.5 * h
            and y > 0.2 * h
            or x * y > 0.12 * min((p[2] - p[0]) * (p[3] - p[1]), (q[2] - q[0]) * (q[3] - q[1]))
        )
    )


def overlaps(items):
    """兩個字疊在一起的配對；同一行的兩個數字黏在一起（讀起來像一個數字）也算。先照左邊排好，只跟左右靠近的比，字多的圖才不會等很久。
    同一個字在同一個位置畫了好幾份的，多的那幾份各報一次就好，不再跟別的字配對。"""
    out, live, once = [], [], {}
    flat = lambda q, h: q[3] - q[1] < 1.6 * h and q[2] - q[0] > 1.3 * (q[3] - q[1])
    for i in sorted(range(len(items)), key=lambda i: items[i][2][0]):
        t, h, q = items[i][:3]
        if (j := once.setdefault((t, *(round(v / max(h, 1e-9), 1) for v in q)), i)) != i:
            out.append((min(i, j), max(i, j)))
            continue
        a = items[i][2]
        live = [j for j in live if items[j][2][2] - a[0] > -0.45 * items[j][1]]
        for j in live:
            b = items[j][2]
            ox, oy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
            if (
                any(hit(p, q, min(items[i][1], items[j][1])) for p in items[i][3] for q in items[j][3])
                or items[j][0][-1:].isdigit()
                and items[i][0][:1].isdigit()
                and ox > -0.45 * items[i][1]
                and oy > 0.6 * items[i][1]
                and flat(a, items[i][1])
                and flat(b, items[j][1])
            ):
                out.append((min(i, j), max(i, j)))
        live.append(i)
    return sorted(out)


def current(doc):
    """檔頭的目前樣式。接手的人直接打字、標尺寸就是用這些，指錯了，新加的東西會跟原圖不一樣，中文會變問號。
    檔頭沒寫的，CAD 開起來是圖層 0、樣式 Standard；名稱不分大小寫。"""
    used = lambda q, k: Counter(e.dxf.get(k, "Standard") for l in doc.layouts for e in l.query(q))
    out = []
    for name, var, table, u in (
        ("標註樣式", "$DIMSTYLE", doc.dimstyles, used("DIMENSION", "dimstyle")),
        ("字型", "$TEXTSTYLE", doc.styles, used("TEXT MTEXT", "style")),
        ("圖層", "$CLAYER", doc.layers, None),
    ):
        v = doc.header.get(var) or ("0" if name == "圖層" else "Standard")
        if v not in table:
            out.append(f"現在選的{name}「{v}」不存在")
        elif u and v.lower() not in {k.lower() for k in u}:
            out.append(f"現在選的{name}是「{v}」，圖上用的是「{u.most_common(1)[0][0]}」")
    return out


def plot(doc, P=()):
    """出圖設定。紙張名稱要用 AutoCAD 內建的，也要選好出圖型式：黑白 monochrome.ctb、彩色 acad.ctb。圖框在模型空間的（P），看模型空間的設定。"""
    out = []
    for l in doc.layouts:
        if l.name in P or l.name == "Model" and not (P and len(P) == len(doc.layouts) - 1):
            continue
        if l.dxf.get("paper_size", "").startswith("ezdxf"):
            out.append(f"{l.name}：紙張名稱「{l.dxf.paper_size}」不是 AutoCAD 內建的")
        if not l.dxf.get("current_style_sheet"):
            out.append(f"{l.name}：沒有指定出圖型式（.ctb）")
    return out


def over_base(path):
    """我們的字壓到底圖（外部參照）的字，印出來兩個都看不清楚：[(圖, 我們的字, 底圖的字, 我們的物件編號)]。"""
    import read as rd
    from shapely import STRtree, area, intersection, polygons

    R = rd.Reader(path)
    L = R.rows("text is not null and t = 4 and space = 'Model' and vis")
    out = {}  # 有遮罩的字看得清楚，不算
    for n, v in R.views:
        fz = {l.lower() for l in v["frozen"]}
        b = v["box"]
        two = {True: [], False: []}
        for q in L:
            own = "|" not in q["layer"]
            if q["layer"].lower() in fz or own and "遮罩" in (q["extra"] or ""):
                continue
            P = np.c_[R.to_paper(v, *R.seg(q)[-4:, :2].T)]
            if P[:, 0].max() > b[0] and P[:, 0].min() < b[2] and P[:, 1].max() > b[1] and P[:, 1].min() < b[3]:
                two[not own].append((P, q["text"], q["handle"]))
        if not (two[True] and two[False]):
            continue
        A, B = (polygons([p for p, *_ in two[k]]) for k in (False, True))
        i, j = STRtree(B).query(A, predicate="intersects")
        for x, y in zip(i, j):
            if area(intersection(A[x], B[y])) > 0.12 * min(area(A[x]), area(B[y])):
                out[n, two[False][x][1], two[True][y][1]] = two[False][x][2]
    return [(n, a.replace("\n", " ")[:24], c.replace("\n", " ")[:24], h) for (n, a, c), h in out.items()]


def beside(F):
    """同一套的其他檔：圖名和圖上的每一行字。該附的圖可能在那邊。"""
    from index import Index

    I = [Index.open(f, log=None) for f in F]
    T = [t for i in I for (t,) in i.db.execute("select text from obj where kind in ('TEXT', 'MTEXT') and ref is null")]
    return [q["name"] for i in I for q in i.meta["sheets"]], [l for t in T for l in (t or "").splitlines() if l.strip()]


def sentences(w):
    """一段說明折成好幾行的，接回一句一句。新的一條（1.、①、(2)）另起一句。"""
    L = re.split(r"(?<=[。；？！])\s*|\n(?=\s*(?:[(（]?\d+[.)、）]|[①-⑳]))", w)
    return [t for q in L if (t := re.sub(r"\s*\n\s*", "", q).strip())]


def check(path, mates=()):
    doc = sized(path)
    msp = doc.modelspace()
    aud = doc.audit()
    P = pages.lay_out(doc, path)  # 圖框在模型空間的，一個圖框當一張
    r = {"file": Path(path).name, "dxf_version": doc.acad_release}
    ents = list(msp)
    types = Counter(e.dxftype() for e in ents)
    r["audit_errors"] = len(aud.errors)
    r["audit_fixes"] = len(aud.fixes)
    r["insunits"] = doc.said
    r["entities"] = dict(types.most_common())
    on = Counter(map(layer_of, ents))
    r["on_layer_0"] = on["0"]
    r["layers_used"] = dict(on.most_common())
    r["undefined_layers"] = sorted(n for n in on if n not in doc.layers)
    r["not_bylayer_color"] = sum(prop(e, "color", 256) not in (256, 0) or e.dxf.hasattr("true_color") for e in ents)
    r["unknown_entities"] = dict(
        Counter(
            e.dxftype()
            for p in [*doc.layouts, *(b for b in doc.blocks if not b.is_any_layout)]
            for e in p
            if unknown(e)
        ).most_common()
    )  # 這些物件這支程式看不到內容，要在原本的軟體裡看
    on_sheet = [
        (l, e) for l in doc.layouts for e in l.query("DIMENSION") if not (layer_of(e).startswith("*") or hidden(e))
    ]  # 圖層是 * 開頭的是動態圖塊的約束，不是人標的
    dims = [e for _, e in on_sheet]
    r["dims"] = len(dims)
    typed = [
        (l, e) for l, e in on_sheet if "<>" not in (t := e.dxf.get("text", "")) and any(c.isdigit() for c in t)
    ]  # 標準斷面用 H、B 這種代號的不算
    notes = {
        l.name: [(said(e), *around(words(e)[3])[:2]) for e in l.query("TEXT MTEXT")] for l in {l for l, _ in typed}
    }
    typed = [e for l, e in typed if not unscaled(notes[l.name], e.dxf.defpoint)]  # 不按比例的小圖，數字本來就要手打
    r["dims_typed_over"] = len(typed)
    r["dims_typed_over_examples"] = [(plain_mtext(e.dxf.text), measured(e), e.dxf.handle) for e in typed]
    r["dims_stale_examples"] = [(*x, e.dxf.handle) for e in dims if (x := stale(e))]
    r["dims_stale"] = len(r["dims_stale_examples"])
    r["dims_coarse_examples"] = [(*x, e.dxf.handle) for e in dims if (x := coarse(e))]
    r["dims_coarse"] = len(r["dims_coarse_examples"])
    r["dims_unassociated_note"] = "ezdxf 產生的標註量得到數字，但沒有綁在物件上；拉動牆線時標註不會自己跟著動"
    ins = [e for l in doc.layouts for e in l.query("INSERT")]
    import xrefs

    r["xrefs"] = [
        (
            f"{b.name}：{xrefs.path_of(b)}"
            if xrefs.find(path, b)
            else xrefs.missing(path, b.name, xrefs.path_of(b)).removeprefix("外部參照 ")
        )
        + ("" if xrefs.path_of(b).lower().endswith(".dwg") else "，**不是 DWG，AutoCAD 看不到**")
        for b in xrefs.blocks(doc)
    ]
    D = domain.of(path, doc)
    r["domain"] = D.ids
    words_ = [said(e) for l in doc.layouts for _, _, e in pieces(l) if e.dxftype() in ("TEXT", "MTEXT")]
    lines = [t for w in words_ for t in w.splitlines() if t.strip()]
    whole = [t for w in words_ if "\n" in w for t in sentences(w)]
    names, more = beside(mates)
    names, lines = [*doc.layout_names(), *names], lines + more
    titles = [t for t in lines if domain.title(t) and re.search("圖|剖面|斷面|曲線", trad(t))]
    due = Counter(dict((p["id"], p["name"]) for p, _ in D.packs)[x["pack"]] for x in D.due)
    r["sheets_due"] = "、".join(f"「{n}」列的 {k} 種" for n, k in due.items()) if D.picked else ""
    r["sheets_why"] = (
        ""
        if r["sheets_due"]
        else f"選的領域包（{'、'.join(p['name'] for p, _ in D.packs)}）沒有列該附哪些圖"
        if D.picked
        else "看不出這是哪一類案子，也沒有人選過，不知道該附哪幾張（加 --domain 包的名稱，或寫進 case.toml 的 domains）"
    )  # 沒有清單可以對，就是沒查，不能說都有
    r["sheets_missing"] = D.lacking([*names, *titles], [*whole, *lines]) if r["sheets_due"] else None
    r["sheets_excused"] = D.excused([*names, *titles], [*whole, *lines]) if D.picked else []
    r["blocks"] = dict(Counter(e.dxf.name for e in ins).most_common())
    r["attribs"] = sum(len(e.attribs) for e in ins)
    pl = [e for e in ents if e.dxftype() == "LWPOLYLINE" and e.dxf.layer in ("A-WALL", "A-COLS", "C-STRC")]
    r["outline_closed"] = f"{sum(e.closed for e in pl)}/{len(pl)}"
    r["fonts"] = {s.dxf.name: s.dxf.font for s in doc.styles}
    r["current_styles"] = current(doc)
    r["plot_setup"] = plot(doc, P)
    r["in_model"] = len(P)
    r["layouts"] = []
    small = []
    over = []
    cut = []
    struck = []
    whole = set()
    down = {}
    part_of = {}
    full = set()
    drawn = set()
    miss = {}
    laid = {}
    behind, under = {}, {}  # 有遮罩的字後面：別人的引線、被蓋掉的線
    TEXT = ("TEXT", "MTEXT", "ATTRIB")
    model, ready, aimed = None, {}, 0  # aimed：有幾個視埠真的照到東西
    dark = {l.dxf.name for l in doc.layers if l.is_off() or l.is_frozen()}
    order = {}  # 誰先畫。遮罩只蓋得住比它先畫的線
    flex = {e.dxf.handle for l in doc.layouts for e in l if annotative(e)}
    r["annotative"] = len(flex)

    def sort_out(ents, tol):  # 分成字和線
        ents = list(ents)
        order.update((id(e), i) for i, e in enumerate(ents))
        ps = [p for p in pieces(ents) if p[0] not in dark]
        return [
            (
                l,
                o,
                *(q := words(e)),
                (q[0][:24], *(round(x, 3) for x in around(q[3])[:2]), o.dxf.handle or ""),
                rows(e, q[3]),
            )
            for l, o, e in ps
            if e.dxftype() in TEXT and o.dxf.handle not in flex
        ], [(l, o, g) for l, o, e in ps for g in segments(e, tol)]

    for name in doc.layout_names_in_taborder():
        if name == "Model":
            continue
        lay = doc.paperspace(name)
        vs = list(vports(lay))
        items = []
        T, G = sort_out((e for e in lay.entities_in_redraw_order() if e.dxftype() != "VIEWPORT"), 0.1)
        views = [(None, 1, None, Ready(T, G))]
        for v, s, w in vs:
            if model is None:
                model = sort_out(msp.entities_in_redraw_order(), 0.1 / max(s, 1e-9))  # 只展開一次，每個視埠都用同一份
                used = {x[0] for m in model for x in m}
            fz = used & set(v.frozen_layers or ())
            m = lambda: [[x for x in m if x[0] not in fz] for m in model]
            if v.dxf.get("view_twist_angle", 0):
                w, *q = turned(m(), v)
                views.append((v, s, w, Ready(*q)))
            else:
                if (key := tuple(sorted(fz))) not in ready:
                    ready[key] = Ready(*m())
                views.append((v, s, w, ready[key]))
        for v, s, w, one in views:
            own, A = dict(one.sign) if w else {}, one.A
            if w and len(A) and name not in P:
                near_miss(name, one, w, 2.5 / s, drawn, miss)
            T, G, N = one.within(w)
            aimed += bool(w and (T or G))
            for l, o, g in G:  # 引線的斜線（短的是箭頭和轉折）
                if (
                    o.dxftype() in ("MULTILEADER", "LEADER")
                    and math.dist(g[:2], g[2:]) * s > 3
                    and (not w or w[0] < g[0] < w[2] and w[1] < g[1] < w[3])
                    and on_line(
                        N.S[
                            [
                                i
                                for i in N(
                                    (
                                        *(min(g[k], g[k + 2]) - 0.4 / s for k in (0, 1)),
                                        *(max(g[k], g[k + 2]) + 0.4 / s for k in (0, 1)),
                                    )
                                )
                                if G[i][1] is not o
                            ]
                        ],
                        g,
                        0.4 / s,
                    )
                    > 0.5
                ):
                    laid[id(o)] = (
                        name,
                        (
                            plain_mtext(o.context.mtext.default_content).strip()
                            if o.dxftype() == "MULTILEADER" and o.context.mtext
                            else l
                        )[:24],
                        o.dxf.handle,
                    )
            for l, o, t, h, mask, b, key, R in T:  # key 是字在模型裡的位置，不管視埠怎麼轉都一樣
                if not t:
                    continue
                q = around(b)
                R = [around(u) for u in R]
                if w:
                    part = (
                        max(0, min(q[2], w[2]) - max(q[0], w[0]))
                        * max(0, min(q[3], w[3]) - max(q[1], w[1]))
                        / max((q[2] - q[0]) * (q[3] - q[1]), 1e-9)
                    )
                    if 0.1 < part < 0.95 and name not in P:
                        cut.append((name, key))  # 只有一部分在視埠裡，印出來會被切掉
                    if part < 0.95:
                        continue
                    whole.add(key)
                    c = v.dxf.center
                    f = lambda x, y: (c.x + (x - (w[0] + w[2]) / 2) * s, c.y + (y - (w[1] + w[3]) / 2) * s)
                    q, *R = ((*f(u[0], u[1]), *f(u[2], u[3])) for u in (q, *R))
                    if S := own.pop(id(o), None):  # 剖面記號、標高這類有字的符號，外框也要整個在視埠裡
                        a = A[S]
                        e = 0.3 / s
                        ok = (
                            a[:, [0, 2]].min() > w[0] - e
                            and a[:, [0, 2]].max() < w[2] + e
                            and a[:, [1, 3]].min() > w[1] - e
                            and a[:, [1, 3]].max() < w[3] + e
                        )
                        full.add(id(o)) if ok or name in P else part_of.setdefault(
                            id(o), (name, f"符號「{t[:12]}」", o.dxf.handle)
                        )
                if l != "G-REVC":
                    items.append(
                        (t, h * s, q, R, key[3])
                    )  # 版次三角常放在一段說明右邊的空白，整段的外框蓋得到，其實沒壓到
                if 110 < math.degrees(b[4]) % 360 < 271 and t.strip() != "N":
                    down[key] = (name, t[:24], key[3])  # 指北針的 N 跟著針轉
                if n := sorted(
                    {
                        g[0]
                        for g in (G[i] for i in through(N, b, h))
                        if (order[id(g[1])] > order[id(o)] if mask else g[1] is not o or o.dxftype() == "DIMENSION")
                    }
                ):
                    struck.append((name, t[:24], "、".join(n[:3]), key[3]))
                if mask:
                    hid = Counter()
                    for i, far in zip(*inside(N, b, h)[:2]):
                        l2, u, _ = G[i]
                        if u is not o and order[id(u)] < order[id(o)]:
                            hid[u if u.dxftype() in ("MULTILEADER", "LEADER") else l2] += far * s
                    for u, mm in hid.items():
                        if isinstance(u, str):
                            if mm >= 5 and len(R) > 1:  # 一行字寫在線中間（等高線、地界上的尺寸），本來就是那樣畫
                                under.setdefault((key, u), (name, t[:24], u, mm, key[3]))
                        elif mm >= 2:
                            m = u.context.mtext if u.dxftype() == "MULTILEADER" else None
                            behind.setdefault(
                                (u.dxf.handle, key),
                                (name, plain_mtext(m.default_content)[:24] if m else "", t[:24], u.dxf.handle, key[3]),
                            )
        if name not in P or P[name]["sure"]:  # 比例是猜的，就不說字太小
            small += [
                (name, t[:24], round(h, 2), k)
                for t, h, _, _, k in items
                if h < 1.95
                and not re.search(r"\b(?:TEL|FAX|MAIL|HTTP)|電話|傳真|@|www", t, re.I)  # 圖框上公司的電話不算
            ]
        over += [(name, items[i][0][:24], items[j][0][:24], items[i][4], items[j][4]) for i, j in overlaps(items)]
        r["layouts"].append(
            {
                "name": name,
                "paper": [round(lay.dxf.paper_width), round(lay.dxf.paper_height)],
                "viewport_scales": [f"1:{MM.get(doc.header['$INSUNITS'], 1) / s:.4g}" for _, s, _ in vs],
                "locked": [bool(v.dxf.flags & 16384) for v, _, _ in vs],
                "texts": len(items),
            }
        )
    r["text_below_2mm"] = len(small)
    r["text_below_2mm_examples"] = small
    r["text_overlaps"] = len(over)
    r["text_overlap_examples"] = over
    seen = whole | {t for _, t in cut}
    lost = [(t[2][:24], t[6][3]) for t in model[0] if t[2] and t[6] not in seen] if model and not P else []
    import about, read as reading

    r["blank"] = pages.idle(path)  # 圖全部畫在模型空間，圖紙上是空的
    r["model_unread"] = False
    if model and not P and not aimed and (model[0] or model[1]) and all(l.name == "Model" for l, _ in on_sheet):
        r["blank"], r["model_unread"] = [x["name"] for x in r["layouts"]], True  # 沒有標註，不敢說那張圖紙沒有人用
        lost = []  # 講一次就好，不要每個字講一次
    R = reading.Reader(path, quiet=True)
    r["jobs"] = about.two_jobs(R)
    r["text_lacking_examples"] = lacking(R, doc)
    r["text_lacking"] = len(r["text_lacking_examples"])
    is_ = R.layers() if under else {}
    under = [(n, t, mm, k) for n, t, l, mm, k in under.values() if "地界" in ((is_.get(l) or {}).get("is") or "")]
    r["lines_behind"], r["lines_behind_examples"] = len(behind), list(behind.values())  # 看起來像從那個字拉出來的
    r["lines_masked"], r["lines_masked_examples"] = len(under), under
    r["text_hidden"] = len(lost)
    r["text_hidden_examples"] = lost  # 寫在模型裡，但哪一張圖都印不出來的字：多半是落在視埠外面，或圖層被凍結
    gone = [v for i, v in miss.items() if i not in drawn]
    r["lines_cut"] = len(gone)
    r["lines_cut_examples"] = (
        gone  # 整條線剛好落在視埠邊外面一點點，像表格最下面那條線。離得遠的（等高線、別張圖的東西）不算
    )
    r["lines_leader_hidden"] = len(laid)
    r["lines_leader_hidden_examples"] = list(laid.values())  # 引線疊在別的線上，看不出指哪裡
    cut = [(n, t[0], t[3]) for n, t in dict.fromkeys(cut) if t not in whole] + [
        v for i, v in part_of.items() if i not in full
    ]
    r["text_cut"] = len(cut)
    r["text_cut_examples"] = cut  # 在別的視埠看得到完整的不算
    r["text_upside_down"] = len(down)
    r["text_upside_down_examples"] = list(down.values())  # 上下顛倒，或要從左邊看的字。直的字要從右邊看得順
    base = over_base(path) if xrefs.blocks(doc) else []
    r["text_over_base"] = len(base)
    r["text_over_base_examples"] = base  # 壓到底圖的字，像測量的高程點
    r["text_struck"] = len(struck)
    r["text_struck_examples"] = struck  # 被線穿過的字：（圖紙, 字, 線的圖層, 物件編號）。移開、改引線，或給文字加遮罩
    return r


def hd(*h):
    return "" if not any(h) else "（" + "、".join(dict.fromkeys(f"#{x}" for x in h if x)) + "）"


# 微軟正黑體（一般、粗體）、標楷體、細明體和新細明體都沒有左邊這幾個字，有右邊的。2026-12-31 看 Windows 11 的字型檔
LACK = {"≥": "≧", "≤": "≦", "⌀": "Ø", "∅": "Ø", "㎥": "m³", "−": "-", "≈": "≒"}
LACKS = re.compile(r"(?i)(?:msjh|msjhbd|kaiu|mingliu)\.tt[cf]")


def lacking(R, doc):
    """用的字型裡沒有這個字：[(整句, 哪個字, 物件編號)]。在 AutoCAD 打的，換過字型的字會帶著 \\f，那種不算。"""
    any_ = "[" + "".join(LACK) + "]"
    out = []
    for h, sub, t in R.I.db.execute(
        "select handle, sub, text from obj where vis = 1 and kind in ('TEXT', 'MTEXT', 'ATTRIB') and text is not null"
    ):
        if not (m := re.search(any_, t)):
            continue
        e = doc.entitydb.get(sub or h)
        if e is None or e.dxftype() not in ("TEXT", "MTEXT", "ATTRIB") or e.dxf.style not in doc.styles:
            continue
        if e.dxftype() == "MTEXT" and re.search(r"\\[fF]", e.text):
            continue
        if LACKS.fullmatch(Path(doc.styles.get(e.dxf.style).dxf.font.replace("\\", "/")).name):
            near = t[max(0, m.start() - 10) : m.end() + 10]  # 一大段說明只拿旁邊幾個字，才找得到是哪一句
            out.append((" ".join(near.split()), m[0], h))
    return list(dict.fromkeys(out))


sh = pages.short
ITEMS = {  # 一種毛病：(叫什麼, 一個還是一組, 每一個怎麼寫)
    "text_below_2mm": ("印出來小於 2 mm 的字", "個", lambda n, t, h, k: f"{sh(n)}「{t}」{h} mm{hd(k)}"),
    "text_overlaps": ("互相壓到的字", "組", lambda n, a, b, i, j: f"{sh(n)}「{a}」跟「{b}」{hd(i, j)}"),
    "text_struck": ("被線穿過的字", "個", lambda n, t, l, k: f"{sh(n)}「{t}」被圖層 {l} 的線穿過{hd(k)}"),
    "text_cut": ("被視埠的邊切掉一部分的字", "個", lambda n, t, k: f"{sh(n)}「{t}」{hd(k)}"),
    "text_hidden": ("哪一張都印不出來的字", "個", lambda t, k: f"「{t}」{hd(k)}"),
    "text_upside_down": ("上下顛倒的字", "個", lambda n, t, k: f"{sh(n)}「{t}」{hd(k)}"),
    "text_lacking": (
        "字型裡沒有、可能印成方框或問號的字",
        "個",
        lambda t, c, k: f"「{t}」{hd(k)}",
    ),
    "lines_cut": ("剛好落在視埠外、印不出來的東西", "個", lambda n, t: f"{sh(n)} {t}"),
    "lines_leader_hidden": ("疊在別的線上、看不出指哪裡的引線", "個", lambda n, t, k: f"{sh(n)}「{t}」{hd(k)}"),
    "lines_behind": (
        "從別的字後面穿過去的引線",
        "條",
        lambda n, a, b, i, j: f"{sh(n)}「{a}」的引線穿過「{b}」{hd(i, j)}",
    ),
    "lines_masked": (
        "被字的底色蓋掉一段的地界線",
        "處",
        lambda n, t, mm, k: f"{sh(n)}「{t}」蓋掉 {mm:.0f} mm{hd(k)}",
    ),
    "text_over_base": ("壓到底圖文字的字", "個", lambda n, a, b, k: f"{sh(n)}「{a}」壓到底圖「{b}」{hd(k)}"),
    "dims_stale": (
        "印的數字跟量到的不一樣的標註",
        "個",
        lambda t, v, k: f"印「{t}」，量出來是 {v:g}{hd(k)}",
    ),
    "dims_coarse": (
        "四捨五入掉太多、等於印錯的標註",
        "個",
        lambda t, v, s, k: f"印「{t}」，其實是 {v:g}（標註樣式「{s}」的小數位數不夠）{hd(k)}",
    ),
    "dims_typed_over": (
        "手打數字、不是量出來的尺寸",
        "個",
        lambda t, v, k: f"「{t}」" + (f"量出來 {v:g}" if v else "") + hd(k),
    ),
}
flat_line = lambda s: " ".join(s.split("\n"))  # 多行字裡的換行會把一條拆成好幾行


def found(r, k):
    return r[("text_overlap" if k == "text_overlaps" else k) + "_examples"]


def each(r):
    """一個毛病一條，不併在一起。改圖前後拿來比，才說得出多了哪一個。"""
    return [flat_line(f"{ITEMS[k][0]}：{ITEMS[k][2](*x)}") for k in ITEMS for x in found(r, k)] + [
        *([f"檔案結構錯誤 {r['audit_errors']} 個"] if r["audit_errors"] else []),
        *(f"圖層沒有定義：{x}" for x in r["undefined_layers"]),
        *(f"接著標尺寸、打字會用錯樣式：{x}" for x in r["current_styles"]),
        *(f"出圖設定：{x}" for x in r["plot_setup"]),
        *(f"外部參照：{x.replace('**', '')}" for x in r["xrefs"] if "**" in x),
    ]


def by_reason(L):
    """「C-01：沒有指定出圖型式」這種，每張都一樣的併成一句。"""
    same = {}
    for x in L:
        n, _, why = x.rpartition("：")
        same.setdefault(why, []).append(sh(n))
    return [f"{len(N)} 張{why}：{'、'.join(N[:6])}{'…' if len(N) > 6 else ''}" for why, N in same.items()]


def told(r):
    """check() 的結果寫成一條一條：[(過不過, 說明)]，要人看一下才知道的是 None。cad.py check 和審圖頁都用這一份。例子後面是物件編號。"""

    def item(k):
        head, w, f = ITEMS[k]
        n, L = r[k], found(r, k)
        return (not n, f"{head} {n} {w}" + ("" if not n else "：" + "、".join(f(*x) for x in L[:6]) + "…" * (n > 6)))

    L = [
        (not r["audit_errors"], f"檔案結構錯誤 {r['audit_errors']} 個"),
        (
            not r["undefined_layers"],
            "用到的圖層都有定義"
            if not r["undefined_layers"]
            else f"有 {len(r['undefined_layers'])} 個圖層沒有定義：{'、'.join(r['undefined_layers'][:6])}",
        ),
        *(item(k) for k in ITEMS if k not in ("text_over_base", "dims_typed_over", "text_lacking")),
        (  # CAD 會不會自己找別的字型代替，沒有開過不知道，所以只請他看一下
            None if r["text_lacking"] else True,
            item("text_lacking")[1]
            + "。" * bool(r["text_lacking"])
            + "、".join(
                f"「{c}」改打「{LACK[c]}」就有" for c in dict.fromkeys(x[1] for x in r["text_lacking_examples"])
            ),
        ),
    ]
    if r["blank"]:
        n = "、".join(f"「{x}」" for x in r["blank"][:4])
        L.append(
            (
                False,
                f"圖紙是空的：{n}有圖框，視埠沒有照到東西，印出來只有圖框。圖都畫在模型空間，"
                + ("**那裡的字有沒有壓到、被線穿過沒有查**" if r["model_unread"] else "其他項目查的是模型空間的"),
            )
        )
    if r["jobs"]:
        L.append(
            (
                False,
                "圖框上的工程名稱不一樣："
                + "、".join(f"「{t}」（{'、'.join(N[:3])}{'…' if len(N) > 3 else ''}）" for t, N in r["jobs"][:4])
                + "。是不是套舊圖忘了改",
            )
        )
    if r["xrefs"]:
        bad, same = [x for x in r["xrefs"] if "**" in x], {}
        for x in bad:  # 同一種毛病的幾份底圖併成一句
            name, why = re.match(r"(.*?)(，?\*\*.*)", x, re.S).groups()
            same.setdefault(why, []).append(name)
        one = [f"{'、'.join(N)}{t}" for t, N in same.items()]
        L += [
            (not bad, "外部參照：" + "；".join(one or r["xrefs"]).replace("**", "")),
            (None, "壓到底圖文字的字：底圖讀不到，沒有查")
            if any("讀不到" in x for x in bad)
            else item("text_over_base"),
        ]
    L += [
        (
            not r["current_styles"],
            "接著標尺寸、打字會用錯樣式：" + "；".join(r["current_styles"])
            if r["current_styles"]
            else "接著標尺寸、打字會用到的樣式：跟圖上一樣",
        ),
        (not r["plot_setup"], "出圖設定：" + ("；".join(by_reason(r["plot_setup"])) or "紙張和出圖型式都有設")),
    ]
    if r["in_model"]:
        L.append(
            (True, f"圖框畫在模型空間，{r['in_model']} 張一張一張查過。比例是照圖框和字高認的，認不準的沒有查字多大")
        )
    if r["annotative"]:
        L.append(
            (
                None,
                f"有 {r['annotative']} 個「可註解」的字和標註，CAD 會照視埠的比例換大小和位置，**它們的字多大、有沒有疊到沒有查**，要在 CAD 裡看，或跑 check --real",
            )
        )
    from number_check import as_drawn

    q = [
        x for x in found(r, "dims_typed_over") if x[1] is None or as_drawn(x[0], x[1])
    ]  # 打的跟量的不一樣的，數字那邊會說
    if q:
        L.append((None, f"有 {len(q)} 個尺寸的數字是手打的，現在跟量的一樣；圖改了，它們不會自己變"))
    if r["unknown_entities"]:
        L.append(
            (
                False,
                "看不懂、要在原本的軟體裡看的物件："
                + "、".join(f"{k} {v} 個" for k, v in r["unknown_entities"].items()),
            )
        )
    if r["sheets_missing"] is not None:
        L.append(
            (
                None if r["sheets_missing"] else True,
                "該附的圖："
                + (
                    "；".join(r["sheets_missing"])
                    or r["sheets_due"]
                    + (f"，除了圖上寫了沒附的 {len(k)} 種，" if (k := r["sheets_excused"]) else "")
                    + "都找得到"
                ),
            )
        )  # 要不要附，看面積和送哪個機關，程式不知道
        if r["sheets_excused"]:
            L.append(
                (
                    True,
                    "沒有附、圖上寫了的："
                    + "；".join(
                        f"{'、'.join(n for n, v in r['sheets_excused'] if v == w)}，寫「{w[:60]}」"
                        for w in dict.fromkeys(v for _, v in r["sheets_excused"])
                    ),
                )
            )
    return [(ok, flat_line(s)) for ok, s in L]


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("dxf")
    a.add_argument("--json")
    a = a.parse_args()
    r = check(a.dxf)
    s = json.dumps(r, ensure_ascii=False, indent=1)
    Path(a.json).write_text(s, encoding="utf-8") if a.json else None
    print(s)
