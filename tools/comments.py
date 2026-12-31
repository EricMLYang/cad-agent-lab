"""審查意見來了到回覆表交出去，這一輪從頭跟到尾。

    python cad.py comments 案子 審查會議紀錄.pdf      讀成一條一條：幾條、誰處理、講的是哪張圖；同時把現在的圖留底
    python cad.py comments 案子                      做到哪了：哪幾條還沒回、圖上改了什麼對得上哪一條
    python cad.py comments 案子 --say 3 "照改，詳圖 D-02"      （或 --say 回覆.txt，一行一條「3：…」）
    python cad.py comments 案子 --out 回覆表.docx     寫成回覆對照表。跟留底的圖比，改了什麼、在哪張圖，先寫好草稿
    python cad.py comments 案子 回覆表.docx          送出去之前核對：說改了的，圖真的改了嗎；漏了哪幾條
    python cad.py comments 案子 紀錄.pdf --list 清單.txt   程式讀不好的（它會說哪幾段沒收進來），自己列清單，由它拿原文對

會議紀錄、回覆表吃 PDF、Word、Excel、文字檔。給一張圖也可以。分給誰、講哪張圖、回覆草稿都是程式猜的，看過再用；猜錯的用 --hand、--say 改。"""

import argparse, contextlib, difflib, hashlib, json, re, sys, tempfile, time
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain, marks, minutes
from after import DATE
from facts import apart
from han import trad
from index import norm
from ledger import typable
from minutes import NIL, bare, flat, tidy
from read import AMOUNT, UNIT, Lost, Reader, ours, short
from records import Bad, Dxf, rel, swap_in, wording

HANDS = {
    "圖": "圖上要動手的",
    "定": "要設計者決定或說明的",
    "算": "要計算的",
    "文": "不在圖上的（預算、報告、規範）",
    "無": "沒有意見的",
}
STORE = "審查意見.json"
DOCS = (".xlsx", ".docx", ".odt", ".csv", ".md", ".txt", ".pdf")
cut = lambda t, n: (t := " ".join(t.split()))[:n] + ("…" if len(t) > n else "")

# ---- 講的是哪張圖 ----
CODE = r"([A-Z]{1,4})\s?-\s?(\d[0-9OIL]{1,3}(?![A-Z0-9])|[OIL]{1,2}\d{1,2}|\d{1,4})([A-Z]?)(?![\d.]|\s?-\s?\d|\s?[x×*]\s?\d)"
TO = re.compile(r"\s*(?:~|至|到|—|–)\s*(?:第|圖(?:號|說)?)?\s*(?:([A-Z]{1,4})\s?-\s?)?(\d{1,4})(?![\d.+])")
AND = re.compile(r"\s*[、,，/&及和與]\s*(\d{1,3})(?![\d.]|\s?-\s?\d|\s*(?:K\s*\+|[CMK]?M\b|%|公|[座處條張點支孔年月日個種項次樓層級組根.]))")  # fmt: skip
NOISE = "NY H BH CNS ASTM AASHTO ISO PVC RC PC RCP AC TWD TWVD UTM NO GL EL".split()
STEEL = re.compile(
    r"(?:SDW?|SS|SM|SN|SUS|A|F)-(?:280|400|420|490|570|304|316|325|572|615|706|1554)$"
)  # 鋼筋、鋼材的規格
TWO = r"(?<![A-Z0-9.])(?<![A-Z0-9]-)([A-OQ-Z]\d)-(\d{1,2})(?![\d.]|\s?-\s?\d)"  # 「設計圖-L2-7」；P2-7 是報告的頁碼
OF = r"圖(?:號|說|面|名)?(?:中之?|內之?|[、,]\s*)?\s*[:-]?\s*"
PART = re.compile(
    rf"(?:{OF}|張號?\s*:?\s*|及|和|與|、)(\d{{1,3}}/(?:\d{{1,3}}|[A-Z]{{1,3}}))(?![\dA-Z/])|(?<![\d/])(\d{{1,3}}/\d{{1,3}})\s*圖號"
)  # 「圖 7/13」「圖號 12/L」
PAPER = re.compile(r"(?:附?表|(?<![構地])圖)\s*\d+(?:[.-]\d+)*[a-z]?(?!\s*[張個處幅]|\s*/\s*[\dA-Z])|(?<![A-Za-z])[Pp]\s?\.?\s?\d+(?:-\d+)?|第\s*\d+\s*頁|附錄[一二三四五六七八九十\d]*|第\s*[一二三四五六七八九十\d.-]+\s*[章節]")  # fmt: skip


COMMA = r"\s*[、,，及和與]\s*"
BARS = {"10", "13", "16", "19", "22", "25", "29", "32", "36", "39", "43"}  # 鋼筋的號數：「鋼筋詳圖 D10」不是圖號


def also_(t, i):
    """「A-13、14」後面那個。「3)」多半是下一條的編號，除非括號是前面打開的：「(A-13、14)」。"""
    r = AND.match(t, i)
    return r if r and not (re.match(r"\s*[)）]", t[r.end() :]) and t.rfind("(", 0, i) <= t.rfind(")", 0, i)) else None


def cites(say, known=()):
    """這句話講到哪幾張圖：(["A-23", "A-24"], [報告裡的頁碼和表號])。known 是這套圖有的圖號；沒給就只照寫法認。
    「A-23、24」「A-14 至 A-17」「圖說 A9-A11」「圖 7/13」都認得；「P2-7」「表 2-2」「圖 6.5a」是報告的，不是圖號。"""
    t, out = flat(trad(say)).upper(), []
    have = {k.upper().replace(" ", ""): k for k in known}
    front = {m[1] for k in have if (m := re.match(r"([A-Z]+)-?\d", k))}

    def put(a, n, x=""):
        n = (
            n if f"{a}-{n}{x}" in have else n.translate(str.maketrans("OIL", "011"))
        )  # 「STD-O1」「P-0l」：英文字母打成的數字
        c = f"{a}-{n}{x}"
        c = have.get(c) or have.get(f"{a}{n}{x}") or next((k for k in have.values() if k.replace("-", "").upper() == f"{a}{int(n)}{x}"), c)  # fmt: skip
        out.append(c) if c not in out else None
        return n

    # 少寫一槓的：「圖 A12」、「圖說中 A9-A11 及 LA4-LA6」。B1-B2 是兩個陰井中間那一段，前面有講「圖」的才算
    t = re.sub(r"(?<![A-Z0-9])([A-Z]{1,4})(\d{1,3})\s*[-~至]\s*\1(\d{1,3})(?![\d.A-Z])", lambda m: f"{m[1]}-{m[2]}~{m[1]}-{m[3]}" if re.search(r"圖[^。；]{0,24}$", t[: m.start()]) else m[0], t)  # fmt: skip
    bar = lambda m: m[2] == "D" and m[3] in BARS and f"D{m[3]}" not in have and "筋" in t[max(0, m.start() - 12) : m.end() + 6]  # fmt: skip
    t = re.sub(rf"({OF})([A-Z]{{1,4}})(\d{{1,3}})(?![\d.A-Z-])", lambda m: m[0] if bar(m) else f"{m[1]}{m[2]}-{m[3]}", t)  # fmt: skip
    for k in have:  # 這套圖真的有的圖號，整個寫出來就算。只有一兩個數字的（B2）會跟陰井同名，前面要有「圖」
        if m := re.fullmatch(r"([A-Z]{1,4})(\d{3,4})", k):
            t = re.sub(rf"(?<![A-Z0-9-]){k}(?![\d.A-Z×*-])", f"圖 {m[1]}-{m[2]}", t)
    # 「A105、E106、W108 圖號之圖說」「W104 平面圖」：講圖的字寫在後面
    t = re.sub(rf"(?<![A-Z0-9-])((?:[A-Z]{{1,3}}\d{{3}}{COMMA})*(?!(?:{'|'.join(NOISE)})\d)[A-Z]{{1,3}}\d{{3}})(?=\s*(?:圖[號說面]|[\u4e00-\u9fff]{{1,3}}圖(?!案)))", lambda m: "圖 " + re.sub(r"([A-Z])(\d)", r"\1-\2", m[1]), t)  # fmt: skip
    was = ""
    while was != t:  # 「圖號 E100、E101」：後面那個也是
        was, t = t, re.sub(rf"([A-Z]-(\d{{1,4}}){COMMA})([A-Z]{{1,4}})(\d{{1,4}})(?![\d.A-Z-])", lambda m: f"{m[1]}{m[3]}-{m[4]}" if len(m[2]) == len(m[4]) and (len(m[4]) > 2 or m[1][0] == m[3]) else m[0], t)  # fmt: skip
    t = re.sub(rf"({OF})([A-Z]{{1,3}})\s*/\s*(\d{{2,3}})(?![\d.A-Z/-])", r"\1\2-\3", t)  # 「圖 C/01」就是 C-01
    t = re.sub(r"([A-Z]-?\d{1,3})/(\d{1,3})(?!\d)", lambda m: m[0] if int(m[2]) == int(re.search(r"\d+$", m[1])[0]) + 1 else m[1], t)  # 「S-18/00」後面是總張數  # fmt: skip
    for m in re.finditer(TWO, t):
        if f"{m[1]}-{m[2]}" in have or re.search(OF + "$", t[: m.start()]) or not t[: m.start()].strip() or re.match(r"\s*[之的].{0,4}圖", t[m.end() :]) or out and re.search(rf"[A-Z]\d-\d{{1,2}}{COMMA}$", t[: m.start()]):  # fmt: skip
            out.append(have.get(f"{m[1]}-{m[2]}", f"{m[1]}-{m[2]}"))
    out = list(dict.fromkeys(out))
    rx, i = re.compile(rf"(?<![A-Z0-9.\-]){CODE}"), 0
    while m := rx.search(t, i):
        near = re.search(r"圖(?:號|說|面)?(?:中之?|內之?)?\s*[:-]?\s*$|[詳見]\s*$", t[: m.start()]) or out and re.fullmatch(r"\s*[、,，及和與]\s*", t[i : m.start()])  # fmt: skip
        i, (a, n, x) = m.end(), m.groups()
        if f"{a}-{n}{x}" not in have and not near:
            if a in NOISE and not (n[0] == "0" and a in ("H", "RC", "PC", "AC")) or front and a not in front:
                continue
            if STEEL.match(f"{a}-{n}") or re.search(
                r"(?:[池井溝樁牆孔管點柱梁閘窗門]|ASTM|CNS)\s*$", t[: m.start()]
            ):  # 沉砂池 ST-1
                continue
        n = put(a, n, x)
        while True:
            if (r := TO.match(t, i)) and (r[1] or a) == a and int(n) < int(r[2]) <= int(n) + 60:
                for k in range(int(n) + 1, int(r[2]) + 1):
                    put(a, str(k).zfill(len(n)))
            elif not (r := also_(t, i)):
                break
            else:
                put(a, r[1].zfill(len(n)))
            n, i = r[r.lastindex], r.end()
    for m in PART.finditer(t):  # 第幾張／共幾張。「1/100」是比例；「及」前面要先有一個
        c = m[1] or m[2]
        if not re.match(r"1/\d*0$", c) and (m[2] or m[0][0] in "圖張" or any("/" in x for x in out)) and c not in out:
            out.append(c)
    return out, list(dict.fromkeys(re.sub(r"\s+", "", x[0]) for x in PAPER.finditer(flat(trad(say)))))


# ---- 誰來處理 ----
DO = r"補(?!助|償|強|注|給|貼|充?.{0,6}(?:計算|分析|依據|說明|檢討|檢核|資料|數據))|缺(?!點|失)|備註|標[示註明出誌]|繪[製出]|詳繪|(?<![計規策企])畫[出上明成有]|註明|加註|敘明|列出|拆成|更正|修正|統一|不符|不一致|有誤|對不起來|未[見標示註]|不清|太小|過於簡單|重疊"
ON = r"圖[說面例名號框層紙]?|[剖斷]面|詳圖|大樣|尺寸|座標|坐標|位置|高程|里程|樁號|比例|線[型條]?|字[體高]|編號|標準圖|指北|樹種|方式|照片|數量表"
ASK = r"是否|可否|能否|考[量慮]|評估|斟酌|研議|合宜|適[當合宜]|不宜|為何|如何|何在|何處|為什麼|原因|必要性|可行|疑慮|[嗎呢]|\?|建議.{0,16}(?:改|採|選|增設|減|縮|放大|設置|保留|取消)|可以|過多|太[多密]|妥適"


def hand(say, D=None, sheets=()):
    """這一條先歸誰：["圖", "文"]，第一個是主要的。圖＝繪圖員可以動手；定＝要設計者決定或說明；算＝要計算；文＝預算、報告、規範。
    算和文的字寫在領域包的 [hand]。"""
    t = flat(trad(say)).replace("\n", " ")
    if NIL.match(tidy(t)):
        return ["無"]
    W = getattr(D, "hand", None) or {}
    n = {k: len(set(re.findall(W[k], t, re.I))) if W.get(k) else 0 for k in ("算", "文")}
    draw = re.search(rf"(?:{DO}).{{0,24}}(?:{ON})|(?:{ON}).{{0,30}}(?:{DO})", t) or sheets and re.search(DO, t)
    to = re.search(
        r"(?:改|更改|調整|修改|降低?|提高|加[大寬深高])[為成至到]\s*[^，。；]{0,6}\d", t
    )  # 「請改為 102.70」
    draw = draw or to and not re.search(r"建議|考量|是否|可否|能否|評估", t[: to.start()])
    lead = sheets and re.match(r"\s*(?:請於|有關)?\s*圖?[號說]?\s*[A-Z]{1,4}-?\d", t)
    s = {
        "圖": 2.2 * bool(draw) + (0.8 if lead else 0.6 * bool(sheets)),
        "定": min(len(set(re.findall(ASK, t))), 3) * 0.9,
        "算": n["算"] * 1.3,
        "文": n["文"] * (0.6 if lead else 1.2),  # 「圖 A-01 的坐標是否與規劃報告一致」：講的是圖
    }
    L = sorted((k for k in s if s[k] > 0), key=lambda k: -s[k])
    return [k for k in L if s[k] >= s[L[0]] * 0.45][:3] if L else ["定"]


# ---- 字跟字有沒有在講同一件事 ----
PLAIN = r"設計|圖[說面號名]?|補充|標[示註明]|說明|工程|本案|本次|本計[畫劃]|相關|部分|請|建議|應|是否|再|確認|修正|檢討|考[量慮]|補[繪列]|配合|辦理|遵照|委員|意見|感謝|指教|詳|見|已|並|為|於|之|的|與|及|和|或|等|其|該|此|第|改|成|原|新[增建設]|增[加列設]|調整|更[正新]|註明|加註|尺寸|數量|位置|高程|目前|現況|依|將|至|有關|各|內|處|張|條|過|無|未|不|是|有|可|能|以|在|由|到"


STATION = re.compile(r"(\d+)\s*k\s*\+\s*(\d+(?:\.\d+)?)", re.I)


def nouns(t):
    """句子裡可以拿來對的詞：代號（B2、T06、HDPE）和兩個字以上、不是客套話的中文。"""
    t = clean(t)
    code = {
        c for c in re.findall(r"(?<![a-z0-9])[a-z]{1,4}-?\d{1,3}[a-z]?(?![a-z0-9])|(?<![a-z])[a-z]{2,}(?![a-z])", t)
    } | {m[0] for m in re.finditer(r"(?<![a-z0-9-])([a-z0-9])-\1(?![a-z0-9-])", t)}  # A-A、1-1 剖面
    code |= {f"{float(m[1]) * 1000 + float(m[2]):g}樁" for m in STATION.finditer(t)}
    runs = [r for r in re.findall(r"[\u4e00-\u9fff]+", re.sub(PLAIN, " ", t)) if len(r) > 1]
    return {
        c for c in code if not re.fullmatch(r"[ckm]?m[23]?|kg|kgf|fc\d*|el|no|id|od|at|of|to|in|on|and|the|for", c)
    }, {r[i : i + 2] for r in runs for i in range(len(r) - 1)}


tags = lambda c: {
    x for x in c if re.search(r"\d|^.-.$", x) and x[-1] != "樁"
}  # B2、D13、A-A：拿來分是不是同一個。PVC 不算
clean = lambda t: norm(DATE.sub(" ", flat(trad(t or ""))))


def kin(a, b):
    """兩段字有幾個一樣的詞。代號一樣算兩個。"""
    (ca, ha), (cb, hb) = a, b
    return 2 * len(ca & cb) + len(ha & hb)


def amounts(t):
    """字裡的數字：[(怎麼寫, 數字, 單位)]。圖號、日期、頁碼先拿掉。1:30、2% 也算。"""
    t = re.sub(
        r"[①-⑳]|(?:^|(?<=[\s。；;:：]))\d{1,2}(?:\s*[.、)）](?=\s*[\u4e00-\u9fffA-Za-z「(（])|[.、)）]\s+(?=\d))",
        " ",
        t or "",
    )  # 「1. 尺寸單位 m」的 1
    t = re.sub(
        r"(?<![a-z0-9])[a-z]{1,4}\s?-\s?\d+(?!\.?\d)[a-z]?|第\s*\d+\s*[頁條點項次節章款]|[pP]\.?\s?\d+(?:-\d+)?",
        " ",
        clean(t),
    )
    km = [(m[0], float(m[1]) * 1000 + float(m[2]), "樁") for m in STATION.finditer(t)]  # 0K+180 不是 180
    t = STATION.sub(" ", t)
    out = km + [(m[0], float(m[2]) / float(m[1]) if float(m[1]) else 0, "比") for m in re.finditer(r"(\d+(?:\.\d+)?)\s*[:/]\s*(\d+(?:\.\d+)?)(?![\d/:])", t)]  # fmt: skip
    t = re.sub(r"\d+(?:\.\d+)?\s*[:/]\s*\d+(?:\.\d+)?", " ", t)
    out += [(m[0], float(m[1]), "%") for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", t)]
    t = re.sub(r"\d+(?:\.\d+)?\s*%", " ", t)
    return out + [(m[0].strip(), float(m[1]), m[2] or "") for m in AMOUNT.finditer(t)]


def equal(a, b):
    """同一個量嗎：15 公分、15（圖上沒寫單位）、0.15 m 都算。有寫單位的要換算以後一樣。"""
    (_, x, u), (_, y, v) = a, b
    if {u, v} & {"比", "%", "樁"}:
        return u == v and abs(x - y) < 1e-6 * max(1, abs(x))
    if u and v:
        return abs(x * UNIT[u] - y * UNIT[v]) < 1e-9 * max(1, abs(x * UNIT[u]))
    return any(abs(x * k - y) < 1e-9 * max(1, abs(y)) for k in ((1,) if not u and not v else (1, 0.01, 0.001, 100, 1000, 0.1, 10)))  # fmt: skip


clauses = lambda x: [c for c in re.split(r"(?<=[。；;\n])|\s(?=\d{1,2}[.、]\s)", x) if c.strip()]


def label(t, a, most=4):
    """數字前面緊接著的那個詞：「溝底 EL.22.72」是溝底，「孔頂 EL.102.75」是孔頂，「C=0.60」是 C。沒有就是空的。"""
    if m := re.search(rf"(?<![a-z])([a-z]{{1,2}})=(?={re.escape(a[0])}(?![\d.]))", clean(t)):
        return m[1] if m[1] not in ("el", "d", "t", "b", "h", "l", "w") else ""
    m = re.search(rf"([\u4e00-\u9fff]+)[^\u4e00-\u9fff\d]{{0,8}}(?<!\d)(?<!\d\.){re.escape(a[0])}(?![\d.])", clean(t))
    return m[1][-most:] if m else ""


def parts(was, now):
    """一段長說明改了好幾句，一句算一處：[(舊的, 新的)]。不拆的話，同一段改了保護層，別人說改了鋼筋規格也會算對。短的就是它自己。"""
    if not was or not now or was == now or len(was) + len(now) < 90:
        return [(was, now)]
    A, B, out = clauses(was), clauses(now), []
    no = lambda L: [
        re.sub(r"^\s*(?:\d{1,2}[.、]|[①-⑳])\s*", "", x).strip() for x in L
    ]  # 前面插一條，後面的編號跟著變，不算改
    for o, i, j, k, l in difflib.SequenceMatcher(None, no(A), no(B), autojunk=False).get_opcodes():
        if o != "equal":
            out += list(zip(A[i:j], B[k:l])) if j - i == l - k else [(" ".join(A[i:j]), " ".join(B[k:l]))]
    return out or [(was, now)]


# ---- 一整套圖，現在的跟留底的 ----
SHEET = r"(?:[A-Z]{1,4}-){0,2}[A-Z]{1,4}-?\d{1,3}[A-Za-z]?"
BOX = re.compile(
    r"日\s*期|版\s*[次本]|圖\s*[號名]|張\s*[號次]|頁\s*次|比\s*例|材\s*料|單\s*位|設\s*計|繪\s*圖|製\s*圖|校\s*[核對]|審\s*[核查定]|核\s*[定准]|date|rev(?:ision)?\.?|scale|sheet(?: no\.?)?|(?:dwg|drawing) no\.?",
    re.I,
)  # 圖簽上的格子


class Set:
    def __init__(s, where, base=None):
        p = Path(where).resolve()
        if not p.exists():
            raise Lost(f"找不到 {where}")
        s.dir, s.whole = domain.home(p), p.is_dir()
        s.files = ours(p) if s.whole else [p]
        if not s.files:
            raise Lost(f"{p.name} 裡面沒有我們畫的圖（對方的原檔、底圖、交出去的不算）")
        s.base, s._r, s._w, s._d, s.frame, s.asks = base or {}, {}, {}, None, set(), []

    def R(s, f):
        if f not in s._r:
            s._r[f] = Reader(f, quiet=True)
        return s._r[f]

    def name(s, f):
        return rel(f, s.dir)

    def about(s, f, R=None):
        """單獨一個數字在講什麼：{編號: 「內寬 B」}。表格的一格看同一列左邊和這一欄最上面，平面上的面積看正上方的房間名。"""
        R = R or s.R(f)
        if hasattr(R, "_about"):
            return R._about
        R._about = {}
        T = R.rows("text is not null and vis = 1 and ref is null and x0 is not null and h > 0 and kind in ('TEXT', 'MTEXT', 'ATTRIB') and length(text) < 40")  # fmt: skip
        for sp in {r["space"] for r in T}:
            L = [r for r in T if r["space"] == sp]
            x0, y0, x1, y1 = (np.array([r[k] for r in L], float) for k in ("x0", "y0", "x1", "y1"))
            mid, named = (y0 + y1) / 2, np.array([bool(re.search(r"[\u4e00-\u9fff]|[A-Za-z]{3,}", r["text"])) for r in L])  # fmt: skip
            label_ = named | np.array([bool(tags(nouns(r["text"])[0])) for r in L])
            top_ = named | np.array([bool(STATION.fullmatch(r["text"].strip())) for r in L])
            for i, r in enumerate(L):
                if re.search(r"[\u4e00-\u9fff]{2}", r["text"]) or not re.search(r"\d", r["text"]):
                    continue
                h = r["h"]
                far = x0[i] - x1
                row, top = [], y1[i] + 3 * h  # 正上方三行以內；是表的話，找到這一欄最上面
                left, edge = np.flatnonzero((abs(mid - mid[i]) < 0.6 * h) & (far > -0.2 * h)), x0[i]
                for j in left[np.argsort(far[left])]:
                    if edge - x1[j] > 30 * h:  # 隔太遠，不是同一列了
                        break
                    edge = min(edge, x0[j])
                    if not label_[j]:
                        continue
                    if not row and BOX.fullmatch(trad(L[j]["text"]).strip()):  # 圖簽是一格名稱、一格內容
                        row, top = [j], -np.inf
                        break
                    col = label_ & ((abs(x0 - x0[j]) < 0.5 * h) | (abs(x0 + x1 - x0[j] - x1[j]) < h)) & (abs(mid - mid[i]) < 60 * h)  # fmt: skip
                    if far[j] < 12 * h or col.sum() > 2:  # 遠的，要排成一欄才算是表
                        row.append(j)
                    if col.sum() > 2:
                        top = max(top, y1[col].max() + 4 * h)
                up = np.flatnonzero(top_ & (y0 > y1[i] - 0.3 * h) & (y0 < top) & (x0 < x1[i]) & (x1 > x0[i]))
                S = sorted(row, key=lambda j: -far[j])[:3] + ([min(up, key=lambda j: y0[j])] if len(up) else [])
                if S:
                    R._about[R.tag(r)] = " ".join(dict.fromkeys(" ".join(L[j]["text"].split()) for j in S))
        return R._about

    def page(s, f, n):
        """這張圖怎麼叫：頁籤沒寫圖號、圖框裡有寫的，前面加上圖號。"""
        if not hasattr(s, "_page"):
            s._page = {}
        if f not in s._page:
            R, A, s._page[f] = s.R(f), s.about(f), {}
            for h, a in A.items():
                if re.search(r"圖\s*號|(?i:dwg|drawing|sheet)\s*\.?\s*(?i:no|number)", trad(a)):
                    r = R.tagged(h.lstrip("#"))[0]
                    if re.fullmatch(rf"\s*{SHEET}\s*", r["text"]):
                        for q in [q for q, *_ in R.printed(r)] or [r["space"]]:
                            s._page[f].setdefault(q, r["text"].strip())
        no = s._page[f].get(n)
        return f"{no} {n}" if no and not re.match(SHEET, n) else n

    def known(s):
        """這套圖有哪些圖號：頁籤、圖框標題、圖框的「圖號」那一格和檔名上的。"""
        if not hasattr(s, "_known"):
            C = rf"(?<![A-Za-z0-9]){SHEET}(?![A-Za-z0-9])"
            s._known = {}
            for f in s.files:
                for sh in s.R(f).sheets:
                    for t in (s.page(f, sh["name"]), *(sh.get("title") or [])):
                        for c in re.findall(C, t)[:1]:
                            s._known.setdefault(c, (f, sh["name"]))
                for c in re.findall(C, f.stem)[:1]:
                    s._known.setdefault(c, (f, None))
                s.page(f, "")
                for n, c in s._page[f].items():  # 沒有出圖配置，直接畫在模型空間的：圖框裡寫的圖號
                    s._known.setdefault(c, (f, n))
        return s._known

    def words(s, f, R=None):
        """這張圖上看得到的字：[(編號, 字, 在哪幾張)]。圖簽上的字另外放在 s.frame。"""
        key = (f, R is None)
        if key not in s._w:
            Q = R or s.R(f)
            T = Q.rows("text is not null and vis = 1 and ref is null and length(text) > 0")
            s._w[key] = [
                (
                    Q.tag(r),
                    " ".join(r["text"].split()),
                    [s.page(f, n) for n in [n for n, *_ in Q.printed(r)] or [r["space"]]],
                )
                for r in T  # fmt: skip
            ]
            s.frame |= {(f, Q.tag(r)) for r in T if Q.layers().get(r["layer"], {}).get("is") == "圖框、圖簽"}
        return s._w[key]

    def moved(s):
        """跟留底的那一版比，動過的每一個：[{"f", "h", "how", "was", "now", "sheets", "noun"}]。沒有留底是 None。"""
        if s._d is not None or not s.base:
            return s._d
        import dxf_diff
        import things

        s._d = []
        for f in s.files:
            code = s.base.get(s.name(f))
            if code == marks.code(f):
                continue
            with tempfile.TemporaryDirectory() as t:
                raw = marks.kept(f, code) if code else None
                if raw is None:
                    s._d.append({"f": f, "h": "", "how": "新的圖", "was": "", "now": "", "sheets": [s.page(f, x["name"]) for x in s.R(f).sheets], "name": "", "noun": nouns(" ".join(t for x in s.R(f).sheets for t in (x["name"], *(x.get("title") or [])))), "who": [], "gone": [], "came": [], "prop": "", "near": (set(), set()), "fig": (set(), set()), "at": [], "frame": False})  # fmt: skip
                    continue
                old = marks.put(t, f, raw)
                c, A, B = dxf_diff.compare(Dxf.open(old), Dxf.open(f)), Reader(old, quiet=True), s.R(f)
                who, figs = {}, {g["name"]: g for Q in (A, B) for g in things.read(Q)["figs"]}
                for q in things.read(B)["things"]:
                    for h in [q["obj"], *(h for V in q["values"].values() for v in V for h in v["src"])]:
                        who.setdefault((h or "").lstrip("#").split(".")[0], []).append(q["name"])
                for how, H in (("改", c["changed"]), ("加", c["added"]), ("刪", c["deleted"])):
                    for h in H:
                        k, a, b = h.split("/")[-1], None, None
                        for Q, on in ((A, how != "加"), (B, how != "刪")):
                            try:
                                r = Q.tagged(k)[0] if on else None
                            except Lost:
                                r = None
                            a, b = (r, b) if Q is A else (a, r)
                        say = lambda r: " ".join((r["text"] or "").split()) if r else ""
                        P = [x for r, Q in ((b, B), (a, A)) if r for x in Q.printed(r) or [(r["space"], r["x"] or 0, r["y"] or 0)]]  # fmt: skip
                        on = [n for n, *_ in P]
                        fig = [g["name"] for g in figs.values() if any(g["space"] == n and g["box"][0] <= x <= g["box"][2] and g["box"][1] <= y <= g["box"][3] for n, x, y, *_ in P)]  # fmt: skip
                        lay = B.layers().get((b or a or {}).get("layer"), {}) if b or a else {}
                        name = s.about(f, B if b else A).get("#" + k, "")
                        frame = lay.get("is") == "圖框、圖簽" or (b or a or {}).get("kind") == "ATTRIB" or bool(BOX.fullmatch(trad(name).strip()))  # fmt: skip
                        more = [name, *who.get(k, []), lay.get("note") or "", (lay.get("is") or "").replace("文字", "").replace("尺寸", "")]  # fmt: skip
                        side = [w for r in (b,) if r and "DIM" not in r["kind"] and re.fullmatch(r"[-+−±\d.,%:/\s]+", say(r)) and P for (n, x, y, *_) in P[:1] for L, wide in [beside(s, f, n, x, y)] for v, _, w in L[1:4] if v < wide]  # fmt: skip
                        near = tuple(set().union(*(w[i] for w in side)) for i in (0, 1))
                        for p, q in parts(say(a), say(b)):
                            gone, came = ([x for x in amounts(u) if not any(equal(x, y) for y in amounts(v))] for u, v in ((p, q), (q, p)))  # fmt: skip
                            s._d.append({"f": f, "h": "#" + k, "how": how, "was": p, "now": q, "sheets": list(dict.fromkeys(s.page(f, n) for n in on)), "noun": nouns(" ".join([p, q, *more])), "name": name, "who": who.get(k, []), "gone": gone, "came": came, "prop": "|".join(PROP[x[0]] for x in c["changed"].get(h, ()) if x[0] in PROP) if how == "改" and p == q else "", "near": near, "fig": nouns(" ".join(fig)), "at": fig[:1], "frame": frame})  # fmt: skip
        return s._d

    def papers(s, skip=()):
        """案子裡的文件：[(檔名, 在哪, 字)]。會議紀錄、回覆表、我們自己產生的不算；對方給的（需求）也不算，那不是我們改的。
        只給一張圖、又沒有開案子的，只看圖旁邊：圖放在桌面上，不要把整個桌面的文件都讀過。"""
        if not hasattr(s, "_p"):
            import ledger

            need, s._p, L, s.bad = domain.needs(s.dir), [], [], []
            own, off = s.whole or domain.case(s.dir), {"交付", "判讀", "範本", "需求"}
            for p in sorted((s.dir.rglob if own else s.dir.glob)("*")) if s.dir.is_dir() else ():
                part = p.relative_to(s.dir).parts
                if p.suffix.lower() not in DOCS or not p.is_file() or p.name in skip or off & set(part) or any(x.startswith((".", "~")) for x in part):  # fmt: skip
                    continue
                if need and p.resolve().is_relative_to(need.resolve()) or p.stat().st_size > 30e6 or p.name in ("notes.md", "README.md") or re.search(r"回[覆復應]|答[覆復]|意見|會議[紀記]錄", p.stem):  # fmt: skip
                    continue
                L.append(p)
            s.docs = L
            if len(L) > (200 if own else 20):
                s.docs = [p for p in L if own and any(re.search(x, p.stem) for x in PAPERS.values())][:200]
                s.bad.append(
                    f"文件有 {len(L)} 份，只對檔名像預算書、計算書的 {len(s.docs)} 份"
                    if own
                    else f"「{s.dir.name}」裡有 {len(L)} 份文件，不像只放這個案子的，所以預算書、計算書都沒有對。把圖和這個案子的文件放進同一個資料夾，就會一起對"
                )
            for p in s.docs:
                try:
                    s._p += [(rel(p, s.dir), at, t) for at, t in ledger.pages(p) if t.strip()]
                except Exception as e:  # 一份讀不出來，其他的照查，並且說出來
                    s._p.append((rel(p, s.dir), "", ""))
                    s.bad.append(f"讀不了 {p.name}：{e}")
        return s._p


# ---- 存起來 ----
class Round:
    """這個案子的審查意見。一次審查一輪，最後一輪是現在的；前幾輪留著，才知道哪一條是第二次提。"""

    def __init__(s, where):
        s.dir = domain.home(where)
        s.f = s.dir / STORE
        s.all = json.loads(s.f.read_text(encoding="utf-8"))["rounds"] if s.f.is_file() else []
        p = Path(where).resolve()
        s.one = rel(p, s.dir) if p.is_file() and p.is_relative_to(s.dir) else ""

    # 桌面上放了別案的圖，紀錄也存在同一個檔：給了一張圖，就只看那張圖的
    mine = property(lambda s: [r for r in s.all if not s.one or not r["base"] or s.one in r["base"]])
    now = property(lambda s: s.mine[-1] if s.mine else None)

    def save(s):
        t = s.f.with_name(s.f.name + ".new")
        t.write_text(json.dumps({"rounds": s.all}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        swap_in(t, s.f)


def alike(a, b):
    """兩條意見像不像，0 到 1。"""
    a, b = bare(a), bare(b)
    if not a or not b:
        return 0
    if a in b or b in a:
        return min(len(a), len(b)) / max(len(a), len(b)) * 0.4 + 0.6 if min(len(a), len(b)) > 7 else float(a == b)
    A, B = ({x[i : i + 2] for i in range(len(x) - 1)} for x in (a, b))
    return 2 * len(A & B) / max(1, len(A) + len(B))


class Which(Lost):
    """要人選是哪一個工程。"""


def whose(M, S, job=""):
    """一份紀錄好幾個工程的，哪一個是這套圖的：照 --job，不然跟圖框上的工程名稱、資料夾的名字比。回傳 (第幾個, 說明)。"""
    J = M["jobs"]
    if len(J) < 2:
        return None, ""
    if job:
        k = int(job) - 1 if job.isdigit() else next((i for i, j in enumerate(J) if bare(job) in bare(j)), -1)
        if not 0 <= k < len(J):
            raise Lost(f"沒有「{job}」這個工程，有的是：" + "；".join(f"{i} {j}" for i, j in enumerate(J, 1)))
        return k, ""
    from review_page import named

    mine = [n for f in S.files if (n := named(S.R(f)))] + [S.dir.name]
    P = sorted(((max(alike(j, n) for n in mine), i) for i, j in enumerate(J)), reverse=True)
    if P[0][0] > 0.45 and P[0][0] > P[1][0] + 0.1:
        return P[0][1], ""
    L = "\n".join(
        f"   --job {i}　{cut(j, 60)}（{sum(q['job'] == i - 1 for q in M['items'])} 條）" for i, j in enumerate(J, 1)
    )
    raise Which(f"這份紀錄有 {len(J)} 個工程，看不出哪一個是這套圖的（圖框上寫的是「{mine[0]}」）。加一個再跑：\n{L}")


def listed(f, g):
    """程式讀不懂的版面、掃描的，agent 自己看著原文列成清單 g（一條一行「某委員：」「1. …」），這裡拿原文 f 對：
    每一句都要是原文的，原文裡像意見的都要在清單裡。"""
    M = minutes.read(g)
    M["note"] = [f"照 {Path(g).name} 收的"]
    try:
        L, T, _ = minutes.lines(f)
    except Bad as e:
        M["note"].append(f"原文沒有字可以對（{e}），清單有沒有漏、有沒有抄錯，要有人看著原文對一次")
        return M
    core, twice = minutes.core, minutes.running(L)
    pool = "".join(core(minutes.plain(l)) for _, l in L if not minutes.FOOT.match(minutes.plain(l)) and tidy(flat(l)) not in twice)  # fmt: skip
    cells = [core(c) for _, rows in T for r in rows for c in r]
    if bad := [q for q in M["items"] if core(q["say"]) not in pool and not any(core(q["say"]) in c for c in cells)]:

        def off(say):  # 從哪裡開始不一樣
            c, n = core(say), 0
            while c[: n + 1] in pool:
                n += 1
            i = pool.find(c[:n])
            return f"清單「…{c[max(0, n - 8) : n + 8]}…」，原文「…{pool[max(0, i + n - 8) : i + n + 8]}…」" if n > 3 else "原文找不到這一句"  # fmt: skip

        raise Lost(
            f"清單有 {len(bad)} 條跟原文對不起來，沒有收。要照抄原文，不要改寫、不要合併，編號寫成「1.」：\n"
            + "\n".join(f"   {by_(q)}「{cut(q['say'], 30)}」：{off(q['say'])}" for q in bad[:12])
        )
    try:  # 期限、結論、工程名稱：清單沒寫的用程式讀到的
        O = minutes.read(f)
        M |= {k: M[k] or O[k] for k in ("due", "end", "jobs")}
    except Bad:
        pass
    have = core("".join(q["say"] for q in M["items"]))
    left = minutes.missed(L, M) + [(q["page"], q["say"]) for q in minutes.table(T) if core(q["say"]) not in have]
    M["note"].append(
        f"原文還有 {len(left)} 段像是意見，清單裡沒有，看一下是不是漏了："
        + "".join(f"\n     {f'p{p} ' if p else ''}{cut(s, 60)}" for p, s in left[:12])  # fmt: skip
        if left
        else f"{len(M['items'])} 條都是原文的字，原文像意見的也都在清單裡"
    )
    return M


def start(S, W, f, job="", base="", by=""):
    """收下一份意見：讀成一條一條，對到圖上，把現在的圖留底。by 是 agent 自己列的清單。"""
    M = listed(f, by) if by else minutes.read(f)
    note = list(M["note"])
    items, sha = M["items"], hashlib.sha256(Path(f).read_bytes()).hexdigest()
    if not items and any(q.get("agree") for q in M["replies"]):  # 機關在回覆表上寫了核對意見：沒過的就是這一輪的
        fine = lambda t: (
            not t or NIL.match(t) or re.match(r"(?:同意|已修正|已補充|通過|合格|ok|准予|符合|洽悉|可)", t, re.I)
        )
        items = [{**q, "say": q["agree"], "was": q["say"], "said": q["reply"]} for q in M["replies"] if not fine(q["agree"])]  # fmt: skip
        note.append(f"這是核對過的回覆表：{len(M['replies'])} 條裡 {len(items)} 條機關還有意見，只收這些")
        items = [{k: v for k, v in q.items() if k not in ("reply", "sheet", "agree")} for q in items]
    k, _ = whose(M, S, job)
    if k is not None:
        note.append(f"這份紀錄有 {len(M['jobs'])} 個工程，只收「{cut(M['jobs'][k], 40)}」的；別的加 --job 換")
        items = [q for q in items if q["job"] in (k, None)]
    old = [q for r in W.mine if r["sha"] != sha for q in r["items"] if q.get("reply")] + M["replies"] * bool(M["items"])
    known, out = S.known(), []
    for n, q in enumerate(items, 1):
        q = {"n": n, **{x: q[x] for x in ("who", "part", "no", "say", "page", "was", "said") if q.get(x)}}
        sheets, paper = cites(f"{q.get('part', '')}：{q['say']}" if q.get("part") else q["say"], known)
        q |= {"hand": hand(q["say"], S.R(S.files[0]).D, sheets), "sheets": sheets, "paper": paper}
        if q["hand"] != ["無"]:
            q["lost"] = [c for c in sheets if c not in known] if known else []
            q["at"], q["val"] = spots(S, q), seats(S, q)
            if m := re.search(r"(?:前次|上次|前開|原審)\D{0,6}意見\s*第?\s*(\d+)", flat(q["say"])):
                b = next((o for o in old if o.get("no") == m[1] and alike(o["who"], q.get("who", "")) > 0.5), None)
            else:
                b = max(old, key=lambda o: alike(o["say"], q["say"]), default=None)
                b = b if b and alike(b["say"], q["say"]) > 0.6 else None
            if b:
                q["again"] = {"say": b["say"], "reply": b.get("reply", "")}
        out.append(q)
    r = {"file": Path(f).name, "sha": sha, "time": time.strftime("%Y-%m-%d %H:%M"), "job": M["jobs"][k or 0] if M["jobs"] else "", "due": M["due"][:1], "end": list(dict.fromkeys(q["say"] for q in M["end"] if q["job"] in (k, None) or k is None)), "base": {}, "docs": {}, "items": out}  # fmt: skip
    was = next((x for x in W.mine if x["sha"] == sha), None)
    if not was and base:  # 圖改了檔名：--base 舊的那個檔，回覆跟著過來
        was = next((x for x in W.all if x["sha"] == sha and Path(base).name in x["base"]), None)
    if was:  # 同一份再收一次：回覆和留底不要弄丟
        r |= {k: was[k] for k in ("base", "docs", "time", "wrote", "drafts", "out") if k in was}
        for q in out:
            if o := next((o for o in was["items"] if o["say"] == q["say"] and o.get("who") == q.get("who")), None):
                q |= {x: o[x] for x in ("reply", "by_hand") if x in o} | (
                    {"hand": o["hand"]} if o.get("by_hand") else {}
                )
        W.all.remove(was)
        note.append("這份之前收過，寫好的回覆和留底的圖都還在")
    if base or not r["base"]:
        r["base"] = keep(S, base)
        S.papers((Path(f).name,))
        r["docs"] = {
            rel(p, S.dir): hashlib.sha256(p.read_bytes()).hexdigest() for p in S.docs if p.name != Path(f).name
        }
    S.base = r["base"]
    W.all.append(r)
    W.save()
    return r, note


def keep(S, base=""):
    """收到意見時的圖留底，之後才比得出改了什麼。base 可以是存過的版本 v3，或舊圖、舊圖的資料夾。"""
    if not base:
        return {S.name(f): marks.keep(f) for f in S.files}
    out, p = {}, Path(base)
    for f in S.files:
        if p.exists():
            q = p if p.is_file() else next((x for x in (p / f.name, *p.rglob(f.name)) if x.is_file()), None)
            raw = q.read_bytes() if q else None
        else:
            from vault import Vault

            V = Vault(S.dir)
            raw = V.read(base, rel(f, V.dir)) if rel(f, V.dir) in V.files(base) else None
        if raw is not None:
            with tempfile.TemporaryDirectory() as t:
                (x := Path(t, f.name)).write_bytes(raw)
                c = marks.code(x)
                d = f.parent / ".審圖"
                d.mkdir(exist_ok=True)
                import gzip

                (d / f"{f.stem}_交辦_{c[:8]}{f.suffix}.gz").write_bytes(gzip.compress(raw, 6, mtime=0))
            out[S.name(f)] = c
    if not out:
        raise Lost(f"{base} 裡找不到同名的圖：{'、'.join(f.name for f in S.files[:6])}")
    return out


def spots(S, q, most=4):
    """這一條講的在圖上哪裡：[(哪個檔, 哪一張, 編號, 字)]。圖簽上的不算；拿不準的不要硬指。"""
    A, say, out = amounts(q["say"]), nouns(q["say"]), []
    quote = {bare(trad(w)) for w in re.findall(r"「([^「」]{2,40})」", q["say"])}  # 引號裡的字，圖上一樣的就是它
    code = say[0] - {c.lower() for c in (*q["sheets"], *S.known())}
    three = {w for w in re.findall(r"(?=([\u4e00-\u9fff]{3}))", trad(q["say"])) if {w[:2], w[1:]} <= say[1]}  # 變壓器、集水坑：三個字的名字  # fmt: skip
    want = {S.known()[c] for c in q["sheets"] if c in S.known()}
    for f in {f for f, _ in want} or S.files:
        sheets, maybe = {S.page(f, n) for g, n in want if g == f and n}, {}
        for h, t, on in S.words(f):
            if sheets and not sheets & set(on) or len(t) > 200 or (f, h) in S.frame:
                continue
            if re.fullmatch(rf"\s*{SHEET}\s*", t) and t.strip() in S.known() or re.search(SHEET, t) and re.search(r"1\s*[:：]\s*\d{2}", t):  # fmt: skip
                continue  # 圖框上的圖號、圖名那一整條：看整張就好
            k = kin(say, nouns(t))
            x = bare(trad(t))
            k += 3 * any(w == x or len(w) > 3 and w in x for w in quote) + (t.strip().lower() in code)
            v = sum(any(equal(a, b) for b in amounts(t)) for a in A) if k else 0
            row = (k + 2 * v - len(t) / 200, S.name(f), short(next(iter(sheets & set(on)), on[0])), h, cut(t, 30))
            if k + 2 * v >= (2 if sheets else 3):
                out.append(row)
            elif w := next((w for w in three if w in x), ""):
                maybe.setdefault(w, []).append(row)
        out += [r for L in maybe.values() if len(L) < 3 for r in L]  # 圖上只有一兩處的才算，到處都是的不要硬指
    return [x[1:] for x in sorted(out, reverse=True)[:most]]


def seats(S, q, most=5):
    """這一條講到的東西，那個數字寫在哪幾處：「B2 溝底 22.72：#28F、#A8E、#1A9、#51F」。文件裡寫著的也列。"""
    from about import mentioned

    A, say, out = amounts(q["say"]), flat(trad(q["say"])), []
    for f in S.files:
        for x in mentioned(S.R(f), q["say"])[:4]:
            for k, V in x["values"].items():
                for v in V:
                    if v["v"] is not None and (
                        any(equal((v["raw"], v["v"], v["unit"]), a) for a in A) or len(k) > 1 and k in say
                    ):
                        out.append(f"{x['name']} {k} {v['raw']}{v['unit']}：{'、'.join(v['src'][:8])}" + (f"（{f.name}）" if len(S.files) > 1 else ""))  # fmt: skip
    if q["hand"][0] in "文算" or "文" in q["hand"]:
        noun = nouns(q["say"])
        L = [(kin(noun, nouns(l)) + 2 * sum(any(equal(a, b) for b in amounts(l)) for a in A), f"{n} {at}「{cut(l, 40)}」") for n, at, x in S.papers() for l in x.split("\n") if l.strip()]  # fmt: skip
        out += [t for k, t in sorted(L, key=lambda x: -x[0])[:2] if k >= 3]
    return list(dict.fromkeys(out))[:most]


# ---- 改了什麼，對得上哪一條 ----
PROP = {"線型": "線型|虛線|實線|中心線|鏈線", "線寬": "線寬|粗細|[粗細]線|加粗", "顏色": "顏色|色彩", "字高": "字[高體]|字的大小|文字|放大|太小|看不清", "圖層": "圖層", "位置": "移|位置|重疊|壓到|蓋到|遮", "角度": "旋轉|方向|角度", "圖樣": "填充|剖面線|圖例"}  # fmt: skip


def topic(d):
    """這一處改動在講什麼：自己寫的；單獨一個數字的，看它旁邊寫的；線、填充，看它在哪一個小圖裡。"""
    (a, b), (x, y) = d["noun"], d["fig"]
    if (d["was"] or d["now"]) and (a or b):
        return a, b
    return d["near"] if any(d["near"]) else (a | x, b | y)


def fit(d, noun, A):
    """這一處改動跟這段話有多像：一樣的詞，加上換掉、換上的數字。加的字整個都有講到的，多算兩個。"""
    a, b = nouns(d["now"]) if d["how"] == "加" else ((), ())
    whole = bool(a or b) and set(a) <= noun[0] and set(b) <= noun[1]
    return kin(noun, topic(d)) + 2 * whole + 2 * sum(any(equal(a, b) for b in d["gone"] + d["came"]) for a in A)


on_ = lambda d, C: bool({short(n) for n in d["sheets"]} & {short(c) for c in C}) or any(c in d["f"].stem for c in C)


def proof(S, say, sheets=()):
    """動過的東西裡，跟這段話有關的：[動過的]，照像不像排。sheets 有寫的，只算那幾張。"""
    noun, A = nouns(say), amounts(say)
    out = [(k, d) for d in S.moved() or [] if not d["frame"] and (not sheets or on_(d, sheets)) and (k := fit(d, noun, A)) >= 2]  # fmt: skip
    return [d for _, d in sorted(out, key=lambda x: -x[0])]


def asks(L, known=()):
    """每一條意見講的詞和數字，拿來比哪一處改動是為了哪一條：[(第幾條, 詞, 數字, 回覆說改在哪幾張)]。L 是 [(那一條, 怎麼回)]。
    回覆只是說明、或說不改的，圖上的改動不會是為了它。"""
    did_ = lambda a: re.search(DID, a, re.I) or re.search(AGREE, a, re.I) and not re.search(KEEP, a, re.I)
    return [(q["n"], nouns(f"{q['say']} {a}"), amounts(f"{q['say']} {a}"), cites(a, known)[0]) for q, a in L if q["n"] and q.get("hand") != ["無"] and (re.fullmatch(EMPTY, (b := flat(trad(a)).strip()), re.I) or did_(b))]  # fmt: skip


def did(d):
    """一個動過的東西，一句話。"""
    at = "、".join(dict.fromkeys(short(n) for n in d["sheets"][:3])) + (f" {d['at'][0]}" if d["at"] and not (d["was"] or d["now"]) else "")  # fmt: skip
    how = (
        d["how"] if d["how"] != "改" or d["was"] and d["now"] or not d["was"] + d["now"] else "加" if d["now"] else "刪"
    )
    verb = {"加": "新增", "刪": "刪掉"}.get(how, "動過")
    if how == "改" and d["was"] != d["now"]:
        what = "、".join(f"「{a}{b}」→「{a}{c}」" for a, b, c in apart(d["was"], d["now"], 30)[:2])
    elif d["now"] or d["was"]:
        what = f"{verb}「{cut(d['now'] or d['was'], 30)}」"
    else:
        what = f"{verb}{'、'.join(d['who'][:1]) or '線'}" if d["h"] else d["how"]
    name = f"{cut(d['name'], 16)} " if d.get("name") and (d["was"] or d["now"]) else ""
    return f"{d['h']} {name}{what}（{at or d['f'].name}）".strip()


SIGN = r"簽(?:名|章|證|署|字)|補簽|用印|蓋章|技師章|[審校核][核對定]欄"
FRAME = r"圖框|圖簽|標題欄|(?:圖[框簽面說]?|製圖|出圖)的?日期|版次|簽章|技師章"


def rival(S, d, n):
    """這一處改動，別條意見最像的有多像：(多像, [第幾條])。回覆說改在別張圖的不算。"""
    L = [(fit(d, a, b), k) for k, a, b, C in S.asks if k != n and (not C or on_(d, C))]
    best = max(L, default=(0, 0))[0]
    return best, sorted({k for v, k in L if v == best})


def subject(S, d):
    """換掉的那個數字是什麼的：「B2 溝底」「W1 窗台高」。看不出來是空的。"""
    import things

    who, what = [x for x in d["who"][:1] if len(x) < 8], label(d["was"], d["gone"][0], 10)
    if who and not what:
        V = next((q["values"] for q in things.read(S.R(d["f"]))["things"] if q["name"] == who[0]), {})
        what = next((k for k, L in V.items() if any(d["h"].split(".")[0] in v["src"] for v in L)), "")
    if not what:
        return d["name"] if len(d["name"]) < 20 else ""
    return what if not who or clean(who[0]) in what or what in clean(who[0]) else f"{who[0]} {what}"


def draft(S, q):
    """沒有寫回覆的，照改了什麼先寫一句。沒有改到的是空的。"""
    if re.search(FRAME, q["say"]):
        L = [d for d in S.moved() or [] if d["frame"]]
        return ("遵照辦理，圖框已更新。", "、".join(dict.fromkeys(short(n) for d in L for n in d["sheets"][:2]))) if L else ("", "")  # fmt: skip
    n, A = nouns(q["say"]), amounts(q["say"])
    L = proof(S, q["say"], [c for c in q["sheets"] if c in S.known()]) or [d for d in proof(S, q["say"]) if not q["sheets"] or fit(d, n, A) > 3]  # fmt: skip
    L = [d for d in L if (d["was"] or d["now"]) and (kin(n, topic(d)) or not any(topic(d))) and fit(d, n, A) >= rival(S, d, q["n"])[0]]  # fmt: skip
    if L_ := [d for d in L if any(turned(d, b, w) for _, b, w in said_numbers(q["say"]))]:
        L = L_  # 意見要改成多少，有照著改的，就只寫那幾處
    say = []
    for d in L:
        name = "、".join(x for x in d["who"][:1] if x not in d["was"] and len(x) < 8)
        if d["was"] and d["now"]:
            bar = [[w for w in re.findall(r"[A-Za-z]{1,2}\d{1,2}@\d+", x) if w not in y] for x, y in ((d["was"], d["now"]), (d["now"], d["was"]))]  # fmt: skip
            if len(bar[0]) == len(bar[1]) == 1:  # D10@200 → D13@200，整個寫
                say.append(f"{d['was'][: d['was'].index(bar[0][0])].strip()[-12:]} {bar[0][0]} 改為 {bar[1][0]}".strip())  # fmt: skip
                continue
            if len(d["gone"]) == len(d["came"]) == 1 and (what := subject(S, d)):
                a, b = (re.search(rf"[-+−±]?\s*{re.escape(x[0])}", clean(y)) for x, y in ((d["gone"][0], d["was"]), (d["came"][0], d["now"])))  # fmt: skip
                say.append(f"{what} {a[0].strip() if a else d['gone'][0][0]} 改為 {b[0].strip() if b else d['came'][0][0]}")  # fmt: skip
                continue
            say += [f"{name + ' ' if name else ''}{a.strip('… ')} {b} 改為 {c}".strip() if b else f"加註「{c.strip('，、 ')}」" for a, b, c in apart(d["was"], d["now"], 40)[:2]]  # fmt: skip
        else:
            say.append(f"新增「{cut(d['now'], 40)}」" if d["now"] else f"刪除「{cut(d['was'], 30)}」")
    say = [x for x in dict.fromkeys(say) if not any(x != y and x in y for y in say)][:4]
    return (f"遵照辦理，{'；'.join(say)}。", "、".join(list(dict.fromkeys(short(n) for d in L for n in d["sheets"][:2]))[:6])) if say else ("", "")  # fmt: skip


# ---- 回覆說改了，圖真的改了嗎 ----
DID = r"已[^，。；;]{0,20}?(?:修正|修改|補充|補[繪上列註正畫]|標[示註明]|加註|註明|增[列加設繪]|新增|更[正新換]|調整|改[為成用]?|刪|取消|繪[製入上出]?|畫[上出入]|納入|統一|移|加[大寬深高厚長密繪畫入上]|放[大寬緩]|縮[小短]|延長|降低|[提抬墊]高|減[少為緩]|拆|合併|對調|換[成為]|設置|定案)|照改|(?:修正|更正|調整|變更|改)(?:為|成)|\b(?:revised|updated|added|corrected|changed|relocated|removed|deleted|shown)\b"
SOFT = r"(?:業|均|皆)?已(?!有|是|為|無|存在|載明|核[定准]|知悉|悉|符合|達|逾|超過|於前|洽|函|確認|核對|檢核|檢討|查|請|告知|通知|協調|會勘|現勘|說明)"  # 「已分列」「已拉直」：動詞列不完
AGREE = r"遵照|依(?:照)?(?:委員)?(?:之)?(?:審查)?意見|照辦|配合(?:辦理|修正)|照改|agreed|will comply|noted and"
KEEP = r"維持(?:原|既有|不)|不(?:予|宜|需|須|作|做|另)?(?:修正|修改|調整|變更|改)|無(?:需|須|涉)|未(?:予)?(?:修正|採納)|免(?:予)?修正|no change"
LATER = r"將(?:於|再|俟|配合|另)|後續|俟|待.{0,12}後|擬|下(?:次|一)版|will be"
EMPTY = r"[-—/.。\s]*|略|無|[(]?(?:還沒回|未回覆?|待補充?|待回覆|待確認|待填|tbd)[)]?[。.]?"
PEN, INK = r"[加補重]繪|繪[製入上]|畫[上出入]", r"標[示註明出]|註明|加註|敘明"
ASKS = r"標[示註明]|註明|加註|[補加]繪|繪[製出]|圖例"  # 意見要的是圖上看得到的
NOT_ON = set("cns astm aashto iso aci twd dwg dxf pdf cad".split())  # 規範、檔案格式，不會寫在圖上
MORE = r"補|增|加[註列上設繪]|標[示註明]|註明|繪|納入|新增|added|shown"  # 說的是多了什麼，不是改了什麼
UNITS = r"(?:公尺|公分|公釐|毫米|[cm]?m(?![a-z])|%)?"
VAL = rf"(?:[φΦ⌀ψØø]\s*|EL\.?\s*|[Dt]\s*=\s*|#?[A-Za-z]{{1,2}}\d{{1,2}}\s*)?@?\s*[-+−±]?\s*(?:\d+\s*K\s*\+\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:[:/]\s*\d+(?:\.\d+)?|{UNITS}))(?!\d)"
VERB = r"(?:改|修[正改訂]|調整|更[正換改]|變更|統一|補[充列上]?|[加增縮減放抬墊降提拓延拉移換調][大小短長寬深厚密高低緩少加降升疏整]?)"
NEW = re.compile(rf"(?:(?:由|原|自)?\s*「?({VAL})」?\s*)?(?:→|->|{VERB}(?:為|成|至|到|用))\s*約?\s*「?({VAL})」?", re.I)
PAPERS = {
    "預算": r"預算",
    "計算書": r"計算|水理|檢算|分析",
    "報告": r"報告|計[畫劃]書|說明書",
    "附件": r"附[件錄冊]",
    "規範": r"規範",
}


def said_numbers(t):
    """「由 20 改為 10」「請縮小為 0.20 m」：[(舊的或 None, 新的, 新的整個怎麼寫)]。"""
    return [(next(iter(amounts(m[1] or "")), None), b[0], m[2]) for m in NEW.finditer(t) if (b := amounts(m[2]))]


def turned(d, b, w):
    """這一處是不是換成了這個數字。「D10@200」改成「D13@200」，200 沒有變，要整個一起看。"""
    w = clean(w).replace(" ", "")
    return any(equal(b, x) for x in d["came"]) or bool(re.match(r"[a-z]", w)) and w in clean(d["now"]).replace(" ", "") and w not in clean(d["was"]).replace(" ", "")  # fmt: skip


def claim(S, q, reply, sheet=""):
    """一條回覆站不站得住：(結果, [說明], 等別條一起看的改動)。結果：✓ 對得上、✗ 對不上、？ 看不出來、— 不用改圖、空 沒有回。"""
    t = flat(trad(reply)).strip()
    if re.fullmatch(EMPTY, t, re.I):
        return "空", ["沒有回"], []
    known, say, M = S.known(), q.get("say", ""), S.moved()
    title = re.search(FRAME, f"{say} {t}")  # 講的是圖框，圖框換掉的才算；講別的，圖框換了日期不能當成那張圖改過
    if re.search(SIGN, f"{say} {t}"):
        return "？", ["簽名、蓋章程式看不出來，自己看圖"], []
    M = M if M is None else [d for d in M if bool(title) == d["frame"]]
    C, _ = cites(f"{t}　圖 {sheet}" if sheet else t, known)
    said = [c for c in cites(say, known)[0] if c in known]  # 意見講的是哪幾張
    bad, odd, good, ev = [f"這套圖沒有 {c}" for c in C if known and c not in known], [], [], []
    C = [c for c in C if c in known]
    keep_, agree = re.search(KEEP, t, re.I), re.search(AGREE, t, re.I)
    drawn = hand(say, S.R(S.files[0]).D, C or said)[0] == "圖" or bool(C or said) or bool(re.search(ASKS, say))
    done = re.search(DID, t, re.I) or drawn and re.search(SOFT, t)
    if keep_ and (not done or re.search(r"(?:無|毋|不|免)(?:需|須|庸|予|用)?再?(?:行)?(?:修正|修改|調整|變更|補充)", t) and not NEW.search(t)):  # fmt: skip
        return ("✗", bad, []) if bad else ("—", ["說不改"] if len(t) > 12 else ["說不改，沒寫理由"], [])
    if re.search(LATER, t) and not done:
        return ("✗", bad, []) if bad else ("？", ["說以後才做，這一版還沒有"], [])
    D = [d for d in M or [] if not C or on_(d, C)]
    if re.search(PEN, t):  # 說畫了什麼的，只改字的不算；說標了什麼的，沒有字的線不算
        D = [d for d in D if d["how"] != "改" or d["was"] == d["now"]]
    elif re.search(INK, t) or re.search(r"[算量覽寸計備]表|表格", say):
        D = [d for d in D if d["now"] or d["how"] != "加"]
    noun, A, at = nouns(f"{say} {t}"), amounts(f"{say} {t}"), "、".join(C) or "整套圖"
    top = lambda d: rival(S, d, q["n"])[0]
    here = lambda on: not C or bool({short(n) for n in on} & {short(c) for c in C})
    tag = lambda c: tags(c) - {k.lower() for k in known}
    clash = lambda x: bool(tag(noun[0]) and tag(x) and not tag(noun[0]) & tag(x))  # 講 D13 的，跟寫著 D10 的是兩件事

    def mine(d):
        """這一處改動是不是這一條的：換掉或換上的數字有講到；代號一樣，講的也是同一件事；或字很像、而且沒有別條更像。"""
        k, (code, word) = fit(d, noun, A), topic(d)
        if title or d["prop"] and re.search(d["prop"], f"{say} {t}"):  # 說改成虛線，它就是只改了線型
            return True
        if d["how"] == "加" and len(bare(d["now"])) > 1 and bare(d["now"]) in bare(f"{say} {t}"):  # 加的字就是講的那個
            return True
        if k < 2 or clash(code):
            return False
        if any(equal(a, b) for a in A for b in d["gone"] + d["came"]) and (kin(noun, (code, word)) or not code | word):
            return k + 2 >= top(d)
        if noun[0] & code and (noun[1] & word or not word):
            return True
        return len(noun[1] & word) > 1 and k + 1 >= top(d)

    def ours_(L):
        """數字對得上的裡面，真的在講這一條的：代號沒有衝突，也沒有別條明顯更像。"""
        L = [d for d in L if not clash(topic(d)[0]) and (kin(noun, topic(d)) or not any(topic(d)))]
        return [d for d in L if fit(d, noun, A) + 2 >= top(d)]

    docs = doc_claim(S, t, say)
    bad, odd, good = bad + docs[0], odd + docs[1], good + docs[2]
    pairs, want = said_numbers(t), said_numbers(say)
    if not pairs and (done or agree):  # 只說「照改」的，照意見要的數字查
        for a, b, w in want:
            if ours_([d for d in D if turned(d, b, w)]):
                pairs.append((a, b, w))
            elif L := ours_([d for d in D if d["came"] and any(equal(x, y) for x in amounts(say) if not equal(x, b) for y in d["gone"])]):  # fmt: skip
                bad.append(f"意見要的是 {b[0]}，圖上是 {did(max(L, key=lambda d: fit(d, noun, A)))}")
    elif len(pairs) == len(want) == 1 and pairs[0][1][2] == want[0][1][2] and not equal(pairs[0][1], want[0][1]):
        odd.append(f"意見要的是 {want[0][1][0]}，回的是 {pairs[0][1][0]}")
    # 說改成多少：這一版真的有一處換成那個數字，才算
    for a, b, w in pairs:
        hit = [d for d in D if turned(d, b, w)]
        if ok := ours_(hit):
            ev += ok
            good += [did(d) for d in ok[:3]]
            x, y = remain(S, a, ok, noun)
            bad, odd = bad + x, odd + y
        elif docs[2]:
            continue
        elif hit:
            bad.append(f"說改成 {b[0]}，這一版換成這個數字的是 {did(hit[0])}，不像是這一條講的")
        elif not M and M is not None:
            bad.append(f"說改成 {b[0]}，整套圖從收到意見到現在都沒有動過")
        else:
            near = [f"{h}「{cut(x, 24)}」" for f in S.files for h, x, on in S.words(f) if here(on) and any(equal(b, y) for y in amounts(x)) and kin(noun, nouns(x))][:2]  # fmt: skip
            was = a or next(
                (x for x in amounts(say) if x[2] == b[2] and not equal(x, b)), None
            )  # 回覆沒寫從多少改的，看意見寫的
            still = [f"{h}「{cut(x, 24)}」" for f in S.files for h, x, on in S.words(f) if was and here(on) and any(equal(was, y) for y in amounts(x)) and (a or kin(noun, nouns(x)))][:3]  # fmt: skip
            bad.append(f"說改成 {b[0]}，{at} 這一版沒有改成這個數字的" + (f"；{'、'.join(near)} 本來就是這樣寫" if near else "") + (f"；舊的還寫在 {'、'.join(still)}" if still else ""))  # fmt: skip
    # 說刪掉的，還有沒有
    cut_ = re.findall(r"(?:刪除|刪掉|移除|取消|拿掉)[^「」。；]{0,6}「([^」]{1,40})」", t)
    for w in cut_:
        about, L = nouns(say.replace(w, " ")), [(h, x, on) for f in S.files for h, x, on in S.words(f) if bare(w) in bare(x)]  # fmt: skip
        if K := [f"{h}（{'、'.join(short(n) for n in on[:1])}）" for h, x, on in L if any(bare(w) in bare(c) and kin(about, nouns(c)) >= 2 for c in clauses(x))]:  # fmt: skip
            bad.append(f"說刪掉的「{w}」還在 {'、'.join(K[:5])}")
        elif L:
            odd.append(f"「{w}」還在 {'、'.join(h for h, *_ in L[:5])}，是不是也要刪")
        else:
            good.append(f"圖上已經沒有「{w}」")
    # 說標了、寫了多少，那張圖上要有
    if done and not docs[2] and not pairs:
        for x in amounts(re.sub(r"「[^」]*」", " ", t))[:3]:
            all_ = [(h, c, S.about(f).get(h, ""), here(on)) for f in S.files for h, w, on in S.words(f) for c in clauses(w) if any(equal(x, y) for y in amounts(c))]  # fmt: skip
            hit, rel = [(h, c, a) for h, c, a, on in all_ if on], lambda c, a: nouns(f"{c} {a}")
            L = [(h, c) for h, c, a in hit if kin(noun, rel(c, a)) and not clash(rel(c, a)[0]) or not any(rel(c, a))]
            if L := sorted(L, key=lambda v: -kin(noun, nouns(v[1]))):
                fresh = {d["h"]: d for d in D if any(equal(x, y) for y in d["came"])}
                h, c = next((v for v in L if v[0] in fresh), L[0])
                ev += [fresh[h]] if h in fresh else []
                good.append(f"{h} 有「{cut(c, 30)}」" + ("" if h in fresh or M is None else "，收到意見以前就有"))
            elif not hit and not any(kin(noun, rel(c, a)) for _, c, a, _ in all_):
                bad.append(f"{at} 找不到 {x[0]}")
    # 說加了什麼字
    for w in re.findall(r"「([^」]{2,40})」", t):
        if w in cut_ or bare(w) in bare(say) or any(b[0] in clean(w) for _, b, _ in pairs):
            continue
        on = [(h, d) for f in S.files for h, x, d in S.words(f) if bare(w) in bare(x)]
        if not on:
            bad.append(f"圖上找不到「{w}」")
        elif not any(here(d) for _, d in on):
            bad.append(f"「{w}」不在 {at}，在 {'、'.join(dict.fromkeys(short(n) for _, d in on for n in d))}")
        else:
            fresh = [d for d in D if bare(w) in bare(d["now"]) and bare(w) not in bare(d["was"])]
            ev += fresh
            good.append(f"{fresh[0]['h'] if fresh else on[0][0]} 有「{w}」" + ("" if fresh or M is None else "，收到意見以前就有"))  # fmt: skip
    if drawn and (done or agree) and not docs[2]:  # 回覆才出現的代號、材質（PVC、B125），圖上也要有
        new = {w for w in nouns(t)[0] - nouns(say)[0] - {k.lower() for k in known} if w not in NOT_ON}
        odd += [f"回覆寫的 {w.upper()} 圖上沒有" for w in sorted(new) if not any(w in clean(x) for f in S.files for _, x, _ in S.words(f))]  # fmt: skip
    # 只說改了、補了
    if title and M and not pairs and (done or agree):
        good.append(f"圖框換過：{'；'.join(did(d) for d in M[:2])}")
        if L := [short(S.page(f, sh["name"])) for f in S.files for sh in S.R(f).sheets if not re.match(r"第 \d+ 塊", sh["name"]) and not any(d["f"] == f and S.page(f, sh["name"]) in d["sheets"] for d in M)]:  # fmt: skip
            odd.append(f"{'、'.join(L[:6])} 的圖框沒有換")
    elif re.fullmatch(rf"(?:(?:{AGREE})(?:辦理|修正|修改)?|敬悉|感謝指教|[，。\s])+", t, re.I) and drawn and not C and not good:  # fmt: skip
        L = sorted((d for d in D if mine(d)), key=lambda d: -fit(d, noun, A))
        (odd if L else bad).append(f"只寫「{cut(t, 12)}」，沒說改了什麼、在哪張圖" + (f"；可能是 {did(L[0])}" if L else "，圖上也找不到為這一條改的"))  # fmt: skip
    elif not pairs and not good and not bad and not docs[0] and (done or agree):
        L = sorted((d for d in D if mine(d)), key=lambda d: -fit(d, noun, A))
        was, like = already(S, here, say, t, known) if done and drawn and not L else (None, None)
        if M is None:
            odd.append("沒有收到意見時的圖，比不出改了沒有。有舊圖的話加 --base 舊圖")
        elif L:
            ev += L
            good += [did(d) for d in L[:3]]
            x, y = remain(S, None, L, noun)
            bad, odd = bad + x, odd + y
        elif was and re.search(INK, t):
            good.append(f"{was}，收到意見以前就有")
        elif drawn and not M:
            bad.append("說改了，整套圖從收到意見到現在都沒有動過")
        elif drawn and C and not D and not like:
            bad.append(f"說改了，{at} 從收到意見到現在沒有動過")
        elif drawn and (D or like):
            free = [d for d in D if top(d) < 2 and not (re.search(MORE, t) and d["how"] == "刪")]  # 看不出是為了哪一條改的  # fmt: skip
            if free:
                return ("✗", bad, []) if bad else ("？", [*odd, f"{at} 有 {len(free)} 處改動，看不出是為了哪一條"], free)  # fmt: skip
            if like and re.search(INK, t):
                odd.append(f"這一版沒有為它改的；本來就有 {like}，是不是就是它")
            else:
                other = sorted({k for d in D for k in rival(S, d, q["n"])[1]})
                bad.append(f"說改了，{at} 動過的 {len(D)} 處是" + (f"{nth(other[:4])}的" if other else "刪掉的東西") + "，沒有一處跟這一條有關")  # fmt: skip
        elif done and not C and not docs[1]:
            odd.append("說改了，沒寫在哪一張圖，圖上也找不到相關的改動")
        elif drawn and not odd:
            odd.append("說照辦，沒說改了什麼，圖上也找不到")
    if ev and M and not docs[2] and not title:
        # 意見點名好幾張圖的，每一張都要有交代。「兩張不一致」的改一張就對
        if len(said) > 1 and not re.search(r"不[一相][致符同]|不符|不同|矛盾|對不起來|有出入", flat(say)):
            if L := [c for c in said if c not in C and not any(on_(d, [c]) and fit(d, noun, A) >= 2 for d in M)]:
                odd.append(f"意見也講到 {'、'.join(L)}，那{'張' if len(L) == 1 else '幾張'}沒有相關的改動，回覆也沒有提")  # fmt: skip
        if L := [c for c in C if len(C) > 1 and not any(on_(d, [c]) and (d in ev or mine(d)) for d in M) and not shows(S, c, ev)]:  # fmt: skip
            odd.append(f"{'、'.join(L)} 上找不到跟這一條有關的改動")
        if not C and not bad and (w := sorted({short(n) for d in ev for n in d["sheets"][:2]})):
            good.append(f"沒寫圖號，改在 {'、'.join(w[:3])}，建議補上")
    bad, odd, good = (list(dict.fromkeys(x)) for x in (bad, odd, good))
    if ev and not bad and not odd:
        good += also(S, ev, " ".join(good))
    return (
        ("✗", bad + odd, []) if bad else ("？", odd + good, []) if odd else ("✓", good, []) if good else ("—", [], [])
    )


def shows(S, c, ev):
    """這張圖上看得到那幾處改動換上的數字、加的字嗎（改在 D-02，D-03 本來就這樣寫）。"""
    num, word = [x for d in ev for x in d["came"]], [bare(d["now"]) for d in ev if d["how"] == "加" and d["now"]]
    return any(any(w in bare(x) for w in word) or any(equal(n, y) for n in num for y in amounts(x)) for f in S.files for _, x, on in S.words(f) if short(c) in map(short, on))  # fmt: skip


def already(S, here, say, t, known):
    """這一版沒有為它改的，是不是本來就在圖上：(回覆講的東西都寫在同一句裡的, 跟意見講的有關的)。"""
    a, b = nouns(t)
    own, all_, like = (a - {k.lower() for k in known}) | b, nouns(say), None
    for f in S.files:
        for h, x, on in S.words(f):
            if not here(on) or (f, h) in S.frame:
                continue
            for c in clauses(x):
                n = nouns(c)
                if len(own) > 1 and len(own & (n[0] | n[1])) >= 0.7 * len(own):
                    return f"{h} 有「{cut(c, 30)}」", None
                if not like and kin((all_[0] - {k.lower() for k in known}, all_[1]), n) >= 2:
                    like = f"{h}「{cut(c, 30)}」"
    return None, like


def heading(S, f):
    """寫在一段說明正上方的小標題：{編號: 標題}。「伸縮縫」底下寫「每 20 m 設一道」，講的就是伸縮縫。"""
    R = S.R(f)
    if not hasattr(R, "_head"):
        T = R.rows("text is not null and vis = 1 and ref is null and kind in ('TEXT', 'MTEXT')")
        P = [(n, x, y, R.tag(r), " ".join(r["text"].split())) for r in T for n, x, y, *_ in R.printed(r)[:1]]
        top = [v for v in P if 2 <= len(v[4]) <= 10 and not re.search(r"\d", v[4]) and not re.search(r"[，。；]", v[4])]
        R._head = {}
        for n, x, y, h, t in P:
            if len(t) > 8 and (L := [(b - y, w) for m, a, b, k, w in top if m == n and k != h and 0 < b - y < 12]):
                R._head[h] = min(L)[1]
    return R._head


def kind(x):
    """「底標高」「溝底高程」拿掉後面的標高、高程，剩下講的是哪裡。"""
    return re.sub(
        r"(?:標高|高程|高度|寬度|深度|長度|直徑|間距|厚度|尺寸|淨寬|淨高|[測量設計實數內插改原約]*[值插]|[測丈]量|[為約共各每])+$",
        "",
        x,
    )


def remain(S, old, hit, noun):
    """改了一處，同一個東西的舊數字還寫在別的地方：(一定是的, 可能是的)。"""
    import things

    out, odd, mine = [], [], {d["h"].lstrip("#").split(".")[0] for d in S.moved() or []}
    say = lambda h, c, on, t: f"{h}「{cut(c, 30)}」{t}（{'、'.join(short(n) for n in on[:2])}）"
    for d in hit:
        gone = [old] if old else d["gone"]
        if not gone or not d["came"] and d["how"] == "改":
            continue
        sign = re.search(rf"[-+−±]\s*(?={re.escape(gone[0][0])}(?!\d))", d["was"])  # +1.70、-0.45：有正負號的是高程
        name = label(d["was"], gone[0]) or d["name"]  # 改的是「溝底」，別人的「孔頂」剛好一樣高的不算
        for f in S.files:  # 有名字的東西：B2 的溝底，兩種數字
            for q in things.read(S.R(f))["things"]:
                if q["name"] not in d["who"]:
                    continue
                for k, V in q["values"].items():
                    name = name or (k if any(d["h"].split(".")[0] in v["src"] for v in V) else "")
                    src = [h for v in V if v["v"] is not None and any(equal((v["raw"], v["v"], v["unit"]), g) for g in gone) for h in v["src"]]  # fmt: skip
                    if src:
                        out.append(f"{q['name']} {k} 舊的 {gone[0][0]} 還寫在 {'、'.join(src[:4])}")
        me = nouns(f"{d['was']} {d['now']} {d['name']} {' '.join(d['who'])}")
        for f in S.files:  # 沒有名字的：一樣的數字，前面是一樣的詞，或在同一個標題底下
            for h, x, on in S.words(f):
                if (f, h) in S.frame or any(h in o for o in out + odd):
                    continue
                for c in clauses(x):
                    A = [(y, g) for g in gone for y in amounts(c) if equal(g, y)]
                    c_ = f"{c} {S.about(f).get(h, '')}"  # 單獨一個數字的，加上它旁邊寫的
                    who, its = tags(nouns(c_)[0]), label(c, A[0][0]) if A else ""
                    if not A or tags(me[0]) and who and not who & tags(me[0]):  # 講的是別的代號
                        continue
                    if kin(me, nouns(heading(S, f).get(h, ""))) >= 2:
                        out.append(say(h, c, on, "還是舊的"))
                        break
                    a, b = kind(name), kind(its)
                    if name and its and a[-2:] != b[-2:] and a not in b and b not in a:
                        continue
                    lone = (
                        c_ != f"{c} " and sum(k.isdigit() for k in A[0][1][0]) > 2
                    )  # 客廳 23.27：有兩個字的名字、數字又夠長就算
                    if kin(me, nouns(c_)) >= (1 if lone else 2) or lone and kin(noun, nouns(c_)) >= 2:
                        out.append(say(h, c, on, "還是舊的"))
                    elif sign and re.search(rf"[-+−±]\s*{re.escape(A[0][0][0])}(?!\d)", c) and set(on) & set(d["sheets"]):  # fmt: skip
                        odd.append(say(h, c, on, f"也是舊的 {sign[0].strip()}{gone[0][0]}，是不是同一個要看一下"))
                    elif its and name and sum(c.isdigit() for c in A[0][1][0]) > 3:
                        odd.append(say(h, c, on, f"也寫著舊的 {gone[0][0]}，是不是同一個要看一下"))
                    else:
                        continue
                    break
            R = S.R(f)
            for h, x, on in S.words(f) if tags(noun[0]) else ():
                if d["f"] != f or S.about(f).get(h) or not set(on) & set(d["sheets"]) or any(h in o for o in out + odd) or not re.fullmatch(r"[-+−±\d.\s]+", x) or not any(equal(g, y) and len(g[0]) > 3 for g in gone for y in amounts(x)):  # fmt: skip
                    continue
                r = R.tagged(h.lstrip("#"))[0]
                for n, X, Y, *_ in R.printed(r) or [("Model", r["x"], r["y"])]:
                    near, wide = beside(S, f, n, X, Y)
                    w = next((t.strip() for k, t, _ in near if k < wide and re.fullmatch(TAG, t)), "")
                    if w and w.lower() in tags(noun[0]):
                        odd.append(f"{h}「{x}」就在 {w} 旁邊（{short(S.page(f, n))}），還是舊的")
        odd += sizes(S, d, gone, me, mine, noun)
        for paper, at, x in S.papers():
            for l in x.split("\n"):
                if any(equal(g, y) and len(g[0]) > 1 for g in gone for y in amounts(l)) and kin(me, nouns(l)) >= 1 and kin(noun, nouns(l)):  # fmt: skip
                    out.append(f"{paper} {at}還寫著「{cut(l, 40)}」")
    return list(dict.fromkeys(out))[:4], list(dict.fromkeys(odd))[:3]


TAG = r"\s*[A-Za-z]{1,3}-?\d{1,3}[A-Za-z]?\s*"  # 平面上標的代號：B2、W7、MH-1


def beside(S, f, n, x, y):
    """圖上這個位置旁邊寫了什麼：([(多遠, 字, 詞)]，近的在前, 多遠以內算旁邊)。尺寸和圖框不算。"""
    import math

    R = S.R(f)
    if not hasattr(R, "_near"):
        S.words(f)  # 哪些是圖簽上的字
        T = R.rows("text is not null and vis = 1 and ref is null and kind not like '%DIMENSION' and kind <> 'ATTRIB'")
        R._near = [(n, x, y, r["text"], nouns(r["text"])) for r in T if (f, R.tag(r)) not in S.frame for n, x, y, *_ in R.printed(r) or [("Model", r["x"], r["y"])]]  # fmt: skip
        R._tall = float(np.median([r["h"] for r in T if r["h"]] or [2.5]))
    L = sorted(((math.dist((x, y), (a, b)), t, w) for m, a, b, t, w in R._near if m == n), key=lambda v: v[0])
    return L, 25 if n != "Model" else 8 * R._tall  # 圖紙上 25 mm；直接畫在模型空間的，八個字高


def also(S, ev, said):
    """對得上的那幾處，舊的寫法別處還有沒有：[說明]。不一定是同一個，只是列出來給人看一眼。數字要寫得一樣才算，不換算。"""
    out = []
    for d in ev:
        if d["how"] != "改" or not d["was"] or not d["now"]:
            continue
        bar = [w for w in re.findall(r"[a-z]{1,2}\d{1,2}@\d+", clean(d["was"])) if w not in clean(d["now"])]  # D10@200
        num = [] if bar else [g for g in d["gone"] if len(g[0]) > 1]
        same = lambda c: any(w in clean(c) for w in bar) or any(g[1] == y[1] and (g[2] == y[2] or not (g[2] and y[2]) and not {g[2], y[2]} & {"樁", "比", "%"}) for g in num for y in amounts(c))  # fmt: skip
        L = list(dict.fromkeys(f"{h}「{cut(c, 22)}」" for f in S.files for h, x, _ in S.words(f) if (f, h) not in S.frame and h not in said for c in clauses(x) if same(c)))  # fmt: skip
        if L:
            name = "、".join([w.upper() for w in bar] or [g[0] for g in num])
            out.append(f"舊的 {name} 別處還有 {len(L)} 處：{'、'.join(L[:6])}{'…' if len(L) > 6 else ''}")
    return list(dict.fromkeys(out))[:3]


def sizes(S, d, gone, me, mine, noun):
    """字改了，量出來的尺寸還是舊的：[說明]。旁邊寫的是同一個東西、離它最近的代號就是它，
    或同一張圖上量那個方向（寬看橫的、高看直的）的就只有它，而且沒有一個量出來是新的。"""
    out = []
    say = " ".join(me[1]) if re.search("[寬長高深厚]", " ".join(me[1])) else " ".join(noun[1])
    way = {k for w, K in (("[寬長]", "橫"), ("[高深]", "直"), ("厚", "橫直")) if re.search(w, say) for k in K}
    for f in S.files:
        R = S.R(f)
        dims = lambda V: [r for g in V if g[2] not in ("比", "%", "樁") for r in R.equal(g[1], g[2]) if "DIMENSION" in r["kind"]]  # fmt: skip
        L = {r["sub"]: r for r in dims(gone) if R.tag(r).lstrip("#").split(".")[0] not in mine}.values()
        if not L:
            continue
        on = lambda r: {S.page(f, n) for n, *_ in R.printed(r)} & set(d["sheets"])
        new = {n for r in dims(d["came"]) for n in on(r)}

        def runs(r):
            (a, b), (c, e) = json.loads(r["extra"] or "{}").get("量的兩點") or ((0, 0), (0, 0))
            return "橫" if abs(c - a) > 5 * abs(e - b) else "直" if abs(e - b) > 5 * abs(c - a) else ""

        same = [r for r in L if on(r) and runs(r) in way] if way else []
        only = same if d["f"] == f and len(same) < 3 and not new else []
        for r in L:
            for n, x, y, *_ in R.printed(r)[:2]:
                near, wide = beside(S, f, n, x, y)
                tag = next((t for _, t, w in near if re.fullmatch(TAG, t)), "").strip()
                if r in only or tag and tag in d["who"] or any(k < wide and kin(me, w) >= 2 for k, _, w in near[:6]):
                    out.append(f"{R.tag(r)} 量出來還是 {r['text'] or r['val']}（{short(S.page(f, n))}），字改了、圖沒跟著改？")  # fmt: skip
                    break
    return out


def doc_claim(S, t, say):
    """說的是文件：預算改了、詳計算書。(對不上, 看不出來, 對得上)"""
    bad, odd, good = [], [], []
    want = {k: p for k, p in PAPERS.items() if re.search(rf"(?:詳|見|檢附|補附|附上|納入|列入|於|已[^，。]{{0,8}})[^，。；]{{0,12}}(?:{p})|(?:{p})[^，。；]{{0,14}}(?:已|修正|調整|補充|更正|更新)", t)}  # fmt: skip
    if not want:
        return bad, odd, good
    S.papers()
    for k, p in want.items():
        F = [f for f in S.docs if re.search(p, f.stem)]
        if not F:
            odd.append(
                f"說{k}有改或有附，案子的資料夾裡沒有找到（有的是：{'、'.join(f.name for f in S.docs[:4]) or '一份文件都沒有'}）"
            )
            continue
        was = getattr(S, "was_docs", {})
        same = [f for f in F if was.get(rel(f, S.dir)) == hashlib.sha256(f.read_bytes()).hexdigest()]
        if was and len(same) == len(F) and re.search(DID, t, re.I):
            bad.append(f"說{k}改了，{'、'.join(f.name for f in F[:3])} 從收到意見到現在沒有動過")
        elif was:
            new = [f for f in F if f not in same]
            vals = [b for m in NEW.finditer(t) if (b := amounts(m[2]))]
            miss = [b[0][0] for b in vals if not any(equal(b[0], y) for n, _, x in S.papers() if n in {rel(f, S.dir) for f in new} for y in amounts(x))]  # fmt: skip
            bad += [f"說改成 {v}，{'、'.join(f.name for f in new[:2])} 裡找不到" for v in miss]
            good += [] if miss else [f"{f.name} 這一版改過" for f in new[:2]]
    return bad, odd, good


def match(I, rows):
    """回覆表的每一列是哪一條：[(那一條或 None, 那一列)]。"""
    out, left = [], list(I)
    for b in rows:
        q = next((q for q in left if bare(q["say"]) == bare(b["say"])), None) or max(
            (q for q in left if alike(q["say"], b["say"]) > 0.55), key=lambda q: alike(q["say"], b["say"]), default=None
        )
        if q:
            left = [x for x in left if x is not q]
        out.append((q, b))
    return out


def verify(S, W, rows=None):
    """整份回覆表核對一次。rows 沒給就看自己記的回覆。回傳 [{"n", "q", "reply", "sheet", "ok", "why"}] 和漏掉的。"""
    r = W.now
    S.was_docs = r["docs"] if r else {}
    I = r["items"] if r else []
    if rows is None:
        out = [(q, q.get("reply", ""), "") for q in I if q["hand"] != ["無"] or q.get("reply")]
        lost = []
    else:
        L = match(I, rows)
        out = [(q or {**b, "n": -i, "sheets": [], "new": bool(I)}, b.get("reply", ""), b.get("sheet", "")) for i, (q, b) in enumerate(L, 1)]  # fmt: skip
        lost = [q for q in I if q["hand"] != ["無"] and not any(q is x for x, _ in L)]
    done, S.asks = [], asks([(q, f"{a}　圖 {sh}" if sh and a else a) for q, a, sh in out], S.known())
    for q, a, sh in out:
        ok, why, free = ("—", [], []) if q.get("hand") == ["無"] or NIL.match(tidy(flat(q["say"]))) else claim(S, q, a, sh)  # fmt: skip
        done.append({"n": q["n"], "q": q, "reply": a, "sheet": sh, "ok": ok, "why": why, "free": free})
    # 一張圖上有幾處看不出是為了哪一條的：只有一條說改在那裡，就算它的；好幾條都說，看那一處比較像誰，一樣像就證明不了
    key, near = lambda x: (x["h"], x["now"], str(x["f"])), {n: (a, b) for n, a, b, _ in S.asks}
    for d in [d for d in done if d["free"]]:
        mine, L = [], set()
        for x in d["free"]:
            K = {e["n"]: fit(x, *near[e["n"]]) for e in done if any(key(x) == key(y) for y in e["free"])}
            if all(k == d["n"] or v < K[d["n"]] for k, v in K.items()):
                mine.append(x)
            L |= K.keys() - {d["n"]}
        if mine:  # 前面還有別的疑問的，照樣要看
            *d["why"], _ = d["why"]
            d["ok"] = "？" if d["why"] else "✓"
            d["why"].append("看起來是" + "；".join(did(x) for x in mine[:3]))
        else:
            d["why"].append(f"{nth(L)}也說改在那裡")
    return done, lost


# ---- 說出來 ----
by_ = lambda q: " ".join(
    x for x in (q.get("who", ""), f"（{q['part']}）" if q.get("part") else "", q.get("no", "")) if x
)


def nth(L):
    """第幾條。表上有、收到的意見裡沒有的，說是表上第幾列（n 是負的）。"""
    a, b = [str(n) for n in sorted(L) if n > 0], [str(-n) for n in sorted(L, reverse=True) if n < 0]
    return "和".join(([f"第 {'、'.join(a)} 條"] if a else []) + ([f"表上第 {'、'.join(b)} 列"] if b else []))


def head(q):
    return nth([q["n"]]) + (f"（{x}）" if (x := by_(q)) else "")


def theirs(q):
    """拖圖進來的人對著回覆表看，表上是照人編號的：「李委員第 1 條」，不要再多一套從頭排的號碼。"""
    who = q.get("who", "") + (f"（{q['part']}）" if q.get("part") else "")
    return f"{who}第 {q['no']} 條" if who and str(q.get("no", "")).isdigit() else head(q)


def same_topic(I):
    """好幾個人都在講的東西：[(什麼, [第幾條])]。回覆要一致，不要各說各話。"""
    T = {}
    for q in I:
        t = re.sub(PLAIN, " ", re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", " ", trad(flat(q["say"]))))
        for r in {r[a : a + n] for r in re.findall(r"[\u4e00-\u9fff]{3,}|[A-Z]{3,}", t) for n in range(3, 7) for a in range(len(r) - n + 1)}:  # fmt: skip
            T.setdefault(r, []).append(q)
    L = [(w, Q) for w, Q in T.items() if len({q.get("who") for q in Q}) > 1]
    L.sort(key=lambda x: (-len({q.get("who") for q in x[1]}), -len(x[1]), -len(x[0])))
    out = []
    for w, Q in L:
        N = [q["n"] for q in Q]
        if not any(w in v or v in w or set(N) == set(M) for v, M in out):
            out.append((w, N))
    return out[:6]


def some(L, most=6):
    """列太長的只寫前幾個。"""
    return "、".join(L[:most]) + (f"…共 {len(L)} 個" if len(L) > most else "")


def tell(S, W, note=(), full=False, first=False):
    """first：剛收下的，多說誰講了幾條，讓人拿紀錄對一次。"""
    r = W.now
    I = r["items"]
    by = {k: [q for q in I if q["hand"][0] == k] for k in HANDS}
    out = [f"{r['file']}：{len(I)} 條意見" + (f"｜{cut(r['job'], 50)}" if r["job"] else "")]
    out += [f"  期限：{cut(d, 90)}" for d in r["due"]]
    if first:  # 沒看過的版面，第一次大約一半會讀歪一部分；條數和名字一對就知道
        who = Counter(q["who"] or "（沒寫誰）" for q in I)
        out.append("  誰講幾條：" + "、".join(f"{cut(w, 20)} {n}" for w, n in who.items()) + "。**跟紀錄對一下**，人或條數不對，就照原文自己列一份，用 --list 收")  # fmt: skip
    out += [f"  {n}" for n in (*note, *(getattr(S, "bad", []) if first else ()))]
    out.append("  " + "，".join(f"{HANDS[k].split('（')[0]} {len(L)} 條" for k, L in by.items() if L))
    if L := [q for q in I if q.get("again")]:
        out.append(
            f"  **{len(L)} 條上一輪就提過**：第 {'、'.join(str(q['n']) for q in L)} 條，上次怎麼回的附在下面，這次先看"
        )
    if T := same_topic([q for q in I if q["hand"] != ["無"]]):
        out.append(
            "  不只一個人講的（回覆要一致）：" + "；".join(f"{w}（第 {'、'.join(map(str, N[:8]))} 條）" for w, N in T)
        )
    if L := sorted({c for q in I for c in q.get("lost", [])}):
        said = {c for q in I for c in q["sheets"]} | set(L)
        wrong = len(L) > 3 and len(L) > 0.7 * len(said)
        out.append(f"  **紀錄講到 {len(said)} 張圖，這套圖裡 {len(L)} 張都沒有，是不是給錯圖？** 像 {some(L, 5)}" if wrong else f"  **這套圖沒有的圖號**：{some(L, 12)}。可能是圖號改過，或在別的檔")  # fmt: skip
    M = S.moved()
    for k, L in by.items():
        if not L or k == "無":
            continue
        out.append(f"\n{HANDS[k]} {len(L)} 條")
        for q in L[: None if full else 40]:
            out.append(f"{q['n']}. {by_(q)}｜{cut(q['say'], 400 if full else 100)}")
            if q.get("again"):
                out.append(f"   上次也提過，回的是「{cut(q['again']['reply'], 60) or '（空白）'}」")
            if q.get("val"):
                out.append("   數字：" + "；".join(q["val"]))
            if q.get("at") and k in "圖定":
                out.append("   圖上：" + "；".join(f"{h}「{t}」（{sh}）" for _, sh, h, t in q["at"][:3]))
            if q.get("lost"):
                out.append(f"   {some(q['lost'])} 這套圖裡沒有")
            if len(q["hand"]) > 1:
                out.append(f"   也牽涉到：{'、'.join(HANDS[h].split('（')[0] for h in q['hand'][1:])}")
            if q.get("reply"):
                out.append(f"   回覆：{cut(q['reply'], 100)}")
            elif M and (L_ := proof(S, q["say"], [c for c in q["sheets"] if c in S.known()])):
                out.append("   圖上改過、可能是這一條的：" + "；".join(did(d) for d in L_[:3]))
        if len(L) > 40 and not full:
            out.append(f"   …還有 {len(L) - 40} 條，加 --all 看全部")
    q, left = typable(S.asked), [x for x in I if not x.get("reply") and x["hand"] != ["無"]]
    out.append(
        f'\n還沒回 {len(left)} 條。圖上要動手的照平常改（edit）；每一條回了什麼用 comments {q} --say 3 "…" 記下來，'
        f"再 comments {q} --out 回覆表.docx。分給誰、在圖上哪裡是程式猜的，不對用 --hand 3 定"
        if left
        else f"\n都回了。送出去之前跑 comments {q} --check，再 --out 回覆表.docx"
    )
    return "\n".join(out)


def tell_check(done, lost, S, W, full=False, head=head):
    n = {k: [d for d in done if d["ok"] == k] for k in ("✗", "空", "？", "✓", "—")}
    out = [
        f"回覆 {len(done)} 條：對得上 {len(n['✓'])}"
        + (f"，**對不上 {len(n['✗'])}**" if n["✗"] else "")
        + (f"，**沒有回 {len(n['空'])}**" if n["空"] else "")
        + (f"，看不出來 {len(n['？'])}" if n["？"] else "")
        + (f"，不用改圖 {len(n['—'])}" if n["—"] else "")
    ]
    if not S.base:
        out.append(
            "  沒有收到意見時的圖，只查得到圖號、字和數字在不在，**比不出改了沒有**。有舊圖加 --base 舊圖（或 --base v3）"
        )
    if lost:
        out.append(
            f"  **漏了 {len(lost)} 條沒有在表裡**：" + "；".join(f"{head(q)}「{cut(q['say'], 30)}」" for q in lost[:8])
        )
    old = [d for d in n["✓"] if any(w.startswith("舊的") for w in d["why"])]
    n["✓"], n["舊"] = [d for d in n["✓"] if full or d not in old], [] if full else old
    for k, t in (("✗", "對不上，先改好再送"), ("空", "沒有回"), ("？", "看不出來，自己看一下"), ("舊", "對得上，但舊的數字別處還有，不一定是同一個，看一眼"), ("✓", "對得上")):  # fmt: skip
        if not n[k] or k == "✓" and not full:
            continue
        out.append(f"\n{t}")
        for d in n[k]:
            q = d["q"]
            out.append(f"{ {'空': '□', '舊': '✓'}.get(k, k)} {head(q)}｜{cut(q['say'], 60)}" + ("（表上多的，不在這一輪的意見裡）" if q.get("new") else ""))  # fmt: skip
            if d["reply"] and k != "空":
                out.append(f"   回「{cut(d['reply'], 80)}」" + (f"　圖號欄：{d['sheet']}" if d["sheet"] else ""))
            out += [f"   {w}" for w in d["why"] if k != "空"]
    out += [f"  {b}" for b in getattr(S, "bad", [])]
    out.append("\n「對得上」只代表圖上真的改了、數字和字對得到，**改得對不對還是要人看**。")
    return "\n".join(out)


# ---- 寫成回覆表 ----
def sheet_rows(S, W):
    """回覆表的每一列：[(誰, 第幾條, 意見, 回覆, 圖號, 是不是草稿)]。"""
    out, N = [], {}
    for q in W.now["items"]:
        a, sh, guess, who = q.get("reply", ""), "", False, by_({**q, "no": ""})
        N[who] = N.get(who, 0) + 1
        if a:
            sh = "、".join(cites(a, S.known())[0])
        elif q["hand"] == ["無"]:
            a = "敬悉。"
        else:
            a, sh = draft(S, q)
            guess = bool(a)
        out.append((who, q.get("no") or str(N[who]), q["say"], a, sh, guess))
    return out


def spare(out, ours_):
    """人改過的回覆表、別人給的空白表都不要蓋掉，換一個名字。ours_ 是我們自己寫過的指紋。"""
    p, i = out, 1
    while p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() not in ours_:
        i += 1
        p = out.with_name(f"{out.stem}_{i}{out.suffix}")
    return p


def write(S, W, out):
    """寫成 Word 或 CSV。回傳 (檔, 幾條是草稿, 幾條空著)。"""
    import csv, io
    import zipfile
    from html import escape

    out, r, L = Path(out), W.now, sheet_rows(S, W)
    empty = "（還沒回）"
    H = ("項次", "審查意見", "辦理情形", "圖號／頁次")
    if out.suffix.lower() == ".csv":
        b = io.StringIO()
        w = csv.writer(b)
        w.writerow(("審查單位", *H))
        w.writerows((who, no, say, ("【草稿】" if g else "") + a or empty, sh) for who, no, say, a, sh, g in L)
        data = b.getvalue().encode("utf-8-sig")
    elif out.suffix.lower() == ".docx":
        font = '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="標楷體"/>'
        run = lambda t, s="", z=24: "".join(
            f'<w:r><w:rPr>{font}{s}<w:sz w:val="{z}"/></w:rPr>{"<w:br/>" if i else ""}<w:t xml:space="preserve">{escape(x)}</w:t></w:r>'
            for i, x in enumerate(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", t).split("\n"))
        )
        para = lambda x, c="": f"<w:p><w:pPr>{c}</w:pPr>{x}</w:p>"
        size = (900, 3900, 3700, 1400)
        cell = lambda x, w, more="": f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{more}</w:tcPr>{x}</w:tc>'
        mid, grey, red = '<w:jc w:val="center"/>', '<w:shd w:val="clear" w:color="auto" w:fill="E7E6E6"/>', '<w:color w:val="C00000"/>'  # fmt: skip
        T = ["<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>" + "".join(cell(para(run(h, "<w:b/>"), mid), w, grey) for h, w in zip(H, size)) + "</w:tr>"]  # fmt: skip
        who = None
        for by, no, say, a, sh, g in L:
            if by != who:
                who = by
                if by:
                    T.append(f'<w:tr><w:trPr><w:cantSplit/></w:trPr>{cell(para(run(by, "<w:b/>")), sum(size), f"""<w:gridSpan w:val="4"/>{grey}""")}</w:tr>')  # fmt: skip
            body = run(a, red if g else "") if a else run(empty, red)
            T.append("<w:tr>" + cell(para(run(no.strip("()")), mid), size[0]) + cell(para(run(say)), size[1]) + cell(para(body), size[2]) + cell(para(run(sh or "", red if g else "")), size[3]) + "</w:tr>")  # fmt: skip
        line = "".join(f'<w:{k} w:val="single" w:sz="4" w:space="0" w:color="auto"/>' for k in ("top", "left", "bottom", "right", "insideH", "insideV"))  # fmt: skip
        job = re.sub(r"[「」]", "", r["job"])
        doc = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            + (para(run(job, "<w:b/>", 32), mid) if job else "")
            + para(run("審查意見回覆對照表", "<w:b/>", 32), mid)
            + para(run(f"依據：{r['file']}", z=22))
            + (
                para(run("紅色的是程式照圖上改了什麼先寫的草稿，或還沒回的，送出去之前要有人看過、改成黑色。", red, 22))
                if any(g or not a for *_, a, _, g in L)
                else ""
            )  # fmt: skip
            + f'<w:tbl><w:tblPr><w:tblW w:w="{sum(size)}" w:type="dxa"/><w:tblBorders>{line}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>{"".join(f"""<w:gridCol w:w="{w}"/>""" for w in size)}</w:tblGrid>{"".join(T)}</w:tbl>'
            + para("")
            + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000" w:header="500" w:footer="500" w:gutter="0"/></w:sectPr></w:body></w:document>'
        )
        rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
        kinds = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
            for n, x in (("[Content_Types].xml", kinds), ("_rels/.rels", rels), ("word/document.xml", doc)):
                z.writestr(n, x)
        data = b.getvalue()
    else:
        raise Bad(f"{out.name}：只會寫 .docx 和 .csv")
    out = spare(out, r.get("wrote", []))
    t = out.with_name(out.name + ".new")
    t.write_bytes(data)
    swap_in(t, out)
    r["wrote"] = [*r.get("wrote", []), hashlib.sha256(data).hexdigest()][-20:]
    r["out"] = {"file": out.name, "time": time.strftime("%Y-%m-%d %H:%M")}
    r["drafts"] = {str(q["n"]): a for q, (*_, a, _, _) in zip(r["items"], L)}
    W.save()
    return out, sum(g for *_, g in L), sum(not a for *_, a, _, _ in L)


def never(W):
    """這張圖還沒收過意見時說的話。"""
    had = sorted({n for r in W.all for n in r["base"]})
    return "這張圖還沒有收過審查意見。給它一份：comments 圖 審查會議紀錄.pdf" + (
        f"。這個資料夾收過的是 {some(had, 3)} 的；同一張圖改了檔名，就再收一次，加 --base 舊的檔名" if had else ""
    )


def places(S, f, q, more=""):
    """這一條在這個檔的哪裡，給 AutoCAD 跳：先看寫著那個數字的地方，再看講的東西在哪，都沒有就看整張圖。"""
    import acad

    R = S.R(f)
    val = [v for v in q.get("val", []) if len(S.files) == 1 or v.endswith(f"（{f.name}）")]
    for t in (more, " ".join(val), " ".join(h for g, _, h, _ in q.get("at", []) if g in ("", S.name(f)))):
        if P := acad.spots(R, acad.aimed(R, t)):
            return P[: acad.MOST]
    on = {n for c in q.get("sheets", []) if c in S.known() for g, n in [S.known()[c]] if g == f}
    return acad.whole(R, on)


def to_cad(S, L, title):
    """寫成 AutoCAD 裡一條一條跳的清單（AIN）。L 是 [(第幾條, 說明, 那一條, 理由裡的編號)]。回傳跳得過去的有幾條；他還有沒套用的改動就不寫。"""
    import acad

    n = 0
    for f in S.files:
        if acad.waiting(f):
            return None
        items = [(k, t, places(S, f, q, why), ()) for k, t, q, why in L]
        items = [x for x in items if x[2]] + [x for x in items if not x[2]] * (len(S.files) == 1)
        acad.write(f, "CHECK", title, items)
        n += sum(bool(x[2]) for x in items)
    return n


def gather(W, rows):
    """人在回覆表裡寫好的收回來，下一份才不會不見。草稿沒有動過的不算。回傳幾條。"""
    n = 0
    for q, b in match(W.now["items"], rows):
        a = tidy(b.get("reply", ""))
        if q and a and not re.fullmatch(EMPTY, a) and bare(a) not in (bare(q.get("reply", "")), bare(W.now.get("drafts", {}).get(str(q["n"]), ""))):  # fmt: skip
            q["reply"], n = a, n + 1
    return n


filled = lambda M: bool(
    M["replies"] and not M["items"] and not any(q.get("agree") for q in M["replies"])
)  # 寫好的回覆表


def dropped(figs, docs):
    """跟圖一起拖到 審圖.cmd 上的會議紀錄、回覆表。給不打指令的人：收下、寫好草稿，或核對。不用 AI，也不會傳出去。"""
    import ledger, outfit

    if len(docs) > 1 or len(figs) != 1:
        key = "Command" if sys.platform == "darwin" else "Ctrl"
        pdf = all(Path(d).suffix.lower() == ".pdf" for d in docs)
        how = (
            "一次一張圖、一份紀錄"
            if figs
            else "PDF 看不了，圖要 DXF 或 DWG。這份要是會議紀錄，就跟圖一起拖"
            if pdf
            else "審查意見要跟圖一起拖"
        )
        print(f"{how}：按住 {key} 點兩個檔，一起拖過來。圖分成好幾個檔的，放進同一個資料夾，拖那個資料夾和紀錄", file=sys.stderr)  # fmt: skip
        return 2
    fig, f = Path(figs[0]), Path(docs[0])
    try:
        W, S = Round(fig), Set(fig)
        S.asked, S.base = fig, W.now["base"] if W.now else {}
        S.papers((f.name, *(r["file"] for r in W.all)))
        M = minutes.read(f)
        if filled(M):
            if W.now and gather(W, M["replies"]):
                W.save()
            done, lost = verify(S, W, M["replies"])
            bad = [d for d in done if d["ok"] in "✗？空"]
            say = {"✗": "說改了，對不上", "？": "看不出來，自己看一下", "空": "沒有回"}
            told = lambda d: "" if d["ok"] == "空" else f"　回「{d['reply']}」　{'；'.join(d['why'])}"
            L = [(abs(d["n"]), f"{say[d['ok']]}　{theirs(d['q'])}：{d['q']['say']}{told(d)}", d["q"], " ".join(d["why"])) for d in bad]  # fmt: skip
            n = to_cad(S, L, f"{f.name} 還要看的") if bad else 0
            print(tell_check(done, lost, S, W, head=theirs).replace("**", ""))
            print("\n".join([*in_cad(n, S), "  改好圖存檔，或改好回覆表，兩個檔再一起拖一次。"] if bad or lost else ["  每一條都對過了。"]))  # fmt: skip
            return int(bool(bad or lost))
        try:
            r, note = start(S, W, f)
        except Which:
            print("這份紀錄有好幾個工程，哪一個是這張圖的？")
            [print(f"  {i}　{j}") for i, j in enumerate(M["jobs"], 1)]
            r, note = start(S, W, f, input("輸入號碼，再按 Enter：").strip() or "0")
        out = (fig if fig.is_dir() else fig.parent) / (("" if fig.is_dir() else f"{fig.stem}_") + "回覆表.docx")
        kept, last = 0, out.with_name((r.get("out") or {}).get("file") or out.name)
        if last.is_file() and hashlib.sha256(last.read_bytes()).hexdigest() not in r.get("wrote", []):
            with contextlib.suppress(Bad):
                kept = gather(W, minutes.read(last)["replies"])
        new, g, e = write(S, W, out)
        L = [q for q in r["items"] if q["hand"][0] != "無"]
        n = to_cad(S, [(q["n"], f"{theirs(q)}：{q['say']}", q, "") for q in L if q["hand"][0] != "文" or q.get("at") or q.get("val")], f"{f.name} 的意見")  # fmt: skip
        print(plainly(S, W, [*note, *S.bad], new, g, e, n, kept, new.name != out.name).replace("**", ""))
        outfit.open_it(new)
        return 0
    except EOFError:
        print("沒有選工程，先停在這裡。", file=sys.stderr)
        return 1
    except (Lost, Bad, ledger.Wrong, ValueError, OSError) as e:
        print(e, file=sys.stderr)
        return 2


def in_cad(n, S):
    """他在自己的 AutoCAD 裡怎麼一條一條看。"""
    import acad

    if not n:
        return ["  AutoCAD 裡還有沒套用的改動，這份清單先沒有寫進去。"] if n is None else []
    how = "" if acad.ready() else f"把 {acad.LSP} 拖進圖面，"
    which = "這張圖" if len(S.files) == 1 else f"資料夾裡的圖（{some([f.stem for f in S.files], 4)}）"
    return [f"  在 AutoCAD 打開{which}，{how}打 AIN，按 Enter 就一條一條跳到圖上（{n} 條指得到地方，是程式猜的）。"]


def plainly(S, W, note, out, g, e, n, kept, moved):
    """拖圖進來的人看的：收了幾條、誰講幾條、回覆表在哪、接下來做什麼。不講編號和指令。"""
    r = W.now
    I, by = r["items"], Counter(q["hand"][0] for q in r["items"])
    who = Counter(q["who"] or "（沒寫誰）" for q in I)
    return "\n".join(
        [
            f"收好了：{len(I)} 條意見",
            *(f"  期限：{cut(d, 90)}" for d in r["due"]),
            "  誰講幾條：" + "、".join(f"{cut(w, 20)} {k}" for w, k in who.items()),
            "  **先拿紀錄對一下**：人或條數不對，就是這份的寫法它沒讀懂，先不要用，告訴幫你的人。",
            *(f"  要注意：{x}" for x in note if "--" not in x),
            "  " + "，".join(f"{HANDS[k].split('（')[0]} {by[k]} 條" for k in HANDS if by[k]) + "（程式分的，看過再用）",
            "",
            "回覆表寫好了，會自己打開。沒有打開的話，雙擊這個檔：",
            f"  {out}",
            *(["  原來那一份有人改過，沒有蓋掉，這是新的一份。" + (f"你寫好的 {kept} 條也帶過來了。" if kept else "")] if moved else []),
            "  " + (f"{g} 條照圖上改過的先寫了草稿（紅字），看過再送；" if g else "") + f"{e} 條還沒回。",
            "",
            "接下來",
            *in_cad(n, S),
            "  照意見改好圖、存檔，把圖和**會議紀錄**再一起拖一次：改了什麼，會自己填進回覆表。",
            "  回覆表寫完要送了，把圖和**回覆表**一起拖過來：說「已修正」的，它會對圖上有沒有真的改。",
            "  你的圖沒有動。旁邊多了回覆表、審查意見.json、.審圖 資料夾和 AutoCAD 讀的 .agent 清單，都在你的電腦裡。",
        ]
    )  # fmt: skip


def numbers(t, W):
    """「3」「3-5」「3,7」→ [那幾條]。"""
    N = []
    for x in re.split(r"[,、，\s]+", t.strip()):
        m = re.fullmatch(r"(\d+)(?:[-~～](\d+))?", x)
        if not m:
            raise Lost(f"「{x}」不是第幾條。寫 3、3-5 或 3,7")
        N += range(int(m[1]), int(m[2] or m[1]) + 1)
    I = {q["n"]: q for q in W.now["items"]}
    if miss := [n for n in N if n not in I]:
        raise Lost(f"沒有第 {'、'.join(map(str, miss))} 條，只有 1～{len(I)}")
    return [I[n] for n in N]


def main(argv=None):
    a = argparse.ArgumentParser(prog="cad.py comments", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    a.add_argument("where", metavar="案子或圖", help="案子的資料夾，或一張圖")
    a.add_argument("file", nargs="?", metavar="紀錄或回覆表", help="會議紀錄、審查意見，或寫好的回覆表")
    a.add_argument("--say", nargs="+", metavar=("第幾條", "回覆"), help='記下怎麼回：--say 3 "照改，詳圖 D-02"。好幾條一樣的 --say 3,7 "…"；一個 txt 檔一次給，一行一條「3：…」')  # fmt: skip
    a.add_argument("--hand", nargs=2, metavar=("第幾條", "歸誰"), help="改分給誰：圖、定、算、文、無")
    a.add_argument("--check", action="store_true", help="核對記下來的回覆：說改了的，圖真的改了嗎")
    a.add_argument("--out", metavar="回覆表.docx", help="寫成回覆對照表，.docx 或 .csv")
    a.add_argument("--list", default="", metavar="清單.txt", help="程式讀不好的，你自己看著原文列成清單；會拿原文對有沒有漏、有沒有改字")  # fmt: skip
    a.add_argument("--job", default="", metavar="2", help="一份紀錄有好幾個工程的，收哪一個")
    a.add_argument("--base", default="", metavar="v3 或舊圖", help="收到意見時的圖是哪一版。不寫就把現在的圖留底")
    a.add_argument("--all", action="store_true", help="全部列出來，字不要省略")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a = a.parse_args(argv)
    show = lambda d, t: print(json.dumps(d, ensure_ascii=False, default=str) if a.json else t)
    try:
        W, S = Round(a.where), Set(a.where)
        S.asked = a.where
        S.base = W.now["base"] if W.now else {}
        if a.file:
            if not Path(a.file).is_file():
                raise Lost(f"找不到 {a.file}")
            S.papers((Path(a.file).name, *(r["file"] for r in W.all)))
            M = {"replies": [], "items": []} if a.list else minutes.read(a.file)
            if filled(M):
                if a.base:
                    S.base = keep(S, a.base)
                    if W.now:
                        W.now["base"] = S.base
                        W.save()
                if a.out or a.say or a.hand:
                    print("給的是寫好的回覆表，只有核對；--out、--say、--hand 沒有做", file=sys.stderr)
                done, lost = verify(S, W, M["replies"])
                show({"items": [{k: d[k] for k in ("n", "ok", "why", "reply", "sheet")} | {"say": d["q"]["say"]} for d in done], "lost": lost}, tell_check(done, lost, S, W, a.all))  # fmt: skip
                return int(bool(lost) or any(d["ok"] in "✗空" for d in done))
            r, note = start(S, W, a.file, a.job, a.base, a.list)
            if not (a.out or a.check or a.say or a.hand):
                show({**r, "note": note}, tell(S, W, note, a.all, True))
                return 0
            print(tell(S, W, note, a.all, True), file=sys.stderr if a.json else sys.stdout)  # 收好了，後面交代的接著做
            a.base = ""
        if not W.now:
            raise Lost(never(W))
        S.papers(tuple(r["file"] for r in W.all))
        if a.base:
            S.base = W.now["base"] = keep(S, a.base)
            W.save()
        if a.hand:
            if a.hand[1] not in HANDS:
                raise Lost(f"沒有「{a.hand[1]}」，可以寫 {'、'.join(HANDS)}")
            for q in numbers(a.hand[0], W):
                q["hand"], q["by_hand"] = [a.hand[1]], True
            W.save()
        if a.say:
            if len(a.say) == 1:
                f = Path(a.say[0])
                if not f.is_file():
                    raise Lost('--say 要寫第幾條和回覆：--say 3 "照改，詳圖 D-02"，或給一個 txt 檔，一行一條「3：…」')
                P = [m.groups() for l in wording(f).splitlines() if (m := re.match(r"\s*(\d+(?:[-,、~]\d+)*)\s*[:：.、]\s*(.+)", l))]  # fmt: skip
                if not P:
                    raise Lost(f"{f.name} 裡沒有「3：…」這樣的行")
            else:
                P = [(a.say[0], " ".join(a.say[1:]))]
            for n, t in P:
                for q in numbers(n, W):
                    q["reply"] = t.strip()
            W.save()
            print(f"記下 {len(P)} 條的回覆", file=sys.stderr)
        if a.check:
            done, lost = verify(S, W)
            show({"items": [{k: d[k] for k in ("n", "ok", "why", "reply")} for d in done]}, tell_check(done, lost, S, W, a.all))  # fmt: skip
            return int(any(d["ok"] in "✗空" for d in done))
        if a.out:
            f, g, e = write(S, W, a.out)
            n = len(W.now["items"])
            show({"file": str(f), "items": n, "draft": g, "empty": e}, (f"{Path(a.out).name} 有人改過，沒有蓋掉。" if f.name != Path(a.out).name else "") + f"寫好 {f}：{n} 條" + (f"，{g} 條是照圖上改了什麼先寫的草稿（紅字），看過再送" if g else "") + (f"，**{e} 條還沒回**" if e else "") + f"。改好的表可以再核對一次：comments {typable(a.where)} {typable(f)}")  # fmt: skip
            return 0
        if not a.say and not a.hand or a.json:
            for q in W.now["items"]:  # 圖改過了，寫在哪、寫多少要重新看
                if q["hand"] != ["無"]:
                    q["at"], q["val"] = spots(S, q), seats(S, q)
            S.asks = asks([(q, q.get("reply", "")) for q in W.now["items"]], S.known())
            show(W.now, tell(S, W, (), a.all))
        return 0
    except (Lost, Bad, ValueError, OSError) as e:
        print(e, file=sys.stderr)
        return 2 if isinstance(e, (Bad, OSError)) else 1


if __name__ == "__main__":
    sys.exit(main())
