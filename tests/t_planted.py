"""回歸題：兩份圖各埋 10 個錯，20 個現在程式都抓得到，改工具不能退步。"""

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
            "A5 少一張圖": "沒有任何視窗照到",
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
            "B5 少一張圖": "沒有任何視窗照到",
            "B6 淨寬留著舊值": "淨寬寫 1.80",
            "B7 座標抄錯一個字": "251425.856",
            "B8 指北針轉歪": "指北針轉了 18.0",
            "B9 視窗比例不對": "視窗是 1:60",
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
print(f"{ok}/{n}")
