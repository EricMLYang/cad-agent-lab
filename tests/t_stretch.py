"""拉伸：框裡的端點搬、框外的不動；標註重新量、照原本的樣子印；不知道怎麼拉的要停下來，不能做一半。"""

import json, math, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import ezdxf, stretch as S
from ezdxf.math import Vec2
from ezdxf.render import mleader
from records import Bad, Dxf, parse

T = Path(tempfile.mkdtemp()).resolve()
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


d = ezdxf.new("R2018", setup=True)
d.units = 6
m = d.modelspace()
[d.layers.add(n) for n in ("C-STRC", "C-LOCK", "G-DIMS")]
d.layers.get("C-LOCK").lock()
st = d.dimstyles.duplicate_entry("EZDXF", "事務所").dxf
for k, v in dict(
    dimrnd=0, dimdec=2, dimzin=8, dimlfac=1, dimtxt=0.06, dimasz=0.05, dimscale=1, dimgap=0.02, dimexe=0.02, dimexo=0.02
).items():
    st.set(k, v)
b = d.blocks.new("孔")
b.add_circle((0, 0), 0.05)
b.add_attdef("NO", (0, 0.1), dxfattribs={"height": 0.05})
h = {}


def put(n, e):
    h[n] = e.dxf.handle
    return e


A = {"layer": "C-STRC"}
put("外", m.add_lwpolyline([(0, 0), (0.7, 0), (0.7, 1.05), (0, 1.05)], close=True, dxfattribs=A))
put("圓角", m.add_lwpolyline([(0, 0, 0, 0, 0), (0.7, 0, 0, 0, 0.5), (0.7, 1.05, 0, 0, 0)], dxfattribs=A))
put("鏡射", m.add_lwpolyline([(-0.2, 0.5), (-0.2, 1.0)], dxfattribs={**A, "extrusion": (0, 0, -1)}))
put("線", m.add_line((0.35, 0.2), (0.35, 1.0), dxfattribs=A))
put("外面的線", m.add_line((0.1, 0.1), (0.6, 0.1), dxfattribs=A))
put("上面的筋", m.add_circle((0.1, 1.0), 0.01, dxfattribs=A))
put("下面的筋", m.add_circle((0.1, 0.05), 0.01, dxfattribs=A))
put("字", m.add_text("溝頂", height=0.05, dxfattribs={"insert": (0.2, 1.01), **A}))
put("孔", m.add_blockref("孔", (0.6, 1.0), dxfattribs=A)).add_auto_attribs({"NO": "H1"})
put("鎖住", m.add_line((0.5, 0.2), (0.5, 1.0), dxfattribs={"layer": "C-LOCK"}))
q = put("填", m.add_hatch(color=8, dxfattribs=A))
q.paths.add_polyline_path([(0, 0), (0.7, 0), (0.7, 1.05), (0, 1.05)], is_closed=True)
g = put("填邊", m.add_hatch(color=8, dxfattribs=A)).paths.add_edge_path()
[g.add_line(a, c) for a, c in (((0, 0), (0.3, 0)), ((0.3, 0), (0.3, 1)), ((0.3, 1), (0, 1)), ((0, 1), (0, 0)))]
dim = lambda n, base, p, q, **k: put(
    n, m.add_linear_dim(base=base, p1=p, p2=q, dimstyle="事務所", **k).render().dimension
)
dim("深", (-0.2, 0.5), (0, 0.15), (0, 1.05), angle=90)
dim("高", (0.9, 0.5), (0.7, 0), (0.7, 1.05), angle=90)
dim("寬", (0.3, 1.2), (0, 1.05), (0.7, 1.05))
dim("底寬", (0.3, -0.2), (0, 0), (0.7, 0))
dim("手打", (1.2, 0.5), (0.7, 0), (0.7, 1.05), angle=90, text="105 cm")
put("斜", m.add_aligned_dim((0, 0), (0.7, 1.05), 0.1, dimstyle="事務所").render().dimension)
q = m.add_multileader_mtext("Standard")
q.set_content("溝頂 EL.99.00", char_height=0.05)
q.add_leader_line(mleader.ConnectionSide.left, [Vec2(0.7, 1.05)])
q.build(insert=Vec2(1.5, 0.6))
h["引線"] = q.multileader.dxf.handle
for x in m.query("DIMENSION"):  # 這種檔很多：樣式沒寫單位，畫面上卻有
    if x.dxf.handle != h["手打"]:
        for t in x.get_geometry_block().query("MTEXT TEXT"):
            if t.dxftype() == "MTEXT":
                t.text += " m"
            else:
                t.dxf.text += " m"
m.add_arc((2, 1), 0.3, 0, 90, dxfattribs=A)
d.saveas(T / "a.dxf")
# 從 DWG 轉來的標註都寫著「字轉 0 度」（53）。ezdxf 自己存檔會省掉，所以直接寫進檔案
src = (T / "a.dxf").read_bytes().replace(b"\r\n", b"\n")
assert src.count(b"100\nAcDbDimension\n") > 5
src = src.replace(b"100\nAcDbDimension\n", b"100\nAcDbDimension\n 53\n0.0\n")
(T / "a.dxf").write_bytes(src)
BOX = "-0.5,0.95,1.3,1.6"


def go(*a, **k):
    doc, notes = parse(src), []
    get = lambda t: doc.entitydb[t.lstrip("#")]
    done = S.stretch(doc, T / "a.dxf", get, notes)(*a, **k)
    return doc, notes, done, lambda n: doc.entitydb[h[n]]


doc, notes, done, E = go(BOX, 0, 0.10)
near = lambda a, b: all(abs(x - y) < 1e-9 for x, y in zip(a, b))
P = [p[:2] for p in E("外").get_points()]
say(
    all(near(a, b) for a, b in zip(P, [(0, 0), (0.7, 0), (0.7, 1.15), (0, 1.15)])),
    "聚合線：上面兩點往上，下面兩點不動",
    P,
)
say(near(E("圓角").get_points()[2][:2], (0.7, 1.15)) and E("圓角").get_points()[1][4] == 0.5, "聚合線的弧度數字留著")
say(
    near(E("鏡射").get_points()[1][:2], (-0.2, 1.1)) and near(E("鏡射").get_points()[0][:2], (-0.2, 0.5)),
    "鏡射過的聚合線，方向沒弄反",
    E("鏡射").get_points(),
)
say(near(E("線").dxf.start, (0.35, 0.2)) and near(E("線").dxf.end, (0.35, 1.1)), "線只動一頭")
say(near(E("外面的線").dxf.start, (0.1, 0.1)) and near(E("下面的筋").dxf.center, (0.1, 0.05)), "框外的不動")
say(near(E("上面的筋").dxf.center, (0.1, 1.1)) and near(E("字").dxf.insert, (0.2, 1.11)), "圓和字整個搬")
say(
    near(E("孔").dxf.insert, (0.6, 1.1)) and near(E("孔").attribs[0].dxf.insert, (0.6, 1.2)),
    "圖塊連屬性一起搬",
    E("孔").attribs[0].dxf.insert,
)
V = sorted(round(v[1], 9) for v in E("填").paths.paths[0].vertices)
say(V == [0, 0, 1.15, 1.15], "填充的邊界跟著", V)
Q = [(tuple(e.start), tuple(e.end)) for e in E("填邊").paths.paths[0].edges]
say(
    abs(max(y for a, c in Q for _, y in (a, c)) - 1.1) < 1e-9
    and all(near(Q[i][1], Q[(i + 1) % 4][0]) for i in range(4)),
    "用線段圍的填充：拉完還是封閉的",
    Q,
)
text = lambda n: S.label(E(n)).plain_text()
say(
    text("深") == "1 m" and text("高") == "1.15 m",
    "標註重新量，1.15 不會印成 1，單位照原本畫面的",
    (text("深"), text("高")),
)
say(abs(E("高").dxf.actual_measurement - 1.15) < 1e-9 and E("高").dxf.text in ("", "<>"), "量到的值也更新")
say(text("寬") == "0.7 m" and near(E("寬").dxf.defpoint2, (0, 1.15)), "整個在框裡的標註整個搬，數字不變", text("寬"))
say(text("底寬") == "0.7 m" and near(E("底寬").dxf.defpoint2, (0, 0)), "下面的標註不動")
say(text("斜") == f"{math.hypot(0.7, 1.15):.2f} m", "對齊標註照新的兩點量", text("斜"))
turn = lambda e: round(x.get_rotation() if (x := S.label(e)).dxftype() == "MTEXT" else x.dxf.get("rotation", 0), 3)
say(
    turn(E("高")) == 90 and turn(E("寬")) == 0 and E("高").dxf.hasattr("text_rotation"),
    "從 DWG 轉來的標註都寫著「字轉 0 度」，意思是照預設：直的標註，字還是直的",
    (turn(E("高")), turn(E("寬"))),
)
say(text("手打") == "105 cm" and any("手打" in n and "1.15" in n for n in notes), "手打數字的標註會提醒", notes)
c = E("引線").context
say(
    near(c.leaders[0].lines[0].vertices[0], (0.7, 1.15))
    and near(c.mtext.insert, parse(src).entitydb[h["引線"]].context.mtext.insert),
    "引線：箭頭跟著，字不動",
)
say(
    near(E("鎖住").dxf.end, (0.5, 1.0)) and any("鎖住" in n and "#" + h["鎖住"] in n for n in notes),
    "鎖住的圖層不動，會說",
    notes,
)
say(not doc.audit().errors, "拉完的圖沒有錯", [e.message for e in doc.audit().errors][:3])


# ---- 事務所的標註樣式：後綴只寫 mm、沒有 <>；真的要取整的 ----
for post, rnd, want in (("mm", 0, "1.15mm"), ("約<>m", 0, "約1.15m"), ("", 0.5, "1")):
    doc = parse(src)
    q = doc.dimstyles.get("事務所").dxf
    q.dimpost, q.dimrnd = post, rnd
    e = (
        doc.modelspace()
        .add_linear_dim((0.9, 0.5), (0.7, 0), (0.7, 1.05), angle=90, dimstyle="事務所")
        .render()
        .dimension
    )
    e.dxf.defpoint3 = (0.7, 1.15)
    S.remeasure(e)
    say(S.label(e).plain_text() == want, f"後綴「{post}」、取整 {rnd}：印「{want}」", S.label(e).plain_text())

doc = parse(src)
doc.dimstyles.get("事務所").dxf.dimlunit = 4
say("英呎英吋" in S.remeasure(doc.entitydb[h["高"]]), "英呎英吋的寫法印不出來，會說")

# ---- AutoCAD 的表格不會拉，要說 ----
own = parse(src).modelspace().block_record_handle
tab = f"  0\nACAD_TABLE\n  5\nE0A1\n330\n{own}\n100\nAcDbEntity\n  8\n0\n100\nAcDbBlockReference\n  2\n*T1\n 10\n0.2\n 20\n1.0\n 30\n0.0\n100\nAcDbTable\n280\n0\n"
a = Dxf(src)
was, src = src, a.patch({}, add=[(h["線"], tab.encode())])
doc, notes, done, E = go(BOX, 0, 0.1)
say(
    "E0A1" not in done["搬"] and doc.entitydb["E0A1"].dxftype() == "ACAD_TABLE",
    "AutoCAD 的表格不會拉，也不會當掉",
    done,
)
src = was


# ---- 弧只有一頭在框裡：整個不算 ----
def stop(*a, **k):
    try:
        go(*a, **k)
        return ""
    except Bad as e:
        return str(e)


w = stop("1.9,0.9,2.4,1.1", 0.1, 0)
say("只有一頭" in w and "skip" in w, "弧只有一頭在框裡：停下來，說怎麼辦", w)
say(
    "沒有東西" in stop("50,50,51,51", 0.1, 0) and "都是 0" in stop(BOX, 0, 0) and "四個數字" in stop("1,2,3", 1, 0),
    "框空的、沒說要拉多少、框寫錯：都會說",
)
doc, _, done, E = go(BOX, 0, 0.1, skip=f"#{h['外']},#{h['線']}", layer="C-*")
say(
    near(E("外").get_points()[2][:2], (0.7, 1.05))
    and near(E("線").dxf.end, (0.35, 1.0))
    and near(E("高").dxf.defpoint3, (0.7, 1.05))
    and near(E("上面的筋").dxf.center, (0.1, 1.1)),
    "skip 的不動；layer 只動那些圖層",
)

# ---- 從指令用，跟其他改法一起 ----
q = subprocess.run(
    [sys.executable, str(R / "cad.py"), "edit", str(T / "a.dxf"), "-", "-m", "溝深加 10 公分", "--fast"],
    input=f'stretch("{BOX}", 0, 0.10)\nswap("#{h["字"]}", "溝頂", "新溝頂")',
    capture_output=True,
    text=True,
)
E2 = parse((T / "a.dxf").read_bytes()).entitydb
say(
    q.returncode == 0
    and "拉長縮短" in q.stdout
    and "手打" in q.stdout
    and E2[h["字"]].dxf.text == "新溝頂"
    and near(E2[h["外"]].get_points()[2][:2], (0.7, 1.15)),
    "cad.py edit 裡面可以直接用",
    q.stdout + q.stderr,
)
a, c = Dxf(src), Dxf((T / "a.dxf").read_bytes())
say(
    a.raw(h["外面的線"]) == c.raw(h["外面的線"]) and a.raw(h["底寬"]) == c.raw(h["底寬"]),
    "沒拉到的，原文一個位元組都沒變",
)
q = subprocess.run(
    [sys.executable, str(R / "cad.py"), "edit", str(T / "a.dxf"), "-", "-m", "自己搬點", "--fast", "--json"],
    input=f'obj("#{h["底寬"]}").dxf.defpoint3 = (0.8, 0)\nremeasure("#{h["底寬"]}")',
    capture_output=True,
    text=True,
)
say(
    q.returncode == 0
    and json.loads(q.stdout)
    and S.label(parse((T / "a.dxf").read_bytes()).entitydb[h["底寬"]]).plain_text() == "0.8 m",
    "自己搬標註的點，再 remeasure",
    q.stdout + q.stderr,
)

print(f"\n{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
