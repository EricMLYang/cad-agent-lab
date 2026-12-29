"""大檔改圖只讀點名的幾個物件：結果要跟整份讀一樣；做不到的要自己退回整份讀。"""

import os, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import ezdxf, few, graft, stretch, vault
import dxf_diff as dd
from records import Dxf, parse

T = Path(tempfile.mkdtemp()).resolve()
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


d = ezdxf.new("R2018", setup=True)
d.units = 6
m = d.modelspace()
b = d.blocks.new("陰井")
b.add_circle((0, 0), 0.6)
b.add_text("井", height=0.3)
b.add_attdef("NO", (0, 1), dxfattribs={"height": 0.3})
A = m.add_text("溝底 22.72", height=0.3, dxfattribs={"insert": (0, 0)}).dxf.handle
I = m.add_blockref("陰井", (20, 0))
I.add_auto_attribs({"NO": "B2"})
I = I.dxf.handle
W = m.add_lwpolyline([(0, 5), (4, 5), (4, 8), (0, 8)], close=True)
H = m.add_hatch(color=1)
H.paths.add_polyline_path([(0, 5), (4, 5), (4, 8), (0, 8)], is_closed=True)
H.associate(H.paths[0], [W]) if hasattr(H, "associate") else None
D = m.add_linear_dim((0, 10), (0, 8), (4, 8), dimstyle="EZDXF").render().dimension.dxf.handle
G = [m.add_line((i, -5), (i, -6)) for i in range(300)]
d.groups.new("一組").extend(G[:5])
C = next(e for e in b if e.dxftype() == "CIRCLE").dxf.handle
G, W, H = [e.dxf.handle for e in G], W.dxf.handle, H.dxf.handle
p = T / "a.dxf"
d.saveas(p)
src = Dxf(p.read_bytes())


def two(code):
    """整份讀、只讀幾個，各改一次：（存出來的兩份, 各自的提醒）。"""

    def run(doc):
        n, f = [], vault.obj(doc, p)
        exec(
            code,
            {
                "obj": f,
                "swap": vault.swap(doc, p),
                "drop": vault.drop(doc, p),
                "stretch": stretch.stretch(doc, p, f, n),
                "remeasure": lambda t: n.append(stretch.remeasure(f(t))),
            },
        )
        return n

    doc = parse(src.sealed())
    n = run(doc)
    a = graft.save(src, doc)
    small, doc = few.take(src, few.plan(code, p))
    q = run(doc)
    return a, few.put(src, small, doc), n, q


for code, name in (
    (f'swap("#{A}", "22.72", "22.70")', "換字"),
    (f'swap("#{I}", "B2", "B7")', "換圖塊的屬性"),
    (f'obj("#{I}").translate(0.5, 0, 0)\nobj("#{W}").translate(1, 0, 0)', "搬兩個"),
    (f'drop("#{G[0]},#{G[9]}")', "刪掉，其中一個在群組裡"),
    (f'drop("#{W}")', "刪掉填充的邊界"),
    (f'drop("#{D}")', "刪掉標註，連它的畫面"),
    (f'obj("#{C}").dxf.radius = 0.7', "改圖塊裡面的圓"),
    (f'obj("#{D}").dxf.defpoint3 = (5, 8)\nremeasure("#{D}")', "標註重新量"),
    ("stretch((3, 4, 5, 11), 1, 0)", "拉伸：牆、填充、標註一起"),
):
    a, q, x, y = two(code)
    c = dd.compare(Dxf(a), Dxf(q))
    same = not (c["changed"] or c["deleted"] or c["added"] or c["settings"])
    left = {u.key: src.raw(u.key) for u in src.units}
    now = Dxf(q)
    n = sum(now.raw(u.key) != left[u.key] for u in now.units if u.key in left and u.key != "SECTION:HEADER")
    say(
        same and x == y and not parse(q).audit().errors,
        f"{name}：跟整份讀的結果一樣",
        (c["changed"], c["deleted"], c["added"], c["settings"], x, y),
    )
    say(n <= 12, f"{name}：其他的原文沒動", n)

for code in (
    "msp.add_line((0, 0), (1, 1))",
    f'obj("#{A}").doc.layers.new("X")',
    "import re",
    "stretch(BOX, 1, 0)",
    "print(1)",
):
    say(few.plan(code, p) is None, f"「{code[:24]}」說不準會動到誰：整份讀")

# ---- 走指令：門檻調成 0，跟平常的結果一樣；做不到的自己退回整份讀 ----
out = {}
for big in ("0", "1e12"):
    for i, code in enumerate(
        (
            f'stretch("3,4,5,11", 1, 0)\nswap("#{A}", "22.72", "22.70")',
            "msp.add_circle((0, 0), 3)",
            f'swap("#{A}", "沒有這個", "x")',
            'drop("#FFFF")',
        )
    ):
        w = T / f"{big}_{i}"
        w.mkdir()
        (w / "a.dxf").write_bytes(src.data)
        q = subprocess.run(
            [sys.executable, str(R / "cad.py"), "edit", str(w / "a.dxf"), "-", "-m", "試", "--fast"],
            input=code,
            capture_output=True,
            text=True,
            env=os.environ | {"CAD_BIG_EDIT": big},
        )
        out[big, i] = q.returncode, q.stdout, q.stderr, Dxf((w / "a.dxf").read_bytes())
for i, name in enumerate(("拉伸加換字", "加新東西", "換不到的字", "沒有的編號")):
    a, q = out["0", i], out["1e12", i]
    c = dd.compare(a[3], q[3])
    say(
        a[:3] == q[:3] and not (c["changed"] or c["deleted"] or c["added"]),
        f"走指令，{name}：說的話和結果都一樣",
        (a[:3], q[:3]),
    )

print(f"\n{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
