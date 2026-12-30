"""文件和公開的檔：連結的檔案都在、表格每列欄數一樣；會進 git 的檔不能有個人路徑或信箱（這個 repo 是公開的）。"""

import re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[1]
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def heads(text):
    """GitHub 給每個標題的段落名稱：小寫，標點拿掉，空格換成減號。"""
    t = re.sub(r"```.*?```", "", text, flags=re.S)
    return {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", t, re.M)}


def faults(text, here):
    """一份 Markdown 裡壞掉的連結（檔案不在、段落不在）和欄數不合的表格。"""
    out = []
    for l in re.findall(r"\]\(([^)\s]+)\)", re.sub(r"`[^`\n]*`", "", text)):
        if re.match(r"https?:|mailto:", l):
            continue
        f, _, at = l.partition("#")
        if f and not (here / f).exists():
            out.append(f"沒有這個檔：{l}")
        elif at and (not f or f.endswith(".md")):
            if at not in heads((here / f).read_text(encoding="utf-8") if f else text):
                out.append(f"沒有這一段：{l}")
    n = None
    for i, line in enumerate(text.splitlines(), 1):
        if not line.startswith("|"):
            n = None
            continue
        k = len(re.findall(r"(?<!\\)\|", line))
        n = n or k
        if k != n:
            out.append(f"第 {i} 行的表格有 {k - 1} 欄，上面是 {n - 1} 欄")
    return out


def private(text):
    return [
        m[0]
        for m in re.finditer(
            r"/(?:Users|home)/\w[\w.-]*|/private/tmp/\w+|[\w.+-]+@[\w-]+\.[\w.-]*\w",
            re.sub(r"https?://[^\s)\"'>]+", "", text),
        )
        if m[0] != "noreply@anthropic.com"
    ]


files = [
    R / f
    for f in subprocess.run(
        ["git", "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard"],
        cwd=R,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
] or [
    p for p in R.rglob("*") if p.is_file() and not {".venv", ".cache", "work", ".git"} & set(p.relative_to(R).parts)
]  # 下載 zip 的沒有 git
bad = {
    str(f.relative_to(R)): q
    for f in files
    if f.suffix == ".md" and f.exists() and (q := faults(f.read_text(encoding="utf-8"), f.parent))
}
say(len(files) > 50 and not bad, "每份文件的連結都在、表格對得齊", bad)
bad = {
    str(f.relative_to(R)): q[:3]
    for f in files
    if f.suffix in (".md", ".py", ".json", ".csv", ".txt", ".html", ".dxf", ".cs", ".csproj")
    and f.exists()
    and f != Path(__file__).resolve()
    and (q := private(f.read_text(encoding="utf-8", errors="ignore")))
}
say(not bad, "會公開的檔裡沒有個人路徑或信箱", bad)
say(
    len(faults("[a](README.md) [b](沒有.md) [c](README.md#沒有這段)\n\n| a | b |\n|---|---|\n| 1 |\n", R)) == 3
    and not faults("[a](README.md#1-怎麼開始) `[c](d)`\n\n| a | b |\n|---|---|\n| 1 \\| 2 | 3 |\n", R),
    "壞連結、連到不存在的段落、少一欄都報得出來，沒壞的不報",
)
say(
    len(private("放在 /Users/someone/x，信箱 a.b@example.com")) == 2
    and not private("tools/kit.py、D-01@1:300、noreply@anthropic.com、https://a.gov.tw/home/Laws/x"),
    "個人路徑和信箱報得出來，一般的字不報",
)


def told(text):
    """文件裡教人打的指令：[(指令, [用到的選項])]。"""
    out = []
    for line in text.replace("\\\n", " ").splitlines():
        for m in re.finditer(r"cad\.py((?: --domain \S+)?) ([a-z]+)([^`#|]*)", line):
            out.append((m[2], re.findall(r"(?<=\s)--[a-z][a-z-]*", m[3])))
    return out


old = ("docs/測試紀錄/", "docs/research/", "cases/", "edits/")  # 寫當時的事，不用跟著改
now = {str(f.relative_to(R)): f.read_text(encoding="utf-8") for f in files if f.suffix == ".md" and f.exists()}
now = {k: v for k, v in now.items() if not k.startswith(old)}
used = {(v, o) for t in now.values() for v, O in told(t) for o in (*O, "")}
with ThreadPoolExecutor() as pool:
    verbs = sorted({v for v, _ in used})
    cli = lambda v: subprocess.run([sys.executable, "cad.py", v, "--help"], cwd=R, capture_output=True, text=True)
    help_ = dict(zip(verbs, pool.map(cli, verbs)))
wrong = sorted(
    f"{v} {o}".strip()
    for v, o in used
    if help_[v].returncode or o and not re.search(rf"(?<![\w-]){o}(?![\w-])", help_[v].stdout)
)
say(len(verbs) > 20 and not wrong, "文件教的每個指令和選項，cad.py 真的有", wrong)
gone = sorted(
    {f"{k}：{m}" for k, t in now.items() for m in re.findall(r"(?:tools|tests)/\w+\.py", t) if not (R / m).exists()}
)
say(not gone, "文件提到的程式檔都在", gone)
# 實用度：最新那份紀錄每一項的分數加起來，要等於它自己、README 和 HANDOFF 寫的總分；有哪幾項、叫什麼，照能力等級那一份
# 智能需求是五件事各 0～2 分，其他的只有 0、2、4、7、10
last = sorted((R / "docs/測試紀錄").glob("*_實用度*.md"))[-1]  # 同一天評第二次的叫「實用度第四次」
rule = (R / "docs/能力等級.md").read_text(encoding="utf-8")
items = re.findall(r"^\| \*\*(\d+) ([^*]+)\*\*", rule, re.M)
full = 10 * len(items)
mark = re.findall(r"^\| (\d+) ([^|]+?) \| \*\*(\d+)\*\* \|", last.read_text(encoding="utf-8"), re.M)
total = str(sum(int(b) for *_, b in mark))
wrote = {
    f.name: re.findall(p, f.read_text(encoding="utf-8"))[:1]
    for f, p in (
        (last, rf"\*\*(\d+) 分，滿分 {full}\b"),
        (R / "README.md", rf"實用度：(\d+) 分，滿分 {full}\b"),
        (R / "docs/HANDOFF.md", rf"自己評 (\d+) 分（滿分 {full}\b"),
    )
}
say(
    len(items) > 10
    and [(a, k) for a, k, _ in mark] == items
    and {b for _, k, b in mark if k != "智能需求"} <= {"0", "2", "4", "7", "10"}
    and all(int(b) <= 10 for *_, b in mark)
    and all(v == [total] for v in wrote.values()),
    "實用度的總分跟每個面向加起來一樣，面向照能力等級那一份，三個地方寫的都一致",
    (mark, total, wrote),
)
print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
