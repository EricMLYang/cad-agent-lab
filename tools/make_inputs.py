"""產生題目的測量資料（全部合成，不是真實基地）。"""

import csv, math
from pathlib import Path
import numpy as np

R = Path(__file__).resolve().parents[1] / "cases"
# 02 排水溝：三段折線，兩個轉折點
P = [(251300.0, 2751800.0)]
for L, az in [(80, 72), (60, 95), (60, 84)]:
    a = math.radians(az)
    P.append((P[-1][0] + L * math.sin(a), P[-1][1] + L * math.cos(a)))


def at(s):
    for i, L in enumerate((80, 60, 60)):
        if s <= L or i == 2:
            t = s / L
            return P[i][0] + t * (P[i + 1][0] - P[i][0]), P[i][1] + t * (P[i + 1][1] - P[i][1])
        s -= L


rng = np.random.default_rng(27)
rows = []
for s in range(0, 201, 20):
    e, n = at(s)
    inv = 12.55 - 0.0070 * s + rng.normal(0, 0.04)
    top = 14.16 - 0.0060 * s
    l, r = top + rng.normal(0, 0.05), top + 0.06 + rng.normal(0, 0.05)
    if s == 80:
        r -= 1.0  # 藏的矛盾：右岸測點少 1 m
    rows.append([s, f"{e:.3f}", f"{n:.3f}", f"{l:.2f}", f"{r:.2f}", f"{inv:.2f}"])
with open(R / "02_channel/input/survey.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow("sta e n left_bank right_bank invert".split())
    w.writerows(rows)


# 03 地形：往南偏東下坡
def z(x, y):
    return (
        99.6
        + 0.205 * y
        - 0.012 * (x - 30)
        + 0.55 * math.sin(x / 11) * math.cos(y / 13)
        + 0.0009 * (y - 20) ** 2 * (y > 20)
    )


rng = np.random.default_rng(3)
pts = []
for x in np.arange(-4, 69, 6):
    for y in np.arange(-4, 65, 6):
        a, b = x + rng.uniform(-1.5, 1.5), y + rng.uniform(-1.5, 1.5)
        pts.append((a, b, z(a, b) + rng.normal(0, 0.03)))
with open(R / "03_detention/input/topo.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow("xyz")
    w.writerows([f"{v:.2f}" for v in p] for p in pts)
with open(R / "03_detention/input/boundary.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow("xy")
    w.writerows([(2, 2), (57, 1), (58, 30), (54, 56), (6, 58), (1, 32)])
print(rows)
print(
    [round(z(*p), 1) for p in [(14, 22), (46, 22), (46, 42), (14, 42), (30, 6), (45, 14), (60, 10), (30, 50)]], len(pts)
)
