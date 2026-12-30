"""每一項檢查都要「有錯抓得到、沒錯不吭聲」。在沒埋錯的圖上改一個地方，看程式說什麼。"""

import os, re, sys, tempfile, ezdxf
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = str(Path(__file__).resolve().parents[1]) + "/"
sys.path.insert(0, R + "tools")
import domain, number_check as n
from records import spread

TMP = tempfile.mkdtemp() + "/t.dxf"


def case(i):
    name, dxf, need, change, want = T[i]
    tmp = f"{TMP}{os.getpid()}.dxf"
    d = ezdxf.readfile(R + dxf)
    base = set(clean(dxf, need))
    change(d)
    d.saveas(tmp)
    new = [b for b in n.check(tmp, R + need)[0] if b not in base]
    ok = any(re.search(want, b) for b in new)
    return ok, ("OK " if ok else "錯 ", name, "｜", new[:2] if new else "沒有報")


seen = {}


def clean(dxf, need):  # 沒改過的圖本來就會報的
    if dxf not in seen:
        seen[dxf] = n.check(R + dxf, R + need)[0]
    return seen[dxf]


def settext(d, h, a, b):
    e = d.entitydb[h]
    if e.dxftype() == "MTEXT":
        assert a in e.text, (h, e.text)
        e.text = e.text.replace(a, b)
    elif e.dxftype() == "MULTILEADER":
        c = e.context.mtext
        assert a in c.default_content, c.default_content
        c.default_content = c.default_content.replace(a, b)
    else:
        assert a in e.dxf.text, (h, e.dxf.text)
        e.dxf.text = e.dxf.text.replace(a, b)


def swap(d, a, b):
    """改第一個寫著 a 的字，先找模型裡的（圖重畫後物件編號會變，所以照內容找）。"""
    e = next(
        e for l in d.layouts for e in l.query("TEXT MTEXT") if a in (e.text if e.dxftype() == "MTEXT" else e.dxf.text)
    )
    settext(d, e.dxf.handle, a, b)


def bar_in_hole(d):
    m = d.modelspace()
    h = next(e for e in m.query("CIRCLE") if abs(e.dxf.radius - 0.0375) < 1e-4)
    min(
        (e for e in m.query("CIRCLE") if e.dxf.layer == "C-RBAR"), key=lambda e: e.dxf.center.distance(h.dxf.center)
    ).dxf.center = h.dxf.center


R2 = "cases/02_channel/opus56_r2/output.dxf"
C, CN = "cases/02_channel/opus56/output.dxf", "cases/02_channel/input"
G = "cases/02_channel/gpt63/output.dxf"
D, DN = "cases/03_detention/opus56/output.dxf", "cases/03_detention/input"
H, HN = "cases/01_house/opus56/output.dxf", "cases/01_house/input"
B, BN = "cases/04_site_drainage/opus56/output.dxf", "cases/04_site_drainage/input"
T = [
    ("坡度標錯", C, CN, lambda d: settext(d, "24D", "1/400", "1/300"), "1/300|1/400"),
    ("設計溝底一格寫錯", C, CN, lambda d: settext(d, "285", "12.220", "12.280"), "坡|逆"),
    ("設計溝底一格寫錯（另一份圖）", G, CN, lambda d: settext(d, "1D2", "12.220", "12.280"), "坡|逆"),
    ("現況溝底跟測量檔不同", C, CN, lambda d: settext(d, "294", "11.92", "11.29"), "survey.csv"),
    ("牆頂少 10 公分", C, CN, lambda d: settext(d, "286", "14.020", "13.920"), "其他格都是|減"),
    ("座標寫錯", C, CN, lambda d: settext(d, "E4", "251376.085", "251376.805"), "測量檔最近"),
    ("鋼筋間距改大", C, CN, lambda d: settext(d, "532", "D13@200", "D13@250"), "鋼筋"),
    ("主筋寫成 D10", G, CN, lambda d: settext(d, "331", "D13@200", "D10@200"), "主筋是 D13"),
    (
        "標高寫錯",
        C,
        CN,
        lambda d: [
            a.dxf.__setattr__("text", a.dxf.text.replace("11.520", "11.250"))
            for e in d.modelspace().query("INSERT")
            if e.dxf.handle == "247" or "11.520" in "".join(x.dxf.text for x in e.attribs)
            for a in e.attribs
        ],
        "標高|EL",
    ),
    ("算式算錯", H, HN, lambda d: swap(d, "= 178.9", "= 187.9"), "算式"),
    ("比較不成立", D, DN, lambda d: settext(d, "857", "60 m³ ≥ 55", "50 m³ ≥ 55"), "不成立|算式"),
    ("提到沒有的圖號", D, DN, lambda d: settext(d, "884", "D-02", "D-05"), "D-05"),
    ("提到沒有的圖號，寫的是「看」", B, BN, lambda d: swap(d, "看 D-01", "看 D-06"), "看 D-06"),
    ("縱斷面的縱比例寫錯", B, BN, lambda d: swap(d, "縱 1:50", "縱 1:30"), "照高程軸量是縱 1:50"),
    (
        "視埠比例跟圖名不同",
        D,
        DN,
        lambda d: [
            v.dxf.__setattr__("view_height", v.dxf.view_height * 1.25)
            for v in d.paperspace("D-02 滯洪沉砂池平面圖").query("VIEWPORT")
            if v.dxf.handle == "81A"
        ],
        "比例|視埠是",
    ),
    ("座標標註沒有點", D, DN, lambda d: settext(d, "168", "(14, 42)", "(14, 24)"), "座標標註"),
    ("池底標錯", D, DN, lambda d: settext(d, "127", "100.00", "100.50"), "池底"),
    ("平面圖的坡度跟縱斷面不同", B, BN, lambda d: swap(d, "U30 溝　i=1.75%", "U30 溝　i=1.57%"), "同一段"),
    (
        "一張圖兩條縱斷面，第二條坡度標錯",
        B,
        BN,
        lambda d: swap(d, "i=1.75%　L=40.08 m\\PQ", "i=1.57%　L=40.08 m\\PQ"),
        "1.75%），圖上標的是 1.57%",
    ),
    ("一張圖兩條縱斷面，第二條溝底寫錯", B, BN, lambda d: swap(d, "23.10", "23.01"), "23.01|1.75%"),
    ("陰井地面高只改了縱斷面", B, BN, lambda d: swap(d, "23.30", "23.35"), "B2 的地面高.*23.35（D-02"),
    (
        "陰井地面高只改了坐標表",
        B,
        BN,
        lambda d: next(
            e for e in d.paperspace(d.layout_names_in_taborder()[1]).query("TEXT") if e.dxf.text == "23.30"
        ).dxf.__setattr__("text", "23.35"),
        "B2 的地面高.*23.35（D-01",
    ),
    (
        "陰井溝底只改了平面圖的引線",
        B,
        BN,
        lambda d: settext(
            d,
            next(
                e for e in d.modelspace().query("MULTILEADER") if "陰井 B2" in e.context.mtext.default_content
            ).dxf.handle,
            "22.72",
            "22.70",
        ),
        "B2 的底高.*22.70（D-01",
    ),
    (
        "陰井井底跟縱斷面的資料列不一樣",
        B,
        BN,
        lambda d: settext(
            d,
            next(
                e for e in d.modelspace().query("MULTILEADER") if "B2 井底" in e.context.mtext.default_content
            ).dxf.handle,
            "22.35",
            "22.57",
        ),
        "B2 的井底.*22.57（D-03",
    ),
    ("流速數字顛倒，沒有福祿數可以對", B, BN, lambda d: swap(d, "V=1.36", "V=1.63"), "流速寫 1.63"),
    ("水深數字顛倒", B, BN, lambda d: swap(d, "水深 0.14　V", "水深 0.41　V"), "水深 0.41"),
    (
        "表格裡的流速顛倒，名稱在左邊",
        R2,
        CN,
        lambda d: next(e for e in d.paperspace("C-02 縱斷面圖").query("TEXT") if e.dxf.text == "3.30").dxf.__setattr__(
            "text", "3.03"
        ),
        "流速.*3.03",
    ),
    (
        "說明裡的流速寫錯",
        "cases/03_detention/opus56_r2/output.dxf",
        DN,
        lambda d: settext(
            d,
            next(e for l in d.layouts for e in l.query("MTEXT") if "流速 1.4 m/s" in e.text).dxf.handle,
            "流速 1.4 m/s",
            "流速 4.1 m/s",
        ),
        "流速.*4.1",
    ),
    (
        "底圖轉了 11.4 度，指北針沒跟著轉",
        B,
        BN,
        lambda d: next(
            e for e in d.paperspace("D-01 基地排水平面配置圖").query("INSERT") if e.dxf.name == "NORTH"
        ).dxf.__setattr__("rotation", 0),
        "指北針轉了 0.0°.*-11.4",
    ),
    ("鋼筋剛好排在洩水孔的位置（另一份圖）", G, CN, bar_in_hole, "鋼筋從 75 mm 的孔"),
    (
        "樁號標錯",
        R2,
        CN,
        lambda d: settext(
            d,
            next(
                h
                for h, by in n.check(R + R2, R + CN)[1].got.items()
                if "刻度" in by and d.entitydb[h].dxftype() == "TEXT" and d.entitydb[h].dxf.text == "0K+080"
            ),
            "0K+080",
            "0K+090",
        ),
        "刻度「0K\\+090」.*應該是 80",
    ),
    ("高程軸有一格寫錯", B, BN, lambda d: swap(d, "23.00", "32.00"), "刻度「32.00」.*應該是 23"),
    (
        "等高線的高程寫錯",
        "cases/03_detention/opus56_r2/output.dxf",
        DN,
        lambda d: swap(d, "104.0", "140.0"),
        "等高線上寫 140.0",
    ),
    (
        "圖簽的比例跟視埠不同",
        B,
        BN,
        lambda d: next(
            a for l in d.layouts for e in l.query("INSERT") for a in e.attribs if a.dxf.text == "1:300"
        ).dxf.__setattr__("text", "1:200"),
        "比例寫 1:200.*1:300",
    ),
]
if __name__ == "__main__":  # 上面的題目分給好幾個程序做，它們會再載入一次這支
    r = []
    for ok, show in spread(case, range(len(T))):
        r.append(ok)
        print(*show)

    def note(name, texts, want):
        """只有文字的小圖，看水理那一項說什麼。"""
        d = ezdxf.new("R2018")
        d.header["$INSUNITS"] = 6
        [d.modelspace().add_mtext(t, dxfattribs={"insert": (0, -5 * i)}) for i, t in enumerate(texts)]
        d.saveas(TMP)
        bad = n.check(TMP)[0]
        ok = len(bad) == want
        print("OK " if ok else "錯 ", name, "｜", bad[:2] if bad else "沒有報")
        return ok

    SEC = (
        "U30 溝，n=0.015",
        "i=0.63%\\PQ=0.045 cms　水深 0.16　V=0.96 m/s",
        "i=1.75%\\PQ=0.042 cms　水深 0.10　V=1.36 m/s",
    )
    W40 = "i=0.50%\\PQ=0.070 cms　水深 0.18　V=0.98 m/s"
    r += [
        note("兩段都對，不報", SEC, 0),
        note("另一段是 U40 溝，圖上有寫", (*SEC, "U40 溝", W40), 0),
        note("另一段比較寬，圖上沒寫寬度，自己對得起來就不報", (*SEC, W40), 0),
        note("只有一段，還對不起來：可能不是矩形溝，不猜", (SEC[0], SEC[1].replace("0.96", "1.96")), 0),
        note("放流口只寫流速，不比", (*SEC, "放流口流速約 3.1 m/s"), 0),
        note("三段裡有一段流速寫錯", (*SEC, "i=0.71%\\PQ=0.042 cms　水深 0.14　V=0.89 m/s"), 1),
    ]
    DR = domain.load(["tw-site-drainage"])
    for c in (
        "01_house",
        "02_channel",
        "03_detention",
        "04_site_drainage",
    ):  # 沒改過的圖不能亂報。第一輪有兩張真的有錯，留著當回歸題：測點數、縱斷面的縱比例
        for f in sorted(Path(R, "cases", c).glob("*/output.dxf")):
            bad, got = n.check(str(f), R + f"cases/{c}/input", DR)  # 水保的格式在 t_handoff 查
            real = {("03_detention", "opus56"): ["154 個測點"], ("02_channel", "gpt63"): ["照高程軸量是縱 1:50"]}
            want = real.get((c, f.parent.name), [])
            has = ezdxf.readfile(f).entitydb
            lost = [h for h in got.got if h not in has]  # 記帳的編號對不到物件，審圖頁就會把對過的說成沒對過
            ok = len(bad) == len(want) and all(w in b for w, b in zip(want, bad)) and not lost
            r.append(ok)
            print("OK " if ok else "錯 ", "原圖", c, f.parent.name, bad[:2], lost[:3])
    P = "cases/03_detention/opus56_r2/output.dxf"
    d = ezdxf.readfile(R + P)
    swap(d, "0.42", "0.24")
    d.saveas(TMP)
    bad, c = n.check(TMP, R + DN, DR)
    ok = any("0.24" in x for x in c.odd) and len(c.odd) == 5  # 第 5 條是放流溝：只有三格，出口的溝牆高過地面
    r.append(ok)
    print(
        "OK " if ok else "錯 ",
        "溝深那一格沒跟著改，列成「要看一下」（溝頂本來就高過地面的也在裡面，不敢說錯）",
        len(c.odd),
    )
    # 沒有代號的地方（北入池口的溝底）只改了一處：說得出是哪一處，另外幾處寫多少
    d = ezdxf.readfile(R + P)
    c = d.entitydb["D57"].context.mtext
    c.default_content = c.default_content.replace("102.06", "102.00")
    d.saveas(TMP)
    a5, b5 = ([x for x in n.check(f, R + DN, DR)[1].odd if "同一個地方" in x] for f in (R + P, TMP))
    ok = (
        not a5
        and len(b5) == 1
        and "北入池口 溝底" in b5[0]
        and "102.00，另外 3 處都是 102.06" in b5[0]
        and "#D57" in b5[0]
    )
    r.append(ok)
    print("OK " if ok else "錯 ", "沒有代號的地方只改一處，說得出來，沒改的不吭聲", a5, b5)
    # 一套圖只有一張的日期不一樣：要說；版次也不一樣的是只重出那一張，不吭聲
    d = ezdxf.readfile(R + P)
    A = {x.dxf.tag: x for x in d.entitydb["421"].attribs}
    got3 = []
    for day, rev in (("2026-12-29", "0"), ("2026-12-20", "0"), ("2026-12-20", "A")):
        A["DATE"].dxf.text, A["REV"].dxf.text = day, rev
        d.saveas(TMP)
        got3.append([x for x in n.check(TMP, R + DN, DR)[1].odd if "圖簽日期" in x])
    ok = [len(x) for x in got3] == [0, 1, 0] and "D-03 寫 2026-12-20，其他 5 張都是 2026-12-29" in got3[1][0]
    r.append(ok)
    print("OK " if ok else "錯 ", "一張的日期跟別張不一樣要說，版次也換了的不說", got3)
    # 只有四格的縱斷面：溝底改了、溝深沒跟著改，要說是哪一格、應該多少
    d = ezdxf.readfile(R + "cases/04_site_drainage/opus56/output.dxf")
    say4 = lambda: [x for x in n.check(TMP, R + "cases/04_site_drainage/input", DR)[1].odd if "其他格都等於" in x]
    d.saveas(TMP)
    a4 = say4()
    d.entitydb["28F"].dxf.text = "22.70"
    d.saveas(TMP)
    b4 = say4()
    ok = not a4 and len(b4) == 1 and "0.60，寫的是 0.58" in b4[0] and "#295" in b4[0]
    r.append(ok)
    print("OK " if ok else "錯 ", "縱斷面只有四格，溝深沒跟著改也說得出來，沒改的不吭聲", a4, b4)
    d = ezdxf.readfile(R + B)
    c = n.check(R + B, R + BN)[1]
    C = n.covered(n.Sheet(R + B), c)
    k = [sum(v == w for v in C.values()) for w in ("對過", "量的", "沒對過")]
    at = {e.dxf.text: e.dxf.handle for l in d.layouts for e in l.query("TEXT")}
    r.append(
        k[0] > k[2]
        and C[at["23.00"]] == "對過"
        and C[at["2690040.847"]] == "對過"
        and "2" not in at
        or C.get(at.get("2")) is None
    )
    print("OK " if r[-1] else "錯 ", "哪些數字對過、哪些沒有，分得出來", k)
    # ---- 要標橘色的，和不用標的 ----
    YES = """20公分厚|1:1 邊坡|挖方邊坡 1:1.0|i=1/100|機房 20 m²|3. 溝寬 0.40 m|1.5|EL.22.60|φ300|D16@300|臥室 10.9 m²|共 8 處|19級|4. 混凝土強度 fc'=210 kgf/cm2|第3池 體積 87.5 m³|人孔 φ60、爬梯|H=0.40～0.65 m 各節點看 D-02|0K+120  跌水 0.50 m|12 m 處|155055.617|1:100"""
    NO = """臥室1|淨面積 m²|體積 m³|比例 1:50|SCALE 1:200|橫 1:500 縱 1:100|TEL:04-24369585 FAX:04-24372612|待設計者決定(第 11、13 項在 D-03)|第 3 張|共 12 張|3. 內牆尺寸標到牆中心|1-1 鄰地銜接剖面|參考 CNS 12891 規定|2026-12-29|D-02|7"""
    bad = [t for t in YES.split("|") if not re.search(r"\d", n.LABEL.sub("", n.nfkc(t)))]
    more = [t for t in NO.split("|") if re.search(r"\d", n.LABEL.sub("", n.nfkc(t)))]
    r.append(not bad)
    print("OK " if r[-1] else "錯 ", "量的、設計的數字一個都不能藏掉", bad)
    r.append(not more)
    print("OK " if r[-1] else "錯 ", "編號、比例、頁碼、電話、單位裡的 2 和 3，不拿來煩看的人", more)
    # ---- 需求是 Word、PDF、Excel ----
    import zipfile

    NEED = Path(tempfile.mkdtemp())

    def word(name, text):
        x = "".join(
            f"<w:p><w:r><w:t>{l.replace('&', '&amp;').replace('<', '&lt;')}</w:t></w:r></w:p>" for l in text.split("\n")
        )
        with zipfile.ZipFile(NEED / name, "w") as z:
            z.writestr("word/document.xml", x)

    def pdf(name, text):
        b, at = b"%PDF-1.4\n", []
        for i, o in enumerate(
            (
                "<</Type/Catalog/Pages 2 0 R>>",
                "<</Type/Pages/Kids[3 0 R]/Count 1>>",
                "<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 100]/Contents 4 0 R/Resources<</Font<</F 5 0 R>>>>>>",
                f"<</Length {len(text) + 26}>>stream\nBT /F 12 Tf 9 50 Td ({text}) Tj ET\nendstream",
                "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            ),
            1,
        ):
            at.append(len(b))
            b += f"{i} 0 obj{o}endobj\n".encode()
        b2 = "xref\n0 6\n0000000000 65535 f \n" + "".join(f"{x:010d} 00000 n \n" for x in at)
        (NEED / name).write_bytes(b + (b2 + f"trailer<</Size 6/Root 1 0 R>>\nstartxref\n{len(b)}\n%%EOF").encode())

    def told(*want, no=()):
        bad, c = n.check(R + P, NEED, DR)
        t = "\n".join(c.odd)
        return all(w in t for w in want) and not any(w in t for w in no), c, (bad[:2], c.odd)

    text = (Path(R + DN) / "brief.md").read_text(encoding="utf-8")
    md = n.check(R + P, R + DN, DR)[1]
    word("需求.docx", text.replace("**", ""))
    ok, c, got = told(no=["需求.docx"])
    r.append(ok and c["同名的值"] == md["同名的值"] and c["鋼筋規格"] == md["鋼筋規格"])
    print(
        "OK " if r[-1] else "錯 ", "需求是 Word，跟 md 對出來的一樣多", c["同名的值"], md["同名的值"], "" if ok else got
    )
    key = next(k for k in re.findall(r"池底[^\n。，、]{0,6}EL\.? ?[\d.]+", text))
    word("需求.docx", text.replace("**", "").replace(key, key[:-1] + str((int(key[-1]) + 3) % 10)))
    ok, c, got = told("池底", "需求.docx 第")
    r.append(ok)
    print("OK " if ok else "錯 ", "Word 裡的池底跟圖不一樣，會說是哪一段", "" if ok else (key, got))
    word("需求.docx", "沒有相關的字\n" * 5000)
    pdf("掃描.pdf", "")
    (NEED / "舊的.doc").write_bytes(b"x")
    ok, c, got = told("需求.docx 太長", "舊的.doc 這種格式讀不了", "掃描.pdf 讀不到字")
    r.append(ok)
    print("OK " if ok else "錯 ", "太長的、掃描的、舊格式的，會說沒有對", "" if ok else got)
    [f.unlink() for f in NEED.iterdir()]
    import outfit

    if outfit.works("poppler"):
        pdf("a.pdf", "Pond HWL EL. 99.10")
        r.append(any("EL. 99.10" in s and w == "a.pdf 第 1 頁" for w, s, _ in n.briefs(NEED, n.Tally())))
        print("OK " if r[-1] else "錯 ", "PDF 的字讀得到，知道是第幾頁")
        (NEED / "a.pdf").unlink()
    with zipfile.ZipFile(NEED / "測點.xlsx", "w") as z:
        row = lambda i, *c: f'<row r="{i}">' + "".join(f'<c r="{a}{i}"{k}>{v}</c>' for a, k, v in c) + "</row>"
        s = lambda a, t: (a, ' t="inlineStr"', f"<is><t>{t}</t></is>")
        v = lambda a, x: (a, "", f"<v>{x}</v>")
        z.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            + row(1, s("A", "測量成果"))
            + row(3, s("A", "點號"), s("B", "X"), s("D", "Z"))
            + row(4, s("A", "P1"), v("B", 1.5), ("C", "", ""), v("D", "22.719999999999999"))
            + row(5, s("A", "P2"), v("B", 2), v("D", 23.1))
            + "</sheetData></worksheet>",
        )
    got = list(n.tables(NEED))
    r.append(got == [("測點.xlsx 第 1 張表", 2, {"x": [1.5, 2.0], "z": [22.72, 23.1]})])
    print("OK " if r[-1] else "錯 ", "Excel 的測點表讀得到：跳過標題列，空格不會讓欄位錯開", "" if r[-1] else got)

    # ---- 需求寫的大小，圖上有沒有照著畫 ----
    d = ezdxf.new("R2018", setup=True, units=6)
    m = d.modelspace()
    for i, t in enumerate(("集水坑 50×50×30 cm", "底版厚 30 cm", "35.0", "既有人孔 90×90 cm", "1:100")):
        m.add_text(t, height=0.2, dxfattribs={"insert": (0, i)})
    for x, w in ((0, 0.30), (5, 0.25)):  # 牆厚、頂版厚是量出來的標註，不是字
        m.add_linear_dim(base=(x, -1), p1=(x, 0), p2=(x + w, 0), override={"dimlfac": 100}).render()
    d.saveas(TMP)
    lab = Path(tempfile.mkdtemp())

    def told_by(text):
        (lab / "需求.md").write_text(text, encoding="utf-8")
        bad, c = n.check(TMP, lab)
        return bad, c.odd

    good = (
        "頂版厚 25 cm、牆厚 30 cm、底版厚 30 cm。人孔 60×60 cm，裡面要有 50 × 50 × 30 cm 的集水坑。溝蓋寬 45 cm 以上。"
    )
    bad, odd = told_by(good)
    r.append(not bad and not odd)
    print(
        "OK " if r[-1] else "錯 ", "照需求畫的不吭聲：「以上」是下限，既有的人孔不拿來比", "" if r[-1] else (bad, odd)
    )
    bad, odd = told_by(good.replace("50 × 50 × 30 cm 的", "60 × 60 × 30 cm 的"))
    r.append(len(bad) == 1 and "集水坑寫 50×50×30 cm，需求是 60 × 60 × 30 cm" in bad[0])
    print("OK " if r[-1] else "錯 ", "寫成連乘的大小也會比，說得出是哪一個物件", "" if r[-1] else bad)
    r.append(told_by(good.replace("50 × 50 × 30 cm 的", "0.5 × 0.5 × 0.3 m 的"))[0] == [])
    print("OK " if r[-1] else "錯 ", "公分和公尺寫法不同，大小一樣就是一樣")
    bad, odd = told_by(good.replace("牆厚 30", "牆厚 35"))
    r.append(len(odd) == 1 and "牆厚 35 cm" in odd[0] and "1 個" in odd[0])
    print("OK " if r[-1] else "錯 ", "牆厚改了圖沒改：表格裡剛好有個 35.0 也不會被騙過去", "" if r[-1] else odd)
    bad, odd = told_by("、".join(f"第{a}段溝寬 {70 + i} cm" for i, a in enumerate("一二三四五六七八九十")))
    r.append(len(odd) == 1 and "沒有一個一個對" in odd[0])
    print("OK " if r[-1] else "錯 ", "整本計算書的尺寸都對不到，講一句就好，不列一長串", "" if r[-1] else odd)
    # 找框裡的東西用排好的順序找，要跟一個一個比的一樣，順序也不能變
    import random

    random.seed(3)
    P = [(random.randint(0, 40), random.randint(0, 40)) for _ in range(300)]
    find, bad = n.finder(P, lambda p: p), []
    for _ in range(200):
        x, y, w, h = (random.randint(-5, 40) for _ in range(4))
        if find(x, y, x + w, y + h) != [p for p in P if x <= p[0] <= x + w and y <= p[1] <= y + h]:
            bad.append((x, y, w, h))
    r.append(not bad)
    print("OK " if r[-1] else "錯 ", "框裡有哪些東西：排好順序找，跟一個一個比的一樣", "" if r[-1] else bad[:3])
    print(f"{sum(r)}/{len(r)}")
