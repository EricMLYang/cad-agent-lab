"""從 DXF 量幾何，不看圖上寫的字。python checks/geometry.py <工作區>"""
import csv, sys
from pathlib import Path
import ezdxf, numpy as np
from scipy.interpolate import LinearNDInterpolator
W = Path(sys.argv[1]); R = Path(__file__).resolve().parents[1]
def segs(e):
    if e.dxftype() == "LINE": return [((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y))]
    if e.dxftype() == "LWPOLYLINE":
        p = [(a, b) for a, b in e.get_points("xy")]; return list(zip(p, p[1:] + ([p[0]] if e.closed else [])))
    return []
for m in ("opus56", "gpt63"):
    # 01 柱數、軸線、外牆
    d = ezdxf.readfile(W/f"01_house_{m}/output.dxf"); ms = d.modelspace()
    cols = [e for e in ms.query('LWPOLYLINE[layer=="A-COLS"]') if e.closed]; sz = []
    for e in cols:
        p = np.array(e.get_points("xy")); s = p.max(0) - p.min(0); sz.append((round(s[0]), round(s[1]), round(p[:, 0].min()), round(p[:, 1].min())))
    plan = [c for c in sz if c[:2] == (400, 400)]; print(m, "01 平面柱 400×400:", len(plan), "支（兩層共 24）")
    meas = sorted({round(e.get_measurement()) for e in ms.query("DIMENSION")}); print("   標註量到的值含 9000/12000/4500/4000:", [v in meas for v in (9000, 12000, 4500, 4000)])
    # 03 等高線跟另外內插的差
    d = ezdxf.readfile(W/f"03_detention_{m}/output.dxf"); ms = d.modelspace()
    t = np.array([[float(v) for v in r] for r in list(csv.reader(open(R/"cases/03_detention/input/topo.csv")))[1:]]); f = LinearNDInterpolator(t[:, :2], t[:, 2])
    err = []; zs = 0; n = 0
    for e in ms.query("LWPOLYLINE POLYLINE LINE SPLINE"):
        if not e.dxf.layer.startswith("C-TOPO"): continue
        pts = [tuple(p)[:2] for p in (e.get_points("xy") if e.dxftype() == "LWPOLYLINE" else [v.dxf.location for v in e.vertices] if e.dxftype() == "POLYLINE" else e.control_points if e.dxftype() == "SPLINE" else [e.dxf.start, e.dxf.end])]
        z = f([p[0] for p in pts], [p[1] for p in pts]); z = z[~np.isnan(z)]; n += 1; zs += bool(e.dxf.get("elevation", 0))
        if len(z) > 3: lv = round(np.median(z)*2)/2; err += list(abs(z - lv))
    print(m, "03 等高線", n, "條，其中帶高程 Z 的", zs, "；跟另外內插的差 平均", round(float(np.mean(err)), 3), "m，最大", round(float(np.max(err)), 2), "m")
    box = [tuple(np.round(np.array(e.get_points("xy")).min(0), 2)) + tuple(np.round(np.array(e.get_points("xy")).max(0), 2)) for e in ms.query("LWPOLYLINE") if e.closed]
    print("   池內牆 (30,6)-(45,14):", any(np.allclose(b, (30, 6, 45, 14)) for b in box), "；平台 (14,22)-(46,42):", any(np.allclose(b, (14, 22, 46, 42)) for b in box))
    # 02 平面溝牆距中心線、斷面標註
    d = ezdxf.readfile(W/f"02_channel_{m}/output.dxf"); ms = d.modelspace(); vals = sorted({round(e.get_measurement(), 3) for e in ms.query("DIMENSION")}); print(m, "02 標註量到的值:", vals)
