"""比對工具的測試：同一檔比自己要全部沒動；圖塊裡、尺寸畫面、圖層設定、單位各改一處都要報；第一輪六次改圖的結果要跟以前一樣。"""

import sys, json, tempfile, ezdxf
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from dxf_diff import diff

R = str(Path(__file__).resolve().parents[1]) + "/"
T = tempfile.mkdtemp() + "/t.dxf"
ok = 0
n = 0


def want(name, cond, show=""):
    global ok, n
    n += 1
    ok += bool(cond)
    print("OK " if cond else "錯 ", name, show)


D = R + "cases/03_detention/opus56/output.dxf"
C = R + "cases/02_channel/opus56/output.dxf"
for f in (D, C, R + "cases/01_house/gpt63/output.dxf"):
    r = diff(f, f)
    want(
        "跟自己比，全部沒動 " + f[-30:],
        not (r["changed"] or r["deleted"] or r["added"] or r["settings_changed"]),
        (r["before"], r["in_blocks"]["before"]),
    )


def edit(src, fn):
    d = ezdxf.readfile(src)
    fn(d)
    d.saveas(T)
    return diff(src, T)


def circ(d):
    next(
        e
        for b in d.blocks
        if not b.is_any_layout and not b.name.startswith("*")
        for e in b
        if e.dxftype() in ("CIRCLE", "LWPOLYLINE", "LINE")
    ).translate(0.05, 0, 0)


r = edit(D, circ)
want(
    "圖塊裡移一個物件",
    r["changed"] == 1 and r["in_blocks"]["changed"] == 1 and not r["added"] and not r["deleted"],
    r["changed_list"],
)


def dimtext(d):
    e = d.modelspace().query("DIMENSION")[3]
    t = next(x for x in d.blocks[e.dxf.geometry] if x.dxftype() in ("MTEXT", "TEXT"))
    t.text = "9.99" if t.dxftype() == "MTEXT" else t.dxf.__setattr__("text", "9.99")


r = edit(D, dimtext)
want("偷改尺寸畫面上的數字", r["changed"] == 1 and "DIMENSION" in r["changed_list"][0], r["changed_list"])
r = edit(D, lambda d: d.layers.get("C-DRAN").off())
want("關掉一個圖層", len(r["settings_changed"]) == 1 and not r["changed"], r["settings_changed"])
r = edit(D, lambda d: d.header.__setitem__("$INSUNITS", 4))
want("改單位", len(r["settings_changed"]) == 1, r["settings_changed"])
r = edit(
    D,
    lambda d: (
        d.styles.get("JHENGHEI").dxf.__setattr__("font", "arial.ttf")
        if "JHENGHEI" in d.styles
        else list(d.styles)[0].dxf.__setattr__("font", "arial.ttf")
    ),
)
want("改字型", len(r["settings_changed"]) == 1, r["settings_changed"])


def four(d):
    m = d.modelspace()
    m.query("LINE")[0].translate(1, 0, 0)
    m.delete_entity(m.query("CIRCLE")[0])
    m.add_line((0, 0), (1, 1))
    m.query("MTEXT")[0].text = "改"


r = edit(D, four)
want(
    "移一個、刪一個、加一個、改一個字",
    (r["changed"], r["deleted"], r["added"]) == (2, 1, 1),
    (r["changed"], r["deleted"], r["added"]),
)
for x, need in (("01_window", None), ("02_drop", None), ("03_pond", None)):
    for m in ("opus56", "gpt63"):
        old = json.loads(Path(R, f"edits/{x}/{m}/diff.json").read_text(encoding="utf-8"))
        hum = json.loads(Path(R, f"edits/{x}/human.json").read_text(encoding="utf-8"))
        hum = hum if isinstance(hum, list) else list(hum.get("handles", hum))
        r = diff(R + f"edits/{x}/before.dxf", R + f"edits/{x}/{m}/edited.dxf", hum)
        want(
            f"第一輪 {x}/{m}",
            (old["changed"], old["deleted"], old["added"])
            == (
                r["changed"] - r["in_blocks"]["changed"],
                r["deleted"] - r["in_blocks"]["deleted"],
                r["added"] - r["in_blocks"]["added"],
            )
            and not r["protected_broken"],
            (
                (old["changed"], old["deleted"], old["added"]),
                (r["changed"], r["deleted"], r["added"]),
                r["in_blocks"],
                r["settings_changed"][:2],
            ),
        )

# ---- 整份貼到新檔：編號全部重編，要看樣子才對得起來 ----
import dxf_diff as dd, vault as V
from ezdxf import xref

S = Path(T).parent
was = ezdxf.readfile(D)
for l in list(was.layouts):
    if l.name != "Model":
        l.delete_all_entities()
was.saveas(S / "was.dxf")
now = ezdxf.new(was.dxfversion, setup=True)
now.units = was.units
[now.modelspace().add_line((i, 0), (i, 1)) for i in range(37)]  # 先用掉一些編號
now.modelspace().delete_all_entities()
xref.load_modelspace(ezdxf.readfile(D), now, conflict_policy=xref.ConflictPolicy.KEEP)
now.saveas(S / "now.dxf")
c = dd.compare(str(S / "was.dxf"), str(S / "now.dxf"))
here = lambda c: [k for k in (*c["changed"], *c["deleted"], *c["added"]) if c["where"][k] == "Model"]
want("貼到新檔，圖面上的一個都沒算成改過", c["mixed"] and not here(c), (c["mixed"], here(c)[:5]))
m = now.modelspace()
L = m.query("LINE")
L[0].translate(0.004, 0, 0)
m.delete_entity(L[1])
m.query("MTEXT")[0].text = "改過的字"
now.saveas(S / "now.dxf")
c = dd.compare(str(S / "was.dxf"), str(S / "now.dxf"))
t = V.lines(c)
want(
    "貼到新檔又改三個：移 4 mm、刪掉、改字都說得出來，而且列在最前面",
    len(here(c)) == 5 and "改過的字" in "".join(t) and "圖塊「" not in t[0],
    t[:6],
)


def anon(old, new, move=0.0):
    """CAD 存檔會把 *U17 這種沒有名字的圖塊重新編號。"""
    d = ezdxf.new("R2018")
    b = d.blocks.new(old)
    b.add_line((0, 0), (1, 1))
    d.modelspace().add_blockref(old, (5, 5))
    d.saveas(S / "u1.dxf")
    if new != old:
        d.blocks.rename_block(old, new)
        d.modelspace().query("INSERT")[0].dxf.name = new
    if move:
        next(iter(d.blocks.get(new))).dxf.end = (1 + move, 1)
    d.saveas(S / "u2.dxf")
    c = dd.compare(str(S / "u1.dxf"), str(S / "u2.dxf"))
    return len(c["changed"]) + len(c["deleted"]) + len(c["added"]), V.lines(c)


n0, t0 = anon("*U17", "*U18")
want("沒有名字的圖塊只是換了號碼，不算改", n0 == 0 and "*U1" not in "".join(t0), t0[:4])
n0, t0 = anon("*U17", "*U18", 0.5)
want("換了號碼、裡面也真的改了，要報", n0 or "圖塊" in "".join(t0), t0[:4])
C2 = R + "cases/02_channel/opus56_r2/output.dxf"
r = diff(C, C2)
want(
    "兩張各自畫的圖，數字也兜得攏",
    0 <= r["untouched"] == r["byte_same"] + r["rewritten"] + r["renumbered"],
    r["untouched"],
)
try:
    V.apply(dd.Dxf.open(S / "was.dxf"), dd.Dxf.open(S / "was.dxf"), dd.Dxf.open(S / "now.dxf"))
    want("重新編過號的不能照編號合併", False)
except V.Stop as e:
    want("重新編過號的不能照編號合併", "重新編過號" in str(e), str(e))
print(f"{ok}/{n}")
