"""最低標準：規定要多少，寫在領域包的 [[limit]]；這裡拿放水從圖上算出來的量去比。工具裡沒有任何規定的數字。

    [[limit]]
    name = "最小滯洪量"
    test = "體積 >= 0.045 * 基地面積"     左邊是圖上的量，右邊是規定。可以用 + - * /、max、min、「A if 溝寬 <= 0.6 else B」
    when = "基地面積 > 300"              程式看得出來的條件，不合就不用比
    say = "滯洪量至少每平方公尺 0.045 m³"   算式太長、直接印看不懂的時候寫
    given = "基地在都市計畫區內"          程式看不出來的條件。圖上或需求找得到 sign 的字，就當作是；找不到就請人確認
    sign = '都市計畫|使用分區'
    pick = "0.2～1 公頃的新建建築"        好幾條路選一條的，寫同一個 pick，用 road 分開；走得通一條就好
    road = "提出流管制計畫書"
    fail = "入滲可以扣抵，最多 10%"        不夠的時候還能怎麼辦。寫了就不直接判不合，請人確認
    least = 0.9                          就算用了 fail，最少也要到規定的幾成。連這個都不到才判不合

量的名字：基地面積（m²）、體積（m³，孔口底到滿水位）、放流量（cms，滿水位時）、洪峰（cms），和每條溝的 最快流速、最慢流速、水深、出水高、溝寬。"""

import ast, operator, re

UNIT = {
    "基地面積": ("m²", 1),
    "體積": ("m³", 1),
    "放流量": ("cms", 4),
    "洪峰": ("cms", 4),
    "最快流速": ("m/s", 2),
    "最慢流速": ("m/s", 2),
    "水深": ("m", 2),
    "出水高": ("m", 2),
    "溝寬": ("m", 2),
}
DITCH = {"最快流速", "最慢流速", "水深", "出水高", "溝寬"}  # 每條溝各比一次的
TALK = {  # 圖上哪一條說明算是講過這件事
    "體積": ["滯洪", "體積", "貯集", "貯留", "容量"],
    "放流量": ["放流", "排放", "孔口", "出流"],
    "最快流速": ["流速"],
    "最慢流速": ["流速"],
    "出水高": ["出水高"],
}
DO = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
VS = {ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Lt: operator.lt, ast.LtE: operator.le}


class Short(Exception):
    """圖上沒有這個量。"""


def value(text, V):
    """算式 → 數字或對不對。只認數字、量的名字和加減乘除，別人給的包塞不進程式。"""

    def go(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return n.value
        if isinstance(n, ast.Name):
            if V.get(n.id) is None:
                raise Short(n.id)
            return V[n.id]
        if isinstance(n, ast.BinOp) and type(n.op) in DO:
            return DO[type(n.op)](go(n.left), go(n.right))
        if isinstance(n, ast.Compare) and all(type(o) in VS for o in n.ops):
            L = [go(x) for x in (n.left, *n.comparators)]
            return all(VS[type(o)](a, b) for o, a, b in zip(n.ops, L, L[1:]))
        if isinstance(n, ast.BoolOp):
            return (all if isinstance(n.op, ast.And) else any)(go(x) for x in n.values)
        if isinstance(n, ast.IfExp):
            return go(n.body) if go(n.test) else go(n.orelse)
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("max", "min") and not n.keywords:
            return {"max": max, "min": min}[n.func.id](*map(go, n.args))
        raise ValueError(f"看不懂「{text}」")

    try:
        return go(ast.parse(text.strip(), mode="eval").body)
    except SyntaxError:
        raise ValueError(f"看不懂「{text}」") from None


def names(text):
    return {n.id for n in ast.walk(ast.parse(text.strip(), mode="eval")) if isinstance(n, ast.Name)} - {"max", "min"}


def split(test):
    """「體積 >= 0.045 * 基地面積」→ (體積, >=, 0.045 * 基地面積)"""
    m = re.fullmatch(r"\s*(\S+)\s*(>=|<=)\s*(.+)", test)
    if not m:
        raise ValueError(f"「{test}」要寫成「量 >= 算式」或「量 <= 算式」")
    return m[1], m[2], m[3]


def show(k, v):
    u, n = UNIT[k]
    return f"{v:,.{n}f} {u}"


def spell(text, V):
    """算式代進數字，給人看：0.045×2,520.5。有條件的只寫用到的那一邊。"""

    def go(n):
        if isinstance(n, ast.Name):
            return show(n.id, V[n.id]).split()[0]
        if isinstance(n, ast.BinOp):
            return go(n.left) + {ast.Add: "＋", ast.Sub: "－", ast.Mult: "×", ast.Div: "/"}[type(n.op)] + go(n.right)
        if isinstance(n, ast.IfExp):
            return go(n.body if value(ast.unparse(n.test), V) else n.orelse)
        if isinstance(n, ast.Call):
            return f"{'、'.join(map(go, n.args))} 取{'大' if n.func.id == 'max' else '小'}的"
        return ast.unparse(n)

    return go(ast.parse(text.strip(), mode="eval").body)


def weigh(L, V):
    """[[limit]] 一條一條比。V 是圖上的量。回傳 [{…原來的, k, want, have, ok, gap, calc}]，和少了哪些量才沒有比的 {量: [名字]}。條件不合的不回傳。"""
    out, miss = [], {}
    for x in L:
        k, op, rhs = split(x["test"])
        try:
            if x.get("when") and not value(x["when"], V):
                continue
            want, have = value(rhs, V), value(k, V)
        except Short as e:
            miss.setdefault(str(e), []).append(x["name"])
            continue
        ok = have >= want * 0.9995 if op == ">=" else have <= want * 1.0005
        out.append(
            {
                **x,
                "k": k,
                "op": op,
                "want": want,
                "have": have,
                "ok": ok,
                "gap": abs(want - have),
                "calc": f"{spell(rhs, V)}＝{show(k, want)}" if names(rhs) else "",
            }
        )
    return out, miss


def rule(r):
    """規定寫成中文：體積至少 0.045×基地面積"""
    if r.get("say"):
        return r["say"]
    k, op, rhs = split(r["test"])
    return (
        f"{k}{'至少' if op == '>=' else '最多'} {re.sub(r'\s*([*/])\s*', lambda m: '×' if m[1] == '*' else '/', rhs)}"
    )


def line(r, have=True):
    """一條比完的，寫成一句。have=False 不講圖上是多少。"""
    side, less = ("至少", "少") if r["op"] == ">=" else ("最多", "多")
    end = "，夠" if r["ok"] and r["op"] == ">=" else "" if r["ok"] else f"，{less} {show(r['k'], r['gap'])}"
    return f"{side} {show(r['k'], r['want'])}{f'，圖上 {show(r["k"], r["have"])}' if have else ''}{end}"


def faults(p):
    """領域包的 [[limit]] 寫得對不對。"""
    out = []
    for x in p.get("limit", []):
        n = x.get("name", "？")
        out += [f"最低標準「{n}」少了 {k}" for k in ("name", "test", "source", "at") if not x.get(k)]
        try:
            k, _, rhs = split(x.get("test", ""))
            bad = ({k} | names(rhs) | (names(x["when"]) if x.get("when") else set())) - set(UNIT)
            out += (
                [f"最低標準「{n}」用了程式沒有算的量：{'、'.join(sorted(bad))}。有的是：{'、'.join(UNIT)}"]
                if bad
                else []
            )
            every = dict.fromkeys(UNIT, 1.0)
            [value(t, every) for t in (rhs, x.get("when")) if t]
        except (ValueError, SyntaxError) as e:
            out.append(f"最低標準「{n}」：{e}")
        if bool(x.get("pick")) != bool(x.get("road")):
            out.append(f"最低標準「{n}」的 pick 和 road 要一起寫")
        if "least" in x and not (x.get("fail") and isinstance(x["least"], (int, float)) and 0 < x["least"] < 1):
            out.append(f"最低標準「{n}」的 least 要是 0 到 1 的數字，也要寫 fail")
        if x.get("sign") and not x.get("given"):
            out.append(f"最低標準「{n}」有 sign 沒有 given，不知道是在找什麼條件")
    return out
