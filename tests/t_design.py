"""設計本身錯了，放水抓不抓得到：把畫圖程式和需求一起改錯，整套重畫，圖和需求完全一致，只有水過不去。
沒有放水以前，交接、數字、碰撞三種檢查對這些題都講不出錯在哪，因為圖上沒有任何地方互相矛盾。
**錯是我們自己埋的，圖也是自己畫的**，抓得到不代表別家的圖也抓得到。新 1～新 10 是先寫好答案才跑的，第一次抓到 9 題；其餘 15 題拿來改過程式。"""

import json, os, re, shutil, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[1]
P = Path(tempfile.mkdtemp())
A, B, C = "04_site_drainage/opus56", "03_detention/opus56_r2", "02_channel/opus56_r2"
D, F, G, H = "03_detention/opus56", "03_detention/gpt63", "02_channel/opus56", "02_channel/gpt63"
POOL, PIPE = "BED, HWL, SOFF, CREST = 21.35, 22.60, 22.85, 22.60", "PD, PT, PIE, PI = .30, .03, 21.33, .01"
E = {  # 名字: (哪一套, 畫圖程式改哪裡, 需求改哪裡, 錯在哪, 放水該說的話)
    "底1": (
        A,
        [("BED, HWL, SOFF, CREST = 21.35,", "BED, HWL, SOFF, CREST = 21.25,")],
        [("池底 EL. 21.35", "池底 EL. 21.25"), ("孔底 EL. 21.35", "孔底 EL. 21.25")],
        "池底比放流管低 8 cm，水放不乾",
        "積",
    ),
    "底2": (
        A,
        [("CH, CW, OD, CD = 1.2, .20, .12, .6", "CH, CW, OD, CD = 1.2, .20, .15, .6")],
        [("孔口直徑 12 cm", "孔口直徑 15 cm")],
        "孔口太大，放流量超過允許",
        "超過允許",
    ),
    "底3": (
        A,
        [(POOL, "BED, HWL, SOFF, CREST = 21.35, 22.45, 22.85, 22.45")],
        [("滿水位 EL. 22.60", "滿水位 EL. 22.45"), ("溢流堰頂 EL. 22.60", "溢流堰頂 EL. 22.45")],
        "滿水位訂太低，體積不夠",
        "只裝得下",
    ),
    "底4": (
        A,
        [(PIPE, "PD, PT, PIE, PI = .30, .03, 21.50, .01")],
        [("管底 EL. 21.33", "管底 EL. 21.50")],
        "放流管比池底高 15 cm，水放不乾",
        "積",
    ),
    "底5": (
        A,
        [
            (POOL, "BED, HWL, SOFF, CREST = 21.35, 23.35, 23.60, 23.35"),
            ("CH, CW, OD, CD = 1.2, .20, .12, .6", "CH, CW, OD, CD = 1.2, .20, .11, .6"),
        ],
        [
            ("滿水位 EL. 22.60，頂版底 EL. 22.85", "滿水位 EL. 23.35，頂版底 EL. 23.60"),
            ("溢流堰頂 EL. 22.60", "溢流堰頂 EL. 23.35"),
            ("孔口直徑 12 cm", "孔口直徑 11 cm"),
        ],
        "滿水位比乙線溝頂高，池還沒滿溝就先淹出來",
        "滿出",
    ),
    "底6": (
        A,
        [(POOL, "BED, HWL, SOFF, CREST = 21.35, 22.60, 22.85, 22.80")],
        [("溢流堰頂 EL. 22.60", "溢流堰頂 EL. 22.80")],
        "溢流堰太高，塞住時水頂到頂版",
        "頂",
    ),
    "底7": (
        A,
        [("W, T, N, IMIN, QA, QB = .30,", "W, T, N, IMIN, QA, QB = .12,")],
        [("淨寬 30 cm", "淨寬 12 cm")],
        "溝太窄，尖峰流量滿出來",
        "滿出",
    ),
    "底9": (
        A,
        [
            ('"A0": (24.20, 23.80)', '"A0": (24.60, 23.80)'),
            ('"B0": (24.20, 23.80)', '"B0": (24.60, 23.80)'),
            ("最多 {(NODE['A0'][0] - GL0)*100:.0f} cm", "最多 15 cm"),  # 改了設計，說明忘了跟著改
        ],
        [("| A0 西北角 | 24.20 |", "| A0 西北角 | 24.60 |"), ("| B0 西北角 | 24.20 |", "| B0 西北角 | 24.60 |")],
        "溝頂比建物旁地面高 55 cm，雨水流不進溝",
        "比建物旁的地面高",
    ),
    "底10": (
        A,
        [("MH_IE, TWL, MAIN = 20.80, 21.30, .80", "MH_IE, TWL, MAIN = 20.80, 22.70, .80")],
        [("設計水位）：EL. 21.30", "設計水位）：EL. 22.70")],
        "外水位比滿水位高，下雨時放不出去還會倒灌",
        "外水位",
    ),
    "池1": (
        B,
        [("OD, OZ, WW, WZ = .30, 100.50", "OD, OZ, WW, WZ = .30, 100.20")],
        [("孔底 EL. 100.50 m", "孔底 EL. 100.20 m")],
        "孔口開在沉砂面以下，會被砂埋住",
        "砂",
    ),
    "池2": (
        B,
        [
            (
                "BXL, BXW, BXT, BXS, BXZ, BXTOP = 1.50, 3.60, .20, .30, 100.10, 101.30",
                "BXL, BXW, BXT, BXS, BXZ, BXTOP = 1.50, 3.60, .20, .30, 100.90, 101.90",
            )
        ],
        [],
        "出口消能井底比孔口高 40 cm，水放不出去",
        "積",
    ),
    "池3": (
        B,
        [
            (
                "ZB, SAND, DET, FREE, ZT = 100.0, .50, 1.80, .70, 103.0",
                "ZB, SAND, DET, FREE, ZT = 100.0, .50, 1.80, .05, 102.35",
            )
        ],
        [("出水高 0.70 m，池頂 EL. 103.00 m", "出水高 0.05 m，池頂 EL. 102.35 m")],
        "出水高只有 5 cm，溢流時水漫過池頂",
        "池頂",
    ),
    "池4": (
        B,
        [("OD, OZ, WW, WZ = .30, 100.50, 3.0, 102.30", "OD, OZ, WW, WZ = .30, 100.50, 0.3, 102.30")],
        [("寬 3.0 m，堰頂", "寬 0.3 m，堰頂")],
        "溢洪口太窄，塞住時水從溝滿出來",
        "滿出",
    ),
    "溝1": (
        C,
        [("Q, MANN, FB_MIN, G = 6.50", "Q, MANN, FB_MIN, G = 11.0")],
        [("設計流量 6.50 cms", "設計流量 11.00 cms")],
        "設計流量 11 cms，溝裝不下",
        "滿出",
    ),
    "溝2": (
        C,
        [("B, H, TW, TS, TPC, EPC = 2.00, 1.80,", "B, H, TW, TS, TPC, EPC = 2.00, 1.55,")],
        [("淨高 1.80 m", "淨高 1.55 m")],
        "出水高只剩 22 cm，不到規定的 30 cm",
        "至少要",
    ),
    "新1": (
        D,
        [
            ("0.20, 100.20, 101.30", "0.20, 100.80, 101.90"),
            ("(47.0, 8.8, 100.20)", "(47.0, 8.8, 100.80)"),
            ("箱底 EL. 100.20", "箱底 EL. 100.80"),
            ("消能箱頂 EL. 101.30", "消能箱頂 EL. 101.90"),
            ('溝底 EL. 100.20", (sx(0.05), 100.20)', '溝底 EL. 100.80", (sx(0.05), 100.80)'),
        ],
        [],
        "消能箱底比孔口高 30 cm，水放不乾",
        "積",
    ),
    "新2": (
        D,
        [
            ("D_ORI, W_WEIR, H_RAIL = 0.30, 3.0,", "D_ORI, W_WEIR, H_RAIL = 0.30, 0.1,"),
            ("溢洪口寬 3.0", "溢洪口寬 0.1"),
            ("溢洪口 寬 3.00", "溢洪口 寬 0.10"),
            ("EL. 102.30\\\\P寬 3.00", "EL. 102.30\\\\P寬 0.10"),
        ],
        [("寬 3.0 m，堰頂", "寬 0.1 m，堰頂")],
        "溢洪口只有 10 cm 寬，水漫過池頂",
        "池頂了",
    ),
    "新3": (
        F,
        [
            ("堰頂 102.30", "堰頂 102.95"),
            ("東牆堰頂與滯洪滿水位齊平。", "東牆堰頂比滯洪滿水位高 0.65。"),
            ("slab(X,y+.8,X+.3,y+2.3)", "slab(X,y+.8,X+.3,y+2.95)"),
            ("(X+.15,y+2.3),(X+1.6,y+3.1)", "(X+.15,y+2.95),(X+1.6,y+3.1)"),
        ],
        [("堰頂 EL. 102.30 m", "堰頂 EL. 102.95 m")],
        "堰頂太高，溢流時水漫過池頂",
        "池頂了",
    ),
    "新4": (
        F,
        [
            ("孔底 100.50", "孔底 100.20"),
            ("孔心 100.65", "孔心 100.35"),
            ("slab(X,y,X+.3,y+.5);slab(X,y+.8,", "slab(X,y,X+.3,y+.2);slab(X,y+.5,"),
            ("(X+.18,y+.77)", "(X+.18,y+.47)"),
        ],
        [("孔底 EL. 100.50 m", "孔底 EL. 100.20 m")],
        "孔口在沉砂面以下，會被砂埋住",
        "砂淤",
    ),
    "新5": (
        G,
        [("INV0, S1, S2, DROP_STA, DROP, L = 12.32,", "INV0, S1, S2, DROP_STA, DROP, L = 11.90,")],
        [("0K+000 是 EL. 12.32 m", "0K+000 是 EL. 11.90 m")],
        "終點溝底比箱涵入口低 42 cm，水流不出去",
        "42 cm",
    ),
    "新6": (
        G,
        [("B, H, TW, TS, TPC, PCX = 2.00, 1.80,", "B, H, TW, TS, TPC, PCX = 2.00, 1.20,")],
        [("淨高 1.80 m", "淨高 1.20 m")],
        "淨高只有 1.20 m，設計流量就滿出來",
        "滿出",
    ),
    "新7": (
        H,
        [("/.015/s**.5-6.5,.1,4)", "/.015/s**.5-11,.1,4)")],
        [("設計流量 6.50 cms", "設計流量 11.00 cms")],
        "設計流量 11 cms，溝裝不下",
        "滿出",
    ),
    "新8": (
        H,
        [
            ("11.52-(i-6)*.125 if j else 12.32-i*.05", "11.10-(i-6)*.125 if j else 11.90-i*.05"),
            ("Y(12.02+h),250,Y(11.52+h)", "Y(11.60+h),250,Y(11.10+h)"),
            ("[(33,12.32),(211,12.02),(268,11.52),(370,11.02)]", "[(33,11.90),(211,11.60),(268,11.10),(370,10.60)]"),
            ("Y(13.82),259", "Y(13.40),259"),
            ("Y(12.82),365,'接箱涵  /  牆頂 EL. 12.82'", "Y(12.40),365,'接箱涵  /  牆頂 EL. 12.40'"),
            ("起點  EL. 12.32", "起點  EL. 11.90"),
        ],
        [("0K+000 是 EL. 12.32 m", "0K+000 是 EL. 11.90 m")],
        "終點溝底比箱涵入口低 42 cm，水流不出去",
        "42 cm",
    ),
    "新9": (
        A,
        [(PIPE, "PD, PT, PIE, PI = .30, .03, 21.33, .08")],
        [("管底 EL. 21.33，坡度 1%", "管底 EL. 21.33，坡度 8%")],
        "放流管末端比既有人孔的管底低，接不上",
        "流不出去",
    ),
    "新10": (
        B,
        [("DW, DH, DT = .40, .40, .12", "DW, DH, DT = .12, .40, .12"), ("淨寬 40 cm、淨深", "淨寬 12 cm、淨深")],
        [("U 型溝淨寬 40 cm", "U 型溝淨寬 12 cm")],
        "截水溝只有 12 cm 寬，洪峰滿出來",
        "滿出",
    ),
}
SAME = {
    A: 0,
    B: 0,
    C: 1,
    D: 4,
    F: 6,
    G: 5,
    H: 5,
}  # 沒改的圖，放水說「圖上沒提」或寫的數字對不上的件數。多了是誤報，少了是漏報。C 那一件是可疑的測值，圖上有標


def one(k):
    """重畫一套，回傳放水說的 [(過不過, 說明)]，只算圖上沒提的。"""
    case, pat, req = E[k][:3] if k in E else (k, [], [])
    q, run = case.split("/")
    top = P / k.replace("/", "_")
    d = top / "cases" / q / run
    shutil.copytree(R / "cases" / q / "input", d.parent / "input")
    d.mkdir()
    run_ = R / "cases" / case
    [shutil.copy(f, d) for f in [run_ / "draw.py", *run_.glob("base_*.dxf"), *(d.parent / "input").glob("*.csv")]]
    for n in ("tools", "common", "domains"):
        shutil.copytree(R / n, top / n, ignore=shutil.ignore_patterns("__pycache__", "bin", "obj"))
    for f, L in ((d / "draw.py", pat), (d.parent / "input/brief.md", req)):
        s = f.read_text(encoding="utf-8")
        for a, b in L:
            assert a in s, f"{k}：{f.name} 裡沒有「{a}」，題目要跟著改"
            s = s.replace(a, b)
        f.write_text(s, encoding="utf-8")
    code = (
        "import json, runpy, sys; sys.argv = ['draw.py']; runpy.run_path('draw.py', run_name='__main__')\n"
        f"sys.path.insert(0, {str(R / 'tools')!r}); import pour\n"
        "print('放水' + json.dumps([x for x in pour.report(pour.trial('output.dxf', need=pour.beside('output.dxf')))[0] if '圖上沒看到有寫' in x[1] or '對不上' in x[1]], ensure_ascii=False))"
    )
    # -O：畫圖程式自己會擋住不合理的設計，考試時要讓它畫得出來
    p = subprocess.run([sys.executable, "-O", "-c", code], cwd=d, capture_output=True, text=True, timeout=200)
    m = re.search(r"^放水(\[.*)$", p.stdout, re.M)
    shutil.rmtree(top)
    return k, json.loads(m[1]) if m else p.stderr[-400:]


r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) // 2)) as X:
    out = dict(X.map(one, [*SAME, *E]))
for k, n in SAME.items():
    L = out[k]
    say(isinstance(L, list) and len(L) == n, f"{k} 沒有改過：圖上沒提的還是 {n} 件", L)
plain = lambda t: re.sub(r"（(?:#\w+、?)+）", "", t)
for k, (case, _, _, why, word) in E.items():
    L = out[k]
    old = {plain(t) for _, t in out[case]} if isinstance(out[case], list) else set()
    say(
        isinstance(L, list) and any(re.search(word, t) for _, t in L if plain(t) not in old),
        f"{k}　{why}",
        str(L)[:300],
    )
shutil.rmtree(P, ignore_errors=True)
print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
