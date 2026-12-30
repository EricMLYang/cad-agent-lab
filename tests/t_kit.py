"""零件庫的測試：故意排得很擠的一張圖，字不能互相壓、不能被線穿過、不能超出視埠；尺寸、標高、縱斷面的位置要對。"""

import sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path
import ezdxf, numpy as np

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import handoff_check as hc, number_check as nc
from kit import Drawing, profile, wid, wrap

T = Path(tempfile.mkdtemp())
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more)


D = Drawing("測試工程", unit="公尺", date="2026-12-28")
long = "標準斷面、鄰地銜接剖面、滯洪池體積曲線、陰井詳圖"
s = D.sheet("T-01", "很擠的一張", "1:100")
v = D.view(s, (12, 120, 200, 160), (10, 8), 100, "A")
e = D.box(4, 4, 16, 11, "C-STRC")
D.hatch(D.box(7, 6, 13, 9, "C-DRAN"), 100)
for i in range(6):
    D.ln((0, 2.2 * i + 1), (20, 2.2 * i + 1.4), "C-EXST")
    D.ln((3.3 * i + 1, 0), (3.3 * i + 1.3, 16), "C-EXST")
P = [(4, 4), (16, 4), (16, 11), (4, 11), (7, 6), (13, 6), (13, 9), (7, 9), (10, 7.5), (10, 11)]
N = [f"第 {i} 點的說明\n高程 {20 + i * 0.1:.2f}" for i in range(len(P))]
for t, p in zip(N, P):
    v.note(t, p)
v.note("固定位置", (4, 7.5), at=(2.2, 9.4))
v.chain([4, 4.3, 7, 13, 15.7, 16], 4, 2.6)
v.chain([4, 11], 16, 18.4, True)
v.warn(1, (1.2, 14.6))
v.cut("A", (10, 0.9), (10, 15), 0)
s2 = D.sheet("T-02", long, "如圖示")
rows = lambda b: [("樁號", 5, [(q, f"0+{q:06.2f}", 0) for q, _ in b]), ("溝底", 5, [(q, f"{z:.2f}", 0) for q, z in b])]
bed = {}
for n, (x0, y0, paper, b) in enumerate(
    (
        (200, 100, 200, [(0, 23.8), (20, 23.6), (45, 23.1), (60, 23.0)]),
        (200, 60, 105, [(0, 23.5), (15, 23.2), (40, 23.0), (55, 22.9)]),
    )
):
    w = D.view(s2, (12, paper, 264, 84), (x0 + 27, y0 + 3), 300)
    X, Y, yb = profile(
        w,
        x0,
        y0,
        22,
        24,
        6,
        [(q, f"N{i}") for i, (q, _) in enumerate(b)],
        rows(b),
        b[-1][0],
        0.5,
        [(0, 24), (60, 23.6)],
        b,
        [(q, z + 0.5) for q, z in b],
        None,
    )
    bed[n] = [(X(q), Y(z)) for q, z in b]
    for (q0, z0), (q1, z1) in zip(b, b[1:]):
        w.label(
            f"i={(z0 - z1) / (q1 - q0):.2%}　L={q1 - q0:.2f} m",
            (X((q0 + q1) / 2), Y((z0 + z1) / 2) - 6 * w.k - 1.2),
            2.2,
        )
y = D.table(
    s2, 280, 270, (30, 30, 30), [("名稱", "數量", "單位"), ("溝", "12.50", "m"), ("陰井", "4", "處")], left=(0,)
)
y = D.legend(s2, 280, y - 6, [("C-DRAN", "溝"), ("FLOW", "流向"), ("WARN", "待決定")])
D.para(
    s2,
    "說明",
    ["1. 這是一段很長的說明，要自己斷行，英文字 TWD97 和數字 2690012.140 不能拆成兩半，標點不能放在行首。"] * 3,
    280,
    y - 4,
    60,
)
D.save(T / "k.dxf")

c = hc.check(T / "k.dxf")
say(
    not (
        c["audit_errors"]
        or c["text_overlaps"]
        or c["text_struck"]
        or c["text_cut"]
        or c["text_hidden"]
        or c["text_below_2mm"]
    ),
    "很擠的圖：字不互壓、不被線穿、不超出視埠",
    {k: v for k, v in c.items() if k.startswith(("text", "audit")) and v},
)
d = ezdxf.readfile(T / "k.dxf")
m = d.modelspace()
L = [q for q in m.query("MULTILEADER")]
tip = lambda q: q.context.leaders[0].lines[0].vertices[0]
txt = lambda q: q.context.mtext.default_content.replace("\\P", "\n")
say(
    len(L) == 11 and all(any(txt(q) == t and tip(q).distance((*p, 0)) < 1e-6 for q in L) for t, p in zip(N, P)),
    "引線一條不少，箭頭都指在交代的點",
)
f = next(q for q in L if txt(q) == "固定位置")
say(
    abs(f.context.leaders[0].last_leader_point.y - 9.4) < 0.05 and f.context.leaders[0].last_leader_point.x < 4,
    "給了 at= 就放在那裡",
    f.context.leaders[0].last_leader_point,
)
say(
    sorted(round(q.get_measurement(), 2) for q in m.query("DIMENSION")) == [0.3, 0.3, 2.7, 2.7, 6, 7],
    "尺寸量到的是真實長度",
)
h = {q.dxf.text: q.dxf.height for q in m.query("TEXT")}
say(
    all(abs(q.context.mtext.extents_height if 0 else q.context.char_height - 0.25) < 1e-9 for q in L),
    "1:100 的字在紙上是 2.5 mm",
)
vs = {n: [q for q in d.paperspace(n).query("VIEWPORT") if q.dxf.id != 1] for n in d.layout_names_in_taborder()[1:]}
say(
    "G-TEXT-A" not in vs["T-01 很擠的一張"][0].frozen_layers
    and all("G-TEXT-A" in q.frozen_layers for q in vs[f"T-02 {long}"]),
    "視埠自己的字，別的視埠看不到",
)
a = next(a for q in d.paperspace(f"T-02 {long}").query("INSERT") for a in q.attribs if a.dxf.tag == "圖名")
say(2.5 <= a.dxf.height < 4 and wid(long) * a.dxf.height <= 86, "圖名太長會縮小，不壓到圖號", f"{a.dxf.height:.2f} mm")
pts = [[tuple(np.round(p, 6)) for p in q.get_points("xy")] for q in m.query("LWPOLYLINE")]
say(
    all([tuple(np.round(p, 6)) for p in b] in pts for b in bed.values())
    and abs((bed[0][0][1] - bed[0][3][1]) - 0.8 * 6) < 1e-9,
    "縱斷面的溝底線在算出來的位置，垂直放大 6 倍",
)
bad, count = nc.check(str(T / "k.dxf"))
say(not bad and count["各段坡度"] == 6, "兩條縱斷面的坡度都對得起來", bad)
q = wrap("說明文字很長，需要斷行，TWD97 坐標 2690012.140，155050.089。後面還有字", 40)
say(
    all(x[0] not in "，。；、）：」" for x in q)
    and any("2690012.140" in x for x in q)
    and any("TWD97" in x for x in q),
    "斷行不拆數字，標點不放行首",
    q,
)
D = Drawing("測試")
g = D.sheet("T-03", "體積曲線", "如圖示")
A = lambda z: (8 + 3 * z) * (15 + 3 * z)
true = sum(A((i + 0.5) * 2.3 / 20000) for i in range(20000)) * 2.3 / 20000  # 邊坡 1:1.5 的池，拿積分當答案
f1, _ = D.storage(g, 40, 280, [(21.35, 70.04), (22.85, 70.04)], 22.60, need=82)
f2, _ = D.storage(g, 185, 280, [(z / 2, A(z / 2)) for z in range(7)], 2.3, need=600)
D.save(T / "s.dxf")
say(
    abs(f1(22.60) - 70.04 * 1.25) < 1e-9 and abs(f2(2.3) / true - 1) < 1e-3,
    "體積曲線：直牆池剛好，邊坡池跟積分差不到 0.1%",
    (round(f2(2.3), 2), round(true, 2)),
)
c = hc.check(T / "s.dxf")
m = [q.plain_text() for q in ezdxf.readfile(T / "s.dxf").paperspace("T-03 體積曲線").query("MTEXT")]
say(
    not (c["text_overlaps"] or c["text_struck"])
    and any("需要 82 m³" == q for q in m)
    and any("需要 600 m³，不夠" == q for q in m),
    "體積曲線：字不壓線；體積不夠會寫「不夠」",
    [q for q in m if "需要" in q],
)
# 引線自己找空位：不可以蓋掉地界線；後放的字也不可以壓在先放好的引線上（引線會從字後面穿過去）
D = Drawing("測試工程", unit="公尺", date="2026-12-30")
v = D.view(D.sheet("T-05", "路邊的井", "1:100"), (12, 60, 300, 200), (15, 10), 100, "平面")
D.pl([(1, 12.2), (29, 12.6)], "C-BNDY")
D.pl([(1, 8), (29, 8)], "C-EXST")
v.note("很長的一條說明，會先放，它的引線不能被後面的蓋住\n第二行也很長很長", (14, 9))
for i, x in enumerate((9.5, 11.5, 13, 15, 16.5, 18.5)):
    v.note(f"陰井 A{i}\n設計地面 24.{i}0\n溝底 23.{i}0", (x, 11.4))
D.save(T / "路邊.dxf")
c = hc.check(T / "路邊.dxf")
say(
    not (c["lines_behind"] or c["lines_masked"] or c["text_overlaps"] or c["text_struck"]),
    "引線擠在地界線旁邊：不蓋地界線，也不從別人的字後面穿過去",
    (c["lines_behind_examples"], c["lines_masked_examples"], c["text_overlap_examples"][:2]),
)
print(f"{sum(r)}/{len(r)}")
