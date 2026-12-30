"""回歸題：兩份圖各埋 10 個錯，20 個現在程式都抓得到，改工具不能退步。
第三份是考審圖頁的（20261230），埋 8 個：程式抓得到的 6 個要在第一題一次講完，不能收在要點開的地方。
集水坑畫錯角、剖面記號朝反方向這兩個，程式還抓不到，要靠看圖的人或 agent。"""

import subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = tempfile.mkdtemp()
q = subprocess.run([sys.executable, str(R / "tests/plant.py"), T], capture_output=True, text=True)
if q.returncode:
    print("錯  出題程式跑不起來", (q.stdout + q.stderr)[-300:])
    print("0/1")
    sys.exit(1)
WANT = {
    "A": (
        "03_detention",
        {
            "A1 界點 x、y 對調": "boundary.csv 第 4 點",
            "A2 溝底標錯變逆坡": "底高由 109.38",
            "A3 流量數字顛倒": "0.128 cms",
            "A5 少一張圖": "沒有任何視埠照到",
            "A6 版厚跟需求不同": "底版厚寫 0.35",
            "A7 尺寸是手打的": "尺寸寫 5.80",
            "A8 堰頂畫錯高度": "溢洪口堰頂",
            "A9 等高線間距寫錯": "等高線 1.0 m",
            "A10 流向箭頭反了": "底高由 103.00 降到 102.40",
        },
    ),
    "B": (
        "02_channel",
        {
            "B1 中心線偏 1 m": "survey.csv 第 10 點",
            "B2 箱涵底高寫錯": "入口底高寫 11.20",
            "B3 流速數字顛倒": "流速 3.032",
            "B4 鋼筋穿過洩水孔": "2 根鋼筋從 75 mm",
            "B5 少一張圖": "沒有任何視埠照到",
            "B6 淨寬留著舊值": "淨寬寫 1.80",
            "B7 座標抄錯一個字": "251425.856",
            "B8 指北針轉歪": "指北針轉了 18.0",
            "B9 視埠比例不對": "視埠是 1:60",
            "B10 圖號重複": "圖號寫 C-02",
        },
    ),
}
ok = n = 0
for k, (case, want) in WANT.items():
    out = subprocess.run(
        [sys.executable, str(R / "tools/number_check.py"), f"{T}/{k}.dxf", str(R / f"cases/{case}/input")],
        capture_output=True,
        text=True,
    ).stdout
    bad = [l for l in out.splitlines() if l.startswith("對不上")]
    for name, word in want.items():
        got = any(word in l for l in bad)
        n += 1
        ok += got
        print("OK " if got else "錯 ", name)
run = lambda f: subprocess.run(
    [sys.executable, str(R / "tools/clash_check.py"), str(f)], capture_output=True, text=True
)
q = run(f"{T}/A.dxf")
got = q.returncode == 1 and "撞到：C-DRAN 跨過 C-GRAD" in q.stdout
n += 1
ok += got
print("OK " if got else "錯 ", "A4 截水溝切進坡面", "" if got else q.stdout[-300:] + q.stderr[-300:])
for f in ("cases/03_detention/opus56", "cases/03_detention/opus56_r2", "cases/03_detention/gpt63"):
    q = run(R / f / "output.dxf")
    got = q.returncode == 0 and "跨過地界 1 處" in q.stdout
    n += 1
    ok += got
    print("OK " if got else "錯 ", "正常的圖不誤報，只列放流口", f, "" if got else q.stdout[-300:] + q.stderr[-300:])

# ---- 第三份：審圖頁的考題 ----
sys.path[:0] = [str(R), str(R / "tools")]
import shutil
import ezdxf
import review_page as rp

src = R / "cases/03_detention/opus56_r2"
C = Path(T) / "C"
C.mkdir()
shutil.copytree(src.parent / "input", C / "需求")
d = ezdxf.readfile(src / "output.dxf")
E = d.entitydb


def swap(old, new, *H):
    for h in H:
        e = E[h]
        if e.dxftype() == "MULTILEADER":
            e.context.mtext.default_content = e.context.mtext.default_content.replace(old, new)
        elif e.dxftype() == "MTEXT":
            e.text = e.text.replace(old, new)
        else:
            e.dxf.text = e.dxf.text.replace(old, new)


for h in ["17C", "D56", "D63", *(f"{i:X}" for i in range(0x1BE, 0x1CA))]:  # 爬梯整個不見
    E[h].get_layout().delete_entity(E[h])
t = E["3AC"].text
E["3AC"].text = t[: t.index("4. 爬梯")] + t[t.index("5. 入池口") :]
for h in ("13E", "140", "142", "144"):  # 西側排水溝的流向全反
    E[h].dxf.rotation = 90
swap("100.10", "100.70", "2C6", "368", "D51", "D52", "D5B", "D62", "D7B")  # 放流溝起點比孔底高
swap("102.18", "101.70", "2A0", "355", "359", "D4E")  # E6 溝底打錯
swap("寬 3.00 m", "寬 2.00 m", "D5A")
swap("0.40", "0.30", "D67", "3C9")  # 底版厚
d.saveas(C / "output.dxf")
q = rp.make(C / "output.dxf", dry=True)[1]["items"][0]
F = q["facts"]
for name, word in {
    "C1 爬梯整個沒畫": "爬梯",
    "C2 流向箭頭全反": "108.80 降到 103.10",
    "C3 放流溝起點寫錯，短短一段也要查坡度": "由 100.70 到 100.00，算出來是 1/2（50.0%），圖上標的是 7.1%",
    "C4 一個溝底打錯，五條併成一條，回推得出應該是多少": "「101.70」（#2A0）跟別的對不上，5 條都是它。用地面高和溝深回推，應該是 102.18",
    "C5 同一個寬度寫了兩個數字，說得出是哪一個": "2（1 處：#D5A）",
    "C6 底版厚跟需求不一樣": "底版厚寫 0.30，需求是 40cm",
}.items():
    got = q["kind"] == rp.FOUND and any(word in t for t in F)
    n += 1
    ok += got
    print("OK " if got else "錯 ", name, "" if got else F)
for f in ("03_detention/opus56_r2", "02_channel/opus56_r2", "04_site_drainage/opus56", "01_house/opus56"):
    shutil.copytree(R / "cases" / f, x := Path(T) / f.replace("/", "_"), ignore=shutil.ignore_patterns("*.html", "*.png", "*.pdf"))  # fmt: skip
    need = R / "cases" / f.split("/")[0] / "input"
    Q = rp.make(x / "output.dxf", dry=True, need=str(need))[1]["items"]
    got = not any(i["kind"] == rp.FOUND for i in Q)
    n += 1
    ok += got
    print("OK " if got else "錯 ", "沒有埋錯的不出這一題", f, "" if got else [i["facts"] for i in Q if i["kind"] == rp.FOUND])  # fmt: skip
print(f"{ok}/{n}")
