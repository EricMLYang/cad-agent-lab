"""切成一筆一筆：拼回去要一個位元組都不差，每一筆都要認得，值長得像代碼的不能弄混。"""

import sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ezdxf, records
from records import Dxf, paired, parse, remap, sound

T = Path(tempfile.mkdtemp())
r = []
R = Path(__file__).resolve().parents[1]


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def make(ver, crlf=False):
    d = ezdxf.new(ver, setup=True)
    m = d.modelspace()
    [d.layers.add(n) for n in ("2", "5", "67", "0層")]
    d.blocks.new("10").add_line((0, 0), (1, 1), dxfattribs={"color": 5, "layer": "5"})
    b = d.blocks.new("外")
    b.add_blockref("10", (1, 1), dxfattribs={"color": 2})
    b.add_attdef("NO", (0, 0))
    m.add_line((0, 0), (1, 0), dxfattribs={"layer": "67", "color": 5})
    m.add_text("LINE", dxfattribs={"layer": "2", "color": 2})
    m.add_text("0", dxfattribs={"layer": "0"})
    m.add_text("ENDSEC", dxfattribs={"layer": "5"})
    m.add_3dface([(0, 0), (1, 0), (1, 1), (0, 1)], dxfattribs={"layer": "5"})
    m.add_polyline2d([(0, 0), (1, 1), (2, 2)])
    m.add_blockref("外", (5, 5), dxfattribs={"color": 2, "layer": "2"}).add_auto_attribs({"NO": "5"})
    m.add_blockref("10", (6, 5), dxfattribs={"color": 2})
    if ver != "R12":
        m.add_linear_dim(base=(0, 3), p1=(0, 0), p2=(5, 0)).render()
        m.add_hatch(color=5).paths.add_polyline_path([(0, 0), (5, 0), (5, 5)], is_closed=True)
        m.add_mtext("2\\P5\\P0")
    d.layout("Layout1").add_text("圖紙上的", dxfattribs={"layer": "67"})
    f = T / f"{ver}{crlf}.dxf"
    d.saveas(f)
    b = f.read_bytes()
    f.write_bytes(b.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n") if crlf else b)
    return f


for ver in ("R12", "R2000", "R2004", "R2010", "R2018"):
    for crlf in (False, True):
        f = make(ver, crlf)
        d = Dxf.open(f)
        g = parse(d.data)
        keys = {d.units[i].key for i in d.objects()}
        want = {e.dxf.handle for l in g.layouts for e in l} | {
            e.dxf.handle for b in g.blocks if not b.is_any_layout for e in b
        }
        raw = Dxf(f.read_bytes())
        ok = raw.patch() == raw.data and paired(d.data) and want <= keys
        ok &= (
            d.data == raw.data
            if ver != "R12"
            else not any(":" in k for k in keys) and [u[:4] for u in d.units] == [u[:4] for u in Dxf.open(f).units]
        )
        body = [e.dxf.handle for e in g.modelspace().query("LINE INSERT TEXT")]
        q = parse(d.pick(body[:3]))
        ok2 = {e.dxf.handle for e in q.modelspace()} == set(body[:3])
        I = {e.dxf.handle: records.spell(e.dxf.name) for e in g.modelspace().query("INSERT")}
        ok3 = all(n in d.needs(d.at[h]) for h, n in I.items()) and d.closure({"外"}) == {"外", "10"}
        paper = {d.units[d.at[e.dxf.handle]].home for e in g.layout("Layout1") if e.dxftype() == "TEXT"}
        r.append(ok and ok2 and ok3 and "Model" not in paper)
        print(
            "OK " if r[-1] else "錯 ",
            f"{ver}{'，CRLF' if crlf else ''}：拼回去一樣、每筆都認得、挑得出來、圖塊的關係對"
            + "；沒有編號的當場編好，每次編的都一樣" * (ver == "R12"),
            "" if r[-1] else (ok, want - keys, ok2, ok3, paper),
        )
d = Dxf.open(make("R2018"))
say(any(u.kind == "3DFACE" for u in d.units), "3DFACE 這種數字開頭的也是自己一筆")
u = next(u for u in d.units if u.kind == "INSERT" and d.name_of(u) == "外" and u.sec == "ENTITIES")
say(d.name_of(u) == "外", "顏色 2、圖層 2 的圖塊，名稱不會讀錯")
raw = b"  0\nLINE\n  5\nAB\n 62\n     5\n330\nAB\n  8\nAB\n"
say(
    remap(raw, lambda c, v: b"FF" if c in records.LINKS and v == b"AB" else None)
    == b"  0\nLINE\n  5\nFF\n 62\n     5\n330\nFF\n  8\nAB\n",
    "換編號只換編號：顏色 5、圖層叫 AB 的不動",
)
say(paired(raw) and not paired(raw.replace(b"LINE\n", b"")), "代碼和值錯開，看得出來")
try:
    sound(d.data[: len(d.data) // 2])
    ok = False
except Exception:
    ok = True
say(ok, "切一半的檔，照規矩讀會報錯")
for f in ("cases/03_detention/opus56_r2/output.dxf", "cases/04_site_drainage/opus56/output.dxf"):
    d = Dxf.open(R / f)
    k = [d.units[i].key for i in d.objects() if d.units[i].sec == "ENTITIES"]
    P = d.split(k, 4)
    say(
        d.patch() == d.data and sorted(x for p in P for x in p) == sorted(k) and len(P) == 4,
        f"{f.split('/')[1]}：拼回去一樣，分四份一個不漏",
    )
o = ezdxf.new("R2000")
o.layers.add("外溝")
o.blocks.new("井").add_line((0, 0), (1, 1))
o.modelspace().add_blockref("井", (0, 0), dxfattribs={"layer": "外溝"})
o.modelspace().add_text("堃字號", dxfattribs={"layer": "外溝"})
o.saveas(T / "old.dxf")
from handoff_check import read

q = read(T / "old.dxf")
say(
    b"\\U+" in (T / "old.dxf").read_bytes()
    and q.modelspace().query("TEXT")[0].dxf.text == "堃字號"
    and q.modelspace().query("INSERT")[0].dxf.name == "井"
    and "外溝" in q.layers
    and "井" in q.blocks,
    "舊版檔裡寫成跳脫碼的中文，讀進來是中文",
)
# 不是 CAD 檔、壞掉的、傳到一半斷掉的：一進來就擋，說得出是什麼。擋不住的話，前半段會被當成整張圖
whole = (R / "cases/04_site_drainage/opus56/output.dxf").read_bytes()
BAD = {
    "空的": (b"", "是空的"),
    "PDF": (b"%PDF-1.7 abc", "是 PDF"),
    "壓縮檔": (b"PK\x03\x04abc", "是壓縮檔"),
    "文字檔": (b"hello\n", "不是 DXF"),
    "太舊的 DWG": (b"AC1009" + b"\0" * 50, "R12 以前"),
    "只剩前三分之一": (whole[: len(whole) // 3], "不完整"),
    "只少最後一行": (whole.rstrip()[:-3], "不完整"),
}
miss = []
for name, (b, word) in BAD.items():
    f = T / "壞.dxf"
    f.write_bytes(b)
    for go in (Dxf.open, read):
        try:
            go(f)
            miss.append((name, "沒有擋"))
        except records.Bad as e:
            if word not in str(e) or f.name not in str(e):
                miss.append((name, str(e)))
say(not miss, "空的、PDF、壓縮檔、太舊的、傳到一半斷掉的：都擋下來，說得出原因", miss)
good = [whole + b"\r\n\r\n", whole.replace(b"\r\n", b"\n"), b"999\nmade by x\n" + whole, whole + b"\x1a"]
for b in good:
    (T / "好.dxf").write_bytes(b)
    Dxf.open(T / "好.dxf")
say(True, "檔尾多空行、開頭有註解的好檔不會誤擋")
p = Dxf.open(R / "cases/04_site_drainage/opus56/output.dxf").xref_paths()
say(p == {"ARCH": "base_arch.dwg", "B1F": "base_b1.dwg", "SURVEY": "base_survey.dwg"}, "外部參照的檔名", p)
import shutil

shutil.rmtree(T)
print(f"{sum(r)}/{len(r)}")
