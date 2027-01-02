"""領域包：換一種專業、一個機關或一家事務所，只換 domains/ 裡的資料夾，程式不用動。
用法：
    python cad.py domain                        有哪些包、多久沒對過出處
    python cad.py domain 圖或案子                這張圖用哪幾包、為什麼、動手前要讀什麼、哪些規定要自己看
    python cad.py know 沉砂池 --for 圖或案子      查規定：寫了什麼、出處、哪一頁、什麼時候查的
    python cad.py domain new my-office           從空白的開始做一包（放 work/domains/，不進 git；要公開的再搬到 domains/）
    python cad.py domain check [包]              查這一包寫得對不對：有數字的都要有出處

一包是一個資料夾，裡面一個 pack.toml，可以再放給 agent 讀的 .md 和 checks.py。欄位看 domains/_template/pack.toml。
用哪幾包：環境變數 CAD_DOMAIN（cad.py 的 --domain）最先；再來是圖的旁邊（一路往上找）有 case.toml 就照裡面的 domains = ["tw-site-drainage", "某事務所"]。後面的蓋前面的，所以照「國家 → 專業 → 縣市 → 事務所 → 案子」排。
case.toml 自己也可以寫 words、rule 這些，只有這個案子用。"""

import argparse, csv, datetime, functools, importlib, importlib.util, itertools, json, os, re, shutil, sys, tomllib, unicodedata
from collections import Counter, OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from han import trad
from records import rel, wording

ROOT = Path(__file__).resolve().parents[1]


def usual():
    """沒有人指定時用哪幾包：寫在 pyproject.toml 的 [tool.cad]。"""
    f = ROOT / "pyproject.toml"
    return (
        (tomllib.loads(f.read_text(encoding="utf-8")) if f.is_file() else {})
        .get("tool", {})
        .get("cad", {})
        .get("domains", ["tw-base"])
    )


DEFAULT = usual()
SET = (
    [],
    [],
)  # 整個資料夾一起查的時候：(這一張認不出來的話跟著別張用哪幾包, 同一套的其他檔)。平面圖和縱斷面分兩個檔，是同一套圖
OLD = 180  # 超過這麼多天沒對過出處就提醒
KEYS = {
    "id",
    "name",
    "version",
    "checked",
    "scope",
    "needs",
    "read",
    "source",
    "layer",
    "codes",
    "grid",
    "use",
    "need",
    "words",
    "sheet",
    "draw",
    "rule",
    "severe",
    "ask",
    "checks",
    "landmarks",
    "mine",
    "inside",
    "joins",
    "domains",
    "detect",
    "maybe",
    "site",
    "walls",
    "pour",
    "limit",
    "form",
    "units",
    "frames",
    "hand",
}


class Bad(Exception):
    pass


def places():
    return [
        ROOT / "domains",
        ROOT / "work/domains",
        *(Path(p) for p in os.environ.get("CAD_DOMAINS", "").split(os.pathsep) if p),
    ]


def available():
    return OrderedDict(
        (f.parent.name, f) for d in places() for f in sorted(d.glob("*/pack.toml")) if not f.parent.name.startswith("_")
    )


def read(f):
    try:
        return tomllib.loads(wording(f))
    except tomllib.TOMLDecodeError as e:
        raise Bad(f"{f} 格式不對：{e}") from None


def case(near):
    """圖旁邊的 case.toml，一路往上找到 repo 的根目錄為止。"""
    p = Path(near).resolve()
    for d in [p, *p.parents]:
        if (d / "case.toml").is_file():
            return d / "case.toml"
        if d in (ROOT, Path.home()):
            break


def home(near):
    """產生的東西放哪裡：案子的資料夾，沒有案子就放檔案旁邊。不放在下指令的地方，免得真實案件的東西跑進公開的 repo。"""
    f, p = case(near), Path(near).resolve()
    return f.parent if f else p if p.is_dir() else p.parent


def needs(near):
    """對方給的文件放哪個資料夾：case.toml 寫的 brief，或旁邊叫 需求、input 的。沒有是 None。"""
    p = Path(near).resolve()
    d = p if p.is_dir() else p.parent
    f = case(d)
    if own := read(f).get("brief") if f else None:
        return f.parent / own
    return next((q for r in (d, d.parent) for n in ("需求", "input") if (q := r / n).is_dir()), None)


def origin(p):
    """p 是對方給的原檔（放在 需求/ 裡）的話，回傳案子的資料夾；不是就 None。原檔不改，要改的複製出來。"""
    p, n = Path(p).resolve(), needs(p)
    return home(n.resolve().parent) if n and p.is_relative_to(n.resolve()) else None


def norm(s):
    from index import norm

    return norm(s)


SHAPE = {
    "表": (dict, "use need codes pour block thing hand"),
    "一串": (
        list,
        "words layer sheet rule limit form ask draw source severe checks needs inside joins domains read landmarks grid",
    ),
    "一段字": (str, "mine walls brief title name scope"),
}


def misfit(p):
    return [
        f"「{k}」要寫成{w}" for w, (t, ks) in SHAPE.items() for k in ks.split() if k in p and not isinstance(p[k], t)
    ]


class Domain:
    """疊好的一組包。"""

    def __init__(s, ids=None, near=None):
        have = available()
        f = case(near) if near else None
        own = read(f) if f else {}
        env = [i.strip() for i in os.environ.get("CAD_DOMAIN", "").split(",") if i.strip()]
        s.picked = ids is not None or bool(env) or "domains" in own
        ids = list(ids if ids is not None else env or own.get("domains", DEFAULT))
        s.packs = []
        seen = set()  # picked：有人選過，不是用預設的

        def take(i, why=""):
            i = next((k for k, p in have.items() if i in (k, read(p).get("name"))), i)
            if i in seen:
                return
            seen.add(i)
            if i not in have:
                raise Bad(f"沒有「{i}」這一包{why}。有的是：{'、'.join(have)}")
            p = read(have[i])
            [take(n, f"（{i} 要用）") for n in p.get("needs", [])]
            s.packs.append((p, have[i].parent))

        for i in ids:
            take(i)
        if own:
            s.packs.append(({"id": f"case:{f.parent.name}", "name": own.get("name", f.parent.name), **own}, f.parent))
        s.ids = [p["id"] for p, _ in s.packs]
        s.name = "、".join(p["name"] for p, _ in s.packs if p["id"] != "tw-base") or "共通"
        every = lambda k: [x for p, _ in s.packs for x in p.get(k, [])]
        for p, d in s.packs:
            if w := misfit(p):
                raise Bad(f"{d / ('case.toml' if p['id'].startswith('case:') else 'pack.toml')} 寫錯了：{'；'.join(w)}")
        s.use, s.need = {}, {}
        for p, _ in s.packs:
            s.use |= p.get("use", {})
            s.need |= p.get("need", {})
        L = OrderedDict()
        for x in every("layer"):
            o = L.get(x["name"], {})
            L[x["name"]] = {
                "name": x["name"],
                **{k: (f"{o[k]}|{x[k]}" if k in o and k in x else x.get(k) or o.get(k)) for k in ("layer", "text")},
            }  # 同一類寫在好幾包的，合起來認
        new = [[x["name"] for x in p.get("layer", [])] for p, _ in s.packs]
        rank = {}
        for i, names in enumerate(new):
            [rank.setdefault(n, (-i, j)) for j, n in enumerate(names)]
        s.kind = OrderedDict(
            (n, (s.use.get(n, "參考"), L[n]["layer"], L[n]["text"])) for n in sorted(L, key=rank.get)
        )  # 後加的包自己的類別先認：游泳池的「池壁」不能被共通的「牆」搶走
        s.groups = [list(dict.fromkeys(g)) for g in every("words")]
        s.sheets, s.draws, s.rules, s.asks, s.limits, s.forms = (
            [{**x, "pack": p["id"]} for p, _ in s.packs for x in p.get(k, [])]
            for k in ("sheet", "draw", "rule", "ask", "limit", "form")
        )
        last = lambda L: [
            x
            for x in L
            if x["pack"] == {q["name"]: q["pack"] for q in L if q.get("name")}.get(x.get("name"), x["pack"])
        ]  # 同一個名字，後面的包說了算：縣市蓋過中央，案子蓋過縣市
        s.sheets, s.limits, s.forms = last(s.sheets), last(s.limits), last(s.forms)
        s.severe = list(dict.fromkeys(every("severe")))
        s.sources = {(p["id"], x["id"]): x for p, _ in s.packs for x in p.get("source", [])}
        s.landmarks = every("landmarks")
        s.grids = every("grid")
        s.codes = [
            (c.get("name", "圖層編碼"), c["like"], codebook(d / c["file"])) for p, d in s.packs if (c := p.get("codes"))
        ]
        s.mine, s.walls = ("|".join(p[k] for p, _ in s.packs if p.get(k)) for k in ("mine", "walls"))
        s.sites = {p["id"]: p["site"] for p, _ in s.packs if p.get("site")}
        s.inside, s.joins = set(every("inside")), tuple(every("joins"))
        s.docs = [d / x for p, d in s.packs for x in p.get("read", [])]
        s.blocks, s.things = ({k: v for p, _ in s.packs for k, v in p.get(t, {}).items()} for t in ("block", "thing"))
        s.hand = {}  # 審查意見歸誰：每一包的字合起來
        for p, _ in s.packs:
            for k, v in p.get("hand", {}).items():
                s.hand[k] = f"{s.hand[k]}|{v}" if k in s.hand else v
        s.pour = {
            "read": [],
            "same": {},
            "not": {},
            "table": {},
            "assume": {},
            "set": {},
            "severe": {},
        }  # 放水（tools/pour.py）怎麼認圖上的字
        for p, q in ((p, p.get("pour", {})) for p, _ in s.packs):
            s.pour["read"] += [x for x in q.get("read", []) if x not in s.pour["read"]]
            [s.pour[t].setdefault(k, []).extend(v) for t in ("table", "same", "not") for k, v in q.get(t, {}).items()]
            s.pour["assume"] |= {k: {**v, "pack": p["id"]} for k, v in q.get("assume", {}).items()}
            s.pour["set"] |= q.get("set", {})
            s.pour["severe"] |= {k: w for w, K in q.get("severe", {}).items() for k in K}

    # ---- 找字 ----
    def words(s, q, most=60):
        """一種說法 → 所有可能的說法（都統一過），自己排第一。「既有陰井」會變成「現有集水井」這種組合。"""
        out = OrderedDict([(norm(q), None)])
        for _ in range(2):
            for x in list(out):
                for g in s.groups:
                    N = [norm(w) for w in g]
                    for w in sorted(N, key=len, reverse=True):  # 先比長的：「樹木」是一個詞，不是「樹」後面多一個字
                        if m := re.search(edge(w), x):
                            for v in N:
                                out.setdefault(x[: m.start()] + v + x[m.end() :])
                            break
                    if len(out) >= most:
                        return list(out)[:most]
        return list(out)

    # ---- 查規定 ----
    def excused(s, names, lines):
        """沒附的圖裡，圖上寫了為什麼沒附的：[(圖名, 圖上那句)]。"""
        W = [l.strip() for l in map(trad, lines) if NONE.search(l)]
        return [
            (x["name"], w)
            for x in s.missing(names)
            if (w := next((l for l in W if re.search(x["like"], l) or x["name"][:4] in l), None))
        ]

    def lacking(s, names, lines=()):
        """該附而找不到的圖，一句一句。條件和出處一樣的併在一起。lines 是圖上的每一行字，寫了為什麼沒附的不算。"""
        groups, told = OrderedDict(), {n for n, _ in s.excused(names, lines)}
        for x in (x for x in s.missing(names) if x["name"] not in told):
            name = x["name"] + (f"（{x['at']}）" if x.get("at") else "")
            groups.setdefault((x.get("when", ""), s.cite({**x, "at": ""})), []).append(name)
        return [
            (f"{when}的，還要有" if when else "還要有") + "、".join(L) + f"，這套找不到。出處：{src}"
            for (when, src), L in groups.items()
        ]

    def cite(s, x):
        """出處寫成一行。"""
        q = s.sources.get((x.get("pack"), x.get("source")))
        at = x.get("at", "")
        return (
            f"{q['name']}{'（' + q['by'] + '，' + str(q['date']) + '）' if q.get('by') else ''}{' ' + at if at else ''}，{q.get('read', '')} 讀的"
            if q
            else f"{'這個案子自己定的' if str(x.get('pack', '')).startswith('case:') else '這套工具自己訂的，不是規定'}{'，' + at if at else ''}"
            if x.get("source") == "self"
            else "**沒有出處**"
        )

    def hit(s, q):
        """q 換成一個「這段字有沒有提到」的函式。整句找不到，就看每個詞是不是都有：「縱斷面 比例」。"""
        W = [[re.compile(edge(w)) for w in s.words(x)] for x in dict.fromkeys([q, *q.split()])]

        def f(*t):
            t = norm(" ".join(map(str, t)))
            has = [any(w.search(t) for w in L) for L in W]
            return has[0] or len(W) > 1 and all(has[1:])

        return f

    def written(s, q, near=None):
        """動手前要讀的文件、共通畫法，和案子的需求裡，哪幾行提到 q。"""
        import ledger

        hit, out = s.hit(q), []
        plain = lambda l: (
            re.sub(r"\*\*|`|^[\s>#-]+|\[([^\]]*)\]\([^)]*\)", r"\1", l.strip().strip("|")).replace("|", "｜").strip()
        )
        need = needs(near) if near else None
        F = [("需求", f, rel(f, need)) for f in sorted(need.rglob("*")) if f.suffix.lower() in DOCS] if need else []
        for f in dict.fromkeys(d.resolve() for d in [*s.docs, ROOT / "common/cad-standard.md"] if d.is_file()):
            F.append(("文件", f, rel(f, ROOT) if f.is_relative_to(ROOT) else f.name))
        for what, f, name in F:
            try:
                L = ledger.pages(f)
            except Exception as e:
                out.append(
                    {
                        "what": what,
                        "say": f"{name} 讀不到字，**沒有查**：{str(e)[:80]}",
                        "when": "",
                        "from": str(name),
                        "check": "",
                    }
                )
                continue
            L = [(at, p) for at, t in L for l in t.splitlines() if (p := plain(l))]
            bar = [bool(re.fullmatch(r"[\s｜:-]+", p)) for _, p in L]
            for i, (at, p) in enumerate(L):
                if bar[i] or not hit(p):
                    continue
                if bar[i + 1 : i + 2] == [True]:  # 表頭：連下面幾列一起給，不然只看到欄名
                    p += "：" + "；".join(q for _, q in itertools.takewhile(lambda x: "｜" in x[1], L[i + 2 : i + 12]))
                out.append(
                    {
                        "what": what,
                        "say": p[:260] + ("…" if len(p) > 260 else ""),
                        "when": "",
                        "from": f"{name} {at}",
                        "check": "",
                    }
                )
        return out

    def close(s, q):
        """一條都對不上的時候，字最像的幾條：多打了「是否」「怎麼」就查不到，會被當成沒有規定。"""
        pair = lambda t: {
            w[i : i + 2]
            for w in re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9.]+", norm(t))
            for i in range(max(1, len(w) - 1))
        }
        want = pair(q)
        for least in (0.9, 0.8, 0.7, 0.6, 0.5) if len(want) > 2 else ():
            if L := s.know(q, lambda *t: len(want & pair(" ".join(map(str, t)))) >= least * len(want)):
                return L[:3]
        return []

    def know(s, q, hit=None):
        """領域包裡的規定、最低標準、該附的圖、檢查表、圖層顏色。文件和需求用 written 查。"""
        hit = hit or s.hit(q)
        out = []
        out += [
            {"what": "規定", "say": r["say"], "when": r.get("when", ""), "from": s.cite(r), "check": r.get("check", "")}
            for r in s.rules
            if hit(r["say"], r.get("about", ""), r.get("when", ""))
        ]
        out += [
            {
                "what": "最低標準",
                "say": f"{r['name']}：{r['test']}" + (f"。{r['fail']}" if r.get("fail") else ""),
                "when": "，".join(filter(None, (r.get("pick"), r.get("road"), r.get("given"), r.get("when")))),
                "from": s.cite(r),
                "check": "程式",
            }
            for r in s.limits
            if hit(r["name"], r["test"], r.get("about", ""), r.get("road", ""))
        ]
        out += [
            {
                "what": "該附的圖",
                "say": r["name"]
                + (f"：{r['shows']}" if r.get("shows") else "")
                + (f"。比例不能小於 1/{r['scale']}" if r.get("scale") else ""),
                "when": r.get("when", ""),
                "from": s.cite(r),
                "check": "程式",
            }
            for r in s.sheets
            if hit(r["name"], r.get("shows", ""), *([f"1/{r['scale']}"] if r.get("scale") else []))
            or r.get("scale")
            and hit(r["name"], "比例")
            and not hit("比例")
        ]
        for f in s.forms:  # 審查單位的檢查表：同一項裡提到的那幾格併成一行
            for p in f["part"]:
                L = [b["q"] for b in p["box"] if hit(b["q"], p["name"]) and (hit(b["q"]) or not hit(p["name"]))]
                if L or hit(p["name"]):
                    out.append(
                        {
                            "what": "檢查表",
                            "say": f"{p['name']}：{'；'.join(L or [b['q'] for b in p['box']])}",
                            "when": "",
                            "from": s.cite({**f, "at": f"第 {p['n']} 項"}),
                            "check": "程式",
                        }
                    )
        if hit("比例"):  # 只問比例，同樣比例的併成一行
            G = OrderedDict()
            [
                G.setdefault((r["scale"], r.get("when", ""), s.cite({**r, "at": ""})), []).append(r["name"])
                for r in s.sheets
                if r.get("scale")
            ]
            out += [
                {
                    "what": "該附的圖",
                    "say": f"比例不能小於 1/{k}：{'、'.join(L)}",
                    "when": w,
                    "from": c,
                    "check": "程式",
                }
                for (k, w, c), L in G.items()
            ]
        out += [
            {
                "what": "圖層",
                "say": f"{r['layer']}：色號 {r['color']}（{r.get('rgb', '')}），{r.get('how', '')}",
                "when": r.get("when_say", ""),
                "from": s.cite(r),
                "check": "程式",
            }
            for r in s.draws
            if hit(r["layer"], r.get("how", ""))
        ]
        return out

    @property
    def due(s):
        """查得出有沒有附的圖：寫了 like 的才認得出來。一種都沒有，就是沒有清單可以對，不能說都有。"""
        return [r for r in s.sheets if r.get("like")]

    def missing(s, names):
        """照圖名看，該附的圖有沒有少。"""
        t = trad(" ".join(names))
        return [r for r in s.due if not re.search(r["like"], t, re.I)]

    def stale(s, today=None):
        t = today or datetime.date.today()
        return [
            (p["name"], (t - p["checked"]).days)
            for p, _ in s.packs
            if isinstance(p.get("checked"), datetime.date) and (t - p["checked"]).days > OLD
        ]

    def checks(s):
        """這幾包要跑的檢查：[(名字, 函式)]。「number_check:slopes」是核心現成的，「checks.py:xx」是包自己帶的。"""
        out = []
        for p, d in s.packs:
            for c in p.get("checks", []):
                mod, fn = c.split(":")
                if mod.endswith(".py"):
                    sp = importlib.util.spec_from_file_location(
                        f"pack_{re.sub(r'[^0-9A-Za-z]', '_', p['id'])}_{Path(mod).stem}", d / mod
                    )
                    m = importlib.util.module_from_spec(sp)
                    sp.loader.exec_module(m)
                else:
                    m = importlib.import_module(mod)
                out.append((c, getattr(m, fn)))
        return out


def grid(D, e, n):
    """這一點（公尺）落在哪一種國家坐標的範圍裡，都不是就回空字串。"""
    return next((g["name"] for g in D.grids if g["e"][0] < e < g["e"][1] and g["n"][0] < n < g["n"][1]), "")


def edge(w):
    """英文和數字要整個字才算，不然 FL 會中 FLOOR、B1 會中 B12。中文不用。"""
    q = re.sub(r"\\? ", " ?", re.escape(w))
    q = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ?", q)  # B2 也要找得到 B 2，DN600 也要找得到 DN 600
    return (
        ("(?<![a-z0-9])" if re.match("[a-z0-9]", w) else "") + q + ("(?![a-z0-9])" if re.search("[a-z0-9]$", w) else "")
    )


def sense(names):
    """看圖名就知道要用的包：包裡寫 detect = '水土保持設施配置'，圖名或圖上的字有，就算。"""
    t = trad("\n".join(dict.fromkeys(names)))
    return [i for i, f in available().items() if (d := read(f).get("detect")) and re.search(d, t)]


def same(s):
    """看起來一樣、內碼不同的字（從 PDF 貼來的「路」、全形英數）換成一般的字，簡體換成繁體，再比。"""
    return trad(unicodedata.normalize("NFKC", s))


def by_name(KIND, s):
    s = same(s)
    return next((k for k, (_, n, _) in KIND.items() if n and re.search(n, s, re.I)), None)


@functools.lru_cache(None)
def codebook(f):
    """圖層編碼表：編碼、名稱兩欄的 CSV。"""
    with open(f, encoding="utf-8") as h:
        return {r["編碼"]: r["名稱"] for r in csv.DictReader(h)}


def guess(D, layer, texts, types):
    """回傳（是什麼, 怎麼猜的, 多確定）。D 是領域包。"""
    KIND = D.kind
    layer, texts = same(layer), [same(t) for t in texts]
    for book, like, table in D.codes:
        m = re.match(rf"\s*({like})(?:\s*_\s*(.*))?$", layer)  # 編碼，或「編碼_名稱」
        if m and (own := m[2] or table.get(m[1], "")):
            return (by_name(KIND, own) or f"其他（{own}）"), f"{book} {m[1]}：{own}", "高"
    name = by_name(KIND, layer)
    hit = Counter(k for t in texts for k, (_, _, p) in KIND.items() if p and re.search(p, t))
    top = hit.most_common(1)[0] if hit else None
    total = sum(types.values())
    if types["DIMENSION"] > 0.5 * total:
        return "尺寸", "大部分是標註物件", "高"
    said = (
        f"圖上的字：{'、'.join([t for t in dict.fromkeys(texts) if re.search(KIND[top[0]][2], t)][:3])}" if top else ""
    )
    if name and top and top[0] == name:
        return name, "圖層名稱和" + said, "高"
    if name in ("文字", "尺寸", "填充", "圖框、圖簽", "軸線"):
        return name, "圖層名稱", "中"
    if name and top and top[1] >= 2:
        return name, f"圖層名稱；但{said}，像「{top[0]}」", "低"
    if name:
        return name, "圖層名稱", "中"
    if top and top[1] >= max(2, 0.3 * len(texts)):
        return top[0], said, "中"
    if top and top[1] >= 0.6 * len(texts):
        return top[0], said, "低"
    if types["HATCH"] > 0.6 * total:
        return "填充", "大部分是填充", "中"
    return "不知道", said and f"只有{said}", ""


def load(ids=None, near=None):
    return Domain([i.strip() for i in ids.split(",")] if isinstance(ids, str) else ids, near)


def fit(near, names, layers=()):
    """這張圖該用哪幾包：有人指定就照指定的；沒指定就看圖名、圖上的字認。認不出來的，圖上有預設那一包 maybe 裡的字才先拿來用，
    不然只用共通的：一張機械零件圖，不要拿排水的規定去查。names 可以給函式，用到才去讀。"""
    D = load(near=near)
    names = [] if D.picked else list(names() if callable(names) else names)
    seen = sense(names) or [i for i in SET[0] if not D.picked]
    if any(i not in D.ids for i in seen):  # 認出是別的專業，預設的專業就不要了；認出來的那一包要用的會自己帶進來
        guess = [i for i in D.ids if i in DEFAULT and i not in seen and read(available()[i]).get("detect")]
        return load([*(i for i in D.ids if not i.startswith("case:") and i not in guess), *seen], near)
    layers = (
        [] if D.picked or seen else list(layers() if callable(layers) else layers)
    )  # 圖上沒有字的，看圖層：C-DRAN 就是排水
    if (names or layers) and not seen and not D.picked:
        T, P = (
            trad("\n".join(dict.fromkeys([*names, *layers]))),
            {i: read(available()[i]) for i in D.ids if i in DEFAULT},
        )
        far = [i for i, p in P.items() if p.get("detect") and not re.search(p.get("maybe", ""), T, re.I)]
        D = load([i for i in D.ids if not i.startswith("case:") and i not in far], near) if far else D
        D.picked = False
    D.picked = D.picked or bool(seen)  # 圖上的字就認得出是這一種，跟有人選過一樣，「該附的圖」才查得了
    return D


def of(path, doc):
    """一張打開的圖（ezdxf）該用哪幾包。每一支工具都走這裡，才不會各用各的。"""
    from records import said

    return fit(
        path,
        lambda: [
            *doc.layout_names(),
            *(t.replace("\n", "") for l in doc.layouts for e in l.query("TEXT MTEXT") if len(t := said(e)) <= 40),
        ],
        lambda: {e.dxf.layer for l in doc.layouts for e in l},
    )


NONE = re.compile("沒有|沒附|沒畫|不附|不畫|不另|未附|未畫|免附|免畫|另附|另案|併入")


def title(t):
    """這行字是圖名嗎。「7. 沒有集水分區圖，照計算書」「詳 D-03 剖面圖」是一句話，不是圖名。"""
    t = re.sub(r"^\s*圖名\s*[:：]?", "", trad(t))
    if m := re.match(r"\s*[(（]?\d+[.)、）]\s*(?=\D)", t):  # 說明的第幾條。很短、又用「圖」結尾的，還是圖名
        t = t[m.end() :].strip()
        if len(t) > 16 or not t.endswith("圖"):
            return False
    return (
        len(t) <= 40
        and not re.search(
            r"[。，,；;？?]|(?<!\d)[:：]|[:：](?!\s*\d)|^\s*[詳見依照參如]|[詳見照依如]\s*[A-Za-z]{1,3}-?\d", t
        )
        and not NONE.search(t)
    )


BY = ("放水", "碰撞", "該附的圖", "舊數字")  # [[ask]] 的 by：程式做了這一種，就不用再問人


def wants(q, T):
    """圖上有沒有這一題要的字。when 是一條，或好幾條（每一條都要有）。"""
    K = q.get("when") or []
    return all(re.search(k, T, re.I) for k in ([K] if isinstance(K, str) else K))


def whole(D, q, T):
    """這一題問的是整個基地，這張圖看起來是不是。沒有人選過專業、圖上也找不到那一包 site 的字，就只是一張詳圖。"""
    return D.picked or not (K := D.sites.get(q["pack"])) or bool(re.search(K, T, re.I))


def mentioned(words, T):
    """圖上提過其中任何一個沒有。「平台…排水」是兩個詞離得很近（15 個字以內）。"""
    T = re.sub(r"[ \t\u3000]+", "", T)
    return any(re.search(".{0,15}".join(map(re.escape, w.replace(" ", "").split("…"))), T, re.I) for w in words)


def asked(p):
    """審圖頁要問的寫得對不對。"""
    out = []
    for x in p.get("ask", []):
        n = x.get("q", "？")[:30]
        out += [f"題目「{n}」少了 {k}" for k in ("kind", "q") if not x.get(k)]
        if x.get("by") and x["by"] not in BY:
            out.append(f"題目「{n}」的 by 不認得「{x['by']}」，只有{'、'.join(BY)}")
        for k in ("when", "see"):
            try:
                wants({"when": x.get(k)}, "")
            except re.error as e:
                out.append(f"題目「{n}」的 {k} 寫得不對：{e}")
        if not x.get("source") and not x.get("open"):
            out.append(f"題目「{n}」沒寫 source，看的人不知道為什麼要問。自己的做法寫 self")
        if "unless" in x and not (isinstance(x["unless"], list) and x["unless"] and x.get("when")):
            out.append(f'題目「{n}」的 unless 要寫成 ["字", "字"]，也要寫 when，不然每一張圖都會問')
        if x.get("source") not in (None, "self", *(s.get("id") for s in p.get("source", []))):
            out.append(f"題目「{n}」的出處 {x['source']} 不在 [[source]] 裡")
    return out


def poured(p, S):
    """[pour] 放水要讀的寫法對不對：名字程式用不用得到、常用值有沒有出處、別種叫法有沒有重複。"""
    q = p.get("pour", {})
    if not q:
        return []
    from pour import NAMES, pattern, words

    out = [
        f"[pour] 不認得的欄位 {k}" for k in q if k not in ("read", "same", "not", "table", "assume", "severe", "set")
    ]
    for w in q.get("read", []):
        try:
            names = [n for k, _ in pattern(w, words(q.get("same", {})))[1] for n in k.split("|") if n]
        except (re.error, ValueError, IndexError) as e:
            out.append(f"放水的寫法「{w[:30]}」不對：{e}")
            continue
        if "{" not in w:
            out.append(f"放水的寫法「{w[:30]}」沒有 {{名字}}，不知道要讀哪個數字")
        out += [f"放水的寫法「{w[:30]}」裡的「{n}」程式用不到" for n in names if n not in NAMES]
    for k, x in q.get("assume", {}).items():
        out += [f"常用值「{k}」程式用不到"] if k not in NAMES else []
        if not (isinstance(x, dict) and isinstance(x.get("v"), (int, float)) and x.get("source") in S - {"self"}):
            out.append(f"常用值「{k}」要有 v（數字）和 source（列在 source 裡的出處）")
    whose = {}
    for k, L in q.get("same", {}).items():
        for w in L:
            if (a := whose.setdefault(re.sub(r"[\s.]", "", same(w)).lower(), k)) != k:
                out.append(f"「{w}」同時寫成「{a}」和「{k}」的別種叫法，會分不清")
    return out


def faults(f):
    """這一包哪裡寫得不對。"""
    try:
        p = read(f)
    except Bad as e:
        return [str(e)]
    d = Path(f).parent
    blank = read(ROOT / "domains/_template/pack.toml")
    if left := [k for k, v in p.items() if v and v == blank.get(k) and k not in ("needs", "version")]:
        return [f"還是範本的內容，沒有填：{'、'.join(left)}。用不到的整段刪掉；checked 對過出處再寫那一天"]
    out = [f"少了 {k}" for k in ("id", "name", "version", "checked", "scope") if not p.get(k)] + [
        f"不認得的欄位 {k}" for k in p if k not in KEYS
    ]
    S = {x.get("id") for x in p.get("source", [])} | {"self"}
    if p.get("id") != d.name:
        out.append(f"id「{p.get('id')}」跟資料夾名稱「{d.name}」不一樣")
    import form, limits

    out += limits.faults(p) + form.faults(p)
    for k in ("rule", "sheet", "draw", "limit", "form"):
        for x in p.get(k, []):
            n = x.get("say") or x.get("name") or x.get("layer") or "？"
            if x.get("source") not in S:
                out.append(
                    f"「{n[:30]}」沒有出處"
                    if not x.get("source")
                    else f"「{n[:30]}」的出處 {x['source']} 沒有列在 source"
                )
            if (
                k == "rule"
                and x.get("source") == "self"
                and re.search(r"\d+(\.\d+)?\s*(%|cm|mm|m\b|公尺|公分|公釐|公頃|m2|㎡|倍|年|小時|cms)", x["say"])
            ):
                out.append(f"「{n[:30]}」有數字，出處不能只寫 self")
    for x in p.get("source", []):
        out += [f"出處 {x.get('id')} 少了 {k}" for k in ("name", "url", "read") if not x.get(k)]
    for x in [
        *(y.get(k) for y in p.get("layer", []) for k in ("layer", "text")),
        *p.get("landmarks", []),
        p.get("mine"),
        p.get("walls"),
        *(y.get("like") for y in p.get("sheet", [])),
        (p.get("codes") or {}).get("like"),
    ]:
        try:
            re.compile(x or "")
        except re.error as e:
            out.append(f"寫法「{x[:30]}」不對：{e}")
    out += [f"要讀的檔 {x} 不在" for x in p.get("read", []) if not (d / x).is_file()]
    out += asked(p) + poured(p, S)
    if (c := p.get("codes")) and not (c.get("like") and c.get("file") and (d / c["file"]).is_file()):
        out.append("codes 要有 file（編碼表，要在包裡）和 like（編碼長怎樣）")
    out += [
        f"grid「{g.get('name', '？')}」要有 name、e、n，範圍各兩個數"
        for g in p.get("grid", [])
        if not (g.get("name") and all(len(g.get(k, [])) == 2 for k in "en"))
    ]
    have = available()
    out += [f"要用的包 {x} 不在" for x in p.get("needs", []) if x not in have]
    if not out:
        try:
            Domain([p["id"]]).checks() if p["id"] in have else None
        except Exception as e:
            out.append(f"檢查載不進來：{type(e).__name__} {e}")
    return out


DOCS = (".md", ".txt", ".pdf", ".docx", ".xlsx", ".csv")  # 需求資料夾裡找字的


def told(near):
    """對方給的文件裡的字，拿來認這個案子是哪一種。PDF 抽出來的字中間常有空格，去掉再比。讀不到的先跳過，know 和 check 會說。"""
    import ledger

    out = []
    for f in sorted(need.rglob("*")) if (need := needs(near)) else []:
        if f.suffix.lower() in DOCS:
            try:
                out += [re.sub(r"\s+", "", same(t)) for _, t in ledger.pages(f)]
            except Exception:
                continue
    return out


ASKING = r"\s+|是否|怎麼|如何|什麼|多少|多大|多深|多寬|多長|多高|多厚|可不可以|可以|需不需要|需要|應該|要不要|有沒有|至少|最少|要|嗎|幾|誰|的"  # 問句裡不是在講東西的字


def looks(near):
    """（這張圖或這個案子用的包, 為什麼）。"""
    p = Path(near)
    if not p.exists():
        raise Bad(f"沒有 {near}")
    if p.is_file() and p.suffix.lower() in (".dxf", ".dwg"):
        from read import Reader

        D = Reader(p, quiet=True).D
    else:
        D = fit(p, lambda: told(p))
    f = case(p)
    own = read(f) if f else {}
    if os.environ.get("CAD_DOMAIN"):
        return D, "--domain 指定的"
    if "domains" in own:
        return D, f"{f} 寫的"
    more = [i for i in D.ids if i not in load(DEFAULT).ids and not i.startswith("case:")]
    return D, "沒有人指定，用預設的" + (
        f"；看圖上和需求裡的字，自動加上 {'、'.join(more)}"
        if more
        else "；圖上或需求裡的字也是這一種"
        if D.picked
        else ""
    )


def tell(D, why):
    """這幾包管什麼、動手前要讀什麼、哪些要自己看。"""
    short = lambda p: rel(p.resolve(), ROOT) if p.resolve().is_relative_to(ROOT) else str(p)
    mine = [r for r in D.rules if r.get("check") != "程式"]
    n = [
        ("該附的圖", len(D.sheets), "種"),
        ("圖層顏色", len(D.draws), "種"),
        ("數字互相對", len(D.checks()), "種"),
        ("審圖頁要問的", len(D.asks), "題"),
        ("規定", len(D.rules), "條"),
    ]
    return "\n".join(
        [
            f"用這幾包：{' → '.join(p['name'] for p, _ in D.packs)}（後面的蓋前面的）",
            f"為什麼：{why}",
            "裡面有：" + "、".join(f"{a} {b} {c}" for a, b, c in n if b),
        ]
        + (["動手前先讀：" + "、".join(map(short, D.docs))] if D.docs else [])
        + ([f"嚴重錯：{'、'.join(D.severe)}"] if D.severe else [])
        + (["", "程式查不到、要自己看的規定："] if mine else [])
        + [f"  {r['say']}" + (f"（{r['when']}）" if r.get("when") else "") + f"　出處：{D.cite(r)}" for r in mine]
        + [f"**{a} 已經 {b} 天沒對過出處**" for a, b in D.stale()]
    )


def main_know(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py know",
        description="查規定：領域包寫了什麼、出處、哪一頁、什麼時候查的；再查動手前要讀的文件、共通畫法和這個案子的需求。沒有寫的不要自己填，告訴使用者缺這一條。",
    )
    a.add_argument("q", nargs="+", metavar="要查的字", help="像 沉砂池、管徑；同義詞也會找")
    a.add_argument(
        "--for", dest="near", default=".", metavar="圖或案子", help="用那個案子的領域包，不寫就是現在的資料夾"
    )
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a = a.parse_args(argv)
    q = " ".join(a.q)
    D = looks(a.near)[0]
    R = D.know(q)
    if len(a.q) > 1 and not R and not D.written(q, a.near):  # 給了好幾個詞：一起出現的找不到，就一個一個查
        if any(D.know(w) or D.written(w, a.near) for w in a.q):
            print(f"「{q}」一起出現的沒有，分開查：")
            return min([main_know([w, "--for", a.near, *(["--json"] if a.json else [])]) for w in a.q])
    also = {} if R else {i: read(f)["name"] for i, f in available().items() if i not in D.ids and load([i]).know(q)}
    more = D.written(q, a.near)
    like = [] if R + more or also else D.close(q)
    if a.json:
        print(
            json.dumps({"q": q, "domains": D.ids, "hits": R + more, "also_in": also, "close": like}, ensure_ascii=False)
        )
        return not R + more
    [
        print(f"{r['what']}｜{r['say']}" + (f"（{r['when']}）" if r["when"] else "") + f"\n    出處：{r['from']}")
        for r in R
    ]
    for what in ("需求", "文件"):  # 一行一個，太多就只列前面的
        L = [r for r in more if r["what"] == what]
        [print(f"{what}｜{r['say']}　（{r['from']}）") for r in L[:8]]
        if L[8:]:
            print(
                f"{what}｜還有 {len(L) - 8} 處：{'、'.join(dict.fromkeys(r['from'] for r in L[8:20]))}{'…' if L[20:] else ''}"
            )
    if more and also:
        print(f"{'、'.join(f'{n}（{i}）' for i, n in also.items())} 也有寫，要用就加 --domain {next(iter(also))}。")
    if not R + more:
        print(
            f"「{q}」在 {D.name}、要讀的文件和需求裡都沒有寫。"
            + (
                f"{'、'.join(f'{n}（{i}）' for i, n in also.items())} 有寫，要用就加 --domain {next(iter(also))}，或寫進案子的 case.toml。"
                if also
                else "最接近的是下面這幾條，**先看是不是同一件事**；不是的話，不要自己填數字，告訴使用者缺這一條。"
                if like
                else "不要自己填數字，告訴使用者缺這一條。"
            )
        )
        part = [w for w in re.split(ASKING, q) if len(w) > 1 and w != q] if not like and not also else []
        if part := [f"「{w}」有 {n} 條" for w in dict.fromkeys(part) if (n := len(D.know(w)))]:
            print(f"拆開來查：{'、'.join(part)}，用這幾個字再查一次。")
        [
            print(f"接近｜{r['say']}" + (f"（{r['when']}）" if r["when"] else "") + f"\n    出處：{r['from']}")
            for r in like
        ]
    return not R + more


def new(name):
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
        raise Bad(f"「{name}」不能當包的代號，要用小寫英文、數字和減號，像 my-office。中文名稱寫在裡面的 name")
    d = places()[-1] / name  # 有設 CAD_DOMAINS（事務所共用的資料夾）就放那裡，沒有就放 work/domains
    if d.exists() or name in available():
        raise Bad(f"{name} 已經有了")
    shutil.copytree(ROOT / "domains/_template", d)
    f = d / "pack.toml"
    f.write_text(f.read_text(encoding="utf-8").replace('id = "_template"', f'id = "{name}"'), encoding="utf-8")
    return f


def main(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py domain", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("what", nargs="*", metavar="圖或案子 ｜ new 代號 ｜ check [包]", help="不寫就列出全部的包")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a = a.parse_args(argv)
    w = a.what
    if w and w[0] == "new":
        if len(w) != 2:
            raise Bad("new 後面要給一個代號，像 my-office")
        f = new(w[1])
        print(
            f"做好了：{f}\n照裡面的註解填，用不到的整段刪掉。填完跑 python cad.py domain check {w[1]}\n"
            f'要用它：python cad.py --domain {w[1]} …，或寫進案子的 case.toml：domains = ["{w[1]}"]'
        )
        return 0
    if w and w[0] == "check":
        bad = {i: faults(f) for i, f in available().items() if len(w) < 2 or i in w[1:]}
        if lost := [i for i in w[1:] if i not in bad]:
            raise Bad(f"沒有「{'、'.join(lost)}」這一包。有的是：{'、'.join(available())}")
        print(
            json.dumps(bad, ensure_ascii=False)
            if a.json
            else "\n".join(f"{i}：" + ("；".join(v) or "沒問題") for i, v in bad.items())
        )
        return any(bad.values())
    if w:
        D, why = looks(w[0])
        print(
            json.dumps(
                {"domains": D.ids, "why": why, "read": list(map(str, D.docs)), "severe": D.severe}, ensure_ascii=False
            )
            if a.json
            else tell(D, why)
        )
        return 0
    use = load(near=".")
    L = [
        {
            "id": i,
            "using": i in use.ids,
            **{k: str(read(f).get(k, "")) for k in ("name", "version", "checked", "scope")},
        }
        for i, f in available().items()
    ]
    if a.json:
        print(json.dumps(L, ensure_ascii=False))
        return 0
    [
        print(
            f"{'＊' if x['using'] else '　'} {x['id']}　{x['name']}　第 {x['version']} 版，{x['checked']} 對過出處｜{x['scope']}"
        )
        for x in L
    ]
    print("＊ 是沒指定的時候會用的。看一張圖用哪幾包：python cad.py domain 圖.dxf")
    [print(f"**{n} 已經 {d} 天沒對過出處**") for n, d in use.stale()]
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Bad as e:
        sys.exit(str(e))
