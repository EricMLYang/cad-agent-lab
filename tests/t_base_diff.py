"""底圖改版比對的測試：拿第 4 題的建築底圖改幾個地方。該報的要報，重新匯出、拆線、改圖層名稱不能當成改版。"""

import importlib.util, math, sys, tempfile
from pathlib import Path
import numpy as np
import tidy  # noqa: F401  暫存的東西跑完自己收
from PIL import Image

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import base_diff as bd

s = importlib.util.spec_from_file_location("mk4", R / "cases/04_site_drainage/make_input.py")
mk = importlib.util.module_from_spec(s)
s.loader.exec_module(mk)
T = Path(tempfile.mkdtemp())
r = []
OURS = R / "cases/04_site_drainage/opus56/output.dxf"


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def spot(q, layer):
    return next((x for x in q["spots"] if layer in x["layers"]), None)


def save(d, n):
    d.saveas(T / n)
    return T / n


old = save(mk.arch(), "base_arch.dxf")
mine = bd.ours(OURS, {"base_arch"})

# 沒有改的：重新匯出成 DWG、線拆成一段一段、圖層改名
q = bd.compare(old, R / "cases/04_site_drainage/input/base_arch.dwg")
say(
    not q["spots"] and not q["text"] and "沒有改" in bd.report(q, old, old, {}),
    "同一張圖重新匯出成 DWG，不吭聲",
    (len(q["spots"]), q["text"][:3]),
)
d = mk.arch()
m = d.modelspace()
[e.explode() for e in list(m.query("LWPOLYLINE")) if e.dxf.layer in ("A-WALL", "地界線", "B1-WALL")]
d.layers.get("景觀").rename("L-景觀")
q = bd.compare(old, save(d, "same.dxf"))
say(not q["spots"] and not q["text"], "線拆開重畫、圖層改名，不當成改了", [(x["layers"], x["how"]) for x in q["spots"]])
say(
    [x[:2] for x in q["renamed"]] == [("景觀", "L-景觀")] and q["layers"] == (["L-景觀"], ["景觀"]),
    "圖層改名有說",
    (q["renamed"], q["layers"]),
)


# 真的改版：地下室外牆往上 1 m、變壓器往右 3 m、少一支落水管、高程改字
def revise(m):
    for e in [e for e in m.query("LWPOLYLINE") if e.dxf.layer == "B1-WALL"]:
        p = e.get_points("xy")
        t = max(y for _, y in p)
        e.set_points([(x, y + 100 if y > t - 1 else y) for x, y in p], format="xy")
    [e.translate(300, 0, 0) for e in m.query("LWPOLYLINE TEXT") if e.dxf.layer == "E-EQUIP"]
    m.delete_entity(next(e for e in m.query("CIRCLE") if e.dxf.layer == "P-RD"))
    next(e for e in m.query("TEXT") if "= EL." in e.dxf.text).dxf.text = "GL ±0 = EL. 24.20"


d = mk.arch()
revise(d.modelspace())
new = save(d, "base_arch_v2.dxf")
q = bd.compare(old, new, mine)
W, E, P = (spot(q, l) for l in ("B1-WALL", "E-EQUIP", "P-RD"))
say(len(q["spots"]) == 3 and W and E and P, "改了三處，剛好列三處", [(x["layers"], x["how"]) for x in q["spots"]])
say(
    W and "往上 1.00 m" in W["how"] and "地下室、開挖範圍" in W["kinds"] and W["mind"],
    "地下室外牆往上 1 m，說得出方向和距離",
    W and W["how"],
)
say(
    E and E["how"] == "整個往右 3.00 m" and P and P["how"].startswith("不見了"),
    "整個搬走的連成一筆，刪掉的寫不見了",
    (E and E["how"], P and P["how"]),
)
say(
    isinstance(W["near"], str)
    and "地下一層" in W["near"]
    and isinstance(E["near"], tuple)
    and abs(E["near"][0] - 1.81) < 0.01
    and P["near"][0] < 0.001,
    "離我們的溝多遠：同一塊圖量距離，另一塊圖不亂量",
    (W["near"], E["near"], P["near"]),
)
say(
    any(a.endswith("24.05") and b.endswith("24.20") for a, b, *_ in q["text"]) and len(q["text"]) == 2,
    "高程的字改了，列出前後",
    q["text"],
)
t = bd.report(q, old, new, {})
say(t.index("## 會影響排水的") < t.index("往上 1.00 m") and "24.20" in t, "說明寫得出來")
bd.picture(q, T / "p.png")
n = np.array(Image.open(T / "p.png").convert("RGB")).reshape(-1, 3)
say(
    all((np.abs(n.astype(int) - c).max(1) < 12).sum() > 100 for c in ((220, 0, 0), (0, 70, 230), (0, 150, 70))),
    "比較圖上紅、藍、綠都有",
)

# 我們的圖也在講改掉的那個數字、搬走的那樣東西
q["cited"] = c = bd.cited(OURS, q["text"])
t = bd.report(q, old, new, {})
i, j = (next(i for i, x in enumerate(q["text"]) if w in x[0]) for w in ("24.05", "變壓器"))
say(
    any("24.05" in x for x in c[i]) and any("台電變壓器" in x for x in c[j]),
    "底圖改了地面高、搬了變壓器：說我們的圖哪幾處在講它",
    c,
)
say("我們的圖也在講的 2 個" in t and "有數字的 1 個" in t, "寫進說明；只是搬位置的字，不算數字改了", t[:600])
d = mk.arch()
d.modelspace().add_text("跟我們沒關係 77.77", dxfattribs={"insert": (100, 100)})
k = bd.compare(old, save(d, "other.dxf"))["text"]
say(len(k) == 1 and bd.cited(OURS, k) == {}, "跟我們沒關係的，不亂說", k)
C = bd.paint.__globals__["cut"](
    np.array([[-10, 5, 20, 5], [1, 1, 2, 2], [30, 30, 40, 40], [5, -5, 5, 50]], float), 0, 0, 10, 10
)
say(
    C.round(6).tolist() == [[0, 5, 10, 5], [1, 1, 2, 2], [5, 0, 5, 10]],
    "比較圖：兩頭都在框外的長線也畫得出來",
    C.tolist(),
)

# 整張圖被搬動：先說搬了多少，再比搬回來的
d = mk.arch()
m = d.modelspace()
revise(m)
[e.translate(500, -300, 0) for e in m]
q3 = bd.compare(old, save(d, "moved.dxf"))
say(
    np.allclose(q3["shift"], (500, -300), atol=0.5) and "往右 5.00 m、往下 3.00 m" in bd.report(q3, old, new, {}),
    "整張圖搬動，說得出搬多少",
    q3["shift"],
)
say(
    sorted(x["how"] for x in q3["spots"]) == sorted(x["how"] for x in q["spots"]),
    "搬回來以後，列的跟沒搬動的一樣",
    [(x["layers"], x["how"]) for x in q3["spots"]],
)

# 拿錯圖、轉過角度的，不要硬比
q = bd.compare(old, R / "cases/04_site_drainage/input/base_survey.dwg")
say("單位" in q.get("odd", ""), "單位不同的，先說", q.get("odd"))
d = mk.arch()
[e.rotate_z(math.radians(12)) for e in d.modelspace()]
q = bd.compare(old, save(d, "turn.dxf"))
say(
    "對不起來" in q.get("odd", ""),
    "轉過 12 度的，說對不起來",
    q.get("odd", [(x["layers"], x["how"]) for x in q.get("spots", [])][:3]),
)
print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
