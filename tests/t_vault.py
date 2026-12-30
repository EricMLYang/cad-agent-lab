"""圖的版控：存、退、只取消一版、合併別人改的、核可、證明。每一項都用「實際的檔」驗，不是看它自己怎麼說。"""

import hashlib, shutil, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ezdxf, vault as V
from ezdxf.math import Vec2
from ezdxf.render import mleader
from records import Dxf

T = Path(tempfile.mkdtemp()).resolve()
r = []
W = T / "案子"
W.mkdir()
f = W / "圖.dxf"


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def E(*a, **k):
    return V.edit(*a, **{"check": False, **k})


def stop(fn):
    try:
        fn()
        return ""
    except V.Stop as e:
        return str(e)


d = ezdxf.new("R2018", setup=True)
d.units = 6
m = d.modelspace()
[d.layers.add(n) for n in ("C-DRAN", "A-WALL", "G-TEXT")]
b = d.blocks.new("MH")
b.add_circle((0, 0), 1)
b.add_attdef("NO", (0, 2), dxfattribs={"height": 0.5})
L = [m.add_line((i, 0), (i, 10), dxfattribs={"layer": "A-WALL"}).dxf.handle for i in range(40)]
X = [m.add_text(f"字{i}", height=0.5, dxfattribs={"layer": "G-TEXT", "insert": (i, 12)}).dxf.handle for i in range(20)]
m.add_blockref("MH", (5, 20), dxfattribs={"layer": "C-DRAN"}).add_auto_attribs({"NO": "A1"})
D = m.add_linear_dim(base=(5, -2), p1=(0, 0), p2=(10, 0)).render().dimension.dxf.handle
q = m.add_multileader_mtext("Standard")
q.set_content("放流口", char_height=0.5)
q.add_leader_line(mleader.ConnectionSide.left, [Vec2(3, 3)])
q.build(insert=Vec2(8, 8))
m.add_hatch(color=3).paths.add_polyline_path([(50, 0), (60, 0), (60, 10)], is_closed=True)
P = d.layout("Layout1")
P.page_setup(size=(420, 297), margins=(0, 0, 0, 0))
P.add_viewport(center=(200, 150), size=(380, 250), view_center_point=(20, 8), view_height=30)
d.saveas(f)

# ---- 存、退、取消 ----
v = V.Vault(W, make=True)
first = f.read_bytes()
one = v.save("第一版")
say(one["v"] == 1 and v.save("沒變")["nothing"], "存第一版；沒東西變就不存")


def change(doc):
    doc.entitydb[X[0]].dxf.text = "改過的字"
    doc.entitydb[L[3]].translate(0, 0.5, 0)
    doc.entitydb[D].dxf.text = "手打"


with E(f, "改三個", save=True) as doc:
    change(doc)
c = doc.result["files"]["圖.dxf"]
A, B = Dxf(first), Dxf.open(f)
say(
    set(c["changed"]) == {X[0], L[3], D} and not c["deleted"] and not c["added"],
    "改了三個，清單就是那三個",
    c["changed"],
)
rest = [
    u.key for u in A.units if u.key in A.at and A.units[A.at[u.key]].sec == "ENTITIES" and u.key not in c["changed"]
]
say(all(A.raw(k) == B.raw(k) for k in rest) and len(rest) > 60, "沒動到的物件，原文一個位元組都沒變", len(rest))
two = f.read_bytes()


def bad():
    with E(f, "只准動文字", only=["圖層:G-TEXT"]) as doc:
        doc.entitydb[X[1]].dxf.text = "可以"
        doc.entitydb[L[0]].translate(1, 0, 0)


t = stop(bad)
say(
    "範圍以外" in t and L[0] in t and f.read_bytes() == two and not v.dirty(),
    "動到交代範圍以外就不存，檔案沒變",
    t[:80],
)


# ---- 範圍寫讀圖工具給的編號 ----
from read import Reader

R = Reader(f)
att = R.tag(R.rows("kind = 'ATTRIB'")[0])
ins = R.tag(R.rows("kind = 'INSERT' and ref is null")[0])
with E(f, "陰井改名", only=[att], save=False) as doc:
    V.obj(doc, f)(att).dxf.text = "A9"
say(
    doc.result["changed"].keys() == {ins[1:]},
    "範圍寫圖塊屬性的編號，只動那個屬性就過",
    (att, doc.result["changed"].keys()),
)
f.write_bytes(two)
for only, why in ((["#FFFFF"], "沒有 #FFFFF"), (["#ARCH|46"], "要去原檔改"), ([f"{ins}.99"], "沒有第 99 個")):

    def wrong():
        with E(f, "範圍寫錯", only=only):
            raise AssertionError("不該跑到這裡")

    say(why in (t := stop(wrong)), f"範圍的編號不對，改之前就說：{only[0]}", t)


def boom():
    with E(f, "寫到一半出錯") as doc:
        doc.entitydb[X[2]].dxf.text = "x"
        raise KeyError("中途")


try:
    boom()
except KeyError:
    say(f.read_bytes() == two, "中途出錯，檔案沒變")
with E(f, "加線、刪字、改字") as doc:
    new = doc.modelspace().add_line((0, 30), (9, 30), dxfattribs={"layer": "C-DRAN"}).dxf.handle
    doc.modelspace().delete_entity(doc.entitydb[X[5]])
    doc.entitydb[X[6]].dxf.text = "第三版"
c = doc.result["files"]["圖.dxf"]
say(
    (c["added"], c["deleted"], list(c["changed"])) == ([new], [X[5]], [X[6]]),
    "加、刪、改各認得出來",
    (c["added"], c["deleted"], list(c["changed"])),
)
u = v.undo(2)
g = ezdxf.readfile(f)
say(
    g.entitydb[X[0]].dxf.text == "字0"
    and g.entitydb[L[3]].dxf.start.y == 0
    and g.entitydb[D].dxf.text != "手打"
    and g.entitydb[X[6]].dxf.text == "第三版"
    and new in g.entitydb
    and X[5] not in g.entitydb,
    "只取消第 2 版：那三個改回去，第 3 版做的都還在",
    u,
)
say(not g.audit().errors, "取消之後的檔沒有錯誤")
k = v.back(1)
say(f.read_bytes() == first and k["v"] == 5 and len(v.log()) == 5, "退回第 1 版，一個位元組都不差；中間幾版還在", k)
v.back(3)
say(ezdxf.readfile(f).entitydb[X[6]].dxf.text == "第三版", "退回以後還能再往前走到第 3 版")
with E(f, "同一個字又改") as doc:
    doc.entitydb[X[6]].dxf.text = "又改一次"
u = v.undo(3)
say(
    u.get("stopped")
    and any(X[6] in s for s in u["files"]["圖.dxf"]["clash"])
    and ezdxf.readfile(f).entitydb[X[6]].dxf.text == "又改一次",
    "後面又改過同一個，就列出衝突、不自己選",
    u,
)
(W / "圖.dxf").write_bytes(first)
k = v.back(6)
say(k["kept"] and v.read(k["kept"], "圖.dxf") == first, "退回之前，沒存的會先存一版", k)

# ---- 合併別人改的 ----
v.back(1)
base = v.commits()[-1][:10]
n0 = len(v.log())
H = T / "他改的.dxf"
g = ezdxf.readfile(f)
g.entitydb[X[10]].dxf.text = "他改的字"
z = g.blocks.new("NEWB")
z.add_line((0, 0), (1, 1))
g.modelspace().add_blockref("NEWB", (30, 30), dxfattribs={"layer": "他的圖層"})
g.layers.add("他的圖層", color=4)
g.modelspace().delete_entity(g.entitydb[L[20]])
g.saveas(H)
with E(f, "我這邊也改") as doc:
    doc.entitydb[X[11]].dxf.text = "我改的字"
    mine = doc.modelspace().add_circle((33, 33), 2).dxf.handle
u = v.merge(H, n0)
g = ezdxf.readfile(f)
N = g.modelspace().query('INSERT[name=="NEWB"]')
say(
    g.entitydb[X[10]].dxf.text == "他改的字"
    and g.entitydb[X[11]].dxf.text == "我改的字"
    and g.entitydb[mine].dxftype() == "CIRCLE"
    and L[20] not in g.entitydb
    and len(N) == 1
    and len(g.blocks.get("NEWB")) == 1
    and "他的圖層" in g.layers
    and not g.audit().errors,
    "合併：兩邊的改動都在，圖塊和圖層一起帶過來",
    u,
)
hs = [e.dxf.handle for e in g.modelspace()]
say(
    len(hs) == len(set(hs)) and len(list(g.modelspace())) == 40 + 20 + 1 + 1 + 1 + 1 + 1 + 1 - 1,
    "編號沒有撞到，數量對得起來",
    len(hs),
)
say(
    "這邊已經刪掉" in str(v.merge(H, n0, who="又一次")) or v.merge(H, n0)["files"]["圖.dxf"]["already"],
    "同一份再合併一次，不會加兩份",
)
say(len(ezdxf.readfile(f).modelspace().query('INSERT[name=="NEWB"]')) == 1, "圖塊還是只有一個")
with E(f, "改同一個字") as doc:
    doc.entitydb[X[10]].dxf.text = "我也改這個"
u = v.merge(H, n0)
say(
    u.get("stopped") and X[10] in str(u["files"]) and ezdxf.readfile(f).entitydb[X[10]].dxf.text == "我也改這個",
    "兩邊改到同一個：列出來，不動手",
)

# ---- 對方存檔時開著另一張圖紙；值長得像代碼 ----
O = T / "兩張"
O.mkdir()
h = O / "b.dxf"
g = ezdxf.new("R2018")
g.units = 6
g.layers.add("5")
g.blocks.new("10").add_line((0, 0), (1, 0), dxfattribs={"color": 5, "layer": "5"})
g.layers.add("2")
m2 = g.modelspace()
I2 = [
    m2.add_blockref("10", (i, 0), dxfattribs={"color": 2 + 3 * (i % 2), "layer": "52"[i % 2]}).dxf.handle
    for i in range(6)
]
for n in ("甲", "乙"):
    l = g.layouts.new(n)
    l.page_setup(size=(420, 297), margins=(0, 0, 0, 0))
    [l.add_text(f"{n}{i}", height=5, dxfattribs={"insert": (20, 20 * i), "color": 5}) for i in range(3)]
g.layouts.delete("Layout1")
g.saveas(h)
w = V.Vault(O, make=True)
w.save("原本")
say(
    Dxf.open(h).needs(Dxf.open(h).at[I2[0]]) == {"10"}
    and Dxf.open(h).name_of(Dxf.open(h).units[Dxf.open(h).at[I2[0]]]) == "10",
    "圖層叫 5、顏色是 2 的，不會被當成編號或圖塊名",
)
z = ezdxf.readfile(h)
z.layouts.set_active_layout("乙" if z.active_layout().name == "甲" else "甲")
[
    z.paperspace(n).add_text(f"他在{n}加的", height=5, dxfattribs={"insert": (200, 100), "color": 5})
    for n in ("甲", "乙")
]
z.entitydb[I2[1]].dxf.insert = (1, 9)
z.saveas(T / "他開著另一張.dxf")
with E(h, "我改") as doc:
    doc.entitydb[I2[2]].dxf.color = 5
    doc.paperspace("甲").add_text("我在甲加的", height=5, dxfattribs={"insert": (300, 100)})
u = w.merge(T / "他開著另一張.dxf", 1)
g = ezdxf.readfile(h)
texts = lambda n: {e.dxf.text for e in g.paperspace(n).query("TEXT")}
say(
    texts("甲") == {"甲0", "甲1", "甲2", "他在甲加的", "我在甲加的"}
    and texts("乙") == {"乙0", "乙1", "乙2", "他在乙加的"}
    and tuple(g.entitydb[I2[1]].dxf.insert)[:2] == (1, 9)
    and not g.audit().errors,
    "對方存檔時開著另一張圖紙，加的東西還是放回對的那張",
    (texts("甲"), texts("乙"), u.get("files")),
)
z = ezdxf.readfile(h)
z.blocks.new("同名").add_circle((0, 0), 1)
z.modelspace().add_blockref("同名", (5, 5))
n = len(w.log())
z.saveas(T / "他加同名.dxf")
with E(h, "我也加同名的圖塊") as doc:
    doc.blocks.new("同名").add_circle((0, 0), 7)
    doc.modelspace().add_blockref("同名", (50, 5))
u = w.merge(T / "他加同名.dxf", n)
say(u.get("stopped") and "同名" in str(u["files"]), "兩邊各加了同名、內容不同的圖塊：列出來，不混在一起", u)

# ---- 核可 ----
n = len(v.log())
rec = v.approve(n, "王技師", "池子的部分看過")
say(
    rec["files"]["圖.dxf"] == hashlib.sha256(f.read_bytes()).hexdigest()
    and v.approved()["v"] == n
    and v.approved()["approved"][0]["by"] == "王技師",
    "核可記下誰、哪一版，綁在檔案的雜湊上",
)
with E(f, "核可之後又改") as doc:
    doc.entitydb[X[12]].dxf.text = "核可之後改的"
say(
    v.approved()["v"] == n
    and v.approved()["approved"][0]["files"]["圖.dxf"] != hashlib.sha256(f.read_bytes()).hexdigest(),
    "核可之後又改，看得出來現在這份沒有人核可過",
)

# ---- 證明 ----
p = v.prove(n)["files"]["圖.dxf"]
say(
    p["ok"] and p["changed"] == 1 and p["untouched"] == p["objects"] - 1 and all(not s["odd"] for s in p["picture"]),
    "證明：只有一個變，其他的原文、樣子、畫面都一樣",
    p["why"],
)
g = ezdxf.readfile(f)
g.entitydb[L[7]].translate(0.3, 0, 0)
g.layers.get("A-WALL").color = 1
g.header["$LTSCALE"] = 3
h = T / "偷改.dxf"
g.saveas(h)
p = V.prove(f, h, only=["圖層:G-TEXT"])
say(
    not p["ok"]
    and any(L[7] in s for s in p["outside"])
    and any("A-WALL" in s for s in p["settings"])
    and any("LTSCALE" in s for s in p["settings"]),
    "偷偷移一條線、改圖層顏色、改線型比例，全部抓得到",
    (p["outside"], p["settings"]),
)
f.write_bytes(h.read_bytes())
say(v.dirty() == ["圖.dxf"], "不經過工具改檔，看得出來有沒存的")
s = v.save("外面改的", only=["圖層:G-TEXT"], check=False)["files"]["圖.dxf"]
say(L[7] in s["outside"], "存的時候列出範圍以外的")
say(
    all(
        V.inside(
            [o],
            X[0],
            {"card": {X[0]: {"layer": "G-TEXT", "kind": "TEXT", "box": (0, 12, 0, 12)}}, "where": {X[0]: "D-01 平面"}},
        )
        for o in ("圖層:g-*", "圖:D-01", f"編號:{X[0]}", "框:-1,11,1,13", "種類:text")
    ),
    "範圍的五種寫法",
)
say("看不懂" in stop(lambda: V.inside(["圖成:A"], "1", {"card": {}, "where": {}})), "範圍寫錯會說")

# ---- 放在哪、DWG、毛病 ----
I = T / "別的repo/案子"
I.mkdir(parents=True)
subprocess.run(["git", "init", "-q", str(I.parent)])
shutil.copy(f, I)
say("另一個 git" in stop(lambda: V.Vault(I, make=True)), "放在別的 git 裡面會擋，不會混進公開的 repo")
(I.parent / ".gitignore").write_text("案子/\n")
say(not stop(lambda: V.Vault(I, make=True).save("可以")), "被忽略的資料夾就可以")
(W / "底圖.dwg").write_bytes(bytes(range(256)) * 50 + b"\r\n\n")
q = v.save("加底圖")
n = q["v"]
say("讀不出內容" in q["files"]["底圖.dwg"]["unread"], "讀不出來的檔也存得進去，而且會說")
(W / "底圖.dwg").write_bytes(b"x")
v.save("底圖換掉", check=False)
v.back(n)
say((W / "底圖.dwg").read_bytes() == bytes(range(256)) * 50 + b"\r\n\n", "DWG 一起存，退回一個位元組都不差")
with E(f, "把字搬去壓到別的字", check=True) as doc:
    doc.entitydb[X[14]].dxf.insert = (15.1, 12.05)
s = doc.result["files"]["圖.dxf"]
say(any("overlap" in x or "字" in x for x in s["worse"]), "改完多出來的毛病會列出來", s.get("worse"))
with E(f, "壓著的字換一個內容", check=True) as doc:
    doc.entitydb[X[14]].dxf.text = "字換"
s = doc.result["files"]["圖.dxf"]
say(
    not s["worse"] and any("字換" in x for x in s["still"]) and s["same"] > 60,
    "本來就壓著，換了內容不算新的毛病，但會說還在",
    (s["worse"], s.get("still"), s["same"]),
)
say(
    "原本就有，改過還在" in V.say_file("圖.dxf", s)[-1]
    or any("原本就有，改過還在" in x for x in V.say_file("圖.dxf", s)),
    "報告上看得到",
)
with E(f, "再搬一個字去壓", check=True) as doc:
    doc.entitydb[X[16]].dxf.insert = (17.1, 12.05)
s = doc.result["files"]["圖.dxf"]
say(s["worse"] and not s["still"], "真的新弄出來的，還是算新的", (s["worse"], s["still"]))
many = {**s, "worse": [f"毛病 {i}" for i in range(14)]}
say(any("還有 4 個新的毛病" in x for x in V.say_file("圖.dxf", many)), "新的毛病很多時，不會只列一部分又不說")
say(v.git("remote") == "" and "沒有 v99" in stop(lambda: v.rev("v99")), "沒有設遠端；版次寫錯會說")

# ---- 換行是 CRLF 的檔（AutoCAD 存的多半是） ----
C = T / "crlf"
C.mkdir()
(C / "a.dxf").write_bytes(first.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
a0 = (C / "a.dxf").read_bytes()
with E(C / "a.dxf", "改一個字") as doc:
    doc.entitydb[X[3]].dxf.text = "改"
a1 = (C / "a.dxf").read_bytes()
say(
    a1.count(b"\n") == a1.count(b"\r\n") and len(doc.result["files"]["a.dxf"]["changed"]) == 1, "CRLF 的檔改完還是 CRLF"
)
w = V.Vault(C)
w.back(1)
say((C / "a.dxf").read_bytes() == a0, "CRLF 的檔退回一個位元組都不差")

# ---- 物件編號：兩邊從同一版各自加東西，拿到的編號會一樣；圖塊的屬性和結尾記號也有自己的編號 ----
import logging, re

warned = []
H = logging.Handler()
H.emit = lambda x: warned.append(x.getMessage())
logging.getLogger("ezdxf").addHandler(H)
logging.getLogger("ezdxf").propagate = False


def clean(p):
    """編號沒有重複、檔頭的下一個編號夠大、ezdxf 讀了沒有話說。"""
    warned.clear()
    d = Dxf.open(p)
    doc = ezdxf.readfile(p)
    seed = int(re.search(rb"\$HANDSEED\s+5\s+(\w+)", d.data)[1], 16)
    return not d.twice and seed > d.top() and not [x for x in warned if "non-unique" in x], doc


def more(p, tag, x):
    d = ezdxf.readfile(p)
    m = d.modelspace()
    [
        m.add_blockref("MH", (x + i, 40), dxfattribs={"layer": "C-DRAN"}).add_auto_attribs({"NO": f"{tag}{i}"})
        for i in range(5)
    ]
    m.add_line((x, 50), (x + 5, 50), dxfattribs={"layer": "C-DRAN"})
    return d


K = T / "編號"
K.mkdir()
g = K / "圖.dxf"
g.write_bytes(first)
k = V.Vault(K, make=True)
k.save("第一版", check=False)
more(g, "他", 0).saveas(T / "他.dxf")
more(g, "我", 20).saveas(g)
k.save("我們加的", check=False)
q = k.merge(T / "他.dxf", "v1", who="技師")
ok, doc = clean(g)
A = sorted(a.dxf.text for e in doc.modelspace().query("INSERT") for a in e.attribs)
say(
    ok and A == sorted(["A1", *(f"他{i}" for i in range(5)), *(f"我{i}" for i in range(5))]),
    "兩邊各加五個有屬性的圖塊，合起來一個都沒少，編號不重複",
    (q.get("files"), A, warned[:3]),
)
g.write_bytes(re.sub(rb"(\$HANDSEED\s+5\s+)\w+", rb"\g<1>30", g.read_bytes(), count=1))
k.save("檔頭的下一個編號被寫錯", check=False)
had = len(ezdxf.readfile(T / "他.dxf").modelspace())
with E(g, "加一條線") as doc:
    doc.modelspace().add_line((0, 60), (5, 60))
ok, doc = clean(g)
c = doc.result if hasattr(doc, "result") else None
say(
    ok and len(doc.modelspace()) == had + 6 + 1,
    "檔頭的編號起點太小，改完一個物件都沒少，順便改成對的",
    (len(doc.modelspace()), had, warned[:3]),
)

d4 = ezdxf.readfile(g)
[d4.layers.add(n) for n in ("他的圖層", "空的圖層")]
d4.modelspace().add_line((0, 70), (5, 70), dxfattribs={"layer": "他的圖層"})
d4.saveas(T / "他2.dxf")
q = k.merge(T / "他2.dxf", "v5" if len(k.log()) >= 5 else f"v{len(k.log())}", who="技師")
D4 = ezdxf.readfile(g)
say(
    "他的圖層" in D4.layers and "空的圖層" not in D4.layers and "「空的圖層」沒有東西在用" in V.say("merge", q),
    "他新加的圖層：有在用的帶過來，空的不帶，但會說",
    V.say("merge", q),
)

# ---- Codex 不准在它的工作資料夾最上層建 .git：版本換個地方放，其他都一樣 ----
B = T / "不准建 .git"
B.mkdir()
(B / ".git").write_text("這裡建不了 git", encoding="utf-8")  # 有一個同名的檔，git init 一樣會失敗
(B / "圖.dxf").write_bytes(first)
b = V.Vault(B, make=True)
b.save("第一版", check=False)
with E(B / "圖.dxf", "加一條線") as doc:
    doc.modelspace().add_line((0, 80), (5, 80))
b = V.Vault(B)
b.back("v1")
say(
    (B / V.ALT).is_dir()
    and len(b.log()) == 3
    and (B / "圖.dxf").read_bytes() == first
    and [p.name for p in b.drawings()] == ["圖.dxf"],
    "建不了 .git 的地方，存、改、退回一樣能用，版本庫自己不會被存進去",
    (len(b.log()), b.files(None), sorted(p.name for p in B.iterdir())),
)

# ---- 案子裡有好幾張圖、底圖：看得出他改的是哪一張 ----
N = T / "好幾張"
(N / "圖").mkdir(parents=True)
(N / "case.toml").write_text('title = "x"\nbrief = "需求"\n', encoding="utf-8")
(N / "圖/平面.dxf").write_bytes(first)
d2 = ezdxf.new("R2018")
[d2.modelspace().add_circle((i, 0), 1) for i in range(30)]
d2.saveas(N / "圖/剖面.dxf")
V.Vault(N / "圖", make=True).save("第一版", check=False)
say((N / ".git").is_dir() and not (N / "圖/.git").exists(), "圖放在案子的子資料夾，版本還是存在案子裡")
d3 = ezdxf.readfile(N / "圖/平面.dxf")
d3.entitydb[X[2]].dxf.text = "技師改"
d3.saveas(T / "回傳-final2.dxf")
q = V.Vault(N).merge(T / "回傳-final2.dxf", "v1", who="技師")
say(
    q["merge"] == "圖/平面.dxf" and "技師改" in (N / "圖/平面.dxf").read_text(encoding="utf-8"),
    "檔名改掉了，照物件編號看得出是哪一張",
    q.get("merge"),
)

# ---- 改圖時常用的兩個小工具：換字、刪掉 ----
H = T / "小工具"
H.mkdir()
d = ezdxf.new("R2018", setup=True)
m = d.modelspace()
t1 = m.add_text("溝底 22.72", height=1).dxf.handle
t0 = m.add_text("淨寬 1,200。", height=1, dxfattribs={"insert": (0, 40)}).dxf.handle
t2 = m.add_mtext("溝底 122.72\\P又寫 22.72").dxf.handle
b = d.blocks.new("EL")
b.add_attdef("高程", (0, 0), height=1)
i1 = m.add_blockref("EL", (5, 5))
i1.add_auto_attribs({"高程": "EL.22.72"})
at = i1.attribs[0].dxf.handle
i1 = i1.dxf.handle
b = m.add_multileader_mtext("Standard")
b.set_content("溝底 22.72")
b.add_leader_line(mleader.ConnectionSide.left, [Vec2(-3, -3)])
b.build(insert=Vec2(9, 9))
l1 = b.multileader.dxf.handle
dm = m.add_linear_dim(base=(0, 5), p1=(0, 0), p2=(4, 0)).render().dimension.dxf.handle
pp = d.layout("Layout1").add_text("圖紙上的字", height=1).dxf.handle
d.layout("Layout1").add_text("另一行", height=3, dxfattribs={"insert": (0, 9)})
d.saveas(H / "a.dxf")


def run(code, *more):
    p = subprocess.run(
        [sys.executable, "cad.py", "edit", str(H / "a.dxf"), "-", "-m", "試", *more],
        input=code,
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    return p.returncode, p.stdout + p.stderr


c, o = run(f'swap("#{t1},#{t2},#{i1},#{l1}", "22.72", "22.70")')
q = ezdxf.readfile(H / "a.dxf")
say(
    c == 0
    and q.entitydb[t1].dxf.text == "溝底 22.70"
    and q.entitydb[t2].text == "溝底 122.72\\P又寫 22.70"
    and q.entitydb[at].dxf.text == "EL.22.70"
    and q.entitydb[l1].context.mtext.default_content == "溝底 22.70",
    "swap：字、多行字、屬性、引線一次換；122.72 裡面的不換",
    o[-400:],
)
was = (H / "a.dxf").read_bytes()
bad = [
    run(f'swap("#{t1},#{t2}", "22.72", "9")'),
    run(f'swap("#{dm}", "4", "5")'),
    run(f'swap("#{t0}", "200", "350")'),
    run(f'drop("#{at}")'),
    run(f'drop("#{pp}")', "--only", f"#{t1}"),
]
say(
    all(c == 2 for c, _ in bad)
    and (H / "a.dxf").read_bytes() == was
    and all(x in o for x, (_, o) in zip(("上面沒有「22.72」", "是量出來的", "千分位", "不能單獨刪", "範圍以外"), bad)),
    "上面沒有舊的字、標註、只刪屬性、超出範圍：都整個不算，說得出原因",
    bad,
)
c, o = run(f'drop("#{pp},#{t1}")')
q = ezdxf.readfile(H / "a.dxf")
say(c == 0 and pp not in q.entitydb and t1 not in q.entitydb, "drop：圖紙上的、模型裡的一次刪", o[-300:])
# ---- 證明不能只看改過的：少了、多了、還沒存的都要說 ----
K = T / "少一張"
K.mkdir()
[ezdxf.new("R2018").saveas(K / n) for n in ("a.dxf", "b.dxf")]
z = V.Vault(K, make=True)
z.save("兩張")
(K / "b.dxf").unlink()
z.save("少了一張")
q = z.prove("v1", "v2", picture=False)
say(q["gone"] == ["b.dxf"] and not V.proved(q) and "少了 b.dxf" in V.say("prove", q), "整張圖不見了，證明不能過", q)
ezdxf.new("R2018").saveas(K / "c.dxf")
z.save("多了一張")
n = ezdxf.readfile(K / "a.dxf")
n.modelspace().add_line((0, 0), (1, 1))
n.saveas(K / "a.dxf")
q = z.prove("v2", "v3", picture=False)
t = V.say("prove", q)
say(
    q["new"] == ["c.dxf"] and q["unsaved"] == ["a.dxf"] and "沒得比" in t and "還有沒存的改動" in t and V.proved(q),
    "多出來的圖沒得比、還沒存的改動不在證明裡，都要說",
    (q, t),
)
q = {w: stop(lambda: z.approve(1, w, "可以")) for w in ("Claude", "gpt-6.3", "審圖 agent", "AI", "", "自動核可")}
say(all("agent 不能自己核可" in x for x in q.values()), "agent 用自己的名字核可，擋下來", q)
say(z.approve(1, "Kai 王", "v1 可以")["by"] == "Kai 王", "名字裡剛好有 ai 的人，照樣可以核可")
big, V.BIG = V.BIG, 1
n.modelspace().add_line((0, 0), (2, 2))
n.saveas(K / "a.dxf")
q = z.save("大檔")
V.BIG = big
say(
    q["files"]["a.dxf"].get("unchecked")
    and "沒有查有沒有改出新的毛病" in "\n".join(V.say_file("a.dxf", q["files"]["a.dxf"])),
    "大檔存的時候沒有查新的毛病，要說出來",
    q,
)
print(f"{sum(r)}/{len(r)}")
