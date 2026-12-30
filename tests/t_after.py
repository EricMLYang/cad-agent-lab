"""改圖之後的提醒：舊的數字和代號還寫在哪裡、現在碰到了什麼。該提醒的要提醒，沒事就不吭聲。"""

import json, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import ezdxf, read

T = Path(tempfile.mkdtemp()).resolve()
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


d = ezdxf.new("R2018", setup=True)
d.units = 6
d.styles.add("ZH", font="msjh.ttc")
m = d.modelspace()
b = d.blocks.new("陰井")
b.add_circle((0, 0), 0.6)
b.add_attdef("NO", (0, 1), dxfattribs={"height": 0.3})
b.add_attdef("IL", (0, 0.6), dxfattribs={"height": 0.3})
t = lambda s, x, y: m.add_text(s, height=0.3, dxfattribs={"insert": (x, y), "style": "ZH"}).dxf.handle
A = t("陰井 B2 溝底 EL.22.72", 0, 0)
B = t("B2", 0, -3)
C = t("22.72", 6, -3)
D = m.add_mtext(
    "由 B2 接到 B3\\P溝底 22.72", dxfattribs={"insert": (12, 0), "char_height": 0.3, "style": "ZH"}
).dxf.handle
I = m.add_blockref("陰井", (20, 0))
I.add_auto_attribs({"NO": "B2", "IL": "22.72"})
W = t("溝寬 0.90 m，數量 2", 0, -6)
w = [t(s, 6 + 4 * i, -6) for i, s in enumerate(("0.9", "90 cm", "900 mm", "1.90", "B22"))]
[t("0.15", 3 * i, -20) for i in range(20)]
S = t("牆厚 0.15", 0, -9)
P = [t(s, 24, -3 - i) for i, s in enumerate(("孔口 φ12 cm", "孔口φ12cm，沒有攔污柵", "水深 12 cm", "%%c12 cm"))]
Y = [
    t(s, 0, -12 - i)
    for i, s in enumerate(("初稿 2026-12-29", "核定 2026-12-30", "民國 115 年 12 月 29 日", "115.12.29"))
]
n = m.add_linear_dim((0, 10), (0, 8), (5, 8), dimstyle="EZDXF").render().dimension
d.saveas(T / "a.dxf")
src = (T / "a.dxf").read_bytes()


def edit(code, *a):
    (T / "a.dxf").write_bytes(src)
    q = subprocess.run(
        [sys.executable, str(R / "cad.py"), "edit", str(T / "a.dxf"), "-", "-m", "改", *a],
        input=code,
        capture_output=True,
        text=True,
    )
    return q


def left(code):
    q = edit(code, "--json")
    if q.returncode > 1 or "沒有查成" in q.stdout:
        return q.stdout[-400:] + q.stderr[-400:]
    return {x["old"]: x for x in json.loads(q.stdout).get("left", [])}


L = left(f'swap("#{A}", "22.72", "22.70")')
say(
    list(L) == ["22.72"] and L["22.72"]["n"] == 3 and L["22.72"]["new"] == "22.70",
    "改一處，說出另外三處：字、多行字、圖塊的屬性",
    L,
)
say(any("#" + C in x for x in L["22.72"]["at"]) and L["22.72"]["by"] == f"#{A}", "說得出是哪幾個、是誰改的", L)
L = left(f'swap("#{P[0]}", "φ12", "φ10")')
say(
    list(L) == ["φ12 cm"] and L["φ12 cm"]["n"] == 2 and not any("水深" in x for x in L["φ12 cm"]["at"]),
    "φ12 改成 φ10：另外兩處 φ12 要講，水深 12 cm 不是同一件事",
    L,
)
L = left(f'swap("#{P[2]}", "12 cm", "14 cm")')
say(not L, "兩位數字沒有 φ 的到處都是，不講", L)
L = left(f'swap("#{A},#{C},#{D},#{I.dxf.handle}", "22.72", "22.70")')
say(L == {}, "都改完了就不吭聲", L)
L = left(f'swap("#{B}", "B2", "B7")')
say(list(L) == ["b2"] and L["b2"]["n"] == 3, "代號也一樣；B22 不算 B2", L)
L = left(f'swap("#{W}", "0.90", "1.00")')
say([x["n"] for x in L.values()] == [3], "寫成 0.9、90 cm、900 mm 的也算，1.90 不算", L)
L = left(f'swap("#{W}", "數量 2", "數量 3")')
say(L == {}, "1、2 這種太短的數字不提醒", L)
L = left(f'swap("#{Y[0]}", "2026-12-29", "不加")\nswap("#{Y[2]}", "民國 115 年 12 月 29 日", "照圖上")')
say(L == {}, "日期不算舊的數字：每張圖的圖框都有", L)
q = edit(f'swap("#{S}", "0.15", "0.20")')
say("還寫在 20 處" in q.stdout and "太多了" in q.stdout, "太多的只說有幾處", q.stdout)
q = edit(f'swap("#{A}", "22.72", "22.70")')
say("舊的「22.72」還寫在 3 處" in q.stdout and "22.70" in q.stdout, "報告上看得到", q.stdout)
say("還寫在" not in edit(f'swap("#{A}", "22.72", "22.70")', "--fast").stdout, "--fast 就不查")
q = edit(f'obj("#{n.dxf.handle}").dxf.defpoint3 = (5.5, 8)\nremeasure("#{n.dxf.handle}")')
say("印的數字「" in q.stdout.replace(" ", ""), "標註改了，先說印的數字變成多少", q.stdout)

# ---- 同一個案子的其他圖 ----
W2 = Path(tempfile.mkdtemp()).resolve() / "案子"
(W2 / "需求").mkdir(parents=True)
(W2 / "case.toml").write_text('name = "試"\n', encoding="utf-8")
(W2 / "平面.dxf").write_bytes(src)
for f, s in (("縱斷面.dxf", "溝底 EL.22.72"), ("需求/原檔.dxf", "22.72"), ("無關.dxf", "22.7")):
    q = ezdxf.new("R2018", setup=True)
    q.units = 6
    q.modelspace().add_text(s, height=0.3)
    q.saveas(W2 / f)
q = subprocess.run(
    [sys.executable, str(R / "cad.py"), "edit", str(W2 / "平面.dxf"), "-", "-m", "改", "--json"],
    input=f'swap("#{A},#{C},#{D},#{I.dxf.handle}", "22.72", "22.70")',
    capture_output=True,
    text=True,
)
L = json.loads(q.stdout).get("left", []) if q.stdout else q.stderr
say(
    q.stdout and [(x["file"], x["n"]) for x in L] == [("縱斷面.dxf", 1)],
    "同一個案子的縱斷面還寫著舊的，也要說；對方的原檔不算",
    L,
)
(W2 / "review.json").write_text(
    json.dumps(
        {"items": [{"q": "流向對嗎？"}, {"q": "淨高夠嗎？", "calc": ["淨高：22.85-22.70 = 0.15 m"]}]},
        ensure_ascii=False,
    ),
    encoding="utf-8",
)
(W2 / "notes.md").write_text("# 說明\n溝底 22.70 照需求\n體積 87.5\n", encoding="utf-8")
d = ezdxf.readfile(W2 / "平面.dxf")  # 人在 CAD 裡自己改的
e = next(x for x in d.modelspace().query("TEXT") if x.dxf.text == "22.70")
e.dxf.text = "22.68"
d.saveas(W2 / "平面.dxf")
cad = lambda *a, t="": subprocess.run(
    [sys.executable, str(R / "cad.py"), *map(str, a)], input=t, capture_output=True, text=True
)
q = cad("save", W2, "-m", "王技師改的", "--by", "王技師", "--json")
L = json.loads(q.stdout).get("tips", {}).get("平面.dxf", {}).get("left", []) if q.stdout else []
say(
    {(x.get("file"), *x["at"]) for x in L if x.get("file") in ("review.json", "notes.md")}
    == {("review.json", "第 2 題"), ("notes.md", "第 2 行")}
    and any("file" not in x and x["old"] == "22.70" for x in L),
    "人在 CAD 改完，存進來也提醒：同一張圖、審圖題目、說明裡還寫著舊的",
    L or q.stdout[:600] + q.stderr,
)
d = ezdxf.readfile(W2 / "平面.dxf")
d.modelspace().add_line((90, 90), (91, 91))
d.saveas(W2 / "平面.dxf")
q = cad("edit", W2 / "平面.dxf", "-", "-m", "換字", t=f'swap("#{e.dxf.handle}", "22.68", "22.66")')
say(
    "動手之前，這個檔已經跟 v3 不一樣" in q.stdout and "加 1" in q.stdout and "diff" in q.stdout,
    "上一版之後有人動過，沒說一聲：改之前先講清楚，並先存一版",
    q.stdout[:500] + q.stderr,
)
q = cad("edit", W2 / "平面.dxf", "-", "-m", "換回", t=f'swap("#{e.dxf.handle}", "22.66", "22.68")')
say("動手之前" not in q.stdout and not q.stderr, "沒有人動過就不講", q.stdout[:300] + q.stderr)

# ---- 改了以後才碰到的 ----
d = ezdxf.new("R2018", setup=True)
d.units = 6
[d.layers.add(l) for l in ("排水溝", "滯洪池", "建物", "TEXT")]
m = d.modelspace()
box = lambda x0, y0, x1, y1, l: (
    m.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": l}).dxf.handle
)
well, pond, house = box(0, 0, 1, 1, "排水溝"), box(1, -3, 8, 3, "滯洪池"), box(20, -10, 40, 10, "建物")
pipe = m.add_line((-5, 0.5), (0, 0.5), dxfattribs={"layer": "排水溝"}).dxf.handle
word = m.add_text("陰井", height=0.3, dxfattribs={"insert": (0.2, 1.3), "layer": "TEXT"}).dxf.handle
d.saveas(T / "a.dxf")
src = (T / "a.dxf").read_bytes()


def bump(code):
    q = edit(code, "--json")
    if q.returncode > 1 or "沒有查成" in q.stdout:
        return q.stdout[-400:] + q.stderr[-400:]
    return {(x["hit"], x["how"]): x["by"] for x in json.loads(q.stdout).get("bumps", [])}


B = bump('stretch("-0.5,-0.5,1.5,1.5", 0.5, 0, skip="#%s")' % pond)
say(B == {(f"#{pond}", "碰到"): [f"#{well}"]}, "陰井往東移，撞到滯洪池的牆：說得出是誰碰到誰；一起拉的管子不算", B)
B = bump(f'obj("#{well}").translate(30, 0, 0)')
say(B == {(f"#{house}", "跑進"): [f"#{well}"]}, "整個搬進建物裡面，線沒有交叉也要說", B)
B = bump(f'obj("#{well}").translate(-0.5, 0, 0)')
say(B == {(f"#{pipe}", "碰到"): [f"#{well}"]}, "往西移，碰到原本剛好接著的管子", B)
B = bump('msp.add_line((-3, -1), (3, -1), dxfattribs={"layer": "排水溝"})')
say(list(B) == [(f"#{pond}", "碰到")], "新加的線碰到的也要說", B)
B = bump(f'obj("#{word}").translate(1, 0, 0)\nobj("#{well}").dxf.color = 3')
say(B == {}, "只搬字、只改顏色，不吭聲", B)
q = edit(f'obj("#{well}").translate(30, 0, 0)')
say("改了以後才碰到的 1 個東西" in q.stdout and "跑進" in q.stdout, "報告上看得到", q.stdout)

# ---- 找數字：同一個數字不管怎麼寫 ----
d = ezdxf.new("R2018", setup=True)
d.units = 6
d.styles.add("ZH", font="msjh.ttc")
m = d.modelspace()
for i, x in enumerate(("0.9", "溝寬 0.90 m，數量 2", "90 cm", "900 mm", "1.90", "陰井 B2", "EL.22.72")):
    m.add_text(x, height=0.3, dxfattribs={"insert": (0, -i), "style": "ZH"})
d.saveas(T / "a.dxf")
src = (T / "a.dxf").read_bytes()
(T / "a.dxf").write_bytes(src)
Q = read.Reader(T / "a.dxf")
one = lambda s: {x["text"] for x in Q.find(s)["hits"]} | {x["text"] for x in Q.find(s).get("alike", [])}
say(
    one("0.9") == {"0.9", "溝寬 0.90 m，數量 2", "90 cm", "900 mm"},
    "找 0.9：0.90 m、90 cm、900 mm 都找得到",
    one("0.9"),
)
say(one("90 cm") >= {"90 cm", "0.9", "900 mm"} and "1.90" not in one("90 cm"), "找 90 cm 也一樣", one("90 cm"))
say(
    "alike" not in Q.find("陰井") and read.amount("EL.22.72") == (22.72, "") and read.amount("B2") is None,
    "不是數字就不找同值的",
)

(T / "同一份.dxf").write_bytes(src)
say(read.Reader(T / "同一份.dxf").map()["file"] == "同一份.dxf", "內容一樣的兩個檔，說的是現在這個檔名")

# ---- 沒有格線的表 ----
d, y = ezdxf.new("R2018", setup=True), 0
m = d.modelspace()
d.styles.add("ZH", font="msjh.ttc")
t = lambda s, x, y, h=0.3: m.add_text(s, height=h, dxfattribs={"insert": (x, y), "style": "ZH"})
t("斷面尺寸表", 0, 0, 0.45)
for i, (a, c) in enumerate((("溝深 H", "0.90 m"), ("內寬 B", "0.40 m"), ("最小構造厚度", "0.15 m"))):
    t(a, 0, -0.8 - 0.6 * i)
    t(c, 6, -0.8 - 0.6 * i)
t("部位圖例", 0, -4, 0.45)
for i, a in enumerate(("溝壁", "溝底", "通水斷面")):
    t(str(i + 1), 0, -4.8 - 0.6 * i)
    t(a, 0.7, -4.8 - 0.6 * i)
t("說明", 0, -8, 0.45)
[t(f"{i + 1}. 這是一條說明，寫得比較長。", 0, -8.8 - 0.6 * i) for i in range(6)]
m.add_lwpolyline([(-1, -14), (20, -14), (20, 2), (-1, 2)], close=True)
m.add_line((-1, -13), (20, -13))
m.add_line((10, -14), (10, -13))
d.saveas(T / "b.dxf")
Q = read.Reader(T / "b.dxf")
want = [["溝深 H", "0.90 m"], ["內寬 B", "0.40 m"], ["最小構造厚度", "0.15 m"]]
a, c = Q.table("斷面尺寸表"), Q.table("最小構造厚度")
say(a["rows"] == want and a["title"] == "斷面尺寸表" and a["loose"], "沒有格線的表，照字的位置讀；到下一個表名就停", a)
say(c["rows"] == want and c["title"] == "斷面尺寸表", "給表裡的字，也找得回整張表", c)
say(Q.table("部位圖例")["rows"] == [["1", "溝壁"], ["2", "溝底"], ["3", "通水斷面"]], "兩欄靠很近也分得開")
try:
    x = Q.table("說明")
except read.Lost as e:
    x = str(e)
say("不在表格裡" in x or "找不到表格" in x, "不是表的，直接說不是，不要回一張圖框", x)

print(f"\n{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
