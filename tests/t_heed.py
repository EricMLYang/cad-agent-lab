"""他講的每一個字都要有著落：用不到的要說出來，不准直接動手；換單位、「都」、照抄字高、其他的照這樣，要做得對。"""

import contextlib, io, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ezdxf
import heed, marks
from read import Reader

T, good, n = Path(tempfile.mkdtemp(prefix="heed_")), 0, 0


def t(name, ok, more=""):
    global good, n
    n, good = n + 1, good + bool(ok)
    if not ok:
        print("錯 ", name, more)


def run(*a):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        r = marks.main([str(x) for x in a])
    return r, o.getvalue() + e.getvalue()


def copy(name, case):
    f = T / name / "圖.dxf"
    f.parent.mkdir()
    shutil.copy(ROOT / "cases" / case / "output.dxf", f)
    return f


word = lambda f, h: next(r["text"] for r in Reader(f, quiet=True).tagged(h))
try:
    # 只看字：用到了幾個字、剩下哪幾段
    own, m = ["淨保護層 0.05 m。轉角彎折"], [("0.05", "m"), ("0.075", "m")]
    t("單位換對了，全部用到", heed.rest("保護層改 7.5 公分", own=own, nums=m, size=1.5) == [])
    t("單位沒換到，要說", heed.rest("保護層改 7.5 公分", own=own, nums=[("0.05", "m"), ("7.50", "m")], size=150))
    b2 = dict(words=["B2", "陰井", "溝底高程"], nums=[("22.72", ""), ("22.70", "")], size=1)
    for say in (
        "B2 陰井溝底改 22.70",
        "請將 B2 陰井的溝底高程由 22.72 修正為 22.70，謝謝",
        "B2溝底有誤，應為22.70",
        "B2 陰井溝底改 22.70，其他不動",
    ):
        t(f"講完整的不多話：{say}", heed.rest(say, **b2) == [], heed.rest(say, **b2))
    for more in (
        "縱斷面先不要改",
        "只改平面圖",
        "A3 也降 5 公分",
        "旁邊的 1.20 改 1.50",
        "用紅色",
        "hold until client approves",
    ):
        L = heed.rest(f"B2 陰井溝底改 22.70，{more}", **b2)
        t(f"多講的一句不會漏掉：{more}", L == [more], L)
    t("箭頭留著：沒動到箭頭就算做到", heed.rest("「流向」拿掉，箭頭留著", own=["流向"], touch=["流向"]) == [])
    t("箭頭留著：連箭頭一起刪就要說", heed.rest("「流向」拿掉，箭頭留著", own=["流向"], touch=["流向", "流向箭頭"]))
    t(
        "縱斷面不動：改到的有在縱斷面上就要說",
        heed.rest("B2 陰井溝底改 22.70，縱斷面不動", **b2, touch=["D-01 平面圖", "D-05 縱斷面圖"]),
    )
    t("縱斷面不動：只改平面圖就算做到", heed.rest("B2 陰井溝底改 22.70，縱斷面不動", **b2, touch=["D-01 平面圖"]) == [])

    f = copy("渠", "02_channel/gpt63")
    q = marks.take(
        f,
        [
            "保護層改 7.5 公分",
            "洩水孔間距改成 1.50 m，兩岸都一樣",
            "C-01 的「流向」兩個字都拿掉，箭頭留著",
            "保護層改 7.5",
            "保護層改 7.5 公分，縱向筋一併檢討",
            "設計溝底 0K+140 改 11.400",
        ],
    )[1]
    t("7.5 公分寫到 m 的圖上是 0.075", q[0]["do"] == [["#374", "0.05", "0.075"]] and not q[0]["rest"], q[0]["do"])
    t("「都一樣」不是照別的做", q[1]["do"] == [["#335", "2.00", "1.50"]] and not q[1]["ask"], q[1]["do"])
    t("「都拿掉」就是每一個", q[2]["ents"] == ["#F8", "#104", "#112"] and not q[2]["ask"] and not q[2]["rest"], q[2])
    t("沒說單位又差很多倍，算給他看再問", q[3]["ask"] and not q[3]["do"] and q[3]["opts"][0]["to"] == "0.075", q[3])
    t("有一句沒用到，記下來", q[4]["do"] and q[4]["rest"] == ["縱向筋一併檢討"], q[4]["rest"])
    run(f, "保護層改 7.5 公分，縱向筋一併檢討")
    r, o = run(f, "--do", 1)
    t("有沒用到的，不直接改", r == 2 and "縱向筋一併檢討" in o and "0.05" in word(f, "374"), o)
    run(f, "--say", 1, "保護層 0.05 改成 0.075")
    r, o = run(f, "--do", 1)
    t("看過、講清楚了就改得下去", "0.075" in word(f, "374"), o)

    f = copy("宅", "01_house/opus56")
    q = marks.take(f, ["孝親房改名叫長輩房，圖上有寫的都改", "浴室改名叫衛浴，圖上有寫的都改"])[1]
    t("一段話裡提到的也一起改", [d[0] for d in q[0]["do"]] == ["#422", "#C31", "#C6A", "#DD0", "#DD5"], q[0]["do"])
    names_ = {word(f, d[0][1:]) for d in q[1]["do"]}
    t("主臥浴室是別的東西", not names_ & {"主臥浴室", "共用浴室"} and "浴室" in names_, names_)
    d = ezdxf.readfile(f)
    d.entitydb["41A"].dxf.height = 300
    d.saveas(T / "他改的.dxf")
    q = marks.take(f, [T / "他改的.dxf", "其他房間名稱照這樣"])[1][0]
    room = {"#41C", "#41E", "#420", "#422", "#424", "#426", "#428"}
    t(
        "改的是字高：找原本字高一樣的，表格裡的小字不算",
        room <= set(q["ents"]) and "#C2C" not in q["ents"] and "#41B" not in q["ents"],
        q["ents"],
    )
    t("找出來的不一定都是房間，要看過", q["rest"], q["rest"])
    run(f, T / "他改的.dxf", "其他房間名稱照這樣")
    r, o = run(f, "--do", 1)
    t("沒看過清單不直接改", r == 2 and Reader(f, quiet=True).tagged("41C")[0]["h"] == 250, o)
    r, o = run(f, "--at", 1, ",".join(sorted(room)), "--do", 1)
    H = {h: Reader(f, quiet=True).tagged(h.lstrip("#"))[0]["h"] for h in (*room, "#41A", "#450", "#C2C")}
    t(
        "說是哪幾個，就只改那幾個，連他改的那個",
        all(H[h] == 300 for h in (*room, "#41A")) and H["#450"] == 250 and H["#C2C"] == 2.5,
        (H, o[-300:]),
    )

    f = copy("池", "03_detention/gpt63")
    q = marks.take(
        f, ["D-03 的「坑底 99.50」字太小，字高跟「A-A 東西向剖面」一樣", "在滯洪沉砂池旁邊加註「可改作停車場」"]
    )[1]
    t(
        "照抄別人的字高",
        q[0]["set"] == [["#568", "height", 0.25, 0.5]] and not q[0]["rest"],
        (q[0].get("set"), q[0]["rest"]),
    )
    t("引號裡的「改」不是要改", q[1]["kind"] == "加", q[1]["kind"])

    # 第七批抽題，當 agent 用的時候發現的
    f = copy("渠2", "02_channel/gpt63")
    q = marks.take(
        f,
        [
            "0K+160那裡現在寫 11.270，我重算過是 10.543，幫我換掉",
            "11.300 才對，圖上 0K+160 那邊還寫 11.270",
            "「01   中心線縱斷面…」不用了，拿掉",
            "「下游方向」往旁邊移一下",
            "把「下游方向」往右移 5 mm",
            "「適用範圍」寫錯了吧，要寫 使用限制",
        ],
    )[1]
    t(
        "一句話裡一個舊的一個新的",
        q[0]["do"] == [["#202", "11.270", "10.543"]] and q[1]["do"] == [["#202", "11.270", "11.300"]],
        (q[0]["do"], q[1]["do"]),
    )
    t("引號裡用刪節號省略的", q[2]["ents"] == ["#15D"] and q[2]["kind"] == "刪" and not q[2]["ask"], q[2])
    t("說要移、沒說移多少，要問", q[3]["ask"] and not q[4]["ask"], (q[3]["ask"], q[4]["ask"]))
    t("要寫什麼", q[5]["do"] == [["#37F", "適用範圍", "使用限制"]], q[5]["do"])
    f = copy("宅2", "01_house/opus56")
    d = ezdxf.readfile(f)
    d.entitydb["D6A"].dxf.height = 3.5
    d.saveas(T / "改一個.dxf")
    q = marks.take(f, [T / "改一個.dxf", "同樣的都比照辦理"])[1]
    t(
        "同樣的都比照辦理",
        len(q) == 1 and len(q[0]["ents"]) == 10 and not q[0]["rest"],
        (len(q), q[0]["ents"], q[0]["rest"]),
    )
    run(f, T / "改一個.dxf", "其他的照這樣")
    run(f, "--drop", 1)
    r, o = run(f, T / "改一個.dxf", "其他的照這樣")
    t("拿掉以後可以重收", "跟他改的 #D6A 一樣的還有 9 個" in o, o[-300:])

    # 第八批，拿沒看過的外面的圖抽題，當 agent 用的時候發現的
    d = ezdxf.new("R2010")
    d.units = 4
    m = d.modelspace()
    for k, x in enumerate(("4cm改性瀝青混凝土 AC-13C", "20cm級配碎石下基層", "道路工程 挖深2.0m", "外寬 W", "尺寸表")):
        m.add_text(x, height=400, dxfattribs={"insert": (0, 20000 - 900 * k), "layer": "TEXT"})
    m.add_text("內部測試案件", height=700, dxfattribs={"insert": (0, 12000), "layer": "TEXT"})
    for k, x in enumerate("ABCD12345D"):
        m.add_text(x, height=350, dxfattribs={"insert": (3000 * k, 30000), "layer": "GRID"})
    d.saveas(T / "路.dxf")
    f = T / "路.dxf"
    H = {e.dxf.text: "#" + e.dxf.handle for e in m if e.dxftype() == "TEXT"}
    q = marks.take(
        f,
        [
            "20cm級配碎石下基層那裡現在寫 2.0，我重算過是 1.9，幫我換掉",
            "「道路工程 挖深2.0m」的 2.0 改成 1.9",
            "「道路工程 挖深2.0m」要再檢討",
            "「外寬 W」字太小了，要跟「內部測試案件」一樣大",
        ],
    )[1]
    deep = H["道路工程 挖深2.0m"]
    t(
        "圖上寫的「挖深2.0m」不是要他加深",
        q[0]["do"] == q[1]["do"] == [[deep, "2.0", "1.9"]] and not q[1]["rest"],
        [(x["do"], x["rest"]) for x in q[:2]],
    )
    t("只提到「挖深2.0m」、沒說怎麼改", not q[2]["do"] and q[2]["ask"], q[2])
    t(
        "字太小，要跟誰一樣大",
        q[3].get("set") == [[H["外寬 W"], "height", 400.0, 700.0]] and not q[3]["rest"],
        q[3].get("set"),
    )
    d = ezdxf.readfile(f)
    one = [e for e in d.modelspace() if e.dxftype() == "TEXT" and e.dxf.text == "D"][0]
    one.dxf.height = 500
    d.saveas(T / "路改.dxf")
    q = marks.take(f, [T / "路改.dxf", "其他的照這樣"])[1][-1]
    t("其他的是哪些，兩種都列", q["ask"] and [len(o["ents"]) for o in q["opts"]] == [2, 10], (q["ask"], q["opts"]))
    r, o = run(f, T / "路改.dxf", "其他的照這樣")
    r, o = run(f, "--at", 1, "B", "--do", 1)
    h = [e.dxf.height for e in ezdxf.readfile(f).modelspace() if e.dxftype() == "TEXT" and e.dxf.layer == "GRID"]
    t("選了 B，全部一起放大", h == [500] * 10, (h, o[-300:]))

    # 第九批，又一批沒看過的圖
    d = ezdxf.new("R2010")
    d.units = 4
    m = d.modelspace()
    W = lambda x, y, s, h=600, layer="A-文字": m.add_text(s, height=h, dxfattribs={"insert": (x, y), "layer": layer})
    m.add_lwpolyline([(0, 0), (48000, 0), (48000, 32000), (0, 32000)], close=True)  # 基地邊界，加兩條通到邊的線
    m.add_line((0, 11000), (48000, 11000))
    m.add_line((30000, 0), (30000, 32000))
    a, b = W(7000, 1000, "12.60"), W(17400, 30300, "12.60")
    W(15200, 28400, "休憩平台")
    W(9000, 3000, "疏林草地")
    for k, x in enumerate(("12.20", "12.30", "12.40", "12.50", "主步道", "下凹植草溝", "1.2%")):
        W(2000 + 3300 * k, 6000 + 500 * k, x)
    pipe = W(12000, 14000, "橋架200×100 鍍鋅")
    two = W(33000, 20000, "尺寸單位 cm  /  未注位置按示意布置")
    fan, tag = W(35000, 26000, "FAN"), W(35000, 24000, "SERVICE CLEARANCE zone 1800")
    f = T / "園.dxf"
    d.saveas(f)
    no = lambda e: "#" + e.dxf.handle
    q = marks.take(
        f,
        [
            "休憩平台 的 12.60 改成 12.85",
            "把 休憩平台 的 12.60 更新一下，新的數字 12.90",
            "12.60 改成 12.85",
            "尺寸單位 cm / 未注位置按示意布置 改成 障礙訓練區",
            'change "FAN" to "4200 mm"',
        ],
    )[1]
    t(
        "基地邊界和幾條長線不是表格，不會指到遠處同樣的數字",
        q[0]["do"] == [[no(b), "12.60", "12.85"]] and not q[0]["ask"],
        q[0]["do"],
    )
    t(
        "「更新一下」不是多講的",
        q[1]["do"] == [[no(b), "12.60", "12.90"]] and not q[1]["rest"],
        (q[1]["do"], q[1]["rest"]),
    )
    t("沒說旁邊是什麼的，還是要問", q[2]["ask"] and len(q[2]["opts"]) == 2, q[2]["ask"])
    t(
        "圖上有兩個空格的字，照圖上原本的換",
        q[3]["do"] == [[no(two), "尺寸單位 cm  /  未注位置按示意布置", "障礙訓練區"]],
        q[3]["do"],
    )
    t(
        "英文只有兩個字母一樣，不會去改別人的數字",
        all(x[0] != no(tag) for x in q[4]["do"]) and q[4]["ask"],
        (q[4]["do"], q[4]["ask"]),
    )
    d = ezdxf.readfile(f)
    d.layers.add("審查意見", color=1)
    m = d.modelspace()
    m.add_lwpolyline(
        [(11500, 13500), (20500, 13500), (20500, 15200), (11500, 15200)], close=True, dxfattribs={"layer": "審查意見"}
    )
    m.add_text(
        "加註：需配合既有管線調整", height=700, dxfattribs={"insert": (52000, 46000), "layer": "審查意見"}
    )  # 寫在圖外面很遠的地方，圖的範圍就變了
    m.add_text("加註：需配合既有管線調整", height=700, dxfattribs={"insert": (20900, 15500), "layer": "審查意見"})
    d.saveas(T / "圈過.dxf")
    q = [x for x in marks.take(f, [T / "圈過.dxf"])[1] if any(no(pipe) in w for w in x["what"])]
    t(
        "他加了圈，圖的範圍變大，圈的還是同一個東西",
        len(q) == 1,
        [(x["ents"], x["say"]) for x in marks.take(f, [T / "圈過.dxf"])[1]],
    )
    t(
        "「加註：…調整」是要加這句話，不是要調整",
        q and q[0]["kind"] == "加" and not q[0]["ask"],
        q and (q[0]["kind"], q[0]["ask"]),
    )
    r, o = run(f, "疏林草地 刪掉，還有別的要一起處理")
    r, o = run(f, "--say", 1, "刪掉")
    t(
        "重講的沒說是哪裡，還是原本指的那一個",
        "疏林草地" in o and "要問" not in o.split("1. ")[1].split("2. ")[0],
        o[-300:],
    )

    # 物件沒有編號的檔：他改好一處再存，整份編號都不一樣
    P = lambda *z: "".join(f"{k}\n{v}\n" for k, v in z)
    word_ = lambda s, x, h: ((0, "TEXT"), (8, "FAT"), (10, x), (20, 0), (40, h), (1, s))
    body = lambda h: [
        z
        for k in range(8)
        for z in (
            *((0, "LINE"), (8, "ROAD"), (10, k), (20, 9), (11, k + 1), (21, 9)),
            (0, "CIRCLE"),
            (8, "FAT"),
            (10, 40 * k),
            (20, 5),
            (40, 2),
            *word_(f"FAT-{k}.1", 40 * k, h if k == 5 else 3.0),
        )
    ]
    old = P(
        (0, "SECTION"),
        (2, "HEADER"),
        (9, "$ACADVER"),
        (1, "AC1009"),
        (9, "$INSUNITS"),
        (70, 6),
        (0, "ENDSEC"),
        (0, "SECTION"),
        (2, "ENTITIES"),
        *body(3.0),
        (0, "ENDSEC"),
        (0, "EOF"),
    )
    f = T / "沒編號.dxf"
    f.write_text(old)
    from records import parse

    his = parse(old.replace("40\n3.0\n1\nFAT-5.1", "40\n4.2\n1\nFAT-5.1").encode())
    [his.layers.add(f"多的{k}") for k in range(5)]
    his.saveas(T / "他改的.dxf")
    q = marks.take(f, [T / "他改的.dxf", "我先改了一個，剩下的照這樣"])[1]
    t(
        "沒有編號的檔，也認得他改的是哪一個",
        len(q) == 1 and len(q[0].get("set", [])) == 8 and {x[3] for x in q[0]["set"]} == {4.2} and not q[0]["rest"],
        [(x["kind"], x.get("set"), x["rest"]) for x in q],
    )
    r, o = run(f, T / "他改的.dxf", "剩下的照這樣")
    r, o = run(f, "--do", 1)
    h = {round(e.dxf.height, 3) for e in ezdxf.readfile(f).modelspace() if e.dxftype() == "TEXT"}
    t("　照著改得了", h == {4.2}, (h, o[-300:]))
    # 「連動的一起改」：不是在說改哪裡，是要把後果也處理掉。拿出來另外記；只有這一句的、寫在引號裡的、說「不要」的都不拿
    B = "B2 溝底改 22.70"
    yes = [
        "，連動的一起改",
        "，相關圖說一併修正",
        "，並同步修正相關圖面",
        "並同步修正相關圖面",
        "，其他有關的數字也要跟著改",
        " 其餘相關圖說請一併更新",
        "，后面该跟着改的也改一改",
        "，受影響的坡度重算",
        "，坡度跟著改",
        "，滿水位、體積都跟著調整",
        "，其他圖也要一致",
        ", and update all related dimensions",
        ", revise accordingly",
    ]
    got = {x: q for x in yes if (q := heed.follow(B + x))[0] != B or len(q[1]) != 1}
    t("連動的一起改：各種講法都拿得出來", not got, got)
    t("寫在前面也一樣", heed.follow("相關的地方請一起改，" + B)[0] == B)
    no = [
        "相關位置圖改成位置圖",
        "有關單位改成主管機關",
        "其他的照這樣改",
        "把「相關圖說一併修正」這句拿掉",
        "加註「相關尺寸請一併修正」",
        "相關尺寸一併修正",
        "連動的不要改，" + B,
        B + "，其他相關的先不要動",
        B + "，縱斷面先不要改",
        "滿水位跟著溢流堰改成 22.65",
        "配合現場調整為 22.70",
        "影響範圍線改紅色",
    ]
    got = {x: q for x in no if (q := heed.follow(x)) != (x, [])}
    t("不是這個意思的，一句都不拿", not got, got)
finally:
    shutil.rmtree(T, ignore_errors=True)
print(f"{good}/{n}")
sys.exit(good != n)
