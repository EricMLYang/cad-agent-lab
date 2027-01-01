"""轉圖程式的測試：已知的虛線、線寬和文字遮罩，從 PNG 量回來。1:100 的視埠，模型單位公尺，A3。"""

import re, sys, tempfile, ezdxf, numpy as np
import tidy  # 暫存的東西跑完自己收
from pathlib import Path
from PIL import Image
from ezdxf.math import Vec2
from ezdxf.render import mleader

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import preview as pv

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp())
DPI = 600
mm = DPI / 25.4


def make(ps, lt):
    d = ezdxf.new("R2018", setup=True)
    d.header["$PSLTSCALE"] = ps
    d.header["$LTSCALE"] = lt
    d.header["$INSUNITS"] = 6
    d.linetypes.add("D2", pattern=[3.0, 2.0, -1.0])
    m = d.modelspace()
    p = d.layouts.get("Layout1")
    p.page_setup((420, 297), margins=(0, 0, 0, 0), units="mm")
    [p.delete_entity(v) for v in list(p.query("VIEWPORT")) if v.dxf.id != 1]
    p.add_viewport(center=(210, 148.5), size=(400, 280), view_center_point=(20, 14), view_height=28)
    m.add_line((2, 20), (38, 20), dxfattribs={"linetype": "D2", "lineweight": 25})  # 紙上 y = 148.5 + 60 = 208.5
    for i, w in enumerate((13, 18, 25, 35, 50, 100)):
        p.add_line((30, 40 + 12 * i), (390, 40 + 12 * i), dxfattribs={"lineweight": w})
    p.add_line((30, 250), (390, 250), dxfattribs={"linetype": "D2", "lineweight": 25})
    f = T / f"t{ps}{lt}.dxf"
    d.saveas(f)
    return f


def runs(row):
    r = np.flatnonzero(np.diff(np.concatenate([[0], row.astype(int), [0]])))
    return (r[1::2] - r[::2]) / mm, (r[2::2] - r[1:-1:2]) / mm


ok = n = 0
pool = tidy.pool(5)
shot = lambda f, dpi=150, **k: pool.submit(pv.render, f, T / f"out_{f.stem}", dpi, **k)  # 先全部送去轉，再一張一張量
CASES = ((1, 1, (2, 1)), (0, 0.1, (2, 1)), (0, 0.2, (4, 2)), (1, 2, (4, 2)))
big = [shot(make(ps, lt), DPI) for ps, lt, _ in CASES]
(T / "p").mkdir()
old = T / "p" / "01_C-01_平面圖.pdf"  # 他以前用 --pdf-each 留下來的，只要合成一份的時候不能動到
old.write_bytes(b"old")
pdf = pool.submit(pv.render, R / "cases/02_channel/opus56_r2/output.dxf", T / "p", dpi=30, pdf=True)


def block(how, nest=False):
    """圖塊所在的圖層：凍結（整張圖，或只在這個視埠）整塊看不到；只是關閉，塊裡別層的線還在。巢狀的也一樣。"""
    d = ezdxf.new("R2018", setup=True)
    d.header["$INSUNITS"] = 6
    F = d.layers.add("F")
    d.layers.add("L")
    d.blocks.new("B").add_line((0, 0), (30, 0), dxfattribs={"layer": "L", "lineweight": 100})
    d.blocks.new("OUT").add_blockref("B", (0, 0), dxfattribs={"layer": "F"})
    d.modelspace().add_blockref("OUT" if nest else "B", (5, 14), dxfattribs={"layer": "0" if nest else "F"})
    p = d.layouts.get("Layout1")
    p.page_setup((420, 297), margins=(0, 0, 0, 0), units="mm")
    [p.delete_entity(v) for v in list(p.query("VIEWPORT")) if v.dxf.id != 1]
    v = p.add_viewport(center=(210, 148.5), size=(400, 280), view_center_point=(20, 14), view_height=28)
    {"視埠凍結": lambda: setattr(v, "frozen_layers", ["F"]), "整張凍結": F.freeze, "關閉": F.off, "開著": lambda: 0}[
        how
    ]()
    f = T / f"b_{how}{int(nest)}.dxf"
    d.saveas(f)
    return shot(f, 100)


BLOCKS = (("開著", 0, True), ("關閉", 0, True), ("視埠凍結", 0, False), ("整張凍結", 0, False), ("視埠凍結", 1, False))
small = [block(h, q) for h, q, _ in BLOCKS]
for (ps, lt, want), job in zip(CASES, big):  # 紙上固定長度；或跟著圖的比例：0.1 公尺的倍率在 1:100 是 1 mm
    g = np.asarray(Image.open(job.result()[0]).convert("RGB")).min(axis=2) / 255.0
    H = g.shape[0]
    at = lambda y: g[int(round(H - y * mm)) - 1 : int(round(H - y * mm)) + 2].min(axis=0) < 0.5
    a, b = runs(at(208.5))
    good = len(a) > 5 and abs(np.median(a) - want[0]) < 0.15 and abs(np.median(b) - want[1]) < 0.15
    n += 1
    ok += good
    print(
        "OK " if good else "錯 ",
        f"PSLTSCALE {ps} LTSCALE {lt}：視埠裡的虛線",
        f"畫 {np.median(a):.2f} 空 {np.median(b) if len(b) else 0:.2f} mm，應該 {want}，共 {len(a)} 段",
    )
    if ps == 1 and lt == 1:
        for i, w in enumerate((13, 18, 25, 35, 50, 100)):
            y = 40 + 12 * i
            c = 1 - g[int(H - (y + 3) * mm) : int(H - (y - 3) * mm), int(200 * mm)]
            got = c.sum() / c.max() / mm
            good = abs(got - w / 100) < 0.04
            n += 1
            ok += good
            print("OK " if good else "錯 ", f"線寬 {w / 100} mm，量到 {got:.3f} mm")

# 遮罩：四種字各有一條黑線穿過，量線在字中間那一段還看不看得到
d = ezdxf.new("R2018", setup=True)
d.header["$INSUNITS"] = 6
m = d.modelspace()
p = d.layouts.get("Layout1")
p.page_setup((420, 297), margins=(0, 0, 0, 0), units="mm")
[p.delete_entity(v) for v in list(p.query("VIEWPORT")) if v.dxf.id != 1]
p.add_viewport(center=(210, 148.5), size=(400, 280), view_center_point=(20, 14), view_height=28)
BG = dict(bg_fill=3, box_fill_scale=1.3, bg_fill_color=7)
W = "一一一一一一"
text = lambda y, **k: m.add_mtext(W, dxfattribs={"char_height": 1, "insert": (10, y), "attachment_point": 4, **k})
line = lambda y: m.add_line((5, y), (25, y), dxfattribs={"lineweight": 50})
line(24)
text(24.6, **BG)
line(20)
text(20.6)
text(16.6, **BG)
line(16)
line(12)
q = m.add_multileader_mtext("Standard")
q.set_content(W, char_height=1)
q.add_leader_line(mleader.ConnectionSide.left, [Vec2(3, 5)])
q.build(insert=Vec2(10, 12.6))
c = q.multileader.context.mtext
c.has_bg_fill = c.use_window_bg_color = 1
c.bg_scale_factor = 1.3
s = d.dimstyles.duplicate_entry("Standard", "S")
s.dxf.dimtxt, s.dxf.dimasz, s.dxf.dimexe, s.dxf.dimtad, s.dxf.dimtfill, s.dxf.dimscale = 1, 0.5, 0.3, 1, 1, 1
m.add_line((20, 2), (20, 8), dxfattribs={"lineweight": 50})
m.add_linear_dim(base=(10, 4), p1=(10, 7), p2=(30, 7), dimstyle="S").render()
d.saveas(T / "m.dxf")
im = Image.open(pv.render(T / "m.dxf", T / "m")[0]).convert("L")
z = im.width / 420
dark = lambda x, y: (
    min(
        im.getpixel((round((x * 10 + 10) * z) + i, round((297 - (y * 10 + 8.5)) * z) + j))
        for i in (-1, 0, 1)
        for j in (-1, 0, 1)
    )
    < 100
)
for name, got in (
    ("有遮罩，線先畫：蓋掉", not dark(13.33, 24) and dark(7, 24)),
    ("沒有遮罩：線還在", dark(13.33, 20)),
    ("有遮罩，線後畫：蓋不住", dark(13.33, 16)),
    ("引線的字有遮罩：蓋掉", not dark(13.33, 12) and dark(22, 12)),
    ("尺寸數字有遮罩：蓋掉", not dark(20, 4.8) and dark(20, 7.5)),
):
    n += 1
    ok += got
    print("OK " if got else "錯 ", name)
for (how, nest, want), job in zip(BLOCKS, small):
    im = Image.open(job.result()[0]).convert("L")
    c = im.height // 2
    good = (min(im.getpixel((im.width // 2, c + i)) for i in range(-3, 4)) < 128) is want
    n += 1
    ok += good
    print("OK " if good else "錯 ", f"圖塊的圖層{how}{'（巢狀）' if nest else ''}：{'看得到' if want else '看不到'}")
# 整套 PDF：一個檔，頁數跟圖紙一樣，每頁都是 A3 實際大小
b = Path(pdf.result()[-1]).read_bytes()
box = [tuple(map(float, x)) for x in re.findall(rb"/MediaBox \[ 0 0 ([\d.]+) ([\d.]+) \]", b)]
got = len(box) == 3 and all(abs(w / 72 * 25.4 - 420) < 0.1 and abs(h / 72 * 25.4 - 297) < 0.1 for w, h in box)
n += 1
ok += got
print("OK " if got else "錯 ", "PDF 三頁都是 A3", box[:1])
# 整套 PDF 是一張一張分開畫、最後接起來的：頁的順序、每頁的圖名要對，中間的單頁檔要收掉；要單頁的就留著
import json, matplotlib.axes
from pypdf import PdfReader

F = R / "cases/02_channel/opus56_r2/output.dxf"
L = [l for l in ezdxf.readfile(F).layout_names_in_taborder() if l != "Model"]
q = PdfReader(pdf.result()[-1])
both = [Path(f).name for f in pv.render(F, T / "each", dpi=30, pdf=True, each=True)]
got = (
    json.loads(q.metadata["/Keywords"])["sheets"] == L
    and [p.get_contents().get_data() for p in q.pages]
    == [PdfReader(f).pages[0].get_contents().get_data() for f in sorted((T / "each").glob("0*.pdf"))]
    and sorted(x.suffix for x in (T / "p").iterdir()) == [".pdf", ".pdf", ".png", ".png", ".png"]
    and old.read_bytes() == b"old"
    and old.name in [x.name for x in (T / "each").iterdir()]
    and [x.rpartition(".")[2] for x in both] == ["png", "pdf"] * 3 + ["pdf"]
    and len([*(T / "each").iterdir()]) == 7
)
n += 1
ok += got
print(
    "OK " if got else "錯 ",
    "整套 PDF：每頁是哪一張寫得對，單頁的有要才留，以前留的同名檔不動",
    "" if got else (q.metadata, both),
)
# matplotlib 每加一筆就重算範圍，很慢，我們把那幾個函式關掉。它 3.11 改過名字，關到不存在的名字不會有人說
a = {k for k in dir(matplotlib.axes.Axes) if re.fullmatch(r"_update_\w+_lim(its)?|update_datalim", k)}
got = a == set(pv.LIMITS) and len(a) >= 3
n += 1
ok += got
print("OK " if got else "錯 ", "matplotlib 重算範圍的函式都關到了", "" if got else (a, pv.LIMITS))
# 視埠只畫框得到的：先估每個物件最遠畫到哪。估得太小，圖上就會少東西，所以一定要包得住真的範圍
import random
import ezdxf_fix
from ezdxf import bbox

g = random.Random(5)
d = ezdxf.new("R2018", setup=True)
m = d.modelspace()


def stuff(s, k):
    at = lambda: (g.uniform(-50, 50), g.uniform(-50, 50))
    for _ in range(k):
        s.add_line(at(), at())
        s.add_circle(at(), g.uniform(1, 20))
        s.add_arc(at(), g.uniform(1, 20), g.uniform(0, 360), g.uniform(0, 360))
        s.add_lwpolyline(
            [(*at(), g.choice((0, 0, 0.4, 1, -2.5))) for _ in range(4)], format="xyb", close=g.random() < 0.5
        )
        s.add_ellipse(at(), major_axis=(g.uniform(1, 20), 3), ratio=0.4)
        s.add_spline([at() for _ in range(4)])
        s.add_hatch().paths.add_polyline_path([at() for _ in range(3)])
        s.add_circle(at(), 5, dxfattribs={"extrusion": (0, 0, -1)})
    return s


stuff(d.blocks.new("內"), 2)
b = stuff(d.blocks.new("外", base_point=(7, -3)), 1)
b.add_blockref("內", (30, 5), dxfattribs={"xscale": -2, "yscale": 0.5, "rotation": 33})
stuff(m, 6)
turn = lambda: {"xscale": g.choice((1, -1, 2.5)), "yscale": g.choice((1, -1, 0.3)), "rotation": g.uniform(0, 360)}
for i in range(30):
    m.add_blockref(g.choice("內外"), (g.uniform(-900, 900), g.uniform(-900, 900)), dxfattribs=turn())
m.add_blockref("內", (0, 0), dxfattribs={"row_count": 2, "column_count": 3, "row_spacing": 90, "column_spacing": 80})
m.add_blockref("外", (40, 40), dxfattribs={"extrusion": (0, 0, -1), "rotation": 20})
d.blocks.new("自己").add_blockref("自己", (1, 1))
m.add_blockref("自己", (0, 0))
small_ = []
for e in m:
    x0, y0, x1, y1 = ezdxf_fix.extent(e)
    if e.dxftype() == "INSERT" and e.dxf.name == "自己":
        got = (x0, x1) == (-np.inf, np.inf)
        continue
    b = bbox.extents([e])
    if not (
        x0 <= b.extmin.x + 1e-6 and y0 <= b.extmin.y + 1e-6 and x1 >= b.extmax.x - 1e-6 and y1 >= b.extmax.y - 1e-6
    ):
        small_.append((e.dxftype(), (x0, y0, x1, y1), b))
got = got and not small_
n += 1
ok += got
print(
    "OK " if got else "錯 ",
    "估每個物件最遠畫到哪：轉過、鏡射、巢狀、排成陣列的圖塊都包得住；圖塊裡放自己的不會跑不完",
    small_[:2],
)
d.blocks.new("字").add_attdef("NO", (1, 1), height=2)
q = m.add_blockref("字", (500, 500))
q.add_attrib("NO", "拉到很遠的屬性", (800, 520))
got = ezdxf_fix.extent(q)[2] > 800
n += 1
ok += got
print("OK " if got else "錯 ", "圖塊的屬性拉到外面，也要算進去")
# 可以同時轉幾張看記憶體，不看檔案大小：DWG 壓縮過，以前拿它的大小算，會一次開太多
was, pv.ram = pv.ram, lambda: 16e9
got = 1 <= pv.most(F) <= 12 and was() > 1e9
pv.ram = lambda: 1e9
got = got and pv.most(F) == 1
pv.ram = was
n += 1
ok += got
print("OK " if got else "錯 ", "同時轉幾張看這台電腦的記憶體，再少也有一張")
# 同一張圖每次轉出來都要一模一樣，不然不能拿畫面證明「別的都沒動」
d = ezdxf.new("R2018", setup=True)
p = d.layouts.get("Layout1")
p.page_setup((420, 297), margins=(0, 0, 0, 0), units="mm")
[p.delete_entity(v) for v in list(p.query("VIEWPORT")) if v.dxf.id != 1]
h = p.add_hatch(color=1)
h.set_pattern_fill("ANSI31", scale=2)
h.paths.add_polyline_path([(50, 50), (200, 50), (200, 150), (50, 150)])
d.saveas(T / "h.dxf")
a, b = (Path(pv.render(T / "h.dxf", T / k, 100)[0]).read_bytes() for k in "ab")
got = a == b and len(a) > 2000
n += 1
ok += got
print("OK " if got else "錯 ", "填充線轉兩次一模一樣")

# 行距「至少」遇到中文，真 CAD 會撐開（量到 1.842 倍字高），「固定」是 1.667 倍。轉圖和審圖頁要一樣，不然字疊到下面的東西看不出來
import review_page

d = ezdxf.new("R2018", setup=True)
p = d.layouts.get("Layout1")
p.page_setup((420, 297), margins=(0, 0, 0, 0), units="mm")
q = {"char_height": 5, "attachment_point": 1}
H = [
    p.add_mtext(
        "國\\P國\\P國\\P國\\P國", dxfattribs=q | {"insert": (50 + 60 * i, 250), "line_spacing_style": s}
    ).dxf.handle
    for i, s in enumerate((1, 2))
]
d.saveas(T / "gap.dxf")
g = review_page.drawn_from(T / "gap.dxf")
box = {g.ents[i][0]: b for i, b in g.views[0][1].items()}
page = [(box[h][3] - box[h][1]) / 100 for h in H]
a = np.asarray(Image.open(pv.render(T / "gap.dxf", T / "gap", 200)[0]).convert("L")) < 128
k = 200 / 25.4
png = [np.ptp(np.flatnonzero(a[:, int((45 + 60 * i) * k) : int((75 + 60 * i) * k)].any(1))) / k for i in (0, 1)]
got = abs(page[0] - page[1] - 4 * 5 * (1.842 - 5 / 3)) < 0.1 and np.allclose(page, png, atol=0.3)
n += 1
ok += got
print("OK " if got else "錯 ", "中文的行距照真 CAD 撐開，審圖頁和轉圖一樣", "" if got else (page, png))

# 減色：灰的、黑的東西很多時，面積小的顏色也要留著原來的樣子
import numpy as np
from PIL import Image
from ezdxf_fix import small

a = np.full((600, 900, 3), 255, np.uint8)
rng = np.random.default_rng(1)
for i in range(400):  # 深淺不一的灰，像整張圖的字和填充
    x, y = rng.integers(0, 880), rng.integers(0, 580)
    a[y : y + 6, x : x + 20] = rng.integers(0, 250)
C = {
    "紅": (255, 0, 0),
    "洋紅": (255, 0, 255),
    "綠": (0, 165, 0),
    "藍": (0, 0, 255),
    "青": (0, 200, 200),
    "橘": (255, 127, 0),
}
for i, c in enumerate(C.values()):
    a[20 + 90 * i, 100:400] = c  # 一條一個點寬的線
z = np.asarray(small(Image.fromarray(a)).convert("RGB")).astype(int)
bad = {
    k: tuple(z[20 + 90 * i, 250]) for i, (k, c) in enumerate(C.items()) if np.abs(z[20 + 90 * i, 250] - c).max() > 40
}
n += 1
ok += not bad
print("錯 " if bad else "OK ", "圖片減到 64 色，細線的顏色沒有跑掉", bad or "")
# 審圖頁同時查圖、畫舊版、畫新版：好幾條線第一次用到同一個字，字型不能只讀到一半
from concurrent.futures import ThreadPoolExecutor
from ezdxf.fonts import fonts
from ezdxf.fonts.ttfonts import TTFontRenderer
from fontTools.ttLib import TTFont

bad, was = [], sys.getswitchinterval()
name = pv.chinese() if hasattr(pv, "chinese") else __import__("ezdxf_fix").chinese()
sys.setswitchinterval(1e-6)
for _ in range(3 if name else 0):
    pen = TTFontRenderer(TTFont(fonts.font_manager.get_ttf_font(name).reader.file.name, fontNumber=0))
    with ThreadPoolExecutor(6) as X:
        for q in [
            X.submit(lambda: [pen.get_glyph_path(c) for c in "排水平面圖縱斷面滯洪池溢流堰陰井"]) for _ in range(6)
        ]:
            if e := q.exception():
                bad.append(repr(e))
sys.setswitchinterval(was)
n += 1
ok += not bad
print("錯 " if bad else "OK ", "好幾條線同時用同一個字型，不會當掉", bad[:2] or "")
print(f"{ok}/{n}")
