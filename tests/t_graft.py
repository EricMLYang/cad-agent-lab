"""改圖存檔：除了這次改的，每一筆都要跟原檔一個位元組都不差；刪掉的東西不能還有人指著它。"""

import re, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ezdxf, graft as G
from ezdxf.math import Vec2
from ezdxf.render import mleader
from records import Dxf, parse

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def drawing(ver):
    """別人的圖：有尺寸、圖塊、關聯的填充、群組、上下順序表。"""
    d = ezdxf.new(ver, setup=True)
    m = d.modelspace()
    [d.layers.add(n) for n in ("C-DRAN", "A-WALL")]
    b = d.blocks.new("MH")
    b.add_circle((0, 0), 1)
    b.add_attdef("NO", (0, 2), dxfattribs={"height": 0.5})
    h = {"字": m.add_text("溝底 22.72", height=0.5).dxf.handle, "線": m.add_line((0, 0), (9, 0)).dxf.handle}
    m.add_blockref("MH", (5, 20)).add_auto_attribs({"NO": "A1"})
    m.add_linear_dim(base=(5, -2), p1=(0, 0), p2=(10, 0)).render()
    edge = m.add_lwpolyline([(50, 0), (60, 0), (60, 10)], close=True)
    hatch = m.add_hatch(color=3)
    path = hatch.paths.add_polyline_path([(50, 0), (60, 0), (60, 10)], is_closed=True)
    hatch.associate(path, [edge])
    g = d.groups.new("一組")
    g.extend([edge, m.add_circle((55, 5), 1)])
    m.set_redraw_order({edge.dxf.handle: "FF", h["線"]: "FE"})
    return d, {**h, "邊界": edge.dxf.handle, "填充": hatch.dxf.handle}


def raw_solid(k, owner):
    """ezdxf 寫不出來的 3D 實體：2013 以後的內容放在別的地方，這裡沒有。"""
    return f"  0\n3DSOLID\n  5\n{k}\n330\n{owner}\n100\nAcDbEntity\n  8\n0\n100\nAcDbModelerGeometry\n290\n1\n  2\n{{B7A0F6C1-2C5D-4D0B-9F0E-000000000001}}\n100\nAcDb3dSolid\n350\n0\n"


def foreign(ver="R2018", crlf=False, solid=True):
    """像 AutoCAD 存的，不像 ezdxf 存的：縮排不同、沒有 ezdxf 的預設物件、有它寫不出來的東西。"""
    d, h = drawing(ver)
    with tempfile.TemporaryDirectory() as t:
        d.saveas(Path(t, "a.dxf"))
        s = Path(t, "a.dxf").read_text(encoding="utf-8" if ver >= "R2007" else "cp1252")
    s = re.sub(r"(?m)^ *(\d+)\n(.*)$", lambda x: f"{x[1]:>3}\n{x[2]}", s)
    if solid:
        k = d.modelspace().block_record_handle
        a = Dxf(s.encode("utf-8"))
        s = a.patch({}, add=[(h["線"], raw_solid("E001", k).encode())]).decode("utf-8")
        h["實體"] = "E001"
    b = s.encode("utf-8" if ver >= "R2007" else "cp1252")
    return b.replace(b"\n", b"\r\n") if crlf else b, h


def change(b, fn):
    a = Dxf(b)
    a = Dxf(a.sealed())
    d = parse(a.data)
    fn(d)
    return a, Dxf(G.save(a, d))


def moved(a, b):
    """（不同的、多的、少的）編號。"""
    return (
        {u.key for u in a.units if u.key in b.at and a.raw(u.key) != b.raw(u.key)},
        {u.key for u in b.units if u.key not in a.at},
        {u.key for u in a.units if u.key not in b.at},
    )


def text(h, new="溝底 22.70"):
    return lambda d: d.entitydb[h["字"]].dxf.set("text", new)


# ---- 只改一個字：其他每一筆都一樣，包括檔頭、圖層、設定 ----
for ver, crlf in (("R2018", False), ("R2010", True), ("R2004", False), ("R2000", True)):
    b, h = foreign(ver, crlf, solid=ver >= "R2013")
    a, c = change(b, text(h))
    dif, new, gone = moved(a, c)
    say(
        (dif, new, gone) == ({h["字"]}, set(), set()),
        f"{ver}{'（CRLF）' if crlf else ''} 改一個字，其他 {len(a.units)} 筆一個位元組都沒變",
        (sorted(dif)[:6], sorted(new)[:6], sorted(gone)[:6]),
    )
    say("22.70".encode() in c.raw(h["字"]), f"{ver} 字真的改了")
    say(not parse(c.data).audit().errors, f"{ver} 改完讀得回來，沒有錯")

# ---- ezdxf 寫不出來的 3D 實體：還在，上下順序也一樣 ----
b, h = foreign()
a, c = change(b, text(h))
order = lambda d: [u.key for u in d.units if u.sec == "ENTITIES"]
say("E001" in c.at and c.raw("E001") == a.raw("E001"), "3D 實體還在，原文一樣")
say(order(a) == order(c), "上下順序沒變")
a, c = change(b, lambda d: d.modelspace().delete_entity(d.entitydb["E001"]))
say(moved(a, c)[2] == {"E001"}, "真的刪 3D 實體，就真的不見", moved(a, c))

# ---- 刪掉邊界：沒有人還指著它 ----
k = h["邊界"]
a, c = change(b, lambda d: d.modelspace().delete_entity(d.entitydb[k]))
dif, new, gone = moved(a, c)
link = [u for u in c.units if k in G.points(c.raw(u.key))]
say(gone == {k} and not new, "刪一個，只少那一個", (gone, new))
say(not link, "沒有東西還指著刪掉的邊界", [(u.key, u.kind) for u in link])
kinds = {c.units[c.at[x]].kind for x in dif}
say(kinds <= {"HATCH", "GROUP", "SORTENTSTABLE"} and "HATCH" in kinds, "只動到原本指著它的填充、群組、順序表", kinds)
d = parse(c.data)
q = d.entitydb[h["填充"]]
say(q.dxf.associative == 0 and len(q.paths.paths) == 1, "填充還在、形狀沒變，只是不再跟著邊界")
say(not d.audit().errors, "刪完讀得回來，沒有錯", [e.message for e in d.audit().errors][:3])
say(h["線"] in c.ids and len(list(d.modelspace().get_redraw_order())) == 1, "順序表裡別人的還在")


# ---- 圖層、檔頭是這次改的，就要留著 ----
def settings(d):
    d.layers.get("C-DRAN").dxf.color = 5
    d.header["$LTSCALE"] = 2.5


a, c = change(b, settings)
d = parse(c.data)
say(d.layers.get("C-DRAN").dxf.color == 5 and d.header["$LTSCALE"] == 2.5, "改圖層顏色和檔頭設定，有存進去")
dif, new, gone = moved(a, c)
lay = {u.key for u in a.units if u.kind == "LAYER" and a.name_of(u) == "C-DRAN"}
say(dif == lay | {"SECTION:HEADER"} and not new and not gone, "其他圖層和設定沒動", (dif, new, gone))


# ---- 新加的東西用到的預設物件要帶著，沒用到的不要多 ----
def note(d):
    q = d.modelspace().add_multileader_mtext("Standard")
    q.set_content("放流口", char_height=0.5)
    q.add_leader_line(mleader.ConnectionSide.left, [Vec2(3, 3)])
    q.build(insert=Vec2(8, 8))


a, c = change(b, note)
d = parse(c.data)
q = next(iter(d.modelspace().query("MULTILEADER")))
say(q.dxf.style_handle in c.ids, "加多重引線，用到的樣式在檔案裡")
say(not d.audit().errors, "加完讀得回來，沒有錯")
line = lambda d: d.modelspace().add_line((0, 0), (1, 1), dxfattribs={"layer": "C-DRAN"})
a, c = change(b, line)
dif, new, gone = moved(a, c)
say(len(new) == 1 and not dif - {"SECTION:HEADER"} and not gone, "加一條線，就只多一條線", (dif, new, gone))
a, c = change(
    b, lambda d: (d.layers.add("C-NEW", color=4), d.modelspace().add_circle((0, 0), 1, dxfattribs={"layer": "C-NEW"}))
)
say(parse(c.data).layers.get("C-NEW").dxf.color == 4, "新圖層有存進去")

# ---- 圖塊本來沒有屬性，這次加了，圖塊的旗標要跟著對 ----
a, c = change(b, lambda d: d.blocks.get("MH").add_attdef("LV", (0, 3), dxfattribs={"height": 0.5}))
say(len(moved(a, c)[1]) == 1 and parse(c.data).blocks.get("MH").has_attdef("LV"), "圖塊裡加屬性，只多那一個")

# ---- 連改三次，跟只改一次一樣乾淨 ----
x = b
for i in range(3):
    a, c = change(x, text(h, f"溝底 22.{60 + i}"))
    x = c.data
dif, new, gone = moved(Dxf(b), c)
say(
    (dif, new, gone) in (({h["字"]}, set(), set()), ({h["字"], "SECTION:HEADER"}, set(), set())),
    "連改三次，還是只差那一個字",
    (dif, new, gone),
)

print(f"\n{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
