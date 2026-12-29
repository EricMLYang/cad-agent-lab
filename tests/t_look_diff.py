"""畫面比對：一樣的圖不吭聲；改了什麼說得出來；比對程式漏報的、改在圖塊裡的、換圖層設定的，畫面上都要抓得到。"""

import sys, tempfile, ezdxf
import tidy  # noqa: F401  暫存的東西跑完自己收
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import dxf_diff as dd, look_diff as L
from kit import Drawing
from records import Dxf

T = Path(tempfile.mkdtemp())
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


D = Drawing("測試工程", unit="公尺", date="2026-12-28")
s = D.sheet("D-01", "平面圖", "1:100")
v = D.view(s, (12, 60, 300, 200), (15, 10), 100, "平面")
D.box(4, 4, 19, 12, "C-STRC")
D.ln((22, 2), (28, 2), "C-DRAN")
v.note("溝底 EL.99.00", (28, 2))
b = D.doc.blocks.new("井")
b.add_circle((0, 0), 0.4, dxfattribs={"layer": "C-DRAN"})
[D.msp.add_blockref("井", p, dxfattribs={"layer": "C-DRAN"}) for p in ((22, 6), (26, 6))]
s2 = D.sheet("D-02", "剖面圖", "1:100")
D.view(s2, (12, 60, 300, 200), (115, 10), 100, "剖面")
D.box(110, 6, 120, 12, "C-STRC")
D.save(T / "a.dxf")


def new(name, go):
    d = ezdxf.readfile(T / "a.dxf")
    go(d)
    f = T / f"{name}.dxf"
    d.saveas(f)
    return f


one = lambda d: d.modelspace().query("LINE")[0]
F = {
    "一樣": new("same", lambda d: None),
    "移線": new("move", lambda d: one(d).translate(0, 0.5, 0)),
    "圖塊": new("block", lambda d: d.blocks.get("井").add_line((-0.4, 0), (0.4, 0), dxfattribs={"layer": "C-DRAN"})),
    "圖層": new("layer", lambda d: d.layers.get("C-STRC").freeze()),
    "換色": new("color", lambda d: one(d).dxf.set("color", 1 if one(d).dxf.color != 1 else 5)),
    "紙張": new("paper", lambda d: setattr(d.paperspace(d.layout_names_in_taborder()[1]).dxf, "paper_width", 500)),
}
with ThreadPoolExecutor(6) as X:
    J = {k: X.submit(L.compare, T / "a.dxf", f) for k, f in F.items()}
    c = dd.compare(Dxf.open(T / "a.dxf"), Dxf.open(F["移線"]))
    J["漏報"] = X.submit(L.compare, T / "a.dxf", F["移線"], {**c, "changed": {}, "added": [], "deleted": []})
    G = {k: j.result() for k, j in J.items()}
odd = lambda k: sum(len(q["odd"]) for q in G[k])
spots = lambda k: [q["spots"] for q in G[k]]
say(spots("一樣") == [0, 0] and not odd("一樣"), "一樣的圖：兩張都沒有變", G["一樣"])
say(
    spots("移線")[0] >= 1 and spots("移線")[1] == 0 and not odd("移線"), "移一條線：只有第一張變，說得出是誰", G["移線"]
)
say(spots("換色")[0] >= 1 and not odd("換色"), "只換一條線的顏色：畫面抓得到，說得出是誰", G["換色"])
say(odd("漏報") >= 1, "比對程式漏報的時候，畫面抓得到", G["漏報"])
say(spots("圖塊")[0] >= 2 and not odd("圖塊"), "改在圖塊裡：插了兩個地方都算得到", G["圖塊"])
say(odd("圖層") >= 1 and spots("圖層")[1] >= 1, "凍結圖層：沒有物件改過，但畫面變了，要報", G["圖層"])
say(any(q.get("note") for q in G["紙張"]), "紙張大小變了要說", G["紙張"])
print(f"{sum(r)}/{len(r)}")
