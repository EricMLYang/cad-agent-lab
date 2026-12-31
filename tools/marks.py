"""別人要你改什麼，用什麼方式講都收得進來，變成一張交辦單：第幾件、哪一張圖、指的是哪幾個物件、要變成什麼。

    python cad.py marks 圖.dxf "B2 陰井溝底改 22.70"       一句話
    python cad.py marks 圖.dxf 回來的.pdf 照片.jpg          PDF 上的註解；照片、截圖上畫的紅筆
    python cad.py marks 圖.dxf 他畫過圈的.dwg 回覆.txt       CAD 裡的雲形圈和註記；審圖頁的回覆
    python cad.py marks 圖.dxf 圖.picked                  他在 AutoCAD 裡選起來、打的那句話（cad.py acad 的 AIS）
    python cad.py marks 圖.dxf 審查意見.xlsx                意見表，Word、Excel、PDF、CSV 都可以
    python cad.py marks 圖.dxf                             交辦單現在怎樣：哪幾件改了、哪幾件還沒、動到什麼沒有人交代的

可以一次給好幾樣。程式先猜指的是哪裡、要改成什麼，**猜的不算數，你看過才算**：
    --at 2 "#8E3,#285"      第 2 件其實是指這幾個物件，也可以寫坐標、圖紙上的範圍
    --say 2 "改成 22.70"     第 2 件真正的意思：照片上的字你看圖唸出來，或他後來補充的
    --no 3 "業主說維持原案"   第 3 件不改，寫理由
    --drop 4                不是交辦，拿掉
    --do 2                  第 2 件只是換字或刪掉，直接照清單改（會存版本，只准動那幾個）
    --with 2 "#9A1,#9A2"     這幾個是因為第 2 件才跟著改的，像坡度、表格裡的數字。真的沒有要跟著改的，寫 --with 2 沒有
他說「連動的一起改」，會另外記著：改完還沒寫 --with，交辦單和審圖頁都會講。
他在 CAD 改好一處，要「其他的照這樣」：把他改過的檔和這句話一起給，程式會找出還有哪些跟那一處一樣。
要問的先問，不要猜。清單存在圖旁邊的 圖名_交辦.json；審圖頁會帶著它，他看得到你懂了什麼、改了什麼。"""

import argparse, difflib, gzip, hashlib, io, json, math, re, sys, tempfile, time
from pathlib import Path

import numpy as np, shapely

sys.path.insert(0, str(Path(__file__).resolve().parent))
import about, heed, literal
from han import trad
from ledger import typable
from names import (
    BARE,
    CODE,
    DIGITS,
    FEET,
    LIKEWISE,
    NAME,
    NUM,
    SAME,
    UNIT,
    cell,
    clean,
    common,
    grid,
    labels,
    named,
    slopes,
    spoken,
    style,
    twins,
    val,
    which,
    write,
    START,
)
from pages import short
from records import swap_in, wording

CAD, PIC = (".dxf", ".dwg"), (".png", ".jpg", ".jpeg", ".webp", ".heic", ".bmp", ".tif", ".tiff")
TEXTS = ("TEXT", "MTEXT", "ATTRIB", "DIMENSION", "MULTILEADER", "LEADER", "TABLE")
WORD = ("TEXT", "MTEXT", "ATTRIB")


class Lost(Exception):
    """收不進來，原因寫在裡面。"""


# ---- 圖紙上看得到什麼，都換成圖紙的 mm ----
class Sheet:
    """一張圖上的每個物件和它在圖紙上的外框，單位 mm，左下角是原點。圖紙、模型空間裡的一塊圖都一樣。"""

    def __init__(s, R, sh):
        s.R, s.sh, s.name = R, sh, sh["name"]
        paper = sh["space"] != "Model"
        s.mm = sh.get("mm", 1) if paper else 1
        rows = R.rows(
            "x is not null and vis = 1 and kind != 'VIEWPORT' and space in (?, 'Model') and (parent is null or kind in ('TEXT', 'MTEXT', 'ATTRIB'))",
            sh["space"],
        )
        B = np.array(
            [
                (r["x"], r["y"], r["x"], r["y"]) if r["x0"] is None else (r["x0"], r["y0"], r["x1"], r["y1"])
                for r in rows
            ],
            float,
        ).reshape(-1, 4)
        model = np.array([r["space"] == "Model" for r in rows], bool)
        s.views, s.rows, box = [], [], []

        def keep(i, b, v=None):
            s.rows += [(rows[j], v) for j in i]
            box.append(b)

        if not paper:
            b, n = sh["box"], (sh.get("scale") or 1000 * R.k) / 1000 / R.k  # 一張紙上的 1 mm 是模型裡多少
            s.size = sh.get("size") or [(b[2] - b[0]) / n, (b[3] - b[1]) / n]
            c = [(b[0] + b[2]) / 2 - s.size[0] * n / 2, (b[1] + b[3]) / 2 - s.size[1] * n / 2]
            i = np.flatnonzero((B[:, 2] >= b[0]) & (B[:, 0] <= b[2]) & (B[:, 3] >= b[1]) & (B[:, 1] <= b[3]))
            keep(i, (B[i] - np.tile(c, 2)) / n)
            s.to = lambda p, v=None: (np.asarray(p, float) - c) / n
            s.back = lambda p: (np.asarray(p, float) * n + c, None)
        else:
            b = np.array(sh["box"], float) * s.mm
            s.org = b[:2]
            s.size = [b[2] - b[0], b[3] - b[1]]
            i = np.flatnonzero(~model)
            keep(i, B[i] * s.mm - np.tile(s.org, 2))
            for v in sh["views"]:
                f = lambda p, v=v: np.stack(R.to_paper(v, *np.asarray(p, float).T), -1) * s.mm - s.org
                w = np.array(v["box"], float) * s.mm - np.tile(s.org, 2)
                s.views.append((v, f, w))
                q = np.stack([f(B[:, [i, j]]) for i in (0, 2) for j in (1, 3)])
                P = np.c_[q.min(0), q.max(0)]
                no = {l.lower() for l in v["frozen"]}
                i = np.flatnonzero(model & (P[:, 2] > w[0]) & (P[:, 0] < w[2]) & (P[:, 3] > w[1]) & (P[:, 1] < w[3]))
                i = np.array([j for j in i if rows[j]["layer"].lower() not in no], int)
                keep(i, np.c_[np.maximum(P[i, :2], w[:2]), np.minimum(P[i, 2:], w[2:])], v)
            s.to = lambda p, v=None: (
                next(f for u, f, _ in s.views if u is v)(p) if v else np.asarray(p, float) * s.mm - s.org
            )
        s.box = np.concatenate(box) if box else np.zeros((0, 4))

    def lines(s, r, v):
        """這個物件的線段在圖紙上的位置。"""
        G = s.R.body(r)[:4000]
        return np.c_[s.to(G[:, :2], v), s.to(G[:, 2:], v)] if len(G) else np.zeros((0, 4))

    def far(s, i, p):
        """這個物件離一點多遠（mm）。字看外框，其他的看線。"""
        r, v = s.rows[i]
        b, p = s.box[i], np.asarray(p, float)
        if r["kind"] in TEXTS or not len(G := s.lines(r, v)):
            return float(np.hypot(*np.maximum(0, np.maximum(b[:2] - p, p - b[2:]))))
        a, d = G[:, :2], G[:, 2:] - G[:, :2]
        t = np.clip(((p - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0, 1)[:, None]
        return float(np.hypot(*(p - a - t * d).T).min())


def sheet(R, name):
    """一張圖，圖名或 R.sheets 裡的那一筆都收。讀過的留著。"""
    sh = next((s for s in R.sheets if s["name"] == name), None) or R.sheet(name) if isinstance(name, str) else name
    if not sh:
        return None
    mine = R.__dict__.setdefault("_paper", {})
    if sh["name"] not in mine:
        mine[sh["name"]] = Sheet(R, sh)
    return mine[sh["name"]]


def has(text, n):
    """這段字裡有沒有寫這個數字：1200 和 1,200、1.7 和 +1.70 算同一個。"""
    return any(abs(val(x) - abs(val(n))) < 1e-9 for x in re.findall(rf"{START}{DIGITS}", text))


def shared(R, r):
    """圖塊裡面的這個東西，圖上總共出現幾次（同一個圖塊用了幾次）。"""
    return R.I.db.execute("select count(distinct handle) from obj where sub = ? and vis = 1", (r["sub"],)).fetchone()[0]


def struck(R, S, q, L):
    """劃掉的是哪幾個字。一條線整條落在一個字上，就只有那個字；線只是碰到的（標註線、疊在一起的另一行字）不算，另外列出來。"""
    W = [(i, f) for i, f in L if S.rows[i][0]["kind"] in TEXTS]
    if not W:
        return L, []
    V = np.asarray(q.get("area") or q["line"], float)
    lo, hi = V.min(0), V.max(0)
    k = int((hi - lo)[1] > (hi - lo)[0])  # 直的字，線也是直的

    def fit(i):  # (這個字被劃掉多少, 這條線有多少在這個字上)
        b = S.box[i]
        n = max(0.0, min(hi[k], b[k + 2]) - max(lo[k], b[k]))
        return n / max(b[k + 2] - b[k], 1e-6), n / max(hi[k] - lo[k], 1e-6)

    F = {i: fit(i) for i, _ in W}
    one = [i for i in F if min(F[i]) > 0.85]
    keep = one or [i for i in F if F[i][0] > 0.6] or [W[0][0]]
    if one:  # 疊在一起、寫得一模一樣的，看起來是同一個字
        best = max(one, key=lambda i: min(F[i]))
        same = lambda i: (
            clean(S.rows[i][0]["text"]) == clean(S.rows[best][0]["text"]) and np.abs(S.box[i] - S.box[best]).max() < 0.5
        )
        keep = [best, *(i for i in one if i != best and same(i))]
    return [(i, 1.0) for i in keep], [R.tag(S.rows[i][0]) for i, f in L if i not in keep and f >= 0.5]


def under(S, area=None, line=None, point=None, tol=5.0):
    """圈起來的、線劃過的、點到的，各是哪些物件。最像的排前面：[(第幾列, 多像 0～1)]。"""
    B = S.box
    if not len(B):
        return []
    size = lambda i: max(B[i][2] - B[i][0], 0.2) * max(B[i][3] - B[i][1], 0.2)
    if area is not None:
        P = shapely.make_valid(shapely.Polygon(area)).buffer(0.8)
        x0, y0, x1, y1 = P.bounds
        near = np.flatnonzero((B[:, 2] > x0) & (B[:, 0] < x1) & (B[:, 3] > y0) & (B[:, 1] < y1))
        out = []
        for i in near:
            b = B[i] + (-0.05, -0.05, 0.05, 0.05)
            full = P.intersection(shapely.box(*b)).area / ((b[2] - b[0]) * (b[3] - b[1]))
            r = S.rows[i][0]
            if full < 0.55 and r["kind"] not in TEXTS:  # 大的東西只有一段在圈裡：看線有沒有經過
                G = S.lines(*S.rows[i])
                if len(G) and not shapely.intersects(P, shapely.linestrings(G.reshape(-1, 2, 2))).any():
                    continue
                full = min(full, 0.3)
            if full > 0.02:
                a = max(0, min(b[2], x1) - max(b[0], x0)) * max(0, min(b[3], y1) - max(b[1], y0))
                fit = a / ((b[2] - b[0]) * (b[3] - b[1]) + (x1 - x0) * (y1 - y0) - a)  # 圈得剛剛好的，就是他要圈的
                out.append((int(i), float(full), r["kind"] in TEXTS, fit))
        return [(i, f) for i, f, *_ in sorted(out, key=lambda q: (q[1] < 0.55, not q[2], -q[3], size(q[0])))]
    if line is not None:  # 劃掉：線穿過字的一半以上
        L = shapely.LineString(line)
        x0, y0, x1, y1 = L.buffer(0.5).bounds
        out = []
        for i in np.flatnonzero((B[:, 2] > x0) & (B[:, 0] < x1) & (B[:, 3] > y0) & (B[:, 1] < y1)):
            r, b = S.rows[i][0], B[i]
            if r["kind"] in TEXTS and (w := max(b[2] - b[0], b[3] - b[1])) > 0.5:
                if (f := L.intersection(shapely.box(*b)).length / w) > 0.4:
                    out.append((int(i), min(1.0, float(f))))
        if out:
            return sorted(out, key=lambda q: (-round(q[1], 1), size(q[0])))
        point = np.mean(np.asarray(line, float), 0)
    p = np.asarray(point, float)
    d = np.hypot(*np.maximum(0, np.maximum(B[:, :2] - p, p - B[:, 2:])).T)
    out = [(int(i), S.far(i, p)) for i in np.flatnonzero(d <= tol)]
    return [
        (i, 1 - f / tol / 2)
        for i, f in sorted((q for q in out if q[1] <= tol), key=lambda q: (q[1] > tol / 3, size(q[0])))
    ]


# ---- 他說的話 ----


KIND = (
    ("問", r"[?？]\s*$|為什麼|為何|請說明|請確認|請釐清|請補充說明|why|clarify|confirm"),
    ("刪", r"刪|拿掉|去掉|移除|拆除|不要(?!動)|取消|擦掉|delete|remove|omit|erase"),
    (
        "照",
        r"比照|參照|參考|(?:跟|和|與|同|像).{1,24}一樣|照(?!片|明)|同(?=[A-Za-z]{0,3}-?\d)|same as|similar to|match|as shown",
    ),
    (
        "改",
        r"(?:大|小|長|短|高|低|寬|窄|深|淺|多|少|厚|薄|粗|細|密|疏)一?[點些]|改|換|移|搬|挪|往[東西南北左右上下]|修正|更正|調整|放大|縮小|[加放調變](?:大|深|寬|長|高|厚|粗|細|密|疏)|縮短|降低|提高|應為|應該是|有誤|不對|錯|change|revise|move|should be|wrong|->|→",
    ),
    ("加", r"加|增|補|標示|標註|註明|畫上|add|insert|provide|show|missing|少了?|漏"),
)
HOW = r"粗|細|顏色|圖層|線型|虛線|實線|字高|字型|移|搬|挪|轉|翻|對齊|置中|放大|縮小|延長|縮短|接到|連到|斷開|打開|關掉|往[東西南北左右上下]|[改換]用|[改換畫標寫註][成為在到]|重[畫標寫排]|分開|合併|隱藏|move|rotate|align|bold|dash|colou?r|layer"  # 不是換數字，但說得出要怎麼改
MOVE = r"(?:移|挪|搬)(?:動|開|走|過去|過來)?(?:一下|一點|些|$|[，。])|往旁邊"  # 說要移，沒說移到哪、移多少
VAGUE = r"(?:大|小|長|短|高|低|寬|窄|深|淺|多|少|厚|薄|粗|細|密|疏)一?[點些]|適當|酌予|左右|再看看|怪怪的|看起來不|太[大小長短高低寬窄深淺多少厚薄粗細密疏]|[加放](?:大|寬|高|深|長|厚)(?!\s*(?:到|成|為|至)?\s*\d)"


LEVEL = r"(?i)(?<![a-z])([a-z]{0,3}L)\.?\s*(?=[-+±]?\d+\.\d)"


def level(t):
    """「EL.102.06 改成 EL.102.00」：前面寫的都一樣，是換數字，不是換字。"""
    return re.sub(LEVEL, "", trad(t)) if len({x.upper() for x in re.findall(LEVEL, t)}) == 1 else trad(t)


def hear(say, known=lambda s: False):
    """一句話先聽個大概：改、加、刪、照，舊的和新的是什麼。拿不準的留空，不要硬猜。
    known(一段字) 說圖上是不是本來就這樣寫：「挖深2.0m」是圖上的字，不是要他再加深 2 公尺；「20cm級配」的 20 也不是新的數字。"""
    t = heed.metric(literal.quotes(level(say)))
    o = re.sub(
        r"「[^」]*」", "「」", t
    )  # 引號裡面是圖上的字，不是他要我們做的事：「旁邊加註「可改作書房」」是加，不是改
    o = o if re.search(r"[A-Za-z\u4e00-\u9fff]", o) else t
    out = {"kind": next((k for k, p in KIND if re.search(p, o, re.I)), ""), "all": bool(re.search(heed.ALL, o, re.I))}
    X = rf"「[^」]+」|{FEET}|[φΦ⌀]?{NUM}(?:\s*[%:：/]\s*{NUM})?|[A-Za-z]{{1,3}}-?\d{{1,3}}"
    M = r"\s*(公尺|公分|公釐|cm|mm|m(?![a-z]))?"
    bare = lambda x: x.strip("「」 ")
    step = rf"(加深|挖深|降低|下降|調低|抬高|提高|墊高|升高|調高|加大|放大|加寬|加長|加高|加厚|增加|縮小|縮短|減少|減小|改窄|改短|[降升抬墊](?=\s*(?:了|約)?\s*{NUM}\s*(?:公|cm|mm|m)))\s*(?:了|約)?\s*({NUM}){M}"
    quoted = lambda m: t.rfind("「", 0, m.start()) > t.rfind("」", 0, m.start())
    if m := next((m for m in re.finditer(step, t, re.I) if not quoted(m) and not known(m[0])), None):
        out |= {
            "kind": "改",
            "step": val(m[2]) * (UNIT[m[3].lower()] if m[3] else 1),
            "down": m[1] in ("降", "降低", "下降", "調低", "縮小", "縮短", "減少", "減小", "改窄", "改短"),
            "deep": m[1] in ("加深", "挖深"),
        }
    elif (d := heed.shift(t)) and not known(d["said"]):  # 「往右移 2 公尺」
        return out | {"kind": "改", "shift": d}
    elif (d := heed.step(t)) and not known(d["said"]):  # 「再低 5 公分」
        out |= {"kind": "改", **d}
    elif m := re.search(rf"({X}){M}\s*(?:{SAME})\s*({X}){M}", t, re.I):
        out |= {"was": bare(m[1]), "to": bare(m[3])} | ({"unit": m[4].lower()} if m[4] else {})
        if re.fullmatch(r"[A-Za-z]{1,3}-?\d{1,3}", out["was"]) and re.fullmatch(rf"[φΦ⌀]?{NUM}.*", out["to"]):
            out.pop("was")  # 「B2 改 22.70」：B2 是在哪裡，不是舊的數字
    elif m := re.search(rf"(?:{SAME})\s*({X}){M}", t, re.I) or re.fullmatch(rf"\s*({X}){M}\s*", t):
        out |= {"to": bare(m[1])} | ({"unit": m[2].lower()} if m[2] else {})
    if (
        out["kind"] == "改"
        and not out.get("to")
        and "step" not in out
        and not re.search(r"移|挪|搬|往[東西南北左右上下]", o)
    ):  # 「進池孔改寬 50 公分」：句子裡只有一個帶單位的數字
        U = [
            m.groups()
            for m in re.finditer(rf"([φΦ⌀]?{NUM})\s*(公尺|公分|公釐|cm|mm|m)(?![a-z])", t, re.I)
            if not quoted(m)
            and not (re.match(r"[A-Za-z\u4e00-\u9fff]{2}", t[m.end() :]) and known(t[m.start() : m.end() + 2]))
        ]
        if len(U) == 1:
            out |= {"to": U[0][0], "unit": U[0][1].lower()}
    if out.get("to") and out["kind"] in ("", "加"):
        out["kind"] = "改"
    return out


def fitted(to, unit, raw, text, sure=False):
    """他說的數字，照圖上那個數字的單位寫。圖上寫 0.05 m、他說 7.5 公分，就是 0.075。回傳 (新的寫法, 有沒有把握)。
    沒說單位、又差了好幾倍的（圖上 0.05，他說 7.5），多半是單位不同：算給他看，要他點頭。"""
    m, r = re.fullmatch(rf"([φΦ⌀]?)({NUM})", to), re.fullmatch(rf"[φΦ⌀]?({NUM})", raw)
    if not m or not r or not val(r[1]) or not val(m[2]):
        return to, True
    a, v = abs(val(r[1])), val(m[2])
    far = lambda k: abs(math.log(abs(v) * k / a))
    here = re.search(rf"{START}{re.escape(raw)}\s*(公尺|公分|公釐|cm|mm|m(?![a-z²³23]))", clean(text), re.I)
    if unit:
        k = min([UNIT[unit] / UNIT[here[1].lower()]] if here else [UNIT[unit] / u for u in (1, 0.01, 0.001)], key=far)
    else:
        k = min((1, 0.01, 0.001, 100, 1000), key=far) if not sure and far(1) > math.log(8) else 1
    if k == 1:
        return to, True
    x = v * k
    n = next((d for d in range(5) if abs(round(x, d) - x) < 1e-7), 4)
    return m[1] + style(x, r[1], n), bool(unit)


def scale(q, o, old, new, said):
    """差了好幾倍，多半是單位不同：算給他看，要他點頭。"""
    q["ask"] = f"圖上寫 {old}，他說 {said}，差很多：是單位不一樣，要改成 {new} 嗎？"
    q["opts"] = [o | {"was": old, "to": new, "say": f"「{old}」改成「{new}」"}]
    q["was"] = q["to"] = ""


def number(to, texts, was=None, unit=""):
    """他說改成 22.70，圈到的字裡面哪一個是舊的。回傳 [(差多少, 舊的寫法, 第幾個字, 新的寫法, 有沒有把握)]，最像的在前面。"""
    if was:
        return [
            (0, was, i, *fitted(to, unit, was, t, True))
            for i, t in enumerate(texts)
            if re.search(rf"{START}{re.escape(was)}(?!\d|\.\d)", clean(t))
        ]
    m = re.fullmatch(rf"([φΦ⌀]?)({NUM})(\s*[%:：/]\s*{NUM})?", to)
    if not m and (c := re.fullmatch(r"([A-Za-z]{1,3})-?\d{1,4}", to)):  # 「孔徑改 D100」：找一樣字母開頭的 D75
        out = [
            (0.1, x[0], i, to, True)
            for i, t in enumerate(texts)
            for x in re.finditer(rf"(?<![A-Za-z0-9]){c[1]}-?\d{{1,4}}(?![0-9A-Za-z])", clean(t))
            if x[0] != to
        ]
        return out
    if not m:
        return [(0, clean(t), i, to, True) for i, t in enumerate(texts) if len(clean(t)) <= 12]
    out = []
    for i, t in enumerate(texts):
        for q in re.finditer(
            rf"([φΦ⌀]?){START}(?<![A-Za-z])({NUM})(\s*[%:：/]\s*{NUM})?(?!\d|\.\d|,\d{{3}}(?!\d))", clean(t)
        ):
            if q[3] and not m[3] and bool(q[1]) == bool(m[1]):  # 「1 : 1.5」他寫「改成 1.6」：講的是後面那個
                b, v = re.search(NUM, q[3])[0].lstrip("+"), val(m[2])
                if b != to and 0.3 < abs(v) / max(abs(val(b)), 1e-9) < 3.3:
                    out.append((abs(val(b) - v) / max(abs(v), abs(val(b)), 1e-9) + 0.1, b, i, to, True))
                continue
            if bool(q[1]) != bool(m[1]) or bool(q[3]) != bool(m[3]):
                continue
            neu, sure = fitted(to, unit, q[0], t) if not q[3] else (to, True)
            z = re.search(NUM, neu)[0]
            a, d, v, n = val(q[2]), len(q[2].partition(".")[2]), val(z), len(z.partition(".")[2])
            gap = abs(a - v) / max(abs(v), abs(a), 1e-9) + (0 if d == n else 0.35) + 0.5 * (not sure)
            if q[0] != neu and (gap < 0.9 or len(texts) == 1):
                out.append((gap, q[0], i, neu, sure))
    return sorted(out)


def pieces(old, new):
    """整句改寫的，拆成一小段一小段換：「欄杆高 1.10，頂標高 104.10」改成 1.20 和 104.20，是換兩個數字。
    換掉的那段在原句裡要只有一個，不然就連旁邊的字一起。改太多的整句換。"""
    cut = lambda s: re.findall(rf"{DIGITS}|[A-Za-z]+|\s+|.", s, re.S)
    A, B = cut(old), cut(new)
    G = [g for g in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes() if g[0] != "equal"]
    if not G or difflib.SequenceMatcher(None, A, B, autojunk=False).ratio() < 0.5:
        return [(old, new)]
    out, last = [], 0
    for _, i, j, k, l in G:
        n = 0
        while True:  # 往兩邊多帶幾個字，帶到這一段在原句裡只有一個
            a, b = max(last, i - n), min(len(A), j + n)
            x = "".join(A[a:b])
            if (
                x.strip()
                and len(
                    re.findall(
                        (r"(?<!\d)(?<!\d\.)" if x[0].isdigit() else "")
                        + re.escape(x)
                        + (r"(?!\d|\.\d)" if x[-1].isdigit() else ""),
                        old,
                    )
                )
                == 1
            ):
                break
            n += 1
            if n > len(A):
                return [(old, new)]
        out.append((x, "".join([*A[a:i], *B[k:l], *A[j:b]])))
        last = b
        if any(g[1] < last for g in G if g[1] > i):  # 帶到下一段去了，拆不開
            return [(old, new)]
    return out


def same_kind(to, old):
    """新的數字照舊的寫法寫：舊的有 φ 或兩位小數，新的也要。"""
    a, b = re.fullmatch(rf"([φΦ⌀]?)({NUM})", old), re.fullmatch(rf"([φΦ⌀]?)({NUM})", to)
    if not a or not b:
        return to
    return a[1] + style(val(b[2]), a[2], len(b[2].partition(".")[2]))


# ---- 只有一句話：指的是哪裡 ----
THING = {
    "指北針|指北|方向標": r"north|指北|n.?arrow",
    "比例尺": r"scale.?bar|比例尺",
    "圖框|標題欄|圖簽|title ?block": r"title|frame|border|圖框|圖簽",
    "流向|箭頭": r"flow|arrow|流向",
    "剖面線|剖切線|剖面符號|剖切符號": r"sect|剖",
    "樹|喬木|灌木|植栽": r"tree|plant|shrub|樹|植栽",
    "車位": r"park|車位",
    "樓梯": r"stair|樓梯",
    "電梯": r"elev(?!ation)|lift|電梯",
    "門": r"door|門",
    "窗": r"window|窗",
}  # 沒有寫字的東西，圖塊多半這樣取名


STOP = "the|this|that|and|for|from|with|should|please|delete|remove|omit|erase|change|revise|move|add|insert|provide|show|missing|clarify|confirm|here|note|text"  # 不是東西的名字


def ids(R, t):
    """話裡的 #2D7 是圖上的編號；#4@20、4-#16 是鋼筋，圖上沒有這個編號的也不算。"""
    from read import Lost as No

    out = []
    for m in re.finditer(r"(?<![-\w])#([0-9A-Fa-f]+(?:\.[0-9A-Fa-f]+)?)(?![\w])(?!\s*@)", t):
        try:
            L = R.tagged(m[1])
        except No:
            continue
        if not re.fullmatch(r"(?:[2-9]|1[0-8])", m[1]) or not R.rows("text like ? limit 1", f"%#{m[1]}%"):
            out += L
    return out


tilde = lambda t: re.sub(r"\s*[~～〜]\s*", "~", t)


def places(R, say, old=None, tries=60):
    """一句話裡提到的圖號、代號、數字、東西的名字，圖上哪一處最符合。回傳 [(幾分, 圖名, [列…])]，同一處的字放一起。"""
    t = clean(trad(say))
    if L := ids(R, t):
        return [
            (99, S.name, [i for i, (r, _) in enumerate(S.rows) if r["id"] in {q["id"] for q in L}]) for S in homes(R, L)
        ]
    where = told_sheets(R, say)
    head = {clean(short(sh["name"])) for sh in R.sheets}
    old = old or hear(say)
    code = [c for c in re.findall(r"(?<![A-Za-z0-9.])[A-Za-z]{1,3}-?\d{1,3}[a-z]?(?![\d.])", t) if c not in head]
    code += re.findall(r"\d+K?\+\d+(?:\.\d+)?", t)
    nums = [n for n in re.findall(rf"{START}(?<![A-Za-z#+-]){NUM}(?![\d.])", t) if n != old.get("to") and "." in n]
    quote = [a for a in re.findall(r"「([^」]+)」", literal.quotes(trad(say))) if a != old.get("to")]
    quote = [re.sub(r"\s*(?:…+|\.{2,}|⋯+)$", "", a) for a in quote]  # 「E7～北入池…」：後面省略了
    eng = [
        u
        for u in re.findall(r"[A-Za-z][A-Za-z0-9&/.'-]*(?: [A-Za-z0-9&/.'-]+)*", re.sub(r"「[^」]*」", " ", t))
        if len(u) > 2 and u not in head
    ]
    runs = re.findall(
        r"[\u4e00-\u9fff]{2,}",
        re.sub(
            rf"{SAME}|{'|'.join(p for _, p in KIND)}|[的把將請在到]|旁邊|這裡|那個|這個|位置|內容|地方|部分|檢討|確認|補充|相關|是否|符合|規定",
            " ",
            t,
        ),
    )
    asked = [(m[0], x) for w, x in THING.items() if (m := re.search(w, t, re.I))]
    notes = {n: trad(l["note"]) for n, l in R.I.meta["layers"].items() if l.get("note")}
    out = []
    for sh in where or R.sheets:
        S = sheet(R, sh)
        W = [
            (i, clean(trad(r["text"])).replace("\n", " "))
            for i, (r, _) in enumerate(S.rows)
            if r["text"] and r["kind"] in TEXTS
        ]
        B = [
            (i, 5, w)
            for w, x in asked
            for i, (r, _) in enumerate(S.rows)
            if r["kind"] == "INSERT" and r["name"] and re.search(x, r["name"], re.I)
        ]
        if not W and not B:
            continue
        hits = {}

        X = dict(W)
        num = bool(re.search(r"\d", old.get("to") or "")) and literal.plain(old["to"])

        def add(i, p, w):
            if num and i in X and not re.search(r"\d", X[i]):  # 他要改的是數字，沒有數字的字排後面
                p *= 0.7
            hits.setdefault(i, {})[w] = max(p, hits.get(i, {}).get(w, 0))

        [add(*b) for b in B]
        for u in runs if not any(r["text"] for r, _ in S.rows) or len(S.rows) < 20000 else ():
            on = {
                n
                for n, l in notes.items()
                if any(u[a : a + 2] in l for a in range(len(u) - 1))
                and max(len(u[a:b]) for a in range(len(u)) for b in range(a + 2, len(u) + 1) if u[a:b] in l)
                >= min(3, len(u))
            }
            if I := [i for i, (r, _) in enumerate(S.rows) if not r["text"] and r["layer"] in on]:
                I.sort(
                    key=lambda i: -(S.rows[i][0]["len"] or 0)
                )  # 同一層的線是同一樣東西，最長的在前面，不是圖例裡那一小段
                out.append((3.2, S.name, I[:40]))
        for i, x in W:
            [
                add(i, 6 + 2 * (tilde(q) == tilde(x)) + (tilde(x).startswith(tilde(q))), q)
                for q in quote
                if q and tilde(q) in tilde(x)
            ]
            for u in eng:  # 英文：連著幾個字都有，才算在講它
                W_ = u.split()
                n = max(
                    (
                        b - a
                        for a in range(len(W_))
                        for b in range(a + 1, len(W_) + 1)
                        if literal.within(" ".join(W_[a:b]), x)
                        and re.search(rf"(?i)(?!(?:{STOP})\b)[A-Za-z]{{3,}}", " ".join(W_[a:b]))
                    ),
                    default=0,
                )
                if n:
                    add(i, min(7, 1.5 + 1.6 * n) * (1 if len(x) < 30 else 0.6) + 2 * (u.casefold() == x.casefold()), u)
            for c in code:
                if m := re.search(rf"(?<![A-Za-z0-9]){re.escape(c)}(?![0-9A-Za-z])", x):
                    among = re.search(r"[~～至到]\s*$", x[: m.start()]) or re.match(
                        r"\s*[~～至到]", x[m.end() :]
                    )  # 「E6～E7」講的是一段
                    add(i, 2.5 if among else 6 if len(x) <= len(c) + 4 or x.startswith(c) else 4, c)
            [add(i, 5, n) for n in nums if has(x, n)]
            for u in runs:
                k = max(
                    (k for k in range(2, len(u) + 1) if any(u[a : a + k] in x for a in range(len(u) - k + 1))),
                    default=0,
                )
                if k:
                    add(
                        i, (min(4, k) + 0.1 * k) * (1 if len(x) < 24 else 0.5) + 2 * (k == len(x)), u
                    )  # 右岸地盤高、左岸地盤高：多對一個字的先
        C = np.array([(S.box[i][:2] + S.box[i][2:]) / 2 for i in hits]).reshape(-1, 2)
        for a, i in enumerate(hits):  # 每一處：這個字，加上 30 mm 裡面別的有提到的字
            d = np.hypot(*(C - C[a]).T)
            best, who = {}, {}
            for j, dist in zip(hits, d):
                if dist < 30:
                    for w, p in hits[j].items():
                        if p * (1 - dist / 60) > best.get(w, 0):
                            best[w], who[w] = p * (1 - dist / 60), j
            out.append(
                (
                    round(sum(best.values()), 2),
                    S.name,
                    sorted({i, *who.values()}, key=lambda j: (j != i, d[list(hits).index(j)])),
                )
            )
    out.sort(key=lambda q: -q[0])
    pick = []
    for p, n, I in out[:tries]:  # 離得近的算同一處
        S = sheet(R, n)
        c = (S.box[I[0]][:2] + S.box[I[0]][2:]) / 2
        if not any(m == n and np.hypot(*(c - e)) < 30 for _, m, _, e in pick):
            if old.get("kind") in ("照", "刪", "加") and not re.search(
                r"」\s*(?:的)?(?:旁|附近|[左右上下]|隔壁|後面|前面)", say if old["kind"] != "加" else ""
            ):  # 整個照著唸的就是它，旁邊剛好也對到幾個字的不算
                full = {tilde(q) for q in quote if q}
                I = [
                    i for i in I if (x := S.rows[i][0]["text"]) and tilde(" ".join(clean(trad(x)).split())) in full
                ] or I
            pick.append((p, n, I, c))
    return [(p, n, I) for p, n, I, _ in pick]


def homes(R, rows):
    """這些物件印在哪幾張。"""
    ids = {r["id"] for r in rows}
    return [S for sh in R.sheets if (S := sheet(R, sh)) and any(r["id"] in ids for r, _ in S.rows)]


# ---- 一筆 → 指的是誰、要變成什麼 ----
def core(q, told=False):
    """拿掉「連動的一起改」「坡度不變」以後，他要改的那一句。told 是他本來怎麼說的（「其他的照這樣」）。"""
    say = heed.follow(told and q.get("told") or q.get("say", ""))[0]
    return heed.hold(say, lambda w: next((k for k in q.get("keep", []) if w in k["say"]), None))[0]


def settle(R, q):
    """q 是收進來的一筆。補上 sheet、box、ents、kind、was、to、do（照這樣換字）、ask。程式猜的，看過的人說了算。"""
    say, q["follow"] = heed.follow(q.get("say", ""))  # 「連動的一起改」不是在說改哪裡，另外記
    say, q["keep"] = heed.hold(say, lambda w: about.held(R, w))  # 「坡度不變」也不是，是改的時候要守住的
    tight = lambda s: re.sub(r"\s", "", clean(trad(s))).casefold()
    h = hear(say, lambda s: any(tight(s) in tight(x) for _, x in literal.lines(R)))
    free = not (q.get("area") or q.get("line") or q.get("point") or q.get("ents") or q.get("like"))
    E = literal.exact(R, say) if say and free else None  # 照著圖上整行字唸的
    q |= {"ask": "", "opts": [], "do": [], "thing": "", "also": {}, "else": [], "rest": []}
    [q.pop(k, None) for k in ("set", "many", "via", "held", "move", "turn")]
    G = about.find(R, q, h, say) if say and free else None  # 搬東西、「W4 改成 W1 那種」、「主臥的窗」
    E = None if G else E
    part = re.split(LIKEWISE, clean(trad(say)), maxsplit=1) if not E or re.search(LIKEWISE, E["rest"]) else []
    if E and not E["value"]:
        h |= {"kind": "改", "was": "", "to": ""}
    if len(part) == 2 and len(part[0].strip()) > 1 and len(part[1].strip()) > 1:
        if (k := hear(part[0])["kind"]) in ("加", "改", "刪"):
            h["kind"] = k
        if (q.get("like") or {}).get("file"):  # 照的是另外給的參考圖，不在我們的圖裡找
            say = part[0]
        elif L := likes(R, say, ""):
            q["like"], say = L, part[0]
    for k in ("kind", "was", "to"):
        q[k] = q.get(k) or h.get(k, "")
        h[k] = q[k]
    if not E and not q["to"] and "step" not in h and q["kind"] in ("改", "", "問") and (two := swapped(R, say)):
        q["kind"], q["was"], q["to"] = h["kind"], h["was"], h["to"] = "改", *two
        say = f"{re.sub('|'.join(map(re.escape, two)), ' ', re.split(LIKEWISE, say)[0])} {two[0]} 改成 {two[1]}"
    q |= {"all": h["all"], "unit": h.get("unit", "")}
    S = sheet(R, q["sheet"]) if q.get("sheet") else None
    I, T = [], []
    said = literal.split(say) if q["kind"] in ("改", "") and not q.get("like") and not G else None
    if said and level(say) != trad(say) and (m := re.match(LEVEL, said[1])):
        said = (said[0], said[1][m.end() :], *said[2:])
    lit = bool(said and said[1] and not literal.plain(said[1]))  # 要變成的不是單單一個數字：照字面換
    on = lambda: [sheet(R, sh) for sh in told_sheets(R, E["rest"] if E else say)]
    weak = E if E and E["value"] else None  # 「電氣室 改成 G.05」：先當成量去找，都找不到才問是不是要換這幾個字
    E = None if weak else E
    loose = (
        said[1] if free and lit and not E and not literal.single(said[1]) else ""
    )  # 新的是一段字：不可以抓裡面的一個數字去換
    if loose:
        q["to"], h["to"], h["was"] = "", "", ""
    if q.get("area") or q.get("line") or q.get("point"):
        L = under(S, q.get("area"), q.get("line") if q.get("strike") else None, q.get("point")) if S else []
        if q.get("strike"):
            L, q["skip"] = struck(R, S, q, L)
        if q.get("strike") and not q["kind"]:
            q["kind"] = "改" if q["to"] else "刪"
        I = [i for i, f in L if f >= 0.5] or [i for i, _ in L[:3]]
    elif q.get("ents"):
        ids = {r["id"] for e in q["ents"] for r in R.tagged(e.lstrip("#"))}
        S = S if S and any(r["id"] in ids for r, _ in S.rows) else next(iter(homes(R, [{"id": i} for i in ids])), None)
        I = [i for i, (r, _) in enumerate(S.rows) if r["id"] in ids] if S else []
        if I and q["was"] and not any(S.rows[i][0]["text"] for i in I):  # 點到的是圖塊，他改的是圖塊裡面的字
            top, w = {S.rows[i][0]["handle"] for i in I}, " ".join(clean(q["was"]).split())
            I = [
                i for i, (r, _) in enumerate(S.rows) if r["handle"] in top and " ".join(clean(r["text"]).split()) == w
            ][:1] or I
    elif E:
        ok = {r["id"] for s in on() for r, _ in s.rows}
        rows = [r for r, _ in E["rows"] if r["id"] in ok] or [r for r, _ in E["rows"]]
        if len(rows) == 1 and E["sure"]:
            S, I = next(
                ((s, i) for s in homes(R, rows) for i, (r, _) in enumerate(s.rows) if r["id"] == rows[0]["id"]),
                (None, 0),
            )
            I = [I] if S else []
            q["was"], q["to"] = E["old"], literal.typed(say, E["new"])
            if S and E["old"] != E["rows"][0][1]:  # 只換一行裡的一段
                S, I = letters(
                    R,
                    q,
                    S,
                    [
                        {
                            "r": rows[0],
                            "x": E["rows"][0][1],
                            "old": E["old"],
                            "new": E["new"],
                            "sure": True,
                            "clear": True,
                        }
                    ],
                )
        else:
            two = E["opts"] or [(E["old"], E["new"])]
            S, I = letters(
                R,
                q,
                None,
                [
                    {"r": r, "x": E["rows"][0][1], "old": a, "new": b, "sure": False, "clear": not E["opts"]}
                    for r in rows[:8]
                    for a, b in (two if len(rows) == 1 else two[:1])
                ],
            )
            if E["opts"] and len(rows) == 1:
                for o, (a, b) in zip(q["opts"], two):
                    o |= {"was": a, "to": b, "say": f"「{a}」→「{b}」"}
                q["ask"], q["was"], q["to"] = "有兩種讀法，要換成哪一種？", "", ""
    elif G:
        S, I = G
    elif L := slopes(R, say):
        q["opts"] = [
            option(R, s.name, I, what=o["say"]) | {k: o[k] for k in ("say", "ents", "was", "to") if k in o}
            for o in L[:8]
            if (s := next(iter(homes(R, [r for e in o["ents"] for r in R.tagged(e[1:])])), None))
            and (I := [i for i, (r, _) in enumerate(s.rows) if R.tag(r) in o["ents"]])
        ]
        I = []
        q["ask"] = "坡度是兩頭的溝底和距離算出來的，只換字會對不起來。" + (
            "動哪一頭？" if "to" in L[0] else "要改哪一段？"
        )
        q["kind"], q["was"], q["to"], h["to"] = "改", "", "", ""
        S = S or (sheet(R, q["opts"][0]["sheet"]) if q["opts"] else None)
    elif lit and (
        F := literal.field(
            R, say, S or next(iter(on()), None) or (sheet(R, R.sheets[0]) if len(R.sheets) == 1 else None)
        )
    ):
        S = S or next(iter(on()), None) or sheet(R, R.sheets[0])
        i, old, new = F
        I = letters(R, q, S, [{"r": S.rows[i][0], "x": old, "old": old, "new": new, "sure": True, "clear": True}])[1]
    elif lit and (F := literal.find(R, say, on())):
        S, I = letters(R, q, S, F)
    elif (T := which(R, say, h)) and (q["to"] or h.get("step") or q["kind"] in ("改", "問", "")):
        S = next((sheet(R, sh) for sh in told_sheets(R, say)), None)
        if len(T) == 1 and "rivals" not in T[0]:
            if m := re.search(NUM, q["was"] or ""):  # 他說了代號和舊的數字：符號旁邊只寫一個數字的，也是同一件
                have = {x["id"] for h_, _ in T[0]["src"] for x in R.tagged(h_)}
                T[0]["src"] = list(T[0]["src"])
                for s_, i_ in by_old(R, say, m[0], 40):
                    r = s_.rows[i_[0]][0]
                    if r["id"] not in have:
                        have.add(r["id"])
                        T[0]["src"].append(
                            (
                                R.tag(r)[1:],
                                next(x for x in re.findall(rf"{START}{NUM}", clean(r["text"])) if has(x, m[0])),
                            )
                        )
            S, I = seat(R, S, T[0])
        elif len(T) == 1:
            S, I = seat(R, S, T[0])
            q["opts"] = [
                option(R, S.name, I, T[0]["src"][0][1], tag=T[0])
                | {"was": T[0]["src"][0][1], "to": write(T[0], T[0]["src"][0], h)[1]}
            ]
            q["ask"] = "是指這個嗎？" + (
                f"圖上還有{'、'.join(f'「{x}」' for x in T[0]['rivals'][:4])}"
                if T[0]["rivals"]
                else "他說的名字，圖上不是這樣寫"
            )
            I, T, q["to"], h["to"] = [], [], "", ""
        else:
            q["opts"] = [option(R, *(lambda s_, i: (s_.name, i))(*seat(R, S, t)), t["src"][0][1], tag=t) for t in T[:6]]
            q["ask"] = (
                f"圖上寫了 {len(T)} 種數字，是哪一個？"
                if len({(t["name"], t["node"]) for t in T}) == 1
                else f"有 {len(T)} 樣東西都像，是哪一個？" + ("還是都改？" if len({t["v"] for t in T}) == 1 else "")
            )
            S = S or sheet(R, q["opts"][0]["sheet"])
    elif q["to"] and (m := re.fullmatch(rf"[φΦ⌀]?({NUM})", clean(q["was"]))) and (L := by_old(R, say, m[1])):
        as_said = rf"{START}{re.escape(m[1])}(?!\d|\.\d)"  # 他說 2.0，圖上一處寫 2.0、一處寫 2：先認寫法一樣的
        one = [x for x in L if re.search(as_said, clean(x[0].rows[x[1][0]][0]["text"]))]
        L = one if len(one) == 1 else close_to(R, say, L)
        S, I = L[0]
        q["via"] = re.findall(CODE, clean(trad(say)))  # 靠「離 ZK03 最近」找到的
        if len(L) > 1:
            q["opts"], q["ask"] = (
                [option(R, s.name, i, m[1]) for s, i in L[:6]],
                f"圖上有 {len(L)} 處寫 {m[1]}，是哪一個？",
            )
            I = []
        q["was"] = next(
            (x for i in I for x in re.findall(rf"{START}{NUM}", clean(S.rows[i][0]["text"])) if has(x, m[1])),
            q["was"],
        )
        h["was"] = q["was"]
    elif said and not lit and (F := literal.find(R, say, on())):
        S, I = letters(R, q, S, F)
    else:
        S, I = words(R, q, h, S, say)
    if q["kind"] in ("改", "") and not (q["to"] or q["do"] or h.get("step")) and re.search(VAGUE, clean(say)):
        if S or current(R, say):
            q["ask"], q["opts"] = "要改到多少？" + current(R, say), []
    if not S:
        q["ask"] = q["ask"] or "不知道是哪一張圖"
        q["ents"] = q.get("ents") or []
        q["what"] = []
        return q
    q["sheet"] = S.name
    if h.get("shift"):
        about.plan(R, q, h, S, I)
    t = [
        i for i in I if S.rows[i][0]["text"] and S.rows[i][0]["kind"] in TEXTS and not (q.get("move") or q.get("turn"))
    ]
    if (
        (lit or say and not said and not q["to"])
        and t
        and not (q["do"] or q["ask"] or part_of_page(q))
        and (F := literal.here([(i, S.rows[i][0]["text"]) for i in t], say, whole=not free))
    ):
        I = (
            letters(
                R,
                q,
                S,
                [
                    {
                        "r": S.rows[i][0],
                        "x": " ".join(clean(trad(S.rows[i][0]["text"])).split()),
                        "old": a,
                        "new": b,
                        "sure": True,
                        "clear": True,
                    }
                    for i, a, b in F
                ],
            )[1]
            or I
        )
    if not q["do"] and (q["to"] or h.get("step")) and q["kind"] in ("改", "") and t:
        I = change(R, q, h, S, I, t, T[0] if len(T) == 1 else None)
        if q["to"] and literal.plain(q["to"]) and not (q["do"] or q["ask"]):  # 指到的這幾個字裡沒有數字可以改
            c, mid = S.box[t[0]], lambda b: (b[:2] + b[2:]) / 2
            near = sorted(
                (float(np.hypot(*(mid(S.box[i]) - mid(c)))), i)
                for i, (r, _) in enumerate(S.rows)
                if r["text"] and r["kind"] in TEXTS and re.search(r"\d", r["text"]) and i not in t
            )
            q["opts"] = [option(R, S.name, [i]) for d, i in near[:6] if d < 60]
            q["ask"] = (
                f"「{' '.join(clean(S.rows[t[0]][0]['text']).split())[:20]}」這裡沒有數字，要改成 {q['to']} 的是哪一個？"
            )
    if (
        q["kind"] == "刪"
        and q.get("area")
        and not q.get("strike")
        and len(I) > 1
        and not re.search(r"全部|都|整[個塊張排列組]|這些|這幾|所有|all|these", clean(say), re.I)
    ):
        n = len([i for i in I if S.rows[i][0]["parent"] is None])
        if n > 1:  # 刪錯救不回他的意思，圈到不只一個就先問
            q["ask"] = q["ask"] or f"圈到 {n} 個東西，要刪的是哪一個？還是全部？"
            q["opts"] = q["opts"] or [option(R, S.name, [i]) for i in I if S.rows[i][0]["parent"] is None][:6]
    if (
        (loose or free and lit and not single_place(q, S, I))
        and q["kind"] in ("改", "")
        and not (q["do"] or q.get("like"))
        and (not q["ask"] or weak and not any("was" in o for o in q["opts"]))
    ):
        if weak:
            letters(
                R,
                q,
                None,
                [
                    {"r": r, "x": x, "old": weak["old"], "new": weak["new"], "sure": False, "clear": True}
                    for r, x in weak["rows"][:8]
                ],
            )
        else:
            P = [p for p in places(R, literal.split(say)[0] or say)[:5] if p[0] >= 1.5]
            q["ask"] = f"要換成「{said[1][:40]}」的是哪一段字？圖上找不到他說的那一段"
            q["opts"] = [option(R, *p[1:]) for p in P]
        q["to"], I = "", []
    if (
        q["kind"] in ("改", "")
        and say
        and not (q["to"] or h.get("step") or q.get("like") or q["do"] or re.search(HOW, clean(say), re.I))
    ):
        q["ask"] = q["ask"] or "哪裡不對、要改成什麼？他沒有說" + (
            f"。圖上現在是 {T[0]['src'][0][1]}" if len(T) == 1 and T[0]["src"] else ""
        )
    if (
        q["kind"] == "改"
        and not (q["do"] or q["ask"] or q["to"])
        and re.search(MOVE, clean(say))
        and not re.search(r"\d", re.split(MOVE, clean(say))[-1] or "")
    ):
        q["ask"] = "要移到哪裡、移多少？他沒有說"
    if not say and not q.get("strike") and q["kind"] not in ("刪",) and not q["to"]:
        q["ask"] = q["ask"] or (
            "上面寫的字程式讀不出來，看小圖唸出來" if q.get("pic") and q.get("wrote") else "只有圈起來，沒有寫要怎麼改"
        )
    elif q.get("pic") and q.get("wrote") and not say:
        q["ask"] = "旁邊有寫字，程式讀不出來，看小圖唸出來"
    if q["kind"] == "照" and not q.get("like"):
        q["like"] = likes(R, say, S.name)
        q["ask"] = q["ask"] or ("" if q["like"] else "照哪一個做？圖上找不到他說的")
    if q.get("area"):
        a = np.array(q["area"])
        q["box"] = [round(float(v), 1) for v in (*a.min(0), *a.max(0))]
    elif q.get("point") and (not I or q["kind"] == "加"):
        x, y = q["point"]
        q["box"] = [round(v, 1) for v in (x - 12, y - 8, x + 12, y + 8)]
    elif I:
        b = np.array([S.box[i] for i in I if S.box[i][0] < S.size[0]][: 1 if q["thing"] else 12] or [S.box[I[0]]])
        q["box"] = [round(float(v), 1) for v in (*b[:, :2].min(0), *b[:, 2:].max(0))]
    if q["kind"] == "照" and not q["ask"]:
        match_(R, q, S, I, say)
        if q.get("set"):
            h["like"] = [
                r["text"] for e in q["like"].get("ents", [])[:1] for r in R.tagged(e.lstrip("#"))[:1] if r["text"]
            ]
    if not q["do"]:
        q["ents"] = q.pop("many", None) or list(dict.fromkeys(R.tag(S.rows[i][0]) for i in I[:40]))
    q["what"] = [R.name(S.rows[i][0], more=False) for i in list(dict.fromkeys(I))[:6]]
    if (
        q["kind"] == "刪"
        and len(q["ents"]) == 1
        and (w := next((S.rows[i][0]["text"] for i in I if S.rows[i][0]["text"]), ""))
        and len(w) > 3
    ):
        L = [R.tag(r) for r in R.rows("text = ? and vis = 1 and kind in ('TEXT', 'MTEXT', 'MULTILEADER') limit 40", w)]
        q["also"] = {KIN: K} if (K := [t for t in L if t not in q["ents"]]) else {}
    if not I and q["kind"] not in ("加", "照", "問") and not q["ask"]:
        q["ask"] = "這個位置沒有東西，是指旁邊的哪一個？"
    about.spare(R, q)
    unsaid(R, q, S, I, T[0] if len(T) == 1 else None, h)
    return q


LOOKS = {
    "字高": r"字高|字.{0,3}(?:大小|高度)|字(?:體|樣)?(?:也|都|有點)?(?:太|偏|過|不夠)[大小]|字.{0,30}一樣[大高]|text height|text size",
    "圖層": r"圖層|\blayer",
    "顏色": r"顏色|colou?r",
    "字型": r"字型|字體(?!太|偏|過|不夠|有點|大|小)|\bfont|text style",
}


def match_(R, q, S, I, say):
    """「字高跟 A-A 那個一樣」：照抄那一項設定，就是 AutoCAD 的 MATCHPROP。兩個不在同一個空間的字高不能照抄，留給人看。"""
    like = q.get("like") or {}
    r = next((r for e in like.get("ents", [])[:1] for r in R.tagged(e.lstrip("#"))), None)
    W = [k for k, p in LOOKS.items() if re.search(p, clean(trad(q.get("say", ""))), re.I)]
    if like.get("file") or not r or not W or not I:
        return
    e, out = S.rows[I[0]][0], []
    for k in W:
        c = {"字高": "h", "圖層": "layer", "顏色": "color", "字型": "name"}[k]
        if k in ("字高", "字型") and not (e["kind"] in ("TEXT", "MTEXT") and r["kind"] in ("TEXT", "MTEXT")):
            return
        if k == "字高" and e["space"] != r["space"]:
            return
        f = ("height" if e["kind"] == "TEXT" else "char_height") if k == "字高" else FIELD[k]
        a, b = (x[c] if x[c] is not None or f not in PLAINLY else PLAINLY[f] for x in (e, r))
        if b is not None and a != b:
            out.append([R.tag(e), f, a, b])
    if out:
        q["set"], I[:] = out, I[:1]


def unsaid(R, q, S, I, T, h):
    """要直接動手的，他說的每一個字都要用到；沒用到的記在 rest，那一件就不能直接改。"""
    say = core(q, told=True)
    if not say or q["ask"] or not S or not (q["do"] or q.get("set") or q["kind"] == "刪" and q["ents"]):
        return
    tags = list(dict.fromkeys([*(d[0] for d in q["do"]), *(d[0] for d in q.get("set", [])), *q["ents"]]))
    mine = [r for e in tags[:40] for r in R.tagged(e.lstrip("#"))[:1]]
    own = [r["text"] for r in mine if r["text"]] + h.get("like", [])
    words = [S.name, q.get("thing", ""), *(w for r in mine[:12] for w in cell(R, r)), *(r["name"] or "" for r in mine)]
    words += [R.I.meta["layers"].get(r["layer"], {}).get("note") or "" for r in mine]
    words += q.pop("via", [])
    words += [
        c for r in mine[:6] if (g := grid(R, r)) for c in g[0]["rows"][g[1]] if c
    ]  # 同一列別欄寫的：D1、大門、1200
    words += [sh["name"] for sh in told_sheets(R, say)] + [(q.get("like") or {}).get("say", "")]
    words += [
        r["text"] for e in (q.get("like") or {}).get("ents", []) for r in R.tagged(e.lstrip("#"))[:1] if r["text"]
    ]
    if T:
        words += [T["node"], T["name"], *T["call"]]
    for w, x in THING.items():  # 「指北針」是靠圖塊的名字 NORTH 找到的
        if any(r["name"] and re.search(x, r["name"], re.I) for r in mine) and (m := re.search(w, trad(say), re.I)):
            words.append(m[0])
    J = [i for i, (r, _) in enumerate(S.rows) if r["id"] in {r["id"] for r in mine}][:6]
    for i in J or I[:1]:
        c = (S.box[i][:2] + S.box[i][2:]) / 2
        d = np.hypot(*np.maximum(0, np.maximum(S.box[:, :2] - c, c - S.box[:, 2:])).T)
        words += [
            r["text"] for j in np.flatnonzero(d < 60)[:400] if (r := S.rows[j][0])["text"] and len(r["text"]) < 40
        ]
    unit = lambda x, t: (
        m[1].lower()
        if (m := re.search(rf"{START}{re.escape(x)}\s*(公尺|公分|公釐|cm|mm|m(?![a-z²³23]))", clean(t), re.I))
        else ""
    )
    nums, size = [], 0
    text = {R.tag(r): r["text"] or "" for r in mine}
    for t, a, b in q["do"]:
        A, B = re.findall(NUM, clean(a)), re.findall(NUM, clean(b))
        nums += [(x, unit(x, text.get(t, ""))) for x in A] + [(x, unit(A[0], text.get(t, "")) if A else "") for x in B]
        if len(A) == len(B) == 1 and val(A[0]):
            size = size or abs(val(B[0]) / val(A[0]))
    if q.get("set"):
        words += ["字高", "字的大小", "圖層", "顏色", "字型", "字體", "線型", "線寬"]
    done = [q.get("was", ""), q.get("to", ""), *(x for _, a, b in q["do"] for x in (a, b))]
    loose = bool((q.get("also") or {}).get(KIN)) or q["how"] == "他改好一處"
    q["rest"] = heed.rest(
        say, words, own, done, nums, size,
        whole=not loose or q["how"] == "他改好一處",
        step=bool(h.get("step")),
        like=bool(q.get("set")) or q["how"] == "他改好一處",
        kind=q["kind"],
        placed="圈" if q.get("area") or q.get("line") or q.get("point") else q["was"] if len(q["was"]) > 2 else "",
        touch=[*dict.fromkeys(own), q.get("thing", ""), *(w for r in mine for w in cell(R, r)), *(r["name"] or "" for r in mine if r["kind"] == "INSERT"), *(s.name for s in homes(R, mine))],
    )  # fmt: skip


def swapped(R, say):
    """「現在寫 11.270，我重算過是 10.543」「10.543 才對，圖上還寫 11.270」：剛好兩個數字，一個圖上有、一個沒有，就是舊的和新的。"""
    U = list(dict.fromkeys(re.findall(START + r"(?<![A-Za-z+#-])\d+\.\d+(?![\d.])", clean(trad(say)))))
    if len(U) != 2:
        return None
    on = [any(re.search(rf"{START}{re.escape(u)}(?!\d|\.\d)", x) for _, x in literal.lines(R)) for u in U]
    return None if on[0] == on[1] else (U[0], U[1]) if on[0] else (U[1], U[0])


single_place = lambda q, S, I: bool(S and I and not any(S.rows[i][0]["text"] for i in I))  # 指到的是圖形，不是字


part_of_page = lambda q: (
    q.get("how") == "審圖頁" and bool(q.get("was"))
)  # 審圖頁點一下，原本的整句和要變成的整句都帶過來了


def letters(R, q, S, F):
    """照字面對到的：剛好一個就換；好幾個一樣的、一行裡有好幾個數字的、他可能不是在講字的，列出來問。回傳 (那一張, [第幾列])。"""
    one = {}
    for o in F:
        one.setdefault((o["r"]["id"], o["old"], o["new"]), o)
    L, at = [], S
    for o in one.values():
        s = S if S and any(r["id"] == o["r"]["id"] for r, _ in S.rows) else next(iter(homes(R, [o["r"]])), None)
        if s:
            L.append((o, s, next(i for i, (r, _) in enumerate(s.rows) if r["id"] == o["r"]["id"])))
    if not L:
        return S, []
    o, at, i = L[0]
    q["kind"], q["was"], q["to"], q["thing"] = "改", o["old"], o["new"], ""
    if q.get("all") and len({(p["old"], p["new"]) for p, *_ in L}) == 1 and all(p["clear"] for p, *_ in L):
        return whole_(R, q, L)
    if len(L) == 1 and o["sure"]:
        tag = R.tag(o["r"])
        if all(re.fullmatch(rf"[φΦ⌀]?{NUM}", x) for x in (o["old"], o["new"])):
            before = (literal.split(core(q)) or [""])[0]
            neu, sure = fitted(
                o["new"], q.get("unit", ""), o["old"], o["r"]["text"], has(before, o["old"].strip("φΦ⌀"))
            )
            if not sure:
                scale(q, option(R, at.name, [i], o["old"]), o["old"], neu, o["new"])
                return at, []
            o["new"] = neu
        o["new"] = q["to"] = literal.typed(core(q), o["new"])
        q["do"], q["ents"] = [[tag, *literal.raw_of(o["r"]["text"], o["old"], o["new"])]], [tag]
        n = shared(R, o["r"]) if "." in tag else 1
        if n > 1:
            q["ask"] = f"這個字在圖塊裡面，圖上有 {n} 個一樣的圖塊，改了全部都會變。全部都改，還是只改這一個？"
        X = [(r, x) for r, x in literal.lines(R) if r["id"] != o["r"]["id"]]
        kin = [R.tag(r) for r, x in X if x.casefold() == o["x"].casefold()][:20]
        rest = [
            R.tag(r) for r, x in X if (literal.worth(o["old"]) or len(o["old"]) > 3) and literal.within(o["old"], x)
        ]
        q["also"] = {k: v for k, v in ((KIN, kin), (JUST, [t for t in rest if t not in kin][:20])) if v}
        return at, [i]
    q["opts"] = [
        option(R, s.name, [j], "" if len({p["x"] for p, *_ in L}) == len(L) else p["old"])
        | ({"was": p["old"], "to": p["new"]} if len({p["old"] for p, *_ in L}) > 1 or len(L) == 1 else {})
        for p, s, j in L[:8]
    ]
    q["ask"] = (
        f"圖上有 {len(L)} 處寫「{o['old']}」，是哪一個？還是全部都改？"
        if len(L) > 1 and len({p["old"] for p, *_ in L}) == 1
        else f"有 {len(L)} 個地方都像，要改的是哪一個？"
        if len(L) > 1
        else f"這一行有好幾個數字，是把「{o['old']}」改成「{o['new']}」嗎？"
        if not o["clear"]
        else f"是把圖上的字「{o['old']}」改成「{o['new']}」嗎？還是要動圖？"
    )
    if len({(p["old"], p["new"]) for p, *_ in L}) > 1 or len(L) == 1:
        q["was"] = q["to"] = ""
    return at, []


def whole_(R, q, L):
    """他說圖上有寫的都改：一行一行的、一段話裡面提到的，全部換。「主臥浴室」裡的「浴室」是另一個名字，不算，列出來給他看。"""
    o, at, i = L[0]
    on = {r["id"] for sh in told_sheets(R, q.get("say", "")) for r, _ in sheet(R, sh).rows}
    X = [(r, x) for r, x in literal.lines(R) if literal.within(o["old"], x) and (not on or r["id"] in on)]
    names_ = {x.casefold() for _, x in literal.lines(R) if len(x) <= 14 and x.casefold() != o["old"].casefold()}
    names_ = {n for n in names_ if literal.within(o["old"], n)}
    new, hit, odd = literal.typed(core(q), o["new"]), [], []
    for r, x in X:
        y = x.casefold()
        for n in names_:
            y = y.replace(n, "▯") if n != y else y
        (hit if literal.within(o["old"], y) and (x.casefold() not in names_) else odd).append(r)
    q["to"] = new
    q["do"] = [[R.tag(r), *literal.raw_of(r["text"], o["old"], new)] for r in hit[:60]]
    q["ents"] = list(dict.fromkeys(d[0] for d in q["do"]))
    q["also"] = {JUST: [R.tag(r) for r in odd[:20]]} if odd else {}
    ids = {r["id"] for r in hit}
    return at, [j for j, (r, _) in enumerate(at.rows) if r["id"] in ids] or [i]


def by_old(R, say, was, most=None):
    """名字對不上，但是他說了舊的數字：圖上寫這個數字的地方。話裡有代號的，要離那個代號比離別的代號近；
    most 是最遠幾 mm，給了就一定要有代號。回傳 [(那一張, [第幾列])]。"""
    t, out = clean(trad(re.split(LIKEWISE, say)[0])), []
    say_ = set(re.findall(CODE, t)) & labels(R)[0]
    mid = lambda b: np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])
    if most and not say_:
        return []
    for sh in told_sheets(R, say) or R.sheets:
        S = sheet(R, sh)
        W = [(i, clean(trad(r["text"]))) for i, (r, _) in enumerate(S.rows) if r["text"] and r["kind"] in TEXTS]
        C = [(c, mid(S.box[i])) for i, x in W if len(x) < 12 for c in re.findall(CODE, x)]
        for i, x in W:
            if len(x) > 60 or not has(x, was):
                continue
            for k in say_:  # 跟它同一類的代號（ZK01、ZK02…）裡面，最近的要是他說的那一個
                L = sorted(
                    (float(np.hypot(*(p - mid(S.box[i])))), c) for c, p in C if shape(c) == shape(k) and c[:1] == k[:1]
                )
                if L and L[0][1] != k or most and (not L or L[0][0] > most):
                    break
            else:
                out.append((S, [i]))
    return out


def close_to(R, say, L):
    """同一個數字寫在好幾處，他有說旁邊是什麼：「休憩平台的 12.60」「KITCHEN 那邊的 12.0」，就是離那幾個字最近的那一個。
    第二近的沒有遠很多，或都離得很遠，就不挑，照樣問。"""
    t, D = clean(trad(re.split(LIKEWISE, say)[0])), []
    for S, I in L:
        near = []
        for j, (r, _) in enumerate(S.rows):
            w = " ".join(clean(trad(r["text"] or "")).split())
            if j != I[0] and 2 <= len(w) <= 24 and w in t and re.search(r"[A-Za-z\u4e00-\u9fff]{2}", w):
                a, b = S.box[I[0]], S.box[j]
                near.append(float(np.hypot(*np.maximum(0, np.maximum(a[:2] - b[2:], b[:2] - a[2:])))))
        if near:
            D.append((min(near), S, I))
    D.sort(key=lambda d: d[0])
    return [D[0][1:]] if D and D[0][0] < 40 and (len(D) == 1 or D[0][0] * 1.6 + 1 < D[1][0]) else L


def told_sheets(R, say):
    """這句話有說是哪一張圖嗎：圖號，或整個圖名。"""
    t = clean(trad(say))
    out = [
        sh
        for sh in R.sheets
        if (c := clean(short(sh["name"]))) and re.search(rf"(?<![A-Za-z0-9]){re.escape(c)}(?![0-9])", t, re.I)
    ]
    tail = lambda sh: re.sub(r"^[A-Za-z]{0,3}-?\d*\s*", "", clean(sh["name"]))
    return out or [sh for sh in R.sheets if len(tail(sh)) >= 3 and tail(sh) in t]


def seat(R, S, t):
    """有名字的數字寫在哪一張：他說的那一張先，不然是第一張看得到的。回傳 (那一張, [第幾列…])。"""
    H = [h for h, _ in t["src"]]
    ids = {r["id"] for h in H for r in R.tagged(h)}
    L = homes(R, [{"id": i} for i in ids])
    S = S if S and any(r["id"] in ids for r, _ in S.rows) else L[0] if L else None
    return S, [i for i, (r, _) in enumerate(S.rows) if r["id"] in ids] if S else []


def change(R, q, h, S, I, t, T):
    """要換數字或換字：找出舊的是哪一個、新的照圖上的寫法怎麼寫、同一樣東西還寫在哪。"""
    row = lambda i: S.rows[i][0]
    if T is None:  # 圈起來的裡面，哪些是有名字的數字
        own = {
            (n["name"], n["node"], n["v"]): (n, s)
            for i in t
            for n in named(R)
            for s in n["src"]
            if s[0] == row(i)["handle"] and s[1] in clean(row(i)["text"])
        }
        if q["was"]:
            own = {k: v for k, v in own.items() if v[1][1] == q["was"] or q["was"].strip("φΦ⌀") == v[1][1]}
        fits = []
        for n, s in own.values():
            old, neu = write(n, s, h)
            if neu is not None and val(old) and 0.3 < abs(val(neu) / val(old)) < 3.3 and neu != old:
                fits.append((abs(math.log(abs(val(neu) / val(old)))), n))
        fits.sort(key=lambda f: f[0])
        said = [n for _, n in fits if n["name"] in clean(trad(q.get("say", "")))]
        if said or len(fits) == 1 or fits and fits[0][0] * 3 < fits[1][0]:
            T = (said or [fits[0][1]])[0]
        if h.get("step") and not own:  # 沒有代號的（北入池口的溝底）：照那段字自己寫的名字找
            L = [(row(i), n) for i in t for n in spoken(row(i)["text"]) if n["raw"] == (q["was"] or n["raw"])]
            L = [x for x in L if x[1]["label"] and x[1]["label"] in clean(trad(q.get("say", "")))] or L
            if len({n["raw"] for _, n in L}) == 1:
                r, n = L[0]
                T = {
                    "name": n["label"] or n["sort"],
                    "node": n["who"],
                    "v": val(n["raw"]) * UNIT.get(n["unit"], 1),
                    "src": [(R.tag(r).lstrip("#"), n["raw"]), *twins(R, r, n["raw"])],
                }
    if T:
        q["thing"] = f"{T['node']} {T['name']}".strip()
        for s in [*T["src"], *about.more(R, T)]:
            old, neu = write(T, s, h)
            if neu is not None and neu != old:
                q["do"].append(["#" + s[0], old, neu])
        if q["do"]:
            here = {r["handle"] for r, _ in S.rows}
            q["do"].sort(key=lambda d: d[0][1:] not in here)
            q["was"], q["to"] = q["do"][0][1:]
            q["kind"] = "改"
            q["ents"] = list(dict.fromkeys(d[0] for d in q["do"]))
            ids = {r["id"] for e in q["ents"] for r in R.tagged(e[1:])}
            first = [i for i in I if row(i)["id"] in ids]
            I = [*first, *(i for i, (r, _) in enumerate(S.rows) if r["id"] in ids and i not in first)] or I
    flat = lambda x: " ".join(clean(trad(x)).split())
    whole = [i for i in t if q["was"] and flat(q["was"]) == flat(row(i)["text"])]
    if (
        not q["do"] and q["to"] and whole and not re.fullmatch(rf"[φΦ⌀]?{NUM}", clean(q["was"]))
    ):  # 整句給的：審圖頁點一下就會帶出整句
        q["kind"], I = "改", whole[:1]
        tidy = lambda t: " ".join(clean(t).split())  # 換行和空格不算改
        q["do"] = [[R.tag(row(I[0])), a, b] for a, b in pieces(tidy(row(I[0])["text"]), tidy(q["to"]))]
        for a, b in [d[1:] for d in q["do"]]:  # 只改了一個數字的，別的地方同一個數字一起
            if len(q["do"]) == 1 and re.fullmatch(NUM, a) and re.fullmatch(NUM, b) and len(a) > 2:
                q["do"] += [
                    ["#" + h, x, same_kind(b, x)] for h, x in twins(R, row(I[0]), a) if "#" + h != q["do"][0][0]
                ]
        q["ents"] = list(dict.fromkeys(d[0] for d in q["do"]))
    if not q["do"] and q["to"]:
        N = number(q["to"], [row(i)["text"] for i in t], q["was"], h.get("unit", ""))
        N = [n for n in N if n[0] < N[0][0] + 0.02 + 0.5 * N[0][0]] if N else []
        if len({n[1] for n in N}) > 1 and not q["was"]:
            q["ask"] = q["ask"] or f"這裡有 {len({n[1] for n in N})} 個數字，要改的是哪一個？"
            q["opts"] = q["opts"] or [option(R, S.name, [t[n[2]]], n[1]) for n in N[:6]]
        elif N and not N[0][4]:
            if not q["ask"]:
                scale(q, option(R, S.name, [t[N[0][2]]], N[0][1]), N[0][1], N[0][3], q["to"])
        elif N:
            q["was"], q["kind"] = N[0][1], "改"
            q["to"] = same_kind(N[0][3], q["was"])
            I = [t[n[2]] for n in N]
            q["do"] = [[R.tag(row(i)), q["was"], q["to"]] for i in dict.fromkeys(I)]
            if len(q["do"]) == 1 and (raw := re.fullmatch(rf"[φΦ⌀]?({NUM})", q["was"])) and len(raw[1]) > 2:
                put = q["to"][len(q["to"]) - len(q["to"].lstrip("φΦ⌀")) :]
                q["do"] += [
                    ["#" + h, x, same_kind(put, x)] for h, x in twins(R, row(I[0]), raw[1]) if "#" + h != q["do"][0][0]
                ]
                if len(q["do"]) > 1:
                    q["do"][0][1:] = [raw[1], put]
            q["ents"] = [d[0] for d in q["do"]]
        elif q["was"]:
            q["ask"] = q["ask"] or f"這裡沒有「{q['was']}」，是不是別的地方？"
    if h.get("step") and not q["do"]:
        q["ask"] = q["ask"] or "看不出來原本是多少，沒辦法算"
    text_ = lambda t: next((r["text"] for r in R.tagged(t.lstrip("#")) if r["text"]), "")
    q["do"] = [[t, *(literal.raw_of(x, a, b) if (x := text_(t)) else (a, b))] for t, a, b in q["do"]]  # 圖上寫 Ø 就用 Ø
    for d in q["do"]:
        r = next(iter(R.tagged(d[0][1:])), None) if "." in d[0] else None
        n = shared(R, r) if r else 1
        if n > 1 and not q["ask"]:  # 圖塊裡面的字：改一個，用到這個圖塊的地方全部會變
            q["ask"] = f"這個字在圖塊裡面，圖上有 {n} 個一樣的圖塊，改了全部都會變。全部都改，還是只改這一個？"
    if q["do"]:
        q["also"] = elsewhere(R, q)
    return I


KIN, SIZE, JUST = "同一樣東西", "標註", "剛好一樣"


def elsewhere(R, q):
    """舊的數字還寫在哪。同一段話裡也在講同一樣東西的排前面，那些多半要一起改；其他只是剛好一樣的數字。"""
    mine = [r for e in q["ents"] for r in R.tagged(e[1:])]
    me = {r["id"] for r in mine} | {
        r["parent"] for r in mine if r["kind"] == "ATTRIB"
    }  # 圖塊的屬性字，圖塊本身也算自己
    first = next((r for r in mine if r["text"]), None)
    m = re.search(DIGITS, q["was"])
    if not (m and first):
        return {}
    num, own = m[0], f"{q.get('thing', '')} {clean(trad(first['text']))}"
    if re.fullmatch(r"[\s\d.φΦ⌀±+-]*", own) and (c := cell(R, first)):  # 表格裡只有數字的那一格：名字在列名
        own += " " + " ".join(c)
    B = {w for w in re.findall(NAME, own) if not re.fullmatch(BARE, w)}
    kin = []
    for r in R.rows(
        "text is not null and vis = 1 and length(text) > length(?) and kind in ('TEXT', 'MTEXT', 'MULTILEADER', 'LEADER', 'ATTRIB') limit 30000",
        num,
    ):
        t = clean(trad(r["text"]))
        if r["id"] in me or not has(t, num):
            continue
        if any(common(w, t) >= min(2, len(w)) for w in B):
            kin.append(R.tag(r))
    same = {R.tag(r): r["kind"] for w, L in R.again(first, me) for r in L if num in w}
    if "." not in num and len(re.sub(r"\D", "", num)) > 2:  # 8000、1200 這種整數
        same |= {
            R.tag(r): r["kind"]
            for r in R.equal(val(num))
            if r["id"] not in me and r["parent"] not in me and r["kind"] != "INSERT"
        }
    kin = list(dict.fromkeys(kin))[:20]
    size = [t for t, k in same.items() if k == "DIMENSION"][:20]
    rest = [t for t in same if t not in kin and t not in size][:20]
    return {k: L for k, L in ((KIN, kin), (SIZE, size), (JUST, rest)) if L}


def words(R, q, h, S, say):
    """照他說的字去找。每一處都一樣像、又是同一個代號的同一個數字，就是同一件事。回傳 (那一張, [第幾列…])。"""
    P = places(R, say, h)
    good = [p for p in P if p[0] >= 0.92 * P[0][0]] if P else []
    if not good or good[0][0] < 3:
        q["opts"] = [option(R, *p[1:]) for p in P[:5] if p[0] >= 1.5]
        q["ask"] = (
            "不確定是哪裡，是這幾個的哪一個？"
            if len(q["opts"]) > 1
            else "不確定，是指這個嗎？"
            if q["opts"]
            else "看不出來指的是哪裡。圖號、代號，或旁邊寫什麼字？"
        )
        return S or (sheet(R, q["opts"][0]["sheet"]) if q["opts"] else None), []
    _, n, I = good[0]
    code = re.findall(CODE, clean(trad(say)))
    top = lambda p: clean(trad(sheet(R, p[1]).rows[p[2][0]][0]["text"] or ""))
    if (
        len(good) > 1
        and len(set(code)) == 1
        and all(re.match(rf"\W*{re.escape(code[0])}(?![0-9A-Za-z])", top(p)) for p in good)
    ):
        q["else"] = [
            R.tag(sheet(R, p[1]).rows[p[2][0]][0]) for p in good[1:8]
        ]  # 平面和縱斷面都有的同一個代號，是同一個東西
    elif len(good) > 1 and h.get("all") and q["kind"] == "刪" and len({top(p) for p in good}) == 1:
        on = {r["id"] for sh in told_sheets(R, say) for r, _ in sheet(R, sh).rows}
        q["many"] = [
            R.tag(r) for r, x in literal.lines(R) if x == " ".join(top(good[0]).split()) and (not on or r["id"] in on)
        ][:60]
        I = [i for i, (r, _) in enumerate(sheet(R, n).rows) if R.tag(r) in q["many"]] or I[:1]
    elif len(good) > 1:
        q["opts"] = [option(R, *p[1:]) for p in good[:6]]
        q["ask"] = f"有 {len(good)} 個地方都像，是哪一個？" + ("還是全部都改？" if q["was"] and q["to"] else "")
    return sheet(R, n), I


def current(R, say):
    """「深一點」：圖上現在是多少，讓他好回答。"""
    t = clean(trad(say))
    L = [
        n
        for n in named(R)
        if not n["node"]
        and any(n["name"][:k] in t for k in range(2, len(n["name"]) + 1))
        or n["node"]
        and re.search(rf"(?<![A-Za-z0-9]){re.escape(n['node'])}(?![0-9A-Za-z])", t)
    ]
    if not L and "池" in t:
        L = [n for n in named(R) if n["name"].startswith("池") or n["name"] in ("滿水位", "寫的體積")]
    return (
        ("圖上現在：" + "、".join(dict.fromkeys(f"{n['node']}{n['name']} {n['src'][0][1]}" for n in L[:6])))
        if L
        else ""
    )


def option(R, name, I, what="", tag=None):
    S = sheet(R, name)
    r = S.rows[I[0]][0]
    b = [round(float(v), 1) for v in S.box[I[0]]]
    return {
        "sheet": name,
        "ents": [R.tag(S.rows[i][0]) for i in I[:4]],
        "box": b,
        "what": what,
        "say": f"{short(name)}「"
        + (f"{tag['node']} {tag['name']} " if tag else "")
        + f"{(what or ' '.join((r['text'] or '').split()))[:30]}」"
        + (f"，{w}" if (w := beside(S, I[0])) else ""),
    }


def beside(S, i):
    """旁邊最近、認得出來的字，讓人知道是哪一個：「B2 旁邊」。"""
    c = (S.box[i][:2] + S.box[i][2:]) / 2
    best = None
    for j, (r, _) in enumerate(S.rows):
        t = " ".join((r["text"] or "").split())
        if j == i or r["kind"] not in WORD or not 1 < len(t) <= 12 or re.fullmatch(r"[\s\d.:/+-]+", t):
            continue
        d = float(np.hypot(*(np.maximum(0, np.maximum(S.box[j][:2] - c, c - S.box[j][2:])))))
        if d < 40 and (best is None or d < best[0]):
            best = (d, t)
    return f"「{best[1]}」旁邊" if best else ""


def likes(R, say, here):
    """「照 D-05 的詳圖」「同 A2」：照的是哪一個。"""
    part = re.split(LIKEWISE, clean(trad(say)), maxsplit=1)
    m = (
        re.match(r"\s*(.+?)(?:一樣|辦理|畫|做|修正|改|$)", part[1])
        if len(part) == 2
        else re.search(r"(?:same as|as|like)\s*(.+)", say, re.I)
    )
    P = [p for p in places(R, m[1]) if p[0] >= 3][:1] if m else []
    return option(R, *P[0][1:]) if P else None


# ---- 圈和字怎麼配 ----
def paragraphs(W):
    """上下排的幾行字是同一句話：左邊對齊、行距很小。兩行各講各的（都有「改成多少」）就分開。"""
    out = []
    for w in W:
        b = w["box"]
        up = next(
            (
                u
                for u in reversed(out)
                if not w.get("tip")
                and abs(u["box"][0] - b[0]) < 0.6 * (b[3] - b[1])
                and -0.3 * (b[3] - b[1]) < u["box"][1] - b[3] < 0.9 * (b[3] - b[1])
                and not (hear(u["say"])["kind"] and hear(w["say"])["kind"])
            ),
            None,
        )
        if up:
            up["say"] += " " + w["say"]
            up["box"] = [min(up["box"][0], b[0]), b[1], max(up["box"][2], b[2]), up["box"][3]]
            up.setdefault("more", []).append(w["id"]) if w.get("id") else None
        else:
            out.append({**w, "box": list(b)})
    return out


def gather(shapes, words):
    """圈、線、箭頭和旁邊寫的字配成一件一件。坐標都是圖紙 mm。
    shapes：{"area" 或 "line"、"strike"、"tip"（箭頭指著哪）、"say"}；words：{"box", "say", "tip"}。"""
    S = [{**s, "words": []} for s in shapes]
    W = sorted(words, key=lambda w: (-w["box"][3], w["box"][0]))
    out = []
    box = lambda s: (*np.min(s.get("area") or s["line"], 0), *np.max(s.get("area") or s["line"], 0))
    gap = lambda a, b: math.hypot(max(0, a[0] - b[2], b[0] - a[2]), max(0, a[1] - b[3], b[1] - a[3]))
    arrows = [s for s in S if s.get("tip") and not s.get("say")]
    for s in arrows:  # 字拉一條箭頭指過去
        tail = np.array(s["line"][0] if np.allclose(s["line"][-1], s["tip"]) else s["line"][-1], float)
        w = min((w for w in W if not w.get("tip")), key=lambda w: gap((*tail, *tail), w["box"]), default=None)
        if w and gap((*tail, *tail), w["box"]) < 15:
            w["tip"], s["used"] = s["tip"], True
    S = [s for s in S if not s.get("used")]
    W, pair = paragraphs(W), {}
    free = [s for s in S if not s.get("say")]
    loose = [w for w in W if not w.get("tip")]
    if len(free) > 1 and len(loose) > 1:  # 幾個圈挨在一起，字也挨在一起：先一個圈配一句，不要兩句都給同一個圈
        from scipy.optimize import linear_sum_assignment

        C = np.array([[gap(w["box"], box(s)) for s in free] for w in loose])
        C = np.where((C < 35) & (C <= C.min(1, keepdims=True) + 6), C, 1e5)
        pair = {id(loose[i]): free[j] for i, j in zip(*linear_sum_assignment(C)) if C[i, j] < 1e5}
    for w in W:
        if id(w) in pair:
            pair[id(w)]["words"].append(w)
            continue
        free = [s for s in S if not s.get("say")]
        if t := w.get("tip"):
            near = [s for s in free if gap((*t, *t), box(s)) < 6]
        else:
            near = [s for s in free if gap(w["box"], box(s)) < max(35, 3 * (w["box"][3] - w["box"][1]))]
            if not near and len(free) == 1 and len(loose) == 1:
                near = free
        if near:
            at = (*w["tip"], *w["tip"]) if w.get("tip") else w["box"]
            min(near, key=lambda s: (gap(at, box(s)), len(s["words"])))["words"].append(w)
        else:
            b = w["box"]
            out.append(
                {
                    **{k: v for k, v in w.items() if k not in ("box", "tip")},
                    "wrote": [list(b)],
                    "point": list(w.get("tip") or ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)),
                }
            )
    for s in S:
        L = s.pop("words")
        if L:
            s["wrote"] = [list(w["box"]) for w in L]
        s["say"] = " ".join(x for x in (s.get("say"), *(w["say"] for w in L)) if x)
        for k in ("by", "time"):
            s[k] = s.get(k) or next((w[k] for w in L if w.get(k)), "")
        if s.get("tip"):
            s["point"] = list(s["tip"])
        out.append({k: v for k, v in s.items() if k != "tip"})
    return out


# ---- PDF 上的註解 ----
def from_pdf(f, R):
    import pypdf

    pdf = pypdf.PdfReader(str(f))
    if pdf.is_encrypted and not pdf.decrypt(""):
        raise Lost(f"{f.name} 有密碼，打不開")
    out, note, bare = [], [], []
    names = pick_pages(pdf, f, R)
    for n, page in enumerate(pdf.pages):
        A = [a.get_object() for a in page.get("/Annots") or []]
        A = [a for a in A if a.get("/Subtype") not in ("/Popup", "/Link", "/Widget") and not a.get("/StateModel")]
        if not A:
            bare.append(n)
            continue
        name, to, why = names(n)
        if why:
            note.append(f"第 {n + 1} 頁{why}")
        if name is None:
            continue
        words, shapes, by_id, late = [], [], {}, []
        for a in A:
            say = clean(str(a.get("/Contents") or "") or re.sub(r"<[^>]+>", " ", str(a.get("/RC") or "")))
            who = {"by": str(a.get("/T") or ""), "time": stamp(a.get("/M"))}
            who["how"], who["file"], who["at"] = "PDF 註解", f.name, f"第 {n + 1} 頁"
            ref = a.get("/IRT")
            if ref is not None:  # 回在別人註解下面的，或跟別的註解同一組的
                late.append((ref.get_object(), say))
                continue
            t, r = str(a.get("/Subtype")), [float(v) for v in a["/Rect"]]
            P = lambda L: [to(float(L[i]), float(L[i + 1])) for i in range(0, len(L) - 1, 2)]
            R4 = P([r[0], r[1], r[2], r[1], r[2], r[3], r[0], r[3]])
            s = None
            if t == "/FreeText":
                b = np.array(R4)
                cl = P([float(v) for v in a["/CL"]]) if a.get("/CL") else None
                w = {"box": [*b.min(0), *b.max(0)], "say": say, **who} | ({"tip": cl[0]} if cl else {})
                if cl and a.get("/RD"):
                    d = [float(v) for v in a["/RD"]]
                    b = np.array(P([r[0] + d[0], r[1] + d[1], r[2] - d[2], r[3] - d[3]]))
                    w["box"] = [*b.min(0), *b.max(0)]
                if say:
                    words.append(w)
                by_id[id(a)] = w
                continue
            if t in ("/Text", "/Caret", "/FileAttachment", "/Sound"):
                c = np.mean(R4, 0)
                s = {"point": [float(c[0]), float(c[1])], "say": say}
                if t == "/Caret":
                    s["kind"] = "加"
            elif t in ("/Square", "/Circle", "/Stamp", "/Redact"):
                s = {"area": R4, "say": say}
                if t == "/Redact":
                    s["kind"] = "刪"
            elif t in ("/Polygon", "/PolyLine") and a.get("/Vertices"):
                V = P([float(v) for v in a["/Vertices"]])
                s = {"area" if t == "/Polygon" or loop(V) else "line": V, "say": say}
            elif t == "/Ink":
                for V in (P([float(v) for v in L]) for L in a.get("/InkList") or []):
                    if len(V) > 1:
                        shapes.append({**stroke(V), "say": say, **who})
                        by_id[id(a)] = shapes[-1]
                        say = ""
                continue
            elif t == "/Line" and a.get("/L"):
                V = P([float(v) for v in a["/L"]])
                e = [str(v) for v in a.get("/LE") or []]
                s = {"line": V, "say": say}
                if any("Arrow" in v for v in e):
                    s["tip"] = V[0] if "Arrow" in e[0] else V[-1]
                else:
                    s["strike"] = True
            elif t in ("/Highlight", "/Underline", "/StrikeOut", "/Squiggly") and a.get("/QuadPoints"):
                V = P([float(v) for v in a["/QuadPoints"]])
                b = np.array(V)
                (x0, y0), (x1, y1) = b.min(0), b.max(0)
                s = {"area": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "say": say}
                if t == "/StrikeOut":
                    s["strike"] = True
            if s:
                s |= who
                (shapes if "area" in s or "line" in s else out).append(s)
                by_id[id(a)] = s
                if "point" in s and "line" not in s:
                    s["sheet"] = name
        for of, say in late:
            if say and (s := by_id.get(id(of))):
                s["say"] = clean(f"{s.get('say', '')} {say}")
        out += [{**q, "sheet": name} for q in gather(shapes, words)]
    if not out:
        import pdftable

        if not mine_(pdf) and (T := pdftable.tables(pdf, f)):  # 別人的意見表存成 PDF，不是我們的圖
            return from_table(f, R, T), note
        L = from_image(f, R, bare) if bare else []
        if not L:
            raise Lost(f"{f.name} 裡沒有註解，也看不出有人畫過。平板畫的要存成「含註記」的 PDF，或直接截圖給我")
        return L, note
    return [q for q in out if q.get("say") or "area" in q or "line" in q], note


def stamp(t):
    m = re.match(r"D:(\d{4})(\d\d)(\d\d)(\d\d)?(\d\d)?", str(t or ""))
    return f"{m[1]}-{m[2]}-{m[3]}" + (f" {m[4]}:{m[5]}" if m[5] else "") if m else ""


def loop(V):
    """手畫的一圈：頭尾接近，又不是一條來回的線。"""
    V = np.asarray(V, float)
    d = np.ptp(V, 0)
    n = np.hypot(*np.diff(V, axis=0).T).sum()
    return len(V) > 3 and np.hypot(*(V[0] - V[-1])) < 0.3 * max(d) + 2 and min(d) > 0.18 * max(d) and n > 1.8 * max(d)


def stroke(V):
    V = [[float(x), float(y)] for x, y in V]
    if loop(V):
        return {"area": V}
    a = np.asarray(V)
    d, n = np.hypot(*(a[-1] - a[0])), np.hypot(*np.diff(a, axis=0).T).sum()
    return {"line": V, "strike": bool(d > 0.8 * n)}


def mine_(pdf):
    """我們自己印出去的 PDF，裡面記著每一頁是哪一張。"""
    try:
        d = json.loads((pdf.metadata or {}).get("/Keywords") or "{}")
    except ValueError:
        return []
    return d.get("sheets", []) if isinstance(d, dict) else []


def pick_pages(pdf, f, R):
    """PDF 的每一頁是哪一張圖、頁面的坐標怎麼換成圖紙 mm。先看頁裡的字和我們自己寫進去的圖名，再比圖，最後才照順序。"""
    S = R.sheets
    mine = mine_(pdf)
    H = {}

    def one(n):
        import photo

        page = pdf.pages[n]
        b, turn = page.cropbox, int(page.get("/Rotate") or 0) % 360
        x0, y0, w, h = float(b.left), float(b.bottom), float(b.width), float(b.height)
        W, Hh = (h, w) if turn in (90, 270) else (w, h)

        def flat(x, y):  # 頁面轉過的，換成看到的方向；左下角是原點
            x, y = x - x0, y - y0
            return {0: (x, y), 90: (y, w - x), 180: (w - x, h - y), 270: (h - y, x)}[turn]

        def fit(sh):
            u = sheet(R, sh).size
            k = min(u[0] / W, u[1] / Hh)  # 縮印的照比例放大；邊界留白平均分
            dx, dy = (u[0] - W * k) / 2, (u[1] - Hh * k) / 2
            return lambda x, y: (lambda p: [p[0] * k + dx, p[1] * k + dy])(flat(x, y))

        alike = [q for q in S if abs(math.log((sheet(R, q).size[0] / sheet(R, q).size[1]) / (W / Hh))) < 0.04]
        if n < len(mine) and (q := next((q for q in S if q["name"] == mine[n]), None)):
            return q["name"], fit(q), ""
        try:
            t = clean(page.extract_text() or "")
        except Exception:
            t = ""
        L = [q for q in alike if re.search(rf"(?<![A-Za-z0-9]){re.escape(clean(short(q['name'])))}(?![0-9A-Za-z])", t)]
        if len(L) == 1:
            return L[0]["name"], fit(L[0]), ""
        if im := photo.page(f, n):
            if q := photo.which(im, R, alike or S):
                name, M, score = q
                to = lambda x, y: (
                    lambda p: photo.at(M, [[p[0] / W * im.size[0], (1 - p[1] / Hh) * im.size[1]]])[0].tolist()
                )(flat(x, y))
                return name, to, ""
        if len(pdf.pages) == len(S):
            return S[n]["name"], fit(S[n]), "照順序當作 " + short(S[n]["name"]) + "，沒有比對過"
        if len(alike) == 1:
            return alike[0]["name"], fit(alike[0]), ""
        return None, None, "看不出是哪一張圖，這一頁的註解沒有收"

    return lambda n: H.get(n) or H.setdefault(n, one(n))


# ---- CAD 裡畫的 ----
MARK = re.compile(r"rev|mark|red|cloud|note|check|comment|註|圈|審|校|意見|修改|修正|待改", re.I)


def from_cad(f, R, path):
    """跟我們的圖比，多出來的雲形圈、圓圈、箭頭和字是註記；其他改過的是他自己動手改的。"""
    import dxf_diff
    from read import Reader
    from records import Dxf

    p = f
    if f.suffix.lower() == ".dwg":
        import xrefs

        p = Path(xrefs.as_dxf(f)) if hasattr(xrefs, "as_dxf") else f
    a, b = Dxf.open(path), Dxf.open(p)
    c = dxf_diff.compare(a, b)
    b, his_no = aligned(a, b, c)  # {對好以後的編號: 他檔裡的編號}
    if his_no:
        c = dxf_diff.compare(a, b)
    N = Reader(p, quiet=True)
    old = {r[0] for r in R.I.db.execute("select distinct layer from obj")}
    what = lambda Q: {
        tuple(r)
        for r in Q.I.db.execute(
            "select kind, layer, coalesce(text, name), round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2) from obj where parent is null and x0 is not null"
        )
    }
    ours_, his_ = what(R), what(N)
    if len(ours_ & his_) < 0.3 * min(len(ours_), len(his_)):
        raise Other()  # 不是從我們這張改出來的，是參考圖
    new = [r for h in c["added"] for r in N.rows("handle = ? and parent is null", his_no.get(h, h).split("/")[-1])]
    shapes, words, used = [], [], set()

    def paper(r):
        """畫在哪一張圖紙上：一次換一個，用看得到它的那個視埠。"""
        for sh in N.sheets:
            S = sheet(N, sh)
            for i, (q, v) in enumerate(S.rows):
                if q["id"] == r["id"]:
                    return ours(S, v, S.box[i])
        return None

    def ours(S, v, w):
        """換成我們這張圖的位置。沒有圖紙的檔，一塊一塊的圖是照線的分布分出來的：他加了圈，分法和比例就跟我們的不一樣。"""
        if S.sh["space"] != "Model":
            return S, v, w
        b, best = np.r_[S.back(w[:2])[0], S.back(w[2:])[0]], None
        for sh in R.sheets:
            if sh["space"] == "Model":
                Z = sheet(R, sh)
                z = np.r_[Z.to(b[:2]), Z.to(b[2:])]
                d = math.hypot(*np.maximum(0, np.maximum(-z[2:], z[:2] - Z.size)))
                if best is None or d < best[0]:
                    best = d, (Z, None, z)
        return best[1] if best else (S, v, w)

    seen = [z for r in new if r["kind"] not in ("TEXT", "MTEXT", "MULTILEADER") and (z := paper(r))]

    def nearby(r):
        """字寫在圖紙視埠外面、哪一張都照不到的：照他畫的圈所在的那一張換算，是在講旁邊那個圈。"""
        if r["x0"] is None or not seen:
            return None
        b, best = [r["x0"], r["y0"], r["x1"], r["y1"]], None
        for S, v, w in seen:
            if (
                (S.sh["space"] == "Model" or v is not None)
                and r["space"] == "Model"
                or S.sh["space"] == r["space"]
                and v is None
            ):
                p = S.to(np.array([b[:2], b[2:]], float), v)
                p = np.r_[p.min(0), p.max(0)]
                d = math.hypot(*np.maximum(0, np.maximum(w[:2] - p[2:], p[:2] - w[2:])))
                if best is None or d < best[0]:
                    best = d, (S, v, p)
        return best and best[1]

    for r in new:
        on = r["layer"] not in old or MARK.search(r["layer"]) or r["color"] == 1
        x = json.loads(r["extra"]) if isinstance(r.get("extra"), str) else r.get("extra") or {}
        G = N.body(r)
        k = r["kind"]
        if k in ("LWPOLYLINE", "POLYLINE", "CIRCLE", "ELLIPSE", "SPLINE") and len(G) > (
            2 if on else 5
        ):  # 用矩形框的只有四條邊
            V = np.r_[G[:, :2], G[-1:, 2:]]
            if not (r["closed"] or k == "CIRCLE" or loop(V)) or not (on or x.get("bulges") or bumpy(V)):
                continue
            if at := paper(r):
                S, v, _ = at
                shapes.append({"area": S.to(V, v).tolist(), "sheet": S.name, "id": r["id"], "on": bool(on)})
        elif k in ("LINE", "LEADER") and on and (at := paper(r)):
            S, v, _ = at
            V = S.to(np.r_[G[:, :2], G[-1:, 2:]], v).tolist()
            shapes.append(
                {"line": V, "sheet": S.name, "id": r["id"], "on": True}
                | ({"tip": V[0]} if k == "LEADER" else {"strike": True})
            )
        elif k in ("TEXT", "MTEXT", "MULTILEADER") and r["text"] and (at := paper(r) or nearby(r)):
            S, v, b = at
            w = {
                "box": b.tolist(),
                "say": clean(r["text"].replace("\n", " ")),
                "sheet": S.name,
                "id": r["id"],
                "on": bool(on),
            }
            if k == "MULTILEADER" and (T := (x.get("tips") or x.get("tip"))):
                t = T[0] if isinstance(T[0], (list, tuple)) else T
                w["tip"] = S.to([t[:2]], v)[0].tolist()
            words.append(w)
    gap = lambda a, b: math.hypot(max(0, a[0] - b[2], b[0] - a[2]), max(0, a[1] - b[3], b[1] - a[3]))
    lay = {r["layer"] for r in new for s in shapes if s["id"] == r["id"]}
    layer = {r["id"]: r["layer"] for r in new}
    area = lambda s: (*np.min(s.get("area") or s["line"], 0), *np.max(s.get("area") or s["line"], 0))
    words = [
        w
        for w in words
        if w["on"]
        or layer[w["id"]] in lay
        or any(s["sheet"] == w["sheet"] and gap(area(s), w["box"]) < 40 for s in shapes)
        or hear(w["say"])["kind"]
    ]
    out = []
    for n in dict.fromkeys(q["sheet"] for q in [*shapes, *words]):
        for q in gather([s for s in shapes if s["sheet"] == n], [w for w in words if w["sheet"] == n]):
            out.append(
                {
                    **{k: v for k, v in q.items() if k not in ("id", "on")},
                    "sheet": n,
                    "how": "CAD 註記",
                    "file": f.name,
                    "at": short(n),
                    "by": q.get("by", ""),
                    "time": "",
                }
            )
    used = {q["id"] for q in [*shapes, *words]}
    his = {
        "changed": [h for h in c["changed"]],
        "deleted": [h for h in c["deleted"]],
        "added": [N.tag(r) for r in new if r["id"] not in used],
        "diff": {h: [list(d[:3]) for d in D] for h, D in c["changed"].items()},
        "real": {
            h: {k: e.dxf.get(k) for k in FIELD.values() if e.dxf.is_supported(k)} | {"定義": defined(e)}
            for h, e in real(b, c["changed"]).items()
        },
        "say": {
            h: " → ".join(x for x in c["say"][h] if x) + ("（刪掉）" if h in c["deleted"] else "")
            for h in (*c["changed"], *c["deleted"])
        }
        | {N.tag(r): f"加了 {N.name(r, more=False)}" for r in new if r["id"] not in used},
    }
    return out, his


def again(a, b, c):
    """他刪掉、又在同一個地方重畫的：編號換了，其實是改同一個東西。回傳 {原來的編號: 他檔裡的編號}。"""

    def look(D, k):
        u, T = D.units[D.at[k]], D.tags(D.at[k])
        get = lambda n: next((v.strip() for q, v in T if q == n), "")
        return (u.kind, get(8).lower()), (get(10), get(20)), get(1)

    A, B = ([(k, look(D, k)) for k in K if k in D.at] for D, K in ((a, c["deleted"]), (b, c["added"])))
    out = {}
    for k, (kind, at, text) in A[:400]:
        L = [q for q, (x, y, t) in B if q not in out.values() and x == kind and y == at]
        L = L or [q for q, (x, _, t) in B if q not in out.values() and x == kind and text and t == text]
        if len(L) == 1:
            out[k] = L[0]
    return out


def aligned(a, b, c):
    """他刪掉重打的、原檔沒有編號所以整份移了號的：改過的那幾個換成我們的編號，才說得出改了哪一個。
    樣子沒變、只是換了編號的，compare 自己認得。回傳 (對好的, {對好以後的編號: 他檔裡的編號})。"""
    to = {k: h for h, k in again(a, b, c).items()}
    if not to:
        return b, {}
    free, taken = max(a.top(), b.top()), set(to.values())
    for i in b.objects():
        k = b.units[i].key
        if k in taken and k not in to:  # 這個號碼要讓給別人
            free += 1
            to[k] = f"{free:X}"
    own = re.compile(rb"(\n[ \t]*5[ \t]*\r?\n)[ \t]*[0-9A-Fa-f]+")
    swap = {k: own.sub(rb"\g<1>" + h.encode(), b.raw(k), count=1) for k, h in to.items() if k in b.at}
    return type(b)(b.patch(swap)), {h: k for k, h in to.items()}


def real(D, keys):
    """改過的那幾個物件本身：比對出來的名字是小寫的，要照抄得拿原本的寫法。"""
    from records import parse

    K = [k for k in keys if k in D.at]
    d = parse(D.pick(K)) if K else None
    return {k: e for k in K if (e := d.entitydb.get(k)) is not None}


def defined(e):
    """這個物件用的圖層在他那個檔裡怎麼設定：我們的圖沒有這一層，就照他的加。"""
    L = e.doc.layers
    n = e.dxf.get("layer", "0")
    return (
        {k: v for k in ("color", "linetype", "lineweight") if (v := L.get(n).dxf.get(k)) is not None} if n in L else {}
    )


class Other(Exception):
    """不是我們這張圖改出來的檔。"""


def bumpy(V):
    """雲形圈：一圈都是同方向的小弧。"""
    V = np.asarray(V, float)
    d = np.diff(V, axis=0)
    d = d[np.hypot(*d.T) > 1e-9]
    if len(d) < 24:
        return False
    a = np.unwrap(np.arctan2(d[:, 1], d[:, 0]))
    turn = np.diff(a)
    return (np.sign(turn) != np.sign(np.median(turn))).sum() >= 4 and np.abs(turn).sum() > 12


# ---- 意見表、一串文字 ----
def from_table(f, R, T=None):
    """審查意見：表格一列一件；沒有表格，就一條編號一件。T 是已經讀好的表格。"""
    import ledger

    T = T or tables(f)
    out = []
    want = r"意\s*見|說\s*明|內\s*容|事\s*項|修\s*正|建\s*議|comment|remark|description|issue"
    reply = r"回\s*覆|答\s*覆|辦\s*理|處\s*理|response|reply|status"
    for at, rows in T:
        head = next(
            (
                i
                for i, r in enumerate(rows[:15])
                if any(re.search(want, c, re.I) and len(c) < 20 for c in r) and len([c for c in r if c.strip()]) > 1
            ),
            None,
        )
        if head is None:
            continue
        H = rows[head]
        col = lambda p, no="$^": next(
            (i for i, c in enumerate(H) if re.search(p, c, re.I) and not re.search(no, c, re.I)), None
        )
        say, no, sh, by = (
            col(want, reply),
            col(r"項\s*次|編\s*號|^\s*no|序"),
            col(r"圖\s*號|圖\s*名|頁|位\s*置|sheet|drawing|location"),
            col(r"委\s*員|單\s*位|審\s*查\s*人|提\s*出|reviewer|by|author"),
        )
        for i, r in enumerate(rows[head + 1 :], head + 2):
            t = clean(r[say]) if say is not None and say < len(r) else ""
            if len(t) < 2:
                continue
            get = lambda c: clean(r[c]) if c is not None and c < len(r) else ""
            where = get(sh)
            out.append(
                {
                    "say": t,
                    "where": where,
                    "by": get(by),
                    "at": f"{at}第 {get(no) or i} 項" if get(no) else f"{at}第 {i} 列",
                }
            )
    if not out:
        t = "\n".join(p for _, p in ledger.pages(f))
        for m in re.finditer(
            r"^\s*[(（]?(\d{1,3}|[一二三四五六七八九十]{1,3})[)）.、．]\s*(\S.*?)(?=\n\s*[(（]?(?:\d{1,3}|[一二三四五六七八九十]{1,3})[)）.、．]|\Z)",
            t,
            re.S | re.M,
        ):
            if len(x := clean(" ".join(m[2].split()))) > 3:
                out.append({"say": x, "where": "", "by": "", "at": f"第 {m[1]} 條"})
    if not out:
        raise Lost(f"{f.name} 裡找不到一條一條的意見。要有「意見」「說明」這種欄位的表格，或 1. 2. 3. 編號")
    return [{"how": "意見表", "file": f.name, "time": "", **q} for q in out]


def tables(f):
    """檔案裡的表格：[(在哪, [[格子]])]。"""
    import csv, html, zipfile

    import ledger

    x = f.suffix.lower()
    if x == ".xlsx":
        T = {}
        for n, r, c in ledger.cells(f):
            T.setdefault(n, []).append([str(v) for v in c])
        return [("" if len(T) == 1 else f"第 {n} 張表", L) for n, L in T.items()]
    if x == ".docx":
        t = zipfile.ZipFile(f).read("word/document.xml").decode("utf-8")
        text = lambda s: html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</w:p>|<w:br/>", "\n", s)))
        return [
            (
                f"第 {i} 個表" if i else "",
                [
                    [text(c) for c in re.findall(r"<w:tc>.*?</w:tc>|<w:tc .*?</w:tc>", r, re.S)]
                    for r in re.findall(r"<w:tr[ >].*?</w:tr>", b, re.S)
                ],
            )
            for i, b in enumerate(re.findall(r"<w:tbl>.*?</w:tbl>", t, re.S))
        ]
    if x in (".csv", ".tsv"):
        t = wording(f)
        return [("", [r for r in csv.reader(io.StringIO(t), delimiter="\t" if x == ".tsv" else ",")])]
    if x in (".md", ".txt"):
        L = [[c.strip() for c in l.strip().strip("|").split("|")] for l in wording(f).splitlines() if l.count("|") > 2]
        return [("", [r for r in L if not all(re.fullmatch(r":?-+:?", c) for c in r)])] if L else []
    return []


# ---- 審圖頁的回覆 ----
def from_reply(text, R, name="審圖頁"):
    """審圖頁上點的、圈的。回答題目的那一半歸 ledger 管，這裡只收標在圖上的。"""
    import ledger

    p = ledger.parse(text)
    out = []
    for i, q in enumerate(p["pins"], 1):
        m = {
            "how": "審圖頁",
            "file": name,
            "at": f"標{i}",
            "by": p["by"],
            "time": "",
            "say": q["say"] if q["say"] != "有問題，沒寫說明" else "",
            "kind": q.get("kind", ""),
            "was": q.get("was", ""),
            "to": q.get("to", ""),
        }
        sh = R.sheet(q["sheet"]) if q["sheet"] else None
        if q.get("ring") and sh and sh["space"] != "Model":
            x0, y0, x1, y1 = q["ring"]
            m |= {"area": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "sheet": sh["name"]}
        elif q.get("handle"):
            m |= {"ents": ["#" + q["handle"]]} | ({"sheet": sh["name"]} if sh else {})
        elif q.get("paper") and sh and sh["space"] != "Model":
            m |= {"point": q["paper"], "sheet": sh["name"]}
        elif len(q["at"]) == 2:
            x, y = q["at"]
            sh = sh if sh and sh["space"] == "Model" else R.block(x, y) or sh
            S = sheet(R, sh) if sh else None
            v = next(
                (
                    u
                    for u, f, w in (S.views if S else [])
                    if (z := f([[x, y]])[0]) is not None and w[0] <= z[0] <= w[2] and w[1] <= z[1] <= w[3]
                ),
                None,
            )
            if S:
                m |= {"point": S.to([[x, y]], v)[0].tolist(), "sheet": S.name}
        if q.get("like"):
            m["like"] = q["like"]
        out.append(m)
    return out


# ---- 他改好一處，其他的照這樣 ----
REST = r"(其[他它餘]|剩下|別的|另外|同樣的?|一樣的|類似的).{0,8}(照|一樣|比照|同)|都(照|比照)(這|他|辦|此)|(先|已經?|只)改(好|了)?一[個處].{0,12}(照|一樣|比照|同)|(rest|others?).{0,12}(same|like|too)|same for"
FIELD = {
    "圖層": "layer",
    "字高": "char_height",
    "高": "height",
    "顏色": "color",
    "線型": "linetype",
    "字型": "style",
    "線寬": "lineweight",
    "標註樣式": "dimstyle",
}  # 能照抄的設定
PLAINLY = {"color": 256, "linetype": "ByLayer", "lineweight": -1}  # 沒寫就是照圖層


# A2 這種代號、22.75 這種數字：同一種東西裡會變的部分
shape = lambda t: re.sub(rf"{CODE}|{DIGITS}", lambda m: "9" if m[0][0].isdigit() else "A9", clean(t or ""))


def recipe(old, new):
    """一段字怎麼改的：回傳一個函式，給別的字，回傳它照這樣改以後的樣子；套不上去就是 None。"""
    cut = lambda s: [x for x in re.split(rf"({CODE}|{DIGITS})", s) if x]
    var = lambda x: re.fullmatch(rf"{CODE}|{DIGITS}", x)
    A, B = cut(old), cut(new)
    na, nb = [x for x in A if var(x)], [x for x in B if var(x)]
    if (
        na == nb or len(nb) > len(na) and all(n in nb for n in na) or len(na) == len(nb) and sorted(na) == sorted(nb)
    ):  # 數字沒動，只是寫法變了
        slot = {}
        for i, n in enumerate(na):
            slot.setdefault(n, i)
        form = re.compile("".join(f"({DIGITS if x[0].isdigit() else CODE})" if var(x) else re.escape(x) for x in A))

        def go(t):
            m = form.fullmatch(t)
            return m and "".join(m[slot[x] + 1] if x in slot else x for x in B)

        return go
    if (
        len(na) == len(nb)
        and na
        and (
            P := [
                (re.fullmatch(r"([A-Z]{1,3}-?)(\d{1,3}[a-z]?)", x), re.fullmatch(r"([A-Z]{1,3}-?)(\d{1,3}[a-z]?)", y))
                for x, y in zip(na, nb)
            ]
        )
        and all(x == y or p and q and p[2] == q[2] for x, y, (p, q) in zip(na, nb, P))
    ):
        head = {p[1]: q[1] for x, y, (p, q) in zip(na, nb, P) if x != y}  # 代號只換前面的字母，號碼照舊
        rx = re.compile(rf"(?<![A-Za-z0-9])({'|'.join(map(re.escape, head))})(?=\d{{1,3}}[a-z]?(?![\d.A-Za-z]))")
        rest = (
            recipe(rx.sub(lambda m: head[m[1]], old), new) if rx.sub(lambda m: head[m[1]], old) != new else lambda t: t
        )
        return lambda t: rest(rx.sub(lambda m: head[m[1]], t)) if rx.search(t) else None
    return lambda t: new if t == old else None  # 數字也改了的，只有原本寫一樣的才算同一種


def alike(R, his, name):
    """他改的每一個，圖上還有哪些跟它原本一樣、他沒有改到的。回傳 (一件一件的交辦, 找不到別個一樣的)。交辦的種類是「照」，do 換字、set 換設定、刪掉的列在 ents。"""
    mine = {h.split("/")[-1] for h in (*his["changed"], *his["deleted"])}
    G, alone = {}, []
    for h in (*his["changed"], *his["deleted"]):
        k = h.split("/")[-1]
        r = next(iter(R.tagged(k)), None)
        if not r:
            continue
        D = his["diff"].get(h, [])
        txt = next(((a, b) for f, a, b in D if f == "文字" and isinstance(a, str) and isinstance(b, str)), None)
        near_ = lambda a, b: a == b or None not in (a, b) and abs(a - b) <= 0.01 * max(abs(a), abs(b))
        P = [
            q
            for q in R.rows("kind = ? and layer = ? and vis = 1", r["kind"], r["layer"])
            if q["handle"] not in mine
            and (q["name"] or "") == (r["name"] or "")
            and near_(q["h"], r["h"])  # 字高本來就不一樣的（表格裡的、圖上的），不是同一種
            and (q["space"] == "Model") == (r["space"] == "Model")
        ]
        same = [
            q
            for q in P
            if shape(q["text"]) == shape(r["text"])
            and (r["text"] or q["name"] or abs((q["len"] or 0) - (r["len"] or 0)) <= 0.02 * max(r["len"] or 0, 1e-9))
        ]
        wide, more = "", []
        if not txt and h in his["changed"] and r["text"] and any(f in FIELD for f, *_ in D):  # 改的是樣子，不是字
            other = [q for q in P if q["text"] and (q["color"], q["lt"]) == (r["color"], r["lt"]) and q not in same]
            if other and not same:
                wide = f"圖層 {r['layer']}、字高 {r['h']:g} 的字"
                same += other
            else:
                more = [R.tag(q) for q in other]
        do, put, hit = [], [], []
        D = [(f, a, his["real"].get(h, {}).get(FIELD[f], b)) if f in FIELD else (f, a, b) for f, a, b in D]
        go = recipe(*txt) if txt else None
        for q in same:
            e = R.tag(q)
            if h in his["deleted"]:
                hit.append(e)
                continue
            neu = go(q["text"]) if go and q["text"] else None
            if neu and neu != q["text"]:
                do.append([e, q["text"], neu])
            P = [[e, FIELD[f], a, PLAINLY.get(FIELD[f]) if b is None else b] for f, a, b in D if f in FIELD]
            P = [x for x in P if x[3] is not None]
            put += P
            if neu and neu != q["text"] or P:
                hit.append(e)
        if not hit:
            alone.append("#" + k)
            continue
        hit.insert(0, "#" + k)  # 他改的那一個在他的檔裡，我們的圖還沒有：一起收進來
        do = [["#" + k, r["text"], txt[1]], *do] if txt and r["text"] else do
        put = [
            ["#" + k, FIELD[f], a, x]
            for f, a, b in D
            if f in FIELD and (x := PLAINLY.get(FIELD[f]) if b is None else b) is not None
        ] + put
        how = (
            "刪掉"
            if h in his["deleted"]
            else "、".join(dict.fromkeys([*(["換字"] if do else []), *(f for f, *_ in D if f in FIELD)]))
        )
        told = (
            f"「{clean(txt[0])}」→「{clean(txt[1])}」"
            if txt
            else "刪掉了"
            if h in his["deleted"]
            else "、".join(f"{f} {a} → {b}" for f, a, b in D if f in FIELD)
        )
        key = (
            how,
            r["kind"],
            r["layer"],
            shape(r["text"]),
            tuple(str(x) for f, a, b in D if f in FIELD for x in (f, b)),
        )
        if key in G:
            G[key]["like"]["ents"].append("#" + k)
            G[key]["ents"] += [x for x in hit if x not in G[key]["ents"]]
            G[key]["do"] += [x for x in do if x not in G[key]["do"]]
            G[key]["set"] += [x for x in put if x not in G[key]["set"]]
            G[key]["wide"] = G[key]["wide"] or wide
            G[key]["more"] = [x for x in G[key]["more"] if x not in hit]
            continue
        G[key] = {
            "how": "他改好一處", "file": name, "at": "", "by": "", "time": "", "kind": "刪" if h in his["deleted"] else "照",
            "say": f"其他的照這樣（他改的是 #{k}：{told[:90]}）",
            "ents": hit, "do": do, "set": put, "layer": {n: his["real"][h]["定義"]} if (n := next((x[3] for x in put if x[1] == "layer"), "")) else {}, "like": {"say": f"他改的 #{k}", "ents": ["#" + k]},
            "wide": wide, "more": more, "ready": True,
        }  # fmt: skip
    return list(G.values()), alone


def from_acad(f, R, had, note):
    """他在 AutoCAD 裡選起來、打了一句話的（tools/acad.py 的 AIS）。檔案一直往後面加，收過的那幾筆不再收。"""
    import acad

    out = []
    for r in acad.picked(R.path, f):
        at = r["time"][11:]
        if r["item"]:
            note.append(
                f"{at} 他對清單第 {r['item']} 項說「{r['say']}」，不算交辦：python cad.py acad {R.path} --picked 看是哪一項"
            )
            continue
        if not r["say"]:
            note.append(f"{at} 他選了 {len(r['handles'])} 個，沒有說要做什麼，問他")
            continue
        rows, miss = acad.found(R, r["handles"])
        if miss:
            note.append(
                f"**{at}「{r['say'][:20]}」他選的 {'、'.join('#' + h for h in miss[:6])} 這個檔裡沒有**，多半是畫了還沒存檔，請他先存檔"
            )
        q = {"how": "AutoCAD", "file": f.name, "at": r["sheet"] if r["sheet"] != "Model" else ""}
        q |= {"by": "", "time": r["time"], "say": r["say"]}
        if rows:
            q |= {"ents": [R.tag(x) for x in rows[:40]], "fixed": True}
        if not any(o.get("how") == "AutoCAD" and all(o.get(k) == q[k] for k in ("time", "say")) for o in had):
            out.append(q)
    return out


def snug(raw, a, b):
    """把 a 換成 b，但 raw 裡面夾著格式碼、對不上整句的時候，只換變了的那一小段：前後多帶幾個字，帶到只對得上一個地方。"""
    if a in raw:
        return a, b
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    while (
        i and re.match(r"[\d.,]", a[i - 1]) and (re.match(r"[\d.,]", a[i : i + 1]) or re.match(r"[\d.,]", b[i : i + 1]))
    ):
        i -= 1  # 不要從數字中間切開
    j = next((j for j, (x, y) in enumerate(zip(a[i:][::-1], b[i:][::-1])) if x != y), min(len(a), len(b)) - i)
    while j and re.match(r"[\d.,]", a[len(a) - j]) and re.match(r"[\d.,]", a[len(a) - j - 1 : len(a) - j]):
        j -= 1
    for k in range(0, len(a)):
        for l, r in ((k, 0), (0, k), (k, k)):
            p, q = max(0, i - l), min(len(a), len(a) - j + r)
            if a[p:q] and raw.count(a[p:q]) == 1:
                return a[p:q], b[p : len(b) - (len(a) - q)]
    return a, b


# ---- 照片、截圖 ----
def from_image(f, R, only=None, want=None, pair=None):
    """照片、截圖；only 是 PDF 的第幾頁（平板畫完壓平的、掃描的）。切下來的小圖放在圖旁邊的 .審圖/。"""
    import photo

    out = []
    ims = [(photo.page(f, n, 130), f"第 {n + 1} 頁") for n in only] if only is not None else [(photo.load(f), "")]
    d = Path(R.I.path).parent / ".審圖"
    for im, at in ims:
        if im is None:
            continue
        got = photo.read(im, R, want, pair)
        if only is None and got["sheet"] is None:
            raise Lost(f"{f.name} {got['why']}。知道是哪一張就加 --sheet D-03；還是不行，用 --pair 給兩個以上的共同點")
        for q in got["marks"]:
            pic = q.pop("pic")
            d.mkdir(exist_ok=True)
            raw = io.BytesIO()
            pic.save(raw, "JPEG", quality=70, optimize=True)
            p = d / f"{Path(R.I.path).stem}_交辦_{hashlib.sha256(raw.getvalue()).hexdigest()[:8]}.jpg"
            p.write_bytes(raw.getvalue())
            out.append(
                {
                    "how": "紅筆",
                    "file": f.name,
                    "at": at,
                    "by": "",
                    "time": "",
                    "say": "",
                    "sheet": got["sheet"],
                    "fit": got["fit"],
                    "pic": str(p),
                    **q,
                }
            )
        if only is None and not got["marks"]:
            raise Lost(
                f"{f.name} 對到 {short(got['sheet'])} 了，但找不到紅筆畫的東西。只認紅色、藍色、綠色這種有顏色的筆"
            )
    return out


# ---- 清單 ----
class List:
    def __init__(s, path):
        s.path = Path(path).resolve()
        s.f = s.path.with_name(f"{s.path.stem}_交辦.json")
        d = json.loads(s.f.read_text(encoding="utf-8")) if s.f.is_file() else {}
        s.base, s.items, s.his, s.files = d.get("base", ""), d.get("items", []), d.get("his", []), d.get("files", [])

    def save(s):
        d = {"base": s.base, "items": s.items, "his": s.his, "files": s.files}
        t = s.f.with_name(s.f.name + ".new")
        t.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        swap_in(t, s.f)

    def __getitem__(s, n):
        q = next((q for q in s.items if q["n"] == n), None)
        if not q:
            raise Lost(f"交辦單沒有第 {n} 件，有的是 {'、'.join(str(q['n']) for q in s.items) or '一件都沒有'}")
        return q


now = lambda: time.strftime("%Y-%m-%d %H:%M")
code = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def keep(path):
    """收到交辦的那一版留底，改完才比得出來。放在圖旁邊的 .審圖/。"""
    d = Path(path).resolve().parent / ".審圖"
    d.mkdir(exist_ok=True)
    c = code(path)
    f = d / f"{Path(path).stem}_交辦_{c[:8]}{Path(path).suffix}.gz"
    if not f.exists():
        f.write_bytes(gzip.compress(Path(path).read_bytes(), 6, mtime=0))
    return c


def kept(path, c):
    """收到交辦的那一版。交辦可能是照他的 DWG 收的，改的是我們轉出來的 DXF：副檔名不一樣也要找得到。"""
    d, name = Path(path).resolve().parent / ".審圖", f"{Path(path).stem}_交辦_{c[:8]}"
    f = next((f for s in (Path(path).suffix, *CAD) if (f := d / f"{name}{s}.gz").is_file()), None)
    return gzip.decompress(f.read_bytes()) if f else None


def put(t, path, raw):
    """留底的那一版放到暫存資料夾 t，副檔名照內容。"""
    p = Path(t) / Path(path).with_suffix(".dwg" if raw[:2] == b"AC" else ".dxf").name
    p.write_bytes(raw)
    return p


LIKE = r"照|參考|參照|比照|一樣|same|like"


def minuted(p):
    """這個檔是不是機關的審查會議紀錄：是的話有幾條意見。表格做的意見表、在我們的圖上寫的註解不算，那些這裡自己會收。"""
    x = p.suffix.lower()
    if x not in (".pdf", ".docx", ".odt", ".txt"):
        return 0
    try:
        import minutes

        if x == ".pdf":
            import pypdf

            pdf = pypdf.PdfReader(str(p))
            if mine_(pdf) or any(g.get("/Annots") for g in pdf.pages[:3]) and max(map(float, pdf.pages[0].mediabox[2:])) > 850:  # fmt: skip
                return 0  # 圖，不是 A4 的公文
        head = "".join(l for _, l in minutes.lines(p)[0][:400])
        if not re.search(r"會\s*議\s*[紀記]\s*[錄要]|審\s*查\s*(?:會|小\s*組|[紀記]\s*錄)", head):
            return 0
        M = minutes.read(p)
        return len(M["items"]) if sum(bool(q["who"]) for q in M["items"]) > 2 else 0
    except Exception:  # 讀不了的照原來的路走，那邊會說為什麼
        return 0


def take(path, things, R=None, by="", want=None, pair=None):
    """收進來。things 是檔名或一句話。回傳 (交辦單, 新的幾件, 說明)。"""
    from read import Reader

    R = R or Reader(path, quiet=True)
    L, new, note = List(path), [], []
    if not L.base or not any(open_(q) for q in L.items):
        L.base = keep(path)
    ref = []
    rest = [t for t in things if len(str(t)) < 200 and re.search(REST, trad(str(t)), re.I) and not Path(t).is_file()]
    for t in things:
        if t in rest and any(Path(x).suffix.lower() in CAD and Path(x).is_file() for x in things if len(str(x)) < 400):
            continue  # 這句話講的是他改過的那一處，跟著那個檔一起看
        p = Path(t).expanduser() if len(str(t)) < 400 and "\n" not in str(t) else None
        is_file = p is not None and p.is_file()
        if (
            p is not None
            and not is_file
            and re.search(r"\.(pdf|png|jpe?g|webp|heic|dxf|dwg|xlsx?|docx?|csv|txt|md|picked)$", str(t), re.I)
            and " " not in str(t).strip()
        ):
            raise Lost(f"找不到 {t}")
        if not is_file:
            text = str(t)
            if "審圖回覆" in text:
                new += once(L, text, R, "審圖頁", note)
            else:
                new += [
                    {"how": "一句話", "file": "", "at": "", "by": "", "time": now(), "say": x}
                    for x in sentences(text, R)
                ]
            continue
        c = code(p)
        L.files = [
            q for q in L.files if q["sha"] != c or any(o.get("file") == q["name"] for o in L.items)
        ]  # 收過又全部拿掉的，可以重收
        if any(q["sha"] == c for q in L.files):
            note.append(f"{p.name} 收過了，沒有再收一次")
            continue
        x, got = p.suffix.lower(), []
        try:
            if k := minuted(p):
                raise Lost(f"{p.name} 是審查會議紀錄（{k} 條意見）。一條一條收、對到圖上、寫回覆表：python cad.py comments {typable(path)} {typable(p)}")  # fmt: skip
            if x == ".pdf":
                got, more = from_pdf(p, R)
                note += more
            elif x in PIC:
                try:
                    got = from_image(p, R, None, want, pair)
                except Lost:
                    if not any(re.search(LIKE, trad(str(t))) for t in things if t != str(p) and not Path(t).is_file()):
                        raise
                    ref.append(p)  # 他說「照這張做」，拍的就不會是我們的圖
                    note.append(f"{p.name} 不是我們的圖，當作參考圖")
            elif x in CAD:
                try:
                    got, his = from_cad(p, R, path)
                    n = sum(len(his[k]) for k in ("changed", "deleted", "added"))
                    if n:
                        like = [q for q in got if re.search(REST, trad(q["say"]), re.I)]
                        whole = dict(his)
                        L.his.append({"file": p.name, **{k: his[k] for k in ("changed", "deleted", "added", "say")}})
                        if rest or like:
                            more, one = alike(R, whole, p.name)
                            for q in more:  # 他原本是怎麼說「其他的」的
                                q["told"] = str(rest[0]) if rest else like[0]["say"]
                            got = [q for q in got if q not in like] + more
                            if more and one:
                                note.append(f"他還改了 {'、'.join(one[:6])}，圖上沒有別個跟它一樣，只有那一處")
                            if not more:
                                note.append(
                                    f"**他說其他的照這樣，但找不到跟 {p.name} 裡改過的那幾個一樣的**。看一下他改了什麼，自己找"
                                )
                        note.append(
                            f"{p.name} 裡除了註記，他還自己改了 {n} 個物件："
                            + "；".join(list(his["say"].values())[:3])
                            + "。要收進來用 python cad.py merge，或照他改的那一處，其他的也改"
                        )
                except Other:
                    ref.append(p)
                    note.append(f"{p.name} 不是從這張圖改出來的，當作參考圖")
            elif x in (".xlsx", ".docx", ".csv", ".tsv", ".md"):
                got = from_table(p, R)
            elif x == ".txt":
                t = wording(p)
                got = (
                    once(L, t, R, p.name, note)
                    if "審圖回覆" in t
                    else [
                        {"how": "文字", "file": p.name, "at": "", "by": "", "time": "", "say": x}
                        for x in sentences(t, R)
                    ]
                )
            elif x == ".picked":
                got = from_acad(p, R, L.items, note)
            elif x in (".xls", ".doc"):
                raise Lost(f"{p.name} 是舊的格式，用 Office 另存成 {x}x 再給")
            else:
                raise Lost(f"不認得 {p.name} 這種檔")
        except Lost as e:
            if len(things) == 1:
                raise
            note.append(f"**{p.name} 沒有收進來**：{e}")
            continue

        L.files.append({"name": p.name, "sha": c, "time": now(), "n": len(got)})
        new += got
    n = max((q["n"] for q in L.items), default=0)
    for i, q in enumerate(new, n + 1):
        q["n"], q["by"] = i, by or q.get("by", "")
        if q.pop("ready", None):  # 已經配好的，不用再猜
            S = next(iter(homes(R, [r for e in q["ents"] for r in R.tagged(e[1:])])), None)
            I = [i for i, (r, _) in enumerate(S.rows) if R.tag(r) in set(q["ents"])] if S else []
            b = np.array([S.box[i] for i in I[:12]]) if I else None
            q |= {
                "sheet": S.name if S else "",
                "was": "",
                "to": "",
                "ask": "",
                "opts": [],
                "thing": "",
                "also": {},
                "what": [R.name(S.rows[i][0], more=False) for i in I[:6]] if S else [],
            }
            q["box"] = [round(float(v), 1) for v in (*b[:, :2].min(0), *b[:, 2:].max(0))] if I else None
            alike_rest(R, q, S, I)
            if (more := q.pop("more", [])) and not q["ask"] and S:
                which_ones(R, q, S, more, note)
            continue
        if ref and re.search(LIKE, q["say"]) or ref and len(new) == 1:
            q["like"] = shown(ref[0], q["say"])
        if (w := q.pop("where", "")) and not q.get("sheet"):
            if sh := next(
                (R.sheet(x) for x in re.findall(r"[A-Za-z]{1,3}-?\d{1,3}", w) if R.sheet(x)), None
            ) or R.sheet(w):
                q["say"], q["said"] = f"{short(sh['name'])} {q['say']}", q["say"]
            else:
                q["say"], q["said"] = f"{w} {q['say']}", q["say"]
        settle(R, q)
        if (
            (q.get("like") or {}).get("file") and not q["ents"] and q["kind"] in ("加", "照")
        ):  # 照參考圖加一樣東西，他沒說放哪裡
            q["ask"], q["opts"] = "", []
            note.append(f"第 {q['n']} 件他沒說放在哪裡：找空的地方放，回覆的時候講清楚放在哪")
        if s := q.pop("said", ""):
            q["say"] = s
        twice(q, [*L.items, *new[: new.index(q)]])
    L.items += new
    if ref and not new:
        note.append('參考圖收到了。說一下哪裡要照它：python cad.py marks 圖 參考.dxf "溢流口照這張做"')
    return L, new, note


def alike_rest(R, q, S, I):
    """「其他房間名稱照這樣」：照圖層、字高找出來的不一定每一個都是房間名稱，要看過清單。"""
    q["rest"] = []
    unsaid(R, q, S, I, None, {})
    if q.get("wide") and not q.get("fixed") and not q["rest"]:
        q["rest"] = [q.get("told") or "其他的"]


def which_ones(R, q, S, more, note):
    """他放大了軸線圈圈裡的 D，說其他的照這樣：是另一個 D，還是 A、B、C、1、2 都要？寫法一樣的只有一兩個，就兩種都列出來讓他選。"""
    T = [r for e in more for r in R.tagged(e[1:])[:1]]
    eg = list(dict.fromkeys(clean(r["text"])[:12] for r in T))
    names = "、".join(eg[:6]) + (" …" if len(eg) > 6 else "")
    r = next(iter(R.tagged(q["like"]["ents"][0][1:])), None)
    if len(q["ents"]) - len(q["like"]["ents"]) > 2 or not r:
        note.append(
            f"第 {q['n']} 件只算寫法一樣的；同一個圖層、同樣字高、寫法不一樣的還有 {len(T)} 個沒有算進來：{names}"
        )
        return
    at = lambda E: [i for i, (x, _) in enumerate(S.rows) if R.tag(x) in set(E)]
    few, all_ = q["ents"], [*q["ents"], *more]
    q["ask"], q["opts"] = "「其他的」是哪些？", [
        option(R, S.name, at(E) or at(few)) | {"ents": E, "say": say}
        for E, say in (
            (few, f"只有寫法一樣的 {len(few)} 個：{clean(r['text'])[:12]}"),
            (all_, f"同一個圖層、同樣字高的 {len(all_)} 個都要：{clean(r['text'])[:12]}、{names}"),
        )
    ]  # fmt: skip


def shown(f, say):
    """參考圖裡，他講的那個東西在哪：「照這張的門窗表做」。照片就只記檔名，要自己看。"""
    out = {"file": str(f), "say": f"參考圖 {f.name}"}
    if f.suffix.lower() not in CAD:
        return out
    from read import Reader

    try:
        N = Reader(f, quiet=True)
        P = [p for p in places(N, say) if p[0] >= 3][:3]
    except Exception:  # 參考圖讀不好，不要連交辦都收不進來
        return out
    if P:
        o = option(N, *P[0][1:])
        out |= {
            "say": f"參考圖 {f.name} 的{o['say']}",
            "there": [option(N, *p[1:])["ents"][0] for p in P],
            "look": f'python cad.py look {typable(f)} "{o["ents"][0]}" --pad 3',
        }
    return out


def once(L, text, R, name, note):
    """同一份回覆貼兩次只收一次。"""
    c = hashlib.sha256(text.strip().encode()).hexdigest()
    if any(q["sha"] == c for q in L.files):
        note.append("這份回覆收過了，沒有再收一次")
        return []
    out = from_reply(text, R, name)
    if not out and (m := re.search(r"另外標出來的[：:]?\s*(\S.*)", text, re.S)):
        note.append(f"**回覆裡另外標出來的看不懂，沒有收**：{' '.join(m[1].split())[:80]}")
    L.files.append({"name": name, "sha": c, "time": now(), "n": len(out)})
    return out


def resettle(path, L, q, R):
    """他重講了，或改指別的地方，再判斷一次。指的東西已經刪掉的，拿收到交辦的那一版來看。"""
    from read import Lost as Gone, Reader

    was = dict(q)
    try:
        settle(R, q)
        if not q["ask"] or q["ents"]:
            return q
    except Gone:
        if L.base == code(path) or not kept(path, L.base):
            raise
    if L.base == code(path) or not (raw := kept(path, L.base)):
        return q
    with tempfile.TemporaryDirectory() as t:
        old = settle(Reader(put(t, path, raw), quiet=True), dict(was))
    if not old["ask"] or old["ents"]:
        q.clear()
        q |= old
    return q


def twice(q, old):
    """同一件事講了兩次就併在一起；兩個人講的不一樣，要先問聽誰的。"""
    mine = {(h, a): b for h, a, b in q.get("do", [])}
    for o in old:
        if not open_(o) or o.get("same") or o["n"] == q["n"]:
            continue
        both = {(h, a): b for h, a, b in o.get("do", [])}
        if hit := [k for k in mine if k in both]:
            if all(mine[k] == both[k] for k in hit):
                q["same"] = o["n"]
            else:
                q["ask"] = (
                    f"第 {o['n']} 件{'（' + o['by'] + '）' if o.get('by') else ''}說改成「{both[hit[0]]}」，這一件說「{mine[hit[0]]}」，聽哪一個？"
                )
            return
        if q["kind"] == o["kind"] == "刪" and q["ents"] and set(q["ents"]) == set(o["ents"]):
            q["same"] = o["n"]
            return


def sentences(t, R=None):
    """一段話拆成一件一件：換行、分號、編號。照著圖上的字唸、字裡面本來就有分號的，不拆。"""
    out, at, L = [], "", []
    for x in re.split(r"\n+", t):
        E = R and re.search("[；;]", x) and literal.exact(R, x)
        L += (
            [x]
            if E and re.search("[；;]", E["old"] + E["new"]) and not re.search("[；;]", E["rest"])
            else re.split("；|;", x)
        )
    for x in L:
        x = clean(re.sub(r"^\s*(?:[(（]?\d{1,2}(?:[)）、]|[.．](?!\d))|[-•・*])\s*", "", x))
        if re.fullmatch(r"[^，。]{1,24}[:：]", x):  # 「D-03：」底下的每一行都是那一張
            at = x[:-1] + " "
        elif len(x) > 1:
            out.append(x if re.search(r"[A-Za-z]{1,3}-\d", x) else at + x)
    return out


open_ = lambda q: not q.get("no") and not q.get("same") and not q.get("done")


# ---- 改完對一次 ----
def check(path, L, R=None, c=None):
    """收到交辦以後改了什麼，跟交辦單對：每一件動到誰，還有誰動了沒有人交代。c 是已經比好的（跟收到交辦的那一版比）。"""
    import dxf_diff
    from read import Reader
    from records import Dxf

    if not L.base or code(path) == L.base or not (raw := kept(path, L.base)):
        return None
    R = R or Reader(path, quiet=True)
    with tempfile.TemporaryDirectory() as t:
        old = put(t, path, raw)
        c = c or dxf_diff.compare(Dxf.open(old), Dxf.open(path))
        P = {}
        for h in (*c["added"], *c["changed"]):
            for r in R.tagged(h.split("/")[-1])[:1]:
                P[h] = [(n, x, y) for n, x, y in R.printed(r)]
        text = lambda Q, h: " ".join(clean(r["text"]) for r in Q.tagged(h.split("/")[-1])[:1] if r["text"])
        own, out, sha = set(), {}, code(path)
        hot = {h.split("/")[-1]: h for h in (*c["changed"], *c["deleted"])}
        for q in L.items:
            if not open_(q):
                continue
            me = {e.lstrip("#").split(".")[0] for e in q["ents"]} | {e.lstrip("#").split(".")[-1] for e in q["ents"]}
            hit = [hot[h] for h in hot if h in me]
            tied = [e for L_ in (q.get("also") or {}).values() for e in L_] + q.get("with", [])
            also = list(
                dict.fromkeys(
                    hot.get(h) or h
                    for e in tied
                    if ((h := e.lstrip("#").split(".")[-1]) in hot or h in c["added"]) and hot.get(h, h) not in hit
                )
            )
            near = []
            if q.get("box") and q.get("sheet"):
                mm = next((s.get("mm", 1) for s in R.sheets if s["name"] == q["sheet"]), 1)
                b, pad = q["box"], 40 if q["kind"] in ("加", "照") else 15
                near = [
                    h
                    for h in c["added"]
                    if any(
                        n == q["sheet"] and b[0] - pad <= x * mm <= b[2] + pad and b[1] - pad <= y * mm <= b[3] + pad
                        for n, x, y in P.get(h, ())
                    )
                ]
            ok = None
            if q["kind"] == "照" and q.get("do"):
                T = {d[0].lstrip("#").split(".")[-1]: d[2] for d in q["do"]}
                ok = all(h in hot and clean(text(R, h)) == clean(T[h]) for h in T)
            elif q.get("to") and q.get("was"):

                def fits(h):
                    t, D = (
                        text(R, h),
                        [d for d in q.get("do", []) if d[0].lstrip("#").split(".")[-1] == h]
                        or [["", q["was"], q["to"]]],
                    )
                    return all(
                        clean(b) in t
                        and (clean(a) in clean(b) or not re.search(rf"{START}{re.escape(clean(a))}(?!\d)", t))
                        for _, a, b in D
                    )

                T = [h.split("/")[-1] for h in hit if h not in c["deleted"]]
                ok = bool(T) and all(map(fits, T))
            elif q["kind"] == "刪":
                ok = bool(hit) and all(h in c["deleted"] for h in hit)
            if q.get("move") and hit:  # 他說搬多少，圖上就要動多少
                ok = moved(old, R, q, hit)
            if q.get("since") == sha:  # 他說不對、重講了，圖還是那時候的樣子：前面改的不算
                own |= {*hit, *also, *near}
                hit, also, near, ok = [], [], [], None
            out[q["n"]] = {
                "hit": hit,
                "also": also,
                "near": near,
                "ok": ok,
                "left": [
                    e for e in q["ents"] if not {e.lstrip("#").split(".")[0], e.split(".")[-1].lstrip("#")} & set(hot)
                ]
                if q["kind"] in ("改", "刪", "照") and hit
                else [],
            }
            own |= {*hit, *also, *near}
        loose = [h for h in (*c["changed"], *c["deleted"], *c["added"]) if h not in own]
        if any(q.get("keep") for q in L.items if open_(q)):
            A = Reader(old, quiet=True)
            for q in L.items:
                if open_(q) and q.get("keep") and (d := out[q["n"]]) and (d["hit"] or d["near"]):
                    d["broke"] = about.broken(A, R, q, [*d["hit"], *d["near"]], d["also"], loose)
        return {
            "items": out,
            "loose": loose,
            "say": c["say"],
            "n": len(c["changed"]) + len(c["deleted"]) + len(c["added"]),
        }


def moved(old, R, q, hit):
    """搬的那一個，前後差的是不是他說的那麼多。"""
    from read import Reader

    A, d = Reader(old, quiet=True), q["move"]
    for h in hit:
        a, b = (next(iter(X.tagged(h.split("/")[-1])), None) for X in (A, R))
        if a and b and a["x"] is not None and b["x"] is not None and "#" + h.split("/")[-1] in q["ents"]:
            dx, dy = ((b[k] - a[k]) * (R.k or 1) for k in ("x", "y"))
            return abs(dx - d["dx"]) < 1e-3 and abs(dy - d["dy"]) < 1e-3
    return None


# ---- 怎麼說 ----
def mean(q):
    """我懂的是這樣，一句話。"""
    at = short(q["sheet"]) if q.get("sheet") else ""
    if q.get("topic") and not any(q.get(x) for x in ("do", "move", "turn")):
        return f"照他的回答做：「{q['say'][:80]}」"
    k, n = q.get("kind"), len(q.get("ents", []))
    if q["how"] == "他改好一處":
        d, s = q.get("do", []), q.get("set", [])
        nice = lambda v: "照圖層" if v in (256, "ByLayer", -1) else f"{v:g}" if isinstance(v, float) else v
        did = (
            [
                f"「{clean(d[0][1])}」改成「{clean(d[0][2])}」"
                + (f"，其他 {len(d) - 1} 個照同樣的寫法" if len(d) > 1 else "")
            ]
            if d
            else []
        )
        did += dict.fromkeys(f"{next(z for z, f in FIELD.items() if f == x[1])}換成 {nice(x[3])}" for x in s)
        return f"跟{q['like']['say']} 一樣的還有 {n - len(q['like']['ents'])} 個，也照這樣：{'；'.join(did) or '刪掉'}（他改的那個也一起收進來）"
    if q.get("do"):
        more = f"，寫在 {n} 處，一起改" if n > 1 else ""
        if not q.get("thing") and len(q["was"]) < 3 and q.get("what"):  # 只說「2 改成 1.5」看不懂，整段字都給
            old = re.sub(r"^#\S+ |［[^］]*］$", "", q["what"][0])
            return f"{at} 的{old}，「{q['was']}」改成「{q['to']}」{more}"
        return f"{q['thing'] + '：' if q.get('thing') else at + ' 的'}「{q['was']}」改成「{q['to']}」{more}"
    if not q.get("what") and not q.get("box"):
        if k in ("加", "照") and (q.get("like") or {}).get("file"):
            return f"照{q['like']['say']}做：「{q.get('say', '')[:60]}」，放哪裡他沒說"
        return "還不知道他指的是哪裡"
    w = "、".join(re.sub(r"^#\S+ |［[^］]*］$", "", x) for x in q.get("what", [])[:3]) + (
        f" 等 {n} 個" if n > 3 else ""
    )
    if k == "刪":
        skip = f"（線也碰到 {'、'.join(q['skip'][:3])}，沒有算進去）" if q.get("skip") else ""
        return f"刪掉 {at} 的{w or '這裡的東西'}{skip}"
    if k == "加":
        like = f"，照{q['like']['say']} 的做法" if q.get("like") else ""
        return f"在 {at} {w + ' 旁邊' if w else '這個地方'}，照他說的加：「{q.get('say', '')[:60]}」{like}"
    if k == "照" and q.get("set"):
        nice = {f: k_ for k_, f in FIELD.items()} | {"height": "字高"}
        num_ = lambda v: f"{v:g}" if isinstance(v, float) else v
        return f"{at} 的{w}，照{q['like']['say']}：{'、'.join(f'{nice[f]} {num_(a)}→{num_(b)}' for _, f, a, b in q['set'])}"
    if k == "照":
        return f"{at} 這裡照{'「' + q['like']['say'] + '」' if q.get('like') else '他說的那個'}做"
    if k == "問":
        return f"他問的是 {at} 的{w or '這裡'}，要回答"
    if q.get("move"):
        return f"{at} 的 {q['move'].get('who') or w or '東西'} {q['move']['say']}"
    if t := q.get("turn"):
        return f"{t['n']} 個 {t['from']} 換成 {t['to']} 那種：" + "、".join(
            f"{k} {a or '沒寫'}→{b or '沒寫'}" for k, a, b in t["diff"][:6]
        )
    if k == "改":
        like = f"，照{q['like']['say']} 那樣" if q.get("like") else ""
        return f"{at} 的{w or '這裡'}要改" + (f"成「{q['to']}」" if q.get("to") else "") + like
    return f"{at} 這個地方：{w}"


def tell(L, D=None, new=None, note=(), R=None):
    N = L.items
    moved_ = {h.split("/")[-1] for h in (D or {}).get("say", ())}
    ask = [q for q in N if open_(q) and q["ask"]]
    out = [
        f"交辦單：{len(N)} 件"
        + (f"，這次收了 {len(new)} 件" if new else "")
        + (f"，**{len(ask)} 件要先問清楚**" if ask else "")
    ]
    for q in N if new is None or not new else new:
        src = "，".join(dict.fromkeys(x for x in (q.get("by"), q["how"], q.get("file"), q.get("at")) if x))
        s = D and D["items"].get(q["n"])
        if q.get("done"):
            out.append(
                f"\n{q['n']}. ✓｜{mean(q)}　{q['done']['by'] or '他'} {q['done']['time'][:10]} {'同意不改：' + q['no'] if q.get('no') else '看過，改對了'}"
            )
            continue
        head = "不改" if q.get("no") else "重複" if q.get("same") else "？" if q["ask"] else q["kind"] or "看"
        out.append(f"\n{q['n']}. {head}｜{mean(q)}")
        if q.get("topic"):
            out.append(f"   題目：{q['topic'][:120]}")
        if q.get("say"):
            out.append(f"   他說：「{q['say'][:120]}」（{src}）")
        else:
            out.append(f"   （{src}）" + (f"　圖：{q['pic']}" if q.get("pic") else ""))
        if q.get("no") or q.get("same"):
            out.append(f"   理由：{q['no']}" if q.get("no") else f"   跟第 {q['same']} 件是同一件事，算在那一件")
            continue
        if q["ents"]:
            W = q["what"][:4]
            rest = [
                e for e in q["ents"] if not any(w.startswith(f"{e} ") for w in W)
            ]  # 說寫在 4 處，就要說得出是哪 4 處
            out.append(
                f"   指的是 {'、'.join(W)}"
                + (f"，還有 {'、'.join(rest[:12])}" + (f" 等 {len(rest)} 個" if len(rest) > 12 else "") if rest else "")
            )
        elif q.get("box"):
            out.append(f"   位置 {','.join(f'{v:g}' for v in q['box'])}@{short(q['sheet'])}")
        if (q.get("like") or {}).get("look"):
            out.append(f"   參考圖裡的在 {'、'.join(q['like']['there'])}，看長相：{q['like']['look']}")
        if q["ask"]:
            out.append(f"   **要問**：{q['ask']}")
            out += [f"      {chr(65 + i)}. {o['say']}　{o['ents'][0]}" for i, o in enumerate(q["opts"])]
        for K in q.get("keep", []):
            what = (
                "照這句避開了 " + "、".join(q["held"][:6])
                if q.get("held") and (K.get("sheets") or K.get("figs"))
                else "改完會對有沒有守住"
            )
            out.append(f"   他說「{K['say']}」：{what}")
        if (m := q.get("move")) and not s:
            out.append(
                "   搬法："
                + (
                    m["how"] + "，寫進 edit。框到的線頭、引線、標註會一起走；接著的長度、坡度、坐標表要跟著對"
                    if m.get("how")
                    else "指到的不只一個，框起來用 stretch 搬"
                )
            )
        if q.get("turn") and not s:
            out.append("   圖形、代號、數量表都要跟著換")
        if q.get("rest"):
            out.append(
                f"   **他還說了{'、'.join(f'「{x}」' for x in q['rest'])}，程式沒有用到**：看過再動手，--do 不會直接改"
            )
        for w, H in (q.get("also") or {}).items():
            if s and not (H := [e for e in H if e.lstrip("#").split(".")[-1] not in moved_]):
                continue  # 都跟著改好了
            L_, old = (
                "、".join(H[:8]) + (f" 等 {len(H)} 處" if len(H) > 8 else ""),
                re.sub(r"[^\d.]", "", q["was"]) or q["was"],
            )
            out.append(
                f"   一模一樣的字還有：{L_}。要不要一起刪，問他"
                if q["kind"] == "刪"
                else f"   **舊的 {old} 還寫在別處，也在講同一樣東西**：{L_}。多半要一起改"
                if w == KIN
                else f"   標註量出來是 {old} 的：{L_}。那是圖形的大小，換字沒有用；是同一樣東西的話要用 stretch 拉"
                if w == SIZE
                else f"   也寫著 {old}、沒說是誰的：{L_}。看過是不是同一樣東西，再決定要不要一起改"
            )
        if s:
            did = [*s["hit"], *s["near"]]
            out.append(
                "   **還沒動**"
                if not did
                else f"   改了 {'、'.join('#' + h.split('/')[-1] for h in did[:6])}"
                + (f"，連動 {len(s['also'])} 個" if s["also"] else "")
                + ("　✓ 跟他說的一樣" if s["ok"] else "　**改了，但跟他說的不一樣**" if s["ok"] is False else "")
            )
            out += [f"   **{x}**" for x in s.get("broke", [])[:8]]
            if did and q.get("keep") and not s.get("broke"):
                out.append("   他說不能動的，對過都沒動")
        if q.get("follow"):
            w = "、".join(f"「{x}」" for x in q["follow"])
            out.append(
                f"   他說{w}：看過了，沒有要跟著改的"
                if q.get("alone")
                else f"   他說{w}：上面那幾個就是跟著改的"
                if s and s["also"]
                else f'   **他說{w}，還沒有記跟著改了哪幾個**：看 edit 列的舊數字、check 的新毛病。改了的 --with {q["n"]} "#…,#…"，真的沒有就 --with {q["n"]} 沒有'
                if s and (s["hit"] or s["near"])
                else f"   他說{w}：先改這幾處，再看 edit 列的舊數字、check 的新毛病，一起改"
            )
        if (
            R
            and not (s and (s["hit"] or s["near"]))
            and (
                q["ask"]
                or q.get("rest")
                or q.get("keep")
                or q.get("follow")
                or not q.get("do")
                and q["kind"] in ("改", "問", "")
            )
        ):
            out += about.cards(R, q)
    if D:
        todo = [
            q["n"]
            for q in N
            if open_(q) and not (D["items"].get(q["n"], {}).get("hit") or D["items"].get(q["n"], {}).get("near"))
        ]
        out.append(
            f"\n收到交辦以後，圖上動了 {D['n']} 個物件。"
            + (f"還沒動的：第 {'、'.join(map(str, todo))} 件" if todo else "每一件都動了")
        )
        if D["loose"]:
            out.append(f"**沒有人交代、也動了的 {len(D['loose'])} 個**，每一個都要說得出理由：")
            out += [f"   #{h.split('/')[-1]} {(D['say'][h][0] or D['say'][h][1])[:90]}" for h in D["loose"][:12]]
    if note:
        out += ["", *("注意　" + x for x in note)]
    return "\n".join(out)


nth = lambda i, o, O: f"第 {i} 處：{o['say']}" if len(O) > 1 and "to" not in o else o["say"]  # 選項要講的是圖上第幾處
YES, NOT, LATER, ALL = "對，就這樣改", "不對，我寫在下面", "先不要改", "全部都要"
GOOD, MORE, KEEP, STILL = "對", "不對，還要改", "可以不改", "還是要改"


def asks(L, D=None):
    """給審圖頁用：還沒完的每一件變成一題。還沒改的問「我懂的對嗎」，講不清楚的列出來讓他選，改好了的給他看前後，沒照做的說理由。
    回傳 [題目]，每一題的 told 是第幾件，hits 是改到哪幾個物件，picks 是要他選的那幾個地方。"""
    out = []
    for q in L.items:
        if q.get("same") or q.get("done"):
            continue
        s = (D or {}).get("items", {}).get(q["n"])
        did = s and list(dict.fromkeys(h.split("/")[-1] for h in (*s["hit"], *s["near"], *s["also"])))
        src = "，".join(dict.fromkeys(x for x in (q.get("by"), q["how"], q.get("file"), q.get("at")) if x))
        twin = [o["n"] for o in L.items if o.get("same") == q["n"]]
        facts = [f"交代的原話：「{q['say'][:160]}」（{src}）"] if q.get("say") else [f"沒有寫字（{src}）"]
        if q.get("topic"):
            facts.append(f"那時候問的是：{q['topic']}")
        if twin:
            facts.append(f"同一件事講了 {len(twin) + 1} 次，併成這一題")
        it = {
            "type": "交辦",
            "kind": f"第 {q['n']} 件",
            "told": q["n"],
            "facts": facts,
            "sheet": q.get("sheet", ""),
            "ents": q.get("ents", []),
            "box": q.get("box"),
            "pic": q.get("pic", ""),
        }
        if q.get("no"):
            it |= {"q": f"{mean(q)}：沒有照改，{q['no']}。可以嗎？", "answers": [[KEEP, 0], [STILL, 1]]}
        elif did:
            more = q.get("rest") and not s["also"] and not s["near"]  # 話還有一半，看不出來做了沒
            bad = s["ok"] is False or s["left"] or more
            if q.get("rest"):
                facts.append(
                    f"還說了{'、'.join(f'「{x}」' for x in q['rest'])}："
                    + ("**圖上看不出來做了沒有**" if more else "另外改的那幾處就是")
                )
            if s["also"]:
                facts.append(f"跟著改的還有 {len(s['also'])} 處")
            elif q.get("follow"):
                w = "、".join(f"「{x}」" for x in q["follow"])
                facts.append(
                    f"他說{w}：" + ("看過了，沒有要跟著改的" if q.get("alone") else "**還沒有記跟著改了哪幾處**")
                )
            if s["left"]:
                facts.append(f"還有 {len(s['left'])} 處沒有改到：{'、'.join(s['left'][:6])}")
            elif s["ok"] is False:
                facts.append("圖上現在寫的，跟交代的不一樣")
            it |= {
                "q": f"{mean(q)}。" + ("改了一部分，這樣對嗎？" if bad else "改好了，這樣對嗎？"),
                "answers": [[GOOD, 0], [MORE, 1], ["看不出來", 0]],
                "hits": did,
                "todo": bool(bad),
            }
        elif q["ask"]:
            picks = q.get("opts", [])
            it |= {"q": q["ask"], "picks": picks, "todo": True, "tag": "要你選" if picks else "請你說清楚"}
            it["answers"] = [[nth(i, o, picks), 0] for i, o in enumerate(picks, 1)]
            it["answers"] += (
                [[ALL, 0]] if len(picks) > 1 and not any("to" in o for o in picks) else []
            )  # 動上游還是下游，只能選一個
            it["answers"] += [["都不是，我寫在下面" if picks else "我寫在下面", 1], [LATER, 0]]
        else:
            if more := len((q.get("also") or {}).get(KIN, [])):
                facts.append(f"還有 {more} 處也在講同一樣東西，寫的是舊的數字，會一起看要不要改")
            if q.get("rest"):
                facts.append(f"還不確定{'、'.join(f'「{x}」' for x in q['rest'])}要怎麼做，不對的話請寫在下面")
            say = f"還沒有改到：「{q['say'][:80]}」。照這樣做嗎？" if q.get("topic") else f"我懂的是：{mean(q)}。對嗎？"
            it |= {"q": say, "todo": True, "answers": [[YES, 0], [NOT, 1], [LATER, 0]]}
        out.append(it)
    return out


def answer(path, p, r, R=None):
    """審圖頁上交辦那幾題的回答，寫回交辦單：選了哪一個、重講的、確認改好的。回傳每一件怎麼了，一件一行。"""
    L, out = List(path), []
    T = [(it, r["answers"].get(str(it["id"]))) for it in p["items"] if it.get("told")]
    if not any(a for _, a in T):
        return out
    when = {"by": r["by"], "time": now()}
    for it, a in T:
        q = next((q for q in L.items if q["n"] == it["told"]), None)
        if not q or not a:
            continue
        if not R:
            from read import Reader

            R = Reader(path, quiet=True)
        O = q.get("opts", [])
        pick = next((o for i, o in enumerate(O, 1) if nth(i, o, O) == a["a"]), None)
        note = a["note"].strip()
        n = f"第 {q['n']} 件"
        if a["flag"]:
            q["since"] = code(path)
        if a["a"] in (GOOD, KEEP):
            q["done"] = when
            out.append(f"{n}：{r['by'] or '他'}看過了，{'改對了' if a['a'] == GOOD else '同意不改'}")
        elif a["a"] == LATER:
            q |= {"no": note or "他說先不要改", "done": when}
            out.append(f"{n}：先不要改" + (f"，{note}" if note else ""))
        elif a["a"] == YES:
            q["yes"] = when
            out.append(f"{n}：懂得對，可以動手" + (f"。他補了一句：{note}" if note else ""))
        elif pick or a["a"] == ALL:
            if note:
                q["say"] += f"（{note}）"
            chose(path, L, q, R, pick)
            q["yes"] = when
            out.append(f"{n}：選了{pick['say'] if pick else '全部'}。{mean(q)}")
        elif note:
            q.pop("no", None)
            told = q["say"]
            q |= {"say": note, "kind": "", "was": "", "to": "", "before": [*q.get("before", []), told]}
            if not places(R, note, hear(note)) or q.get("fixed") or q.get("area"):
                pass  # 只補意思，地方照原本的
            else:
                [q.pop(k, None) for k in ("ents", "area", "line", "point", "strike", "box")]
            resettle(path, L, q, R)
            out.append(f"{n}：重講了。{mean(q)}" + (f"　**還要問**：{q['ask']}" if q["ask"] else ""))
        elif a["a"] == STILL:
            q.pop("no", None)
            out.append(f"{n}：還是要改")
        elif a["flag"]:
            out.append(f"{n}：他說不對，但沒寫要怎樣，**要問清楚**")
    L.save()
    return out


NOHOW = {  # 按了等於還沒說要怎麼做的答案
    *("要改", "有問題", "不對", "不行", "有", "不夠", "還缺", "沒算到", "要跟著改", "要一起改"),
}


def decided(path, p, r, R=None):
    """審圖頁上回答要改的題目，也是交辦：一題一件，改完才對得起來，下一頁也看得到改了沒。他後來改口說不用改，那一件就收掉。
    回傳每一件怎麼了，一件一行。交辦的那幾題歸 answer 管，標在圖上的歸 take 管。"""
    import ledger

    L, out, when = List(path), [], {"by": r["by"], "time": now()}
    for it in p["items"]:
        a = r["answers"].get(str(it["id"]))
        if it.get("told") or not a or "標在圖上" in a["a"]:
            continue
        note, k = a["note"].strip(), ledger.key(it)
        want = a["flag"] or it.get("type") == "意見" and note not in ("", "沒有")
        old = next((q for q in reversed(L.items) if q.get("qkey") == k and open_(q)), None)
        if not want:
            if old and a["a"] and not ledger.unsure(a["a"]):
                old |= {"no": f"後來回答「{a['a']}」", "done": when}
                out.append(f"第 {old['n']} 件：{r['by'] or '他'}後來說「{a['a']}」，不用做了")
            continue
        bare = not a["a"] or a["a"] in NOHOW
        say = "，".join(x for x in ("" if bare and note else a["a"], note) if x)
        if old and old["say"] == say:
            continue
        if not R:
            from read import Reader

            R = Reader(path, quiet=True)
        q = {"how": "審圖頁", "file": "", "at": f"第 {it['id']} 題", "by": r["by"], "time": now(), "say": say}
        q |= {"topic": it["q"], "tkind": it["kind"], "qkey": k}
        settle(R, q)
        if q["ask"] and not (bare and not note):
            q |= {"ask": "", "opts": []}  # 要改什麼他說了，在哪裡題目上有寫，不用再問他一次
        if bare and not note and it.get("type") != "改動":
            q |= {"ask": f"他說「{a['a']}」，沒有說要改成怎樣", "opts": [], "ents": [], "do": [], "also": {}}
        if it.get("line"):  # 待決定那一欄的字自己也會被找到，那不是要改的東西
            here = "#" + it["line"][1]
            q["what"] = [w for e, w in zip(q["ents"], q.get("what", [])) if e != here]
            q["ents"] = [e for e in q["ents"] if e != here]
            q["do"] = [d for d in q.get("do", []) if d[0] != here]
        if not q["ents"] and it.get("at"):
            q |= {"sheet": it["sheet"], "box": it["at"], "what": []}
        if old:
            q |= {"n": old["n"], "before": [*old.get("before", []), old["say"]]}
            L.items[L.items.index(old)] = q
        else:
            if not any(map(open_, L.items)):
                L.base = keep(path)
            q["n"] = max((o["n"] for o in L.items), default=0) + 1
            twice(q, L.items)
            L.items.append(q)
        out.append(f"第 {q['n']} 件（第 {it['id']} 題）：{mean(q)}" + (f"　**要問**：{q['ask']}" if q["ask"] else ""))
    if out:
        L.save()
    return out


def chose(path, L, q, R, pick=None):
    """要問的，他選了哪一個。沒有給就是全部都要。"""
    E = pick["ents"] if pick else list(dict.fromkeys(e for o in q["opts"] for e in o["ents"]))
    if q["how"] == "他改好一處":
        only_these(R, q, ",".join(E))
        q["ask"], q["opts"] = "", []
        return
    [q.pop(k, None) for k in ("area", "line", "point", "strike", "box")]
    if pick and pick.get("to"):
        q |= {"kind": "改", "was": pick["was"], "to": pick["to"]}
    q |= {"ents": E, "sheet": pick["sheet"] if pick else q.get("sheet", ""), "fixed": True}
    resettle(path, L, q, R)
    if q["ask"] and pick:  # 他選好了，就不要再問同一句
        q["ask"], q["opts"] = "", []


def do(path, L, n, by=""):
    """只是換字、換設定或刪掉的，照清單改。用 edit 做，只准動清單上的物件，會存版本。"""
    import vault

    q = L[n]
    if not open_(q):
        raise Lost(f"第 {n} 件{'不改' if q.get('no') else '已經結了'}")
    if q["ask"]:
        raise Lost(f"第 {n} 件還沒問清楚：{q['ask']}")
    from records import Dxf

    D = Dxf.open(path)
    raw = {
        h: getattr(e, "text", None) or e.dxf.get("text", "")
        for h, e in real(D, [d[0].lstrip("#") for d in q.get("do", [])]).items()
        if e.dxftype() in ("TEXT", "MTEXT", "ATTRIB")
    }
    code = [
        f"swap({h!r}, {', '.join(map(repr, snug(raw[h[1:]], a, b) if raw.get(h[1:]) else (a, b)))})"
        for h, a, b in q.get("do", [])
    ]
    code += [
        f"{n!r} in doc.layers or doc.layers.add({n!r}, **{ {k: v for k, v in a.items() if k != 'linetype'} })"
        for n, a in (q.get("layer") or {}).items()
    ]
    code += [f"obj({h!r}).dxf.{k} = {b!r}" for h, k, a, b in q.get("set", [])]
    code += [f"drop({','.join(q['ents'])!r})"] if q["kind"] == "刪" and q["ents"] else []
    if not code:
        raise Lost(f"第 {n} 件不只是換字或刪掉，要自己改：{mean(q)}")
    if q.get("rest") and not (q.get("yes") or q.get("fixed")):
        raise Lost(
            f"第 {n} 件先不要直接改，他還說了{'、'.join(f'「{x}」' for x in q['rest'])}，程式沒有用到。看過原話：真的沒有影響，或意思要補進去，"
            f'用 --say {n} "…" 講清楚；要換的是別的幾個，用 --at {n} "#…,#…"；要動圖的自己用 edit 改'
        )
    who = f"（{q['by']}交代）" if q.get("by") else ""
    only = dict.fromkeys(
        [*(d[0] for d in q.get("do", [])), *(d[0] for d in q.get("set", [])), *(q["ents"] if q["kind"] == "刪" else [])]
    )
    with tempfile.TemporaryDirectory() as t:  # 放在外面，不要跟著圖一起存進版本
        f = Path(t, "交辦.py")
        f.write_text("\n".join(code) + "\n", encoding="utf-8")
        return vault.main_edit(
            [
                str(path),
                str(f),
                "-m",
                f"交辦第 {n} 件：{mean(q)[:80]}{who}",
                "--only",
                ",".join(only),
                *(["--by", by] if by else []),
            ]
        )


def main(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py marks", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("dxf", metavar="圖", help="要改的圖")
    a.add_argument(
        "things", nargs="*", metavar="檔案或一句話", help="回來的 PDF、照片、CAD 檔、意見表、回覆，或直接打一句話"
    )
    a.add_argument("--by", default="", metavar="誰", help="誰交代的")
    a.add_argument("--sheet", metavar="D-03", help="照片拍的是哪一張（程式認不出來的時候）")
    a.add_argument(
        "--pair",
        action="append",
        default=[],
        metavar="照片x,y=哪裡",
        help="照片上的這一點是圖上的哪裡：812,440=#2D7。給兩個以上",
    )
    a.add_argument(
        "--at",
        nargs=2,
        action="append",
        default=[],
        metavar=("第幾件", "哪裡"),
        help="改成指這幾個物件或位置；要問的選了哪一個，寫 A、B",
    )
    a.add_argument("--say", nargs=2, action="append", default=[], metavar=("第幾件", "意思"), help="他真正的意思")
    a.add_argument("--no", nargs=2, action="append", default=[], metavar=("第幾件", "理由"), help="這一件不改")
    a.add_argument("--drop", type=int, action="append", default=[], metavar="第幾件", help="不是交辦，拿掉")
    a.add_argument(
        "--do", type=int, action="append", default=[], metavar="第幾件", help="只是換字、換設定或刪掉的，直接照清單改"
    )
    a.add_argument(
        "--with",
        nargs=2,
        action="append",
        default=[],
        dest="tied",
        metavar=("第幾件", "哪幾個"),
        help="因為這一件才跟著改的物件；看過了真的沒有，寫「沒有」",
    )
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a = a.parse_args(argv)
    from read import Lost as Gone, Reader

    try:
        if not Path(a.dxf).is_file():
            raise Lost(f"找不到 {a.dxf}")
        R = Reader(a.dxf, quiet=True)
        if a.things:
            want = None
            if a.sheet and not (want := (R.sheet(a.sheet) or {}).get("name")):
                raise Lost(f"沒有「{a.sheet}」這張圖，有的是 {'、'.join(short(s['name']) for s in R.sheets[:20])}")
            L, new, note = take(a.dxf, a.things, R, a.by, want, points_of(R, want, a.pair))
        else:
            L, new, note = List(a.dxf), None, []
        for n, w in a.at:
            q = L[int(n)]
            k = ord(w.strip().upper()[:1] or "0") - 65
            if len(w.strip()) == 1 and 0 <= k < len(q.get("opts", [])):  # 選了 A、B
                chose(a.dxf, L, q, R, q["opts"][k])
                continue
            if q["how"] == "他改好一處":  # 只有這幾個要照那樣改
                only_these(R, q, w)
                continue
            [q.pop(k, None) for k in ("area", "line", "point", "strike", "box", "was", "ask")]
            q["to"] = ""
            aim(R, q, w)
            resettle(a.dxf, L, q, R)
        for n, w in a.say:
            q = L[int(n)]
            had = list(q.get("ents") or []) if not q.get("ask") else []
            q |= {"say": w, "kind": "", "was": "", "to": ""}
            if q["how"] in ("一句話", "文字", "意見表") and not q.get("fixed"):
                q.pop("ents", None)
            resettle(a.dxf, L, q, R)
            if had and q["ask"] and not q["opts"] and not q.get("fixed"):  # 重講的沒說是哪裡：還是原本指的那幾個
                [q.pop(k, None) for k in ("area", "line", "point", "strike", "box", "was", "ask")]
                q["to"] = ""
                aim(R, q, ",".join(had))
                resettle(a.dxf, L, q, R)
        for n, w in a.no:
            L[int(n)]["no"] = w
        for n in a.drop:
            L.items.remove(L[n])
        for n, w in a.tied:
            if re.fullmatch(r"\s*(?:沒有|都?沒有|無|none)\s*", w, re.I):  # 看過了，沒有要跟著改的
                L[int(n)]["alone"] = True
                continue
            L[int(n)].setdefault("with", []).extend("#" + e.lstrip("#") for e in re.split(r"[,、\s]+", w.strip()) if e)
        if a.things or a.at or a.say or a.no or a.drop or a.tied:
            L.save()
        bad = 0
        for n in a.do:
            bad = max(bad, do(a.dxf, L, n, a.by if not a.things else ""))
        if a.do:
            if bad == 2:
                return 2
            R = Reader(a.dxf, quiet=True)
            print()
        D = check(a.dxf, L, R) if L.items else None
    except (Lost, Gone, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 2
    if a.json:
        print(
            json.dumps(
                {
                    "items": L.items,
                    "his": L.his,
                    "note": note,
                    "done": D and {k: D[k] for k in ("items", "loose", "n")},
                },
                ensure_ascii=False,
                default=str,
            )
        )
    elif not L.items:
        print(f"還沒有人交代要改什麼。收進來：python cad.py marks {typable(a.dxf)} 回來的檔，或直接打一句話")
    else:
        print(tell(L, D, new, note, R))
    return 1 if any(open_(q) and q["ask"] for q in L.items) or D and D["loose"] else 0


def only_these(R, q, w):
    """「其他的照這樣」找出來的太多或太少：看過的人說是哪幾個。設定照他改的那一個抄；換字的只留得下原本就找到的。"""
    E = [R.tag(r) for r in R.place(w)["rows"]]
    if not E:
        raise Lost(f"{w} 沒有指到物件")
    first = q["like"]["ents"]
    E = list(dict.fromkeys([*first, *E]))
    if q.get("set"):
        F = {(f, str(b)): (f, b) for e, f, a, b in q["set"] if e in first or not any(x[0] in first for x in q["set"])}
        have = {(e, f): a for e, f, a, b in q["set"]}
        q["set"] = [[e, f, have.get((e, f)), b] for e in E for f, b in F.values()]
    if q.get("do"):
        q["do"] = [d for d in q["do"] if d[0] in E]
        if miss := [e for e in E if e not in {d[0] for d in q["do"]} and not q.get("set")]:
            raise Lost(f"{'、'.join(miss[:6])} 套不上他那種換法，要換成什麼自己用 edit 改")
    q |= {"ents": E, "fixed": True, "rest": [], "wide": ""}
    S = next(iter(homes(R, [r for e in E for r in R.tagged(e[1:])])), None)
    q["what"] = [R.name(r, more=False) for r, _ in S.rows if R.tag(r) in set(E)][:6] if S else []


def points_of(R, want, L):
    """--pair 812,440=#2D7：照片上的點，和圖紙上的位置。"""
    out = []
    for t in L:
        m = re.fullmatch(r"\s*([\d.]+)\s*,\s*([\d.]+)\s*=\s*(.+)", t)
        if not m:
            raise Lost(f"看不懂 --pair {t}。寫成 照片的x,y=#編號，或 照片的x,y=圖紙的x,y")
        if not want:
            raise Lost("用 --pair 要一起說是哪一張：--sheet D-03")
        S = sheet(R, want)
        if q := re.fullmatch(r"(-?[\d.]+)\s*,\s*(-?[\d.]+)", m[3]):
            p = (float(q[1]), float(q[2]))
        else:
            ids = {r["id"] for r in R.place(m[3])["rows"]}
            b = next((S.box[i] for i, (r, _) in enumerate(S.rows) if r["id"] in ids), None)
            if b is None:
                raise Lost(f"{m[3]} 不在 {short(want)} 上")
            p = (float(b[0] + b[2]) / 2, float(b[1] + b[3]) / 2)
        out.append(((float(m[1]), float(m[2])), p))
    if len(out) == 1:
        raise Lost("--pair 至少要給兩個點")
    return out or None


def aim(R, q, w):
    """人或模型說「其實是指這裡」。"""
    p = R.place(w)
    q["fixed"] = True
    if p["rows"]:
        q["ents"] = [R.tag(r) for r in p["rows"][:40]]
        q.pop("sheet", None)
    elif "paper" in p:
        S = sheet(R, p["sheet"])
        x0, y0, x1, y1 = (np.array(p["paper"]) * S.mm - np.tile(S.org, 2)).tolist()
        q |= {"sheet": S.name, "area": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}
        q.pop("ents", None)
    elif "box" in p or "pt" in p:
        b = p.get("box") or [*p["pt"], *p["pt"]]
        c = [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]
        for sh in R.sheets:
            S = sheet(R, sh)
            for v, f, win in S.views or [(None, S.to, [0, 0, *S.size])]:
                z = f([c])[0]
                if win[0] <= z[0] <= win[2] and win[1] <= z[1] <= win[3]:
                    B = f([[b[0], b[1]], [b[2], b[3]]])
                    (x0, y0), (x1, y1) = B.min(0), B.max(0)
                    q |= {"sheet": S.name} | (
                        {"point": z.tolist()} if "pt" in p else {"area": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}
                    )
                    q.pop("ents", None)
                    return
        raise Lost(f"{w} 不在任何一張圖上")
    else:
        raise Lost(f"{w} 是整張圖，要說是哪裡")


if __name__ == "__main__":
    sys.exit(main())
