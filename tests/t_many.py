"""交辦單的大量考題：每張圖上隨機挑數字和字，自己當成別人用六種方式交代，答案本來就知道。
    點：審圖頁點一下、改掉一個數字      框：PDF 上框起來寫「改成 …」      圈：CAD 裡畫雲形圈加註記
    刪：PDF 上劃掉                      話：一句「誰的什麼改成多少」，名字從圖上的引線和表格來
    近：名字說不出來，只說「ZK03 那邊的 18.40 應為 18.60」
    字：一段字換成另一段字，「BEDROOM 2 改成 STUDY」「把「圖號 02」改成「圖號 03」」
同一件事換好幾種說法，有的說舊的數字、有的只說新的、有的換成公分。
指對了、改對了才算對；有問就算問，選項裡沒有對的會另外數；**沒有問又指錯，一題都不行**。
給檔名就只考那幾張：python tests/t_many.py 圖.dxf 圖2.dwg；-v 會把沒對的一題一題印出來。"""

import contextlib, io, json, math, random, re, shutil, sys, tempfile, time, zlib
import tidy  # noqa: F401  暫存的東西跑完自己收
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
N = 8  # 每張圖每一種講法考幾題
SAY = (
    "{n}改成 {w}",
    "{n}請由 {a} 改為 {w}",
    "{n} {a} 應為 {w}",
    "{n}有誤，應為 {w}",
    "請將{n}修正為 {w}",
    "{n}改 {c} 公分",
)
NOTE = ("改成 {w}", "應為 {w}", "{a} 改 {w}", "{w}", "→ {w}", "這裡有誤，應為 {w}")
MORE = (  # 塞在後面的另一句：程式做不到、或會改變意思的，一句都不可以默默漏掉
    "縱斷面先不要改", "只改平面圖", "先問業主再改", "等結構回覆再動", "這個月先不用改", "旁邊那個也一起放大", "順便加註「以現場為準」", "字放大一點",
    "箭頭往右移", "用紅色標出來", "單位用公分", "另外附計算", "做法同 A2", "誤差 2 公分以內", "不含裝修厚度", "改完跟我說一聲", "下游坡度一併檢討", "請設計單位確認",
    "do not change the profile", "hold until client approves", "also move the arrow", "verify in field", "typical both sides except north",
)  # fmt: skip
TURN = (
    "{x} 改成 {y}",
    "把「{x}」改成「{y}」",
    "{x} 應為 {y}",
    'change "{x}" to "{y}"',
    "{x} -> {y}",
    "請將{x}修正為{y}",
)


def other(raw, rng):
    """換一個差不多的數字，小數位數一樣。"""
    d = len(raw.partition(".")[2])
    v = float(raw)
    for _ in range(20):
        w = f"{v * rng.uniform(0.9, 1.1) if abs(v) < 50 else v + rng.uniform(-1, 1):.{d}f}"
        if w != raw and float(w) > 0:
            return w
    return f"{v + 10**-d:.{d}f}"


def cases(R, rng):
    """[(哪一種, 圖名, 物件, 舊的數字, 新的數字, 那句話)]"""
    import marks, names

    out, seen = [], Counter()
    rows = []
    for sh in R.sheets:
        S = marks.sheet(R, sh)
        for i, (r, _) in enumerate(S.rows):
            if (
                r["text"]
                and r["kind"] in ("TEXT", "MTEXT", "ATTRIB", "MULTILEADER")
                and r["vis"]
                and S.box[i][2] - S.box[i][0] > 1.5
            ):
                rows.append((sh["name"], i, r))
                seen[r["id"]] += 1
    rng.shuffle(rows)
    one = [
        (n, i, r, m[0])
        for n, i, r in rows
        if len(m := re.findall(r"(?<![\d.A-Za-z+-])\d+\.\d+(?![\d.])", r["text"])) == 1
        and len(r["text"]) < 40
        and seen[r["id"]] == 1
    ]
    for kind, L in (("點", one[:N]), ("框", one[N : 2 * N]), ("圈", one[2 * N : 3 * N])):
        for n, i, r, raw in L:
            w = other(raw, rng)
            out.append((kind, n, R.tag(r), raw, w, rng.choice(NOTE).format(a=raw, w=w)))
    out += [
        ("刪", n, R.tag(r), "", "", "")
        for n, i, r in [
            q for q in rows if 2 < len(q[2]["text"]) < 60 and seen[q[2]["id"]] == 1 and q[2]["kind"] != "ATTRIB"
        ][:N]
    ]
    F = [q for q in names.facts(R) if q["who"] and q["sort"] and "." in q["raw"] and names.val(q["raw"]) > 0]
    F += [
        {**q, "who": w}
        for w, L in list(names.labels(R)[1].items())[:400]
        if re.search(names.NAME, w)
        for r in L[:1]
        for q in names.lane(R, r)
        if q["sort"] and q.get("bare")
    ]
    G = {}
    for q in F:  # 同一個名字、同一種量，圖上只有一個數字的才好出題，不然誰都答不出來
        G.setdefault((q["who"], q["sort"]), []).append(q)
    F = [L[0] for L in G.values() if len({names.val(q["raw"]) for q in L}) == 1 and names.val(L[0]["raw"]) > 0]
    rng.shuffle(F)
    for q in F[: 2 * N]:
        what = (
            q["label"]
            if len(q["label"]) > 1 and q["label"] != q["who"]
            else q.get("head")
            if len(q.get("head") or "") > 1
            else names.LONG.get(q["sort"], q["sort"])
        )
        what = "" if names.sort_of(q["who"]) == q["sort"] else what
        w = other(q["raw"], rng)
        size = q["sort"] in tuple("徑寬厚深長高") and q["unit"] in ("", "m") and names.val(q["raw"]) < 20
        way = rng.choice(SAY if size else SAY[:-1])
        out.append(
            (
                "話",
                "",
                q["tag"],
                q["raw"],
                w,
                way.format(n=q["who"] + what, a=q["raw"], w=w, c=f"{names.val(w) * 100:.6g}"),
            )
        )
    out += near(R, rng, one) + wording(R, rng, rows, seen)
    L = [c for c in out if c[0] in ("話", "近", "字", "框")]
    rng.shuffle(L)
    return out + [("塞", *c[1:5], f"{c[5]}，{rng.choice(MORE)}") for c in L[: 2 * N]]


def wording(R, rng, rows, seen):
    """整張圖只寫一次的一段字，換成別的：換掉裡面的數字或版次，或換成完全不一樣的字。"""
    import literal
    from names import clean
    from han import trad

    flat = lambda t: " ".join(clean(trad(t)).split())
    count = Counter(x for _, x in literal.lines(R))
    pool = [
        (n, r, x)
        for n, i, r in rows
        if seen[r["id"]] == 1
        and "\n" not in r["text"].strip()
        and 3 <= len(x := flat(r["text"])) <= 36
        and literal.worth(x)
        and count[x] == 1
        and not re.search(r"[「」\"]", x)
        and not re.fullmatch(literal.TITLES, x, re.I)
    ]
    out = []
    for k, (n, r, x) in enumerate(pool[: 2 * N]):
        y = ""
        if k % 2:  # 換一個數字或版次
            T = [m for m in re.finditer(r"(?<![\d.])\d+(?![\d.])|(?<![A-Za-z])[A-H](?![A-Za-z])", x)]
            if T:
                m = rng.choice(T)
                y = (
                    x[: m.start()]
                    + (chr(ord(m[0]) + 1) if m[0].isalpha() else str(int(m[0]) + rng.randint(1, 3)).zfill(len(m[0])))
                    + x[m.end() :]
                )
        y = y or rng.choice(pool)[2]
        if literal.runs(x, y) and len(literal.cut(y)) < len(literal.cut(x)):
            continue  # 「EG 100.18 / FG 100.18 應為 EG 100.20」：只換前面還是整行換掉，本來就有兩種讀法
        if y != x and count[y] <= 1:
            out.append(("字", n, R.tag(r), x, y, rng.choice(TURN).format(x=x, y=y)))
    return out


def near(R, rng, one):
    """說不出名字，只說離哪個代號最近、舊的數字是多少。同一類的代號，第二近的要遠很多，才出這一題。"""
    import marks, names
    import numpy as np

    out = []
    for n, i, r, raw in one:
        S = marks.sheet(R, next(s for s in R.sheets if s["name"] == n))
        mid = lambda b: np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])
        C = [
            (q["text"].strip(), S.box[j])
            for j, (q, _) in enumerate(S.rows)
            if q["text"] and re.fullmatch(names.CODE, q["text"].strip())
        ]
        D = sorted((float(np.hypot(*(mid(b) - mid(S.box[i])))), c) for c, b in C)
        for d, c in D[:1]:
            rest = [e for e, k in D if k != c and marks.shape(k) == marks.shape(c)]
            if d < 60 and rest and rest[0] > 1.6 * d and sum(k == c for _, k in D) == 1:
                w = other(raw, rng)
                out.append(
                    (
                        "近",
                        n,
                        R.tag(r),
                        raw,
                        w,
                        f"{n.split()[0] + ' ' if len(R.sheets) > 1 and re.search(r'[0-9]', n.split()[0]) else ''}{c} {rng.choice(['那邊的', '的', ''])} {raw} 應為 {w}",
                    )
                )
        if len(out) >= N:
            break
    return out


def judge(kind, q, tag, raw, new, R):
    """對、問、錯。屬性字的編號和它那個圖塊的編號算同一個。"""
    import names
    from han import trad

    if q is None:
        return "錯", "沒有收到"
    if kind == "塞":  # 有問，或有說哪一句沒有用到，就對；兩個都沒有就是默默漏掉
        extra = q["say"].rsplit("，", 1)[1]
        told = (
            q["ask"]
            or any(extra[:4] in x or x in extra for x in q.get("rest", []))
            or any(
                extra[:4] in k["say"] for k in q.get("keep", [])
            )  # 「縱斷面先不要改」：記下來了，改的時候避開，改完核對
            or not (q.get("do") or q.get("set"))
        )
        return ("對", "") if told else ("錯", f"漏掉「{extra}」 {q.get('do')} {q.get('rest')}")
    top = lambda t: next((r["handle"] for r in R.tagged(t.lstrip("#"))), t).split(".")[0]
    D = [d for d in q.get("do", []) if d[0].lstrip("#") == tag.lstrip("#") or top(d[0]) == top(tag)]
    if kind == "字":
        flat = lambda t: " ".join(names.clean(trad(t)).split()).rstrip("。.")  # 句尾有沒有句點不算
        text = next(r["text"] for r in R.tagged(tag.lstrip("#")))
        for _, a, b in D:
            text = text.replace(a, b, 1)
        good = bool(D) and flat(text).casefold() == flat(new).casefold() and len(q["do"]) == len(D)
    elif kind == "刪":
        word = lambda t: next((r["text"] for r in R.tagged(t.lstrip("#"))), "")
        good = (
            q["kind"] == "刪"
            and top(tag) in {top(e) for e in q["ents"]}
            and {word(e) for e in q["ents"]} == {word(tag)}
        )
    else:
        num = lambda t: (m := re.search(names.NUM, t)) and names.val(m[0])
        good = any(
            num(d[1]) == names.val(raw) and num(d[2]) is not None and abs(num(d[2]) - names.val(new)) < 1e-9 for d in D
        )
    if q["ask"]:
        have = {top(e) for o in q.get("opts", []) for e in (o.get("ents") or [])} | {top(e) for e in q["ents"]}
        return "問", q["ask"] + ("" if top(tag) in have else "（選項裡沒有）")
    if q.get("rest"):
        return "看", f"沒用到 {q['rest']}"
    say = f"{q['kind']} {q.get('do') or q['ents'][:4]}"
    return ("對", "") if good else ("錯", say)


def exam(path, seed=0):
    import ezdxf
    import marks
    from read import Reader

    t0, T = time.time(), Path(tempfile.mkdtemp(prefix="many_"))
    out = []
    try:
        f = T / ("圖" + Path(path).suffix.lower())
        shutil.copy(path, f)
        o = io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
            R = Reader(f, quiet=True)
            rng = random.Random(zlib.crc32(Path(path).name.encode()) + seed)
            C = cases(R, rng)
            keep = lambda k: [c for c in C if c[0] == k]

            def one(c, what):
                try:
                    q = marks.take(f, what, R)[1]
                    if len(q) == 2 and c[0] == "塞" and q[1]["ask"] and c[5].rsplit("，", 1)[1][:4] in q[1]["say"]:
                        return "對", ""  # 多講的那一句自己成了一件，而且有問
                    return (
                        judge(c[0], q[0] if len(q) == 1 else None, *c[2:5], R)
                        if len(q) == 1
                        else ("錯", f"收到 {len(q)} 件")
                    )
                except Exception as e:
                    return "當", f"{type(e).__name__}: {e}"

            for c in keep("話") + keep("近") + keep("字") + keep("塞"):
                out.append((*c, *one(c, [c[5]])))
            for c in keep("點"):
                r = R.tagged(c[2].lstrip("#"))[0]
                to = re.sub(rf"(?<![\d.]){re.escape(c[3])}(?![\d.])", c[4], r["text"], count=1)
                text = f"【審圖回覆】x\n檔案 圖.dxf，版本 1b2c474a-0a1b2c\n看的人：某\n\n另外標出來的：\n標1（{c[1].split()[0]}，x {r['x']:.3f} y {r['y']:.3f}，物件 {c[2]}，圖層 {r['layer']}）文字：{r['text']}\n   → 改成「{to}」（原本「{r['text']}」）\n"
                out.append((*c, *one(c, [text])))
            many = lambda K, what: batch(K, what, f, R)
            if L := keep("框") + keep("刪"):
                notes(R, L, T / "回來.pdf")
                out += many(L, T / "回來.pdf")
            if (L := keep("圈")) and f.suffix == ".dxf" and f.stat().st_size < 12e6:
                D = ezdxf.readfile(f)
                D.layers.add("審查意見", color=1) if "審查意見" not in D.layers else None
                for c in L:
                    cloud(D, R, c)
                D.saveas(T / "圈過.dxf")
                out += many(L, T / "圈過.dxf")
    except Exception as e:
        out.append(("開", "", "", "", "", "", "當", f"{type(e).__name__}: {e}"))
    finally:
        shutil.rmtree(T, ignore_errors=True)
    return str(path), out, time.time() - t0


def batch(L, what, f, R):
    """一個檔裡有好幾件：照位置配回是哪一題。"""
    import marks

    try:
        Q = marks.take(f, [what], R)[1]
    except Exception as e:
        return [(*c, "當", f"{type(e).__name__}: {e}") for c in L]
    out = []
    for c in L:
        S = marks.sheet(R, next(s for s in R.sheets if s["name"] == c[1]))
        b = next(S.box[i] for i, (r, _) in enumerate(S.rows) if R.tag(r) == c[2])
        m = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        near = [q for q in Q if q.get("sheet") == c[1] and q.get("mark") is None and hits(q, m)]
        q = next((q for q in near if (c[4] and c[4] in q["say"]) or (not c[4] and q.get("strike"))), None)
        if q is not None:
            q["mark"] = True
        out.append((*c, *judge(c[0], q, *c[2:5], R)))
    return out


def hits(q, m):
    V = q.get("area") or q.get("line") or ([q["point"]] if q.get("point") else [])
    return (
        bool(V)
        and min(p[0] for p in V) - 4 <= m[0] <= max(p[0] for p in V) + 4
        and min(p[1] for p in V) - 4 <= m[1] <= max(p[1] for p in V) + 4
    )


def notes(R, L, out):
    """PDF 註解：框起來寫字、劃掉。"""
    import marks
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject

    F = lambda V: ArrayObject([FloatObject(round(float(v), 3)) for v in V])
    mm = lambda *v: [x * 72 / 25.4 for x in v]
    w, S = PdfWriter(), [marks.sheet(R, s) for s in R.sheets]
    for s in S:
        w.add_blank_page(*mm(*s.size))
    w.add_metadata({"/Keywords": json.dumps({"sheets": [s["name"] for s in R.sheets]})})
    for kind, sheet, tag, raw, new, say in L:
        k = next(i for i, s in enumerate(R.sheets) if s["name"] == sheet)
        b = next(S[k].box[i] for i, (r, _) in enumerate(S[k].rows) if R.tag(r) == tag)
        d = 0 if kind == "刪" else 0.6
        a = {
            "/Type": NameObject("/Annot"),
            "/Subtype": NameObject("/StrikeOut" if kind == "刪" else "/Square"),
            "/Rect": F(mm(b[0] - d, b[1] - d, b[2] + d, b[3] + d)),
            "/F": NumberObject(4),
        }
        a |= (
            {"/QuadPoints": F(mm(b[0], b[3], b[2], b[3], b[0], b[1], b[2], b[1]))}
            if kind == "刪"
            else {"/Contents": TextStringObject(say)}
        )
        w.pages[k].setdefault(NameObject("/Annots"), ArrayObject()).append(
            w._add_object(DictionaryObject({NameObject(k_): v for k_, v in a.items()}))
        )
    w.write(out)


def cloud(D, R, c):
    """CAD 裡的雲形圈和旁邊的註記，畫在那個字的同一個空間。"""
    r = R.tagged(c[2].lstrip("#"))[0]
    lay = D.modelspace() if r["space"] == "Model" else D.paperspace(r["space"])
    h = max(r["y1"] - r["y0"], 1e-6)
    x0, y0, x1, y1 = r["x0"] - 0.3 * h, r["y0"] - 0.3 * h, r["x1"] + 0.3 * h, r["y1"] + 0.3 * h
    P, C = [], [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for (a, b), (u, v) in zip(C, C[1:] + C[:1]):
        m = max(2, round(math.hypot(u - a, v - b) / (0.6 * h)))
        P += [(a + (u - a) * i / m, b + (v - b) * i / m, 0, 0, 0.5) for i in range(m)]
    lay.add_lwpolyline(P, close=True, dxfattribs={"layer": "審查意見"})
    lay.add_text(c[5], height=0.8 * h, dxfattribs={"layer": "審查意見", "insert": (x1 + 0.6 * h, y1 + 0.3 * h)})


if __name__ == "__main__":
    A = [a for a in sys.argv[1:] if not a.startswith("-")]
    loud = "-v" in sys.argv
    files = A or [
        str(ROOT / "cases" / p / "output.dxf")
        for p in (
            "01_house/opus56",
            "02_channel/opus56",
            "02_channel/gpt63",
            "03_detention/opus56_r2",
            "03_detention/gpt63",
            "04_site_drainage/opus56",
        )
    ]
    total, bad = Counter(), 0
    with ProcessPoolExecutor(6) as ex:
        for path, out, sec in ex.map(exam, files):
            n = Counter((o[0], o[6]) for o in out)
            total.update(n)
            bad += sum("（選項裡沒有）" in o[7] for o in out)
            if A or loud:
                print(
                    f"{Path(path).parent.name}/{Path(path).name}　{sec:.1f} 秒　"
                    + "　".join(
                        f"{k} " + "、".join(f"{g}{n[k, g]}" for g in "對問看錯當" if n[k, g])
                        for k in "話近字塞點框圈刪開"
                        if any(n[k, g] for g in "對問看錯當")
                    )
                )
                for o in out:
                    if o[6] in "錯當" or loud and o[6] in "問看":
                        print(f"   {o[6]} {o[0]}｜{o[1][:12]} {o[2]} {o[3]}→{o[4]} {o[5]}｜{o[7][:170]}")
    asked = sum(v for (k, g), v in total.items())
    right, wrong = (
        sum(v for (k, g), v in total.items() if g == "對"),
        sum(v for (k, g), v in total.items() if g in "錯當"),
    )
    print(
        "　".join(
            f"{k} " + "、".join(f"{g}{total[k, g]}" for g in "對問看錯當" if total[k, g])
            for k in "話近字塞點框圈刪開"
            if any(total[k, g] for g in "對問看錯當")
        )
    )
    print(
        f"{asked} 題：對 {right}（{right / max(asked, 1):.0%}）、有問 {asked - right - wrong}（選項裡沒有對的 {bad}）、指錯或當掉 {wrong}"
    )
    if not A:
        good = [asked > 200, right / max(asked, 1) >= 0.9, wrong == 0]
        print(f"{sum(good)}/{len(good)}")
        sys.exit(not all(good))
