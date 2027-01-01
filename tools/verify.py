"""一次跑完所有檢查：檔案能不能接手、數字對不對得起來、有沒有撞到底圖、照圖上的數字放水走不走得過去、真的 CAD 開不開得起來。
分開講：要改的、要看一下的、提醒（送件要附的、出圖設定、沒有算到的，不是畫錯）、過了的。

    python cad.py check 圖.dxf [--need 需求資料夾] [--map 圖層對照.csv] [--real] [--all] [--json]

    python cad.py check work/案子              整個案子一起查：平面圖和縱斷面分在不同檔的，高程也互相比

    python cad.py check 圖.dxf --since v1      改別人的圖用這個：只列 v1 以後才有的毛病，原本就有的不算你的

    python cad.py known 圖.dxf 3 --why "上下隔 10 cm，D-02 有畫，列在待決定第 5 項"      第 3 項看過了、不改。理由會出現在審圖頁上，那一項的內容一變就要重新看
    python cad.py known 圖.dxf                 記過哪幾項。記錯了加 --undo：known 圖.dxf 3 --undo。圖沒有改，號碼就不會變

    python cad.py found 圖.dxf "#D18" "臥室寫 2.80×3.80，牆內量是 2.60×3.70"      這裡沒查到、你自己看圖看到的錯。記了才會進這份清單、審圖頁和 AutoCAD 的清單
    python cad.py found 圖.dxf                 記過哪幾條。看錯了、改好了，拿掉：found 圖.dxf 26 --undo

需求資料夾和圖層對照表會自己在圖旁邊找。結束碼 1 是有要改的。**過了只代表程式查得到的沒錯**：設計對不對、數字該是多少，程式不知道。"""

import argparse, csv, io, json, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from records import rel

KNOWN = "已知不改.json"
SEEN = "看圖看到的.json"
EYE, SAW, MOVED = (
    "看圖",
    "agent 看到的：",
    "agent 看到過，那裡後來改過了，要再看一次：",
)  # 程式沒有算過，每個地方都要看得出來
NAMES = {"handoff": "交接", "number": "數字", "clash": "碰撞", "water": "放水", "form": "檢查表", "real": "真的 CAD"}
KINDS = ("handoff", "number", "clash", "water", "form")


def wrong_dims(q):
    """印出來的數字是錯的尺寸：[(哪一種, 印的字, 量到的, 物件編號)]。照著做會做錯，審圖頁要排成第一題。"""
    from handoff_check import ITEMS

    return [(ITEMS[k][0], x[0], x[1], x[-1]) for k in ("dims_stale", "dims_coarse") for x in q[k + "_examples"]]


def one(job):
    """跑一種檢查，回傳 ([(過不過, 說明)], 附帶的東西：每個數字有沒有對過、審圖頁要的水面線…)；過不過是 None 的，要人看一下。跑不完就是沒查，不算過。"""
    import domain

    kind, path, need, table, *more = job
    domain.SET = more[0] if more else ([], [])
    try:
        if kind == "handoff":
            from handoff_check import check, told

            q = check(path, domain.SET[1])
            return told(q), {"sheets": q["sheets_why"], "dims": wrong_dims(q), "jobs": q["jobs"]}
        if kind == "number":
            import number_check as nc

            bad, n = nc.check(path, need)
            c = nc.covered(n.sheet, n)
            k = {w: sum(v == w for v in c.values()) for w in ("對過", "量的", "沒對過")}
            got = "、".join(f"{x} {v} 個" for x, v in n.items() if v) or "沒有認得出來可以對的"
            return [
                *((False, b) for b in bad),
                *((None, b) for b in n.odd),
                (True, f"互相對得起來的數字：{got}"),
                (
                    None if k["沒對過"] else True,
                    f"圖上 {sum(k.values())} 個數字：程式對過 {k['對過']} 個，CAD 自己量的 {k['量的']} 個，**沒有程式對過的 {k['沒對過']} 個**（審圖頁會標橘色）",
                ),
            ], c
        if kind == "water":
            import pour

            return pour.report(pour.trial(path, need=need))
        if kind == "form":
            import form

            return form.report(path)
        if kind == "clash":
            import clash_check as cc

            T, sure = {}, True
            if table:
                from records import wording

                R = list(csv.DictReader(io.StringIO(wording(table))))
                T = {r["原圖層"]: r["人確認"].strip() or r["看起來是"] for r in R}
                sure = any(r["人確認"].strip() for r in R)
            bad, ask, near, site, N, other, miss = cc.check(path, T)
            miss = [(False, f"底圖 {'、'.join(miss)} 讀不到，有沒有撞到它們**沒有查**")] if miss else []
            if not N or not other:
                return miss, {}  # 圖上沒有新設排水，或沒有底圖可以比
            return [
                *miss,
                *((False, f"撞到：{x}") for x in bad),
                *((None, f"要確認：{x}") for x in ask),
                *([] if sure else [(None, "圖層對照表還沒有人確認過，碰撞是照程式猜的比")]),
                *([(True, "新設的排水沒有撞到：" + "、".join(other))] if not bad and not miss else []),
                *([] if site is not None else [(None, "找不到圍起來的地界，有沒有跑出去看不出來")]),
            ], {}
        import realcad

        r = realcad.keep(realcad.run(path))
        L = realcad.say(r).splitlines()
        return [(bool(r["ok"]), "；".join(x.strip() for x in L if x.strip())[:700])], {}
    except (Exception, SystemExit) as e:
        return [(False, f"{NAMES[kind]}檢查跑不完，**這一種等於沒查**：{type(e).__name__} {str(e)[:160]}")], {}


def around(path, need=None, table=None):
    """需求資料夾和圖層對照表，沒說就在圖旁邊找。"""
    from review_page import beside

    need = need or beside(path)["need"]
    table = table or next(
        (
            p
            for d in (path.parent, path.parent / "判讀", path.parent.parent / "判讀")
            for p in [d / "圖層對照.csv"]
            if p.is_file()
        ),
        None,
    )
    return need and str(need), table and str(table)


def items(job):
    """每一個毛病一條，不併在一起，也不截短：改圖前後拿來比，才說得出多了哪一個。跑不完也是一條。"""
    return both(job)[0]


def both(job):
    """(每一個毛病, {物件編號: (這幾個數字對過哪幾種, 上面寫什麼, 標高量起來是多少)}, 要看一下的)。"""
    path, need, table = job
    out, seen, odd = [], {}, []
    for kind in KINDS:
        try:
            if kind == "handoff":
                from handoff_check import check, each

                out += each(check(path))
            elif kind == "number":
                import number_check

                bad, n = number_check.check(path, need)
                out += bad
                odd = n.odd
                seen = {
                    h: (sorted(n.got.get(h, ())), " ".join(s.split()), n.real.get(h, ""))
                    for _, _, h, s, _, _ in n.sheet.txt
                }
            elif kind == "form":
                import form

                out += form.each(path)
            else:  # 放水發現的，圖上沒提的都算
                out += [
                    s for ok, s in one((kind, path, need, table))[0] if ok is False or ok is None and kind == "water"
                ]
        except (Exception, SystemExit) as e:
            out.append(f"{NAMES[kind]}檢查跑不完，這一種等於沒查：{type(e).__name__} {str(e)[:80]}")
    return out, seen, odd


def versus(old, new, need=None, table=None):
    """old 改成 new，多了哪些毛病（worse）、修好哪些（better）、哪些原本就有但寫的東西變了（still）、原本就有的共幾個（had），
    還有哪些數字原本對得起來、現在對不起來（slip）：多半是有一樣沒跟著改：字、圖上的線、引線的箭頭。
    物件編號不拿來比，換了編號不算新的。"""
    from collections import Counter
    from records import spread

    (a, was, odd), (b, now, hints) = spread(both, [(str(old), need, table), (str(new), need, table)])
    bare = lambda x: re.sub(
        r"(?<=讀不到。)[^；]*|(?:，?物件 ?)?#[0-9A-F.|]+(?:、#[0-9A-F.|]+)*", "", x
    )  # 底圖讀不到時，後面那句是去哪裡找的提示，放的地方不同就會不一樣

    def extra(L, M):  # 同一句話有兩個，只修掉一個，還是有一個
        n = Counter(map(bare, M))
        out = []
        for x in L:
            if n[bare(x)]:
                n[bare(x)] -= 1
            else:
                out.append(x)
        return out

    worse, better = extra(b, a), extra(a, b)
    # 牽涉的物件一樣、毛病也一樣，只是字或數字變了：不是這次弄出來的，但也還沒修好
    kind = lambda x: re.sub(r"「[^」]*」|\d+(?:[.,]\d+)*", "", bare(x))
    ids = lambda x: set(re.findall(r"#([0-9A-F][0-9A-F.|]*)", x))
    still = []
    for x in list(worse):
        if y := next((y for y in better if ids(x) and ids(y) == ids(x) and kind(y) == kind(x)), None):
            worse.remove(x)
            better.remove(y)
            still.append(x)
    lost = {h: [x for x in k if x not in now[h][0]] for h, (k, *_) in was.items() if h in now}
    own = {x for h, L in lost.items() if was[h][1] != now[h][1] for x in L}
    why = {h: x for x in extra(hints, odd) for h in ids(x)}  # 算得出來應該是多少的，連數字一起講
    slip = list(
        dict.fromkeys(  # 一個數字會跟好幾種東西對，少對到一種就要說：坡度還對，長度不對了。別人的字改了才少掉的，講那個人就好
            why.get(h)
            or f"#{h}「{now[h][1][:40]}」（{'、'.join(L)}{'：' + now[h][2] if now[h][2] and '標高的位置' in L else ''}）"
            for h, L in lost.items()
            if L and (not now[h][0] or was[h][1] != now[h][1] or set(L) - own)
        )
    )
    blind = [x for x in b if "檢查跑不完" in x and x not in worse]  # 改之前就跑不完的：不是新的毛病，但這次等於沒查
    return {"worse": worse, "better": better, "still": still, "slip": slip, "blind": blind, "had": len(b) - len(worse)}


def since(path, v, need=None, table=None):
    """跟存過的某一版比，只說這中間多了什麼毛病。"""
    from vault import Vault

    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"找不到 {path}")
    t = time.time()
    V = Vault(path.parent)
    n = V.rev(v)[0]
    f = rel(path, V.dir)
    if f not in V.files(n):
        raise ValueError(f"v{n} 還沒有 {f}")
    r = V.worse(f, path, n, *around(path, need, table))
    return {"file": str(path), "since": n, "pass": not r["worse"], **r, "sec": round(time.time() - t, 1)}


MOST = 40  # 一種最多列幾項。大圖可以有上千項，全部印出來，重要的反而被洗掉


def few(L, all_=False, how="加 --all 看全部"):
    """只列前面幾項，並說還有幾項沒列。"""
    return L if all_ or len(L) <= MOST else [*L[:MOST], f"  …還有 {len(L) - MOST} 項沒列出來，{how}"]


def say_since(r, all_=False):
    n = lambda k: len(r[k])
    most = 10**6 if all_ else MOST
    return "\n".join(
        [
            f"{r['file']}　跟 v{r['since']} 比：多了 {n('worse')} 個毛病"
            + (f"、**改之前對得起來、現在對不上的 {n('slip')} 個**" if r["slip"] else "")
            + f"、修好 {n('better')} 個、原本就有的 {r['had']} 個（{r['sec']} 秒）"
        ]
        + [f"  **{x}**" for x in r.get("blind", [])]
        + [f"  多了　{x}" for x in r["worse"][:most]]
        + ([f"  …還有 {n('worse') - most} 個，加 --all 看全部"] if n("worse") > most else [])
        + [f"  改之前對得起來，現在對不上　{x}" for x in r["slip"][:most]]
        + [f"  原本就有，改過還在　{x}" for x in r["still"][:most]]
        + [f"  修好了　{x}" for x in r["better"][: most if all_ else 10]]
        + ([f"  …還修好 {n('better') - 10} 個"] if n("better") > 10 and not all_ else [])
    )


def run(path, need=None, table=None, real=False):
    r = runs([path], need, table, real)[0]
    if isinstance(r, Exception):
        raise r
    return r


def team(F):
    """同一個資料夾的圖是一套：{檔: (這一張認不出來就跟著用哪幾包, 其他的檔)}。讀不了的不算。"""
    from read import Reader

    D = {}
    for f in F if len(F) > 1 else ():
        try:
            D[f] = Reader(f, quiet=True).D
        except Exception:
            continue
    lend = list(dict.fromkeys(i for d in D.values() if d.picked for i in d.ids if not i.startswith("case:")))
    return {f: ([] if D[f].picked else lend, [str(x) for x in D if x != f]) for f in D}


def runs(paths, need=None, table=None, real=False, sets=None):
    """一次查好幾個檔，所有的檢查一起排隊跑。有一個檔讀不了，它那一格放的是錯誤，其他照查。"""
    import domain
    from index import Index
    from records import sniff, spread

    K = [*KINDS] + (["real"] if real else [])
    t, out, jobs = time.time(), [], []
    for p in (Path(p).resolve() for p in paths):
        try:
            if not p.is_file():
                raise FileNotFoundError(f"找不到 {p}")
            n, m = around(p, need, table)
            b = p.read_bytes()
            sniff(b, p.name)  # 檔案本身就壞了，不用往下查
            if b[:2] == b"AC":
                import dwg

                dwg.text(b, p.name)  # 先轉好，下面幾種檢查才不會各轉一次
            Index.open(p)  # 索引先建好，幾種檢查共用
            jobs += [(k, str(p), n, m, (sets or {}).get(p, domain.SET)) for k in K]
            out.append((p, n))
        except Exception as e:
            out.append(e)
    R = iter(spread(one, jobs))
    got = [x if isinstance(x, Exception) else (*x, {k: next(R) for k in K}) for x in out]
    return [x if isinstance(x, Exception) else report(*x, K, round(time.time() - t, 1)) for x in got]


BARE = "**沒有程式對過的"  # 「圖上 254 個數字：…沒有程式對過的 74 個」
TOP = ("外部參照", "圖框上的工程名稱", "印的數字跟量到的", "四捨五入掉太多")  # 交接那邊查到的，這幾樣也是照著做會做錯
# 不是畫錯：送件要附什麼、接手要用的設定、放水哪些沒有算到。別人的圖每一張都會有，排在最後，才不會蓋過真的錯
ASIDE = ("送件：", "該附的圖", "接著標尺寸", "出圖設定", "放水有", "放水用了", MOVED)


def aside(x):
    return x.get("by") == "檢查表" or x["say"].startswith(ASIDE) or BARE in x["say"]


def design(ok, x):
    """水路有疑問、圖上也沒寫：不是畫錯，要設計的人決定。拖圖進來的人那一頁，放水已經替它們出好題目了，不用再問一次。"""
    from pour import UNSAID

    return ok is None and x["by"] == "放水" and UNSAID in x["say"]


def weight(ok, x):
    """先講照著做會做錯的：少底圖、數字、水、撞到；字太小、線被切掉的放後面，再來是設計的事。不是查到什麼錯的，排最後。"""
    return (
        9
        if BARE in x["say"]
        else 8
        if design(ok, x)
        else 0
        if x["say"].startswith(TOP)
        else {"數字": 1, "放水": 2, "碰撞": 3}.get(x["by"], 4)
    )


def report(path, need, R, K, sec):
    """一個檔的結果，分成要改的、看一下的、已知不改的、過了的。"""
    flat = list(dict.fromkeys((k, ok, s) for k in K for ok, s in R[k][0]))
    W = known(path)
    pick = lambda *v: [(ok, {"by": NAMES[k], "say": s}) for k, ok, s in flat if ok in v]
    # 說過不改的也佔一個號碼：記一項就往前補的話，照著清單一項一項記，後面的理由會全部記到別項去
    every = sorted(pick(False, None), key=lambda q: (aside(q[1]), q[0] is None, weight(*q)))
    every += [(None, {"by": EYE, "say": x}) for x in seen(path)]  # 排最後，記一條，前面的號碼才不會動
    for i, (ok, x) in enumerate(every, 1):
        x |= {"n": i} | ({"aside": True} if aside(x) else {"design": True} if design(ok, x) else {})
    r = {
        "file": str(path),
        "need": need,
        "sec": sec,
        "fix": [x for ok, x in every if ok is False and x["say"] not in W],
        "look": [x for ok, x in every if ok is None and x["say"] not in W],
        "known": [{**x, **W[x["say"]]} for _, x in every if x["say"] in W],
        "ok": [x for _, x in pick(True)],
        "pass": all(x["say"] in W for ok, x in every if ok is False),
        "cover": R["number"][1],
        "water": R["water"][1],
        "sheets": R["handoff"][1].get("sheets", ""),
        "dims": [x[1:] for x in R["handoff"][1].get("dims", []) if not any(x[0] in s for s in W)],
        "jobs": [] if any("工程名稱不一樣" in s for s in W) else R["handoff"][1].get("jobs", []),
        "forms": R["form"][1].get("forms", []),
    }
    return r


def whole(folder, need=None, table=None, real=False):
    """整個案子一起查：我們畫的每一張圖，加上不同檔之間同一個點的高程。"""
    import number_check
    from read import ours
    from records import spread

    F = ours(folder)
    if not F:
        raise FileNotFoundError(f"{folder} 裡沒有我們畫的圖（對方的原檔、底圖、交出去的不算）")
    t = time.time()
    F = [p.resolve() for p in F]
    R = [
        {"file": str(p), "error": str(r), "pass": False} if isinstance(r, Exception) else r
        for p, r in zip(F, runs(F, need, table, real, team(F)))
    ]
    told = set()
    for r in R:  # 該附的圖整套一起算，說一次就好
        r["look"] = [
            x
            for x in r.get("look", ())
            if not (x["say"].startswith("該附的圖") and (x["say"] in told or told.add(x["say"])))
        ]
    n, odd = number_check.across(F, spread(number_check.told_by, [str(p) for p in F])) if len(F) > 1 else (0, [])
    return {
        "folder": str(Path(folder).resolve()),
        "files": R,
        "across": odd,
        "shared": n,
        "sec": round(time.time() - t, 1),
        "pass": all(r["pass"] for r in R),
    }


def say_whole(w, all_=False):
    L = [f"{w['folder']}　{len(w['files'])} 個檔（{w['sec']} 秒）"]
    for r in w["files"]:
        name = rel(r["file"], w["folder"])
        L.append(f"{name}　讀不了：{r['error']}" if "error" in r else say({**r, "file": str(name)}, all_))
    if len(w["files"]) > 1:
        L.append(
            f"不同檔互相比：{w['shared']} 個陰井、人孔的高程在兩個檔以上都有寫"
            + (f"，**{len(w['across'])} 個對不上**" if w["across"] else "，都一樣" if w["shared"] else "，沒有可以比的")
        )
        L += [f"     看一下　{x}" for x in w["across"][:20]]
    return "\n".join(L)


def brief(sha):
    """這一版有沒有用真的 CAD 開過，一句話。改過就不算。"""
    import realcad

    r = realcad.last(sha)
    if not r:
        return None
    name = "AutoCAD" if r["autocad"] else r["engine"]
    n = sum(len(q["piled"]) for q in r.get("sheets", ()))
    t = (
        f"檢查錯誤 {len(r['errors'])} 個，另存後掉了 {len(r.get('lost', []))} 個物件，印出 {len(r.get('sheets', []))} 張，字疊在一起 {n} 處"
        if r.get("opened")
        else "打不開"
    )
    return {k: r.get(k) for k in ("engine", "autocad", "date", "ok")} | {
        "say": f"{r['date']} 用 {name} 真的開過：{t}" + ("" if r["autocad"] else "。它不是 AutoCAD")
    }


def known(path):
    """看過、決定不改的：{說明: {"why", "who", "time"}}。說明要一個字都不差才算，所以圖一改就會重新跳出來。"""
    f = Path(path).with_name(KNOWN)
    return json.loads(f.read_text(encoding="utf-8")).get(Path(path).name, {}) if f.is_file() else {}


def accept(path, nums, why, who="agent", **k):
    if len(why.strip()) < 6:
        raise ValueError("--why 要寫清楚為什麼不改，審圖的人會看到")
    r = run(path, **k)
    L = {x["n"]: x["say"] for x in (*r["fix"], *r["look"], *r["known"])}
    miss = [n for n in nums if n not in L]
    if miss:
        raise ValueError(f"沒有第 {'、'.join(map(str, miss))} 項，先跑一次 check 看編號")
    f = Path(path).with_name(KNOWN)
    d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    d.setdefault(Path(path).name, {}).update(
        {L[n]: {"why": why.strip(), "who": who, "time": time.strftime("%Y-%m-%d %H:%M")} for n in nums}
    )
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return [L[n] for n in nums]


def forget(path, nums, **k):
    """記錯的拿掉，那一項會重新列出來。"""
    L = {x["n"]: x["say"] for x in run(path, **k)["known"]}
    if miss := [n for n in nums if n not in L]:
        have = "記過的是第 " + "、".join(map(str, sorted(L))) + " 項" if L else "還沒有記過哪一項"
        raise ValueError(f"第 {'、'.join(map(str, miss))} 項沒有記過不改。{have}")
    f = Path(path).with_name(KNOWN)
    d = json.loads(f.read_text(encoding="utf-8"))
    [d[Path(path).name].pop(L[n]) for n in dict.fromkeys(nums)]
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return {n: L[n] for n in nums}


def drawn(R, h):
    """這個編號現在指到的東西：[[種類, 名字, 字, 在哪裡…]]，刪掉了是空的。字的外框要看電腦有什麼字型，只記定位點。"""
    from read import PATHS, Lost

    try:
        L = R.tagged(h)[:20]
    except Lost:
        return []
    at = lambda r: ("x", "y", "x0", "y0", "x1", "y1", "len") if r["kind"] in PATHS else ("x", "y")
    return [[r["kind"], r["name"] or "", r["text"] or "", *(r[k] for k in at(r))] for r in L]


def moved(R, q):
    """記過以後，指的那幾個東西有沒有改過、移過、刪掉。差不到半公釐的是存檔的誤差。"""
    near = lambda a, b: a == b or isinstance(a, float) and isinstance(b, float) and abs(a - b) * R.k < 5e-4
    alike = lambda A, B: len(A) == len(B) and all(len(a) == len(b) and all(map(near, a, b)) for a, b in zip(A, B))
    return any(not alike(was, drawn(R, h)) for h, was in q["at"].items())


def notes(path):
    f = Path(path).with_name(SEEN)
    return f, json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def seen(path):
    """agent 自己看圖看到、記下來的，一條一句。指的東西後來改過的，不再說它是錯的，改成提醒：要再看一次。"""
    from read import Reader

    L = notes(path)[1].get(Path(path).name, [])
    R = L and Reader(path, quiet=True)
    return [f"{MOVED if moved(R, q) else SAW}{q['say']}（物件 {'、'.join('#' + h for h in q['at'])}）" for q in L]


def note(path, pairs, **k):
    """記下看圖看到的：pairs 是 [(編號, 哪裡錯)]。回傳 [(第幾項, 說明, 程式有哪幾項也講到同一個東西)]。"""
    from read import Reader

    R, new = Reader(path, quiet=True), []
    for at, what in pairs:
        ids = [R.tag(r)[1:] for h in re.split(r"[\s,，、]+", at.strip()) if h for r in R.tagged(h.lstrip("#"))[:12]]
        what = " ".join(what.split()).rstrip("。")
        if len(what) < 6:
            raise ValueError(f"「{what}」太短：寫的是什麼、量到的或應該的是什麼，都要說，看的人才判斷得了")
        if not ids or any("|" in h for h in ids):
            raise ValueError(f"「{at}」要是這張圖裡的物件編號。底圖裡的，寫這張圖上碰到它的那一個；沒畫的，寫旁邊的")
        new.append({"say": what, "at": {h: drawn(R, h) for h in ids}, "time": time.strftime("%Y-%m-%d %H:%M")})
    f, d = notes(path)
    L = d.setdefault(Path(path).name, [])
    for q in new:  # 同一個東西再記一次：一樣的、改過以後重看的，在原地換掉，號碼才不會動
        old = (i for i, o in enumerate(L) if o["at"].keys() == q["at"].keys() and (o["say"] == q["say"] or moved(R, o)))
        i = next(old, len(L))
        L[i : i + 1] = [q]
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    r = run(path, **k)
    every, out = [*r["fix"], *r["look"], *r["known"]], []
    for q in new:
        x = next(x for x in every if x["by"] == EYE and x["say"].startswith(f"{SAW}{q['say']}（物件 #{[*q['at']][0]}"))
        hit = lambda s: any(re.search(rf"#{re.escape(h)}(?![\w.])", s) for h in q["at"])
        out.append((x["n"], x["say"], [y["n"] for y in every if y["by"] != EYE and hit(y["say"])]))
    return out


def unsee(path, nums, **k):
    """看錯的、改好的拿掉。"""
    r = run(path, **k)
    N = {x["n"]: x["say"] for a in ("look", "known") for x in r[a] if x["by"] == EYE}
    if miss := [n for n in nums if n not in N]:
        have = "記過的是第 " + "、".join(map(str, sorted(N))) + " 項" if N else "還沒有記過"
        raise ValueError(f"第 {'、'.join(map(str, miss))} 項不是看圖記下來的。{have}")
    f, d = notes(path)
    gone, name = {N[n] for n in nums}, Path(path).name
    d[name] = [q for q, x in zip(d[name], seen(path)) if x not in gone]
    d = {a: L for a, L in d.items() if L}
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n") if d else f.unlink()
    return {n: N[n] for n in nums}


def say(r, all_=False):
    n = lambda k: len(r[k])
    P = {(k, a): [x for x in r[k] if bool(x.get("aside")) == a] for k in ("fix", "look") for a in (False, True)}
    tips = [("要改" if x in P["fix", True] else "看一下", x) for x in (*P["fix", True], *P["look", True])]
    L = [
        f"{r['file']}　要改 {len(P['fix', False])} 項、要看一下 {len(P['look', False])} 項"
        + (f"、提醒 {len(tips)} 項" if tips else "")
        + (f"、已知不改 {n('known')} 項" if r["known"] else "")
        + f"、過了 {n('ok')} 項（{r['sec']} 秒）"
        + ("" if r["need"] else "。沒有找到需求資料夾，沒有拿需求的數字來對")
        + ("。" + r["water"]["why"] if "why" in r["water"] else "")
        + (f"。規定「該附的圖」沒有查：{r['sheets']}" if r["sheets"] else "")
    ]
    line = lambda t, x: f"  {x['n']:>2} {t}　{x['say']}"
    for k, t in (("fix", "要改"), ("look", "看一下")):
        L += few([line(t, x) for x in P[k, False]], all_)
    if tips:
        L += ["     提醒，不是畫錯：送件要附的、出圖設定、沒有算到的"] + few([line(*q) for q in tips], all_)
    if all_:
        L += [line("已知", x) + f"　不改：{x['why']}（{x['who']}，{x['time']}）" for x in r["known"]] + [
            f"     過了　{x['say']}" for x in r["ok"]
        ]
    return "\n".join(L)


def where(a):
    """check 和 known 都有的選項。要一樣，號碼才對得起來。"""
    a.add_argument("--need", metavar="需求資料夾", help="不寫就用圖旁邊的 需求/ 或 input/")
    a.add_argument("--map", metavar="圖層對照.csv", help="base 產生、人確認過的那一份，不寫就在圖旁邊找")
    a.add_argument("--real", action="store_true", help="加上用真的 CAD 開一次")


def main(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py check", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument(
        "dxf", nargs="+", metavar="圖.dxf", help="可以一次給好幾個；給案子的資料夾就全部查，也比不同檔之間的高程"
    )
    where(a)
    a.add_argument("--since", metavar="v1", help="跟存過的這一版比，只列多出來的毛病")
    a.add_argument("--all", action="store_true", help="過了的也列出來")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a = a.parse_args(argv)
    R = []
    from vault import Stop

    for f in a.dxf:
        try:
            if Path(f).is_dir() and not a.since:
                R.append(whole(f, a.need, a.map, a.real))
                if not a.json:
                    print(say_whole(R[-1], a.all))
                continue
            R.append(since(f, a.since, a.need, a.map) if a.since else run(f, a.need, a.map, a.real))
        except (FileNotFoundError, ValueError, Stop) as e:
            print(e, file=sys.stderr)
            return 2
        if not a.json:
            print((say_since if a.since else say)(R[-1], a.all))
    if a.json:
        [r.pop(k, None) for x in R for r in x.get("files", [x]) for k in ("cover", "water")]
        print(json.dumps(R if len(R) > 1 else R[0], ensure_ascii=False))
    return int(any(not r["pass"] for r in R))


def main_known(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py known", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("dxf", metavar="圖.dxf", help="剛剛查過的圖")
    a.add_argument("nums", nargs="*", type=int, metavar="第幾項", help="check 印出來的號碼。不寫就列出記過的")
    a.add_argument("--why", metavar="理由", help="為什麼不改。會印在審圖頁上")
    a.add_argument("--undo", action="store_true", help="記錯了，把這幾項拿掉，重新列出來")
    a.add_argument("--who", default="agent", metavar="誰", help="誰看的，不寫是 agent")
    where(a)
    p_, a = a, a.parse_args(argv)
    k = {"need": a.need, "table": a.map, "real": a.real}
    if a.nums and not a.undo and not a.why:
        p_.error('要寫為什麼不改：--why "理由"')
    if a.undo and not a.nums:
        p_.error("要說拿掉第幾項。記過哪幾項：known 圖.dxf")
    try:
        if a.undo:
            L = [f"拿掉了，第 {n} 項重新列出來：{x}" for n, x in forget(a.dxf, a.nums, **k).items()]
        elif a.nums:  # 印出記的是哪一項，號碼看錯了當場就知道
            L = [f"記下來了，第 {n} 項不改：{x}" for n, x in zip(a.nums, accept(a.dxf, a.nums, a.why, a.who, **k))]
        else:
            L = [
                f"第 {x['n']} 項　{x['say']}　不改：{x['why']}（{x['who']}，{x['time']}）"
                for x in run(a.dxf, **k)["known"]
            ]
    except (ValueError, FileNotFoundError) as e:
        print(e, file=sys.stderr)
        return 2
    print("\n".join(L) or "還沒有記過哪一項")
    return 0


def main_found(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py found", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("dxf", metavar="圖.dxf", help="你看的那張圖")
    a.add_argument(
        "what",
        nargs="*",
        metavar='"#編號" "哪裡錯"',
        help="兩個一組，可以一次給好幾組。編號把有關的都寫上（字和線），其中一個改過，這一條就會變成「要再看一次」。不寫就列出記過的",
    )
    a.add_argument("--undo", action="store_true", help="看錯了、改好了，把這幾項拿掉：後面寫 check 印出來的號碼")
    where(a)
    p_, a = a, a.parse_args(argv)
    from read import Lost
    from ledger import typable

    k = {"need": a.need, "table": a.map, "real": a.real}
    if a.undo and not (a.what and all(x.isdigit() for x in a.what)):
        p_.error("要說拿掉第幾項。記過哪幾項：found 圖.dxf")
    if not a.undo and len(a.what) % 2:
        p_.error('要兩個一組："#編號" "哪裡錯"')
    try:
        if a.undo:
            L = [f"拿掉了，第 {n} 項：{x}" for n, x in unsee(a.dxf, [*map(int, a.what)], **k).items()]
        elif a.what:
            L = []
            for n, x, also in note(a.dxf, [*zip(a.what[::2], a.what[1::2])], **k):
                L.append(f"記下來了，第 {n} 項　{x}")
                if also:
                    L.append(f"  第 {'、'.join(map(str, also))} 項也講到它。是同一件事，就把這一條拿掉：--undo {n}")
            L.append(
                f"審圖頁和 AutoCAD 的清單重做一次就有：python cad.py review {typable(a.dxf)}（他自己要看的加 --open）"
            )
        else:
            r = run(a.dxf, **k)
            L = [f"第 {x['n']} 項　{x['say']}" for t in ("look", "known") for x in r[t] if x["by"] == EYE]
    except (ValueError, FileNotFoundError, Lost) as e:
        print(e, file=sys.stderr)
        return 2
    print("\n".join(L) or '還沒有記過。看到程式沒查到的錯，這樣記：found 圖.dxf "#編號" "哪裡錯"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
