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

d, m = new(6)  # 公路平面：檔案寫公尺，字高 20 公尺，單看字高像公分
[m.add_line((900 * i, 300 * (i % 2)), (900 * (i + 1), 300 * ((i + 1) % 2))) for i in range(9)]
for i, t in enumerate(("R = 850 m · L = 890.1 m", "PK 0+700 – 1+590", "Culvert 1+730", "Bridge", "NORTH")):
    text(m, t, 700 + 900 * i, 80, 20)
got["寫的長度放不下"], want["寫的長度放不下"] = read(d, "公路"), "公尺"

d, m = new(5)  # 檔頭寫錯：樁號之間量得出來是公釐
m.add_line((0, 0), (600000, 0))
[m.add_line((100000 * i, 0), (100000 * i, 2000)) for i in range(7)]
[text(m, f"0+{100 * i:03d}", 100000 * i, 500, 2500) for i in range(7)]
got["樁號"], want["樁號"] = read(d, "樁號"), "公釐"

d, m = new(6)  # 詳圖畫成公釐、檔頭寫公尺：旁邊寫的管長不能拿來替檔頭作證
box(m, 0, 0, 3000, 2000)
[
    text(m, t, 100, 300 * i, 60)
    for i, t in enumerate(("放流管 L=49.86 m", "鋼筋 D13@200", "混凝土", "墊層", "A-A 剖面圖 S=1:20"))
]
[dim(m, 0, 2200 + 200 * i, w) for i, w in enumerate((200, 250, 300, 150, 400, 600, 1200, 800, 150, 200, 3000))]
got["詳圖的管長"], want["詳圖的管長"] = read(d, "詳圖"), "公釐"

for k, note, u in (("單位說明", "圖上尺寸單位：公釐", "公釐"), ("高程單位", "高程單位公尺", None)):
    d, m = new(4)  # 檔案寫公釐，別的線索都沒有
    [m.add_line((0, 30 * i), (90 + i, 30 * i)) for i in range(6)]
    text(m, note, 0, 200, 9)
    got[k], want[k] = read(d, k), u
say("圖上寫「圖上尺寸單位" in got["單位說明"][1], "圖上自己寫的單位跟檔案一樣，就更確定", got["單位說明"])
say("圖上寫" not in got["高程單位"][1], "「高程單位公尺」講的不是圖的單位", got["高程單位"])
want["高程單位"] = got["高程單位"][0]

for k, fac, u in (("呎吋標註", 1, "英吋"), ("一單位一呎", 12, "英呎")):  # 檔頭都寫英呎，看印的和量到的才知道
    d, m = new(2)
    d.header["$LUNITS"] = 4
    [
        text(m, t, 0, 900 + 20 * i, 10)
        for i, t in enumerate(("LIVING 16'0\"X22'6\"", "TOILET 8'0\"X6'0\"", "D1", "W2", "PLAN"))
    ]
    for i, (w, t) in enumerate(((240, "20'"), (24, "2'"), (46.4, "3'-10 3/8\""), (9, '9"'))):
        m.add_linear_dim(base=(0, 40 * i - 9), p1=(0, 40 * i), p2=(w / fac, 40 * i), text=t).render()
    got[k], want[k] = read(d, k), u
say("標註印 20'，量到 240，一個單位就是一英吋" in got["呎吋標註"][1], "呎吋標註說得出憑哪一個標註", got["呎吋標註"])

d, m = new(1)  # 英制範本開的公尺立面：設定說用呎吋，印出來全是 2.75、6.45
d.header["$LUNITS"] = 4
[
    text(m, t, 3 * i, 20, 0.3)
    for i, t in enumerate(("FRONT ELEVATION", "GROUND FLOOR", "FIRST FLOOR", "ROOF", "PARAPET"))
]
for i, w in enumerate((2.75, 6.45, 3.8, 0.95, 2.4, 8.15, 3.3)):
    m.add_linear_dim(base=(0, -3 * i - 1), p1=(0, -3 * i), p2=(w, -3 * i), text=f"{w:.2f}").render()
got["範本說呎吋"], want["範本說呎吋"] = read(d, "立面"), "公尺"

d, m = new(0)  # 英制的圖換成公釐：門、柱、圓角的半徑都是半英吋的倍數
[text(m, t, 2000 * i, 0, 101.6) for i, t in enumerate(("2LF", "3LF", "CORRIDOR", "STAIR", "MECH ROOM"))]
for i, a in enumerate((12.7, 50.8, 304.8, 355.6, 914.4) * 4):
    m.add_arc((3000 * i, 5000), a, 0, 70)
got["英制換公釐"], want["英制換公釐"] = read(d, "換算"), "公釐"

d, m = new(1)  # 一個檔混了兩種單位：剖面是公尺，旁邊的平面是英吋
d.header["$LUNITS"] = 4
for i in range(12):
    m.add_linear_dim(base=(0, -3 * i - 1), p1=(0, -3 * i), p2=(2.45 + i, -3 * i), text=f"{2.45 + i:.2f}").render()
for i, (w, t) in enumerate(((240, "20'-0\""), (126, "10'-6\""), (9, '9"'), (60, "5'-0\""))):
    m.add_linear_dim(base=(900, 40 * i - 9), p1=(900, 40 * i), p2=(900 + w, 40 * i), text=t).render()
mix = read(d, "混用")
say("標註有兩種寫法" in mix[1] and "4 個印呎吋" in mix[1], "一個檔混了兩種單位，要先講", mix)

bad = {k: got[k] for k in want if got[k][0] != (want[k] or "不知道")}
say(not bad, f"{len(want)} 張不同毛病的圖，單位都認對；沒有線索的說不知道", bad)
say(
    "1:20" in got["比例和字高"][1]
    and "A3" in got["紙的大小"][1]
    and "2750" in got["英制範本"][1].replace(",", "")
    and "放不下" in got["寫的長度放不下"][1]
    and "樁號隔 1 公尺" in got["樁號"][1],
    "說得出是憑什麼判斷的",
    got,
)

print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
