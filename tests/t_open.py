"""模型會越來越強，工具不能綁住它：程式讀錯、讀不到、沒想到的地方，模型都要能自己補上，而且補了什麼看得出來。
少一條路，就是有一種情況只能照程式的錯做下去。做法可以換，這裡守的是「換了以後照樣驗得過、留得下紀錄」。"""

import json, os, re, shutil, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp())
os.environ.setdefault("CAD_CACHE", str(T / "cache"))
os.environ.pop("CAD_DOMAIN", None)
sys.path.insert(0, str(R / "tools"))
import ezdxf

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def cad(*a, stdin=None):
    p = subprocess.run([sys.executable, str(R / "cad.py"), *map(str, a)], capture_output=True, text=True, input=stdin)
    return p.returncode, p.stdout + p.stderr


def case(name, toml="", src=R / "cases/04_site_drainage/opus56"):
    d = T / name
    d.mkdir()
    shutil.copy(src / "output.dxf", d)
    for f in src.glob("base_*.d*"):
        shutil.copy(f, d)
    (d / "case.toml").write_text(f'title = "{name}"\n' + toml, encoding="utf-8")
    return d / "output.dxf"


# ---- 程式看錯單位 ----
d = ezdxf.new("R2018", setup=True)
d.header["$INSUNITS"] = 6  # 檔案寫公尺，其實是公釐
m = d.modelspace()
m.add_lwpolyline([(0, 0), (800, 0), (800, 600), (0, 600)], close=True)
m.add_text("BRACKET", height=20).set_placement((100, 100))
(T / "件").mkdir()
f = T / "件/圖.dxf"
d.saveas(f)
o = [cad("measure", f, "0,0", "800,0")[1], cad("--unit", "公釐", "measure", f, "0,0", "800,0")[1]]
say("800 m" in o[0] and "0.8 m" in o[1], "單位看錯了，加 --unit 就照指定的量", o)
(T / "件/case.toml").write_text('[units]\n"*.dxf" = "公釐"\n', encoding="utf-8")
c, o = cad("map", f)
say("單位照指定的：公釐" in o and "檔案寫的是公尺" in o, "寫在 case.toml 以後都照它，也講得出原本是什麼", o[:300])
import handoff_check, number_check

say(number_check.Sheet(f).k == 1000 and handoff_check.sized(f).said == 6, "檢查和審圖頁用的是同一個單位")
c, o = cad("--unit", "丈", "map", f)
say(c == 2 and "公釐" in o, "不認得的單位要說，不能默默照舊的算", o)

# ---- 圖框沒認到 ----
(T / "框").mkdir()
f = T / "框/圖.dxf"
d = ezdxf.new("R2018", setup=True)
m = d.modelspace()
for x in (0, 430):  # 兩張 A3 貼著排，圖框只畫四個角，程式看不出來
    for a, b, p, q in ((0, 0, 30, 20), (420, 0, 390, 20), (420, 297, 390, 277), (0, 297, 30, 277)):
        m.add_lwpolyline([(x + p, b), (x + a, b), (x + a, q)])
    [m.add_line((x + 40 + 9 * i, 60), (x + 60 + 9 * i, 200)) for i in range(30)]
    for i, w in enumerate(("圖名", "圖號", "設計", "審核")):
        m.add_text(w, height=4).set_placement((x + 300, 15 + 8 * i))
m.add_line((20, 150), (830, 150))
m.add_text("說明", height=4).set_placement((60, 215))  # 在下面自己框的那一張旁邊，程式會想收進來
[m.add_line((60, 210 + i), (200, 210 + i)) for i in range(12)]
d.saveas(f)
c, o = cad("map", f)
say("看起來有 2 張圖" in o and "[frames]" in o, "圖框認不全要講，也講怎麼補", o[-400:])
(T / "框/case.toml").write_text('[frames]\n"*.dxf" = [[0, 0, 420, 297], [430, 0, 850, 297]]\n', encoding="utf-8")
c, o = cad("map", f)
say(
    "有 2 張圖" in o and "看起來有 2 張圖" not in o and o.count("像 A3 1:1") == 2,
    "框寫在 case.toml，就照寫的切",
    o[-600:],
)
(T / "框/case.toml").write_text('[frames]\n"*.dxf" = [[0, 0, 420, 205], [430, 0, 850, 297]]\n', encoding="utf-8")


def boxes():  # map 說模型空間切成哪幾塊
    M = json.JSONDecoder().raw_decode(cad("map", f, "--json")[1])[0]
    return [[round(v) for v in x["box"]] for x in M["sheets"] if x["name"].startswith("第")]


say(boxes() == [[0, 0, 420, 205], [430, 0, 850, 297]], "長寬不像紙的，也照寫的切，不會自己改大", boxes())
d.layout("Layout1").add_viewport((200, 150), (400, 250), (425, 150), 500)
d.saveas(f)
say(len(boxes()) == 2, "圖紙上有視埠照到模型的圖，寫的框照樣算", boxes())
(T / "框/case.toml").write_text('[frames]\n"*.dxf" = [[420, 0, 0, 297]]\n', encoding="utf-8")
c, o = cad("map", f)
say(c == 2 and "左要比右小" in o, "框寫反了要說", o[-300:])

# ---- 程式讀不到數字，或讀錯 ----
f = case("指定", '[pour.set]\n"孔口直徑" = 0.10\n')
c, o = cad("pour", f)
say("孔口直徑 φ10 cm（圖上寫 φ12 cm）" in o, "指定的數字拿來算，也要講出來不是圖上寫的", o[:200])
c, o = cad("review", f)
h = (f.parent / "review.html").read_text(encoding="utf-8") if (f.parent / "review.html").exists() else ""
say("放水用了指定的數字" in o and h, "審圖的人看得到哪個數字是指定的", o[-300:])

# ---- 規定不一樣 ----
f = case(
    "規定", '[[limit]]\nname = "最小滯洪量"\ntest = "體積 >= 0.03 * 基地面積"\nsource = "self"\nat = "業主的要求"\n'
)
c, o = cad("pour", f)
say("最小滯洪量：至少 75.6" in o, "案子自己的規定蓋得過領域包的", re.findall("最小滯洪量.*", o)[:2])
import domain

D = domain.load(near=f)
say(
    "這個案子自己定的" in D.cite(next(x for x in D.limits if x["name"] == "最小滯洪量")),
    "看得出來是案子自己定的，不是官方的",
)
c, o = cad("--domain", "tw-architecture", "domain", f)
say("建築" in o, "專業認錯了，加 --domain 就換")

# ---- 模型自己寫檢查 ----
f = case("自查", 'checks = ["mine.py:areas"]\n')
(f.parent / "mine.py").write_text(
    '''def areas(S, T, count):
    """模型自己想到的檢查：每次 check 都會重跑，不是講過就算。"""
    L = [t for t in S.txt if "GL" in t[3]]
    count.hit("自己查的", *[t[2] for t in L])
    return ["模型自己查到的：試一條"] if L else []
''',
    encoding="utf-8",
)
c, o = cad("check", f)
say("模型自己查到的：試一條" in o, "模型自己寫的檢查，跟內建的一起跑、一起報", o[-400:])

# ---- 程式沒想到的題目 ----
f = case("題目")
(f.parent / "review.json").write_text(
    json.dumps(
        {
            "items": [
                {
                    "type": "決定",
                    "kind": "模型看出來的",
                    "q": "施工時機具進得去嗎？",
                    "sheet": "D-01",
                    "options": [["可以", 0], ["不行", 1]],
                }
            ]
        },
        ensure_ascii=False,
    ),
    encoding="utf-8",
)
c, o = cad("review", f)
h = (f.parent / "review.html").read_text(encoding="utf-8") if (f.parent / "review.html").exists() else ""
say(c in (0, 1) and h and "找不到" not in o, "圖上沒有字可以引的事，也能出成題目", o[-400:])

# ---- 現成的查法不夠用 ----
c, o = cad("sql", f, "select kind, count(*) n from obj group by 1 order by 2 desc", "--json")
say(c == 0 and "LINE" in o, "圖裡全部的東西都能自己寫 SQL 查", o[:200])
c, o = cad("sql", f, "delete from obj")
say(c != 0, "查的時候改不到東西", o[:200])

# ---- 現成的改法不夠用 ----
py = """
for i in range(3):
    msp.add_circle((10 + i, 10), 0.2, dxfattribs={"layer": "0"})
h = msp.add_hatch(color=8); h.paths.add_polyline_path([(0, 0), (1, 0), (1, 1)], is_closed=True)
doc.layers.add("X-NEW")
"""
f = case("自由改")
c, o = cad("edit", f, "-", "-m", "模型自己寫的改法", "--fast", stdin=py)
say(
    c in (0, 1) and "加 4" in o and "改 0" in o,
    "改圖收的是一般的 Python 和 ezdxf，不是只有那幾招；加了什麼照樣列得出來",
    o[:400],
)
c, o = cad("prove", f.parent)
say("別的都沒動" in o or "沒動" in o, "用自己的改法，照樣證明得了別的沒動", o[:300])

# ---- 不用我們的零件畫 ----
d = ezdxf.new("R2018", setup=True)
d.header["$INSUNITS"] = 6
m = d.modelspace()
m.add_lwpolyline([(0, 0), (30, 0), (30, 20), (0, 20)], close=True)
m.add_text("平面圖", height=0.5).set_placement((1, 1))
(T / "自己畫").mkdir()
d.saveas(T / "自己畫/圖.dxf")
c, o = cad("check", T / "自己畫/圖.dxf")
say(c in (0, 1) and "Traceback" not in o, "不用零件庫畫的圖，檢查一樣能跑", o[-300:])

# ---- 規則寫給它看的時候，分得出哪些能換 ----
t = "".join((R / f).read_text(encoding="utf-8") for f in ("AGENTS.md", "docs/agent/補正.md"))
say("不能變" in t and "可以換" in t and "「補正」" in t, "規則講清楚哪些不能變、哪些做法可以換，看錯了去哪裡補")
L = [
    f"{p.name}:{i}"
    for p in (R / "tools").glob("*.py")
    for i, l in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
    if re.search(r"claude-(?:opus|sonnet|haiku|fable)-\d|gpt-\d", l)
    and not l.startswith("MODELS = ")
    and '"""' not in l
]
say(not L, "用哪個模型只寫在一個地方", L)
import run_draw

say(
    [run_draw.nick(m) for m in ("claude-opus-5-6", "gpt-6.3-astra", "claude-opus-7", "gpt-8", "某家/新模型-9")]
    == ["opus56", "gpt63", "opus7", "gpt8", "某家新模型9"],
    "還沒出的模型也叫得動，不用先登記",
)
t = (R / "docs/能力等級.md").read_text(encoding="utf-8")
say("換模型就重考" in t, "審核標準裡有換模型就重考的辦法")

print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
