"""口語交代：相對的（再低 5 公分）、不能動的（坡度不變）、搬東西、換一種、沒有代號的（二樓主臥的窗），還有先試改給人看。
每一種都要：聽得懂的做對，不是這個意思的不亂動，守不住的會講。"""

import contextlib, hashlib, io, json, os, re, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="about_"))
os.environ["CAD_CACHE"] = str(T / "cache")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import heed, ledger, marks, vault
from read import Reader

good = n = 0


def t(name, ok, more=""):
    global good, n
    n, good = n + 1, good + bool(ok)
    if not ok:
        print("錯 ", name, str(more)[:600])


def run(fn, *a):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        c = fn([str(x) for x in a])
    return c, o.getvalue() + e.getvalue()


def copy(name, case):
    f = T / name / "圖.dxf"
    f.parent.mkdir()
    for g in (ROOT / "cases" / case).glob("*.d[xw][fg]"):
        shutil.copy(g, f if g.name == "output.dxf" else f.with_name(g.name))
    return f


def ask(f, say, R=None):
    """這句話聽成什麼。"""
    q = {"how": "一句話", "file": "", "at": "", "by": "", "time": "", "n": 1, "say": say}
    return marks.settle(R or Reader(f, quiet=True), q)


sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
W = {"坡度": {"sort": "坡"}, "縱斷面": {"sheets": ["D-02"]}, "其他": {"all": True}}
know = lambda w: W.get(w)

try:
    # ---- 一句話拆開 ----
    for s, left, kept in (
        ("放流管改成 φ400，坡度不變", "放流管改成 φ400", ["坡度不變"]),
        ("B2 溝底改 22.70，縱斷面先不要改", "B2 溝底改 22.70", ["縱斷面先不要改"]),
        ("維持坡度，放流管改 φ400", "放流管改 φ400", ["維持坡度"]),
        ("B2 溝底改 22.70，但是縱斷面不要動，其他照舊", "B2 溝底改 22.70", ["但是縱斷面不要動", "其他照舊"]),
        ("坡度維持 1%，放流管改 φ400", "坡度維持 1%，放流管改 φ400", []),
        ("縱斷面不要動", "縱斷面不要動", []),
        ("加註「坡度不變」", "加註「坡度不變」", []),
        ("B2 溝底改 22.70，這個月先不用改", "B2 溝底改 22.70，這個月先不用改", []),
        ("「流向」拿掉，箭頭留著", "「流向」拿掉，箭頭留著", []),
    ):
        a, k = heed.hold(s, know)
        t(f"不能動的：{s}", a == left and [x["say"] for x in k] == kept, (a, k))
    for s, v, down, deep in (
        ("A2 溝底要再低 5 公分", 0.05, True, False),
        ("溝底往下 5 公分", 0.05, True, False),
        ("池子再深 20 cm", 0.2, False, True),
        ("水溝淺 10 公分", -0.1, False, True),
        ("牆再厚 5 公分", 0.05, False, False),
    ):
        d = heed.step(s) or {}
        t(f"跟現在比的：{s}", abs(d.get("step", 9) - v) < 1e-9 and (d["down"], d["deep"]) == (down, deep), d)
    for s in ("欄杆高 1.2 公尺", "加寬到 50 公分", "B2 陰井溝底改 22.70", "溝寬 30 cm，溝深 40 cm"):
        t(f"不是跟現在比的：{s}", heed.step(s) is None, heed.step(s))
    for s, d in (("B1 往右移 2 公尺", (2, 0)), ("陰井向北平移 1.5 公尺", (0, 1.5)), ("柱子左移 30 公分", (-0.3, 0)), ("移往南邊 50 cm", (0, -0.5))):  # fmt: skip
        g = heed.shift(s) or {}
        t(f"搬：{s}", (round(g.get("dx", 9), 6), round(g.get("dy", 9), 6)) == d, g)
    for s in ("溝底往下 5 公分", "箭頭往右移一點", "往下游 20 公尺處加一個陰井", "右側 2 公尺範圍內不要種樹"):
        t(f"不是搬：{s}", heed.shift(s) is None, heed.shift(s))
    t(
        "米、厘米、毫米看得懂",
        heed.metric("2 米、30厘米、12毫米") == "2 公尺、30公分、12公釐",
        heed.metric("2 米、30厘米、12毫米"),
    )
    t("引號裡和不是單位的米不動", heed.metric("「3米」的字、米色、玉米") == "「3米」的字、米色、玉米")

    # ---- 排水圖 ----
    f = copy("排水", "04_site_drainage/opus56")
    R = Reader(f, quiet=True)
    q = ask(f, "A2 溝底要再低 5 公分", R)
    t(
        "再低 5 公分：平面、表、縱斷面、剖面四處都算好",
        not q["ask"] and sorted(q["do"]) == [[h, "22.75", "22.70"] for h in ("#19A", "#240", "#51E", "#A8C")],
        q["do"],
    )
    t("再低 5 公分：沒有剩下沒聽懂的", q["rest"] == [], q["rest"])
    q = ask(f, "滯洪池加深 20 公分，其他跟著調", R)
    t(
        "池子加深：變的是池底，往下",
        not q["ask"] and {tuple(d[1:]) for d in q["do"]} == {("21.35", "21.15")},
        (q["ask"], q["do"]),
    )
    t("其他跟著調：記成連動", q["follow"] == ["其他跟著調"] and q["rest"] == [], (q["follow"], q["rest"]))
    q = ask(f, "放流管改成 φ400，坡度不變", R)
    t(
        "坡度不變：不是要改坡度",
        not q["ask"]
        and q["keep"] == [{"say": "坡度不變", "sort": "坡"}]
        and all(d[1:] == ["300", "400"] for d in q["do"])
        and q["do"],
        q,
    )
    q = ask(f, "B2 陰井溝底改 22.70，縱斷面圖先不要改", R)
    on = lambda h: {n for r in R.tagged(h.lstrip("#"))[:1] for n, *_ in R.printed(r)}
    t(
        "縱斷面先不要改：那張圖上的避開",
        q["do"]
        and q["held"]
        and not any("縱斷面" in s for d in q["do"] for s in on(d[0]))
        and all(any("縱斷面" in s for s in on(h)) for h in q["held"]),
        (q["do"], q["held"]),
    )
    q = ask(f, "B1 往右移 2 米", R)
    t(
        "搬：指到那個陰井，寫得出怎麼搬",
        q["move"]["who"] == "B1（陰井）"
        and (q["move"]["dx"], q["move"]["dy"]) == (2, 0)
        and q["move"]["how"].startswith("stretch(")
        and not q["ask"],
        q,
    )
    t("搬：不會變成換字", not q["do"], q["do"])
    how = q["move"]["how"]
    q = ask(f, "MH-1 的管底高程是不是寫錯了？", R)
    t("用問的就是問", q["kind"] == "問" and not q["do"], q["kind"])

    # ---- 房子 ----
    g = copy("房子", "01_house/opus56")
    H = Reader(g, quiet=True)
    q = ask(g, "W4 改成 W1 那種", H)
    t(
        "換一種：圖上那一樘，差在哪",
        not q["ask"] and q["turn"]["n"] == 1 and ["寬", "1800", "2400"] in q["turn"]["diff"] and not q["do"],
        q,
    )
    t(
        "換一種：數量、位置不是規格",
        not any(k in ("合計", "位置", "一樓", "二樓") for k, *_ in q["turn"]["diff"]),
        q["turn"],
    )
    q = ask(g, "W2 改成 W1 那種", H)
    t("換一種：好幾樘要問是哪一個", "8 個" in q["ask"] and len(q["opts"]) == 8, (q["ask"], len(q["opts"])))
    q = ask(g, "二樓主臥的窗加大到 2.4 米", H)
    t(
        "沒有代號：靠房間名稱找，本來就 2.4 的不算",
        len(q["opts"]) == 1 and q["opts"][0]["say"].startswith("W2") and "W1" in q["ask"],
        (q["ask"], q["opts"]),
    )
    q = ask(g, "二樓臥室2的門改成 90 公分", H)
    t(
        "沒有代號：不自己挑",
        q["ask"] and not q["do"] and all(o["say"][0] == "D" for o in q["opts"]),
        (q["ask"], q["do"]),
    )

    # ---- 守不守得住 ----
    c, o = run(marks.main, f, "B2 陰井溝底改 22.70，坡度不變")
    c, o = run(marks.main, f, "--do", 1)
    t("坡度不變：溝底改了坡度就變，要講", "可是 B1a 到 B2 算出來從" in o, o[-900:])
    f2 = copy("排水2", "04_site_drainage/opus56")
    run(marks.main, f2, "B2 陰井溝底改 22.70，縱斷面圖先不要改")
    c, o = run(marks.main, f2, "--do", 1)
    t("縱斷面沒動到：說對過了", "他說不能動的，對過都沒動" in o, o[-900:])
    code = T / "改.py"
    code.write_text('swap("#28F", "22.72", "22.70")', encoding="utf-8")
    run(vault.main_edit, f2, code, "-m", "縱斷面也改", "--fast")
    c, o = run(marks.main, f2)
    t("縱斷面動到了：要講", "可是動到那裡的 #28F" in o, o[-900:])

    # ---- 先試改，再真的改 ----
    f3 = copy("排水3", "04_site_drainage/opus56")
    run(marks.main, f3, "B1 往右移 2 米")
    code.write_text(how, encoding="utf-8")
    was, had = sha(f3), {p.name for p in f3.parent.iterdir()}
    temp = set(Path(tempfile.gettempdir()).iterdir())
    c, o = run(vault.main_edit, f3, code, "-m", "B1 往右移 2 公尺", "--try")
    t(
        "試改：原圖和資料夾都沒動，只多一張對照圖",
        sha(f3) == was and {p.name for p in f3.parent.iterdir()} - had == {"圖_試改.png"},
        (o[:300], {p.name for p in f3.parent.iterdir()} - had),
    )
    t("試改：暫存的收乾淨", not [p for p in set(Path(tempfile.gettempdir()).iterdir()) - temp if p.is_dir()])
    t("試改：接上來的管線一起拉", "#C7" in o and "整個搬 2 個" in o, o[:600])
    t("試改：標的長度、坐標表對不上了，要講", "L=49.86" in o and "坐標表" in o, o[-700:])
    t("試改：路徑說的是原來的地方", str(tempfile.gettempdir()) not in o.replace(str(T), ""), o[:300])
    try:  # 他的 DWG：印出來的路徑要照貼就能用，中文資料夾也一樣
        import dwg

        f5 = T / "繪圖員的桌面" / "社區排水.dwg"
        f5.parent.mkdir()
        dwg.convert(f3, f5)
    except Exception as e:
        print("略過 DWG（這台電腦沒有轉檔程式）", e)
    else:
        code.write_text('swap("#28F", "22.72", "22.70")', encoding="utf-8")
        for more in ((), ("--json",)):
            c, o = run(vault.main_edit, f5, code, "-m", "試", "--try", "--fast", *more)
            here = str(f5.resolve())
            t(
                "試改他的 DWG：路徑是他那個資料夾，照貼就能用",
                (
                    ledger.typable(here) in o
                    and not re.search(r"\\u[0-9a-f]{4}", o)
                    and o.count("private") <= 3 * here.count("private")
                )
                if not more
                else str(f5.resolve().with_suffix(".dxf"))
                in json.dumps(json.loads(o[o.index("{") :]), ensure_ascii=False).replace("\\\\", "\\"),  # noqa: E501
                o[:900],
            )
        # 交辦是照他的 DWG 收的，改的是轉出來的 DXF：改完一樣要說改了沒
        code.write_text('swap("#28F,#1A9", "22.72", "22.70")', encoding="utf-8")
        run(marks.main, f5, "陰井 B2 的溝底改 22.70")
        run(vault.main_edit, f5, code, "-m", "B2", "--fast")
        c, o = run(marks.main, f5.with_suffix(".dxf"))
        t("交辦從 DWG 收、改的是 DXF：說得出改了哪幾個", "圖上動了 2 個物件" in o and "#28F" in o, o[-700:])
        also = lambda o: next((x for x in o.splitlines() if "也寫著 22.72、沒說是誰的" in x), "")
        code.write_text('swap("#AAF,#ACD", "22.72", "22.70")', encoding="utf-8")
        was = also(o)
        run(vault.main_edit, f5.with_suffix(".dxf"), code, "-m", "跟著改", "--fast")
        now = also(run(marks.main, f5.with_suffix(".dxf"))[1])
        t(
            "跟著改好的，不再說它還寫著舊的",
            all(x in was for x in ("#AAF", "#ACD", "#AD9")) and now.count("#") == 1 and "#AD9" in now,
            (was, now),
        )  # noqa: E501
        code.write_text(how, encoding="utf-8")
    c, o = run(vault.main_edit, f3, code, "-m", "B1 往右移 2 公尺", "--pic", T / "對照.png")
    t("真的改：圖改了，也出得了對照圖", sha(f3) != was and (T / "對照.png").stat().st_size > 5000, o[:300])
    c, o = run(marks.main, f3)
    t("搬完核對：搬的跟他說的一樣", "✓ 跟他說的一樣" in o, o[-700:])
    code.write_text('swap("#28F", "99.99", "1")', encoding="utf-8")
    now = sha(f3)
    c, o = run(vault.main_edit, f3, code, "-m", "錯的", "--try")
    t("試改做不到：講原因，圖沒動", c == 2 and "99.99" in o and sha(f3) == now, (c, o[:300]))
    # ---- 審圖頁：點到陰井，數字整張列出來，改了傳回來 ----
    import review_page

    f4 = copy("排水4", "04_site_drainage/opus56")
    d, _ = review_page.build(f4)
    card = next(c for c in d["things"] if c[0].startswith("B2"))
    bed = next(v for v in card[1] if v[0] == "溝底")
    t(
        "審圖頁的卡片：B2 是陰井，溝底寫在四處，圖形點得到",
        "陰井" in card[0] and bed[1] == "22.72" and len(bed[3]) == 4 and card[3],
        card,
    )
    t("審圖頁的卡片：設計數字不當成東西", not any(c[0].startswith("放流管徑") for c in d["things"]))
    h = d["ents"][bed[3][0]][0]
    note = T / "回覆.txt"
    note.write_text(
        f"【審圖回覆】測試\n檔案 圖.dxf，版本 {d['ver']}-{d['q']}\n看的人：王技師\n\n另外標出來的：\n標1（D-01，x 1 y 1，物件 #{h}，圖層 G-TEXT）B2 的溝底\n   → 改成「22.70」（原本「22.72」）\n",
        encoding="utf-8",
    )
    run(marks.main, f4, note)
    q = marks.List(f4).items[0]
    t(
        "卡片上改一個數字，四處一起改，不用再問",
        not q["ask"] and len(q["do"]) == 4 and {tuple(x[1:]) for x in q["do"]} == {("22.72", "22.70")},
        (q["ask"], q["do"]),
    )
finally:
    shutil.rmtree(T, ignore_errors=True)
print(f"{good}/{n}")
sys.exit(good != n)
