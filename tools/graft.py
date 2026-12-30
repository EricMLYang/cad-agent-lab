"""改圖存檔：這次沒動到的，一個位元組都不變。
ezdxf 存檔是整份重寫，有些東西寫不回原樣：3D 實體整個不見、引線少幾個設定、自己多加幾個預設物件。這裡把沒動到的全部換回原檔的原文。
怎麼知道是不是這次動的：同樣的東西不改、只讀進來再寫一次，也會變成那樣，就是 ezdxf 寫的，不是這次改的。"""

import re, sys, tempfile
from bisect import bisect_right
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dim_fix  # noqa: F401  存檔的 DIMRND 都寫 0，之後在同一個程式裡畫標註就會取成整數
import dxf_diff as dd
from records import LINKS, Bad, Dxf, paired, parse, remap, spread

KEY = lambda v: v.decode("ascii", "replace").upper().lstrip("0")
VAR = re.compile(rb"(?m)^[ \t]*9[ \t]*\r?\n(\$\w+)[ \t]*\r?$")
CLOCK = {  # 每次存檔都會變的，不是誰改的
    b"$HANDSEED",
    b"$TDCREATE",
    b"$TDUCREATE",
    b"$TDUPDATE",
    b"$TDUUPDATE",
    b"$TDINDWG",
    b"$TDUSRTIMER",
    b"$LASTSAVEDBY",
    b"$FINGERPRINTGUID",
    b"$VERSIONGUID",
}
WHEN = re.compile(rb"\d{4}-\d\d-\d\dT[\d:.+-]+")
SOLID = {"3DSOLID", "BODY", "REGION", "SURFACE", "EXTRUDEDSURFACE", "LOFTEDSURFACE", "REVOLVEDSURFACE", "SWEPTSURFACE"}
OWN = {5, 105, 1005}


def alike(A, B, keys):
    """這幾個編號，在兩份圖裡看起來一樣的。"""
    keys = [k for k in keys if k in A.at and k in B.at]
    eq = {k for k in keys if A.raw(k) == B.raw(k)}
    rest = [k for k in keys if k not in eq]
    if rest:
        eq |= {
            k
            for r in spread(dd._pair, [(A.pick(K), B.pick(K), K) for K in dd.jobs(A, rest)])
            for k, v in r.items()
            if not v[0]
        }
    return eq


def again(d, keys):
    """這幾個物件不改，只讀進來再寫出去：看 ezdxf 自己會把什麼寫得不一樣、寫不出來、多加什麼。"""
    with tempfile.TemporaryDirectory() as t:
        parse(d.pick(keys, shells=True)).saveas(Path(t, "a.dxf"))
        return Dxf(crlf(Path(t, "a.dxf").read_bytes(), d))


def crlf(b, like):
    """換行跟原檔一樣，兩個方向都要換：原檔是 AutoCAD 存的（CRLF），或是 Mac、別的程式寫的（LF）。"""
    want, have = (b"\r\n" in x[:400] for x in (like.data, b))
    return b if want == have else b.replace(b"\n", b"\r\n") if want else b.replace(b"\r\n", b"\n")


def points(raw):
    """這一筆寫到的所有編號，自己的和指到別人的。"""
    out = set()
    remap(raw, lambda c, v: out.add(KEY(v)) if c in LINKS else None)
    return out - {"", "0"}


def own(raw):
    """這一筆自己的編號，包括它的頂點、屬性。"""
    out = set()
    remap(raw, lambda c, v: out.add(KEY(v)) if c in (5, 105) else None)
    return out


def bare(raw):
    """拿掉編號和時間，看是不是同一個東西。"""
    return WHEN.sub(b"", remap(raw, lambda c, v: b"" if c in LINKS else None))


def pairs(raw):
    """[(代碼, 值)]，不管排版、不管先後：同樣的東西會得到一樣的結果。"""
    L = raw.replace(b"\r", b"").split(b"\n")
    out = []
    for c, v in zip(L[::2], L[1::2]):
        v = v.strip()
        try:
            v = KEY(v) if int(c) in LINKS else float(v)
        except ValueError:
            pass
        out.append((int(c), str(v)))
    return sorted(out)


def header(a, b, base, fresh):
    """檔頭：這次沒改的設定用原文。"""

    def cut(raw):
        M = list(VAR.finditer(raw))
        ends = [m.start() for m in M[1:]] + [len(raw)]
        return raw[: M[0].start()] if M else raw, {m[1]: raw[m.start() : e] for m, e in zip(M, ends)}

    (lead, A), (_, B), (_, C) = (cut(d.raw("SECTION:HEADER")) for d in (a, b, base))
    mine = [k for k in B if k not in CLOCK and (k not in C or fresh(B[k]) != fresh(C[k]))]
    kept = b"".join(B[k] if k in mine else v for k, v in A.items())
    return lead + kept + b"".join(B[k] for k in mine if k not in A)


def section(d, name):
    """一整段在檔案裡的位置；沒有這一段是 None。"""
    i = d.at.get(f"SECTION:{name}")
    return None if i is None else (d.units[i].a, next(u.b for u in d.units[i:] if u.kind == "ENDSEC"))


def forget(d, dead):
    """刪掉的東西，別人身上可能還記著它的編號：上下順序表、關聯的填充、群組、反應器。一起拿掉，不然 CAD 檢查會說檔案有錯。回傳位元組。"""
    dead = {k for k in dead if k and k not in d.ids}
    starts, hit, L = [u.a for u in d.units], set(), [k.encode() for k in dead]
    for i in range(0, len(L), 1000):
        rx = (
            rb"(?mi)^[ \t]*(?:3[2-6]\d|39\d|48[01])[ \t]*\r?\n[ \t]*0*(?:"
            + b"|".join(L[i : i + 1000])
            + rb")[ \t]*\r?$"
        )
        hit |= {bisect_right(starts, m.start()) - 1 for m in re.finditer(rx, d.data)}
    return d.patch({d.units[i].key: _forget(d.units[i].kind, d.raw(i), dead) for i in hit}) if hit else d.data


def _forget(kind, raw, dead):
    L = raw.split(b"\n")
    P = [[int(L[j]), L[j], L[j + 1]] for j in range(0, len(L) - 1, 2)]
    val = lambda p, v: [p[0], p[1], v + b"\r" * p[2].endswith(b"\r")]
    gone = lambda p: p[0] in LINKS - OWN and KEY(p[2].strip()) in dead
    out, react, paths, left, j = [], False, 0, 0, 0
    while j < len(P):
        p, v = P[j], P[j][2].strip()
        j += 1
        if p[0] == 102:
            react = v.startswith(b"{ACAD_REACTORS")
            if v == b"}" and out and out[-1][2].strip() == b"{ACAD_REACTORS":
                out.pop()  # 裡面全部拿掉了，空的也不要
                continue
        if kind == "HATCH" and p[0] == 97:  # 97 是後面有幾個邊界物件
            n = int(v)
            K = [q for q in P[j : j + n] if not gone(q)]
            out += [val(p, b"%d" % len(K)), *K]
            j, paths, left = j + n, paths + 1, left + len(K)
        elif not gone(p):
            out.append(p)
        elif kind == "SORTENTSTABLE":
            j += 1  # 後面那個 5 是它的順序，一起拿掉
        elif not react and kind != "GROUP":
            out.append(val(p, b"0"))  # 其他的寫成「沒有」，AutoCAD 自己存檔也是這樣
    if kind == "HATCH" and paths and not left:  # 邊界都不在了，就不再是關聯的填充
        i = next((i for i, p in enumerate(out) if p[0] == 71), None)
        if i is not None:
            out[i] = val(out[i], b"0")
    return b"\n".join([x for p in out for x in p[1:]] + L[len(L) // 2 * 2 :])


def save(src, doc):
    """doc 是把 src（Dxf）讀進來改過的圖。回傳要存的位元組。"""

    def alive(k):
        e = doc.entitydb.get(k)
        return e is not None and e.is_alive and e.dxf.get("owner") is not None

    here = {u.key for i in src.objects() for u in [src.units[i]] if alive(u.key)}
    with tempfile.TemporaryDirectory() as t:
        doc.saveas(Path(t, "a.dxf"))
        return graft(src, Path(t, "a.dxf").read_bytes(), here.__contains__)


def graft(old, new, alive=lambda k: False):
    """new 是 ezdxf 重寫過的整份檔，回傳要存的位元組：這次改的用 new，其他全部是 old 的原文。
    alive(編號)：那個物件在記憶體裡還在不在。還在，寫出來卻沒有，是 ezdxf 寫不出來，不是這次刪的。"""
    a, b = old if isinstance(old, Dxf) else Dxf(old), new if isinstance(new, Dxf) else Dxf(new)
    v = lambda d: re.search(rb"\$ACADVER\s+1\s+(\w+)", d.data[:4000])
    if not v(a) or not v(b) or v(a)[1] != v(b)[1]:
        return b.data  # 版本不同，原文不能混
    if (s := a.sealed()) is not a.data:
        a = Dxf(s)
    if (s := crlf(b.data, a)) is not b.data:
        b = Dxf(s)
    c = dd.compare(a, b)
    lost = {k for k in c["deleted"] if alive(k)}
    dead = {h for k in c["deleted"] if k not in lost for h in own(a.raw(k))}
    base = again(a, [*c["changed"], *lost])

    # ① 物件
    calm = {*c["rewritten"], *alike(base, b, c["changed"])}
    keep = {k for k in calm if a.units[a.at[k]].home == b.units[b.at[k]].home and a.needs(a.at[k]) == b.needs(b.at[k])}
    pics = {n for k in keep if a.units[a.at[k]].kind.endswith("DIMENSION") for n in a.needs(a.at[k])}
    ends = ("BLOCK", "ENDBLK")
    keep |= {u.key for u in a.units if u.sec == "BLOCKS" and u.home in pics and u.kind not in ends and u.key in b.at}
    mine = [k for k in (*c["changed"], *c["added"]) if k not in keep]
    touched = [(b if k in b.at else a) for k in (*mine, *c["deleted"]) if k not in lost]
    touched = [d.units[d.at[k]] for d, k in zip(touched, (k for k in (*mine, *c["deleted"]) if k not in lost))]

    # ② 圖層、樣式、圖塊的頭尾和其他設定。新給的編號兩次不一定一樣，不比；「圖塊裡有屬性」是存檔時算的，也不比
    fresh = lambda raw: WHEN.sub(b"", remap(raw, lambda c, v: b"*" if c in LINKS and KEY(v) not in a.ids else None))
    flag = lambda raw: remap(raw, lambda c, v: b"%d" % (int(v) & ~2) if c == 70 else None)
    busy = {u.home for u in touched}
    look = lambda d, u: flag(fresh(d.raw(u.key))) if u.kind == "BLOCK" and u.home not in busy else fresh(d.raw(u.key))
    here = b.ids | dead | {h for k in lost for h in own(a.raw(k))}
    skip = ("SECTION", "ENDSEC", "ENDTAB")
    extra = Counter(bare(base.raw(u.key)) for u in base.units if u.sec in ("TABLES", "OBJECTS") and u.key not in a.at)
    calm, made = set(), set()  # made 是 ezdxf 自己多加的
    for u in b.units:
        if not (u.sec in ("TABLES", "OBJECTS") and u.kind not in skip or u.kind in ends):
            continue
        if u.key in a.at:
            same = u.key in base.at and look(b, u) == look(base, u) or pairs(b.raw(u.key)) == pairs(a.raw(u.key))
            whole = ":" in u.key or points(a.raw(u.key)) & a.ids <= here  # 指到的東西都還在，才能用原文
            calm.add(u.key) if same and whole else mine.append(u.key)
        elif extra[k := bare(b.raw(u.key))]:
            extra[k] -= 1
            made.add(u.key)
        else:
            mine.append(u.key)
    want = set()  # 多加的裡面，這次改的東西真的用到的
    if made:
        words = {x.strip() for k in mine for x in b.raw(k).split(b"\n")}
        name = lambda k: b.name_of(b.units[b.at[k]]).encode(b.codec, "replace")
        link = {k: points(b.raw(k)) & made for k in (*made, *calm)}
        want = {h for k in mine for h in points(b.raw(k)) & made}
        want |= {k for k in made if b.units[b.at[k]].sec == "TABLES" and name(k) in words}
        while more := {h for k, L in link.items() if k in want or k in calm and L & want for h in L} - want:
            want |= more
        calm = {k for k in calm if not link[k] & want}

    # ③ 拼起來
    swap = {k: a.raw(k) for k in keep | calm}
    if all("SECTION:HEADER" in d.at for d in (a, b, base)):
        swap["SECTION:HEADER"] = header(a, b, base, fresh)
    back, last = [], {}
    for u in a.units:  # ezdxf 寫不出來的放回原本的上下順序：接在同一個地方、前面那個還在的東西後面
        if u.key in lost and (where := last.get((u.sec, u.home), f"SECTION:{u.sec}")) in b.at:
            back.append((where, a.raw(u.key)))
        elif u.key in b.at and u.kind not in ("ENDBLK", "ENDSEC"):
            last[(u.sec, u.home)] = u.key
    gone = made - want
    for u in b.units:  # 原檔沒有的表（VPORT、APPID）整張拿掉，結尾也要一起；裡面有這次用到的才留
        if u.kind == "TABLE" and u.key in gone:
            full = any(
                x.sec == "TABLES" and x.home == u.home and x.kind not in ("TABLE", "ENDTAB") and x.key not in gone
                for x in b.units
            )
            (gone.discard if full else gone.add)(u.key if full else f"ENDTAB:{u.home}")
    out = Dxf(b.patch(swap, drop=gone, add=back))
    kinds = lambda d: [bare(d.raw(i)) for i, u in enumerate(d.units) if u.kind == "CLASS"]
    whole = ["CLASSES"] if not want and kinds(b) == kinds(base) else []
    whole += ["ACDSDATA"] if not SOLID & {u.kind for u in touched} else []  # 3D 實體的內容
    for n in whole:
        if (p := section(a, n)) and (q := section(out, n) or (out.units[-1].a,) * 2):
            out = Dxf(out.data[: q[0]] + a.data[slice(*p)] + out.data[q[1] :])
    out = Dxf(forget(out, dead))
    if not paired(out.data):
        raise Bad("寫出來的檔代碼和值對不上，沒有存。這是工具的錯，請回報")
    if new := out.twice - a.twice:
        raise Bad(f"寫出來的檔有 {len(new)} 個編號重複（{'、'.join(sorted(new)[:5])}），沒有存。這是工具的錯，請回報")
    return out.sealed()
