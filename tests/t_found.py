"""agent 自己看圖看到、程式沒查到的錯（cad.py found）：記一次，check、兩種審圖頁、AutoCAD 清單都有，而且都說程式沒有算過。
範例圖故意畫錯 10 處，程式查得到 8 處，這裡用的就是查不到的那 2 處。"""

import contextlib, io, json, re, shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

import ezdxf

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import acad, domain, ledger, review_page as rp, run_review, verify

T = Path(tempfile.mkdtemp())
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def found(*a):
    """跟打指令一樣。回傳 (結束碼, 印了什麼)。"""
    o = io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
        try:
            c = verify.main_found([str(f), *map(str, a)])
        except SystemExit as e:
            c = e.code
    return c, o.getvalue()


def page(mine=True):
    """跟拖圖進來一樣（mine），或給負責的人看的。回傳 (黑色視窗印什麼, 網頁裡的資料)。"""
    ok, t, out = rp.one((str(f), {}, "plain" if mine else False, domain.SET, False, mine))
    return t, ledger.from_html(out)


list_ = lambda: {int(m[1]): m[2] for l in acad.beside(f, ".agent").read_text(encoding="ascii").splitlines() if (m := re.match(r"\((\d+) (.*)", l))}  # fmt: skip
every = lambda v: {x["n"]: x["say"] for k in ("fix", "look", "known") for x in v[k]}

f = T / "排水溝.dxf"
shutil.copy(rp.SAMPLE, f)
raw = f.read_bytes()
was = verify.run(f)

# ---- 給錯的不記 ----
bad = [found("#F8"), found("#F8", "錯了"), found("#99999", "沒有這個東西，寫了也找不到"), found("BASE|46", "底圖裡的要去那份底圖記"), found("3", "--undo")]  # fmt: skip
say([c for c, _ in bad] == [2] * 5 and not (T / verify.SEEN).exists(), "少一樣、太短、沒有這個編號、還沒記就要拿掉：都不記，說為什麼", bad)  # fmt: skip
say("還沒有記過" in found()[1], "還沒記過也說怎麼記")

# ---- 記兩條 ----
WIDE, BEND = "淨寬寫 1.80 m、外寬 2.30 m，C-03 畫的是 2.00 和 2.50", "0K+180 的溝往南偏 1 公尺，前後都是直的"
c, t = found("#F8", WIDE, "#CC", BEND + "。")
now = verify.run(f)
new = {n: s for n, s in every(now).items() if n not in every(was)}
say(c == 0 and len(new) == 2 and every(now).items() >= every(was).items() and min(new) > max(every(was)), "一次記兩條：排在最後，原本的號碼一個都沒動", new)  # fmt: skip
say(all(x["by"] == verify.EYE for x in now["look"] if x["n"] in new) and now["pass"] == was["pass"] and len(now["fix"]) == len(was["fix"]), "agent 看到的是「看一下」，不會讓 check 過不了")  # fmt: skip
say(all(f"第 {n} 項　{s}" in t for n, s in new.items()) and [*new.values()] == [f"{verify.SAW}{WIDE}（物件 #F8）", f"{verify.SAW}{BEND}（物件 #CC）"], "馬上說記成第幾項，跟 check 印的一樣", t)  # fmt: skip
a, b = new
say(found("#F8", WIDE)[0] == 0 and [f"{verify.SAW}{x}" for x in (WIDE, BEND)] == [x.split("（物件")[0] for x in verify.seen(f)], "同一條記兩次，還是一條，號碼也不會動")  # fmt: skip
hit = next((h, x["n"]) for x in was["fix"] for h in re.findall(r"#([0-9A-F]+)）", x["say"]) if x["by"] == "數字")
c, t = found("#" + hit[0], "跟程式講的是同一個東西")
n = max(every(verify.run(f)))
say(f"第 {hit[1]} 項也講到它" in t and f"--undo {n}" in t, "程式已經講到同一個東西的，提醒他不要重複", t)
c, t = found(n, "--undo")
say(c == 0 and "拿掉了" in t and every(verify.run(f)) == every(now) and found(hit[1], "--undo")[0] == 2, "看錯的拿得掉；程式查到的不能從這裡拿掉", t)  # fmt: skip

# ---- 三個地方都有 ----
t, d = page()
Q = {q["id"]: q for q in d["items"] if q["type"] == "查到"}
eye = [Q[n] for n in new if n in Q]
say([q["q"] for q in eye] == [WIDE, BEND] and [*Q][-2:] == [a, b] and d["items"][: len(Q)] == [*Q.values()], "畫圖的人那一頁：接在程式查到的後面，號碼一樣", [(q["id"], q["q"]) for q in d["items"]])  # fmt: skip
say(all(q["kind"] == rp.SAW and rp.NOT_SUM in q["facts"] and q["box"] and q["hi"] and "#" not in q["q"] for q in eye), "帶得到那個地方，說清楚程式沒有算過", eye)  # fmt: skip
say(f"查到 {len(Q) - 2} 處" in t and "agent 看圖另外看到 2 處" in t, "黑色視窗分開算，不算在程式頭上", t)
L = list_()
say({a, b} <= L.keys() and all("agent" in L[n] and "Model" in L[n] for n in new), "AutoCAD 裡打 AIN，同一個號碼跳得過去", [L.get(n) for n in new])  # fmt: skip
t, d = page(False)
eye = [q for q in d["items"] if q["kind"] == rp.SAW]
say([q["q"] for q in eye] == [WIDE, BEND] and all(q["type"] == "核對" and q["box"] and [x[0] for x in q["answers"]] == ["要改", "不用改", "看不出來"] for q in eye) and not any(WIDE in x for x in d["look"]), "負責的人那一頁：一條一題，不再重複列", eye)  # fmt: skip
(T / "需求").mkdir()
say(not any("agent 看到" in x for x in run_review.programs(f, T / "需求")) and len(run_review.programs(f, T / "需求")) > 10, "另外請人審的，不先給他看別人看到什麼")  # fmt: skip

# ---- 他回覆 ----
_, d = page()
Q = [q for q in d["items"] if q["type"] == "查到"]
said = {Q[0]["id"]: "真的錯", a: "真的錯", b: "不算錯：本來就要繞開"}
back = f"【審圖回覆】{d['title']}\n檔案 {d['file']}，版本 {d['ver']}-{d['q']}\n" + "".join(f"{q['id']}. {q['q']}（C-01）\n   → {said[q['id']]}\n" for q in Q if q["id"] in said)  # fmt: skip
p, x = ledger.Ledger(f).add(back)
t = ledger.say(p, x)
say(f"程式查到 {len(Q) - 2} 處：真的錯 1、不算錯 0" in t and "agent 看到 2 處：真的錯 1、不算錯 1" in t, "他說真的錯還是不算錯，程式的和 agent 的分開算", t[:300])  # fmt: skip
cmd = next(l for l in ledger.after(f, p, x) if f" {b} --why" in l)
verify.accept(f, [b], cmd.split('--why "')[1][:-1])
v = verify.run(f)
say([q["n"] for q in v["known"]] == [b] and every(v) == every(now), "他說不算錯的，跟程式查到的一樣記成已知不改", cmd)
verify.forget(f, [b])

# ---- 圖後來改過 ----
say(f.read_bytes() == raw, "圖檔一個位元組都沒動")
d = ezdxf.readfile(f)
d.saveas(f)
say(f.read_bytes() != raw and verify.seen(f) == [*new.values()], "換一個程式存過、沒有改的，照樣列著", verify.seen(f))
d.entitydb["F8"].dxf.text = "淨寬 2.00 m、外寬 2.50 m"
d.saveas(f)
v = {x["n"]: x for x in verify.run(f)["look"] if x["by"] == verify.EYE}
gone = [x for x in v.values() if x["say"].startswith(verify.MOVED)]
say(len(v) == 2 and [WIDE in x["say"] and x["aside"] for x in gone] == [True], "字改掉了：不再說它錯，改成提醒，要再看一次", v)  # fmt: skip
t, e = page()
say([q["q"] for q in e["items"] if q["kind"] == rp.SAW] == [BEND] and any(WIDE in x and "要再看一次" in x for x in e["aside"]) and gone[0]["n"] not in list_(), "改過的不再問他是不是錯，收在提醒裡", e["aside"])  # fmt: skip
c, t = found("#F8", "改過以後再看，外寬還是跟 C-03 不一樣")
v = verify.seen(f)
say(len(v) == 2 and v[0].startswith(f"{verify.SAW}改過以後再看") and BEND in v[1], "重看過再記一次，舊的那一條換掉", v)
wall = d.modelspace().query("LINE LWPOLYLINE").first
found(f"#F8、#{wall.dxf.handle}", "引線指的那條線，跟寫的寬度不一樣")
wall.translate(0, 0.0001, 0)
d.saveas(f)
say(not any(x.startswith(verify.MOVED) for x in verify.seen(f)), "差十分之一公釐是存檔的誤差，不算動過", verify.seen(f))
wall.translate(0, 0.3, 0)
d.saveas(f)
v = verify.seen(f)
say([x.startswith(verify.MOVED) for x in v] == [False, False, True] and "引線指的" in v[2], "字沒動、線移過 30 公分：跟那條線有關的才要再看", v)  # fmt: skip
d.modelspace().delete_entity(d.entitydb["CC"])
d.saveas(f)
v = {x["n"]: x for x in verify.run(f)["look"] if x["by"] == verify.EYE}
say([bool(x.get("aside")) for x in v.values()] == [False, True, True], "東西刪掉了：也要再看一次，不會當掉", v)
N = [*v]
c, t = found(*N, "--undo")
say(c == 0 and len(N) == 3 and not (T / verify.SEEN).exists(), "全部拿掉就不留檔", (c, t))

# ---- 同一個資料夾的別張圖 ----
g, f = f, T / "別張.dxf"
shutil.copy(rp.SAMPLE, f)
found("#F8", WIDE)
say(any(x["by"] == verify.EYE for x in verify.run(f)["look"]) and not any(x["by"] == verify.EYE for x in verify.run(g)["look"]) and [*json.loads((T / verify.SEEN).read_text(encoding="utf-8"))] == ["別張.dxf"], "一張記一張的，不會跑到別張去")  # fmt: skip

print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
