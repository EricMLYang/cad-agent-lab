"""審查紀錄：誰、什麼時候、看了哪一版、確認了哪幾件事、根據是什麼。放在圖旁邊的「審查紀錄.json」，跟圖一起存版本。

    python cad.py reply 圖.dxf 回覆.txt         把審圖頁傳回來的回覆收進紀錄，列出要改什麼、誰決定了什麼
    python cad.py record 圖.dxf                 匯出一份可以印的審查紀錄草稿：每個重要數字的來源、怎麼算的、誰確認的

題目寫在 review.json。每一題可以附三樣東西，**由程式先核對，對不起來就不產生審圖頁**，審的人才不用自己翻：
    "cite": ["EL.21.35"]                                    圖上寫的字，要真的在那張圖上
    "from": [["brief.md", "需要的滯洪體積 230 m³"]]           需求的原文，要真的在那個檔裡（md、txt、csv、pdf、docx、xlsx、dxf、dwg 都可以）
    "calc": ["圖上的體積：15.00*8.00*1.80 = 216.0 m³"]        算式，程式重算一次
審過的題目，圖改了之後沒動到那個地方，就不用再問一次。"""

import ast, gzip, hashlib, json, math, operator, os, re, shutil, subprocess, sys, time, unicodedata, zipfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import outfit
from han import trad
from records import gone, piped, swap_in, wording

NAME = "審查紀錄.json"
squash = lambda s: re.sub(r"[\s*`|　]+", "", trad(unicodedata.normalize("NFKC", s))).replace("−", "-")


class Wrong(Exception):
    """題目附的東西對不起來，或回覆讀不懂。原因寫在裡面。"""


# ---- 需求原文 ----
_PAGES = {}


def pages(f):
    """一個檔拆成 [(在哪, 字)]。同一個檔只讀一次。"""
    got = _PAGES
    f = Path(f)
    key = (str(f), f.stat().st_mtime_ns)
    if key in got:
        return got[key]
    x = f.suffix.lower()
    if x == ".pdf":
        try:
            t = subprocess.run([outfit.pdftotext(), "-layout", str(f), "-"], capture_output=True, check=True)
            t = t.stdout.decode("utf-8", "replace")
        except FileNotFoundError:
            raise Wrong(f"這台電腦沒有 pdftotext（poppler），讀不了 PDF。{outfit.how('poppler')}") from None
        except subprocess.CalledProcessError:
            raise Wrong(f"{f.name} 讀不出字，可能壞了或有密碼") from None
        L = [(f"第 {i} 頁", p) for i, p in enumerate(t.split("\f"), 1)]
        if not squash(t):
            raise Wrong(f"{f.name} 裡沒有字，可能是掃描的圖片，要先做文字辨識")
    elif x == ".docx":
        q = re.sub(r"</w:p>", "\n", zipfile.ZipFile(f).read("word/document.xml").decode("utf-8"))
        L = [(f"第 {i} 段", unescape(re.sub(r"<[^>]+>", "", p))) for i, p in enumerate(q.split("\n"), 1)]
    elif x == ".xlsx":
        L = sheet_rows(f)
    elif x in (".dxf", ".dwg"):
        import xrefs
        from review_page import layer_of, words

        L = [(f"物件 #{e.dxf.handle}，圖層 {layer_of(e)}", words(e)) for l in xrefs.open_ref(f).layouts for e in l]
    else:
        L = [(f"第 {i} 行", l) for i, l in enumerate(wording(f).splitlines(), 1)]
    got[key] = L
    return L


def unescape(s):
    from html import unescape as u

    return u(s)


def cells(f):
    """Excel 的格子：[(第幾張表, 第幾列, [每一格的字])]，空的格子留空字串。只讀存在檔裡的值，不重算。"""
    import xml.etree.ElementTree as ET

    z = zipfile.ZipFile(f)
    all_of = lambda e: "".join(t.text or "" for t in e.iter("t"))

    def xml(n):  # 命名空間有兩種寫法，拿掉就都一樣
        top = ET.fromstring(z.read(n))
        for e in top.iter():
            e.tag = e.tag.rpartition("}")[2]
        return top

    names = z.namelist()
    T = [all_of(e) for e in xml("xl/sharedStrings.xml").iter("si")] if "xl/sharedStrings.xml" in names else []

    def one(c):
        v, t = c.findtext("v"), c.get("t")
        if t == "inlineStr" or v is None:
            return all_of(c)
        try:
            return T[int(v)] if t == "s" else v if t else f"{float(v):.12g}"  # 22.72 存成 22.719999999999999
        except (ValueError, IndexError):
            return v

    out = []
    order = sorted((int(m[1]), n) for n in names if (m := re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", n)))
    for i, (_, n) in enumerate(order, 1):
        for k, r in enumerate(xml(n).iter("row"), 1):
            L = []
            for c in r.iter("c"):
                a = re.match(r"[A-Z]+", c.get("r", ""))
                at = sum((ord(x) - 64) * 26**p for p, x in enumerate(reversed(a[0]))) - 1 if a else len(L)
                L += [""] * (min(at, 16384) - len(L)) + [one(c)]
            out.append((i, int(r.get("r", k)), L))
    return out


def sheet_rows(f):
    """Excel 的每一列合成一行字。"""
    return [(f"第 {i} 張表第 {r} 列", " ".join(x for x in L if x)) for i, r, L in cells(f)]


def quote(folder, name, text):
    """原文在哪。跨行也找得到；找不到就停。回傳 {"file", "at", "quote", "sha"}；sha 是來源檔的指紋，換過檔就看得出來。"""
    folder = Path(folder)
    f = folder / name
    q = squash(text)
    if f.is_file() and not f.resolve().is_relative_to(folder.resolve()):  # 自己寫的 notes.md 不能當成需求
        raise Wrong(f"{name} 不在需求資料夾裡，不能當來源。圖上和底圖上的字寫在 cite")
    if not f.is_file():
        f = next(iter(sorted(folder.rglob(Path(name).name))), None)
    if not f or not f.is_file():
        raise Wrong(f"找不到來源檔 {name}（在 {folder} 裡找）")
    if not q:
        raise Wrong(f"來源 {name} 沒有寫原文")
    L = pages(f)
    all_, start = "", []
    for at, s in L:
        start.append(len(all_))
        all_ += squash(s)
    i = all_.find(q)
    while (
        i > 0
        and q[0].isdigit()
        and re.match(r"[\d.]", all_[i - 1])
        or 0 <= i
        and i + len(q) < len(all_)
        and q[-1].isdigit()
        and re.match(r"\d|\.\d", all_[i + len(q) : i + len(q) + 2])
    ):
        i = all_.find(q, i + 1)  # 30 不能算在 230 裡
    if i < 0:
        raise Wrong(f"{f.name} 裡沒有「{text}」")
    n = max(k for k, s in enumerate(start) if s <= i)
    return {"file": f.name, "at": L[n][0], "quote": text, "sha": hashlib.sha256(f.read_bytes()).hexdigest()[:8]}


# ---- 重算 ----
OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
FNS = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "radians": math.radians,
    "min": min,
    "max": max,
    "abs": abs,
}


def value(node):
    if isinstance(node, ast.Expression):
        return value(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        a, b = value(node.left), value(node.right)
        if isinstance(node.op, ast.Pow) and (abs(b) > 20 or abs(a) > 1e9):
            raise Wrong("次方太大")
        return OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
        return OPS[type(node.op)](value(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FNS and not node.keywords:
        return FNS[node.func.id](*map(value, node.args))
    if isinstance(node, ast.Name) and node.id == "pi":
        return math.pi
    raise Wrong("算式只能有數字、+ - * / ^、括號、sqrt、sin、cos、tan、pi")


def compute(s):
    """「滯洪體積：15.00*8.00*1.80 = 216.0 m³」重算一次，只容許最後一位四捨五入。回傳 {"say", "do", "is", "got"}，算錯就停。"""
    k = max(s.rfind(":"), s.rfind("："))
    head, rest = s[:k] if k >= 0 else "", s[k + 1 :].replace("＝", "=")
    show, eq, right = rest.rpartition("=")
    left = unicodedata.normalize("NFKC", show)
    if not eq:
        raise Wrong(f"算式「{s}」要寫成「名稱：算式 = 結果 單位」")
    m = re.match(r"\s*([-+]?\d+(?:,\d{3})*(?:\.\d+)?)\s*(.*)", right)
    e = (
        re.sub(r"(?<=\d),(?=\d{3})", "", left)
        .replace("×", "*")
        .replace("÷", "/")
        .replace("^", "**")
        .replace("√", "sqrt")
        .strip()
    )
    if not m:
        raise Wrong(f"算式「{s}」的等號右邊沒有數字")
    run = lambda x: float(value(ast.parse(x, mode="eval")))
    try:
        v = run(e)
    except (SyntaxError, ZeroDivisionError, ValueError, OverflowError) as x:
        raise Wrong(f"算式「{s}」算不出來：{x}") from None
    want = float(m[1].replace(",", ""))
    ulp = 10.0 ** -len(m[1].partition(".")[2])
    if abs(want - v) > ulp * 0.5001 + 1e-9:
        raise Wrong(f"算式「{s}」重算是 {v:.6g}，不是 {m[1]}")
    nice = (
        show.strip()
        .replace("**", "^")
        .replace("*", "×")
        .replace("sqrt", "√")
        .replace("pi", "π")
        .replace("^2", "²")
        .replace("^3", "³")
    )
    return {"say": head.strip(), "do": nice, "is": f"{m[1]} {m[2]}".strip(), "got": f"{v:.6g}"}


# ---- 紀錄 ----
on = lambda it, S: "" if it["sheet"] is None or it.get("whole") else S[it["sheet"]]["n"]  # 問整套圖的，不算哪一張的
FIRST = "照初審建議，沒有逐一看"  # 一次同意的那幾題，回覆裡這樣寫
unsure = lambda a: a == "看不出來" or a.startswith("先問")  # 還沒有答案，下次要再問


def mm(it, S):
    """這一題看的地方，圖紙上的公釐，左下角是 0,0。沒有框、沒有圖紙的回 None。"""
    if it["sheet"] is None or not it.get("box") or S[it["sheet"]].get("model"):
        return None
    r, b = S[it["sheet"]]["r"], it["box"]
    return [round(v, 1) for v in ((b[0] - r[0]) / 100, (r[3] - b[3]) / 100, (b[2] - r[0]) / 100, (r[3] - b[1]) / 100)]


key = lambda it: hashlib.sha256(f"{it['kind']}|{squash(it['q'])}|{it.get('sheet') or ''}".encode()).hexdigest()[
    :10
]  # 同一題


WORDS = {"文字", "內容", "畫面"}  # 比對出來只有這幾種不同的，是改字，線條沒有動


@contextmanager
def queue(f, wait=30):
    """同一個檔一次只讓一個程式寫，後來的排隊。上一個當掉留下來的牌子，放太久就拿掉。"""
    k, t = f.with_name(f.name + ".lock"), time.monotonic()
    while True:
        try:
            os.close(os.open(k, os.O_CREAT | os.O_EXCL))
            break
        except (FileExistsError, PermissionError):  # Windows 上，別人正在刪的時候是後面這一種
            if time.monotonic() - t > wait:
                gone(k)
                t = time.monotonic()
            time.sleep(0.02)
    try:
        yield
    finally:
        gone(k)


class Kept:
    """送審的那一版留一份壓縮的，下次才比得出改了哪裡：很多人在 AutoCAD 改完直接存檔，沒有存版本。版本裡已經有的就不用留。
    放在圖旁邊的 .審圖/。一張圖最多兩份：最近一次送審的，和最近一次有人回覆的。"""

    def __init__(self, dxf):
        self.dxf = Path(dxf).resolve()
        self.dir = self.dxf.parent / ".審圖"

    def read(self, ver):
        f = next(self.dir.glob(f"*_{ver[:8]}{self.dxf.suffix}.gz"), None)
        return gzip.decompress(f.read_bytes()) if f else None

    def save(self, raw, ver):
        """回傳留了幾個位元組。先記進審查紀錄再呼叫：清掉不用的時候，照紀錄看哪幾版還要。"""
        self.dir.mkdir(exist_ok=True)
        old = list(self.dir.glob("*.gz"))
        f = self.dir / f"{self.dxf.stem}_{ver[:8]}{self.dxf.suffix}.gz"
        if not f.is_file():
            t = f.with_suffix(".new")
            t.write_bytes(gzip.compress(raw, 6, mtime=0))
            swap_in(t, f)
        P, R = Ledger(self.dxf).load()
        need, file = {}, {(p["ver"], p["q"]): p["file"] for p in P}
        for k, L in (
            ("頁", [(p["file"], p["ver"]) for p in P]),
            ("回", [(file.get((r["ver"], r["q"])), r["ver"]) for r in R]),
        ):
            need |= {(k, n): v for n, v in L}
        [gone(x) for x in old if x.name.split("_")[-1][:8] not in {v[:8] for v in need.values()}]
        return f.stat().st_size


class Ledger:
    """一張圖的審查紀錄。pages 是出過的審圖頁（題目和依據），replies 是收到的回覆。
    同一個資料夾的圖共用一個檔，但每張圖只看得到自己的；改過檔名的，認那個已經不在的舊檔名。"""

    def __init__(self, dxf):
        self.dxf = Path(dxf).resolve()
        self.f = self.dxf.parent / NAME
        P, R = self.load()
        here = lambda p: (self.dxf.parent / p["file"]).exists()
        self.pages = [p for p in P if p["file"] == self.dxf.name] or [p for p in P if not here(p)]
        self.own = {p["file"] for p in self.pages} | {self.dxf.name}
        K = {(p["ver"], p["q"]) for p in self.pages}
        self.replies = [r for r in R if (r["ver"], r["q"]) in K]

    def load(self):
        d = json.loads(self.f.read_text(encoding="utf-8")) if self.f.is_file() else {}
        return d.get("pages", []), d.get("replies", [])

    def write(self):
        """好幾張圖同時做的時候，後寫的不能把先寫的蓋掉：排隊，拿最新的來併，再一次換掉整個檔。"""
        with queue(self.f):
            P, R = self.load()
            mine = {r["text"] for r in self.replies}
            P = [p for p in P if p["file"] not in self.own] + self.pages
            R = sorted([r for r in R if r["text"] not in mine] + self.replies, key=lambda r: r["time"])
            t = self.f.with_name(self.f.name + ".new")
            t.write_text(json.dumps({"pages": P, "replies": R}, ensure_ascii=False, indent=1), encoding="utf-8")
            swap_in(t, self.f)

    def keep(self):
        """在別的 git 裡、又沒有被忽略的地方（這個 repo 的練習題），不留紀錄，免得混進去；其他都留。"""
        d = self.dxf.parent
        return (
            self.f.is_file()
            or (d / ".git").exists()
            or (d / ".cad-versions").exists()
            or not shutil.which("git")
            or subprocess.run(["git", "-C", str(d), "check-ignore", "-q", str(self.f)], capture_output=True).returncode
            != 1
        )

    def page(self, data, ents):
        """記下這一頁問了什麼。ents 是每一題看的是哪些物件。"""
        p = {
            "ver": data["ver"],
            "q": data["q"],
            "time": datetime.now().astimezone().isoformat(timespec="minutes"),
            "file": data["file"],
            "title": data["title"],
            "items": [
                {
                    **{
                        k: it[k]
                        for k in (
                            *("id", "type", "kind", "q", "facts", "from", "calc", "answers", "cite", "told"),
                            *("who", "whom", "first", "fix", "line", "list"),
                        )
                        if it.get(k)
                    },
                    "sheet": on(it, data["sheets"]),
                    **({"at": b} if (b := mm(it, data["sheets"])) else {}),
                    "ents": ents.get(it["id"], []),
                    "ref": [data["ents"][i][0] for i in it.get("hi", [])],
                }
                for it in data["items"]
            ],
            "checks": data["checks"],
            "refs": data["refs"],
            "nums": {k: len(v) for k, v in data["nums"].items()},
            "orange": [data["ents"][i][0] for i in data["nums"]["no"]],  # 下次才知道哪幾個是改了以後才對不起來的
        }
        P = [x for x in self.pages if (x["ver"], x["q"]) != (p["ver"], p["q"])]
        K = {(r["ver"], r["q"]) for r in self.replies}  # 有人回過的一直留著，其他只留最近的
        self.pages = [x for n, x in enumerate(P) if n >= len(P) - 20 or (x["ver"], x["q"]) in K] + [p]
        self.write()

    def add(self, text, by="", data=None):
        """收一份回覆。data 是那一頁的內容，沒有就從紀錄裡找。"""
        r = parse(text)
        p = next((x for x in reversed(self.pages) if x["ver"] == r["ver"] and r["q"] in ("", x["q"])), None)
        if not p and data and data["ver"] == r["ver"] and r["q"] in ("", data["q"]):
            self.page(data, {it["id"]: it.get("ents", []) for it in data["items"]})
            p = self.pages[-1]
        if not p:
            raise Wrong(
                f"找不到 {r['ver']} 這一版的題目，對不起來。這份回覆看的是別的版本，或審圖頁不是在這個資料夾產生的"
            )
        T = {it["id"]: it for it in p["items"]}
        out = {}
        for i, (q, a) in r["answers"].items():
            it = T.get(i)
            if not it or not squash(q).startswith(squash(it["q"])[:20]):  # 題目後面可能還附了一行說明
                raise Wrong(f"第 {i} 題的題目跟紀錄不一樣，可能是別份圖的回覆：{q[:30]}")
            hit = next(
                (
                    x
                    for x in sorted(it.get("answers", []), key=lambda x: -len(x[0]))
                    if squash(a).startswith(squash(x[0]))
                ),
                None,
            )
            note = re.sub(r"^\s*[：:]\s*", "", a.strip()[len(hit[0]) :]) if hit else a
            bulk = squash(note).startswith(squash(FIRST))
            out[str(i)] = {"a": hit[0] if hit else "", "flag": hit[1] if hit else 0, "note": "" if bulk else note} | (
                {"bulk": True} if bulk else {}
            )
        rec = {
            "ver": p["ver"],
            "q": p["q"],
            "by": by or r["by"],
            "time": datetime.now().astimezone().isoformat(timespec="minutes"),
            "free": r["free"],
            "ok": r["ok"],
            "answers": out,
            "pins": r["pins"],
            "tried": r["tried"],
            "unrun": r["unrun"],
            "text": text.strip(),
        }
        self.replies = [x for x in self.replies if x["text"] != rec["text"]] + [rec]
        self.write()
        return p, rec

    def last_refs(self):
        """上次有人回覆的那一頁，掛的是哪幾份底圖：{檔名: 指紋}。還沒有人回覆過是 None。"""
        return self.saw(self.replies[-1]) if self.replies else None

    def saw(self, r):
        """這份回覆看的是哪幾份底圖。"""
        p = next((x for x in self.pages if (x["ver"], x["q"]) == (r["ver"], r["q"])), None)
        return p.get("refs", {}) if p else None

    def past(self, items, now, find, refs=None, asked=("", ())):
        """這一頁的題目，以前有沒有人確認過、確認之後那個地方有沒有再動。底圖換過的，我們的圖沒動也要再看一次。
        items：[(題目, 看的物件)]；find(版本碼) → 那一版的檔（找不到回 None）；refs 是現在的底圖和指紋。
        看的物件有三種記號：「*」是整張圖，跟 asked 那一版比，每個改動都自己出了一題的，不用整張再問一次；
        「~編號」是旁邊的，線條動了才算，只改字不算；「=」是題目自己就把話講完，內容沒變就算沒變。
        asked 是（跟哪一版比, 這一頁有出題的改動）。回傳 {題號: {"by", "time", "ver", "a", "same", "rest"}}，rest 是改的另外問了。"""
        import dxf_diff as dd
        from records import Dxf

        out, cmp = {}, {}
        for it, ents in items:
            for r in reversed(self.replies):
                p = next((x for x in self.pages if (x["ver"], x["q"]) == (r["ver"], r["q"])), None)
                old = p and next((x for x in p["items"] if key(x) == key(it)), None)
                a = old and r["answers"].get(str(old["id"]))
                if not a or not (a["a"] or a["note"]):
                    continue
                if r["ver"] not in cmp:
                    b = find(r["ver"])
                    c = dd.compare(Dxf(b), Dxf(now)) if b and b != now else None
                    lines = {h for h, D in c["changed"].items() if any(k not in WORDS for k, *_ in D)} if c else set()
                    cmp[r["ver"]] = (
                        None
                        if b is None
                        else set()
                        if c is None
                        else {
                            *c["changed"],
                            *c["deleted"],
                            *c["added"],
                            *c["renumbered"],
                            *("~" + h for h in (*lines, *c["deleted"], *c["added"])),
                            *(["設定"] if c["settings"] else []),
                        }
                    )
                moved = cmp[r["ver"]]
                seen, core = {*old["ents"], *ents}, lambda E: {h for h in E if h[0] != "~"}
                whole = "*" in seen or not seen
                rest = whole and bool(moved and r["ver"] == asked[0] and core(moved) <= set(asked[1]))
                same = (
                    moved == set() or rest
                    if whole
                    else moved is not None and not (moved & seen) and core(old["ents"]) == core(ents)
                )
                was = [
                    (
                        k,
                        [q[2] if k == "from" else q for q in old.get(k, [])]
                        if k != "from"
                        else [[q["file"], q["quote"]] for q in old.get(k, [])],
                    )
                    for k in ("facts", "from", "calc")
                ]
                ask = [
                    ("facts", it.get("facts", [])),
                    ("from", [[q["file"], q["quote"]] for q in it.get("from", [])]),
                    ("calc", it.get("calc", [])),
                ]
                out[it["id"]] = {
                    "by": r["by"],
                    "time": r["time"][:10],
                    "ver": r["ver"],
                    "a": a["a"] or a["note"],
                    "flag": a["flag"],
                    "same": bool(same)
                    and not a["flag"]  # 他說要改的，沒改就不能當作看過了
                    and not unsure(a["a"])
                    and p.get("refs", {}) == (refs or {})
                    and (was == ask or bool(it.get("loose"))),
                    "rest": rest,
                }
                break
        return out


END = "還沒回答|試改過的數字|放水沒有算的|另外標出來的|核可[：:]"  # 回覆裡題目後面的那幾段


def nums(key, s, n):
    """「圈 12.5,30,88,41」後面的幾個數字。逗號可能被改成全形。"""
    m = re.search(key + r"(-?[\d.]+(?:\s*[,，]\s*-?[\d.]+){%d})" % (n - 1), s)
    return [float(v) for v in re.split(r"\s*[,，]\s*", m[1])] if m else []


def order(say):
    """標記上寫的：改成、刪掉、加，還是一般的意見。"""
    if m := re.match(r"改成「(.*?)」(?:（原本「(.*)」）)?\s*$", say):
        return {"say": say, "kind": "改", "to": m[1], "was": m[2] or ""}
    if m := re.match(r"刪掉(?:：(.*))?$", say):
        return {"say": say, "kind": "刪"}
    if m := re.match(r"在這裡加：(.*)$", say):
        return {"say": m[1], "kind": "加"}
    return {"say": say}


def typable(s):
    """印出來讓人照打的：有空格、括號要加引號；Windows 的路徑改用 /，貼到 PowerShell、cmd、bash 都通。"""
    s = str(s).replace("\\", "/") if os.name == "nt" else str(s)
    return f'"{s}"' if re.search(r"[\s()&;'|<>*?\[\]#]", s) else s


def same(a, b):
    """是不是同一個人：中間的空格、「技師」這種稱呼，有沒有寫都算。"""
    bare = lambda s: re.sub(r"\s|技師|建築師|工程師|先生|小姐|女士", "", s or "") or s
    return bare(a) == bare(b)


def parse(text):
    """審圖頁複製出來的文字。經過 LINE 或信箱，空白和換行會變，只認結構。"""
    m = re.search(r"版本\s*([0-9a-f]{8})(?:-([0-9a-f]{6}))?", text)
    if "審圖回覆" not in text or not m:
        raise Wrong("這不像審圖頁的回覆：找不到「【審圖回覆】」和版本碼。請整段貼，不要只貼一部分")
    body, _, pins = text.partition("另外標出來的")
    A = {}
    for q in re.finditer(
        rf"^\s*(\d+)[.．、]\s*(.+?)\n\s*(?:→|->|＞)\s*(.*?)(?=\n\s*\d+[.．、]\s|\n\s*\n|\n\s*(?:{END})|\Z)",
        body,
        re.S | re.M,
    ):
        A[int(q[1])] = (re.sub(r"（[^（）]*）\s*$", "", " ".join(q[2].split())), " ".join(q[3].split()))
    P = [
        {
            "free": "看題目前" in (q[1] or ""),
            "sheet": (re.match(r"[^，,）]+", q[2]) or [""])[0],
            "handle": (re.search(r"物件\s*#?([0-9A-Fa-f]+(?:\.\d+)?)", q[2]) or ["", ""])[1],
            "at": [float(v) for v in re.findall(r"[xy]\s*(-?[\d.]+)", q[2])],
            "ring": nums(r"圈\s*", q[2], 4),
            "paper": nums(r"紙\s*", q[2], 2),
            "what": " ".join(q[3].split()),
            **order(" ".join(q[4].split())),
        }
        for q in re.finditer(
            r"標\d+(〔[^〕]*〕)?（([^）]*)）((?:(?!\n\s*(?:標\d+|→|->|＞)).)*)\n\s*(?:→|->|＞)\s*(.*?)(?=\n\s*標\d+|\Z)",
            pins,
            re.S,
        )
    ]
    by = re.search(r"看的人[：:]\s*(.+)", text)
    tried = re.search(rf"試改過的數字[：:]\s*(.+?)(?=\n\s*(?:{END})|\n\s*\n|\Z)", body, re.S)
    unrun = re.search(rf"放水沒有算的[：:]\s*(.+?)(?=\n\s*(?:{END})|\n\s*\n|\Z)", body, re.S)
    return {
        "ver": m[1],
        "q": m[2] or "",
        "by": by[1].strip() if by else "",
        "free": "自己先看過" in text,
        "ok": bool(re.search(r"^\s*核可[：:]", text, re.M)),
        "answers": A,
        "pins": P,
        "tried": " ".join(tried[1].split()) if tried else "",
        "unrun": [" ".join(l.split()) for l in unrun[1].splitlines() if l.strip()] if unrun else [],
    }


def tasks(p, r):
    """回覆變成要做的事：決定了什麼、要改什麼、確認了什麼、還沒答的。"""
    T = {str(it["id"]): it for it in p["items"]}
    out = {"要改": [], "決定": [], "確認": [], "不算錯": [], "先問別人": [], "看不出來": [], "沒回答": []}
    for i, it in T.items():
        a = r["answers"].get(i)
        then = next((x[2] for x in it.get("answers", []) if a and x[0] == a["a"] and len(x) > 2), "")
        row = {
            "id": int(i),
            "q": it["q"],
            "kind": it["kind"],
            "sheet": it["sheet"],
            "ents": it["ents"][:12],
            "a": a["a"] if a else "",
            "note": a["note"] if a else "",
            "then": then,
            "flag": bool(a and a["flag"]),
            "bulk": bool(a and a.get("bulk")),
            **({"whom": it["whom"], "ask": (it.get("first") or {}).get("ask") or it["q"]} if it.get("whom") else {}),
        }
        out[
            "沒回答"
            if not a
            else "先問別人"
            if a["a"].startswith("先問")
            else "看不出來"
            if a["a"] in ("看不出來", "沒有逐一看")
            else "決定"
            if it.get("type") == "決定"
            else "不算錯"
            if it.get("type") == "查到" and not a["flag"]
            else "要改"
            if a["flag"] or it.get("type") == "意見" and a["note"] not in ("", "沒有")
            else "確認"
        ].append(row)
    out["標出來的"] = r["pins"]
    return out


def say(p, r):
    from pages import short

    t = tasks(p, r)
    L = [
        f"{r['by'] or '（沒寫名字）'}　{r['time'][:16].replace('T', ' ')}　看的是版本 {r['ver']}，{'核可了，可以往下做' if r.get('ok') else '沒有說核可'}"
    ]
    if any(
        it["type"] == "查到" for it in p["items"]
    ):  # 畫圖的人自己拖圖進來看的：程式準不準看這一行，agent 看到的分開算
        from review_page import SAW

        def many(who, eye):
            F = {str(it["id"]) for it in p["items"] if it["type"] == "查到" and (it["kind"] == SAW) == eye}
            N = {k: sum(str(q["id"]) in F for q in t[k]) for k in ("要改", "不算錯", "看不出來", "沒回答")}
            return f"{who} {len(F)} 處：真的錯 {N['要改']}、不算錯 {N['不算錯']}、看不出來 {N['看不出來']}、沒看 {N['沒回答']}"

        eye = any(it["kind"] == SAW for it in p["items"])
        L.append(
            "；".join([many("程式查到", False)] + [many("agent 看到", True)] * eye)
            + f"；{'都' if eye else '它'}沒查到、另外標的 {len(t['標出來的'])} 處"
        )
    fast = [q for k in ("決定", "確認") for q in t[k] if q["bulk"]]
    for k in ("決定", "要改", "標出來的", "不算錯", "先問別人", "看不出來", "沒回答", "確認"):
        T = [q for q in t[k] if not q.get("bulk")]
        if not T:
            continue
        L.append(f"\n{k}（{len(T)}）")
        L += [
            f"  〔{q['sheet']}〕{q['what']}" + (f"（物件 #{q['handle']}）" if q["handle"] else "") + f" → {q['say']}"
            if k == "標出來的"
            else f"  {q['id']}. {q['q']}"
            + (f"（{short(q['sheet'])}）" if q["sheet"] else "")
            + (
                f" → {q['a']}"
                + (f"：{q['note']}" if q["note"] else "")
                + ("　**要改圖**" if q["flag"] and k == "決定" else "")
                + (f"\n       照這樣做：{q['then']}" if q["then"] else "")
                if k not in ("沒回答",)
                else ""
            )
            for q in T
        ]
    if fast:
        L.append(f"\n{FIRST}（{len(fast)}）")
        L += [f"  {q['id']}. {q['q'][:70]} → {q['a']}" for q in fast]
    if r.get("tried"):
        L.append(f"\n試改過的數字　{r['tried']}")
    if r.get("unrun"):
        L += [f"\n放水沒有算的（{len(r['unrun'])}），看的人沒有看到結果", *("  " + x for x in r["unrun"])]
    return "\n".join(L)


def after(dxf, p, r):
    """收下回覆以後要做什麼，一行一件。"""
    import xrefs

    t = tasks(p, r)
    who = r["by"] or "他"
    n = lambda k: "第 " + "、".join(str(q["id"]) for q in t[k]) + " 題"
    now = hashlib.sha256(Path(dxf).read_bytes()).hexdigest()[:8]
    drew = any(it.get("type") == "查到" for it in p["items"])  # 畫圖的人自己拖圖進來看的：不是來核可的
    out = []
    if now != r["ver"]:
        out.append(f"**圖已經改過了**：現在是 {now}，{who}看的是 {r['ver']}。動手前先看有沒有改到同一個地方")
    elif p.get("refs", {}) != xrefs.marks(dxf):
        out.append(f"**底圖已經換過了**：{who}看的是舊的底圖。跑 rebase 看差在哪，再出一次審圖頁請{who}看")
    if D := [str(q["id"]) for q in t["決定"] if q["flag"]]:
        out.append(f"第 {'、'.join(D)} 題的決定要改圖：改完再出一次審圖頁，請{who}看改過的地方")
    if t["要改"] or t["標出來的"]:
        k = "、".join(
            x
            for x in (n("要改") if t["要改"] else "", f"標出來的 {len(t['標出來的'])} 處" if t["標出來的"] else "")
            if x
        )
        out.append(f"{k}：每一條都要回，照改，或不改和理由。改完跑 python cad.py marks {typable(dxf)} 對一次")
    if t["先問別人"]:
        out.append(f"{n('先問別人')}要先問人，話在這裡，可以直接轉傳。問到了，下一次審圖頁會再請{who}選")
        for w in dict.fromkeys(q["whom"] for q in t["先問別人"]):
            out.append(
                f"  給{w}："
                + "　".join(f"（{i}）{q['ask']}" for i, q in enumerate((q for q in t["先問別人"] if q["whom"] == w), 1))
            )
    if t["看不出來"]:
        out.append(
            f"{n('看不出來')}：{who}看不出來。"
            + (
                f"你去圖上看（python cad.py look {typable(dxf)} 編號），說得出是不是錯，再跟他講"
                if drew
                else "在 review.json 補上根據（cite、from、calc），再問一次"
            )
        )
    if t["不算錯"]:
        out.append(
            f"{n('不算錯')}，{who}說不算錯。**一題一題看過圖，同意的才記**，記了就不會再報"
            + (
                "："
                if now == r["ver"]
                else f"。圖改過了，號碼會不一樣：先跑 check，照字找到那一項，再 known {typable(dxf)} 號碼 --why 理由"
            )
        )
        if now == r["ver"]:  # 圖沒有改，他那一頁的號碼就是 check 的號碼
            why = lambda q: " ".join(f"{who}說：{q['note'] or '不算錯，沒寫原因'}".replace('"', "'").split())
            out += [f'  python cad.py known {typable(dxf)} {q["id"]} --why "{why(q)}"' for q in t["不算錯"]]
        out.append("  好幾張圖、好幾個人都說同一種不算錯，是程式認錯：照 can 補正 改，不要一張一張記")
    if t["沒回答"]:
        W = [q["whom"] for q in t["沒回答"] if q.get("whom")]
        ask = f"，其中 {len(W)} 題要問的是{'、'.join(dict.fromkeys(W))}，不是{who}" if W else ""
        out.append(f"{n('沒回答')}還沒有回答{ask}")
    if K := re.findall(r"[^\s=]+=-?[\d.]+", r.get("tried", "").split("→")[0]):
        out.append(
            f"{who}試改過 {'、'.join(K)}，不是決定。要用的話先看整套會怎樣：python cad.py pour {typable(dxf)} --try {' '.join(K)}"
        )
    if t["決定"] and not r.get("ok"):
        out.append(
            f"決定好的寫回圖上：python cad.py reply {typable(dxf)} --write，會把待決定的那幾條改成「已決定：…（誰、哪一天）」。notes.md 也記一筆"
        )
    if drew:
        return out
    out.append(
        f"{who}沒有說核可，還不能交件。不要替{who}說"
        if not r.get("ok")
        else f"{who}勾了核可：python cad.py approve {typable(Path(dxf).parent)} --by {typable(who)}，再 deliver"
        + (
            f"。其中 {m} 題是照初審建議一次同意，沒有逐一看，審查紀錄會這樣寫"
            if (m := sum(q["bulk"] for k in ("決定", "確認") for q in t[k]))
            else ""
        )
        if not any(t[k] for k in ("要改", "標出來的", "先問別人", "看不出來", "沒回答")) and not D
        else f"{who}勾了核可，但上面還有沒處理完的，這一版不能算核可"
    )
    return out


def record(dxf, want=None, refs=None):
    """審查紀錄草稿（Markdown）。want 是哪一版的雜湊，沒寫就是最後一次回覆；refs 是那一版掛的底圖，沒寫就看圖旁邊現在的。欄位照簽證規則對工作底稿的要求排：來源和取得日期、計算經過、判斷、參照。是不是夠用由技師決定。"""
    import xrefs

    L = Ledger(dxf)
    raw = Path(dxf).read_bytes()
    ver = hashlib.sha256(raw).hexdigest()
    if not L.replies:
        raise Wrong("還沒有收到任何回覆")
    R = [r for r in L.replies if not want or want.startswith(r["ver"])]
    if not R:
        raise Wrong(f"沒有人回覆過這一版（{want[:8]}）的審圖頁")
    r, ver = R[-1], want or ver
    p = next(x for x in L.pages if (x["ver"], x["q"]) == (r["ver"], r["q"]))
    cell = lambda s: str(s).replace("|", "／").replace("\n", "；")
    out = [
        f"# 審查紀錄（草稿）：{p['title']}",
        "",
        "**這是程式整理的草稿，不是簽證文件。** 欄位照〈公共工程專業技師簽證規則〉第 11 條對工作底稿的要求排；夠不夠用、要不要簽，由技師決定。",
        "",
        f"- 圖檔：{p['file']}，版本 {r['ver']}"
        + ("" if ver.startswith(r["ver"]) else f"。**現在的圖已經是 {ver[:8]}，不是當時看的那一版**")
        + (
            ""
            if p.get("refs", {}) == (xrefs.marks(dxf) if refs is None else refs)
            else "。**底圖後來換過，不是當時看的那一份**"
        ),
        f"- 看的人：{r['by'] or '（沒寫）'}，{r['time'][:16].replace('T', ' ')}",
        f"- 有沒有核可：{'有，只限下面看過的範圍' if r.get('ok') else '沒有'}",
        f"- 看題目之前有沒有自己先看過：{'有' if r['free'] else '沒有'}",
        *(
            [f"- {FIRST}的：{len(B)} 題，表裡有註明"]
            if (B := [a for a in r["answers"].values() if a.get("bulk")])
            else []
        ),
        "",
        "## 重要的事實和數字",
        "",
        "| 項 | 事實 | 圖上 | 來源（檔案日期） | 計算經過 | 判斷 | 參照 |",
        "|---|---|---|---|---|---|---|",
    ]
    for it in p["items"]:
        a = r["answers"].get(str(it["id"]))
        said = (a["a"] + ("：" + a["note"] if a["note"] else "")) if a else "**沒有回答**"
        if a and a.get("bulk"):
            f = it.get("first") or {}
            said += f"（{FIRST}。{f.get('by', '初審')}：{f.get('why', '')}）"
        src = "；".join(f"{q['file']} {q['at']}：「{q['quote']}」（檔案指紋 {q['sha']}）" for q in it.get("from", []))
        cal = "；".join(
            f"{c['say'] + '：' if c['say'] else ''}{c['do']} = {c['is']}（重算 {c['got']}）" for c in it.get("calc", [])
        )
        out.append(
            f"| {it['id']} | {cell(it['q'])} | {cell('、'.join(it.get('cite', [])))} | {cell(src) or '—'} | {cell(cal) or '—'} | {cell(said)} | {cell(it['sheet'].split(' ')[0]) or '整套圖'}{'，物件 ' + '、'.join('#' + h for h in it['ref'][:6]) if it.get('ref') else ''} |"
        )
    if r["pins"]:
        out += ["", "## 另外標出來的", "", "| 圖 | 物件 | 位置 | 說明 |", "|---|---|---|---|"] + [
            f"| {cell(q['sheet'])} | {'#' + q['handle'] if q['handle'] else '—'} | {'、'.join(map(str, q['at']))} | {cell(q['say'])} |"
            for q in r["pins"]
        ]
    out += (
        ["", "## 程式查過的", ""]
        + [f"- {'通過' if ok else '**注意**'}：{t}" for ok, t in p["checks"]]
        + [
            "",
            f"圖上的數字：程式對過 {p['nums'].get('ok', 0)} 個，CAD 自己量的 {p['nums'].get('dim', 0)} 個，沒有程式對過的 {p['nums'].get('no', 0)} 個。",
            "",
            "簽名：　　　　　　　　日期：",
            "",
        ]
    )
    return "\n".join(out)


# ---- 指令 ----
def from_html(f):
    """審圖頁裡的題目。沒有留紀錄的時候，從這裡找回當時問了什麼。"""
    import base64, gzip

    f = Path(f)
    m = re.search(r'<script id="data"[^>]*>([^<]+)<', f.read_text(encoding="utf-8")) if f.is_file() else None
    try:
        return json.loads(gzip.decompress(base64.b64decode(m[1]))) if m else None
    except (ValueError, OSError):
        return None


def whose(path, text):
    """這份回覆審的是哪一張圖。path 是資料夾，或給錯張，就照版本碼找。"""
    path, ver = Path(path), parse(text)["ver"]
    if path.is_dir():
        from read import ours

        F = ours(path)
        for f in F:
            if any(p["ver"] == ver for p in Ledger(f).pages) or hashlib.sha256(f.read_bytes()).hexdigest()[:8] == ver:
                return f
        raise Wrong(
            f"{path} 裡沒有一張圖出過 {ver} 這一版的審圖頁" + (f"：{'、'.join(f.name for f in F[:12])}" if F else "")
        )
    L = Ledger(path)
    if not any(p["ver"] == ver for p in L.pages) and (o := next((p for p in L.load()[0] if p["ver"] == ver), None)):
        raise Wrong(f"這份回覆審的是 {o['file']}，不是 {path.name}")
    return path


def main_reply(argv=None):
    import argparse

    a = argparse.ArgumentParser(
        prog="cad.py reply", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("dxf", metavar="圖", help="他審的那張圖。給資料夾也可以，照回覆裡的版本碼找是哪一張")
    a.add_argument("text", nargs="?", metavar="回覆.txt", help="回覆的文字檔，或 - 從標準輸入讀")
    a.add_argument("--by", default="", metavar="誰", help="回覆裡沒寫名字時，是誰回的")
    a.add_argument(
        "--write", action="store_true", help="決定好的寫回圖上待決定的那幾條，存成一版；不給回覆就用最後收到的那一份"
    )
    a.add_argument("--json", action="store_true", help="給程式讀的")
    p_, a = a, a.parse_args(argv)
    from review_page import page_of

    if not a.text:
        if not a.write:
            p_.error("要給回覆的文字檔，或加 --write 把收過的決定寫回圖上")
        print("\n".join(write(a.dxf)))
        return 0
    try:
        text = piped() if a.text == "-" else wording(a.text)
        a.dxf = whose(a.dxf, text)
        L = Ledger(a.dxf)
        p, r = L.add(text, a.by, from_html(page_of(a.dxf)))
    except (Wrong, FileNotFoundError) as e:
        print(str(e), file=sys.stderr)
        return 2
    import marks

    # 交辦那幾題的回答、回答「要改」的、他這次標在圖上的，都進交辦單，改完才對得起來
    told, M = marks.answer(a.dxf, p, r) + marks.decided(a.dxf, p, r), None
    if r["pins"]:
        M, new, more = marks.take(a.dxf, [text], by=r["by"])
        M.save()
    todo = after(a.dxf, p, r)
    if a.json:
        now = hashlib.sha256(Path(a.dxf).read_bytes()).hexdigest()[:8]
        print(
            json.dumps(
                {"by": r["by"], "ver": r["ver"], "now": now, "ok": r["ok"], **tasks(p, r), "next": todo}
                | ({"told": told} if told else {})
                | ({"marks": new} if M else {}),
                ensure_ascii=False,
            )
        )
        return 0
    print(say(p, r))
    if told:
        print("\n交辦的\n" + "\n".join("  " + x for x in told))
    if M:
        print("\n標出來的收進" + marks.tell(M, None, new, more))
    if a.write:
        print("\n" + "\n".join(write(a.dxf)))
        todo = [x for x in todo if "--write" not in x]
    print("\n接下來\n" + "\n".join("  " + x for x in todo) + f"\n記在 {L.f}")
    return 0


def write(dxf):
    """最後一份回覆裡決定好的，寫回圖上待決定的那幾條：誰、哪一天、決定什麼。還沒有答案的、核可過的那一版不動。"""
    import undecided

    L = Ledger(dxf)
    if not L.replies:
        return ["還沒有收到回覆"]
    r = L.replies[-1]
    if r["ok"]:
        return ["這一版他核可了，再改圖核可就不算了，所以沒有寫。要寫就先跟他講"]
    p = next(x for x in L.pages if (x["ver"], x["q"]) == (r["ver"], r["q"]))
    rows, nums_ = [], None
    for it in p["items"]:
        a = r["answers"].get(str(it["id"]))
        if it.get("type") != "決定" or not a or unsure(a["a"]) or not (a["a"] or a["note"]):
            continue
        at = [it["line"]] if it.get("line") else []
        if not at and it.get("list"):  # review.json 自己出的題，寫了是第幾條
            if nums_ is None:
                from read import Reader

                nums_ = {q["no"]: q["id"] for q in reversed(undecided.listed(Reader(dxf, quiet=True))) if q["no"]}
            many = it["list"] if isinstance(it["list"], list) else [it["list"]]
            at = [[str(n), nums_[str(n)]] for n in many if str(n) in nums_]
        rows += [
            (n, h, undecided.wording(a, it.get("answers", [])), f"{r['by'] or '審圖的人'} {r['time'][:10]}")
            for n, h in at
        ]
    if not rows:
        return ["回覆裡沒有圖上待決定的那幾條，沒有東西要寫"]
    import marks

    was, J = marks.code(dxf), marks.List(dxf)
    out = undecided.write(dxf, rows)
    if J.items and J.base == was:  # 寫決定不是在改他交代的事，從寫好的這一版開始比，才不會被當成已經改了
        J.base = marks.keep(dxf)
        J.save()
    return out


def main_record(argv=None):
    import argparse

    a = argparse.ArgumentParser(
        prog="cad.py record", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("dxf", metavar="圖.dxf", help="要寫紀錄的圖")
    a.add_argument("-o", "--out", metavar="檔", help="寫到哪個檔，沒寫就放圖旁邊的 審查紀錄.md；- 是印出來")
    a = a.parse_args(argv)
    try:
        t = record(a.dxf)
    except (Wrong, FileNotFoundError) as e:
        print(str(e), file=sys.stderr)
        return 2
    if a.out == "-":
        print(t)
        return 0
    f = Path(a.out) if a.out else Path(a.dxf).resolve().with_name("審查紀錄.md")
    f.write_text(t, encoding="utf-8")
    print(f"寫好了：{f}。這是草稿，要不要簽、夠不夠用由技師決定")
    return 0
