"""審查單位的檢查表：一格一格對圖。六種狀態各要對得出來，用不到的表要說沒有用；圖名要是真的圖名，「沒有附某某圖」不能當成有附。
還有這張圖該用哪一包：認得出來才加，認不出來的不要硬套排水。"""

import os, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp()).resolve()
os.environ["CAD_CACHE"] = str(T / "快取")
[os.environ.pop(k, None) for k in ("CAD_DOMAIN", "CAD_DOMAINS")]
sys.path.insert(0, str(R / "tools"))
import ezdxf, domain, form, handoff_check
from read import Reader

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def new(unit=6):
    d = ezdxf.new("R2018", setup=True)
    d.units = unit
    d.styles.add("ZH", font="msjh.ttc")
    return d


def text(s, t, x, y, h=0.3, **k):
    s.add_text(t, height=h, dxfattribs={"insert": (x, y), "style": "ZH", **k})


def sheet(d, name, at, n, title):
    """一張 A3，視窗對著 at，1:n，圖名寫在視窗下面。"""
    p = d.layouts.new(name)
    p.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    p.add_viewport((210, 160), (380, 240), at, 240 * n / 1000)
    text(p, title, 180, 25, 5)


CASE = """
name = "試"
domains = ["tw-base"]
[[source]]
id = "k"
name = "某市檢查表"
by = "某市"
date = "2026"
url = "https://example.com/k"
read = 2026-12-01
[[sheet]]
name = "排水平面圖"
like = '排水平面'
source = "k"
[[sheet]]
name = "集水分區圖"
like = '集水分區'
source = "k"
[[sheet]]
name = "流入工詳圖"
like = '流入工'
source = "k"
[[form]]
name = "某市檢查表"
source = "k"
[[form.part]]
n = "一"
name = "平面圖"
sheet = '排水平面'
box = [
  { q = "已檢附", sheet = true },
  { q = "比例 1/200 以上", scale = 200 },
  { q = "標示流向和坡度", text = ['流向', '坡度|i='], words = ["流向", "坡度"] },
  { q = "標示清潔口", text = '清潔口' },
  { q = "跟現場相符", see = '現況' },
  { q = "起抽水位", when = '抽水機', text = '起抽' },
  { q = "現況照片", paper = true },
]
[[form.part]]
n = "二"
name = "詳圖"
sheet = '詳圖'
box = [{ q = "比例 1/30 以上", scale = 30 }]
[[form.part]]
n = "三"
name = "集水分區圖"
sheet = '集水分區'
box = [{ q = "已檢附", sheet = true }, { q = "比例 1/500 以上", scale = 500 }]
[[form]]
name = "山坡地才用的表"
source = "k"
when = '山坡地'
why = "圖上沒寫山坡地"
[[form.part]]
n = "一"
name = "坡度圖"
box = [{ q = "坡度分析", text = '坡度分析' }]
"""
C = T / "案"
C.mkdir()
(C / "case.toml").write_text(CASE, encoding="utf-8")
d = new()
m = d.modelspace()
for i, t in enumerate(("流向", "i=1.0%", "現況溝 60×60", "7. 沒有集水分區圖，分區看計算書", "8. 流入工詳圖併入 D-02")):
    text(m, t, 1, 1 + i)
m.add_lwpolyline([(0, 0), (40, 0), (40, 20), (0, 20)], close=True)
sheet(d, "D-01", (20, 10), 200, "排水平面圖")
sheet(d, "D-02", (20, 10), 50, "陰井詳圖")
d.layouts.delete("Layout1")
d.saveas(C / "圖.dxf")
F = form.fill(C / "圖.dxf")
S = {(q["n"], q["q"]): (q["state"], q["say"]) for q in F[0]["rows"]}
want = {
    ("一", "已檢附"): "有",
    ("一", "比例 1/200 以上"): "有",
    ("一", "標示流向和坡度"): "有",
    ("一", "標示清潔口"): "沒找到",
    ("一", "跟現場相符"): "要人看",
    ("一", "起抽水位"): "不適用",
    ("一", "現況照片"): "另外附",
    ("二", "比例 1/30 以上"): "不合",
    ("三", "已檢附"): "沒找到",
    ("三", "比例 1/500 以上"): "沒找到",
}
say({k: v[0] for k, v in S.items()} == want, "六種狀態都對得出來", S)
say(
    "1:50" in S["二", "比例 1/30 以上"][1] and "1:30" in S["二", "比例 1/30 以上"][1],
    "比例太小的，說得出現在多少、要多少",
    S,
)
say("現況溝" in S["一", "跟現場相符"][1], "要人看的，帶他去看圖上那一行", S["一", "跟現場相符"])
say(F[0]["lost"] == ["集水分區圖"], "「沒有集水分區圖」是一句話，不能當成有這張圖", F[0]["lost"])
say(F[1]["skip"] == "圖上沒寫山坡地" and "沒有用" in form.tell(F[1]), "用不到的表，說沒有用、為什麼", F[1])
say(form.fill(C / "圖.dxf", all_=True)[1]["rows"], "加 --all 就照樣對")
q = handoff_check.check(C / "圖.dxf")
say(
    [n for n, _ in q["sheets_excused"]] == ["集水分區圖", "流入工詳圖"]
    and not any("排水平面" in x or "流入工" in x or "集水分區" in x for x in q["sheets_missing"]),
    "圖上寫了為什麼沒附的，不算少，另外列出來",
    (q["sheets_missing"], q["sheets_excused"]),
)

q = handoff_check.sentences("8. 這是水溝改善，不附平面布置圖、\n   滯洪池圖、出流工。\n9. 詳 D-02；其他\n   照舊")
say(
    q == ["8. 這是水溝改善，不附平面布置圖、滯洪池圖、出流工。", "9. 詳 D-02；", "其他照舊"],
    "折成好幾行的說明，接回一句再看",
    q,
)

why = {}
for n in ("tw-base", "tw-soil-water", ""):
    os.environ.pop("CAD_DOMAIN", None)
    if n:
        os.environ["CAD_DOMAIN"] = n
    d = new()
    [text(d.modelspace(), f"M{i} 螺栓", 1, i) for i in range(6)]
    d.saveas(T / "零件一.dxf")
    q = handoff_check.check(T / "零件一.dxf")
    why[n] = q["sheets_due"], q["sheets_why"], q["sheets_missing"]
os.environ.pop("CAD_DOMAIN", None)
say(
    "沒有列該附哪些圖" in why["tw-base"][1] and "沒有人選過" in why[""][1] and why[""][2] is None,
    "沒有清單可以對，要說沒查，不能說都有",
    why,
)
say("基地排水" in why["tw-soil-water"][0], "說得出是照哪一包的清單對的", why["tw-soil-water"][0])
import number_check

os.environ["CAD_DOMAIN"] = "tw-soil-water"
q = "；".join(number_check.check(T / "零件一.dxf", None)[1].odd)
del os.environ["CAD_DOMAIN"]
say("格式列了 39 種圖" in q and "水土保持設施配置圖" in q, "選了水保，圖名不一樣也要對，缺的列出來", q[-600:])

# 寫錯的檢查表，包的檢查要抓得到
P = {
    "form": [
        {
            "name": "表",
            "part": [
                {
                    "n": "一",
                    "name": "圖",
                    "box": [{"scale": 200}, {"q": "字", "text": "("}, {"q": "量", "limit": ["沒寫過的"]}],
                }
            ],
        }
    ]
}
q = "；".join(form.faults(P))
say(
    all(w in q for w in ("少了 source", "沒寫 q", "沒寫 sheet", "寫得不對", "沒有寫在 [[limit]]")),
    "檢查表寫錯了，說得出錯在哪",
    q,
)

# 縣市的檢查表用在現成的那套基地排水：每一格都有狀態，三種「有」都附得出在哪
os.environ["CAD_DOMAIN"] = "tw-taoyuan-drainage"
F = [f for f in form.fill(R / "cases/04_site_drainage/opus56/output.dxf") if not f.get("skip")]
del os.environ["CAD_DOMAIN"]
L = [q for f in F for q in f["rows"]]
say(
    len(L) > 60
    and {q["state"] for q in L} <= set(form.STATES)
    and not [q for q in L if q["state"] == "有" and not q["say"]],
    "桃園的檢查表對得完，說「有」的都講得出在哪",
    [form.head(f) for f in F],
)


# 這張圖該用哪幾包
def ids(name, words=(), layers=(), titles=()):
    d = new()
    m = d.modelspace()
    [text(m, t, 1, i) for i, t in enumerate(words)]
    for i, l in enumerate(layers):
        l in d.layers or d.layers.add(l)
        m.add_line((0, i), (5, i), dxfattribs={"layer": l})
    [sheet(d, f"S-{i}", (5, 5), 100, t) for i, t in enumerate(titles)]
    d.saveas(T / f"{name}.dxf")
    return Reader(T / f"{name}.dxf").D.ids


got = {
    "零件": ids("零件", ("M12 螺栓", "SCALE 1:2", "材質 SS400"), ("OBJ", "DIM")),
    "滯洪": ids("滯洪", ("滯洪池", "陰井 A1", "溝底 EL.22.5"), ("0",), ("排水平面圖", "滯洪池詳圖")),
    "只有圖層": ids("只有圖層", (), ("C-DRAN", "C-TOPO")),
    "水保": ids("水保", ("沉砂池",), ("0",), ("水土保持設施配置圖",)),
    "住宅": ids("住宅", ("客廳", "臥室", "廚房"), ("A-WALL",), ("一層平面圖", "二層平面圖")),
    "空的": ids("空的", (), ("0",)),
}
has = lambda k, p: p in got[k]
say(not has("零件", "tw-site-drainage") and has("零件", "tw-base"), "機械零件圖不套排水的規定，只用共通的", got["零件"])
say(
    has("滯洪", "tw-site-drainage") and has("只有圖層", "tw-site-drainage"),
    "寫了滯洪池，或只有 C-DRAN 圖層，都認得是基地排水",
    got,
)
say(has("水保", "tw-soil-water"), "寫了水土保持設施，加上水保那一包", got["水保"])
say(
    has("住宅", "tw-architecture") and not has("住宅", "tw-site-drainage"),
    "住宅平面圖用建築那一包，不問排水",
    got["住宅"],
)

# 一行字是不是圖名
yes = ("排水平面圖", "3. 索引圖", "甲線縱斷面圖 S=1:200", "圖名：滯洪池詳圖", "A-A 剖面圖")
no = (
    "7. 沒有集水分區圖，照計算書",
    "詳 D-03 剖面圖",
    "流入工詳圖併入 D-02",
    "本圖尺寸以公尺計，高程以公尺計。",
    "見平面圖",
)
bad = [t for t in yes if not domain.title(t)] + [t for t in no if domain.title(t)]
say(not bad, "圖名和講到圖名的句子分得開", bad)

print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
