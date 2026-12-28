"""把兩版圖畫出來逐點比：畫面變了的每一塊，都要說得出是哪個物件改的。說不出來的就是漏報。
cad.py prove 會跑；手上兩個不相干的檔：python tools/look_diff.py 前.dxf 後.dxf [輸出資料夾]，有資料夾就存疊圖：紅色是拿掉的，藍色是新加的，灰色沒變
這是跟 dxf_diff.py 不同的路：那邊比檔案內容，這邊只看畫出來的樣子，兩邊互相對帳。"""

import json, sys
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dxf_diff as dd, pages
from records import Dxf, parse, spread

DPI = 110
MM = DPI / 25.4
BIG = 15_000_000  # 這麼大的檔，讀一次就要好幾秒，只畫有改到的那幾張


def _draw(job):
    path, sheets, got = job
    import preview

    doc, _ = preview.ready(path, got)
    out = []
    for n in sheets:
        if n not in doc.layout_names():
            out.append(None)
            continue
        fig = preview.draw(doc, n)
        fig.set_dpi(DPI)
        fig.canvas.draw()
        out.append(np.asarray(fig.canvas.buffer_rgba())[..., :3].copy())  # 不減色、不存檔，才不會把轉圖的誤差當成改了
        preview.plt.close(fig)
    return out


def _spots(job):
    """這些物件畫在每張圖的哪裡：{圖名: [(x0, y0, x1, y1) 公釐]}。圖塊裡面改的，算到每一個插入的地方。"""
    data, host, keys, got = job
    import shapely
    from rev_cloud import shapes, windows

    doc = parse(data)
    pages.lay_out(doc, got=got, drop=False)
    tol = 0.005 * {4: 1000, 5: 100}.get(doc.header.get("$INSUNITS"), 1)
    out = {}
    want = set(keys)
    inner = {doc.entitydb[k].dxf.owner for k in want if k in doc.entitydb}
    hot = {b.name for b in doc.blocks if b.block_record_handle in inner and not b.is_any_layout}
    while more := {
        b.name
        for b in doc.blocks
        if not b.is_any_layout and b.name not in hot and any(e.dxf.name in hot for e in b.query("INSERT"))
    }:
        hot |= more
    pick = lambda lay: [e for e in lay if e.dxf.handle in want or e.dxftype() == "INSERT" and e.dxf.name in hot]
    box = lambda S: [g.bounds for _, g, _ in S if not g.is_empty]
    M = [s for e in pick(doc.modelspace()) for s in shapes(e, tol)]
    for name in doc.layout_names_in_taborder():
        if name == "Model":
            continue
        lay = doc.paperspace(name)
        R = box([s for e in pick(lay) if e.dxftype() != "VIEWPORT" for s in shapes(e, 0.1)])
        for v in lay.query("VIEWPORT"):
            if v.dxf.handle in want:
                c, w, h = v.dxf.center, v.dxf.width / 2, v.dxf.height / 2
                R.append((c.x - w, c.y - h, c.x + w, c.y + h))
        for go, see, fz in windows(lay):
            R += [
                q.bounds
                for l, g, _ in M
                if l not in fz
                for q in [shapely.transform(g, go).intersection(see)]
                if not q.is_empty
            ]
        out[name] = R
    return out


def compare(a, b, c=None, out=None, pad=2.0, every=False):
    """回傳 [{sheet, changed 變了幾平方公釐, spots 幾塊, odd 說不出是誰改的 [(x0, y0, x1, y1) 公釐]}]。
    大檔只畫有改到的那幾張，沒畫的寫 {sheet, skipped: True}；圖層、線型這類設定有變，或 every，就每一張都畫。"""
    A, B = Dxf.open(a), Dxf.open(b)
    c = c or dd.compare(A, B)
    names, got = pages.names(b), pages.find(b)
    now, was = [*c["changed"], *c["added"]], [*c["changed"], *c["deleted"]]
    blocks = any(c["where"][k].startswith("圖塊「") for k in (*now, *was))
    body = lambda D, K: D.data if blocks else D.pick([*K, *(u.key for u in D.units if u.kind == "VIEWPORT")])
    S = spread(_spots, [(body(A, was), str(a), was, got), (body(B, now), str(b), now, got)])
    big = max(len(A.data), len(B.data)) > BIG
    see = [n for n in names if every or not big or c["settings"] or any(s.get(n) for s in S)]
    if big:  # 一個檔只讀一次，要畫的那幾張一起畫
        P = dict(zip(see, zip(*spread(_draw, [(str(a), see, got), (str(b), see, got)]))))
    else:
        pics = iter(spread(_draw, [(str(p), [n], got) for n in see for p in (a, b)]))
        P = {n: (next(pics)[0], next(pics)[0]) for n in see}
    res = []
    for n in names:
        if n not in P:
            res.append({"sheet": n, "skipped": True, "changed": 0, "spots": 0, "odd": []})
            continue
        x, y = P[n]
        if y is None:
            continue
        x = np.full_like(y, 255) if x is None else x
        if x.shape != y.shape:
            res.append({"sheet": n, "changed": None, "spots": 0, "odd": [], "note": "紙張大小變了"})
            continue
        near = lambda m: ndimage.binary_dilation(m, np.ones((3, 3)))
        gone, new = np.zeros(x.shape[:2], bool), np.zeros(x.shape[:2], bool)
        for p, q in zip(np.moveaxis(x, 2, 0), np.moveaxis(y, 2, 0)):  # 紅綠藍分開比，只換顏色也看得出來
            moved = (np.abs(p.astype(int) - q) > 70) & (np.minimum(p, q) < 190)
            gone |= moved & (p < q) & ~near(q < 190)
            new |= moved & (q < p) & ~near(p < 190)
        hot = gone | new  # 差一個點的不算，是反鋸齒
        x, y = x.min(2), y.min(2)
        ok = np.zeros(hot.shape, bool)
        H = hot.shape[0]
        for x0, y0, x1, y1 in (r for s in S for r in s.get(n, ())):
            ok[
                max(0, int(H - (y1 + pad) * MM)) : max(0, int(H - (y0 - pad) * MM) + 1),
                max(0, int((x0 - pad) * MM)) : max(0, int((x1 + pad) * MM) + 1),
            ] = True
        lab, k = ndimage.label(ndimage.binary_dilation(hot, np.ones((7, 7))))
        odd = []
        for i, sl in enumerate(ndimage.find_objects(lab), 1):
            m = hot[sl] & (lab[sl] == i)
            loose = m & ~ok[sl]
            if loose.sum() > max(6, 0.3 * m.sum()):
                r, q = sl
                odd.append(
                    tuple(round(v, 1) for v in (q.start / MM, (H - r.stop) / MM, q.stop / MM, (H - r.start) / MM))
                )
        res.append({"sheet": n, "changed": round(float(hot.sum()) / MM**2, 1), "spots": k, "odd": odd})
        if out and hot.any():
            im = np.full((*y.shape, 3), 255, np.uint8)
            im[(x < 190) & (y < 190)] = 150
            im[near(y < 190) & (x < 190)] = 150
            im[gone] = (215, 40, 40)
            im[new] = (30, 90, 220)
            Path(out).mkdir(parents=True, exist_ok=True)
            from ezdxf_fix import small

            small(Image.fromarray(im)).save(Path(out) / f"{n.replace('/', '_')}.png", optimize=True)
    return res


if __name__ == "__main__":
    r = compare(sys.argv[1], sys.argv[2], out=sys.argv[3] if len(sys.argv) > 3 else None)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(any(s["odd"] for s in r))
