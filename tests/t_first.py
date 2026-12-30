"""先初審、人只看關鍵的，和「審圖→說要改→改→再審」整圈：說要改的不會不見，看不出來的會再問，決定寫得回圖上，沒根據的建議擋得住。"""

import contextlib, io, json, os, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="first_"))
os.environ["CAD_CACHE"] = str(T / "cache")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ezdxf
import first, ledger, marks, number_check, turn, undecided, vault
import review_page as rp

good = n = 0


def t(name, ok, more=""):
    global good, n
    n, good = n + 1, good + bool(ok)
    if not ok:
        print("錯 ", name, str(more)[:700])


def run(fn, *a):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        c = fn([str(x) for x in a])
    return c, o.getvalue() + e.getvalue()


# ---- 題目自己寫了選項的，做成按鈕 ----
A = lambda q, w="": [a[0] + "*" * a[1] for a in first.answers({"q": q, "whom": w})]
for q, want in (
    (
        "會穿過變壓器。變壓器要移，還是溝要繞到它東側（多兩處轉角陰井）？",
        ["變壓器要移*", "溝要繞到它東側（多兩處轉角陰井）*", "照圖上這樣", "看不出來"],
    ),
    ("要不要在出口加逆止閥？（標在 D-02）", ["要，在出口加逆止閥*", "不用", "看不出來"]),
    ("要不要做擋土或截水，沒有資料。", ["要，做擋土或截水*", "不用", "看不出來"]),
    ("要不要逆止、濾料，或提高位置？", ["要，逆止、濾料，或提高位置*", "不用", "看不出來"]),
    ("請確認係數，或改用薄鋼板開孔。", ["照圖上這樣", "改用薄鋼板開孔*", "看不出來"]),
    ("外水位高的時候，要用 21.30，還是 21.50？", ["用 21.30*", "21.50*", "照圖上這樣", "看不出來"]),
    ("建築圖跟測量圖差 30 cm，請確認哪一份對。", ["照圖上這樣", "要改*", "看不出來"]),
    ("設計是否符合規定，請確認。", ["照圖上這樣", "要改*", "看不出來"]),
    ("覆土夠不夠，不知道。", ["照圖上這樣", "要改*", "看不出來"]),
):
    t(f"選項：{q[-18:]}", A(q) == want, A(q))
t("要問人的，多一個「先問」", A("請建築師移位。", "建築師") == ["照圖上這樣", "要改*", "先問建築師", "看不出來"])
for q, want in (
    ("最小間距沒有給，要問自來水單位，並先試挖確認高程。", "自來水單位"),
    ("6 棵喬木種在滯洪池正上方。請建築師移位。", "建築師"),
    ("二樓窗台高 900，是否要加防墜設施請建築師確認。", "建築師"),
    ("要跟誰申請、能不能接這裡，請確認。", "主管機關"),
    ("建築師的圖沒有寫覆土，請確認。", ""),
    ("會穿過自來水公司的管線，要不要繞開？", ""),
):
    t(f"去問誰：{q[-16:]}", first.whom({"q": q}) == want, first.whom({"q": q}))


# ---- 初審：沒有根據、對不起來的擋得住 ----
def ask(**k):
    return ({"type": "決定", "kind": "圖上待決定的", "q": "要不要加攔污柵？", "answers": first.PLAIN, **k}, 0, None, ())


def judge(a, it=None, more=()):
    """一題的初審 → (誰要看, 印了什麼, 這一題)。圖上只有「φ12 cm」；算式用真的重算。"""
    q = ask(**(it or {}))
    k = first.ident(q[0])
    L = [(f"{i}.json", {"by": f"甲{i}", "answers": {k: x}, **m}) for i, (x, m) in enumerate([(a, {}), *more])]
    say = first.apply([q], L, lambda c: c == "φ12 cm", lambda f, s: ledger.quote(T, f, s), ledger.compute, rp.PLAIN)
    return q[0]["who"], "；".join(say), q[0]


fine = {"who": "照建議", "pick": "不用", "why": "口徑夠大"}
w, s, q = judge(fine | {"cite": ["φ12 cm"]})
t("有根據、不用改圖的：照建議", w == "照建議" and q["first"]["pick"] == "不用" and not s, (w, s))
for name, a, it, why in (
    ("沒有根據", fine, None, "沒有附根據"),
    ("引用的字圖上沒有", fine | {"cite": ["φ15 cm"]}, None, "圖上沒有「φ15 cm」"),
    ("算式算錯", fine | {"calc": ["面積：2*3 = 7 m²"]}, None, "重算是 6"),
    ("需求裡沒有那句話", fine | {"from": [["沒有.md", "x"]]}, None, "不算"),
    ("建議要改圖", fine | {"pick": "要，加攔污柵", "cite": ["φ12 cm"]}, None, "建議要改圖"),
    ("沒決定不能往下做的", fine | {"cite": ["φ12 cm"]}, {"stop": True}, "一定要人看"),
    ("選了沒有的答案", fine | {"pick": "隨便", "cite": ["φ12 cm"]}, None, "沒有「隨便」這個答案"),
    ("他說看不出來", fine | {"pick": "看不出來", "cite": ["φ12 cm"]}, None, "沒有寫建議"),
):
    w, s, q = judge(a, it)
    t(f"擋住：{name}", w == "你" and why in s, (w, s))
ok_ = fine | {"cite": ["φ12 cm"]}
w, s, q = judge(ok_, more=[(ok_ | {"pick": "要，加攔污柵", "why": "會塞"}, {})])
t("兩份初審說的不一樣：給人看，兩邊的說法都列", w == "你" and len(q["first"]["split"]) == 2, (w, q["first"]))
w, s, q = judge(ok_, more=[(ok_, {})])
t("兩份說的一樣：照建議", w == "照建議" and "split" not in q["first"], w)
(T / "需求.md").write_text("孔口前面要有攔污柵。", encoding="utf-8")
FIXED = {"who": "先改", "pick": "要，加攔污柵", "why": "需求寫了", "from": [["需求.md", "孔口前面要有攔污柵"]]}
w, s, q = judge(FIXED)
t("畫錯的（附需求原文）：說先不要送，先改好", q.get("fix") and "先不要送給他" in s and "要，加攔污柵" in s, (w, s))
for name, a, why in (
    ("沒有附需求原文", {**FIXED, "from": []}, "沒有附需求的原文"),
    ("選的答案不用改圖", {**FIXED, "pick": "不用"}, "選的答案不用改圖"),
):
    w, s, q = judge(a)
    t(f"說是畫錯但{name}：不算，給人看", w == "你" and not q.get("fix") and why in s, (w, s))
w, s, q = judge(ok_, {"w": [1]})
t("放水的題目改給人看，會說為什麼", w == "你" and "跟著水一起看" in s, (w, s))
Q = [ask(q=f"第{x}件，請確認。") for x in "甲乙丙"]
K3 = [first.ident(q[0]) for q in Q]
more = [{"q": "清單沒問到的", "sheet": "D-03", "who": "你", "why": "x"}]
L = [("a.json", {"answers": {K3[2]: {"who": "你"}, K3[0]: {"who": "你"}}, "more": more})]
Q.append(ask(**first.found(L)[0][1]))
first.apply(Q, L, lambda c: True, None, None, rp.PLAIN)
got = [q[0]["q"] for q in sorted(Q, key=lambda q: q[0]["rank"])]
t(
    "照初審寫的順序排，自己加的最前面",
    got == ["清單沒問到的", "第丙件，請確認。", "第甲件，請確認。", "第乙件，請確認。"],
    got,
)
(T / "外面").mkdir()
try:
    no = ledger.quote(T / "外面", "../需求.md", "孔口前面要有攔污柵")
except ledger.Wrong as e:
    no = str(e)
t("需求資料夾外面的檔不能當來源", "不在需求資料夾裡" in no, no)
q = ask()
say = first.apply(
    [q], [("a.json", {"same": True, "answers": {first.ident(q[0]): ok_}})], lambda c: True, None, ledger.compute
)
t("畫圖的自己初審：要決定的不能省", q[0]["who"] == "你" and "自己" in say[0], say)
w, s, q = judge(
    {
        "who": "你",
        "options": [["改 φ15", 1, "放流量會超過"], ["照圖上這樣", 0, "容易塞"]],
        "pick": "照圖上這樣",
        "why": "x",
    }
)
t(
    "把題目整理成選擇、說選了會怎樣",
    [a[0] for a in q["answers"]] == ["改 φ15", "照圖上這樣", "看不出來"] and q["answers"][0][2] == "放流量會超過",
    q["answers"],
)
for o in ([["甲", 1]], [["甲", 1], ["甲", 0]], [["甲", 5], ["乙", 0]], ["甲", "乙"], [["長" * 70, 1], ["乙", 0]]):
    w, s, q = judge({"who": "你", "options": o})
    t(f"選項寫壞了：說哪裡不對（{str(o)[:20]}）", "不算" in s and "first" not in q, s)
w, s, q = judge({"who": "別人", "whom": "台電", "ask": "變壓器可以移嗎？", "why": "x"})
t("要問別人：有「先問台電」可以按", w == "別人" and ["先問台電", 0] in q["answers"], q["answers"])
say = first.apply([ask()], [("a.json", {"answers": {"zzzzz": {}}})], None, None, None)
t("題目變了、還有沒看的，都要說", "1 題沒有初審" in say[0] and "zzzzz" in say[1], say)

# ---- 決定寫回圖上那一條 ----
who = "林技師 2026-12-30"
for s, a, want in (
    (
        "會倒灌進池子。要不要在出口加逆止閥？（標在 D-02）",
        {"a": "不用"},
        f"會倒灌進池子。已決定：不用在出口加逆止閥（{who}）。（標在 D-02）",
    ),
    (
        "會穿過變壓器。變壓器要移，還是溝要繞到東側？",
        {"a": "溝要繞到東側"},
        f"會穿過變壓器。已決定：溝要繞到東側（{who}）。",
    ),
    ("差 30 cm。這套圖照測量圖畫，請確認哪一份對。", {"a": "照圖上這樣"}, f"差 30 cm。這套圖照測量圖畫，已決定：照圖上這樣（{who}）。"),
    ("會流進地下室，這套圖沒有。", {"a": "要改", "note": "坡道底加截水溝"}, f"會流進地下室，這套圖沒有。已決定：坡道底加截水溝（{who}）。"),
    ("請確認粗糙係數。", {"a": "照圖上這樣"}, f"請確認粗糙係數。已決定：照圖上這樣（{who}）。"),
):  # fmt: skip
    got = undecided.settled(s, undecided.wording(a, first.answers({"q": s, "whom": ""})), who)
    t(f"寫回去：{s[:12]}", got == want, got)
raw = "1. 甲跟乙差 30 cm。這套圖照\\P　乙畫，請確認哪一份對。\\P2. 會倒灌。要不要加逆止閥？\\P3. {\\C1;要跟誰申請}，請確認。"
new, more = undecided.rewrite(raw, "1", "照圖上這樣", who)
t(
    "只動那一條，別條一個字都不變",
    new.endswith(raw[raw.index("\\P2.") :]) and undecided.DONE in new.replace("\\P　", ""),
    new,
)
t("寫過了就不再寫", undecided.rewrite(new, "1", "改了", "x") == (new, 0))
t("有格式碼的不硬寫", undecided.rewrite(raw, "3", "好", who) is None and undecided.rewrite(raw, "9", "好", who) is None)
from kit import wid

long = "1. " + "基地面積兩千五百平方公尺，計算書只要八十二立方公尺，" * 3 + "請確認用哪一條。"
L = undecided.wrap(long, 40, "　")
t(
    "斷行：照量到的寬度，標點不在行首、前括號不在行尾",
    max(map(wid, L)) <= 40 and not any(x.lstrip("　")[0] in "，。）" or x[-1] in "（「" for x in L),
    L,
)

# ---- 畫的口徑：字改了、圓沒有跟著改 ----
for size, hit in (("φ12 cm", 1), ("φ10 cm", 0), ("水深 12 cm", 0)):
    d = ezdxf.new("R2018", setup=True)
    d.units = 6
    d.modelspace().add_circle((0, 0), 0.06)
    d.modelspace().add_text(size, height=0.05, dxfattribs={"insert": (0.1, 0.1)})
    d.saveas(T / "孔.dxf")
    bad, c = number_check.check(T / "孔.dxf")
    t(f"旁邊寫 {size} 的 12 公分圓：{'對得起來' if hit else '不算'}", c["畫的口徑"] == hit and not bad, (dict(c), bad))

# ---- 需求改了兩處、圖沒跟著改：規則先抓，初審說先改 ----
B = T / "案子二"
skip = lambda d, F: [f for f in F if not f.endswith(".dxf")]
shutil.copytree(ROOT / "cases/04_site_drainage/opus56", B, ignore=skip)
(B / "需求").mkdir()
s = (ROOT / "cases/04_site_drainage/input/brief.md").read_text(encoding="utf-8")
new = s.replace("牆厚 30 cm", "牆厚 35 cm").replace("50 × 50 × 30 cm", "60 × 60 × 30 cm")
(B / "需求/brief.md").write_text(new, encoding="utf-8")
g = B / "output.dxf"
_, d, _ = rp.make(g, dry=True)
o = " ".join([x for _, x in d["checks"]] + d["look"] + [x for q in d["items"] for x in q["facts"]])
t("考題改到兩處", s.count("牆厚 30 cm") == 1 and s.count("50 × 50 × 30 cm") == 1 and new != s)
t(
    "需求跟圖不一樣，不用模型也抓得到，兩處都有",
    "集水坑寫 50×50×30 cm，需求是 60 × 60 × 30 cm" in o and "找不到的尺寸 1 個：牆厚 35 cm" in o,
    o[:1500],
)
t("跟需求不一樣的排第一題，不收在要點開的地方", {"集水坑", "牆厚 35 cm"} == {w for w in ("集水坑", "牆厚 35 cm") if w in str(d["items"][0]["facts"])}, d["items"][0])  # fmt: skip
t("溝穿過變壓器，抓得到", "撞到：C-DRAN、C-DRAN-WALL 跨過 base_arch:E-EQUIP" in o, o[:900])
o = first.brief(g, d["items"], d["sheets"], d["_loose"])
t("給初審的清單：沒有程式對過的數字，一張圖一行都列出來", "D-03：#" in o and "先改　　畫錯了" in o, o[:900])
A1 = next(i for i in d["items"] if "變壓器要移" in i["q"])
(B / "output_初審.json").write_text(
    json.dumps(
        {
            "by": "甲",
            "answers": {A1["key"]: {"who": "你", "why": "底圖上也看得到", "cite": ["台電亭置式變壓器"]}},
            "more": [
                {
                    "sheet": "D-03",
                    "q": "集水坑比需求小，要放大嗎？",
                    "cite": ["50×50×30 cm"],
                    "from": [["brief.md", "60 × 60 × 30 cm 的集水坑"]],
                    "who": "先改",
                    "pick": "要改",
                    "why": "需求寫 60×60×30",
                },
                {"sheet": "D-03", "q": "這一題引用的字圖上沒有", "cite": ["圖上沒有這句"]},
            ],
        },
        ensure_ascii=False,
    ),
    encoding="utf-8",
)
_, d, warn = rp.make(g)
i = next((i for i in d["items"] if "集水坑比需求小" in i["q"]), {})
t("初審自己加的題目進得去，帶得到圖上那個字", i.get("fix") and i["kind"] == first.FOUND and i.get("hi"), i or warn)
t("引用底圖上的字也算數", not any(A1["key"] in w and "不算" in w for w in warn), warn[:4])
t("對不起來的不放進去，說是哪一題", any("這一題引用的字" in w and "沒有放進去" in w for w in warn), warn[:6])
s = turn.look(g)[0]
t("輪到誰：初審說畫錯了，先改，不是先送", s["who"] == turn.US and "1 題畫錯了" in s["at"], s)

# ---- 真的一張圖走一圈 ----
C = T / "案子"
shutil.copytree(
    ROOT / "cases/04_site_drainage/opus56", C, ignore=lambda d, F: [f for f in F if not f.endswith((".dxf",))]
)
f = C / "output.dxf"
state = lambda: {k: v for k, v in turn.look(f)[0].items() if k in ("who", "at", "do")}
try:
    s = state()
    t("輪到誰：還沒審過，要做審圖頁", s["who"] == turn.US and "還沒有給人審過" in s["at"] and "--first" in s["do"], s)
    _, d, _ = rp.make(f, dry=True)
    t("只列題目的時候不留紀錄、不做網頁", not (C / ledger.NAME).exists() and not rp.page_of(f).exists())
    K = lambda w, D=None: next(i for i in (D or d)["items"] if w in i["q"])
    t("程式先分好：請建築師移位的要問建築師", K("喬木")["who"] == "別人" and K("喬木")["whom"] == "建築師", K("喬木"))
    o = first.brief(f, d["items"], d["sheets"])
    t(
        "給初審的清單：每一題有代號、可以選什麼",
        all(i["key"] in o for i in d["items"] if i["type"] != "意見") and "變壓器要移、溝要繞到它東側" in o,
    )
    (C / "output_初審.json").write_text(
        json.dumps(
            {
                "by": "甲",
                "answers": {
                    K("自由出流")["key"]: {
                        "who": "照建議",
                        "pick": "照圖上這樣",
                        "why": "只會放得更少",
                        "cite": ["EL. 21.30"],
                    },
                    K("抗浮")["key"]: {"who": "照建議", "pick": "照圖上這樣", "why": "應該沒問題"},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    out, d, warn = rp.make(f)
    t("有根據的收到照建議，沒根據的留給人", K("自由出流", d)["who"] == "照建議" and K("抗浮", d)["who"] == "你", warn)
    order = [i["who"] for i in d["items"]]
    t("要他看的排前面", order == sorted(order, key=("你", "別人", "照建議").index), order)
    s = state()
    t("輪到誰：等他看", s["who"] == turn.HIM and "照初審建議" in s["at"], s)

    def reply(D, say, who="林技師", ok=False):
        L = [f"【審圖回覆】{D['title']}", f"檔案 {D['file']}，版本 {D['ver']}-{D['q']}", f"看的人：{who}"]
        L += ["核可：這一版可以往下做，只限下面看過的範圍"] if ok else []
        L += ["我看的只有下面這幾題，其他的沒有逐一確認", ""]
        for i in D["items"]:
            a = next((v for k, v in say.items() if k in i["q"]), None)
            a = a or ("沒有" if i["type"] == "意見" else f"{i['first']['pick']}：{ledger.FIRST}" if i["who"] == "照建議" else i["answers"][-2][0] if i["who"] == "別人" else i["answers"][0][0] if not i["answers"][0][1] else "不用" if any(x[0] == "不用" for x in i["answers"]) else "照圖上這樣")  # fmt: skip
            L += [f"{i['id']}. {i['q']}", "   → " + a]
        (T / "回.txt").write_text("\n".join(L), encoding="utf-8")
        return T / "回.txt"

    say = {
        "孔口只有": "要，加攔污柵、把孔墊高：孔口改成 φ10，前面加攔污柵",
        "變壓器": "溝要繞到它東側（多兩處轉角陰井）",
        "防沖": "看不出來",
    }
    c, o = run(ledger.main_reply, f, reply(d, say))
    t(
        "說要改的變成交辦",
        "交辦的" in o and "溝要繞到它東側" in o.split("交辦的")[1] and len(marks.List(f).items) == 2,
        o[-900:],
    )
    t("一次同意的另外列，寫明沒有逐一看", f"{ledger.FIRST}（1）" in o, o[:900])
    t("要問別人的，話整理好", "給建築師：" in o and "給自來水單位：" in o, o[-1200:])
    q = {i["at"]: i for i in marks.List(f).items}
    q5 = next(i for i in q.values() if "φ10" in i["say"])
    t("講得出改成多少的，直接找到那幾處", len(q5["do"]) >= 5 and all(x[1:] == ["12", "10"] for x in q5["do"]), q5["do"])
    t(
        "待決定那一欄自己不算要改的東西",
        not any("#1FA" in i["ents"] for i in q.values()),
        [i["ents"] for i in q.values()],
    )
    s = state()
    t("輪到誰：說要改的還沒改", s["who"] == turn.US and "還沒改" in s["at"], s)
    c, o2 = run(ledger.main_reply, f, T / "回.txt")
    t("同一份回覆收兩次，不會多出來", len(marks.List(f).items) == 2, o2[-300:])

    c, o = run(ledger.main_reply, f, "--write")
    from read import Reader

    text = Reader(f, quiet=True).tagged("1FA")[0]["text"].replace("\n　", "")
    t("決定寫回圖上", "寫回圖上了" in o and "已決定：溝要繞到它東側（多兩處轉角陰井）（林技師" in text, o + text[:300])
    t("沒有答案的不寫", "請建築師移位" in text and "要不要加消能或鋪面？" not in o)
    t("寫上去沒有弄出新的毛病", "多了這個毛病" not in o, o)
    t("寫決定不算改了他交代的事", "還沒改" in state()["at"], state())

    d2, w2 = rp.make(f, dry=True)[1:]
    told = [i for i in d2["items"] if i["type"] == "交辦"]
    t(
        "下一頁：說要改、還沒改的，排第一、講明還沒改",
        len(told) == 2 and all("還沒有改到" in i["q"] for i in told) and d2["items"][0]["type"] == "交辦",
        [i["q"] for i in told],
    )
    t("提醒畫圖的：改完再給他看", any("還沒有改" in x for x in w2), w2[:3])
    t("同一件事不問兩次", not any("變壓器要移" in i["q"] for i in d2["items"] if i["type"] == "決定"))
    p = K("防沖", d2)["past"]
    t("看不出來的不算看過，下次再問", p["a"] == "看不出來" and not p["same"], p)
    p = K("喬木", d2)["past"]
    t("說先問建築師的，下次再問", p["a"] == "先問建築師" and not p["same"], p)
    t("決定過、寫回去的不用再問", not any("逆止閥" in i["q"] for i in d2["items"] if i["type"] == "決定"))

    with vault.edit(f, "孔口改 φ10", check=False) as doc:
        for h, a, b in q5["do"]:
            e = doc.entitydb[h.lstrip("#")]
            e.context.mtext.default_content = e.context.mtext.default_content.replace("φ12", "φ10")
    d3 = rp.make(f, dry=True)[1]
    i = next(i for i in d3["items"] if i.get("told") == q5["n"])
    t(
        "只做了一半：說還有哪句話看不出來做了沒",
        "改了一部分" in i["q"] and any("攔污柵" in x and "看不出來" in x for x in i["facts"]),
        (i["q"], i["facts"]),
    )
    c, o = run(marks.main, f)
    t("交辦單：哪一件是回答哪一題，看得到", "題目：" in o and "還沒動" in o, o[:800])

    out, d4, _ = rp.make(f)
    say = {"還沒有改到：「溝要繞": "先不要改", "孔口改成": "對", "防沖": "不用"}
    c, o = run(ledger.main_reply, f, reply(d4, say))
    s = state()
    t("輪到誰：都處理完，剩別人要回答", s["who"] == turn.OTHER and "建築師" in s["at"], s)
    # 核可到交出去
    V = vault.Vault(C)
    calm = {
        i["q"]: next(a[0] for a in i["answers"] if not a[1] and a[0] != "看不出來" and not a[0].startswith(first.ASKED))
        for i in d4["items"]
        if i["type"] != "意見"
    }
    tree = next(i["q"] for i in d4["items"] if "喬木" in i["q"])
    calm[tree] += f"：{ledger.FIRST}"
    run(ledger.main_reply, f, reply(d4, {**calm, tree: "先問建築師"}, ok=True))
    try:
        no = str(V.approve(None, "林技師"))
    except vault.Stop as e:
        no = str(e)
    t("還有要先問別人的，勾了核可也不算", "先問別人 1 件" in no, no)
    run(ledger.main_reply, f, reply(d4, calm, ok=True))
    s = state()
    t("輪到誰：他勾了核可，還沒有記", s["who"] == turn.US and "還沒有記" in s["at"] and "approve" in s["do"], s)
    rec = V.approve(None, "林技師")
    t("核可的紀錄寫明幾件沒有逐一看", f"其中 1 件{ledger.FIRST}" in rec["say"], rec)
    s = state()
    t("輪到誰：核可了，還沒有打包", "還沒有打包" in s["at"] and "deliver" in s["do"], s)
    V.sent(rec["v"], {"folder": "x", "draft": False})
    s = state()
    t("交出去的，不用再做什麼", s["who"] == turn.DONE and not s["do"], s)
    with vault.edit(f, "又改了一個字", check=False) as doc:
        next(e for e in doc.modelspace().query("TEXT")).dxf.text += "。"
    s = state()
    t("核可以後又改過，要重新給人審", s["who"] == turn.US and "又改了" in s["at"], s)

    c, o = run(ledger.main_record, f)
    o = (C / "審查紀錄.md").read_text(encoding="utf-8")
    t("審查紀錄寫得出誰看的、每一題怎麼說", c == 0 and "看的人：林技師" in o and tree[:12] in o, o[:400])
    L = ledger.Ledger(f)
    o = ledger.record(f, L.replies[0]["ver"])
    t(
        "審查紀錄寫得出哪幾題沒有逐一看、是誰初審的",
        f"- {ledger.FIRST}的：1 題" in o and "甲：只會放得更少" in o,
        o[:700],
    )
except Exception:
    import traceback

    traceback.print_exc()
    t("整圈走完", False)

# ---- 頁面和程式講的是同一套話 ----
H = (ROOT / "tools/review_page.html").read_text(encoding="utf-8")
t("一次同意的那句話，頁面和程式一樣", f"FIRST='{ledger.FIRST}'" in H and first.BULK == ledger.FIRST)
t("三種的名字、「先問」，頁面和程式一樣", f"YOU='{first.YOU}',THEM='{first.THEM}',FINE='{first.FINE}'" in H and f"ASKED='{first.ASKED}'" in H)  # fmt: skip
t(
    "還沒有答案的，兩邊認的一樣",
    ledger.unsure("先問台電") and ledger.unsure("看不出來") and not ledger.unsure("照圖上這樣"),
)
print(f"{good}/{n}")
sys.exit(good < n)
