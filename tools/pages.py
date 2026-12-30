"""一張圖在哪裡。排好圖紙的，一張圖紙就是一張；全部畫在模型空間的，一個圖框算一張。

很多事務所不排圖紙，十幾張圖並排畫在模型空間，檔裡那張 Layout1 是 AutoCAD 自己放的，沒有人用。
lay_out() 在記憶體裡幫每個圖框排一張圖紙，檢查、轉圖、審圖頁和比對就跟排好圖紙的圖一樣用，不用各寫一套。**不會存進檔案。**"""

import math, re, unicodedata
import numpy as np

PAPER = {"A4": (297, 210), "A3": (420, 297), "A2": (594, 420), "A1": (841, 594), "A0": (1189, 841)}
INCH = {  # 美國的紙，公釐
    "ANSI B": (431.8, 279.4),
    "ANSI C": (558.8, 431.8),
    "ANSI D": (863.6, 558.8),
    "ANSI E": (1117.6, 863.6),
    "ARCH C": (609.6, 457.2),
    "ARCH D": (914.4, 609.6),
    "ARCH E1": (1066.8, 762),
    "ARCH E": (1219.2, 914.4),
}
INCHES = [12 * n for n in (1, 10, 20, 30, 40, 50, 60, 100, 200)] + [
    4,
    8,
    16,
    24,
    32,
    48,
    64,
    96,
    128,
    192,
]  # 1"=20'、1/4"=1'
NICE = [
    int(n * 10**i) for i in range(5) for n in (1, 1.2, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 8) if (n * 10**i) % 1 == 0
]
OFTEN = {n * 10**i for i in range(4) for n in (1, 2, 5)} | {
    25,
    30,
    250,
    300,
    400,
    600,
    1200,
    2500,
    3000,
    6000,
}  # 常用的
ZH = r"第 \d+ 塊"
BAD = re.compile(r"""[<>/\\:;?*|,=`"']+""")  # 圖紙的名稱不能有這些字


def nice(r):
    """這個比例是不是人選的：1:50、1:1200，英制的 1:48 也算。只看前幾位數，所以什麼單位都可以。AutoCAD 自己塞滿全圖的，比例是零頭。"""
    if not r or r <= 0:
        return False
    m = r / 10 ** math.floor(math.log10(r) + 1e-9)
    return any(
        abs(m / q - 1) < 0.002 for q in (1, 1.2, 1.25, 1.5, 1.92, 2, 2.4, 2.5, 3, 3.84, 4, 4.8, 5, 6, 7.5, 8, 9.6, 10)
    )


def used(others, scales):
    """這張圖紙有沒有人用：有視埠以外的東西，或有一個視埠的比例是人選的。"""
    return bool(others) or any(map(nice, scales))


def guess(w, h, texts=(), heights=(), framed=True, inch=False):
    """框多大（公尺）、裡面寫什麼、字多高（公尺）→ {"paper": "A3", "size": [420, 297], "scale": 200, "sure": 比例靠不靠得住}。
    對得上 A 系列（inch 是美國的紙）的紙邊或圖框線、比例又是整數的才算；圖上有寫比例的優先。都對不上，比例照字高猜，紙開成剛好放得下。"""
    paper, nice_, often = (INCH, INCHES, set(INCHES)) if inch else (PAPER, NICE, OFTEN)
    said = {
        int(n)
        for t in texts
        for n in re.findall(r"(?<![\d.])1\s*[:/∕]\s*(\d{1,5})(?![\d.])", unicodedata.normalize("NFKC", t))
    }
    if inch:  # 1"=20' 是 1:240
        said = {
            12 * int(n)
            for t in texts
            for n in re.findall(r"""(?<![\d/])1\s*(?:"|''|in\w*)\s*=\s*(\d{1,3})\s*['f]""", t, re.I)
        }
    tall = float(np.median(heights)) * 1000 if len(heights) else 0  # 圖上最多的字，印出來多半是 2.5～3 公釐
    L, S = max(w, h) * 1000, min(w, h) * 1000
    got = []
    for name, (a, b) in paper.items() if framed else ():
        for n in nice_:
            x, y = a - L / n, b - S / n
            t = tall / n
            edge = abs(x) < 0.008 * a and abs(y) < 0.008 * b and (not t or 1 < t < 9)  # 框就是紙邊
            line = 4 <= x <= 65 and 4 <= y <= 45 and x > y - 12 and 1.5 < t < 6  # 框是圖框線，離紙邊幾公釐到幾公分
            if edge or line and (n in said or n in often):
                got.append(
                    (3 * (n in said) + edge + 0.5 * (n in often) - (abs(math.log2(t / 2.8)) if t else 1), name, n)
                )
    if got:
        q, name, n = max(got)
        size = paper[name] if w >= h else paper[name][::-1]
        sure = n in said or all(q - x[0] > 0.5 for x in got if x[2] != n)  # A3 1:200 和 A1 1:100 一樣大，看字高分
        return {"paper": name, "size": list(size), "scale": n, "sure": sure}
    far = lambda n: abs(math.log2(tall / n / 2.8)) if tall else n
    ok = [n for n in said if tall and far(n) < 1.4 and L / n < 1500]
    n = min(ok, key=far) if ok else min((n for n in nice_ if L / n <= 1169), key=far, default=max(nice_))
    return {"paper": "", "size": [round(w * 1000 / n + 20), round(h * 1000 / n + 20)], "scale": n, "sure": len(ok) == 1}


def find(path):
    """模型空間裡的每一張：[{name, box, size, scale, sure, paper, title}]。用的是讀圖的索引，讀過就很快。"""
    from index import Index

    I = Index.open(path)
    return [
        {
            **s,
            "k": I.meta["k"],
            "name": f"{s['name']} {BAD.sub(' ', (s['title'] or [''])[0])[:24]}".strip(),
        }
        for s in I.meta["sheets"]
        if s["space"] == "Model"
    ]


def idle(path):
    """空的圖紙：有圖框，視埠卻什麼都沒照到。多半是拿舊圖來改，圖畫在模型空間，圖紙忘了刪。"""
    from index import Index

    return Index.open(path).meta.get("idle", []) if path else []


def names(path):
    """這個檔有哪幾張，照順序：有人用的圖紙，加上模型空間裡的圖框。"""
    from index import Index

    paper = [s["name"] for s in Index.open(path).meta["sheets"] if s["space"] != "Model"]
    return paper + [p["name"] for p in find(path)]


def short(n):
    """圖名的頭：「D-01 平面圖」是 D-01，「第 3 塊 一層平面圖」是「第 3 塊」。"""
    return m[0].strip() if (m := re.match(rf"{ZH}|[A-Za-z]{{0,4}}[-.]?\d\S*(?=\s)", n)) else n


def open_tables(doc):
    """AutoCAD 的表格物件自己帶著一份畫好的圖塊。換成插入那個圖塊，編號不變，後面每一種檢查就都看得到裡面的字和線。只在記憶體裡。"""
    for lay in [*doc.layouts, *(b for b in doc.blocks if not b.is_any_layout)]:
        for e in [e for e in lay if e.dxftype() == "ACAD_TABLE"]:
            name = e.get_block_name() if hasattr(e, "get_block_name") else ""
            if name not in doc.blocks:
                continue
            h, at, look = e.dxf.handle, e.get_insert_location(), {"layer": e.dxf.get("layer", "0")}
            lay.unlink_entity(e)
            doc.entitydb.discard(e)
            doc.entitydb.reset_handle(lay.add_blockref(name, at, dxfattribs=look), h)


def lay_out(doc, path=None, got=None, drop=True):
    """在記憶體裡排好。回傳 {圖名: 那一張}，只有圖框在模型空間的；都排好圖紙的回傳 {}。沒有人用的圖紙拿掉（drop）。"""
    open_tables(doc)
    names = [n for n in doc.layout_names_in_taborder() if n != "Model"]
    keep, empty = [], idle(path)
    for n in names:
        if n in empty:
            continue
        lay = doc.paperspace(n)
        metric(lay)
        V = [v.dxf for v in lay.query("VIEWPORT") if v.dxf.id != 1 and v.dxf.view_height]
        if used(any(e.dxftype() != "VIEWPORT" for e in lay), [v.view_height / v.height for v in V if v.height]):
            keep.append(n)
    got = add(doc, find(path) if got is None else got)
    if drop and (got or keep):
        [doc.layouts.delete(n) for n in names if n not in keep]
    return got


def add(doc, got):
    """每個圖框排一張圖紙，別的都不動。"""
    for p in got:
        (w, h), k = p["size"], 1000 * p["k"] / p["scale"]
        x0, y0, x1, y1 = p["box"]
        lay = doc.layouts.new(p["name"])
        lay.page_setup(size=(w, h), margins=(0, 0, 0, 0), units="mm")
        lay.add_viewport((w / 2, h / 2), (w, h), ((x0 + x1) / 2, (y0 + y1) / 2), h / k)
    return {p["name"]: p for p in got}


def back(doc, got):
    """畫在這些圖紙上的東西搬回模型空間，圖紙拿掉。要存檔之前用。"""
    from ezdxf.math import Matrix44

    m = doc.modelspace()
    for n, p in got.items():
        (w, h), k = p["size"], 1000 * p["k"] / p["scale"]
        x0, y0, x1, y1 = p["box"]
        M = Matrix44.translate(-w / 2, -h / 2, 0) @ Matrix44.scale(1 / k)
        M @= Matrix44.translate((x0 + x1) / 2, (y0 + y1) / 2, 0)
        lay = doc.paperspace(n)
        for e in [e for e in lay if e.dxftype() != "VIEWPORT"]:
            e.transform(M)
            lay.move_to_layout(e, m)
        doc.layouts.delete(n)


def mm(d):
    """圖紙上的一個單位是幾公釐。用英制範本開的圖，圖紙是一格一英吋。"""
    a, b = d.get("scale_numerator", 1), d.get("scale_denominator", 1)
    fixed = d.get("plot_type", 5) == 5 and d.get("standard_scale_type", 16) != 0 and a > 0 and b > 0  # 不是「塞滿紙」
    return (25.4 if d.get("plot_paper_units", 1) == 0 else 1) * (a / b if fixed else 1)


def paper(d):
    """一張紙在圖紙坐標裡的位置：(左, 下, 寬, 高)，公釐。0,0 是印表機印得到的範圍的左下角，不是紙角；轉了 90 度出圖的，邊界也跟著轉。"""
    w, h, turn = d.paper_width, d.paper_height, d.get("plot_rotation", 0)
    l, b, r, t = (d.get(f"{k}_margin", 0) for k in ("left", "bottom", "right", "top"))
    x, y = {1: (b, r), 2: (r, t), 3: (t, l)}.get(turn, (l, b))
    w, h = (h, w) if turn in (1, 3) else (w, h)
    return (-x, -y, w, h) if w > 10 else (0, 0, 420, 297)


def metric(lay):
    """圖紙一格不是一公釐的，換成公釐，後面算字高、比例才不會錯。只在記憶體裡。"""
    k = mm(lay.dxf)
    if abs(k - 1) < 1e-6:
        return
    from ezdxf.math import Matrix44

    M = Matrix44.scale(k)
    for e in lay:
        d = e.dxf
        if e.dxftype() == "VIEWPORT":
            d.center, d.width, d.height = M.transform(d.center), d.width * k, d.height * k
            continue
        try:
            e.transform(M)
        except Exception:  # 不認得的物件搬不了，後面會說看不懂
            pass
