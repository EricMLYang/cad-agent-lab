"""審查意見那一輪：讀成一條一條、對到圖上、寫回覆表、核對「已修正」是不是真的改了。人名、工程都是編的。
假的回覆要抓得到，老實的回覆不能冤枉。"""

import contextlib, csv, io, json, os, re, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

import ezdxf

T = Path(tempfile.mkdtemp(prefix="comments_"))
os.environ["CAD_CACHE"] = str(T / "cache")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import acad, dxf_diff, realcad
import comments as C
import minutes

good = n = 0


def t(name, ok, more=""):
    global good, n
    n, good = n + 1, good + bool(ok)
    if not ok:
        print("錯 ", name, str(more)[:900])


def run(*a):
    """跑一次指令：(結束碼, 印出來的, 錯誤)。"""
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        c = C.main([str(x) for x in a])
    return c, o.getvalue(), e.getvalue()


# ---- 講的是哪張圖 ----
K = ["D-01", "D-02", "D-03", "A-14", "A-15", "A-16", "A-17", "S-18"]
for say, want in (
    ("圖 D-02、03 請補尺寸", ["D-02", "D-03"]),
    ("A-14 至 A-17 比例不符", ["A-14", "A-15", "A-16", "A-17"]),
    ("圖說A14請標示", ["A-14"]),
    ("圖 S-18/20 請修正", ["S-18"]),
    ("詳報告書 P2-7、表 2-2", []),
    ("CNS-560、SD-420W 鋼筋請註明", []),
    ("沉砂池 ST-1 請補充高程", []),
    ("陰井 B2 溝底高程 22.72", []),
):
    t(f"圖號：{say}", C.cites(say, K)[0] == want, C.cites(say, K))
t("圖 7/13 這種第幾張", C.cites("圖 7/13 請補充", [])[0] == ["7/13"], C.cites("圖 7/13 請補充", []))
for say, want in (
    ("圖 C/01 植生穴平面示意圖", ["C-01"]),
    ("圖號 E100、E101：電力單線圖請標示", ["E-100", "E-101"]),
    ("A105、E106、W108 圖號之圖說，請改名稱", ["A-105", "E-106", "W-108"]),
    ("L2-22、L2-23 鋼樑與牆結合處請加勁", ["L2-22", "L2-23"]),
    ("請補充，配合 W104 平面圖計算", ["W-104"]),
    ("張號 3/8 一樓平面圖請修正", ["3/8"]),
    ("圖 A4-1 輔助鋼筋與鋼筋詳圖 D10 不符", ["A4-1"]),  # D10 是鋼筋
    ("披覆 NY-12 尼龍套，直徑請查明", []),
    ("陰井 W104 溝底請更正", []),  # 沒有講到圖，也不是這套圖的圖號
):
    t(f"圖號：{say}", C.cites(say)[0] == want, C.cites(say))
for say, want in (("設計圖 S2、S3，自由梁應註明", ["S-2", "S-3"]), ("全套管基樁(A-13、14)設計圖尚有剖面未貫入", ["A-13", "A-14"]), ("詳圖 A-13，3)另請補充", ["A-13"]), ("詳圖 A-13(補充，3)另請說明", ["A-13"])):  # fmt: skip
    t(f"圖號：{say}", C.cites(say)[0] == want, C.cites(say))
t("這套圖真的有的圖號，前面沒寫「圖」也認得", C.cites("E106 非林下步道，請更正", ["E106", "W104"])[0] == ["E106"])
t("兩個字的圖號會跟陰井同名，前面沒寫「圖」不算", C.cites("陰井 B2 溝底請更正", ["B2"])[0] == [])
t("表號、頁碼另外放", C.cites("詳 P2-7、表 2-2")[1] == ["P2-7", "表2-2"], C.cites("詳 P2-7、表 2-2"))

# ---- 誰處理 ----
import domain

D = domain.load(["tw-base"]) if hasattr(domain, "load") else None
for say, sh, want in (
    ("圖 D-02 剖面請標示尺寸。", ["D-02"], "圖"),
    ("放流管坡度是否過緩，請再考量。", [], "定"),
    ("無意見。", [], "無"),
):
    t(f"歸給誰：{say}", C.hand(say, D, sh)[0] == want, C.hand(say, D, sh))

# ---- 數字 ----
a = lambda s: [(round(v, 6), u) for _, v, u in C.amounts(s)]
t("清單的號碼、圖號、日期不是數字", a("3. 圖 D-02 於 115 年 5 月 6 日改 0.40 m") == [(0.4, "m")], a("3. 圖 D-02 於 115 年 5 月 6 日改 0.40 m"))  # fmt: skip
t("樁號是樁號，GL -0.45 是 0.45", a("0K+180 GL -0.45") == [(180, "樁"), (0.45, "")], a("0K+180 GL -0.45"))
for x, y, same in (("15 公分", "0.15 m", True), ("0.90 m", "90", True), ("1/100", "1%", False), ("0K+180", "180", False), ("251300.123", "251300.128", False)):  # fmt: skip
    t(f"{x} 和 {y} {'一樣' if same else '不一樣'}", C.equal(C.amounts(x)[0], C.amounts(y)[0]) == same)
t("數字前面的詞", [C.label(s, (v,)) for s, v in (("溝底 EL.22.72", "22.72"), ("寬 0.4 孔頂 EL.102.75", "102.75"), ("22.72", "22.72"))] == ["溝底", "孔頂", ""])  # fmt: skip
was = "1. 混凝土強度 210 kgf/cm²，鋼筋 fy = 4200。 2. 保護層 5 cm，最外層鋼筋量起。 3. 伸縮縫每 20 m 一道，填縫料另詳。 4. 洩水孔每 2 m 一支，兩側相同。"
now = was.replace("保護層 5", "保護層 7.5").replace("4. ", "4. 止水帶寬 20 cm。 5. ").replace("每 2 m", "每 1.5 m")
P = C.parts(was, now)
t("一段說明改了兩句、插了一句，分開算，後面跳號不算", sorted(bool(p) for p, _ in P) == [False, True, True] or len(P) == 2, P)  # fmt: skip
t("每一處只講自己那一句", all(("保護層" in q) + ("洩水孔" in q) < 2 for _, q in P), P)

# ---- 整套走一次：排水圖，真的改幾處，回覆有真有假 ----
A = T / "山坡地（綉）"
A.mkdir()
F = A / "滯洪池.dxf"
shutil.copy(ROOT / "cases/03_detention/opus56_r2/output.dxf", F)
(A / "預算書.csv").write_text("項次,工項,單位,數量\n1,放流溝 U 型 淨寬 60 cm,m,12.0\n", encoding="utf-8")
(A / "水理計算書.txt").write_text("一、開發後洪峰 0.182 cms。\n", encoding="utf-8")
# (意見, 回覆, 真的嗎)
Q = [
    ("圖 D-03 之 A-A 剖面，集水坑請標示坑底高程。", "已標示「坑底 EL.99.50」，詳圖 D-03。", 1),
    ("W7 溝底高程 102.75 請修正為 102.70。", "遵照辦理，W7 溝底已修正為 102.70，詳圖 D-01、D-04。", 1),
    ("欄杆高度 1.10 m，請提高為 1.20 m。", "欄杆高度已修正為 1.20 m，詳圖 D-02。", 0),  # 別張圖還是舊的
    ("溢洪口寬度 3.00 m 不足，請加寬為 3.50 m。", "遵照辦理，溢洪口寬度已加寬為 3.50 m，詳圖 D-02。", 0),  # 沒改
    (
        "集水坑 1.0 × 1.0 × 0.5 m 請加大為 1.2 × 1.2 × 0.5 m。",
        "集水坑已改為 1.2 × 1.2 × 0.5 m，詳圖 D-02。",
        0,
    ),  # 字改了，尺寸量出來還是 1.00  # fmt: skip
    ("圖 D-05 各集水井請註明為預鑄或場鑄。", "已註明「集水井採場鑄」，詳圖 D-05。", 0),  # 圖上沒有這幾個字
    ("爬梯踏步間距請標示。", "踏步間距 0.30 m 已標示於圖 D-02 說明第 4 點。", 1),  # 本來就有
    ("請補充溢洪口之水理計算。", "已補充於水理計算書第三節。", 1),
    ("預算書之放流溝長度 12.0 m 與圖說 15.1 m 不符，請修正。", "預算書已修正為 15.1 m。", 0),  # 預算書沒動
    ("沉砂池清淤頻率請說明。", "每年汛期前及颱風過後各清除一次。", 1),
    ("滯洪體積不足 14.0 m³，請檢討。", "", 0),
    ("爬梯寬度 0.40 m 請修正為 0.45 m。", "爬梯寬度已修正為 0.45 m，詳圖 D-77。", 0),  # 沒有這張圖
    ("消能井尺寸係暫擬，請確定後刪除「暫擬」字樣。", "已刪除「暫擬」字樣，詳圖 D-01、D-02。", 0),  # 只刪了一半
    ("放流溝坡度 7.3% 請檢討減緩。", "下游溝底高程固定，維持原設計坡度，並設消能井消能。", 1),  # 說不改，有理由
    ("圖 D-01 請補充指北針。", "圖 D-01 右上角已有指北針。", 1),
    ("放流溝淨寬 0.60 m 請加寬為 0.80 m。", "放流溝淨寬已修正為 0.80 m，詳圖 D-02、D-05。", 0),  # D-01 還寫 60 cm
    ("圖 D-02 平面圖請加繪底版止水帶位置。", "已加繪於圖 D-02。", 1),  # 只有線，沒有字
    ("圖框日期請更新。", "日期已更新。", 1),
    ("審核欄空白，請補簽。", "已補簽。", 0),  # 簽名程式看不出來，要說看不出來
]
(A / "意見.txt").write_text(
    "「山坡地小型開發」滯洪沉砂池 審查會議紀錄\n一、審查意見：\n(一) 甲委員：\n"
    + "".join(f"{i}. {q}\n" for i, (q, *_) in enumerate(Q, 1))
    + "二、結論：請依委員意見修正，並於文到 14 日內檢送回覆對照表。\n",
    encoding="utf-8",
)
c, o, e = run("comments"[:0] or A, A / "意見.txt")
t("收下意見：幾條、期限、歸誰", c == 0 and f"{len(Q)} 條意見" in o and "14 日內" in o and "圖上要動手的" in o, (c, o[:500], e))  # fmt: skip
W = json.loads((A / "審查意見.json").read_text(encoding="utf-8"))["rounds"][-1]
t("現在的圖留了底", set(W["base"]) == {"滯洪池.dxf"} and list((A / ".審圖").glob("*_交辦_*")), W["base"])
t("指得到圖上是哪一個", any(x[2] == "#D4B" for x in W["items"][1]["at"]), W["items"][1])

d = ezdxf.readfile(F)
m, E = d.modelspace(), d.entitydb


def swap(H, a, b):
    for h in H.split():
        e = E[h]
        if e.dxftype() == "MULTILEADER":
            s = e.context.mtext.default_content
            assert a in s, (h, s)
            e.context.mtext.default_content = s.replace(a, b)
        else:
            k = "text"
            s = getattr(e, k) if e.dxftype() == "MTEXT" else e.dxf.text
            assert a in s, (h, s)
            setattr(e, k, s.replace(a, b)) if e.dxftype() == "MTEXT" else e.dxf.set("text", s.replace(a, b))


swap("D4B 253 346 34A", "102.75", "102.70")
swap("D5D", "1.10", "1.20")
swap("D55 3D1", "1.0 × 1.0 × 0.5", "1.2 × 1.2 × 0.5")
swap("D56", "0.40", "0.45")
swap("D51 D5B", "（暫擬）", "")
swap("D5C D7C", "淨寬 0.60", "淨寬 0.80")
lay = {"layer": "G-TEXT"}
m.add_text("坑底 EL.99.50", height=0.2, dxfattribs={**lay, "insert": (131.2, 98.9)})
m.add_lwpolyline([(29.9, 5.9), (45.1, 5.9), (45.1, 14.1), (29.9, 14.1)], close=True, dxfattribs={"layer": E["170"].dxf.layer})  # fmt: skip
for l in d.layouts:
    for i in l.query("INSERT"):
        for x in i.attribs:
            if x.dxf.tag == "DATE":
                x.dxf.text = "2027-01-05"
d.saveas(F)
(A / "水理計算書.txt").write_text("一、開發後洪峰 0.182 cms。\n三、溢洪口：堰上水深 0.11 m。\n", encoding="utf-8")
with open(A / "回覆對照表.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(("審查單位", "項次", "審查意見", "辦理情形"))
    w.writerows(("甲委員", i, q, r) for i, (q, r, _) in enumerate(Q, 1))
c, o, e = run(A, A / "回覆對照表.csv", "--json")
J = {x["n"]: x for x in json.loads(o)["items"]}
for i, (q, r, true) in enumerate(Q, 1):
    ok = J[i]["ok"] in ("✓—" if true else "✗？空")
    t(f"第 {i} 條{'老實的不能冤枉' if true else '沒做到的要抓到'}：{r[:24]}", ok, J[i])
t("有對不上的，結束碼是 1", c == 1, c)
why = lambda i: "；".join(J[i]["why"])
t("說得出證據：編號、從什麼變成什麼", "#D4B" in why(2) and "102.75" in why(2) and "102.70" in why(2), why(2))
t("本來就有的，說是收到意見以前就有", "以前就有" in why(7), why(7))
t("說改了沒改的，說舊的還寫在哪", "3.50" in why(4) and "舊的還寫在" in why(4), why(4))
c, o, e = run(A, A / "回覆對照表.csv")
t(
    "印出來先列對不上的",
    o.index("對不上，先改好再送") < o.index("看不出來，自己看一下") and "改得對不對還是要人看" in o,
    o[:600],
)

# ---- 記回覆、寫成表、再讀回來 ----
c, o, e = run(A, "--say", "2", "照改，W7 溝底改為 102.70，詳圖 D-01、D-04")
(A / "我的回覆.txt").write_text("7：踏步間距 0.30 m 已標示於圖 D-02。\n10,14：說明如附件。\n", encoding="utf-8")
c2, o2, e2 = run(A, "--say", A / "我的回覆.txt")
R = {q["n"]: q.get("reply") for q in json.loads((A / "審查意見.json").read_text(encoding="utf-8"))["rounds"][-1]["items"]}  # fmt: skip
t("一條一條記、一個檔一次記", c == c2 == 0 and R[2].startswith("照改") and R[10] == R[14] == "說明如附件。" and not R[1], R)  # fmt: skip
for x in ("99", "三"):
    t(f"沒有第 {x} 條要說", run(A, "--say", x, "照改")[0] == 1)
c, o, e = run(A, "--hand", "10", "算")
t("改分給誰", c == 0 and "計算" in run(A)[1], (c, e))
for name in ("回覆表.docx", "回覆表.csv"):
    c, o, e = run(A, "--out", A / name)
    B = minutes.read(A / name)["replies"]
    t(f"{name} 寫得出來、讀得回來", c == 0 and len(B) == len(Q) and B[1]["reply"].startswith("照改"), (c, o, e, len(B)))
    t(f"{name}：沒寫的照圖上改了什麼先寫草稿，標明是草稿", "草稿" in o and any("1.10" in b["reply"] and "1.20" in b["reply"] for b in B), [b["reply"] for b in B][:6])  # fmt: skip
    t(f"{name}：還沒回的寫「還沒回」，不是空著混過去", any("還沒回" in b["reply"] for b in B), [b["reply"] for b in B])
x = (A / "回覆表.csv").read_bytes()
t("CSV 用 Excel 開中文不會亂（有 BOM）", x.startswith(b"\xef\xbb\xbf"))
L = list(csv.reader(io.StringIO(x.decode("utf-8-sig"))))
(A / "少兩條.csv").write_text("\n".join(",".join(f'"{v}"' for v in r) for r in L[:-2]), encoding="utf-8-sig")
c, o, e = run(A, A / "少兩條.csv")
t("表上少了兩條，說得出是哪兩條", c == 1 and "漏了 2 條" in o and "圖框日期" in o, o[:500])
c, o, e = run(A, A / "意見.txt")
t("同一份再收一次，回覆和留底都還在", "都還在" in o and "照改" in o, (o[:300], e))

# ---- 沒有收過意見，只拿到一張寫好的表和舊圖 ----
B = T / "只有表"
B.mkdir()
shutil.copy(F, B / "滯洪池.dxf")
c, o, e = run(B, A / "回覆對照表.csv", "--json")
t(
    "沒有舊圖：說比不出改了沒有，不硬說對",
    c == 1 and {x["ok"] for x in json.loads(o)["items"]} & {"？"},
    (c, e, o[:300]),
)
c, o, e = run(B, A / "回覆對照表.csv", "--base", ROOT / "cases/03_detention/opus56_r2/output.dxf", "--json")
J2 = {-x["n"]: x["ok"] for x in json.loads(o)["items"]}
t("給了舊圖就比得出來", J2[2] == "✓" and J2[4] == "✗", J2)
t("圖檔本身沒有被動到", (B / "滯洪池.dxf").read_bytes() == F.read_bytes())

# ---- 收下和寫草稿一個指令做完 ----
N = T / "一次"
N.mkdir()
shutil.copy(F, N / "圖.dxf")
c, o, e = run(N, A / "意見.txt", "--out", N / "回覆表.docx")
t("給了紀錄又寫 --out：收下，草稿也寫好", c == 0 and "條意見" in o and "寫好" in o and (N / "回覆表.docx").is_file(), (c, o[-300:], e))  # fmt: skip
c, o, e = run(N, N / "回覆表.docx", "--out", N / "再一份.docx")
t("給的是回覆表又寫 --out：只核對，要說沒有寫", "沒有做" in e and not (N / "再一份.docx").exists(), (c, e))
(N / "算.txt").write_text(
    "審查意見\n甲委員：\n1. 池壁厚度是否足夠，請補充結構計算。\n2. 圖 D-02 請補充尺寸。\n", encoding="utf-8"
)
c, o, e = run(N, N / "算.txt", "--json")
(N / "別件.txt").write_text("審查意見\n甲委員：\n1. 圖 K-01 請補充尺寸。\n2. 圖 K-02 請補充比例。\n乙委員：\n1. 圖 K-03 請補充指北針。\n2. 圖 K-04 請補充圖例。\n", encoding="utf-8")  # fmt: skip
c, o2, e = run(N, N / "別件.txt")
t("剛收下就說誰講幾條，好跟紀錄對", "誰講幾條：甲委員 2、乙委員 2" in o2, o2[:300])
t("紀錄講的圖號一張都沒有，問是不是給錯圖", "是不是給錯圖" in o2, o2[:500])
c, o3, e = run(A)
t("之後看進度不用再說誰講幾條", "誰講幾條" not in o3, o3[:300])
t("「請補充結構計算」是要算，不是動手畫", [q["hand"][0] for q in json.loads(o)["items"]] == ["算", "圖"], o[:600])

# ---- 自己列的清單，拿原文對 ----
S = ["甲委員：", *(f"{i}. {q}" for i, (q, *_) in enumerate(Q, 1))]
G = T / "清單案"
G.mkdir()
shutil.copy(F, G / "圖.dxf")
put = lambda name, L: (G / name).write_text("\n".join(L) + "\n", encoding="utf-8") and G / name
c, o, e = run(G, A / "意見.txt", "--list", put("全.txt", S))
t("清單都是原文、沒有漏", c == 0 and f"{len(Q)} 條都是原文的字" in o, (c, o[:400], e))
c, o, e = run(G, A / "意見.txt", "--list", put("漏.txt", S[:-4] + S[-3:]))
t("清單漏了一條，說是哪一段", c == 0 and "清單裡沒有" in o and Q[-4][0][:12] in o, (c, o[:600], e))
c, o, e = run(G, A / "意見.txt", "--list", put("改.txt", [s.replace("欄杆高度 1.10", "欄杆高度 1.20") for s in S]))
t("清單抄錯字，不收，說從哪裡開始不一樣", c == 1 and "照抄原文" in e and "1.2" in e, (c, o[:200], e))

# ---- 一份紀錄好幾個工程 ----
two = "陸、審查意見：\n一、王委員\n案由一、甲溪環境改善計畫\n 1. 請說明前期成果。\n案由二、乙溪環境改善計畫\n 1. 圖 D-01 請標示樹種。\n二、結論：請修正。\n"
(G / "兩案.txt").write_text(two, encoding="utf-8")
c, o, e = run(G, G / "兩案.txt")
t("看不出是哪一個工程的，列出來讓人選", c == 1 and "--job 2" in e, (c, o[:200], e))
c, o, e = run(G, G / "兩案.txt", "--job", "2")
t("選了就只收那一個", c == 0 and "1 條意見" in o and "樹種" in o and "前期成果" not in o, (c, o[:300], e))

# ---- 別人的圖：直接畫在模型空間、簡體字、圖號寫在圖框裡 ----
H = T / "整地"
H.mkdir()
d = ezdxf.new(setup=True)
m = d.modelspace()
for x, y, s in ((0, 0, "日期"), (6, 0, "2026-11-28"), (20, 0, "图号"), (26, 0, "DS-LS-05"), (0, 40, "Y01"), (3, 41, "12.15"), (60, 40, "沟底标高 12.15 m"), (60, 60, "东出口"), (62, 58, "12.28"), (0, 80, "原地面等高线")):  # fmt: skip
    m.add_text(s, height=1, dxfattribs={"insert": (x, y)})
m.add_lwpolyline([(-5, -5), (90, -5), (90, 95), (-5, 95)], close=True)
d.saveas(H / "整地.dxf")
q = "審查意見\n甲委員：\n1. Y01 溝底標高 12.15 m 請降低為 12.05 m。\n2. 東出口高程 12.28 請修正為 12.25。\n3. 圖例「原地面等高線」請改為「現況等高線」。\n4. 圖面日期請更新。\n5. 請補充雨水口詳圖。\n"
(H / "意見.txt").write_text(q, encoding="utf-8")
run(H, H / "意見.txt")
d = ezdxf.readfile(H / "整地.dxf")
for e in d.modelspace().query("TEXT"):
    for a, b in (("标高 12.15", "标高 12.05"), ("12.28", "12.25"), ("原地面", "现况"), ("2026-11-28", "2026-12-31")):
        e.dxf.text = e.dxf.text.replace(a, b)
d.saveas(H / "整地.dxf")
say = ["溝底標高已降低為 12.05 m，詳圖 DS-LS-05。", "東出口高程已修正為 12.25。", "圖例已改為「現況等高線」。", "日期已更新。", "已補充雨水口詳圖，詳圖 DS-LS-06。"]  # fmt: skip
(H / "回.txt").write_text("\n".join(f"{i}：{s}" for i, s in enumerate(say, 1)), encoding="utf-8")
run(H, "--say", H / "回.txt")
c, o, e = run(H, "--check", "--json")
J = [(x["ok"], "；".join(x["why"])) for x in json.loads(o)["items"]]
t("Y01 旁邊的標高沒跟著改，抓得到", J[0][0] in "✗？" and "Y01" in J[0][1], J[0])
t("單獨一個數字，看旁邊寫的知道是東出口", J[1][0] == "✓", J[1])
t("繁體的回覆對得到簡體的圖", J[2][0] == "✓", J[2])
t("圖框的日期換了，算換了", J[3][0] == "✓", J[3])
t("圖號是三段的，不存在的抓得到", J[4][0] in "✗？" and "06" in J[4][1], J[4])

q = "審查意見\n甲委員：\n1. 圖 DS-LS-05 溝底標高請確認。\n2. 圖例「原地面等高線」請改名。\n3. Y01 請標示型式。\n4. 圖 DS-LS-05 請補充指北針。\n"
(H / "位置.txt").write_text(q, encoding="utf-8")
shutil.copy(H / "整地.dxf", T / "位置.dxf")
d = ezdxf.readfile(T / "位置.dxf")
for e in d.modelspace().query("TEXT"):
    e.dxf.text = e.dxf.text.replace("现况等", "原地面等")
(T / "位置").mkdir()
d.saveas(T / "位置" / "整地.dxf")
c, o, e = run(T / "位置", H / "位置.txt", "--json")
at = [[x[3] for x in q["at"]] for q in json.loads(o)["items"]]
t("頁籤沒寫圖號、圖框裡才有的，指得到那一處", any("标高" in x for x in at[0]), at)
t("引號裡的字，圖上一樣的就是它", at[1][:1] == ["原地面等高线"], at)
t("只寫代號的也找得到", "Y01" in at[2], at)
t("圖框裡的圖號不算位置", "DS-LS-05" not in sum(at, []), at)

# ---- 桌面上放了別案的圖 ----
Z = T / "桌面"
Z.mkdir()
shutil.copy(F, Z / "滯洪池.dxf")
shutil.copy(H / "整地.dxf", Z / "整地.dxf")
(Z / "甲.txt").write_text(
    "審查意見\n甲委員：\n1. W7 溝底高程請改為 102.70。\n2. 溝寬建議改為 0.60 m。\n", encoding="utf-8"
)
(Z / "乙.txt").write_text("審查意見\n乙委員：\n1. 東出口高程請標示。\n", encoding="utf-8")
c, o, e = run(Z / "滯洪池.dxf", Z / "甲.txt", "--json")
t("直接叫人改成某個數字的是動手畫，「建議」的要先決定", [q["hand"][0] for q in json.loads(o)["items"]] == ["圖", "定"], o[:600])  # fmt: skip
run(Z / "整地.dxf", Z / "乙.txt")
c, o, e = run(Z / "滯洪池.dxf")
t("同一個資料夾兩個案子，各看各的意見", "甲.txt：2 條" in o and "東出口" not in o, o[:300])
(Z / "兩案.txt").write_text(two, encoding="utf-8")
run(Z / "滯洪池.dxf", Z / "兩案.txt", "--job", "1")
run(Z / "整地.dxf", Z / "兩案.txt", "--job", "2")
c, o, e = run(Z / "滯洪池.dxf")
t("同一份紀錄兩個工程，收第二個不會蓋掉第一個", "前期成果" in o and "樹種" not in o, o[:300])
shutil.copy(Z / "滯洪池.dxf", Z / "滯洪池_B版.dxf")
c, o, e = run(Z / "滯洪池_B版.dxf")
t("改了檔名的圖，說收過的是哪一張", c == 1 and "滯洪池.dxf" in e and "--base" in e, (c, e))

# ---- 不打指令：圖和紀錄一起拖到 審圖.cmd ----
import outfit, review_page, webbrowser  # noqa: E402

shown = []
outfit.open_it = lambda p: shown.append(Path(p).name)
webbrowser.open = lambda u: shown.append(u)


def drop(*a):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        c = review_page.main(["--open", *map(str, a)])
    return c, o.getvalue(), e.getvalue()


Y = T / "拖 一次"  # 資料夾名稱有空格
Y.mkdir()
shutil.copy(ROOT / "cases/03_detention/opus56_r2/output.dxf", Y / "滯洪池.dxf")
raw = (Y / "滯洪池.dxf").read_bytes()
(Y / "紀錄.txt").write_text("審查意見\n甲委員：\n1. W7 溝底高程請改為 102.70，相關圖說請一併修正。\n2. 圖 D-02 池壁厚度是否足夠，請補充結構計算。\n乙委員：\n1. 無意見。\n二、結論：請於 115 年 1 月 15 日前提送。\n", encoding="utf-8")  # fmt: skip
c, o, e = drop(Y / "滯洪池.dxf", Y / "紀錄.txt")
t("拖圖和紀錄：收下、寫好回覆表、打開它", c == 0 and "3 條意見" in o and "甲委員 2、乙委員 1" in o and "1 月 15 日" in o and shown == ["滯洪池_回覆表.docx"] and (Y / "滯洪池_回覆表.docx").is_file(), (c, o, e, shown))  # fmt: skip
t("給人看的不寫指令和記號", "--" not in o and "**" not in o and "cad.py" not in o, o)
t("原圖一個位元組都沒動", (Y / "滯洪池.dxf").read_bytes() == raw)
A_ = (Y / "滯洪池.agent").read_text(encoding="ascii")
t("意見進了 AutoCAD 的清單，W7 帶著編號", "AIN" in o and '"CHECK"' in A_[:60] and "102.70" in A_ and '"D4B"' in A_, A_[:400])  # fmt: skip

import zipfile  # noqa: E402


def pen(f, after, say):
    """人在 Word 裡把某一條後面的「還沒回」改成自己寫的。"""
    with zipfile.ZipFile(f) as z:
        L = {n: z.read(n) for n in z.namelist()}
    x = L["word/document.xml"].decode()
    i = x.index("（還沒回）", x.index(after))
    L["word/document.xml"] = (x[:i] + say + x[i + 5 :]).encode()
    with zipfile.ZipFile(f, "w") as z:
        [z.writestr(n, b) for n, b in L.items()]


pen(Y / "滯洪池_回覆表.docx", "池壁厚度", "結構計算書第 3 章已補充。")
mine = (Y / "滯洪池_回覆表.docx").read_bytes()
d = ezdxf.readfile(Y / "滯洪池.dxf")
for h in ("253", "D4B", "346"):  # #34A 故意漏改
    e = d.entitydb[h]
    if e.dxftype() == "MULTILEADER":
        e.context.mtext.default_content = e.context.mtext.default_content.replace("102.75", "102.70")
    elif e.dxftype() == "MTEXT":
        e.text = e.text.replace("102.75", "102.70")
    else:
        e.dxf.text = e.dxf.text.replace("102.75", "102.70")
d.saveas(Y / "滯洪池.dxf")
c, o, e = drop(Y / "滯洪池.dxf", Y / "紀錄.txt")
G2 = {q["no"]: q["reply"] for q in minutes.read(Y / "滯洪池_回覆表_2.docx")["replies"] if q["who"] == "甲委員"}
t("改好圖再拖一次：改了什麼自己填進草稿", "102.70" in G2["1"] and "1 條照圖上改過的" in o, (G2, o))
t("人寫過的回覆表不會被蓋掉，寫好的帶到新的那一份", (Y / "滯洪池_回覆表.docx").read_bytes() == mine and "第 3 章" in G2["2"] and "你寫好的 1 條" in o, (G2, o))  # fmt: skip
c, o, e = drop(Y / "滯洪池.dxf", Y / "滯洪池_回覆表_2.docx")
t("拖回覆表：說改了、還有一處沒改的抓得到，也寫進 AutoCAD 的清單", c == 1 and "#34A" in o and '"34A"' in (Y / "滯洪池.agent").read_text(encoding="ascii"), (c, o))  # fmt: skip
t("拖圖的人看到的條號跟回覆表一樣，照人編", "甲委員第 1 條" in o and "第 1 條（甲委員" not in o, o)
c, o, e = drop(Y / "紀錄.txt")
t("只拖紀錄：說要跟圖一起拖", c == 2 and "一起拖" in e, (c, e))
(Y / "兩案.txt").write_text(two, encoding="utf-8")
sys.stdin = io.StringIO("2\n")
c, o, e = drop(Y / "滯洪池.dxf", Y / "兩案.txt")
sys.stdin = sys.__stdin__
t("好幾個工程的，問是哪一個，打號碼就好", c == 0 and "乙溪環境改善計畫" in o and "1 條意見" in o, (c, o[:500], e))
J = T / "一套圖"
(J / "圖").mkdir(parents=True)
shutil.copy(Y / "滯洪池.dxf", J / "圖" / "滯洪池.dxf")
shutil.copy(H / "整地.dxf", J / "圖" / "整地.dxf")
c, o, e = drop(J / "圖", Y / "紀錄.txt")
t("拖資料夾：一份回覆表，每張圖都有 AutoCAD 的清單", c == 0 and (J / "圖" / "回覆表.docx").is_file() and (J / "圖" / "滯洪池.agent").is_file() and "資料夾裡的圖" in o, (c, o, e))  # fmt: skip
X = T / "像桌面"
(X / "別的案子").mkdir(parents=True)
shutil.copy(Y / "滯洪池.dxf", X / "滯洪池.dxf")
(X / "別的案子" / "私人.txt").write_text("W7 溝底 102.75", encoding="utf-8")
S_ = C.Set(X / "滯洪池.dxf")
S_.papers()
t("只給一張圖，不會去讀旁邊資料夾裡的文件", not S_.docs and not S_.bad, (S_.docs, S_.bad))
S_ = C.Set(X)
S_.papers()
t("給的是資料夾，裡面的才讀", [p.name for p in S_.docs] == ["私人.txt"], S_.docs)
for i in range(21):
    (X / f"文件{i}.txt").write_text("W7 溝底 102.75", encoding="utf-8")
c, o, e = drop(X / "滯洪池.dxf", Y / "紀錄.txt")
t("旁邊一大堆文件的不讀，並且說沒有對", c == 0 and "有 21 份文件" in o and "都沒有對" in o, (c, o, e))  # fmt: skip
t("別人的檔名不會記進審查意見.json", "文件3" not in (X / "審查意見.json").read_text(encoding="utf-8"))
shutil.copy(ROOT / "cases/04_site_drainage/input/base_arch.dwg", X / "底圖.dwg")
(X / "電.txt").write_text("審查意見\n甲委員：\n1. 變壓器位置請標示與放流管之距離。\n", encoding="utf-8")
c, o, e = drop(X / "底圖.dwg", X / "電.txt")
if c == 2 and ".NET" in e:
    print("略過 DWG（這台電腦沒有轉檔程式）", e)
else:
    t("拖 DWG 一樣，清單寫在 DWG 旁邊", c == 0 and "1 條指得到地方" in o and (X / "底圖.agent").is_file(), (c, o, e))
W_ = lambda s: review_page.paths(s, nt=True)
t("Windows 拖兩個進視窗：有空格的加引號、中間沒有空格", W_(r'"C:\桌面\a b.dwg""D:\紀 錄.pdf"') == [r"C:\桌面\a b.dwg", r"D:\紀 錄.pdf"] and W_(r"C:\a.dwgC:\b.pdf") == [r"C:\a.dwg", r"C:\b.pdf"] and W_(r'C:\a.dwg "\\nas\共用 區\b.pdf"') == [r"C:\a.dwg", r"\\nas\共用 區\b.pdf"], (W_(r'"C:\桌面\a b.dwg""D:\紀 錄.pdf"'), W_(r"C:\a.dwgC:\b.pdf"), W_(r'C:\a.dwg "\\nas\共用 區\b.pdf"')))  # fmt: skip

# ---- 附的範例：照 docs/繪圖員試用.md 的 D 段走一次 ----
D4 = T / "範例"
shutil.copytree(ROOT / "cases/04_site_drainage/opus56", D4, ignore=shutil.ignore_patterns("preview", "review*", "判讀"))
fig, minute = D4 / "output.dxf", D4 / "範例_審查會議紀錄.docx"
c, o, e = drop(fig, minute)
t("範例：8 條，三個人", c == 0 and "王委員 3、李委員 3、工務單位 2" in o and "D-06" in json.dumps(json.loads((D4 / "審查意見.json").read_text(encoding="utf-8")), ensure_ascii=False), (c, o, e))  # fmt: skip
d = ezdxf.readfile(fig)
m = next(e for e in d.modelspace().query("MULTILEADER") if "陰井 B2" in e.context.mtext.default_content)
m.context.mtext.default_content = m.context.mtext.default_content.replace("22.72", "22.70")
d.saveas(fig)
c, o, e = drop(fig, minute)
t("範例：只改平面圖那一處，草稿先寫好", c == 0 and "1 條照圖上改過的先寫了草稿" in o, (c, o, e))
c, o, e = drop(fig, D4 / "output_回覆表.docx")
t("範例：別的地方還寫著 22.72，核對會說第 1 條對不上", c == 1 and "✗ 王委員第 1 條" in o and "舊的 22.72 還寫在" in o, (c, o, e))  # fmt: skip

exe = next((p for k, p in realcad.engines() if k == "opencad"), None)
if exe:  # 清單在 CAD 裡真的走一次：一條一條跳、回一句，圖不能變
    drop(fig, minute)
    Q4 = T / "範例_CAD"
    Q4.mkdir()
    [shutil.copy(p, Q4) for p in (*D4.glob("*.d[xw][fg]"), D4 / "output.agent", acad.LSP)]
    go = ["AIN"] * 9 + ["AIL", "3", "AIR", "外水位用 22.90 再算一次"]
    o = realcad.play(exe, Q4, [f"OPEN {Q4 / 'output.dxf'}", f'(load "{(Q4 / acad.LSP.name).as_posix()}")', *go, f"SAVEAS {Q4 / '存.dxf'}"])  # fmt: skip
    at = [int(x) for x in re.findall(r"^\[(\d+)/9\] \S+第 \d+ 條：", o, re.M)]  # 條號照人編：「王委員第 1 條」
    t("範例：真的 CAD 裡 AIN 一條一條走，每一條都印得出來", at[:9] == [*range(1, 10)] and "陰井 B2 溝底高程請改為 22.70" in o, o[-900:])  # fmt: skip
    shutil.copy(Q4 / "output.picked", fig.with_suffix(".picked"))
    p4 = acad.picked(fig)
    t("範例：他在 CAD 裡對第 3 條回的話，這邊讀得回來", [(x["item"], x["say"]) for x in p4] == [(3, "外水位用 22.90 再算一次")], p4)  # fmt: skip
    x = dxf_diff.compare(fig, Q4 / "存.dxf")
    t("範例：只是走過去看，圖沒有變", not (x["changed"] or x["added"] or x["deleted"]), x["changed"])
else:
    print("略過 在 CAD 裡走意見清單（這台電腦沒有）")

# ---- 用錯了要說 ----
c, o, e = run(H.parent / "沒有這個", "x.pdf")
t("找不到案子", c == 1 and "找不到" in e, (c, e))
c, o, e = run(G, G / "沒有.pdf")
t("找不到紀錄", c == 1 and "找不到" in e, (c, e))
print(f"{good}/{n}")
