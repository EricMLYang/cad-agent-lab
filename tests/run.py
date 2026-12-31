"""改了 tools/ 裡的程式就跑這個：python tests/run.py（不花錢）。只跑幾支就寫名字：python tests/run.py vault cad
分成幾份各自跑：--part 1/3（照上次整套跑的秒數分平均，幾份不用同時開始）；同時跑幾支：-j 2，不寫就用一半的核心。
先確認每支工具單獨都載得進來，再同時跑 t_*.py；每個測試最後一行是「過幾項/共幾項」，沒過的會列出來；這台電腦少了程式、沒有測到的也會說。"""

import argparse, json, os, re, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import outfit  # noqa: E402, F401　doctor --get 補的程式，測試也要用得到

GITHUB = os.environ.get("GITHUB_ACTIONS")
SLOW = R / ".cache/test_seconds.json"  # 上次整套跑，每支花多久：久的先跑，也照這個分份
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
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as c:  # 測試的索引和暫存用完就丟，不要留在使用者的電腦
        p = subprocess.run(
            cmd,
            cwd=R,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "CAD_CACHE": c, "TMPDIR": c, "TEMP": c, "TMP": c, "PYTHONUTF8": "1"},
        )
    out = (p.stdout + p.stderr).strip().splitlines()
    last = next((l for l in reversed(p.stdout.splitlines()) if re.fullmatch(r"\d+/\d+", l.strip())), "")
    a, _, b = last.partition("/")
    good = p.returncode == 0 and a == b != ""
    show = [] if good else [l for l in out if l.startswith("錯")] or out[-12 if GITHUB else -4 :]
    show += [l for l in p.stdout.splitlines() if re.match("略過|沒裝", l)]  # 少了什麼程式、哪一段沒有測到，不能當成過了
    return name, good, last or "沒有跑完", time.time() - t, show


def share(order, old, part):
    """第幾份/分成幾份：久的先放，每次放進目前最輕的那一份。"""
    i, n = map(int, part.split("/"))
    bins = [[0, []] for _ in range(n)]
    for j in order:
        b = min(bins, key=lambda b: b[0])
        b[0] += old.get(j[0], 20)
        b[1].append(j)
    return bins[i - 1][1]


def main(argv):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("only", nargs="*", metavar="名字")
    a.add_argument("--part", metavar="1/3")
    a.add_argument("-j", type=int, default=max(2, (os.cpu_count() or 4) // 2))
    a = a.parse_args(argv)
    only = a.only
    tools = [p.stem for p in sorted((R / "tools").glob("*.py")) if p.stem not in ONCE]
    jobs = {} if only else {"載入每一支工具": [sys.executable, "-c", LOAD, *tools]}
    for p in sorted((R / "tests").glob("t_*.py")):
        if not only or p.stem[2:] in only or p.stem in only:
            jobs[p.stem[2:]] = [sys.executable, str(p)]
    if lost := [
        x for x in only if f"t_{x.removeprefix('t_')}.py" not in {p.name for p in (R / "tests").glob("t_*.py")}
    ]:
        return f"沒有叫「{'、'.join(lost)}」的測試，一支都沒有跑。分成幾份寫 --part 1/3"
    try:
        old = json.loads(SLOW.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # 還沒跑過，或另一份正在寫
        old = {}
    order = sorted(jobs.items(), key=lambda j: -old.get(j[0], 99))
    order = share(order, old, a.part) if a.part else order
    t = time.time()
    with ThreadPoolExecutor(a.j) as pool:  # 很多測試自己還會再開程序，全部一起跑反而慢
        done = {}
        for name, good, last, sec, show in pool.map(run, order):
            done[name] = sec
            state = "沒過" if not good else "略過" if last == "0/0" else "過  "
            print(state, f"{name}　{last}　{sec:.1f} 秒", flush=True)
            for l in show:
                print("      ", l[:220])
            old["bad"] = old.get("bad") or not good
            if not good and GITHUB:  # 寫成註記：不用登入 GitHub，也看得到是哪一支、哪一項沒過
                note = "\n".join(l[:400] for l in show[:14]).replace("%", "%25").replace("\r", "").replace("\n", "%0A")
                print(f"::error title=沒過 {name} {last}::{note}", flush=True)
    bad = old.pop("bad", 0)
    if not only and not a.part:  # 只跑一部分的不改寫：秒數一變，還沒跑的那幾份會重新分，有的跑兩次、有的沒跑到
        SLOW.parent.mkdir(exist_ok=True)
        half = SLOW.with_suffix(f".{os.getpid()}")  # 別的視窗可能正在讀，寫好才換上去
        half.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
        try:
            half.replace(SLOW)
        except OSError:  # Windows：另一份剛好在讀
            half.unlink(missing_ok=True)
    print(f"{len(done)} 支，{time.time() - t:.0f} 秒" + (f"；第 {a.part} 份，全部 {len(jobs)} 支" if a.part else ""))
    day = re.search(r"查核日期：(\d{4}-\d\d-\d\d)", (R / "docs/技術選型.md").read_text(encoding="utf-8"))[1]
    days = (date.today() - date.fromisoformat(day)).days
    if days > 90:
        print(f"提醒：技術選型 {days} 天沒查了，跑 python tools/tech_check.py，再更新 docs/技術選型.md")
    return "有測試沒過" if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
