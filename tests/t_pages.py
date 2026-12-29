"""圖框都畫在模型空間的圖（很多事務所這樣畫）：每個圖框要自己算一張，檢查、轉圖、審圖頁、證明、圈改的地方、交件都要認得。
原檔一個位元組都不能動。"""

import hashlib, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ezdxf, numpy as np
from PIL import Image
import deliver, handoff_check as hc, pages, preview, read, rev_cloud, review_page as rp, vault as V, verify

T = Path(tempfile.mkdtemp()).resolve()
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def frame(m, x, y, paper, n, k, title, tell=True):
    """一張圖：紙邊、圖框線、圖名、比例。k 是一公釐等於幾個圖的單位，n 是比例。回傳換算的函式：紙上的公釐 → 圖上的位置。"""
    W, H = pages.PAPER[paper]
    at = lambda a, b: (x + a * n * k, y + b * n * k)
    box = lambda a, b, c, d: m.add_lwpolyline([at(a, b), at(c, b), at(c, d), at(a, d)], close=True)
    box(0, 0, W, H)
    box(25, 10, W - 10, H - 10)
    t = lambda s, a, b, h: m.add_text(s, height=h * n * k, dxfattribs={"insert": at(a, b), "style": "ZH"})
    t(title, W - 120, 15, 5)
    if tell:
        t(f"S:1/{n}", W - 60, 15, 3)
    return at, t


def draw(p, unit=5, tell=True):
    """兩張並排：A3 1:100 和 A1 1:200。第一張有被線穿過的字和太小的字，第二張有疊在一起的字。"""
    d = ezdxf.new("R2018", setup=True)
    d.units = unit
    k = {4: 1, 5: 0.1, 6: 0.001}[unit]
    d.styles.add("ZH", font="msjh.ttc")
    m = d.modelspace()
    at, t = frame(m, 500, 300, "A3", 100, k, "一層平面圖", tell)
    for i in range(12):
        t(f"房間{i}", 40 + 25 * i, 200, 3)
        m.add_lwpolyline([at(40 + 25 * i, 100), at(60 + 25 * i, 100), at(60 + 25 * i, 150)], close=True)
    t("被線穿過", 60, 60, 3)
    m.add_line(at(50, 61.5), at(120, 61.5))
    t("太小的字", 200, 60, 1.2)
    at, t = frame(m, 500 + 60000 * k, 300, "A1", 200, k, "基地排水配置圖", tell)
    for i in range(12):
        t(f"陰井{i}", 60 + 50 * i, 400, 3)
        m.add_circle(at(70 + 50 * i, 300), 8 * 200 * k)
    a = t("溝底 EL.21.35", 300, 200, 3)
    t("疊到它的字", 302, 200.5, 3)
    lay = d.paperspace()  # AutoCAD 自己放的那張，沒有人用
    lay.add_viewport((200, 150), (380, 260), (61234, 4321), 98765.4)
    d.saveas(p)
    return a.dxf.handle


W = T / "案子"
W.mkdir()
f = W / "圖.dxf"
h = draw(f)
sha = lambda: hashlib.sha256(f.read_bytes()).hexdigest()
was = sha()

P = pages.find(f)
say(
    [(p["paper"], p["scale"], p["sure"]) for p in P] == [("A3", 100, True), ("A1", 200, True)],
    "兩個圖框，紙張和比例都認得",
    P,
)
say(
    pages.names(f) == ["第 1 塊 一層平面圖", "第 2 塊 基地排水配置圖"],
    "圖名用圖框裡的字，沒人用的 Layout1 不算",
    pages.names(f),
)

c = verify.run(f)
L = [x["say"] for k in ("fix", "look", "ok") for x in c[k]]
got = lambda w: next((s for s in L if w in s), "")
say("第 1 塊" in got("被線穿過") and "被線穿過」" in got("被線穿過的字 1"), "被線穿過的字：抓到，說得出在哪一塊", L)
say("第 2 塊" in got("互相壓到的字 1"), "疊在一起的字：抓到，說得出在哪一塊", L)
say("第 1 塊「太小的字」1.2 mm" in got("小於 2 mm 的字 1"), "太小的字：照圖框的比例算", L)
say("2 張一張一張查過" in got("圖框畫在模型空間"), "有說是照圖框一張一張查的", L)

out = preview.render(f, T / "圖片", 60)
A = [np.asarray(Image.open(p).convert("L")) for p in out]
say(len(A) == 2 and all((a < 128).mean() > 0.002 for a in A), "轉圖：一個圖框一張，沒有空白的", [a.shape for a in A])
say(abs(A[0].shape[1] / 60 * 25.4 - 420) < 3 and abs(A[1].shape[1] / 60 * 25.4 - 841) < 3, "轉出來的紙是 A3 和 A1")

g = rp.slim(f)
say(len(g.sheets) == 2, "審圖頁：兩張", len(g.sheets))

(T / "套.pdf").unlink(missing_ok=True)
say(deliver.paper(f, T / "套.pdf") == 2, "交件的 PDF：兩頁")
say(sha() == was, "檢查、轉圖、審圖頁、印 PDF：原檔一個位元組都沒動")

# ---- 改一個字，證明別的沒動，再圈起來 ----
C = V.Vault(W, make=True)
C.save("第一版", check=False)
with V.edit(f, "溝底改 21.25", only=[f"#{h}"], check=False) as d:
    d.entitydb[h].dxf.text = "溝底 EL.21.25"
q = C.prove(1, 2)["files"]["圖.dxf"]
say(
    q["ok"] and [(x["sheet"][:5], bool(x["spots"])) for x in q["picture"]] == [("第 1 塊", False), ("第 2 塊", True)],
    "證明：只有第 2 塊的畫面變了",
    q,
)

import look_diff

look_diff.BIG, keep = 0, look_diff.BIG  # 假裝是大檔
q = C.prove(1, 2)["files"]["圖.dxf"]
say(q["ok"] and [bool(x.get("skipped")) for x in q["picture"]] == [True, False], "大檔只畫有改到的那張，沒畫的有說", q)
say(
    "另外 1 張沒有改到東西"
    in V.say(
        "prove",
        {"from": "v1", "to": "v2", "files": {"圖.dxf": q}, **{k: [] for k in ("gone", "new", "twin", "unsaved")}},
    ),
    "沒畫的那幾張，印出來也有說",
)
q = C.prove(1, 2, "all")["files"]["圖.dxf"]
say(not any(x.get("skipped") for x in q["picture"]), "--all 每一張都畫")
look_diff.BIG = keep

a = C.export(1, "圖.dxf", T / "前")
before = [l.name for l in ezdxf.readfile(f).layouts]
d, out, note = rev_cloud.mark(a, f, "B")
R = [e for e in d.modelspace() if e.dxf.layer == rev_cloud.LAY]
k = next(e for e in R if e.dxftype() == "LWPOLYLINE")
x, y = np.mean([(p[0], p[1]) for p in k.get_points()], axis=0)
t = d.entitydb[h].dxf.insert
say(
    [n[:5] for n in out] == ["第 2 塊"] and len(R) == 2 and 0 < x - t.x < 1500 and abs(y - t.y) < 400,
    "圈改的地方：雲形和三角畫在模型空間，圈在那個字上",
    (out, x, y, t),
)
say([l.name for l in d.layouts] == before, "圈完存的檔，沒有多出圖紙", [l.name for l in d.layouts])
d.saveas(T / "圈好.dxf")
d, out, note = rev_cloud.mark(a, T / "圈好.dxf", "B")
say(sum(e.dxf.layer == rev_cloud.LAY for e in d.modelspace()) == 2, "同一個版次再圈一次，舊的雲形會換掉，不會疊兩層")

# ---- 別種情形 ----
draw(T / "公釐.dxf", 4)
draw(T / "公尺.dxf", 6)
say(
    all([p["scale"] for p in pages.find(T / n)] == [100, 200] for n in ("公釐.dxf", "公尺.dxf")),
    "圖用公釐或公尺畫，比例一樣認得",
)
draw(T / "沒寫比例.dxf", tell=False)
P = pages.find(T / "沒寫比例.dxf")
say([p["scale"] for p in P] == [100, 200], "圖上沒寫比例，照圖框和字高也認得", P)

from kit import Drawing

D = Drawing("測試", unit="公尺", date="2026-12-29")
s = D.sheet("D-01", "平面圖", "1:100")
D.view(s, (12, 60, 300, 200), (15, 10), 100, "平面")
D.box(4, 4, 19, 12, "C-STRC")
D.save(T / "排好的.dxf")
d = ezdxf.readfile(T / "排好的.dxf")
n = [l.name for l in d.layouts]
say(
    pages.lay_out(d, T / "排好的.dxf") == {} and [l.name for l in d.layouts] == n,
    "排好圖紙的圖，完全不插手",
    [l.name for l in d.layouts],
)

d = ezdxf.new("R2018", setup=True)
d.units = 1
m = d.modelspace()
m.add_lwpolyline([(0, 0), (240, 0), (240, 120), (0, 120)], close=True)
lay = d.paperspace()
lay.page_setup(size=(17, 11), margins=(0, 0, 0, 0), units="inch")
lay.add_viewport((8.5, 6), (12, 8), (120, 60), 384)  # 1/4" = 1'-0"，也就是 1:48
lay.add_text("SMALL", height=0.05, dxfattribs={"insert": (1, 1)})
lay.add_text("NORMAL", height=0.1, dxfattribs={"insert": (1, 2)})
d.saveas(T / "英制.dxf")
q = hc.check(T / "英制.dxf")
say(
    [(x[1], x[2]) for x in q["text_below_2mm_examples"]] == [("SMALL", 1.27)],
    "圖紙用英吋的：字高換成公釐再判斷",
    q["text_below_2mm_examples"],
)
R = read.Reader(T / "英制.dxf")
say([round(x) for x in R.scales(R.sheets[0])] == [48], "圖紙用英吋的：比例讀成 1:48", R.scales(R.sheets[0]))

d = ezdxf.new("R2018")
lay = d.paperspace()
lay.page_setup(size=(420, 297), margins=(10, 15, 20, 25), units="mm")  # 上、右、下、左
a = pages.paper(lay.dxf)
lay.dxf.plot_rotation = 1
b = pages.paper(lay.dxf)
say(
    a == (-25, -20, 420, 297) and b[2:] == (297, 420) and b[:2] == (-20, -15),
    "紙角在哪：扣掉印表機印不到的邊，轉 90 度出圖的邊界也跟著轉",
    (a, b),
)

print(f"{sum(r)}/{len(r)}")
sys.exit(not all(r))
