"""他講的每一個字都要有著落：收下來以後，把用到的字劃掉，還剩下的列出來。

程式認得的講法有限，認不得的以前會默默丟掉：「保護層改 7.5 公分」漏掉「公分」，就寫成 7.50 m；
「縱斷面先不要改」漏掉，就連縱斷面一起改。現在有剩就不直接動手，看過他的原話、講清楚了才改。
字表裡只有「不影響意思的字」。沒見過的字一律算有剩：寧可多看一眼，不可漏掉。"""

import re

import literal
from han import trad
from names import BARE, CODE, FEET, NUM, SAME, START, UNIT, val

IDLE = """煩請 麻煩 請問 請 謝謝 感謝 拜託 幫我 幫忙 您好 你好
我們 我 你們 你 您 這個 那個 這裡 那裡 這邊 那邊 那行 那句 那一行 那一句 此處 該處 這 那 此 該 其
一下 業主同意 業主確認過 技師同意 設計單位同意
辦理 處理 重算過 重算 算過 確認過 更新 最新
應該 應當 應 必須 需要 須 需 要 得 可以 可 希望 建議
的 之 了 著 嗎 呢 吧 啦 喔 是 為 把 將 由 從 自 在 於 到 至 與 和 及 以 就 才 也 再 還 已經 已 則 即 並 而 且 對
圖上 圖中 圖面 圖說 圖紙 圖框裡 圖 表格 表 欄位 欄 列 行 格 處 個 字樣 文字 兩個字 幾個字 這幾個字 四個字 三個字 字 數字 數值 數量 值 寫成 寫錯 寫的 寫 標示 標註 標的 標 內容 名稱 名字 尺寸 規格 數據
有誤 錯誤 錯了 錯 不對 誤植 筆誤 不足 不夠 不符 不合 不一致 不正確 太小 太大 太長 太短 太高 太低 太寬 太窄 太深 太淺 太厚 太薄 太細 太粗 過小 過大 過長 過短 過高 過低 偏大 偏小 偏高 偏低 偏
原本 原來 原 現在 目前 舊的 新的 正確
修正 更正 修改 調整 更改 變更 更新 訂正 改成 改為 改到 改名叫 改名為 改名成 改名 改叫 更名為 叫做 換成 換為 變成 訂為 訂 改 換 變 叫
刪除 刪掉 刪去 刪 拿掉 去掉 移除 取消 擦掉 劃掉 掉
公尺 公分 公釐""".split()
WHY = r"(?:即可|就好|就可以|才對|較妥|為宜)"
IDLE_EN = "please the a an of to in on at for is are be should must shall change changed revise revised correct corrected update updated replace replaced with from by as text label title note it its this that here and value dimension size delete remove omit erase row column table should read say says now currently instead wrong incorrect thanks thank you".split()
KEEP = r"(留著|保留|不動|不變|不要動|別動|不用動|維持原樣|維持不變)"  # 「箭頭留著」：沒有動到箭頭就做到了
ALL = r"全部|全都|通通|統統|統一|一律|所有|每一?[個處張條]|皆|各處|有寫的|有寫到的|一併|一起|兩邊|兩側|兩岸|都一樣|(?<![首])都(?!市|會|是)|\ball\b|\bevery(?:where)?\b|\beach\b|\bboth\b"
LIKE = r"跟|和|與|同樣|相同|同|像|比照|參照|參考|依照|按照|照這樣|照|一樣[大小高]?|其[他它餘]|剩下|別的|same as|same|like|rest|others?"
RX = re.compile("|".join(sorted(map(re.escape, IDLE), key=len, reverse=True)) + "|" + WHY)
CJK = r"[\u4e00-\u9fff]"


# 「連動的一起改」「相關圖說一併修正」：不是在說改哪裡，是要我們把後果也處理掉
_VERB = r"(?:修正|修改|更正|更新|訂正|調整|處理|檢討|重算|重畫|改)(?:一改|修正|修改|調整|更新|重算)?"
_LINK = r"(?:有?連動|相關聯?|有?關聯|有關|(?:會?受|有)?影響到?|牽[涉連]到?|對應|該跟[著着][動變改])"
_WHAT = r"(?:[到的之和與及、]|地方|部分|數字|數值|數據|尺寸|坡度|深度|溝深|水深|體積|容量|面積|標高|高程|平面圖?|[縱橫]?[斷剖]面圖?|詳圖|索引圖?|圖面|圖說|圖紙|圖表?|表格?|計算書?|內容|項目|位置|文字|說明|標註|欄位)*"
_ADV = r"(?:都|也|皆|全部|全|一起|一併|一並|同步|同時|跟[著着]|順便|配合|再|要|得|須|需|應|請|麻煩|自動)*"
_REST = r"(?:其[他它餘]|別)的?"
FOLLOW = re.compile(
    r"(?:^|(?<=[，,。；;、\s])|(?=[並且]))(?:[並且請後后面]|麻煩|還有)*(?:"
    + "|".join(
        (
            rf"(?:{_REST})?{_LINK}{_WHAT}{_ADV}{_VERB}",
            rf"{_ADV}{_VERB}(?:{_REST})?{_LINK}{_WHAT}",
            rf"(?:(?![不別勿先未除])[\u4e00-\u9fffA-Za-z0-9、]){{0,14}}?(?:也|都|要|請)*(?:跟[著着]|連動|配合|同步)(?:一起|一併|也|要)*{_VERB}",
            rf"{_REST}{_WHAT}{_ADV}(?:一致|對得?起來|對得上)",
            rf"(?:{_REST}|{_LINK}|該[改調動變]的?){_WHAT}(?:都|也|要|請|就|再)*(?:跟[著着]|連動|配合|同步)(?:一起|一併|也|要)*(?:調|動|變|走|改)",
        )
    )
    + r")(?:好|掉|一下|過來|即可|就好|喔|哦|吧|謝謝)*(?=$|[，,。；;、！!\s])"
    + r"|(?:,|;|\band\b|\s)+(?:please |also )*(?:update|revise|change|adjust|correct|fix) (?:all |the |any |other )*(?:related|affected|associated|corresponding|dependent|linked)\b[a-z ,&/]*(?=$|[.;])"
    + r"|(?:,|;|\band\b|\s)+(?:please |also )*(?:update|revise|change|adjust) (?:everything |the rest |others? )?accordingly(?=$|[.;,])",
    re.I,
)


def follow(say):
    """(拿掉「連動的一起改」以後的話, 拿掉的那幾句)。只剩這一句的不拿：他沒有說改什麼，要問。"""
    t, got = say or "", []
    if not re.search(
        r"連動|连动|相關|相关|關聯|关联|有關|有关|影響|影响|牽|牵|對應|对应|跟著|跟着|配合|同步|一致|對|对|related|affected|associated|corresponding|dependent|linked|accordingly",
        t,
        re.I,
    ):
        return t, []
    u = trad(t)  # 一個字換一個字，位置不會變
    if len(u) != len(t):
        return t, []
    quoted = [m.span() for m in re.finditer(r"「[^」]*」|『[^』]*』|\"[^\"]*\"", u)]
    spans = [m.span() for m in FOLLOW.finditer(u) if not any(a <= m.start() < b for a, b in quoted)]
    left = t
    for a, b in reversed(spans):
        left, got = left[:a] + " " + left[b:], [t[a:b].strip(" ,;，；、"), *got]
    left = re.sub(r"^[\s，,、；;。並且]+|[\s，,、；;並且]+$", "", left)
    if not got or not re.search(r"[A-Za-z0-9\u4e00-\u9fff]", RX.sub("", trad(left))):
        return t, []
    return left, got


HOLD = r"(?:不[變動]|不(?:要|能|可以?|用|必|得|准)(?:去)?[動改變]到?|(?:先|暫時?)(?:不要?|別)[動改]|別[動改]到?|照舊|照原[來本樣]的?(?:樣子)?|維持(?:原[樣狀來]|不[變動]|現[況狀])|保持(?:原[樣狀來]|不[變動]))"
_LEAD = r"(?:但是?|而且|不過|可是|其中|只是|並且?|然後|請|麻煩)*"
_TAIL = r"(?:喔|哦|吧|就好|即可|就可以|謝謝|了|的)*"


def hold(say, know):
    """(拿掉「坡度不變」「縱斷面先不要改」以後的話, [不能動的])。know(「坡度」) 說得出那是什麼才拿，聽不懂的留在話裡。
    整句只有這個意思的也不拿：那是他對這個東西的決定。"""
    t = say or ""
    u = trad(t)
    if len(u) != len(t) or not re.search(rf"{HOLD}|維持|保持|固定|不要動|不要改|別動|別改", u):
        return t, []
    quoted = [m.span() for m in re.finditer(r"「[^」]*」|『[^』]*』|\"[^\"]*\"", u)]
    got, left = [], t
    for m in reversed(list(re.finditer(r"(?:[^，,、。；;\n！!]|(?<=\d),(?=\d))+", u))):
        c = m[0].strip()
        if any(a < m.end() and m.start() < b for a, b in quoted):
            continue
        k = re.fullmatch(
            rf"{_LEAD}(\S.{{0,15}}?)(?:都|也|要|請|先|就|的話|部分|還是|一樣)*{HOLD}{_TAIL}", c
        ) or re.fullmatch(
            rf"{_LEAD}(?:維持|保持|固定|不(?:要|能|可|准)[動改]到?|別[動改]到?)(\S.{{0,15}}?)(?:不[變動]|原[樣狀])?{_TAIL}",
            c,
        )
        if (
            k and not re.search(r"(?<![A-Za-z\d-])\d|改[成為到]|[換移刪加]", k[1]) and (w := know(k[1].strip()))
        ):  # 「坡度維持 1%」有數字的，照原來的走
            got.insert(0, {"say": t[m.start() : m.end()].strip(), **w})
            left = left[: m.start()] + " " + left[m.end() :]
    left = re.sub(r"^[\s，,、；;。]+|[\s，,、；;]+$", "", re.sub(r"\s*[，,、；;]\s*(?=[，,、；;。]|$)", "", left))
    return (left, got) if got and re.search(r"[A-Za-z0-9\u4e00-\u9fff]", RX.sub("", trad(left))) else (t, [])


def metric(t):
    """米、厘米、毫米、公厘換成公尺、公分、公釐。只換數字後面的，引號裡面的字不動。"""
    out = []
    for i, x in enumerate(re.split(r"(「[^」]*」|『[^』]*』)", t)):
        if not i % 2:
            x = re.sub(r"(?<=\d)(\s*)(?:厘米|㎝)", r"\1公分", x)
            x = re.sub(r"(?<=\d)(\s*)(?:毫米|公厘|㎜)", r"\1公釐", x)
            x = re.sub(r"(?<=\d)(\s*)米(?![色字])", r"\1公尺", x)
        out.append(x)
    return "".join(out)


def plain(say):
    return " ".join(literal.quotes(metric(trad(say))).split())


# 相對的講法：「再低 5 公分」「往下 5 公分」。寫法是 (關鍵字, 數字, 單位)
_N = rf"\s*(?:個|了|約|大約|差不多)?\s*({NUM})\s*(公尺|公分|公釐|cm|mm|m(?![a-z]))"
STEP = (
    rf"((?:(?:再|還要|要|往下|再往下)\s*)*[低淺窄短薄]){_N}",  # 低、淺、窄這些字，本來就是跟現在比
    rf"((?:(?:再|還要|多)\s*)+(?:往[上下])?[高深寬長厚大]){_N}",  # 「高 1.2 公尺」是要多高，「再高 5 公分」才是跟現在比
    rf"((?:再)?往[上下](?:調|抬|降|挖|修)?){_N}",
)


def step(t):
    """「再低 5 公分」→ {"step": 0.05, "down": True, "deep": False}。聽不出來回傳 None。"""
    for p in STEP:
        if m := re.search(p, t, re.I):
            w, v = m[1], val(m[2]) * UNIT[m[3].lower()]
            if re.search("[深淺]", w):  # 池底變深是往下，深度變深是變大；變淺相反
                return {"step": -v if "淺" in w else v, "down": False, "deep": True, "said": m[0]}
            return {"step": v, "down": bool(re.search("[低窄短薄下]", w)), "deep": False, "said": m[0]}
    return None


WAY = {
    "東": (1, 0),
    "右": (1, 0),
    "西": (-1, 0),
    "左": (-1, 0),
    "北": (0, 1),
    "上": (0, 1),
    "南": (0, -1),
    "下": (0, -1),
}
SHIFT = (
    rf"(?:往|向|朝)\s*([東西南北左右上下])(?:邊|側|方|面)?\s*(?:再|平)?(?:移動?|挪|搬|退|推|靠|偏)?(?:過去|開)?{_N}",
    rf"([東西南北左右上下])(?:邊|側|方)?(?:移動?|挪|退|推|偏){_N}",
    rf"(?:移動?|挪|搬|平移)(?:到|往|向)?\s*([東西南北左右上下])(?:邊|側|方|面)?{_N}",
)
LEVEL = r"底|頂|高程|標高|水位|水面|地面|(?<![A-Za-z])EL"


def shift(t):
    """「往右移 2 公尺」→ {"dx": 2, "dy": 0, "said": …}，單位公尺。說的是高程（溝底往下 5 公分）就不是搬，回傳 None。"""
    for p in SHIFT:
        if m := re.search(p, t, re.I):
            if m[1] in "上下" and re.search(LEVEL, t[: m.start()], re.I):
                return None
            x, y = WAY[m[1]]
            v = val(m[2]) * UNIT[m[3].lower()]
            return {"dx": x * v, "dy": y * v, "mm": m[3].lower() in ("mm", "公釐"), "said": m[0], "way": m[1]}
    return None


RISK = r"[不別只除非勿先暫另未以而或]|其[他它餘]|全|每|兩|各|只有"  # 這些字會改變意思，不能當成形容詞放過


def rest(
    say, words=(), own=(), done=(), nums=(), size=0, whole=True, step=False, like=False, placed="", kind="", touch=()
):
    """他的話裡還沒有著落的幾段。
    words 是指到的地方附近看得到的字和名字；own 是指到的那幾個字本身；done 是照字面換掉的那幾段（舊的、新的）；
    nums 是 [(圖上的數字, 圖上寫的單位)]，新舊都給；size 是新的對舊的幾倍；whole 是每一處都改了；
    like 是照另一個的樣子做；placed 是位置靠什麼確定的：「圈」是他圈的、點的，舊的數字是他自己講的，前面的形容詞就不計較；touch 是動到的東西叫什麼、在哪張圖。"""
    t = plain(say)
    left = [not c.isspace() and c not in "，。,.;；:：、「」『』\"'()（）[]【】!！?？~～-—–=＝→>/|" for c in t]

    def strike(a, b):
        left[a:b] = [False] * (b - a)

    for s in sorted({plain(x) for x in done if x}, key=len, reverse=True):  # 照字面用掉的
        for m in re.finditer(re.escape(s), t, re.I):
            strike(*m.span())
    for m in re.finditer(rf"([φΦ⌀]?){START}({FEET}|{NUM})\s*(公尺|公分|公釐|cm|mm|m(?![a-z]))?", t, re.I):
        if re.fullmatch(FEET, m[2]) or not any(left[m.start(2) : m.end(2)]):
            if m[1] and any(re.search("[φΦØø⌀∅]", x or "") for x in own):  # 數字用到了，圖上那裡也是寫 φ
                strike(*m.span(1))
            continue
        v, u = abs(val(m[2])), (m[3] or "").lower()
        for x, unit in nums:
            x = abs(val(x))
            if not u and any(abs(v * k - x) < 1e-6 * max(x, 1) for k in (1, 0.01, 0.001, 100, 1000)):
                strike(m.start(), m.end())
            elif u and any(
                abs(v * UNIT[u] - x * k) < 1e-6 * max(v * UNIT[u], 1e-3)
                for k in ([UNIT[unit]] if unit in UNIT else (1, 0.01, 0.001) if not size or 0.15 < size < 7 else ())
            ):
                strike(m.start(), m.end())
    if step and (m := next(filter(None, (re.search(p, t, re.I) for p in STEP)), None)):
        strike(*m.span())
    if step and (
        m := re.search(
            rf"(?:(?:加|挖|降|下降|調|抬|提|墊|升|放|增|縮|減|改)[深低高大寬長厚加小短少窄]|[降升抬墊])\s*(?:了|約)?\s*{NUM}\s*(?:公尺|公分|公釐|cm|mm|m(?![a-z]))?",
            t,
            re.I,
        )
    ):
        strike(*m.span())
    same = lambda s: re.sub("[ΦØø⌀∅]", "φ", s)
    for x in sorted({re.sub(r"\s", "", same(plain(x))) for x in (*words, *own) if x}, key=len, reverse=True):
        if len(x) >= 3 and re.search(rf"{CJK}|[A-Za-z]{{3}}", x):  # 照著附近整行字唸的：「φ5 cm × 3 排 那邊」
            for m in re.finditer(r"\s*".join(map(re.escape, x)), same(t), re.I):
                strike(*m.span())
    P = [plain(x).casefold() for x in words if x]
    O = [plain(x).casefold() for x in own if x]
    for m in re.finditer(
        rf"(?<![A-Za-z0-9])(?:\d+[Kk]\+\d+(?:\.\d+)?|{CODE}|#[0-9A-Fa-f.]+|[A-Za-z][A-Za-z'&./-]*|{NUM})(?![A-Za-z0-9])",
        t,
    ):
        w = m[0].casefold()
        if any(literal.within(w, x) for x in (O if re.fullmatch(NUM, w) else P + O)) or w in IDLE_EN:
            strike(*m.span())
    for m in re.finditer(rf"{CJK}{{2,}}", t):  # 中文沒有空格：連著兩個字以上在圖上看得到，就算用到了
        a, s = m.start(), m[0].casefold()
        i = 0
        while i < len(s) - 1:
            n = next((n for n in range(len(s) - i, 1, -1) if any(s[i : i + n] in x for x in P + O)), 0)
            if n:
                strike(a + i, a + i + n)
            i += n or 1
    for m in re.finditer(BARE, t):
        strike(*m.span())
    for p in (
        [ALL] * whole
        + [LIKE, r"我?已?經?先?[改做畫](?:好|過|完|了)*\s*[一1]\s*[個處張條行]了?"] * like
        + [r"不(?:用|要|需要?)了?(?!動|改|刪|移)|多餘|重複"] * (kind == "刪")
    ):
        for m in re.finditer(p, t, re.I):
            strike(*m.span())
    for m in RX.finditer(t):
        strike(*m.span())
    if placed:  # 「ZK03 水位 18.40 應為 18.60」：18.40 找到了，圖上寫不寫「水位」都一樣
        end = re.search(SAME, t) if placed == "圈" else re.search(re.escape(plain(placed)), t)
        for m in re.finditer(rf"{CJK}+", t[: end.start() if end else 0]):
            if not re.search(RISK, m[0]):
                strike(*m.span())
    out = []
    for c in re.finditer(r"[^，。；;,、]+(?:,\d[^，。；;,、]*)*", t):
        a, b = c.span()
        if not any(left[a:b]):
            continue
        if k := re.search(KEEP, c[0]):
            what = re.sub(rf"{RX.pattern}|\s", "", c[0][: k.start()])
            if re.fullmatch(r"其[他它餘]|別的|剩下", c[0][: k.start()].strip()):
                if len(set(touch)) <= 1:
                    continue
            elif what and not any(
                what[i : i + 2] in plain(x) for x in touch if x for i in range(max(1, len(what) - 1))
            ):
                continue
        W = [t[a:b][i:j] for i, j in runs(left[a:b])]
        n = sum(map(len, W))
        out.append(
            W[0]
            if len(W) == 1 and 1 < n <= 0.4 * len(c[0].strip()) and not re.search(RISK, c[0])
            else c[0].strip(" 「」")[:40]
        )
    return out


def runs(L):
    """連著 True 的是哪幾段。"""
    out, a = [], None
    for i, v in enumerate([*L, False]):
        if v and a is None:
            a = i
        elif not v and a is not None:
            out.append((a, i))
            a = None
    return out
