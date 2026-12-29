"""套範本的測試：兩份自己編的事務所範本（A3 屬性圖塊；模型空間裡的 A1 散字圖框），畫完只能用範本的圖層、字型和標註樣式，圖簽要填對格。"""

import sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path
import ezdxf
from ezdxf.enums import TextEntityAlignment as TA

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import handoff_check as hc, template as tp
from kit import Drawing

T = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more)


rect = lambda m, x0, y0, x1, y1, **k: m.add_lwpolyline(
    [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs=k
)


def office_a(f):
    """A3 配置，圖簽在下面一條，是有屬性的圖塊；中文圖層；SHX 字型壓成 0.8；標註用斜線。"""
    d = ezdxf.new("R2018")
    d.header["$INSUNITS"] = 4
    d.linetypes.add("HIDDEN", [9.525, 6.35, -3.175])
    d.linetypes.add("CENTER", [50.8, 31.75, -6.35, 6.35, -6.35])
    for n, c, lt, w in (
        ("地界線", 1, "CENTER", 50),
        ("現況", 8, "HIDDEN", 18),
        ("結構粗線", 3, "Continuous", 50),
        ("結構細線", 7, "Continuous", 18),
        ("虛線", 9, "HIDDEN", 18),
        ("排水溝", 5, "Continuous", 35),
        ("排水管", 4, "HIDDEN", 25),
        ("中心線", 6, "CENTER", 13),
        ("水位", 4, "Continuous", 13),
        ("流向", 5, "Continuous", 18),
        ("鋼筋", 1, "Continuous", 35),
        ("填充", 8, "Continuous", 9),
        ("剖面符號", 2, "Continuous", 35),
        ("文字", 7, "Continuous", 18),
        ("標註", 2, "Continuous", 13),
        ("格線", 9, "Continuous", 9),
        ("表格", 8, "Continuous", 13),
        ("圖框", 7, "Continuous", 70),
        ("修正雲形", 1, "Continuous", 35),
        ("視埠", 9, "Continuous", 9),
    ):
        d.layers.add(n, color=c, linetype=lt, lineweight=w)
    d.layers.get("視埠").dxf.plot = 0
    d.styles.add("工程字", font="romans.shx").dxf.bigfont = "chineset.shx"
    d.styles.get("工程字").dxf.width = 0.8
    d.header["$TEXTSTYLE"] = "工程字"
    s = d.dimstyles.duplicate_entry("Standard", "事務所標註").dxf
    s.dimtxt, s.dimasz, s.dimtsz, s.dimscale, s.dimdec, s.dimtxsty = 3, 2, 1.5, 100, 0, "工程字"
    d.header["$DIMSTYLE"] = "事務所標註"
    b = d.blocks.new("公司圖簽")
    rect(b, 0, 0, 380, 25, layer="圖框")
    [b.add_line((x, 0), (x, 25), dxfattribs={"layer": "圖框"}) for x in (60, 170, 250, 290, 330)]
    b.add_line((170, 12), (380, 12), dxfattribs={"layer": "圖框"})
    st = {"layer": "文字", "style": "工程字"}
    b.add_text("某某技師事務所", height=5, dxfattribs=st).set_placement((30, 12), align=TA.MIDDLE_CENTER)
    for tag, x, y, h in (
        ("PROJECT", 62, 18, 4),
        ("DWG_TITLE", 62, 7, 5),
        ("DWG_NO", 292, 6, 4),
        ("SCALE", 172, 18, 3),
        ("DATE", 252, 18, 3),
        ("REV", 292, 18, 3),
        ("DESIGN", 172, 6, 3),
        ("CHECK", 252, 6, 3),
        ("ENGINEER_SIGN", 332, 6, 3),
    ):
        b.add_attdef(tag, text="", height=h, dxfattribs={**st, "prompt": tag}).set_placement(
            (x, y), align=TA.MIDDLE_LEFT
        )
    l = d.layouts.get("Layout1")
    d.layouts.rename("Layout1", "A3橫")
    l.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    l.dxf.current_style_sheet = "事務所.ctb"
    [l.delete_entity(v) for v in list(l.query("VIEWPORT")) if v.dxf.id != 1]
    rect(l, 20, 10, 400, 287, layer="圖框")
    l.add_blockref("公司圖簽", (20, 10), dxfattribs={"layer": "圖框"}).add_auto_attribs({})
    d.saveas(f)


def office_b(f):
    """圖框畫在模型空間，A1、放大 100 倍、單位公分（1 mm 是 10 個單位）；圖簽在右下，是散的線和字，留著上一案的值；圖層用英文代碼。"""
    d = ezdxf.new("R2010")
    d.header["$INSUNITS"] = 5
    m = d.modelspace()
    u = 10
    d.linetypes.add("DASHED", [15, 10, -5])
    for n, c in (
        ("PROP-LINE", 1),
        ("EXIST", 8),
        ("STRUC", 3),
        ("THIN", 7),
        ("HIDDEN", 9),
        ("DITCH", 5),
        ("PIPE", 4),
        ("CEN", 6),
        ("WL", 4),
        ("REBAR", 1),
        ("HATCH", 8),
        ("TXT", 7),
        ("DIM", 2),
        ("TITLE", 7),
    ):
        d.layers.add(n, color=c)
    d.styles.add("KAI", font="kaiu.ttf")
    m.add_lwpolyline([(5000, 3000)] * 2)
    X, Y = 5000, 3000
    q = lambda x, y: (X + x * u, Y + y * u)
    box = lambda x0, y0, x1, y1: rect(m, *q(x0, y0), *q(x1, y1), layer="TITLE")
    text = lambda t, x, y, h=4: m.add_text(t, height=h * u, dxfattribs={"layer": "TXT", "style": "KAI"}).set_placement(
        q(x, y), align=TA.MIDDLE_LEFT
    )
    box(0, 0, 841, 594)
    box(25, 15, 826, 579)
    x0 = 676
    for i, (t, v) in enumerate(
        (
            ("圖 號", "S-07"),
            ("圖 名", "上一案的平面圖"),
            ("比 例", ""),
            ("日 期", "113.05.02"),
            ("設 計", ""),
            ("校 核", ""),
            ("工程名稱", "上一案"),
        )
    ):
        y = 15 + 12 * i
        box(x0, y, x0 + 30, y + 12)
        box(x0 + 30, y, 826, y + 12)
        text(t, x0 + 3, y + 6)
        v and text(v, x0 + 33, y + 6)
    d.saveas(f)


def draw(folder, out):
    D = Drawing("測試工程，名稱故意寫得很長看會不會超出格子", date="2026-12-28", template=folder)
    x0, y0, x1, y1 = D.free
    s = D.sheet("T-01", "平面圖", "1:100")
    v = D.view(s, (x0, y0, (x1 - x0) * 0.6, y1 - y0), (10, 7), 100, "A")
    v.TX and D.pl([(2, 2), (16, 2), (16, 11), (2, 11)], "C-BNDY", True)
    e = D.box(4, 4, 14, 9, "C-DRAN")
    D.hatch(e, 100)
    D.ln((4, 6), (14, 6), "C-CNTR")
    v.dim((4, 4), (14, 4), (4, 3))
    v.note("集水井", (5, 9))
    v.el((12, 9), 23.5)
    v.flow((9, 6.5), 0)
    D.table(s, x0 + (x1 - x0) * 0.62, y1 - 5, (20, 20), [("名稱", "數量"), ("溝", "12.5")])
    t = D.sheet("T-02", "很長很長的圖名看格子放不放得下還會不會壓到隔壁的圖號和比例這兩格", "1:50")
    w = D.view(t, (x0, y0, x1 - x0, y1 - y0), (9, 6), 50, "B")
    w.dim((4, 4), (14, 4), (4, 3))
    w.dim((4, 4), (5.05, 4), (4, 2))  # 事務所的樣式寫著不取整（0），1.05 不能印成 1.00
    D.save(out)
    return D


for name, make, style in (("A3 屬性圖塊", office_a, "工程字"), ("模型空間的 A1 散字", office_b, "KAI")):
    o = T / make.__name__
    o.mkdir(exist_ok=True)
    make(T / f"{make.__name__}.dxf")
    rows = tp.make(T / f"{make.__name__}.dxf", o)
    got = {(a, b): c for a, b, c, *_ in rows}
    D = draw(o, o / "圖.dxf")
    d = ezdxf.readfile(o / "圖.dxf")
    bad = tp.check(o / "圖.dxf", o)
    seen = [
        x.text if x.dxftype() == "MTEXT" else x.dxf.text
        for e in d.modelspace().query("DIMENSION")
        for x in e.get_geometry_block()
        if x.dxftype() in ("MTEXT", "TEXT")
    ]
    say("1.05" in " ".join(seen), f"{name}：標註的小數照量的印", seen)
    names = d.layout_names_in_taborder()[1:]
    say(
        not bad["字型"]
        and (not bad["標註樣式"] if make is office_a else set(bad["標註樣式"]) == {"D-1-100", "D-1-50"})
        and (
            not bad["圖層"]
            if make is office_a
            else set(bad["圖層"])
            <= {"C-FLOW", "G-SECT", "G-GRID", "G-TABL", "G-WARN", "G-VPRT", "G-DIMS-A", "G-DIMS-B"}
        ),
        f"{name}：只用範本的圖層、字型、標註樣式，範本沒有的會列出來",
        {k: v for k, v in bad.items() if v},
    )
    words = {
        n: [e.dxf.text for e in d.paperspace(n).query("TEXT")]
        + [a.dxf.text for e in d.paperspace(n).query("INSERT") for a in e.attribs]
        for n in names
    }
    say(
        names == ["T-01 平面圖", "T-02 很長很長的圖名看格子放不放得下還會不會壓到隔壁的圖號和比例這兩格"]
        and all(x in words[names[0]] for x in ("T-01", "平面圖", "1:100", "2026-12-28", tp.NOTE))
        and "T-02" in words[names[1]]
        and not any("上一案" in w for q in words.values() for w in q),
        f"{name}：兩張圖的圖簽各自填好，上一案的字換掉了，有寫初稿",
    )
    c = hc.check(o / "圖.dxf")
    say(
        not c["audit_errors"] and not c["text_overlaps"] and not c["text_struck"] and not c["text_cut"],
        f"{name}：字不互壓、不超出格子",
        {k: v for k, v in c.items() if v and k.startswith(("audit", "text"))},
    )
    m = d.modelspace()
    g = max(m.query("DIMENSION"), key=lambda e: e.get_measurement())
    say(
        abs(g.get_measurement() - 10) < 1e-6
        and d.dimstyles.get(g.dxf.dimstyle).dxf.dimdec == 2
        and {e.dxf.style for e in m.query("TEXT")} <= {style}
        and d.header["$TEXTSTYLE"] == style,
        f"{name}：尺寸寫公尺，字型是範本的",
    )
    vp = [e for e in d.paperspace(names[0]).query("VIEWPORT") if e.dxf.id != 1][0]
    own = {n for n in (l.dxf.name for l in d.layers) if n.endswith("-B")}
    say(own and own <= set(vp.frozen_layers), f"{name}：另一張圖的字在這張看不到", sorted(own))
    L = d.paperspace(names[0])
    say(
        (L.dxf.paper_width, L.dxf.paper_height) == ((420, 297) if make is office_a else (841, 594))
        and (L.dxf.current_style_sheet == "事務所.ctb" or make is office_b),
        f"{name}：紙張和出圖型式跟範本一樣",
        (L.dxf.paper_width, L.dxf.current_style_sheet),
    )
b = {(a, x): c for a, x, c, *_ in rows}
say(
    b[("圖簽", "圖名")].startswith("#") and b[("圖簽", "比例")].startswith("@") and b[("圖簽", "單位")] == "",
    "散字的圖簽：有舊字就換掉，空的就寫進去，沒有的留白讓人填",
    {k[1]: v for k, v in b.items() if k[0] == "圖簽"},
)
print(f"{sum(r)}/{len(r)}")
