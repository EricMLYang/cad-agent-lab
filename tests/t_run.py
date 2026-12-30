"""跑題的隔離資料夾：放進去的規則和工具要齊，在裡面真的畫一張圖、跑完每一支檢查，不能靠 repo 裡的檔。"""

import shutil, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
from run_draw import TOOLS, kit

T = Path(tempfile.mkdtemp())
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def go(*a, code=""):
    q = subprocess.run([sys.executable, *(["-c", code] if code else a)], cwd=T, capture_output=True, text=True)
    return q.returncode, q.stdout + q.stderr


kit(T)
say(
    all(
        (T / f).exists() for f in ("AGENTS.md", "docs/agent/畫新圖.md", "common/cad-standard.md", "checks/審圖標準.md")
    ),
    "規則和標準都在",
)
code, out = go(
    code="import sys; sys.path.insert(0, 'tools'); "
    + "; ".join(
        f"import {t}; assert str(__import__('os').getcwd()) in __import__('os').path.realpath({t}.__file__), {t}.__file__"
        for t in TOOLS
    )
)
say(not code, "每支工具在隔離資料夾裡都載得進來，不是載到 repo 的", out[-300:])
(T / "draw.py").write_text(
    """import sys; sys.path.insert(0, "tools"); from kit import Drawing
D = Drawing("測試工程", date="2026-12-28"); s = D.sheet("T-01", "平面圖", "1:100"); v = D.view(s, (12, 60, 260, 280), (10, 8), 100)
D.pl([(2, 2), (18, 2), (18, 14), (2, 14)], "C-BNDY", True); D.pl([(4, 4), (16, 4)], "C-DRAN"); v.dim((4, 4), (16, 4), (10, 1)); v.note("新設排水溝", (10, 4)); D.save("output.dxf")
""",
    encoding="utf-8",
)
code, out = go("draw.py")
say(not code and (T / "output.dxf").exists(), "用零件庫畫得出一張圖", out[-300:])
for name, a in {
    "轉圖": ("tools/preview.py", "output.dxf", "preview"),
    "交接檢查": ("tools/handoff_check.py", "output.dxf"),
    "對數字": ("tools/number_check.py", "output.dxf", "."),
    "碰撞": ("tools/clash_check.py", "output.dxf"),
    "判讀底圖": ("tools/base_map.py", "output.dxf", "判讀"),
}.items():
    code, out = go(*a)
    say("Traceback" not in out and code in (0, 1), f"{name}跑得起來", out[-300:])
if shutil.which("dotnet"):
    code, out = go("tools/dwg.py", "output.dxf")
    say(not code and (T / "output.dwg").exists(), "轉得出 DWG", out[-300:])
code, out = go("cad.py", "find", "output.dxf", "排水溝")
say(not code and "新設排水溝" in out, "統一入口 cad.py 在那裡也能用", out[-300:])

# 審圖的人：要拿得到底圖和讀圖工具，拿不到畫圖的人的說明
import run_review

C = R / "cases/04_site_drainage"
run_review.pack(T / "審", C / "opus56/output.dxf", C / "input", R / "checks/審圖標準.md")
A = T / "審"
say(
    (A / "base_arch.dxf").exists() and (A / "base_survey.dwg").exists() and (A / "cad.py").exists(),
    "審圖的資料夾有底圖和讀圖工具",
)
say(
    not (A / "notes.md").exists()
    and not (A / "AGENTS.md").exists()
    and not (A / "docs/agent").exists()
    and "不改：" not in (A / "程式檢查.txt").read_text(encoding="utf-8"),
    "不給畫圖的人的說明和理由",
)
t = (A / "程式檢查.txt").read_text(encoding="utf-8")
say("注意：撞到" in t and "沒問題：" in t, "程式查過的事列得出來，碰撞也在裡面", t[:300])
q = subprocess.run([sys.executable, "cad.py", "find", "圖.dxf", "建築線"], cwd=A, capture_output=True, text=True)
say(q.returncode == 0 and "ARCH" in q.stdout, "審圖的人查得到底圖上的東西", q.stdout[-300:] + q.stderr[-300:])
print(f"{sum(r)}/{len(r)}")
