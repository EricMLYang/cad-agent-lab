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
finally:
    shutil.rmtree(T, ignore_errors=True)
print(f"{good}/{n}")
sys.exit(good != n)
