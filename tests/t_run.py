"""跑題的隔離資料夾：放進去的規則和工具要齊，在裡面真的畫一張圖、跑完每一支檢查，不能靠 repo 裡的檔。"""
import shutil, subprocess, sys, tempfile; from pathlib import Path
R = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R/"tools")); from run_draw import TOOLS, kit
T = Path(tempfile.mkdtemp()); r = []
def say(ok, name, more=""): r.append(bool(ok)); print("OK " if ok else "錯 ", name, more if not ok else "")
def go(*a, code=""): q = subprocess.run([sys.executable, *(["-c", code] if code else a)], cwd=T, capture_output=True, text=True); return q.returncode, q.stdout + q.stderr

kit(T); say(all((T/f).exists() for f in ("AGENTS.md", "common/cad-standard.md", "checks/審圖標準.md")), "規則和標準都在")
code, out = go(code="import sys; sys.path.insert(0, 'tools'); " + "; ".join(f"import {t}; assert str(__import__('os').getcwd()) in __import__('os').path.realpath({t}.__file__), {t}.__file__" for t in TOOLS)); say(not code, "每支工具在隔離資料夾裡都載得進來，不是載到 repo 的", out[-300:])
(T/"draw.py").write_text("""import sys; sys.path.insert(0, "tools"); from kit import Drawing
D = Drawing("測試工程", date="2026-12-28"); s = D.sheet("T-01", "平面圖", "1:100"); v = D.view(s, (12, 60, 260, 280), (10, 8), 100)
D.pl([(2, 2), (18, 2), (18, 14), (2, 14)], "C-BNDY", True); D.pl([(4, 4), (16, 4)], "C-DRAN"); v.dim((4, 4), (16, 4), (10, 1)); v.note("新設排水溝", (10, 4)); D.save("output.dxf")
""", encoding="utf-8"); code, out = go("draw.py"); say(not code and (T/"output.dxf").exists(), "用零件庫畫得出一張圖", out[-300:])
for name, a in {"轉圖": ("tools/preview.py", "output.dxf", "preview"), "交接檢查": ("tools/handoff_check.py", "output.dxf"), "對數字": ("tools/number_check.py", "output.dxf", "."), "碰撞": ("tools/clash_check.py", "output.dxf"), "判讀底圖": ("tools/base_map.py", "output.dxf", "判讀")}.items():
    code, out = go(*a); say("Traceback" not in out and code in (0, 1), f"{name}跑得起來", out[-300:])
if shutil.which("dotnet"): code, out = go("tools/dwg.py", "output.dxf"); say(not code and (T/"output.dwg").exists(), "轉得出 DWG", out[-300:])
shutil.rmtree(T); print(f"{sum(r)}/{len(r)}")
