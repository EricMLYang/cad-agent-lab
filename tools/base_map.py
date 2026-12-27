"""收到別人的底圖（建築、測量），先看懂再畫。只讀不改，產生三樣東西給人確認：
  底圖說明.md   單位、坐標、有幾塊圖、少了什麼、基地排水要找的東西找到沒
  圖層對照.csv  每個圖層看起來是什麼、怎麼猜的、多確定。人在最後一欄確認或改掉，碰撞檢查 clash_check.py 會用
  總覽.png、圖層縮圖.png
用法：python tools/base_map.py 底圖.dxf|底圖.dwg [輸出資料夾] [--sheet 2]
先看 總覽.png 決定要用哪一塊圖，再用 --sheet 指定，縮圖就只畫那一塊。
猜的不算數：沒把握的寫「不知道」，要有人確認過才能拿去畫圖。"""
import unicodedata, argparse, csv, math, re, tempfile
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from scipy.spatial import cKDTree
from flat import flat
from handoff_check import read

ROOT = Path(__file__).resolve().parents[1]
# 類別：（畫排水時怎麼用, 圖層名稱像什麼, 圖上的字像什麼）。由上往下比，先中先贏。
KIND = {
    "地界": ("不能超出", r"地界|地籍|基地線|基地範圍|界樁|用地範圍|計畫範圍|PROP|BNDY|BOUND|LOT.?LINE", r"地界|基地界線|基地範圍|界樁|境界線"),
    "建築線": ("要避開", r"建築線|退縮|SETB|BLDG?.?LINE", r"建築線|退縮"),
    "圍牆、擋土牆": ("要避開", r"圍牆|擋土|駁坎|FENCE|RETAIN|板牆|土牆|圍籬|柵欄", r"圍牆|擋土牆|駁坎"),
    "地下室、開挖範圍": ("要避開", r"地下(?!水|道)|開挖|連續壁|筏基|擋土樁|BASEMENT|BSMT|DIAPH|(?<![A-Z0-9])B[1-6]F?(?![A-Z0-9])", r"地下(室|[一二三四五\d]+[層樓F])|開挖(範圍|線|面)|連續壁|(?<![A-Z0-9])B[1-6]F(?!L)"),
    "排水": ("要接或要避開", r"溝|渠|排水|雨水|污水|箱涵|管涵|陰井|集水|滯洪|沉砂|暗管|RCP|HDPE|DRAI?N|DITCH|STRM|STORM|SEWER|SWR|(?<![A-Z])(DRN|RD)(?![A-Z])", r"(?<![A-Z])RD\s*[⌀Φφ∅%]|落水管|[水側明暗邊]溝|排水|陰井|集水井|雨水|污水|箱涵|溝底|滯洪|RCP|HDPE"),
    "其他管線、人孔": ("要避開", r"人孔|電力|電信|瓦斯|自來水|管線|消防|弱電|變壓器|配電|受電|化糞|電桿|電線桿|水管|油管|UTIL|ELEC|TELE|(?<![A-Z])GAS|PIPE|MANHOLE", r"瓦斯|電信|電力|台電|自來水|消防栓|管溝|變壓器|配電箱|受電箱|化糞池"),
    "河川、水體": ("要接或要避開", r"(?<!路)堤|護岸|河|溪|湖泊|池塘|乾池|蓄水池|埤|圳|水[庫壩閘系]|洩洪道|攔[河砂沙]|防砂|固床|蛇籠|沼澤|濕地|引水槽|RIVER|CREEK|STREAM|LEVEE|REVET", r"野溪|河川|護岸|堤防|池塘|水圳|埤塘"),
    "等高線、高程": ("查高程", r"等高線|計曲線|首曲線|間曲線|助曲線|高程|標高|測點|TOPO|CONTOUR|SPOT|(?<![A-Z])EL(?![A-Z])", r"(?<![A-Z])[EGF]\.?L\.?\s*[-+±]?\s*\d|^[-+±]\d{1,2}\.\d{2}$"),
    "坡頂、坡面": ("要避開", r"坡(頂|趾|面)|邊坡|示坡|SLOP|(?<![A-Z])GRAD(?!E)", r"坡頂|坡趾"),
    "道路、車道": ("查高程和路權", r"道路|車道|坡道|人行|路緣|緣石|停車|國道|省道|縣道|鄉道|小徑|路面|ROAD|RAMP|PARKING|CURB|PAVE", r"計畫道路|道路|車道|坡道|停車|人行道|\d\s*[mM公]尺?寬?.?路"),
    "植栽、景觀": ("可以關掉", r"植栽|樹|草地|綠化|景觀|鋪面|果園|水田|旱田|竹林|TREE|PLNT|PLANT|LANDS", r"喬木|灌木|草坪|植栽"),
    "門窗、室內、樓梯": ("可以關掉", r"門|窗|家具|傢俱|衛浴|廚具|樓梯|電梯|天花|裝修|設備|DOOR|WIND|GLAZ|FURN|FIXT|STRS|STAIR|CEIL|EQPM|FLOR|FNSH", None),
    "圖框、圖簽": ("可以關掉", r"圖框|圖簽|圖廓|圖名|圖號|FRAM|TITL|TTLB|BORDER|VPORT|VPRT|SHEET", r"圖號|圖名|繪圖|審核|設計者"),
    "尺寸": ("可以關掉", r"尺寸|標註|DIMS?(?![A-Z])|DIMENSION", None),
    "軸線": ("定位用", r"軸線|軸號|柱心|中心線|GRID|AXIS|(?<![A-Z])(CNTR|CENTER)", None),
    "立面、剖面、詳圖": ("不是平面，不要用", r"立面|剖面|詳圖|SECT|ELEVATION|DETL|DETAIL", None),
    "建物、牆、柱": ("要避開", r"房屋|建物|外牆|牆|柱|樓板|屋頂|WALL|COLS?(?![A-Z])|COLUMN|BLDG|BUILDING|ROOF|SLAB", None),
    "填充": ("可以關掉", r"填充|網底|HATCH|PATT|HATC", None),
    "文字": ("參考", r"文字|註記|說明|TEXT|ANNO|NOTE|IDEN", None),
}
NEED = {"地界": "溝和池不能超出去", "建築線": "", "建物、牆、柱": "一樓外牆和柱", "地下室、開挖範圍": "溝、池不能壓在地下室上，除非另外檢討", "排水": "往哪裡排、接在哪、溝底高多少", "其他管線、人孔": "", "等高線、高程": "現況和設計高程", "道路、車道": "車道坡道的高程", "圍牆、擋土牆": ""}
UNIT = {1: ("英吋", .0254), 2: ("英呎", .3048), 4: ("公釐", .001), 5: ("公分", .01), 6: ("公尺", 1.0)}
CODES = {r["編碼"]: r["名稱"] for r in csv.DictReader(open(ROOT/"common/地形圖編碼.csv", encoding="utf-8"))}

def same(s): return unicodedata.normalize("NFKC", s)   # 看起來一樣、內碼不同的字（從 PDF 貼來的「路」、全形英數）換成一般的字再比
def by_name(s): s = same(s); return next((k for k, (_, n, _) in KIND.items() if re.search(n, s, re.I)), None)

def guess(layer, texts, types):
    """回傳（是什麼, 怎麼猜的, 多確定）。"""
    layer, texts = same(layer), [same(t) for t in texts]; m = re.match(r"\s*(9\d{4}(?:\d\d)?[a-z]?)(?:\s*_\s*(.*))?$", layer); own = (m[2] or CODES.get(m[1], "")) if m else ""
    if own: k = by_name(own); return (k or f"其他（{own}）"), f"地形圖官方編碼 {m[1]}：{own}", "高"
    name = by_name(layer); hit = Counter(k for t in texts for k, (_, _, p) in KIND.items() if p and re.search(p, t)); top = hit.most_common(1)[0] if hit else None; total = sum(types.values())
    if types["DIMENSION"] > .5*total: return "尺寸", "大部分是標註物件", "高"
    said = f"圖上的字：{'、'.join([t for t in dict.fromkeys(texts) if re.search(KIND[top[0]][2], t)][:3])}" if top else ""
    if name and top and top[0] == name: return name, "圖層名稱和" + said, "高"
    if name in ("文字", "尺寸", "填充", "圖框、圖簽", "軸線"): return name, "圖層名稱", "中"
    if name and top and top[1] >= 2: return name, f"圖層名稱；但{said}，像「{top[0]}」", "低"
    if name: return name, "圖層名稱", "中"
    if top and top[1] >= max(2, .3*len(texts)): return top[0], said, "中"
    if top and top[1] >= .6*len(texts): return top[0], said, "低"
    if types["HATCH"] > .6*total: return "填充", "大部分是填充", "中"
    return "不知道", said and f"只有{said}", ""

def measure(e):
    try: return e.get_measurement()
    except Exception: return None

def units(doc, B, E):
    """幾種線索各投票。字高、標註長度、門寬是真實世界的尺寸，比檔頭可靠。E 是全部的線段。回傳（單位, 檔頭, 線索, 坐標像二度分帶嗎）。"""
    head = doc.header.get("$INSUNITS", 0); clue = []; vote = Counter(); scale = {u: s for u, (_, s) in UNIT.items() if u > 2}
    if head in UNIT: vote[head] += 1; clue.append(f"檔案寫的單位是{UNIT[head][0]}")
    else: clue.append("檔案沒寫單位" if not head else f"檔案寫的單位代號是 {head}，不常見")
    H = np.array([t[3] for t in B.txt if t[3] > 0])
    if len(H) >= 5:
        h = float(np.median(H)); far = {u: abs(math.log10(h*s/.25)) for u, s in scale.items()}; u = min(far, key=far.get); vote[u] += 2
        clue.append(f"字高多半是 {h:g}，是{UNIT[u][0]}的話，1:100 印出來是 {h*scale[u]*10:.1f} mm，合理")
    D = np.array([abs(v) for e in doc.modelspace().query("DIMENSION") if e.dimtype in (0, 1) and isinstance(v := measure(e), float) and v])
    if len(D) >= 10:
        q, h = np.percentile(D, 25), np.median(D); u = [u for u, s in scale.items() if .07 <= q*s <= 1.5 and .1 <= h*s <= 8]
        if len(u) == 1: vote[u[0]] += 2; clue.append(f"標註的長度多半是 {q:g}～{h:g}，是{UNIT[u[0]][0]}才像牆厚和門窗")
    A = np.array([(r, x, y) for _, r, a, x, y in B.arc if 25 <= a <= 100]).reshape(-1, 3)   # 門：圓弧的圓心接著一條跟半徑一樣長的門扇
    if len(A) and len(E):
        T = cKDTree(np.vstack([E[:, :2], E[:, 2:]])); W = np.tile(np.hypot(E[:, 2] - E[:, 0], E[:, 3] - E[:, 1]), 2); door = np.array([r for r, x, y in A if any(abs(W[k] - r) < .12*r for k in T.query_ball_point((x, y), .08*r))])
        n = {u: int(((door*s > .55) & (door*s < 1.25)).sum()) if len(door) else 0 for u, s in scale.items()}; u = max(n, key=n.get)
        if n[u] >= 5: vote[u] += 3; k = door[(door*scale[u] > .55) & (door*scale[u] < 1.25)]; clue.append(f"{n[u]} 個圓弧帶著一樣長的線，像門，半徑多半是 {np.median(k):g}，是{UNIT[u][0]}才合理")
    c = np.median(E[:, :2], 0); grid = False
    for u in (6, 5, 4):
        e, n = c*scale[u]
        if 1.4e5 < e < 3.6e5 and 2.4e6 < n < 2.95e6: vote[u] += 3; grid = True; clue.append(f"坐標換成{UNIT[u][0]}剛好落在台灣的二度分帶範圍（E {e:,.0f}、N {n:,.0f}）"); break
    return (vote.most_common(1)[0][0] if vote else 0), head, clue, grid

def frames(E, lo, hi):
    """圖框：左右兩條一樣長的直線，上下都有橫線連著。並排的圖常常共用邊線。"""
    H, W = (hi - lo)[1], (hi - lo)[0]; long = .15*min(H, W); dx, dy = np.abs(E[:, 2] - E[:, 0]), np.abs(E[:, 3] - E[:, 1]); x, y = np.sort(E[:, [0, 2]], 1), np.sort(E[:, [1, 3]], 1); R = []
    V = np.unique(np.c_[E[:, 0], y][(dy > long) & (dx < .002*dy)].round(6), axis=0); h = np.c_[E[:, 1], x][(dx > .3*long) & (dy < .002*dx)]; V = V[np.argsort(V[:, 1] - V[:, 2])][:600]; V = V[np.argsort(V[:, 0])]
    def cover(at, a, b, tol):
        S = h[(abs(h[:, 0] - at) < tol) & (h[:, 2] > a) & (h[:, 1] < b)]; end = a
        for _, p, q in S[np.argsort(S[:, 1])]:
            if p > end + tol: break
            end = max(end, q)
        return end >= b - tol
    for i, (a, y0, y1) in enumerate(V):
        L = y1 - y0; tol = .01*L
        for b, u0, u1 in V[i + 1:]:
            if b - a > .3*L and abs(u0 - y0) < tol and abs(u1 - y1) < tol and cover(y0, a, b, tol) and cover(y1, a, b, tol): R.append((a, y0, b, y1)); break
    size = lambda r: (r[2] - r[0])*(r[3] - r[1]); common = lambda r, s: max(0, min(r[2], s[2]) - max(r[0], s[0]))*max(0, min(r[3], s[3]) - max(r[1], s[1])); keep = []
    for r in sorted(set(R), key=size, reverse=True):
        kids = [s for s in R if s != r and common(r, s) > .98*size(s) and s[3] - s[1] > .5*(r[3] - r[1])]; kids = [k for k in kids if not any(q != k and common(k, q) > .98*size(k) for q in kids)]
        if len(kids) > 1 and sum(map(size, kids)) > .6*size(r): continue   # 裡面被好幾張並排的圖佔滿，不是一張圖
        if not any(common(r, k) > .5*size(r) for k in keep): keep.append(r)
    return keep

def datum(txt, parts, k):
    """建築圖的高程多半是相對的（1FL +30）。找「GL ±0 = EL. 24.05」這種字，再把各樓層換成絕對高程。回傳要寫進說明的一行。"""
    said, floor = {}, {}
    for l, x, y, h, t, *_ in txt:
        s = unicodedata.normalize("NFKC", t).replace("−", "-"); i = next((i for i, (_, a, b, _) in enumerate(parts, 1) if a[0] <= x <= b[0] and a[1] <= y <= b[1]), 0)
        for m in re.finditer(r"((?:GL|[BR]?\d*FL|±)[^=\n]{0,8})=\s*(?:E\.?\s?L\.?|高程|標高)?\s*\+?(-?\d+\.\d+)", s): said.setdefault(" ".join(m[0].split()), (i, m[1].strip(), float(m[2])))
        if m := re.fullmatch(r"\s*(GL|[BR]?\d*FL)\s*([±+-])\s*(\d+(?:\.\d+)?)\s*", s): floor[m[1]] = (-1 if m[2] == "-" else 1)*float(m[3])*(1 if "." in m[3] else k)
    if not floor and not said: return ""
    rel = "、".join(f"{n} {v:+.2f} m" for n, v in floor.items() if v)
    if not said: return f"- **高程是相對的（{rel or 'GL ±0'}），圖上找不到 GL ±0 等於 EL. 多少，要問**"
    if len({v for _, _, v in said.values()}) > 1: return "- **高程基準寫了好幾個，要問用哪一個**：" + "、".join(f"「{t}」（第 {i} 塊圖）" for t, (i, _, _) in said.items())
    t, (i, name, z) = next(iter(said.items())); own = re.match(r"GL|[BR]?\d*FL", name); z -= floor.get(own[0], 0) if own else 0
    return f"- **高程基準：{t}**（寫在第 {i} 塊圖）" + ("。換算：" + "、".join(f"{n} EL. {z + v:.2f}" for n, v in floor.items() if v) if rel else "")

def sheets(E, texts):
    """模型空間常常並排好幾張圖：先照圖框切，剩下的塗在格子上，連在一起的算一塊。回傳（[(線段數, 左下, 右上, 圖名)], 離很遠的線段數, 沒歸到哪一塊的）。"""
    P = (E[:, :2] + E[:, 2:])/2; lo, hi = np.percentile(P, .05, 0), np.percentile(P, 99.95, 0); w = (hi - lo).max() or 1; lo, hi = lo - .02*w, hi + .02*w; ok = ((P >= lo) & (P <= hi)).all(1); Q = P[ok]; out = []; least = max(20, .002*len(Q)); left = np.ones(len(Q), bool)
    F = frames(E, lo, hi); tall = max((f[3] - f[1] for f in F), default=0)
    for x0, y0, x1, y1 in F:
        k = (Q[:, 0] >= x0) & (Q[:, 0] <= x1) & (Q[:, 1] >= y0) & (Q[:, 1] <= y1)
        if k.sum() >= 20 and (y1 - y0 > .4*tall or k.sum() >= least): out.append((int(k.sum()), np.array([x0, y0]), np.array([x1, y1]))); left &= ~k
    Q = Q[left]
    if len(Q) >= least:
        cell = max(min(hi - lo)/150, w/2500); K = ((Q - lo)/cell).astype(int); size = ((hi - lo)/cell).astype(int) + 2; G = np.zeros(size, int); np.add.at(G, tuple(K.T), 1); ink = G > 0; R = E[ok][left]; n = np.minimum(np.ceil(np.hypot(R[:, 2] - R[:, 0], R[:, 3] - R[:, 1])/cell), 3000).astype(int) + 1   # 整條線都塗，不然稀疏的測量圖會碎掉
        i = np.repeat(np.arange(len(R)), n); t = (np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n))/np.maximum(n[i] - 1, 1); L = ((R[i, :2] + (R[i, 2:] - R[i, :2])*t[:, None] - lo)/cell).astype(int); L = L[((L >= 0) & (L < size)).all(1)]; ink[tuple(L.T)] = True
        for x in texts: k = ((np.array(x[1:3]) - lo)/cell).astype(int); ink[tuple(k)] |= bool(((k >= 0) & (k < size)).all()) if ((k >= 0) & (k < size)).all() else False
        lab, _ = ndimage.label(ndimage.binary_dilation(ink, np.ones((3, 3)), 5))
        for i, sl in enumerate(ndimage.find_objects(lab), 1):
            c = int(G[sl][lab[sl] == i].sum())
            if c >= max(least, .01*len(P)): out.append((c, lo + np.array([s.start for s in sl])*cell, lo + np.array([s.stop for s in sl])*cell))
    lost = int(sum(1 for q in Q if not any((q >= a).all() and (q <= b).all() for _, a, b in out))); done = []
    for c, a, b in out:
        T = [t[4].replace("\n", " ") for t in sorted((t for t in texts if a[0] <= t[1] <= b[0] and a[1] - .03*(b - a)[1] <= t[2] <= b[1]), key=lambda t: -t[3]) if len(t[4]) < 40]
        done.append((c, a, b, ([t for t in T if re.search(r"圖$|平面|立面|剖面|配置|詳圖|PLAN|ELEVATION|SECTION", t, re.I)] or T)[:2]))
    return sorted(done, key=lambda x: (-round(x[1][1]/w, 1), x[1][0])), int((~ok).sum()), lost

def where(S, T, parts):
    """這個圖層的東西在哪幾塊圖。"""
    C = np.vstack([(S[:, :2] + S[:, 2:])/2, np.array([[t[1], t[2]] for t in T]).reshape(-1, 2)]); return [i for i, (_, a, b, _) in enumerate(parts, 1) if ((C >= a) & (C <= b)).all(1).any()]

def paint(im, S, box, at, size, color):
    """把線段畫進一格；太小的線只點一下。"""
    if not len(S): return
    a, b = box; k = min(size[0]/max(b[0] - a[0], 1e-9), size[1]/max(b[1] - a[1], 1e-9))*.94; off = np.array(at) + (np.array(size) - (b - a)*k)/2; near = (S[:, [0, 2]].max(1) >= a[0]) & (S[:, [0, 2]].min(1) <= b[0]) & (S[:, [1, 3]].max(1) >= a[1]) & (S[:, [1, 3]].min(1) <= b[1]); S = S[near]
    X = np.stack([(S[:, 0] - a[0])*k + off[0], size[1] + 2*at[1] - ((S[:, 1] - a[1])*k + off[1]), (S[:, 2] - a[0])*k + off[0], size[1] + 2*at[1] - ((S[:, 3] - a[1])*k + off[1])], 1); X = np.unique(X.round().astype(int), axis=0); d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = at[0], at[1], at[0] + size[0], at[1] + size[1]; X = X[(X[:, [0, 2]].min(1) >= x0) & (X[:, [0, 2]].max(1) <= x1) & (X[:, [1, 3]].min(1) >= y0) & (X[:, [1, 3]].max(1) <= y1)]
    for l in X.tolist(): d.line(l, fill=color)

def font(n):
    for f in ("/System/Library/Fonts/PingFang.ttc", "/Library/Fonts/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "C:/Windows/Fonts/msjh.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
        if Path(f).exists(): return ImageFont.truetype(f, n)
    return ImageFont.load_default(n)

def pictures(out, rows, seg, every, parts, num):
    """總覽標出每一塊圖；縮圖一格一個圖層，灰色是整塊圖。"""
    lo, hi = np.min([p[1] for p in parts], 0), np.max([p[2] for p in parts], 0); W, H = 1800, int(min(1100, max(260, 1800*(hi - lo)[1]/(hi - lo)[0]))); im = Image.new("RGB", (W, H), "white"); paint(im, every, (lo, hi), (0, 0), im.size, (90, 90, 90)); d = ImageDraw.Draw(im); z = min(W/(hi - lo)[0], H/(hi - lo)[1])*.94; o = (np.array(im.size) - (hi - lo)*z)/2
    for i, (_, a, b, _) in enumerate(parts, 1): x0, y1 = (a - lo)*z + o; x1, y0 = (b - lo)*z + o; d.rectangle((x0, H - y0, x1, H - y1), outline=(220, 0, 0)); d.text((x0 + 4, H - y0 + 2), str(i), fill=(220, 0, 0), font=font(26))
    im.quantize(16).save(out/"總覽.png", optimize=True); show = [r for r in rows if len(seg.get(r[0], ())) and str(num) in r[6].split("、")][:48]; n, w, h = 8, 300, 230; im = Image.new("RGB", (n*w, max(1, math.ceil(len(show)/n))*h), "white"); d = ImageDraw.Draw(im); view = parts[num - 1][1:3]; gray = Image.new("RGB", (w, h - 24), "white"); paint(gray, every, view, (0, 0), gray.size, (225, 225, 225))
    for i, r in enumerate(show): x, y = i % n*w, i//n*h; im.paste(gray, (x, y + 24)); paint(im, seg[r[0]], view, (x, y + 24), gray.size, (0, 0, 0)); d.rectangle((x, y, x + w - 1, y + h - 1), outline=(150, 150, 150)); d.text((x + 4, y + 3), f"{r[0][:20]}｜{r[7][:8]}", fill=(200, 0, 0) if r[7] == "不知道" else (0, 0, 160), font=font(14))
    im.quantize(16).save(out/"圖層縮圖.png", optimize=True)

def main(src, out, pick=0):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); src = Path(src)
    with tempfile.TemporaryDirectory() as t:
        f = src
        if src.suffix.lower() == ".dwg": import dwg; f = Path(t, "a.dxf"); dwg.convert(src, f)
        doc = read(f)
    m = doc.modelspace(); B = flat(doc, m); seg = {l: B.lines(l) for l in B.seg}; every = np.concatenate(list(seg.values())) if seg else np.zeros((0, 4)); types, texts, names = (defaultdict(Counter), defaultdict(list), defaultdict(Counter))
    if len(every) < 20: raise SystemExit("模型空間幾乎沒有線，東西可能畫在配置裡，或都在外部參照")
    for (l, t), n in B.n.items(): types[l][t] += n
    for t in B.txt: texts[t[0]].append(t)
    for e in m.query("INSERT"): names[e.dxf.layer][e.dxf.name] += not e.dxf.name.startswith("*")
    unit, head, clue, grid = units(doc, B, every); uname, k = UNIT.get(unit, ("不知道", 1)); parts, far, lost = sheets(every, B.txt); parts = parts or [(len(every), every.reshape(-1, 2).min(0), every.reshape(-1, 2).max(0), [])]; num = pick or 1 + max(range(len(parts)), key=lambda i: parts[i][0]); L = {l.dxf.name: l for l in doc.layers}; rows = []
    for l in sorted(types, key=lambda x: -sum(types[x].values())):
        T = [t[4] for t in texts[l]]; a, why, sure = guess(l, T, types[l]); q = L.get(l); state = "關閉" if q is not None and q.is_off() else "凍結" if q is not None and q.is_frozen() else "開"
        rows.append([l, state, sum(types[l].values()), "、".join(f"{t} {n}" for t, n in types[l].most_common(3)), " / ".join(s.replace("\n", " ")[:16] for s, _ in Counter(T).most_common(4)), "、".join(n[:20] for n, c in names[l].most_common(3) if c), "、".join(map(str, where(seg.get(l, np.zeros((0, 4))), texts[l], parts))), a, KIND.get(a, ("要問",))[0], why, sure, ""])
    with open(out/"圖層對照.csv", "w", encoding="utf-8-sig", newline="") as fh: w = csv.writer(fh); w.writerow(["原圖層", "開關", "物件數", "主要物件", "圖上的字", "圖塊名稱", "在第幾塊圖", "看起來是", "畫排水時", "怎麼猜的", "多確定", "人確認"]); w.writerows(rows)
    pictures(out, rows, seg, every, parts, num)

    x = [(b.name, b.block.dxf.get("xref_path", "")) for b in doc.blocks if b.block is not None and b.block.is_xref]; odd = Counter(); size = lambda a, b: f"{(b - a)[0]*k:,.1f} × {(b - a)[1]*k:,.1f}"; no = [r for r in rows if r[7] == "不知道"]; hid = [r for r in rows if r[1] != "開"]
    for (_, t), n in B.n.items(): odd[t] += n*(t == "不認得" or "壞掉" in t or t in ("IMAGE", "OLE2FRAME", "ACAD_TABLE"))
    hand = [e.dxf.text for e in m.query("DIMENSION") if e.dxf.get("text", "") not in ("", "<>", " ")]; loose = sum(types[r[0]]["TEXT"] + types[r[0]]["MTEXT"] for r in rows if r[7] == "尺寸" and not types[r[0]]["DIMENSION"]); top = {r[0] for r in rows if r[7] == "等高線、高程"}; ele = [t[4].replace("\n", " ")[:16] for t in B.txt if re.search(KIND["等高線、高程"][2], t[4]) or t[0] in top and re.fullmatch(r"\s*-?\d+\.\d+\s*", t[4])]; on = lambda k: {int(i) for r in rows if r[7] == k for i in r[6].split("、") if i}; lot, under = on("地界"), on("地下室、開挖範圍"); z = {round(e.dxf.elevation, 2) for l in types if by_name(l) == "等高線、高程" for e in m.query(f'LWPOLYLINE[layer=="{l}"]')} if any(by_name(l) == "等高線、高程" and '"' not in l for l in types) else set()
    M = [f"# 底圖說明：{src.name}", "", "> 程式猜的初稿。**要有人確認過，才能拿去畫圖。** 原檔沒有動。", "", "## 單位和坐標", "", f"**{'看不出單位，要問' if not unit else f'應該是{uname}，乘 {k:g} 變成公尺'}**" + ("，**跟檔案寫的不一樣**" if unit and head and unit != head else ""), "", *[f"- {c}" for c in clue],
        "- 坐標：" + ("像二度分帶坐標。分不出 TWD97 還是 TWD67（差約 800 公尺），要問" if grid else "不是二度分帶坐標，是自己訂的。要跟測量圖對位，至少要兩個共同點"), *([f"- 有 {far:,} 個線段離主要的圖很遠，可能是誤畫的"] if far else []), "",
        f"## 這個檔裡有 {len(parts)} 塊圖", "", f"編號看 `總覽.png`，圖名是從裡面最大的字猜的。`圖層縮圖.png` 畫的是第 {num} 塊，要換就加 `--sheet`。", "", "| # | 圖名 | 寬 × 高（公尺） | 左下角（原坐標） | 線段 |", "|---|---|---|---|---|", *[f"| {i} | {'／'.join(n) or '看不出來'} | {size(a, b)} | {a[0]:,.1f}, {a[1]:,.1f} | {c:,} |" for i, (c, a, b, n) in enumerate(parts, 1)], *(["", f"另外有 {lost:,} 個線段零散，沒有歸到任何一塊。"] if lost else []), "",
        "## 畫基地排水要找的東西", "", "| 要找的 | 可能在哪個圖層 | 多確定 |", "|---|---|---|"]
    for a, why in NEED.items(): r = [r for r in rows if r[7] == a]; M.append(f"| {a}{f'（{why}）' if why else ''} | {'、'.join(f'`{v[0]}`' for v in r[:6]) or '**沒找到，要問**'} | {'、'.join(dict.fromkeys(v[10] for v in r)) or '—'} |")
    M += ["", "## 要注意的", "", *[f"- 外部參照 `{n}`，原本的路徑 `{p}`。{'檔案在旁邊' if (src.parent/Path(p.replace(chr(92), '/')).name).exists() else '**檔案沒有一起給**，那部分看不到'}" for n, p in x]]
    if under and lot and not under & lot:
        i, j = min(under), min(lot); d = parts[i - 1][1] - parts[j - 1][1]; M.append(f"- **地下室畫在第 {i} 塊圖，地界在第 {j} 塊**，要用軸線對起來，才知道溝和池有沒有壓到地下室。照兩塊圖的左下角算，要搬 ({-d[0]:,.1f}, {-d[1]:,.1f})，用軸線核對過再用")
    if hid: M.append(f"- {len(hid)} 個圖層關閉或凍結，但裡面有東西：" + "、".join(f"`{r[0]}`" for r in hid[:8]))
    if +odd: M.append("- 看不到內容的物件：" + "、".join(f"{t} {n} 個" for t, n in (+odd).most_common(6)))
    if hand: M.append(f"- {len(hand)} 個標註的數字是手打的，不一定等於實際長度，例如「{hand[0][:20]}」")
    if loose > 20: M.append(f"- 標註被炸開了，只剩散的線和 {loose} 個數字，長度要自己量")
    if line := datum(B.txt, parts, k): M.append(line)
    M.append(f"- 高程文字 {len(ele)} 個，例如 {'、'.join(list(dict.fromkeys(ele))[:6])}" if ele else "- **圖上沒有高程文字**。沒有高程就排不了水，要另外拿測量資料")
    if z: M.append("- 等高線" + ("都沒有帶高程，只有平面位置" if z == {0} else f"有帶高程，{min(z):g}～{max(z):g}"))
    M += [f"- {len(rows)} 個圖層有東西，{len(no)} 個看不出是什麼" + ("：" + "、".join(f"`{r[0]}`" for r in no[:12]) + ("…" if len(no) > 12 else "") if no else ""), "", "## 接下來", "", "1. 看兩張 PNG，在 `圖層對照.csv` 最後一欄寫下對的類別。不用的寫「不用」。", "2. 上面寫「要問」的，問給圖的人。", f"3. 跑 `tools/base_clean.py` 留下要用的那一塊，存成 DWG。我們的圖另外開一個檔，把它掛成外部參照，比例 {k:g}。**不要在底圖上直接畫。**", ""]
    (out/"底圖說明.md").write_text("\n".join(M), encoding="utf-8"); print(f"{out}：底圖說明.md、圖層對照.csv、總覽.png、圖層縮圖.png（第 {num} 塊圖）"); return rows, unit, parts

if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("src"); a.add_argument("out", nargs="?"); a.add_argument("--sheet", type=int, default=0); a = a.parse_args(); main(a.src, a.out or Path(a.src).stem + "_判讀", a.sheet)
