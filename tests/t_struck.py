"""「字被線穿過」的測試：該報的報，不該報的不報。1:100 視窗，單位公尺。"""

import sys, tempfile, ezdxf
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path
from ezdxf.math import Vec2
from ezdxf.enums import TextEntityAlignment as TA

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from handoff_check import check

F = Path(tempfile.mkdtemp()) / "t.dxf"
ok = n = 0


def go(name, want, fn, key="text_struck"):
    global ok, n
    d = ezdxf.new("R2018", setup=True)
    d.header["$INSUNITS"] = 6
    d.layers.add("X")
    p = d.layouts.get("Layout1")
    p.page_setup((420, 297), margins=(0, 0, 0, 0), units="mm")
    [p.delete_entity(v) for v in list(p.query("VIEWPORT")) if v.dxf.id != 1]
    v = p.add_viewport(center=(210, 148.5), size=(400, 280), view_center_point=(20, 14), view_height=28)
    fn(d, d.modelspace(), p, v)
    d.saveas(F)
    r = check(F)
    n += 1
    good = r[key] == want
    ok += good
    print("OK " if good else "錯 ", name, r[key], r[key + "_examples"] if not good else "")


mt = lambda m, s="測試文字 EL.100", at=(10, 10), **k: m.add_mtext(
    s, dxfattribs={"char_height": 0.25, "insert": at, "attachment_point": 1, **k}
)
go("線橫穿多行文字", 1, lambda d, m, p, v: (mt(m), m.add_line((9, 9.87), (14, 9.87))))
go("線在字下面當底線", 0, lambda d, m, p, v: (mt(m), m.add_line((9, 9.74), (14, 9.74))))
go("線在旁邊", 0, lambda d, m, p, v: (mt(m), m.add_line((9, 10.05), (14, 10.05))))
BG = dict(bg_fill=3, box_fill_scale=1.2, bg_fill_color=7)
go("有遮罩，線先畫", 0, lambda d, m, p, v: (m.add_line((9, 9.87), (14, 9.87)), mt(m, **BG)))
go("有遮罩，但線後畫，蓋不住", 1, lambda d, m, p, v: (mt(m, **BG), m.add_line((9, 9.87), (14, 9.87))))


def front(d, m, p, v):
    t = mt(m, **BG)
    l = m.add_line((9, 9.87), (14, 9.87))
    m.set_redraw_order([(l.dxf.handle, "1"), (t.dxf.handle, "FFFF")])


go("有遮罩，線後畫，但字移到最前面", 0, front)
go(
    "斜字旁邊的平行線",
    0,
    lambda d, m, p, v: (
        mt(m, rotation=30),
        m.add_line(
            Vec2(10, 10) + Vec2.from_deg_angle(120, 0.06),
            Vec2(10, 10) + Vec2.from_deg_angle(120, 0.06) + Vec2.from_deg_angle(30, 3),
        ),
    ),
)
go(
    "線穿過斜字",
    1,
    lambda d, m, p, v: (
        mt(m, rotation=30),
        m.add_line(
            Vec2(10, 10) + Vec2.from_deg_angle(-60, 0.12),
            Vec2(10, 10) + Vec2.from_deg_angle(-60, 0.12) + Vec2.from_deg_angle(30, 3),
        ),
    ),
)
go("斜字的外框角落有線，沒碰到字", 0, lambda d, m, p, v: (mt(m, rotation=45), m.add_line((11.2, 9.9), (12.4, 9.9))))


def frozen(d, m, p, v):
    mt(m)
    m.add_line((9, 9.87), (14, 9.87), dxfattribs={"layer": "X"})
    v.frozen_layers = ["X"]


go("線的圖層在視窗凍結", 0, frozen)


def off(d, m, p, v):
    mt(m)
    m.add_line((9, 9.87), (14, 9.87), dxfattribs={"layer": "X"})
    d.layers.get("X").off()


go("線的圖層關掉", 0, off)
go("視窗外面的不算", 0, lambda d, m, p, v: (mt(m, at=(100, 100)), m.add_line((99, 99.87), (104, 99.87))))
go(
    "單行文字置中，直線穿過",
    1,
    lambda d, m, p, v: (
        m.add_text("標題", height=0.3).set_placement((10, 10), align=TA.MIDDLE_CENTER),
        m.add_line((10, 9), (10, 11)),
    ),
)
go(
    "圖紙上的字和線",
    1,
    lambda d, m, p, v: (
        p.add_mtext("說明文字", dxfattribs={"char_height": 2.5, "insert": (50, 50), "attachment_point": 1}),
        p.add_line((45, 48.7), (80, 48.7)),
    ),
)


def block(d, m, p, v):
    b = d.blocks.new("LV")
    b.add_line((0, 0), (2, 0))
    mt(b, at=(0, 0.3))
    m.add_blockref("LV", (10, 10))


go("圖塊自己的線不算", 0, block)


def block2(d, m, p, v):
    block(d, m, p, v)
    m.add_line((9, 10.17), (14, 10.17))


go("別的線穿過圖塊裡的字", 1, block2)
go("弧線穿過", 1, lambda d, m, p, v: (mt(m), m.add_arc((11, 7.87), 2, 60, 120)))


def dim(d, m, p, v):
    s = d.dimstyles.duplicate_entry("Standard", "S")
    s.dxf.dimtxt, s.dxf.dimasz, s.dxf.dimexe, s.dxf.dimtad = 0.25, 0.15, 0.1, 1
    m.add_linear_dim(base=(10, 8), p1=(10, 10), p2=(13, 10), dimstyle="S").render()


go("寬的尺寸", 0, dim)


def dim2(d, m, p, v):
    dim(d, m, p, v)
    m.add_line((11.5, 7), (11.5, 9))


go("線穿過尺寸數字", 1, dim2)


def ml(d, m, p, v, two=False):
    q = m.add_multileader_mtext("Standard")
    q.set_content("引線說明文字", char_height=0.25)
    from ezdxf.render import mleader

    q.add_leader_line(mleader.ConnectionSide.left, [Vec2(5, 5)])
    q.build(insert=Vec2(10, 10))


go("引線自己的線不算", 0, ml)


def ml2(d, m, p, v):
    ml(d, m, p, v)
    m.add_line((9.5, 9.95), (13, 9.95))
    m.add_line((9.5, 9.88), (13, 9.88))
    m.add_line((9.5, 9.8), (13, 9.8))
    m.add_line((9.5, 10.05), (13, 10.05))


go("別的線穿過引線的字", 1, ml2)


def ml4(d, m, p, v):
    m.add_line((9.5, 9.88), (13, 9.88))
    ml(d, m, p, v)
    c = m.query("MULTILEADER").first.context.mtext
    c.has_bg_fill = c.use_window_bg_color = 1
    c.bg_scale_factor = 1.2


go("引線的字有遮罩", 0, ml4)


def dim3(d, m, p, v):
    m.add_line((11.5, 7), (11.5, 9))
    dim(d, m, p, v)
    e = m.query("DIMENSION").first
    [t.dxf.set("bg_fill", 3) for t in d.blocks.get(e.dxf.geometry).query("MTEXT")]


go("尺寸數字有遮罩", 0, dim3)


def ml3(d, m, p, v):
    ml(d, m, p, v)
    mt(m, "重疊的字", at=(10.2, 10.05))


go("引線的字跟別的字重疊", 1, ml3, "text_overlaps")
two = lambda gap, y=10.0, a="0+089.93", b="0+093.73": (
    lambda d, m, p, v: (
        m.add_text(a, height=0.25).set_placement((10, 10), align=TA.MIDDLE_RIGHT),
        m.add_text(b, height=0.25).set_placement((10 + gap, y), align=TA.MIDDLE_LEFT),
    )
)
three = lambda x, y=10.835, s="進池孔\n40×30 cm\n孔底 EL.22.50": (
    lambda d, m, p, v: (mt(m, "人孔、爬梯"), mt(m, s, at=(x, y)))
)  # 第三行跟「人孔、爬梯」同高
go("三行字的第三行，只被蓋掉一個字", 1, three(11.5), "text_overlaps")
go("三行字的第三行，剛好在旁邊", 0, three(11.8), "text_overlaps")
go("短的那行右邊是空的，放別的字不算疊到", 0, three(9.3, 10.4175, "這一行比較長一點點\n短"), "text_overlaps")
go("兩個數字黏在一起，讀起來像一個", 1, two(0.05), "text_overlaps")
go("兩個數字中間隔一個字寬", 0, two(0.25), "text_overlaps")
go("兩個數字上下錯開", 0, two(0.05, 10.3), "text_overlaps")
go("數字後面緊接著中文，不算黏住", 0, two(0.05, 10, "12.50", "公尺"), "text_overlaps")
for a, bad in ((0, 0), (90, 0), (100, 0), (280, 0), (180, 1), (268, 1), (-92, 1)):
    go(f"字轉 {a} 度", bad, lambda d, m, p, v: mt(m, rotation=a), "text_upside_down")


def symbol(x, both=False):
    def fn(d, m, p, v):
        b = d.blocks.new("S")
        b.add_circle((0, 0), 0.5)
        b.add_attdef("NO", (0, 0), dxfattribs={"height": 0.25})
        m.add_blockref("S", (x, 10)).add_auto_attribs({"NO": "A"})
        if both:
            p.add_viewport(center=(210, 148.5), size=(100, 100), view_center_point=(x, 10), view_height=10)

    return fn


go("剖面記號的圈被視窗切掉一半，字還在", 1, symbol(39.7), "text_cut")
go("剖面記號整個在視窗裡", 0, symbol(39.4), "text_cut")
go("在別的視窗看得到完整的，不算", 0, symbol(39.7, True), "text_cut")
edge = lambda dy, both=False: (
    lambda d, m, p, v: (
        m.add_line((5, dy), (30, dy)),
        both and p.add_viewport(center=(210, 148.5), size=(100, 100), view_center_point=(15, 0), view_height=10),
    )
)  # 視窗下緣在 y=0
go("表格最下面那條線剛好在視窗外 1 mm", 1, edge(-0.1), "lines_cut")
go("線在視窗裡", 0, edge(0.1), "lines_cut")
go("線離視窗 20 mm，不是漏畫", 0, edge(-2), "lines_cut")
go("在別的視窗看得到的線", 0, edge(-0.1, True), "lines_cut")
print(f"{ok}/{n}")
