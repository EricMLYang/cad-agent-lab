"""兩個 DXF 用物件 handle 逐一比對：哪些沒動、改了、刪了、新增。python tools/dxf_diff.py 前.dxf 後.dxf [--protect handles.json] [--json out.json]"""
import argparse, json
from collections import Counter
from pathlib import Path
import ezdxf
from ezdxf.lldxf.tagwriter import TagCollector
def sig(e):
    try: tags = TagCollector.dxftags(e)
    except Exception: return str(e.dxfattribs())
    return "|".join(f"{c}:{round(v, 5) if isinstance(v, float) else v}" for c, v in tags if c not in (5, 330, 360, 102) and not (e.dxftype() == "DIMENSION" and c == 2))
def load(p):
    d = ezdxf.readfile(p); o = {}
    for l in d.layouts:
        for e in l:
            o[e.dxf.handle] = (l.name, e, sig(e) + "".join(sig(a) for a in getattr(e, "attribs", [])))
    return d, o
def say(e):
    t = e.dxftype(); s = e.plain_text() if t == "MTEXT" else e.dxf.text if t == "TEXT" else e.dxf.name + str({a.dxf.tag: a.dxf.text for a in e.attribs}) if t == "INSERT" else ""
    return f"{t} {e.dxf.layer} {s[:50]!r}"
def diff(a, b, protect=()):
    da, A = load(a); db, B = load(b); gone = [h for h in A if h not in B]; new = [h for h in B if h not in A]; chg = [h for h in A if h in B and A[h][2] != B[h][2]]
    r = {"before": len(A), "untouched": len(A) - len(gone) - len(chg), "changed": len(chg), "deleted": len(gone), "added": len(new)}
    r["layer_changes"] = {l.dxf.name: [l.dxf.color, db.layers.get(l.dxf.name).dxf.color] for l in da.layers if l.dxf.name in db.layers and l.dxf.color != db.layers.get(l.dxf.name).dxf.color}
    r["layers_added"] = [l.dxf.name for l in db.layers if l.dxf.name not in da.layers]; r["protected_broken"] = [h for h in protect if h in gone or h in chg]; r["protected"] = len(protect)
    r["changed_list"] = [f"{A[h][0]} {h} {say(A[h][1])} → {say(B[h][1])}" for h in chg]; r["deleted_list"] = [f"{A[h][0]} {h} {say(A[h][1])}" for h in gone]; r["added_list"] = [f"{B[h][0]} {h} {say(B[h][1])}" for h in new]
    return r
if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("a"); p.add_argument("b"); p.add_argument("--protect"); p.add_argument("--json"); p = p.parse_args()
    r = diff(p.a, p.b, json.loads(Path(p.protect).read_text()) if p.protect else ()); Path(p.json).write_text(json.dumps(r, ensure_ascii=False, indent=1)) if p.json else None
    print(json.dumps({k: v for k, v in r.items() if not k.endswith("_list")}, ensure_ascii=False)); [print(" ", k[:-5], x) for k in ("changed_list", "deleted_list", "added_list") for x in r[k][:60]]
