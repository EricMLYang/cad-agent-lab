"""比答案的測試：該報的要報（數字、線、圖號、漏改、多改），對的畫法要安靜，沒得比的不能說過。"""

import hashlib, json, re, shutil, subprocess, sys, tempfile
import ezdxf
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp())
sys.path.insert(0, str(R / "tools"))
import score
from read import Lost

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def go(a, *b, **k):
    return score.score(str(a), [str(x) for x in b], k.pop("old", None), k.pop("need", None), check=False)[0]


one = lambda a, b, **k: go(a, b, **k)[0]
judged = lambda d: [t for ok, t in d["judge"] if ok is False]

# ---- 一段字裡的數字 ----
P = """3.302|3.30|1 0.35|0.4|0 0.403|0.40|1 2000|2.00|1 250|0.25|1 11.97_m|EL._11.970|1 1/400|0.25%|1 1/133.3|0.75%|1 1/160|0.63%|1
EL._13.71|EL._13.72|0 EL._100.00|100|0 6.50_cms|6.5|1 6.50_cms|6.50_m|0 1.0|1.02|0 D13@200|D13@20cm|1 D13@200|D10@200|0 23°|23.0|0 251376.085|251376.09|1
109.28|109.38|0 30_cm|300|1 120_m2|120_㎡|1 120_m2|120_m3|0 0K+140|0K+140.00|1 0K+140|0K+145|0 ②0K+024|0K+024|1 10'-6"|3.2_m|1"""
bad = []
for q in P.split():
    a, b, w = q.replace("_", " ").split("|")
    x, y = score.nums(a), score.nums(b)
    if bool(x and y and score.same(x[0][:2], y[0][:2])) != (w == "1"):
        bad.append((a, b, w))
say(not bad, f"{len(P.split())} 對數字，一不一樣都認得對", bad)

# ---- 一段字改了沒：圖號、比例、張數變了要報；換單位、換寫法不報 ----
P = """SHEET_C-2.0|SHEET_C-2.7|1 S=1:100|S=1:200|1 共_3_張|共_4_張|1 圖號_A-01|圖號_B-01|1 W7|W8|1 DN300|DN307|1
平面圖_S_=_1:100|平面圖_S=1:100|0 1/400|0.25%|0 L=3.302|L_=_3.30|0 2000|2.00|0 D10@20|D10@200mm|0 EL._12.32|EL.12.32|0"""
bad = [(a, b) for q in P.split() for a, b, w in [q.replace("_", " ").split("|")] if score.coded(a, b) != (w == "1")]
say(not bad, "圖號、比例變了要報，只換寫法的不報", bad)

# ---- 真的考題：同一題各畫各的 ----
C2, C3 = (R / "cases" / c for c in ("02_channel", "03_detention"))
A = C2 / "opus56/output.dxf"
before = hashlib.sha256(A.read_bytes()).hexdigest()
D = go(A, A, C2 / "opus56_r2", C2 / "gpt63/output.dxf")
by = {d["name"]: d for d in D}
say(by["opus56"]["pass"] and not by["opus56"]["marks"], "自己跟自己比：過，沒有東西要看", by["opus56"]["judge"])
say(by["opus56_r2"]["pass"] is True, "同一題重畫一次，畫對了就要過", by["opus56_r2"]["judge"])
t = "\n".join(score.talk(by["opus56_r2"] | {"page": None}))
say("少的題目沒說要" in t and "要補的" not in t, "過了的，不能又說少的小圖「要補」", t[:400])
say(not any(d["differ"] for d in D), "三份各畫各的，沒有亂報「同一個東西數字不一樣」", [d["differ"] for d in D][-1:])
say(D[-1]["name"] == "gpt63" and D[-1]["pass"] is False, "少寫設計流量的那份不過，排最後", [d["name"] for d in D])


def changed(src, fn, name):
    d = ezdxf.readfile(src)
    fn(d)
    d.saveas(T / name)
    return T / name


def swap(old, new, most=1):
    def fn(d):
        n = 0
        for e in d.query("TEXT MTEXT"):
            t = e.dxf.text if e.dxftype() == "TEXT" else e.text
            if old in t and n < most:
                n += 1
                t = t.replace(old, new)
                if e.dxftype() == "TEXT":
                    e.dxf.text = t
                else:
                    e.text = t
        assert n, old

    return fn


# 別人畫的那一份打錯一個有名字的數字：編號、圖層都不一樣，靠「誰的什麼」對
f = changed(C2 / "gpt63/output.dxf", lambda d: d.entitydb["1D2"].dxf.__setattr__("text", "12.280"), "錯一個.dxf")
q = one(A, f, need=str(C2 / "input"))
say([(d["name"], d["a"]["raw"], d["b"]["raw"], d["b"]["id"]) for d in q["differ"]] == [("0k+040 溝底", "12.220", "12.280", "#1D2")] and q["pass"] is False, "各畫各的，表格裡打錯一個高程要指得出來", (q["differ"], q["judge"]))  # fmt: skip

# ---- 各畫各的：題目給了坐標的線，要畫在那裡。圖層、編號不一樣沒關係 ----
P2, P3 = (C3 / f"{n}/output.dxf" for n in ("opus56", "gpt63"))
q = {d["name"]: (d["staked"], d["lines"]) for d in D}
say(q["opus56_r2"] == q["gpt63"] == (1, []), "別人畫的兩份，中心線都照測量坐標：不報", q)
q = go(P2, P3, C3 / "opus56_r2")
say(all(d["staked"] == 3 and not d["lines"] for d in q), "滯洪池的地界、平台、池框都對：牆上開的入水口不算畫歪", [(d["name"], d["staked"], d["lines"]) for d in q])  # fmt: skip
road = lambda d: next(e for e in d.modelspace().query("LWPOLYLINE") if e.dxf.layer == "C-CNTR" and len(e) == 11)


def drift(d):
    """中心線的一個轉折點，往旁邊挪半公尺。"""
    v = list((p := road(d)).get_points())
    p.set_points([*v[:4], (v[4][0] + 0.15, v[4][1] - 0.48, *v[4][2:]), *v[5:]])


f = changed(C2 / "gpt63/output.dxf", drift, "中心線畫歪.dxf")
q = one(A, f)
say(len(q["lines"]) == 1 and "11 點有 1 點對不上，最遠差 0.50 m" in q["lines"][0]["say"] and q["pass"] is False, "中心線一個點畫歪半公尺，要報", q["lines"])  # fmt: skip
t = "\n".join(score.talk(q | {"page": None}))
say("只比了題目給了坐標的 1 條" in t and "線要自己看" in t, "要說只比了哪幾條線", t[-400:])
q = one(A, changed(C2 / "gpt63/output.dxf", lambda d: road(d).explode(), "中心線炸開.dxf"))
say(not q["lines"], "同一條線炸成一段一段，不算畫歪", q["lines"])
q = one(A, changed(C2 / "gpt63/output.dxf", lambda d: d.modelspace().delete_entity(road(d)), "沒有中心線.dxf"))
say(len(q["lines"]) == 1 and "結果那裡沒有線" in q["lines"][0]["say"], "中心線沒畫，要報", q["lines"])
S = T / "給坐標"
(S / "需求").mkdir(parents=True)
shutil.copy(A, S / "答案.dxf")
rows = [x.split(",") for x in (C2 / "input/survey.csv").read_text(encoding="utf-8").split()]
(S / "需求/坐標.csv").write_text("\n".join(f"{x[2]},{x[1]}" for x in rows), encoding="utf-8")
(S / "case.toml").write_text('[score]\nfree = ["C-CNTR"]\n', encoding="utf-8")
q = one(S / "答案.dxf", f)
say(q["staked"] == 1 and not q["lines"], "北坐標寫在前面也認得；圖層寫進 free 就放過", (q["staked"], q["lines"]))

# ---- 同一份檔改出來的：線、標註、外觀、圖號 ----
line = lambda d: next(e for e in d.modelspace() if e.dxftype() == "LWPOLYLINE" and len(e) > 3)
text = lambda d: next(e for e in d.modelspace() if e.dxftype() == "TEXT" and "箱涵入口" in e.dxf.text)


def bend(d):
    p = line(d)
    v = list(p.get_points())
    p.set_points([(v[0][0], v[0][1] + 1, *v[0][2:]), *v[1:]])


def code(d):
    for s in d.layouts:
        for i in s.query("INSERT"):
            for a in i.attribs:
                if a.dxf.text == "C-03":
                    a.dxf.text = "C-02"
                    return
    raise AssertionError("沒有 C-03")


q = one(A, changed(A, bend, "動線.dxf"))
say(len(q["lines"]) == 1 and "形狀變了" in q["lines"][0]["say"] and not q["pass"], "一個點動 1 公尺要報，而且只報一處", q["lines"])  # fmt: skip
q = one(A, changed(A, lambda d: text(d).translate(3, 1, 0), "搬字.dxf"))
say(q["pass"] and not q["lines"] and q["note"], "只搬標註不算錯，但要說有搬", (q["lines"], q["note"]))
q = one(A, changed(A, lambda d: line(d).dxf.__setattr__("color", 3), "換色.dxf"))
say(q["pass"] and not q["lines"] and q["note"], "只換顏色不算錯，但要說有換", (q["lines"], q["note"]))
q = one(A, changed(A, code, "圖號.dxf"))
say(len(q["lines"]) == 1 and "C-02" in q["lines"][0]["say"], "圖號打錯要報", q["lines"])


# 圖塊裡的字、格線的字、同一句裡重複的數字，都要照編號對得到
H = R / "cases/01_house/opus56/output.dxf"


def many(d):
    for h, a, b in (("CD1", "柱 400", "柱 300"), ("8EB", "0.45", "0.54")):
        e = d.entitydb[h]
        if e.dxftype() == "MTEXT":
            e.text = e.text.replace(a, b, 1)
        elif e.dxftype() == "INSERT":
            e.attribs[0].dxf.text = e.attribs[0].dxf.text.replace(a, b)
        else:
            e.dxf.text = e.dxf.text.replace(a, b, 1)


q = one(H, changed(H, many, "圖塊和重複.dxf"))
say(sorted(d["b"]["raw"][-4:] for d in q["differ"]) == ["-0.54"[-4:], "300"], "高程標記（圖塊）和同一句裡重複的數字，打錯都要報", [(d["a"]["raw"], d["b"]["raw"]) for d in q["differ"]])  # fmt: skip
q = one(A, changed(A, lambda d: d.entitydb["1A5"].dxf.__setattr__("text", "N 2753800"), "格線.dxf"))
say(len(q["differ"]) == 1 and not q["pass"], "格線的坐標打錯，同一份檔改出來的也要報", q["differ"])


far = changed(A, lambda d: d.modelspace().add_text("備用 3.25", dxfattribs={"height": 1, "insert": (0, 0)}), "圖外.dxf")
q = one(far, changed(far, swap("備用 3.25", "備用 3.75"), "圖外2.dxf"))
say(len(q["lines"]) == 1 and q["pass"] is False, "沒有印在圖紙上的字改了，也要報", (q["lines"], q["looks"], q["note"]))


# ---- 編號整排移一號的（匯出的程式重編過），不能當成改了 ----
def small(name, rows, first=(), lines=((0, 0, 9, 0),)):
    d = ezdxf.new("R2018", setup=True, units=6)
    m = d.modelspace()
    [m.add_text(t, height=0.25).set_placement((50, 50 + i)) for i, t in enumerate(first)]
    [m.add_text(t, height=0.25).set_placement((0, 2 + i)) for i, t in enumerate(rows)]
    [m.add_line(p[:2], p[2:], {"layer": "WALL"}) for p in lines]
    d.saveas(T / name)
    return T / name


rows = [f"{a} 溝底 EL. {z:.2f}" for a, z in zip("甲乙丙丁戊己庚辛", (9.1, 9.25, 9.4, 9.55, 9.7, 9.85, 10.0, 10.15))]
a, b = small("原.dxf", rows), small("移一號.dxf", rows, ["新加的說明"])
q = one(a, b)
say(not q["differ"] and not q["lines"], "編號整排移一號，內容一樣：沒有不一樣", (q["differ"], q["lines"]))
say(q["pass"] is None, "沒有題目：只列差在哪，不說過", q["judge"])

# ---- 改圖題：漏改、多改、多刪、整張重畫 ----
new = [*rows]
new[2] = "丙 溝底 EL. 9.30"
base = small("base.dxf", rows, lines=((0, 0, 9, 0), (0, 20, 9, 20)))


def edit(name, texts=(), move=None, drop=None):
    d = ezdxf.readfile(base)
    for e in d.modelspace().query("TEXT"):
        for x, y in texts:
            e.dxf.text = e.dxf.text.replace(x, y)
    L = list(d.modelspace().query("LINE"))
    if move is not None:
        L[move].translate(0, 1, 0)
    if drop is not None:
        d.modelspace().delete_entity(L[drop])
    d.saveas(T / name)
    return T / name


key = edit("key.dxf", [("9.40", "9.30")], move=0)
q = one(key, edit("ok.dxf", [("9.40", "9.30")], move=0), old=str(base))
say(q["pass"] is True and q["given"] == [1, 1] and not q["marks"], "改圖題，改對了就過", (q["judge"], q["given"]))
q = one(key, base, old=str(base))
say(q["pass"] is False and q["given"] == [0, 1] and [l["how"] for l in q["lines"]] == ["漏改"], "什麼都沒改：數字 0 個、線漏改", (q["given"], q["lines"]))  # fmt: skip
q = one(key, edit("more.dxf", [("9.40", "9.30"), ("9.70", "9.90")], move=0), old=str(base))
say(q["pass"] is False and [d["b"]["raw"][-4:] for d in q["differ"]] == ["9.90"], "多改一個數字要報", q["differ"])
q = one(key, edit("drop.dxf", [("9.40", "9.30")], move=0, drop=1), old=str(base))
say(q["pass"] is False and [l["how"] for l in q["lines"]] == ["多刪"], "多刪一條線要報", q["lines"])
q = one(key, small("redo.dxf", new, ["a", "b", "c"], ((3, 3, 4, 9),)), old=str(base))
say(q["pass"] is False, "整張重畫不能算過", (q["how"], q["judge"]))


def stops(name, *a, **k):
    try:
        one(*a, **k)
        say(False, name, "沒有擋下來")
    except Lost as e:
        say(True, name, str(e))


stops("答案跟原圖一模一樣，要說檔案給錯了", base, key, old=str(base))
stops("答案不是從原圖改的，要說 --from 給錯了", key, key, old=str(A))
stops("答案不存在", T / "沒有.dxf", key)

# ---- 線的差異也可以放過：寫 #編號，或圖層名 ----
F = T / "放過線"
F.mkdir()
shutil.copy(key, F / "改好.dxf")
less = edit("drop2.dxf", [("9.40", "9.30")], move=0, drop=1)
q = one(F / "改好.dxf", less, old=str(base))
gone = q["lines"][0]["a"][0]
for free, want in ((gone, True), ("#FFFF", False)):
    (F / "case.toml").write_text(f'[score]\nfree = ["{free}"]\n', encoding="utf-8")
    q = one(F / "改好.dxf", less, old=str(base))
    say(
        q["pass"] is want,
        f"free 寫{'那條線的編號就放過' if want else '別的編號不能放過'}",
        (free, q["lines"], q["judge"]),
    )

# ---- 題目：讀不到數字不能算過；抄進說明不算畫了；可以放寬 ----
brief = T / "題目"
brief.mkdir()
(brief / "brief.md").write_text("這題沒有數字", encoding="utf-8")
q = one(a, small("空.dxf", ["什麼都沒寫"]), need=str(brief))
say(q["pass"] is not True, "題目裡沒有數字，結果是空的：不能說過", q["judge"])
(brief / "brief.md").write_text("甲 9.10、乙 9.25、丙 9.40、丁 9.55", encoding="utf-8")
q = one(a, small("空.dxf", ["什麼都沒寫"]), need=str(brief))
say(q["pass"] is False and q["given"] == [0, 4], "該有的四個都沒有：不過", q["judge"])
copy = (
    "設計條件依需求文件辦理。甲的溝底 9.10，乙的溝底 9.25，丙的溝底 9.40，丁的溝底 9.55，以上抄自需求文件，圖上沒有畫。"
)
q = one(a, small("抄.dxf", [copy]), need=str(brief))
say(q["pass"] is False and q["given"] == [0, 4], "把題目整段抄進說明，不算畫出來", q["given"])
case = T / "放寬"
case.mkdir()
shutil.copy(a, case / "答案.dxf")
wrong = small("丙錯.dxf", new, ["x"])
say(one(case / "答案.dxf", wrong, need=str(brief))["pass"] is False, "丙的高程不一樣：不過")
(case / "case.toml").write_text('[score]\nfree = ["丙", "9.40"]\n', encoding="utf-8")
say(one(case / "答案.dxf", wrong, need=str(brief))["pass"] is True, "寫進 free 就放過")
(case / "case.toml").write_text("[score]\nfre = []\n", encoding="utf-8")
stops("[score] 打錯字要講", case / "答案.dxf", wrong)

# ---- 好幾次的結果：先過關，再比省 ----
W = T / "跑"
for n, f, usd in (("貴", a, 3.2), ("省", a, 1.1), ("最省但是錯", wrong, 0.2)):
    (W / n).mkdir(parents=True)
    shutil.copy(f, W / n / "output.dxf")
    (W / f"{n}.meta.json").write_text(json.dumps({"usd": usd, "turns": 9, "seconds": 60}), encoding="utf-8")
D = go(a, *(W / n for n in ("貴", "省", "最省但是錯")), need=str(brief))
say([d["name"] for d in D] == ["省", "貴", "最省但是錯"], "便宜但沒過的排最後", [(d["name"], d["pass"]) for d in D])
say("US$1.10" in "\n".join(score.board(D, ["usd"])), "表上看得到花多少", score.board(D, ["usd"]))

# ---- 資料夾對資料夾：檔名一樣的互相比 ----
for d, t in (("答", rows), ("做", new)):
    (T / d).mkdir()
    shutil.copy(small("甲乙.dxf", t), T / d / "平面.dxf")
    shutil.copy(small("別的.dxf", ["牆頂 EL. 12.50"]), T / d / "剖面.dxf")
q = one(T / "答", T / "做")
say([(d["a"]["file"], d["b"]["raw"][-4:]) for d in q["differ"]] == [("平面.dxf", "9.30")], "資料夾對資料夾，說得出在哪一個檔", q["differ"])  # fmt: skip


# ---- 沒有圖紙、只有模型的檔：頁面一樣切得出來 ----
def bare(name, z, x):
    d = ezdxf.new("R2018")
    m = d.modelspace()
    for i, t in enumerate(("進水口 EL. 9.10", f"溝底 EL. {z}", "出水口 EL. 8.70")):
        m.add_text(t, dxfattribs={"height": 0.25, "insert": (1, 2 + i)})
    m.add_line((0, 0), (12, 0))
    m.add_line((x, 0), (x, 6))
    d.saveas(T / name)
    return T / name


f = bare("模型甲.dxf", "9.40", 3), bare("模型乙.dxf", "9.50", 5)
D, _, book = score.score(str(f[0]), [str(f[1])], check=False)
h = Path(score.page(D[0], book, D[0]["_"], T / "模型.html")).read_text(encoding="utf-8")
say(len(D[0]["marks"]) == 2 and h.count('class="ring"') == 4 and h.count('class="pin"') == 4 and "切不出來" not in h, "只有模型空間的檔，字和線兩處都切得出圖", (D[0]["marks"], h.count('class="ring"')))  # fmt: skip

# ---- 指令：頁面、結束碼、原檔不動 ----
evil = changed(A, swap("箱涵入口底高 EL. 11.02", "<script>alert(1)</script> 箱涵入口底高 EL. 11.20"), "壞字.dxf")
run = lambda *a: subprocess.run([sys.executable, str(R / "cad.py"), "score", *map(str, a)], capture_output=True, encoding="utf-8", cwd=T)  # fmt: skip
p = run(A, evil, "--no-check", "--need", C2 / "input")
page = T / "壞字_比答案.html"
h = page.read_text(encoding="utf-8") if page.is_file() else ""
say(p.returncode == 1 and str(page.name) in p.stdout and h.count("data:image/png") >= 2, "結果旁邊多一頁，圖片包在裡面", (p.returncode, p.stdout[-300:], p.stderr[-300:]))  # fmt: skip
say("<script" not in h and "&lt;script&gt;" in h and not re.search(r'(?:src|href)="https?:', h), "圖上的字不會變成網頁的程式，也不用連網")  # fmt: skip
p = run(a, b, "--no-check", "--no-page", "--json")
say(p.returncode == 0 and json.loads(p.stdout)["pass"] is None, "--json 讀得回來", p.stdout[:200] + p.stderr[-200:])
p = run(T / "沒有.dxf", b)
say(p.returncode == 2 and "找不到" in p.stderr and "Traceback" not in p.stderr, "給錯檔名：結束碼 2，講得清楚", p.stderr[-200:])  # fmt: skip
say(hashlib.sha256(A.read_bytes()).hexdigest() == before, "答案的檔一個位元都沒動")

print(f"{sum(r)}/{len(r)}")
