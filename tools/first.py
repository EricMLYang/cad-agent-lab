"""初審：給人看之前，先由 agent 把審圖頁的每一題看過，寫下建議和根據。人只看關鍵的，其他一次同意，想抽查就打開。

    python cad.py review 圖.dxf --first     每一題的代號、題目、該看的資料，和要寫的格式
    python cad.py review 圖.dxf             重做審圖頁：自己讀圖旁邊的 圖_初審.json，並核對每一條根據

每一題歸到一種（who）：
    先改    畫錯了：需求寫得很清楚，圖上不一樣。回去改好再給人看，不佔他的時間
    你      要負責的人決定：後果大、沒有根據，或兩邊都說得通
    別人    要先問自來水單位、建築師、業主這些人
    照建議  有根據、可以照做的。收在一起，他按一次就同意

程式守著幾條線，agent 寫什麼都一樣：
    沒有附根據，或根據對不起來的，不能「照建議」；沒有附需求原文的，不能說「先改」；
    沒決定不能往下做的、他交代的、改過的地方、建議要改圖的，一定給人看；
    兩份初審說的不一樣，一定給人看；畫圖的那個會話自己初審（same 寫 true），要決定的題目一題都不能省。
程式只核對原文在不在、算式對不對；推論對不對它不知道，所以建議和根據會一起給人看。
初審不是核可，也不替人決定。沒有初審也能用：題目自己寫了要問誰、有哪幾個選擇的，程式先分好、做成按鈕。"""

import hashlib, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from han import trad

YOU, THEM, FINE, FIX = "你", "別人", "照建議", "先改"
FOUND = "初審看到的"  # 清單沒問到、初審自己加的題目
OWN = ("who", "pick", "why", "whom", "ask", "options")  # 一題裡面，哪幾個是初審的話，不是題目
ALWAYS = ("交辦", "改動", "意見")  # 這幾種一定要人看
KEEP, CHANGE, LOST = ["照圖上這樣", 0], ["要改", 1], ["看不出來", 0]
PLAIN = [KEEP, CHANGE, LOST]  # 沒寫選項的，可以選這幾個
BULK = "照初審建議，沒有逐一看"  # 一次同意的，回覆裡這樣寫，審查紀錄也這樣記
ASKED = "先問"  # 「先問建築師」：還沒有答案，下次要再問
WHOM = (
    "自來水(?:單位|公司|處)|台電|電力公司|瓦斯(?:公司|單位)|電信(?:公司|單位)|下水道(?:單位|主管機關)|水利(?:署|局|處|單位)|道路(?:主管機關|單位)"
    "|(?:目的事業)?主管機關|管線單位|建築師|結構技師|大地技師|測量(?:公司|單位|技師)|業主|起造人|鄰地(?:地主|所有權人)|環保局|農田水利(?:署|單位)|水保(?:局|技師)|審查單位"
)
ASK = (
    rf"(?:問|洽|請示|知會)(?:一下|過)?\s*({WHOM})|請\s*({WHOM})[^。？?]{{0,12}}(?:確認|移|提供|決定|說明|補|改|同意)"
    rf"|(?:向|跟|和|找)\s*({WHOM})\s*(?:確認|申請|要|拿|查|調|協調|討論)|({WHOM})\s*(?:要|得)?先?(?:確認|同意|答應|提供)"
)


class Bad(Exception):
    """初審檔寫壞了。"""


def ident(it):
    """一題的代號：題目沒變，代號就不變。跟第幾題、第幾張無關。"""
    flat = re.sub(r"\s+", "", f"{it['type']}|{it['kind']}|{it['q']}")
    return hashlib.sha256(flat.encode()).hexdigest()[:5]


def whom(it):
    """題目自己寫了要去問誰：「最小間距沒有給，要問自來水單位」。沒有就是空的。"""
    t = trad(" ".join([it["q"], *it.get("facts", [])]))
    if m := re.search(ASK, t):
        return next(g for g in m.groups() if g)
    return "主管機關" if re.search(r"[跟向]誰申請|要不要申請|誰同意", t) else ""


def choices(t):
    """題目自己寫了選項的，直接做成按鈕：「變壓器要移，還是溝要繞到它東側？」「要不要在出口加逆止閥？」。沒有寫就回 None。"""
    bare = lambda s: re.sub(r"^[是要]\s*(?=\S.)|[。？?！!，,\s]+$", "", s.strip())
    for s in re.findall(r"[^。？?！!]+[。？?！!]*", t):
        w = trad(s)
        if m := re.search(r"[，,、]?\s*還是(?:要|是)?\s*", w):
            a, b = bare(re.split(r"[，,：:]", s[: m.start()])[-1]), bare(s[m.end() :])
            if 1 < len(a) <= 40 and 1 < len(b) <= 40 and not re.search("還是", trad(b)):
                return [[a, 1], [b, 1], KEEP]
        if m := re.search(r"(?:要不要|需不需要|該不該|是否(?:需要|應該|要|應|需))\s*(?=\S)", w):
            rest = re.split(r"[，,](?!\s*[或並且])|請|[。？?！!]", s[m.end() :])[0]
            if 1 < len(x := bare(rest)) <= 40 and not re.search(r"申請|確認|相符|一致|正確", trad(x)):
                return [["要，" + x, 1], ["不用", 0]]
        if (m := re.search(r"或(?=改(?:用|成|為|採|走))", w)) and 2 < len(x := bare(s[m.end() :])) <= 40:
            return [KEEP, [x, 1]]
    return None


def send(it, w):
    """這一題要去問 w：答案裡多一個「先問他」，按了就記著還沒有答案。"""
    it |= {"who": THEM, "whom": w}
    if not any(o[0].startswith(ASKED) for o in it["answers"]):
        it["answers"] = [*it["answers"][:-1], [ASKED + w, 0], it["answers"][-1]]


def answers(it):
    """圖上待決定的一條，可以按哪幾個。"""
    o = choices(it["q"]) or [KEEP, CHANGE]
    return [*o, *([[f"{ASKED}{it['whom']}", 0]] if it.get("whom") else []), LOST]


def files(path):
    p, safe = Path(path), lambda s: re.sub(r"([\[\]*?])", r"[\1]", s)
    return sorted(p.parent.glob(f"{safe(p.stem)}_初審*.json"))


def load(path):
    """圖旁邊的初審，可以不只一份（圖_初審.json、圖_初審2.json）：兩個各看各的，不一樣的給人看。"""
    out = []
    for f in files(path):
        try:
            d = json.loads(f.read_text(encoding="utf-8-sig"))
            if not all(isinstance(a, dict) for a in d["answers"].values()):
                raise TypeError("answers 裡每一題都要是 {…}")
            if not all(isinstance(a, dict) and a.get("q") for a in d.get("more") or []):
                raise TypeError("more 裡每一題都要是 {…}，而且要有 q（題目）")
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise Bad(
                f"{f.name} 讀不懂（{type(e).__name__}：{str(e)[:80]}）。格式看：python cad.py review {Path(path).name} --first"
            ) from None
        out.append((f.name, d))
    return out


def found(L):
    """初審自己加的題目：[(哪一份, 題目)]。建議先記到那一份的 answers，後面跟別題一起核對。"""
    out = []
    for name, d in L:
        for a in d.get("more") or []:
            it = {k: v for k, v in a.items() if k not in OWN}
            it |= {"type": it.get("type") or "決定", "kind": FOUND}
            if it["type"] == "決定":
                it.setdefault("answers", PLAIN)
            d["answers"].setdefault(
                ident(it), {k: a[k] for k in (*OWN, "cite", "from", "calc") if k in a} | {"new": True}
            )
            out.append((name, it))
    return out


def options(a):
    """初審把一題整理成幾個選擇：[[答案, 要不要改圖, 選了會怎樣]]。寫得不對就說哪裡不對。"""
    out = []
    for o in a.get("options") or []:
        if not (isinstance(o, list) and len(o) in (2, 3) and isinstance(o[0], str) and o[1] in (0, 1)):
            raise ValueError("options 每一個要寫 [答案, 要改圖 1 不改 0, 選了會怎樣]")
        if not 0 < len(o[0]) <= 60:
            raise ValueError(f"選項「{o[0][:20]}」太長，60 個字以內")
        out.append([o[0].strip(), int(o[1]), *[str(x)[:160] for x in o[2:]]])
    if out and (len(out) < 2 or len(out) > 4 or len({o[0] for o in out}) < len(out)):
        raise ValueError("options 要 2 到 4 個，不能重複")
    return out


def apply(ask, L, seen, quote, compute, plain=()):
    """把初審放進題目裡，每一題多了：key 代號、who 誰要處理、whom 去問誰、first 建議。
    seen(字) 說圖上有沒有寫；quote(檔, 原文)、compute(算式) 對不起來會丟例外；plain 是沒寫答案的題目用的那幾個。回傳要說的話。"""
    say, used, fix = [], set(), []
    rank = {  # 初審寫的順序：自己加的最前面，再來是寫在前面的
        k: i - 1000 * bool(a.get("new")) for _, d in reversed(L) for i, (k, a) in enumerate(d["answers"].items())
    }
    for q in ask:
        it = q[0]
        it["key"] = k = ident(it)
        it["whom"] = whom(it) if it["type"] == "決定" else ""
        it["answers"] = it.get("answers") or [*plain]
        if it["kind"] == "圖上待決定的" and it.get("answers") == PLAIN:
            it["answers"] = answers(it)
        it["who"] = THEM if it["whom"] and not it.get("stop") else YOU
        it["rank"] = rank.get(k, len(rank))
        got = []
        for name, d in L:
            if not (a := d["answers"].get(k)):
                continue
            used.add((name, k))
            bad, ev = [], {"cite": [], "from": [], "calc": []}
            for c in a.get("cite", []):
                ev["cite"].append(c) if seen(c) else bad.append(f"圖上沒有「{str(c)[:30]}」")
            for kind, f in (("from", lambda x: quote(*x)), ("calc", compute)):
                for x in a.get(kind, []):
                    try:
                        ev[kind].append(f(x))
                    except Exception as e:
                        bad.append(str(e)[:120])
            try:
                own = options(a) if it["type"] == "決定" and (it.get("line") or not it.get("w")) else []
            except ValueError as e:
                own = bad.append(str(e))
            can = [o[0] for o in own or it["answers"]]
            if a.get("pick") and a["pick"] not in can:
                bad.append(f"沒有「{a['pick']}」這個答案，可以選 {'、'.join(can)}")
            if bad:
                say.append(f"{name} 的 {k} 不算：{'；'.join(bad)}（{it['q'][:40]}）")
                continue
            got.append(a | ev | {"by": d.get("by") or name, "same": bool(d.get("same")), "own": own})
        if not got:
            continue
        a, want = got[0], got[0].get("who", YOU)
        if a["own"]:
            tail = [o for o in it["answers"] if o[0].startswith(ASKED)] or (
                [[ASKED + a["whom"], 0]] if a.get("whom") else []
            )
            it["answers"] = [*a["own"], *tail, LOST]
        flag = any(o[0] == a.get("pick") and o[1] for o in it["answers"])
        split = len({x.get("pick") for x in got}) > 1
        it["first"] = {x: a[x] for x in ("pick", "why", "cite", "from", "calc", "by", "ask") if a.get(x)}
        if split:
            it["first"]["split"] = [f"{x['by']}：{x.get('pick') or '沒有選'}。{x.get('why', '')}" for x in got]
        if want == THEM:
            send(it, a.get("whom") or it["whom"] or "別人")
        why = (
            "兩份初審說的不一樣"
            if split
            else "這一種一定要人看"
            if it["type"] in ALWAYS or it.get("stop")
            else "沒有附根據"
            if not any(a[x] for x in ("cite", "from", "calc"))
            else "沒有寫建議選哪一個"
            if not a.get("pick") or a["pick"] in ("看不出來", "沒有逐一看")
            else "建議要改圖，要人先點頭"
            if flag
            else "畫圖的自己看自己的，要決定的留給人"
            if a["same"] and it["type"] == "決定"
            else ""
        )
        if want == FIX:
            if a["from"] and flag and not split:
                it["fix"] = True
                it["first"]["why"] = f"畫錯了，要先改：{a.get('why', '')}"
                fix.append(f"{k}「{it['q'][:30]}」{a['pick']}")
            else:
                no = "兩份初審說的不一樣" if split else "沒有附需求的原文" if flag else "選的答案不用改圖"
                say.append(f"初審說 {k} 是畫錯了，但{no}，給人看（{it['q'][:40]}）")
        if want == FINE and not why and it.get("w"):
            why = "放水的題目跟著水一起看"
        if want == FINE and why:
            say.append(f"初審把 {k} 放在「照建議」，改給人看：{why}（{it['q'][:40]}）")
        it["who"] = YOU if split or it.get("stop") or want not in (THEM, FINE) or want == FINE and why else want
        if it.get("w"):  # 放水的題目跟著水走，看水的時候一起答
            it["who"] = YOU
    if L:
        if miss := [q[0]["key"] for q in ask if "first" not in q[0] and q[0]["type"] not in ALWAYS]:
            say.append(f"還有 {len(miss)} 題沒有初審：{'、'.join(miss[:12])}")
        if old := [f"{n} 的 {k}" for n, d in L for k in d["answers"] if (n, k) not in used]:
            say.append(f"初審裡有 {len(old)} 題現在沒有問了，題目變了要重看：{'、'.join(old[:6])}")
    if fix:
        say.insert(
            0, f"**先不要送給他**：初審說有 {len(fix)} 題是畫錯了，需求寫得很清楚。改好再重做這一頁：{'；'.join(fix)}"
        )
    return say


fresh = lambda i: not (i.get("past") or {}).get("same")


def count(items):
    """「要你看 5 題、要問別人 4 題、照初審建議就好 12 題」。上次確認過、沒有再動的不算。"""
    n = {w: sum(i.get("who", YOU) == w and fresh(i) for i in items) for w in (YOU, THEM, FINE)}
    return "、".join(
        f"{t} {n[w]} 題" for w, t in ((YOU, "要你看"), (THEM, "要問別人"), (FINE, "照初審建議就好")) if n[w]
    )


def brief(path, items, sheets, loose=()):
    """給做初審的 agent：每一題的代號、題目、可以選什麼、附的資料，和要寫的格式。loose 是沒有程式對過的數字。"""
    f = Path(path).with_name(f"{Path(path).stem}_初審.json")
    L = [i for i in items if i["type"] != "意見" and fresh(i)]
    out = [
        f'初審 {len(L)} 題。最好交給沒畫過這張圖的人（另開一個 agent）；自己看自己畫的就寫 "same": true。',
        "每一題先去圖上看（what、find、measure、look）、去查規定（know），再寫。存成：",
        f"  {f}",
        '{"by": "哪個模型", "same": false, "answers": {"代號": {',
        '  "who": "先改｜你｜別人｜照建議",',
        '  "options": [["改用 φ15", 1, "放流量變成 0.051 cms，超過允許的"], ["照圖上這樣", 0, "…"]],   題目講得不清楚才寫：每個選擇、要不要改圖、選了會怎樣',
        '  "pick": "建議選哪一個，照字抄",   "why": "為什麼，一兩句",',
        '  "cite": ["圖上的字，照抄，底圖的也算"], "from": [["需求.md", "原文，照抄"]], "calc": ["體積：70.04*1.25 = 87.55 m³"],',
        '  "whom": "問誰", "ask": "要問他的話，整句寫好，他可以直接轉傳"',
        '}}, "more": [{"sheet": "D-03", "q": "清單沒問到、你自己看到的事", "cite": […], "who": …, "pick": "要改", "why": …}]}   會多出一題，格式一樣',
        "",
        "who 怎麼分：",
        "  先改　　畫錯了：需求寫得很清楚，圖上不一樣。附 from，pick 選要改圖的。改好再給他看，不佔他的時間",
        "  你　　　後果大、沒有根據、兩邊都說得通。**要緊的寫前面**，頁面照你寫的順序問",
        "  別人　　要先問自來水單位、建築師這些人",
        "  照建議　不用改圖，而且附得出根據（cite、from、calc 至少一種）",
        "程式會改回「你」的：要改圖的、沒有根據的、沒決定不能往下做的、他交代的、改過的地方、放水的題目。",
        "程式只核對原文在不在、算式對不對，**推論要你自己再想一次**。",
        "",
    ]
    for i in L:
        at = sheets[i["sheet"]]["n"].split()[0] if i.get("sheet") is not None else "整套"
        out.append(f"{i['key']}　{i['type']}｜{at}｜{i['q']}")
        if i.get("answers"):
            out.append(f"       可以選：{'、'.join(a[0] for a in i['answers'])}")
        out += [f"       {x}" for x in i["facts"][:4]]
        if i.get("whom"):
            out.append(f"       題目寫了要問：{i['whom']}")
        if i.get("nums"):
            out += [f"       {x}" for x in loose]
        if a := i.get("first"):
            out.append(f"       初審過了：{i['who']}｜{a.get('pick', '')}｜{a.get('why', '')[:80]}")
    return "\n".join(out)
