"""大檔只改幾個物件時，不用整份讀進來：把點名的物件挑成小檔，在小檔上改，再把改到的放回原檔。
107 MB 的圖改一個字，從 75 秒變成十幾秒。小檔做不到的（加新東西、整份找、改圖層）就丟出 Whole，改用原本整份讀的做法，結果一樣。"""

import ast, re

import graft
from records import Dxf

SOLO = ("LEADER", "MULTILEADER", "SPLINE")  # 拉伸看的是控制點和箭頭，可能在看得到的範圍外面，全部帶著


class Whole(Exception):
    """這次不能只讀幾個，要整份讀。"""


def plan(text, path):
    """看改圖的程式點名了哪些物件：{編號}。說不準就是 None。"""
    calls, tags, boxes = {"swap", "drop", "obj", "remeasure"}, set(), []
    for n in ast.walk(ast.parse(text)):
        if isinstance(n, ast.Name) and n.id in ("doc", "msp", "ezdxf") or isinstance(n, (ast.Import, ast.ImportFrom)):
            return None
        if isinstance(n, ast.Attribute) and n.attr in ("doc", "entitydb", "get_layout"):
            return None
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            tags |= set(re.findall(r"#([0-9A-Fa-f]+(?:\.\d+)?)", n.value))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            a = n.args[0] if n.args else None
            if n.func.id in calls and isinstance(a, ast.Constant) and isinstance(a.value, str):
                tags |= {t.lstrip("#") for t in re.split(r"[,、\s]+", a.value.strip()) if t}
            if n.func.id == "stretch":
                try:
                    v = ast.literal_eval(a)
                    b = [float(x) for x in (re.split(r"[,、\s]+", v.strip()) if isinstance(v, str) else v)]
                    boxes.append((min(b[0], b[2]), min(b[1], b[3]), max(b[0], b[2]), max(b[1], b[3])))
                except (ValueError, TypeError, IndexError):
                    return None
    K = {t.upper() for t in tags if "." not in t}
    if boxes or any("." in t for t in tags):
        from read import Lost, Reader

        R = Reader(path)
        try:
            K |= {R.tagged(t)[0]["sub"] for t in tags if "." in t}
        except Lost:
            return None
        if boxes:  # 確定在框外的才不帶：索引沒有外框的（藏起來的、別的軟體的）也要帶著，拉伸的時候才會一個不漏
            far = None
            for x0, y0, x1, y1 in boxes:
                q = f"parent is null and ref is null and (space != 'Model' or (x0 > ? or x1 < ? or y0 > ? or y1 < ?) and (x > ? or x < ? or y > ? or y < ?) and kind not like '%DIMENSION' and kind not in {SOLO})"
                L = {h for (h,) in R.I.db.execute(f"select handle from obj where {q}", (x1, x0, y1, y0) * 2)}
                far = L if far is None else far & L
            src = Dxf.open(path)
            K |= {u.key for u in src.units if u.sec == "ENTITIES" and u.kind not in ("SECTION", "ENDSEC")} - far
    return K if 0 < len(K) <= 5000 else None


def take(src, K):
    """挑出來的小檔。新加的東西編號從原檔用過的後面開始，放回去才不會撞。"""
    if not all(k in src.at and src.units[src.at[k]].sec in ("ENTITIES", "BLOCKS") for k in K):
        raise Whole("沒有這個編號，或不是畫在圖上的東西")
    small = Dxf(src.pick(K))
    from records import parse

    doc = parse(small.sealed())
    doc.entitydb.handles.reset(f"{src.top() + 1:X}")
    return small, doc


def put(src, small, doc):
    """改過的小檔 → 原檔只換掉改到的那幾個，其他一個位元組都不動。
    圖層、樣式、群組這些不看：這種改法本來就動不到，小檔裡會變，是因為它指到的東西沒有帶進來。"""
    new = Dxf(graft.save(small, doc))
    draw = lambda u: u.sec in ("ENTITIES", "BLOCKS") and u.kind not in ("SECTION", "ENDSEC")
    mark = lambda u: re.match(r"\*D\d", u.home, re.I)  # 標註自己的圖塊，放它的線和字
    gone = [u for u in small.units if u.key not in new.at]
    dead = {u.key for u in gone if draw(u)}
    if any(u.sec == "BLOCKS" and u.kind in ("BLOCK", "ENDBLK") and not mark(u) for u in gone):
        raise Whole("刪到圖塊")
    while more := {
        u.key for u in gone if u.key not in dead and any(u.key in graft.points(small.raw(k)) for k in dead)
    }:  # 刪掉的東西自己帶的資料、標註的圖塊登記
        dead |= more
    swap, add, last = {}, [], {}
    have = {u.home.lower() for u in src.units if u.kind == "BLOCK"}
    for i, u in enumerate(new.units):
        k, raw = u.key, new.raw(i)
        if k not in small.at:  # 可以加的：標註重畫的線和字，放回它自己那個圖塊；原檔沒有的箭頭圖塊
            if u.kind == "BLOCK_RECORD" and new.name_of(u).lower() not in have:
                add.append(("BLOCK_RECORD", raw))
                continue
            if u.sec == "BLOCKS" and u.home.lower() not in have and u.kind != "SECTION":
                add.append(("BLOCKS", raw))
                continue
            if not draw(u) or not mark(u) or (u.sec, u.home) not in last:
                raise Whole(f"多了 {u.sec} {u.kind} {u.home}")
            add.append((u.home, raw))
            continue
        last[(u.sec, u.home)] = k
        if draw(u) and raw != small.raw(k):
            swap[k] = raw
    out = Dxf(src.patch(swap, dead, add))
    if dead:
        out = Dxf(graft.forget(out, {h for k in dead for h in graft.own(small.raw(k))}))
    if out.twice - src.twice:
        raise Whole("編號重複")
    return out.sealed()
