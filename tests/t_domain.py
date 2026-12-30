"""領域包：換一包，叫法、圖層、該附的圖、檢查、題目都要跟著換；沒有出處的數字不能過關。"""

import datetime, os, shutil, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp())
os.environ["CAD_DOMAINS"] = str(T / "包")
os.environ["CAD_CACHE"] = str(T / "cache")
os.environ.pop("CAD_DOMAIN", None)
sys.path.insert(0, str(R / "tools"))
import ezdxf, domain, handoff_check, number_check
from collections import Counter
from read import Reader

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def pack(name, text, py=""):
    d = T / "包" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "pack.toml").write_text(text, encoding="utf-8")
    py and (d / "checks.py").write_text(py, encoding="utf-8")
    return d / "pack.toml"


bad = {i: q for i, f in domain.available().items() if (q := domain.faults(f))}
say(
    not bad and {"tw-base", "tw-site-drainage", "tw-soil-water", "tw-architecture"} <= set(domain.available()),
    "現成的包都沒有毛病",
    bad,
)
f = pack(
    "xx-pool",
    """id = "xx-pool"
name = "游泳池"
version = "1"
checked = 2026-12-01
scope = "測試用"
needs = ["tw-base"]
words = [["救生椅", "lifeguard chair"], ["排水", "回水口"]]
mine = '^POOL'
walls = '池壁'
severe = ["會淹死人"]
checks = ["checks.py:chairs"]
detect = "泳池平面"
[[source]]
id = "rule"
name = "泳池規則"
by = "某機關"
date = "2026"
url = "https://example.com/r"
read = 2026-12-01
[[layer]]
name = "池壁"
layer = '^POOL-W'
text = '泳池'
[use]
"池壁" = "要避開"
[[sheet]]
name = "泳池剖面圖"
like = '泳池.*剖面'
source = "rule"
at = "第 3 條"
[[rule]]
say = "救生椅間距不超過 25 m"
about = "救生椅"
source = "rule"
at = "第 9 條"
[[ask]]
kind = "會淹死人"
q = "深水區有標嗎？"
answers = [["有", 0], ["沒有", 1]]
source = "rule"
at = "第 12 條"
""",
    """def chairs(S, T, count):
    L = [t[2] for t in S.txt if "救生椅" in t[3]]; count.hit("救生椅", *L); return [] if L else ["整套圖沒有救生椅"]
""",
)
say(not domain.faults(f), "自己寫一包，檢查說沒問題", domain.faults(f))
C = T / "案"
C.mkdir()
d = ezdxf.new("R2018")
d.units = 6
m = d.modelspace()
[d.layers.add(n) for n in ("POOL-WALL", "C-DRAN")]
m.add_lwpolyline([(0, 0), (25, 0), (25, 10), (0, 10)], close=True, dxfattribs={"layer": "POOL-WALL"})
m.add_text("LIFEGUARD CHAIR", height=0.3, dxfattribs={"insert": (3, 3)})
d.layouts.rename("Layout1", "P-01 平面圖")
d.saveas(C / "a.dxf")


def look():
    q = handoff_check.check(C / "a.dxf")
    b, n = number_check.check(C / "a.dxf")
    X = Reader(C / "a.dxf")
    return (
        q["domain"],
        q["sheets_missing"],
        b,
        n,
        X.find("救生椅")["total"],
        X.layers()["POOL-WALL"]["is"],
        X.D.severe,
        [a["q"] for a in X.D.asks],
    )


a = look()
say(
    a[0] == ["tw-base"] and not a[1] and a[4] == 0 and "會淹死人" not in a[6],
    "認不出是哪一種圖，只做共通的檢查，不會拿排水的規定去查，也不會亂報缺圖",
    a,
)
(C / "case.toml").write_text(
    'domains = ["xx-pool"]\nname = "某泳池"\nwords = [["救生椅", "瞭望椅"]]\n[[rule]]\nsay = "業主要求全部用白色"\nabout = "顏色"\nsource = "self"\n',
    encoding="utf-8",
)
b = look()
say(
    b[0] == ["tw-base", "xx-pool", "case:案"]
    and any("泳池剖面圖" in x and "第 3 條" in x for x in b[1])
    and b[4] == 1
    and b[5] == "池壁"
    and b[6] == ["會淹死人"]
    and b[7] == ["哪裡一看就不像你們會交的圖？", "深水區有標嗎？"],
    "放一個 case.toml 就整組換過去：缺的圖、叫法、圖層、嚴重錯、題目",
    b,
)
say(any("沒有救生椅" in x for x in b[2]), "包自己帶的檢查會跑", b[2])
D = domain.load(near=C / "a.dxf")
say(
    D.know("救生椅")[0]["from"].startswith("泳池規則")
    and D.know("顏色")[0]["say"] == "業主要求全部用白色"
    and "瞭望椅" in D.words("lifeguard chair")
    or domain.norm("瞭望椅") in D.words("lifeguard chair"),
    "查得到規定和出處；案子自己的規則也算",
)
os.environ["CAD_DOMAIN"] = "tw-soil-water"
say(
    domain.load(near=C / "a.dxf").ids[-2:] == ["tw-soil-water", "case:案"],
    "環境變數（--domain）比 case.toml 優先",
    domain.load(near=C / "a.dxf").ids,
)
del os.environ["CAD_DOMAIN"]
(C / "case.toml").unlink()
say(
    domain.fit(C / "a.dxf", ["P-01 泳池平面圖"]).ids[-1] == "xx-pool"
    and domain.fit(C / "a.dxf", ["D-01 水土保持設施配置平面圖"]).ids[-1] == "tw-soil-water"
    and domain.fit(C / "a.dxf", ["A-01"]).ids == ["tw-base"]
    and domain.fit(C / "a.dxf", ["A-01", "陰井 B2"]).ids == ["tw-base", "tw-site-drainage"],
    "沒指定的，看圖名認得出來就自動加上；只有陰井、溝這種字的，先當成排水的圖；都沒有就只用共通的",
)
say(
    domain.fit(C / "a.dxf", ["D-01 基地排水平面圖"]).picked and not domain.fit(C / "a.dxf", ["A-01"]).picked,
    "圖上的字就是預設的那一種，當作選過，該附的圖才會查；認不出來的不算",
)


def err(text):
    return "、".join(
        domain.faults(pack("bad", 'id = "bad"\nname = "x"\nversion = "1"\nchecked = 2026-12-01\nscope = "x"\n' + text))
    )


say(
    "沒有出處" in err('[[rule]]\nsay = "溝寬至少 30 cm"\n')
    and "不能只寫 self" in err('[[rule]]\nsay = "溝寬至少 30 cm"\nsource = "self"\n')
    and "沒有列在" in err('[[sheet]]\nname = "x"\nsource = "zz"\n')
    and not err('[[rule]]\nsay = "先問清楚再畫"\nsource = "self"\n'),
    "有數字沒出處的過不了關；沒有數字的做法可以",
)
say("格式不對" in err("words = [["), "寫壞了會說哪裡壞")
say("不認得的欄位" in err("wrods = []\n") and "寫法" in err("mine = '('\n"), "欄位打錯字、寫法不對都抓得到")
SRC = '[[source]]\nid = "s"\nname = "手冊"\nurl = "https://example.com"\nread = 2026-12-01\n'
say(
    "不認得「放水水」" in err('[[ask]]\nkind = "a"\nq = "b？"\nby = "放水水"\n')
    and "when 寫得不對" in err('[[ask]]\nkind = "a"\nq = "b？"\nwhen = "("\n')
    and "少了 kind" in err('[[ask]]\nq = "b？"\n')
    and not err('[[ask]]\nkind = "a"\nq = "b？"\nby = "碰撞"\nwhen = "溝|池"\nsource = "self"\n'),
    "審圖頁的題目：by 打錯、when 寫壞、少了種類都會說",
)
Q = '[[ask]]\nkind = "a"\nq = "b？"\n'
say(
    "沒寫 source" in err(Q)
    and "see 寫得不對" in err(Q + 'source = "self"\nsee = "("\n')
    and "不在 [[source]] 裡" in err(Q + 'source = "zz"\n')
    and "每一張圖都會問" in err(Q + 'source = "self"\nunless = ["地下水"]\n')
    and "每一張圖都會問" in err(Q + 'source = "self"\nwhen = "池"\nunless = "地下水"\n')
    and not err(Q + 'source = "self"\nwhen = "池"\nunless = ["地下水"]\nsee = "剖面"\n')
    and not err(Q + "open = true\n"),
    "題目要寫為什麼問；「圖上沒提到的」少了條件會每張都問，也會說",
    err(Q),
)
say(
    "「孔徑」程式用不到" in err('[pour]\nread = ["孔口 φ{孔徑}"]\n')
    and "沒有 {名字}" in err('[pour]\nread = ["孔口 φ12"]\n')
    and "要有 v" in err('[pour]\nread = ["池底 EL.{池底}"]\n[pour.assume]\n"堰係數" = { v = 1.7 }\n')
    and "會分不清" in err('[pour]\nread = ["池底 EL.{池底}"]\n[pour.same]\n"滿水位" = ["HWL"]\n"外水位" = ["H.W.L."]\n')
    and "不認得的欄位 raed" in err("[pour]\nraed = []\n")
    and not err('[pour]\nread = ["池底 EL.{池底}"]\n[pour.assume]\n"堰係數" = { v = 1.7, source = "s" }\n' + SRC),
    "放水的寫法：名字打錯、常用值沒出處、一個叫法算兩樣東西，都過不了關",
    err('[pour]\nread = ["孔口 φ{孔徑}"]\n'),
)
shutil.rmtree(T / "包/bad")
try:
    domain.load(["沒這包"])
    ok = False
except domain.Bad as e:
    ok = "沒有「沒這包」" in str(e) and "tw-base" in str(e)
say(ok, "選了不存在的包，會說有哪些可以選")
say(
    domain.load(["xx-pool"]).stale(datetime.date(2027, 12, 1))
    and not domain.load(["xx-pool"]).stale(datetime.date(2026, 12, 10)),
    "超過 180 天沒對過出處會提醒",
)
q = subprocess.run(
    [sys.executable, str(R / "cad.py"), "know", "滯洪池"], capture_output=True, text=True, env=os.environ
)
say(
    q.returncode == 0 and "出處" in q.stdout and "Ⅲ-1-20" in q.stdout,
    "指令查得到規定和頁碼",
    q.stdout[:200] + q.stderr[-200:],
)
q = domain.guess(domain.load(), "95117_小水溝", [], Counter(LINE=3))
say(q[0] == "排水" and q[2] == "高", "地形圖的官方編碼照樣認得", q)
cli = lambda *a: subprocess.run(
    [sys.executable, str(R / "cad.py"), *map(str, a)], capture_output=True, text=True, env=os.environ
)
W = T / "包/zz-test"  # 有設 CAD_DOMAINS 就建在那裡，不會寫進使用者的 work/
q = cli("domain", "new", "zz-test")
c = cli("domain", "check", "zz-test")
ok = (W / "pack.toml").is_file() and "checked = 2000-01-01" in (W / "pack.toml").read_text(encoding="utf-8")
shutil.rmtree(W, ignore_errors=True)
say(ok and not q.returncode, "從空白的開始做一包", q.stdout + q.stderr[-200:])
say(c.returncode == 1 and "沒有填" in c.stdout and "name" in c.stdout, "範本沒填完，檢查不會過", c.stdout)
q = cli("domain", "new", "我的包")
say(q.returncode == 2 and "小寫英文" in q.stderr, "代號不能用中文，會說怎麼取", q.stderr)
q = cli("domain", R / "cases/03_detention/opus56_r2/output.dxf")
say("自動加上 tw-soil-water" in q.stdout and "動手前先讀" in q.stdout, "看得出這張圖用哪幾包、為什麼", q.stdout[:300])
(C / "case.toml").write_text('domains = ["xx-pool"]\n', encoding="utf-8")
q = [
    cli("know", *w, "--domain", "tw-taoyuan-drainage")
    for w in (("應附文件是否齊全 計畫書 份數",), ("滯洪池要多深",), ("消防水箱要多大",))
]
say(
    q[0].returncode == 1
    and "接近｜計畫書至少六份" in q[0].stdout
    and "先看是不是同一件事" in q[0].stdout
    and "「滯洪池」有" in q[1].stdout
    and "接近｜" not in q[2].stdout + q[1].stdout
    and "告訴使用者缺這一條" in q[2].stdout,
    "多打了幾個字就對不上的，列最接近的；真的沒有的，還是說沒有",
    [x.stdout[-300:] for x in q],
)
q = cli("know", "救生椅", "--for", C)
say(not q.returncode and "泳池規則" in q.stdout, "查規定用的是那個案子的包，不是預設的", q.stdout + q.stderr)
q = cli("know", "救生椅")
say(q.returncode == 1 and "xx-pool" in q.stdout, "預設的包沒寫，說哪一包有寫", q.stdout)
D4 = R / "cases/04_site_drainage/opus56"
q = [cli("know", *w, "--for", D4) for w in (("字高",), ("外水位",), ("比例",), ("沒有這種東西",))]
say(
    "cad-standard.md 第" in q[0].stdout and "2.5 mm" in q[0].stdout,
    "共通畫法寫過的，不能說沒有",
    q[0].stdout + q[0].stderr,
)
say(
    "需求｜" in q[1].stdout and "21.30" in q[1].stdout and "規定｜" in q[1].stdout,
    "案子的需求給過的數字，也要一起列",
    q[1].stdout,
)
say("D-01" in q[2].stdout, "表頭有提到的，連下面幾列一起給", q[2].stdout)
say(q[3].returncode == 1 and "都沒有寫" in q[3].stdout, "真的沒有才說沒有", q[3].stdout)
q = [cli("know", *w, "--domain", "tw-soil-water") for w in (("比例",), ("縱斷面", "比例"))]
say(
    "比例不能小於 1/1200：" in q[0].stdout and "1/1000" in q[1].stdout,
    "只問比例、問某一種圖的比例，都查得到",
    [x.stdout[:300] for x in q],
)
q = [cli("know", *w, "--for", D4) for w in (("外水位", "字高"), ("沒有這種東西", "也沒有這種"))]
say(
    not q[0].returncode
    and "分開查" in q[0].stdout
    and "21.30" in q[0].stdout
    and "2.5 mm" in q[0].stdout
    and q[1].returncode == 1
    and "分開查" not in q[1].stdout,
    "一次問兩個不相干的詞，會分開各查一次；都沒有的還是說沒有",
    [x.stdout[:400] for x in q],
)

# 每一支工具都要跟著案子的包走。這一包說 POOL 開頭的是我們畫的、「更衣室」要避開
import clash_check

d = ezdxf.new("R2018")
d.units = 6
m = d.modelspace()
m.add_line((0, 0), (10, 10), dxfattribs={"layer": "POOL-PIPE"})
m.add_lwpolyline([(4, 0), (4, 9), (9, 9)], dxfattribs={"layer": "更衣室"})
d.saveas(C / "p.dxf")
f = pack(
    "xx-pool",
    (T / "包/xx-pool/pack.toml").read_text(encoding="utf-8")
    + """
[[layer]]
name = "更衣室"
layer = '更衣室'
text = '更衣'
""",
)
f.write_text(
    f.read_text(encoding="utf-8").replace(
        'severe = ["會淹死人"]', 'severe = ["會淹死人"]\n[use]\n"更衣室" = "要避開"\n', 1
    )
    if "[use]" not in f.read_text(encoding="utf-8")
    else f.read_text(encoding="utf-8").replace("[use]", '[use]\n"更衣室" = "要避開"', 1),
    encoding="utf-8",
)
b = clash_check.check(C / "p.dxf")[0]
say(len(b) == 1 and "更衣室" in b[0], "碰撞檢查照案子的包：什麼是我們畫的、什麼要避開", b)
(C / "case.toml").unlink()
say(not clash_check.check(C / "p.dxf")[0], "換回預設的包就不會這樣看")
print(f"{sum(r)}/{len(r)}")
