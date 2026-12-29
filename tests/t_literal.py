"""把一段字換成另一段字：英文圖、版次、圖名、英呎、φ、簡體，還有存成 PDF 的意見表、別張圖當參考。
每一條都是拿外面的圖考的時候真的錯過的。最怕的是沒問就改錯地方，所以一半在考「該問的有沒有問」。"""

import contextlib, io, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import ezdxf, ledger, literal, marks, pdftable
from read import Reader

bad = n = 0


def ok(what, got, note=""):
    global bad, n
    n += 1
    bad += not got
    if not got:
        print("錯 ", what, str(note)[:500])


T = Path(tempfile.mkdtemp(prefix="literal_"))


def draw(name, rows, unit=6):
    """(x, y, 字) 排成一張圖，外面一個框。"""
    d = ezdxf.new("R2018", setup=True)
    d.units = unit
    m = d.modelspace()
    m.add_lwpolyline([(-20, -20), (400, -20), (400, 277), (-20, 277)], close=True)
    for x, y, t, *h in rows:
        m.add_text(t, height=h[0] if h else 3, dxfattribs={"insert": (x, y)})
    f = T / name / "圖.dxf"
    f.parent.mkdir()
    d.saveas(f)
    return f


def say(f, *s):
    return marks.take(f, list(s), Reader(f, quiet=True))[1]


def did(q):
    return [tuple(d[1:]) for d in q["do"]]


def after(f, q):
    """照清單換完以後，那幾行字長什麼樣子。"""
    N, out = Reader(f, quiet=True), []
    for h, a, b in q["do"]:
        t = N.tagged(h.lstrip("#"))[0]["text"]
        out.append(t.replace(a, b, 1) if a in t else "換不到")
    return out


try:
    ok(
        "直的引號：括住字的和英吋分得開",
        literal.quotes('change "BEDROOM 2" to "STUDY"') == "change 「BEDROOM 2」 to 「STUDY」"
        and literal.quotes("CEILING +10'-6\" 改成 +10'-0\"") == "CEILING +10'-6\" 改成 +10'-0\"",
        literal.quotes('change "BEDROOM 2" to "STUDY"'),
    )
    f = draw(
        "英",
        [
            (0, 250, "BEDROOM 1"),
            (0, 200, "BEDROOM 2"),
            (0, 150, "Pipe Ø1200"),
            (0, 100, "CEILING +10'-6\""),
            (0, 50, "CEILING +21'-6\""),
            (100, 250, "REV  A"),
            (100, 200, "DN200 WATER"),
            (100, 150, "OUTFALL 1"),
            (100, 144, "INV 638.2"),
            (100, 100, "OUTFALL 2"),
            (100, 94, "INV 0.6417"),
            (200, 250, "Loess"),
            (200, 200, "loess"),
            (200, 150, "ELECTRICAL ROOM"),
            (200, 100, "SEE D-01, D-02; TYP."),
            (200, 50, "EG 100.185 / FG 100.180"),
            (300, 250, "#4@20"),
            (300, 200, "4-#16"),
            (300, 150, "SHEET TITLE"),
            (300, 143, "SITE PLAN"),
            (300, 100, "ZONE A"),
            (300, 50, "ZONE A"),
        ],
    )
    for s, want in (
        ("BEDROOM 2 改成 STUDY", "STUDY"),
        ('please change "BEDROOM 2" to "STUDY".', "STUDY"),
        ("CEILING +10'-6\" 改成 +10'-0\"", "CEILING +10'-0\""),
        ("REV A 改成 REV B，並通知業主", "REV B"),
        ("DN200 WATER 改成 DN250", "DN250 WATER"),
        ("PIPE Ø1200 改成 Ø1000", "Pipe Ø1000"),
        ("loess 改成 silty loess", "silty loess"),
        ("SEE D-01, D-02; TYP. 應為 SEE D-01, D-03; TYP.", "SEE D-01, D-03; TYP."),
        ("4-#16 -> 6-#16", "6-#16"),
        ("#4@20 改成 #5@20", "#5@20"),
        ("SHEET TITLE 改成 GRADING PLAN", "GRADING PLAN"),
        ("OUTFALL 1 的 INV 改成 638.5", "INV 638.5"),
    ):
        L = say(f, s)
        q = L[0]
        ok(
            f"換得對，而且只收成一件：{s}",
            len(L) == 1 and not q["ask"] and after(f, q) == [want],
            (len(L), q["ask"], q["do"]),
        )
    for s, w in (
        ("ZONE A 改成 ZONE B", "2 處"),
        ("OUTFALL 1 改成東側", "還是要動圖"),
        ("ELECTRICAL ROOM 改成 G.05", "還是要動圖"),
        ("「EG 100.185 / FG 100.180」改成「EG 100.20」", "兩種讀法"),
        ("BEDROOM 1 改成 GUEST ROOM，含衛浴", "兩種讀法"),
        ("KITCHEN 改成 PANTRY", ""),
        ("ELECTRICAL ROOM 改成 3.50", ""),
    ):
        q = say(f, s)[0]
        ok(f"拿不準的要問，不可以自己改：{s}", q["ask"] and w in q["ask"] and not q["do"], (q["ask"], q["do"]))
    q = say(f, "BEDROOM 1 改成 GUEST ROOM，含衛浴")[0]
    ok("兩種讀法都列出來給他挑", [o["to"] for o in q["opts"]] == ["GUEST ROOM", "GUEST ROOM，含衛浴"], q["opts"])
    g = draw(
        "中",
        [
            (0, 200, "整地平台"),
            (0, 150, "既有構造物（示意）"),
            (0, 100, "溝底 EL. 102.40"),
            (100, 100, "坡度 1:200"),
            (0, 50, "放流口"),
            (200, 100, "2.50"),
            (200, 50, "孔口直徑 0.30"),
        ],
    )
    q = say(g, "整地平台 改成 S = 1:500 0K+000~0K+100")[0]
    ok("新的是一段字，不可以抓裡面的數字去改別的數字", not q["do"] and q["ask"], q["do"])
    q = say(g, "既有構造物(示意) 應為 既有構造物，水平 1:500")[0]
    ok("半形全形不一樣也對得到", q["do"] and q["do"][0][1] == "既有構造物（示意）" or "兩種讀法" in q["ask"], q)
    ok(
        "講的是量、不是名字：放流口改成 0+059 要問",
        (q := say(g, "放流口改成 0+059")[0])["ask"] and not q["do"],
        q["do"],
    )
    q = say(g, "擋土牆 改成 重力式擋土牆")[0]
    ok("圖上沒有這幾個字，不可以找個像的整行換掉", q["ask"] and not q["do"], q["do"])
    q = say(g, "孔口直徑請再確認")[0]
    ok("沒說改成多少：問，而且告訴他現在是多少", "0.30" in q["ask"] and not q["do"], q["ask"])
    s_ = draw("簡", [(0, 200, "液压泵电机"), (0, 150, "进水管 DN200")])
    q = say(s_, "液压泵电机 改成 备用电机")[0]
    ok("簡體的圖：換得到，寫上去的還是他打的簡體", did(q) == [("液压泵电机", "备用电机")] and not q["ask"], q["do"])
    w = draw(
        "兩個",
        [(0, 200, "西入池口 溝底 EL. 102.40"), (0, 100, "北入池口 溝底 EL. 102.40"), (200, 100, "欄杆 H = 1.10")],
    )
    q = say(w, "入池口的溝底改 102.50")[0]
    ok("西入池口、北入池口剛好一樣高：要問是哪一個", len(q["opts"]) == 2 and not q["do"], (q["ask"], q["do"]))
    q = say(w, "兩個入池口的溝底都改 102.50")[0]
    ok("他說了兩個都改，就不用問", len(q["do"]) == 2 and not q["ask"], (q["ask"], q["do"]))

    # ---- 他改好一處，代號換了開頭 ----
    f = draw("代號", [(0, 250 - 50 * i, f"CP-0{i + 1}") for i in range(4)] + [(200, 200, "LAB 01")])
    D = ezdxf.readfile(f)
    next(e for e in D.modelspace().query("TEXT") if e.dxf.text == "CP-01").dxf.text = "BM-01"
    D.saveas(T / "他改的.dxf")
    q = say(f, T / "他改的.dxf", "其他的照這樣")
    q = next(x for x in q if x["kind"] == "照")
    ok(
        "CP-01 改成 BM-01，其他的號碼照舊",
        sorted(d[2] for d in q["do"]) == ["BM-01", "BM-02", "BM-03", "BM-04"],
        q["do"],
    )

    # ---- 別張圖：當參考，不是「他改了四百個地方」 ----
    f = draw("我們的", [(0, 250 - 20 * i, f"NOTE {i}") for i in range(8)])
    ref = draw(
        "參考",
        [(0, 250, "DOOR SCHEDULE"), (0, 240, "D1 900x2100")] + [(100, 250 - 9 * i, f"ROOM {i}") for i in range(20)],
    )
    shutil.copy(ref, T / "參考圖.dxf")
    L, q, more = marks.take(f, [T / "參考圖.dxf", "加一個門表，照這張的 DOOR SCHEDULE 做"], Reader(f, quiet=True))
    ok(
        "參考圖認得出來，指得出他說的在參考圖哪裡",
        len(q) == 1
        and "參考圖" in " ".join(more)
        and not L.his
        and q[0]["like"].get("there")
        and "look" in q[0]["like"].get("look", "")
        and not q[0]["ask"],
        (q, more),
    )

    # ---- 審圖頁點的字有好幾行 ----
    P = ledger.parse(
        "【審圖回覆】x\n檔案 圖.dxf，版本 1b2c474a-0a1b2c\n看的人：某\n\n另外標出來的：\n標1（D-02，x 1 y 2，物件 #45B，圖層 T）文字：溢洪口 寬 3.00\n堰頂 EL. 102.30\n   → 改成「寬 3.50」\n標2（D-02，x 1 y 2，物件 #45C，圖層 T）文字：欄杆\n   → 刪掉\n"
    )
    ok("點到兩行字的，下一件也沒有被吃掉", len(P.get("pins") or P.get("marks") or []) == 2, P)

    # ---- 意見表存成 PDF ----
    import matplotlib

    matplotlib.use("pdf")
    import matplotlib.pyplot as plt
    import pypdf

    ROWS = [
        ["No.", "Sheet", "Comment", "Response"],
        ["1", "D-01", "INV 638.2 should be 638.5", ""],
        ["2", "D-03", "BEDROOM 2 should be STUDY,", ""],
        ["", "", "see revised schedule", ""],
        ["3", "", "Provide north arrow", "Done"],
    ]
    X = [0.08, 0.16, 0.30, 0.75, 0.92]

    def pdf(name, lines):
        fig = plt.figure(figsize=(8.27, 11.69))
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set(xlim=(0, 1), ylim=(0, 1))
        ax.axis("off")
        ax.text(0.3, 0.95, "Review comments", fontsize=14)
        y, Y = 0.9, [0.92]
        for i, r in enumerate(ROWS):
            for x, c in zip(X, r):
                ax.text(x + 0.005, y, c, fontsize=10)
            wrap = i + 1 < len(ROWS) and not ROWS[i + 1][0]
            y -= 0.016 if wrap else 0.04
            if not wrap:
                Y.append(y + 0.025)
        if lines:
            [ax.plot([X[0], X[-1]], [v, v], "k", lw=0.5) for v in Y]
            [ax.plot([v, v], [Y[0], Y[-1]], "k", lw=0.5) for v in X]
        ax.text(0.1, 0.2, "Reviewer signature and date of the meeting", fontsize=10)
        fig.savefig(T / name)
        plt.close(fig)
        return T / name

    want = [ROWS[0], ROWS[1], ["2", "D-03", "BEDROOM 2 should be STUDY, see revised schedule", ""], ROWS[4]]
    real = pdftable.subprocess.run
    for name, lines in (("格子.pdf", True), ("沒格子.pdf", False)):
        p = pdf(name, lines)
        for how in ("poppler", "pypdf"):
            if how == "pypdf":  # 這台電腦沒有 poppler 的時候

                def none(*a, **k):
                    raise OSError

                pdftable.subprocess.run = none
            try:
                G = pdftable.tables(pypdf.PdfReader(str(p)), p)
            finally:
                pdftable.subprocess.run = real
            ok(f"{name}：排回一格一格（{how}）", [r for r in (G[0][1] if G else []) if r[0]] == want, G)
    f = draw("表", [(0, 200, "INV 638.2"), (0, 100, "BEDROOM 2")])
    q = say(f, T / "格子.pdf")
    ok(
        "三條意見收成三件，前兩件看得懂要改什麼",
        len(q) == 3 and did(q[0]) == [("638.2", "638.5")] and q[2]["kind"] == "加",
        [(x["say"], x["do"], x["ask"]) for x in q],
    )
    p = pdf("沒有表.pdf", False)
    keep, pdftable.HEAD = pdftable.HEAD, "(?!)"
    ok("看不出表頭的，不硬排", pdftable.tables(pypdf.PdfReader(str(p)), p) == [])
    pdftable.HEAD = keep

    # ---- 改了以後的數量 ----
    f = draw("數", [(0, 200, "REV A"), (0, 100, "x")])
    o = io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
        marks.main([str(f), "REV A 改成 REV B"])
        marks.main([str(f), "--do", "1"])
    ok(
        "只換一個字，不會說 EOF 少了一個",
        "數量不一樣" not in o.getvalue() and "跟他說的一樣" in o.getvalue(),
        o.getvalue(),
    )
finally:
    shutil.rmtree(T, ignore_errors=True)
print(f"{n - bad}/{n}")
sys.exit(bool(bad))
