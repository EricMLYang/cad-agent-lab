"""兩個 DXF 用物件 handle 逐一比對：哪些沒動、改了、刪了、新增，圖塊裡面的也比。
用法：python tools/dxf_diff.py 前.dxf 後.dxf [--protect handles.json] [--json out.json]
只比存檔時真的會寫出去的內容，等於預設值的不算，所以別的軟體存的檔也可以直接比。"""
import argparse, json
from collections import Counter
from pathlib import Path
from ezdxf.lldxf.tagwriter import TagCollector
from handoff_check import layer_of, read
word = lambda v: {True: "是", False: "否"}.get(v, v) if isinstance(v, bool) else v
TABLES = {"layers": "圖層", "styles": "字型樣式", "dimstyles": "標註樣式", "linetypes": "線型"}
HEADER = ("$INSUNITS", "$MEASUREMENT", "$LTSCALE", "$PSLTSCALE", "$MSLTSCALE", "$DIMSCALE")

def own(e):
    """物件存檔時會寫出去的內容，不含編號。尺寸指到哪個圖塊也不算，畫面上的樣子另外比。"""
    c = TagCollector(optional=False)
    try: e.export_dxf(c)
    except Exception: return str(e.dxfattribs())
    return "|".join(f"{k}:{round(v, 5) if isinstance(v, float) else v}" for k, v in c.tags if k not in (5, 105, 330, 360, 102) and not (k == 2 and e.dxftype() == "DIMENSION"))

def sig(e): return own(e) + "".join("|" + own(v) for v in (e.vertices if e.dxftype() == "POLYLINE" else getattr(e, "attribs", [])))  # 頂點和屬性文字跟著主人一起比

def load(p):
    d = read(p); o = {}; used = Counter()
    def add(where, e):
        s = sig(e); t = e.dxftype()
        if t == "INSERT": used[e.dxf.name] += 1
        if t == "DIMENSION" and (b := e.dxf.get("geometry")) in d.blocks: s += "畫面" + "".join(sorted(sig(x) for x in d.blocks[b]))  # 尺寸的樣子存在自己的圖塊裡
        o[e.dxf.handle] = (where, e, s)
    for l in d.layouts:
        for e in l: add(l.name, e)
    for b in d.blocks:
        if b.is_any_layout or b.name.upper().startswith("*D"): continue
        for e in b: add(f"圖塊「{b.name}」裡", e)
    return d, o, used

def say(e):
    t = e.dxftype(); s = e.plain_text() if t == "MTEXT" else e.dxf.text if t in ("TEXT", "ATTDEF") else e.dxf.name + str({a.dxf.tag: a.dxf.text for a in e.attribs}) if t == "INSERT" else ""
    return f"{t} {layer_of(e)} {s[:50]!r}"

def look(e):
    """設定的內容；圖層換成看得懂的說法。"""
    if e.dxftype() != "LAYER": return {k: v for k, v in e.dxfattribs().items() if k not in ("handle", "owner")}
    return {"顏色": abs(e.dxf.color), "線型": e.dxf.linetype, "線寬": e.dxf.get("lineweight", -3), "關掉": e.is_off(), "凍結": e.is_frozen(), "鎖住": e.is_locked(), "出圖": bool(e.dxf.get("plot", 1))}

def tables(da, db):
    """圖層、字型、標註樣式、線型的設定，還有單位和線型比例：改了不會動到物件，但整張圖看起來會不一樣。"""
    out, added = [], {}
    for k, name in TABLES.items():
        a, b = ({e.dxf.name: e for e in getattr(d, k)} for d in (da, db)); added[k] = [n for n in b if n not in a]; out += [f"{name}「{n}」被刪掉" for n in a if n not in b]
        for n in a:
            if n in b and (x := sig(a[n])) != (y := sig(b[n])):
                p, q = look(a[n]), look(b[n]); d = [f"{v} {word(p.get(v))} → {word(q.get(v))}" for v in dict.fromkeys((*p, *q)) if p.get(v) != q.get(v)]; out.append(f"{name}「{n}」的設定改了：{'、'.join(d[:4]) or '內容不同'}")
    out += [f"{h} {da.header.get(h)} → {db.header.get(h)}" for h in HEADER if da.header.get(h) != db.header.get(h)]
    return out, added

def diff(a, b, protect=()):
    da, A, _ = load(a); db, B, used = load(b); gone = [h for h in A if h not in B]; new = [h for h in B if h not in A]; chg = [h for h in A if h in B and A[h][2] != B[h][2]]; inside = lambda o, hs: sum(o[h][0].startswith("圖塊「") for h in hs)
    r = {"before": len(A), "untouched": len(A) - len(gone) - len(chg), "changed": len(chg), "deleted": len(gone), "added": len(new)}
    r["in_blocks"] = {"before": inside(A, A), "changed": inside(A, chg), "deleted": inside(A, gone), "added": inside(B, new)}
    r["settings_changed"], more = tables(da, db); r["layers_added"] = more["layers"]; r["styles_added"] = more["styles"] + more["dimstyles"] + more["linetypes"]
    r["protected_broken"] = [h for h in protect if h in gone or h in chg]; r["protected"] = len(protect)
    times = lambda w: f"（這個圖塊用了 {used[w[3:-2]]} 次）" if w.startswith("圖塊「") else ""
    r["changed_list"] = [f"{A[h][0]} {h} {say(A[h][1])} → {say(B[h][1])}{times(B[h][0])}" for h in chg]; r["deleted_list"] = [f"{A[h][0]} {h} {say(A[h][1])}" for h in gone]; r["added_list"] = [f"{B[h][0]} {h} {say(B[h][1])}{times(B[h][0])}" for h in new]
    return r

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("a"); p.add_argument("b"); p.add_argument("--protect"); p.add_argument("--json"); p = p.parse_args()
    r = diff(p.a, p.b, json.loads(Path(p.protect).read_text()) if p.protect else ()); Path(p.json).write_text(json.dumps(r, ensure_ascii=False, indent=1)) if p.json else None
    print(json.dumps({k: v for k, v in r.items() if not k.endswith("_list") and k != "settings_changed"}, ensure_ascii=False)); [print("  設定", x) for x in r["settings_changed"][:40]]
    for k, n in (("changed_list", "改了"), ("deleted_list", "刪了"), ("added_list", "新增")):
        for x in r[k][:60]: print(f"  {n}", x)
        if len(r[k]) > 60: print(f"  {n}……還有 {len(r[k]) - 60} 個，用 --json 看全部")
