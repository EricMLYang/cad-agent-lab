"""放水：水理算得對不對（跟書上的閉合公式比）、讀到的數字跟需求一不一樣、沒算的有沒有說沒算、跟水無關的圖會不會吵。
設計錯抓不抓得到在 t_design.py，別家的寫法讀不讀得到在 t_words.py。"""

import json, math, os, re, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp())
os.environ.setdefault("CAD_CACHE", str(T / "cache"))
sys.path.insert(0, str(R / "tools"))
import ezdxf, pour

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


near = lambda a, b, e=0.005: a is not None and abs(a - b) <= e * abs(b)

# ---- 水理：跟閉合公式比 ----
S = pour.Rect(2.0)
y = pour.normal(6.5, 0.0025, S, 0.015)
say(near(2 * y * (2 * y / (2 + 2 * y)) ** (2 / 3) * 0.05 / 0.015, 6.5), "正常水深代回曼寧公式，流量一樣", y)
yc = pour.critical(6.5, S)
say(near(yc, (3.25**2 / 9.81) ** (1 / 3)), "矩形溝的臨界水深 (q²/g)^(1/3)", yc)
c = pour.Pipe(0.3)
say(near(c(0.3)[0], math.pi * 0.09 / 4) and near(c(0.15)[0], math.pi * 0.09 / 8), "圓管全滿、半滿的面積")
yp = pour.critical(0.03, c)
say(near(0.03**2 * c(yp)[2] / (9.81 * c(yp)[0] ** 3), 1, 0.01), "圓管的臨界水深：福祿數是 1", yp)
X = [(i * 40.0, 10 - i * 40.0 * 0.0025) for i in range(41)]
Y = pour.march(X, 6.5, S, 0.015, X[-1][1] + y)
say(all(near(a, y, 0.01) for a in Y), "下游剛好是正常水深：整條都是正常水深", Y[:3])
Y = pour.march(X, 6.5, S, 0.015, X[-1][1] + 2.5)
E = [a + pour.head(6.5, S, a) + z for a, (_, z) in zip(Y, X)]
f = [(pour.slope(6.5, S, 0.015, a) + pour.slope(6.5, S, 0.015, b)) / 2 * 40 for a, b in zip(Y, Y[1:])]
say(
    all(Y[i] <= Y[i + 1] + 1e-6 for i in range(40)) and near(Y[0], y, 0.02) and near(E[0] - E[-1], sum(f), 0.01),
    "下游頂高：往上游一路降回正常水深，能量差剛好是摩擦損失",
    (Y[0], y, E[0] - E[-1], sum(f)),
)
steep = [(i * 2.0, 5 - i * 0.06) for i in range(31)]
Y = pour.march(steep, 1.0, pour.Rect(1.0), 0.015, None)
yn = pour.normal(1.0, 0.03, pour.Rect(1.0), 0.015)
say(
    near(Y[-1], yn, 0.02) and yn < pour.critical(1.0, pour.Rect(1.0)),
    "陡坡：從臨界水深加速到正常水深，是急流",
    (Y[-1], yn),
)
Z = steep[-1][1]
Y = pour.march(steep, 1.0, pour.Rect(1.0), 0.015, Z + 0.9)
j = next(i for i in range(30) if Y[i] < 0.467 <= Y[i + 1] or Y[i + 1] - Y[i] > 0.1)
M = lambda v: 1 / (9.81 * v) + v * v / 2
say(
    Y[j] < 0.467 < Y[j + 1] and near(M(Y[j]), M(Y[j + 1]), 0.12),
    "急流撞上高的下游水位：中間有水躍，前後動量接近",
    (j, Y[j], Y[j + 1]),
)

# ---- 真的圖：讀到的跟需求一樣，算的跟手算一樣 ----
f4 = R / "cases/04_site_drainage/opus56/output.dxf"
W = pour.Water(f4, need=pour.beside(f4))
p = W.pool
want = {
    "bed": 21.35,
    "full": 22.60,
    "crest": 22.60,
    "wide": 2.4,
    "roof": 22.85,
    "d": 0.12,
    "sill": 21.35,
    "need": 82,
    "allow": 0.036,
}
say(all(near(p[k], v, 1e-6) for k, v in want.items()), "基地排水的池子：九個數字跟需求一樣", {k: p[k] for k in want})
say(
    [l["name"] for l in W.ups] == ["甲線", "乙線"] and W.tail == 21.30 and W.pipe["d"] == 0.3 and not W.clash,
    "兩條溝、放流管、外水位都認得，沒有互相矛盾的數字",
    ([l["name"] for l in W.lines], W.tail, W.clash),
)
t = pour.trial(f4, W=W)
F = {(c["key"], x["k"]): x for c in t.scenes for x in c["facts"]}
V = p["area"] * 1.25
say(
    near(float(re.search(r"裝得下 ([\d.]+)", F["池滿", "體積"]["say"])[1]), V, 0.001),
    "體積＝面積×深",
    (F["池滿", "體積"]["say"], V),
)
q = float(re.search(r"放出去 ([\d.]+)", F["池滿", "放流量"]["say"])[1])
free = W.C * math.pi * 0.0036 * math.sqrt(2 * 9.81 * (1.25 - 0.06))
say(free * 0.9 < q <= free + 1e-4, "孔口流量不超過自由出流的 C·A·√(2gh)", (q, free))
W2 = pour.Water(f4, need=pour.beside(f4))
F2 = pour.trial(f4, {"放流管徑": 0.8, "外水位": 20.5, "放流管起點底": 20.9, "放流管末端底": 20.8}, W2).F
a = W2.C * math.pi * 0.0036
hr = 2 * p["area"] / (a * math.sqrt(2 * 9.81)) * (math.sqrt(1.25 - 0.06) - math.sqrt(0.25 - 0.06)) / 3600
say(
    near(F2.hours(22.60, 21.60, 20.5), hr, 0.003),
    "出口暢通時，從 22.60 放到 21.60 的時間跟積分公式一樣",
    (F2.hours(22.60, 21.60, 20.5), hr),
)
now = pour.trial(f4).F
say(
    now.hours(22.60, 21.60, 21.30) > hr * 1.05 and now.hours(21.45, 21.38, 21.30) > 0.3,
    "外面有水頂著就放得比較慢；最後幾公分孔口沒有滿，也比較慢",
    (now.hours(22.60, 21.60, 21.30), now.hours(21.45, 21.38, 21.30)),
)

# ---- 沒算的要說沒算，不能打勾 ----
d = ezdxf.readfile(f4)


def swap(a, b, name, only=None):
    """圖上的字 a 全部換成 b，存一份新的。"""
    D = ezdxf.readfile(f4)
    n = 0
    for e in D.entitydb.values():
        k = e.dxftype()
        if k == "MTEXT" and a in e.text:
            e.text, n = e.text.replace(a, b), n + 1
        elif k in ("TEXT", "ATTRIB") and a in e.dxf.text:
            e.dxf.text, n = e.dxf.text.replace(a, b), n + 1
        elif k == "MULTILEADER" and e.context.mtext and a in e.context.mtext.default_content:
            e.context.mtext.default_content, n = e.context.mtext.default_content.replace(a, b), n + 1
    assert n, f"圖上沒有「{a}」"
    (T / name).mkdir()
    D.saveas(T / name / "圖.dxf")
    return T / name / "圖.dxf"


g = swap("孔口", "開口", "無孔口")
t = pour.trial(g)
K = {x["k"] for c in t.scenes for x in c["facts"]}
skip = " ".join(q for c in t.scenes for q in c["skip"])
say(
    not K & {"放得乾", "放不乾", "塞住", "外水位", "放乾", "放流量"} and "這五件都沒有算" in skip,
    "孔口讀不到：放得乾、塞住、倒灌都不能打勾，要說沒有算",
    (K, skip),
)
say("體積" in K and "需要 82 m³" in str(t.scenes), "夠不夠裝不用孔口也算得出來，照樣算", K)
o = pour.say(t)
say("開口 φ12 cm" in o and "[pour.same]" in o and '"孔口直徑"' in o, "列出圖上認不出來的字，和該補哪一行", o[-600:])
(T / "無孔口/case.toml").write_text('name = "測試"\n\n[pour.same]\n"孔口" = ["開口"]\n', encoding="utf-8")
t = pour.trial(g)
say(t.F.ok and t.W.pool["d"] == 0.12, "照它說的補一行，就讀得到了", t.W.lack)

g = swap("87.5", "105.0", "體積寫錯")
F = [x for c in pour.trial(g).scenes for x in c["facts"] if x["k"] == "寫的體積"]
say(
    len(F) == 1 and "105" in F[0]["say"] and "差 17" in F[0]["say"] and F[0]["ok"] is not True,
    "圖上寫的體積跟面積、高程對不起來，會講",
    F,
)
say(not [x for c in pour.trial(f4).scenes for x in c["facts"] if x["k"] == "寫的體積"], "寫 87.5、算出來 87.6，不吵")

# 圖上有沒有講到：要寫到同一個數字才算，不然一句不相干的話會把嚴重的事蓋掉
bad = pour.trial(f4, {"堰長": 0.1}, pour.Water(f4, need=pour.beside(f4)))
X = [x for c in bad.scenes for x in c["facts"] if x["ok"] is False]
say(
    X and all(not x["told"] for x in X),
    "改壞以後的毛病，不會被圖上別的話當成「已經寫了」",
    [(x["k"], x["told"]) for x in X],
)

# ---- 只寫一頭高程和坡度的管 ----
W = pour.Water(f4, need=pour.beside(f4))
z = W.pipe["z1"]
del W.parts["放流管末端底"]
W.sort_out()
say(
    W.pipe and near(W.pipe["z1"], z, 0.0005) and "放流管末端底" in W.made,
    "放流管只寫起點高程和坡度：末端算得出來，會講是算的",
    (W.pipe, W.made),
)

# ---- 跟水無關的 ----
H = [pour.report(pour.trial(f)) for f in sorted((R / "cases").glob("01*/*/output.dxf"))]
d = ezdxf.new()
[
    d.modelspace().add_text(t, height=1, dxfattribs={"insert": (0, 3 * i)})
    for i, t in enumerate(("N=2763121.000", "E=305123.456", "GL±0=EL.24.05", "柱 D=60cm", "一樓平面圖"))
]
(T / "建築").mkdir()
d.saveas(T / "建築/圖.dxf")
H.append(pour.report(pour.trial(T / "建築/圖.dxf")))
say(len(H) > 2 and all(q == ([], {}) for q in H), "建築平面圖，有坐標、有 GL±0 的也一樣：不放水，也不說話", H)
d.modelspace().add_text("排水溝標準斷面圖", height=1, dxfattribs={"insert": (0, 30)})
d.saveas(T / "建築/溝.dxf")
q = pour.report(pour.trial(T / "建築/溝.dxf"))[1]
say("沒有跑" in q.get("why", "") and "縱斷面" in q.get("dry", ""), "只有斷面圖的排水圖：說放水沒有跑、缺什麼", q)
d = ezdxf.new()
d.modelspace().add_text("滯洪池 池底 EL.21.35", height=1)
(T / "只有池底").mkdir()
d.saveas(T / "只有池底/圖.dxf")
L, more = pour.report(pour.trial(T / "只有池底/圖.dxf"))
say(not L and "有效面積" in more["dry"], "只讀得到一個數字：說沒有跑、缺什麼，不問「水是這樣走的嗎」", (L, more))

# ---- 指令 ----
run = lambda *a: subprocess.run(
    [sys.executable, str(R / "cad.py"), "pour", str(f4), *a], capture_output=True, text=True, cwd=T
)
P = run("--try", "孔口直徑=0.20", "池底=21.23")
say(
    P.returncode == 1 and "超過允許的 0.036 cms" in P.stdout and "積 12 cm 的水" in P.stdout,
    "--try 一次換兩個數字，兩個都有用到",
    P.stdout[:500],
)
P = run("--try", "孔口=0.20")
say(P.returncode == 2 and "看不懂" in P.stderr and "孔口直徑" in P.stderr, "名字打錯會說有哪些可以用", P.stderr)
J = json.loads(run("--json").stdout)
say(J["ran"] and len(J["scenes"]) == 6 and all(c["facts"] for c in J["scenes"]), "--json 讀得回來，六種情況都有結果")
# 一件都沒算，不能回 0：2027-01-01、02 兩次在 Windows 都遇到，照結束碼判斷的人會以為水走得過去
none = lambda *a: subprocess.run(
    [sys.executable, str(R / "cad.py"), "pour", str(T / "只有池底/圖.dxf"), *a], capture_output=True, text=True, cwd=T
)
P, J = none(), none("--json")
J = J.returncode, json.loads(J.stdout)
say(
    P.returncode == J[0] == 1
    and "放水沒有跑" in P.stdout
    and J[1]["ran"] is False
    and "有效面積" in J[1]["why"]
    and run().returncode == 0,
    "缺資料沒有算：結束碼 1，--json 也說沒有跑、為什麼；有算而且都過的還是 0",
    (P.returncode, J, run().returncode),
)

# ---- 給網頁的那一包：網頁自己再算一次，要拿來對答案的值都在 ----
v = pour.view(pour.trial(f4))
say(v["test"] and v["way"] == "甲線、乙線 → 滯洪池 → 放流管" and len(v["scenes"]) == 6, "審圖頁要的資料齊全", list(v))
say(len(json.dumps(v)) < 90_000, "放水的資料不到 90 KB", len(json.dumps(v)))
print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
