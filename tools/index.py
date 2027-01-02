"""讀圖的核心：第一次打開把整張圖攤平成一份索引（SQLite，一個檔），之後每一問都不用再碰原圖。
圖塊裡面、外部參照、每張圖紙上的東西都展開到真正的位置，所以問「在哪裡、附近有什麼、多長、多大」都是用原圖的幾何算的，不是看圖猜的。

    I = Index.open("圖.dxf")            # 沒有索引就建；圖的內容變了會自動重建。DWG 也收
    I.sql("select layer, count(*) n from obj group by layer order by n desc")

obj 一列一個物件（表的欄位看 SCHEMA）。圖塊本身是一列，拆開的內容是另外幾列，用 parent 指回去。用很多次的小符號（門、樹）不拆，只留一列和裡面的字。
索引放在 .cache/，圖改過就換掉舊的；圖不在了、兩週沒用的會刪，全部超過 CAP（100 MB）就刪最久沒用的。刪光也沒關係，會重建。"""

import fnmatch, hashlib, json, math, os, re, shutil, sqlite3, sys, tempfile, threading, time, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from han import trad
from records import CODE, gone, hit, said

VERSION = 50
CAP = 100e6


def writable(d):
    """真的寫一個看看。沙盒擋的，問權限問不出來。"""
    try:
        d.mkdir(exist_ok=True)
        tempfile.TemporaryFile(dir=d).close()
        return True
    except OSError:
        return False


def room():
    """索引放哪裡：平常是這個資料夾的 .cache/。在別的資料夾開的 agent 來用，沙盒多半只准寫它自己的資料夾和暫存區，就改放暫存區。"""
    if p := os.environ.get("CAD_CACHE"):
        return Path(p)
    p = Path(__file__).resolve().parents[1] / ".cache"
    if not writable(p):
        try:
            return Path(tempfile.gettempdir()) / f"cad-agent-lab-{os.getuid() if hasattr(os, 'getuid') else 'cache'}"
        except OSError:  # 哪裡都不准寫，等真的要寫的時候再講
            pass
    return p


CACHE = room()


def font_list():
    """matplotlib 的字型清單平常存在家目錄。那裡不准寫的話，它每次出圖都重找一遍，多等 13 秒，所以改存在索引旁邊。"""
    if "MPLCONFIGDIR" not in os.environ and not writable(Path.home() / ".matplotlib"):
        os.environ["MPLCONFIGDIR"] = str(CACHE / "matplotlib")


SCHEMA = {
    "id": "第幾列，只在這份索引裡用（parent 會指到它）。給別的指令用的編號是 # 加 handle",
    "handle": "CAD 的物件編號（圖塊裡的，是最外層那個圖塊的）",
    "sub": "圖塊裡面那個物件自己的編號；底圖裡的是它在底圖那個檔裡的編號",
    "parent": "屬於哪一列圖塊",
    "space": "Model，或圖紙的名字",
    "ref": "來自哪個外部參照",
    "kind": "LINE、LWPOLYLINE、TEXT、INSERT、DIMENSION…",
    "layer": "圖層",
    "name": "圖塊名、填充圖樣、屬性的標籤",
    "text": "字；標註是印出來的數字",
    "norm": "拿來找字用的：全形半形、大小寫、空白都統一",
    "x0": "外框（圖的單位）",
    "y0": "",
    "x1": "",
    "y1": "",
    "x": "定位點：字和圖塊的插入點、線的中點、引線箭頭指的點",
    "y": "",
    "h": "字高",
    "rot": "角度",
    "len": "長度",
    "area": "封閉的面積",
    "r": "半徑",
    "val": "標註量到的值",
    "z": "高程",
    "color": "顏色，沒寫就是跟圖層",
    "lt": "線型",
    "closed": "封閉嗎",
    "vis": "圖層開著嗎",
    "a": "線段從第幾條開始",
    "n": "有幾條",
    "t": "其中最後幾條是字的外框，不是線",
    "extra": "其他，JSON",
}
WORD = ("TEXT", "MTEXT", "ATTRIB", "ATTDEF")


def norm(s):
    """找字用：全形變半形、小寫、去空白，%%c 這種代碼換成符號，簡體換成繁體。英文字、數字中間的空白留一格：全拿掉的話 BEDROOM 會黏住後面的 FLOOR，就找不到了。"""
    s = re.sub(r"(?<![\d.,(])\d{1,3}(?:,\d{3})+(?![\d,])", lambda m: m[0].replace(",", ""), s)  # 1,200 就是 1200
    s = re.sub("%%[cC]", "φ", s)
    s = re.sub("%%[dD]", "°", s)
    s = re.sub("%%[pP]", "±", s)
    s = trad(unicodedata.normalize("NFKC", s)).lower()
    s = s.translate(str.maketrans("∅⌀ø∮−–—", "φφφφ---")).strip()
    return re.sub(r"(?<=[a-z0-9])\s+(?=[a-z0-9])|(\s+)", lambda m: "" if m[1] else " ", s)


def tight(s):
    """名稱比對用：空白全部不算。"""
    return norm(s).replace(" ", "")


# ---------------- 一個物件 → 一列 + 線段 ----------------
def arc(cx, cy, r, a, b):
    n = max(2, math.ceil(abs(b - a) / 6) + 1)
    t = np.radians(np.linspace(a, b, n))
    return np.c_[cx + r * np.cos(t), cy + r * np.sin(t)]


def link(P):
    P = np.asarray(P, float).reshape(-1, 2)
    return np.hstack([P[:-1], P[1:]])


def poly(P, closed):
    """(x, y, 凸度) → 點、長度、面積。弧的長度和面積用公式算，不是用折線估。"""
    if closed and len(P) > 1:
        P = np.vstack([P, P[:1]])
    if not P[:-1, 2].any():
        d = np.diff(P[:, :2], axis=0)
        L = float(np.hypot(d[:, 0], d[:, 1]).sum())
        return P[:, :2], L, shoelace(P[:, :2]) if closed else None
    out, L, A = [P[:1, :2]], 0.0, shoelace(P[:, :2])
    for (x0, y0, b), (x1, y1, _) in zip(P, P[1:]):
        c = math.hypot(x1 - x0, y1 - y0)
        if not b or c < 1e-12:
            out.append([[x1, y1]])
            L += c
            continue
        t = 4 * math.atan(b)
        r = c / (2 * math.sin(abs(t) / 2))
        s = (1 - b * b) / (4 * b)
        cx, cy = (x0 + x1) / 2 - s * (y1 - y0), (y0 + y1) / 2 + s * (x1 - x0)
        a = math.degrees(math.atan2(y0 - cy, x0 - cx))
        out.append(arc(cx, cy, r, a, a + math.degrees(t))[1:])
        L += r * abs(t)
        A += r * r * (t - math.sin(t)) / 2
    return np.vstack(out), L, A if closed else None


def shoelace(P):
    x, y = P[:, 0] - P[0, 0], P[:, 1] - P[0, 1]
    return float((x[:-1] * y[1:] - x[1:] * y[:-1]).sum() / 2)  # 先搬到原點附近，坐標很大也不會失準


def quad(e):
    from handoff_check import words

    s, h, _, (x, y, w, k, r) = words(e)
    c, d = math.cos(r), math.sin(r)
    return link([(x + u * c - v * d, y + u * d + v * c) for u, v in ((-w, -k), (w, -k), (w, k), (-w, k), (-w, -k))])


def folded(e, s):
    """多行字折過行、換過大小、或不是靠左的，記下每一行的字和位置（單位是字高），切小圖時照著畫才會跟印出來一樣。"""
    from handoff_check import laid

    L = laid(e)
    h = e.dxf.char_height or 1
    plain = len(L) == s.count("\n") + 1 and len({round(q[1] / h, 3) for q in L}) == 1
    if len(L) < 2 or plain and max(q[3] - q[2] / 2 for q in L) - min(q[3] - q[2] / 2 for q in L) < 0.01 * h:
        return None
    return [[t, round(k / h, 3), round(w / h, 2), round(u / h, 3), round(v / h, 3)] for t, k, w, u, v, _ in L if t]


class Pack:
    """一群列和它們的線段。圖塊先攤成一包，每插入一次就搬一次。"""

    def __init__(s):
        s.rows, s.seg, s.m = [], [], 0

    def add(s, row, S=None):
        S = np.zeros((0, 4)) if S is None else S
        row["a"], row["n"] = s.m, len(S)
        row.setdefault("t", len(S) if row["kind"] in WORD else 0)
        s.rows.append(row)
        s.m += len(S)
        if len(S):
            s.seg.append(S)
        return len(s.rows) - 1

    def segs(s):
        if len(s.seg) > 1:
            s.seg = [np.concatenate(s.seg)]
        return s.seg[0] if s.seg else np.zeros((0, 4))

    def order(s, off=()):
        """圖塊沒拆開時線段的順序：真的線在前，字的外框在後；關著的圖層（off）不算。回傳（順序, 後面有幾條是字框）。"""
        if not hasattr(s, "_o"):
            m, on = np.zeros(s.m, bool), np.ones(s.m, bool)
            for r in s.rows:
                m[r["a"] + r["n"] - r["t"] : r["a"] + r["n"]] = True
                if r["layer"].lower() in off:
                    on[r["a"] : r["a"] + r["n"]] = False
            i = np.flatnonzero(on)
            s._o = i[np.argsort(m[i], kind="stable")], int(m[i].sum())
        return s._o


def sane(P):
    """壞掉的檔會有不是數字的座標，留著後面每一種計算都會當掉。那一段拿掉，物件留著，註明壞了。"""
    S = P.segs()
    good = (np.abs(S) < 1e12).all(1) if len(S) else np.ones(0, bool)
    if len(S) and not good.all():
        c = np.r_[0, np.cumsum(good)]
        for r in P.rows:
            a, b = int(c[r["a"]]), int(c[r["a"] + r["n"]])
            if b - a < r["n"]:
                r["extra"] = {**(r.get("extra") or {}), "壞座標": r["n"] - b + a}
            r["a"], r["n"], r["t"] = a, b - a, min(r["t"], b - a)
        S = S[good]
        P.seg, P.m = [S], len(S)
    for r in P.rows:
        if r.get("x") is not None and not (abs(r["x"]) < 1e12 and abs(r["y"]) < 1e12):
            r["x"] = r["y"] = None
            r["extra"] = {**(r.get("extra") or {}), "壞座標": 1}
    return S


def row_of(e, t):
    """（這一列, 線段）。畫不出來的也留一列，只是沒有線段。"""
    from handoff_check import layer_of, prop, unknown

    d = e.dxf
    R = {
        "sub": d.handle if hasattr(e, "dxf") and not unknown(e) else prop(e, "handle", ""),
        "kind": t,
        "layer": layer_of(e),
    }
    c = prop(e, "color", 256)
    tc = prop(e, "true_color")
    if tc is not None:
        R["color"] = f"#{tc:06x}"
    elif c not in (256, 0):
        R["color"] = str(c)
    if (l := prop(e, "linetype", "")) and l.upper() not in ("BYLAYER", "BYBLOCK"):
        R["lt"] = l
    if unknown(e):
        R["extra"] = {"不認得": True}
        return R, None
    flip = d.hasattr("extrusion") and d.extrusion.z < 0
    if t == "LINE":
        S = np.array([[d.start.x, d.start.y, d.end.x, d.end.y]], float)
        R |= {
            "len": math.dist(S[0, :2], S[0, 2:]),
            "x": (d.start.x + d.end.x) / 2,
            "y": (d.start.y + d.end.y) / 2,
            "z": d.start.z or None,
        }
        return R, S
    if t == "LWPOLYLINE" and not flip:
        P = np.array(e.get_points("xyb"), float).reshape(-1, 3)
        if len(P) < 2:
            return R, None
        Q, L, A = poly(P, e.closed)
        R |= {
            "len": L,
            "closed": int(e.closed or bool(len(P) > 3 and np.allclose(P[0, :2], P[-1, :2]))),
            "z": d.get("elevation", 0) or None,
        }
        R["area"] = abs(A) if A is not None else abs(shoelace(Q)) if R["closed"] else None
        return R, link(Q)
    if t in ("CIRCLE", "ARC") and not flip:
        a, b = (
            (0, 360)
            if t == "CIRCLE"
            else (d.start_angle, d.end_angle if d.end_angle > d.start_angle else d.end_angle + 360)
        )
        R |= {
            "r": d.radius,
            "x": d.center.x,
            "y": d.center.y,
            "len": d.radius * math.radians(b - a),
            "area": math.pi * d.radius**2 if t == "CIRCLE" else None,
            "closed": int(t == "CIRCLE"),
            "z": d.center.z or None,
        }
        if t == "ARC":
            R["extra"] = {"從": round(a, 3), "到": round(b, 3)}
        return R, link(arc(d.center.x, d.center.y, d.radius, a, b))
    if t in WORD:
        s = said(e).strip()
        al = t != "MTEXT" and (d.get("halign", 0) or d.get("valign", 0)) and d.hasattr("align_point")
        p = d.align_point if al else d.insert
        R |= {
            "text": s,
            "x": p.x,
            "y": p.y,
            "h": d.char_height if t == "MTEXT" else d.height,
            "rot": (e.get_rotation() if t == "MTEXT" else d.get("rotation", 0)) % 360,
            "name": d.get("tag") if t in ("ATTRIB", "ATTDEF") else d.get("style"),
            "z": p.z or None,
        }
        if t == "MTEXT" and d.get("bg_fill", 0) & 3:
            R["extra"] = {"遮罩": 1}
        if t == "MTEXT" and s and (L := folded(e, s)):
            R["extra"] = (R.get("extra") or {}) | {"行": L}
        return R, quad(e) if s else None
    if t == "POINT":
        p = d.location
        return R | {"x": p.x, "y": p.y, "z": p.z or None}, np.array([[p.x, p.y, p.x, p.y]])
    if t in ("SOLID", "TRACE", "3DFACE"):
        v = [d.get(f"vtx{i}") for i in (0, 1, 3, 2, 0) if d.hasattr(f"vtx{i}")]
        P = np.array([(p.x, p.y) for p in v])
        return R | {"closed": 1, "area": abs(shoelace(P))}, link(P)
    if t == "LEADER":
        P = [(p[0], p[1]) for p in e.vertices]
        return R | {"x": P[0][0], "y": P[0][1]}, link(P)
    if t in ("HATCH", "MPOLYGON"):
        from ezdxf.path import from_hatch

        P = [np.array([(v.x, v.y) for v in p.flattening(reach(p) / 400)]) for p in from_hatch(e)]
        P = [p for p in P if len(p) > 2]
        A = sorted((abs(shoelace(np.vstack([p, p[:1]]))) for p in P), reverse=True)
        return R | {
            "name": "實心" if d.get("solid_fill", 0) else d.get("pattern_name"),
            "closed": 1,
            "area": A[0] - sum(A[1:]) if A and len(A) > 1 and sum(A[1:]) < A[0] else sum(A) or None,
        }, np.concatenate([link(np.vstack([p, p[:1]])) for p in P]) if P else None
    if t in ("POLYLINE", "ELLIPSE", "SPLINE", "LWPOLYLINE", "CIRCLE", "ARC"):
        from ezdxf.path import make_path

        if t == "POLYLINE" and not (e.is_2d_polyline or e.is_3d_polyline):
            return R, None
        p = make_path(e)
        P = np.array([(v.x, v.y) for v in p.flattening(reach(p) / 400)]).reshape(-1, 2)
        S = link(P)
        shut = bool(len(P) > 2 and np.allclose(P[0], P[-1]))
        z = {round(v.z, 3) for v in p.control_vertices()}
        return R | {
            "len": float(np.hypot(S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]).sum()),
            "closed": int(shut),
            "area": abs(shoelace(P)) if shut else None,
            "z": z.pop() or None if len(z) == 1 else None,
        }, S
    if t == "MULTILEADER":
        c = e.context
        L = [
            [(v.x, v.y) for v in [*l.vertices, r.last_leader_point] if v is not None]
            for r in c.leaders
            for l in r.lines
        ]
        tip = L[0][0] if L and L[0] else None
        m = c.mtext
        S = [link(p) for p in L if len(p) > 1]
        if m and m.default_content:
            from ezdxf.tools.text import fast_plain_mtext
            from handoff_check import pitch, wide

            s = fast_plain_mtext(m.default_content).strip()
            T = s.split("\n")
            w, k = (
                max(map(wide, T)) * c.char_height,
                c.char_height * (1 + pitch(s, m.line_spacing_style, m.line_spacing_factor) * (len(T) - 1)),
            )
            x0 = m.insert.x - (w if m.alignment == 3 else w / 2 if m.alignment == 2 else 0)
            r = m.rotation or 0
            q = np.array(
                [
                    (x0, m.insert.y),
                    (x0 + w, m.insert.y),
                    (x0 + w, m.insert.y - k),
                    (x0, m.insert.y - k),
                    (x0, m.insert.y),
                ]
            ) - (m.insert.x, m.insert.y)
            R |= {
                "text": s,
                "h": c.char_height,
                "rot": math.degrees(r) % 360,
                "t": 4,
                "extra": {
                    "字框": [
                        round(v, 4)
                        for v in np.r_[
                            q @ [[math.cos(r), math.sin(r)], [-math.sin(r), math.cos(r)]] + (m.insert.x, m.insert.y)
                        ][[0, 2]]
                        .ravel()
                        .tolist()
                    ],
                    "箭頭": [[round(v, 4) for v in p[0]] for p in L if p],
                    **({"遮罩": 1} if m.has_bg_fill else {}),
                },
            }
            S.append(link(q @ [[math.cos(r), math.sin(r)], [-math.sin(r), math.cos(r)]] + (m.insert.x, m.insert.y)))
        return R | ({"x": tip[0], "y": tip[1]} if tip else {}), np.concatenate(S) if S else None
    if t == "VIEWPORT":
        c, w, h = d.center, d.width / 2, d.height / 2
        if d.id == 1 or not d.view_height:
            return None, None
        T = d.get("view_target_point", (0, 0, 0))
        q = d.view_center_point
        look = d.get("view_direction_vector", (0, 0, 1))
        return R | {
            "x": c.x,
            "y": c.y,
            "extra": {
                "scale": d.height / d.view_height,
                "twist": d.get("view_twist_angle", 0),
                "target": [T[0], T[1]],
                "center": [q[0], q[1]],
                "size": [d.width, d.height],
                "view_height": d.view_height,
                "frozen": sorted(map(str, e.frozen_layers)),
                **({"tilt": 1} if math.hypot(look[0], look[1]) > 1e-6 * abs(look[2]) else {}),  # 3D 斜著看的
            },
        }, link([(c.x - w, c.y - h), (c.x + w, c.y - h), (c.x + w, c.y + h), (c.x - w, c.y + h), (c.x - w, c.y - h)])
    if t in ("IMAGE", "WIPEOUT", "OLE2FRAME"):
        try:
            from ezdxf import bbox

            b = bbox.extents([e], fast=True)
            return R, link(
                [
                    (b.extmin.x, b.extmin.y),
                    (b.extmax.x, b.extmin.y),
                    (b.extmax.x, b.extmax.y),
                    (b.extmin.x, b.extmax.y),
                    (b.extmin.x, b.extmin.y),
                ]
            )
        except Exception:
            pass
    return R, None


def reach(p):
    c = list(p.control_vertices())
    return max(max(v.x for v in c) - min(v.x for v in c), max(v.y for v in c) - min(v.y for v in c), 1e-6)


def turn(R, A, O, S, k):
    """圖塊裡的一列搬到真正的位置。A 是 2×2，O 是位移，k 是等比的倍數，不等比就是 None。"""
    q = dict(R)
    if R.get("x") is not None:
        q["x"], q["y"] = (np.array([R["x"], R["y"]]) @ A + O).tolist()
    det = abs(A[0, 0] * A[1, 1] - A[0, 1] * A[1, 0])
    t = math.radians(R.get("rot") or 0)
    u, v = (
        np.array([math.cos(t), math.sin(t)]) @ A,
        np.array([-math.sin(t), math.cos(t)]) @ A,
    )  # 字的橫向和直向，各自被拉長多少
    if R.get("h"):
        q["h"] = R["h"] * math.hypot(*v)
    if R.get("rot") is not None:
        q["rot"] = math.degrees(math.atan2(u[1], u[0])) % 360
    if R.get("area"):
        q["area"] = R["area"] * det
    if R.get("len") is not None:
        q["len"] = R["len"] * k if k else float(np.hypot(S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]).sum())
    if R.get("r"):
        q["r"] = R["r"] * k if k else None
    if R.get("extra") and ("箭頭" in R["extra"]):
        x = dict(R["extra"])
        x["箭頭"] = (np.array(x["箭頭"]) @ A + O).round(4).tolist()
        x["字框"] = (np.array(x["字框"]).reshape(2, 2) @ A + O).round(4).ravel().tolist()
        q["extra"] = x
    return q


# ---------------- 一批頂層物件 → 列（在另外的程序裡跑） ----------------
def flatten(job):
    """job：（小檔的位元組, 哪些圖塊要拆開）。回傳（列, 線段）。"""
    import pages
    from handoff_check import hidden
    from records import parse

    data, wide_open = job
    doc = parse(data)
    pages.open_tables(doc)
    off = {l.dxf.name.lower() for l in doc.layers if l.is_off() or l.is_frozen()}
    cache = {}

    def block(name):
        k = name.lower()
        if k not in cache:
            cache[k] = Pack()
            b = doc.blocks.get(name)
            p = Pack()
            [put(p, e, None) for e in b or [] if not hidden(e)]
            cache[k] = p
        return cache[k]

    def insert(P, e, up):
        for i in e.multi_insert() if e.mcount > 1 else [e]:
            m = i.matrix44()
            o = m.transform((0, 0, 0))
            u, v = m.transform((1, 0, 0)) - o, m.transform((0, 1, 0)) - o
            A, O = np.array([[u.x, u.y], [v.x, v.y]]), np.array([o.x, o.y])
            lay = i.dxf.layer
            B = block(i.dxf.name)
            S = B.segs()
            S = np.hstack([S[:, :2] @ A + O, S[:, 2:] @ A + O]) if len(S) else S
            s0, s1 = math.hypot(u.x, u.y), math.hypot(v.x, v.y)
            k = s0 if abs(s0 - s1) < 1e-9 * max(s0, 1) and abs(u.x * v.x + u.y * v.y) < 1e-9 * max(s0 * s0, 1) else None
            L = lambda l: lay if l == "0" else l
            atts = {a.dxf.tag: said(a).strip() for a in e.attribs if a.dxf.text.strip()}
            open_ = i.dxf.name.lower() in wide_open
            me = P.add(
                {
                    "sub": e.dxf.handle,
                    "kind": "INSERT",
                    "layer": lay,
                    "name": i.dxf.name,
                    "text": " ".join(atts.values()) or None,
                    "x": i.dxf.insert.x if i.dxf.get("extrusion", (0, 0, 1))[2] >= 0 else -i.dxf.insert.x,
                    "y": i.dxf.insert.y,
                    "rot": i.dxf.get("rotation", 0) % 360,
                    "parent": up,
                    "z": i.dxf.insert.z or None,
                    "t": 0 if open_ else B.order(off)[1],
                    "extra": ({"屬性": atts} if atts else {})
                    | ({"比例": [round(s0, 6), round(s1, 6)]} if abs(s0 - 1) > 1e-6 or abs(s1 - 1) > 1e-6 else {})
                    or None,
                },
                None if open_ else S[B.order(off)[0]],
            )
            base = len(P.rows)
            for j, R in enumerate(B.rows):
                if (
                    R["kind"] == "ATTDEF"
                    or not open_
                    and R["kind"] not in ("TEXT", "MTEXT", "ATTRIB", "DIMENSION", "MULTILEADER")
                ):
                    continue
                T = S[R["a"] : R["a"] + R["n"]]
                q = turn(R, A, O, T, k)
                q["layer"] = L(R["layer"])
                q["parent"] = base + R["parent"] if open_ and R.get("parent") is not None else me
                P.add(q, T)
            for a in e.attribs if i is e or e.mcount == 1 else []:
                R, T = row_of(a, "ATTRIB")
                if R.get("text") and not a.is_invisible:
                    P.add(R | {"layer": L(R["layer"]), "parent": me}, T)

    def put(P, e, up):
        t = e.dxftype()
        if t in ("SEQEND", "VERTEX"):
            return
        try:
            if t == "INSERT":
                insert(P, e, up)
                return
            if t == "DIMENSION":
                b = doc.blocks.get(e.dxf.get("geometry") or "")
                q = Pack()
                [put(q, x, None) for x in b or [] if not hidden(x)]
                T = [r["text"] for r in q.rows if r.get("text")]
                S = np.concatenate(
                    [
                        q.segs()[r["a"] : r["a"] + r["n"]]
                        for r in sorted(q.rows, key=lambda r: r["kind"] in WORD)
                        if r["kind"] != "POINT"
                    ]
                    or [np.zeros((0, 4))]
                )
                d = e.dxf
                x = {}
                try:
                    v = e.get_measurement()
                    v = float(v) if isinstance(v, (int, float)) else None
                except Exception:
                    v = None
                p = [d.get(k) for k in ("defpoint2", "defpoint3") if d.hasattr(k)]
                w = [r for r in q.rows if r.get("text")]
                x = {"量的兩點": [[round(c.x, 4), round(c.y, 4)] for c in p]} if len(p) == 2 else {}
                if (w_ := d.get("text", "")) not in ("", "<>", " "):  # 標準斷面標 H、B 這種代號，不算手打數字
                    x["手打的字" if "<>" not in w_ and re.search(r"\d", w_) else "標註的字"] = w_
                from handoff_check import layer_of

                P.add(
                    {
                        "sub": d.handle,
                        "kind": t,
                        "layer": layer_of(e),
                        "text": " ".join(T) or None,
                        "val": v,
                        "h": w[0]["h"] if w else None,
                        "rot": w[0]["rot"] if w else None,
                        "t": sum(r["t"] for r in q.rows),
                        "x": w[0]["x"] if w else d.defpoint.x,
                        "y": w[0]["y"] if w else d.defpoint.y,
                        "name": d.get("dimstyle"),
                        "parent": up,
                        "extra": x or None,
                    },
                    S,
                )
                return
            R, S = row_of(e, t)
            if R is not None:
                P.add(R | {"parent": up}, S)
        except (ValueError, TypeError, AttributeError, KeyError, IndexError, ZeroDivisionError) as x:
            P.add(
                {
                    "sub": e.dxf.get("handle", ""),
                    "kind": t,
                    "layer": e.dxf.get("layer", "0"),
                    "parent": up,
                    "extra": {"讀不出來": type(x).__name__},
                }
            )

    P = Pack()
    for lay in doc.layouts:
        for e in lay:
            k = len(P.rows)
            put(P, e, None)
            h = e.dxf.get("handle", "") if hasattr(e, "dxf") else ""
            [P.rows[j].update(space=lay.name, handle=h) for j in range(k, len(P.rows))]
            if hidden(e):
                [r.update(hid=1, extra={**(r.get("extra") or {}), "隱藏": 1}) for r in P.rows[k:]]
    S = sane(P)
    N = np.array([r["n"] for r in P.rows])
    box = np.full((len(P.rows), 4), np.nan)
    has = N > 0
    if len(S):
        at = np.array([r["a"] for r in P.rows])[has]
        f = lambda c, u: u.reduceat(c, at)
        box[has] = np.c_[
            f(np.minimum(S[:, 0], S[:, 2]), np.minimum),
            f(np.minimum(S[:, 1], S[:, 3]), np.minimum),
            f(np.maximum(S[:, 0], S[:, 2]), np.maximum),
            f(np.maximum(S[:, 1], S[:, 3]), np.maximum),
        ]
    for r, b in zip(P.rows, box.tolist()):
        if b[0] == b[0]:
            r["x0"], r["y0"], r["x1"], r["y1"] = b
            if r.get("x") is None:
                r["x"], r["y"] = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        elif r.get("x") is not None:
            r["x0"] = r["x1"] = r["x"]
            r["y0"] = r["y1"] = r["y"]
    for r in P.rows:  # 拆開的圖塊，外框是裡面全部的
        if r["kind"] == "INSERT" and not r["n"]:
            r["x0"] = None
    for r in reversed(P.rows):
        p = r.get("parent")
        if p is not None and r.get("x0") is not None and P.rows[p]["n"] == 0 and P.rows[p]["kind"] == "INSERT":
            q = P.rows[p]
            q.update(x0=r["x0"], y0=r["y0"], x1=r["x1"], y1=r["y1"]) if q.get("x0") is None else q.update(
                x0=min(q["x0"], r["x0"]), y0=min(q["y0"], r["y0"]), x1=max(q["x1"], r["x1"]), y1=max(q["y1"], r["y1"])
            )
    return P.rows, S


# ---------------- 建索引 ----------------
_BUILD = threading.RLock()


class Index:
    def __init__(s, db, path, ro=True):
        s.file = Path(db)
        s.path = str(path)
        s.db = sqlite3.connect(
            f"{s.file.resolve().as_uri()}?mode={'ro' if ro else 'rw'}", uri=True
        )  # 只讀：查詢寫錯也不會弄壞索引
        s.db.row_factory = sqlite3.Row
        s.meta = {k: json.loads(v) for k, v in s.db.execute("select k, v from meta")}
        s._seg = None
        s._first = {}

    def sql(s, q, *a):
        c = s.db.cursor()
        c.row_factory = None  # 先包成 Row 再轉字典，四十萬列要多一秒半
        c.execute(q, a)
        names = [d[0] for d in c.description or ()]
        return [dict(zip(names, r)) for r in c]

    def first(s, h):
        """這個編號在索引裡的第一列；圖塊拆開的內容接在它後面。"""
        if h not in s._first:
            s._first[h] = s.db.execute("select min(id) from obj where handle = ?", (h,)).fetchone()[0]
        return s._first[h]

    def tag(s, r):
        """物件的編號，就是 CAD 自己的編號，改圖、檢查、審圖都用同一個。
        圖塊的屬性有自己的編號；圖塊拆開的內容是「圖塊.第幾個」；底圖裡的是「底圖|它在那個檔裡的編號」。"""
        if r["ref"]:
            return f"{r['ref']}|{r['sub']}"
        n = s.first(r["handle"])
        if r["id"] == n:
            return r["handle"]
        return r["sub"] if r["kind"] == "ATTRIB" and r["sub"] and r["parent"] == n else f"{r['handle']}.{r['id'] - n}"

    @property
    def seg(s):
        """全部的線段 n×4。一個物件的線段是 seg[a:a+n]。"""
        if s._seg is None:
            s._seg = np.frombuffer(s.db.execute("select v from big where k = 'seg'").fetchone()[0], float).reshape(
                -1, 4
            )
        return s._seg

    @property
    def k(s):
        return s.meta["k"]  # 圖的一個單位是幾公尺

    @property
    def code(s):
        """單位在 DXF 裡的代號，跟檔頭的 $INSUNITS 同一套；不知道是 0。"""
        return NAMED.get(s.meta["unit"], 0)

    @classmethod
    def open(cls, path, fresh=False, log=None):
        p = Path(path).resolve()
        if not p.is_file():
            raise FileNotFoundError(f"沒有這個檔：{path}")
        CACHE.mkdir(parents=True, exist_ok=True)
        known = {} if fresh else noted(p)
        if known.get("stamp") == stamped(p) and still(known) and (CACHE / known["db"]).exists():
            db = CACHE / known["db"]
            os.utime(db)
            try:
                return cls(db, p)
            except sqlite3.DatabaseError:
                pass  # 索引壞了，重建就好
        with _BUILD:  # 審圖頁會同時開好幾條執行緒，後來的等前面的建好，直接用
            stamp = stamped(p)
            db, refs = build(p, log)
        remember(p, stamp, db, refs)
        tidy(db)  # 同一張圖的舊索引不馬上刪：改圖的時候，新舊兩版會同時在檢查
        try:
            return cls(db, p)
        except sqlite3.DatabaseError:  # 剛建好就被別的程式清掉
            return cls(build(p, log)[0], p)


note = lambda p: CACHE / f"{hashlib.sha1(str(p).encode()).hexdigest()[:16]}.json"  # 每張圖記一張小條：索引是哪一份
stamped = lambda p: [
    p.stat().st_mtime_ns,
    p.stat().st_size,
    VERSION,
    *([u] if (u := forced(p)) else []),
    *own_frames(p),
]


def noted(p):
    try:
        return json.loads(note(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def still(known):
    """外部參照的檔都沒有動過。"""
    return all(
        Path(f).exists() and [Path(f).stat().st_mtime_ns, Path(f).stat().st_size] == v
        for f, v in known.get("refs", {}).items()
    )


def remember(p, stamp, db, refs):
    note(p).write_text(json.dumps({"stamp": stamp, "db": db.name, "refs": refs, "of": str(p)}), encoding="utf-8")


def named(p, sha, refs):
    """索引的檔名：圖、參照、程式版本和指定的單位都一樣，才是同一份。"""
    key = (
        sha
        + str(sorted(refs.items()))
        + str(VERSION)
        + (f"單位{u}" if (u := forced(p)) else "")
        + (f"框{F}" if (F := own_frames(p)) else "")
    )
    return CACHE / f"{hashlib.sha1(key.encode()).hexdigest()[:20]}.db"


def tidy(keep):
    """不要佔使用者的硬碟：圖不在了的、兩週沒用的刪掉，還是超過 CAP 就刪最久沒用的。只動我們自己取的檔名。
    別的程式可能同時在建索引，所以十分鐘內的不碰，檔案忽然不見也沒關係。"""

    def mine(rx):
        out = []
        for f in CACHE.iterdir():
            if re.fullmatch(rx, f.name):
                try:
                    out.append((f, f.stat()))
                except FileNotFoundError:
                    pass
        return out

    old = lambda st, sec: time.time() - st.st_mtime > sec
    live = set()
    for f, st in mine(r"[0-9a-f]{16}\.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if (CACHE / d["db"]).exists() and Path(d["of"]).exists():
                live.add(d["db"])
                continue
        except (OSError, ValueError, KeyError):
            pass
        if old(st, 600):
            gone(f)
    for f, st in mine(r"[0-9a-f]{20}\.\d+(?:\.\d+)?\.tmp"):  # 建到一半被中斷的
        if old(st, 3600):
            gone(f)
    n = 0
    for f, st in sorted(mine(r"[0-9a-f]{20}\.(db|dxf\.z|see|things)"), key=lambda q: -q[1].st_mtime):
        lost = f.suffix == ".db" and f.name not in live
        if f != keep and (n + st.st_size > CAP and old(st, 120) or old(st, 14 * 86400) or lost and old(st, 600)):
            gone(f)
        else:
            n += st.st_size


def settle(tmp, db, wait=3):
    """做好的暫存檔放到定位。Windows 上別的程式剛做好同一份、正開著，就換不掉：檔名照內容取的，內容一樣，用它的。
    防毒正在掃剛寫好的檔也換不掉，等一下就好。"""
    t = time.monotonic()
    while True:
        try:
            return os.replace(tmp, db)
        except PermissionError:
            if db.exists():
                return gone(tmp)
            if time.monotonic() - t > wait:
                raise
            time.sleep(0.05)


def inner(D):
    """圖塊表裡的兩件事。動態圖塊存檔時叫 *U48，真正的名字在附註裡：{"*U48": "Receptacle"}。
    還有哪個圖塊裡面放了哪些圖塊、各幾個（陣列照行列乘開）：{"DESK": {"MONITOR": 1}}。"""
    _, _, h, low = D._blocks()
    names, nest = {}, {}
    for u in D.units:
        if u.kind == "BLOCK_RECORD" and (i := D.data.find(b"AcDbBlockRepBTag", u.a, u.b)) >= 0:
            m = hit(CODE(1005), D.data, D.data.index(b"\n", i) + 1, u.b)
            of = h.get(m[1].strip().decode("ascii", "replace").upper().lstrip("0")) if m else None
            if of and (n := D.name_of(u)) and n != of:
                names[n] = of
        elif u.kind == "INSERT" and u.sec == "BLOCKS" and (n := D.name_of(u)) and not u.home.upper().startswith("*D"):
            end = m.start() if (m := re.compile(rb"(?m)^ATTRIB").search(D.data, u.a, u.b)) else u.b  # 後面的是屬性的
            k = math.prod(max(1, int(m[1])) for c in (70, 71) if (m := hit(CODE(c), D.data, u.a, end)))
            q = nest.setdefault(low.get(u.home.lower(), u.home), {})
            n = low.get(n.lower(), n)
            q[n] = q.get(n, 0) + k
    return names, nest


def openable(D):
    """哪些圖塊要拆開：用不多次、裡面東西多的（整層平面圖常常包成一塊）。重複的小符號不拆。"""
    span, uses, _, low = D._blocks()
    from dxf_diff import uses as count

    U = Counter({k.lower(): v for k, v in count(D).items()})
    size = {n.lower(): len(I) for n, I in span.items()}
    return {
        n
        for n, c in size.items()
        if not n.startswith(("*d", "*model", "*paper", "_"))
        and (U[n] <= 5 and c >= 3 or U[n] * c <= 20000 and c >= 300)
    }


NAMED = {
    **dict.fromkeys(("英吋", "英寸", "in", "inch"), 1),
    **dict.fromkeys(("英呎", "英尺", "ft", "feet"), 2),
    **dict.fromkeys(("公釐", "毫米", "mm"), 4),
    **dict.fromkeys(("公分", "厘米", "cm"), 5),
    **dict.fromkeys(("公尺", "米", "m"), 6),
}


TOLD = ".審圖/單位.json"


def unit_told(p, name=None):
    """拖圖的人在黑色視窗說過的單位，記在圖旁邊，下次不用再說；刪掉就回到程式自己看。給 name 就是記下來。"""
    f = Path(p).resolve().parent / TOLD
    try:
        d = dict(json.loads(f.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        d = {}
    if name:
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps(d | {Path(p).name: name}, ensure_ascii=False, indent=1), encoding="utf-8")
        return name
    return d.get(Path(p).name, "")


def forced(p):
    """程式看錯單位的時候，看過圖的人或模型自己定：cad.py 的 --unit 公釐，或案子的 case.toml 寫 [units]，一行一個檔（"底圖.dwg" = "公分"，檔名可以用 *）。
    回傳 DXF 的代號，沒有指定是 0。每一支工具都照這個。"""
    import domain

    p = Path(p).resolve()
    name, *where = os.environ.get("CAD_UNIT", "").split("|")
    if not name or where and not any(p == Path(w) or Path(w) in p.parents for w in where):
        f = domain.case(p)
        U = domain.read(f).get("units", {}) if f else {}
        name = next((v for k, v in U.items() if fnmatch.fnmatch(p.name, k)), "") or unit_told(p)
    if name and name not in NAMED:
        raise domain.Bad(f"不認得單位「{name}」，要寫公釐、公分、公尺、英吋或英呎")
    return NAMED.get(name, 0)


def own_frames(p):
    """圖框沒認到或認錯的時候，看過圖的人或模型自己框：case.toml 寫 [frames]，"底圖.dwg" = [[左, 下, 右, 上], …]，數字是圖上的坐標，檔名可以用 *。"""
    import domain

    p = Path(p).resolve()
    F = domain.read(f).get("frames", {}) if (f := domain.case(p)) else {}
    L = next((v for k, v in F.items() if fnmatch.fnmatch(p.name, k)), [])
    try:
        L = [[float(v) for v in b] for b in L]
        if any(len(b) != 4 or b[0] >= b[2] or b[1] >= b[3] for b in L):
            raise ValueError
    except (TypeError, ValueError):
        raise domain.Bad(f"{f} 的 [frames] 要寫成 [[左, 下, 右, 上], …]，左要比右小、下要比上小") from None
    return L


def build(p, log=None):
    from records import Dxf, spread

    t0 = time.time()
    D = Dxf.open(p)
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    head = D.doc([])
    import xrefs

    X = {}
    refs = {}
    whole = (
        D.doc(
            [
                u.key
                for u in D.units
                if u.sec == "ENTITIES" and u.kind == "INSERT" and any(q in D.xref_names() for q in D.needs(D.at[u.key]))
            ]
        )
        if D.xref_names()
        else None
    )
    if whole:
        for b in xrefs.blocks(whole):
            f = xrefs.find(p, b)
            X[b.name] = (
                f,
                xrefs.path_of(b),
                [e for e in whole.modelspace().query("INSERT") if e.dxf.name.lower() == b.name.lower()],
            )
            if f:
                refs[str(f)] = [f.stat().st_mtime_ns, f.stat().st_size]
    db = named(p, sha, refs)
    laps = [("讀檔", time.time())]
    if db.exists():
        return db, refs
    top = [u.key for u in D.units if u.sec == "ENTITIES" and u.kind not in ("SECTION", "ENDSEC")]
    paper = [
        u.key
        for u in D.units
        if u.sec == "BLOCKS" and u.home.upper().startswith("*PAPER_SPACE") and u.kind not in ("BLOCK", "ENDBLK")
    ]
    open_ = openable(D)
    heavy = sum(D.units[i].b - D.units[i].a for i in D.objects())
    n = min(12, 1 + int(heavy / 2.5e6))
    parts = D.split(top, n) if top else []
    J = [(D.pick(k), open_) for k in parts] + ([(D.pick(paper), open_)] if paper else [])
    rows, S, m = [], [], 0
    layers = {l.dxf.name.lower(): l for l in head.layers}

    def take(R, T):
        nonlocal m
        base = len(rows)
        [r.update(a=r["a"] + m, parent=r["parent"] + base if r.get("parent") is not None else None) for r in R]
        rows.extend(R)
        S.append(T)
        m += len(T)

    for R, T in spread(flatten, J):
        take(R, T)
    lost = []
    for name, (f, where, ins) in X.items():  # 外部參照：先建它自己的索引，再搬過來
        if f is None:
            lost.append(f"{name}（{where}）")
            continue
        Q = Index.open(f)
        Q._first = dict(Q.db.execute("select handle, min(id) from obj group by handle").fetchall())
        for e in ins:
            a = e.matrix44()
            o = a.transform((0, 0, 0))
            u, v = a.transform((1, 0, 0)) - o, a.transform((0, 1, 0)) - o
            A, O = np.array([[u.x, u.y], [v.x, v.y]]), np.array([o.x, o.y])
            G = Q.seg
            G = np.hstack([G[:, :2] @ A + O, G[:, 2:] @ A + O])
            R = []
            k = math.hypot(u.x, u.y)
            keep = {}
            out = []
            c = 0
            for r in Q.sql("select * from obj where space = 'Model' order by id"):
                r["extra"] = json.loads(r["extra"]) if r["extra"] else None
                T = G[r["a"] : r["a"] + r["n"]]
                q = turn({x: y for x, y in r.items() if x not in ("id", "norm", "vis")}, A, O, T, k)
                q |= {
                    "layer": f"{name}|{r['layer']}",
                    "ref": name,
                    "was": r["vis"],
                    "hid": "隱藏" in (r["extra"] or {}),
                    "space": "Model",
                    "handle": e.dxf.handle,
                    "sub": Q.tag(r),
                    "a": c,
                    "n": len(T),
                    "parent": keep.get(r["parent"]),
                }
                c += len(T)
                if len(T):
                    q["x0"], q["y0"], q["x1"], q["y1"] = (
                        float(T[:, [0, 2]].min()),
                        float(T[:, [1, 3]].min()),
                        float(T[:, [0, 2]].max()),
                        float(T[:, [1, 3]].max()),
                    )
                keep[r["id"]] = len(R)
                R.append(q)
                out.append(T)
            take(R, np.concatenate(out) if out else np.zeros((0, 4)))
            X[name] = (f, where, ins, Q.meta)
    S = np.concatenate(S) if S else np.zeros((0, 4))
    laps.append(("拆開圖塊", time.time()))
    tmp = db.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.unlink(missing_ok=True)
    c = sqlite3.connect(tmp)
    c.executescript(
        "pragma journal_mode = off; pragma synchronous = off; create table meta(k text primary key, v text); create table big(k text primary key, v blob);"
    )
    C = list(SCHEMA)
    c.execute(f"create table obj({', '.join(x + (' integer primary key' if x == 'id' else '') for x in C)})")
    off, cells = writer(layers)
    c.executemany(f"insert into obj values({', '.join('?' * len(C))})", ([i, *cells(r)] for i, r in enumerate(rows, 1)))
    c.executescript(
        "create index o_layer on obj(layer); create index o_kind on obj(kind); create index o_handle on obj(handle); create index o_space on obj(space);"
    )
    c.execute("insert into big values('seg', ?)", (S.tobytes(),))
    real, nest = inner(D)
    M = {
        "file": p.name,
        "sha": sha,
        "bytes": p.stat().st_size,
        "plain": len(D.data),  # 攤開成 DXF 有多大。DWG 是壓縮過的，10 MB 的攤開常常有三、四十 MB，多大算大檔要看這個
        "version": head.dxfversion,
        "insunits": head.header.get("$INSUNITS", 0),
        "layouts": [n for n in head.layout_names_in_taborder() if n != "Model"],
        "xref": {n: {"file": Path(v[0]).name if v[0] else None, "path": v[1]} for n, v in X.items()},
        "lost": lost,
        "real": real,
        "nest": nest,
        "layers": {
            l.dxf.name: {
                "color": abs(l.dxf.color),
                "lt": l.dxf.linetype,
                "lw": l.dxf.get("lineweight", -3),
                "on": n not in off,
                "plot": bool(l.dxf.get("plot", 1)),
                "note": l.description or None,
            }
            for n, l in layers.items()
        },
    }
    c.executemany("insert into meta values(?, ?)", [(k, json.dumps(v, ensure_ascii=False)) for k, v in M.items()])
    c.commit()
    c.close()
    laps.append(("寫索引", time.time()))
    I = Index(tmp, p, ro=False)
    extra = scan(I, rows, S, head)
    laps.append(("認單位和圖框", time.time()))
    extra["seconds"] = round(time.time() - t0, 2)
    I.db.executemany(
        "insert or replace into meta values(?, ?)", [(k, json.dumps(v, ensure_ascii=False)) for k, v in extra.items()]
    )
    I.db.commit()
    I.db.close()
    settle(tmp, db)
    if log:
        each = "、".join(f"{k} {b - a:.1f}" for (k, b), a in zip(laps, [t0, *(t for _, t in laps)]))
        log(
            f"建好索引：{len(rows):,} 個物件、{len(S):,} 條線段，{extra['seconds']} 秒"
            + (f"（{each}）" if extra["seconds"] > 10 else "")  # 慢的時候才講慢在哪一段
        )
    return db, refs


def writer(layers):
    """(關掉的圖層, 一列資料照欄位排好的函式)。parent 是第幾列，從 0 算；寫進去從 1 算。"""
    off = {n for n, l in layers.items() if l.is_off() or l.is_frozen()}

    def vis(r):
        l = r["layer"].lower()
        if r.get("ref") and l not in layers:  # 這張圖沒有記底圖的圖層開著沒有（還沒用 CAD 存過）：照底圖自己的
            return int(r.get("was", 1))
        return int(not r.get("hid") and l not in off)

    def cells(r):
        return [
            r.get(x)
            if x not in ("norm", "vis", "parent", "extra")
            else norm(r["text"])
            if x == "norm" and r.get("text")
            else vis(r)
            if x == "vis"
            else r["parent"] + 1
            if x == "parent" and r.get("parent") is not None
            else json.dumps(r["extra"], ensure_ascii=False)
            if x == "extra" and r.get("extra")
            else None
            for x in list(SCHEMA)[1:]
        ]

    return off, cells


def patch(path, a, b, c):
    """大圖只改了幾個物件、沒有增刪的時候：複製改之前的索引，換掉那幾列，再重算單位和有幾張圖。跟整份重建的結果一樣，但快很多。
    a、b 是前後兩版，c 是比對的結果。做不到就回傳 False，什麼都不動，下次用到再整份重建。"""
    p = Path(path).resolve()
    K, known = list(c["changed"]), noted(p)
    if c["added"] or c["deleted"] or c["settings"] or not known or not still(known):
        return False
    if any(
        k not in b.at
        or not (b.units[b.at[k]].sec == "ENTITIES" or b.units[b.at[k]].home.upper().startswith("*PAPER_SPACE"))
        for k in K
    ):
        return False  # 改到圖塊裡面的，每一個插入的地方都會變
    t0, base, tmp, I, J = time.time(), CACHE / known["db"], None, None, None
    try:
        I = Index(base, p)
        if I.meta["sha"] != hashlib.sha256(a.data).hexdigest():
            return False
        rows, S = flatten((b.pick(K), openable(b) if any(b.units[b.at[k]].kind == "INSERT" for k in K) else set()))
        swap, ids = [], {}
        for k in K:
            old = I.sql("select * from obj where handle = ? and ref is null order by id", k)
            new = [i for i, r in enumerate(rows) if r["handle"] == k]
            if not new or len(old) != len(new):
                return False
            for o, i in zip(old, new):
                if (o["kind"], o["n"]) != (rows[i]["kind"], rows[i]["n"]):
                    return False
                ids[i] = o["id"]
                swap.append((o, rows[i]))
        I.db.close()
        stamp, sha = stamped(p), hashlib.sha256(b.data).hexdigest()
        db, tmp = named(p, sha, known["refs"]), base.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        shutil.copyfile(base, tmp)
        J, head = Index(tmp, p, ro=False), b.doc([])
        _, cells = writer({l.dxf.name.lower(): l for l in head.layers})
        at = J.db.execute("select rowid from big where k = 'seg'").fetchone()[0]
        with J.db.blobopen("big", "v", at) as big:
            for o, r in swap:
                q = r | {"a": o["a"], "parent": ids[r["parent"]] - 1 if r.get("parent") is not None else None}
                J.db.execute(
                    f"update obj set {', '.join(f'{x} = ?' for x in list(SCHEMA)[1:])} where id = ?",
                    [*cells(q), o["id"]],
                )
                if r["n"]:
                    big.seek(o["a"] * 32)
                    big.write(S[r["a"] : r["a"] + r["n"]].tobytes())
        J.db.execute("update meta set v = ? where k = 'sha'", (json.dumps(sha),))
        J.db.execute("update meta set v = ? where k = 'bytes'", (json.dumps(p.stat().st_size),))
        J.db.execute("update meta set v = ? where k = 'plain'", (json.dumps(len(b.data)),))
        J.db.commit()
        L = J.sql(f"select {', '.join(USED)} from obj order by id")
        for r in L:
            r["parent"] = None if r["parent"] is None else r["parent"] - 1
            r["extra"] = json.loads(r["extra"]) if r["extra"] else None
        extra = scan(J, L, J.seg, head) | {"seconds": round(time.time() - t0, 2)}
        J.db.executemany(
            "insert or replace into meta values(?, ?)",
            [(k, json.dumps(v, ensure_ascii=False)) for k, v in extra.items()],
        )
        J.db.commit()
        J.db.close()
        settle(tmp, db)
        remember(p, stamp, db, known["refs"])
        if db != base and base.stat().st_size > CAP / 3:  # 一份就一百多 MB，舊的不留
            gone(base)
        return True
    except (OSError, ValueError, KeyError, TypeError, IndexError, sqlite3.Error):
        return False
    finally:
        for x in (I, J):  # 沒關的話，Windows 上刪不掉
            if x:
                x.db.close()
        if tmp:
            gone(tmp)


USED = "handle space ref kind layer parent a n x y x0 y0 x1 y1 h r val text extra".split()  # scan 用到的欄位


def scan(I, rows, S, head):
    """單位、有幾張圖、每張在哪。沿用底圖判讀的方法。"""
    import base_map as bm, pages
    from flat import Bag

    B = Bag()
    M = [r for r in rows if r["space"] == "Model" and not r.get("ref")]
    B.txt = [
        (r["layer"], r["x"], r["y"], r.get("h") or 0, r["text"], r["handle"])
        for r in M
        if r["kind"] in ("TEXT", "MTEXT", "ATTRIB") and r.get("text")
    ]
    B.arc = [
        (r["layer"], r["r"], (r["extra"]["到"] - r["extra"]["從"]) % 360, r["x"], r["y"])
        for r in M
        if r["kind"] == "ARC" and r.get("r")
    ]
    A = np.array([(r["a"], r["n"]) for r in M if r["n"] and r["kind"] not in WORD], int).reshape(-1, 2)
    E = S[
        np.repeat(A[:, 0] - (np.cumsum(A[:, 1]) - A[:, 1]), A[:, 1]) + np.arange(A[:, 1].sum())
    ]  # 這些物件的線，照順序接起來
    out = {}
    views = defaultdict(list)
    for i, r in enumerate(rows, 1):
        if r["kind"] == "VIEWPORT":
            views[r["space"]].append({"id": i, "box": [r["x0"], r["y0"], r["x1"], r["y1"]], **r["extra"]})
    busy = {r["space"] for r in rows if r["kind"] != "VIEWPORT"}
    sheets = []
    for n in I.meta["layouts"]:
        if pages.used(n in busy, [1 / v["scale"] for v in views[n] if v["scale"]]):
            mm = pages.mm(head.paperspace(n).dxf)
            x, y, w, h = pages.paper(head.paperspace(n).dxf)
            sheets.append(
                {
                    "name": n,
                    "space": n,
                    "box": [x / mm, y / mm, (x + w) / mm, (y + h) / mm],
                    "views": views[n],
                    "mm": mm,
                }
            )
    seen = []  # 圖紙上的視埠看到模型的哪裡。視埠轉過的（把斜的基地轉正），中心和外框都要轉回去
    for s in sheets:
        for v in s["views"]:
            h = v["view_height"] / 2
            w = h * v["size"][0] / max(v["size"][1], 1e-9)
            c, q = math.cos(t := math.radians(v["twist"])), math.sin(t)
            (x, y), (w, h) = v["center"], (abs(w * c) + abs(h * q), abs(w * q) + abs(h * c))
            x, y = v["target"][0] + x * c + y * q, v["target"][1] + y * c - x * q
            seen.append((x - w, y - h, x + w, y + h))
    X = np.array([(r["x0"], r["y0"], r["x1"], r["y1"]) for r in M if r.get("x0") is not None], float).reshape(-1, 4)
    hits = lambda q: bool(((X[:, 0] < q[2]) & (X[:, 2] > q[0]) & (X[:, 1] < q[3]) & (X[:, 3] > q[1])).any())
    out["idle"] = []  # 有圖框，但視埠什麼都沒照到的圖紙：圖都在模型空間，那幾張是以前留下來的，不算一張圖
    dims = {r["space"] for r in rows if r["kind"] == "DIMENSION"}  # 圖直接畫在圖紙上的、底圖沒附所以模型是空的，不算
    tilt = any(v.get("tilt") for s in sheets for v in s["views"])  # 3D 斜著看的，算不出照到哪裡，不敢說是空的
    if len(X) and seen and dims == {"Model"} and not tilt and not any(map(hits, seen)):
        out["idle"], seen = [s["name"] for s in sheets if s["views"]], []
        sheets = [s for s in sheets if not s["views"]]
    own = own_frames(I.path)
    if len(E) >= 5:

        class Doc:  # 判斷單位只需要檔頭和標註的長度
            header = head.header

            @staticmethod
            def modelspace():
                return Doc

            @staticmethod
            def query(_):
                return [
                    type(
                        "D", (), {"dimtype": 0, "said": r["text"] or "", "get_measurement": (lambda s, v=r["val"]: v)}
                    )()
                    for r in M
                    if r["kind"] == "DIMENSION" and r.get("val")
                ]

        C = Counter(round(v["scale"] * s["mm"], 6) for s in sheets for v in s["views"])
        u, _, clue, grid = bm.units(Doc, B, E, C.most_common(1)[0][0] if C else 0)
        box = [
            (r["x0"], r["y0"], r["x1"], r["y1"]) if r.get("x0") is not None else (r["x"], r["y"]) * 2
            for r in M
            if r["kind"] in ("TEXT", "MTEXT", "ATTRIB") and r.get("text")
        ]
        parts, far, lost = bm.sheets(E, B.txt, box, own) if len(E) >= 20 or own else ([], 0, 0)
        said = Doc.header.get("$INSUNITS", 0)
        page = bm.plotted(said, E, [t[3] for t in B.txt if t[3] > 0], [t[4] for t in B.txt])
        page = page if u == (1 if said == 1 else 4) and not C else ""
    else:
        u, clue, grid, parts, far, page = head.header.get("$INSUNITS", 0), [], False, [], 0, ""
    saw = bm.UNIT.get(u, ("不知道", 1))[0]
    if not parts and not sheets and (L := [r for r in M if r.get("x0") is not None]):  # 東西很少的小圖：整個檔就是一張
        P = np.array([[r["x0"], r["y0"], r["x1"], r["y1"]] for r in L], float)
        if (hi := P[:, 2:].max(0)).tolist() != (lo := P[:, :2].min(0)).tolist():
            parts = [(len(L), lo, hi, [], False)]
    if by := forced(I.path):  # 看過圖的人或模型說了算
        u, page = by, ""
        clue = [f"單位是指定的，程式自己看是{saw}"]
    name, k = bm.UNIT.get(u, ("不知道", 1))
    said = bm.UNIT.get(head.header.get("$INSUNITS", 0), ("",))[0]  # 檔案自己寫的單位，可能跟判斷的不一樣
    out |= {
        "unit": name,
        "unit_said": said,
        "k": k,
        "why_unit": clue,
        "grid": grid,
        "far": far,
        "page": page,
        "unit_saw": saw if by else "",
    }
    W = [r for r in M if r["kind"] in ("TEXT", "MTEXT", "ATTRIB") and r.get("text") and r.get("x") is not None]

    XY = np.array([(r["x"], r["y"]) for r in W], float).reshape(-1, 2).T.copy()

    def fit(part):  # 這一塊像哪一種紙、什麼比例
        _, (x0, y0), (x1, y1), _, framed = part
        t = [W[i] for i in bm.inside(*XY, (x0, y0), (x1, y1)).nonzero()[0]]
        return pages.guess(
            (x1 - x0) * k,
            (y1 - y0) * k,
            [r["text"] for r in t],
            [r["h"] * k for r in t if r.get("h")],
            framed,
            u in (1, 2),
        )

    fits = [fit(p) for p in parts]
    if odd := [
        i for i, (p, g) in enumerate(zip(parts, fits)) if p[4] == 1 and not g["paper"]
    ]:  # 長寬像紙的框，對不上任何一種紙：那是房子的外牆，旁邊的說明也是它的。人自己框的照用
        near = np.array(
            [[r["x0"], r["y0"], r["x1"], r["y1"]] for r in M if r.get("x0") is not None and r.get("parent") is None],
            float,
        )
        more = bm.grow([(*p[:4], i not in odd and p[4]) for i, p in enumerate(parts)], near)
        for i in odd:
            if (more[i][1] != parts[i][1]).any() or (more[i][2] != parts[i][2]).any():
                parts[i] = more[i]
                fits[i] = fit(parts[i])
    for i, ((_, (x0, y0), (x1, y1), T, framed), g) in enumerate(zip(parts, fits), 1):
        part = [
            (min(x1, q[2]) - max(x0, q[0])) * (min(y1, q[3]) - max(y0, q[1]))
            for q in seen
            if q[0] < x1 and q[2] > x0 and q[1] < y1 and q[3] > y0
        ]
        if seen and framed != 2 and (not g["paper"] or sum(part) > 0.2 * (x1 - x0) * (y1 - y0)):
            continue  # 圖紙的視埠有照到模型的檔，只補視埠沒照到的圖框
        sheets.append(
            {
                "name": f"第 {i} 塊",
                "space": "Model",
                "box": [float(v) for v in (x0, y0, x1, y1)],
                "title": T,
                "views": [],
                **g,
            }
        )
    if not seen:
        out["unseen"] = bm.unseen([(r["x"], r["y"], r["text"]) for r in W], parts)
    out["sheets"] = sheets
    if u == 4 and not page and (F := [s for s in sheets if s["space"] == "Model"]) and all(s["scale"] == 1 for s in F):
        out["page"] = F[0]["paper"]  # 好幾張並排，每一張都是照紙的大小畫的
    out["grid_rows"] = bubbles(rows, S)
    K, T = defaultdict(Counter), defaultdict(list)
    for r in rows:
        if r.get("parent") is None or r["kind"] != "ATTRIB":
            K[r["layer"]][r["kind"]] += 1
        if r.get("text") and r["kind"] in (*WORD, "MULTILEADER") and len(T[r["layer"]]) < 300:
            T[r["layer"]].append(r["text"][:60])
    out["stats"] = {
        l: {"kinds": dict(c.most_common()), "texts": T[l]}
        for l, c in sorted(K.items(), key=lambda x: -sum(x[1].values()))
    }
    P = [(r["x0"], r["y0"], r["x1"], r["y1"]) for r in rows if r["space"] == "Model" and r.get("x0") is not None]
    A = np.array(P) if P else np.zeros((1, 4))
    out["extent"] = [float(v) for p in bm.span(A[:, :2], A[:, 2:]) for v in p]
    return out


def bubbles(rows, S):
    """軸號：圓圈裡一兩個字，排成一排。橫著排的是直的軸線（V），直著排的是橫的軸線（H）。回傳 [{dir, at, ticks: [(位置, 名字)]}]"""
    from scipy.spatial import cKDTree

    T = [
        r
        for r in rows
        if r["space"] == "Model"
        and r["kind"] in ("TEXT", "MTEXT", "ATTRIB")
        and r.get("text")
        and r.get("h")
        and r.get("x0") is not None
        and re.fullmatch(r"(?:[A-Z]{1,2}|[A-Z]?\d{1,2})'{0,2}", unicodedata.normalize("NFKC", r["text"]).strip())
    ]
    C = [r for r in rows if r["space"] == "Model" and r["kind"] == "CIRCLE" and r.get("r")]
    got = []
    tree = cKDTree([(r["x"], r["y"]) for r in C]) if C else None
    for r in T:
        x, y, h = (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2, r["h"]
        if tree is not None:
            d, i = tree.query((x, y))
            if d < 0.7 * C[i]["r"] and 0.6 * h < C[i]["r"] < 5 * h:
                got.append((C[i]["x"], C[i]["y"], C[i]["r"], r["text"].strip()))
                continue
        p = (
            rows[r["parent"]] if r.get("parent") is not None else None
        )  # 圓圈包在圖塊裡，圖塊沒拆開：看它的線是不是繞成一圈
        if p and p["n"] >= 12:
            G = S[p["a"] : p["a"] + p["n"]]
            R = np.hypot(G[:, 0] - x, G[:, 1] - y)
            m = np.median(R)
            if 0.6 * h < m < 5 * h and (abs(R - m) < 0.35 * m).mean() > 0.7:
                got.append((x, y, m, r["text"].strip()))
    out = []
    P = np.array([g[:3] for g in got]) if got else np.zeros((0, 3))
    for d, a, b in (("V", 1, 0), ("H", 0, 1)):  # a：排成一排時一樣的那個坐標
        left = set(range(len(got)))
        for i in range(len(got)):
            if i not in left:
                continue
            k = [j for j in left if abs(P[j, a] - P[i, a]) < 0.6 * P[i, 2] and abs(P[j, 2] - P[i, 2]) < 0.2 * P[i, 2]]
            t = {}
            for j in sorted(k, key=lambda j: P[j, b]):
                t.setdefault(got[j][3], round(float(P[j, b]), 4))
            if len(t) >= 3:
                out.append({"dir": d, "at": round(float(P[i, a]), 4), "ticks": sorted((v, n) for n, v in t.items())})
                left -= set(k)
    return out
