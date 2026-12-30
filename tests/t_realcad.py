"""真 CAD 那一支：找得到、認得出疊字、只認同一份檔的結果；AutoCAD 的指令檔不能用它不支援的東西。這台電腦有真的 CAD 才真的開一次。"""

import os, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
T = Path(tempfile.mkdtemp()).resolve()
import shutil, ezdxf, realcad as C, index, outfit

mine = next((str(p) for k, p in C.engines() if k == "opencad"), None)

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
    and s.rstrip().endswith("_Y"),
    "AutoCAD 的指令檔：沒有 ActiveX，每一步都有記號",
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

seen, was = {}, C.subprocess.run


def fake(cmd, **k):  # 假裝是 accoreconsole：記下在哪裡跑、指令檔寫了什麼，照指令檔說的地方放一個檔
    b = Path(cmd[cmd.index("/s") + 1]).read_bytes()
    seen.update(cwd=Path(k["cwd"]), text=b.decode("mbcs" if os.name == "nt" else "utf-8"))
    (seen["cwd"] / "again.dxf").write_text("x")
    return C.subprocess.CompletedProcess(cmd, 0, log(*C.STEPS).encode(), b"")


w = T / "技師ก的圖"  # 中文加泰文：不管這台 Windows 是哪一國的，總有一個字寫不進指令檔
w.mkdir()
C.subprocess.run = fake
x = C.autocad(T / "accoreconsole.exe", w / "drawing.dxf", w)
C.subprocess.run = was
say(
    not x["errors"]
    and x["again"] == w / "again.dxf"
    and (w / "go.scr").is_file()
    and seen["cwd"].as_posix() in seen["text"]
    and (seen["cwd"] == w or not seen["cwd"].exists()),
    "資料夾名稱有這台電腦寫不出來的字，AutoCAD 那一段也跑得動，結果還是放回原來的地方",
    (x, seen),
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
        g["ok"] and len(g["xrefs"]) == 3 and not g.get("save_error"),
        "真的 CAD：直接給 DWG，三份底圖都找得到，也能另存成 DXF",
        C.say(g),
    )
else:
    print("略過 真的開一次（這台電腦沒有 CAD，或沒有設 CAD_ENGINE）")
print(f"{sum(r)}/{len(r)}")
