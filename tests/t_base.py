"""讀底圖、清圖、外部參照、碰撞檢查。用第 4 題的虛構底圖考：單位寫錯、三張圖擺一起、地下室在另一張、掉了外部參照。"""

import importlib.util, io, sys, tempfile, time, unicodedata
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R / "tools"))
import ezdxf, numpy as np
import tidy  # noqa: F401  暫存的東西跑完自己收
import base_clean, base_map, clash_check, domain, xrefs
from flat import flat

spec = importlib.util.spec_from_file_location("mk", R / "cases/04_site_drainage/make_input.py")
mk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mk)
ok = n = 0


def t(name, got, why=""):
    global ok, n
    n += 1
    ok += bool(got)
    print("OK " if got else "錯 ", name, "" if got else str(why)[:300])


with tempfile.TemporaryDirectory() as T:
    T = Path(T)
    mk.arch().saveas(T / "base_arch.dxf")
    mk.survey().saveas(T / "base_survey.dxf")
    before = {f: (T / f"{f}.dxf").read_bytes() for f in ("base_arch", "base_survey")}
    with redirect_stdout(io.StringIO()):
        A, ua, pa = base_map.main(T / "base_arch.dxf", T / "a", 1)
        S, us, ps = base_map.main(T / "base_survey.dxf", T / "s")
    a, s = {r[0]: r[7] for r in A}, {r[0]: r[7] for r in S}
    ta, ts = ((T / k / "底圖說明.md").read_text(encoding="utf-8") for k in "as")
    (T / "壞.dxf").write_text("0\nSECTION\n", encoding="utf-8")
    for f in ("沒這個檔.dwg", "壞.dxf"):
        try:
            base_map.main(T / f, T / "空的")
            t(f"{f}：讀不到要停下來", False)
        except (Exception, SystemExit) as e:
            t(f"{f}：讀不到就停，不留下空的資料夾", not (T / "空的").exists(), e)
    t("檔頭寫公釐，看得出是公分", ua == 5 and "跟檔案寫的不一樣" in ta, ua)
    t("測量圖是公尺，坐標像二度分帶", us == 6 and "像二度分帶坐標" in ts, us)
    t(
        "三張圖切得開，圖名對",
        [x[3][:1] for x in pa] == [["一層平面圖兼配置圖"], ["地下一層平面圖"], ["A-A 剖面圖"]],
        [x[3] for x in pa],
    )
    t("沒有圖框的測量圖是一整塊", len(ps) == 1, len(ps))
    q = ezdxf.new("R2018")  # 配置圖：外牆是長方形、軸線穿出去、旁邊有花台，外面圍一圈地界
    q.units = 6
    w = q.modelspace()
    box = lambda a, b, c, d: w.add_lwpolyline([(a, b), (c, b), (c, d), (a, d)], close=True)
    box(0, 0, 80, 60)
    box(12, 14, 46, 34)
    box(60, 20, 63, 36)
    [w.add_line((12 + 8.5 * i, 8), (12 + 8.5 * i, 40)) for i in range(5)]
    [w.add_circle((61.5, 21 + i / 2), 0.4) for i in range(28)]
    [w.add_line((14 + i, 16), (14 + i, 32)) for i in range(30)]
    all_ = lambda B: np.concatenate([B.lines(l) for l in B.seg])
    many = lambda: base_map.sheets(all_(flat(q, w)), [])[0]
    t("外牆、花台不當成圖框，整張是一塊", len(many()) == 1, [(a.round(), b.round()) for _, a, b, *_ in many()])
    [box(200 + 50 * i, 0, 242 + 50 * i, 29.7) for i in range(3)]  # 旁邊再排三張有圖框的
    [w.add_line((203 + 50 * i + j, 5), (203 + 50 * i + j, 25)) for i in range(3) for j in range(35)]
    t("真的圖框照樣切得開", len(many()) == 4, [(a.round(), b.round()) for _, a, b, *_ in many()])
    box(195, -5, 347, 35)
    t("把一排圖包起來的長框不算一張", len(many()) == 4, [(a.round(), b.round()) for _, a, b, *_ in many()])
    X = lambda L: [[float(v) for v in (*a, *b)] for _, a, b, *_ in L]
    B = lambda *L: np.array(L, float)
    one = [(90, np.array([0.0, 0]), np.array([100.0, 80]), [], True)]
    t(
        "圖名寫在圖框下面、標題在上面，都算這張圖的",
        X(base_map.grow(one, B([30, -12, 70, -8], [10, 84, 60, 90]))) == [[0, -12, 100, 90]],
        X(base_map.grow(one, B([30, -12, 70, -8], [10, 84, 60, 90]))),
    )
    t("離很遠的不算", X(base_map.grow(one, B([30, -300, 70, -290]))) == [[0, 0, 100, 80]])
    a3 = [(90, np.array([0.0, 0]), np.array([420.0, 297]), [], True)]
    t("框像一張紙的，紙外面的字不收", X(base_map.grow(a3, B([30, -12, 70, -8]))) == [[0, 0, 420, 297]])
    two = [
        (90, np.array([0.0, 0]), np.array([100.0, 80]), [], True),
        (90, np.array([110.0, 0]), np.array([210.0, 80]), [], True),
    ]
    g = X(base_map.grow(two, B([30, -9, 70, -5], [140, -9, 180, -5], [102, 30, 125, 34])))
    t("兩張圖各收各的圖名，不會疊到隔壁", g[0][1] == g[1][1] == -9 and g[0][2] <= g[1][0], g)
    want = {
        "地界線": "地界",
        "建築線": "建築線",
        "A-WALL": "建物、牆、柱",
        "A-COL": "建物、牆、柱",
        "B1-WALL": "地下室、開挖範圍",
        "E-EQUIP": "其他管線、人孔",
        "P-RD": "排水",
        "車道": "道路、車道",
        "TREE": "喬木",
    }
    t("建築圖的圖層認得對", all(a[k] == v for k, v in want.items()), {k: a[k] for k in want if a[k] != want[k]})
    want = {
        "地籍線": "地界",
        "95117_小水溝": "排水",
        "96924_雨水下水道人孔": "排水",
        "96230_瓦斯管": "其他管線、人孔",
        "自來水管": "其他管線、人孔",
        "98120_獨立標高點": "等高線、高程",
        "93110_永久性房屋": "建物、牆、柱",
    }
    t("測量圖的圖層認得對", all(s[k] == v for k, v in want.items()), {k: s[k] for k in want if s[k] != want[k]})
    G = lambda l: base_map.guess(l, [], base_map.Counter(LINE=9))[0]
    q = [c for c, n in domain.load().codes[0][2].items() if unicodedata.normalize("NFC", n) != n]
    t(
        "官方編碼表沒有「看起來一樣」的怪字",
        not q and G("9420906") == G("人" + chr(0xFA08) + "道") == "道路、車道",
        (q[:5], G("9420906")),
    )
    want = {
        "9510107": "排水",
        "9690204": "排水",
        "9690205_污水下水道人孔": "排水",
        "9150200": "地界",
        "9310600": "建物、牆、柱",
        "9610100": "其他管線、人孔",
        "9510302": "河川、水體",
        "95111": "河川、水體",
        "9440304": "其他（路堤）",
    }
    t(
        "臺北市現行的 7 碼認得；河川、護岸自成一類，路堤不算",
        all(G(k) == v for k, v in want.items()),
        {k: G(k) for k in want if G(k) != want[k]},
    )
    t(
        "剖面圖裡的高程基準挑得出來，樓層換算對",
        all(x in ta for x in ("高程基準：GL ±0 = EL. 24.05", "第 3 塊圖", "1FL EL. 24.35", "B1FL EL. 20.55")),
        [x for x in ta.splitlines() if "GL" in x],
    )
    q = [("L", 0, 0, 1, x) for x in ("1FL +30", "GL ±0")]
    t(
        "只有相對高程就寫要問；兩個基準不一樣也要問",
        "要問" in base_map.datum(q, [], 0.01)
        and "好幾個"
        in base_map.datum(q + [("L", 0, 0, 1, "GL±0=EL.24.05"), ("L", 0, 0, 1, "GL±0.00 = 24.50")], [], 0.01),
    )
    g = next(x for x in base_map._D.grids if x.get("said"))
    say = lambda *k: base_map.system([("L", 0, 0, 1, x) for x in k], g)
    t(
        "測量圖寫了坐標系統和高程基準就照抄；沒寫、寫了兩種才問",
        "圖上寫 TWD97" in ts
        and "圖上寫 TWVD2001" in ts
        and "分不出" not in ts
        and all("要問" in x for x in say("平面圖"))
        and "要問是哪一個" in say("坐標：TWD 97", "舊圖 TWD67")[0],
        ([x for x in ts.splitlines() if "TW" in x], say("平面圖"), say("坐標：TWD 97", "舊圖 TWD67")),
    )
    t("看不懂的寫不知道，不亂猜", a["LAYER7"] == "不知道")
    t("掉了的外部參照有列出來", "TITLE-A1" in ta and "沒有一起給" in ta)
    t("提醒地下室畫在另一塊圖", "地下室畫在第 2 塊圖" in ta and "-9,000.0" in ta)
    t("少的東西寫要問", "**沒找到，要問**" in ta and "| 圍牆、擋土牆 | **沒找到" in ta)

    r = base_clean.clean(T / "base_arch.dxf", T / "a/圖層對照.csv", T / "arch.dxf", 5, 1)
    d = ezdxf.readfile(T / "arch.dxf")
    L = {e.dxf.layer for e in d.modelspace()}
    t("清圖只留第 1 塊，線一條不差", not r[5] and r[1] < r[0] * 0.6 and "B1-WALL" not in L, r)
    t("清完的單位改對了", d.header["$INSUNITS"] == 5)
    t(
        "家具收起來，牆和樹還在（溝會不會傷到樹，要有人看）",
        d.layers.get("A-FURN").is_frozen()
        and not any(d.layers.get(l).is_frozen() for l in ("A-WALL", "TREE"))
        and {"A-WALL", "TREE"} <= L,
    )
    t("看不懂的圖層有留著、有列出來", "Defpoints" in r[3] or "LAYER7" not in L, r[3])
    b = base_clean.clean(T / "base_arch.dxf", T / "a/圖層對照.csv", T / "b1.dxf", 5, 2)
    t(
        "地下室那一塊也清得出來",
        not b[5] and "B1-WALL" in {e.dxf.layer for e in ezdxf.readfile(T / "b1.dxf").modelspace()},
        b,
    )
    base_clean.clean(T / "base_survey.dxf", T / "s/圖層對照.csv", T / "survey.dxf", 6)
    t("原檔沒有動", all((T / f"{f}.dxf").read_bytes() == v for f, v in before.items()))

    pairs = [(*mk.world(*p), 112 + q[0], 215 + q[1]) for p, q in zip(mk.P, mk.P)]
    ins, rot, gap, k = base_clean.fit(pairs, 1)
    t("共同點算得出角度和位置", abs(rot + mk.ANG) < 1e-6 and gap.max() < 1e-6 and abs(k - 1) < 1e-9, (rot, gap))
    bad = [(*mk.world(*p), 112 + q[0], 215 + q[1]) for p, q in zip(mk.P, mk.P[:2] + [mk.P3A, mk.P[3]])]
    t("有一個角點差 30 公分，看得出來", 0.1 < base_clean.fit(bad, 1)[2].max() < 0.3, base_clean.fit(bad, 1)[2])

    o = base_clean.odd_one(bad, 1)
    t("說得出是第 3 點差 30 公分", o and o[0] == 2 and abs(o[1] - 0.3) < 1e-6, o)
    t("對得起來就不說話", base_clean.odd_one(pairs, 1) is None)
    base_clean.clean(T / "base_arch.dxf", T / "a/圖層對照.csv", T / "x.dxf", 5, 1, ("TREE",))
    t("指定要看的圖層不會被收起來", not ezdxf.readfile(T / "x.dxf").layers.get("TREE").is_frozen())
    base_clean.clean(T / "base_arch.dxf", T / "a/圖層對照.csv", T / "x.dxf", 5, 2, (), ("B1-WALL",))
    t("只留指定的圖層", {e.dxf.layer for e in ezdxf.readfile(T / "x.dxf").modelspace()} == {"B1-WALL"})

    def host(line, name="out.dxf", ref="arch.dwg"):
        h = ezdxf.new("R2018", units=6)
        h.layers.add("C-DRAN")
        h.modelspace().add_lwpolyline([(112 + x, 215 + y) for x, y in line], dxfattribs={"layer": "C-DRAN"})
        if ref:
            xrefs.attach(h, "BASE", ref, scale=0.01)
            xrefs.attach(h, "B1", "b1.dwg", insert=(-90, 0), scale=0.01)
        h.saveas(T / name)
        return T / name

    M = {r[0]: r[7] for r in A}
    f = lambda line: clash_check.check(host(line), M)
    x = f([(1.2, 40), (1.2, 1.2), (50, 1.2)])
    t("沿西側的溝撞到變壓器，抓得到", any("E-EQUIP" in b for b in x[0]) and len(x[0]) == 1, x[0])
    q = [q for q in x[1] if "喬木" in q]
    t("壓到樹冠：不算撞到，但要有人決定移樹還是繞開", len(q) == 1 and "1 處" in q[0] and "繞開" in q[0], x[1])
    x = clash_check.check(host([(1.2, 40), (1.2, 1.2), (50, 1.2)]))
    t("沒有圖層對照表也抓得到：圖層名稱看不出來，就看上面寫的「變壓器」", any("E-EQUIP" in b for b in x[0]), x[:2])
    x = f([(4.2, 40), (4.2, 1.2), (50, 1.2)])
    t("讓開就不報", not x[0] and not any("喬木" in q for q in x[1]), x[:2])
    x = f([(5, 20), (20, 20)])
    t("溝穿過地下室和一樓，兩個都抓到", any("B1-WALL" in b for b in x[0]) and any("A-WALL" in b for b in x[0]), x[0])
    x = f([(30, 11), (40, 11)])
    t("整段在地下室上面、沒碰到牆線，也抓得到", any("B1-WALL" in b and "裡面" in b for b in x[0]), x[0])
    x = f([(4.2, 5), (-3, 5), (-3, 20), (4.2, 20)])
    t("跑出地界抓得到", any("跨過地界 2 處" in b for b in x[0]), x[0])
    d = ezdxf.readfile(T / "survey.dxf")
    d.modelspace().add_line(mk.world(10, -5), mk.world(10, 45), dxfattribs={"layer": "9510302_護岸"})
    d.modelspace().add_line(mk.world(12, -5), mk.world(12, 45), dxfattribs={"layer": "草地"})
    d.modelspace().add_line(mk.world(13, -5), mk.world(13, 45), dxfattribs={"layer": "ZZ9"})
    d.modelspace().add_line(mk.world(90, -5), mk.world(90, 45), dxfattribs={"layer": "ZZ8"})
    d.saveas(T / "river.dxf")
    (T / "river.dwg").touch()
    h = ezdxf.new("R2018", units=6)
    h.modelspace().add_line(mk.world(5, 20), mk.world(15, 20), dxfattribs={"layer": "C-DRAN"})
    xrefs.attach(h, "R", "river.dwg")
    h.saveas(T / "r.dxf")
    x = clash_check.check(T / "r.dxf")
    t("溝碰到護岸會說要確認，不當成撞到", any("護岸" in q for q in x[1]) and not any("護岸" in q for q in x[0]), x[:2])
    t("從草地底下過，不吭聲", not any("草地" in q for q in (*x[0], *x[1])), x[:2])
    q = [q for q in x[1] if "看不出是什麼" in q]
    t("看不出是什麼的圖層：有交叉的會講，沒碰到的不講", len(q) == 1 and "ZZ9" in q[0] and "ZZ8" not in q[0], x[1])
    d = ezdxf.readfile(host([(1, 1), (2, 2)]))
    lost = xrefs.load(d, T / "out.dxf")
    B = flat(d, d.modelspace())
    P = B.lines(next(l for l in B.seg if l.endswith("地界線")))
    t(
        "掛 DWG，自己會找旁邊的 DXF，位置和比例對",
        not lost and np.allclose(P.reshape(-1, 2).min(0), (112, 215), atol=1e-6),
        (lost, P[:1]),
    )
    d = ezdxf.readfile(host([(1, 1), (2, 2)], ref="gone.dwg"))
    t("外部參照不見了會說", xrefs.load(d, T / "out.dxf") == [("BASE", "gone.dwg")])
    import preview, handoff_check
    from PIL import Image

    def page(ref):
        f = host([(4.2, 40), (4.2, 1.2), (50, 1.2)], f"host_{ref[:4]}.dxf", ref)
        d = ezdxf.readfile(f)
        l = d.paperspace("Layout1")
        l.page_setup((420, 297), margins=(0, 0, 0, 0), units="mm")
        l.add_viewport(center=(210, 148), size=(400, 280), view_center_point=(142, 236), view_height=84)
        d.saveas(f)
        with redirect_stderr(io.StringIO()) as o:
            im = preview.render(f, T / ref[:4], 60)[0]
        return (np.asarray(Image.open(im).convert("L")) < 200).sum(), o.getvalue(), handoff_check.check(f)["xrefs"]

    x, y = page("arch.dwg"), page("gone.dwg")
    t("轉圖看得到底圖；底圖不見了會說", x[0] > 1.5 * y[0] and "讀不到" in y[1] and not x[1], (x[:2], y[:2]))
    t(
        "交接檢查會說外部參照找不到",
        not any("讀不到" in q for q in x[2]) and any("讀不到" in q for q in y[2]),
        (x[2], y[2]),
    )
    try:
        xrefs.attach(ezdxf.new(), "X", "a.dxf")
        t("不准掛 DXF", False)
    except ValueError:
        t("不准掛 DXF（AutoCAD 看不到）", True)
# 一個檔排了四十張很滿的圖，一共四十幾萬條線：以前一條一條跟每一張比，要好幾十秒
K = np.arange(11000)
one = np.c_[K % 110 * 0.38, K // 110 * 0.29, K % 110 * 0.38 + 0.38, K // 110 * 0.29]
E = np.concatenate([one + (130 * i, 0) * 2 for i in range(40)])
t0 = time.time()
q, far, lost = base_map.sheets(E, [])
t0 = time.time() - t0
t("四十張很滿的圖擠在一個檔，也切得很快", len(q) == 40 and not lost and t0 < 6, (len(q), far, lost, round(t0, 1)))
# 一個檔並排好幾張圖。大小可以差十倍，以前比整體矮很多的那幾張會不見，而且不會說
rect = lambda a, b, c, d: [(a, b, c, b), (c, b, c, d), (c, d, a, d), (a, d, a, b)]


def sheet(x, y, k, no, half=False):
    """一張 A3：紙邊、圖框線、圖簽、裡面三十條斜線。k 是放大幾倍；half 的紙邊和圖框線只畫一半，認不出是框。"""
    L = rect(0, 0, 420, 297) + rect(10, 10, 410, 287)
    L = [(a, b, (a + c) / 2, (b + d) / 2) for a, b, c, d in L] if half else L
    L += [(300, 40, 410, 40), (300, 10, 300, 40)] + [(20 + 8 * i, 60, 40 + 8 * i, 200) for i in range(30)]
    T = [
        (305, 30, 3, "Judul"),
        (305, 20, 3, "Tanggal"),
        (305, 12, 3, "Lembar"),
        (360, 12, 5, no),
        (60, 230, 3, "a wall"),
    ]
    return np.array(L, float) * k + (x, y, x, y), [("0", u * k + x, v * k + y, h * k, t, "") for u, v, h, t in T]


def pile(*S):
    return np.concatenate([e for e, _ in S]), [q for _, t in S for q in t]


full = lambda P: sum(f for *_, f in base_map.sheets(*P)[0])
left = lambda P: base_map.unseen([(q[1], q[2], q[4]) for q in P[1]], base_map.sheets(*P)[0])
P = pile(*[sheet(450 * (i % 8), 330 * (i // 8), 1, f"S-{i}") for i in range(64)])
t("8 列 8 行 64 張，張張認得到", (full(P), left(P)) == (64, []), (full(P), left(P)))
at, row = 0, []
for i, k in enumerate((20, 10, 7.5, 4, 4, 2.5, 1, 2.5)):
    row.append(sheet(at, 0, k, f"S-{i}"))
    at += 450 * k
t(
    "大小差二十倍的八張排一排，都認得到",
    (full(pile(*row)), left(pile(*row))) == (8, []),
    (full(pile(*row)), left(pile(*row))),
)
P = pile(*row, sheet(0, 7000, 4, "S-9", half=True), sheet(1720, 7000, 4, "S-10", half=True))
t("圖框畫得不完整，認不出來，要說還有兩張", full(P) == 8 and sum(n for _, n in left(P)) == 2, (full(P), left(P)))
E, W = sheet(0, 0, 100, "A-1")  # 一張平面圖，框裡有表格、床和一格一格的窗，長寬也像紙
extra = rect(5000, 8000, 9240, 11000) + [(5000, 8000 + 300 * i, 9240, 8000 + 300 * i) for i in range(1, 10)]
extra += [(5000 + 424 * i, 8000, 5000 + 424 * i, 11000) for i in range(1, 10)] + rect(12000, 8000, 14100, 9500)
extra += [(12100 + 60 * i, 8100, 12100 + 60 * i, 9400) for i in range(25)]
rows = [("0", 5050, 8050 + 300 * i, 200, "W1", "") for i in range(10)]
t("框裡的表格和家具不算圖框", full((np.r_[E, np.array(extra, float)], W + rows)) == 1)
out = (np.r_[np.array(extra, float), [(0, 0, 60000, 0), (0, 0, 0, 40000)]], rows)
t("沒有圖框的圖，表格和家具也不會變成圖框", full(out) == 0, full(out))
own = [(0, 7000, 1680, 8188), (1720, 7000, 3400, 8188)]
for what, own, n_auto in (
    ("漏掉的那兩張自己框，其他八張照樣自己找", own, 8),
    ("切錯的那一張自己框，就換成寫的那一個", [*own, (0, 0, 8400, 4000)], 7),
):
    got = base_map.sheets(*P, told=own)[0]
    mine = sorted((*a, *b) for _, a, b, _, f in got if f == 2)
    more = base_map.unseen([(q[1], q[2], q[4]) for q in P[1]], got)
    t(what, mine == sorted(own) and sum(f == 1 for *_, f in got) == n_auto and not more, (mine, len(got), more))
d = ezdxf.new()
d.blocks.new("B").add_text("國國國國", height=1).set_placement((0, 0))
d.modelspace().add_blockref("B", (10, 10), dxfattribs={"rotation": 90, "xscale": 2, "yscale": 2})
q = flat(d, d.modelspace()).box
t("圖塊裡的字：外框的中心和方向跟著轉、跟著放大", len(q) == 1 and np.allclose(q[0][1:], (9, 15.6, 0, 5.6, -1, 0)), q)
print(f"{ok}/{n}")
sys.exit(ok != n)
