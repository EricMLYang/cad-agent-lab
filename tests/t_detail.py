"""只有詳圖的檔：事務所的標準圖多半是這樣，圖紙留著空圖框，圖都在模型空間。第一眼要看得到圖、題目要跟這張圖有關、
印錯的尺寸排第一。python tests/t_detail.py"""

import math, sys, tempfile
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "tools")]
import ezdxf
from ezdxf.entities import factory
from ezdxf.lldxf.extendedtags import ExtendedTags
import domain, handoff_check as H, number_check as N, pages, review_page as rp

r = []


def say(ok, what, got=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", what, "" if ok else got)


T = Path(tempfile.mkdtemp())


def detail(name, texts=(), dims=(), leaders=(), view=(5, 3), scale=None, paper=()):
    """一張詳圖。單位公尺，標註印公分。dims 是 (x, y, 量的寬, 手打的字, 樣式另外改的)；view 是圖紙的視埠看哪裡。"""
    d = ezdxf.new("R2018", setup=True, units=6)
    m = d.modelspace()
    m.add_lwpolyline([(0, 0), (10, 0), (10, 6), (0, 6)], close=True)
    m.add_line((0, 3), (10, 3))
    for t, at in texts:
        m.add_text(t, height=0.12, dxfattribs={"insert": at})
    made = []
    for x, y, w, text, style in dims:
        q = m.add_linear_dim(base=(x, y + 0.5), p1=(x, y), p2=(x + w, y), text=text or "<>", dimstyle="EZDXF", override={"dimlfac": 100, "dimdec": 0} | style)  # fmt: skip
        e = q.render().dimension
        if style.get("dimlfac", 1) < 0:  # AutoCAD 在模型空間不理負的倍數，存好的畫面是這個數字
            next(t for t in e.get_geometry_block() if t.dxftype() == "MTEXT").text = f"{w:.0f}"
        made.append(e.dxf.handle)
    for V, style in leaders:
        m.add_leader(V, dimstyle="EZDXF", override=style)
    p = d.layouts.get("Layout1")
    d.layouts.rename("Layout1", "04 A-02 工區平面圖")
    p.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    p.add_lwpolyline([(10, 10), (410, 10), (410, 287), (10, 287)], close=True)
    [p.add_text(t, height=4, dxfattribs={"insert": (300, 20 + 8 * i)}) for i, t in enumerate(("繪圖", "圖號", "圖名"))]
    [p.add_text(t, height=4, dxfattribs={"insert": at}) for t, at in paper]
    p.add_viewport(center=(150, 150), size=(260, 200), view_center_point=view, view_height=8)
    if scale:
        tags = (
            f"0\nSCALE\n5\nFFA1\n330\n0\n100\nAcDbScale\n70\n0\n300\n1:{scale}\n140\n1.0\n141\n{scale / 1000}\n290\n0\n"
        )
        e = factory.load(ExtendedTags.from_text(tags), d)
        d.objects.add_object(e)
        d.rootdict["ACAD_SCALELIST"]["A0"] = e
        d.rootdict.add_new_dict("AcDbVariableDictionary").add_dict_var("CANNOSCALE", f"1:{scale}")
    f = T / f"{name}.dxf"
    d.saveas(f)
    return f, made


def page(f, **k):
    domain.SET = ([], [])
    return rp.make(f, dry=True, **k)[1]


# ---- 尺寸印出來是錯的 ----
BAD = {"dimlfac": -250}  # 真的標準圖就這樣：負的倍數只管圖紙空間，在模型空間等於沒有乘，0.3 公尺印成 0
f, h = detail("印錯", [("集水井詳圖", (4, -0.5)), ("單位：公分 1:50", (4, -0.8))], [(1, 1, 0.3, "", BAD), (3, 1, 0.7, "", BAD), (5, 1, 1.02, "", BAD), (7, 1, 0.3, "", {})])  # fmt: skip
q = H.check(f)
say([(x[0], x[1]) for x in q["dims_coarse_examples"]] == [("0", 0.3), ("1", 0.7)] and not q["dims_stale"], "0.3 印成 0、0.7 印成 1 要報；1.02 印成 1、換成公分印 30 的不報", (q["dims_coarse_examples"], q["dims_stale_examples"]))  # fmt: skip
d = ezdxf.readfile(f)
e = d.entitydb[h[0]]
say(H.times(e) == 1 and H.measured(e) == 0.3, "標註的倍數是負的，畫在模型空間當作沒有乘", (H.times(e), H.measured(e)))
e.dxf.paperspace = 1
say(H.times(e) == 250, "畫在圖紙上的，負的倍數取正的來乘", H.times(e))
g = page(f)
i = g["items"][0]
say(i["kind"] == "尺寸印錯了" and i["stop"] and "2 個尺寸" in i["q"] and i.get("spots") and "0.3 m" in i["facts"][0], "印錯的尺寸是第一題，說得出真的是多少，可以一個一個點過去", i)  # fmt: skip
say(set(h[:2]) <= set(g["at"]), "說明裡的物件編號點得過去", g["at"])
say(not any("四捨五入" in t for ok, t in g["checks"]), "做成題目的，不在「還沒解決的」再列一次", g["checks"])

# ---- 圖紙是空的 ----
f, _ = detail(
    "空圖框", [("箱涵詳圖", (4, -0.5)), ("溝底高程 EL.12.30", (1, 5))], [(1, 1, 0.3, "", {})], view=(248087, 2631278)
)
g = page(f)
L = [t for ok, t in g["checks"] if not ok]
say(sum("印不出來" in t or "圖紙是空的" in t or "照到" in t for t in L) == 1, "圖都在模型空間、圖紙是空圖框：講一次就好，不是三句", L)  # fmt: skip
say(g["sheets"][g["start"]]["n"].startswith(("第 1 塊", "模型空間")), "打開先看到有圖的那一頁，不是空圖框", [s["n"] for s in g["sheets"]])  # fmt: skip
OFF = (248087, 2631278)
f, h = detail("壓到", [("箱涵詳圖", (4, -0.5)), ("單位：公分 1:50", (4, -0.8)), ("底版厚 30 公分", (1, 5)), ("鋼筋間距", (1.2, 5.02)), ("牆厚 25 公分", (6, 2.95)), ("TEL:04-1234", (8, 0.5))], [(1, 1, 0.3, "", {})] * 3, view=OFF)  # fmt: skip
d = ezdxf.readfile(f)
next(e for e in d.modelspace().query("TEXT") if e.dxf.text.startswith("TEL")).dxf.height = 0.05
d.saveas(f)
q = H.check(f)
say(q["blank"] == ["04 A-02 工區平面圖"] and any("底版厚" in str(x) for x in q["text_overlap_examples"]) and any("牆厚" in str(x) for x in q["text_struck_examples"]), "圖紙是空的，模型空間的字一樣要查有沒有壓到、被線穿過。以前沒有查，卻說 0 個", q["text_overlap_examples"] + q["text_struck_examples"])  # fmt: skip
say(sum(x[1] == x[2] == "30" for x in q["text_overlap_examples"]) == 2, "同一個尺寸疊了三份，多的兩份各說一次，不是兩兩配對", q["text_overlap_examples"])  # fmt: skip
say(not any("TEL" in str(x) for x in q["text_below_2mm_examples"]), "圖框上公司的電話字小，不用報", q["text_below_2mm_examples"])  # fmt: skip

f, _ = detail("轉過的", [("箱涵詳圖", (4, -0.5)), ("底版厚 30 公分", (1, 5))], [(1, 1, 0.3, "", {})])
d = ezdxf.readfile(f)
v = next(v for v in d.paperspace("04 A-02 工區平面圖").query("VIEWPORT") if v.dxf.id != 1)
[e.translate(300000, 2700000, 0) for e in d.modelspace()]  # 大坐標，轉 30 度差很遠
x, y, c, s = 300000 + v.dxf.view_center_point[0], 2700000 + v.dxf.view_center_point[1], math.cos(math.radians(30)), math.sin(math.radians(30))  # fmt: skip
v.dxf.view_center_point, v.dxf.view_twist_angle = (x * c - y * s, x * s + y * c), 30
d.saveas(f)
say(not H.check(f)["blank"], "視埠轉過 30 度（把斜的基地轉正）的，不是空圖紙", H.check(f)["blank"])
x, y = 300005, 2700003  # 從東南上方斜著看同一個地方，螢幕上的中心在這裡
v.dxf.view_center_point, v.dxf.view_twist_angle, v.dxf.view_direction_vector = ((x + y) / 2**0.5, (y - x) / 6**0.5), 0, (1, -1, 1)  # fmt: skip
d.saveas(f)
say(not pages.idle(f), "3D 斜著看的視埠，算不出照到哪裡，那張圖紙要留著", pages.idle(f))
f, _ = detail("畫在圖紙上", [("別的地方留下來的字", (1, 1))], view=OFF)
d = ezdxf.readfile(f)
p = d.paperspace("04 A-02 工區平面圖")
[p.add_line((50 + i, 50), (50 + i, 90)) for i in range(40)]
p.add_linear_dim(base=(60, 100), p1=(50, 90), p2=(89, 90), dimstyle="EZDXF").render()
d.saveas(f)
q = H.check(f)
say(not q["blank"] and [x["name"] for x in q["layouts"]] == ["04 A-02 工區平面圖"], "圖直接畫在圖紙上的，視埠沒照到東西也要留著，不能整張不見", (q["blank"], q["layouts"]))  # fmt: skip
f, _ = detail("底圖沒附", view=OFF)
d = ezdxf.readfile(f)
[d.modelspace().delete_entity(e) for e in list(d.modelspace())]
d.modelspace().add_point((0, 0))
d.saveas(f)
say(not H.check(f)["blank"], "底圖沒附、模型幾乎是空的，圖紙也要留著")
f, _ = detail("沒有標註", [("甲區", (1, 1)), ("乙區", (3, 1)), ("丙區", (5, 1))], view=OFF)
q = H.check(f)
L = [t for ok, t in H.told(q) if not ok]
say(q["text_hidden"] == 0 and sum("沒有查" in t for t in L) == 1, "看不出圖紙有沒有人用的，講一次，並且寫明模型空間的字沒有查", L)  # fmt: skip

# ---- 套舊圖忘了改圖框 ----
OLD = [("工程名稱", (200, 20)), ("甲村道路改善工程", (225, 20))]
new = [("箱涵詳圖", (4, -0.5)), ("工程名稱", (6, 0.3)), ("乙溪護岸整治工程", (6.8, 0.3))]
g = page(detail("兩個工程", new, view=OFF, paper=OLD)[0])
i = g["items"][0]
say(i["kind"] == "工程名稱" and i["stop"] and "甲村" in str(i["facts"]) and "乙溪" in str(i["facts"]), "圖框寫著兩個不同的工程，是第一題", i)  # fmt: skip
say(g["title"].startswith("乙溪"), "標題用有圖的那個圖框，不是空圖紙上留著的", g["title"])
new[2] = ("甲村道路改善工程(第二期)", (6.8, 0.3))
g = page(detail("同一個工程", new, view=OFF, paper=OLD)[0])
say(not any(i["kind"] == "工程名稱" for i in g["items"]), "只差幾個字的是同一個工程，不問", [i["q"] for i in g["items"]])  # fmt: skip
import about

job = lambda *L: about.two_jobs(type("R", (), {"sheets": [], "rows": lambda s, q: [{"space": f"D-{i}", "kind": "ATTRIB", "name": "工程名稱", "text": t, "x0": 0, "y0": 0, "y": 0, "h": 1} for i, t in enumerate(L)]})())  # fmt: skip
say(not job("甲社區新建工程　平面圖", "甲社區新建工程　剖面圖") and not job("甲社區新建工程", "圖名", "") and len(job("甲村道路改善工程", "乙村道路改善工程")) == 2, "只有後面不一樣、空的都不算；差在開頭的地名就是另一個工程")  # fmt: skip

# ---- 拖圖進來的人看的 ----
f, _ = detail("拖進來", [("箱涵詳圖", (4, -0.5)), ("單位：公分 1:50", (4, -0.8))], [(1, 1, 0.3, "", BAD)])
out, d_, w = rp.make(f)
t = rp.tell(out, d_, w, "plain")
say("做好了" in t and "你的原圖沒有動" in t and not any(x in t for x in ("--", "版本", "物件", "初審")), "拖圖進來的，不印給 agent 看的話", t)  # fmt: skip
say("--first" in rp.tell(out, d_, w), "agent 用的照舊")
none, some = (rp.tell(out, d_ | {"acad": n}, w, "plain") for n in (0, 3))
say("AIN" not in none and "不用到 AutoCAD" in none, "一處都跳不過去的，不請他載入小工具白走一趟", none)
say("AIN" in some and "按 Enter 看下一處" in some and "不用到 AutoCAD" not in some, "有地方可以跳的，說怎麼跳", some)
f, _ = detail("照得到", [("箱涵詳圖", (4, -0.5)), ("遠處的字 EL.12.30", (60, 5))], [(1, 1, 0.3, "", {})])
g = page(f)
L = [t for ok, t in g["checks"] if not ok]
say(g["start"] == 0 and not any("圖紙是空的" in t for t in L) and any("印不出來" in t for t in L), "視埠有照到圖的照舊：先開圖紙，漏掉的那一個字還是要報", L)  # fmt: skip

# ---- 程式查到數字對不上：做成一題，不能收在要點開的地方 ----
(T / "對不上").mkdir()
f, _ = detail("對不上/圖", [("底版厚 0.30 m", (4, 3)), ("牆厚 0.25 m", (4, 2)), ("集水井詳圖", (4, -0.5)), ("單位：公尺 1:50", (4, -0.8))], [(1, 1, 0.3, "", {})])  # fmt: skip
n = f.parent / "需求"
n.mkdir()
(n / "需求.md").write_text("底版厚 40 cm，牆厚 25 cm。\n", encoding="utf-8")
g = page(f)
L = [i for i in g["items"] if i["kind"] == rp.FOUND]
say(len(L) == 1 and L[0]["stop"] and "1 處" in L[0]["q"] and "0.30" in L[0]["facts"][0] and "40" in L[0]["facts"][0] and L[0].get("hi"), "跟需求對不上的數字是一題，說得出兩邊各寫多少，點得到", L)  # fmt: skip
say(not any("底版厚" in t for ok, t in g["checks"] if not ok), "做成題目的，不在「還沒解決的」再列一次", g["checks"])
(n / "需求.md").write_text("底版厚 30 cm，牆厚 25 cm。\n", encoding="utf-8")
say(not any(i["kind"] == rp.FOUND for i in page(f)["items"]), "都對得上就沒有這一題")

# ---- 不按比例的小圖 ----
f, _ = detail("不按比例", [("翼牆詳圖", (1, -0.5)), ("單位：cm N.T.S.", (1, -0.8)), ("側牆詳圖", (6, -0.5)), ("單位：cm 1:50", (6, -0.8))], [(1, 1, 0.5, "25", {}), (6, 1, 0.5, "25", {})])  # fmt: skip
bad = [t for t in N.check(f)[0] if t.startswith("尺寸寫")]
say(
    len(bad) == 1 and H.check(f)["dims_typed_over"] == 1,
    "寫了 N.T.S. 的小圖，尺寸本來就要手打；隔壁 1:50 的照樣報",
    bad,
)

same = [(0.5 + i, 1, 0.5, "", {}) for i in range(6)]
f, h = detail("不按比例二", [("翼牆詳圖", (1, -0.5)), ("單位：cm N.T.S.", (1, -0.8))], [*same, (7, 1, 0.5, "60", {})])
odd = [t for t in N.check(f)[1].odd if "不按比例" in t]
say(len(odd) == 1 and "寫 60、畫的是 50" in odd[0] and h[-1] in odd[0], "說是不按比例，其他尺寸都跟畫的一樣，就那一個不一樣：要說", odd)  # fmt: skip
say(any("跟畫的對不上" in str(i["facts"]) for i in page(f)["items"]), "審圖頁也要問這一個")
f, h = detail("不按比例三", [("翼牆詳圖", (1, -0.5)), ("單位：cm N.T.S.", (1, -0.8))], [(0.5 + i, 1, 0.5, t, {}) for i, t in enumerate(("100", "100", "100", "100", "100", "120"))])  # fmt: skip
odd = [t for t in N.check(f)[1].odd if "不按比例" in t]
say(len(odd) == 1 and "是畫的 2 倍" in odd[0] and "寫 120、畫的是 100" in odd[0], "整張放大兩倍畫的，照兩倍比", odd)
f, h = detail("不按比例四", [("翼牆詳圖", (1, -0.5)), ("單位：cm N.T.S.", (1, -0.8))], [(0.5 + i, 1, 0.5, t, {}) for i, t in enumerate(("30", "45", "100", "250", "15", "120"))])  # fmt: skip
say(not [t for t in N.check(f)[1].odd if "不按比例" in t], "真的隨便畫的示意圖，不報", N.check(f)[1].odd)

# ---- 手打的尺寸：只說界線的、照別的比例畫的 ----
at = [("集水井詳圖", (4, -0.5)), ("單位：cm 1:50", (4, -0.8))]
typed = lambda name, L, **k: N.check(detail(name, at, [(1 + 1.5 * i, 1, w, t, k) for i, (w, t) in enumerate(L)])[0])
bad = lambda q: [t for t in q[0] if t.startswith("尺寸寫")]
q = typed("界線對", [(0.8, "≥60"), (0.8, "60 以上"), (0.8, "MIN.60"), (0.3, "≦40"), (0.3, "MAX 40"), (0.6, "至少60")])
say(not bad(q), "「≥60」「60 以上」「MAX 40」量到的在界線裡面：不報", q[0])
q = typed("界線錯", [(0.5, "≥60"), (0.5, "60(MIN)"), (0.5, "40以下")])
say(len(bad(q)) == 3, "量到的超出界線：照樣報", q[0])
q = typed("界線公釐", [(0.5, "≥600"), (0.8, "≥600")], dimlfac=1)
say(len(bad(q)) == 1 and "0.5" in bad(q)[0], "樣式沒有換算倍數，手打的是公釐：自己認單位再比", q[0])
q = typed("照別的比例", [(0.6, "30"), (0.8, "40"), (0.5, "A1=25"), (0.7, "50")])
say(
    len(bad(q)) == 1
    and "寫 50" in bad(q)[0]
    and len([t for t in q[1].odd if "照別的比例畫" in t and "3 個" in t]) == 1,
    "三個不一樣長的都差兩倍：是那一塊畫大了，合成一條請人看；倍數不一樣的那個照樣報",
    (q[0], q[1].odd),
)
q = typed("同一個錯兩次", [(0.6, "30"), (0.6, "30")])
say(len(bad(q)) == 2, "一樣長的打錯兩次，不能當成照別的比例畫", q[0])

# ---- 只有詳圖，不問整個基地的事 ----
f, _ = detail("詳圖", [("集水井詳圖", (4, -0.5)), ("單位：公分 1:50", (4, -0.8))])
g = page(f)
say({i["kind"] for i in g["items"]} <= {"沒有程式對過的數字", "整體"}, "標準圖不問集水分區、該附哪些圖", [i["q"] for i in g["items"]])  # fmt: skip
say(
    any("只是一張詳圖" in w for *_, w in g["cover"]) and not g["dry"],
    "沒有問的要說沒有問；也不說放水沒有跑",
    g["cover"],
)
g = page(detail("平面", [("排水平面圖", (4, -0.5)), ("地界線", (1, 5)), ("集水井", (2, 2))])[0])
say(any("集水分區" in i["q"] for i in g["items"]), "圖上有地界，就是整個基地的圖：照樣問", [i["q"] for i in g["items"]])
domain.SET = (["tw-site-drainage"], [])
g = rp.make(f, dry=True)[1]
say(any("集水分區" in i["q"] for i in g["items"]), "有人選了專業，詳圖也照樣問", [i["q"] for i in g["items"]])
domain.SET = ([], [])

# ---- 箭頭、顏色 ----
f, _ = detail("引線", leaders=[([(2, 2), (3, 3), (4, 3)], {"dimscale": 0.0, "dimasz": 1.2}), ([(6, 2), (6.5, 2.5), (8, 2.5)], {"dimscale": 1.0, "dimasz": 1.2})], scale=50)  # fmt: skip
d = ezdxf.readfile(f)
say(H.drawn_at(d) == 0.05 and H.drawn_at(ezdxf.new()) == 1, "讀得到可註解的東西照哪個比例畫", H.drawn_at(d))
H.substitute(d, None)
a, b = d.query("LEADER")
say(abs(a.override().get("dimscale") * 1.2 - 0.06) < 1e-9 and a.dxf.has_arrowhead, "可註解的引線，箭頭是 6 公分，不是 1.2 公尺", a.override().get("dimscale"))  # fmt: skip
say(not b.dxf.has_arrowhead, "第一段比兩個箭頭短的，跟 AutoCAD 一樣不畫箭頭")
light = lambda c: sum(k * int(c[i : i + 2], 16) for k, i in ((0.299, 1), (0.587, 3), (0.114, 5))) / 255
say(all(light(rp.legible(c)) < 0.6 for c in ("#ffff00", "#00ffff", "#00ff00")), "黃、青、亮綠在白底上看得到", [rp.legible(c) for c in ("#ffff00", "#00ffff")])  # fmt: skip
say(
    all(rp.legible(c) == c for c in ("#000000", "#ff0000", "#0000ff", "#c0c0c0", "#ffffff")),
    "黑、紅、藍和淡淡的底圖不變",
)
print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
