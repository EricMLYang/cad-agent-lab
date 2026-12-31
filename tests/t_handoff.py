"""交接檢查和審圖頁：碰到不認得的物件不能當掉；字被視埠切到要報；現在最好的兩套圖每一項都要是 0；審圖頁不能漏掉物件。"""

import json, sys, tempfile, ezdxf
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
from handoff_check import check, told
import domain, number_check, review_page

T = Path(tempfile.mkdtemp())
ok = n = 0


def want(name, cond, show=""):
    global ok, n
    n += 1
    ok += bool(cond)
    print("OK " if cond else "錯 ", name, show)


def swc(f, picked=True):
    """水保的格式檢查是領域包 tw-soil-water 自己帶的：（要改的, 看一下的）。"""
    D, S = domain.load(["tw-soil-water"]), number_check.Sheet(f)
    D.picked = picked
    S.D, count, bad = D, number_check.Tally(), []
    [bad.extend(fn(S, [], count)) for name, fn in D.checks() if name.startswith("checks.py")]
    return bad, count.odd


D = R / "cases/03_detention/opus56_r2/output.dxf"
d = ezdxf.readfile(D)
own = d.modelspace().layout_key
t = D.read_text(encoding="utf-8")
i = t.index("  2\nENTITIES\n") + 13  # 塞三條 Civil 3D 管線和一個代理物件
ent = lambda name, h, sub: f"  0\n{name}\n  5\n{h}\n330\n{own}\n100\nAcDbEntity\n  8\nC-PIPE\n100\n{sub}\n"
(T / "a.dxf").write_text(
    t[:i]
    + "".join(ent("AECC_PIPE", f"FFFF{k:02X}", "AeccDbPipe") for k in range(3))
    + ent("ACAD_PROXY_ENTITY", "FFFFA0", "AcDbProxyEntity\n 90\n498\n 91\n500\n 70\n0")
    + t[i:],
    encoding="utf-8",
)
r = check(T / "a.dxf")
want(
    "不認得的物件：不當掉，列出幾個",
    r["unknown_entities"] == {"AECC_PIPE": 3, "ACAD_PROXY_ENTITY": 1},
    r["unknown_entities"],
)
v = next(v for v in d.paperspace(d.layout_names_in_taborder()[1]).query("VIEWPORT") if v.dxf.id != 1)
c = v.dxf.view_center_point
v.dxf.view_center_point = (c[0] + 8, c[1])
d.saveas(T / "b.dxf")
r = check(T / "b.dxf")
want(
    "視埠往右移 8 m：有字被切到，也有字整個看不到",
    r["text_cut"] > 0 and r["text_hidden"] > 0,
    (r["text_cut"], r["text_hidden"]),
)
for c in ("02_channel/opus56_r2", "03_detention/opus56_r2", "04_site_drainage/opus56"):
    r = check(R / f"cases/{c}/output.dxf")
    bad = {
        k: r[k]
        for k in (
            "audit_errors",
            "undefined_layers",
            "on_layer_0",
            "not_bylayer_color",
            "dims_typed_over",
            "text_below_2mm",
            "text_overlaps",
            "text_cut",
            "text_hidden",
            "text_struck",
            "lines_behind",
            "lines_masked",
            "text_upside_down",
            "lines_cut",
            "current_styles",
            "plot_setup",
        )
        if r[k]
    }
    want(f"{c} 現在的版本每一項都是 0", not bad, bad)
d = ezdxf.readfile(D)
d.header["$DIMSTYLE"] = "ISO-25"
d.header["$TEXTSTYLE"] = "Standard"
d.layers.get("排水設施").color = 150
l = d.paperspace(d.layout_names_in_taborder()[1])
l.dxf.current_style_sheet = ""
d.saveas(T / "c.dxf")
r = check(T / "c.dxf")
want(
    "樣式指錯、溝的顏色不對、沒設出圖型式：都要報",
    len(r["current_styles"]) == 2
    and len(r["plot_setup"]) == 1
    and len(w := swc(T / "c.dxf")[0]) == 1
    and "150" in w[0],
    (r["current_styles"], r["plot_setup"], w),
)
d = ezdxf.readfile(D)
style = d.modelspace().query("TEXT").first.dxf.style
d.header["$CLAYER"], d.header["$TEXTSTYLE"] = "", style.swapcase()
d.saveas(T / "空白.dxf")
q = check(T / "空白.dxf")["current_styles"]
want("檔頭沒寫目前圖層、字型名稱只差大小寫：CAD 都認得，不報", style.swapcase() != style and not q, q)
d.header["$TEXTSTYLE"] = ""
d.saveas(T / "空白.dxf")
q = check(T / "空白.dxf")["current_styles"]
want("檔頭沒寫字型，CAD 會用 Standard，跟圖上不一樣還是要報", len(q) == 1 and style in q[0], q)
w = swc(R / "cases/03_detention/opus56/output.dxf")[0]
want(
    "第一版圖名拆成兩行，水保格式照樣查得到；缺的圖層併成一句，每一句都說是送件要的",
    all(x.startswith("送件：") for x in w)
    and any(all(k in x for k in ("計畫範圍", "排水設施", "滯洪沉砂池")) for x in w)
    and any("TWD97" in x for x in w),
    w,
)
d = ezdxf.readfile(D)
q = list(d.modelspace().query("DIMENSION"))
q[0].dxf.text = "3.50"
q[1].dxf.text = "H"
q[2].dxf.text = "<> (淨寬)"
d.saveas(T / "d.dxf")
want("手打的尺寸數字要報，代號 H 和「量到的數字加說明」不報", check(T / "d.dxf")["dims_typed_over"] == 1)
r = check(R / "cases/02_channel/opus56_r2/output.dxf")
o = R / "cases/02_channel/opus56_r2/output.dxf"
want("沒有人選水保、圖名也不像，就不查", swc(o, picked=False) == ([], []))
want("選了水保就要對，圖名寫得不一樣也不能默默跳過", any("39 種圖" in x for x in swc(o)[1]), swc(o))
bad, odd = swc(D)
want(
    "水保案的圖名不是統一圖名：提醒，每一張都列",
    not bad and all(f"D-0{i}" in odd[0] for i in (1, 2, 3, 4, 5, 6)),
    (bad, odd),
)
want(
    "一種都對不上：也說格式要哪些圖，不會因為圖名不一樣就不查",
    len(odd) == 2 and "對得上圖名的有 0 種" in odd[1] and "排水系統配置圖" in odd[1],
    odd,
)
d = ezdxf.readfile(D)
[d.layouts.delete(n) for n in d.layout_names_in_taborder()[5:]]
for a, b in zip(
    d.layout_names_in_taborder()[1:],
    ("D-01 水土保持設施配置圖", "D-02 永久性滯洪池設計圖", "D-03 永久性沉砂池設計圖", "D-04 排水系統設計圖"),
):
    d.layouts.rename(a, b)
d.saveas(T / "e.dxf")
r, odd = swc(T / "e.dxf")
want(
    "改成統一圖名就不報；設計圖裡有 1:300 的縱斷面，比規定的 1/200 小，要報",
    len(r) == 1 and "D-04" in r[0] and "1:300" in r[0] and not any("圖名要改" in x for x in odd),
    r,
)
data, warn = review_page.build(
    D, json.loads((D.parent / "review.json").read_text(encoding="utf-8")), need=D.parents[1] / "input"
)
lost = [c for c in data["checks"] if not c[0] and "視埠外" not in c[1]]
want("審圖頁沒有漏掉物件，題目引用的字都在圖上", not lost and all(w.startswith("要看一下") for w in warn), (lost, warn))
import math
from ezdxf.math import Vec2
from ezdxf.render import mleader


def leaders(rot):
    """一條牆線和六條引線，整張圖斜 rot 度、視埠轉回來。"""
    d = ezdxf.new("R2018")
    d.header["$INSUNITS"] = 6
    d.styles.new("TC", dxfattribs={"font": "msjh.ttc"})
    m = d.modelspace()
    a = math.radians(rot)
    at = lambda x, y: Vec2(250000 + x * math.cos(a) - y * math.sin(a), 2650000 + x * math.sin(a) + y * math.cos(a))
    m.add_line(at(0, 10), at(40, 10), dxfattribs={"layer": "WALL"})
    for t, p, q in (
        ("沿著線", (5, 10), (7, 10)),
        ("反方向", (20, 10), (17, 10.01)),
        ("差一點點", (25, 10.03), (27, 10.03)),
        ("斜著離開", (30, 10), (31.5, 11)),
        ("平行但離得開", (33, 10.15), (35, 10.15)),
        ("別的地方", (10, 5), (12, 5)),
    ):
        g = 1 if q[0] > p[0] else -1
        e = m.add_multileader_mtext("Standard")
        e.set_content(t, style="TC", char_height=0.25)
        e.set_arrow_properties(size=0.18)
        e.set_connection_properties(landing_gap=0.08, dogleg_length=0.2)
        e.add_leader_line(mleader.ConnectionSide.left if g > 0 else mleader.ConnectionSide.right, [at(*p)])
        e.build(insert=at(q[0] + 0.28 * g, q[1] + 0.125), rotation=rot)
    c = at(20, 10)
    v = d.paperspace("Layout1").add_viewport(
        center=(210, 150),
        size=(400, 200),
        view_center_point=(c.x * math.cos(a) + c.y * math.sin(a), c.y * math.cos(a) - c.x * math.sin(a)),
        view_height=20,
    )
    v.dxf.view_twist_angle = -rot % 360
    d.saveas(T / "l.dxf")
    return sorted(t for _, t, *_ in check(T / "l.dxf")["lines_leader_hidden_examples"])


q = [leaders(0), leaders(23)]
want(
    "引線疊在別的線上要報；斜著離開、平行但離開 1.5 mm 的不報；斜的基地也一樣",
    q[0] == q[1] == sorted(["沿著線", "反方向", "差一點點"]),
    q,
)
# 行距「至少」遇到中文，真的 CAD 會撐開，最後一行就壓到下面的字；「固定」不會
from kit import Drawing
import xrefs


def rows(style):
    D = Drawing("測試工程", unit="公尺", date="2026-12-28")
    s = D.sheet("D-01", "平面圖", "1:100")
    D.view(s, (12, 60, 300, 200), (15, 10), 100, "平面")
    e = s.add_mtext(
        "第一行\\P第二行\\P第三行\\P第四行\\P第五行",
        dxfattribs={"char_height": 3, "insert": (100, 250), "attachment_point": 1, "layer": "G-TEXT", "style": "TC"},
    )
    e.dxf.line_spacing_style = style
    s.add_text(
        "下面的標題",
        height=3,
        dxfattribs={"insert": (100, 250 - 3 * (1 + 4 * 5 / 3) - 4.1), "layer": "G-TEXT", "style": "TC"},
    )
    D.save(T / "r.dxf")
    return [x for x in check(T / "r.dxf")["text_overlap_examples"] if "下面的標題" in str(x)]


a, b = rows(1), rows(2)
want("行距「至少」會撐開、壓到下面的字要報；「固定」的不報", len(a) == 1 and not b, (a, b))


def over(mask):
    """底圖上有一個高程數字，我們的字壓在上面。"""
    B = ezdxf.new("R2018")
    B.header["$INSUNITS"] = 6
    B.modelspace().add_text("23.45", height=0.3, dxfattribs={"insert": (15, 10)})
    B.saveas(T / "base_x.dxf")
    D = Drawing("測試工程", unit="公尺", date="2026-12-28")
    s = D.sheet("D-01", "平面圖", "1:100")
    D.view(s, (12, 60, 300, 200), (15, 10), 100, "平面")
    xrefs.attach(D.doc, "BASE", "base_x.dwg")
    e = D.msp.add_mtext(
        "沉砂池", dxfattribs={"char_height": 0.3, "insert": (15.1, 10.3), "attachment_point": 1, "layer": "G-TEXT"}
    )
    mask and e.set_bg_color("canvas", 1.2)
    D.save(T / "o.dxf")
    return check(T / "o.dxf")["text_over_base"]


q = over(False), over(True)
want("壓到底圖的字要報；有遮罩蓋住的不報", q == (1, 0), q)


# ---- 標註印的數字跟量到的不一樣 ----
import handoff_check as H
from ezdxf.math import xround
from ezdxf.render import dim_base


def dim(w, move=None, **style):
    """畫一個寬 w 的標註；move：畫好以後點被搬到這裡，畫面沒更新。"""
    d = ezdxf.new("R2018", setup=True)
    d.dimstyles.duplicate_entry("EZDXF", "事務所")
    [d.dimstyles.get("事務所").dxf.set(k, v) for k, v in ({"dimdec": 2, "dimrnd": 0, "dimlfac": 1} | style).items()]
    e = d.modelspace().add_linear_dim((0, 1), (0, 0), (w, 0), dimstyle="事務所").render().dimension
    if move:
        e.dxf.defpoint3 = (move, 0)
    return H.stale(e)


want("點搬過、畫面沒更新的要報", dim(1.05, 1.15) and dim(1.05, 1.15)[1] == 1.15, dim(1.05, 1.15))
fixed = dim_base.xround
dim_base.xround = xround  # ezdxf 原本的毛病：DIMRND = 0 取成整數
q = dim(1.05)
dim_base.xround = fixed
want("1.05 印成 1 的要報", q and q[0] == "1" and q[1] == 1.05, q)
q = [
    dim(1),
    dim(1.05),
    dim(1.15, dimrnd=0.5),
    dim(1.15, dimlfac=1000),
    dim(1.15, dimpost="約<> m"),
    dim(1.15, dimdsep=44),
]
want("1.00 印成 1、取到 0.5、換成 mm、加前後綴、小數點用逗號，都不報", q == [None] * 6, q)

# 有底色的字會把後面的線蓋掉：別人的引線從字後面穿過去、地界線被說明蓋掉一段，都要報。
# 地界中間寫一行尺寸本來就是那樣畫；引線離字遠遠的、線畫在字上面的（歸「被線穿過」），不算


def masked(name, bound, tip, label="甲井\\P地面 24.20\\P溝底 23.80"):
    k = Drawing("測試工程", unit="公尺", date="2026-12-30")
    s = k.sheet("T-01", "遮罩", "1:100")
    v = k.view(s, (12, 60, 300, 200), (15, 10), 100, "平面")
    k.pl([(2, bound), (28, bound)], "C-BNDY")
    k.box(24, 4, 26, 6, "C-DRAN")
    v.note("放流井\n孔口 φ12 cm", tip, at=(6, 16))
    v.settle()
    v.label(label, (14, 10), 2.5)
    k.save(T / f"{name}.dxf")
    r = check(T / f"{name}.dxf")
    return r["lines_behind"], r["lines_masked"], r["lines_behind_examples"], r["lines_masked_examples"]


q = masked("穿過", 2.5, (24, 4))
want(
    "引線從別的字後面穿過：說得出是哪一條、穿過誰",
    q[:2] == (1, 0) and "放流井" in q[2][0][1] and "甲井" in q[2][0][2],
    q,
)
q = masked("蓋住", 10.1, (10, 14))
want("說明蓋掉一段地界線：說得出蓋掉多長", q[:2] == (0, 1) and 10 < q[3][0][2] < 40, q)
q = masked("沒事", 2.5, (10, 14)), masked("寫在線上", 10.0, (10, 14), "L=26.00 m")
want("字和線各在各的位置、地界中間寫一行長度：都不報", all(x[:2] == (0, 0) for x in q), q)

# 微軟正黑體沒有「≥」：可能印成方框，要請人看一下；在 CAD 裡打的、那個字自己換過字型的，不算
k = Drawing("測試工程", unit="公尺", date="2026-12-31")
v = k.view(k.sheet("T-01", "字型", "1:100"), (12, 60, 300, 200), (15, 10), 100, "平面")
v.label("覆土 ≥ 1.0 m", (6, 14), 2.5)
v.label("淨寬 ≧ 0.9 m", (6, 10), 2.5)
v.label("坡度 QQ 2%", (6, 6), 2.5)
k.save(T / "字型.dxf")
d = ezdxf.readfile(T / "字型.dxf")
for e in d.modelspace().query("MTEXT"):
    e.text = e.text.replace("QQ", "{\\fArial|b0|i0|c0|p34;≥}")
d.saveas(T / "字型.dxf")
r = check(T / "字型.dxf")
s = [(a, b) for a, b in told(r) if "字型裡沒有" in b]
want("字型裡沒有的字：說得出是哪一句、改打什麼；換過字型的不算", r["text_lacking"] == 1 and s[0][0] is None and "覆土 ≥ 1.0 m" in s[0][1] and "改打「≧」" in s[0][1], (r["text_lacking_examples"], s))  # fmt: skip
print(f"{ok}/{n}")
