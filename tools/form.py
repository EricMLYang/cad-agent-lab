"""照審查單位的檢查表，一格一格對圖。

    python cad.py form 圖.dxf [--all] [--json] [--csv 檔.csv]

表寫在領域包的 [[form]]，一格一格照原文抄。每一格會說：
    有　　　圖上找得到，附在哪一張、哪個物件
    不合　　找得到，但是比例太小，或算出來不夠
    沒找到　整套圖都沒有
    要人看　程式看不出來，會說看哪裡
    另外附　報告、照片、計算表，不會在圖上
    不適用　圖上沒有這種東西（像沒有抽水機）
**「有」只代表圖上寫了，寫得對不對還是要人看。**

    [[form]]
    name = "表的名字"
    source = "代號"
    when = '出流管制'                          圖上有這些字才用這張表，沒寫就是都用；why 是沒用到的時候要講什麼
    [[form.part]]
    n = "七"
    name = "排水系統縱斷面圖"
    sheet = '縱[斷剖]面'                       圖名長這樣的就是這張
    box = [
      { q = "已確實檢附", sheet = true },
      { q = "比例尺 S≧1/200", scale = 200 },
      { q = "有標示樁號、坡度", text = ['\\d+\\+\\d{3}', '坡度|i='] },     每一個都要找到
      { q = "水理檢核", pour = ["體積", "放流量"] },                       放水算過的
      { q = "最小貯集滯洪量", limit = ["最小貯集滯洪量"] },                 跟規定比過的
      { q = "每條溝至少兩點標溝頂、溝底", ditch = 2 },
      { q = "起抽水位", when = '抽水', text = '起抽' },                     圖上有這些字才適用
      { q = "現況照片", paper = true },                                    圖以外的文件
      { q = "跟現場相符", see = '現況' },                                  要人看，帶他去看這裡
    ]"""

import argparse, csv, json, re, sys, unicodedata
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from han import trad

STATES = ("有", "不合", "沒找到", "要人看", "另外附", "不適用")
MARK = {"有": "✓", "不合": "✗", "沒找到": "✗", "要人看": "？", "另外附": "＋", "不適用": "－"}
HOW = ("sheet", "scale", "text", "pour", "limit", "ditch", "paper", "see")
TITLE = re.compile("圖|平面|剖面|斷面|曲線|照片")


def flat(s):
    return trad(unicodedata.normalize("NFKC", s or "")).replace("\n", " ")


class Set:
    """一套圖：有哪些圖名、各是什麼比例、哪裡寫了什麼。"""

    def __init__(s, path, trial=None):
        import pour
        from read import TEXTS, Reader, short

        if trial is None:
            try:
                trial = pour.trial(path)
            except (ValueError, FileNotFoundError):
                pass
        s.t, s.short = trial, short
        s.R = R = trial.W.R if trial else Reader(path)
        K = {*TEXTS, "MULTILEADER", "ATTRIB", "INSERT", "DIMENSION"}
        s.T = [
            (flat(l), r)
            for r in R.rows("vis = 1 and text != ''")
            if r["kind"] in K
            for l in re.split(r"\n|(?<=。)", r["text"])
            if l.strip()
        ]  # 一行一行比。整段說明混在一起找，兩件不相干的事會被當成同一件
        s.all = "\n".join(t for t, _ in s.T)
        s.facts = defaultdict(list)
        [s.facts[f["k"]].append(f) for c in (s.t.scenes if s.t else []) for f in c["facts"]]

    def on(s, r):
        """印在哪幾張圖上。"""
        P = [s.short(n) for n, *_ in s.R.printed(r)]
        if not P and r["space"] == "Model" and (b := s.R.block(r["x"], r["y"])):
            P = [b["name"]]
        return "、".join(list(dict.fromkeys(P))[:2]) or "印不出來"

    def titles(s, rx):
        """圖名長這樣的：[(圖名, 哪一張, 1 比多少, 物件)]。比例看圖名旁邊的那個視埠；整張圖紙的名字、裡面又有好幾種比例的，就不猜。"""
        from domain import title

        out, many = [], {}
        for sh in s.R.sheets:
            q = sorted({round(x) for x in s.R.scales(sh)}) if sh.get("views") else []
            many[sh["name"]] = len(q) > 1
            if re.search(rx, flat(sh["name"])):
                out.append((flat(sh["name"]), s.short(sh["name"]), q[0] if len(q) == 1 else None, ""))
        for t, r in s.T:
            if not (TITLE.search(t) and re.search(rx, t) and title(t)) or r["x"] is None:
                continue
            for n, X, Y in s.R.printed(r) or []:
                sh = next(q for q in s.R.sheets if q["name"] == n)
                near = lambda v: max(v["box"][0] - X, 0, X - v["box"][2]) + max(v["box"][1] - Y, 0, Y - v["box"][3])
                V = sorted((v for v in sh.get("views", []) if near(v) < 25), key=near)
                whole = many[n] and flat(n).replace(" ", "").endswith(t.replace(" ", ""))
                k = round(1000 * s.R.k / (V[0]["scale"] * sh.get("mm", 1))) if V and not whole else None
                out.append((t, s.short(n), k, s.R.tag(r)))
        seen = {q[1] for q in out if q[3]}
        return [q for q in out if q[3] or q[1] not in seen]  # 圖上寫了圖名的，不用再看配置名

    def find(s, rx):
        return next(((m, t, r) for t, r in s.T if (m := re.search(rx, t, re.I))), None)

    def quote(s, got):
        """找到的那幾個字，帶一點前後文。"""
        m, t, r = got
        a = max(0, min(m.start() - 3, len(t) - 20))
        return f"「{'…' * (a > 0)}{t[a : a + 20].strip()}{'…' * (len(t) > a + 20)}」（{s.on(r)}）"

    def box(s, b, names):
        """一格 → (狀態, 說明, 物件)。"""
        paper = b.get("paper")
        if b.get("when") and not re.search(b["when"], s.all, re.I):
            return "不適用", b.get("why") or "圖上沒有這種東西", []
        if b.get("sheet"):
            L = "、".join(dict.fromkeys(f"{n}（{w}）" for n, w, *_ in names[:4]))
            return ("有", L, [h for *_, h in names[:4] if h]) if names else ("沒找到", "沒有這張圖", [])
        if b.get("scale"):
            if not names:
                return "沒找到", "沒有這張圖", []
            K = [(n, w, k, h) for n, w, k, h in names if k]
            bad = [q for q in K if q[2] > b["scale"]]
            if not K:
                return "要人看", "看不出圖的比例", []
            show = "、".join(dict.fromkeys(f"{n} 1:{k}" for n, _, k, _ in (bad or K)[:3]))
            more = f"，要 1:{b['scale']} 或更大" if bad else ""
            return "不合" if bad else "有", show + more, [h for *_, h in (bad or K)[:3] if h]
        if key := next((k for k in ("limit", "pour") if k in b), None):
            F = [
                f
                for k in (["最低標準"] if key == "limit" else b["pour"])
                for f in s.facts.get(k, [])
                if key == "pour" or any(f["say"].startswith(n + "：") for n in b["limit"])
            ]
            if not F:
                return "另外附" if paper else "要人看", "圖上的數字不夠，程式沒有算", []
            bad = [f for f in F if f["ok"] is False or key == "limit" and f["ok"] is None]
            say = "；".join(f["say"].split("。")[0] for f in (bad or F)[:3])
            at = list(dict.fromkeys("#" + str(h).lstrip("#") for f in (bad or F) for h in f["src"][:2]))[:4]
            return "不合" if bad else "另外附" if paper else "有", say if bad else f"程式照圖上的數字算過：{say}", at
        if b.get("ditch"):
            L = s.t.W.lines if s.t else []
            if not L:
                return "要人看", "沒有讀到縱斷面，程式數不了", []
            bad = [l["name"] for l in L if sum("top" in n and "bed" in n for n in l["nodes"]) < b["ditch"]]
            say = f"{'、'.join(bad)} 標不到 {b['ditch']} 點" if bad else f"{'、'.join(l['name'] for l in L)} 都有"
            return "不合" if bad else "有", say, []
        if b.get("text"):
            need = [b["text"]] if isinstance(b["text"], str) else b["text"]
            got = [s.find(rx) for rx in need]
            say = "、".join(dict.fromkeys(s.quote(g) for g in got[:3] if g))
            at = list(dict.fromkeys(s.R.tag(g[2]) for g in got if g))
            if paper:
                return "另外附", f"報告裡要有。圖上寫了 {say}" if say else "報告裡要有。圖上沒有寫", at
            if all(got):
                return "有", say, at
            lost = "、".join(w for w, g in zip(b.get("words") or need, got) if not g)
            return "沒找到", f"圖上沒有寫{lost}" if say else "圖上都沒有寫", at
        if paper:
            return "另外附", b.get("why") or "圖以外的文件", []
        hit = s.find(b["see"]) if b.get("see") else None
        return "要人看", f"看 {s.quote(hit)}" if hit else "程式看不出來", [s.R.tag(hit[2])] if hit else []


def fill(path, trial=None, all_=False):
    """[{name, cite, rows: [{n, part, q, state, say, at}], count}]。沒有哪一包有檢查表就是空的。用不到的那張有 skip，all_ 是照樣對。"""
    S = Set(path, trial)
    out = []
    for f in S.R.D.forms:
        if f.get("when") and not all_ and not re.search(f["when"], S.all, re.I):
            out.append(
                {
                    "name": f["name"],
                    "cite": S.R.D.cite(f),
                    "rows": [],
                    "count": {},
                    "lost": [],
                    "skip": f.get("why") or "圖上沒有寫到，沒有用這張表",
                }
            )
            continue
        rows = []
        for p in f["part"]:
            names = S.titles(p["sheet"]) if p.get("sheet") else []
            for b in p["box"]:
                state, say, at = S.box({**{k: p[k] for k in ("when", "why") if k in p}, **b}, names)
                rows.append({"n": p["n"], "part": p["name"], "q": b["q"], "state": state, "say": say, "at": at})
        out.append(
            {
                "name": f["name"],
                "cite": S.R.D.cite(f),
                "rows": rows,
                "count": dict(Counter(r["state"] for r in rows)),
                "lost": list(dict.fromkeys(r["part"] for r in rows if r["say"] == "沒有這張圖")),
            }
        )
    return out


def small(path, trial=None):
    """規定了比例的圖，畫得太小的：[(圖名, 1 比多少, 最多 1 比多少, 哪一張, 出處, 物件)]。"""
    S = Set(path, trial)
    out = []
    for r in S.R.D.sheets if S else []:
        if r.get("scale") and r.get("like"):
            out += [
                (n, k, r["scale"], w, S.R.D.cite(r), h) for n, w, k, h in S.titles(r["like"]) if k and k > r["scale"]
            ]
    return list(dict.fromkeys(out))


def report(path):
    """給 check 用：[(過不過, 說明)]，和審圖頁要的整張表。領域包沒有檢查表、圖也沒有規定比例的，什麼都不說。"""
    import pour
    from read import Reader

    D = Reader(path).D
    if not D.forms and not any(r.get("scale") and r.get("like") for r in D.sheets):
        return [], {}
    try:
        t = pour.trial(path)
    except (ValueError, FileNotFoundError):
        t = None
    out, G = [], defaultdict(list)
    for name, k, most, _, src, h in small(path, t):
        G[most, src].append(f"{name} 1:{k}" + (f"（物件 {h}）" if h else ""))
    out += [(None, f"圖畫得太小：{'、'.join(L)}，要 1:{m} 或更大。出處：{src}") for (m, src), L in G.items()]
    F = fill(path, t)
    for f in F:
        if f.get("skip"):
            continue
        bad = f["count"].get("不合", 0) + f["count"].get("沒找到", 0)
        out.append(
            (
                None if bad else True,
                head(f) + (f"。缺的圖：{'、'.join(f['lost'])}" if f["lost"] else "") + "。每一格看 python cad.py form",
            )
        )
    return out, {"forms": F}


def each(path):
    """不合和沒找到的，一格一條。改圖前後拿來比，才說得出哪一格變了。"""
    return [
        f"檢查表 {r['n']}、{r['part']}「{r['q']}」{r['state']}：{r['say']}"
        for f in report(path)[1].get("forms", [])
        for r in f["rows"]
        if r["state"] in ("不合", "沒找到")
    ]


def faults(p):
    """[[form]] 寫得對不對。"""
    out = []
    L = {x.get("name") for x in p.get("limit", [])}
    for f in p.get("form", []):
        n = f.get("name", "？")
        out += [f"檢查表「{n[:20]}」少了 {k}" for k in ("name", "source", "part") if not f.get(k)]
        try:
            re.compile(f.get("when", ""))
        except re.error as e:
            out.append(f"檢查表「{n[:20]}」的 when 寫得不對：{e}")
        for q in f.get("part", []):
            w = f"檢查表「{n[:12]}」第{q.get('n', '？')}項"
            out += [f"{w}少了 {k}" for k in ("n", "name", "box") if not q.get(k)]
            for b in q.get("box", []):
                if not b.get("q"):
                    out.append(f"{w}有一格沒寫 q")
                if any(b.get(k) for k in ("sheet", "scale")) and not q.get("sheet"):
                    out.append(f"{w}「{b.get('q', '')[:14]}」要看圖名，可是這一項沒寫 sheet")
                if lost := [x for x in b.get("limit", []) if not any(x in y for y in L)]:
                    out.append(f"{w}「{b.get('q', '')[:14]}」要對的最低標準「{'、'.join(lost)}」沒有寫在 [[limit]]")
                for rx in filter(
                    None,
                    (
                        q.get("sheet"),
                        b.get("when"),
                        b.get("see"),
                        *([b["text"]] if isinstance(b.get("text"), str) else b.get("text") or []),
                    ),
                ):
                    try:
                        re.compile(rx)
                    except re.error as e:
                        out.append(f"{w}「{rx[:20]}」寫得不對：{e}")
    return out


def head(f):
    c = f["count"]
    if f.get("skip"):
        return f"{f['name']}：沒有用。{f['skip']}"
    return f"{f['name']}：{sum(c.values())} 格，" + "、".join(f"{k} {c[k]}" for k in STATES if c.get(k))


def brief(rows):
    """給人看的：整張圖都沒附的那一項併成一行，不用一格一格說沒有。"""
    out = []
    for _, g in groupby(rows, key=lambda r: (r["n"], r["part"])):
        g = list(g)
        if gone := [r for r in g if r["say"] == "沒有這張圖"]:
            n = len(g) - sum(r["state"] in ("有", "另外附") for r in g)
            g = [{**gone[0], "q": "已檢附", "say": "沒有這張圖" + f"，這一項的 {n} 格都要等圖補上才能對" * (n > 1)}] + [
                r for r in g if r["state"] in ("有", "另外附")
            ]
        out += g
    return out


def tell(f, all_=False):
    if f.get("skip"):
        return head(f) + "。要照樣對，加 --all"
    out, last = [head(f), *([f"  缺的圖：{'、'.join(f['lost'])}"] if f["lost"] else []), f"  依據：{f['cite']}"], None
    for r in brief(f["rows"]):
        if not all_ and r["state"] in ("有", "不適用"):
            continue
        if r["n"] != last:
            out.append(f"\n{r['n']}、{r['part']}")
            last = r["n"]
        out.append(
            f"  {MARK[r['state']]} {r['state']}　{r['q']}　{r['say']}" + (f"　{'、'.join(r['at'])}" if r["at"] else "")
        )
    return "\n".join(out)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("dxf", metavar="圖", help="一張圖，DXF 或 DWG")
    a.add_argument("--all", action="store_true", help="「有」和「不適用」的也列出來，用不到的表也照樣對")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a.add_argument("--csv", help="存成表格，Excel 打得開")
    a = a.parse_args(argv)
    F = fill(a.dxf, all_=a.all)
    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as o:
            w = csv.writer(o)
            w.writerow(["表", "項", "內容", "檢查什麼", "結果", "說明", "物件"])
            [
                w.writerow([f["name"], r["n"], r["part"], r["q"], r["state"], r["say"], "、".join(r["at"])])
                for f in F
                for r in f["rows"]
            ]
    if a.json:
        print(json.dumps(F, ensure_ascii=False, indent=1))
    elif not F:
        print(
            "現在用的領域包都沒有審查單位的檢查表。在包裡加 [[form]]，寫法看 python cad.py form --help；換一包用 --domain"
        )
    else:
        print("\n\n".join(tell(f, a.all) for f in F))
        print(
            "\n「有」只代表圖上寫了，寫得對不對還是要人看。"
            + (f"　表格存在 {a.csv}" if a.csv else "　加 --all 看全部，--csv 檔.csv 存成表格")
        )
    return 1 if any(r["state"] in ("不合", "沒找到") for f in F for r in f["rows"]) else 0


if __name__ == "__main__":
    sys.exit(main())
