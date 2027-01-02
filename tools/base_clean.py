"""清圖：照圖層對照表，把底圖留下畫排水用得到的，另存一份灰色的。原檔不動。
同時存一份同名的 DWG：AutoCAD 只看得到 DWG 的外部參照，所以圖裡掛 DWG，DXF 給我們的工具讀。
用法：python cad.py clean 底圖.dxf 圖層對照.csv 底圖_清.dxf --unit 公分 [--sheet 3] [--pair 0,0=250010.5,2750020.3 --pair 3000,0=…]
--sheet 只留 總覽.png 上的那一塊；--unit 寫確認過的單位，會改正檔頭。
--show 圖層,圖層 這些一定要看得到（像會擋到池子的樹）；--hide 圖層,圖層 不要看到；--only 圖層,圖層 只留這幾層（像另一張圖的地下室外牆）。
--pair 底圖坐標=測量坐標，給兩個以上的共同點，算出掛外部參照要用的位置、角度，和對不上多少。
對照表以「人確認」那一欄為準。「可以關掉」「不是平面」的圖層凍結，「不用」的刪掉，看不懂的留著。
存完會讀回來，跟原圖比留下的線有沒有少或移位。"""

import argparse, csv, io, math, sys
from collections import Counter
from pathlib import Path
import numpy as np
from ezdxf import xref
import dim_fix, domain  # noqa: F401　dim_fix：存出來的換行兩種電腦一樣
from base_map import KIND, UNIT, sheets, switch
from flat import flat
from handoff_check import layer_of, read, unknown
from records import wording


def fit(pairs, k):
    """底圖坐標乘上比例 k，再轉、再搬，最接近測量坐標的那一個。回傳（插入點, 角度, 各點差多少公尺, 照點算出來的比例）。"""
    A = np.array([p[:2] for p in pairs], float) * k
    B = np.array([p[2:] for p in pairs], float)
    a, b = A - A.mean(0), B - B.mean(0)
    r = math.atan2((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum(), (a * b).sum())
    R = np.array([[math.cos(r), math.sin(r)], [-math.sin(r), math.cos(r)]])
    t = B.mean(0) - A.mean(0) @ R
    return t, math.degrees(r), np.hypot(*(A @ R + t - B).T), k * math.sqrt((b**2).sum() / (a**2).sum())


def odd_one(pairs, k):
    """三點以上時，拿掉哪一點其他的就對得起來？回傳（第幾點, 那一點差多少公尺），沒有就 None。"""
    if len(pairs) < 4 or fit(pairs, k)[2].max() < 0.02:
        return None
    for i in range(len(pairs)):
        rest = pairs[:i] + pairs[i + 1 :]
        t, r, d, _ = fit(rest, k)
        if d.max() < 0.01:
            c, s = math.cos(math.radians(r)), math.sin(math.radians(r))
            x, y, u, v = pairs[i]
            return i, math.hypot(x * k * c - y * k * s + t[0] - u, x * k * s + y * k * c + t[1] - v), (t, r)


def clean(src, table, out, unit=0, sheet=0, show=(), only=(), dark=()):
    doc = read(src)
    switch(domain.load(near=src))
    m = doc.modelspace()
    B = flat(doc, m)
    rows = list(csv.DictReader(io.StringIO(wording(table))))
    kind = {r["原圖層"]: r["人確認"].strip() or r["看起來是"] for r in rows}
    hide = {l for l, k in kind.items() if KIND.get(k, ("",))[0] in ("可以關掉", "不是平面，不要用")}
    drop = {l for l, k in kind.items() if k == "不用" or only and l not in only}
    hide = hide - {*show, *only} | set(dark)
    box = None
    if sheet:
        _, a, b, *_ = sheets(np.concatenate([B.lines(l) for l in B.seg]), B.txt)[0][sheet - 1]
        box = (a, b)
    inside = set()
    for l in B.seg:
        for S, h in B.seg[l]:
            P = (S[:, :2] + S[:, 2:]) / 2
            inside |= {h} if box is None or ((P >= box[0]) & (P <= box[1])).all(1).any() else set()
    for _, x, y, _, _, h in B.txt:
        inside |= {h} if box is None or (box[0] <= (x, y)).all() and ((x, y) <= box[1]).all() else set()
    keep = [
        e
        for e in m
        if not unknown(e)
        and e.dxf.handle in inside
        and layer_of(e) not in drop
        and not (layer_of(e) in hide and e.dxftype() != "INSERT")
    ]
    lost = Counter(e.dxftype() for e in m if unknown(e))
    new = xref.write_block(keep)
    for v in ("$LTSCALE", "$PSLTSCALE", "$MEASUREMENT", "$PDMODE", "$PDSIZE"):
        if v in doc.header:
            new.header[v] = doc.header[v]
    new.header["$INSUNITS"] = unit or doc.header.get("$INSUNITS", 0)
    new.header["$DIMSTYLE"] = "Standard"
    for l in new.layers:
        l.color = 9 if kind.get(l.dxf.name) in ("植栽、景觀", "文字", "軸線") else 8
        l.dxf.discard("true_color")
        q = doc.layers.get(l.dxf.name) if l.dxf.name in doc.layers else None
        l.dxf.lineweight = 13
        if l.dxf.name in hide | drop:
            l.freeze()
        elif q is not None and (q.is_frozen() or q.is_off()):
            l.freeze()
    for e in new.entitydb.values():  # 底圖一律跟著圖層的灰色，才不會搶過新畫的
        if hasattr(e, "dxf") and e.dxf.is_supported("color") and e.dxf.is_supported("layer") and e.dxftype() != "LAYER":
            e.dxf.discard("color")
            e.dxf.discard("true_color")
    new.saveas(out)
    C = flat(d2 := read(out), d2.modelspace())
    own = {e.dxf.handle for e in keep}
    bad = []  # 留下的每一條線都要在，位置不能動
    for l in B.seg:
        S = [s for s, h in B.seg[l] if h in own]
        S = np.concatenate(S) if S else np.zeros((0, 4))
        T = C.lines(l)
        o = lambda X: X[np.lexsort(X.round(4).T)]
        if len(S) != len(T) or len(S) and not np.allclose(o(S), o(T), atol=1e-3):
            bad.append(f"{l}：原圖 {len(S)} 段，清完 {len(T)} 段")
    return (
        len(m),
        len(keep),
        sorted(hide & {l.dxf.name for l in new.layers}),
        [r["原圖層"] for r in rows if kind[r["原圖層"]] == "不知道" and r["原圖層"] in C.seg],
        lost,
        bad,
        any(r["人確認"].strip() for r in rows),
    )


def cli(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py clean", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("src", metavar="底圖", help="DXF 或 DWG，只讀不改")
    a.add_argument("table", metavar="圖層對照.csv", help="base 產生、人確認過的那一份")
    a.add_argument("out", metavar="清好的.dxf", help="存到哪裡，旁邊會多一份同名的 DWG")
    a.add_argument("--unit", choices=[n for n, _ in UNIT.values()], help="確認過的單位，會改正檔頭")
    a.add_argument("--sheet", type=int, default=0, help="只留總覽.png 上的第幾塊")
    a.add_argument(
        "--pair", action="append", default=[], help="共同點：底圖坐標=測量坐標，像 0,0=250010.5,2750020.3，給兩個以上"
    )
    a.add_argument("--show", default="", help="這些圖層一定要看得到")
    a.add_argument("--only", default="", help="只留這幾層")
    a.add_argument("--hide", default="", help="這些圖層不要看到")
    a = a.parse_args(argv)
    u = next((k for k, (n, _) in UNIT.items() if n == a.unit), 0)
    n, k, hid, q, lost, bad, ok = clean(
        a.src, a.table, a.out, u, a.sheet, *(tuple(x for x in v.split(",") if x) for v in (a.show, a.only, a.hide))
    )
    print(
        f"{a.out}　{Path(a.out).stat().st_size / 1e6:.1f} MB（原檔 {Path(a.src).stat().st_size / 1e6:.1f} MB），留下 {k:,}／{n:,} 個物件"
    )
    if not ok:
        print("注意：圖層對照表還沒有人確認過，是照程式猜的清")
    if hid:
        print(f"凍結的圖層 {len(hid)} 個：" + "、".join(hid[:10]))
    if q:
        print(f"看不懂、先留著的圖層 {len(q)} 個：" + "、".join(q[:10]))
    if lost:
        print("帶不走的物件：" + "、".join(f"{t} {n} 個" for t, n in lost.items()))
    print("核對：" + ("留下的線跟原圖一條不差" if not bad else "**有不同** " + "；".join(bad[:6])))
    import outfit

    if outfit.runtime()[0]:
        import dwg

        w = Path(a.out).with_suffix(".dwg")
        changed, no, n, _ = dwg.to_dwg(a.out, w)
        print(
            f"{w}　{w.stat().st_size / 1e6:.1f} MB，掛外部參照用這個。"
            + (f"讀回來比 {n:,} 個物件，全部一樣" if not no else "**跟 DXF 不同** " + "；".join(no[:4]))
            + "".join(f"。{q}" for q in changed if dwg.LOST in q)
        )
        bad += no
    else:
        print(
            f"沒有 .NET，沒存 DWG，AutoCAD 會看不到外部參照。{outfit.how('.NET')}，或用 AutoCAD 開 DXF 另存成同名的 DWG"
        )
    if a.pair:
        s = UNIT[u or 6][1]
        P = [tuple(float(v) for v in p.replace("=", ",").split(",")) for p in a.pair]
        t, r, d, real = fit(P, s)
        print(f"掛外部參照：insert=({t[0]:.4f}, {t[1]:.4f})，scale={s:g}，rotation={r:.6f}")
        print(
            f"共同點對不上最多 {d.max() * 1000:.0f} mm"
            + (
                f"；照這些點算，比例應該是 {real:.6g}，**跟 {s:g} 差 {abs(real / s - 1):.2%}，先查清楚**"
                if abs(real / s - 1) > 0.001
                else ""
            )
        )
        if o := odd_one(P, s):
            i, g, (t, r) = o
            print(
                f"**第 {i + 1} 點有問題**：拿掉它，其他點都對得起來，它自己差 {g * 1000:.0f} mm。要問是哪一份錯。用其他點算：insert=({t[0]:.4f}, {t[1]:.4f})，rotation={r:.6f}"
            )
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(cli())
