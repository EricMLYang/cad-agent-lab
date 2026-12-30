"""不用準備就能審：只給圖檔，題目從圖上來；改過以後只問受影響的；一個資料夾好幾張圖也不會弄混。"""

import base64, gzip, json, re, shutil, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import ezdxf, ledger as led, review_page as rp, undecided, vault as V
from read import Reader

T = Path(tempfile.mkdtemp()).resolve()
r = []
LONG = "1. 溝底高程照設計。\\P2. 圖上的尺寸單位是公尺，標高是假設的基準。\\P3. 放流管接既有人孔，管底高程要先試挖確認。\\P4. 要不要在出口加逆止閥？"


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def cad(*a, text=None):
    q = subprocess.run([sys.executable, str(R / "cad.py"), *map(str, a)], capture_output=True, text=True, input=text)
    return q.returncode, q.stdout, q.stderr


LIST = """待設計者決定
1. 滯洪池離圍牆只有 1.20 m，夠不夠施工，請確認。
2. 放流管要接哪一個人孔，沒有資料。
3. 沉砂池多久清一次，請指定。"""


def draw(f, labels, note="", marks=(), name="", view=True, lines=(), title=()):
    """一張小圖：模型裡幾條線和幾個字，圖紙上一個視埠、一欄說明、幾個三角形編號。"""
    d = ezdxf.new("R2018", setup=True, units=6)
    m = d.modelspace()
    m.add_lwpolyline([(4, 4), (19, 4), (19, 12), (4, 12)], close=True)
    for a, b in lines:
        m.add_line(a, b)
    for t, at in labels:
        m.add_text(t, height=0.4, dxfattribs={"insert": at})
    for n, (x, y) in marks:
        m.add_lwpolyline([(x - 0.6, y - 0.4), (x + 0.6, y - 0.4), (x, y + 0.7)], close=True)
        m.add_text(n, height=0.4, dxfattribs={"insert": (x - 0.15, y - 0.25)})
    p = d.layouts.get("Layout1")
    d.layouts.rename("Layout1", "D-01 平面圖")
    p.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    p.add_lwpolyline([(10, 10), (410, 10), (410, 287), (10, 287)], close=True)
    if view:
        p.add_viewport(center=(150, 150), size=(260, 200), view_center_point=(15, 10), view_height=20)
    if note:
        p.add_mtext(note, dxfattribs={"char_height": 3, "insert": (300, 270), "width": 100})
    for t, at in title:
        p.add_text(t, height=3, dxfattribs={"insert": at})
    if name:
        b = d.blocks.new("TB")
        b.add_line((0, 0), (90, 0))
        b.add_attdef("工程名稱", (2, 5), height=3)
        p.add_blockref("TB", (300, 20)).add_auto_attribs({"工程名稱": name})
    f.parent.mkdir(parents=True, exist_ok=True)
    d.saveas(f)
    return f


ITEMS = lambda d: {q["q"]: q for q in d["items"]}
TEXT = [("滯洪池", (10, 8)), ("離圍牆 1.20 m", (20, 6)), ("放流管 φ300", (22, 9)), ("池底 EL.21.35", (6, 5))]
todo = lambda d: [q for q in d["items"] if not (q.get("past") or {}).get("same")]


def answer(d, by="王小明"):
    """照網頁的格式回：每一題都選第一個答案。"""
    no = lambda q: f"（{d['sheets'][q['sheet']]['n'].split()[0]}）" if q["sheet"] is not None else ""
    return "\n".join(
        [f"【審圖回覆】{d['title']}", f"檔案 {d['file']}，版本 {d['ver']}-{d['q']}", f"看的人：{by}", ""]
        + [f"{q['id']}. {q['q']}{no(q)}\n   → {q['answers'][0][0] if q['answers'] else '沒有'}" for q in d["items"]]
    )


# ---- 什麼都沒準備，題目從圖上來 ----
f = draw(T / "一/圖.dxf", TEXT, LIST, [("1", (21, 5)), ("2", (23, 10))], name="測試工程")
c, o, e = cad("review", f)
d = led.from_html(f.with_name("圖_審圖.html"))
I = ITEMS(d) if d else {}
say(c == 0 and d and "圖_審圖.html" in o, "只給一個圖檔就有審圖頁，照圖名取名字", o + e)
say(
    sum(bool(q.get("auto")) for q in I.values()) >= 3
    and all(any(w in q for q in I) for w in ("離圍牆只有 1.20 m", "要接哪一個人孔", "多久清一次")),
    "圖上「待設計者決定」的每一條都變成題目，不用另外寫",
    list(I),
)
q = next((q for t, q in I.items() if "離圍牆" in t), {})
L = {x["no"]: x for x in undecided.listed(Reader(f, quiet=True))}
say(q.get("sheet") == 0 and q.get("type") == "決定" and L["1"]["sure"], "照三角形編號指到圖上的那個地方", L.get("1"))
x = undecided.listed(
    Reader(
        draw(T / "一條/圖.dxf", TEXT, "待設計者決定（接 D-01）\n17. 放流管要不要加逆止閥？", [("17", (23, 10))]),
        quiet=True,
    )
)
say(
    [(q["no"], q["text"], q["sure"]) for q in x] == [("17", "放流管要不要加逆止閥？", True)],
    "清單只有一條，也認得編號，標題不混進題目裡",
    x,
)
q = next(q for t, q in I.items() if "多久清一次" in t)
say(not L["3"]["at"] and "spots" not in q and q["sheet"] == 0, "圖上找不到地方的不亂指，指到說明欄那一條", L["3"])
say(d["title"] == "測試工程", "標題自己讀圖簽上的工程名稱", d["title"])
say(any(q["type"] == "意見" for q in I.values()), "固定要問的也有：哪裡一看就不像")

g = draw(
    T / "二/門.dxf", [("門框大樣", (6, 8)), ("寬 0.90 m", (8, 6))], title=[("工程名稱：某辦公室裝修工程", (300, 30))]
)
d = rp.make(g)[1]
say(d["title"] == "某辦公室裝修工程", "圖簽沒有用屬性的，也讀得到工程名稱", d["title"])
say(
    not [q for q in d["items"] if "水" in q["q"] or "排水" in q["q"]],
    "跟水無關的圖不問水",
    [q["q"] for q in d["items"]],
)
say(not d.get("water"), "也不放水")
g = draw(T / "二/空框.dxf", TEXT, view=False)
d = rp.make(g)[1]
say(
    d["sheets"][0]["n"] == "模型空間" and len(d["sheets"][0]["g"]) > 3,
    "圖紙上只有圖框、沒有視埠：先看模型空間，不會第一眼是空的",
    [s["n"] for s in d["sheets"]],
)

# ---- 手寫的題目只補圖上沒有的 ----
J = {
    "items": [
        {
            "type": "決定",
            "kind": "水排不出去",
            "q": "放流管接東側人孔可以嗎？",
            "list": ["2"],
            "answers": [["可以", 0], ["不行", 1]],
        }
    ]
}
(T / "一/review.json").write_text(json.dumps(J, ensure_ascii=False), encoding="utf-8")
Q = [q["q"] for q in rp.make(f)[1]["items"]]
say(
    not any("要接哪一個人孔" in q for q in Q) and any("離圍牆" in q for q in Q) and Q[0] == "放流管接東側人孔可以嗎？",
    "review.json 說「這題就是圖上第 2 條」，就不問兩次；沒說到的還是會問",
    Q,
)
two = draw(T / "三/兩欄.dxf", TEXT, LIST)
x = ezdxf.readfile(two)
p = x.layouts.new("D-02 剖面圖")
p.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
p.add_viewport(center=(150, 150), size=(260, 200), view_center_point=(15, 10), view_height=20)
p.add_mtext(
    "待設計者決定\n1. 牆厚沒有給，請指定。\n2. 沉砂面高程請確認。",
    dxfattribs={"char_height": 3, "insert": (300, 270), "width": 100},
)
x.saveas(two)
(T / "三/review.json").write_text(json.dumps(J, ensure_ascii=False), encoding="utf-8")
Q = [q["q"] for q in rp.make(two)[1]["items"]]
say(
    any("沉砂面高程請確認" in q for q in Q) and not any("要接哪一個人孔" in q for q in Q),
    "兩張圖各有一欄、都有第 2 條：只寫號碼的是第一欄那條，另一欄的照問",
    Q,
)
J["items"][0]["sheet"] = "D-09"
(T / "三/review.json").write_text(json.dumps(J, ensure_ascii=False), encoding="utf-8")
try:
    rp.make(two)
    no = ""
except rp.Stop as e:
    no = str(e)
draw(T / "三/另一張.dxf", TEXT)
w = rp.make(two)[2]
say(
    "D-09" in no and any("第 1 題" in t and "D-09" in t for t in w),
    "題目寫的圖紙不在這張圖上：只有一張圖就停下來，有別張圖就說跳過了哪一題",
    (no, w),
)

# ---- 改一處再看，只問受影響的 ----
W = T / "四"
f = draw(
    W / "圖.dxf",
    [*TEXT, ("池底 EL.21.35", (24, 3))],
    LIST,
    [("1", (21, 5)), ("2", (23, 10))],
    lines=[((20, 4), (24, 4))],
)
v = V.Vault(W, make=True)
v.save("第一版")
d = rp.make(f)[1]
led.Ledger(f).add(answer(d))
say(not todo(rp.make(f)[1]), "沒有改圖，再出一次就沒有要答的", [q["q"] for q in todo(rp.make(f)[1])])


def edit(say_, fn):
    with V.edit(f, say_, check=False) as doc:
        fn(doc.modelspace())


def near_text(m):  # 三角形 1 旁邊的一個字
    next(t for t in m.query("TEXT") if "圍牆" in t.dxf.text).dxf.text = "離圍牆 1.25 m"


edit("改旁邊的字", near_text)
q = [x["q"] for x in todo(rp.make(f)[1])]
say(
    len(q) == 2 and "「1.20」改成「1.25」" in q[0] and "舊的還寫在 1 處" in q[1],
    "旁邊只改一個數字：問那個改動，和說明欄還留著的舊數字，其他都不用重答",
    q,
)
d = rp.make(f)[1]
led.Ledger(f).add(answer(d))
edit("搬線", lambda m: m.query("LINE").first.translate(0, 0.8, 0))
q = [x["q"] for x in todo(rp.make(f)[1])]
say(
    any("離圍牆只有 1.20 m" in x for x in q) and any("往上 0.8 m" in x for x in q),
    "旁邊的線條動了：那一條要再看一次",
    q,
)
led.Ledger(f).add(answer(rp.make(f)[1]))
edit(
    "只改一處池底",
    lambda m: setattr(next(t for t in m.query("TEXT") if "池底" in t.dxf.text).dxf, "text", "池底 EL.21.25"),
)
q = {x["q"]: x for x in todo(rp.make(f)[1])}
k = next((x for x in q if "舊的還寫在" in x), "")
say(k and "21.35" in k and q[k]["sheet"] is not None, "改掉的數字別處還寫著：出一題，指到那個地方", list(q))
led.Ledger(f).add(answer(rp.make(f)[1]))
edit("加一條線", lambda m: m.add_line((2, 8), (8, 8)))
q = {x["q"]: x for x in todo(rp.make(f)[1])}
say(any("碰到以前沒碰到的東西" in x for x in q), "新加的線穿過池牆：出一題", list(q))

edit("加說明", lambda m: m.add_mtext(LONG, dxfattribs={"insert": (4, 18), "char_height": 0.3, "width": 20}))
d = rp.make(f)[1]
led.Ledger(f).add(answer(d))
edit(
    "寫回決定",
    lambda m: setattr(m.query("MTEXT").first, "text", LONG.replace("要不要在出口加逆止閥？", "決定：照圖上，不加。")),
)
q = [x["q"] for x in todo(rp.make(f)[1]) if "改成" in x["q"]]
say(
    len(q) == 1
    and "要不要在出口加逆止閥？」改成「" in q[0]
    and "決定：照圖上，不加。」" in q[0]
    and "溝底高程" not in q[0],
    "整段說明只改最後一句：題目問的是那一句，看得出前後差在哪",
    q,
)

# ---- 放水沒有跑，要說沒有跑 ----
d = rp.make(f)[1]
say(
    not d["water"] and "有效面積" in d["dry"] and any("放水沒有跑" in w for w in rp.make(f)[2]),
    "數字不夠、放水沒有跑：頁面和指令都說沒有跑、缺什麼",
    d.get("dry"),
)
say(d and not rp.make(T / "二/門.dxf")[1]["dry"], "跟水無關的圖不會說「放水沒有跑」")

# ---- 本來對得起來、改了以後對不起來的數字 ----
S1 = T / "六"
(S1 / "需求").mkdir(parents=True)
(S1 / "需求/需求.md").write_text("滯洪池長 15.00 m、寬 8.00 m。池底 EL.21.35。\n", encoding="utf-8")
g = draw(S1 / "圖.dxf", [("池底 EL.21.35", (6, 5)), ("長 15.00 m", (10, 8)), ("寬 8.00 m", (20, 6))])
d = rp.make(g)[1]
led.Ledger(g).add(answer(d))
m = ezdxf.readfile(g)
next(t for t in m.modelspace().query("TEXT") if "15.00" in t.dxf.text).dxf.text = "長 14.00 m"
m.save()
q = [x["q"] for x in todo(rp.make(g)[1])]
say(any("14.00" in x for x in q), "本來跟需求一樣、改了以後不一樣的數字：會再問", q)


# ---- 圖上沒提到的事：有池子、有平台，整套圖卻找不到地下水、集水分區那些字，才問 ----
def silent(n, *more):
    f = draw(
        T / f"沒提{n}/圖.dxf",
        [("滯洪池", (10, 8)), ("整地平台", (14, 6)), *((t, (5, 5 + k)) for k, t in enumerate(more))],
    )
    return [q["q"] for q in rp.make(f)[1]["items"] if q["kind"] == "圖上沒提的"]


L = silent(0)
say(
    len(L) == 3 and all(any(k in q for q in L) for k in ("地下水位", "集水分區", "平台")),
    "圖上沒提地下水、集水分區、平台的雨水：會問",
    L,
)
L = silent(1, "地下水位沒有給", "集 水 分 區 A", "平台雨水由北側截水溝收")
say(not L, "圖上提過的不問，字中間有空格的也認得", L)
L = silent(2, "地下一層外牆線")
say(sum("坡道" in q for q in L) == 1, "有地下室才問坡道的雨水", L)
h2 = draw(T / "屋/圖.dxf", [("臥室1", (10, 8)), ("一樓平面圖", (14, 6)), ("車道", (14, 8))])
L = [q["q"] for q in rp.make(h2)[1]["items"] if q["kind"] == "圖上沒提的"]
say(not L, "沒有排水設施的建築圖，不問這幾題", L)

# ---- 頁首照圖上寫的講，不替別人的圖說是誰畫的、審過沒有 ----
M = [
    rp.make(draw(T / f"標{n}/圖.dxf", TEXT, LIST, title=t))[1]["mark"]
    for n, t in enumerate(((), [("初稿，未經技師或建築師審核", (300, 20))]))
]
say(M == ["", "初稿，未經技師或建築師審核"], "圖上有寫初稿才說是初稿", M)

# ---- 沒有存過版本，在 AutoCAD 改完直接存檔的 ----
N = T / "七"
h = draw(N / "圖.dxf", TEXT, LIST, [("1", (21, 5)), ("2", (23, 10))])
Q1 = rp.make(h)[1]
led.Ledger(h).add(answer(Q1))
for n in range(3):
    m = ezdxf.readfile(h)
    next(t for t in m.modelspace().query("TEXT") if "圍牆" in t.dxf.text).dxf.text = f"離圍牆 1.3{n} m"
    m.saveas(h)
    o, d, w = rp.make(h)
q = [x["q"] for x in todo(d)]
say(
    len(q) <= 3 < len(Q1["items"]) and any("「1.20」改成「1.32」" in x for x in q) and d["since"],
    "沒有存版本也比得出改了哪裡，只問改到的",
    (len(Q1["items"]), q),
)
G_ = sorted(p.name for p in (N / ".審圖").iterdir())
say(
    len(G_) == 2 and any(Q1["ver"] in x for x in G_) and any(d["ver"] in x for x in G_),
    "只留兩份：有人回過的和最近送審的",
    G_,
)
shutil.rmtree(N / ".審圖")
w = rp.make(h)[2]
say(any("沒有留底" in x and "--since" in x for x in w), "真的沒有留底就說比不出來，和該怎麼補", w)
V.Vault(N, make=True).save("審過以後才存第一版")
say(
    (N / ".審圖").is_dir() and not any("審圖/" in x for x in V.Vault(N).files(1)),
    "留底不會存進版本",
    V.Vault(N).files(1),
)
m = ezdxf.readfile(f)
m.modelspace().add_line((0, 0), (1, 0))
m.saveas(f)  # 有存版本的案子，改完沒存就送審
rp.make(f)
say(
    (W / ".審圖").is_dir() and not any(".審圖" in x for x in V.Vault(W).dirty()),
    "有版本的案子：送審的這一版沒存過也留得住，而且不會混進版本",
    V.Vault(W).dirty(),
)

# ---- 一個資料夾好幾張圖 ----
W = T / "五"
for n in ("甲", "乙", "丙", "丁"):
    draw(W / f"{n}.dxf", [*TEXT, (f"{n}圖", (12, 6))], LIST)
c, o, e = cad("review", W)
P = [p["file"] for p in json.loads((W / "審查紀錄.json").read_text(encoding="utf-8"))["pages"]]
say(
    c == 0 and all((W / f"{n}_審圖.html").is_file() for n in "甲乙丙丁") and len(o.strip().splitlines()) == 4,
    "給資料夾就一張一頁，不會互相蓋掉",
    o + e,
)
say(sorted(P) == sorted(f"{n}.dxf" for n in "甲乙丙丁") and not list(W.glob("*.lock")), "同時做，紀錄一張都沒少", P)
d = led.from_html(W / "丙_審圖.html")
c, o, e = cad("reply", W, "-", text=answer(d))
A = {n: led.Ledger(W / f"{n}.dxf") for n in "甲丙"}
say(c == 0 and len(A["丙"].replies) == 1 and not A["甲"].replies, "回覆照版本碼自己找是哪一張，不會算到別張頭上", o + e)
c, o, e = cad("reply", W / "甲.dxf", "-", text=answer(d))
say(c == 2 and "審的是 丙.dxf" in e, "給錯張會說是哪一張", o + e)
say(not rp.make(W / "甲.dxf")[1]["items"][0].get("past"), "別張圖答過的，不會當成這張答過")
(W / "丙.dxf").rename(W / "丙（改）.dxf")
say(len(led.Ledger(W / "丙（改）.dxf").replies) == 1, "檔名改了，還認得以前的回覆")

# ---- 回覆後面那幾段不會混進最後一題 ----
t = (
    answer(d)
    + "\n試改過的數字：孔口直徑=0.11 池底=21.23\n   → 裝得下 87.6 m³、放得慢 0.034 cms\n放水沒有算的：\n   孔口塞住：圖上沒有堰長\n   雨停：沒有外水位\n另外標出來的：\n標1（D-01，x 5 y 6）池底\n   → 太低"
)
x = led.parse(t)
n = max(x["answers"])
say(
    x["answers"][n][1] == (d["items"][-1]["answers"][0][0] if d["items"][-1]["answers"] else "沒有"),
    "最後一題的答案不會多出別段的字",
    x["answers"][n],
)
say(
    x["tried"].startswith("孔口直徑=0.11 池底=21.23")
    and x["unrun"] == ["孔口塞住：圖上沒有堰長", "雨停：沒有外水位"]
    and len(x["pins"]) == 1,
    "試改過的數字、沒有算的，都收得到",
    (x["tried"], x["unrun"]),
)
c, o, e = cad("reply", W, "-", text=t)
say("--try 孔口直徑=0.11 池底=21.23" in o and "沒有看到結果" in o, "收回覆時說怎麼試、哪些沒算", o + e)


# ---- 什麼都沒準備的圖，每一題也要有位置和依據。問感想的不用 ----
def bare(f):
    """只給圖跑一次指令，回傳沒有位置或沒有依據的題目。圖上待決定的，要寫在哪張、第幾條；放水的指到水路上，附算式。"""
    d = Path(tempfile.mkdtemp(dir=T))
    shutil.copy(R / "cases" / f / "output.dxf", d / "圖.dxf")
    c, o, e = cad("review", d / "圖.dxf")
    x = re.search(r'<script id="data"[^>]*>([^<]+)<', (d / "圖_審圖.html").read_text(encoding="utf-8"))
    L = [q for q in json.loads(gzip.decompress(base64.b64decode(x[1])))["items"] if not q["open"]]
    at = lambda q: q["sheet"] is not None or q.get("w") or q.get("nums")
    why = lambda q: q["facts"] or q["cite"] or q.get("w")
    return f, len(L), [q["q"] for q in L if not at(q) or not why(q)]


with ThreadPoolExecutor(4) as pool:
    B = list(pool.map(bare, ("01_house/opus56", "02_channel/gpt63", "03_detention/opus56", "04_site_drainage/opus56")))
say(all(n > 3 and not lost for _, n, lost in B), "四套圖都不準備題目，每一題也都有位置和依據", B)
D = rp.make(draw(T / "撞/圖.dxf", [*TEXT, ("界樁 P1", (4, 11))], title=[("界樁", (320, 200))]))[1]  # 圖例也寫著界樁
q = next(q for q in D["items"] if q["kind"] == "單位或地界錯")
hi = [D["ents"][i][0] for i in q.get("hi", [])]
W = {x["handle"]: x["text"] for x in Reader(T / "撞/圖.dxf", quiet=True).rows("text is not null")}
say(
    q["box"] and [W[h] for h in hi] == ["界樁 P1"] and q["whole"],
    "問地界就帶到圖面上寫著界樁的地方，不是圖例，標黃色",
    (q["box"], hi),
)
S = [{"n": "A-01 一樓平面圖"}, {"n": "A-02 二樓平面圖"}, {"n": "A-03 剖面圖"}]
say(
    rp.where({"see": "平面"}, S, [], [], {})[0] == [[0, None, []], [1, None, []]]
    and rp.where({"see": "屋頂"}, S, [([], {})] * 3, [], {})[0] == [[0, None, []]]
    and rp.where({"see": "平面"}, [], [], [], {})[0] == [],
    "圖名對得上的看整張，都沒有就從第一張看起",
)

print(f"{sum(r)}/{len(r)}")
