"""別人用各種方式交代要改什麼，收不收得對：指的地方、要變成什麼、講不清楚的有沒有問、改完對不對得起來。
記號都是這裡自己做的（PDF 註解、雲形圈、紅筆照片），**不是真人寄回來的**。"""

import contextlib, csv, io, json, math, re, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import ezdxf, ledger, marks, review_page, vault
import numpy as np
from read import Reader

bad = n = 0


def ok(what, got, note=""):
    global bad, n
    n += 1
    bad += not got
    if not got:
        print("錯 ", what, str(note)[:400])


SRC = R / "cases/04_site_drainage/opus56/output.dxf"
T = Path(tempfile.mkdtemp(prefix="marks_"))


def fresh(name):
    d = T / name
    d.mkdir()
    shutil.copy(SRC, d / "圖.dxf")
    return d / "圖.dxf"


def run(*a):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        c = marks.main([str(x) for x in a])
    return c, o.getvalue() + e.getvalue()


K = Reader(SRC, quiet=True)
one = lambda text, kind=None, sheet=None: next(
    K.tag(r)
    for r in K.rows("text = ? and vis = 1", text)
    if (not kind or r["kind"] == kind) and (not sheet or any(s.startswith(sheet) for s, *_ in K.printed(r)))
)
box = lambda sheet, tag: next(
    (lambda S: S.box[next(i for i, (r, _) in enumerate(S.rows) if K.tag(r) == tag)])(marks.sheet(K, sh))
    for sh in K.sheets
    if sh["name"].startswith(sheet)
)

try:
    # ---- 一句話 ----
    f = fresh("話")
    B2 = {"22.72"}
    say = lambda *s: marks.take(f, list(s), Reader(f, quiet=True))[1]
    q = say("B2 陰井溝底改 22.70")[0]
    text = lambda h: next(iter(K.tagged(h.lstrip("#"))))["text"]
    ok(
        "B2 溝底：找到平面、表格、縱斷面、剖面四處，一起改",
        q["kind"] == "改"
        and len(q["do"]) == 4
        and not q["ask"]
        and all(d[1:] == ["22.72", "22.70"] and "22.72" in text(d[0]) for d in q["do"]),
        q,
    )
    ok("別的地方也寫 22.72，要提醒", sum(map(len, q["also"].values())) >= 3, q["also"])
    q = say("放流孔改 10 公分")[0]
    ok("圖上寫 φ12 cm，說 10 公分就寫 10", q["do"] and all(d[1:] == ["12", "10"] for d in q["do"]), q["do"])
    q = say("滿水位降低 5 公分")[0]
    ok("降低 5 公分：自己算出 22.55", q["do"] and {d[2] for d in q["do"]} == {"22.55"}, q["do"])
    q = say("滿水位降 5 公分")[0]
    ok("只說「降」也一樣", q["do"] and {d[2] for d in q["do"]} == {"22.55"} and not q["rest"], (q["do"], q["rest"]))
    for x in ("孔口改 φ10", "放流孔改成 φ10 cm"):  # 講 φ 就是孔徑，不是孔底高；五六處寫的是同一個孔
        q = say(x)[0]
        ok(
            f"{x}：知道是孔徑，每一處一起改",
            len(q["do"]) >= 5 and not q["ask"] and not q["rest"],
            (q["ask"], q["rest"]),
        )
    q = say("B2 溝底改 22.70，連動的一起改")[0]
    ok(
        "連動的一起改：一樣找到四處，另外記著後果要處理",
        len(q["do"]) == 4 and q["follow"] == ["連動的一起改"] and not q["ask"] and not q["rest"],
        (q["do"], q["ask"], q["rest"]),
    )
    q = say("D-01 指北針刪掉")[0]
    ok(
        "沒寫字的圖塊也找得到",
        q["kind"] == "刪" and not q["ask"] and len(q["ents"]) == 1 and "NORTH" in q["what"][0],
        q,
    )
    q = say("D-01 的地界線加粗")[0]
    ok("線條看圖層的說明", q["kind"] == "改" and not q["ask"] and q["ents"], q)
    q = say("A1 到 A1a 的坡度改成 1%")[0]
    ok(
        "坡度是算出來的：問動哪一頭，兩個答案都算好",
        "哪一頭" in q["ask"] and [o["to"] for o in q["opts"]] == ["23.18", "23.11"],
        q,
    )
    for s, w in (
        ("滯洪池深一點", "改到多少"),
        ("D-03 的滿水位旁邊加一個水位計", "哪一個"),
        ("這張圖怪怪的", "看不出來"),
    ):
        q = say(s)[0]
        ok(f"講不清楚的要問：{s}", w in q["ask"] and not q["do"], q["ask"])
    q = say("B2 陰井溝底改 22.70", "B2 溝底改 22.65")
    ok(
        "同一處兩個人講的不一樣，問聽誰的",
        "聽哪一個" in q[1]["ask"] or "聽哪一個" in q[0]["ask"],
        [x["ask"] for x in q],
    )
    ok("一段話拆成好幾件", len(marks.sentences("1. 溝底改 22.70\n2、加指北針；刪掉圖例")) == 3)
    ok("編號和小數點分得開", marks.sentences("22.72 改成 22.70") == ["22.72 改成 22.70"])

    # ---- 沒有人交代的時候不吭聲 ----
    f = fresh("空")
    c, o = run(f)
    ok(
        "沒有交辦：說怎麼收，不留下任何檔",
        c == 0 and "還沒有人交代" in o and [p.name for p in f.parent.iterdir()] == ["圖.dxf"],
        o,
    )

    # ---- 照清單改、改完核對 ----
    f = fresh("改")
    run(f, "B2 陰井溝底改 22.70", "D-01 指北針刪掉", "D-03 加註單位", "--by", "王技師")
    c, o = run(f, "--do", 1, "--do", 2)
    ok("只是換字和刪除的，照清單改得完", "✓" in o and o.count("跟他說的一樣") == 2 and "還沒動的：第 3 件" in o, o)
    ok("還沒問清楚的不能直接改", run(f, "--do", 3)[0] == 2)
    with contextlib.redirect_stdout(io.StringIO()):
        vault.main_edit(
            [
                str(f),
                str((T / "多改.py").write_text(f"swap('{one('23.95')}', '23.95', '23.90')") and T / "多改.py"),
                "-m",
                "多改一個",
                "--fast",
            ]
        )
    c, o = run(f)
    ok("沒有人交代卻動了的，要列出來", c == 1 and "沒有人交代、也動了的 1 個" in o, o)
    c, o = run(f, "--with", 1, one("23.95"))
    ok("說明是跟著第 1 件改的，就不再列", "沒有人交代" not in o, o)

    g = fresh("連動")
    c, o = run(g, "B2 溝底改 22.70，連動的一起改")
    at = next((x for x in o.splitlines() if "指的是" in x), "")
    ok("說寫在 4 處，就說得出是哪 4 處", "寫在 4 處" in o and len(set(re.findall(r"#[0-9A-F]+", at))) == 4, o)
    c, o = run(g, "--do", 1)
    told = [i["facts"] for i in review_page.build(g, since=None)[0]["items"] if i["type"] == "交辦"]
    ok(
        "他要連動的一起改，還沒有記改了什麼：交辦單和審圖頁都要講",
        "還沒有記跟著改了哪幾個" in o and "還沒有記跟著改了哪幾處" in str(told),
        (o, told),
    )
    c, o = run(g, "--with", 1, "沒有")
    ok("看過了，真的沒有要跟著改的：記得下來", "看過了，沒有要跟著改的" in o and "還沒有記" not in o, o)

    # ---- 審圖頁：先確認懂不懂，改好的給前後 ----
    data, _ = review_page.build(f, since=None)
    Q = [i for i in data["items"] if i["type"] == "交辦"]
    ok("審圖頁：三件各一題，排在最前面", len(Q) == 3 and data["items"][:3] == Q, [i["q"] for i in Q])
    ok(
        "改好的問這樣對嗎，還沒改的不能核可",
        sum("改好了" in i["q"] for i in Q) == 2 and sum(bool(i.get("todo")) for i in Q) == 1,
        Q,
    )
    old = T / "舊"
    old.mkdir()
    (old / "圖.dxf").write_bytes(marks.kept(f, marks.List(f).base))
    data, _ = review_page.build(f, since=(old / "圖.dxf", "收到交辦的那一版"))
    Q = [i for i in data["items"] if i["type"] == "交辦"]
    ok(
        "改好的附前後對照，交代過的不再重複問",
        sum(bool(i.get("chg")) for i in Q) == 2 and not any("看不出來的改動" in i["q"] for i in data["items"]),
        [i["q"] for i in data["items"][:8]],
    )

    # ---- 審圖頁的回覆：點的、圈的、加的，和交辦那幾題的回答 ----
    text = f"""【審圖回覆】某某
檔案 圖.dxf，版本 {data["ver"]}-{data["q"]}
看的人：王技師
1. x
   → 對

另外標出來的：
標1（D-02，x 417.669 y 293.455，物件 {one("22.75", "TEXT", "D-02")}，圖層 G-TEXT）文字：22.75
   → 改成「22.80」（原本「22.75」）
標2（D-01，圈 10,20,60,40）圈起來的地方
   → 在這裡加：加一條截水溝
標3（D-01，x 1 y 1，物件 {one("池東北角（外緣）", "TEXT", "D-01")}，圖層 G-TEXT）文字：池東北角（外緣）
   → 刪掉：重複了
標4（D-03，紙 100,50）這個位置沒有物件
   → 這裡看不懂
"""
    P = ledger.parse(text)["pins"]
    ok(
        "回覆的四種標記都讀得懂",
        [p.get("kind") for p in P] == ["改", "加", "刪", None]
        and P[1]["ring"] == [10, 20, 60, 40]
        and P[3]["paper"] == [100, 50]
        and (P[0]["was"], P[0]["to"]) == ("22.75", "22.80"),
        P,
    )
    ok(
        "全形逗號、換行變了也讀得懂",
        ledger.parse(text.replace("10,20,60,40", "10，20， 60，40"))["pins"][1]["ring"] == [10, 20, 60, 40],
    )
    g = fresh("回")
    L, new, _ = marks.take(g, [text])
    ok("點的變成交辦：A2 溝底四處一起改", new[0]["thing"] == "A2 溝底" and len(new[0]["do"]) == 4, new[0])
    ok(
        "圈起來加、刪掉、問的各歸各的",
        [q["kind"] for q in new[1:3]] == ["加", "刪"] and new[1]["box"][:2] == [10, 20],
        new[1:],
    )
    L.save()
    ok("同一份回覆貼兩次只收一次", len(marks.take(g, [text])[1]) == 0)

    f = fresh("答")
    marks.take(f, ["A1 到 A1a 的坡度改成 1%", "B2 陰井溝底改 22.70", "D-01 指北針刪掉"], by="王技師")[0].save()
    Q = marks.asks(marks.List(f))
    p = {"items": [{"id": i, "told": q["told"], "answers": q["answers"]} for i, q in enumerate(Q, 1)]}
    A = lambda *a: {"by": "王技師", "answers": {str(i): {"a": x, "note": y, "flag": z} for i, x, y, z in a}}
    marks.answer(
        f,
        p,
        A(
            (1, "動下游：A1a 溝底 22.86 改成 23.18", "", 0),
            (2, "不對，我寫在下面", "改成 22.68", 1),
            (3, "先不要改", "業主要留", 0),
        ),
    )
    q = marks.List(f).items
    ok("選了動下游：變成三處換字", [d[1:] for d in q[0]["do"]] == [["22.86", "23.18"]] * 3 and not q[0]["ask"], q[0])
    ok(
        "重講一次：地方照原本的，數字換新的",
        q[1]["thing"] == "B2 溝底" and {d[2] for d in q[1]["do"]} == {"22.68"},
        q[1],
    )
    ok(
        "先不要改：記下理由，不再問",
        q[2]["no"] == "業主要留" and q[2]["done"] and len(marks.asks(marks.List(f))) == 2,
        q[2],
    )
    marks.answer(f, p, A((2, "對", "", 0)))
    ok("他說對了就結案", marks.List(f).items[1].get("done", {}).get("by") == "王技師")

    # ---- CAD 裡畫的：雲形圈、註記；他改好一處，其他的照這樣 ----
    f = fresh("圖")
    doc = ezdxf.readfile(f)
    msp = doc.modelspace()

    def cloud(lay, x0, y0, x1, y1, r, layer):
        C, P = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], []
        for (a, b), (c, d) in zip(C, C[1:] + C[:1]):
            m = max(2, round(math.hypot(c - a, d - b) / r))
            P += [(a + (c - a) * i / m, b + (d - b) * i / m, 0, 0, 0.5) for i in range(m)]
        lay.add_lwpolyline(P, close=True, dxfattribs={"layer": layer})

    doc.layers.add("審查意見", color=1)
    r = K.tagged(one("22.72", "TEXT", "D-02")[1:])[0]
    cloud(msp, r["x"] - 1.2, r["y"] - 0.6, r["x"] + 1.2, r["y"] + 0.9, 0.3, "審查意見")
    msp.add_text("應為 22.70", height=0.4, dxfattribs={"layer": "審查意見", "insert": (r["x"] + 2, r["y"] + 1.5)})
    doc.saveas(f.with_name("圈過.dxf"))
    L, new, _ = marks.take(f, [f.with_name("圈過.dxf")])
    L.save()
    ok("雲形圈和旁邊的註記配成一件", len(new) == 1 and new[0]["thing"] == "B2 溝底" and len(new[0]["do"]) == 4, new)
    ok("只加註記的，不算他自己改了圖", not L.his, L.his)
    doc = ezdxf.readfile(f)
    doc.layers.add("溝的字", color=3)
    S = [r for r in K.rows("kind = 'MTEXT' and text like 'U30 溝%' and vis = 1")]
    e = doc.entitydb[S[0]["handle"]]
    e.text, e.dxf.layer = e.text.replace("i=", "S="), "溝的字"
    doc.saveas(f.with_name("他改的.dxf"))
    c, o = run(f, f.with_name("他改的.dxf"), "其他的照這樣")
    q = marks.List(f).items[-1]
    ok(
        "他改好一處：找到其他三個一樣的，他改的那個也收進來，數字各留各的",
        {d[0][1:] for d in q["do"]} == {r["handle"] for r in S}
        and all("S=" in d[2] and d[1].split("L=")[1] == d[2].split("L=")[1] for d in q["do"]),
        q,
    )
    c, o = run(f, "--do", q["n"])
    d = ezdxf.readfile(f)
    ok(
        "照這樣改：字、圖層都一樣，新圖層也帶過來",
        all(d.entitydb[r["handle"]].dxf.layer == "溝的字" and "S=" in d.entitydb[r["handle"]].text for r in S)
        and d.layers.get("溝的字").dxf.color == 3,
        o,
    )
    ok("沒有圖層沒定義這種新毛病", "沒有定義" not in o, o)
    from read import ours

    ok("他寄回來的檔不算我們的圖", [p.name for p in ours(f.parent)] == ["圖.dxf"], [p.name for p in ours(f.parent)])
    go = marks.recipe("A2 溝底 22.75", "A2 EL.22.75")
    ok("寫法怎麼變，別的照樣變", go("B2 溝底 22.72") == "B2 EL.22.72" and go("溝底") is None)
    ok(
        "數字也改了的，只有原本寫一樣的才算",
        marks.recipe("t=20", "t=25")("t=20") == "t=25" and marks.recipe("t=20", "t=25")("t=15") is None,
    )

    # ---- 意見表 ----
    f = fresh("表")
    rows = [
        ["項次", "圖號", "審查意見", "回覆"],
        ["1", "D-01", "陰井 B2 溝底高程 22.72 請修正為 22.70", ""],
        ["2", "D-03", "孔口直徑與計算書不符，請說明", ""],
        ["3", "D-04", "「頂版底 EL.22.85」請刪除", ""],
    ]
    with open(f.with_name("意見.csv"), "w", encoding="utf-8", newline="") as h:
        csv.writer(h).writerows(rows)
    _, new, _ = marks.take(f, [f.with_name("意見.csv")])
    ok(
        "意見表：一列一件，改、問、刪分得開",
        [q["kind"] for q in new] == ["改", "問", "刪"] and len(new[0]["do"]) == 4,
        [(q["kind"], q["ask"]) for q in new],
    )

    # ---- PDF 上的註解 ----
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject

    F = lambda V: ArrayObject([FloatObject(round(float(v), 3)) for v in V])
    mm = lambda *v: [x * 72 / 25.4 for x in v]

    def note(w, page, kind, rect, say="", **k):
        a = {
            "/Type": NameObject("/Annot"),
            "/Subtype": NameObject("/" + kind),
            "/Rect": F(rect),
            "/T": TextStringObject("王技師"),
            "/F": NumberObject(4),
        }
        a |= {"/Contents": TextStringObject(say)} if say else {}
        o = w._add_object(
            DictionaryObject({NameObject(k_): v for k_, v in (a | {"/" + n_: v for n_, v in k.items()}).items()})
        )
        w.pages[page].setdefault(NameObject("/Annots"), ArrayObject()).append(o)

    f = fresh("頁")
    w = PdfWriter()
    for sh in K.sheets[:3]:
        S = marks.sheet(K, sh)
        w.add_blank_page(*mm(*S.size))
    w.add_metadata({"/Keywords": json.dumps({"sheets": [s["name"] for s in K.sheets[:3]]})})
    b = box("D-02", one("22.72", "TEXT", "D-02"))
    note(w, 1, "Square", mm(b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2), "改成 22.70")
    b = box("D-01", h := one("池東北角（外緣）", "TEXT", "D-01"))
    note(w, 0, "StrikeOut", mm(*b), QuadPoints=F(mm(b[0], b[3], b[2], b[3], b[0], b[1], b[2], b[1])))
    w.write(f.with_name("回來.pdf"))
    _, new, more = marks.take(f, [f.with_name("回來.pdf")])
    ok(
        "PDF：框起來改數字、畫掉一個字，都指對",
        len(new) == 2 and new[1]["thing"] == "B2 溝底" and new[0]["kind"] == "刪" and new[0]["ents"] == [h],
        (new, more),
    )
    ok("PDF：誰寫的留著", new[0]["by"] == "王技師")

    # ---- 高程寫成「EL.102.06」、又沒有代號的地方：紅框框到引線，要讀得到數字，連動的也找得到 ----
    P3 = Reader(R / "cases/03_detention/opus56_r2/output.dxf", quiet=True)
    S = marks.sheet(P3, P3.sheets[0])
    b = S.box[next(i for i, (r, _) in enumerate(S.rows) if r["handle"] == "D50")]
    red = lambda t: marks.settle(
        P3,
        {
            "say": t,
            "how": "PDF",
            "sheet": S.name,
            "area": [
                (b[i] + (2 if i else -2), b[j] + (2 if j > 1 else -2)) for i, j in ((0, 1), (2, 1), (2, 3), (0, 3))
            ],
        },
    )
    six = {"#D50", "#D57", "#D64", "#D6E", "#D76", "#35F"}
    for t, new in (
        ("改成 102.00", "102.00"),
        ("EL.102.06 改成 EL.102.00", "102.00"),
        ("應為 EL.102.00", "102.00"),
        ("降低 5 公分", "102.01"),
    ):
        q = red(t)
        ok(
            f"紅框在「溝底 EL.102.06」上，他寫「{t}」：六處一起，不說沒有數字",
            {d[0] for d in q["do"]} == six and {tuple(d[1:]) for d in q["do"]} == {("102.06", new)} and not q["ask"],
            (q["ask"], q["do"]),
        )
    q = red("EL.102.06 改成 FL.102.06")
    ok("他寫了舊的是哪一段，只換那一段，不是整行", q["do"] == [["#D50", "EL.102.06", "FL.102.06"]], q["do"])
    q = red("改成 FL.102.00")
    ok("圖上寫 EL.、他寫 FL.：數字換了，FL 沒用到要說", "FL" in "".join(q["rest"]), q["rest"])

    # ---- 斜拍的照片，上面畫紅筆 ----
    from PIL import Image, ImageDraw

    f = fresh("照")
    with contextlib.redirect_stdout(io.StringIO()):
        import preview

        preview.cli([str(f), str(f.parent / "印"), "--only", "D-01", "--dpi", "130"])
    im = Image.open(next(p for p in sorted((f.parent / "印").rglob("*.png")) if "D-01" in p.name)).convert("RGB")
    k = im.size[0] / marks.sheet(K, K.sheets[0]).size[0]
    H = marks.sheet(K, K.sheets[0]).size[1]
    b = box("D-01", h := one("22.72", "TEXT", "D-01"))
    x, y, a = (b[0] + b[2]) / 2 * k, (H - (b[1] + b[3]) / 2) * k, max(b[2] - b[0], 9) * k * 0.8
    d = ImageDraw.Draw(im)
    d.line(
        [(x + a * math.cos(t), y + 0.55 * a * math.sin(t)) for t in np.linspace(0.2, 6.6, 60)],
        fill=(222, 30, 40),
        width=5,
        joint="curve",
    )
    W, V = im.size
    P, Q_ = [(90, 60), (W * 0.93, 130), (W * 0.97, V * 0.96), (40, V * 0.92)], [(0, 0), (W, 0), (W, V), (0, V)]
    M = []
    for (X, Y), (u, v) in zip(P, Q_):
        M += [[X, Y, 1, 0, 0, 0, -u * X, -u * Y], [0, 0, 0, X, Y, 1, -v * X, -v * Y]]
    c = np.linalg.solve(np.array(M, float), np.array(Q_, float).ravel())
    pic = im.transform(
        (W, V), Image.Transform.PERSPECTIVE, c.tolist(), Image.Resampling.BICUBIC, fillcolor=(120, 90, 60)
    )
    pic.save(f.with_name("照片.jpg"), quality=80)
    _, new, _ = marks.take(f, [f.with_name("照片.jpg")])
    ok(
        "照片：認得出是 D-01，圈的是哪個數字，沒寫字就問",
        len(new) == 1 and new[0]["sheet"].startswith("D-01") and h in new[0]["ents"] and new[0]["ask"],
        new,
    )
    Image.effect_noise((1200, 900), 60).convert("RGB").save(f.with_name("別的.png"))
    try:
        marks.take(f, [f.with_name("別的.png")])
        ok("不是我們的圖要說", False)
    except marks.Lost as e:
        ok("不是我們的圖要說", "--sheet" in str(e), e)
finally:
    shutil.rmtree(T, ignore_errors=True)

print(f"{n - bad}/{n}")
sys.exit(bool(bad))
