"""改了 tools/ 裡的程式就跑這個：python tests/run.py（不花錢）。只跑幾支就寫名字：python tests/run.py vault cad
先確認每支工具單獨都載得進來，再同時跑 t_*.py；每個測試最後一行是「過幾項/共幾項」，沒過的會列出來。"""

import json, os, re, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

R = Path(__file__).resolve().parents[1]
SLOW = R / ".cache/test_seconds.json"  # 上次每支跑多久，久的先跑
ONCE = {"make_inputs", "make_human_edits"}  # 這兩支一載入就會改寫考題，不要碰
LOAD = """
import importlib, sys, traceback
sys.path.insert(0, "tools"); names = sys.argv[1:]; bad = 0
for n in names:
    for k in names: sys.modules.pop(k, None)   # 每支都要能單獨載入，不能靠別支先載過
    try: importlib.import_module(n)
    except Exception: bad += 1; print("錯 ", n, traceback.format_exc().strip().splitlines()[-1])
print(f"{len(names) - bad}/{len(names)}")
"""


def run(job):
    name, cmd = job
    t = time.time()
    with tempfile.TemporaryDirectory() as c:  # 測試的索引和暫存用完就丟，不要留在使用者的電腦
        p = subprocess.run(cmd, cwd=R, capture_output=True, text=True, env={**os.environ, "CAD_CACHE": c, "TMPDIR": c})
    out = (p.stdout + p.stderr).strip().splitlines()
    last = next((l for l in reversed(p.stdout.splitlines()) if re.fullmatch(r"\d+/\d+", l.strip())), "")
    a, _, b = last.partition("/")
    good = p.returncode == 0 and a == b != ""
    show = [] if good else [l for l in out if l.startswith("錯")] or out[-4:]
    return name, good, last or "沒有跑完", time.time() - t, show


def main(only):
    tools = [p.stem for p in sorted((R / "tools").glob("*.py")) if p.stem not in ONCE]
    jobs = {} if only else {"載入每一支工具": [sys.executable, "-c", LOAD, *tools]}
    for p in sorted((R / "tests").glob("t_*.py")):
        if not only or p.stem[2:] in only or p.stem in only:
            jobs[p.stem[2:]] = [sys.executable, str(p)]
    old = json.loads(SLOW.read_text()) if SLOW.is_file() else {}
    order = sorted(jobs.items(), key=lambda j: -old.get(j[0], 99))
    t = time.time()
    with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) // 2)) as pool:  # 很多測試自己還會再開程序，全部一起跑反而慢
        done = {}
        for name, good, last, sec, show in pool.map(run, order):
            done[name] = sec
            print("過  " if good else "沒過", f"{name}　{last}　{sec:.1f} 秒", flush=True)
            for l in show:
                print("      ", l[:220])
                old["bad"] = 1
    bad = old.pop("bad", 0)
    SLOW.parent.mkdir(exist_ok=True)
    SLOW.write_text(json.dumps({**old, **done}, ensure_ascii=False))
    print(f"{len(done)} 支，{time.time() - t:.0f} 秒")
    day = re.search(r"查核日期：(\d{4}-\d\d-\d\d)", (R / "docs/技術選型.md").read_text(encoding="utf-8"))[1]
    days = (date.today() - date.fromisoformat(day)).days
    if days > 90:
        print(f"提醒：技術選型 {days} 天沒查了，跑 python tools/tech_check.py，再更新 docs/技術選型.md")
    return "有測試沒過" if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
