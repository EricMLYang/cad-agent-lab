"""交接檢查：這個 DXF 交給用 AutoCAD 的人，改不改得動？只查檔案事實，不評設計好壞。
用法：python handoff_check.py 圖.dxf [--json 輸出.json]
要 DWG 用 dwg.py 轉，它會自己比對有沒有掉東西。"""
import argparse, json, math, re
from collections import Counter
from pathlib import Path
import ezdxf
import numpy as np
from ezdxf import recover
from ezdxf.entities import DXFTagStorage
from ezdxf.path import make_path

def read(p):
    try: return ezdxf.readfile(p)
    except (ezdxf.DXFStructureError, UnicodeDecodeError): return recover.readfile(p)[0]  # 別的軟體存壞的檔

def prop(e, k, other=None):
    """圖層、顏色這類屬性。ezdxf 不認得的物件（像 Civil 3D 的管線）要從原始資料拿。"""
    try: return e.dxf.get(k, other)
    except ezdxf.DXFError:
        try: return e.graphic_properties().get(k, other)
        except Exception: return other

def layer_of(e): return prop(e, "layer", "0")
def unknown(e): return isinstance(e, DXFTagStorage) or e.dxftype() == "ACAD_PROXY_ENTITY"

def pieces(ents, own=None):
    """展開圖塊、尺寸和引線，給 (圖層, 屬於哪個物件, 零件)。圖塊裡畫在 0 層的，跟著圖塊的圖層。"""
    for e in ents:
        t = e.dxftype(); lay = layer_of(e); lay = own[0] if own and lay == "0" else lay; src = own[1] if own else e
        if t in ("INSERT", "DIMENSION", "MULTILEADER", "LEADER"):
            if t == "INSERT": yield from ((lay, src, a) for a in e.attribs if not a.is_invisible)
            try: yield from pieces(list(e.virtual_entities()), (lay, src))
            except Exception: pass
        elif t != "ATTDEF": yield lay, src, e

def wide(l): return sum(1.4 if ord(c) > 255 else .95 if c.isupper() else .4 if c in " .,:;'|/()-ijlt" else .77 for c in l)   # 一行字的寬，單位是字高

def words(e):
    """文字物件的內容、字高、有沒有遮罩、外框（中心 x、y、半寬、半高、角度）。字寬用估的：CAD 的字高是大寫字母的高度，所以中文寬約 1.4 倍、大寫 0.95、標點 0.4、其他 0.77。"""
    if e.dxftype() == "MTEXT":
        ls = e.plain_text(split=True); s = "\n".join(ls); h = e.dxf.char_height; W = [wide(l)*h for l in ls] or [0]; cw = e.dxf.get("width", 0); w = min(max(W), cw) if cw else max(W); n = sum(max(1, math.ceil(x/cw)) for x in W) if cw else len(ls)
        H = h*(1 + 1.67*e.dxf.get("line_spacing_factor", 1)*(n - 1)); a = e.dxf.get("attachment_point", 1) - 1; x, y = w*(1 - a % 3)/2, H*(a//3 - 1)/2; r = math.radians(e.get_rotation()); p = e.dxf.insert
    else:
        s = e.dxf.text; h = H = e.dxf.height; w = wide(s)*h*e.dxf.get("width", 1); r = math.radians(e.dxf.get("rotation", 0)); al, p, _ = e.get_placement(); v = al.name
        x = -w/2 if "RIGHT" in v else 0 if "CENTER" in v or v == "MIDDLE" else w/2; y = -h/2 if v.startswith("TOP") else 0 if v.startswith("MIDDLE") else h/2
    c, d = math.cos(r), math.sin(r); return s.strip(), h, e.dxftype() == "MTEXT" and bool(e.dxf.get("bg_fill", 0) & 3), (p.x + x*c - y*d, p.y + x*d + y*c, w/2, H/2, r)

def rows(e, b):
    """一行一行的外框，寫法跟整段的外框 b 一樣。多行文字每行長短不同，整段的外框會把沒字的地方也算進去。"""
    L = e.plain_text(split=True) if e.dxftype() == "MTEXT" and not e.dxf.get("width", 0) else []
    if len(L) < 2: return [b]
    x, y, w, k, r = b; c, d = math.cos(r), math.sin(r); h = e.dxf.char_height; al = (e.dxf.get("attachment_point", 1) - 1) % 3; out = []
    for i, l in enumerate(L):
        if l.strip(): q = wide(l)*h/2; u, v = (q - w, 0, w - q)[al], k - h/2 - i*1.67*h*e.dxf.get("line_spacing_factor", 1); out.append((x + u*c - v*d, y + u*d + v*c, q, h/2, r))
    return out or [b]

def around(b):
    """轉過的外框，正著框起來的範圍。"""
    x, y, w, h, r = b; c, s = abs(math.cos(r)), abs(math.sin(r)); u, v = w*c + h*s, w*s + h*c; return x - u, y - v, x + u, y + v

def segments(e, tol):
    t = e.dxftype()
    if t == "LINE": return [(e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y)]
    if t not in ("LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE"): return []
    try: v = list(make_path(e).flattening(tol)); return [(a.x, a.y, b.x, b.y) for a, b in zip(v, v[1:])]
    except Exception: return []

def through(S, b, h):
    """哪幾條線段穿過這個字。框先往內縮一點，貼著字邊的底線不算；只碰到一角也不算。"""
    x0, y0, x1, y1 = around(b); near = np.flatnonzero((S[:, [0, 2]].min(1) < x1) & (S[:, [0, 2]].max(1) > x0) & (S[:, [1, 3]].min(1) < y1) & (S[:, [1, 3]].max(1) > y0)); S = S[near]
    cx, cy, w, k, r = b; w, k = w - .22*h, k - .22*h; c, s = math.cos(r), math.sin(r)
    if w <= 0 or not len(S): return []
    X, Y = S[:, [0, 2]] - cx, S[:, [1, 3]] - cy; t0, t1 = np.zeros(len(S)), np.ones(len(S))
    for A, m in ((X*c + Y*s, w), (Y*c - X*s, k)):
        a, d = A[:, 0], A[:, 1] - A[:, 0]; d = np.where(np.abs(d) < 1e-12, 1e-12, d); lo, hi = (-m - a)/d, (m - a)/d; t0, t1 = np.maximum(t0, np.minimum(lo, hi)), np.minimum(t1, np.maximum(lo, hi))
    return near[(t1 - t0)*np.hypot(S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]) > .25*k]

def on_line(S, g, tol):
    """線段 g 有多少比例疊在 S 的線上：方向差不多，又離不到 tol。引線疊在牆線或管線上，箭頭就看不見。"""
    a, b = np.array(g[:2], float), np.array(g[2:], float); n = np.hypot(*(b - a)); lo, hi = np.minimum(a, b) - tol, np.maximum(a, b) + tol
    if n < 1e-9 or not len(S): return 0.
    S = S[(S[:, [0, 2]].min(1) < hi[0]) & (S[:, [0, 2]].max(1) > lo[0]) & (S[:, [1, 3]].min(1) < hi[1]) & (S[:, [1, 3]].max(1) > lo[1])]; d = S[:, 2:] - S[:, :2]; m = np.hypot(d[:, 0], d[:, 1]); q = (m > 1e-9) & (np.abs(d[:, 0]*(b - a)[1] - d[:, 1]*(b - a)[0]) < .12*m*n); S, d, m = S[q], d[q], m[q]
    if not len(S): return 0.
    w = (a + (b - a)*np.linspace(.1, .9, 9)[:, None])[:, None] - S[None, :, :2]; t = np.clip((w*d).sum(2)/m**2, 0, 1)[..., None]; return float((np.hypot(*np.moveaxis(w - t*d, 2, 0)) < tol).any(1).mean())

def facing(v):
    """視窗轉過角度時（把斜的基地轉正），模型的點在視窗裡的位置。回傳（換算, 弧度, 視窗範圍）；範圍是換算以後的。"""
    r = math.radians(v.dxf.get("view_twist_angle", 0)); c, s = math.cos(r), math.sin(r); t = v.dxf.get("view_target_point", (0, 0, 0)); q = v.dxf.view_center_point; h = v.dxf.view_height/2; w = h*v.dxf.width/v.dxf.height
    return lambda x, y: ((x - t[0])*c - (y - t[1])*s, (x - t[0])*s + (y - t[1])*c), r, (q[0] - w, q[1] - h, q[0] + w, q[1] + h)

def seen_by(v, x, y): f, _, w = facing(v); x, y = f(x, y); return w[0] <= x <= w[2] and w[1] <= y <= w[3]

def vports(lay):
    """（視窗, 比例, 看到模型的範圍）。轉過角度的視窗，範圍是正著框起來的，會大一點；要準就用 seen_by。"""
    for v in lay.query("VIEWPORT"):
        if v.dxf.id == 1 or not v.dxf.view_height: continue
        _, r, w = facing(v); t = v.dxf.get("view_target_point", (0, 0, 0)); c, s = math.cos(r), math.sin(r); X, Y = zip(*((x*c + y*s + t[0], y*c - x*s + t[1]) for x in w[::2] for y in w[1::2]))
        yield v, v.dxf.height/v.dxf.view_height, (min(X), min(Y), max(X), max(Y))

def turned(m, v):
    """把模型的字和線換成視窗看到的方向，後面就能當作沒轉過來比。"""
    f, r, w = facing(v); T, G = m; g = lambda b: (*f(*b[:2]), *b[2:4], b[4] + r); return w, [(*t[:5], g(t[5]), t[6], [g(b) for b in t[7]]) for t in T], [(l, o, (*f(*g[:2]), *f(*g[2:]))) for l, o, g in G]

def near_miss(name, G, A, w, e, drawn, miss):
    """整個物件都在視窗外，但離邊不到 e，左右（或上下）又對得上的，多半是視窗開太小。剛好壓在視窗邊上的線也算，印不印得出來看運氣。看得到的記進 drawn。"""
    ids = {}; k = np.array([ids.setdefault(id(g[1]), len(ids)) for g in G]); own = [None]*len(ids)
    for g in G: own[ids[id(g[1])]] = g[1]
    B = np.full((4, len(ids)), np.inf); [np.minimum.at(B[j], k, q) for j, q in enumerate((A[:, [0, 2]].min(1), -A[:, [0, 2]].max(1), A[:, [1, 3]].min(1), -A[:, [1, 3]].max(1)))]; x0, x1, y0, y1 = B[0], -B[1], B[2], -B[3]
    z = e*.02; seen = (x0 <= w[2] - z) & (x1 >= w[0] + z) & (y0 <= w[3] - z) & (y1 >= w[1] + z); drawn.update(id(own[i]) for i in np.flatnonzero(seen))
    inx, iny = (x0 >= w[0]) & (x1 <= w[2]), (y0 >= w[1]) & (y1 <= w[3])
    for i in np.flatnonzero(~seen & (x0 <= w[2] + e) & (x1 >= w[0] - e) & (y0 <= w[3] + e) & (y1 >= w[1] - e) & (inx | iny)): o = own[i]; miss.setdefault(id(o), (name, f"{o.dxftype()}（{layer_of(o)}，{o.dxf.handle}）"))

def hit(p, q, h):
    """兩行字有沒有疊到：蓋掉半個字，或疊到的地方超過小的那行 12%。h 是小的字高。"""
    x, y = min(p[2], q[2]) - max(p[0], q[0]), min(p[3], q[3]) - max(p[1], q[1]); return x > .3 and y > .3 and (x > .5*h and y > .2*h or x*y > .12*min((p[2]-p[0])*(p[3]-p[1]), (q[2]-q[0])*(q[3]-q[1])))

def overlaps(items):
    """兩個字疊在一起的配對；同一行的兩個數字黏在一起（讀起來像一個數字）也算。先照左邊排好，只跟左右靠近的比，字多的圖才不會等很久。"""
    out, live = [], []; flat = lambda q, h: q[3] - q[1] < 1.6*h and q[2] - q[0] > 1.3*(q[3] - q[1])
    for i in sorted(range(len(items)), key=lambda i: items[i][2][0]):
        a = items[i][2]; live = [j for j in live if items[j][2][2] - a[0] > -.45*items[j][1]]
        for j in live:
            b = items[j][2]; ox, oy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
            if any(hit(p, q, min(items[i][1], items[j][1])) for p in items[i][3] for q in items[j][3]) or items[j][0][-1:].isdigit() and items[i][0][:1].isdigit() and ox > -.45*items[i][1] and oy > .6*items[i][1] and flat(a, items[i][1]) and flat(b, items[j][1]): out.append((min(i, j), max(i, j)))
        live.append(i)
    return sorted(out)

def current(doc):
    """檔頭的目前樣式。接手的人直接打字、標尺寸就是用這些，指錯了，新加的東西會跟原圖不一樣，中文會變問號。"""
    used = lambda q, k: Counter(e.dxf.get(k, "Standard") for l in doc.layouts for e in l.query(q)); out = []
    for name, var, table, u in (("標註樣式", "$DIMSTYLE", doc.dimstyles, used("DIMENSION", "dimstyle")), ("字型", "$TEXTSTYLE", doc.styles, used("TEXT MTEXT", "style")), ("圖層", "$CLAYER", doc.layers, None)):
        v = doc.header.get(var, "")
        if v not in table: out.append(f"目前{name}「{v}」不存在")
        elif u and v not in u: out.append(f"目前{name}是「{v}」，圖上用的是「{u.most_common(1)[0][0]}」")
    return out

def plot(doc):
    """出圖設定。紙張名稱要用 AutoCAD 內建的，也要選好出圖型式：黑白 monochrome.ctb、彩色 acad.ctb。"""
    out = []
    for l in doc.layouts:
        if l.name == "Model": continue
        if l.dxf.get("paper_size", "").startswith("ezdxf"): out.append(f"{l.name}：紙張名稱「{l.dxf.paper_size}」不是 AutoCAD 內建的")
        if not l.dxf.get("current_style_sheet"): out.append(f"{l.name}：沒有指定出圖型式（.ctb）")
    return out

SWC = {"計畫範圍": (10, 0xFF0000), "排水設施": (5, 0x0000FF), "滯洪沉砂池": (210, 0xFF00FF), "植生設施": (90, 0x00FF00), "擋土設施": (32, 0xA55200), "土方暫置區": (40, 0xFFBF00)}  # 水土保持設施配置圖格式，2024-11-21 修正
def swc(doc, texts):
    """水土保持設施配置圖要照水保署的格式分圖層、用色。圖名沒有這幾個字就不查，回 None。"""
    if not any("水土保持設施配置" in t for t in texts): return None
    n = Counter(layer_of(e) for l in doc.layouts for e in l); out = []; need = ["計畫範圍", "排水設施"] + ["滯洪沉砂池"]*any(re.search("滯洪.{0,3}池|沉砂池", t) for t in texts)
    for name, (aci, rgb) in SWC.items():
        if name not in doc.layers or not n[name]: out += [f"沒有「{name}」圖層，或上面沒有東西"]*(name in need); continue
        l = doc.layers.get(name)
        if l.color != aci and l.dxf.get("true_color") != rgb: out.append(f"「{name}」要用色號 {aci}，現在是 {l.color}")
    xy = [e.dxf.insert if e.dxf.hasattr("insert") else e.dxf.start for e in doc.modelspace().query("LINE TEXT MTEXT INSERT")]; k = {4: 1e-3, 5: 1e-2}.get(doc.header.get("$INSUNITS"), 1)
    if xy and not any("TWD97" in t for t in texts) and not (15e4 < np.median([p.x for p in xy])*k < 35e4 and 24e5 < np.median([p.y for p in xy])*k < 28e5): out.append("座標不是 TWD97，圖上也沒寫。核定時要交 TWD97 坐標的檔")
    return out

SWC_SHEETS = {n: k for k, t in {5000: "地理位置圖 環境水系圖", 1200: "土地使用計畫圖 現況地形圖 坡度圖 坡向圖 基地地質圖 地質剖面圖 開挖整地縱、橫斷面剖面圖 整地平面配置圖 水土保持設施配置圖 排水系統配置圖 植生設計範圍及配置圖 道路平面配置圖 臨時性安全排水平面配置圖 攔砂設施平面配置圖 施工便道平面配置圖", 1000: "道路縱斷面圖",
    200: "排水系統設計圖 永久性滯洪池設計圖 臨時性滯洪池設計圖 永久性沉砂池設計圖 臨時性沉砂池設計圖 坡腳及坡面穩定工程設計圖 坡面截水及排水處理設計圖 植生方法設計圖 道路橫斷面圖 道路排水工程圖 構造物之設計圖 防災設施構造物設計圖",
    0: "環境地質圖 基地土壤圖 土地利用現況圖 基地現況照片 開挖整地前、後等高線地形對照圖 挖、填土石方區位圖 賸餘土石方之處理位置圖 預定施工作業流程圖 分期施工之預定施工作業流程圖"}.items() for n in t.split()}   # 水土保持計畫格式的統一圖名和最小比例（0 是沒有規定），出處在 common/cad-standard.md
def swc_sheets(doc):
    """山坡地水保案的圖名要用統一圖名，比例不能比規定的小。不是水保案回 None。"""
    L = doc.layout_names_in_taborder()[1:]; out = []
    if not any("水土保持設施配置" in n for n in L): return None
    for n in L:
        t = n.replace(" ", ""); hit = [k for k in SWC_SHEETS if k in t]; lim = max([SWC_SHEETS[k] for k in hit], default=0); sc = sorted({round(1000/s) for _, s, _ in vports(doc.paperspace(n))})
        if not hit: out.append(f"{n}：不是水土保持計畫格式的統一圖名")
        elif lim and sc and sc[-1] > lim*1.001: out.append(f"{n}：有 1:{sc[-1]} 的圖，規定不能小於 1/{lim}")
    return out

def check(path):
    doc = read(path); msp = doc.modelspace(); aud = doc.audit(); r = {"file": Path(path).name, "dxf_version": doc.acad_release}
    ents = list(msp); types = Counter(e.dxftype() for e in ents)
    r["audit_errors"] = len(aud.errors); r["audit_fixes"] = len(aud.fixes); r["insunits"] = doc.header.get("$INSUNITS"); r["entities"] = dict(types.most_common())
    on = Counter(map(layer_of, ents)); r["on_layer_0"] = on["0"]; r["layers_used"] = dict(on.most_common()); r["undefined_layers"] = sorted(n for n in on if n not in doc.layers)
    r["not_bylayer_color"] = sum(prop(e, "color", 256) not in (256, 0) or e.dxf.hasattr("true_color") for e in ents)
    r["unknown_entities"] = dict(Counter(e.dxftype() for p in [*doc.layouts, *(b for b in doc.blocks if not b.is_any_layout)] for e in p if unknown(e)).most_common())  # 這些物件這支程式看不到內容，要在原本的軟體裡看
    dims = [e for l in doc.layouts for e in l.query("DIMENSION")]
    r["dims"] = len(dims); r["dims_typed_over"] = sum("<>" not in (t := e.dxf.get("text", "")) and any(c.isdigit() for c in t) for e in dims)  # 標準斷面用 H、B 這種代號的不算
    r["dims_unassociated_note"] = "ezdxf 產生的標註量得到數字，但沒有綁在物件上；拉動牆線時標註不會自己跟著動"
    ins = [e for l in doc.layouts for e in l.query("INSERT")]
    import xrefs
    r["xrefs"] = [f"{b.name}：{xrefs.path_of(b)}" + ("" if xrefs.find(path, b) else "，**找不到檔案**") + ("" if xrefs.path_of(b).lower().endswith(".dwg") else "，**不是 DWG，AutoCAD 看不到**") for b in xrefs.blocks(doc)]
    r["blocks"] = dict(Counter(e.dxf.name for e in ins).most_common()); r["attribs"] = sum(len(e.attribs) for e in ins)
    pl = [e for e in ents if e.dxftype() == "LWPOLYLINE" and e.dxf.layer in ("A-WALL", "A-COLS", "C-STRC")]
    r["outline_closed"] = f"{sum(e.closed for e in pl)}/{len(pl)}"
    r["fonts"] = {s.dxf.name: s.dxf.font for s in doc.styles}; r["current_styles"] = current(doc); r["plot_setup"] = plot(doc); r["swc_format"] = swc(doc, doc.layout_names() + [t for l in doc.layouts for _, _, e in pieces(l) if e.dxftype() in ("TEXT", "MTEXT", "ATTRIB") for t in [words(e)[0]] if t]); r["swc_sheets"] = swc_sheets(doc); r["layouts"] = []
    small = []; over = []; cut = []; struck = []; whole = set(); down = {}; part_of = {}; full = set(); drawn = set(); miss = {}; laid = {}; TEXT = ("TEXT", "MTEXT", "ATTRIB"); model = None; hidden = {l.dxf.name for l in doc.layers if l.is_off() or l.is_frozen()}
    order = {}  # 誰先畫。遮罩只蓋得住比它先畫的線
    def sort_out(ents, tol):  # 分成字和線
        ents = list(ents); order.update((id(e), i) for i, e in enumerate(ents))
        ps = [p for p in pieces(ents) if p[0] not in hidden]; return [(l, o, *(q := words(e)), (q[0][:24], *(round(x, 3) for x in around(q[3])[:2])), rows(e, q[3])) for l, o, e in ps if e.dxftype() in TEXT], [(l, o, g) for l, o, e in ps for g in segments(e, tol)]
    for name in doc.layout_names_in_taborder():
        if name == "Model": continue
        lay = doc.paperspace(name); vs = list(vports(lay)); items = []; T, G = sort_out((e for e in lay.entities_in_redraw_order() if e.dxftype() != "VIEWPORT"), .1); views = [(None, 1, None, T, G)]
        for v, s, w in vs:
            if model is None: model = sort_out(msp.entities_in_redraw_order(), .1/max(s, 1e-9))  # 只展開一次，每個視窗都用同一份
            fz = set(v.frozen_layers or ()); m = [[x for x in m if x[0] not in fz] for m in model]; views.append((v, s, *(turned(m, v) if v.dxf.get("view_twist_angle", 0) else (w, *m))))
        for v, s, w, T, G in views:
            G = [g for g in G if g[0] != "G-REVC"]; A = np.array([g for *_, g in G], float).reshape(-1, 4); own = {}   # 修訂雲形本來就會跨過別的東西，不算
            if w: [own.setdefault(id(g[1]), []).append(i) for i, g in enumerate(G) if g[1].dxftype() == "INSERT" and g[1].attribs]
            if w and len(A): near_miss(name, G, A, w, 2.5/s, drawn, miss)
            for l, o, g in G:   # 引線的斜線（短的是箭頭和轉折）
                if o.dxftype() in ("MULTILEADER", "LEADER") and math.dist(g[:2], g[2:])*s > 3 and (not w or w[0] < g[0] < w[2] and w[1] < g[1] < w[3]) and on_line(A[[q[1] is not o for q in G]], g, .4/s) > .5: laid[id(o)] = (name, (o.context.mtext.default_content if o.dxftype() == "MULTILEADER" and o.context.mtext else l)[:24])
            for l, o, t, h, mask, b, key, R in T:   # key 是字在模型裡的位置，不管視窗怎麼轉都一樣
                if not t: continue
                q = around(b); R = [around(u) for u in R]
                if w:
                    part = max(0, min(q[2], w[2]) - max(q[0], w[0]))*max(0, min(q[3], w[3]) - max(q[1], w[1]))/max((q[2]-q[0])*(q[3]-q[1]), 1e-9)
                    if .1 < part < .95: cut.append((name, key))  # 只有一部分在視窗裡，印出來會被切掉
                    if part < .95: continue
                    whole.add(key); c = v.dxf.center; f = lambda x, y: (c.x + (x - (w[0]+w[2])/2)*s, c.y + (y - (w[1]+w[3])/2)*s); q, *R = ((*f(u[0], u[1]), *f(u[2], u[3])) for u in (q, *R))
                    if S := own.pop(id(o), None):  # 剖面記號、標高這類有字的符號，外框也要整個在視窗裡
                        a = A[S]; e = .3/s; ok = a[:, [0, 2]].min() > w[0] - e and a[:, [0, 2]].max() < w[2] + e and a[:, [1, 3]].min() > w[1] - e and a[:, [1, 3]].max() < w[3] + e; full.add(id(o)) if ok else part_of.setdefault(id(o), (name, f"符號「{t[:12]}」"))
                if l != "G-REVC": items.append((t, h*s, q, R))   # 版次三角常放在一段說明右邊的空白，整段的外框蓋得到，其實沒壓到
                if 110 < math.degrees(b[4]) % 360 < 271 and t.strip() != "N": down[key] = (name, t[:24])   # 指北針的 N 跟著針轉
                if n := sorted({g[0] for g in (G[i] for i in through(A, b, h)) if (order[id(g[1])] > order[id(o)] if mask else g[1] is not o or o.dxftype() == "DIMENSION")}): struck.append((name, t[:24], "、".join(n[:3])))
        small += [(name, t, round(h, 2)) for t, h, *_ in items if h < 1.95]; over += [(name, items[i][0][:24], items[j][0][:24]) for i, j in overlaps(items)]
        r["layouts"].append({"name": name, "paper": [round(lay.dxf.paper_width), round(lay.dxf.paper_height)], "viewport_scales": [f"1:{(1000 if r['insunits'] == 6 else 1)/s:.4g}" for _, s, _ in vs], "locked": [bool(v.dxf.flags & 16384) for v, _, _ in vs], "texts": len(items)})
    r["text_below_2mm"] = len(small); r["text_below_2mm_examples"] = small[:8]; r["text_overlaps"] = len(over); r["text_overlap_examples"] = over[:25]
    seen = whole | {t for _, t in cut}; lost = [t[2][:24] for t in model[0] if t[2] and t[6] not in seen] if model else []
    r["text_hidden"] = len(lost); r["text_hidden_examples"] = lost[:12]  # 寫在模型裡，但哪一張圖都印不出來的字：多半是落在視窗外面，或圖層被凍結
    gone = [v for i, v in miss.items() if i not in drawn]; r["lines_cut"] = len(gone); r["lines_cut_examples"] = gone[:8]  # 整條線剛好落在視窗邊外面一點點，像表格最下面那條線。離得遠的（等高線、別張圖的東西）不算
    r["lines_leader_hidden"] = len(laid); r["lines_leader_hidden_examples"] = list(laid.values())[:8]  # 引線疊在別的線上，看不出指哪裡
    cut = [(n, t[0]) for n, t in cut if t not in whole] + [v for i, v in part_of.items() if i not in full]; r["text_cut"] = len(cut); r["text_cut_examples"] = cut[:8]  # 在別的視窗看得到完整的不算
    r["text_upside_down"] = len(down); r["text_upside_down_examples"] = list(down.values())[:8]  # 上下顛倒，或要從左邊看的字。直的字要從右邊看得順
    r["text_struck"] = len(struck); r["text_struck_examples"] = struck[:40]  # 被線穿過的字：（圖紙, 字, 線的圖層）。移開、改引線，或給文字加遮罩
    return r

if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("dxf"); a.add_argument("--json"); a = a.parse_args(); r = check(a.dxf); s = json.dumps(r, ensure_ascii=False, indent=1)
    Path(a.json).write_text(s) if a.json else None; print(s)
