"""別人的圖：畫法跟我們不一樣的地方，讀、查、改都不能看漏，也不能亂報。都是拿真實檔試出來的毛病，這裡用自己畫的小圖重現。"""

import re, shutil, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import ezdxf
from ezdxf.enums import TextEntityAlignment as TA
import handoff_check as hc, read, vault as V
from domain import edge
from index import norm

T = Path(tempfile.mkdtemp()).resolve()
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def new(unit=6, ver="R2018"):
    d = ezdxf.new(ver, setup=True)
    d.units = unit
    d.styles.add("ZH", font="msjh.ttc")
    return d, d.modelspace()


def paper(d, n=100, k=1000):
    """一張 A3，視窗對著模型的原點，1:n。k 是模型一單位等於幾公釐。"""
    l = d.layout("Layout1")
    l.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    h = 260 * n / k
    l.add_viewport((210, 148), (380, 260), (0, 0), h)
    return l


# ---- 找字 ----
CASE = [
    ("BEDROOM", "BEDROOM\nHRWD FLOOR", 1),
    ("FLOO", "BEDROOM\nHRWD FLOOR", 0),
    ("DOOR SCHEDULE", "DOOR  SCHEDULE", 1),
    ("B2", "B 2", 1),
    ("B2", "B22", 0),
    ("B2", "AB2", 0),
    ("DN 600", "RCP DN600", 1),
    ("12", "1 2", 0),
    ("H=2.5", "H = 2.5 m", 1),
    ("22.72", "EL. 22.72", 1),
    ("22.72", "122.72", 0),
    ("滯洪池", "滯 洪 池", 1),
    ("RC", "RC溝", 1),
    ("2F", "1F 2F", 1),
    ("φ10", "%%c10@20", 1),
]
bad = [(q, t) for q, t, w in CASE if bool(re.search(edge(norm(q)), norm(t))) != bool(w)]
say(not bad, "英文字中間有空格、換行也找得到，字的一部分不算", bad)

# ---- 多行字：折行、換大小、置中 ----
d, m = new()
a = m.add_mtext(
    "{KITCHEN AND DINING ROOM\\P\\H0.6667x;TILE FLOOR}", dxfattribs={"char_height": 0.3, "width": 2.2, "insert": (0, 5)}
)
L = hc.laid(a)
say(
    [q[0] for q in L] == ["KITCHEN", "AND", "DINING", "ROOM", "TILE", "FLOOR"]
    or len(L) >= 4
    and all(q[2] <= 2.2 * 1.09 for q in L),
    "多行字照欄寬折行，不會算成一長條",
    L,
)
say(
    abs(L[0][1] - 0.3) < 1e-6 and abs(L[-1][1] - 0.2) < 1e-3 and L[0][4] > L[1][4] > L[-1][4],
    "同一段裡換過大小的字，各算各的高",
    [(q[0], round(q[1], 3)) for q in L],
)
b = m.add_mtext("一二三四五六七八九十", dxfattribs={"char_height": 0.3, "width": 0.3 * 1.4 * 4, "insert": (10, 5)})
say([q[0] for q in hc.laid(b)] == ["一二三四", "五六七八", "九十"], "中文每個字都能折行", hc.laid(b))
c = m.add_mtext("AAAA\\PA", dxfattribs={"char_height": 0.3, "insert": (20, 5), "attachment_point": 2})
q = hc.laid(c)
say(abs(q[0][3]) < 1e-9 and abs(q[1][3]) < 1e-9, "置中的字，每一行都對著中間", q)
x, y, w, h, _ = hc.words(c)[3]
say(abs(x - 20) < 1e-9 and abs(y + h - 5) < 1e-9, "整段的外框從插入點往下長", (x, y, w, h))
f = m.add_text("FIT", height=0.3)
f.set_placement((0, 0), (6, 0), align=TA.FIT)
say(abs(hc.words(f)[3][2] * 2 - 6) < 1e-6, "調整寬度放進兩點之間的字，寬就是兩點的距離", hc.words(f)[3])
d.saveas(T / "字.dxf")
q = read.Reader(T / "字.dxf")
say(
    any('"行"' in (x["extra"] or "") for x in q.rows("kind = 'MTEXT'")),
    "索引記得每一行在哪，小圖才會跟印出來一樣",
)

# ---- 壞掉的坐標、單位寫錯、英制 ----
d, m = new()
[m.add_line((i, 0), (i, 8)) for i in range(20)]
t = m.add_line((3, 3), (4, 4))
d.saveas(T / "壞.dxf")
s = (T / "壞.dxf").read_text()
i = s.index("\n" + t.dxf.handle + "\n", s.index("ENTITIES"))
j = s.index("AcDbLine", i)
(T / "壞.dxf").write_text(s[:j] + s[j:].replace(" 10\n3.0", " 10\nnan", 1))
q = read.Reader(T / "壞.dxf").map()
say(any("#" + t.dxf.handle in x for x in q["odd"]), "坐標壞掉的物件會講是哪一個，不會整張讀不出來", q["odd"])

d, m = new(4)  # 檔案說公釐，其實是公尺
for x in range(0, 40, 8):
    m.add_lwpolyline([(x, 0), (x + 8, 0), (x + 8, 6), (x, 6)], close=True, dxfattribs={"layer": "牆"})
    m.add_text("臥室", height=0.3, dxfattribs={"insert": (x + 3, 3), "style": "ZH"})
    m.add_arc((x + 1, 0), 0.9, 0, 90, dxfattribs={"layer": "門"})
    m.add_line((x + 1, 0), (x + 1.9, 0), dxfattribs={"layer": "門"})
d.saveas(T / "單位.dxf")
q = read.Reader(T / "單位.dxf").map()
say(q["unit"] == "公尺" and any("檔案寫的單位是公釐" in x for x in q["odd"]), "單位寫錯會講", (q["unit"], q["odd"]))

# ---- AutoCAD 的表格物件 ----
d, m = new()
b = d.blocks.new("*T1")
(T / "表").mkdir()
[b.add_line((0, -i), (6, -i)) for i in range(4)]
[b.add_line((3 * i, 0), (3 * i, -3)) for i in range(3)]
for i, (u, v) in enumerate((("編號", "寬"), ("W1", "1.80"), ("W2", "2.40"))):
    b.add_text(u, height=0.4, dxfattribs={"insert": (0.4, -0.7 - i), "style": "ZH"})
    b.add_text(v, height=0.4, dxfattribs={"insert": (3.4, -0.7 - i), "style": "ZH"})
k = m.add_point((10, 10)).dxf.handle
m.add_line((0, 0), (20, 0))
d.saveas(T / "表/表.dxf")
s = (T / "表/表.dxf").read_text(encoding="utf-8")
i = s.index("  0\nPOINT\n  5\n" + k)
j = s.index("\n  0\n", i + 5)
own = re.search(r"330\n(\w+)\n", s[i:j])[1]
s = (
    s[:i]
    + f"  0\nACAD_TABLE\n  5\n{k}\n330\n{own}\n100\nAcDbEntity\n  8\n0\n100\nAcDbBlockReference\n  2\n*T1\n 10\n10.0\n 20\n10.0\n 30\n0.0\n100\nAcDbTable\n280\n0"
    + s[j:]
)
(T / "表/表.dxf").write_text(s, encoding="utf-8")
q = read.Reader(T / "表/表.dxf")
say(q.find("2.40")["total"] == 1 and q.table("W1")["cells"], "AutoCAD 的表格：裡面的字找得到，也讀得成表")
q = subprocess.run(
    [sys.executable, str(R / "cad.py"), "edit", str(T / "表/表.dxf"), "-", "-m", "改表"],
    input=f'swap("#{q.find("2.40")["hits"][0]["sub"]}", "2.40", "2.50")',
    capture_output=True,
    text=True,
)
say(q.returncode == 2 and "表格" in q.stderr, "表格裡的字不能只改那份圖塊，會說為什麼", q.stderr[-300:])

# ---- 動態圖塊藏起來的樣子、可註解的字 ----
d, m = new()
b = d.blocks.new("DOOR")
b.add_line((0, 0), (1, 0))
e = b.add_text("藏起來的", height=0.3, dxfattribs={"insert": (0, 1), "invisible": 1, "style": "ZH"})
b.add_text("看得到的", height=0.3, dxfattribs={"insert": (0, 1), "style": "ZH"})
m.add_blockref("DOOR", (0, 0))
an = m.add_mtext("可註解", dxfattribs={"char_height": 0.05, "insert": (3, 3), "style": "ZH"})
an.new_extension_dict().add_dictionary("AcDbContextDataManager")
paper(d)
d.saveas(T / "藏.dxf")
q = hc.check(T / "藏.dxf")
say(q["text_overlaps"] == 0, "動態圖塊沒有選到的樣子不算疊字", hc.found(q, "text_overlaps"))
say(
    q["annotative"] == 1 and not q["text_below_2mm"] and any("可註解" in s and ok is None for ok, s in hc.told(q)),
    "可註解的字不亂報太小，但會說沒有查",
    q["text_below_2mm_examples"],
)
say(not read.Reader(T / "藏.dxf").find("藏起來的")["hits"], "藏起來的字找不到，跟印出來一樣")

# ---- 說紙上的位置 ----
d, m = new()
m.add_text("甲", height=0.3, dxfattribs={"insert": (-15, 8), "style": "ZH"})
m.add_text("乙", height=0.3, dxfattribs={"insert": (10, -8), "style": "ZH"})
paper(d)
d.saveas(T / "紙.dxf")
q = read.Reader(T / "紙.dxf").inside("20,190,120,280@Layout1")
say([x["text"] for x in q["hits"]] == ["甲"], "「300,10,410,60@圖號」講的是紙上的公釐", q["hits"])

# ---- 只講這次改出來的毛病 ----
C = T / "案子"
(C / "需求").mkdir(parents=True)
(C / "case.toml").write_text('title = "案子"\nbrief = "需求"\n', encoding="utf-8")
d, m = new()
for i in range(45):  # 原本就有很多被線穿過的字，新的一個要排在後面也講得出來
    x, y = -17 + 4 * (i % 9), 10 - 4 * (i // 9)
    m.add_text(f"舊字{i}", height=0.3, dxfattribs={"insert": (x, y), "style": "ZH"})
    m.add_line((x - 0.5, y + 0.15), (x + 3, y + 0.15))
m.add_text("好的字", height=0.3, dxfattribs={"insert": (-17, -10.5), "style": "ZH"})
paper(d)
d.saveas(C / "需求/圖.dxf")
org = (C / "需求/圖.dxf").read_bytes()
run = lambda *a, i=None: subprocess.run(
    [sys.executable, str(R / "cad.py"), *map(str, a)], input=i, capture_output=True, text=True
)
q = run("edit", C / "需求/圖.dxf", "-", "-m", "加一條線", i="msp.add_line((-18, -10.35), (-14, -10.35))")
say(
    (C / "圖.dxf").is_file() and (C / "需求/圖.dxf").read_bytes() == org and "原檔，沒有動" in q.stdout,
    "改對方的原檔：自動複製一份出來改，原檔一個位元組都不動",
    q.stdout + q.stderr,
)
say(q.stdout.count("新的毛病") == 1 and "「好的字」" in q.stdout, "原本有 45 個毛病，新的那一個還是講得出來", q.stdout)
q = run("check", C / "圖.dxf", "--since", "v1")
say(
    q.returncode == 1 and "多了 1 個毛病" in q.stdout and "舊字" not in q.stdout,
    "check --since 只列這次改出來的",
    q.stdout + q.stderr,
)
q = run("edit", C / "需求/圖.dxf", "-", "-m", "再改", i="pass")
say(q.returncode == 2 and str(C / "圖.dxf") in q.stderr, "已經有一份在改了，會說是哪一份", q.stderr)
q = V.Vault(C).log()
say(q[0]["by"] == "對方", "第一版寫的是對方的原圖", q[0])
# ---- 兩個資料夾有同名的原檔；R14 的 DXF ----
for n, t in (("建築", "建築的字"), ("結構", "結構的字")):
    (C / "需求" / n).mkdir()
    d, m = new()
    m.add_text(t, height=0.3, dxfattribs={"insert": (0, 0), "style": "ZH"})
    d.saveas(C / "需求" / n / "一樓.dxf")
q = [
    run("edit", C / "需求" / n / "一樓.dxf", "-", "-m", "加線", "--fast", i="msp.add_line((0, 0), (1, 1))")
    for n in ("建築", "結構", "結構")
]
say(
    [x.returncode for x in q] == [0, 0, 2]
    and "建築的字" in (C / "一樓.dxf").read_text(encoding="utf-8")
    and "結構的字" in (C / "一樓_結構.dxf").read_text(encoding="utf-8")
    and "一樓_結構.dxf" in q[2].stderr,
    "兩個資料夾有同名的原檔：各複製各的，不會拿錯",
    [x.stdout + x.stderr for x in q],
)
O = T / "舊格式"
O.mkdir()
d, m = new(ver="R2000")
k = m.add_text("溝底 22.72", height=0.3, dxfattribs={"insert": (0, 0), "style": "ZH"}).dxf.handle
[m.add_line((i, 0), (i, 5)) for i in range(30)]
d.saveas(O / "a.dxf")
(O / "a.dxf").write_bytes((O / "a.dxf").read_bytes().replace(b"AC1015", b"AC1014", 1))
q = run("edit", O / "a.dxf", "-", "-m", "改溝底", "--fast", "--json", i=f'swap("#{k}", "22.72", "22.70")')
L = V.Vault(O).log()
say(
    q.returncode == 0
    and "R14" in q.stderr + q.stdout
    and [x["say"] for x in L][1:] == ["a.dxf 換成 R2000 的格式", "改溝底"],
    "R14 的 DXF：先換格式存一版，再改",
    (q.stdout[-300:], q.stderr[-300:], L),
)
c = V.dd.compare(V.Vault(O).dxf(2, "a.dxf"), V.Dxf.open(O / "a.dxf"))
say(
    list(c["changed"]) == [k] and c["same"] == c["before"] - 1,
    "換好格式以後，改一個字就只差那一個字",
    (c["changed"], c["same"], c["before"]),
)

if shutil.which("dotnet"):
    run("dwg", C / "圖.dxf", "-o", C / "需求/另一張.dwg")
    q = run("dwg", C / "需求/另一張.dwg")
    say(
        (C / "另一張.dxf").is_file() and not (C / "需求/另一張.dxf").exists(),
        "需求 裡的 DWG 轉出來放在案子裡",
        q.stdout,
    )
    q = run("dwg", C / "需求/另一張.dwg")
    say(q.returncode == 2 and "怕蓋掉" in q.stderr, "已經有同名的 DXF，不會蓋掉", q.stderr)

shutil.rmtree(T, ignore_errors=True)
print(f"{sum(r)}/{len(r)}")
sys.exit(not all(r))
