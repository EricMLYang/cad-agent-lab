"""圖上每個數字叫什麼、劃掉的是哪個字、圖塊裡的字怎麼改、表格的格子對不對。圖都是這裡自己畫的，不靠任何領域包。"""

import contextlib, io, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ezdxf, marks, names
from read import Reader

bad = n = 0


def ok(what, got, note=""):
    global bad, n
    n += 1
    bad += not got
    if not got:
        print("錯 ", what, str(note)[:400])


T = Path(tempfile.mkdtemp(prefix="names_"))
H = {}


def draw(f):
    D = ezdxf.new("R2018", setup=True)
    D.header["$INSUNITS"] = 6
    m = D.modelspace()
    m.add_lwpolyline([(0, 0), (120, 0), (120, 80), (0, 80)], close=True)
    t = lambda k, s, x, y, h=1.0: H.setdefault(
        k, "#" + m.add_text(s, height=h, dxfattribs={"insert": (x, y)}).dxf.handle
    )
    # 表：第二欄和第三列是空的，讀的時候會拿掉
    X, Y = [5, 25, 35, 50, 65], [70, 66, 62, 58, 54]
    for x in X:
        m.add_line((x, Y[-1]), (x, Y[0]))
    for y in Y:
        m.add_line((X[0], y), (X[-1], y))
    for k, s, i, j in (
        ("項", "項目", 0, 0), ("寬欄", "寬", 0, 2), ("深欄", "深", 0, 3),
        ("孔", "排放孔口", 1, 0), ("孔寬", "0.30", 1, 2), ("孔深", "0.45", 1, 3),
        ("堰", "溢洪口", 3, 0), ("堰寬", "3.00", 3, 2), ("堰深", "0.80", 3, 3),
    ):  # fmt: skip
        t(k, s, X[j] + 0.6, Y[i] - 3)
    t("孔註", "排放孔口 寬 0.30 m", 75, 66)
    t("東溝", "東側截水溝 溝底 EL.102.35", 75, 60)
    t("西溝", "西側截水溝 溝底 EL.103.10", 75, 56)
    t("坡", "南側填方坡 1 : 1.5", 75, 52)
    t("長句", "欄杆高 1.10，頂標高 104.10。", 5, 45)
    t("千", "走道最窄處淨寬 1,200。", 5, 34)
    t("正", "平台高程 +1.70 m", 5, 30)
    t("兩個", "底版厚 0.30、牆厚 0.25", 5, 26)
    t("孔一", "ZK01", 40, 34)
    t("水一", "18.40", 40, 28)
    t("孔二", "ZK02", 58, 34)
    t("水二", "18.40", 58, 28)
    t("同一", "級數待確認。", 5, 20)
    t("同二", "級數待確認。", 5, 16)
    t("疊", "SCALE 1:100", 15, 40.4, 0.8)
    t("標題", "FOUNDATION PLAN AND NOTES", 5, 40)
    b = D.blocks.new("閘門")
    H["塊字"] = b.add_text("閘門 寬 0.60 m", height=1, dxfattribs={"insert": (0, 0)}).dxf.handle
    c = D.blocks.new("單一")
    c.add_text("水位計 高 1.50 m", height=1, dxfattribs={"insert": (0, 0)})
    H["塊1"] = "#" + m.add_blockref("閘門", (75, 40)).dxf.handle
    m.add_blockref("閘門", (75, 36))
    H["塊2"] = "#" + m.add_blockref("單一", (75, 30)).dxf.handle
    D.saveas(f)


try:
    f = T / "圖.dxf"
    draw(f)
    R = Reader(f, quiet=True)
    say = lambda s: marks.take(f, [s], R)[1][0]
    to = lambda q: {d[0]: d[2] for d in q["do"]}

    # ---- 表格 ----
    g = R.table("排放孔口")
    at = {k: tuple(map(int, k.split(","))) for k in g["cells"]}
    ok(
        "空的列、欄拿掉以後，格子的編號要跟著對",
        all(i < len(g["rows"]) and j < len(g["rows"][i]) for i, j in at.values()),
        g,
    )
    r = R.tagged(H["堰寬"][1:])[0]
    ok("表格裡的數字，知道自己是哪一列哪一欄", names.cell(R, r) == ("溢洪口", "寬"), names.cell(R, r))

    # ---- 說名字 ----
    q = say("排放孔口寬度改 35 公分")
    ok("「排放孔口寬度」：引線和表格兩處都找到", to(q) == {H["孔寬"]: "0.35", H["孔註"]: "0.35"} and not q["ask"], q)
    q = say("溢洪口深度請由 0.80 改為 0.90")
    ok("表格的列名加欄名", to(q) == {H["堰深"]: "0.90"} and not q["ask"], q)
    q = say("東側截水溝溝底改 102.40")
    ok("東側和西側分得開", to(q) == {H["東溝"]: "102.40"} and not q["ask"], q)
    q = say("截水溝溝底改 102.40")
    ok("只說「截水溝」，圖上有兩條：要問", q["ask"] and not q["do"], q)
    q = say("沉砂池溝底改 102.40")
    ok("圖上沒有的名字，不能自己挑一個改", q["ask"] and not q["do"], q)
    for s in ("東側截水溝這裡不對", "排放孔口太小", "溢洪口加大"):
        ok(f"「{s}」沒有說改成多少：要問", (q := say(s))["ask"] and not q["do"], q)

    q = say("走道最窄處淨寬改 1350")
    ok("1,200 是一千二，寫回去也有逗號", to(q) == {H["千"]: "1,350"}, q)
    q = say("平台高程改 1.65")
    ok("+1.70 改了以後還是 +", to(q) == {H["正"]: "+1.65"}, q)
    q = say("底版厚度改 350")
    ok("圖上寫 0.30 m，他說 350：寫成 0.35，牆厚不動", to(q) == {H["兩個"]: "0.35"} and q["do"][0][1] == "0.30", q)
    q = say("ZK02 水位 18.40 應為 18.60")
    ok("兩處都寫 18.40，照他說的代號挑近的", to(q) == {H["水二"]: "18.60"} and not q["ask"], q)
    q = say("水位 18.40 應為 18.60")
    ok("沒說是哪一孔：要問", q["ask"] and len(q["opts"]) == 2 and not q["do"], q)
    ok("（300,150）是坐標，不是三十萬", names.val(names.re.search(names.NUM, "(300,150)")[0]) == 300)
    ok("看最靠近數字的那個詞", names.sort_of("溝淨寬、壁厚") == "厚" and names.sort_of("西側管底高程") == "高程")

    # ---- 點一個、改整句 ----
    pin = lambda k, new, old=None: marks.take(
        f,
        [
            f"【審圖回覆】x\n檔案 圖.dxf，版本 1b2c474a-0a1b2c\n看的人：某\n\n另外標出來的：\n標1（第 1 塊，x 1 y 1，物件 {H[k]}，圖層 0）文字：{old or R.tagged(H[k][1:])[0]['text']}\n   → 改成「{new}」（原本「{old or R.tagged(H[k][1:])[0]['text']}」）\n"
        ],
        R,
    )[1][0]
    q = pin("孔寬", "0.35")
    ok("點表格的一格，別處同一個孔口的寬也一起", to(q) == {H["孔寬"]: "0.35", H["孔註"]: "0.35"}, q)
    q = pin("長句", "欄杆高 1.20，頂標高 104.20。")
    ok("整句改寫的，只換那兩個數字", sorted(d[1:] for d in q["do"]) == [["1.10", "1.20"], ["104.10", "104.20"]], q)
    q = pin("坡", "南側填方坡 1 : 1.6")
    ok("坡度 1 : 1.5 只換後面那個", q["do"] and q["do"][0][1:] == ["1.5", "1.6"], q)

    # ---- 圖塊裡面的字 ----
    q = pin("塊2", "水位計 高 1.60 m", "水位計 高 1.50 m")
    ok("圖塊裡的字，點得到也換得到", q["do"] and q["do"][0][0].startswith(H["塊2"] + ".") and not q["ask"], q)
    q = pin("塊1", "閘門 寬 0.70 m", "閘門 寬 0.60 m")
    ok("同一個圖塊用了兩次，改了兩個都會變：要問", "2 個" in q["ask"], q)

    # ---- 劃掉 ----
    S = marks.sheet(R, R.sheets[0])
    b = S.box[next(i for i, (r, _) in enumerate(S.rows) if R.tag(r) == H["標題"])]
    y = (b[1] + b[3]) / 2
    q = marks.settle(R, {"how": "PDF 註解", "say": "", "line": [[b[0], y], [b[2], y]], "strike": True, "sheet": S.name})
    ok(
        "一條線劃掉標題，疊在上面的另一行字不算，但是要講",
        q["ents"] == [H["標題"]] and q["kind"] == "刪" and H["疊"] in q["skip"],
        q,
    )

    b = S.box[next(i for i, (r, _) in enumerate(S.rows) if R.tag(r) == H["同一"])]
    y = (b[1] + b[3]) / 2
    q = marks.settle(R, {"how": "PDF 註解", "say": "", "line": [[b[0], y], [b[2], y]], "strike": True, "sheet": S.name})
    ok("刪掉一句，別處一模一樣的要提醒", q["ents"] == [H["同一"]] and [H["同二"]] in q["also"].values(), q)

    # ---- 真的改 ----
    for s in ("排放孔口寬度改 35 公分", "東側截水溝溝底改 102.40"):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            marks.main([str(f), s])
    with contextlib.redirect_stdout(io.StringIO()) as o, contextlib.redirect_stderr(o):
        for k in "12":
            marks.main([str(f), "--do", k])
    N = Reader(f, quiet=True)
    now = {k: N.tagged(H[k][1:])[0]["text"] for k in ("孔寬", "孔註", "東溝", "西溝", "堰寬")}
    ok(
        "照清單改：該變的變了，別的沒動",
        now
        == {
            "孔寬": "0.35",
            "孔註": "排放孔口 寬 0.35 m",
            "東溝": "東側截水溝 溝底 EL.102.40",
            "西溝": "西側截水溝 溝底 EL.103.10",
            "堰寬": "3.00",
        },
        (now, o.getvalue()[-300:]),
    )
finally:
    shutil.rmtree(T, ignore_errors=True)

print(f"{n - bad}/{n}")
sys.exit(bool(bad))
