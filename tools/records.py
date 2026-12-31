"""把 DXF 切成一筆一筆（一個物件一筆），拼回去跟原檔一個位元組都不差。
版控、比對、合併和讀大圖都建在這上面：107 MB 切開約 2 秒，整份解析要 17 秒。

    d = Dxf.open("圖.dxf")          # 也收 DWG，會先轉
    d.units[i]                      # 第 i 筆：編號 key、種類 kind、在哪一段 sec、屬於哪裡 home、位置 a～b
    d.raw(i)                        # 那一筆的原文
    d.pick([key, ...])              # 只留這幾個物件，做成一份讀得進去的小 DXF（用到的圖塊、圖層會一起帶）
    d.patch(swap={}, drop=(), add=[])   # 換掉、刪掉、加進幾筆，其他一個位元組都不動

編號就是 CAD 給的 handle。折線的頂點、圖塊的屬性文字沒有主人就沒有意義，跟主人算同一筆。"""

import codecs, io, logging, os, re, sys, threading, time
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

logging.getLogger("ezdxf").setLevel(logging.CRITICAL)  # 它的警告跟圖對不對無關，會蓋掉我們要說的

START = re.compile(
    rb"(?m)^[ \t]*0[ \t]*\r?\n((?:[A-Za-z_]|3D)[^\r\n]*)(?:\r?\n|\Z)(?:[ \t]*(?:5|105)[ \t]*\r?\n[ \t]*([0-9A-Fa-f]+)[ \t]*\r?\n)?"
)
HANDLE = re.compile(rb"(?m)^[ \t]*(?:5|105)[ \t]*\r?\n[ \t]*([0-9A-Fa-f]+)[ \t]*\r?$")
CODE = lambda *k: re.compile(rb"(?m)^[ \t]*(?:" + b"|".join(b"%d" % c for c in k) + rb")[ \t]*\r?\n([^\r\n]*)")
NAME, PAPER, POINTER = CODE(2), re.compile(rb"(?m)^[ \t]*67[ \t]*\r?\n[ \t]*1[ \t]*\r?$"), CODE(341, 342, 343, 344)
SEED = re.compile(rb"\$HANDSEED[ \t]*\r?\n[ \t]*5[ \t]*\r?\n[ \t]*([0-9A-Fa-f]+)")
TAIL = {"VERTEX", "ATTRIB", "SEQEND"}  # 跟著主人的
LINKS = {5, 105, 480, 481, 1005, *range(320, 370), *range(390, 400)}  # 值是編號的代碼：自己的，或指到別人的


class Bad(Exception):
    """這個檔讀不了，和怎麼辦。"""


def rel(p, base):
    """相對路徑，一律用 / 隔開。Windows 的 \\ 貼進 bash 會不見，git 也不認得。"""
    return Path(p).relative_to(base).as_posix()


def swap_in(new, p, wait=3):
    """把寫好的 new 換成 p。Windows 上有別的程式開著 p 就換不掉：防毒、雲端硬碟等一下就放開；AutoCAD 開著的要請人關掉。"""
    t = time.monotonic()
    while True:
        try:
            return os.replace(new, p)
        except PermissionError:
            if os.name != "nt" or time.monotonic() - t > wait:
                gone(new)
                raise Bad(
                    f"{Path(p).name} 寫不進去，檔案沒有動。多半是別的程式（像 AutoCAD、Word）正開著它，或檔案設成唯讀；關掉再做一次"
                ) from None
            time.sleep(0.1)


def wording(f):
    """讀一個文字檔（或它的位元組）。Windows 的 Excel、舊記事本會存成 Big5，PowerShell 會存成 UTF-16，都認得；換行一律變成 \\n。"""
    b = f if isinstance(f, bytes) else Path(f).read_bytes()
    for mark, code in (
        (codecs.BOM_UTF8, "utf-8"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
    ):
        if b.startswith(mark):
            t = b[len(mark) :].decode(code, "replace")
            break
    else:
        for code in ("utf-8", "cp950"):
            try:
                t = b.decode(code)
                break
            except UnicodeDecodeError:
                t = b.decode("utf-8", "replace")
    return t.replace("\r\n", "\n").replace("\r", "\n")


SIGN = {"c": "Ø", "d": "°", "p": "±", "%": "%", "k": "", "o": "", "u": ""}


def decode(t):
    """單行文字裡的 %% 代碼換成印出來的樣子：%%C 是 Ø、%%% 是 %、%%U（底線）拿掉。"""
    if "%%" not in t:
        return t
    seen = lambda x: chr(int(x)) if len(x) == 3 and 32 <= int(x) < 127 else SIGN.get(x.lower())
    return re.sub(r"%%(\d{3}|[^\n])", lambda m: m[0] if (s := seen(m[1])) is None else s, t)


def said(e):
    """TEXT、MTEXT、圖塊屬性上看得到的字。"""
    return e.plain_text() if e.dxftype() == "MTEXT" else decode(e.dxf.text)


def piped():
    """從管線接進來的字。cmd 用 Big5、PowerShell 7 用 UTF-8；PowerShell 5 預設只送英文，中文全變成問號，救不回來就講清楚。"""
    raw = getattr(sys.stdin, "buffer", None)
    t = wording(raw.read()) if raw else sys.stdin.read()
    return sure(t) if os.name == "nt" else t


def sure(t):
    """中文變成問號的不能收，照著改會把問號寫進圖裡。"""
    if t.isascii() and "??" in t:
        raise Bad(
            "接進來的中文變成問號了：這是舊的 PowerShell（5.1），它預設只送英文。把內容存成檔案再給檔名，或先打 $OutputEncoding = [Text.UTF8Encoding]::new()"
        )
    return t


def gone(f):
    """刪掉用不到的檔。Windows 上有別的程式開著就刪不掉，回傳 False，留到下次。"""
    try:
        Path(f).unlink(missing_ok=True)
        return True
    except PermissionError:
        return False


def sniff(b, name="這個檔"):
    """是不是完整的 CAD 檔，不是就說清楚。傳到一半斷掉的還是讀得出前半段，不擋下來會當成整張圖。"""
    if not b:
        raise Bad(f"{name} 是空的，請對方重傳")
    if b[:2] == b"AC" and b[2:6].isdigit():
        if b[2:6] < b"1012":
            raise Bad(f"{name} 是 AutoCAD R12 以前的 DWG，讀不了。請對方另存成 2018 的 DWG 或 DXF")
        return
    if b[:4] == b"%PDF":
        raise Bad(f"{name} 是 PDF，不是 CAD 檔，量不了也改不了。請向對方要 DWG 或 DXF")
    if b[:4] == b"PK\x03\x04":
        raise Bad(f"{name} 是壓縮檔，先解開")
    if b[:18] != b"AutoCAD Binary DXF" and not re.search(rb"(?m)^[ \t]*0[ \t]*\r?\n[ \t]*SECTION", b[:200_000]):
        raise Bad(f"{name} 不是 DXF，也不是 DWG，或是檔案壞了。在 AutoCAD 打開、另存一份再試；打不開就請對方重傳")
    if not b[-200:].rstrip(b"\r\n \t\x00\x1a").endswith(b"EOF"):
        raise Bad(f"{name} 不完整，檔尾少了結束記號，多半是傳到一半斷掉。請對方重傳，或在 AutoCAD 重新另存")


def hits(rx, data, a, b):
    """rx 在這一筆裡找到的，只留落在「代碼」那一行的。DXF 是一行代碼、一行值；值剛好是 2 或 5（顏色 5、圖層叫 2）不能當成代碼。"""
    p = a
    while m := rx.search(data, p, b):
        if data.count(b"\n", a, m.start()) % 2:
            p = data.index(b"\n", m.start()) + 1
        else:
            yield m
            p = m.end()


def hit(rx, data, a, b):
    return next(hits(rx, data, a, b), None)


def remap(raw, fn):
    """一對一對看：fn(代碼, 值) 給新的值，給 None 就不動。"""
    L = raw.split(b"\n")
    for i in range(0, len(L) - 1, 2):
        v = L[i + 1]
        n = fn(int(L[i]), v.strip())
        if n is not None:
            L[i + 1] = n + b"\r" * v.endswith(b"\r")
    return b"\n".join(L)


def utf8(b):
    """檔頭寫舊的字碼、裡面其實是 UTF-8 的（很多程式匯出的都這樣）。有中文，又整段照 UTF-8 讀得通，就是。"""
    m = re.search(rb"[\x80-\xff]", b)
    try:
        return bool(m) and bool(codecs.getincrementaldecoder("utf-8")().decode(b[m.start() : m.start() + 400_000]))
    except UnicodeDecodeError:
        return False


def spell(s):
    """舊版的檔把字碼表沒有的中文寫成 \\U+5916 這種樣子，換回來。ezdxf 不會換。"""
    return re.sub(r"\\U\+([0-9A-Fa-f]{4})", lambda m: chr(int(m[1], 16)), s) if "\\U+" in s else s


# 有些程式自己寫的 DXF，R12 沒有的物件少了「這一段是什麼」的標記（代碼 100），CAD 和 ezdxf 都不收
MARK = {
    "LWPOLYLINE": "AcDbPolyline",
    "MTEXT": "AcDbMText",
    "HATCH": "AcDbHatch",
    "SPLINE": "AcDbSpline",
    "ELLIPSE": "AcDbEllipse",
}
SHARED = {
    b"5",
    b"8",
    b"6",
    b"62",
    b"48",
    b"60",
    b"67",
    b"410",
    b"370",
    b"420",
    b"430",
    b"440",
}  # 每一種物件都有的：編號、圖層、顏色…


_WHOLE = []  # 最近看過、標記都齊的大檔。改一次圖同一份內容會問好幾次


def lame(b):
    """有沒有少標記的物件。大檔看過沒事的，記住不用再看。"""
    if len(b) < 3e6:
        return short_of(b)
    if any(d is b or len(d) == len(b) and d == b for d in _WHOLE):
        return False
    if bad := short_of(b):
        return bad
    _WHOLE.append(b)
    del _WHOLE[:-2]
    return False


def short_of(b):
    """先粗算（圖層剛好叫 HATCH 也會算進去），像是有少再仔細數。"""
    n = lambda k: sum(1 for _ in re.finditer(rb"(?m)^[ \t]*0[ \t]*\r?\n" + k + rb"[ \t]*\r?$", b))
    return b[:2] != b"AC" and any(
        b.count(b"\n" + k.encode()) > (m := b.count(v.encode())) and n(k.encode()) > m for k, v in MARK.items()
    )


def mend(b):
    """補上少掉的標記。沒有少的原封不動還回來。"""
    if not lame(b):
        return b
    out, D = [], Dxf(b)
    for u in D.units:
        raw = b[u.a : u.b]
        if u.kind in MARK and MARK[u.kind].encode() not in raw and len(L := raw.split(b"\n")) > 3:
            nl = b"\r\n" if L[0].endswith(b"\r") else b"\n"
            P = [(L[i], L[i + 1]) for i in range(2, len(L) - 1, 2) if L[i].strip() != b"100"]
            mine = [p for p in P if p[0].strip() in SHARED]
            join = lambda Q: b"".join(k + b"\n" + v + b"\n" for k, v in Q)
            raw = L[0] + b"\n" + L[1] + b"\n" + b"100" + nl + b"AcDbEntity" + nl + join(mine) + b"100" + nl + MARK[u.kind].encode() + nl + join([p for p in P if p not in mine])  # fmt: skip
        out.append(raw)
    return D.lead + b"".join(out)


def numbered(b):
    """每個物件都補上編號，回傳 ezdxf 的圖。ezdxf 只有當成 R12 讀的時候才會補，存成新格式之前要先繞這一圈。"""
    v = re.search(rb"\$ACADVER\s+1\s+(AC\d+)", b[:4000])
    out, D = [], Dxf(mend(b))
    for u in D.units:
        raw = D.data[u.a : u.b]
        if u.sec in ("ENTITIES", "BLOCKS") and re.search(
            rb"\n[ \t]*100[ \t]*\r?\nAcDbEntity", raw
        ):  # R12 的讀法只看第一個標記前面
            L = raw.split(b"\n")
            P = [(L[i], L[i + 1]) for i in range(2, len(L) - 1, 2)]
            k = next(i for i, p in enumerate(P) if p[0].strip() == b"100")
            n = next((i for i, p in enumerate(P[k + 1 :], k + 1) if p[0].strip() == b"100"), len(P))
            P[k:k] = [p for p in P[k + 1 : n] if p[0].strip() in SHARED - {b"5"}]
            raw = b"\n".join(L[:2]) + b"\n" + b"".join(a + b"\n" + c + b"\n" for a, c in P)
        out.append(raw)
    d = parse(re.sub(rb"(\$ACADVER\s+1\s+)AC\d+", rb"\1AC1009", D.lead + b"".join(out), count=1))
    d.dxfversion = max(v[1].decode() if v else "", "AC1015")
    return d


def written(d):
    """ezdxf 的圖寫成位元組。"""
    o = io.StringIO()
    d.write(o)
    return o.getvalue().encode("utf-8" if d.dxfversion >= "AC1021" else d.encoding, "dxfreplace")


def paired(b):
    """整份檔是不是一行代碼、一行值。寫錯一行，後面全部對不上，CAD 就打不開。"""
    L = b.split(b"\n")[::2]
    return all(c.strip().lstrip(b"-").isdigit() for c in L[:-1]) and (not L[-1].strip() or L[-1].strip().isdigit())


class Unit(NamedTuple):
    key: str
    kind: str
    sec: str
    home: str
    a: int
    b: int


_CUT = []  # 最近切好的兩份大檔。改一次圖，同一份內容會切好幾次，107 MB 的一次要 1.7 秒


class Dxf:
    def __init__(self, data, name=""):
        self.data, self.name = data, name
        for d, got in _CUT:
            if d is data or len(d) == len(data) and d == data:
                self.data = d
                self.units, self.ids, self.twice, self.lead, self.at = got
                return
        self.units = U = []
        sec = home = ""
        last = None
        seen = defaultdict(int)
        self.ids, self.twice = set(), set()  # 全部的編號，包括頂點、屬性和結尾記號自己的；出現兩次的
        ms = list(START.finditer(data))
        ends = [m.start() for m in ms[1:]] + [len(data)]
        self.lead = data[: ms[0].start()] if ms else data
        for m, b in zip(ms, ends):
            kind = m[1].strip().decode("ascii", "replace")
            a = m.start()
            h = m[2] or (
                q[1]
                if (q := hit(HANDLE, data, m.end(), min(b, m.end() + 400)))
                and kind not in ("SECTION", "ENDSEC", "ENDTAB", "EOF", "CLASS")
                else None
            )
            key = h.decode().upper().lstrip("0") if h else ""
            if key:
                (self.twice if key in self.ids else self.ids).add(key)
            if kind in TAIL and last is not None and sec in ("ENTITIES", "BLOCKS"):
                u = U[last]
                U[last] = u._replace(b=b)
                continue
            if kind == "SECTION":
                n = hit(NAME, data, a, b)
                sec = n[1].strip().decode("ascii", "replace") if n else ""
                home = ""
                key = f"SECTION:{sec}"
            elif kind == "TABLE":
                n = hit(NAME, data, a, b)
                home = n[1].strip().decode("ascii", "replace") if n else ""
                key = f"TABLE:{home}"
            elif kind == "BLOCK":
                n = hit(NAME, data, a, b)
                home = self.text(n[1].strip()) if n else ""
            elif not key:
                key = f"{kind}:{home or sec}"
            where = home or (
                "Paper"
                if sec == "ENTITIES" and hit(PAPER, data, a, min(b, a + 600))
                else "Model"
                if sec == "ENTITIES"
                else sec
            )
            seen[key] += 1
            if seen[key] > 1:
                key += f"#{seen[key]}"  # 檔案有毛病才會重複
            U.append(Unit(key, kind, sec, where, a, b))
            last = (
                len(U) - 1
                if sec in ("ENTITIES", "BLOCKS") and kind not in ("BLOCK", "ENDBLK", "SECTION", "ENDSEC")
                else None
            )
            if kind in ("ENDBLK", "ENDTAB", "ENDSEC"):
                home = ""
        self.at = {u.key: i for i, u in enumerate(U)}
        if len(data) > 3e6:
            _CUT.append((data, (self.units, self.ids, self.twice, self.lead, self.at)))
            del _CUT[:-2]

    @classmethod
    def open(cls, path):
        p = Path(path)
        b = p.read_bytes()
        sniff(b, p.name)
        if b[:2] == b"AC" or b[:22] == b"AutoCAD Binary DXF\r\n\x1a\x00" or b"\nENTITIES" not in b.replace(b"\r", b""):
            b = as_text(p)
        D = cls(mend(b), str(p))
        if any(u.sec == "ENTITIES" and ":" in u.key and u.kind not in ("SECTION", "ENDSEC") for u in D.units):
            D = cls(
                written(numbered(b)), str(p)
            )  # 物件沒有編號的（很舊的 R12、有些程式匯出的）：當場編好，讀圖、比對、改圖看到的才是同一套
        return D

    def top(self):
        """用過最大的編號。"""
        return max((int(h, 16) for h in self.ids), default=0)

    def sealed(self):
        """檔頭「下一個可用的編號」要比用過的都大，不然誰接著加東西都會撞號。太小就改成對的，其他不動。"""
        m = SEED.search(self.data, 0, 400_000)
        return (
            self.data[: m.start(1)] + b"%X" % (self.top() + 1) + self.data[m.end(1) :]
            if m and int(m[1], 16) <= self.top()
            else self.data
        )

    @property
    def codec(self):
        """2007 以後是 UTF-8，以前看檔頭寫的字碼（繁體中文是 950）。"""
        if not hasattr(self, "_codec"):
            v = re.search(rb"\$ACADVER\s+1\s+AC(\d+)", self.data[:4000])
            p = re.search(rb"\$DWGCODEPAGE\s+3\s+(?:ANSI_|DOS)?(\w+)", self.data[:9000])
            self._codec = (
                "utf-8"
                if v and int(v[1]) >= 1021 or utf8(self.data)
                else f"cp{p[1].decode()}"
                if p and p[1].isdigit()
                else "cp1252"
            )
        return self._codec

    def text(self, b):
        return spell(b.decode(self.codec, "surrogateescape"))

    def name_of(self, u):
        """這一筆的名稱（代碼 2）：圖層名、圖塊名、插入的是哪個圖塊。"""
        m = hit(NAME, self.data, u.a, u.b)
        return self.text(m[1].strip()) if m else ""

    def raw(self, i):
        u = self.units[i if isinstance(i, int) else self.at[i]]
        return self.data[u.a : u.b]

    def tags(self, i):
        """那一筆的 [(代碼, 內容)]。"""
        L = self.text(self.raw(i)).replace("\r\n", "\n").split("\n")
        return [(int(k), v) for k, v in zip(L[::2], L[1::2])]

    def objects(self):
        return [
            i
            for i, u in enumerate(self.units)
            if u.sec == "ENTITIES"
            and u.kind not in ("SECTION", "ENDSEC")
            or u.sec == "BLOCKS"
            and u.kind not in ("SECTION", "ENDSEC", "BLOCK", "ENDBLK")
        ]

    # ---- 圖塊的用法 ----
    def _blocks(self):
        """{圖塊名: 那一段的筆號}、{圖塊名: 裡面又用到誰}、{圖塊的編號: 名稱}。"""
        if not hasattr(self, "_b"):
            span, uses, low = {}, defaultdict(set), {}
            h = {}
            for i, u in enumerate(self.units):
                if u.sec == "BLOCKS" and u.home != "BLOCKS":
                    low.setdefault(u.home.lower(), u.home)
                    span.setdefault(u.home, []).append(i)
                elif u.kind == "BLOCK_RECORD" and (n := self.name_of(u)):
                    h[u.key] = n
            self._b = span, uses, h, low
            for k, I in span.items():
                for i in I:
                    uses[k] |= self.needs(i)
        return self._b

    def xref_names(self):
        """外部參照的圖塊名。"""
        if not hasattr(self, "_x"):
            self._x = {
                u.home
                for u in self.units
                if u.kind == "BLOCK" and (m := hit(CODE(70), self.data, u.a, u.b)) and int(m[1]) & 12
            }
        return self._x

    def xref_paths(self):
        """外部參照的檔名（圖裡寫的那個）：{圖塊名: 路徑}。"""
        return {
            u.home: self.text(m[1].strip())
            for u in self.units
            if u.kind == "BLOCK" and u.home in self.xref_names() and (m := hit(CODE(1), self.data, u.a, u.b))
        }

    def needs(self, i):
        """這一筆用到哪些圖塊：插入的、標註畫面用的、引線箭頭。"""
        u = self.units[i]
        span, _, h, low = self._b if hasattr(self, "_b") else self._blocks()
        if u.kind in ("INSERT", "DIMENSION", "ACAD_TABLE", "ARC_DIMENSION", "LARGE_RADIAL_DIMENSION"):
            return {low[n] for m in hits(NAME, self.data, u.a, u.b) if (n := self.text(m[1].strip()).lower()) in low}
        if u.kind == "MULTILEADER":
            return {
                n
                for m in hits(POINTER, self.data, u.a, u.b)
                if (n := h.get(m[1].strip().decode("ascii", "replace").upper().lstrip("0"))) in span
            }
        return set()

    def closure(self, names):
        span, uses, _, _ = self._blocks()
        out, todo = set(), list(names)
        while todo:
            n = todo.pop()
            if n not in out and n in span:
                out.add(n)
                todo += uses[n]
        return out

    # ---- 挑幾筆做成小檔 ----
    def pick(self, keys, inside=(), shells=False):
        """只留 keys 這些物件，加上它們用到的圖塊。inside 是另外整塊要帶的圖塊名；shells 是每個圖塊都留著，沒挑到的留空殼。回傳 DXF 的位元組。
        keys 裡有圖塊裡面的物件時，那個圖塊只留被挑到的。"""
        want = set(keys)
        U = self.units
        span, _, h, low = self._blocks()
        mine = [self.at[k] for k in want if k in self.at]
        full = self.closure(set().union(set(inside), *(self.needs(i) for i in mine)))
        part = {U[i].home for i in mine if U[i].sec == "BLOCKS"} - full
        keep = full | part | {n for n in span if shells or n.upper().startswith(("*MODEL_SPACE", "*PAPER_SPACE", "_"))}
        out = [self.lead]
        for i, u in enumerate(U):
            if u.sec == "ENTITIES":
                ok = u.kind in ("SECTION", "ENDSEC") or u.key in want
            elif u.sec == "BLOCKS" and u.home != "BLOCKS":
                ok = u.home in full or u.home in keep and (u.kind in ("BLOCK", "ENDBLK") or u.key in want)
            elif u.kind == "BLOCK_RECORD":
                ok = h.get(u.key) in keep
            else:
                ok = True
            if ok:
                out.append(self.data[u.a : u.b])
        return b"".join(out)

    def doc(self, keys, inside=()):
        """挑出來的小檔，直接用 ezdxf 讀好。"""
        return parse(self.pick(keys, inside))

    def split(self, keys, parts):
        """把物件分成差不多重的幾份，好同時讀。重的先分。"""
        load = [(0, k, []) for k in range(max(1, parts))]
        span, _, _, _ = self._blocks()
        size = {n: sum(self.units[i].b - self.units[i].a for i in I) for n, I in span.items()}
        import heapq

        for k in sorted(keys, key=lambda k: -(self.units[self.at[k]].b - self.units[self.at[k]].a)):
            i = self.at[k]
            w = self.units[i].b - self.units[i].a + sum(size[n] for n in self.closure(self.needs(i)))
            s, j, L = heapq.heappop(load)
            L.append(k)
            heapq.heappush(load, (s + w, j, L))
        return [L for _, _, L in load if L]

    # ---- 改幾筆 ----
    def patch(self, swap=None, drop=(), add=()):
        """swap：{編號: 新的原文}；drop：要刪的編號；add：[(加在哪個編號後面, 原文)]，找不到就加在那一段最後，寫成 ("ENTITIES", 原文) 或 ("圖塊名", 原文)。"""
        swap = swap or {}
        drop = set(drop)
        after = defaultdict(list)
        tail = defaultdict(list)
        for where, b in add:
            (after if where in self.at else tail)[where].append(b)
        out = [self.lead]
        for u in self.units:
            if u.kind in ("ENDSEC", "ENDBLK", "ENDTAB"):
                out += tail.pop(u.sec if u.kind == "ENDSEC" else u.home, [])
            if u.key not in drop:
                out.append(swap.get(u.key, self.data[u.a : u.b]))
            out += after.get(u.key, [])
        if tail:
            raise KeyError(f"找不到要加進去的地方：{list(tail)}")
        return b"".join(out)


def sound(b):
    """照規矩讀，讀不進去就是檔壞了，會丟出錯誤。要寫出去的檔都要過這一關。"""
    import ezdxf

    d = Dxf.__new__(Dxf)
    d.data = b
    return ezdxf.read(io.StringIO(spell(b.decode(d.codec, "surrogateescape").replace("\r\n", "\n"))))


def parse(b):
    """位元組 → ezdxf 的圖。別人存壞的檔也盡量救。"""
    import ezdxf
    from ezdxf import recover

    b = mend(b)
    try:
        return sound(b)
    except (ezdxf.DXFError, ValueError):
        if utf8(b):  # 它只看檔頭猜字碼，檔頭沒寫的會變亂碼
            b = re.sub(
                r"[^\x00-\x7f]",
                lambda m: f"\\U+{ord(m[0]):04X}" if ord(m[0]) < 65536 else "?",
                b.decode("utf-8", "replace"),
            ).encode()
        return recover.read(io.BytesIO(b))[0]


def as_text(p):
    """DWG、二進位或太舊的 DXF，先變成一般的 DXF。"""
    import tempfile
    from handoff_check import read

    b = p.read_bytes()
    if b[:2] == b"AC":
        import dwg

        return dwg.text(b, p.name)
    with tempfile.TemporaryDirectory() as t:
        q = Path(t, "a.dxf")
        d = read(p)
        d.dxfversion = "R2018"
        d.saveas(q)
        return q.read_bytes()


def _call(q):
    import importlib

    mod, name, job = q
    return getattr(importlib.import_module(mod), name)(job)


_LOCK, _HID = threading.Lock(), []


def spread(fn, jobs, least=2, most=99):
    """同時跑好幾件，結果照原來的順序。fn 要是 tools/ 裡某一支的函式。工作太少就直接跑，省得開程序。
    Mac 和 Windows 開新程序時，會把呼叫的那支程式從頭再跑一次；改圖的程式被重跑就是改兩次，所以先把它藏起來。"""
    import os, sys
    from concurrent.futures import ProcessPoolExecutor
    from concurrent.futures.process import BrokenProcessPool

    if len(jobs) < least or most < 2:
        return [fn(j) for j in jobs]
    main = sys.modules["__main__"]
    with _LOCK:  # 好幾條執行緒同時開程序時，第一個藏、最後一個放回來
        if not _HID:
            _HID.append((main, main.__dict__.pop("__file__", None), main.__dict__.get("__spec__")))
            main.__spec__ = None
        _HID.append(1)
        mod = fn.__module__ if fn.__module__ != "__main__" else Path(_HID[0][1]).stem
    try:
        with ProcessPoolExecutor(min(len(jobs), most, max(2, (os.cpu_count() or 4) - 3))) as p:
            return list(p.map(_call, [(mod, fn.__name__, j) for j in jobs]))
    except BrokenProcessPool:  # 記憶體不夠時，系統會終止其中一個。不要整個當掉，自己重做一次
        print("電腦忙不過來（多半是記憶體不夠），改成一件一件做，會慢一點", file=sys.stderr)
        return [fn(j) for j in jobs]
    finally:
        with _LOCK:
            _HID.pop()
            if len(_HID) == 1:
                m, file, m.__spec__ = _HID.pop()
                if file is not None:
                    m.__file__ = file
