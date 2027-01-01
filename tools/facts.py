"""一個物件「實際畫出來是什麼樣子」，用來比兩版圖。
CAD 存檔會重算插入點、補預設值、把角度寫成方向，畫面卻一樣。2026-12-28 讓真的 CAD 開我們四套圖，什麼都沒改就另存，照檔案怎麼寫去比，會說有 318～615 個物件變了。這裡先換成同一種寫法再比，剩下的才是真的改過。

    a = look(物件)              # {屬性: 值}，已經拿掉預設值和看不出來的
    differ(a, b)                # [(屬性, 前, 後)]，空的就是看起來一樣
    say(differ(a, b))           # 給人看的一句話

不比的都列在 SAFE，並寫為什麼；沒列的只要有變就會報，寧可多報。"""

import difflib, math, re
import numpy as np
from ezdxf.math import bulge_to_arc
from handoff_check import unknown

SAFE = {
    # 身分和歸屬，不是畫面
    "handle",
    "owner",
    "paperspace",
    "image_def_handle",
    "image_def_reactor_handle",
    "annotation_handle",
    "shade_plot_handle",
    "ucs_handle",
    "base_ucs_handle",
    "ref_vp_object_1",
    "ref_vp_object_2",
    "ref_vp_object_3",
    "ref_vp_object_4",
    "style_handle",
    # CAD 存檔時自己算的，或只是在數後面有幾筆
    "actual_measurement",
    "unknown1",
    "version",
    "class_version",
    "attribs_follow",
    "count",
    "n_seed_points",
    "n_control_points",
    "n_fit_points",
    "n_knots",
    "count_boundary_points",
    "rect_width",
    "rect_height",
    "defined_height",
    "text_direction",
    "text_width",
    "text_height",
    "hookline_direction",
    "has_hookline",
    "pixel_size",
    "associative",
    "leader_offset_block_ref",
    "leader_offset_annotation_placement",
    "property_override_flags",
    "text_IPE_align",
    "is_annotative",
    # 3D 顯示和材質，平面圖印不出來
    "material_handle",
    "visualstyle_handle",
    "visual_style_handle",
    "plotstyle_handle",
    "plotstyle_enum",
    "shadow_mode",
    "proxy_graphic",
    "default_lighting_flag",
    "default_lighting_type",
    "ambient_light_color_1",
    "ambient_light_color_2",
    "ambient_light_color_3",
    "view_brightness",
    "view_contrast",
    "background_handle",
    "sun_handle",
    "render_mode",
    "shade_plot_mode",
    "perspective_lens_length",
    "front_clip_plane_z_value",
    "back_clip_plane_z_value",
    # 畫圖時的輔助，不會印出來
    "status",
    "id",
    "snap_base_point",
    "snap_spacing",
    "snap_angle",
    "grid_spacing",
    "grid_frequency",
    "circle_zoom",
    "ucs_icon",
    "ucs_per_viewport",
    "ucs_origin",
    "ucs_x_axis",
    "ucs_y_axis",
    "ucs_ortho_type",
    "elevation_ucs",
    "color_name",
    "bg_fill_color_name",
    "bg_fill_transparency",
    "dimfit",
    "dimjogang",
    "block_color",
}
NAMES = {"layer", "linetype", "style", "dimstyle", "name", "pattern_name", "tag"}  # AutoCAD 的名稱不分大小寫
ZH = {
    "layer": "圖層",
    "color": "顏色",
    "true_color": "顏色",
    "linetype": "線型",
    "ltscale": "線型比例",
    "lineweight": "線寬",
    "invisible": "隱藏",
    "text": "文字",
    "height": "高",
    "char_height": "字高",
    "insert": "位置",
    "center": "中心",
    "radius": "半徑",
    "start": "起點",
    "end": "終點",
    "start_angle": "起始角",
    "end_angle": "結束角",
    "name": "圖塊",
    "style": "字型",
    "dimstyle": "標註樣式",
    "width": "寬",
    "attachment_point": "對齊",
    "defpoint": "標註點",
    "defpoint2": "標註點 1",
    "defpoint3": "標註點 2",
    "xscale": "X 比例",
    "yscale": "Y 比例",
    "view_center_point": "視埠中心",
    "view_height": "視埠範圍",
    "view_twist_angle": "視埠轉角",
    "pattern_scale": "填充比例",
    "pattern_name": "填充圖樣",
    "line_spacing_style": "行距方式",
    "line_spacing_factor": "行距",
    "location": "位置",
    "angle": "角度",
    "text_midpoint": "標註文字的位置",
}
XYZ = {
    "insert",
    "start",
    "end",
    "center",
    "location",
    "defpoint",
    "defpoint2",
    "defpoint3",
    "defpoint4",
    "text_midpoint",
    "點",
    "控制點",
    "位置",
    "引線",
    "字的位置",
    "vtx0",
    "vtx1",
    "vtx2",
    "vtx3",
}


class Ring(tuple):
    """填充的邊界。寫法不同不等於形狀變了：換一個起點、反過來走、頭尾各寫一次、多切一刀、用聚合線還是一段一段的線和弧寫，畫出來都一樣。
    2027-01-02 有人拿 AutoCAD 另存的兩份來比，我們說 14 個填充邊界變了，量出來形狀一點都沒差。所以寫法不同的，再比線和弧的位置。"""

    src = ()  # 原本的邊界，要比形狀的時候才拆

    def __reduce__(s):  # 傳給別的程序時只帶寫法
        return Ring, (tuple(s),)

    def pieces(s):
        """拆成直線 [(x0, y0, x1, y1)] 和圓弧 [(圓心 x, y, 半徑, 起始角, 轉幾度)]。有橢圓或曲線的是 None，只照寫法比。"""
        L, C = [], []
        for b in s.src:
            if hasattr(b, "vertices"):
                V = [tuple(map(float, v)) for v in b.vertices]
                for (x0, y0, k), (x1, y1, _) in zip(V, V[1:] + V[:1]):
                    if abs(k) > 1e-9 and math.dist((x0, y0), (x1, y1)) > 1e-9:
                        o, a, z, r = bulge_to_arc((x0, y0), (x1, y1), k)
                        C.append((o.x, o.y, r, math.degrees(a), math.degrees(z - a) % 360))
                    else:
                        L.append((x0, y0, x1, y1))
                continue
            for g in b.edges:
                if type(g).__name__ == "LineEdge":
                    L.append((g.start[0], g.start[1], g.end[0], g.end[1]))
                elif type(g).__name__ == "ArcEdge":  # ezdxf 一律照逆時針存
                    C.append(
                        (
                            g.center[0],
                            g.center[1],
                            g.radius,
                            g.start_angle,
                            (g.end_angle - g.start_angle) % 360 or 360.0,
                        )
                    )
                else:
                    return None
        return np.array(L, float).reshape(-1, 4), np.array(C, float).reshape(-1, 5)

    def like(s, o, tol=2e-4):
        """形狀一不一樣：每一段的兩端和中間，都落在對方的線上，反過來也是；總長也一樣。"""
        if not s.src or len(s.src) != len(o.src) or (a := s.pieces()) is None or (b := o.pieces()) is None:
            return False
        long = lambda q: (
            np.hypot(q[0][:, 2] - q[0][:, 0], q[0][:, 3] - q[0][:, 1]).sum() + np.radians(q[1][:, 4]).dot(q[1][:, 2])
        )
        slack = 2 * tol * max(len(a[0]) + len(a[1]), len(b[0]) + len(b[1]))
        return abs(long(a) - long(b)) <= slack and on(a, b, tol) and on(b, a, tol)


def on(a, b, tol):
    """a 的每一段，兩端和中間三個地方都落在 b 的線或弧上。"""
    import shapely

    t = np.linspace(0, 1, 5)[:, None]
    (L, C), (M, D) = a, b
    w = np.radians(C[:, 3] + t * C[:, 4])
    X = np.concatenate([(L[:, 0] + t * (L[:, 2] - L[:, 0])).ravel(), (C[:, 0] + C[:, 2] * np.cos(w)).ravel()])
    Y = np.concatenate([(L[:, 1] + t * (L[:, 3] - L[:, 1])).ravel(), (C[:, 1] + C[:, 2] * np.sin(w)).ravel()])
    hit = np.zeros(len(X), bool)
    if len(M):
        m = shapely.multilinestrings(shapely.linestrings(M.reshape(-1, 2, 2)))
        shapely.prepare(m)
        hit |= shapely.dwithin(m, shapely.points(X, Y), tol)
    for x, y, r, s, turned in D:
        near = abs(np.hypot(X - x, Y - y) - r) <= tol
        ahead = (np.degrees(np.arctan2(Y - y, X - x)) - s + 1e-3) % 360  # 角度放寬千分之一度，端點才不會差在進位
        hit |= near & (ahead <= turned + 2e-3)
    return bool(hit.all())


def flat(v):
    return v.lower() if isinstance(v, str) else v


def tidy(v):
    if isinstance(v, (int, float, str)):
        return float(v) if isinstance(v, float) else v  # numpy 的數字也換成一般的
    if hasattr(v, "x") and hasattr(v, "y"):
        return tuple(float(c) for c in v)  # ezdxf 的點
    return tuple(tidy(x) for x in v) if isinstance(v, (list, tuple)) or hasattr(v, "tolist") else v


class Any:
    """這一邊沒寫，跟什麼都算一樣。"""

    def __repr__(s):
        return "（沒寫）"


ANY = Any()


def zero(v):
    return v in (None, "", 0, 0.0) or isinstance(v, (tuple, list)) and all(zero(x) for x in v)


def same(x, y, tol=2e-4):
    """差 0.0002 以內算一樣（各家寫小數的位數不同）；沒寫等於 0；平面的點和 z=0 的點一樣。"""
    if x is ANY or y is ANY:
        return True
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        return abs(x - y) <= tol
    if zero(x) and zero(y):
        return True
    if isinstance(x, Ring) and isinstance(y, Ring):
        return same(tuple(x), tuple(y), tol) or x.like(y, tol)
    if isinstance(x, (list, tuple)) and isinstance(y, (list, tuple)):
        if len(x) != len(y):
            n = max(len(x), len(y))
            return (
                n <= 3
                and all(isinstance(v, (int, float)) for v in (*x, *y))
                and same((*x, *[0] * (n - len(x))), (*y, *[0] * (n - len(y))), tol)
            )
        return all(same(a, b, tol) for a, b in zip(x, y))
    if isinstance(x, dict) and isinstance(y, dict):
        return all(same(x.get(k), y.get(k), tol) for k in {*x, *y})
    return x == y


def letters(s):
    """定位字元有兩種寫法（^I 和真的 Tab），^ 後面的空白是跳脫用的。"""
    return re.sub(r"\^ *", "^", s.replace("^I", "\t").replace("^J", "\n")) if "^" in s else s


def turn(a):
    a = round((a or 0) % 360, 3)
    return 0.0 if a >= 359.9995 else a


def color(v):
    """引線的顏色有好幾種寫法。"""
    v = (v or 0) & 0xFFFFFFFF
    k = v >> 24
    return {0xC0: "隨圖層", 0xC1: "隨圖塊"}.get(k, v & 0xFFFF if k == 0xC3 else v)


def named(doc, h):
    """編號指到的東西叫什麼。另存、貼到別的檔時編號會換，看名字才知道是不是同一個。沒指到東西是 None。"""
    q = doc.entitydb.get(h) if doc and h else None
    if q is None:
        return None
    return next((flat(q.dxf.get(k)) for k in ("name", "filename") if q.dxf.hasattr(k)), q.dxftype())


def plain(e, skip=()):
    """有寫、而且跟預設值不同的屬性。"""
    x = {}
    for k, v in e.dxfattribs().items():
        if k in SAFE or k in skip:
            continue
        v = tidy(v)
        dv = tidy(e.dxf.dxf_default_value(k)) if e.dxf.is_supported(k) else None
        if k in NAMES:
            v, dv = flat(v), flat(dv)  # 沒寫字型，跟寫了 STANDARD 是同一件事
        elif k.endswith("_handle"):
            v, dv = named(e.doc, v), None
        elif isinstance(v, str) and k != "text" and k != "text_string":
            v = v.strip()
        if not (same(v, dv) or dv is None and zero(v)):
            x[k] = v
    if tuple(x.get("extrusion", ())) == (0.0, 0.0, 1.0):
        del x["extrusion"]
    if x.get("linetype") == "bylayer":
        del x["linetype"]
    if x.get("transparency") in (0, 0x20000FF, 0x1000000):
        del x["transparency"]
    if x.get("line_spacing_factor") == 1:
        del x["line_spacing_factor"]
    if "true_color" in x:
        x.pop("color", None)  # 有真彩色時，色號只是備用
    return x


def look(e):
    t = e.dxftype()
    d = e.dxf
    if unknown(e):
        return {
            "內容": tuple(
                (c, round(v, 4) if isinstance(v, float) else str(v))
                for s in getattr(e, "xtags", e).subclasses
                for c, v in s
                if c not in (5, 330, 360, 102, 105)
            )
            if hasattr(getattr(e, "xtags", None), "subclasses")
            else str(e.dxfattribs())
        }
    if t == "VIEWPORT" and d.get("id") == 1:
        return {}  # 圖紙自己的畫面：記的是他放大到哪裡，不會印出來。看一看再存檔就會變，不算改圖
    x = plain(e)
    if isinstance(x.get("text"), str):
        x["text"] = letters(x["text"])
    if t in ("TEXT", "ATTRIB", "ATTDEF"):  # 不是靠左下的字，插入點是 CAD 自己算的，真正定位的是對齊點
        h, v = d.get("halign", 0), d.get("valign", 0)
        if (h, v) != (0, 0) and h not in (3, 5) and d.hasattr("align_point"):
            x["insert"] = tidy(d.align_point)
            x.pop("align_point", None)
        elif (h, v) == (0, 0):
            x.pop("align_point", None)
        x["角度"] = turn(x.pop("rotation", 0))
        for k in ("lock_position", "field_length", "attribute_type"):
            x.pop(k, None)
    elif t == "MTEXT":
        x["角度"] = turn(e.get_rotation())
        x.pop("rotation", None)
        x["text"] = letters(e.text)
        fill = d.get("bg_fill", 0) & 19
        if not fill:
            for k in ("bg_fill", "box_fill_scale", "bg_fill_color", "bg_fill_true_color"):
                x.pop(k, None)
        elif fill & 2:
            x.pop("bg_fill_color", None)  # 用底色，寫的顏色沒有用
        if x.get("flow_direction") in (1, 5):
            del x["flow_direction"]
    elif t == "INSERT":
        x["角度"] = turn(x.pop("rotation", 0))
        A = {}
        for a in e.attribs:
            for k, v in look(a).items():
                A[f"{a.dxf.tag}.{k}" if k != "text" else a.dxf.tag] = v
        if A:
            x["屬性"] = A
    elif t == "LWPOLYLINE":
        x["點"] = tuple(tidy(p) for p in e.get_points("xyseb"))
        x["封閉"] = bool(e.closed)
        x.pop("flags", None)
    elif t == "POLYLINE":
        x["點"] = tuple((*tidy(v.dxf.location), v.dxf.get("bulge", 0)) for v in e.vertices)
        x["封閉"] = bool(e.is_closed)
    elif t == "SPLINE":  # 只給通過點的曲線，控制點由 CAD 自己算，算過的才會寫出來
        x["通過點"] = tuple(tidy(p) for p in e.fit_points)
        bare = len(e.fit_points) and not len(e.control_points)
        x["控制點"] = ANY if bare else tuple(tidy(p) for p in e.control_points)
        x["節點"] = ANY if bare else tuple(e.knots)
        x["flags"] = d.get("flags", 0) & 7
    elif t == "LEADER":
        x["點"] = tuple(tidy(p) for p in e.vertices)
        x["樣式覆寫"] = style_of(e)
    elif t == "HATCH" or t == "MPOLYGON":
        x["邊界"] = Ring(
            tuple(tuple(map(float, v)) for v in p.vertices)
            if hasattr(p, "vertices")
            else tuple(
                (
                    type(g).__name__,
                    *(
                        tidy(getattr(g, k))
                        for k in (
                            "start",
                            "end",
                            "center",
                            "radius",
                            "start_angle",
                            "end_angle",
                            "major_axis",
                            "ratio",
                            "control_points",
                        )
                        if hasattr(g, k)
                    ),
                )
                for g in p.edges
            )
            for p in e.paths
        )
        x["邊界"].src = tuple(e.paths)
        x["圖樣"] = (
            tuple(
                (turn(l.angle), tidy(l.base_point), tidy(l.offset), tuple(l.dash_length_items)) for l in e.pattern.lines
            )
            if e.pattern and not d.get("solid_fill", 0)
            else ()
        )
    elif t == "DIMENSION":
        x["種類"] = e.dimtype
        x.pop("dimtype", None)
        x.pop("geometry", None)
        x["樣式覆寫"] = style_of(e)
        for k in ("angle", "text_rotation", "horizontal_direction"):  # -1° 和 359° 是同一個方向
            if k in x:
                x[k] = turn(x[k])
        doc = e.doc
        b = d.get("geometry")
        if doc and b and b in doc.blocks:
            x["畫面"] = tuple(
                sorted((str(sorted((k, str(rough(v))) for k, v in look(q).items())) for q in doc.blocks[b]))
            )
        if x.get("text") == "<>":
            del x["text"]
    elif t == "MULTILEADER":
        c = e.context
        m = c.mtext
        name = lambda h: named(e.doc, h)
        x["引線"] = tuple(
            (tuple(tuple(tidy(v) for v in l.vertices) for l in r.lines), tidy(r.last_leader_point)) for r in c.leaders
        )
        x.pop("scale", None)
        x |= {
            "字高": c.char_height,
            "箭頭大小": c.arrow_head_size,
            "字和線的間距": c.landing_gap_size,
            "平台長": tuple(r.dogleg_length if r.has_dogleg_vector else 0.0 for r in c.leaders),
            "線的顏色": tuple(color(l.color) for r in c.leaders for l in r.lines),
        }
        for k in ("text_color", "leader_line_color"):
            x[k] = color(d.get(k))
        if m:
            x |= {
                "text": letters(m.default_content),
                "字的位置": tidy(m.insert),
                "角度": turn(math.degrees(m.rotation or 0)),
                "字的顏色": color(m.color),
                "遮罩": bool(m.has_bg_fill),
                "行距方式": m.line_spacing_style,
                "行距": round(m.line_spacing_factor or 1, 3),
                "寬": m.width,
                "對齊": m.alignment,
                "字的字型": name(m.style_handle),
                "遮罩邊": m.bg_scale_factor if m.has_bg_fill else None,
                "遮罩顏色": color(m.bg_color) if m.has_bg_fill and not m.use_window_bg_color else None,
            }
        if c.block:
            q = c.block
            x |= {
                "圖塊": name(q.block_record_handle),
                "圖塊位置": tidy(q.insert),
                "圖塊比例": tidy(q.scale),
                "圖塊角度": turn(math.degrees(q.rotation or 0)),
                "圖塊的字": tuple(a.text for a in e.block_attribs),
            }
    elif t == "VIEWPORT":
        x["flags"] = d.get("flags", 0) & ~(32768 | 512 | 1024 | 2048 | 4096 | 8192 | 32 | 64 | 128)
        x["凍結圖層"] = tuple(
            sorted(str(n).lower() for n in e.frozen_layers)
        )  # 32768 只是「一直啟用」，其他是座標圖示和格線
    elif t in ("ARC", "ELLIPSE", "CIRCLE"):
        for k in ("start_angle", "end_angle"):
            if d.hasattr(k):
                x[k] = turn(d.get(k))
    return x


def rough(v):
    """進位的界線挪到圖上不會剛好出現的地方，1.2345 這種才不會一邊進、一邊捨。"""
    return (
        round(v + 0.000137, 3) + 0.0
        if isinstance(v, float)
        else tuple(rough(x) for x in v)
        if isinstance(v, tuple)
        else v
    )


def style_of(e):
    try:
        return {
            k: color(v) if k.startswith("dimclr") else flat(tidy(v))
            for k, v in e.override().dimstyle_attribs.items()
            if not k.endswith("_handle")
        }
    except Exception:
        return {}


def lost(p, q):
    """一邊沒寫、一邊寫 0。plain() 已經把跟預設一樣的拿掉了，留下來的 0 就是真的設成 0（線寬 0 不是隨圖層）。"""
    return (
        (p is None) != (q is None)
        and isinstance(q if p is None else p, (int, float))
        and not isinstance(q if p is None else p, bool)
    )


def differ(a, b):
    """兩個 look() 差在哪。整個搬動的合成一條「移動」。"""
    out = []
    v = shift(a, b)
    for k in dict.fromkeys((*a, *b)):
        p, q = a.get(k), b.get(k)
        if v and k in XYZ:
            continue
        if isinstance(p, dict) or isinstance(q, dict):
            p, q = p or {}, q or {}
            out += [
                (f"{s}", p.get(s), q.get(s))
                for s in dict.fromkeys((*p, *q))
                if not same(p.get(s), q.get(s)) or lost(p.get(s), q.get(s))
            ]
        elif not same(p, q) or lost(p, q):
            out.append((ZH.get(k, k), p, q))
    return ([("移動", (0, 0), v)] if v else []) + out


def dots(v):
    """一串點攤成 [(x, y)]。"""
    if isinstance(v, tuple) and v and all(isinstance(x, (int, float)) for x in v):
        return [v[:2]] if len(v) > 1 else []
    return [p for x in v for p in dots(x)] if isinstance(v, tuple) else []


def shift(a, b):
    """所有的點都平移同一個量，就回傳那個量。"""
    P, Q = ([p for k in o if k in XYZ for p in dots(o[k])] for o in (a, b))
    if not P or len(P) != len(Q) or {k for k in a if k in XYZ} != {k for k in b if k in XYZ}:
        return None
    dx, dy = Q[0][0] - P[0][0], Q[0][1] - P[0][1]
    return (
        (round(dx, 4), round(dy, 4))
        if (abs(dx) > 2e-4 or abs(dy) > 2e-4)
        and all(abs(q[0] - p[0] - dx) < 4e-4 and abs(q[1] - p[1] - dy) < 4e-4 for p, q in zip(P, Q))
        else None
    )


def apart(a, b, most=70):
    """兩段字差在哪：[(前面幾個字, 舊的, 新的)]。整段說明只改一句，要拿得出那一句，不能只給開頭。離得近的算一處，一句話才不會碎掉。"""
    A, B = (re.findall(r"[φ⌀∅Ø]?\d+(?:[.,]\d+)*|[A-Za-z]+|\s+|\S", v) for v in (a, b))
    G = []
    for o, i, j, k, l in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
        if o == "equal":
            continue
        if G and i - G[-1][1] <= 4:
            G[-1][1], G[-1][3] = j, l
        else:
            G.append([i, j, k, l])
    cut = lambda s: s if len(s) <= most else s[: most - 1] + "…"
    return [
        (("…" if i > 8 else "") + "".join(A[max(0, i - 8) : i]), cut("".join(A[i:j])), cut("".join(B[k:l])))
        for i, j, k, l in G
    ]


def bent(p, q):
    """一串點是怎麼動的：「2 個點往下 0.02」。只說「形狀變了」，看的人不知道要看哪裡。點沒有動（寬度、弧度變了）就回傳空的。"""
    P, Q = dots(p), dots(q)
    if len(P) != len(Q):
        return f"{len(P)} 個點變成 {len(Q)} 個" if P and Q else ""
    V = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(P, Q) if math.dist(a, b) > 2e-4]
    if not V:
        return ""
    x, y = far = max(V, key=lambda v: math.hypot(*v))
    way = "、".join(
        f"往{w} {show(round(abs(d), 4))}"
        for d, w in ((x, "右" if x > 0 else "左"), (y, "上" if y > 0 else "下"))
        if abs(d) > 2e-4
    )
    one = all(math.dist(v, far) < 4e-4 for v in V)
    return f"{len(V)} 個點{way}" if one else f"{len(V)} 個點動了，最多的{way}"


def show(v):
    if v is None:
        return "沒有"
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, float):
        return f"{v:.4f}".rstrip("0").rstrip(".")
    if isinstance(v, tuple):
        return (
            "(" + ", ".join(show(x) for x in v[:3]) + ")"
            if len(v) <= 3 and all(isinstance(x, (int, float)) for x in v)
            else f"{len(v)} 項"
        )
    s = str(v).replace("\\P", " / ").replace("\n", " / ")
    return f"「{s if len(s) < 60 else s[:57] + '…'}」"


def say(D):
    """[(屬性, 前, 後)] → 一句話。標註先說印的數字變成多少。"""
    out = []
    seen = lambda v: re.findall(r"\('text', '(.*?)'\)", " ".join(map(str, v if isinstance(v, tuple) else (v,))))
    for k, p, q in D:
        if k == "畫面" and len(a := seen(p)) == len(b := seen(q)) == 1 and a != b:
            out.append(f"印的數字 {show(a[0])} → {show(b[0])}")
    for k, p, q in D[:6]:
        if k == "畫面" and out:
            continue
        if k == "移動":
            out.append(f"移動 {show(q)}")
        elif (
            k in ("畫面", "圖樣", "邊界", "點", "控制點", "引線", "節點", "內容") or isinstance(p, tuple) and len(p) > 3
        ):
            how = bent(p, q) if k in ("點", "邊界", "引線") else ""
            out.append(
                {"點": "形狀變了", "邊界": "邊界變了", "畫面": "標註的畫面變了", "引線": "引線的線變了"}.get(
                    k, f"{k}變了"
                )
                + (f"（{how}）" if how else "")
            )
        elif isinstance(p, str) and isinstance(q, str) and (x := show(p), y := show(q)) and "…」" in x + y:
            L = apart(*(re.sub(r"\\P|\n", " ", v) for v in (p, q)))  # 太長，會被截掉：只講不一樣的那幾處
            out.append(
                f"{k} "
                + "、".join(f"「{h}{x}」 → 「{h}{y}」" for h, x, y in L[:4])
                + (f"、還有 {len(L) - 4} 處" if len(L) > 4 else "")
            )
        else:
            out.append(f"{k} {show(p)} → {show(q)}")
    return "；".join(out) + ("…" if len(D) > 6 else "")
