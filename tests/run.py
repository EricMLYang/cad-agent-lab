"""改了 tools/ 裡的程式就跑這個：python tests/run.py（不到一分鐘，不花錢）。
先確認每支工具都載得進來，再同時跑 t_*.py；每個測試最後一行是「過幾項/共幾項」，沒過的會列出來。"""
import re, subprocess, sys; from datetime import date; from pathlib import Path
R = Path(__file__).resolve().parents[1]; ONCE = {"make_inputs", "make_human_edits"}   # 這兩支一載入就會改寫考題，不要碰
load = "import sys, importlib; sys.path.insert(0, 'tools'); importlib.import_module(sys.argv[1])"; jobs = {f"載入 {p.name}": [sys.executable, "-c", load, p.stem] for p in sorted((R/"tools").glob("*.py")) if p.stem not in ONCE}
jobs |= {f"測試 {p.name}": [sys.executable, str(p)] for p in sorted((R/"tests").glob("t_*.py"))}
run = {k: subprocess.Popen(c, cwd=R, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for k, c in jobs.items()}; bad = 0
for k, p in run.items():
    out = p.communicate()[0].strip().splitlines(); last = out[-1] if out else ""; a, _, b = last.partition("/"); good = p.returncode == 0 and (k.startswith("載入") or a == b != ""); bad += not good
    print("過  " if good else "沒過", k, last if k.startswith("測試") else ""); [print("      ", l[:200]) for l in (out[-3:] if p.returncode else [l for l in out if l.startswith("錯")])] if not good else None
day = date.fromisoformat(re.search(r"查核日期：(\d{4}-\d\d-\d\d)", (R/"docs/技術選型.md").read_text(encoding="utf-8"))[1]); old = (date.today() - day).days
if old > 90: print(f"提醒：技術選型 {old} 天沒查了，跑 python tools/tech_check.py，再更新 docs/技術選型.md")
sys.exit(f"{bad} 項沒過" if bad else 0)
