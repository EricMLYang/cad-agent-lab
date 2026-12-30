"""讀審查紀錄：機關寄來的會議紀錄、審查意見表、寫好的回覆表，變成一條一條的意見。只看字，不看圖。

read(檔) 回傳
    {"jobs": [工程名稱], "due": [寫了期限的那幾句], "end": [結論], "note": [要講的],
     "items": [{"job": 第幾個工程, "who": 誰提的, "no": 第幾條, "say": 原文, "page": 第幾頁}],
     "replies": [{…同上, "reply": 怎麼回的, "sheet": 圖號那一欄, "agree": 機關核對的那一欄}]}

吃 PDF、Word（docx、odt）、Excel、CSV、文字檔。版面照機關的習慣認：
    大標「六、審查意見：」　工程「➢ 『某某工程』」　誰「(一) 某委員：」　一條「1. …」　裡面的「(1)」跟著那一條
掃描的 PDF 沒有字，會說清楚；看圖唸出來存成 .txt，一條一行「某委員：」「1. …」就讀得到。"""

import re, unicodedata, zipfile
from collections import Counter
from pathlib import Path

from han import trad
from records import Bad, wording

CN = "一二三四五六七八九十"
BIG = "壹貳參肆伍陸柒捌玖拾"
SEC = re.compile(rf"^([{CN}]{{1,3}}|[{BIG}]{{1,3}})\s*[、.,，．:：]\s*(.*)$")
PAR = re.compile(rf"^\(\s*([{CN}]{{1,3}})\s*\)\s*[、.,，:：]?\s*(.*)$")
NUM = re.compile(r"^(\d{1,3})\s*(?:[.、)]|\.\s*、)\s*(?!\d+(?:[.%]|\s*[cmk]?m\b|\s*公))(.*)$")
SUB = re.compile(r"^(?:\(\s*(\d{1,2}|[a-z])\s*\)|[a-z]\s*[.)])\s*(.*)$")
DOT = re.compile(r"^([➢●◎■□※◆▶►•⚫❖✓▪*\uf020-\uf0ff])\s*(.*)$")  # \uf0d8 這種是 Word 符號字型的箭頭
CASE = re.compile(
    rf"^(?:案由|議題|提案|討論案|審查案|案件|議案|案號|第(?=\s*[{CN}\d]+\s*案))\s*([{CN}\d]+)\s*案?\s*[、:：.]\s*(.*)$"
)
FOOT = re.compile(r"^(?:第?\s*\d{1,3}\s*(?:頁)?\s*(?:/|，|,|之|共)\s*(?:共|第)?\s*\d{1,3}\s*(?:頁)?|第\s*\d{1,3}\s*頁|-+\s*\d{1,3}\s*-+|\d{1,3}|page\s*\d+.*|[照圖相]片\s*(?:描述|說明)\s*[:：].*)$", re.I)  # fmt: skip
OPEN = re.compile(r"意見|討論|建議事項|建議$|審查(?:結果|內容|情形)|會議[紀記]錄$|發言|[紀記]要$|決議|comments?$", re.I)
END = re.compile(r"結論|決議|裁示|散會")
SKIP = re.compile(r"案由|工程名稱|時間|日期|地點|主持|主席|[出列]\s*\)?\s*席|[紀記]錄(?:人|:|$)|致詞|簡報|散會|臨時動議|附件|簽到|依據|標的|會議人員|參加(?:單位|人員|者)|與會(?:單位|人員|者)|報告事項|(?:單位|機關|公司|業務|工作|承辦人?|[科課處局])\s*報告$|說明$|辦理情形|事由|受文者|發文|正本|副本")  # fmt: skip
WHO = r"委員|專家|學者|老師|建築師|理事長|組長|主席|主持人|技師|技正|技士|技術士|技佐|承辦|[科股課組處局所署隊里鄉鎮市區廠站場院校園館村鄰會社]長|秘書|[理監董]事|幹事|執行長|經理|總監|研究員|助理|[科課組隊]員|辦事員|主任|專員|工程[司員師]|教授|博士|先生|女士|小姐|議員|代表|召集人|顧問|公司|事務所|分[署局]|公所|[市縣]政府|辦公處|(?:工務|管理|養護)[段所站]|單位|[協學公工商農漁]會|[進會究]會$|(?:促進|協進|自救|研究|管理|管)(?:委員)?會|基金會|聯盟|[社財]團法人|[總分]會$|大學|中心|機關|工作隊|團體$|民眾$|[市村里鄉縣鎮住居]民|地主|立委|[科課處局署室隊組]$|[科課處局署室隊組所]\s*[(\u4e00-\u9fff]{0,12}$"  # fmt: skip
TITLE = r"(?:委員|教授|博士|老師|技師|建築師|助理|研究員|經理|秘書|理事|主任|代表|專員|[科課組隊局處所院校場村里鄰區鄉鎮]長)$"
JOB = r"工程|計畫|計劃|案"
NIL = re.compile(r"^[^，。;；?請]{0,12}?(?:無|沒有|已無|尚無|並無)(?:其他|其它|新增|補充|修正|任何|特別|進一步)*(?:的|之)?(?:審查|修正|補充|書面)?(?:意見|建議)(?:提供)?[。.]?$|^無(?:參與|參加|人?發言|人(?:員)?(?:出席|參[加與]))?[。.]?$|^(?:原則)?(?:同意|認可|尊重|洽悉|敬悉)[^，。;；]{0,14}[。.]?$|^[(]?略[)]?[。.]?$|^no (?:further )?comments?\.?$", re.I)  # fmt: skip
ANSWER = re.compile(r"^(?:[\w&.\- ]{0,24}\b)?(?:response|reply|answer|回覆|答覆|回應|辦理情形|修正情形|處理情形)(?:說明)?\s*[:：]\s*(.*)$", re.I)  # fmt: skip
TABLE = re.compile(r"(?:意見|審查).{0,14}(?:對照表|回覆表|回應表|答覆表|情形表|一覽表)$")
COL = {  # 欄名：哪一欄是什麼。前面的先認
    "agree": r"^(?!原).{0,4}(?:主辦|機關|業務單位|承辦|審查單位).{0,4}(?:核對|複核|確認|意見)|^(?:再審|複審|複核|複查|核對).{0,4}(?:意見|結果|情形)$",
    "reply": r"回\s*[覆復應]|答\s*[覆復]|情\s*形$|辦\s*理|處\s*理|修\s*正(?:說明|內容)|response|reply|action",
    "sheet": r"圖\s*號|頁\s*[次碼數]|圖\s*[/／、及]\s*頁|對應.{0,4}[圖頁]|位\s*置|出\s*處|sheet|drawing|location",
    "who": r"委\s*員$|審\s*查\s*(?:人|委員|單位)|提\s*[出案]|單\s*位$|發\s*言|reviewer|^by$|author",
    "no": r"項\s*[次目]|編\s*號|序\s*號|^no\.?$|^#$|^item$",
    "say": r"意\s*見|建\s*議|內\s*容|事\s*項|說\s*明|comments?|remark|description|issue",
}


def flat(s):
    """全形的數字、括號、標點變半形，方便認編號。中文的「，。」留著。"""
    s = re.sub(r"[①-⑳]", lambda m: f"({ord(m[0]) - ord('①') + 1})", s)  # 不先換掉，「①請補充」會變成「1請補充」
    s = unicodedata.normalize("NFKC", s.replace("，", "\ue000").replace("；", "\ue001").replace("：", ":"))
    return s.replace("\ue000", "，").replace("\ue001", "；").replace("\u00a0", " ")


HAN = r"[\u2e80-\u9fff\uff00-\uffef。，、；：「」（）]"
glue = lambda a, b: a + ("" if not a or not b or re.search(HAN + "$", a) or re.match(HAN, b) else " ") + b
tidy = lambda s: re.sub(rf"(?<={HAN})[ \t]+(?={HAN})", "", re.sub(r"[ \t\u3000]+", " ", s)).strip()
bare = lambda s: re.sub(
    r"[\s，。、；：:;,.「」『』（）()\[\]\-~～]+", "", trad(unicodedata.normalize("NFKC", s))
).casefold()


# ---- 檔案變成一行一行，表格另外 ----
def number(n, fmt):
    """Word 自動編號的樣子：第 n 個，照格式寫成 1、一、壹、a。"""
    f = fmt.lower()
    if "legal" in f or fmt.startswith("壹"):
        return BIG[n - 1] if n <= 10 else BIG[9] + BIG[n - 11] if n < 20 else str(n)
    if any(x in f for x in ("counting", "ideograph", "chinese", "taiwanese", "japanese")) or fmt.startswith("一"):
        a, b = divmod(n, 10)
        return ("" if a < 2 else CN[a - 1]) + ("十" if a else "") + (CN[b - 1] if b else "") if n < 100 else str(n)
    if f in ("lowerletter", "a"):
        return chr(96 + (n - 1) % 26 + 1)
    if f in ("upperletter",):
        return chr(64 + (n - 1) % 26 + 1)
    return "" if f in ("bullet", "none", "") else str(n)


def tree(b):
    """XML，命名空間拿掉。"""
    import xml.etree.ElementTree as ET

    top = ET.fromstring(b)
    for e in top.iter():
        e.tag = e.tag.rpartition("}")[2]
        for k in [k for k in e.attrib if "}" in k]:
            e.attrib[k.rpartition("}")[2]] = e.attrib.pop(k)
    return top


def word(f):
    """docx：(一行一行, 表格)。自動編號的字不在檔案的文字裡，照編號的設定補上去，不然「(一)」「1.」全都看不到。"""
    z = zipfile.ZipFile(f)
    names = z.namelist()
    get = lambda n: tree(z.read(n)) if n in names else None
    lv, of, style = {}, {}, {}
    if (N := get("word/numbering.xml")) is not None:
        for a in N.iter("abstractNum"):
            for l in a.iter("lvl"):
                g = lambda t, d="": l.find(t).get("val", d) if l.find(t) is not None else d  # noqa: B023
                lv[a.get("abstractNumId"), int(l.get("ilvl", 0))] = g("numFmt", "decimal"), g("lvlText", "%1."), int(g("start", "1") or 1)  # fmt: skip
        for n in N.iter("num"):
            if (a := n.find("abstractNumId")) is not None:
                of[n.get("numId")] = a.get("val")
    if (S := get("word/styles.xml")) is not None:
        for s in S.iter("style"):
            if (p := s.find("pPr/numPr")) is not None:
                style[s.get("styleId")] = p
    now = {}

    def mark(p):
        q = p.find("pPr/numPr")
        if q is None and (s := p.find("pPr/pStyle")) is not None:
            q = style.get(s.get("val"))
        if q is None or q.find("numId") is None:
            return ""
        a, i = (
            of.get(q.find("numId").get("val")),
            int(q.find("ilvl").get("val", 0) if q.find("ilvl") is not None else 0),
        )
        if (a, i) not in lv:
            return ""
        now[a, i] = now.get((a, i), lv[a, i][2] - 1) + 1
        [now.pop(k) for k in [k for k in now if k[0] == a and k[1] > i]]
        fmt, text, _ = lv[a, i]
        if fmt == "bullet":
            return "• "
        t = re.sub(r"%(\d)", lambda m: number(now.get((a, int(m[1]) - 1), 1), lv.get((a, int(m[1]) - 1), lv[a, i])[0]), text)  # fmt: skip
        return t + " "

    def say(p):
        t = "".join("\n" if e.tag in ("br", "cr") else "\t" if e.tag == "tab" else e.text or "" for e in p.iter() if e.tag in ("t", "br", "cr", "tab") and not (e.tag == "tab" and e.get("val")))  # fmt: skip
        return mark(p) + t

    L, T = [], []

    def walk(e):
        for c in e:
            if c.tag == "p":
                L.extend((0, x) for x in say(c).split("\n"))
            elif c.tag == "tbl":
                T.append((f"第 {len(T) + 1} 個表", [["\n".join(say(p) for p in d.iter("p")) for d in r.findall("tc")] for r in c.iter("tr")]))  # fmt: skip
                L.append((0, "\x00表"))
            elif c.tag in ("sdt", "sdtContent", "ins", "customXml", "smartTag"):
                walk(c)

    walk(get("word/document.xml").find("body"))
    return L, T


def open_text(f):
    """odt：同樣補上自動編號。"""
    z = zipfile.ZipFile(f)
    top, more = tree(z.read("content.xml")), tree(z.read("styles.xml")) if "styles.xml" in z.namelist() else None
    fmt = {}
    for t in (more, top):
        for s in t.iter("list-style") if t is not None else ():
            for l in s:
                if l.tag == "list-level-style-number":
                    fmt[s.get("name"), int(l.get("level", 1))] = l.get("num-format", "1"), l.get("num-prefix", ""), l.get("num-suffix", "."), int(l.get("start-value", 1) or 1)  # fmt: skip
    L, T, now = [], [], {}

    def say(p):
        out = p.text or ""
        for c in p:
            if c.tag == "s":
                out += " " * int(c.get("c", 1))
            elif c.tag == "tab":
                out += "\t"
            elif c.tag == "line-break":
                out += "\n"
            elif c.tag not in ("note", "annotation", "tracked-changes"):
                out += say(c)
            out += c.tail or ""
        return out

    def walk(e, out, style="", level=0):
        for c in e:
            if c.tag in ("p", "h"):
                out.extend(say(c).split("\n"))
            elif c.tag == "list":
                name = c.get("style-name") or style
                if c.get("continue-numbering") != "true" and not c.get("continue-list"):
                    now.pop((name, level + 1), None)
                for it in c:
                    if it.tag not in ("list-item", "list-header"):
                        continue
                    sub = []
                    f_, a, b, s = fmt.get((name, level + 1), ("", "", "", 1))
                    k = now[name, level + 1] = int(it.get("start-value", now.get((name, level + 1), s - 1) + 1))
                    walk(it, sub, name, level + 1)
                    if sub and it.tag == "list-item" and f_ and not (it[0].tag == "list" if len(it) else True):
                        sub[0] = f"{a}{number(k, f_)}{b} {sub[0]}"
                    out.extend(sub)
            elif c.tag == "table":
                rows = []
                for r in c.iter("table-row"):
                    row = []
                    for d in r:
                        if d.tag in ("table-cell", "covered-table-cell"):
                            cell = []
                            walk(d, cell)
                            row += ["\n".join(cell)] * min(int(d.get("number-columns-repeated", 1)), 12)
                    rows.append(row)
                T.append((f"第 {len(T) + 1} 個表", rows))
                out.append("\x00表")
            elif c.tag not in ("tracked-changes", "forms", "sequence-decls"):
                walk(c, out, style, level)

    walk(top.find("body"), L)
    return [(0, x) for x in L], T


def inside(y, pool, most=7):
    """這一行的字是不是都在 pool 裡。左右幾欄會抽成同一行，所以可以拆成幾段，每一段都要在。
    拆得太碎的不算：什麼句子拆成兩個字兩個字，都找得到。項次的號碼不算一段。"""
    n, k = len(y), 0
    while y and k < most:
        a, b = 0, len(y)
        while a < b:  # 從頭開始，最長有多少字在裡面
            m = (a + b + 1) // 2
            a, b = (m, b) if y[:m] in pool else (a, m - 1)
        if d := re.match(r"\d{1,3}(?=\D)", y) if a <= 3 else None:
            a, n = d.end(), n - d.end()
        elif a < 2:
            return False
        else:
            k += 1
        y = y[a:]
    return not y and n >= 4 * max(k - 1, 0)


def lines(f):
    """(一行一行 [(第幾頁, 字)], 表格 [(在哪, [[格子]])], 要講的)"""
    import ledger

    f, x = Path(f), Path(f).suffix.lower()
    try:
        if x == ".docx":
            return (*word(f), [])
        if x == ".odt":
            return (*open_text(f), [])
    except (KeyError, zipfile.BadZipFile, SyntaxError, AttributeError):
        raise Bad(f"{f.name} 打不開，可能壞了或不是真的 {x[1:]}。用 Word 另存一次，或存成 PDF 再給") from None
    if x in (".doc", ".xls"):
        raise Bad(f"{f.name} 是舊的格式，用 Office 另存成 {x}x 再給")
    if x in (".xlsx", ".csv", ".tsv", ".md"):
        from marks import tables

        T = tables(f)
        return ([(0, l) for l in wording(f).splitlines()] if x == ".md" and not T else []), T, []
    if x == ".pdf":
        import pypdf

        import pdftable

        pages = ledger.pages(f)  # 沒有字的（掃描的）在這裡就會說
        try:
            pdf = pypdf.PdfReader(str(f))
            T = pdftable.tables(pdf, f)
        except Exception:  # 讀不出表格就只看字
            pdf, T = None, []
        blank = [i for i, (_, p) in enumerate(pages, 1) if not p.strip() and pdf and i <= len(pdf.pages)]
        note = [f"第 {'、'.join(map(str, blank[:12]))} 頁沒有字，多半是掃描的（常常是簽到單），沒有讀。有意見在上面的話，看圖唸出來存成 .txt 再給"] if blank else []  # fmt: skip
        cells = {}  # 哪一頁的表格裡有哪些字
        for at, rows in T:
            n = int(m[0]) if (m := re.search(r"\d+", at)) else 1
            cells[n] = cells.get(n, "") + "\n".join(core(plain(c.replace("\n", ""))) for r in rows for c in r) + "\n"
        L = []
        for i, (_, p) in enumerate(pages, 1):
            begun = False
            for l in p.split("\n"):  # 表格裡的字另外讀；不在格子裡的一律留著，不要跟著表格不見
                if i in cells and (y := core(plain(l))) and inside(y, cells[i]):
                    L += [] if begun else [(i, "\x00表")]
                    begun = True
                else:
                    L.append((i, l))
        return L, T, note
    if x in (".txt", ""):
        return [(0, l) for l in wording(f).splitlines()], [], []
    raise Bad(f"{f.name} 這種檔讀不了。給 PDF、Word、Excel 或文字檔")


# ---- 一行一行 → 一條一條 ----
GROUP = r"^(?:與會|出席|列席|各|及|與|和|、|委員|審查|單位|人員|機關|專家|學者|代表|外聘|內聘|書面|相關|會議|人|個案|綜合|本次|如下)*$"


def person(t):
    """這是在講「誰」嗎：「周委員克天」「本局水利工程科」「曾文政(承辦人)」。回傳 (誰, 冒號後面的字) 或 None。"""
    a, colon, b = t.partition(":")
    a, core = tidy(a), re.sub(r"[(].*?[)]", "", tidy(a)).strip()
    if not 1 < len(core) <= 34 or END.search(core) or re.search(r"[，。；;?？]|請|建議|應|是否|不|有誤|圖[號說面]|[紀記][錄要]$|審查會$|報告$|名[冊單]$|簽到|^(?:另|依|有關|關於|針對|經(?!濟|建|發|理)|[前上歷原][次回]?(?=審查|委員|會議|意見))|為$|所[提列述附]|如[下后]", core):  # fmt: skip
        return None
    if re.search(r"(?:意見|發言)$", core) and re.match(GROUP, re.sub(r"(?:意見|發言)$", "", core)):
        return None  # 「與會單位意見」「委員及各單位意見」是大標，不是誰
    if not (re.search(WHO, core) or re.search(r"[(][^()]*(?:承辦|委員|技師|科|課|局)[^()]*[)]$", a)) or not colon and len(a) > (34 if re.search(TITLE, core) else 22):  # fmt: skip
        return None
    return re.sub(r"\s*(?:書面)?(?:審查)?(?:意見|發言)$", "", a), tidy(b)


def project(t):
    """這是一個工程的名字嗎。"""
    t = tidy(t).rstrip(":")
    q = re.search(rf"「([^」]*(?:{JOB})[^」]*)」", t)
    out = re.sub(r"「[^」]*」|申請", "", t)
    if re.search(r"[。；;?？]|請|建議", out) or "，" in out and len(out) > 24:
        return ""
    return t if q or re.search(rf"(?:{JOB})(?:\s*[(].*[)])?$", t) and len(t) > 7 else ""


def heading(t):
    """「圖說部分：」「細部設計報告書」：只是小標，沒有在講事情。回傳小標的字。"""
    a = re.sub(r"[(].*?[)]", "", tidy(t)).strip()
    b = a.rstrip(":").strip()
    if not 1 < len(b) <= 20 or re.search(r"[，。；;?？:]", b) or NIL.match(b):
        return ""
    return (
        "" if re.search(r"請|應|是否|宜|不|未|有誤|補充|修正|更正|建議(?!事項|$)", b) else tidy(t).rstrip(":").strip()
    )


def running(L):
    """每頁最上面、最下面重複的那幾行：頁首和頁尾。同一句話出現在內文裡的不算。"""
    page, edge = {}, {}
    for p, l in L:
        if s := tidy(flat(l)):
            page.setdefault(p, []).append(s)
    for p, S in page.items():
        for s in {*S[:2], *S[-2:]}:
            edge.setdefault(s, set()).add(p)
    tops = [S[0] for S in page.values()]
    always = {
        s for s in tops if len(tops) > 2 and tops.count(s) >= len(tops) * 0.9
    }  # 換人才會換的，不會每頁第一行都一樣
    return {
        s
        for s, P in edge.items()
        if len(page) > 1 and len(P) >= max(2, len(page) * 0.6) and (not person(s) or s in always)
    }


def value(s):
    """一、十二、壹、3、b 都變成數字。"""
    if s.isdigit():
        return int(s)
    if s.isascii():
        return ord(s) - 96
    a, ten, b = s.translate(str.maketrans(BIG, CN)).partition("十")
    one = lambda x: CN.index(x) + 1 if x and x in CN else 0
    return (one(a) or 1) * 10 + one(b) if ten else one(a[:1])


def mark(s):
    """一行開頭的編號或記號：(種類, 哪一種編號, 第幾, 後面的字)。種類相同、寫法不同的是不同的一層。"""
    if (m := APPEND.match(s)) and role(m[2]) == "開":
        return "大", "壹", value(m[1]) if m[1] else 1, m[2]
    for kind, rx in (("答", ANSWER), ("點", DOT), ("案", CASE), ("大", SEC), ("括", PAR), ("條", NUM), ("小", SUB)):
        if m := rx.match(s):
            if kind == "答":
                return kind, "答", 0, m[1]
            if kind == "點":
                return kind, m[1], 0, m[2]
            n = value(m[1]) if m[1] else ord(s.lstrip("(")[0]) - 96
            if kind == "大":
                return kind, "壹" if m[1][0] in BIG else "一", n, m[2]
            return kind, "a" if kind == "小" and not (m[1] or "a").isdigit() else kind, n, m[2]
    return None


wide_of = lambda s: sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)
plain = lambda raw: re.sub(r"^(?:[.·•]\s+)+|^[裝訂線.]$", "", tidy(flat(raw)))  # 公文左邊那排裝訂線的點


BOXED = re.compile(r"^[【〔\[]\s*([^】〕\]]{2,30}?)\s*[】〕\]]\s*:?$")


def blocks(L, real=False):
    """折行的併回去：[{"kind", "style", "n", "first": 第一行, "rest": 後面的行, "page", "raw"}]。
    有編號、有記號的開新的一段；沒有編號的，要是誰、工程、小標才開，而且前一段要講完了（有句號，或那一行沒寫滿）。
    real：一行就是一段（Word、一行打一句的文字檔），不用併。"""
    twice, edge = set() if real else running(L), {}
    for p, l in L:
        edge.setdefault(p, []).append(wide_of(l.rstrip()))
    edge = {p: sorted(v)[int(len(v) * 0.9)] for p, v in edge.items()}
    R, out, was_short = [], [], True
    for page, raw in L:
        s = "" if raw == "\x00表" else plain(raw)
        if raw == "\x00表" or TABLE.search(s) and len(s) < 40:  # 後面附的是上一輪的對照表，表格另外讀
            R.append((page, None, "", True))
        elif s and not FOOT.match(s) and s not in twice:
            R.append((page, mark(s), s, wide_of(raw.rstrip()) < edge[page] * 0.8))
    for (page, m, s, short), nxt in zip(R, [*R[1:], (0, None, "", True)]):
        if s[-1:] in "；;" and nxt[1] and nxt[1][2] == 1 and s[:-1] and person(s[:-1]):
            s, m = s[:-1] + ":", None  # 「某組長；」下一行就是 1.：冒號打成分號
        was = out[-1] if out else None
        text = (was["rest"] or was["first"]) if was else ""
        if not s:
            out.append({"kind": "表", "style": "表", "n": 0, "first": "", "rest": "", "page": page, "raw": ""})
        elif m and not (m[0] == "條" and m[3][:1].isdigit() and was and not re.search(r"[。；;:)」]$", text or "。")):
            out.append(
                {"kind": m[0], "style": m[1], "n": m[2], "first": tidy(m[3]), "rest": "", "page": page, "raw": s}
            )
        else:  # 折行剛好用「1.5 公尺」開頭的也到這裡來
            alone = was and (
                was["kind"] in "誰工類題" or was["kind"] in "點案大括條" and not was["rest"] and project(was["first"])
            )  # 上一行自己就是一個標題：「二、某某整治工程」
            done, one = not was or alone or was["kind"] == "表" or was_short or bool(re.search(r"[。.):」?!]$", text)), nxt[1] and nxt[1][2] == 1  # fmt: skip
            kind, box = "文" if real or not was or was["kind"] == "表" else "", BOXED.match(s)
            if box:  # 「【范委員嘉程】」自己一行的一定是標題，不管上一段講完了沒
                s = box[1]
                kind = "誰" if person(s) else "類"
            elif person(s) and (done or s.endswith(":")):
                kind = "誰"
            elif done and (len(s) < 24 and role(s) in ("開", "結") or re.match(r"案由\s*:", s)):
                kind = "題"
            elif was and was["kind"] in "點案工" and project(was["first"]) and project(s):
                pass  # 工程名稱折成兩行
            elif was and was["kind"] in "點案" and project(glue(was["first"], was["rest"])) and (was_short or re.search(r"[，。；;]", s)):  # fmt: skip
                kind = "文"  # 名稱後面沒有編號的一段，是意見，不是名稱的下半截
            elif done and project(s) and (one or person(nxt[2])):
                kind = "工"
            elif done and one and heading(s):
                kind = "類"
            if kind:
                out.append({"kind": kind, "style": kind, "n": 0, "first": s, "rest": "", "page": page, "raw": s})
            else:
                was["rest"] = glue(was["rest"], s)
        was_short = short
    return out


def role(t):
    """大標在講什麼：開（下面是意見）、結（結論）、略（時間、地點、出席）、空的是看不出來。"""
    a = tidy(re.sub(r"[(].*?[)]", "", t.partition(":")[0]))
    if not a or len(a) > 26 or re.search(r"[，。；;?？]", a):
        return ""
    if re.search(r"意見|建議事項", a) and OPEN.search(a):
        return "開"
    if re.search("散會", a):
        return "略"
    if END.search(a):
        return "結"
    if SKIP.search(a) and not (OPEN.search(a) and not re.search(r"時間|地點|主持人?$|主席$", a)):
        return "略"
    return "開" if OPEN.search(a) and not re.search(r"[紀記]錄$|[紀記]要$", a) else ""


APPEND = re.compile(rf"^附[錄件]\s*([{CN}\d]+)?\s*[、.:]?\s*(.{{2,24}})$")  # 「附錄一、與會專家委員意見」
RANK = {"壹": 0, "一": 1, "括": 2, "條": 3, "小": 4, "a": 5}  # 公文的次序：壹、一、(一)、1.、(1)、a.


def grow(B, real=False):
    """一段一段照編號接成大綱。同一種編號接著數是同一層，沒出現過的往下一層。"""
    root = {"kind": "根", "style": "", "n": 0, "first": "", "rest": "", "page": 0, "raw": "", "kids": []}
    S, gone, held = [root], {}, []

    def put(b, i):
        for x in S[i:]:
            gone[x["style"]] = x["n"]
        del S[i:]
        S[-1]["kids"].append(b)
        S.append(b)

    for b in B:
        b["kids"], k, n = [], b["style"], b["n"]
        if b["kind"] == "表":
            held = S[:] if not held else held
        elif held and k in RANK:  # 表格後面接著編號的，回到表格前面那一層，不要跟著表格一起略過
            if any(x["style"] == k and x["n"] + 1 == n for x in held):
                S[:], held = held, []
            elif b["kind"] == "大" and role(b["first"]):
                S[:], held = [root], []
        top = S[-1]
        same = [i for i in range(len(S) - 1, 0, -1) if S[i]["style"] == k]
        loose = lambda i: S[i]["kind"] in ("條", "小", "文") or S[i]["kind"] in "括點" and not (person(S[i]["first"]) or heading(S[i]["first"]) or project(glue(S[i]["first"], S[i]["rest"])))  # fmt: skip
        under = lambda v: not v["kids"] and (project(glue(v["first"], v["rest"])) or not v["rest"] and (person(v["first"]) or heading(v["first"]))) and n < 60  # 上面是標題，下面一定是意見  # fmt: skip
        if k in RANK:
            i = next((i for i in same if S[i]["n"] + 1 == n), None)
            i = next((i for i in same if S[i]["n"] < n <= S[i]["n"] + 3), None) if i is None else i  # 中間跳號
            if i is None and same and n == 1:  # 又從 1 開始：上面那個是小標或「如下：」就是它的下一層
                lead = S[same[0]] is top and (heading(top["first"]) or role(top["first"]) or glue(top["first"], top["rest"]).endswith(":"))  # fmt: skip
                i = len(S) if lead else same[0]
            if i is None and (
                same
                and k in "條小a"
                or not same
                and k in "條小a"
                and n > 3
                and gone.get(k, 0) + 1 != n
                and not under(top)
            ):
                top["rest"] = glue(
                    top["rest"] or "", b["raw"] if not b["rest"] else glue(b["raw"], b["rest"])
                )  # 剛好用數字開頭的折行
                continue
            if i is None and same:
                i = same[0]
            if i is None:
                b["on"] = n > 1 and gone.get(k, 0) + 1 == n  # 換了小標，號碼還接著數
                i = len(S)
                while i > 1 and RANK.get(S[i - 1]["style"], -1) > RANK[k] and not (S[i - 1] is top and n == 1 and heading(top["first"])):  # fmt: skip
                    i -= 1
                if k == "壹" or b["kind"] in "大括" and role(b["first"]) and not any(x["style"] in RANK for x in S[:i]):
                    i = 1  # 最上面的機關名稱、文件標題，不是底下這些的上一層
                elif b["kind"] == "大" and n > 2:  # 「伍、審查意見」後面接「六、結論」：編號換了寫法，還是同一層
                    i = next((j for j in range(1, len(S)) if S[j]["kind"] == "大" and S[j]["n"] + 1 == n), i)
        elif b["kind"] == "表":
            i = 1
        elif b["kind"] == "答":
            top["reply"] = glue(b["first"], b["rest"])
            continue
        elif b["kind"] == "文":
            if top["kind"] in ("條", "括", "小", "大", "點") and not (heading(top["first"]) or person(top["first"]) or project(top["first"]) or role(top["first"])):  # fmt: skip
                top["rest"] = (top["rest"] or "") + "\n" + b["first"]
                continue
            i = len(S) - (top["kind"] == "文")
        elif same:
            i = same[0]
        else:
            i = len(S)
            while i > 1 and (loose(i - 1) or b["kind"] in "題" and S[i - 1]["kind"] in ("誰", "類")):
                i -= 1
            if b["kind"] == "點" and not (project(b["first"]) or person(b["first"])):
                i = len(S)
            if b["kind"] == "工" and S[i - 1]["kind"] == "誰" and S[i - 1]["kids"]:
                i -= 1
        put(b, i)
    return root


def pieces(s):
    """一段話裡面自己編了 1. 2. 3.：[("", 前言), ("1", …), ("2", …)]。沒有編、或接不起來的，整段一個。"""
    cut, n = [], 1
    for m in re.finditer(r"(?:^|\n|(?<=[。；;:?!？]))\s*(\d{1,2})\s*[.、)](?!\d)\s*", s):
        if int(m[1]) == n:
            cut.append(m)
            n += 1
    if len(cut) < 2:
        return [("", s)]
    ends, lead = [m.start() for m in cut[1:]] + [len(s)], tidy(s[: cut[0].start()])
    return ([("", lead)] if len(lead) > 8 else []) + [(m[1], s[m.end() : e]) for m, e in zip(cut, ends)]


def several(q):
    """沒有編號的一條，裡面自己編了 1. 2. 3.，拆成好幾條。"""
    P = [] if q["no"] else pieces(q["say"])
    return [{**q, "no": n, "say": tidy(s)} for n, s in P] if len(P) > 1 else [q]


def parse(L, wide=False, real=False):
    """L 是 [(第幾頁, 一行)]。wide：沒有「審查意見」這種大標的，從頭就當意見看。"""
    out, jobs, end, title, case, heads, seg = [], [], [], [], {}, [], 0
    text = lambda v: glue(v["first"], v["rest"])
    numbered = lambda v: v["style"] in RANK

    def under(v):
        """底下的小點，原來的編號留著。"""
        return "".join("\n" + glue(x["raw"], x["rest"]) + under(x) for x in v["kids"])

    def new(v, c, say, no=""):
        q = {
            "job": c["job"],
            "who": c["who"] or c["part"] or c.get("crowd", ""),
            "no": no,
            "say": tidy(say),
            "page": v["page"],
            "seg": seg,
        }
        q |= {"part": c["part"]} if c["part"] and c["who"] else {}
        q |= {"reply": v["reply"]} if v.get("reply") else {}
        q |= {"up": c["up"]} if c.get("up") else {}
        if not no and len(bare(say)) < 3 and not NIL.match(tidy(say)):
            return  # 表格切剩的「等。」「則。」
        if q["say"] and not re.fullmatch(r"略[。.]?|.{0,24}[(]略[)][。.]?", q["say"]):  # 「(略)」沒有內容，不是一條意見
            (end if c["end"] else out).append(q)

    def called(name):
        """這個工程是第幾個。同一個名字寫法差一點的算同一個。"""
        core = lambda j: bare(re.sub(r"[(](?:修正|第).{0,8}[)]", "", j))
        k = core(name)
        i = next((i for i, j in enumerate(jobs) if (c := core(j)) and (c in k or k in c)), None)
        if i is None:
            jobs.append(name)
            return len(jobs) - 1
        return i

    def tag(v):
        return {"括": f"({cn(v['n'])})", "大": cn(v["n"]), "小": f"({v['n']})" if v["style"] == "小" else chr(96 + v["n"]), "條": str(v["n"])}.get(v["kind"], "")  # fmt: skip

    def shelves(K):
        """這一層整排都是小標（「1. 細部設計報告書」「2. 圖說」），底下的 (1)(2) 才是一條一條。號碼跨過小標接著數的也是。"""
        N = [v for v in K if numbered(v)]
        has = lambda v: any(numbered(x) for x in v["kids"])
        if any(x.get("on") for v in N[1:] for x in v["kids"][:1]):
            return {id(v) for v in N if has(v)}
        C = [v for v in N if has(v) and heading(text(v))]
        same = {id(v) for v in N if has(v) and often[bare(text(v))] > 1}  # 每個人底下都有一段「某某計畫」
        rest = [v for v in N if v not in C and not NIL.match(tidy(text(v)))]
        return same | ({id(v) for v in C} if C and len(rest) * 2 < len(C) else set())

    def close(v, c):
        """結論：一條一條收著，不算意見。"""
        a, colon, more = v["first"].partition(":")
        heads.append(a if colon or role(v["first"]) else "")
        if x := glue(tidy(more), v["rest"]):
            new(v, {**c, "end": True, "who": "結論"}, x)
        for x in v["kids"]:
            if x["kind"] == "誰" and not out and x["first"].endswith(":") and any(numbered(y) for y in x["kids"]):
                walk({**v, "kids": [x]}, {**c, "on": True, "end": False})  # 結論寫在前面，意見附在後面
            else:
                new(x, {**c, "end": True, "who": "結論"}, text(x) + under(x), tag(x))

    def walk(u, c):
        nonlocal seg
        shelf, K = shelves(u["kids"]) if c["on"] else set(), u["kids"]
        folk, after = sum(bool(person(v["first"])) for v in K if v["kind"] in ("大", "括")) > 1, False
        for v in K:
            t, first, kids = text(v), v["first"], any(numbered(x) or x["kind"] in ("文", "誰", "類") for x in v["kids"])
            a, colon, more = (tidy(x) for x in first.partition(":"))
            w = person(first)
            own = (
                w and v["kind"] != "題" and any(numbered(x) or x["kind"] in "文類" for x in v["kids"])
            )  # 「主席：」底下有 1. 2. 的是他的意見
            r = role(first) if v["kind"] in ("大", "括", "題") and not c["who"] and not own else ""
            if v["kind"] == "大" and v["n"] == 1 and u["kind"] == "根" and out:
                seg += 1  # 一份檔裡面好幾次會議
            if v["kind"] == "表":
                continue
            if v["kind"] == "案" and re.search(r"提請\s*(?:討論|審[議查核]|確認|核議)", t) or v["kind"] == "題" and re.match(r"案由\s*:", t):  # fmt: skip
                title.append((seg, more or first))  # 「案由一：有關…，提請討論。說明：…」不是意見，有人發言才往下收
                walk(v, {**c, "on": any(x["kind"] == "誰" for x in v["kids"])})
                continue
            if r == "開" and (len(first) < 30 or colon):
                after = True
                part = (
                    ""
                    if re.match(
                        GROUP + "|^.*審查.*$", re.sub(r"(?:意見|建議(?:事項)?|發言|討論|結果|內容|情形)", "", a)
                    )
                    else a
                )
                d = {
                    **c,
                    "on": True,
                    "end": False,
                    "part": part if part and (c["on"] or not re.search("意見|討論", a)) else "",
                }
                if re.fullmatch(
                    r"(?:審查|外聘|內聘|專家|學者|各|[、及與])*委員(?:審查|書面|初審|複審)*(?:意見|建議(?:事項)?)", a
                ):
                    d["crowd"] = "委員"  # 「附件三、委員審查意見」底下沒有寫名字的
                heads.append(a)
                if x := glue(more, v["rest"]):
                    new(v, d, x)
                walk(v, d)
                continue
            if r == "結":
                close(v, c)
                continue
            if r == "略" and (v["style"] in ("壹", "一") or not c["on"]):
                if re.search("案由|標的|事由|工程名稱", a):
                    title.append((seg, glue(more, v["rest"]) or under(v).strip()))
                late = "散會" in a and any(x["kind"] == "誰" and any(numbered(y) or y["kind"] == "類" for y in x["kids"]) for x in v["kids"])  # fmt: skip
                walk(v, {**c, "on": late})  # 散會後面還有一個人一段的，是附在後面的意見
                continue
            if not c["on"]:
                if (
                    after and not r and not w and v["kind"] in ("大", "括") and (heading(a) or colon and len(a) < 20)
                ):  # 意見後面的「其他應行記載之事項」：收成結論，不要不見
                    close(v, c)
                    continue
                if w and kids and numbered(v) or v["kind"] in ("點", "案") and project(first if colon else t) and kids:
                    c = {**c, "on": True}  # 沒有「審查意見」的大標，直接就是誰、哪個工程
                else:
                    if v["kind"] in ("文", "工") and project(t):
                        title.append((seg, t))
                    walk(v, c)
                    continue
            if w and (v["kind"] != "條" or not more and not v["rest"] or first.endswith(":") or more and not v["rest"]):
                d = {**c, "who": w[0], "part": c["part"] if v["kind"] != "大" else "", "up": ""}
                heads.append(a)
                x = glue(w[1], v["rest"])
                if x and not (kids and x.endswith(":") and not re.search("請|應|建議", x)):
                    new(v, d, x)
                walk(v, d)
                continue
            n = (
                project(first if first.endswith(":") else t)
                if v["kind"] != "文" and (v["kind"] != "條" or kids)
                else ""
            )
            if n and (kids or v["kind"] in ("點", "案", "工")):
                key = (v["kind"], v["n"])
                j = case[key] if v["kind"] == "案" and key in case else called(n)
                case[key] = j
                heads.append(n)
                d = {**c, "job": j, "part": "", "up": tag(v) if c["who"] else ""}
                if first.endswith(":") and v["rest"]:
                    new(v, d, v["rest"])
                walk(v, d)
                continue
            if (
                id(v) in shelf
                or v["kind"] == "類"
                or kids
                and v["kind"] in ("大", "括")
                and heading(t)
                and first.endswith(":")
            ):
                heads.append(tidy(t).rstrip(":"))
                walk(v, {**c, "part": heading(t) or tidy(t).rstrip(":"), "up": tag(v)})
                continue
            if v["kind"] == "括" and c["who"] and more and heading(a) and sum(x["kind"] == "條" for x in v["kids"]) > 1:
                heads.append(a)
                d = {**c, "part": a, "up": tag(v)}
                new(v, d, glue(more, v["rest"]), "")
                walk(v, d)
                continue
            if v["kind"] in ("大", "括") and folk and not c["who"]:  # 一人一段的後面，沒有寫誰的那一段是結論
                new(v, {**c, "end": True, "who": "結論"}, t + under(v), tag(v))
                continue
            if v["kind"] in ("文", "工", "題") and not (c["who"] or c["job"] is not None or c["part"] or wide or c["end"]) or re.search(r"^.{0,16}(?:意見|建議|[紀記]錄|清單|表)$", t) and not numbered(v):  # fmt: skip
                continue
            if numbered(v) or len(bare(t)) > 4:
                new(v, c, t + under(v), tag(v))

    root, often = grow(blocks(L, real), real), Counter()
    pile = [root]
    while pile:
        pile += (v := pile.pop())["kids"]
        often[bare(text(v))] += numbered(v)
    walk(root, {"job": None, "who": "", "part": "", "on": wide, "end": False})
    names = {bare(j) for j in jobs}  # 「報告順序：1、某某工程」只是列工程名稱
    out = [x for q in out if q["who"] or bare(q["say"]) not in names for x in several(q)]
    if not any(q["job"] is not None for q in out):
        T = {s: tidy(x) for s, x in reversed(title)}
        if len({q["seg"] for q in out}) > 1 and len({bare(x) for x in T.values()}) > 1:  # 一次會議一個名字
            for q in out + end:
                if x := T.get(q["seg"]):
                    q["job"] = called(re.sub(r"^有關|(?:之|的)?(?:審查|討論)?會(?:議)?$", "", x))
        else:
            for q in re.findall(rf"「([^」]*(?:{JOB})[^」]*)」", tidy("".join(x for _, x in title))):
                called(q)
    jobs = [re.sub(r"^「([^「」]*)」$", r"\1", tidy(j).rstrip(":")) for j in jobs]
    for q in [*out, *end]:
        q.pop("seg", None)
        if len(jobs) == 1:
            q["job"] = 0
    return {"jobs": jobs, "items": out, "end": end, "heads": [h for h in heads if h] + [x for _, x in title]}


def cn(n):
    return (
        ("" if n < 20 else CN[n // 10 - 1]) + ("十" if n >= 10 else "") + (CN[n % 10 - 1] if n % 10 else "")
        if 0 < n < 100
        else str(n)
    )


LETTER = re.compile(
    r"^(?:檔\s*號|保存年限|地\s*址|聯\s*絡|電子信箱|傳\s*真|受文者|發文|速\s*別|密等|附\s*件|主\s*旨|說\s*明|正\s*本|副\s*本)\s*:"
)
ORDER = re.compile(
    r"依.{0,16}意見.{0,16}(?:修正|修改|辦理|回[應覆復])|文到\D{0,6}\d+\s*(?:週|周|日|天|個月)內"
)  # 「請依各委員意見修正」是交代，不是一條意見
ASKS = r"(?<!申)請|建議|應|宜|是否|補充|修正|更正|檢討|釐清|考量|評估|為何|如何|有誤|不符|不一致|\?|？"


core = lambda s: re.sub(r"[\s，。、；：:;,.「」『』（）()\[\]\-~～]+", "", unicodedata.normalize("NFKC", s)).casefold()


def missed(L, M):
    """原文裡像是意見、卻沒有收進來的：[(第幾頁, 字)]。不管大綱怎麼搭，拿原文一行一行去對，前面讀錯了才看得出來。"""
    pool = core("".join([q[k] for x in ("items", "end", "replies") for q in M.get(x, []) for k in ("say", "who", "part", "reply") if q.get(k)] + M["jobs"] + M.get("heads", [])))  # fmt: skip
    twice, out, off, near, deep = running(L), [], False, False, 0
    wide_ = {p for p, l in L if l == "\x00表"}
    for page, raw in L:
        s = "" if raw == "\x00表" else plain(raw)
        if not s or FOOT.match(s) or s in twice:
            continue
        m = mark(s)
        x = tidy(m[3]) if m else s
        a, colon, b = x.partition(":")
        if LETTER.match(s) or re.search(r"(?:[紀記]錄|[紀記]要|審查會|簽到[單簿])$", x):  # 公文的信封、文件的標題
            off, near = bool(LETTER.match(s)) or off and not m, False
            continue
        if (m and m[0] in "大括" or colon and not b) and (r := role(x)):
            off, near, deep = r == "略", False, RANK.get(m[1], 1) if m else 1
            continue
        if m and m[0] == "大" and RANK.get(m[1], 1) <= deep:
            off = False
        if off or len(core(x)) < 4 or core(x) in pool or core(s) in pool or colon and core(a) in pool and core(b) in pool or ORDER.search(s):  # fmt: skip
            near = False
            continue
        if page in wide_ and inside(core(x), pool):  # 左右兩欄抽成同一行
            near = False
            continue
        if near and not m:
            out[-1] = (out[-1][0], glue(out[-1][1], s), out[-1][2])
        else:
            out.append((page, s, bool(m and m[0] in "條小括")))
        near = True
    return [(p, s) for p, s, numbered in out if numbered or re.search(ASKS, s)]


def gaps(M):
    """同一個人的號碼要接得上：[「林委員 第 3 條」]。"""
    out, seen = [], {}
    for q in M["items"]:
        if u := q.get("up"):
            N = seen.setdefault(("", q["who"], "", "(" in u), [])
            if (k := value(u.strip("()"))) not in N:
                N.append(k)
        if (m := re.search(r"\d+", q["no"])) or q["no"].strip("()") and (m := q["no"].strip("()")):
            seen.setdefault((q["job"] if q.get("part") or q.get("up") else "", q["who"], q.get("part", ""), bool(re.search(r"[(]", q["no"]))), []).append(int(m[0]) if not isinstance(m, str) else value(m))  # fmt: skip
    for (_, who, part, _p), N in seen.items():
        for a, b in zip([0, *N], N):
            a = a if a < b else 0  # 換一個工程，又從 1 開始
            out += (
                [f"{who}{'（' + part + '）' if part else ''}第 {k} 條" for k in range(a + 1, b)]
                if 1 < b - a < 9 and (a or b < 4)
                else []
            )
    return out


# ---- 表格 → 一條一條 ----
def columns(row):
    """這一列是不是表頭：{"say": 第幾欄, "reply": …}。"""
    H, used = {}, set()
    for k, p in COL.items():
        for i, c in enumerate(row):
            c = re.sub(r"\s+", "", flat(c))
            if i not in used and 1 <= len(c) <= 16 and re.search(p, c, re.I) and not re.search(r"[。，]", c):
                H[k] = i
                used.add(i)
                break
    return H if "say" in H and len(H) > 1 else {}


def table(T, above=()):
    """意見表、回覆表。一列只有一格有字、寫的是誰，就是那個人底下的。above 是 {第幾頁: 表格上面那一行寫的誰}。"""
    out, H, who, part = [], {}, "", ""
    for at, rows in T:
        page = int(m[0]) if (m := re.search(r"\d+", at)) and "頁" in at else 0
        who = dict(above).get(page or 1) or who
        fresh = True
        for r in rows:
            if h := columns(r):
                H, fresh = h, True
                if "no" not in H and 0 not in H.values() and not flat(r[0]).strip():
                    H["no"] = 0  # 編號那一欄常常沒有寫欄名
                continue
            if not H:
                continue
            get = lambda k: tidy(flat(r[H[k]]).replace("\n", "")) if k in H and H[k] < len(r) else ""  # noqa: B023
            full = [tidy(flat(c).replace("\n", "")) for c in r]
            have = list(dict.fromkeys(c for c in full if c))
            top = re.fullmatch(rf"[(]?[{CN}{BIG}]{{1,3}}[)]?[、.]?", get("no")) and get("no")
            if len(have) == 2 and get("no") == have[0] and get("say") == have[1] and (top or person(have[1])):
                have = have[1:]  # 「一｜王委員｜」「(二)｜某某工程｜」：下面幾列的標題
                if top and not person(have[0]) and project(have[0]):
                    part = tidy(have[0])
                    continue
            if len(have) == 1:
                x = tidy(m[3]) if (m := mark(have[0])) else have[0]
                if (w := person(x)) and not w[1]:
                    who, part = w[0], ""
                    continue
                if role(x) == "結":
                    who, part = "結論", ""
                    continue
                if heading(x) and not re.search(r"\d{2,}", x):  # 「基本原則」「1. 圖說部分：」
                    part = heading(x)
                    continue
            if len(have) == 1 and re.search(r"(?:[紀記]錄|[紀記]要|對照表|回覆表)$", have[0]):
                continue  # 每頁上面重複的文件標題
            say, no = get("say"), get("no").strip(".、")
            if not no and (m := NUM.match(say)):  # 編號寫在意見那一格的前面
                no, say = m[1], m[2]
            q = {"job": None, "who": get("who") or who, "no": no, "say": say, "page": page}
            q |= {k: get(k) for k in ("reply", "sheet", "agree") if k in H} | ({"part": part} if part else {})
            if not say and not q.get("reply"):
                if no and (w := person(no)):
                    who = w[0]
                continue
            if fresh and not no and out and page and out[-1]["page"] and page > out[-1]["page"]:  # 一條跨兩頁
                for k in ("say", "reply", "sheet", "agree"):
                    if q.get(k):
                        out[-1][k] = glue(out[-1].get(k, ""), q[k])
                fresh = False
                continue
            fresh = False
            P = pieces(flat(r[H["say"]])) if not get("no") else []
            if len(P) > 1:  # 一個委員一格，裡面寫了 1. 2. 3.；回覆也照編的，一條對一條
                A = [a for _, a in pieces(flat(r[H["reply"]]))] if "reply" in q else []
                one = lambda s: tidy(s.replace("\n", ""))
                out += [{**q, "no": n, "say": one(s)} | ({"reply": one(A[i])} if len(A) == len(P) else {}) for i, (n, s) in enumerate(P)]  # fmt: skip
            elif len(say) > 1:
                out.append(q)
    return out


DUE = re.compile(
    r"[^。；;]*?(?:(?:\d{2,4}\s*年\s*)?\d{1,2}\s*月\s*\d{1,2}\s*日[^。；;]*?前|文到\D{0,6}\d+\s*(?:週|周|日|天|個月)內)[^。；;]*"
)


def read(f):
    L, T, note = lines(f)
    text = [tidy(flat(l)) for _, l in L]
    real = Path(f).suffix.lower() in (".docx", ".odt") or not any(
        r.match(s) for s in text for r in (SEC, PAR, NUM, SUB)
    )
    got = parse(L, real=real)
    if not got["items"] and L:
        got = parse(L, True, real)
    above, was = {}, ""
    for p, l in L:  # 「某委員」寫在表格的上面，不在表格裡
        if l == "\x00表" and (w := person(was)) and not w[1]:
            above.setdefault(p or 1, w[0])
        was = plain(l) or was
    rows = table(T, above)
    back = [q for q in got["items"] if q.get("reply")]
    if back and len(back) >= len(got["items"]) / 2:  # 回覆函：一條意見、下面一段回覆
        got["items"], rows = [], [*got["items"], *rows]
        [q.setdefault("reply", "") for q in rows]
    answered = [q for q in rows if q.get("reply")]
    if len(answered) > 3 * len(got["items"]) and not any(q["who"] or q["no"] for q in got["items"]):
        got["heads"] += [q["say"] for q in got["items"]]  # 回覆表上面的工程名稱、說明，不是意見
        got["items"] = []
    new = [q for q in rows if not answered]  # 整張表都還沒有回：就是要回的意見
    got["items"] += new
    text = tidy("。".join(q["say"] for q in got["end"]))
    got |= {"replies": rows if answered else [], "note": note, "due": [tidy(m[0]) for m in DUE.finditer(text)][:3]}
    for q in got["items"]:
        q["nil"] = bool(NIL.match(tidy(q["say"])))
    got["left"], skip = missed(L, got) if got["items"] or got["replies"] else [], gaps(got)
    if got["left"]:
        note.append(
            f"原文有 {len(got['left'])} 段像是意見，沒有收進來："
            + "".join(f"\n     {f'p{p} ' if p else ''}{s[:60]}" for p, s in got["left"][:12])
        )
    if skip:
        note.append(f"號碼接不上，中間可能漏了：{'、'.join(skip[:12])}")
    if not got["items"] and not got["replies"]:
        raise Bad(f"{Path(f).name} 裡找不到一條一條的意見。{'；'.join(note) or '要有「審查意見」這種大標、1. 2. 3. 的編號，或有「意見」欄的表格'}")  # fmt: skip
    return got


def show(f):
    """看它讀到什麼。"""
    M = read(f)
    for i, j in enumerate(M["jobs"]):
        print(f"工程 {i}：{j}")
    for k in ("items", "replies"):
        print(f"—— {'意見' if k == 'items' else '附的回覆表'} {len(M[k])} 條")
        for q in M[k]:
            print(f"[{q['job']}] p{q['page']} {q['who']}｜{q['no']}｜{q['say'][:70]!r}" + (f" → {q['reply'][:40]!r}" if "reply" in q else "") + ("　（無意見）" if q.get("nil") else ""))  # fmt: skip
    print("結論", [q["say"][:120] for q in M["end"]], "期限", M["due"], *M["note"], sep="\n  ")


if __name__ == "__main__":
    import sys

    for a in sys.argv[1:]:
        print("==========", Path(a).name)
        show(a)
