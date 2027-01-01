"""把圖拖到 審圖.cmd 上的人看到什麼：先講我的圖哪裡錯，一處一題，號碼跟 AutoCAD 的清單一樣；要設計的人決定的另外放。"""

import contextlib, io, json, os, re, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import acad, domain, dwg, first, index, ledger, outfit, review_page as rp, verify
from read import Reader

T = Path(tempfile.mkdtemp())
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def drop(f, how="plain"):
    """跟真的拖一樣，只是不開瀏覽器。回傳 (黑色視窗印什麼, 網頁裡的資料)。"""
    ok, t, out = rp.one((str(f), {}, how, domain.SET, False, True))
    return t, ledger.from_html(out) if ok else None


# ---- 範例：故意畫錯的那一張 ----
f = T / "我的圖/排水溝.dxf"
f.parent.mkdir()
shutil.copy(rp.SAMPLE, f)
t, d = drop(f)
V = verify.run(f)
F = [q for q in d["items"] if q["type"] == "查到"]
L = [x for x in (*V["fix"], *V["look"]) if not (x.get("aside") or x.get("design"))]
say(d["mine"] and [q["id"] for q in F] == [x["n"] for x in L] and d["items"][: len(F)] == F, "查到的排最前面，一處一題，號碼跟 check 一樣", [q["id"] for q in F])  # fmt: skip
N = {int(m[1]) for l in acad.beside(f, ".agent").read_text(encoding="ascii").splitlines() if (m := re.match(r"\((\d+) ", l))}  # fmt: skip
say({q["id"] for q in F} <= N, "AutoCAD 裡打 AIN 看到的也是同一個號碼", N)
at = " ".join(" ".join([q["q"], *q["facts"]]) for q in F)
ID = ("F1", "38B", "5A2", "1F1", "1CC", "37A", "614")
hit = [k for k in ID if any(k in q["ids"].split("、") for q in F if q.get("ids"))]
say(len(hit) == 7 and any("沒有任何視埠" in q["q"] for q in F), "故意畫錯的 10 處，沒有需求也查得到 8 處", hit)
where = lambda w: next(i for i, q in enumerate(F) if w in q["q"])
say(where("坐標寫") < where("印出來小於 2 mm"), "照著做會做錯的排在字太小前面", [q["q"][:20] for q in F])
say(all([a[0] for a in q["answers"]] == ["真的錯", "不算錯", "看不出來"] for q in F) and all(q.get("hi") for q in F if q["sheet"] is not None), "每一處都是三個答案，說得出位置的點得到")  # fmt: skip
say(all(q["q"] for q in d["items"]) and rp.plain("它們的字多大**沒有查**，要在 CAD 裡看，或跑 check --real") == "它們的字多大沒有查，要在 CAD 裡看", "拿掉指令，不會把整題都拿掉")  # fmt: skip
say(
    "cad.py" not in at and "**" not in at and "#" not in at and "物件 、" not in at and "（）" not in at,
    "不叫畫圖的人打指令，也不給他看物件編號",
    at[:300],
)
Z = [q for q in d["items"][len(F) :] if not q.get("nums")]
say(Z and all(q["who"] == first.THEM and q["whom"] for q in Z) and all(q["open"] or any(a[0].startswith("先問") for a in q["answers"]) for q in Z), "設計的題目不是他的，每一題都有「先問」", [q["q"] for q in Z if q.get("who") != first.THEM])  # fmt: skip
say(not any(q["kind"] in rp.LEAD for q in d["items"]) and not d["look"] and all("印不出來" in x or "看不到" in x for ok, x in d["checks"] if not ok), "同一件事不講兩次", [x for x in d["checks"] if not x[0]])  # fmt: skip
say(f"查到 {len(F)} 處" in t and "要設計的人決定" in t and "原圖沒有動" in t and not any(x in t for x in ("**", "--", "物件", "初審")), "黑色視窗講的處數跟網頁一樣，沒有給 agent 看的話", t)  # fmt: skip
said = {n: (rp.SAMPLE.parents[1] / n).read_text(encoding="utf-8") for n in ("README.md", "docs/繪圖員試用.md")}
key = (rp.SAMPLE.parent / "答案.txt").read_text(encoding="utf-8")
say(all(f"查到 {len(F)} 處" in t_ and "前 8 處" in t_ for t_ in said.values()) and f"第 9～{len(F)} 處" in key and [q["id"] for q in F if set(ID) & set(q.get("ids", "").split("、"))] == [1, 2, 4, 5, 6, 7, 8], "文件和答案寫的處數、號碼，跟範例真的查到的一樣", [q["q"][:30] for q in F])  # fmt: skip
own = [x for x in V["look"] if x.get("design")]
asked = "".join(f for q in d["items"][len(F) :] for f in q["facts"])
say(own and min(x["n"] for x in own) > max(q["id"] for q in F) and not N & {x["n"] for x in own} and all(x["say"].split("（#")[0].split("，")[0] in asked for x in own), "設計的事不當成他畫錯，只在要設計的人決定的那邊問一次", (own, asked[:300]))  # fmt: skip
off = {q["id"]: q for q in F if q.get("pic")}
say(set(off) == {3, 11, 12} and all(q["pic"].startswith("data:image/png;base64,") and q["cap"] for q in off.values()) and any("第 3 處是同一件事" in x for x in off[11]["facts"]), "圖紙上看不到的，給他看模型裡的樣子；同一個原因的說是同一件事", {k: q["facts"] for k, q in off.items()})  # fmt: skip
tips = [x["n"] for k in ("fix", "look") for x in V[k] if x.get("aside")]
say(
    d["aside"]
    and min(tips) > max(x["n"] for x in L)
    and not {q["id"] for q in F} & set(tips)
    and not N & set(tips)
    and f"還有 {len(d['aside'])} 件提醒" in t
    and not any("cad.py" in x or "**" in x for x in d["aside"]),
    "送件要附的、出圖設定、沒有算到的是提醒：排最後，不當成錯來問，AutoCAD 裡也不跳",
    (tips, d["aside"]),
)
t = drop(f, "each")[0]
say(t == f"排水溝.dxf　{rp.counted(d)}", "一次拖好幾張，一張一行，也講查到幾處", t)

# ---- agent 準備過的，照那一份給人看 ----
(f.parent / "排水溝_審圖.json").write_text(json.dumps({"items": [{"type": "決定", "kind": "測試", "q": "這樣可以嗎？"}]}), encoding="utf-8")  # fmt: skip
_, e = drop(f)
say(not e["mine"] and not any(q["type"] == "查到" for q in e["items"]) and any(q["kind"] == "測試" for q in e["items"]), "agent 出過題目的，拖進來還是給負責的人看的那一頁")  # fmt: skip
(f.parent / "排水溝_審圖.json").unlink()

# ---- 他複製回來的結果，agent 收得到 ----
D = drop(f)[1]
F = [q for q in D["items"] if q["type"] == "查到"]
said = {F[0]["id"]: "真的錯", F[1]["id"]: "不算錯：配置名忘了改", F[2]["id"]: "看不出來"}
back = f"【審圖回覆】{D['title']}\n檔案 {D['file']}，版本 {D['ver']}-{D['q']}\n看的人：小陳\n" + "".join(
    f"{q['id']}. {q['q']}（C-02）\n   附的說明一行\n   → {said[q['id']]}\n" for q in F if q["id"] in said
)
K = ledger.Ledger(f)
p, a = K.add(back)
k = ledger.tasks(p, a)
say([len(k[x]) for x in ("要改", "不算錯", "看不出來")] == [1, 1, 1] and k["不算錯"][0]["note"] == "配置名忘了改", "真的錯進要改的，不算錯自己一組，理由留著", k["不算錯"])  # fmt: skip
o = ledger.say(p, a) + "\n".join(ledger.after(f, p, a))
say(f"程式查到 {len(F)} 處：真的錯 1、不算錯 1、看不出來 1、沒看 {len(F) - 3}" in o and "cad.py known" in o and "設計的人" in o, "一行就看得出程式準不準，不算錯的說怎麼記下來", o[-900:])  # fmt: skip

# ---- 少了底圖 ----
g = T / "少底圖/配置.dxf"
g.parent.mkdir()
shutil.copy(R / "cases/04_site_drainage/opus56/output.dxf", g)
t, d = drop(g)
q = d["items"][0]
say(q["q"].startswith("外部參照") and all(x in q["q"] for x in ("ARCH", "B1F", "SURVEY")) and "先補這個" in t, "少了三份底圖：第一處就講，合成一句，黑色視窗也說", (q["q"], t))  # fmt: skip

# ---- 標題 ----
h = Reader(R / "cases/01_house/opus56/output.dxf", quiet=True)
say(rp.named(h) == "兩層自用住宅新建工程", "工程名稱旁邊那一格是「圖名」，不會拿它當標題", rp.named(h))

# ---- 檔名有 & 又沒有空格：檔案總管不加引號，cmd 會切斷 ----
W = r'C:\Windows\system32\cmd.exe /c ""C:\工具\審圖.cmd" %s"'
for rest, want in (
    (r"C:\圖\平面&剖面.dxf", [r"C:\圖\平面&剖面.dxf"]),
    (r'"C:\我 的\甲&乙.dwg" C:\圖\a^b.dxf', [r"C:\我 的\甲&乙.dwg", r"C:\圖\a^b.dxf"]),
    (r"C:\圖\一般.dxf", ["照舊"]),
):
    os.environ["CAD_DROP"] = W % rest
    say(rp.dragged(["照舊"]) == want, f"拖進來的檔名：{rest}", rp.dragged(["照舊"]))
os.environ["CAD_DROP"] = r'"C:\Windows\system32\cmd.exe" '
say(rp.dragged(["照舊"]) == ["照舊"], "自己開的視窗裡打的，照舊")
rp.input = lambda *a: "  "
say(rp.ask() == [str(rp.SAMPLE)] and rp.SAMPLE.is_file(), "雙擊後直接按 Enter，用附的範例")


# ---- 單位認錯：在黑色視窗打對的那一個，重做，記在圖旁邊 ----
u = T / "單位/排水溝.dxf"
u.parent.mkdir()
raw = rp.SAMPLE.read_bytes()
u.write_bytes(re.sub(rb"(\$INSUNITS\r?\n\s*70\r?\n\s*)6", rb"\g<1>4", raw, count=1))
t, d = drop(u)
say(d["read_as"] == "單位照公尺看（檔案寫的是公釐）" and d["read_as"] in t, "照什麼單位看的，網頁和黑色視窗都說；跟檔案寫的不一樣也說", d["read_as"])  # fmt: skip
ran, keys, talk = [], iter(["9", "2"]), io.StringIO()
rp.subprocess = type("假的", (), {"run": staticmethod(lambda c, **k: ran.append(c) or type("", (), {"returncode": 0}))})
rp.input = lambda *a: next(keys)
with contextlib.redirect_stdout(talk):
    c = rp.bye(u)
say(c == 0 and "看不懂「9」" in talk.getvalue() and "照公分再做一次" in talk.getvalue() and ran and ran[0][-2:] == ["--open", str(u)], "打錯會再問，打對就重做", (talk.getvalue(), ran))  # fmt: skip
t, d = drop(u)
say(Reader(u, quiet=True).m["unit"] == "公分" and d["read_as"] == "單位照公分看" and index.unit_told(u.with_name("別張.dxf")) == "", "下次不用再說，只管這一張", (d["read_as"], t[:300]))  # fmt: skip


def gone(*a):
    raise EOFError


rp.input, ran[:] = gone, []
with contextlib.redirect_stdout(io.StringIO()):
    say(rp.bye(u) == 0 and not ran, "沒有人在鍵盤前面，不會卡住")
del os.environ["CAD_DROP"]
rp.input = lambda *a: 1 / 0
say(rp.bye(u) == 0 and rp.bye() == 0, "agent 用指令跑的不問，免得卡住")

# ---- 給錯東西的 ----
from comments import dropped  # noqa: E402

e = io.StringIO()
with contextlib.redirect_stderr(e):
    c = dropped([], [T / "平面圖.pdf"]), dropped([], [T / "意見.docx"]), dropped([f, g], [T / "意見.docx"])
E = e.getvalue().splitlines()
say(c == (2, 2, 2) and E[0].startswith("PDF 看不了，圖要 DXF 或 DWG") and E[1].startswith("審查意見要跟圖一起拖") and E[2].startswith("一次一張圖"), "只拖 PDF、只拖紀錄、拖太多張：各說各的", E)  # fmt: skip
x = T / "壞的.dwg"
x.write_bytes(b"not a drawing")
t = rp.one((str(x), {}, "plain", domain.SET, False, True))
say(not t[0] and "另存一份再試" in t[1], "壞掉的檔：說怎麼辦", t[1])
g = T / "沒有轉檔程式.dwg"
g.write_bytes(
    (R / "cases/04_site_drainage/opus56/base_survey.dwg").read_bytes() + os.urandom(8)
)  # 轉過的會留著，不一樣才會重轉
old = outfit.sdk, outfit.runtime, dwg.built
outfit.sdk, outfit.runtime, dwg.built = lambda: None, lambda: (None, None), lambda: False
t = rp.one((str(g), {}, "plain", domain.SET, False, True))
outfit.sdk, outfit.runtime, dwg.built = old
say(
    not t[0] and "雙擊「安裝" in t[1] and "另存成 DXF" in t[1] and "cad.py" not in t[1],
    "讀 DWG 的程式沒裝好：叫他雙擊，不叫他打指令",
    t[1],
)

# ---- git 沒有裝成功：看圖、查錯用不到它。講給 agent 聽的（指令、設定檔）一句都不給他看 ----
b = T / "沒有git/現況.dxf"
b.parent.mkdir()
shutil.copy(R / "cases/04_site_drainage/opus56/base_survey.dxf", b)
real, shutil.which = shutil.which, lambda n, *a, **k: None if n == "git" else real(n, *a, **k)
t, d = drop(b)
shutil.which = real
say(d and d["mine"] and "WinError" not in t, "沒有 git 也做得出審圖頁", t)


def words(x):
    return (
        [x]
        if isinstance(x, str)
        else [w for v in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else ()) for w in words(v)]
    )


odd = [w[:200] for w in [t, *words([d["items"], d["aside"], d["checks"], d["look"]])] if re.search(rp.TECH, w)]
say("放水沒有跑" in t and not odd, "黑色視窗和網頁都不叫他打指令、改設定檔", odd or t)

m = T / "一批"
m.mkdir()
shutil.copy(x, m / "壞的.dwg")
shutil.copy(rp.SAMPLE, m / "好的.dxf")
real, rp.page_of = rp.page_of, lambda p: 1 / 0 if p.stem == "好的" else real(p)
q = rp.each((str(m / "好的.dxf"), {}, "each", domain.SET, False, True))
rp.page_of = real
say(isinstance(q[0], ZeroDivisionError) and "程式自己出錯了" in q[1] and "page_of" in "".join(q[0].__notes__), "一批裡有一張讓程式出錯：不連累別張，錯在哪裡留著最後報", q)  # fmt: skip
o, e = io.StringIO(), io.StringIO()
import webbrowser  # noqa: E402

shown = []
webbrowser.open = shown.append
with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
    c = rp.main(["--open", str(m)])
say(c == 1 and "好的.dxf　查到" in o.getvalue() and "另存一份再試" in e.getvalue() and len(shown) == 1, "一批裡有一張壞檔：別張照做，壞的那張說怎麼辦", (c, o.getvalue()[:200], e.getvalue()[:200], shown))  # fmt: skip

print(f"{sum(r)}/{len(r)}")
