"""一次跑完的檢查：要改、看一下、過了分得開；已知不改要寫理由，內容一變就失效；檢查自己壞掉也要說，不能當成沒事。"""

import contextlib, io, json, sys, tempfile, ezdxf
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import clash_check, verify as V, xrefs
from kit import Drawing

T = Path(tempfile.mkdtemp()).resolve()
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


D = Drawing("測試工程", unit="公尺", date="2026-12-28")
s = D.sheet("D-01", "平面圖", "1:100")
v = D.view(s, (12, 60, 300, 200), (15, 10), 100, "平面")
D.box(4, 4, 19, 12, "C-STRC")
v.note("溝底 EL.99.00", (12, 8))
v.chain([4, 19], 4, 2.6)
D.save(T / "a.dxf")
(T / "需求").mkdir()
(T / "需求/需求.md").write_text("溝底 EL.99.00\n", encoding="utf-8")
say_ = lambda k, r: [x["say"] for x in r[k]]
a = V.run(T / "a.dxf")
say(
    a["pass"] and Path(a["need"]).name == "需求" and a["ok"] and not [x for x in a["fix"]],
    "好的圖過得了，需求資料夾自己找得到",
    a["fix"],
)


def spoil(d):
    m = d.modelspace()
    q = m.query("DIMENSION")[0]
    q.dxf.text = "3.21"
    m.add_text("疊在上面", height=0.3, dxfattribs={"layer": "G-TEXT", "insert": (12.2, 8.1)})
    m.add_text("另一行疊著", height=0.3, dxfattribs={"layer": "G-TEXT", "insert": (12.3, 8.15)})


d = ezdxf.readfile(T / "a.dxf")
spoil(d)
d.saveas(T / "b.dxf")
b = V.run(T / "b.dxf")
n = [x["n"] for x in (*b["fix"], *b["look"])]
say(
    not b["pass"] and len(b["fix"]) >= 2 and n == list(range(1, len(n) + 1)),
    "尺寸手打、字疊在一起：都列在要改，編號連續",
    b["fix"],
)


def bad(*k):
    try:
        V.accept(*k)
        return False
    except ValueError:
        return True


say(bad(T / "b.dxf", [1], "好") and bad(T / "b.dxf", [99], "沒有這一項的編號"), "不改要寫清楚理由，編號要存在")
was = b["fix"][0]["say"]
V.accept(T / "b.dxf", [1], "測試：看過了，故意留著")
c = V.run(T / "b.dxf")
say(
    was in say_("known", c)
    and was not in say_("fix", c)
    and len(c["fix"]) == len(b["fix"]) - 1
    and "故意留著" in V.say(c, True),
    "記下已知不改：不再列在要改，理由看得到",
    c["known"],
)
# 照著同一份清單一項一項記：號碼要是往前補，第二個以後的理由全部會記到別項去，真的錯就被蓋掉了
L = {x["n"]: x["say"] for x in (*b["fix"], *b["look"])}
more = list(L)[1:4]
for n in more:
    V.accept(T / "b.dxf", [n], f"測試：第 {n} 項的理由")
c = V.run(T / "b.dxf")
want = {L[1]: "測試：看過了，故意留著"} | {L[n]: f"測試：第 {n} 項的理由" for n in more}
say(
    len(more) == 3
    and {x["say"]: x["why"] for x in c["known"]} == want
    and {x["n"]: x["say"] for k in ("fix", "look", "known") for x in c[k]} == L,
    "一項一項記，每個理由都記在清單上的那一項，號碼不會變",
    (L, c["known"]),
)
o = io.StringIO()
with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
    code = [V.main_known([str(T / "b.dxf"), *k]) for k in (["2", "--undo"], [], ["2", "--undo"])]
c = V.run(T / "b.dxf")
say(
    code == [0, 0, 2]
    and "拿掉了，第 2 項重新列出來：" + L[2] in o.getvalue()
    and "第 3 項的理由" in o.getvalue()
    and "沒有記過" in o.getvalue()
    and {x["n"] for x in c["known"]} == {1, *more[1:]}
    and L[2] in {x["say"] for k in ("fix", "look") for x in c[k]},
    "記錯了拿得掉，看得到記過哪幾項",
    (code, o.getvalue()),
)
[V.forget(T / "b.dxf", [n]) for n in more[1:]]
d = ezdxf.readfile(T / "b.dxf")
m = d.modelspace()
m.add_text("再疊一行", height=0.3, dxfattribs={"layer": "G-TEXT", "insert": (12.25, 8.12)})
[setattr(q.dxf, "text", "6.54") for q in m.query("DIMENSION")]
d.saveas(T / "b.dxf")
e = V.run(T / "b.dxf")
say(
    not e["known"] and len(e["fix"]) >= len(b["fix"]),
    "那一項的內容變了：理由失效，重新列在要改",
    (e["known"], e["fix"]),
)
real = clash_check.check


def boom(*a, **k):
    raise RuntimeError("壞掉了")


clash_check.check = boom
x = V.one(("clash", str(T / "a.dxf"), None, None))[0]
clash_check.check = real
say(
    x and x[0][0] is False and "等於沒查" in x[0][1] and "壞掉了" in x[0][1],
    "檢查程式自己壞掉：算沒過，說這一種沒查",
    x,
)
o = io.StringIO()
with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
    code = V.main([str(T / "a.dxf"), "--json"]), V.main([str(T / "b.dxf")]), V.main([str(T / "沒有.dxf")])
say(
    code == (0, 1, 2) and json.loads(o.getvalue().splitlines()[0])["pass"] is True,
    "結束碼：過了 0、要改 1、找不到檔 2",
    code,
)
h = ezdxf.readfile(T / "a.dxf")
xrefs.attach(h, "ARCH", "base_arch.dwg")
(T / "圖").mkdir()
h.saveas(T / "圖/c.dxf")
c = V.run(T / "圖/c.dxf")
say(
    any("ARCH" in x and "請給圖的人傳來" in x for x in say_("fix", c))
    and any("撞到它們**沒有查**" in x for x in say_("fix", c))
    and len(c["ok"]) > 5
    and not c["pass"],
    "底圖不在旁邊：說沒查到什麼、算沒過，其他的照查",
    (c["fix"], len(c["ok"])),
)
(T / "圖/建築").mkdir()
(T / "圖/建築/BASE_ARCH.dwg").write_bytes(b"")
say(
    any("建築/BASE_ARCH.dwg 同名" in x for x in say_("fix", V.run(T / "圖/c.dxf"))),
    "同名的底圖放在別的資料夾：說在哪裡",
)
O = Path(tempfile.mkdtemp())
(O / "c.dxf").write_bytes((T / "圖/c.dxf").read_bytes())
q = V.versus(O / "c.dxf", T / "圖/c.dxf")
say(not q["worse"] and not q["better"], "底圖本來就讀不到：換個字不能說成新的毛病", q)
# 字改了、線沒有動：原本對得起來的標高現在對不上，當場就要講；改不相干的字不吭聲
import shutil

C = R / "cases/04_site_drainage/opus56"
(T / "連動").mkdir()
[shutil.copy(C / k, T / "連動") for k in ("output.dxf", "base_arch.dxf", "base_b1.dxf", "base_survey.dxf")]
raw = (C / "output.dxf").read_text(encoding="utf-8")
ask = lambda a, b: (
    (T / "連動/改.dxf").write_text(raw.replace(a, b), encoding="utf-8"),
    V.versus(T / "連動/output.dxf", T / "連動/改.dxf")["slip"],
)[1]
q = ask("溝底 EL.22.72", "溝底 EL.22.62")
say(
    q and all("22.62" in x and "標高" in x for x in q) and sum("箭頭指的地方量起來是 22.72" in x for x in q) > 1,
    "標高改了、畫的位置沒動：說現在對不上，量得出來的說是多少",
    q,
)
r_ = {"file": "a", "since": 1, "worse": [], "better": [], "still": [], "slip": q, "had": 3, "sec": 1}
say(
    f"改之前對得起來、現在對不上的 {len(q)} 個" in V.say_since(r_).splitlines()[0]
    and "對不上" not in V.say_since(r_ | {"slip": []}),
    "第一行就要說有幾個對不上，不能只說「多了 0 個毛病」",
    V.say_since(r_),
)
q = ask("喬木 ⌀3 m", "喬木 ⌀4 m") + ask("覆土", "填土")
say(not q, "改不相干的字：不說有數字對不上", q)
U = Path(tempfile.mkdtemp()) / "甲" / "乙"
U.mkdir(parents=True)
(U / "a.dxf").write_bytes((T / "a.dxf").read_bytes())
say("沒有找到需求資料夾" in V.say(V.run(U / "a.dxf")), "旁邊沒有需求資料夾：講清楚沒有對過")
b = "「該附的圖」沒有查" in V.say(V.run(U / "a.dxf"))
(U / "case.toml").write_text('domains = ["tw-site-drainage"]\n', encoding="utf-8")
c = V.run(U / "a.dxf")
say(
    b and "「該附的圖」沒有查" not in V.say(c) and any("該附的圖" in x for x in say_("look", c)),
    "沒有人選過領域包：講清楚「該附的圖」沒有查；選了就真的查",
    (b, say_("look", c)),
)

# ---- 整個案子一起查 ----
W = Path(tempfile.mkdtemp()).resolve() / "案子"
(W / "需求").mkdir(parents=True)
(W / "交付").mkdir()
(W / "case.toml").write_text('name = "試"\n', encoding="utf-8")


def pit(f, *lines):
    d = ezdxf.new("R2018", setup=True)
    d.units = 6
    [d.modelspace().add_mtext(t, dxfattribs={"char_height": 0.3, "insert": (0, 5 * i)}) for i, t in enumerate(lines)]
    d.saveas(W / f)


pit("平面.dxf", "陰井 B1\\P溝底 EL.22.85", "陰井 B2\\P溝底 EL.22.72")
pit("縱斷面.dxf", "陰井 B1\\P溝底 EL.22.85", "陰井 B2\\P溝底 EL.22.70")
pit("需求/原檔.dxf", "陰井 B1\\P溝底 EL.11.11")
pit("交付/舊的.dxf", "陰井 B1\\P溝底 EL.11.12")
w = V.whole(W)
t = V.say_whole(w)
say(
    [Path(x["file"]).name for x in w["files"]] == ["平面.dxf", "縱斷面.dxf"],
    "只查我們畫的，對方的原檔和交出去的不算",
    [x["file"] for x in w["files"]],
)
say(
    w["shared"] == 2
    and len(w["across"]) == 1
    and all(x in w["across"][0] for x in ("B2", "22.72", "22.70", "平面.dxf", "縱斷面.dxf")),
    "同一個陰井，兩個檔寫的高程不一樣：說是哪兩個檔、各寫多少",
    (w["shared"], w["across"]),
)
(W / "壞的.dxf").write_bytes((W / "平面.dxf").read_bytes()[:9000])
w = V.whole(W)
say(
    not w["pass"]
    and sum("error" in x for x in w["files"]) == 1
    and len(w["files"]) == 3
    and "讀不了" in V.say_whole(w),
    "有一個檔壞了：說哪一個，其他照查",
    V.say_whole(w)[:500],
)
# 大圖有上千項時，一種只列前 40 項，要說還有幾項；--all 才全部列
many = {
    "file": "大.dxf",
    "sec": 1,
    "need": "x",
    "known": [],
    "ok": [],
    "water": {},
    "sheets": "",
    "fix": [{"n": i, "say": f"第 {i} 個"} for i in range(1, 101)],
    "look": [{"n": 101, "say": "一個"}],
}
a, b = V.say(many).split("\n"), V.say(many, True).split("\n")
say(
    len(a) == 1 + 40 + 1 + 1
    and "還有 60 項沒列出來" in a[41]
    and "要改 100 項" in a[0]
    and "101 看一下" in a[42]
    and len(b) == 102,
    "項目太多時只列前 40 項，說還有幾項",
    a[40:],
)
print(f"{sum(r)}/{len(r)}")
