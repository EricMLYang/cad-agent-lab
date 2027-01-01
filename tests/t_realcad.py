"""真 CAD 那一支：找得到、認得出疊字、只認同一份檔的結果；AutoCAD 的指令檔不能用它不支援的東西。這台電腦有真的 CAD 才真的開一次。"""

import os, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
T = Path(tempfile.mkdtemp()).resolve()
import shutil, ezdxf, realcad as C, index, outfit

ENG = C.engines()
mine = next((str(p) for k, p in ENG if k == "opencad"), None)

index.CACHE = T / "cache"
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


(T / "OpenCADStudio.app/Contents/MacOS").mkdir(parents=True)
(T / "OpenCADStudio.app/Contents/MacOS/OpenCADStudio").write_text("")
(T / "accoreconsole.exe").write_text("")
os.environ["CAD_ENGINE"] = str(T / "OpenCADStudio.app")
a = C.engines()
os.environ["CAD_ENGINE"] = str(T / "accoreconsole.exe")
b = C.engines()
os.environ["CAD_ENGINE"] = str(T / "沒有")
c = C.engines()
say(
    a[0][0] == "opencad" and a[0][1].name == "OpenCADStudio" and b[0][0] == "autocad" and c == [],
    "照環境變數找 CAD，指錯就是沒有",
    (a, b, c),
)
os.environ.pop("CAD_ENGINE")
C.HERE = T
say(
    ("opencad", T / "OpenCADStudio.app/Contents/MacOS/OpenCADStudio") in C.engines(),
    "放在 .cad/ 的自己找得到，不用設環境變數",
)
C.HERE = T / "沒有"
s = C.script(Path("C:/t"))
say(
    "vla" not in s
    and "layoutlist" not in s
    and "_.-EXPORT" in s
    and all(f"<<{k}>>" in s for k in C.STEPS)
    and "CMDACTIVE" not in s
    and "while" not in s
    and s.rstrip().endswith("_Y"),
    "AutoCAD 的指令檔：沒有 ActiveX，每一步都有記號，也不等 CMDACTIVE（從指令檔裡看永遠不是 0，會跑不完）",
    s,
)
log = lambda *k: "\n".join(
    f"<<{x}>> drawing.dxf" + ("\nTotal errors found 0 fixed 0" if x == "audit" else "") for x in k
)
h = C.heard
say(
    not h(log(*C.STEPS), "drawing.dxf")["errors"] and h(log(*C.STEPS), "drawing.dxf")["opened"],
    "AutoCAD 的輸出：順利做完",
)
x = h(log("open", "audit"), "drawing.dxf")
say(any("audit" in e for e in x["errors"]), "AutoCAD 的輸出：停在一半，說得出停在哪", x)
x = h("<<open>> Drawing1.dwg\n<<audit>> Drawing1.dwg\nTotal errors found 0 fixed 0", "drawing.dxf")
say(not x["opened"] and "轉成 DWG" in x["errors"][0], "AutoCAD 的輸出：其實沒打開我們的檔，要說", x)
x = h(log(*C.STEPS).replace("found 0", "found 3") + "\nSubstituting [simplex.shx] for [kaiu.shx].", "drawing.dxf")
say("3" in x["errors"][0] and x["fonts_missing"] == ["kaiu.shx"], "AutoCAD 的輸出：錯誤數和少的字型", x)
# 中文版的 AutoCAD：沒有英文語言包，叫它用英文也照樣印中文。下面的中文句子是自己編的，只用來試「不靠認字」，不是真的輸出
zh = lambda a, b: "\n".join(
    [
        "<<open>> drawing.dwg",
        "<<audit>> drawing.dwg",
        "第 1 階段 已核查 400 個物件",
        "第 2 階段 已核查 400 個物件",
        f"核查到的錯誤總數 {a}，已修正 {b}",
        "已刪除 0 個物件",
        "<<again>> drawing.dwg",
        "以 [simplex.shx] 取代 [chineset.shx]。",
        "<<print>> drawing.dwg",
        "<<end>> drawing.dwg",
    ]
)
x, y = h(zh(0, 0), "drawing.dwg"), h(zh("1,010", 0), "drawing.dwg")
say(
    not x["errors"]
    and "1,010 個錯" in y["errors"][0]
    and "核查到的錯誤總數 1,010" in y["errors"][0]
    and x["fonts_missing"] == ["chineset.shx"],
    "AutoCAD 印中文：不認字也讀得出幾個錯，原文一起給",
    (x, y),
)
x = h(zh(0, 0).split("核查到的")[0], "drawing.dwg")
say("看不到 AUDIT 的結果" in x["errors"][0], "檢查做到一半就停：不能把「核查 400 個物件」當成結果", x)
x = h(zh(0, 0).replace("已刪除", "; 錯誤: 引數類型\n已刪除"), "drawing.dwg")
say(any("引數類型" in w for w in x["warnings"]) and not x["errors"], "中文的錯誤訊息列成警告", x)
t = "中文說明很多的一段字，零很少" * 40 + zh(0, 0)
say(
    C.decoded(t.encode("utf-16-le")) == C.decoded(b"\n" + t.encode("utf-16-le")) == C.decoded(t.encode()) == t,
    "訊息是 UTF-16、前面多一個位元組、或 UTF-8，都讀得對",
    C.decoded(t.encode("utf-16-le"))[:60],
)

# 假的 accoreconsole：照指令檔說的地方放檔，照記號印字（UTF-16，中文）。FAKE 說它這次要怎麼出錯
(T / "fake.py").write_text(
    """import os, re, subprocess, sys, time
from pathlib import Path
b = Path(sys.argv[sys.argv.index("/s") + 1]).read_bytes()
s = b.decode(os.environ["FAKE_CODE"]); how = os.environ["FAKE"]
Path("跑的地方.txt").write_text(os.getcwd(), encoding="utf-8")
def out(t): sys.stdout.buffer.write((t + "\\n").encode("utf-16-le")); sys.stdout.buffer.flush()
for k in re.findall(r"<<(\\w+)>>", s):
    out(f"<<{k}>> drawing.dxf")
    if k == "audit": out("核查到的錯誤總數 0，已修正 0")
    if k == "again": Path(re.search(r'DXFOUT" "(.*?)"', s)[1]).write_text("x")
    if k == "print" and how == "卡在出圖":
        c = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]); out(f"子程式 {c.pid}"); time.sleep(60)
if how == "不肯結束": time.sleep(60)
if how == "自己掛掉": sys.exit(5)
""",
    encoding="utf-8",
)
shell = C.shell


def fake(how, work, wait=20, code=None, rest=1):
    C.shell = lambda cmd, here, raw, w: shell([sys.executable, str(T / "fake.py"), *cmd[1:]], here, raw, w, rest)
    was, C.CODE = C.CODE, code or C.CODE
    os.environ |= {"FAKE": how, "FAKE_CODE": C.CODE}
    try:
        return C.autocad(T / "accoreconsole.exe", work / "drawing.dxf", work, wait)
    finally:
        C.shell, C.CODE = shell, was


def alive(pid):
    if os.name == "nt":
        return str(pid) in C.subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
    return C.subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()[
        :1
    ] not in ("", "Z")


def room(name):
    (T / name).mkdir()
    return T / name


w = room("技師ก的圖")  # 中文加泰文：不管這台 Windows 是哪一國的，總有一個字寫不進指令檔
at = tempfile.gettempdir
# 公司的電腦常常不准寫公用資料夾（2027-01-01 在 Windows 遇到 WinError 5）：第一個寫不進去，就換下一個
tempfile.gettempdir = lambda: str(T / "沒有這個資料夾")
was = os.environ.get("PUBLIC")
os.environ["PUBLIC"] = str(room("public"))
x = fake("正常", w, code="cp950")
os.environ["PUBLIC"] = str(T / "也沒有")
try:
    for k in ("ProgramData", "SystemDrive"):
        os.environ["_" + k] = os.environ.pop(k, "")
    y = C.NoCad("沒有說")
    try:
        fake("正常", room("技師ข的圖"), code="cp950")
    except C.NoCad as e:
        y = e
finally:
    for k in ("ProgramData", "SystemDrive"):
        if v := os.environ.pop("_" + k):
            os.environ[k] = v
    tempfile.gettempdir = at
    os.environ.pop("PUBLIC") if was is None else os.environ.update(PUBLIC=was)
ran = (w / "跑的地方.txt").read_text(encoding="utf-8")
say(
    not x["errors"]
    and x["again"] == w / "again.dxf"
    and x["again"].is_file()
    and (w / "go.scr").is_file()
    and "public" in ran
    and not Path(ran).exists()
    and "TEMP" in str(y),
    "資料夾名稱有這台電腦寫不出來的字：換到寫得進去的地方跑，結果放回原來的地方；都不行就說怎麼辦",
    (x, ran, y),
)
x = fake("正常", room("一"))
say(
    not x["errors"] and x["audit"] and [*x["steps"]] == [*C.DOING.values()] and x["plot_error"],
    "順利做完：說每一步幾秒；沒有印出 PDF 也要說",
    x,
)
w = room("二")
x = fake("卡在出圖", w, wait=8)  # GitHub 的 Windows 光開 Python 就可能要兩三秒
o = (w / "accoreconsole.txt").read_text(encoding="utf-8")
pid = int(o.partition("子程式 ")[2].split()[0]) if "子程式" in o else 0
say(
    "停在「出圖」" in x["errors"][-1]
    and "--wait" in x["errors"][-1]
    and "<<print>>" in o
    and x["tail"]
    and x["again"]
    and "pdf" not in x
    and pid
    and not alive(pid),
    "卡住了：時間到就關掉，連它開的子程式一起；說停在哪一步，印過的字都留著",
    (x, pid and alive(pid)),
)
say(
    "它最後說的" in C.say({"file": "圖", "autocad": True, **x})
    and "出圖 " in C.say({"file": "圖", "autocad": True, **x}),
    "卡住的報告看得到最後幾行和每一步的秒數",
)
x = fake("不肯結束", room("三"))
say(not x["errors"] and "沒有自己結束" in x["warnings"][0], "都做完了卻不肯結束：關掉，結果照用，要說", x)
x = fake("自己掛掉", room("四"))
y = h(log("open"), "drawing.dxf", 5)
say(
    not x["errors"] and "結束碼 5" in y["errors"][-1] and "檢查" not in y["errors"][-1],
    "做到一半自己停的：說結束碼",
    (x, y),
)
box = lambda t, x, y: (t, (x, y, x + 10, y + 3))
say(
    len(C.piled([box("甲", 0, 0), box("乙", 5, 1), box("丙", 40, 0)])) == 1
    and not C.piled([box("甲", 0, 0), box("乙", 0, 3.1)]),
    "疊在一起的字：疊到才報，上下緊鄰不報",
)
C.keep({"sha256": "a" * 64, "ok": True})
say(C.last("a" * 64)["ok"] and C.last("b" * 64) is None, "結果只認同一份檔，改過就不算")
try:
    C.run(R / "cases/03_detention/opus56_r2/output.dxf")
    ok = bool(C.engines())
except C.NoCad as e:
    ok = "--get" in str(e)
say(ok, "沒有 CAD 的電腦：說得出怎麼辦")
if outfit.works("poppler"):
    import matplotlib

    matplotlib.use("Agg")
    matplotlib.rcParams["pdf.fonttype"] = 42
    import matplotlib.pyplot as plt

    f = plt.figure(figsize=(420 / 25.4, 297 / 25.4))
    f.text(100 / 420, 200 / 297, "HELLO", fontsize=20)
    f.savefig(T / "p.pdf")
    L, (W, H) = C.words(T / "p.pdf", 1)
    say(
        abs(W - 420) < 1
        and abs(H - 297) < 1
        and L[0][0] == "HELLO"
        and abs(L[0][1][0] - 100) < 1
        and 199 < L[0][1][1] < 201.5,
        "印出來的字：位置換算成公釐",
        (L, W, H),
    )
else:
    print("略過 印出來的字（這台電腦沒有 poppler）")
if sys.platform == "darwin":  # 沙盒：工作資料夾是中文名也要寫得進去，外面一律寫不進去
    import subprocess

    w = T / "案子 甲"
    w.mkdir()
    k = C.fence(w, T / "x")
    ok = subprocess.run([*k, "/usr/bin/touch", str(w / "裡面")], capture_output=True).returncode == 0
    no = subprocess.run([*k, "/usr/bin/touch", str(T / "外面")], capture_output=True).returncode != 0
    say(ok and no and not (T / "外面").exists(), "沙盒：中文資料夾裡面寫得進去，外面寫不進去", (ok, no))
real = next((str(p) for k, p in ENG if k == "autocad"), None)
if real and outfit.works(
    "poppler"
):  # 有 AutoCAD 的電腦：DXF 和 DWG 各真的開一次，走得完、讀得到檢查結果、另存沒掉東西、印得出來
    import dwg

    os.environ["CAD_ENGINE"] = real
    for f in ("dxf", "dwg"):
        w = room(f"真的_{f}")
        shutil.copy(R / "cases/03_detention/opus56_r2/output.dxf", w / "圖.dxf")
        if f == "dwg":
            dwg.to_dwg(w / "圖.dxf", w / "圖.dwg")
        g = C.run(w / f"圖.{f}", out=w, wait=240)
        say(g["ok"] and len(g["sheets"]) == 6, f"真的 AutoCAD：{f.upper()} 走得完整條，六張都印得出來", C.say(g))
else:
    print("略過 真的用 AutoCAD 開一次（這台電腦沒有 AutoCAD）")
if mine and outfit.works("poppler"):  # 真的開：一張好的，一張故意把字疊在一起的
    os.environ["CAD_ENGINE"] = mine
    from kit import Drawing
    from concurrent.futures import ThreadPoolExecutor

    def make(name, more):
        D = Drawing("測試工程", unit="公尺", date="2026-12-28")
        s = D.sheet("D-01", "平面圖", "1:100")
        v = D.view(s, (12, 60, 300, 200), (15, 10), 100, "平面")
        D.box(4, 4, 19, 12, "C-STRC")
        v.note("溝底 EL.99.00", (28, 2))
        [D.msp.add_text(t, height=0.35, dxfattribs={"layer": "G-TEXT", "insert": p}) for t, p in more]
        D.save(T / name)
        return T / name

    F = [
        make("good.dxf", [("甲乙丙", (8, 8)), ("丁戊己", (8, 9))]),
        make("bad.dxf", [("甲乙丙", (8, 8)), ("丁戊己", (8.3, 8.1))]),
    ]
    with ThreadPoolExecutor(2) as X:
        g, b = X.map(C.run, F)
    say(g["ok"] and not g["errors"] and not g["lost"], "真的 CAD：好的圖沒事", C.say(g))
    say(
        not b["ok"] and {b["sheets"][0]["piled"][0][k] for k in "ab"} == {"甲乙丙", "丁戊己"},
        "真的 CAD：印出來疊在一起的字抓得到，說得出是哪兩個",
        C.say(b),
    )
    # 圖框畫在模型空間的，排成圖紙再印
    (T / "模型").mkdir()
    d = ezdxf.new("R2018", setup=True)
    d.units = 5
    d.styles.add("ZH", font="msjh.ttc")
    for x, n in ((0, "一層平面圖"), (6000, "排水配置圖")):
        for a, b, w, h in ((x, 0, 4200, 2970), (x + 250, 100, 3850, 2770)):
            d.modelspace().add_lwpolyline([(a, b), (a + w, b), (a + w, b + h), (a, b + h)], close=True)
        for t, h, u, v in ((n, 50, 2900, 150), ("S:1/100", 25, 3500, 150), ("A3", 25, 3800, 150)):
            d.modelspace().add_text(t, height=h, dxfattribs={"insert": (x + u, v), "style": "ZH"})
        for i in range(14):
            d.modelspace().add_text(
                f"{n[:2]}{i}", height=30, dxfattribs={"insert": (x + 400 + 230 * i, 2000), "style": "ZH"}
            )
            d.modelspace().add_circle((x + 460 + 230 * i, 1500), 60)
    d.saveas(T / "模型/圖.dxf")
    g = C.run(T / "模型/圖.dxf")
    say(
        g["ok"] and g.get("in_model") == 2 and len(g["sheets"]) == 2 and not any(x.get("blank") for x in g["sheets"]),
        "真的 CAD：圖框在模型空間的，一個圖框印成一張",
        C.say(g),
    )
    # 英吋的圖，1:96 在圖紙上是 3.78，看起來像沒人用的圖紙：以前會再排一次，當掉
    d = ezdxf.new("R2018", setup=True)
    d.units = 1
    m = d.modelspace()
    for a, w, h in ((0, 1632, 1056), (48, 1536, 960)):
        m.add_lwpolyline([(a, a), (a + w, a), (a + w, a + h), (a, a + h)], close=True)
    for t, h, u, v in (("FLOOR PLAN", 16, 1200, 60), ("OFFICE 101", 9, 400, 600), ("CORRIDOR", 9, 900, 600)):
        m.add_text(t, height=h, dxfattribs={"insert": (u, v)})
    [m.add_line((200 + 60 * i, 200), (200 + 60 * i, 500 + 9 * i)) for i in range(20)]
    d.saveas(T / "模型/英吋.dxf")
    try:
        g = C.run(T / "模型/英吋.dxf")
    except Exception as x:
        g = {"ok": False, "errors": [repr(x)]}
    say(g["ok"] and g.get("in_model") == 1 and len(g["sheets"]) == 1, "真的 CAD：英吋的圖框也印得完", g)

    # 對方拿我們的 DWG，在真的 CAD 裡改完另存再寄回來：開了存、存了開 5 次不能變樣；改了哪四處，要剛好列得出來
    import dwg, dxf_diff

    def back(c):
        w = T / f"寄回來_{c[:2]}"
        w.mkdir()
        [shutil.copy(x, w) for x in (R / "cases" / c).glob("*.dwg")]
        shutil.copy(R / "cases" / c / "output.dxf", w)
        dwg.to_dwg(w / "output.dxf", last := w / "output.dwg")
        n = 0
        for i in range(6):
            o = C.OpenCad(Path(mine), w)
            try:
                d = o("open", path=str(last))["state"]["document_id"]
                n += len(
                    [x for x in o("audit", document_id=d).get("issues") or [] if x.get("severity", "error") == "error"]
                )
                if i == 5:  # 移兩個、換圖層一個、刪一個
                    E = [e for e in o("query", document_id=d)["entities"] if e.get("space") == "*Model_Space"]
                    L = [e["handle"] for e in E if e["type"] in ("Line", "LwPolyline")]
                    m = [[e["handle"] for e in E if e["type"] in ("Text", "MText")][3], L[5]]
                    o("entities_transform", document_id=d, handles=m, vector=[0.37, 0, 0])
                    o("entities_set", document_id=d, handles=[L[9]], layer="0")
                    o("entities_delete", document_id=d, handles=[L[13]])
                last = w / f"s{i}.dwg"
                o("save_verified", document_id=d, path=str(last), target_format="dwg", target_version="2018")
            finally:
                o.close()
        a, b = (dxf_diff.compare(w / "output.dxf", w / f"s{i}.dwg") for i in (4, 5))
        return (
            n == 0
            and not (a["changed"] or a["deleted"] or a["added"] or a["settings"])
            and {str(h) for h in b["changed"]} == {*m, L[9]}
            and [str(h) for h in b["deleted"]] == [L[13]]
            and not b["added"],
            (c, n, len(a["changed"]), list(b["changed"]), list(b["deleted"]), m, L[9], L[13]),
        )

    with ThreadPoolExecutor(4) as X:
        q = [
            *X.map(
                back, ("01_house/opus56", "02_channel/opus56_r2", "03_detention/opus56_r2", "04_site_drainage/opus56")
            )
        ]
    say(
        all(x for x, _ in q),
        "真的 CAD：四套 DWG 開存 5 次不變樣；在裡面改四處再存，剛好列出那四處",
        [y for x, y in q if not x],
    )
    # 直接給 DWG：底圖要一起帶去；字典裡每個編號都要指得到東西，不然開得起來、卻不能另存成 DXF
    g = C.run(T / "寄回來_04/output.dwg")
    say(
        g["ok"]
        and len(g["xrefs"]) == 3
        and not g.get("save_error")
        and len(g["sheets"]) == 5
        and g["read_apart"]["lost"] == 0
        and "我們讀到的跟它讀到的" in C.say(g),
        "真的 CAD：直接給 DWG，三份底圖都找得到，也能另存成 DXF；每張印出來的也看，兩邊讀法不同只列出來、不算圖錯",
        C.say(g),
    )
else:
    print("略過 真的開一次（這台電腦沒有 CAD，或沒有設 CAD_ENGINE）")
print(f"{sum(r)}/{len(r)}")
