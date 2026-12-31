"""python tools/run_draw.py <工作區> <題號,題號> <模型> ：每題一個隔離資料夾、一個新會話，從零畫圖。
隔離資料夾裡會放一份 AGENTS.md、docs/agent/、交圖標準、審圖標準、零件庫和檢查工具，所以改了 repo 的規則，跑出來的成績就會反映。"""

import json, os, re, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[1]
PY = R / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
PY = (PY if PY.is_file() else Path(sys.executable)).as_posix()  # 寫進給 agent 的指令，Windows 也用 /
rooted = lambda p: re.sub(
    r"^([A-Za-z]):", lambda m: "/" + m[1].lower(), Path(p).as_posix()
)  # Claude Code 的權限規則把 C:\ 寫成 /c/
EXAM = {
    "make_inputs",
    "make_human_edits",
    "run_draw",
    "run_edit",
    "run_review",
    "score",
    "tech_check",
}  # 出題和跑題用的，不給考生
TOOLS = tuple(sorted(p.stem for p in (R / "tools").glob("*.py") if p.stem not in EXAM))
MODELS = os.environ.get("CAD_MODELS", "claude-opus-5-6,gpt-6.3-astra").split(",")  # 出了新的就改這一行，別的地方不用動


def nick(m):
    """模型的簡稱，拿來取檔名：claude-opus-5-6 → opus56，gpt-6.3-astra → gpt63。沒看過的照樣縮，不用先登記。"""
    if q := re.match(r"claude-([a-z]+)-([\d-]+?)(?:-\d{8})?$", m) or re.match(r"(gpt)-([\d.]+)", m):
        return q[1] + re.sub(r"\D", "", q[2])
    return re.sub(r"\W+", "", m)


PROMPT = f"""先跑 `{PY} cad.py can 畫新圖`，照它印的做。需求在 brief.md，可能還有測量資料 csv 或底圖 dwg；交圖標準在 common/cad-standard.md。請讀完，照需求畫出全部的圖。

交付：
1. output.dxf：一個檔案，含全部圖紙（每張一個配置）。
2. notes.md：你做的假設、設計上的決定、文件裡有疑問或互相矛盾的地方、接手的人要先檢查什麼。題目要求的計算也寫在這裡。
3. draw.py：產生 output.dxf 的程式。

接手的人會用 AutoCAD 打開 output.dxf 繼續改。畫完轉圖、看圖，照 `can 查錯` 跑檢查，有錯就改，直到你願意交出去。

規則：只用這個資料夾裡的檔案，不要讀其他資料夾，不要上網，不要安裝套件，中途不能問人。Python 請用 {PY}（已裝 ezdxf、numpy、scipy、shapely、matplotlib）。完成後用幾句話回覆：交了什麼、還有什麼沒做好。"""


def kit(ws, rules=True):
    """把 repo 的規則和工具放進隔離資料夾，路徑跟 repo 裡一樣。rules=False 不給畫圖的規則。"""
    for f in (
        "cad.py",
        "pyproject.toml",
        *(
            ("AGENTS.md", "CLAUDE.md", *(f"docs/agent/{p.name}" for p in (R / "docs/agent").glob("*.md")))
            if rules
            else ()
        ),
        "common/cad-standard.md",
        "checks/審圖標準.md",
        "tools/review_page.html",
        *(f"tools/{t}.py" for t in TOOLS),
    ):
        if (R / f).exists():
            (ws / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(R / f, ws / f)
    shutil.copytree(R / "domains", ws / "domains", dirs_exist_ok=True)
    shutil.copytree(
        R / "tools/dwg_src", ws / "tools/dwg_src", ignore=shutil.ignore_patterns("obj"), dirs_exist_ok=True
    )  # 編好的一起帶，那裡不能上網


def claude(ws, model, usd=12, turns=150, effort="medium"):
    allow = ["Read", "Write", "Edit", "Glob", "Grep"] + [
        f"Bash({b}:*)" for b in (PY, "ls", "cat", "head", "tail", "mkdir", "cd", "echo", "wc", "cp", "sed", "grep")
    ]
    deny = [
        f"{t}(/{rooted(R)}/{d}/**)"
        for t in ("Read", "Edit", "Write")
        for d in ("checks", "cases", "docs", "tools", "edits", "work", "domains")
        if not Path(ws).is_relative_to(R / d)
    ] + ["WebFetch", "WebSearch", "Agent", "Task"]
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("CLAUDE_CODE", "CLAUDE_EFFORT", "CLAUDE_PID")) and k != "CLAUDECODE"
    }
    return [
        "claude",
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--max-turns",
        str(turns),
        "--permission-mode",
        "acceptEdits",
        "--no-session-persistence",
        "--strict-mcp-config",
        "--setting-sources",
        "project,local",
        "--model",
        model,
        "--effort",
        effort,
        "--max-budget-usd",
        str(usd),
        "--allowedTools",
        ",".join(allow),
        "--disallowedTools",
        ",".join(deny),
    ], env


def codex(ws, model, effort="medium", **_):
    return [
        "codex",
        "exec",
        "--json",
        "--skip-git-repo-check",
        "--sandbox",
        "workspace-write",
        "-C",
        str(ws),
        "-m",
        model,
        "-c",
        f'model_reasoning_effort="{effort}"',
        "-",
    ], dict(os.environ)


def run(ws, model, prompt, tag, W, **limit):
    cmd, env = (claude if re.match("claude|opus|sonnet|haiku|fable", model) else codex)(ws, model, **limit)
    t0 = time.time()
    log = W / f"{tag}.jsonl"
    cmd[0] = shutil.which(cmd[0]) or cmd[0]  # Windows 上是 claude.cmd，只寫 claude 開不起來
    with open(log, "w", encoding="utf-8") as o, open(W / f"{tag}.err", "w", encoding="utf-8") as e:
        try:
            rc = subprocess.run(
                cmd, cwd=ws, input=prompt, encoding="utf-8", stdout=o, stderr=e, env=env, timeout=3600
            ).returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    usd = turns = tok = None
    say = ""
    for line in open(log, encoding="utf-8", errors="replace"):
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if j.get("type") == "result":
            usd, turns, say = j.get("total_cost_usd"), j.get("num_turns"), j.get("result", "")
        if j.get("type") == "turn.completed":
            tok = j.get("usage")
        if j.get("type") == "item.completed" and j.get("item", {}).get("type") == "agent_message":
            say = j["item"].get("text", "")
    m = dict(tag=tag, model=model, rc=rc, seconds=round(time.time() - t0), usd=usd, turns=turns, tokens=tok, reply=say)
    (W / f"{tag}.meta.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    print(tag, rc, m["seconds"], "s", usd, flush=True)


def one(job):
    W, case, model = job
    tag = f"{case}_{nick(model)}"
    ws = W / tag
    if ws.exists():
        raise SystemExit(f"{ws} 已存在")
    shutil.copytree(R / "cases" / case / "input", ws)
    kit(ws)
    run(ws, model, PROMPT, tag, W)


if __name__ == "__main__":
    W = Path(sys.argv[1]).resolve()
    W.mkdir(parents=True, exist_ok=True)
    jobs = [(W, c, sys.argv[3]) for c in sys.argv[2].split(",")]
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, jobs))
