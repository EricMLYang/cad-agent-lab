"""第一次來的 agent：一頁看完能做什麼，要做哪一件再讀那一頁。每個指令都要有人寫到，寫的跟真的一樣；還沒安裝、在別的資料夾、被沙盒關著也要通。"""

import json, os, re, shlex, shutil, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp()).resolve()
sys.path[:0] = [str(R), str(R / "tools")]
import cad, can, index

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def go(*a, cwd=R, bare=False, root=R):
    q = subprocess.run([sys.executable, *(["-S", "-E"] if bare else []), str(root / "cad.py"), *a], cwd=cwd, capture_output=True, encoding="utf-8")  # fmt: skip
    return q.returncode, q.stdout, q.stderr


read = lambda f: (R / f).read_text(encoding="utf-8")
P = can.pages()
jobs = [c["name"] for c in P if c["name"] not in can.HELP]
rules, first, people = read("AGENTS.md"), read("docs/agent/README.md"), read("README.md")

# ---- 能力都有記錄，而且跟真的一樣 ----
told, real = {v for c in P for v in can.verbs(c)} - {"python"}, {*cad.READ, *cad.KEEP, *cad.RUN} - {"can"}
say(told == real, f"{len(real)} 個指令都有一頁寫到，沒有的指令不會寫", (sorted(real - told), sorted(told - real)))
bad = [(c["name"], k) for c in P for k in ("say", "run", "tried", "care") if not c[k]]
say(len(P) == len(can.ORDER) == len({c["name"] for c in P}) and not bad, "每一頁開頭都說得出：他會說、先跑、試到哪裡、小心", (bad, [c["name"] for c in P]))  # fmt: skip
listed = re.search(r"^能做的：(.+?)。", rules, re.M)[1].split("、")
say(
    listed == jobs and all(f"「{n}」" in rules for n in can.HELP),
    "AGENTS.md 列的跟頁數一樣，順序也一樣",
    (listed, jobs),
)
say(first == can.index(P), "docs/agent/README.md 是最新的（改了某一頁的開頭，要跑 python cad.py can --write）")
lost = [n for n in jobs if f"](docs/agent/{n}.md)" not in people]
say("](docs/agent/README.md)" in "\n".join(people.splitlines()[:5]) and not lost, "README 一開頭就告訴 agent 去哪裡看；給人看的那張表每一件都有", lost)  # fmt: skip
pages = {c["name"]: c["body"] for c in P}
wrong = [(k, m) for k, t in {"AGENTS.md": rules, "README": first, **pages}.items() for m in re.findall(r"`(?:python cad\.py )?can ([^`\s]+)`", t) if m not in pages and m not in ("--write", "那一件")]  # fmt: skip
say(not wrong, "叫人去看的那一頁真的有", wrong)

# ---- 每次都要讀的要短 ----
c, whole, e = go("can")
say(c == 0 and all(f"{n}｜" in whole for n in jobs), "can 印得出全部的事", e[-300:])
size = {"AGENTS.md": len(rules), "can": len(whole), **{n: len(t) for n, t in pages.items()}}
long = {k: n for k, n in size.items() if n > {"AGENTS.md": 2000, "can": 3000}.get(k, 4000)}
say(not long, "AGENTS.md 兩千字以內、can 一頁印完、每一件一頁", long)

# ---- 找得到要的那一頁 ----
hit = lambda w: [c["name"] for c in can.pick(P, w)]
want = {"改圖": "改圖", "edit": "改圖", "marks": "改圖", "map": "看圖", "review": "給人審", "comments": "審查意見", "會議紀錄": "審查意見", "deliver": "版本和交件", "autocad": "AutoCAD", "new": "畫新圖"}  # fmt: skip
bad = {w: hit(w) for w, n in want.items() if hit(w) != [n]}
say(not bad, "用事情的名字、指令、使用者的說法都找得到那一頁", bad)
c, o, e = go("can", "天氣")
say(c == 1 and "改圖" in e, "沒有的事說沒有，列出有哪些", (c, o, e))
c, o, e = go("can", "--json")
L = json.loads(o)
say(c == 0 and [x["name"] for x in L] == list(pages) and all({"say", "run", "tried", "care"} <= set(x) for x in L), "給程式讀的也有", o[:200])  # fmt: skip

# ---- 還沒安裝、路徑有中文和空格 ----
N = T / "某某 社區/cad-agent-lab"
for f in ("cad.py", "AGENTS.md", "tools/can.py", "pyproject.toml", *(str(p.relative_to(R)) for p in (R / "docs/agent").glob("*.md"))):  # fmt: skip
    (N / f).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(R / f, N / f)
c, o, e = go("can", bare=True, root=N, cwd=N)
say(c == 0 and "還沒安裝" in o and can.SETUP in o and (R / can.SETUP.split()[-1]).is_file(), "還沒安裝也印得出能做什麼，並說怎麼裝", (c, o[:300], e[-300:]))  # fmt: skip
c, o, e = go("map", "圖.dxf", bare=True, root=N, cwd=N)
say(c == 1 and can.SETUP in e and "Traceback" not in e, "還沒安裝就下別的指令，會說要先跑哪一個安裝檔", (c, e[-300:]))
old = "/usr/bin/python3"
if sys.platform == "darwin" and subprocess.run([old, "-V"], capture_output=True).returncode == 0:
    q = subprocess.run([old, "-S", str(N / "cad.py"), "can", "改圖"], capture_output=True, encoding="utf-8")
    say(q.returncode == 0 and "# 改圖" in q.stdout, "Mac 自己帶的舊 Python 也跑得動", q.stderr[-300:])

# ---- 在別的資料夾：照它印的打就對 ----
c, o, e = go("can", root=N, cwd=T)
line = re.search(r"^指令前面都要加 (.+?)(?:（|$)", o, re.M)[1]
words = shlex.split(line)
say(words[-1] == (N / "cad.py").as_posix() and '"' in line, "在別的資料夾會給完整路徑，有空格的加引號", line)
q = subprocess.run([sys.executable, *words[1:], "can", "看圖"], cwd=T, capture_output=True, encoding="utf-8")
say(q.returncode == 0 and "# 看圖" in q.stdout, "照抄就跑得動", q.stderr[-300:])
say(all(l in read(".github/workflows/test.yml") for l in ("tools/setup/windows.cmd", ".venv/Scripts/python.exe cad.py map cases/04_site_drainage/opus56/output.dxf") if l in first), "上手區教的安裝和第一個指令，每次推上去都在 Windows 真的打一次")  # fmt: skip

# ---- 沙盒只准寫某些地方 ----
real_tmp, os.environ["CAD_CACHE"] = tempfile.TemporaryFile, ""


def shut(*a, dir=None, **k):
    if dir and (Path(dir) == R / ".cache" or Path(dir) == Path.home() / ".matplotlib"):
        raise PermissionError(1, "Operation not permitted", str(dir))
    return real_tmp(*a, dir=dir, **k)


tempfile.TemporaryFile = shut
d = index.room()
os.environ.pop("MPLCONFIGDIR", None)
index.font_list()
say(d.is_relative_to(tempfile.gettempdir()) and os.environ.pop("MPLCONFIGDIR", ""), "這個資料夾不准寫的時候，索引和字型清單換到暫存區", d)  # fmt: skip
tempfile.TemporaryFile = real_tmp
say(index.room() == R / ".cache", "平常還是放在這個資料夾")
do = "import cad; cad.go = lambda a: open_(); open_ = lambda: (_ for _ in ()).throw(PermissionError(13, 'Permission denied', '某處/索引.json')); raise SystemExit(cad.main(['map']))"
q = subprocess.run([sys.executable, "-c", do], cwd=R, capture_output=True, encoding="utf-8")
say(q.returncode == 2 and "寫不進去：某處/索引.json" in q.stderr and "Traceback" not in q.stderr, "哪裡都不准寫，就說是哪個檔、怎麼辦，不印一大串", q.stderr[-300:])  # fmt: skip
print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
