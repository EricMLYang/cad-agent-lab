"""交接檢查：這個 DXF 交給用 AutoCAD 的人，改不改得動？只查檔案事實，不評設計好壞。
用法：python handoff_check.py 圖.dxf [--json 輸出.json] [--dwg | --no-dwg]
DWG 來回轉很慢，超過 20 MB 的檔預設不轉，要轉就加 --dwg。"""
import argparse, json, math, re, subprocess, shutil, tempfile
from collections import Counter
from pathlib import Path
import ezdxf
from ezdxf import bbox, recover
from ezdxf.entities import DXFTagStorage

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

def flat(layout):
    """展開圖塊與標註，拿到所有文字的外框（座標是該空間的座標）。"""
    for e in layout:
        t = e.dxftype()
        if t in ("TEXT", "MTEXT"): yield e
        elif t == "INSERT":
            yield from e.attribs
            try: yield from (v for v in e.virtual_entities() if v.dxftype() in ("TEXT", "MTEXT"))
            except Exception: pass
        elif t == "DIMENSION":
            try: yield from (v for v in e.virtual_entities() if v.dxftype() in ("TEXT", "MTEXT"))
            except Exception: pass

def txt(e): return (e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text).strip()
def height(e): return e.dxf.char_height if e.dxftype() == "MTEXT" else e.dxf.height
def box(e):
    if e.dxftype() == "MTEXT" and not e.dxf.get("width", 0):  # 不換行的多行文字，ezdxf 會估錯高度，自己算
        ls = e.plain_text(split=True); h = e.dxf.char_height; H = h*(1 + 1.67*e.dxf.get("line_spacing_factor", 1)*(len(ls)-1)); wd = max(sum(1 if ord(c) > 255 else .56 for c in l) for l in ls)*h if ls else 0
        a = e.dxf.get("attachment_point", 1); x, y = -wd*((a-1) % 3)/2, -H*(1 - ((a-1)//3)/2); r = math.radians(e.get_rotation()); C, D = math.cos(r), math.sin(r)
        c = [(e.dxf.insert.x + u*C - v*D, e.dxf.insert.y + u*D + v*C) for u in (x, x + wd) for v in (y, y + H)]; X, Y = zip(*c)  # 轉了角度的字也要算對
        return (min(X), min(Y), max(X), max(Y))
    try: b = bbox.extents([e], fast=True)
    except Exception: return None
    return (b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y) if b.has_data else None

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
    small = []; over = []; cut = []; whole = set(); words = None
    for name in doc.layout_names_in_taborder():
        if name == "Model": continue
        lay = doc.paperspace(name); vs = list(vports(lay)); items = []
        for e in flat(lay):
            b = box(e)
            if b and txt(e): items.append((txt(e), height(e), b))
        for v, s, w in vs:
            frozen = set(v.frozen_layers) if hasattr(v, "frozen_layers") else set(); c = v.dxf.center
            if words is None: words = [(e, b) for e in flat(msp) if txt(e) and (b := box(e))]  # 只算一次，每個視窗都用同一份
            for e, b in words:
                if e.dxf.layer in frozen: continue
                if b[0] >= w[0] and b[2] <= w[2] and b[1] >= w[1] and b[3] <= w[3]:
                    f = lambda x, y: (c.x + (x - (w[0]+w[2])/2)*s, c.y + (y - (w[1]+w[3])/2)*s)
                    items.append((txt(e), height(e)*s, (*f(b[0], b[1]), *f(b[2], b[3])))); whole.add((txt(e)[:24], round(b[0], 3), round(b[1], 3)))
                else:  # 只有一部分在視窗裡，印出來會被切掉
                    part = max(0, min(b[2], w[2]) - max(b[0], w[0]))*max(0, min(b[3], w[3]) - max(b[1], w[1]))/max((b[2]-b[0])*(b[3]-b[1]), 1e-9)
                    if .1 < part < .95: cut.append((name, (txt(e)[:24], round(b[0], 3), round(b[1], 3))))
        small += [(name, t, round(h, 2)) for t, h, _ in items if h < 1.95]
        over += [(name, items[i][0][:24], items[j][0][:24]) for i, j in overlaps(items)]
        r["layouts"].append({"name": name, "paper": [round(lay.dxf.paper_width), round(lay.dxf.paper_height)], "viewport_scales": [f"1:{(1000 if r['insunits'] == 6 else 1)/s:.4g}" for _, s, _ in vs], "locked": [bool(v.dxf.flags & 16384) for v, _, _ in vs], "texts": len(items)})
    r["text_below_2mm"] = len(small); r["text_below_2mm_examples"] = small[:8]; r["text_overlaps"] = len(over); r["text_overlap_examples"] = over[:25]
    cut = [(n, t[0]) for n, t in cut if t not in whole]; r["text_cut"] = len(cut); r["text_cut_examples"] = cut[:8]  # 在別的視窗看得到完整的不算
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
