"""圖被 CAD 開了再存一次，什麼都沒改：查到的要一字不差，也不能說有東西改過。
CAD 存檔會重算置中、靠右那些字的插入點，記下每張圖紙放大到哪裡，把底圖的圖層抄一份進來。繪圖員的圖全都是這樣存出來的。"""

import contextlib, io, math, os, re, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ezdxf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
CASES = {
    "建築": "01_house/opus56",
    "排水溝": "02_channel/opus56_r2",
    "滯洪": "03_detention/opus56_r2",
    "基地排水": "04_site_drainage/opus56",
}
BASE = {"ARCH": "base_arch.dxf", "B1F": "base_b1.dxf", "SURVEY": "base_survey.dxf"}


def cad_saves(d, folder):
    """照 CAD 存檔的樣子改：字、線一個都不動。"""
    for lay in d.layouts:
        for e in lay:
            for t in (e, *(e.attribs if e.dxftype() == "INSERT" else ())):
                x = t.dxf
                if t.dxftype() in ("TEXT", "ATTRIB") and (x.halign or x.valign) and x.halign not in (3, 5):
                    w = x.height * sum(1.4 if ord(c) > 255 else 0.75 for c in x.text)
                    u = {0: 0, 1: -w / 2, 2: -w, 4: -w / 2}[x.halign]
                    v = -x.height * (0.5 if x.halign == 4 else {0: 0, 1: 0, 2: 0.5, 3: 1}[x.valign])
                    a = math.radians(x.get("rotation", 0))
                    x.insert = x.align_point + (
                        u * math.cos(a) - v * math.sin(a),
                        u * math.sin(a) + v * math.cos(a),
                        0,
                    )
            if e.dxftype() == "MTEXT" and e.dxf.hasattr("rotation"):
                a = math.radians(e.dxf.rotation)
                e.dxf.discard("rotation")
                e.dxf.text_direction = (math.cos(a), math.sin(a), 0)
            if e.dxftype() == "VIEWPORT" and e.dxf.id == 1:
                e.dxf.view_center_point, e.dxf.view_height = (42.3, 68.2, 0), 61.6
    for n, f in BASE.items():
        for l in ezdxf.readfile(folder / f).layers if (folder / f).is_file() and n in d.blocks else ():
            if f"{n}|{l.dxf.name}" not in d.layers:
                q = d.layers.add(f"{n}|{l.dxf.name}", color=abs(l.dxf.color))
                q.freeze() if l.is_frozen() else None
                q.off() if l.is_off() else None


def mixed(d):
    """列名改成貼底、數字照舊置中，位置跟著挪，畫面看起來一模一樣。別人的表多半是這樣混著用。"""
    n = 0
    for e in d.modelspace().query("TEXT"):
        x = e.dxf
        if x.valign == 2 and not x.get("rotation", 0) and re.search(r"[\u4e00-\u9fff]", x.text):
            x.align_point = x.align_point - (0, x.height / 2, 0)
            x.valign, n = 0, n + 1
            if x.halign == 0:
                x.insert = x.align_point
                x.discard("align_point")
    return n


def says(job):
    """check 印的，去掉每次都不一樣的檔名和秒數。"""
    f, home = job
    os.environ["CAD_CACHE"] = home
    import verify

    o = io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
        verify.main([f, "--all"])
    return [re.sub(r"^\S*圖\.dxf|（[\d.]+ 秒）", "", l) for l in o.getvalue().splitlines() if "建好索引" not in l]


def lay(folder, name):
    """一張範例圖，連底圖放好。"""
    q = folder / name
    q.mkdir(parents=True)
    src = ROOT / "cases" / CASES[name]
    shutil.copy(src / "output.dxf", q / "圖.dxf")
    [shutil.copy(p, q) for p in src.glob("base_*")]
    return q / "圖.dxf"


def main():
    from records import spread
    import dxf_diff, read, realcad, verify

    T = Path(tempfile.mkdtemp())
    os.environ["CAD_CACHE"] = str(T / "快取")
    r = []

    def say(ok, name, more=""):
        r.append(bool(ok))
        print("OK " if ok else "錯 ", name, more if not ok else "")

    A = {n: lay(T / "原本", n) for n in CASES}
    B = {n: lay(T / "模仿存過", n) for n in CASES}
    for f in B.values():
        d = ezdxf.readfile(f)
        cad_saves(d, f.parent)
        d.saveas(f)
    exe = next((p for k, p in realcad.engines() if k == "opencad"), None)
    C = {n: lay(T / "真的存過", n) for n in CASES} if exe else {}

    def really(f):
        q = f.parent
        realcad.play(exe, q, [f"OPEN {f}", f"SAVEAS {q / '存.dxf'}"])
        (q / "存.dxf").replace(f)

    if exe:
        with ThreadPoolExecutor(4) as X:
            list(X.map(really, C.values()))
    J = [(k, n, f) for k, G in (("原本", A), ("模仿", B), ("真的 CAD", C)) for n, f in G.items()]
    out = dict(
        zip([(k, n) for k, n, _ in J], spread(says, [(str(f), str(T / f"快取{i}")) for i, (_, _, f) in enumerate(J)]))
    )
    for k, G in (("模仿", B), ("真的 CAD", C)):
        for n, f in G.items():
            a, b = out["原本", n], out[k, n]
            new = [l for l in b if l not in a]
            say(len(a) > 3 and a == b, f"{k}存過：{n}查到的一字不差（{len(a)} 行）", new[:3] or [l for l in a if l not in b][:3])  # fmt: skip
            x = dxf_diff.compare(A[n], f)
            say(not (x["changed"] or x["added"] or x["deleted"]), f"{k}存過：{n}沒有說誰改過", {q: list(x[q])[:3] for q in ("changed", "added", "deleted")})  # fmt: skip
    M = {n: lay(T / "混著對齊", n) for n in ("排水溝", "滯洪")}
    many = 0
    for f in M.values():
        d = ezdxf.readfile(f)
        many += mixed(d)
        cad_saves(d, f.parent)
        d.saveas(f)
    got = dict(zip(M, spread(says, [(str(f), str(T / f"快取混{n}")) for n, f in M.items()])))
    for n in M:
        a, b = out["原本", n], got[n]
        say(many > 20 and a == b, f"列名貼底、數字置中（{many} 個改過）：{n}查到的一字不差", [l for l in b if l not in a][:3] or [l for l in a if l not in b][:3])  # fmt: skip

    v = verify.versus(A["排水溝"], B["排水溝"])
    say(not v["slip"] and not v["worse"], "存過以後跟上一版比：沒有冒出對不上的數字", (v["slip"][:2], v["worse"][:2]))

    # ---- 真的有錯，存過也要抓得到 ----
    bad = T / "打反" / "圖.dxf"
    bad.parent.mkdir()
    d = ezdxf.readfile(B["排水溝"])
    d.entitydb["29A"].dxf.text = d.entitydb["29A"].dxf.text.replace("11.72", "11.27")
    d.saveas(bad)
    new = [l for l in says((str(bad), str(T / "快取打反"))) if l not in out["模仿", "排水溝"]]
    say(any("#29A" in l and "11.27" in l for l in new), "存過的圖打反一個溝底，抓得到", new[:3])

    # ---- 圖紙自己的畫面不算圖上的東西，真的視埠才算 ----
    d = ezdxf.readfile(A["基地排水"])
    for l in d.layouts:
        [l.unlink_entity(p) for p in list(l.query("VIEWPORT")) if p.dxf.id == 1]
    never = T / "沒點開過.dxf"
    d.saveas(never)
    x = dxf_diff.compare(never, A["基地排水"])
    say(not x["added"] and not x["changed"], "第一次點開圖紙，檔裡多了它自己的畫面，不算加東西", x["added"])
    d = ezdxf.readfile(A["基地排水"])
    p = next(p for l in d.layouts for p in l.query("VIEWPORT") if p.dxf.id > 1)
    p.dxf.view_height *= 1.5
    d.saveas(T / "比例改了.dxf")
    x = dxf_diff.compare(A["基地排水"], T / "比例改了.dxf")
    say(list(x["changed"]) == [p.dxf.handle], "真的動了視埠的比例，還是會說", x["changed"])

    # ---- 底圖凍結的圖層 ----
    on = lambda f: read.Reader(f, quiet=True).layers()["ARCH|A-FURN"]["on"]
    say(not on(A["基地排水"]) and not on(B["基地排水"]), "底圖凍結的圖層：這張圖還沒記，就照底圖自己的")
    d = ezdxf.readfile(B["基地排水"])
    d.layers.get("ARCH|A-FURN").thaw()
    d.saveas(T / "模仿存過" / "基地排水" / "解凍.dxf")
    say(on(T / "模仿存過" / "基地排水" / "解凍.dxf"), "在這張圖裡把它解凍，就照這張圖的")
    if not exe:
        print("略過 真的 CAD 存一次（這台電腦沒有）")
    print(f"{sum(r)}/{len(r)}")
    return sum(r) != len(r)


if __name__ == "__main__":
    sys.exit(main())
