"""交接檢查：這個 DXF 交給用 AutoCAD 的人，改不改得動？只查檔案事實，不評設計好壞。
用法：python handoff_check.py 圖.dxf [--json 輸出.json] [--dwg | --no-dwg]
DWG 來回轉很慢，超過 20 MB 的檔預設不轉，要轉就加 --dwg。"""
import argparse, json, math, re, subprocess, shutil, tempfile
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

def words(e):
    """文字物件的內容、字高、有沒有遮罩、外框（中心 x、y、半寬、半高、角度）。字寬用估的：CAD 的字高是大寫字母的高度，所以中文寬約 1.4 倍、大寫 0.95、標點 0.4、其他 0.77。"""
    wide = lambda l: sum(1.4 if ord(c) > 255 else .95 if c.isupper() else .4 if c in " .,:;'|/()-ijlt" else .77 for c in l) * h
    if e.dxftype() == "MTEXT":
        ls = e.plain_text(split=True); s = "\n".join(ls); h = e.dxf.char_height; W = [wide(l) for l in ls] or [0]; cw = e.dxf.get("width", 0); w = min(max(W), cw) if cw else max(W); n = sum(max(1, math.ceil(x/cw)) for x in W) if cw else len(ls)
        H = h*(1 + 1.67*e.dxf.get("line_spacing_factor", 1)*(n - 1)); a = e.dxf.get("attachment_point", 1) - 1; x, y = w*(1 - a % 3)/2, H*(a//3 - 1)/2; r = math.radians(e.get_rotation()); p = e.dxf.insert
    else:
        s = e.dxf.text; h = H = e.dxf.height; w = wide(s)*e.dxf.get("width", 1); r = math.radians(e.dxf.get("rotation", 0)); al, p, _ = e.get_placement(); v = al.name
        x = -w/2 if "RIGHT" in v else 0 if "CENTER" in v or v == "MIDDLE" else w/2; y = -h/2 if v.startswith("TOP") else 0 if v.startswith("MIDDLE") else h/2
    c, d = math.cos(r), math.sin(r); return s.strip(), h, e.dxftype() == "MTEXT" and bool(e.dxf.get("bg_fill", 0) & 3), (p.x + x*c - y*d, p.y + x*d + y*c, w/2, H/2, r)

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

def vports(lay):
    for v in lay.query("VIEWPORT"):
        if v.dxf.id == 1 or not v.dxf.view_height: continue
        s = v.dxf.height / v.dxf.view_height; c = v.dxf.view_center_point; w = v.dxf.width / s / 2; h = v.dxf.view_height / 2
        t = v.dxf.get("view_target_point", (0, 0, 0)); cx, cy = c[0] + t[0], c[1] + t[1]
        yield v, s, (cx - w, cy - h, cx + w, cy + h)

def overlaps(items):
    """兩個字疊在一起的配對。先照左邊排好，只跟左右有重疊的比，字多的圖才不會等很久。"""
    out, live = [], []
    for i in sorted(range(len(items)), key=lambda i: items[i][2][0]):
        a = items[i][2]; live = [j for j in live if items[j][2][2] - a[0] > .3]
        for j in live:
            b = items[j][2]; ox, oy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
            if ox > .3 and oy > .3 and ox*oy > .12*min((a[2]-a[0])*(a[3]-a[1]), (b[2]-b[0])*(b[3]-b[1])): out.append((min(i, j), max(i, j)))
        live.append(i)
    return sorted(out)

def check(path, dwg=None):
    doc = read(path); msp = doc.modelspace(); aud = doc.audit(); r = {"file": Path(path).name, "dxf_version": doc.acad_release}
    ents = list(msp); types = Counter(e.dxftype() for e in ents)
    r["audit_errors"] = len(aud.errors); r["audit_fixes"] = len(aud.fixes); r["insunits"] = doc.header.get("$INSUNITS"); r["entities"] = dict(types.most_common())
    on = Counter(map(layer_of, ents)); r["on_layer_0"] = on["0"]; r["layers_used"] = dict(on.most_common()); r["undefined_layers"] = sorted(n for n in on if n not in doc.layers)
    r["not_bylayer_color"] = sum(prop(e, "color", 256) not in (256, 0) or e.dxf.hasattr("true_color") for e in ents)
    r["unknown_entities"] = dict(Counter(e.dxftype() for p in [*doc.layouts, *(b for b in doc.blocks if not b.is_any_layout)] for e in p if unknown(e)).most_common())  # 這些物件這支程式看不到內容，要在原本的軟體裡看
    dims = [e for l in doc.layouts for e in l.query("DIMENSION")]
    r["dims"] = len(dims); r["dims_typed_over"] = sum(e.dxf.get("text", "") not in ("", "<>") and "<>" not in e.dxf.get("text", "") for e in dims)
    r["dims_unassociated_note"] = "ezdxf 產生的標註量得到數字，但沒有綁在物件上；拉動牆線時標註不會自己跟著動"
    ins = [e for l in doc.layouts for e in l.query("INSERT")]
    r["blocks"] = dict(Counter(e.dxf.name for e in ins).most_common()); r["attribs"] = sum(len(e.attribs) for e in ins)
    pl = [e for e in ents if e.dxftype() == "LWPOLYLINE" and e.dxf.layer in ("A-WALL", "A-COLS", "C-STRC")]
    r["outline_closed"] = f"{sum(e.closed for e in pl)}/{len(pl)}"
    r["fonts"] = {s.dxf.name: s.dxf.font for s in doc.styles}; r["layouts"] = []
    small = []; over = []; cut = []; struck = []; whole = set(); TEXT = ("TEXT", "MTEXT", "ATTRIB"); model = None; hidden = {l.dxf.name for l in doc.layers if l.is_off() or l.is_frozen()}
    order = {}  # 誰先畫。遮罩只蓋得住比它先畫的線
    def sort_out(ents, tol):  # 分成字和線
        ents = list(ents); order.update((id(e), i) for i, e in enumerate(ents))
        ps = [p for p in pieces(ents) if p[0] not in hidden]; return [(l, o, *words(e)) for l, o, e in ps if e.dxftype() in TEXT], [(l, o, g) for l, o, e in ps for g in segments(e, tol)]
    for name in doc.layout_names_in_taborder():
        if name == "Model": continue
        lay = doc.paperspace(name); vs = list(vports(lay)); items = []; T, G = sort_out((e for e in lay.entities_in_redraw_order() if e.dxftype() != "VIEWPORT"), .1); views = [(None, 1, None, T, G)]
        for v, s, w in vs:
            if model is None: model = sort_out(msp.entities_in_redraw_order(), .1/max(s, 1e-9))  # 只展開一次，每個視窗都用同一份
            fz = set(v.frozen_layers or ()); views.append((v, s, w, *([x for x in m if x[0] not in fz] for m in model)))
        for v, s, w, T, G in views:
            A = np.array([g for *_, g in G], float).reshape(-1, 4)
            for l, o, t, h, mask, b in T:
                if not t: continue
                q = around(b); key = (t[:24], round(q[0], 3), round(q[1], 3))
                if w:
                    part = max(0, min(q[2], w[2]) - max(q[0], w[0]))*max(0, min(q[3], w[3]) - max(q[1], w[1]))/max((q[2]-q[0])*(q[3]-q[1]), 1e-9)
                    if .1 < part < .95: cut.append((name, key))  # 只有一部分在視窗裡，印出來會被切掉
                    if part < .95: continue
                    whole.add(key); c = v.dxf.center; f = lambda x, y: (c.x + (x - (w[0]+w[2])/2)*s, c.y + (y - (w[1]+w[3])/2)*s); q = (*f(q[0], q[1]), *f(q[2], q[3]))
                items.append((t, h*s, q))
                if n := sorted({g[0] for g in (G[i] for i in through(A, b, h)) if (order[id(g[1])] > order[id(o)] if mask else g[1] is not o or o.dxftype() == "DIMENSION")}): struck.append((name, t[:24], "、".join(n[:3])))
        small += [(name, t, round(h, 2)) for t, h, _ in items if h < 1.95]; over += [(name, items[i][0][:24], items[j][0][:24]) for i, j in overlaps(items)]
        r["layouts"].append({"name": name, "paper": [round(lay.dxf.paper_width), round(lay.dxf.paper_height)], "viewport_scales": [f"1:{(1000 if r['insunits'] == 6 else 1)/s:.4g}" for _, s, _ in vs], "locked": [bool(v.dxf.flags & 16384) for v, _, _ in vs], "texts": len(items)})
    r["text_below_2mm"] = len(small); r["text_below_2mm_examples"] = small[:8]; r["text_overlaps"] = len(over); r["text_overlap_examples"] = over[:25]
    cut = [(n, t[0]) for n, t in cut if t not in whole]; r["text_cut"] = len(cut); r["text_cut_examples"] = cut[:8]  # 在別的視窗看得到完整的不算
    r["text_struck"] = len(struck); r["text_struck_examples"] = struck[:40]  # 被線穿過的字：（圖紙, 字, 線的圖層）。移開、改引線，或給文字加遮罩
    if dwg is None: dwg = Path(path).stat().st_size < 2e7
    if not dwg: r["libredwg_dwg_roundtrip"] = {"converted": None, "lost": "沒有轉（檔案太大或指定不轉）。要轉就加 --dwg"}
    elif shutil.which("dxf2dwg"):
        with tempfile.TemporaryDirectory() as d:
            q = subprocess.run(["dxf2dwg", "-y", "-o", f"{d}/a.dwg", str(path)], capture_output=True, text=True, errors="replace")
            subprocess.run(["dwg2dxf", "-y", "-o", f"{d}/b.dxf", f"{d}/a.dwg"], capture_output=True)
            try:  # 轉過去再轉回來，數量少了就是掉東西；只看程式有沒有報錯會漏掉
                back = Counter(e.dxftype() for l in recover.readfile(f"{d}/b.dxf")[0].layouts for e in l); now = Counter(e.dxftype() for l in doc.layouts for e in l); lost = {k: n - back[k] for k, n in now.items() if back[k] < n}
                r["libredwg_dwg_roundtrip"] = {"converted": q.returncode == 0, "lost": lost}
            except Exception as x: r["libredwg_dwg_roundtrip"] = {"converted": q.returncode == 0, "lost": f"轉回來讀不到：{x}"}
    return r

if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("dxf"); a.add_argument("--json"); a.add_argument("--dwg", action=argparse.BooleanOptionalAction); a = a.parse_args(); r = check(a.dxf, a.dwg); s = json.dumps(r, ensure_ascii=False, indent=1)
    Path(a.json).write_text(s) if a.json else None; print(s)
