"""用到的技術還跟不跟得上：上網查最新版本、最近更新日和停止支援日，跟這台電腦裝的比。
用法：python tools/tech_check.py
只送出套件名稱，不送專案內容。查完把 docs/技術選型.md 的日期和有變的那幾列改掉。"""

import json, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import outfit  # noqa: E402

TODAY = date.today()


def get(url):
    q = subprocess.run(
        ["curl", "-sSfL", "--compressed", "-m", "40", url], capture_output=True, encoding="utf-8", errors="replace"
    )  # macOS 版 Python 沒有憑證，用系統的 curl
    if q.returncode:
        raise OSError(q.stderr.strip()[-60:])
    return json.loads(q.stdout)


def run(*cmd):
    if not (at := shutil.which(cmd[0])):
        return ""
    q = subprocess.run(
        [at, *cmd[1:]], capture_output=True, encoding="utf-8", errors="replace"
    )  # Windows 上是 claude.cmd，只寫 claude 開不起來
    m = re.search(r"\d+(\.\d+)+", q.stdout + q.stderr)
    return m[0] if m else ""


def pypi(name):
    d = get(f"https://pypi.org/pypi/{name}/json")
    new = d["info"]["version"]
    try:
        have = version(name)
    except PackageNotFoundError:
        have = ""
    return name, have, new, d["urls"][0]["upload_time"][:10]


def nuget(name):
    have = re.search(
        rf'Include="{name}" Version="([^"]+)"', (ROOT / "tools/dwg_src/dwg.csproj").read_text(encoding="utf-8")
    )[1]
    new = [
        v for v in get(f"https://api.nuget.org/v3-flatcontainer/{name.lower()}/index.json")["versions"] if "-" not in v
    ][-1]
    return (
        name,
        have,
        new,
        get(f"https://api.nuget.org/v3/registration5-semver1/{name.lower()}/{new}.json")["published"][:10],
    )


def github(name, repo, *cmd):
    d = get(f"https://api.github.com/repos/{repo}/releases/latest")
    return name, run(*cmd), re.search(r"\d+(\.\d+)+", d["tag_name"])[0], d["published_at"][:10]


def pinned(name, repo, file):
    """程式裡寫死版本的：看有沒有新版。有新版就改網址和指紋，兩個要一起改。"""
    have = re.search(rf"{repo}/releases/download/([^/]+)/", (ROOT / file).read_text(encoding="utf-8"))[1]
    d = get(f"https://api.github.com/repos/{repo}/releases/latest")
    return name, have.removeprefix("v"), d["tag_name"].removeprefix("v"), d["published_at"][:10]


def npm(name, pkg, *cmd):
    new = get(f"https://registry.npmjs.org/{pkg}/latest")["version"]
    return name, run(*cmd), new, ""


def eol(name, slug, have):
    """有停止支援日的：看裝的這一版還剩多久。"""
    d = get(f"https://endoflife.date/api/{slug}.json")
    cyc = next((c for c in d if have == c["cycle"] or have.startswith(c["cycle"] + ".")), None)
    return name, have, d[0]["latest"], "", str(cyc["eol"]) if cyc else ""


def judge(have, new, day, end=""):
    if end and end[:2] == "20":
        left = (date.fromisoformat(end) - TODAY).days
        return f"**已停止支援（{end}）**" if left < 0 else f"快停止支援（{end}）" if left < 270 else f"支援到 {end}"
    if day and (TODAY - date.fromisoformat(day)).days > 365:
        return "**超過一年沒更新，找替代的**"
    if not have:
        return "這台沒裝"
    return "最新" if have == new else "有新版"


def main():
    net = outfit.runtime()[1]  # 真的拿來開別人的 DWG 的那一版，不是編程式的那一版
    jobs = [
        *[(pypi, n) for n in ("ezdxf", "matplotlib", "numpy", "scipy", "shapely", "pillow")],
        (nuget, "ACadSharp"),
        (github, "LibreDWG", "LibreDWG/libredwg", "dwg2dxf", "--version"),
        (pinned, "OpenCAD Studio", "HakanSeven12/OpenCADStudio", "tools/realcad.py"),
        (pinned, "git（Windows 安裝檔下載的）", "git-for-windows/git", "tools/outfit.py"),
        (pinned, "poppler（Windows 安裝檔下載的）", "oschwartz10612/poppler-windows", "tools/outfit.py"),
        (pinned, "LibreDWG（Windows 安裝檔下載的）", "LibreDWG/libredwg", "tools/outfit.py"),
        (pinned, "uv（安裝檔下載的）", "astral-sh/uv", "tools/setup/windows.cmd"),
        (github, "uv", "astral-sh/uv", "uv", "--version"),
        (github, "ruff", "astral-sh/ruff", "uvx", "ruff@latest", "--version"),
        (npm, "Claude Code", "@anthropic-ai/claude-code", "claude", "--version"),
        (npm, "Codex", "@openai/codex", "codex", "--version"),
        (eol, "Python", "python", ".".join(map(str, sys.version_info[:3]))),
        *([(eol, ".NET", "dotnet", net)] if net else []),
    ]

    def one(j):
        try:
            return j[0](*j[1:])
        except Exception as e:
            return j[1], "", "", "", f"查不到（{str(e)[:60] or type(e).__name__}）"

    print(f"查核日期 {TODAY}\n\n| 項目 | 這台裝的 | 最新 | 最近更新 | 結論 |\n|---|---|---|---|---|")
    bad = 0
    with ThreadPoolExecutor(8) as p:
        for name, have, new, day, *end in p.map(one, jobs):
            say = end[0] if end and end[0].startswith("查不到") else judge(have, new, day, *end)
            bad += "**" in say or say.startswith("查不到")
            print(f"| {name} | {have} | {new} | {day} | {say} |")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
