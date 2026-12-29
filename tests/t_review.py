"""審圖頁和審查紀錄：根據對不起來就不出題；回覆收得準；上次確認過、沒動到的才沿用；核可要有本人的話。"""

import hashlib, json, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import ledger as led, review_page as rp, vault as V
from kit import Drawing

T = Path(tempfile.mkdtemp()).resolve()
W = T / "案子"
W.mkdir()
f = W / "圖.dxf"
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def stop(fn, kind=(rp.Stop, V.Stop, led.Wrong)):
    try:
        fn()
        return ""
    except kind as e:
        return str(e)


# ---- 一張小圖：池子、兩處一樣的孔口說明、一條離得很遠的溝 ----
D = Drawing("測試工程", unit="公尺", date="2026-12-28")
s = D.sheet("D-01", "滯洪池", "1:100")
v = D.view(s, (12, 60, 300, 200), (15, 10), 100, "平面")
D.box(4, 4, 19, 12, "C-STRC")
D.ln((22, 2), (28, 2), "C-DRAN")
v.note("孔口 φ30 cm", (4, 8))
v.note("放流孔口 φ30 cm", (19, 8))
v.note("滯洪體積 216.0 m³", (12, 12))
v.note("溝底 EL.99.00", (28, 2))
v.note("地下水位沒有給，集水分區看另一張圖", (12, 8))  # 沒寫的話會多出兩題「圖上沒提的」，那個在 t_ask.py 測
v.chain([4, 19], 4, 2.6)
D.save(f)
(W / "需求").mkdir()
(W / "需求/需求.md").write_text(
    "# 需求\n\n- 需要的滯洪體積 **230 m³**（已含安全係數）\n- 內淨尺寸東西 15.0 m × 南北 8.0 m，滯洪深 1.80 m\n- 排放孔口：直徑 30 cm\n",
    encoding="utf-8",
)
Q = {
    "title": "測試",
    "na": {},
    "items": [
        {
            "kind": "圖跟計算書不同",
            "sheet": "D-01",
            "q": "孔口跟要求一樣嗎？",
            "cite": ["φ30 cm"],
            "box": [3, 7, 5, 9],
            "from": [["需求.md", "直徑 30 cm"]],
        },
        {
            "type": "決定",
            "stop": True,
            "kind": "算出來不達標",
            "sheet": "D-01",
            "q": "體積少 14 m³，要加深還是加大？",
            "cite": ["216.0 m³"],
            "from": [["需求.md", "需要的滯洪體積 230 m³"], ["需求.md", "滯洪深 1.80 m"]],
            "calc": ["圖上的體積：15.0*8.0*1.80 = 216.0 m³"],
            "box": [10, 10, 16, 13],
            "answers": [["加深", 0, "池底降 12 cm"], ["要別的改法", 1], ["看不出來", 0]],
        },
        {"kind": "水排不出去", "sheet": "D-01", "q": "溝底對嗎？", "cite": ["EL.99.00"], "box": [21, 1, 29, 3]},
        {"kind": "少了該附的圖", "q": "還缺什麼圖？", "open": True},
    ],
}


def page(q=None, since=None):
    (W / "review.json").write_text(json.dumps(q or Q, ensure_ascii=False), encoding="utf-8")
    return rp.make(f, since=since)[1]


def but(i, **k):
    q = json.loads(json.dumps(Q))
    q["items"][i].update(k)
    return stop(lambda: page(q))


d = page()
I = {q["q"]: q for q in d["items"]}
a = d["items"][0]
say(
    a["type"] == "決定" and a["stop"] and [x["type"] for x in d["items"]] == ["決定", *["核對"] * 4, "意見", "意見"],
    "要人決定的排最前面，再來是核對，意見最後",
    [x["type"] for x in d["items"]],
)
say(
    all(q["q"] in I for q in Q["items"]) and sum("沒有任何程式對過" in q for q in I) == 1,
    "寫的四題都在，沒對過的數字自動出一題",
    list(I),
)
say(
    a["from"][0]["at"] == "第 3 行" and a["calc"][0]["do"] == "15.0×8.0×1.80" and not I["孔口跟要求一樣嗎？"]["stop"],
    "來源的位置和算式都附在題目上",
    a["from"],
)
bad = {
    "原文不在需求裡": but(1, **{"from": [["需求.md", "需要的滯洪體積 250 m³"]]}),
    "數字只對到一半": but(0, **{"from": [["需求.md", "0 m³"]]}),
    "來源檔不存在": but(0, **{"from": [["計算書.pdf", "30"]]}),
    "算錯": but(1, calc=["15.0*8.0*1.80 = 230 m³"]),
    "算式夾帶程式": but(1, calc=["__import__('os').getpid() = 1"]),
    "引用的字不在圖上": but(0, cite=["φ20 cm"]),
    "類型寫錯": but(0, type="問問看"),
    "圖紙寫錯": but(0, sheet="D-09"),
    "位置不在圖上": but(0, box=[900, 900, 901, 901]),
}
say(all(bad.values()), "根據對不起來就不產生：" + "、".join(bad), [k for k, v in bad.items() if not v])
page()
n = d["nums"]
say(
    n["no"]
    and not set(n["no"]) & set(n["ok"])
    and len(n["dim"]) == 1
    and any("216.0" in d["ents"][i][3] for i in n["no"] + n["ok"]),
    "每個數字都分得出有沒有對過",
    {k: len(v) for k, v in n.items()},
)


# ---- 收回覆。文字是網頁真的產生過的格式 ----
def reply(d, A, who="王小明 技師", ok=False, pins=""):
    no = lambda q: f"（{d['sheets'][q['sheet']]['n'].split()[0]}）" if q["sheet"] is not None else ""
    return "\n".join(
        [
            f"【審圖回覆】{d['title']}",
            f"檔案 {d['file']}，版本 {d['ver']}-{d['q']}",
            f"看的人：{who}",
            *(["核可：這一版可以往下做，只限下面看過的範圍"] if ok else []),
            "沒有先自己看，直接回答題目",
            "我看的只有下面這幾題，其他的沒有逐一確認",
            "",
            *[f"{q['id']}. {q['q']}{no(q)}\n   → {A[q['id']]}" for q in d["items"] if q["id"] in A],
            *(
                ["", "還沒回答：第 " + "、".join(str(q["id"]) for q in d["items"] if q["id"] not in A) + " 題"]
                if len(A) < len(d["items"])
                else []
            ),
            *(["", "另外標出來的：", pins] if pins else []),
        ]
    )


d = page()
L = led.Ledger(f)
pin = "標1〔看題目前〕（D-01，x 12.5 y 8.25，物件 2D7，圖層 G-TEXT）文字：溝底\n   → 這裡應該是 98.70\n標2（D-01）這個位置沒有物件\n   → 少一個人孔"
p, one = L.add(reply(d, {1: "加深：池底先降 12 cm，\n再跟我確認", 2: "沒問題", 3: "有問題：接不到"}, pins=pin))
t = led.tasks(p, one)
say(
    [len(t[k]) for k in ("決定", "要改", "確認", "沒回答", "標出來的")] == [1, 1, 1, len(d["items"]) - 3, 2]
    and t["決定"][0]["then"] == "池底降 12 cm"
    and t["決定"][0]["note"].startswith("池底先降"),
    "回覆分成決定、要改、確認、沒回答",
    {k: len(v) for k, v in t.items()},
)
say(
    t["標出來的"][0]["handle"] == "2D7"
    and t["標出來的"][0]["at"] == [12.5, 8.25]
    and t["標出來的"][0]["free"]
    and t["標出來的"][1]["say"] == "少一個人孔"
    and one["by"] == "王小明 技師",
    "標出來的有物件編號、坐標、是不是看題目之前標的",
    t["標出來的"],
)
line = reply(d, {1: "加深", 2: "沒問題"}).replace("\n   → ", "\n→ ").replace("，版本 ", "，版本　")
say(len(led.Ledger(f).add(line)[1]["answers"]) == 2, "經過 LINE 空白變了也讀得懂")
say(
    stop(lambda: L.add(reply(d | {"ver": "00000000"}, {1: "加深"})))
    and stop(lambda: L.add("可以，沒問題"))
    and stop(lambda: L.add(reply(d, {1: "加深"}).replace("體積少 14", "水位高 20"))),
    "別版的、不是回覆的、題目對不起來的，都不收",
)

# ---- 核可：要本人的話 ----
v = V.Vault(W, make=True)
v.save("第一版")
L = led.Ledger(f)
no = [
    stop(lambda: v.approve(None, "agent", "可以")),
    stop(lambda: v.approve(None, "王小明 技師")),
    stop(lambda: v.approve(None, "", "可以")),
]
L.add(
    reply(
        d,
        {
            q["id"]: "有問題" if q["id"] == 3 else q["answers"][0][0] if q["type"] != "意見" else "沒有"
            for q in d["items"]
        },
        ok=True,
    )
)
no.append(stop(lambda: v.approve(None, "王小明 技師")))
say(all(no) and "要改 1 件" in no[3], "agent 不能自己核可；只回答題目不算；還有要改的也不算", no)
full = {q["id"]: q["answers"][0][0] if q["type"] != "意見" else "沒有" for q in d["items"]}
led.Ledger(f).add(reply(d, full, ok=True))
q = stop(lambda: v.approve(None, "陳大同"))
say("勾過的是：王小明 技師" in q, "名字對不上：說頁面上勾核可的是誰", q)
ok = v.approve(1, "王小明")  # 少寫「技師」是同一個人，記的是他在頁面上寫的名字
say(
    ok["files"]["圖.dxf"] == hashlib.sha256(f.read_bytes()).hexdigest()
    and "審圖頁回覆" in ok["say"]
    and ok["by"] == "王小明 技師"
    and v.approve(1, "陳課長", "v1 可以送審", "LINE 12/28")["say"] == "v1 可以送審",
    "核可綁在那一版的雜湊上，記得是誰、怎麼說的",
    ok,
)
m = led.record(f)
say(
    "直徑 30 cm" in m and "15.0×8.0×1.80 = 216.0 m³" in m and "不是簽證文件" in m and "簽名：" in m and "加深" in m,
    "審查紀錄有來源、算式、判斷和簽名欄",
)


# ---- 改圖再審 ----
def edit(say_, fn):
    with V.edit(f, say_, check=False) as doc:
        fn(doc)
    return doc.result


def lead(doc, a, b):
    for e in doc.modelspace().query("MULTILEADER"):
        if a in e.context.mtext.default_content:
            e.context.mtext.default_content = e.context.mtext.default_content.replace(a, b)


def far(doc):
    lead(doc, "99.00", "98.90")


edit("改溝底", far)
q = json.loads(json.dumps(Q))
q["items"][2]["cite"] = ["EL.98.90"]
say("也要跟著改" in stop(lambda: page()), "圖改了、題目還引用舊的字，會停下來")
d2 = page(q)
P = {x["q"]: x.get("past") for x in d2["items"]}
say(
    d2["since"]["ver"] == d["ver"]
    and P["孔口跟要求一樣嗎？"]["same"]
    and P["體積少 14 m³，要加深還是加大？"]["same"]
    and not P["溝底對嗎？"]["same"],
    "跟上次看過的版本比；沒動到的題目沿用，動到的要再問",
    P,
)
c = [x for x in d2["items"] if x["type"] == "改動"]
say(
    len(c) == 1 and c[0]["q"].startswith("「99.00」改成「98.90」") and c[0]["chg"][1] and d2["old"][c[0]["chg"][0]],
    "改動說得出從什麼改成什麼，而且有改之前的線條",
    [x["q"] for x in c],
)
say("**現在的圖已經是" in led.record(f), "圖改過以後，審查紀錄會寫明看的不是現在這一版")


def many(doc):
    lead(doc, "φ30", "φ18")
    M = doc.modelspace()
    [e.translate(0, 0.5, 0) for e in M.query("LINE") if e.dxf.layer == "C-DRAN"]
    M.delete_entity(M.query("DIMENSION").first)
    doc.layers.get("C-STRC").color = 3


edit("一次改很多", many)
q["items"][0] |= {"cite": ["φ18 cm"], "from": []}
d3 = page(q)
c = {x["q"]: x for x in d3["items"] if x["type"] == "改動"}
k = next((x for x in c if "φ30" in x), "")
say("2 處" in k and len(c[k]["spots"]) == 2, "兩處一樣的改法合成一題", list(c))
say(
    any("往上 0.5 m" in x for x in c)
    and any(x.startswith("刪掉") for x in c)
    and any("C-STRC" in y for x in c.values() for y in x["facts"]),
    "移動、刪除、圖層設定都有列出來",
    {x: y["facts"] for x, y in c.items()},
)
say(not next(x for x in d3["items"] if x["q"] == "孔口跟要求一樣嗎？")["past"]["same"], "根據換了，就算舊答案也要再問")
d4 = page(q, since="無")
say(d4["since"] is None and not [x for x in d4["items"] if x["type"] == "改動"], "可以不比舊版")
say(rp.make(f, since="v2")[1]["since"]["say"].startswith("v2"), "可以指定跟哪一版比")

# ---- 底圖換了、我們的圖沒動 ----
import ezdxf, xrefs

B = T / "疊底圖"
B.mkdir()


def base(x):
    b = ezdxf.new("R2018", setup=True)
    b.modelspace().add_lwpolyline([(0, 0), (x, 0), (x, 12), (0, 12)], close=True, dxfattribs={"layer": "B1-WALL"})
    b.saveas(B / "base.dxf")
    return ezdxf.readfile(B / "base.dxf")


base(30)
g = ezdxf.readfile(f)
xrefs.attach(g, "base", "base.dwg")
g.saveas(B / "圖.dxf")
(B / "review.json").write_text(
    json.dumps({"title": "疊底圖", "na": {}, "items": [Q["items"][2] | {"cite": [], "box": [21, 1, 29, 3]}]}),
    encoding="utf-8",
)
VB = V.Vault(B, make=True)
VB.save("第一版")
one = lambda: rp.make(B / "圖.dxf")[1]
d1 = one()
led.Ledger(B / "圖.dxf").add(reply(d1, {q["id"]: q["answers"][0][0] for q in d1["items"] if q["answers"]}, ok=True))
same = lambda d: next(x for x in d["items"] if x["q"] == "溝底對嗎？")["past"]["same"]
was = same(one())
base(28)  # 建築師把牆往內移 2 m
d2 = one()
say(was and not same(d2) and d2["ver"] == d1["ver"], "底圖換了，我們的圖一個字沒動，確認過的也要再看", (was, same(d2)))
say(d2["q"] != d1["q"], "看舊底圖的回覆，不會被當成看過新的底圖", (d1["q"], d2["q"]))
say(
    [x["q"] for x in d2["items"] if x["type"] == "改動"] == ["底圖換過了（base.dwg），跟我們畫的還對得起來嗎？"],
    "會多問一題：底圖換過了",
    [x["q"] for x in d2["items"]],
)

VB.save("建築師改版")
q = stop(lambda: VB.approve(2, "王小明 技師"))
say(
    VB.seen("王小明 技師") == "v1" and "底圖都要是他看的那一份" in q and VB.approve(1, "王小明 技師")["v"] == 1,
    "他核可的是舊底圖那一版，不會算到換了底圖的這一版",
    q,
)
say("底圖後來換過" in led.record(B / "圖.dxf"), "審查紀錄會寫底圖後來換過")
p1 = led.Ledger(B / "圖.dxf")
say(any("底圖已經換過了" in x for x in led.after(B / "圖.dxf", p1.pages[0], p1.replies[-1])), "收下回覆時會說底圖換過")

# ---- 需求檔的各種格式 ----
import zipfile

N = W / "需求"
with zipfile.ZipFile(N / "表.xlsx", "w") as z:
    z.writestr(
        "xl/sharedStrings.xml", "<sst><si><t>允許放流量</t></si><si><r><t>0.036 </t></r><r><t>cms</t></r></si></sst>"
    )
    z.writestr(
        "xl/worksheets/sheet1.xml",
        '<sheetData><row r="4"><c r="A4" t="s"><v>0</v></c><c r="B4" t="s"><v>1</v></c><c r="C4"><v>82.5</v></c></row></sheetData>',
    )
with zipfile.ZipFile(N / "說明.docx", "w") as z:
    z.writestr(
        "word/document.xml",
        "<w:p><w:r><w:t>外水位 </w:t></w:r><w:r><w:t>EL. 21.30</w:t></w:r></w:p><w:p><w:t>其他</w:t></w:p>",
    )
(N / "計算.txt").write_text("合計\n0.087\ncms\n", encoding="utf-8")
D.save(N / "底圖.dxf")
G = [
    led.quote(N, *x)["at"]
    for x in (
        ("表.xlsx", "允許放流量 0.036 cms 82.5"),
        ("說明.docx", "外水位 EL. 21.30"),
        ("計算.txt", "合計 0.087 cms"),
    )
]
say(
    G == ["第 1 張表第 4 列", "第 1 段", "第 1 行"] and "圖層" in led.quote(N, "底圖.dxf", "滯洪體積 216.0 m³")["at"],
    "Excel、Word、文字檔、DXF 的原文都找得到，跨行也算",
    G,
)
C = {
    "a：2^3 = 8": 1,
    "a：1,200/4 = 300 m²": 1,
    "a：0.6*pi/4*0.12^2*sqrt(2*9.81*1.19) = 0.0328 cms": 1,
    "0.1+0.2 = 0.3": 1,
    "2/3 = 0.67": 1,
    "2/3 = 0.66": 0,
    "9**9**9 = 1": 0,
    "1/0 = 1": 0,
    "a = 3": 0,
    "3 = ": 0,
    "[1][0] = 1": 0,
}
W_ = [k for k, v in C.items() if bool(stop(lambda: led.compute(k))) == bool(v)]
say(not W_, "算式重算：對的過、錯的停、危險的不跑", W_)
print(f"{sum(r)}/{len(r)}")
