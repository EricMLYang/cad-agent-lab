"""跟他開著的 AutoCAD 接起來：清單寫得對不對、他自己改的不會被改回去、他選的讀得回來、Windows 的外掛資料夾。
這台電腦有真的 CAD 才真的載入小工具，套用、存檔，再逐個物件跟改好的那一份比。"""

import contextlib, io, json, os, re, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
T = Path(tempfile.mkdtemp()).resolve()
import ezdxf, acad, index, dxf_diff as dd, realcad, verify
from read import Lost, Reader
from vault import Vault, edit

index.CACHE = T / "cache"
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def cli(*a):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        c = acad.main([str(x) for x in a])
    return c, o.getvalue() + e.getvalue()


# ── 給繪圖員載入的那一份 ──
s = acad.LSP.read_text(encoding="ascii")
say(s == acad.build(), "cad-agent.lsp 跟原稿 tools/acad.lsp 是同一版（不是的話跑 cad.py acad --build）")
bare = re.sub(r'"(?:\\.|[^"\\])*"', '""', re.sub(r"(?m)^;.*$", "", s))
say(
    s.isascii() and bare.count("(") == bare.count(")") and bare.count('"') % 2 == 0,
    "只有英數、括號成對：哪一國的 Windows 讀到的都一樣",
)
C = "AIN AIB AIL AIY AIA AIS AIR AIG AIH".split()
say(
    all(f"(defun c:{c} " in s for c in C)
    and not re.search(r"startapp|\(shell|vlax-create|http|dos_|\(load |vl-file-delete|\(eval ", s),
    "九個指令都在；不連線、不開別的程式、不刪檔、不執行清單裡的東西",
)
say(all(c in acad.how() for c in C[:8]), "說明裡每個指令都寫到")

# ── 中文 ──
x = '陰井 A1「溝底」100% "引號" \\P 換行\nφ30 ×2 許功蓋'
say(
    acad.enc(x).isascii() and '"' not in acad.enc(x) and "\\" not in acad.enc(x) and acad.dec(acad.enc(x)) == x,
    "字碼轉過去、轉回來一樣",
    acad.enc(x),
)
old = "".join(f"%{b:04X}" for b in "許功蓋 D-01".encode("cp950"))
say(acad.dec(old) == "許功蓋 D-01", "2021 以前的 AutoCAD 給的是 Big5 的位元組，也讀得回來", acad.dec(old))
say(
    acad.lit([1, 2.5, "a", None, acad.Dot((8, "0")), acad.Dot((10, (1.0, 2.0)))])
    == '(1 2.5 "a" nil (8 . "0") (10 1.0 2.0))',
    "寫成 AutoLISP 讀得回來的樣子",
)


# ── 查到的 ──
def drop(p):
    """把圖拖到 審圖.cmd 上：做出來的跟他真的拖一樣，只是不開瀏覽器。"""
    import domain, review_page as rp

    return rp.one((str(p), {}, "plain", domain.SET, False, True))


W = T / "案子"
shutil.copytree(
    R / "cases/04_site_drainage/opus56", W, ignore=lambda d, F: [f for f in F if f.startswith(".") or "審圖" in f]
)
f = W / "output.dxf"
c, o = cli(f)
v = verify.run(f)
L = acad.beside(f, ".agent").read_text(encoding="ascii").splitlines()
number = lambda L: sorted({int(m[1]) for l in L if (m := re.match(r"\((\d+) ", l))})
items = number(L[2:])
left = sorted(x["n"] for k in ("fix", "look") for x in v[k] if not x.get("aside"))
say(
    c == 0 and L[0].startswith('("CADAGENT" 1 "CHECK"') and items == left and left,
    "check 說要看哪幾項，清單就是哪幾項，號碼一樣；提醒和說過不改的不在裡面",
    (c, o[:200], items, left),
)
g = T / "拖進來/基地排水.dxf"  # 繪圖員手上只有圖和底圖，沒有題目、沒有需求
g.parent.mkdir()
shutil.copy(f, g)
[shutil.copy(x, g.parent) for x in W.glob("base_*.dxf")]
ok_, t, _ = drop(g)
cli(g)
again = lambda: [l for l in acad.beside(g, ".agent").read_text(encoding="ascii").splitlines()[2:] if l.startswith("(")]
one = again()
acad.beside(g, ".agent").unlink()
drop(g)
say(
    ok_ and len(one) > 5 and again() == one and "打 AIN" in t and "cad-agent.lsp" in t and "正開在 AutoCAD" not in t,
    "把圖拖到 審圖.cmd，網頁和 AutoCAD 的清單一次都做好，跟 cad.py acad 寫的一樣",
    (len(one), t),
)
g.with_suffix(".dwl").write_text("某某\nPC-01\n", encoding="cp950")
say("先存檔再拖一次" in drop(g)[1], "圖正開在 AutoCAD 裡，要說看的是上次存檔的樣子")
g.with_suffix(".dwl").unlink()
acad.write(g, "EDITS", "要改的", [])
was = acad.beside(g, ".agent").read_bytes()
t = drop(g)[1]
say(
    acad.beside(g, ".agent").read_bytes() == was and "AIN" not in t and ".agent" not in t,
    "要改的清單他還沒套用，拖圖審圖不可以蓋掉它",
    t,
)
os.utime(g, (g.stat().st_mtime, acad.beside(g, ".agent").stat().st_mtime + 9))
say("AIN" in drop(g)[1], "他套用完、存過檔了，就換成新查到的")
Q = Reader(f, quiet=True)
A = acad.checked(f, Q)[0]
tabs = {"Model", *Q.m["layouts"]} if isinstance(Q.m["layouts"], list) else {"Model", *dict(Q.m["layouts"])}
P = [(n, p) for n, _, P, _ in A for p in P]
tops = {x["handle"] for x in Q.rows("ref is null and parent is null")}
say(
    P and all(p[0] in tabs and set(p[5]) <= tops for _, p in P),
    "每一處都在真的有的配置上，指的都是選得到的物件",
    [p for p in P if p[1][0] not in tabs][:3],
)
hit = [(s, P) for _, s, P, _ in A if "處：(" in s]
at = [(float(a), float(b)) for a, b in acad.XY.findall(hit[0][0])] if hit else []
say(
    hit
    and len(hit[0][1]) == len(at)
    and all(
        p[1][0] < x < p[2][0] and p[1][1] < y < p[2][1] and p[2][0] - p[1][0] < 40 for p, (x, y) in zip(hit[0][1], at)
    ),
    "撞到的跳到那一點，不是整條溝",
    hit[:1],
)
c, o = cli(f, "--json")
say(
    re.match(rf"(要改|看一下) {left[0]}　", json.loads(o[o.index("{") :])["items"][0]["say"]),
    "加 --json 給程式讀",
    o[:200],
)


# ── 改好的：每一種都改一個 ──
def every(doc):
    """每一種動作都走過一次。"""
    msp = doc.modelspace()
    E = lambda t: [e for e in msp.query(t)]
    V = ezdxf.math.Vec3
    t = next(e for e in E("TEXT") if "22.72" in e.dxf.text)
    t.dxf.text = "22.70"
    q = E("MTEXT")[0]
    q.text += "\\P加一行：許功蓋 φ30" + "這一段很長，AutoCAD 一次讀不進來。" * 60
    p = next(e for e in E("LWPOLYLINE") if len(e) == 4)
    pts = p.get_points()
    p.set_points([pts[0], (pts[1][0] + 0.5, *pts[1][1:]), *pts[2:]])
    l = E("LINE")
    l[0].dxf.end += V(0.3, 0.2, 0)
    doc.layers.add("新圖層_測試", color=3)
    l[5].dxf.layer = "新圖層_測試"
    l[6].dxf.color = 1
    gone = l[8].dxf.handle
    msp.delete_entity(l[8])
    mid = next(e for e in E("TEXT") if e.dxf.halign == 1 or e.dxf.valign == 2)
    gone = (gone, mid.dxf.handle)
    msp.delete_entity(mid)
    c = E("CIRCLE")[0]
    c.dxf.radius *= 1.5
    i = next(e for e in E("INSERT") if e.attribs)
    i.translate(1, 0, 0)
    y = doc.layout("D-01 基地排水平面配置圖")
    k = next(e for e in y if e.dxftype() in ("TEXT", "MTEXT"))
    k.translate(2, 1, 0)
    m = next(e for e in E("MULTILEADER") if "22.72" in e.context.mtext.default_content)
    m.context.mtext.default_content = m.context.mtext.default_content.replace("22.72", "22.70")
    d = {"layer": "G-TEXT"}
    msp.add_line((330, 150), (335, 152), dxfattribs=d)
    msp.add_text("新加的字 φ200", height=0.5, dxfattribs={**d, "style": t.dxf.style, "rotation": 30}).set_placement(
        (331, 151)
    )
    msp.add_mtext("新的多行\\P第二行", dxfattribs={**d, "char_height": 0.5, "insert": (332, 153)})
    msp.add_lwpolyline([(330, 155), (331, 155), (331, 156, 0, 0, 0.5)], close=True, dxfattribs=d)
    msp.add_lwpolyline([(330 + i / 10, 160 + i % 7) for i in range(200)], dxfattribs=d)
    y.add_circle((50, 50), 5, dxfattribs=d)
    widen(doc)
    return gone, t.dxf.handle


def widen(doc):
    """填充的邊線往右拉 0.4，填充的範圍也是：相關聯的填充，邊線改好它會自己跟著變。"""
    h = next(e for e in doc.modelspace().query("HATCH") if len(e.paths.paths[0].source_boundary_objects) == 1)
    p = doc.entitydb[h.paths.paths[0].source_boundary_objects[0]]
    far = max(x for x, *_ in p.get_points())
    p.set_points([(x + 0.4 * (x == far), *q) for x, *q in p.get_points()])
    h.paths.paths[0].vertices = [(x + 0.4 * (x == far), *q) for x, *q in h.paths.paths[0].vertices]
    return h.dxf.handle, p.dxf.handle


w = T / "套用"
shutil.copytree(W, w)
g = w / "output.dxf"
acad.beside(g, ".agent").unlink()
his = w / "他的.dxf"
shutil.copy(g, his)
with edit(g, "每一種都改一個", check=False) as doc:
    gone, text = every(doc)
c, o = cli(his, "--edits", g)
L, hand, _ = acad.changed(his, str(g), Reader(his, quiet=True))
do = [o for x in L for o in x[3]]
say(
    c == 0 and not hand and len(L) == 20 and {o[0] for o in do} == {"M", "T", "P", "D", "N", "L", "W"},
    "每一種改法都寫得成動作：改欄位、改長文字、改形狀、刪、加、開新圖層",
    (c, o[:300], len(L), hand, {o[0] for o in do}),
)
say(
    next(o for o in do if o[0] == "M" and o[1] == text)[3] == [(1, "22.72", "22.70")]
    and {o[1]: o[2][2][0] for o in do if o[0] == "D"} == {gone[0]: 10, gone[1]: 11}
    and all(any(k == 0 for k, _ in o[2]) for o in do if o[0] in "MTPD"),
    "舊的、新的都寫著；每一個都附種類和圖層，編號一樣但不是同一個東西就不動。置中的字核對的是對齊點",
)
x = acad.beside(his, ".agent").read_text(encoding="ascii").splitlines()
say(
    number(x) == list(range(1, 21))
    and all(l.isascii() for l in x)
    and all(l.count("(") == l.count(")") for l in x if "%0028" not in l),
    "清單只有英數，每一處都有一行，括號成對",
)
word = [len(w) for l in x[2:] for w in re.findall(r'"([^"]*)"|[^\s()"]+', l)]
say(
    max(word) <= acad.WORD and sum(len(l) > acad.ROW for l in x[2:]) == 1 and sum(l.startswith('("%"') for l in x) >= 8,
    "太長的字切成小段：AutoCAD 的 read 一次讀不進兩千多個字元。一行太長的只有 200 個頂點那一條",
    (max(word), [len(l) for l in x[2:]]),
)
m = [
    (
        1,
        "看",
        [("Model", (0.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 0.0, 0.0), (1.0, 1.0, 0.0), (f"{i:X}",)) for i in range(60)],
        (),
    )
]
y = acad.lines(m)
say(
    len(y) > 1
    and max(map(len, y)) <= acad.ROW
    and y[1].startswith("(1 nil (")
    and sum(l.count('"Model"') for l in y) == 60,
    "地方太多，一行放不下的接在下一行，一個都不少",
    [len(l) for l in y],
)
acad.write(T / "長.dxf", "CHECK", "試", [(1, "說明「很長」" * 100, (), ()), (2, "短的 #2D7", (), ())])
say(
    {k: v[0] for k, v in acad.listed(T / "長.dxf").items()} == {1: "說明「很長」" * 100, 2: "短的 #2D7"},
    "長的說明，自己讀得回來",
    acad.listed(T / "長.dxf"),
)
say(
    cli(g)[0] == 0 and cli(g, "--edits")[0] == 0 and "v1" in cli(g, "--edits")[1],
    "同一個檔改的：自己找他開著的是哪一版，並說出來",
    cli(g, "--edits")[1][-300:],
)

n, say_ = next((n, s) for n, s, _, op in L if op == [("W",)])
rim = next(m for m, s, _, op in L if op[0][0] == "P" and f"第 {m} 處" in say_)
say(
    f"邊線（第 {rim} 處）" in say_ and "不用動手" in say_ and "跟著邊線自己變的 1 處" in o,
    "相關聯的填充：不叫他自己改，說是跟著哪一處變的",
    (say_, o[:300]),
)

# ── 做不到的要說，不能裝作會 ──
half = w / "半套"
half.mkdir()
shutil.copy(his, half / "圖.dxf")
new = ezdxf.readfile(his)
ARROW = next(e for e in new.modelspace().query("MULTILEADER") if "22.72" in e.context.mtext.default_content)
ARROW.context.mtext.default_content = ARROW.context.mtext.default_content.replace("22.72", "22.70")
v = ARROW.context.leaders[0].lines[0].vertices
v[0] = v[0] + ezdxf.math.Vec3(0, -0.5, 0)
new.saveas(half / "改好.dxf")
c, o = cli(half / "圖.dxf", "--edits", half / "改好.dxf")
L, hand, _ = acad.changed(half / "圖.dxf", str(half / "改好.dxf"), Reader(half / "圖.dxf", quiet=True))
say(
    len(L) == len(hand) == 1 and [x[0] for x in L[0][3]] == ["T", "X"] and "箭頭" in L[0][1] and "字照改" in L[0][1],
    "引線的字和箭頭都改：字照套，只有箭頭要他自己拉",
    (L, hand),
)
half.joinpath("改好.dxf").rename(T / "改好_半套.dxf")

with edit(g, "做不到的", check=False) as doc:
    h = doc.modelspace().query("HATCH")[3]  # 邊線沒有動，不會自己跟著變
    h.dxf.color = 1  # 顏色套得上去、範圍套不上去：整個要他自己改，不能只改一半
    h.paths.paths[0].vertices = (
        [(a + 1, b, c) for a, b, c in h.paths.paths[0].vertices] if hasattr(h.paths.paths[0], "vertices") else []
    )
    b = doc.modelspace().add_blockref("WARN", (300, 100), dxfattribs={"layer": "G-WARN"})
    b.add_attrib("NO", "9", (300, 100))
L, hand, _ = acad.changed(his, str(g), Reader(his, quiet=True))
say(
    len(hand) == 2
    and all("要你自己改" in L[n - 1][1] and L[n - 1][3][0][0] == "X" for n, _ in hand)
    and any("填充的範圍" in L[n - 1][1] for n, _ in hand),
    "填充的範圍、帶屬性的新圖塊套不上去：寫「要你自己改」",
    hand,
)

# ── 他自己也改了 ──
z = T / "一起改"
z.mkdir()
a = z / "圖.dxf"
shutil.copy(R / "cases/04_site_drainage/opus56/output.dxf", a)
Vault(z, make=True).save("第一版", by="對方", check=False)
one = ezdxf.readfile(a)
K = [e.dxf.handle for e in one.modelspace().query("LINE")[:9]]
with edit(a, "agent 改兩條、加一個", check=False) as doc:
    doc.entitydb[K[0]].dxf.color = 1
    doc.entitydb[K[1]].dxf.color = 2
    doc.modelspace().add_circle((300, 100), 2, dxfattribs={"layer": "0"})
mine = a.read_bytes()
d = one
d.entitydb[K[0]].dxf.color = 1  # 套用了一處
d.entitydb[K[2]].dxf.color = 5  # 他自己改的
d.modelspace().add_circle((300, 100), 2, dxfattribs={"layer": "0"})  # 我們加的，套用以後編號不一樣
d.saveas(a)
L, _, tell = acad.changed(a, "", Reader(a, quiet=True))
say(
    len(L) == 1 and L[0][3][0][1] == K[1] and any("他自己另外改了" in t for t in tell),
    "他套用了一部分、自己又改了別的：只剩沒套用的那一處，他改的不會被改回去",
    ([x[1] for x in L], tell),
)
c, o = cli(a, "--back")
say(c == 0 and "他動了" in o and Vault(z).log()[-1]["by"] == "他", "收回來：他存的當新的一版", o)
a.write_bytes(mine)

# ── DWG：編號一路不變 ──
import dwg

try:
    dwg.ready() if hasattr(dwg, "ready") else None
    k = T / "給我DWG"
    k.mkdir()
    dwg.to_dwg(his, k / "現場.dwg") if hasattr(dwg, "to_dwg") else dwg.convert(his, k / "現場.dwg")
    ok = (k / "現場.dwg").is_file()
except Exception as e:
    ok, why = False, e
if ok:
    import vault

    D = k / "現場.dwg"
    was = D.read_bytes()
    to, _ = vault.workcopy(D)
    with edit(to, "改字", check=False) as doc:
        doc.entitydb[text].dxf.text = "22.70"
    c, o = cli(D, "--edits")
    say(
        c == 0 and "1 處要改" in o and f"#{text}" in o and acad.original(to) == D and D.read_bytes() == was,
        "DWG：改的是旁邊那一份，清單寫給原本的 DWG，原檔沒動",
        o[:300],
    )
    shutil.copy(R / "cases/04_site_drainage/opus56/output.dxf", k / "x.dxf")
    dwg.convert(to, D)  # 他照改、存檔了
    c, o = cli(D, "--edits")
    say(
        c == 0 and "都有了" in o and not acad.beside(D, ".agent").is_file(),
        "他存檔以後再跑一次：說「都有了」，舊的清單收掉",
        o[:200],
    )
    c, o = cli(D, "--back")
    n = len(Vault(k).log())
    say(c == 0 and "收成" in o or "沒有要收的" in o, "收回來，之後接著改", o)
else:
    print("略過 DWG（這台電腦沒有轉檔程式）", why)

# ── 他在圖上交代的 ──
b = acad.beside(f, ".picked")
b.write_text(
    f"CADPICK 1 2 0 20261230.21024\nSHEET Model\nVIEW 100 200 180 260\nSAY {acad.enc('溝底改 22.70')}\n{text} TEXT\nFFFFF LINE\n"
    f"CADPICK 1 0 1 20261230.2105\nSHEET {acad.enc('D-02 排水縱斷面圖')}\nVIEW 0 0 210 148\nITEM {left[0]}\nSAY {acad.enc('業主要求的，不改')}\n",
    encoding="ascii",
)
c, o = cli(f, "--picked")
say(
    c == 1
    and "21:02" in o
    and "21:05" in o
    and "溝底改 22.70" in o
    and "cad.py marks" in o
    and f"#{text} 字" in o
    and "#FFFFF" in o
    and "還沒存檔" in o,
    "他選的、說的都讀得到；圖裡沒有的、還沒存檔的說出來",
    (c, o),
)
say(f"要改 {left[0]}" in o or f"看一下 {left[0]}" in o, "對清單某一項說的話，附上那一項是什麼", o)
Q = Reader(f, quiet=True)
say(
    Q.place("選的")["rows"][0]["handle"] == text and Q.place("畫面")["sheet"]["name"].startswith("D-02"),
    "別的指令把位置寫成「選的」「畫面」",
)
import marks

o = io.StringIO()
with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
    c = marks.main([str(f), str(b), "--json"])
    marks.main([str(f), str(b)])
q = json.loads(f.with_name("output_交辦.json").read_text(encoding="utf-8"))["items"]
say(
    len(q) == 1
    and q[0]["thing"] == "B2 溝底"
    and q[0]["ents"][0] == f"#{text}"
    and len(q[0]["do"]) == 4
    and "不算交辦" in o.getvalue(),
    "交辦單直接收他在 AutoCAD 交代的：選一個 22.72，就知道是 B2 的溝底、一共 4 處；收第二次不會重複",
    (q, o.getvalue()[:600]),
)
c, o = cli(f, "--done")
say(c == 0 and not b.is_file(), "做完清掉")
try:
    Q.place("選的")
    say(False, "他沒有交代，要說怎麼做")
except Lost as e:
    say("AIS" in str(e), "他沒有交代，要說怎麼做", e)

# ── 裝進 AutoCAD ──
import xml.etree.ElementTree as ET

d = T / "ApplicationPlugins"
o = acad.install(d)
q = ET.parse(d / acad.BUNDLE / "PackageContents.xml").getroot()
m = q.find("Components/ComponentEntry").get("ModuleName")
say(
    (d / acad.BUNDLE / m).read_bytes() == acad.LSP.read_bytes()
    and q.get("ProductCode")
    and q.find("Components/RuntimeRequirements").get("SeriesMin") == "R24.0",
    "外掛資料夾照官方的樣子，指到的檔真的在",
)
acad.uninstall(d)
say(not (d / acad.BUNDLE).exists() and d.is_dir(), "拿得掉，別人的外掛不動")
if os.name != "nt":
    c, o = cli("--install")
    say(c == 1 and "Windows" in o, "不是 Windows 就說要怎麼做")

# ── 真的 CAD ──
exe = next((p for k, p in realcad.engines() if k == "opencad"), None)
if exe:

    def there(name, src, go, out="存.dxf"):
        q = T / "真的" / name
        q.mkdir(parents=True)
        for x in src.parent.iterdir():
            if x.is_file() and x.suffix in (".dxf", ".dwg", ".agent"):
                shutil.copy(x, q)
        shutil.copy(acad.LSP, q)
        t = realcad.play(
            exe, q, [f"OPEN {q / src.name}", f'(load "{(q / acad.LSP.name).as_posix()}")', *go, f"SAVEAS {q / out}"]
        )
        return q, t

    def whole():
        V = Vault(w)
        good = T / "改好的.dxf"
        good.write_bytes(V.read("v2", "output.dxf"))
        assert cli(his, "--edits", good)[0] == 0
        q, t = there("全部套用", his, ["AIN", "AIY", "AIA", "(setq cga:head nil)", "AIA"])
        x = dd.compare(good, q / "存.dxf")
        return (
            not (x["changed"] or x["deleted"] or x["added"]),
            "改好 1 處" not in t,
            {k: x[k] for k in ("changed", "deleted", "added")},
            x["say"],
            t[-900:],
        )

    def moved():
        """清單寫的舊樣子跟圖上不一樣：一處都不能動。"""
        k = T / "被改過"
        k.mkdir()
        shutil.copy(his, k / "圖.dxf")
        acad.write(
            k / "圖.dxf",
            "EDITS",
            "試",
            [
                (1, "字不一樣", (), [("M", text, [(0, "TEXT"), (8, "G-TEXT")], [(1, "99.99", "11.11")])]),
                (2, "種類不一樣", (), [("D", text, [(0, "LINE")])]),
                (3, "沒有這個編號", (), [("M", "FFFFF", [(0, "TEXT")], [(1, "a", "b")])]),
            ],
        )
        q, t = there("不動", k / "圖.dxf", ["AIA"])
        x = dd.compare(k / "圖.dxf", q / "存.dxf")
        return (
            not (x["changed"] or x["deleted"] or x["added"]),
            "還要你看的 3 處" in t and t.count("沒有改：") == 3,
            t[-600:],
        )

    def torn():
        """有幾行讀不進來（AutoCAD 有長度上限）：那幾處不動、說出來，其他的照改。不可以只改一半。"""
        k = T / "讀不全"
        k.mkdir()
        shutil.copy(his, k / "圖.dxf")
        a, b, c = [e for e in ezdxf.readfile(his).modelspace().query("MTEXT") if len(e.text) > 2][:3]
        move = lambda e, new: ("T", e.dxf.handle, [(0, "MTEXT")], e.text, new)
        acad.write(
            k / "圖.dxf",
            "EDITS",
            "試",
            [
                (1, "兩個動作，第二行讀不進來", (), [move(a, "甲"), move(b, "乙" * 600)]),
                (2, "長的字少了一段", (), [move(b, "丙" * 600)]),
                (3, "好的", (), [move(c, "丁" * 600)]),
            ],
        )
        g = k / "圖.agent"
        L = g.read_text(encoding="ascii").splitlines()
        i = next(i for i, l in enumerate(L) if l.startswith("(1 "))
        L[i] = L[i][: L[i].index("(", 200 if len(L[i]) > 200 else 20)]  # 第 1 處斷掉
        j = next(i for i, l in enumerate(L) if l.startswith('("%" 2 '))
        del L[j]  # 第 2 處的長字少一段
        g.write_text("\r\n".join(L) + "\r\n", encoding="ascii", newline="")
        q, t = there("讀不全", k / "圖.dxf", ["AIN", "AIY", "AIA"])
        x = dd.compare(k / "圖.dxf", q / "存.dxf")
        new = ezdxf.readfile(q / "存.dxf").entitydb[c.dxf.handle].text
        return (
            [*x["changed"]] == [c.dxf.handle] and new == "丁" * 600,
            not (x["deleted"] or x["added"]) and "還要你看的" in t,
            (x["changed"], new[:20], t[-900:]),
        )

    def part():
        """引線的字照改、箭頭留給他拉，要說清楚；再打一次就往下走。改了一半的那處，他存檔以後再跑一次，只剩箭頭。"""
        q, t = there("半套", half / "圖.dxf", ["AIN", "AIY", "AIY", "AIL", ""])
        e = ezdxf.readfile(q / "存.dxf").entitydb[ARROW.dxf.handle]
        a = ezdxf.readfile(half / "圖.dxf").entitydb[ARROW.dxf.handle]
        L, hand, _ = acad.changed(half / "圖.dxf", str(T / "改好_半套.dxf"), Reader(half / "圖.dxf", quiet=True))
        return (
            "22.70" in e.context.mtext.default_content
            and e.context.leaders[0].lines[0].vertices[0].isclose(a.context.leaders[0].lines[0].vertices[0]),
            "剩下的請照說明自己改" in t and "[剩下的自己改]" in t,
            t[-900:],
        )

    def walk():
        """走過每一處、交代一句，圖不能因此變樣。"""
        q, t = there(
            "走一遍",
            f,
            ["AIN"] * 6
            + [
                "AIR",
                "這是故意的",
                "AIB",
                "AIG",
                text,
                f'(sssetfirst nil (ssadd (handent "{text}")))',
                "AIS",
                "溝底改 22.70，連動的一起改",
            ],
        )
        x = dd.compare(f, q / "存.dxf")
        shutil.copy(q / "output.picked", f.with_suffix(".picked"))
        p = acad.picked(f)
        return (
            not (x["changed"] or x["deleted"] or x["added"]),
            [y["say"] for y in p] == ["這是故意的", "溝底改 22.70，連動的一起改"]
            and p[1]["handles"] == [text]
            and p[0]["item"],
            (t[-500:], p),
        )

    with ThreadPoolExecutor(5) as X:
        a, b, c, d, e = [x.result() for x in [X.submit(k) for k in (whole, moved, walk, torn, part)]]
    say(e[0] and e[1], "真的 CAD：引線的字改好了，箭頭沒有亂動，說剩下的要他自己改", e)
    say(d[0] and d[1], "真的 CAD：清單有幾行讀不進來，那幾處整個不動、說出來，其他的照改", d)
    say(a[0] and a[1], "真的 CAD：全部套用、存檔，跟改好的那一份每個物件都一樣；清單重讀再套一次也不會多加", a[1:])
    say(b[0] and b[1], "真的 CAD：圖上跟清單寫的對不上，一處都不動，並說出來", b[1:])
    say(c[0], "真的 CAD：走過去看，圖不會變", c[2])
    say(c[1], "真的 CAD：打的中文、選的編號，agent 都讀得回來", c[2])
else:
    print("略過 真的載入一次（這台電腦沒有 CAD，或沒有設 CAD_ENGINE）")
print(f"{sum(r)}/{len(r)}")
