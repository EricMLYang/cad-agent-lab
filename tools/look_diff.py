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


def seen_at(R, k):
    """這個物件印在哪：[(圖名, [左, 下, 右, 上])]。有圖紙的是圖紙 mm，沒有的是模型的坐標。用建好的索引，不重讀圖。"""
    out = []
    for r in R.tagged(k.split("/")[-1])[:12]:
        if r["x"] is None:
            continue
        b = [r["x0"], r["y0"], r["x1"], r["y1"]] if r["x0"] is not None else [r["x"], r["y"]] * 2
        if r["space"] != "Model" or not R.views:
            mm = next((s.get("mm", 1) for s in R.sheets if s["name"] == r["space"]), 1) if r["space"] != "Model" else 1
            out.append((r["space"], [v * mm for v in b]))
            continue
        on = {n for n, *_ in R.printed(r)}
        for n, v in R.views:
            if n not in on:
                continue
            mm = next(s.get("mm", 1) for s in R.sheets if s["name"] == n)
            X, Y = R.to_paper(v, np.array([b[0], b[2], b[2], b[0]], float), np.array([b[1], b[1], b[3], b[3]], float))
            w = v["box"]
            q = [max(X.min(), w[0]), max(Y.min(), w[1]), min(X.max(), w[2]), min(Y.max(), w[3])]
            if q[0] <= q[2] and q[1] <= q[3]:
                out.append((n, [float(x) * mm for x in q]))
    return out


def spots(RA, RB, c):
    """改到的地方：[(圖名, 範圍, 哪幾個編號)]，靠在一起的併成一塊，改得多的在前；還有每一個物件自己的 [(圖名, 範圍, 編號)]。"""
    L = [(n, q, k) for R, K in ((RA, [*c["changed"], *c["deleted"]]), (RB, [*c["changed"], *c["added"]])) for k in K[:300] for n, q in seen_at(R, k)]  # fmt: skip
    if not L:
        return [], []
    pad = 12 if RB.views else 2 * max(float(np.median([max(q[2] - q[0], q[3] - q[1]) for _, q, _ in L])), 1e-6)
    out = []
    for n, q, k in L:
        q, K = [q[0] - pad, q[1] - pad, q[2] + pad, q[3] + pad], {k}
        near = lambda o: o[0] == n and o[1][0] < q[2] and o[1][2] > q[0] and o[1][1] < q[3] and o[1][3] > q[1]
        while hit := next(filter(near, out), None):
            out.remove(hit)
            q = [min(q[0], hit[1][0]), min(q[1], hit[1][1]), max(q[2], hit[1][2]), max(q[3], hit[1][3])]
            K |= hit[2]
        out.append((n, q, K))
    return sorted(out, key=lambda o: -len(o[2])), L


def show(a, b, c, out, most=6, wide=560):
    """改之前、改之後並排的一張圖，改到的地方塗黃，傳給人看用。回傳畫了幾塊、一共幾塊。"""
    from PIL import ImageDraw
    from base_map import font
    from marks import pieces
    from names import clean
    from read import Reader, clip, look, short
    from tempfile import TemporaryDirectory

    RA, RB = Reader(a, quiet=True), Reader(b, quiet=True)
    P, L = spots(RA, RB, c)
    if not P:
        return 0, 0
    paper = P[0][0] != "Model"
    rows = []

    def say(k):
        """這個物件怎麼了，幾個字。整段字只說改的那一段。"""
        if k not in c["changed"]:
            return "刪掉" if k in c["deleted"] else "新加的"
        out = []
        for d in c["changed"][k][:3]:
            if len(d) > 2 and "文字" in str(d[0]):
                out += [f"{a or '（空）'} → {b or '（拿掉）'}" for a, b in pieces(clean(str(d[1])), clean(str(d[2])))]
            else:
                out.append({"位置": "搬了"}.get(str(d[0]), str(d[0])))
        return "、".join(dict.fromkeys(out))

    with TemporaryDirectory(ignore_cleanup_errors=True) as t:
        for i, (n, q, K) in enumerate(P[:most]):
            need = (110, 70) if paper else (0, 0)
            for j in (0, 1):  # 太小的一塊要看得到旁邊是什麼
                if (gap := need[j] - (q[j + 2] - q[j])) > 0:
                    q[j], q[j + 2] = q[j] - gap / 2, q[j + 2] + gap / 2
            at = ",".join(f"{v:.6g}" for v in q) + (f"@{n}" if paper else "")
            two = []
            for R, no in ((RA, "added"), (RB, "deleted")):
                try:
                    r = look(R, at, px=wide, out=Path(t) / f"{i}{no}.png")
                except Exception:  # 這張圖那一版還沒有
                    two.append(None)
                    continue
                im = Image.open(r["png"]).convert("RGB")
                k, edge = (im.width - 34) / (q[2] - q[0]), 34
                m = Image.new("RGB", im.size, "white")
                d = ImageDraw.Draw(m)
                for n2, s, kk in L:
                    if n2 == n and kk in K and kk not in c[no]:
                        d.rectangle((edge + (s[0] - q[0]) * k - 3, im.height - edge - (s[3] - q[1]) * k - 3, edge + (s[2] - q[0]) * k + 3, im.height - edge - (s[1] - q[1]) * k + 3), fill=(255, 236, 120))  # fmt: skip
                two.append(Image.fromarray(np.minimum(np.asarray(im), np.asarray(m))))
            w = dict.fromkeys(x for k in sorted(K) if (x := say(k)))
            rows.append((f"{i + 1}　{short(n) if paper else ''}　{clip('；'.join(w), 60)}", two))
    h = [max(im.height for im in two if im) + 34 for _, two in rows]
    page = Image.new("RGB", (2 * wide + 30, sum(h) + 40), "white")
    d = ImageDraw.Draw(page)
    d.text((40, 8), "改之前", fill=(120, 120, 120), font=font(18))
    d.text((wide + 60, 8), "改之後", fill=(0, 90, 200), font=font(18))
    y = 40
    for (head, two), step in zip(rows, h):
        d.rectangle((0, y, page.width, y + 28), fill=(242, 242, 242))
        d.text((10, y + 4), head, fill=(0, 0, 0), font=font(16))
        for im, x in zip(two, (0, wide + 24)):
            page.paste(im, (x, y + 30)) if im else 0
        y += step
    from ezdxf_fix import small

    small(page).save(out, optimize=True)
    return len(rows), len(P)


if __name__ == "__main__":
    r = compare(sys.argv[1], sys.argv[2], out=sys.argv[3] if len(sys.argv) > 3 else None)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(any(s["odd"] for s in r))
