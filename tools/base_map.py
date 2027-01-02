"""收到別人的底圖（建築、測量），先看懂再畫。只讀不改，產生三樣東西給人確認：
  底圖說明.md   單位、坐標、有幾塊圖、少了什麼、基地排水要找的東西找到沒
  圖層對照.csv  每個圖層看起來是什麼、怎麼猜的、多確定。人在最後一欄確認或改掉，cad.py check 查碰撞時會用
  總覽.png、圖層縮圖.png
用法：python cad.py base 底圖.dxf|底圖.dwg [輸出資料夾] [--sheet 2]
先看 總覽.png 決定要用哪一塊圖，再用 --sheet 指定，縮圖就只畫那一塊。
猜的不算數：沒把握的寫「不知道」，要有人確認過才能拿去畫圖。"""

import argparse, csv, math, re, sys, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from scipy.spatial import cKDTree
import domain
from ezdxf_fix import small
from flat import flat
from handoff_check import read, vports
import pages
from pages import mm, nice

ROOT = Path(__file__).resolve().parents[1]
# 類別：（怎麼看待它, 圖層名稱像什麼, 圖上的字像什麼）。內容在領域包 domains/ 裡，這裡先放預設的，main() 再換成這個案子用的
_D = domain.load()
KIND, NEED = dict(_D.kind), dict(_D.need)


def switch(D):
    global _D
    _D = D
    [(a.clear(), a.update(b)) for a, b in ((KIND, D.kind), (NEED, D.need))]


UNIT = {1: ("英吋", 0.0254), 2: ("英呎", 0.3048), 4: ("公釐", 0.001), 5: ("公分", 0.01), 6: ("公尺", 1.0)}


NUM = re.compile(
    r"""(?i)[A-Z]{0,2}[-.]?\d{0,3}'{0,2}|(?:STA|EL|WL|GL|CH)[.: ]*[-+]?\d[\d.+]*|[-+±φØ⌀\d.,×x*@%/:()\s"”]+m{0,2}[²³]?"""
)  # 軸號、尺寸、標高、樁號，不會是圖名


FEET = re.compile(
    r"""(?i)(?<![a-z\d.])\d[\d,]*(?:\.\d+)?\s*(?:ft|feet|foot|lf|l\.f|sf|s\.f|sq\.?\s?ft|cfs|gpm|psi|ksi|kips?|acres?)\b|\d\s*'\s*-?\s*\d+[\s\d/]*"|\d\s*"\s*=\s*\d+\s*'|\d\d'\s+[a-z]{3}|(?<!["\d.])\d*(?:\.\d+|\d/\d+)\s*(?:"|''|”|in\b)"""
)  # 50 FT、12'-6"、1"=40'、50' BUFFER、0.3125"、3/8"。單獨的 1' 是軸號，不算
SAYS = re.compile(  # 圖上自己寫的單位
    r"(?i)(?:units?|dimensions?|單位)[^\n]{0,24}?(?<![a-z])(mm|millimet\w+|公釐|毫米|cm|centimet\w+|公分|厘米|m|met(?:er|re)s?|公尺|米|inch(?:es)?|feet|ft)(?![a-z])"
)
SAID = {
    "mm": 4,
    "mi": 4,
    "公釐": 4,
    "毫米": 4,
    "cm": 5,
    "ce": 5,
    "公分": 5,
    "厘米": 5,
    "m": 6,
    "me": 6,
    "公尺": 6,
    "米": 6,
    "in": 1,
    "fe": 2,
    "ft": 2,
}
METER = re.compile(
    r"(?i)(?<![a-z\d.])\d[\d,]*(?:\.\d+)?\s*(?:mm|cm|km|m|m2|m3|m²|m³|㎡|cms|ha|kgf|mpa)(?![a-z])|公尺|公分|公釐|公頃|厘米|毫米|平方米"
)


SIZED = re.compile(  # 寫了單位的長度：1590mm、1540×600×2750mm、12.5 m
    r"(?i)(?<![\d.,A-Za-z])(\d[\d,]*(?:\.\d+)?(?:\s*[x×*]\s*\d[\d,]*(?:\.\d+)?)*)\s*(mm|cm|m|公釐|毫米|公分|厘米|公尺|米)(?![a-z²³23/])"
)
SCALE = re.compile(r"(?<![A-Za-z\d.:：/])1\s*[:：/]\s*(\d+)(?![\d.:/])")
SLOPE = re.compile(r"(?i)坡|勾配|洩水|slope|grade|fall|(?<![a-z])[si]\s*[=＝]")  # 1/100 是坡度，不是比例
NAMED = re.compile(r"(?i)圖|剖面|scale|plan|section|detail|elevation")  # 「A-A 剖面圖 S=1:20」是圖名，S 是比例


def matched(texts, D):
    """圖上寫了單位的長度，跟標註量到的對不對得起來：寫 1590mm、標註量到 1590，一個單位就是一公釐。
    回傳 (單位, 對到的例子)。5、20、100 這種整數不管換成哪一種都碰得到，所以要兩個以上不同的長度，
    裡面至少一個有三位以上的有效數字，而且比別的單位多一倍。"""
    got = defaultdict(dict)
    V = np.unique(np.round(D[D > 0], 4))
    for t in texts:
        for m in SIZED.finditer(t) if len(V) else ():
            u = m[2].lower()
            k = UNIT[SAID.get(u, SAID.get(u[:2]))][1]
            for n in re.findall(r"\d[\d,]*(?:\.\d+)?", m[1]):
                x = float(n.replace(",", "")) * k
                for c in (4, 5, 6) if x > 0 else ():
                    if np.any(np.abs(V * UNIT[c][1] - x) < 0.001 * x):
                        got[c].setdefault(round(x, 6), f"{n}{m[2]}")
    L = sorted(((len(g), c) for c, g in got.items()), reverse=True)
    if not L or L[0][0] < 2 or len(L) > 1 and L[0][0] < 2 * L[1][0]:
        return 0, []
    if not any(len(re.sub(r"\D", "", re.match(r"[\d,.]+", x)[0]).strip("0")) > 2 for x in got[L[0][1]].values()):
        return 0, []
    return L[0][1], list(got[L[0][1]].values())[:3]


STATION = re.compile(r"(?i)(?<![\d.+])(\d{1,3})\s*k?\s*\+\s*(\d{3}(?:\.\d+)?)(?![\d.])")  # 樁號 0+700、0K+700
LENGTH = re.compile(
    r"(?<![A-Za-z])L\s*[=＝]\s*(\d[\d,]*(?:\.\d+)?)\s*m(?![A-Za-z\d²³])|(?:全長|總長|長度?)\s*[=＝:：約]?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:m(?![A-Za-z\d²³])|公尺|米)"
)
stations = lambda t: [int(a) * 1000 + float(b) for a, b in STATION.findall(t)]


def by_station(txt):
    """樁號之間隔多遠：0+100 和 0+200 畫在圖上差幾個單位，一公尺就是幾個單位。說法不一致、不到三段的不算。"""
    P = sorted({(s[0], t[1], t[2]) for t in txt if len(t[4]) < 24 and len(s := stations(t[4])) == 1})
    R = [math.hypot(b[1] - a[1], b[2] - a[2]) / (b[0] - a[0]) for a, b in zip(P, P[1:]) if 5 <= b[0] - a[0] <= 1000]
    if len(R) < 3 or (r := float(np.median(R))) <= 0 or np.mean(np.abs(np.array(R) / r - 1) < 0.1) < 0.7:
        return 0, ""
    u = next((c for c in (4, 5, 6) if abs(r * UNIT[c][1] - 1) < 0.1), 0)
    return u, f"樁號隔 1 公尺，圖上隔 {r:.4g} 個單位"


def longest(texts):
    """圖上寫的最長的一段有幾公尺：L=890.1 m，或同一行寫的 0+700 – 1+590。"""
    L = [(max(s) - min(s), t) for t in texts if len(s := stations(t)) > 1]
    L += [(float((m[1] or m[2]).replace(",", "")), t) for t in texts for m in LENGTH.finditer(t)]
    return max(L, default=(0, ""))


def imperial(doc, texts):
    """圖上的字用的是不是英制：回傳寫英制的例子，不是就空的。檔頭寫英呎的，圖上沒有公制的字就算；別的要字講得清楚。"""
    head = doc.header.get("$INSUNITS", 0)
    ft = list(dict.fromkeys(m[0].strip() for t in texts if (m := FEET.search(t))))
    n, m = sum(bool(FEET.search(t)) for t in texts), sum(bool(METER.search(t)) for t in texts)
    return ft[:3] if n and n > 2 * m and (n > 2 or head in (1, 2)) else []


def by_name(s):
    return domain.by_name(KIND, s)


def guess(layer, texts, types):
    return domain.guess(_D, layer, texts, types)


def measure(e):
    try:
        return e.get_measurement()
    except Exception:
        return None


def feet_inches(doc):
    """標註印的是呎吋（20'、5'-4 3/8"），量到多少：印 20'、量到 240，一個單位就是一英吋。檔頭常常寫錯，這個不會。
    回傳（單位, 例子）；不到兩個、說法不一致的不算。"""
    C, eg = Counter(), {}
    for e in doc.modelspace().query("DIMENSION"):
        if e.dimtype not in (0, 1) or not isinstance(v := measure(e), float) or not v:
            continue
        t = printed(e)
        if not (m := re.fullmatch(r"""\s*(\d+)\s*'\s*(?:-?\s*[\d\s./]+"?)?\s*""", t)) or not int(m[1]):
            continue
        for u, k in ((1, 1), (2, 12)):
            if -0.5 <= abs(v) * k - 12 * int(m[1]) <= 12.5:
                C[u] += 1
                eg.setdefault(u, f"標註印 {t.strip()}，量到 {abs(v):.4g}")
    n = sum(C.values())
    return next(((u, eg[u]) for u, k in C.items() if n > 1 and k >= 0.8 * n), (0, ""))


def two_ways(doc):
    """標註印的字有兩種寫法嗎：(印呎吋的有哪些, 印小數而且跟量到的一樣的有哪些)。範本的設定說用呎吋，不一定真的用；一個檔也可能混了兩種單位。"""
    inch, plain = [], []
    for e in doc.modelspace().query("DIMENSION"):
        if e.dimtype not in (0, 1) or not isinstance(v := measure(e), float) or not v:
            continue
        t = printed(e).strip()
        if re.fullmatch(r"""[\d\s./'-]*\d\s*['"]""", t):
            inch.append(t)
        elif re.fullmatch(r"\d+[.,]\d+", t) and abs(float(t.replace(",", ".")) - abs(v)) < 0.01:
            plain.append(t)
    return inch, plain


def soft_inch(R):
    """英制的圖換成公釐的：圓弧半徑多半是半英吋（12.7）的整數倍，又不是 5 公釐的整數倍。R 是每個圓弧的半徑。回傳最常見的三個。"""
    R = np.round(np.array([r for r in R if r > 6], float), 3)
    off = lambda d: np.abs(R / d - np.round(R / d)) * d < 0.002
    if len(R) < 15 or off(12.7).mean() < 0.6 or off(5).mean() > 0.3:
        return []
    best = [v for v, _ in Counter(R[off(12.7)].tolist()).most_common(3)]
    return best if len(best) > 2 else []


def printed(e):
    """標註印出來的字。索引那邊給的是精簡過的，字放在 said。"""
    if (t := getattr(e, "said", None)) is not None:
        return t
    try:
        return next((x.plain_text() for x in e.get_geometry_block() or () if x.dxftype() in ("TEXT", "MTEXT")), "")
    except Exception:
        return ""


def shown_at(doc):
    """圖紙視埠最常用的比例：模型一個單位在紙上是幾公釐。沒有圖紙是 0。"""
    P = Counter(
        round(s * mm(l.dxf), 6)
        for l in getattr(doc, "layouts", ())
        if l.name != "Model"
        for _, s, _ in vports(l)
        if nice(1 / s) or any(e.dxftype() != "VIEWPORT" for e in l)  # 沒人用的 Layout1 不算
    )
    return P.most_common(1)[0][0] if P else 0


def sheet_drawn(E):
    """圖上有沒有畫出一張紙的邊：剛好 594×420 這種長方形，而且線多半在裡面。回傳紙的名稱，沒有是空的。"""
    dx, dy = np.abs(E[:, 2] - E[:, 0]), np.abs(E[:, 3] - E[:, 1])
    mid = (E[:, :2] + E[:, 2:]) / 2
    for name, ab in pages.PAPER.items():
        for w, h in (ab, ab[::-1]):
            A, V = E[(dy < 0.01) & (abs(dx - w) < 0.001 * w)], E[(dx < 0.01) & (abs(dy - h) < 0.001 * h)]
            for x, y in {(round(min(a[0], a[2]), 2), round(a[1], 2)) for a in A[:50]}:
                left = (abs(V[:, 0] - x) < 0.05) & (abs(np.minimum(V[:, 1], V[:, 3]) - y) < 0.05)
                if left.any() and ((mid >= (x - 1, y - 1)) & (mid <= (x + w + 1, y + h + 1))).all(1).mean() > 0.9:
                    return name
    return ""


def plotted(head, E, H=(), texts=()):
    """整張照紙的大小畫的嗎：全部的線用公釐（檔案寫英吋的用英吋）看，剛好是一張紙或它的圖框，又擺在原點旁邊，字也是印出來看得到的大小。
    鑽孔柱狀圖、零件圖、程式出的剖面常這樣畫，量到的是紙上的長度。檔案寫公尺的也有寫錯的；圖上有寫 1:1000 的不算，那真的是公尺。回傳紙的名稱，不是就空的。"""
    if head not in (1, 4, 5, 6) or not len(E):
        return ""
    if head > 4 and any(re.search(rf"1\s*[:：/]\s*{1000 if head == 6 else 10}(?!\d)", t) for t in texts):
        return ""
    P = E.reshape(-1, 2) * (25.4 if head == 1 else 1)
    (x0, y0), (x1, y1) = P.min(0), P.max(0)
    w, h = max(x1 - x0, y1 - y0), min(x1 - x0, y1 - y0)
    h_ = float(np.median(H)) * (25.4 if head == 1 else 1) if len(H) else 2.5
    if not 1.2 <= h_ <= 9:
        return ""
    if head != 1 and (name := sheet_drawn(E)):  # 圖框外面還有幾樣東西的，看紙的邊線
        return name
    if max(abs(x0), abs(y0)) > 40:
        return ""
    for name, (a, b) in (pages.INCH if head == 1 else pages.PAPER).items():
        if abs(a - w) < 0.01 * a and abs(b - h) < 0.01 * b or 4 <= a - w <= 45 and 4 <= b - h <= 30:
            return name
    return ""


def units(doc, B, E, shown=0):
    """幾種線索各投票。字高、標註長度、門寬是真實世界的尺寸，比檔頭可靠。E 是全部的線段。回傳（單位, 檔頭, 線索, 坐標像哪一種國家坐標）。"""
    head = doc.header.get("$INSUNITS", 0)
    clue = []
    vote = Counter()
    said = imperial(doc, [t[4] for t in B.txt])
    size = {u: s for u, (_, s) in UNIT.items()}
    scale = {u: s for u, s in size.items() if (u <= 2) == bool(said)}  # 圖上寫的是哪一種，就只從那一種裡面挑
    han = [t[4] for t in B.txt if re.search(r"[A-Za-z\u3040-\u30ff\u4e00-\u9fff]{2}", t[4])]
    east = sum(bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]{2}", t)) for t in han)
    told, wrong = head, head in (1, 2) and not said and east > 4 and east * 2 > len(han)
    if wrong:  # 中日文的圖不用英吋畫，是拿英制範本開的
        head = 4
        clue.append(f"檔案寫的單位是{UNIT[told][0]}，但是圖上多半是中日文，沒有一個尺寸用英制，像是範本帶來的，不算數")
    elif head in UNIT:
        vote[head] += 1
        clue.append(f"檔案寫的單位是{UNIT[head][0]}")
    else:
        clue.append("檔案沒寫單位" if not head else f"檔案寫的單位代號是 {head}，不常見")
    foot, eg = feet_inches(doc)
    inch, plain = two_ways(doc)
    if len(inch) >= 3 and len(plain) >= 10:
        clue.insert(
            0,
            f"**標註有兩種寫法，{len(inch)} 個印呎吋（像 {inch[0]}）、{len(plain)} 個印小數（像 {plain[0]}），可能混了兩種單位，量之前先問**",
        )
    if foot:
        vote[foot] += 12
        clue.append(f"{eg}，一個單位就是一{UNIT[foot][0]}")
    elif head in (1, 2) and doc.header.get("$LUNITS", 2) in (3, 4) and not (len(plain) >= 5 and not inch):
        vote[1] += 9
        clue.append("尺寸用呎吋標，CAD 的呎吋格式一個單位就是一英吋")
    elif head in (1, 2) and shown and nice(25.4 / shown) and not nice(1 / shown):
        vote[head] += 9
        clue.append("圖紙的比例要用英吋算才是整數")
    if said:
        vote[head] += 9 * (head in scale)
        clue.append(f"圖上的字是英制，像「{'」「'.join(said)}」")
    H = np.array([t[3] for t in B.txt if t[3] > 0])
    if len(H) >= 5:
        h = float(np.median(H))
        far = {u: abs(math.log10(h * s / 0.25)) for u, s in scale.items()}
        u = min(far, key=far.get)
        vote[u] += 2 if far[u] < 0.4 else 0.5  # 換哪一種單位都不像房子或工程圖上的字，就先信檔案寫的
        S = shown or shown_at(doc)
        mm = h * S if S else h * scale[u] * 10
        clue.append(
            f"字高多半是 {h:g}，是{UNIT[u][0]}的話，1:{1000 * scale[u] / S if S else 100:.4g} 印出來是 {mm:.1f} mm，"
            + ("合理" if (1.5 <= mm <= 8 if S else far[u] < 0.4) else "偏小或偏大，這一條不太能信")
        )
    if R := soft_inch([a[1] for a in B.arc]):
        vote[4] += 6
        clue.append(f"圓弧半徑多半是 12.7 的整數倍（{'、'.join(f'{r:g}' for r in R)}），是英制的圖換成公釐")
    if page := plotted(head, E, H, [t[4] for t in B.txt]):
        vote[1 if head == 1 else 4] += 3 if head in (1, 4) else 6  # 真的公尺要 1:1000 才會剛好一張紙，圖上又沒寫
        clue.append(
            f"全部的線用{'英吋' if head == 1 else '公釐'}看剛好是一張 {page}，擺在原點旁邊，像整張照紙的大小畫的"
        )
    for t in B.txt:  # 說明寫的單位跟檔案寫的一樣才算；「高程單位公尺」講的不是圖
        if (m := SAYS.search(t[4])) and SAID.get(m[1].lower(), SAID.get(m[1].lower()[:2])) == head:
            vote[head] += 4
            clue.append(f"圖上寫「{' '.join(t[4].split())[:24]}」")
            break
    D = np.array(
        [
            abs(v)
            for e in doc.modelspace().query("DIMENSION")
            if e.dimtype in (0, 1) and isinstance(v := measure(e), float) and v
        ]
    )
    u, eg = matched([t[4] for t in B.txt], D)
    if u in scale:
        vote[u] += 8
        clue.append(f"圖上寫「{'」「'.join(eg)}」，標註量到的剛好是這個數字，一個單位就是一{UNIT[u][0]}")
    u, how = by_station(B.txt)
    if u in scale:
        vote[u] += 8
        clue.append(f"{how}，一個單位就是一{UNIT[u][0]}")
    far, eg = longest([t[4] for t in B.txt])
    if far and head in scale and len(E):  # 寫的長度比整張圖還長，那個單位就不可能；詳圖上寫的長度跟圖差很多，不算
        wide = float(np.hypot(*np.ptp(E.reshape(-1, 2), axis=0)))
        no = [v for v in vote if v in scale and far > 3 * wide * scale[v]]
        if no and 0.05 <= far / (wide * scale[head]) <= 3:
            vote[head] += 3
            clue.append(
                f"圖上寫「{' '.join(eg.split())[:24]}」，是{UNIT[no[0]][0]}的話整張圖只有 {wide * scale[no[0]]:.0f} m，放不下"
            )
    N = {
        int(x)
        for *_, t in (t[:5] for t in B.txt)
        if not SLOPE.search(t) or NAMED.search(t) and domain.title(t)
        for x in SCALE.findall(t)
    }
    N = {n for n in N if 2 <= n <= 5000 and nice(n / 1000)}
    if N and len(H) >= 5:  # 圖名寫 1:20，字高 60 是公釐才會印成 3 mm
        h = float(np.median(H))
        fit = {u: n for u, s in scale.items() for n in N if 1.5 <= h * s * 1000 / n <= 7}
        if len(fit) == 1:
            u, n = next(iter(fit.items()))
            vote[u] += 3
            clue.append(f"圖上寫 1:{n}，字高 {h:g} 是{UNIT[u][0]}才會印成 {h * scale[u] * 1000 / n:.1f} mm")
    if len(D) >= 10:
        q, h = np.percentile(D, 25), np.median(D)
        u = [u for u, s in scale.items() if 0.07 <= q * s <= 1.5 and 0.1 <= h * s <= 8]
        if len(u) == 1:
            vote[u[0]] += 2
            clue.append(f"標註的長度多半是 {q:g}～{h:g}，是{UNIT[u[0]][0]}才像牆厚和門窗")
    A = np.array([(r, x, y) for _, r, a, x, y in B.arc if 25 <= a <= 100]).reshape(
        -1, 3
    )  # 門：圓弧的圓心接著一條跟半徑一樣長的門扇
    if len(A) and len(E):
        T = cKDTree(np.vstack([E[:, :2], E[:, 2:]]))
        W = np.tile(np.hypot(E[:, 2] - E[:, 0], E[:, 3] - E[:, 1]), 2)
        door = np.array(
            [r for r, x, y in A if any(abs(W[k] - r) < 0.12 * r for k in T.query_ball_point((x, y), 0.08 * r))]
        )
        n = {u: int(((door * s > 0.55) & (door * s < 1.25)).sum()) if len(door) else 0 for u, s in scale.items()}
        u = max(n, key=n.get)
        if n[u] >= 5:
            vote[u] += 3
            k = door[(door * scale[u] > 0.55) & (door * scale[u] < 1.25)]
            clue.append(f"{n[u]} 個圓弧帶著一樣長的線，像門，半徑多半是 {np.median(k):g}，是{UNIT[u][0]}才合理")
    c = np.median(E[:, :2], 0)
    grid = ""
    for u in (6, 5, 4):
        e, n = c * size[u]
        if not grid and (grid := domain.grid(_D, e, n)):
            vote[u] += 3
            clue.append(f"坐標換成{UNIT[u][0]}剛好落在{grid}的範圍（E {e:,.0f}、N {n:,.0f}）")
    best = vote.most_common(1)
    return (best[0][0] if best and best[0][1] >= 1 else 0), told, clue, grid  # 只有一條不太能信的，就說不知道


def frames(E, lo, hi):
    """圖框：左右兩條一樣長的直線，上下都有橫線連著。並排的圖常常共用邊線。"""
    H, W = (hi - lo)[1], (hi - lo)[0]
    long = 0.15 * min(H, W)
    dx, dy = np.abs(E[:, 2] - E[:, 0]), np.abs(E[:, 3] - E[:, 1])
    x, y = np.sort(E[:, [0, 2]], 1), np.sort(E[:, [1, 3]], 1)
    R = []
    V = np.unique(np.c_[E[:, 0], y][(dy > long) & (dx < 0.002 * dy)].round(6), axis=0)
    h = np.c_[E[:, 1], x][(dx > 0.3 * long) & (dy < 0.002 * dx)]
    V = V[np.argsort(V[:, 1] - V[:, 2])][:600]
    V = V[np.argsort(V[:, 0])]

    def cover(at, a, b, tol):
        S = h[(abs(h[:, 0] - at) < tol) & (h[:, 2] > a) & (h[:, 1] < b)]
        end = a
        for _, p, q in S[np.argsort(S[:, 1])]:
            if p > end + tol:
                break
            end = max(end, q)
        return end >= b - tol

    for i, (a, y0, y1) in enumerate(V):
        L = y1 - y0
        tol = 0.01 * L
        for b, u0, u1 in V[i + 1 :]:
            if (
                b - a > 0.3 * L
                and abs(u0 - y0) < tol
                and abs(u1 - y1) < tol
                and cover(y0, a, b, tol)
                and cover(y1, a, b, tol)
            ):
                R.append((a, y0, b, y1))
                break
    size = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    sheet = lambda r: (
        1.36 < max(r[2] - r[0], r[3] - r[1]) / min(r[2] - r[0], r[3] - r[1]) < 1.47
    )  # A 系列的紙扣掉圖框的邊
    for r, s in [
        (r, s) for r in R for s in R if not sheet(r) and not sheet(s)
    ]:  # 圖框裡用一條直線隔出圖簽欄，左右是同一張
        t = 0.01 * (r[3] - r[1])
        if abs(r[2] - s[0]) < t and abs(r[1] - s[1]) < t and abs(r[3] - s[3]) < t:
            R += [u for u in [(r[0], r[1], s[2], r[3])] if sheet(u)]
    common = lambda r, s: max(0, min(r[2], s[2]) - max(r[0], s[0])) * max(0, min(r[3], s[3]) - max(r[1], s[1]))
    mid = (E[:, :2] + E[:, 2:]) / 2

    def crossed(r):
        """有幾條線從框裡穿到框外。真的圖框沒有線穿過去；建物外牆會被軸線穿過。"""
        t = 0.01 * (r[3] - r[1])
        inn = lambda p: (p[:, 0] > r[0] + t) & (p[:, 0] < r[2] - t) & (p[:, 1] > r[1] + t) & (p[:, 1] < r[3] - t)
        out = lambda p: (p[:, 0] < r[0] - t) | (p[:, 0] > r[2] + t) | (p[:, 1] < r[1] - t) | (p[:, 1] > r[3] + t)
        a, b = E[:, :2], E[:, 2:]
        return int((inn(a) & out(b) | inn(b) & out(a) | inn(mid) & out(a) & out(b)).sum())

    keep = []
    for r in sorted(set(R), key=size, reverse=True):
        if crossed(r) > 4:
            continue
        kids = [s for s in R if s != r and common(r, s) > 0.98 * size(s) and s[3] - s[1] > 0.5 * (r[3] - r[1])]
        kids = [k for k in kids if not any(q != k and common(k, q) > 0.98 * size(k) for q in kids)]
        if len(kids) > 1 and sum(map(size, kids)) > 0.6 * size(r) and (not sheet(r) or any(map(sheet, kids))):
            continue  # 裡面被好幾張並排的圖佔滿，不是一張圖
        if not any(common(r, k) > 0.5 * size(r) for k in keep):
            keep.append(r)
    return keep


def mostly(r, s):
    """兩個框疊在一起的，有沒有超過小的那一個的一半。"""
    w, h = min(r[2], s[2]) - max(r[0], s[0]), min(r[3], s[3]) - max(r[1], s[1])
    return w > 0 and h > 0 and w * h > 0.5 * min((q[2] - q[0]) * (q[3] - q[1]) for q in (r, s))


def papers(E, texts, known, long):
    """比較小的圖框。一個檔並排好幾張，大小可以差十倍，frames() 只看得到大的；known 是已經認到的，回傳另外找到的。
    短的線裡多的是表格、房間和家具，所以四邊要各是一整條線、長寬像紙或跟認到的一樣、裡面有字而且比框小得多、外圈是空的或也是圖框。"""
    x, y = np.sort(E[:, [0, 2]], 1), np.sort(E[:, [1, 3]], 1)
    dx, dy, X, Y = x[:, 1] - x[:, 0], y[:, 1] - y[:, 0], x.mean(1), y.mean(1)
    left = np.ones(len(E), bool)
    for k in known:
        left &= ~inside(X, Y, k[:2], k[2:])
    V = np.unique(np.c_[x[:, 0], y][left & (dy > long) & (dx < 0.002 * dy)].round(6), axis=0)
    V = V[np.argsort(V[:, 1] - V[:, 2])][:4000]  # 太多就看最長的
    V = V[np.argsort(V[:, 0])]
    h = np.c_[y[:, 0], x][left & (dx > 0.5 * long) & (dy < 0.002 * dx)]
    h = h[np.argsort(h[:, 0])]
    side = lambda w, h: np.maximum(w, h) / np.minimum(w, h)
    like = [side(k[2] - k[0], k[3] - k[1]) for k in known]
    R = set()
    for i, (a, y0, y1) in enumerate(V):
        L, U = y1 - y0, V[i + 1 :]
        t = 0.01 * L
        U = U[(abs(U[:, 1] - y0) < t) & (abs(U[:, 2] - y1) < t) & (U[:, 0] > a + 0.5 * L), 0]
        q = side(U - a, L)
        for b in U[np.logical_or.reduce([(q > 1.36) & (q < 1.47), *(abs(q / k - 1) < 0.01 for k in like)])]:
            ends = (h[slice(*np.searchsorted(h[:, 0], (v - t, v + t)))] for v in (y0, y1))
            if all(((e[:, 1] < a + t) & (e[:, 2] > b - t)).any() for e in ends):
                R.add((a, y0, b, y1))
    T = np.array([t[1:4] for t in texts if t[3]], float).reshape(-1, 3)
    wide = lambda r, m: (np.array(r[:2]) - m, np.array(r[2:]) + m)

    def small(r):  # 字比框小很多：A4 印 3 公釐的字是 1.6%。正好是 A 系列的紙，只寫圖名的大字也算
        tall = T[inside(T[:, 0], T[:, 1], r[:2], r[2:]), 2]
        true = abs(side(r[2] - r[0], r[3] - r[1]) - 2**0.5) < 0.004
        return len(tall) and np.median(tall) <= (0.06 if true else 0.02) * min(r[2] - r[0], r[3] - r[1])

    R = [r for r in sorted(R, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]), reverse=True)[:3000] if small(r)]
    if not R:
        return []

    def within(P):  # 照 x 排好，一個框只看自己那一段，兩百萬條線也不用每次看完
        o = np.argsort(P[:, 0])
        xs, ys = P[o, 0], P[o, 1]

        def look(a, b):
            i, j = np.searchsorted(xs, (a[0], b[0]))
            return o[i + np.flatnonzero((ys[i:j] >= a[1]) & (ys[i:j] <= b[1]))]

        return look

    mids, ends, other = within(np.c_[X, Y]), within(np.r_[E[:, :2], E[:, 2:]]), np.r_[E[:, 2:], E[:, :2]]
    C = {}
    for r in R:
        short, t = min(r[2] - r[0], r[3] - r[1]), 0.01 * (r[3] - r[1])
        n = len(mids(r[:2], r[2:]))
        # 從框裡穿到框外的線：圖框沒有，建物外牆會被軸線穿過
        if n >= 20 and (~inside(*other[ends(*wide(r, -t))].T, *wide(r, t))).sum() <= 4:
            k = mids(*wide(r, 0.03 * short))
            C[r] = n, k[~inside(X[k], Y[k], *wide(r, 0.004 * short))]
    meets = lambda Q, a, b: (Q[:, 0] < b[0]) & (Q[:, 2] > a[0]) & (Q[:, 1] < b[1]) & (Q[:, 3] > a[1])
    while True:
        Q, bad = np.array([*known, *C], float).reshape(-1, 4), []
        for r, (n, k) in C.items():
            for q in Q[meets(Q, *wide(r, 0.03 * max(r[2] - r[0], r[3] - r[1])))]:
                if tuple(q) != r:
                    k = k[~inside(X[k], Y[k], q[:2], q[2:])]
            if len(k) > 5 + 0.001 * n:
                bad.append(r)
        if not bad:
            break
        C = {r: v for r, v in C.items() if r not in bad}
    got = np.arange(len(Q)) < len(known)
    for i, r in enumerate(C, len(known)):  # 大的先，框裡的框（圖框線、圖簽）不算
        got[i] = not any(mostly(r, q) for q in Q[got & meets(Q, r[:2], r[2:])])
    return [tuple(q) for q in Q[len(known) :][got[len(known) :]].tolist()]


STAMP = (  # 圖簽上的格子，一張圖一份。後面三格圖目錄的表頭也會寫，不能只靠它們
    r"工程名稱|計[畫劃]名稱|案名|PROJECT(NAME|TITLE)?",
    r"設計者?|DESIGN(ED)?(BY)?",
    r"審[核查定]|[校複]核|核[定准]|(CHECK|APPROV)(ED)?(BY)?",
    r"繪圖者?|製圖者?|DRAWN(BY)?",
    r"圖名|圖面名稱|((DWG|SHEET|DRAWING)\.?)?TITLE",
    r"[圖張]號|圖面編號|(DWG|SHEET|DRAWING)\.?NO\.?",
    r"比例尺?|SCALE",
)


def unseen(texts, parts):
    """圖框有沒有漏認。圖簽上的字一張圖只有一份：一塊裡有好幾份，或框外面還有，就是有圖框沒認到。
    texts 是（x, y, 字）。認到兩個框以上，就拿兩框同一個位置都有的字來找，不管是哪一國的字。回傳 [[第幾塊，0 是框外面, 有幾份]]。"""
    tidy = lambda t: re.sub(r"[\s:：()（）]", "", unicodedata.normalize("NFKC", t)).upper()
    X = np.array([t[:2] for t in texts], float).reshape(-1, 2)
    home, W = np.zeros(len(X), int), [tidy(t[2]) for t in texts]
    at = defaultdict(list)  # 一框只寫一次的字，在哪一框的哪個位置
    for i, (_, a, b, _, framed) in enumerate(parts, 1):
        k = np.flatnonzero(inside(*X.T, a, b) & (home == 0))
        home[k] = i
        C = Counter(W[j] for j in k) if framed else {}
        for j, (u, v) in zip(k, (X[k] - a) / np.maximum(np.subtract(b, a), 1e-9)):
            if C.get(W[j]) == 1 and len(W[j]) > 2:
                at[W[j]].append((u, v))
    half = max(2, sum(f > 0 for *_, f in parts) / 2)  # 一半以上的框，同一個位置都有的字才是圖簽
    close = lambda L: (np.abs(L[:, None] - L[None]).sum(2) < 0.03).sum(1).max()
    same = {w for w, L in at.items() if len(L) >= half and close(np.array(L)) >= half}
    out = []
    for i in range(len(parts) + 1):
        C = Counter(W[j] for j in np.flatnonzero(home == i))
        field = [max((n for w, n in C.items() if re.fullmatch(f, w)), default=0) for f in STAMP]
        n = min(sorted(field)[-3], max(field[:4]))
        like = sorted((C[w] for w in same if C[w]), reverse=True)
        if len(like) >= max(3, 0.5 * len(same)):
            n = max(n, like[len(like) // 2])
        if n > (i > 0):
            out.append([i, n])
    return out


def datum(txt, parts, k):
    """建築圖的高程多半是相對的（1FL +30）。找「GL ±0 = EL. 24.05」這種字，再把各樓層換成絕對高程。回傳要寫進說明的一行。"""
    said, floor = {}, {}
    for l, x, y, h, t, *_ in txt:
        s = unicodedata.normalize("NFKC", t).replace("−", "-")
        i = next((i for i, (_, a, b, *_) in enumerate(parts, 1) if a[0] <= x <= b[0] and a[1] <= y <= b[1]), 0)
        for m in re.finditer(r"((?:GL|[BR]?\d*FL|±)[^=\n]{0,8})=\s*(?:E\.?\s?L\.?|高程|標高)?\s*\+?(-?\d+\.\d+)", s):
            said.setdefault(" ".join(m[0].split()), (i, m[1].strip(), float(m[2])))
        if m := re.fullmatch(r"\s*(GL|[BR]?\d*FL)\s*([±+-])\s*(\d+(?:\.\d+)?)\s*", s):
            floor[m[1]] = (-1 if m[2] == "-" else 1) * float(m[3]) * (1 if "." in m[3] else k)
    if not floor and not said:
        return ""
    rel = "、".join(f"{n} {v:+.2f} m" for n, v in floor.items() if v)
    if not said:
        return f"- **高程是相對的（{rel or 'GL ±0'}），圖上找不到 GL ±0 等於 EL. 多少，要問**"
    if len({v for _, _, v in said.values()}) > 1:
        return "- **高程基準寫了好幾個，要問用哪一個**：" + "、".join(
            f"「{t}」（第 {i} 塊圖）" for t, (i, _, _) in said.items()
        )
    t, (i, name, z) = next(iter(said.items()))
    own = re.match(r"GL|[BR]?\d*FL", name)
    z -= floor.get(own[0], 0) if own else 0
    return f"- **高程基準：{t}**（寫在第 {i} 塊圖）" + (
        "。換算：" + "、".join(f"{n} EL. {z + v:.2f}" for n, v in floor.items() if v) if rel else ""
    )


def system(txt, g):
    """國家坐標的圖，寫的是哪一個坐標系統、高程從哪裡起算。圖上有寫就照抄；沒寫或寫了兩種，才要問。g 是領域包的 [[grid]]。"""
    out = []
    for key, ask in (("said", "ask"), ("level", "ask_level")):
        hit = {}
        for t in (" ".join(unicodedata.normalize("NFKC", q[4]).split()) for q in txt) if g.get(key) else ():
            for m in re.finditer(g[key], t, re.I):
                hit.setdefault(m[0].replace(" ", "").upper(), t[:40])
        out.append(
            f"圖上寫 {next(iter(hit))}（「{next(iter(hit.values()))}」）"
            if len(hit) == 1
            else f"**圖上寫了 {'、'.join(hit)}，要問是哪一個**"
            if hit
            else g.get(ask, "")
        )
    return out


def span(lo, hi):
    """圖的範圍（左下, 右上）。lo、hi 是每個東西的左下和右上。離得很遠的幾個零星東西不算，貼著邊的地界線、圖框要算。"""
    a, b = np.percentile(lo, 0.05, 0), np.percentile(hi, 99.95, 0)
    w = 0.1 * ((b - a).max() or 1)
    k = (lo >= a - w).all(1) & (hi <= b + w).all(1)
    return lo[k].min(0), hi[k].max(0)


LIKE_PAPER = ((1.36, 1.46), (1.27, 1.32), (1.47, 1.57))  # A 系列、美國的 Letter、Arch 和 Tabloid：長邊除以短邊


def grow(out, B):
    """分完塊，圖名、標題欄、旁邊的說明常常掉在外面，那樣審圖的人就看不到了。離哪一塊近、不會碰到別塊的，就算那一塊的。
    框像一張紙的、人自己框的不動：紙外面的本來就印不出來。B 是每個東西的外框。"""
    X = np.array([[*a, *b] for _, a, b, *_ in out], float).reshape(-1, 4)
    if not len(X) or not len(B):
        return out
    size = np.maximum((X[:, 2:] - X[:, :2]).max(1), 1e-9)
    side = [sorted(np.maximum(x[2:] - x[:2], 1e-9)) for x in X]
    flag = [f[4 if len(f) > 4 else 3] for f in out]
    fixed = np.array(
        [f == 2 or f and any(a < s[1] / s[0] < b for a, b in LIKE_PAPER) for f, s in zip(flag, side)], bool
    )
    reach = 0.5 if len(X) == 1 else 0.12
    mid = (B[:, :2] + B[:, 2:]) / 2
    left = np.ones(len(B), bool)
    clear = lambda i, x: (
        not any(
            (np.minimum(x[2:], q[2:]) > np.maximum(x[:2], q[:2])).all()
            and not (np.minimum(X[i][2:], q[2:]) > np.maximum(X[i][:2], q[:2])).all()
            for j, q in enumerate(X)
            if j != i
        )
    )
    for _ in range(60):
        for x in X:
            left &= ~((mid >= x[:2]) & (mid <= x[2:])).all(1)
        J = np.flatnonzero(left)
        if not len(J):
            break
        D = (
            np.array([np.hypot(*np.maximum(0, np.maximum(x[:2] - B[J, 2:], B[J, :2] - x[2:])).T) for x in X])
            / size[:, None]
        )
        D[fixed] = np.inf
        near, d = D.argmin(0), D.min(0)
        if d.min() > reach:
            break
        take = d <= min(reach, d.min() * 1.2 + 0.01)
        for i in np.unique(near[take]):
            K = J[take & (near == i)]
            all_ = np.r_[np.minimum(X[i][:2], B[K, :2].min(0)), np.maximum(X[i][2:], B[K, 2:].max(0))]
            if clear(i, all_):
                X[i] = all_
            else:
                for k in K[:200]:
                    one = np.r_[np.minimum(X[i][:2], B[k, :2]), np.maximum(X[i][2:], B[k, 2:])]
                    if clear(i, one):
                        X[i] = one
            left[K] = False
    return [(f[0], x[:2].copy(), x[2:].copy(), *f[3:]) for f, x in zip(out, X)]


def room(t):
    """字大概佔多大：中文一個字一個字高，英文和數字六成。"""
    L, h = t[4].split("\n"), t[3] or 0
    return (
        t[1],
        t[2] - 1.5 * h * (len(L) - 1),
        t[1] + h * max(sum(1 if ord(c) > 0x2E80 else 0.6 for c in l) for l in L),
        t[2] + h,
    )


def inside(x, y, a, b):
    """每個點在不在 a（左下）到 b（右上）裡面。x、y 分開給，兩百萬個點比幾十塊的時候快五倍。"""
    return (x >= a[0]) & (x <= b[0]) & (y >= a[1]) & (y <= b[1])


def sheets(E, texts, boxes=None, told=()):
    """模型空間常常並排好幾張圖：先照圖框切，剩下的塗在格子上，連在一起的算一塊。boxes 是每個字的外框，沒有就照字高估。
    told 是看過圖的人或模型自己框的：照用，不改大也不拿掉，跟它疊在一起的圖框不算；其他的照常自己找。
    回傳（[(線段數, 左下, 右上, 圖名, 是不是圖框：1 是，2 是 told 的)], 離很遠的線段數, 沒歸到哪一塊的）。"""
    P = (E[:, :2] + E[:, 2:]) / 2
    lo, hi = span(P, P)
    w = (hi - lo).max() or 1
    lo, hi = lo - 0.02 * w, hi + 0.02 * w
    ok = ((P >= lo) & (P <= hi)).all(1)
    Q = P[ok]
    out = []
    least = max(20, 0.002 * len(Q))
    left = np.ones(len(Q), bool)
    F = [f for f in frames(E, lo, hi) if not any(mostly(f, r) for r in told)]
    tall = max((f[3] - f[1] for f in F), default=0)
    for x0, y0, x1, y1 in F:
        k = inside(*Q.T, (x0, y0), (x1, y1))
        if k.sum() >= 20 and (y1 - y0 > 0.4 * tall or k.sum() >= least):
            out.append((int(k.sum()), np.array([x0, y0]), np.array([x1, y1]), 1))
            left &= ~k
    small, known = [], [*map(tuple, told), *((*a, *b) for _, a, b, _ in out)]
    for i, r in enumerate([*told, *papers(E[ok], texts, known, 0.02 * min(hi - lo))]):
        k = inside(*Q.T, r[:2], r[2:])
        small.append((int(k.sum()), np.array(r[:2]), np.array(r[2:]), 2 if i < len(told) else 1))
        left &= ~k
    Q = Q[left]
    if len(Q) >= least:
        cell = max(min(hi - lo) / 150, w / 2500)
        K = ((Q - lo) / cell).astype(int)
        size = ((hi - lo) / cell).astype(int) + 2
        G = np.zeros(size, int)
        np.add.at(G, tuple(K.T), 1)
        ink = G > 0
        R = E[ok][left]
        n = (
            np.minimum(np.ceil(np.hypot(R[:, 2] - R[:, 0], R[:, 3] - R[:, 1]) / cell), 3000).astype(int) + 1
        )  # 整條線都塗，不然稀疏的測量圖會碎掉
        i = np.repeat(np.arange(len(R)), n)
        t = (np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n)) / np.maximum(n[i] - 1, 1)
        L = ((R[i, :2] + (R[i, 2:] - R[i, :2]) * t[:, None] - lo) / cell).astype(int)
        L = L[((L >= 0) & (L < size)).all(1)]
        ink[tuple(L.T)] = True
        K = ((np.array([x[1:3] for x in texts], float).reshape(-1, 2) - lo) / cell).astype(int)
        ink[tuple(K[((K >= 0) & (K < size)).all(1)].T)] = True  # 離很遠的字不算
        lab, _ = ndimage.label(
            ndimage.binary_fill_holes(ndimage.binary_dilation(ink, np.ones((3, 3)), 5))
        )  # 圍在一圈線裡面的是同一張
        near = lambda x, y: lab[tuple(np.clip(((np.array([x, y]) - lo) / cell).astype(int), 0, size - 1))]
        held = defaultdict(list)  # 哪一塊圍著哪幾個框
        for f in out:
            (x0, y0), (x1, y1) = f[1:3]
            at = {int(near(x, y)) for x in (x0, (x0 + x1) / 2, x1) for y in (y0, (y0 + y1) / 2, y1)}
            if len(at) == 1 and 0 not in at:
                held[at.pop()].append(f)
        more = {}
        for i, L in held.items():  # 花台、車位這種框只佔一小塊，不是圖框；大框裡擺滿好幾張圖的，框還是圖框
            if sum(np.prod(b - a) for _, a, b, _ in L) < 0.5 * (lab == i).sum() * cell**2:
                more[i] = sum(c for c, *_ in L)
                out = [f for f in out if not any(f is q for q in L)]
        for i, sl in enumerate(ndimage.find_objects(lab), 1):
            c = int(G[sl][lab[sl] == i].sum()) + more.get(i, 0)
            if c >= max(least, 0.01 * len(P)):
                out.append((c, *(lo + np.array([getattr(s, k) for s in sl]) * cell for k in ("start", "stop")), False))
    out += small
    P = P[ok].T.copy()
    into = lambda a, b: inside(*P, a, b)
    for f in [*out]:
        _, a, b, framed = f
        inner = [g for g in out if g is not f and (g[1] >= a).all() and (g[2] <= b).all()]
        if (
            framed != 2
            and len(inner) >= 3
            and max(b - a) > 2.5 * min(b - a)
            and np.any([into(*g[1:3]) for g in inner], 0).sum() > 0.9 * into(a, b).sum()
        ):
            out = [g for g in out if g is not f]  # 把一排圖整個包起來的長框，不是一張圖
        elif not framed and len(inner) == 1 and inner[0][3] == 1:  # 圖框外面還有東西
            w, h = inner[0][2] - inner[0][1]
            paper = 1.36 < max(w, h) / min(w, h) < 1.46  # 像紙的，外面是零星的東西；不像的是圖廓，圖名和說明在它外面
            out = [g for g in out if g is not (f if paper else inner[0])]
    T = np.array([room(t) for t in texts] if boxes is None else boxes, float).reshape(-1, 4)
    s = E[ok]
    s = np.c_[np.minimum(s[:, :2], s[:, 2:]), np.maximum(s[:, :2], s[:, 2:])]
    if len(s) > 60000 and len(out) > 1:  # 很大的檔：已經在塊裡面的先拿掉
        s = s[~np.logical_or.reduce([into(a, b) for _, a, b, _ in out])]
    out = grow(out, np.r_[s, T])
    at, home = np.array(Q, float).reshape(-1, 2).T.copy(), np.zeros(len(Q), bool)
    for _, a, b, _ in out:  # 一次比全部的點：幾千塊、幾萬個字的時候，一個一個比要一分鐘
        home |= inside(*at, a, b)
    lost = int((~home).sum())
    done = []
    X = np.array([t[1:3] for t in texts], float).reshape(-1, 2).T.copy()
    for c, a, b, framed in out:
        mine = inside(*X, (a[0], a[1] - 0.03 * (b - a)[1]), b).nonzero()[0]
        T = [
            t[4].replace("\n", " ")
            for t in sorted((texts[i] for i in mine), key=lambda t: -t[3])
            if len(t[4]) < 40 and not NUM.fullmatch(unicodedata.normalize("NFKC", t[4]).strip())
        ]
        T = list(dict.fromkeys(T))
        done.append(
            (
                c,
                a,
                b,
                ([t for t in T if re.search(r"圖$|平面|立面|剖面|配置|詳圖|PLAN|ELEVATION|SECTION", t, re.I)] or T)[:2],
                framed,
            )
        )
    return sorted(done, key=lambda x: (-round(x[1][1] / w, 1), x[1][0])), int((~ok).sum()), lost


def where(S, T, parts):
    """這個圖層的東西在哪幾塊圖。"""
    C = np.vstack([(S[:, :2] + S[:, 2:]) / 2, np.array([[t[1], t[2]] for t in T]).reshape(-1, 2)])
    return [i for i, (_, a, b, *_) in enumerate(parts, 1) if ((C >= a) & (C <= b)).all(1).any()]


def cut(X, x0, y0, x1, y1):
    """線段切到框裡面。兩頭都在框外、從中間穿過去的也要看得到。"""
    p, d = X[:, :2], X[:, 2:] - X[:, :2]
    s, e = np.zeros(len(X)), np.ones(len(X))
    for i, lo, hi in ((0, x0, x1), (1, y0, y1)):
        still = d[:, i] == 0
        q = np.where(still, 1, d[:, i])
        a, b = (lo - p[:, i]) / q, (hi - p[:, i]) / q
        inn = (p[:, i] >= lo) & (p[:, i] <= hi)
        s = np.maximum(s, np.where(still, np.where(inn, 0, 2), np.minimum(a, b)))
        e = np.minimum(e, np.where(still, np.where(inn, 1, -1), np.maximum(a, b)))
    ok = s <= e
    return np.hstack([p + s[:, None] * d, p + e[:, None] * d])[ok]


def paint(im, S, box, at, size, color):
    """把線段畫進一格；太小的線只點一下。"""
    if not len(S):
        return
    a, b = box
    k = min(size[0] / max(b[0] - a[0], 1e-9), size[1] / max(b[1] - a[1], 1e-9)) * 0.94
    off = np.array(at) + (np.array(size) - (b - a) * k) / 2
    near = (
        (S[:, [0, 2]].max(1) >= a[0])
        & (S[:, [0, 2]].min(1) <= b[0])
        & (S[:, [1, 3]].max(1) >= a[1])
        & (S[:, [1, 3]].min(1) <= b[1])
    )
    S = S[near]
    X = np.stack(
        [
            (S[:, 0] - a[0]) * k + off[0],
            size[1] + 2 * at[1] - ((S[:, 1] - a[1]) * k + off[1]),
            (S[:, 2] - a[0]) * k + off[0],
            size[1] + 2 * at[1] - ((S[:, 3] - a[1]) * k + off[1]),
        ],
        1,
    )
    d = ImageDraw.Draw(im)
    X = np.unique(cut(X, at[0], at[1], at[0] + size[0], at[1] + size[1]).round().astype(int), axis=0)
    for l in X.tolist():
        d.line(l, fill=color)


def font(n):
    for f in (
        "/System/Library/Fonts/PingFang.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "C:/Windows/Fonts/msjh.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ):
        if Path(f).exists():
            return ImageFont.truetype(f, n)
    return ImageFont.load_default(n)


def pictures(out, rows, seg, every, parts, num):
    """總覽標出每一塊圖；縮圖一格一個圖層，灰色是整塊圖。"""
    lo, hi = np.min([p[1] for p in parts], 0), np.max([p[2] for p in parts], 0)
    W, H = 1800, int(min(1100, max(260, 1800 * (hi - lo)[1] / (hi - lo)[0])))
    im = Image.new("RGB", (W, H), "white")
    paint(im, every, (lo, hi), (0, 0), im.size, (90, 90, 90))
    d = ImageDraw.Draw(im)
    z = min(W / (hi - lo)[0], H / (hi - lo)[1]) * 0.94
    o = (np.array(im.size) - (hi - lo) * z) / 2
    for i, (_, a, b, *_) in enumerate(parts, 1):
        x0, y1 = (a - lo) * z + o
        x1, y0 = (b - lo) * z + o
        d.rectangle((x0, H - y0, x1, H - y1), outline=(220, 0, 0))
        d.text((x0 + 4, H - y0 + 2), str(i), fill=(220, 0, 0), font=font(26))
    small(im).save(out / "總覽.png", optimize=True)
    show = [r for r in rows if len(seg.get(r[0], ())) and str(num) in r[6].split("、")][:48]
    n, w, h = 8, 300, 230
    im = Image.new("RGB", (n * w, max(1, math.ceil(len(show) / n)) * h), "white")
    d = ImageDraw.Draw(im)
    view = parts[num - 1][1:3]
    gray = Image.new("RGB", (w, h - 24), "white")
    paint(gray, every, view, (0, 0), gray.size, (225, 225, 225))
    for i, r in enumerate(show):
        x, y = i % n * w, i // n * h
        im.paste(gray, (x, y + 24))
        paint(im, seg[r[0]], view, (x, y + 24), gray.size, (0, 0, 0))
        d.rectangle((x, y, x + w - 1, y + h - 1), outline=(150, 150, 150))
        d.text(
            (x + 4, y + 3),
            f"{r[0][:20]}｜{r[7][:8]}",
            fill=(200, 0, 0) if r[7] == "不知道" else (0, 0, 160),
            font=font(14),
        )
    small(im).save(out / "圖層縮圖.png", optimize=True)


def main(src, out, pick=0):
    out, src = Path(out), Path(src)
    switch(domain.load(near=src))
    doc = read(src)  # 讀得到才開資料夾，檔名打錯不會留下空的
    out.mkdir(parents=True, exist_ok=True)
    m = doc.modelspace()
    B = flat(doc, m)
    seg = {l: B.lines(l) for l in B.seg}
    every = np.concatenate(list(seg.values())) if seg else np.zeros((0, 4))
    types, texts, names = (defaultdict(Counter), defaultdict(list), defaultdict(Counter))
    if len(every) < 20:
        raise SystemExit("模型空間幾乎沒有線，東西可能畫在配置裡，或都在外部參照")
    for (l, t), n in B.n.items():
        types[l][t] += n
    for t in B.txt:
        texts[t[0]].append(t)
    for e in m.query("INSERT"):
        names[e.dxf.layer][e.dxf.name] += not e.dxf.name.startswith("*")
    unit, head, clue, grid = units(doc, B, every)
    from index import forced, own_frames

    if by := forced(src):
        unit, clue = by, [f"單位是指定的，程式自己看是{UNIT.get(unit, ('不知道',))[0]}"]
    uname, k = UNIT.get(unit, ("不知道", 1))
    parts, far, lost = sheets(every, B.txt, told=own_frames(src))
    parts = parts or [(len(every), every.reshape(-1, 2).min(0), every.reshape(-1, 2).max(0), [], False)]
    num = pick or 1 + max(range(len(parts)), key=lambda i: parts[i][0])
    L = {l.dxf.name: l for l in doc.layers}
    rows = []
    for l in sorted(types, key=lambda x: -sum(types[x].values())):
        T = [t[4] for t in texts[l]]
        a, why, sure = guess(l, T, types[l])
        q = L.get(l)
        state = "關閉" if q is not None and q.is_off() else "凍結" if q is not None and q.is_frozen() else "開"
        rows.append(
            [
                l,
                state,
                sum(types[l].values()),
                "、".join(f"{t} {n}" for t, n in types[l].most_common(3)),
                " / ".join(s.replace("\n", " ")[:16] for s, _ in Counter(T).most_common(4)),
                "、".join(n[:20] for n, c in names[l].most_common(3) if c),
                "、".join(map(str, where(seg.get(l, np.zeros((0, 4))), texts[l], parts))),
                a,
                KIND.get(a, ("要問",))[0],
                why,
                sure,
                "",
            ]
        )
    with open(out / "圖層對照.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "原圖層",
                "開關",
                "物件數",
                "主要物件",
                "圖上的字",
                "圖塊名稱",
                "在第幾塊圖",
                "看起來是",
                "畫排水時",
                "怎麼猜的",
                "多確定",
                "人確認",
            ]
        )
        w.writerows(rows)
    pictures(out, rows, seg, every, parts, num)

    x = [(b.name, b.block.dxf.get("xref_path", "")) for b in doc.blocks if b.block is not None and b.block.is_xref]
    odd = Counter()
    size = lambda a, b: f"{(b - a)[0] * k:,.1f} × {(b - a)[1] * k:,.1f}"
    no = [r for r in rows if r[7] == "不知道"]
    hid = [r for r in rows if r[1] != "開"]
    for (_, t), n in B.n.items():
        odd[t] += n * (t == "不認得" or "壞掉" in t or t in ("IMAGE", "OLE2FRAME"))
    hand = [e.dxf.text for e in m.query("DIMENSION") if e.dxf.get("text", "") not in ("", "<>", " ")]
    loose = sum(
        types[r[0]]["TEXT"] + types[r[0]]["MTEXT"] for r in rows if r[7] == "尺寸" and not types[r[0]]["DIMENSION"]
    )
    top = {r[0] for r in rows if r[7] == "等高線、高程"}
    ele = [
        t[4].replace("\n", " ")[:16]
        for t in B.txt
        if re.search(KIND["等高線、高程"][2], t[4]) or t[0] in top and re.fullmatch(r"\s*-?\d+\.\d+\s*", t[4])
    ]
    on = lambda k: {int(i) for r in rows if r[7] == k for i in r[6].split("、") if i}
    lot, under = on("地界"), on("地下室、開挖範圍")
    z = (
        {
            round(e.dxf.elevation, 2)
            for l in types
            if by_name(l) == "等高線、高程"
            for e in m.query(f'LWPOLYLINE[layer=="{l}"]')
        }
        if any(by_name(l) == "等高線、高程" and '"' not in l for l in types)
        else set()
    )
    tm, level = system(B.txt, next((g for g in _D.grids if g["name"] == grid), {}))
    M = [
        f"# 底圖說明：{src.name}",
        "",
        "> 程式猜的初稿。**要有人確認過，才能拿去畫圖。** 原檔沒有動。",
        "",
        "## 單位和坐標",
        "",
        f"**{'看不出單位，要問' if not unit else f'應該是{uname}，乘 {k:g} 變成公尺'}**"
        + ("，**跟檔案寫的不一樣**" if unit and head and unit != head else ""),
        "",
        *[f"- {c}" for c in clue],
        "- 坐標："
        + (
            f"像{grid}坐標。{tm}"
            if grid
            else (f"不是{'、'.join(g['name'] for g in _D.grids)}坐標，" if _D.grids else "")
            + "是自己訂的。要跟測量圖對位，至少要兩個共同點"
        ),
        *([f"- 高程基準：{level}"] if level else []),
        *([f"- 有 {far:,} 個線段離主要的圖很遠，可能是誤畫的"] if far else []),
        "",
        f"## 這個檔裡有 {len(parts)} 塊圖",
        "",
        f"編號看 `總覽.png`，圖名是從裡面最大的字猜的。`圖層縮圖.png` 畫的是第 {num} 塊，要換就加 `--sheet`。",
        "",
        "| # | 圖名 | 寬 × 高（公尺） | 左下角（原坐標） | 線段 |",
        "|---|---|---|---|---|",
        *[
            f"| {i} | {'／'.join(n) or '看不出來'} | {size(a, b)} | {a[0]:,.1f}, {a[1]:,.1f} | {c:,} |"
            for i, (c, a, b, n, _) in enumerate(parts, 1)
        ],
        *(["", f"另外有 {lost:,} 個線段零散，沒有歸到任何一塊。"] if lost else []),
        "",
        "## 畫基地排水要找的東西",
        "",
        "| 要找的 | 可能在哪個圖層 | 多確定 |",
        "|---|---|---|",
    ]
    for a, why in NEED.items():
        r = [r for r in rows if r[7] == a]
        M.append(
            f"| {a}{f'（{why}）' if why else ''} | {'、'.join(f'`{v[0]}`' for v in r[:6]) or '**沒找到，要問**'} | {'、'.join(dict.fromkeys(v[10] for v in r)) or '—'} |"
        )
    M += [
        "",
        "## 要注意的",
        "",
        *[
            f"- 外部參照 `{n}`，原本的路徑 `{p}`。{'檔案在旁邊' if (src.parent / Path(p.replace(chr(92), '/')).name).exists() else '**檔案沒有一起給**，那部分看不到'}"
            for n, p in x
        ],
    ]
    if under and lot and not under & lot:
        i, j = min(under), min(lot)
        d = parts[i - 1][1] - parts[j - 1][1]
        M.append(
            f"- **地下室畫在第 {i} 塊圖，地界在第 {j} 塊**，要用軸線對起來，才知道溝和池有沒有壓到地下室。照兩塊圖的左下角算，要搬 ({-d[0]:,.1f}, {-d[1]:,.1f})，用軸線核對過再用"
        )
    if hid:
        M.append(f"- {len(hid)} 個圖層關閉或凍結，但裡面有東西：" + "、".join(f"`{r[0]}`" for r in hid[:8]))
    if +odd:
        M.append("- 看不到內容的物件：" + "、".join(f"{t} {n} 個" for t, n in (+odd).most_common(6)))
    if hand:
        M.append(f"- {len(hand)} 個標註的數字是手打的，不一定等於實際長度，例如「{hand[0][:20]}」")
    if loose > 20:
        M.append(f"- 標註被炸開了，只剩散的線和 {loose} 個數字，長度要自己量")
    if line := datum(B.txt, parts, k):
        M.append(line)
    M.append(
        f"- 高程文字 {len(ele)} 個，例如 {'、'.join(list(dict.fromkeys(ele))[:6])}"
        if ele
        else "- **圖上沒有高程文字**。沒有高程就排不了水，要另外拿測量資料"
    )
    if z:
        M.append("- 等高線" + ("都沒有帶高程，只有平面位置" if z == {0} else f"有帶高程，{min(z):g}～{max(z):g}"))
    M += [
        f"- {len(rows)} 個圖層有東西，{len(no)} 個看不出是什麼"
        + ("：" + "、".join(f"`{r[0]}`" for r in no[:12]) + ("…" if len(no) > 12 else "") if no else ""),
        "",
        "## 接下來",
        "",
        "1. 看兩張 PNG，在 `圖層對照.csv` 最後一欄寫下對的類別。不用的寫「不用」。",
        "2. 上面寫「要問」的，問給圖的人。",
        f"3. 跑 `python cad.py clean` 留下要用的那一塊，存成 DWG。我們的圖另外開一個檔，把它掛成外部參照，比例 {k:g}。**不要在底圖上直接畫。**",
        "",
    ]
    (out / "底圖說明.md").write_text("\n".join(M), encoding="utf-8")
    print(f"{out}：底圖說明.md、圖層對照.csv、總覽.png、圖層縮圖.png（第 {num} 塊圖）")
    return rows, unit, parts


def cli(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py base", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("src", metavar="底圖", help="DXF 或 DWG，只讀不改")
    a.add_argument("out", nargs="?", metavar="輸出資料夾", help="不寫就放在案子的資料夾，沒有案子就放底圖旁邊")
    a.add_argument("--sheet", type=int, default=0, help="總覽.png 上的第幾塊，縮圖只畫那一塊")
    a = a.parse_args(argv)
    main(a.src, a.out or domain.home(a.src) / (Path(a.src).stem + "_判讀"), a.sheet)
    return 0


if __name__ == "__main__":
    sys.exit(cli())
