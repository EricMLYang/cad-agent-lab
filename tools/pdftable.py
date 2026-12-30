"""PDF 裡的意見表：把字照位置排回一格一格。

PDF 只有「哪個字印在哪裡」，沒有表格。做法：
    有畫格子　照格線分欄、分列
    沒有格子　整張表從頭到尾都沒有字的直條，就是兩欄中間；列看第一欄的項次和行距
字先用 poppler 讀，沒有裝才用 pypdf（少數字會認成長得一樣的別的字）。掃描的 PDF 沒有字，讀不出來，那就當照片看。"""

import html, re, subprocess

import outfit
from names import clean

HEAD = r"^(?:項\s*次|編\s*號|圖\s*號|圖\s*名|頁\s*次|位\s*置|.{0,12}意\s*見|.{0,8}意\s*見\s*內\s*容|.{0,10}情\s*形|回\s*應.{0,8}|.{0,8}姓\s*名|.{0,6}日\s*期|說\s*明|內\s*容|.{0,4}建\s*議|回\s*覆.{0,4}|答\s*覆.{0,4}|辦\s*理.{0,4}|處\s*理.{0,4}|.{0,4}委\s*員|單\s*位|no\.?|item|sheet.{0,8}|drawing.{0,8}|(?:\w+ )?comments?|remarks?|description|(?:\w+ )?response|reply|status|reviewer)$"
END = r"[壹貳參肆伍陸柒捌玖拾]+\s*、|[一二三四五六七八九十]+\s*、\s*(?:主席|會議)?(?:結論|決議|裁示|散會|臨時動議)"
MAIN = r"意\s*見|comment|remark|建\s*議|事\s*項|內\s*容|說\s*明"


def words(path, n, page):
    """第 n 頁（從 1 算）的字：[(左, 下, 右, 字高, 字)]，單位是 PDF 的點，左下角是原點。"""
    try:
        raw = subprocess.run(
            [outfit.pdftotext(), "-f", str(n), "-l", str(n), "-bbox-layout", str(path), "-"],
            capture_output=True,
            check=True,
        ).stdout.decode("utf-8", "replace")
        top = float(re.search(r'<page width="[\d.]+" height="([\d.]+)"', raw)[1])
        out = []
        for m in re.finditer(r"<line [^>]*>(.*?)</line>", raw, re.S):
            for x0, y0, x1, y1, t in re.findall(
                r'<word xMin="([-\d.]+)" yMin="([-\d.]+)" xMax="([-\d.]+)" yMax="([-\d.]+)">(.*?)</word>', m[1], re.S
            ):
                x0, y0, x1, y1 = map(float, (x0, y0, x1, y1))
                if t := clean(html.unescape(t)):
                    out.append((x0, top - y1, x1, y1 - y0, t))
        return out
    except (OSError, subprocess.CalledProcessError, TypeError):
        pass
    out = []

    def text(t, cm, tm, font, size):
        if not t or not t.strip():
            return
        a, b = tm, cm
        M = [
            a[0] * b[0] + a[1] * b[2],
            a[0] * b[1] + a[1] * b[3],
            a[2] * b[0] + a[3] * b[2],
            a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4],
            a[4] * b[1] + a[5] * b[3] + b[5],
        ]
        h = abs(size * (M[3] or M[1])) or abs(size) or 10
        for i, line in enumerate(clean(x) for x in t.split("\n") if x.strip()):
            w = (
                sum(
                    1 if ord(c) > 0x2E80 else 0.28 if c in " '\".,:;|il()-" else 0.65 if c.isupper() else 0.5
                    for c in line
                )
                * h
            )
            out.append((M[4], M[5] - (1.3 * i + 0.25) * h, M[4] + w, 1.25 * h, line))

    page.extract_text(visitor_text=text)
    return out


PAINT = {b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"}


def rules(page):
    """這一頁的線：橫的 [(左, 右, 高)] 和直的 [(下, 上, 左右位置)]。格子也是四條線。
    只算真的畫出來的：Word 轉的 PDF 每段字外面都有一個跟整頁一樣大的剪裁框，那個看不到。"""
    H, V, at, path = [], [], [None], []
    l, b, r, t = (float(v) for v in page.mediabox)

    def add(cm, p, q):
        a, b = ([cm[0] * x + cm[2] * y + cm[4], cm[1] * x + cm[3] * y + cm[5]] for x, y in (p, q))
        if abs(a[1] - b[1]) < 0.8 and abs(a[0] - b[0]) > 15:
            path.append((H, (min(a[0], b[0]), max(a[0], b[0]), (a[1] + b[1]) / 2)))
        elif abs(a[0] - b[0]) < 0.8 and abs(a[1] - b[1]) > 8:
            path.append((V, (min(a[1], b[1]), max(a[1], b[1]), (a[0] + b[0]) / 2)))

    def draw(op, args, cm, tm):
        if op == b"re":
            x, y, w, h = (float(v) for v in args)
            add(cm, (x, y), (x + w, y))
            add(cm, (x, y + h), (x + w, y + h))
            add(cm, (x, y), (x, y + h))
            add(cm, (x + w, y), (x + w, y + h))
        elif op == b"m":
            at[0] = [float(v) for v in args]
        elif op == b"l" and at[0]:
            q = [float(v) for v in args]
            add(cm, at[0], q)
            at[0] = q
        elif op in PAINT:
            [to.append(x) for to, x in path]
            path.clear()
        elif op == b"n":  # 只拿來剪裁，沒有畫
            path.clear()

    page.extract_text(visitor_operand_before=draw)
    edge = lambda p, q: min(abs(p - x) for x in q) < 3  # 整頁的底色也是一個框
    return [x for x in H if not edge(x[2], (b, t))], [x for x in V if not edge(x[2], (l, r))]


def cuts_(L, near=4, part=0.4):
    """位置差不多的線併成一條，斷斷續續的加起來；太短的不是格線。回傳位置，由小到大。"""
    G = []
    for a, b, p in sorted(L, key=lambda l: l[2]):
        if G and p - G[-1][0] <= near:
            G[-1][1].append((a, b))
        else:
            G.append([p, [(a, b)]])

    def length(S):
        n, end = 0, -1e9
        for a, b in sorted(S):
            n, end = n + max(0, b - max(a, end)), max(end, b)
        return n

    M = [(p, length(S)) for p, S in G]
    top = max((n for _, n in M), default=0)
    return [p for p, n in M if n >= part * top]


def join(L):
    """一格裡的字照順序接起來。中文換行直接接，英文要空一格。"""
    rows = []
    for w in sorted(L, key=lambda w: -w[1]):
        if rows and abs(rows[-1][0][1] - w[1]) < 0.5 * w[3]:
            rows[-1].append(w)
        else:
            rows.append([w])
    s = ""
    for R in rows:
        for w in sorted(R):
            s += ("" if not s or s[-1] == "-" or ord(s[-1]) > 0x2E80 and ord(w[4][0]) > 0x2E80 else " ") + w[4]
    return s


def heads(row):
    """這一列有幾格是表頭的字；沒有「意見」「說明」這一欄的不算。"""
    n = sum(
        1 for c in row if re.fullmatch(HEAD, re.sub(r"(?<=[\u4e00-\u9fff])\s(?=[\u4e00-\u9fff])", "", c.strip()), re.I)
    )
    return n if n > 1 and any(re.search(MAIN, c, re.I) for c in row) else 0


def squeeze(rows):
    """從表頭那一列開始才是表。"""
    i = next((i for i, r in enumerate(rows) if heads(r)), None)
    return [] if i is None else rows[i:]


def ruled(W, H, V, prev=None):
    """有畫格子的。直線看得到就照直線分欄；每一格各畫各的，也可以從每一格的上下兩條橫線看出來。"""
    ys = cuts_(H)[::-1]
    if ys:  # 直線只看表格那一段。公文左邊的裝訂線跟整頁一樣長，拿它比，短的表格就看不到直線了
        V = [(max(a, ys[-1]), min(b, ys[0]), x) for a, b, x in V if min(b, ys[0]) - max(a, ys[-1]) > 8]
    x = cuts_(V, 3)
    cols = [(a, b) for a, b in zip(x, x[1:]) if b - a > 5]
    last = [c for c in cols if prev and any(abs(c[0] - p[0]) + abs(c[1] - p[1]) < 6 for p in prev[1] or [])]
    if not (last and len(last) == len(prev[1])):  # 前一頁有的欄，這一頁整欄空白也要留著
        last = [(a, b) for a, b in cols if any(a <= (w[0] + w[2]) / 2 <= b for w in W)]
    if len(last) > 1 and len(ys) > 2:
        open_.cols = last
        return grid(W, ys, last, prev)
    if len(H) < 6:
        return []
    X = sorted({(round(a), round(b)) for a, b, _ in H})
    X = [c for c in X if sum(abs(a - c[0]) < 2 and abs(b - c[1]) < 2 for a, b, _ in H) > 2]
    X = [c for c in X if not any(d != c and d[0] >= c[0] - 2 and d[1] <= c[1] + 2 for d in X)]
    cols = [c for i, c in enumerate(X) if not i or c[0] >= X[i - 1][1] - 3]
    return grid(W, ys, cols, prev) if len(cols) > 1 and len(ys) > 2 else []


def grid(W, ys, cols, prev):
    up = ys[0]  # 表頭上面沒有畫線的：緊接在第一條線上面的那幾行也是表
    for w in sorted((w for w in W if w[1] > ys[0] - 2 and cols[0][0] - 2 <= w[0] <= cols[-1][1]), key=lambda w: w[1]):
        if w[1] - up > 1.3 * w[3]:
            break
        up = w[1]
    if up > ys[0]:
        ys.insert(0, up + 30)
    G = {}
    for w in W:
        x, y = (w[0] + w[2]) / 2, w[1] + 0.4 * w[3]
        i = next((i for i, (a, b) in enumerate(zip(ys, ys[1:])) if b <= y < a), None)
        j = next((j for j, c in enumerate(cols) if c[0] - 1 <= x <= c[1] + 1), None)
        if i is not None and j is not None:
            G.setdefault((i, j), []).append(w)
    n = max((i for i, _ in G), default=-1) + 1
    rows = [[join(G.get((i, j), [])) for j in range(len(cols))] for i in range(n)]
    return squeeze(rows) or ([prev[0], *rows] if prev and len(prev[0]) == len(cols) else [])


def open_(W, H, V=(), prev=None):
    """沒有格子的：看空白分欄。prev 是前一頁的 (表頭, 每一欄從哪到哪)：這一頁沒有表頭就接著用。"""
    lines = []
    for w in sorted(W, key=lambda w: (-w[1], w[0])):
        if lines and abs(lines[-1][0][1] - w[1]) < 0.45 * w[3]:
            lines[-1].append(w)
        else:
            lines.append([w])
    top = names_ = first = None
    for i, k in ((i, k) for i in range(len(lines)) for k in (1, 2, 3)):  # 欄窄的，「項次」會折成上下兩行
        if any(
            min(w[1] for w in p) - max(w[1] + w[3] for w in q) > 0.3 * q[0][3]
            for p, q in zip(lines[i:], lines[i + 1 : i + k])
        ):
            continue  # 中間隔開的是上面的標題，不是同一格
        P = []
        for w in sorted(w for L in lines[i : i + k] for w in L):
            if P and w[0] < max(q[2] for q in P[-1]):
                P[-1].append(w)
            else:
                P.append([w])
        n = heads([join(p) for p in P])
        first = first if first is not None else i if n else None
        if first is not None and i > first + 2:
            break
        if n > (top[0] if top else 0):  # 對到最多格的那幾行才是表頭，上面的日期不算
            top, names_ = (n, i, k), [(min(q[0] for q in p), 0, max(q[2] for q in p), p[0][3], join(p)) for p in P]
    again = top is None and bool(prev and prev[1]) and bool(lines)
    if again:  # 接續頁：補一列空的表頭
        names_, top, k = [(a, 0, b, 10, t) for (a, b), t in zip(prev[1], prev[0])], (0, 0, 1), 1
        lines.insert(0, [(a, lines[0][0][1] + 40, b, 10, t) for a, _, b, _, t in names_])
    if top is None:
        return []
    _, top, k = top
    lines[top : top + k] = [[w for L in lines[top : top + k] for w in L]]
    wide = lambda w: sum(w[0] < n[2] - 1 and w[2] > n[0] + 1 for n in names_) > 1
    after = lambda L: re.match(END, "".join(w[4] for w in sorted(L)))
    end = next((i for i, L in enumerate(lines[top + 1 :], top + 1) if any(map(wide, L)) or after(L)), len(lines))
    lines = lines[:end]  # 一個字橫跨兩欄的，是表格下面的「審查委員簽名」；「伍、結論」也不是表
    body = [w for L in lines[top:] for w in L]
    cols = []  # 直的看下去，字和字連在一起的就是一欄
    for x0, _, x1, h, _ in sorted(body):
        if (
            cols
            and x0 < cols[-1][1] + 0.9 * h
            and not any(n[0] > cols[-1][1] - 1 and abs(n[0] - x0) < 2 for n in names_)
        ):
            cols[-1][1] = max(cols[-1][1], x1)
        else:
            cols.append([x0, x1])
    if len(cols) < 2:
        return []
    open_.cols = [tuple(c) for c in cols]
    col = lambda w: min(
        range(len(cols)),
        key=lambda i: (
            max(0, cols[i][0] - w[2], w[0] - cols[i][1]) - 1e-3 * (min(cols[i][1], w[2]) - max(cols[i][0], w[0]))
        ),
    )
    span, y0 = cols[-1][1] - cols[0][0], lines[top][0][1]
    cuts = sorted({round(y) for a, b, y in H if b - a > 0.7 * span and y < y0 + 2}, reverse=True)
    cuts = [y for i, y in enumerate(cuts) if not i or cuts[i - 1] - y > 4]
    first = [
        i
        for i, L in enumerate(lines)
        if i > top
        and any(col(w) == 0 and re.fullmatch(r"[(（]?(?:\d{1,3}|[一二三四五六七八九十]+)[、.)）]?", w[4]) for w in L)
    ]
    low, band = min(w[1] for w in lines[top]), {top + 1}  # 整排都空白的地方，就是兩列中間
    for i, L in enumerate(lines[top + 1 :], top + 1):
        if low - max(w[1] + w[3] for w in L) > 0.3 * L[0][3]:
            band.add(i)
        low = min(low, *(w[1] for w in L))
    if len(band) < len(first):  # 排得很緊，看不出空白：一個項次一列
        band = {top + 1, *first}
    rows = [list(lines[top])]
    for i, L in enumerate(lines[top + 1 :], top + 1):
        if any(L[0][1] < c < lines[i - 1][0][1] for c in cuts) if len(cuts) > 2 else i in band:
            rows.append([])
        rows[-1] += L
    rows = [[join([w for w in R if col(w) == i]) for i in range(len(cols))] for R in rows]
    return [prev[0], *rows[1:]] if again else squeeze(rows)


def tables(pdf, path):
    """整份 PDF 的意見表：[(在哪, [[格子]])]，跟 Word、Excel 讀出來的一樣。第二頁以後沒有表頭的，用第一頁的。"""
    out, prev = [], None
    for n, page in enumerate(pdf.pages, 1):
        try:
            W, (H, V) = words(path, n, page), rules(page)
            open_.cols = None
            T = ruled(W, H, V, prev) or open_(W, H, V, prev)
        except Exception:  # 這一頁讀不出來就跳過，不要整份都不收
            continue
        if T:
            prev = T[0], open_.cols or (prev and prev[1])
            out.append((f"第 {n} 頁" if len(pdf.pages) > 1 else "", T))
    return out
