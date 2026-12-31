"""第一次來的 agent 先跑這個：能做什麼、使用者會怎麼說、先跑哪個指令、要小心什麼，一頁。
    python cad.py can              全部
    python cad.py can 改圖         那一件怎麼做，動手前先讀。打指令的名字也可以：can edit
    python cad.py can --json       給程式讀的
還沒安裝也能跑。每一件是 docs/agent/ 裡的一頁，開頭五行照格式寫，就會出現在這裡；改了開頭跑 can --write 重寫那裡的目錄。"""

import argparse, json, os, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = ROOT / "docs/agent"
ORDER = "看圖 查錯 改圖 畫新圖 底圖 審查意見 AutoCAD 給人審 換agent審 比答案 版本和交件 查規定 接手 補正 維護".split()
HELP = ("補正", "維護")  # 不是使用者會叫你做的事，另外列
FIELD = {"他會說": "say", "先跑": "run", "也用到": "also", "試到哪裡": "tried", "小心": "care"}
TOP = """讀、查、改、畫 DWG 和 DXF，也收審查意見、寫回覆表。土木、水利、水保、建築的圖都讀得動，全部在這台電腦上跑，不用 AutoCAD。
**還在試用**：沒有人在 AutoCAD 開過它畫的圖，也沒有技師看過，不能拿去做真實案子。"""
NOT = "只有 PDF 或掃描圖的不行，要 DWG 或 DXF。結構配筋、邊坡穩定、歷線演算、Revit 不做。"
SETUP = {"nt": "tools/setup/windows.cmd"}.get(
    os.name, "bash tools/setup/mac.sh"
)  # Git Bash 會吃掉反斜線，PowerShell 兩種都收
# 這支不能用新語法，也不能載入別的套件：還沒安裝、只有舊的 Python 也要跑得動


def pages():
    """[{name, say, run, also, tried, care, body}]，照 ORDER 排，沒列到的接在後面。"""
    out = []
    for f in PAGES.glob("*.md") if PAGES.is_dir() else []:
        if f.name == "README.md":
            continue
        t = f.read_text(encoding="utf-8")
        card = {"name": f.stem, **dict.fromkeys(FIELD.values(), ""), "body": t}
        for k, v in re.findall(r"^- \*\*(.+?)\*\*：(.*)$", t.split("\n\n", 2)[1] if "\n\n" in t else "", re.M):
            if k in FIELD:
                card[FIELD[k]] = v.strip()
        out.append(card)
    return sorted(out, key=lambda c: (ORDER.index(c["name"]) if c["name"] in ORDER else len(ORDER), c["name"]))


def verbs(card):
    """這一頁開頭寫到哪些指令。"""
    return re.findall(r"`([a-z]+)", card["run"] + " " + card["also"])


def pick(P, word):
    """名字一樣的；沒有就找先跑的指令、名字、也用到的指令、說法、內文裡有這個字的，先找到的算。"""
    w = word.strip().lower()
    for hit in (
        lambda c: w == c["name"].lower(),
        lambda c: re.match(rf"`{re.escape(w)}[ `]", c["run"]),
        lambda c: w in re.findall(r"`([a-z]+)", c["run"]) or w in c["name"].lower(),
        lambda c: w in verbs(c),
        lambda c: w in c["say"].lower(),
        lambda c: w in c["body"].lower(),
    ):
        if L := [c for c in P if hit(c)]:
            return L
    return []


def entry():
    """這台電腦上，cad.py 要怎麼打。不在這個資料夾裡就給完整的路徑。"""
    here = Path.cwd().resolve() == ROOT
    py = ROOT / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    cut = lambda p: p.relative_to(ROOT).as_posix() if here else p.as_posix()
    L = [cut(py) if py.is_file() else "python" if os.name == "nt" else "python3", cut(ROOT / "cad.py")]
    return " ".join(f'"{x}"' if re.search(r"[^\w./:~-]", x) else x for x in L)


def brief(P):
    """一頁印完的那張表。"""
    go = entry()
    L = [TOP, ""]
    if not (ROOT / ".venv").exists():
        L += [f"**還沒安裝**：到 {ROOT.as_posix()} 跑 {SETUP}。要連網，1～3 分鐘，不用管理員權限。", ""]
    L += [
        f"指令前面都要加 {go}" + ("（PowerShell 再加一個 & 在最前面）" if os.name == "nt" and go[0] == '"' else ""),
        "",
    ]
    for c in P:
        if c["name"] not in HELP:
            L.append(f"{c['name']}｜{c['say']}\n    先跑 {c['run']}\n    小心：{c['care']}")
    L += [
        "",
        "**動手前先跑 can 那一件**（像 can 改圖），印出怎麼做、試到哪裡。哪個指令怎麼用加 --help；什麼都不加，列出全部指令。",
        "程式看錯了：can 補正。要改這個工具本身：can 維護。",
        NOT,
    ]
    return "\n".join(L)


def index(P):
    """docs/agent/README.md：只拿到網址的 agent，看這一頁就知道能做什麼、怎麼裝。"""
    link = lambda c: f"[{c['name']}]({c['name']}.md)"
    row = lambda c: f"| {link(c)} | {c['say']} | {c['run']} | {c['tried']} | {c['care']} |"
    return "\n".join(
        [
            "# agent 上手區",
            "",
            "> 給 AI agent 看的；人看 [README](../../README.md)。這一頁由 `python cad.py can --write` 產生，要改就改各頁開頭那幾行。",
            "",
            TOP,
            "",
            "## 第一次來",
            "",
            "1. **下載**：`git clone https://github.com/EricMLYang/cad-agent-lab`，到那個資料夾裡下指令。",
            "2. **安裝**：Windows 跑 `tools/setup/windows.cmd`，Mac 跑 `bash tools/setup/mac.sh`。1～3 分鐘、最多 600 MB，不用管理員權限，不會停下來問問題。**要連網**，你的沙盒擋住的話，請使用者准許這一個指令。裝好會印「裝好了」，前面列的是還缺什麼：缺的只有那一項不能做。要看全部，跑 `doctor`。",
            "3. **讀規矩**：[`AGENTS.md`](../../AGENTS.md)，一千多字。在那個資料夾開的 agent 會自己讀到，在別的地方開的自己讀一次。",
            "4. **試一次**：Windows 打 `.venv/Scripts/python.exe cad.py map cases/04_site_drainage/opus56/output.dxf`，Mac 打 `.venv/bin/python cad.py map cases/04_site_drainage/opus56/output.dxf`，兩秒就說出這張圖有什麼。下面都簡寫成 `python cad.py`，這台電腦的 `python` 找不到，就照這裡的打。",
            "5. **做事**：`python cad.py can` 印出下面這張表；**動手前先跑 `can 改圖` 這樣**，印出那一件怎麼做。",
            "6. **給使用者第一個結果**：`python cad.py review 他的圖.dwg --open`，瀏覽器會打開 `他的圖_審圖.html`（放在圖的旁邊），一處一處說哪裡對不起來。原檔不會動。你自己也要看過一次 `check 他的圖.dwg`，再跟他說哪幾處最要緊。",
            "",
            "## 能做什麼",
            "",
            "| 要做什麼 | 使用者會怎麼說 | 先跑什麼（前面都有 `python cad.py`） | 試到哪裡 | 小心 |",
            "|---|---|---|---|---|",
            *(row(c) for c in P if c["name"] not in HELP),
            "",
            NOT,
            "",
            "程式看錯單位、認錯東西，看 " + "、".join(link(c) for c in P if c["name"] == "補正") + "。要改這個工具本身，看 " + "、".join(link(c) for c in P if c["name"] == "維護") + "。",
            "",
            "## 使用者會問你的",
            "",
            "- **要錢嗎**：工具免費。只有 `audit` 會另外花模型的錢，跑之前先問。",
            "- **圖會不會傳出去**：工具都在本機跑，不上傳。但你讀到的圖和文件，會送到做你這個 agent 的公司，有保密約定的案子先問過業主。",
            "- **檔案放哪**：放哪裡都可以，直接給路徑；你在別的資料夾開的也一樣，`cad.py` 打完整路徑。看圖、審圖不動原檔，結果放在圖的旁邊；畫圖、改圖先 `new` 開一個案子，之後只改 `work/` 裡的複本。",
            "- **寫不進去**：你的沙盒只准寫某些資料夾時，它會說是哪一個檔，請使用者准許。版本和索引會自己換到寫得進去的地方。",
            "- **卡住了**：跑 `python cad.py doctor`。結束碼 3 是工具自己的錯，記在 `.cad/上次的錯.txt`，可以到 [GitHub](https://github.com/EricMLYang/cad-agent-lab/issues) 回報，不要貼真實案子的圖。",
            "",
        ]
    )  # fmt: skip


def main(argv=None):
    a = argparse.ArgumentParser(prog="cad.py can", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    a.add_argument("what", nargs="*", metavar="哪一件", help="名字、指令，或使用者說的字：改圖、edit、會議紀錄")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a.add_argument("--write", action="store_true", help="重寫 docs/agent/README.md（改這個 repo 的人用）")
    a = a.parse_args(argv)
    P = pages()
    if not P:
        print("這個資料夾沒有帶 docs/agent/ 的說明，指令看 python cad.py", file=sys.stderr)
        return 2
    if a.write:
        (PAGES / "README.md").write_text(index(P), encoding="utf-8", newline="\n")
        print("寫好 docs/agent/README.md")
        return 0
    if a.what:
        L = pick(P, " ".join(a.what))
        if not L:
            print(f"沒有「{' '.join(a.what)}」這一件。有的是：{'、'.join(c['name'] for c in P)}", file=sys.stderr)
            return 1
        if len(L) > 1:
            print("好幾件都跟它有關，挑一件再跑一次：" + "、".join(f"can {c['name']}" for c in L))
            return 1
        P = L
    if a.json:
        print(json.dumps([{**{k: v for k, v in c.items() if k != "body"}, **({"how": c["body"]} if a.what else {})} for c in P], ensure_ascii=False, indent=1))  # fmt: skip
    else:
        print(P[0]["body"].replace("](../../", "](") if a.what else brief(P))
    return 0


if __name__ == "__main__":
    sys.exit(main())
