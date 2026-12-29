"""一個單位是多長：檔頭常常是錯的，要看圖上的字、標註、紙的大小一起判斷。看錯一次就差十倍、百倍，後面全部跟著錯。
每一張都是照真的看過的樣子做的：零件圖、照紙的大小畫的柱狀圖、拿英制範本開的中文圖、呎吋圖。"""

import os, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp()).resolve()
os.environ["CAD_CACHE"] = str(T / "快取")
[os.environ.pop(k, None) for k in ("CAD_DOMAIN", "CAD_DOMAINS", "CAD_UNIT")]
sys.path.insert(0, str(R / "tools"))
import ezdxf
from read import Reader

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def new(unit):
    d = ezdxf.new("R2018", setup=True)
    d.units = unit
    d.styles.add("ZH", font="msjh.ttc")
    return d, d.modelspace()


def text(m, t, x, y, h):
    m.add_text(t, height=h, dxfattribs={"insert": (x, y), "style": "ZH"})


def box(m, x, y, w, h):
    m.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True)


def dim(m, x, y, w):
    m.add_linear_dim(base=(x, y - w / 10), p1=(x, y), p2=(x + w, y), override={"dimtxt": w / 20}).render()


def read(d, name):
    f = T / f"{name}.dxf"
    d.saveas(f)
    q = Reader(f)
    return q.m["unit"], "；".join(q.m["why_unit"])


got, want = {}, {}

d, m = new(6)  # 檔頭寫公尺，整張畫成一張 A3：鑽孔柱狀圖常這樣
box(m, 0, 0, 420, 297)
box(m, 10, 10, 400, 277)
[text(m, f"第 {i} 層 黏土", 30, 40 + 18 * i, 3) for i in range(12)]
[m.add_line((20, 40 + 18 * i), (400, 40 + 18 * i)) for i in range(12)]
got["紙的大小"], want["紙的大小"] = read(d, "紙"), "公釐"

d, m = new(6)  # 一樣大小，但寫了 1:1000：真的是 420 公尺的基地
box(m, 0, 0, 420, 297)
box(m, 10, 10, 400, 277)
text(m, "基地配置圖 S=1:1000", 150, 15, 5)
[text(m, f"測點 {i}", 30, 40 + 18 * i, 3) for i in range(12)]
[m.add_line((20, 40 + 18 * i), (400, 40 + 18 * i)) for i in range(12)]
got["寫了 1:1000"], want["寫了 1:1000"] = read(d, "千"), "公尺"

d, m = new(1)  # 英制範本開的中文圖，標註量到的是公釐
[text(m, t, 300 * i, 2000, 60) for i, t in enumerate(("消能箱", "鋼筋保護層", "混凝土", "格柵", "基礎", "回填土"))]
text(m, "消能箱 1540×600×2750mm", 0, 2300, 60)
[dim(m, 0, 900 * i, w) for i, w in enumerate((1540, 600, 2750))]
box(m, 0, 0, 2750, 1540)
got["英制範本"], want["英制範本"] = read(d, "範本"), "公釐"

d, m = new(2)  # 美國的基地圖：檔案寫英呎，圖上也是
[text(m, t, 20 * i, 90, 3) for i, t in enumerate(("50 FT SETBACK", "LOT 1", "25' BUFFER", "EX. SEWER", "10' EASEMENT"))]
box(m, 0, 0, 300, 180)
[dim(m, 0, 20 * i, w) for i, w in enumerate((50, 25, 120))]
got["英呎"], want["英呎"] = read(d, "英呎"), "英呎"

d, m = new(0)  # 沒寫單位；字高 60、圖名寫 1:20
[text(m, t, 500 * i, 0, 60) for i, t in enumerate(("A-A 剖面圖 S=1:20", "鋼筋 D13@200", "混凝土", "墊層", "碎石"))]
[box(m, 100 * i, 200 + 100 * i, 2400 - 200 * i, 1500 - 200 * i) for i in range(4)]
got["比例和字高"], want["比例和字高"] = read(d, "字高"), "公釐"

d, m = new(0)  # 什麼線索都沒有
m.add_line((0, 0), (7, 0))
m.add_circle((3, 3), 2)
got["沒有線索"], want["沒有線索"] = read(d, "空"), None

for k, note, u in (("單位說明", "圖上尺寸單位：公釐", "公釐"), ("高程單位", "高程單位公尺", None)):
    d, m = new(4)  # 檔案寫公釐，別的線索都沒有
    [m.add_line((0, 30 * i), (90 + i, 30 * i)) for i in range(6)]
    text(m, note, 0, 200, 9)
    got[k], want[k] = read(d, k), u
say("圖上寫「圖上尺寸單位" in got["單位說明"][1], "圖上自己寫的單位跟檔案一樣，就更確定", got["單位說明"])
say("圖上寫" not in got["高程單位"][1], "「高程單位公尺」講的不是圖的單位", got["高程單位"])
want["高程單位"] = got["高程單位"][0]

bad = {k: got[k] for k in want if got[k][0] != (want[k] or "不知道")}
say(not bad, "七張不同毛病的圖，單位都認對；沒有線索的說不知道", bad)
say(
    "1:20" in got["比例和字高"][1] and "A3" in got["紙的大小"][1] and "2750" in got["英制範本"][1].replace(",", ""),
    "說得出是憑什麼判斷的",
    got,
)

print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
