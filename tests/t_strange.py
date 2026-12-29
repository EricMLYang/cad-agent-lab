"""別人的圖：單位、簡體字、好幾張擠在一個檔、奇怪的圖紙名稱、很舊的格式。該讀對的要讀對，不能用的要說不能用。
每一條都是拿外面的圖試的時候真的讀錯過的，這裡用小圖重做一次。"""

import os, re, shutil, subprocess, sys, tempfile, zipfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp())
os.environ.setdefault("CAD_CACHE", str(T / "cache"))
os.environ.pop("CAD_DOMAIN", None)
sys.path.insert(0, str(R / "tools"))
import ezdxf, han
from records import spell
from read import Reader

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def new(unit, name, f):
    """在自己的資料夾裡做一張圖。"""
    d = ezdxf.new("R2018", setup=True)
    d.header["$INSUNITS"] = unit
    f(d, d.modelspace())
    p = T / name / "圖.dxf"
    p.parent.mkdir(parents=True, exist_ok=True)
    d.saveas(p)
    return p


def cad(*a):
    p = subprocess.run([sys.executable, str(R / "cad.py"), *map(str, a)], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def box(m, x, y, w, h):
    m.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True)


unit = lambda p: re.search("單位：([^。\\n]*)", cad("map", p)[1])[1]


def room(k, t):
    """一間 8 x 6 公尺的房子，k 是一公尺畫成多少，t 是字高。"""

    def f(d, m):
        box(m, 0, 0, 8 * k, 6 * k)
        box(m, 0.2 * k, 0.2 * k, 7.6 * k, 5.6 * k)
        for i, s in enumerate(("LIVING ROOM", "KITCHEN", "BED ROOM", "TOILET")):
            m.add_text(s, height=t).set_placement((k, (1 + i) * k))
        for x in (2, 4, 6):
            m.add_linear_dim(base=(0, -k), p1=(0, 0), p2=(x * k, 0), dxfattribs={}).render()

    return f


# ---- 單位 ----
say(unit(new(4, "公釐", room(1000, 200))) == "公釐", "公釐的平面圖", unit(T / "公釐/圖.dxf"))
say(unit(new(6, "公尺", room(1, 0.2))) == "公尺", "公尺的平面圖", unit(T / "公尺/圖.dxf"))


def feet(d, m):
    box(m, 0, 0, 120, 80)
    m.add_text("WETLAND BUFFER 50 FT", height=2).set_placement((5, 60))
    m.add_text("DETENTION POND BOTTOM EL. 102.5'", height=2).set_placement((5, 50))
    m.add_text("24'-6\" WIDE DRIVEWAY", height=2).set_placement((5, 40))


p = new(2, "英呎", feet)
say(unit(p) == "英呎", "英呎的圖，不能當成公尺", unit(p))
c, o = cad("pour", p)
say("英" in o and "沒有算" in o or c == 2, "公制的水理公式不能拿英呎去算，要說沒有算", o[:300])


def part(d, m):
    m.add_circle((0, 0), 1.25)
    m.add_circle((0, 0), 0.15625)
    m.add_text('Ø0.3125" THRU 4 PLACES', height=0.1).set_placement((2, 0))
    m.add_text('MATERIAL 3/8" STEEL PLATE', height=0.1).set_placement((2, 0.3))
    m.add_linear_dim(base=(0, -2), p1=(-1.25, 0), p2=(1.25, 0)).render()


say(unit(new(1, "英吋零件", part)) == "英吋", "英吋的小零件", unit(T / "英吋零件/圖.dxf"))


def shelf(d, m, sizes=("總寬 1590mm（含收邊 50mm）", "總高 2750mm"), size=(1590, 2750), t=22):
    """櫃子、設備：字很小，像公分畫的房子；圖上寫的尺寸跟標註量到的對得起來。"""
    box(m, 0, 0, *size)
    for i, s in enumerate((*sizes, "正立面圖", "層板區", "抽屜", "板材厚度")):
        m.add_text(s, height=t).set_placement((size[0] * 1.2, i * 3 * t))
    m.add_linear_dim(base=(0, -100), p1=(0, 0), p2=(size[0], 0)).render()
    m.add_linear_dim(base=(-100, 0), p1=(0, 0), p2=(0, size[1]), angle=90).render()


say(
    unit(new(4, "櫃子", shelf)) == "公釐",
    "字很小的櫃子圖：圖上寫 1590mm、標註量到 1590，就是公釐",
    unit(T / "櫃子/圖.dxf"),
)


def tank(d, m):
    """壓力槽：字高 60，圖名寫 1:20。"""
    box(m, 0, 0, 3600, 1200)
    for i, s in enumerate(("GENERAL ARRANGEMENT 1:20", "NOZZLE N1", "MANHOLE", "DRAIN", "SLOPE 1/100", "XT1:7")):
        m.add_text(s, height=60).set_placement((100, 200 + 100 * i))
    for x in range(1, 12):
        m.add_linear_dim(base=(0, -100), p1=(0, 0), p2=(x * 50, 0)).render()


p = new(4, "槽", tank)
say(unit(p) == "公釐", "圖名寫 1:20、字高 60：是公釐才印得出 3 mm", unit(p))
say("基地排水" not in cad("map", p)[1], "圖上只有 DRAIN、MANHOLE 的，不會當成基地排水")


def flow(d, m, dx=8, w=594):
    """拿英制範本開的流程圖：照 A2 的大小畫，沒有擺在原點，框外面還有東西。"""
    d.header["$LUNITS"] = 4
    box(m, dx, 5, w, 420)
    for i in range(12):
        box(m, 40 + 40 * i, 100, 20, 30)
        m.add_text(f"第{i}號儲存槽", height=4).set_placement((40 + 40 * i, 140))
    m.add_line((-20, 5), (-10, 5))


p = new(1, "範本", flow)
say(unit(p) == "公釐", "中文的圖拿英制範本開，不會當成英吋", unit(p))
say("範本帶來的" in cad("map", p)[1], "　會說檔頭寫的英吋不算數")
say(
    unit(new(0, "不知道", lambda d, m: flow(d, m, w=700))) == "不知道",
    "只有一條不太能信的線索，就說不知道",
    unit(T / "不知道/圖.dxf"),
)


# ---- 簡體 ----
say(
    han.trad("进水井、检查井，设计说明") == "進水井、檢查井，設計說明",
    "簡體換成繁體",
    han.trad("进水井、检查井，设计说明"),
)
say(
    han.trad("水土保持設施平面圖") == "水土保持設施平面圖" and han.trad("台北市里民活動中心") == "台北市里民活動中心",
    "本來就是繁體的，一個字都不能動",
)
a = R / "cases/04_site_drainage/opus56/output.dxf"
W = han.PAIRS if isinstance(han.PAIRS, str) else "".join(han.PAIRS)
old = {}
[old.setdefault(b, a) for a, b in zip(W[::2], W[1::2])]
b = T / "簡/圖.dxf"
b.parent.mkdir()
b.write_text(a.read_text(encoding="utf-8").translate(str.maketrans(old)), encoding="utf-8")
say("滞洪池" in b.read_text(encoding="utf-8"), "做得出一份簡體的圖")
import pour

A, B = pour.trial(a), pour.trial(b)
key = lambda t: sorted((f["k"], f["ok"], re.sub(r"[^\d.]", "", f["say"])) for s in t.scenes for f in s["facts"])
say(key(A) == key(B) and len(key(A)) > 5, "同一張圖換成簡體，放水的每一條結果都一樣", (len(key(A)), len(key(B))))


# ---- 圖紙名稱、底色、好幾張擠在一起 ----
def fill(m, x, y):
    """圖框裡要有東西才算一張圖。"""
    for i in range(30):
        m.add_line((x + 5 + i % 6 * 4, y + 5 + i // 6 * 3), (x + 8 + i % 6 * 4, y + 6 + i // 6 * 3))


def odd(d, m):
    for x in (0, 50):
        box(m, x, 0, 42, 29.7)
        box(m, x + 36, 0.5, 5.5, 28.7)
        m.add_text("DRAWING TITLE:", height=0.4).set_placement((x + 36.5, 4))
        m.add_text(f'PIPE {6 + x}" A/B PLAN', height=0.4).set_placement((x + 36.5, 3.4))
        m.add_text(f"P-0{1 + x // 50}", height=0.6).set_placement((x + 37, 1.5))
        fill(m, x, 0)
    h = m.add_hatch(color=1)
    h.paths.add_polyline_path([(5, 5), (15, 5), (15, 15), (5, 15)], is_closed=True)
    t = m.add_mtext("NOTE", dxfattribs={"insert": (20, 20), "char_height": 0.5})
    t.dxf.bg_fill, t.dxf.bg_fill_color, t.dxf.box_fill_scale = 1, 0, 1.2


p = new(6, "怪名字", odd)
c, o = cad("review", p)
say(
    c in (0, 1) and (p.parent / "圖_審圖.html").exists(), "圖名有引號和斜線、字的底色是 0：審圖頁照樣做得出來", o[-300:]
)
import pages

N = [q["name"] for q in pages.find(p)]
say(any("PIPE" in n for n in N) and not any(set('"/') & set(n) for n in N), "那個圖名真的有用到，不合法的字拿掉了", N)


def crowd(d, m):
    for i in range(3):
        for j in range(2):
            x, y = i * 45, j * 32
            box(m, x, y, 42, 29.7)
            box(m, x + 36, y + 0.5, 5.5, 28.7)  # 右邊的圖簽
            m.add_text(f"D-0{i + 3 * j + 1}", height=0.6).set_placement((x + 37, y + 1.5))
            m.add_text(f"第 {i + 3 * j + 1} 張 平面圖", height=0.6).set_placement((x + 37, y + 3))
            fill(m, x, y)
            m.add_text("排水溝 U 型 淨寬 40 cm", height=0.4).set_placement((x + 6, y + 10))


p = new(6, "擠", crowd)
n = len(Reader(p).sheets)
say(n == 6, "六張擠在一個檔、圖簽在右邊一條：算成六張，不要把圖簽當成另一張", [s["name"] for s in Reader(p).sheets])

# ---- 分成好幾個檔的一套圖 ----
S = T / "分"
S.mkdir()
d = ezdxf.readfile(a)
N = d.layout_names_in_taborder()
for name, keep in (("平面.dxf", N[1:2]), ("縱斷.dxf", N[2:3])):
    d = ezdxf.readfile(a)
    for x in d.layout_names_in_taborder()[1:]:
        if x not in keep:
            d.layouts.delete(x)
    d.saveas(S / name)
for x in a.parent.glob("base_arch*"):
    shutil.copy(x, S)
c, o = cad("check", S)
say(
    c in (0, 1) and "平面.dxf" in o and "縱斷.dxf" in o and "Traceback" not in o,
    "一套圖分成兩個檔，整個資料夾一起查",
    o[-400:],
)

# ---- 很舊的格式 ----
d = ezdxf.new("R12")
d.modelspace().add_line((0, 0), (10, 0))
d.modelspace().add_text("DRAIN", height=0.5)
p = T / "舊/圖.dxf"
p.parent.mkdir()
d.saveas(p)
s = p.read_text(encoding="cp1252", errors="replace")
i = s.index("ENTITIES")
s = s[:i] + re.sub(r"(?m)^ *5\n[0-9A-F]+\n", "", s[i:])
p.write_text(s, encoding="cp1252", errors="replace")
c, o = cad("map", p)
say(c == 0 and "Traceback" not in o, "R12、物件沒有編號的檔讀得了", o[-300:])

# ---- 別的程式自己寫的：版本寫 2000，少了物件標記、沒有編號，中文其實是 UTF-8，最後一行沒有換行 ----
P = lambda *q: "".join(f"{k}\n{v}\n" for k, v in q)
layer = lambda n: ((0, "LAYER"), (2, n), (70, 0), (62, 7), (6, "CONTINUOUS"))
line = lambda *q: (
    (0, "LWPOLYLINE"),
    (8, "岸壁"),
    (62, 1),
    (90, len(q)),
    (70, 0),
    *(z for x, y in q for z in ((10, x), (20, y))),
)
text = lambda t, x, y: ((0, "TEXT"), (8, "寸法"), (10, x), (20, y), (40, 2.5), (1, t))
for ver, name in (("AC1015", "缺標記"), ("AC1021", "沒寫字碼")):
    s = P((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, ver), (9, "$INSUNITS"), (70, 6), (0, "ENDSEC"), (0, "SECTION"), (2, "TABLES"), (0, "TABLE"), (2, "LAYER"), (70, 2), *layer("岸壁"), *layer("寸法"), (0, "ENDTAB"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"), *line((0, 0), (60, 0), (60, 30)), *text("擋土牆 EL.3.50", 5, 5), *text("延長 60.0", 5, 10), (0, "ENDSEC"), (0, "EOF"))  # fmt: skip
    p = T / name / "圖.dxf"
    p.parent.mkdir()
    p.write_bytes(s.rstrip("\n").encode())
    c, o = cad("find", p, "擋土牆")
    d = cad("sql", p, "select kind, layer, round(len, 1) len, color from obj where kind = 'LWPOLYLINE'")[1]
    say(
        c == 0 and "EL.3.50" in o and '"岸壁"' in d and "90.0" in d,
        f"{name}：讀得到，中文沒有變亂碼",
        (o[-300:], d[-300:]),
    )
    f = T / name / "改.py"
    f.write_text(
        "for e in msp.query('TEXT'):\n    if '3.50' in e.dxf.text: e.dxf.text = e.dxf.text.replace('3.50', '3.60')\n"
    )
    c, o = cad("edit", p, f, "-m", "改高程")
    d = ezdxf.readfile(p)  # 改完就是一般的檔，誰都開得了
    E = list(d.modelspace())
    say(
        c in (0, 1) and [spell(e.dxf.text) for e in E if e.dxftype() == "TEXT"] == ["擋土牆 EL.3.60", "延長 60.0"] and {spell(e.dxf.layer) for e in E} == {"岸壁", "寸法"} and all(e.dxf.handle for e in E) and [e.dxf.color for e in E if e.dxftype() == "LWPOLYLINE"] == [1],
        f"{name}：改得了，改完別的程式也開得了",
        o[-400:],
    )  # fmt: skip

print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
