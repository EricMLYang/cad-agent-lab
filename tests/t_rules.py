"""規定的數值和審查單位的檢查表：夠不夠比得對、缺的說得出來、跟這張圖無關的不要吵、查得到出處。"""

import os, re, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp())
os.environ.setdefault("CAD_CACHE", str(T / "cache"))
sys.path.insert(0, str(R / "tools"))
import ezdxf, domain, form, limits

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


# ---- 最低標準 ----
L = [
    {"name": "體積", "test": "體積 >= 0.045 * 基地面積", "when": "基地面積 > 300"},
    {"name": "放流", "test": "放流量 <= 0.16 / 10000 * 基地面積"},
    {"name": "出水高", "test": "出水高 >= (max(0.2, 0.3 * 水深) if 溝寬 <= 0.6 else 0.3)"},
]
out, miss = limits.weigh(L, {"基地面積": 2500, "體積": 112.4, "放流量": 0.04})
say([x["ok"] for x in out] == [False, True] and abs(out[0]["want"] - 112.5) < 1e-9, "差一點就是不夠，等於就是夠", out)
say("0.045×2,500" in out[0]["calc"], "算式印得出代進去的數字", out[0]["calc"])
say(
    list(miss) == ["出水高"] or list(miss) == ["溝寬"] or "出水高" in str(miss),
    "圖上沒有的量，要說是哪一條沒有比",
    miss,
)
out, _ = limits.weigh(L, {"基地面積": 250, "體積": 1, "放流量": 0})
say(len(out) == 1, "基地太小、規定用不到的，不要報", out)
V = {"出水高": 0.25, "水深": 1.0, "溝寬": 0.5}
say(
    limits.weigh(L[2:], V)[0][0]["want"] == 0.3 and limits.weigh(L[2:], {**V, "溝寬": 0.8, "出水高": 0.3})[0][0]["ok"],
    "有條件的規定，用到哪一邊算哪一邊",
)
bad = limits.faults(
    {
        "limit": [
            {"name": "a", "test": "體積 >= __import__('os')", "source": "x", "at": "1"},
            {"name": "b", "test": "高度 >= 3", "source": "x", "at": "1"},
        ]
    }
)
say(
    {"a", "b"} == set(re.findall("「([ab])」", " ".join(bad))) and "高度" in " ".join(bad),
    "別人給的包塞不進程式，用了程式沒算的量會說",
    bad,
)

# ---- 桃園的包對基地排水那張圖 ----
f4 = R / "cases/04_site_drainage/opus56/output.dxf"
os.environ["CAD_DOMAIN"] = "tw-taoyuan-drainage"
F = form.fill(f4)
A, B = F
q = {(x["n"], x["q"]): x for x in A["rows"]}
n = sum(len(p["box"]) for p in domain.read(domain.available()["tw-taoyuan-drainage"])["form"][0]["part"])
say(len(A["rows"]) == n and sum(A["count"].values()) == n, "每一格都有答案，沒有漏掉的", (len(A["rows"]), n))
x = q["七", "比例尺 S≧1/200"]
say(x["state"] == "不合" and "1:300" in x["say"] and x["at"], "縱斷面 1:300，規定 1:200：說不合，帶到那張圖", x)
x = q["六", "比例尺 S≧1/300"]
say(x["state"] == "有", "平面 1:300 剛好合規定，不要報", x)
x = q["十三", "桃園市建築基地開發貯集滯洪量計算表"]
say(x["state"] == "不合" and "128.5" in x["say"], "體積不到桃園規定的，不能說報告裡會有就算了", x)
say(q["一", "已確實檢附"]["say"] == "沒有這張圖" and "地理位置圖" in A["lost"], "沒附的圖說得出來")
say(q["十三", "抽水機型錄"]["state"] == "不適用", "圖上沒有抽水機，跟抽水機有關的不適用", q["十三", "抽水機型錄"])
say(len(B["rows"]) >= 24 and not B.get("skip"), "圖上寫了出流管制，就連計畫書要附的 24 張一起對", B["count"])
t = form.tell(A)
say(
    t.count("沒有這張圖") == len(A["lost"]) and len(form.brief(A["rows"])) < n,
    "整張沒附的併成一行，不要一格一格重複",
    t.count("沒有這張圖"),
)
D = ezdxf.new("R2018", setup=True)
D.header["$INSUNITS"] = 6
D.modelspace().add_text("桃園市 排水溝 U 型 淨寬 40 cm", height=0.3)
D.modelspace().add_line((0, 0), (10, 0))
D.saveas(T / "小.dxf")
G = form.fill(T / "小.dxf")
say(
    G[1].get("skip") and not G[1]["rows"] and len(form.fill(T / "小.dxf", all_=True)[1]["rows"]) >= 24,
    "沒提出流管制的，那 24 張先不列；要列加 --all",
    G[1],
)
c = subprocess.run([sys.executable, str(R / "tools/form.py"), str(T / "小.dxf")], capture_output=True, text=True)
say(
    c.returncode == 1 and "沒有用" in c.stdout and "--all" in c.stdout,
    "沒有用到的那張表要說，也要說怎麼叫出來",
    c.stdout[-300:],
)

# ---- 查得到 ----
P = domain.load(["tw-taoyuan-drainage"])
for s, w in (
    ("平面設計圖 1/300", "該附的圖"),
    ("流程圖", "檢查表"),
    ("台帳圖", "檢查表"),
    ("沉砂槽", "規定"),
    ("容許排放量", "最低標準"),
):
    H = P.know(s)
    say(any(h["what"] == w and "沒有出處" not in h["from"] for h in H), f"查「{s}」找得到{w}，也有出處", H[:2])
say(not P.know("避雷針"), "包裡沒有的就是沒有")

# ---- 表寫錯了會說 ----
bad = form.faults(
    {
        "form": [
            {
                "name": "x",
                "source": "y",
                "when": "(",
                "part": [{"n": "1", "name": "z", "box": [{"q": "有圖", "sheet": True}, {"text": "a"}]}],
            }
        ]
    }
)
say(len(bad) == 3, "表裡少了圖名、少了題目、寫錯的規則都會說", bad)

print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
