#!/usr/bin/env python3
"""讀圖、改圖、查圖、給人審、管版本，都從這裡進。
**第一次來先跑 can**：能做什麼、使用者會怎麼說、先跑哪個、要小心什麼。can 改圖：那一件怎麼做，動手前先讀。

看懂一張圖（map、find 也可以給一個資料夾）
  map 圖            全圖概況。不管多大的檔，先跑這個
  things 圖         圖上有哪些東西。things 圖 陰井：全部列成表；things 圖 B2：每個數字、寫在哪幾處、接著誰
  blocks 圖         有哪些圖塊、各幾個、在哪；--look 拼成一張圖來認
  find 圖 要找的    找字、找物件；--near、--in、--layer、--kind 縮小範圍
  what 圖 "#2D7"    這個物件是什麼、誰標它、接著什麼
  look 圖 "#2D7"    切一張小圖來看；--all 是全部的圖拼成一張
  near in trace measure table layers sql      附近、範圍裡、沿線走、量、讀表格、圖層、直接查

別人交代要改什麼
  marks 圖 …        一句話、PDF 註解、照片上的紅筆、CAD 的雲形圈、意見表、審圖頁的回覆，都變成一張交辦單：指的是哪裡、要變成什麼。
                    不加東西就看哪幾件改了、還沒改、動到什麼沒有人交代的。--do 2 直接照清單改
  comments 案子 紀錄.pdf      審查會議紀錄讀成一條一條：誰處理、講哪張圖、上一輪提過沒有。--out 回覆表.docx 先寫好草稿；
                    給它寫好的回覆表，就核對說改了的圖真的改了嗎、舊的數字還寫在哪、漏了哪幾條

動手
  new 案子          開一個案子的資料夾
  edit 圖 改.py -m "改了什麼" --only 範圍      改圖。做完才存，動到範圍外就整個不算，自動存版本
  check 圖          一次跑完所有檢查；給案子的資料夾就全部查。--real 加上用真的 CAD 開一次
  pour 圖           照圖上的數字放水：積水、滿出來、塞住、倒灌各會怎樣，夠不夠規定的最低標準。--try 孔口直徑=0.10 看改了會怎樣
  form 圖           照審查單位的檢查表一格一格對：有、不合、沒找到、要人看、另外附
  audit 圖          另外開兩個 agent 各審一次。會花模型費用，先問使用者
  score 答案 結果    有正確的圖，比出結果差在哪、過不過；好幾次的一起給，排出哪次最好又最省。改圖的加 --from 原圖
  known 圖 3 --why  第 3 項看過了、不改，寫下理由
  found 圖 "#2D7" "哪裡錯"      check 沒查到、你看圖看到的錯，記下來才會進審圖頁
  preview 圖        整張轉成圖片或 PDF

繪圖員開著 AutoCAD
  acad 圖           查到的寫成清單，他在圖上打 AIN 一處一處跳過去看。--edits：改好的，他打 AIY 一處一處套進自己的檔；
                    --picked：他選起來、打的那句話；--back：他存檔以後收回來。不加圖就說怎麼載入

給負責的人審
  next              每個案子走到哪、輪到誰、接下來跑哪個指令；next 案子 看每一張圖
  review 圖         產生審圖網頁：要決定什麼、改了什麼、根據在哪、什麼還沒有人查過。--first 先初審，人只看關鍵的
  reply 圖 回覆     收下他的回覆，變成要做的事；--write 把決定寫回圖上
  record 圖         審查紀錄草稿：每個數字的來源、算法、誰確認的

版本
  save log diff prove back undo merge approve      存、看、比、證明別的沒動、退回、只取消一版、合併、核可
  deliver 案子      把核可的那一版打包交出去：DXF、DWG、PDF、底圖、清單和指紋

別人的圖
  base 底圖         判讀單位、坐標、圖層；clean 清圖；rebase 新舊兩版底圖差在哪
  template 範本     用事務所自己的圖框、圖層；cloud 圈出改過的地方；dwg 轉檔

專業知識
  know 管徑 --for 圖      這個案子的領域包怎麼說，附出處。沒寫的不要自己填
  domain 圖         這張圖用哪幾包、動手前要讀什麼、哪些規定要自己看。換一包：--domain tw-soil-water，或寫在 case.toml
  real 圖           只用真的 CAD 開
  doctor            這台電腦缺什麼；--get 把缺的補齊

每個指令加 --help 看全部用法，多半可以加 --json。
程式看錯單位，任何指令都可以加 --unit 公釐；讀錯、沒想到的怎麼自己補，看 can 補正。"""

import importlib.util, os, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE / "tools"
for f in (sys.stdout, sys.stderr):  # 中文 Windows 接管線時用 Big5，圖上的字印不出來就整個當掉
    if hasattr(f, "reconfigure"):
        f.reconfigure(encoding="utf-8", errors="replace")
    if f and f.isatty():  # 「**」是給 agent 看的粗體，人在視窗裡看到只是一堆星號
        f.write = lambda s, w=f.write: w(s.replace("**", ""))
os.environ.setdefault("PYTHONUTF8", "1")  # 往下開的 Python 也一樣
READ = ("map", "find", "what", "near", "in", "trace", "measure", "table", "look", "layers", "sql")
KEEP = ("save", "log", "diff", "prove", "back", "undo", "merge", "approve")
RUN = {  # 指令：(tools/ 裡的哪一支, 哪個函式)
    "edit": ("vault", "main_edit"),
    "check": ("verify", "main"),
    "known": ("verify", "main_known"),
    "found": ("verify", "main_found"),
    "pour": ("pour", "main"),
    "form": ("form", "main"),
    "score": ("score", "main"),
    "real": ("realcad", "main"),
    "review": ("review_page", "main"),
    "reply": ("ledger", "main_reply"),
    "marks": ("marks", "main"),
    "comments": ("comments", "main"),
    "record": ("ledger", "main_record"),
    "deliver": ("deliver", "main"),
    "new": ("case", "main_new"),
    "doctor": ("case", "main_doctor"),
    "know": ("domain", "main_know"),
    "domain": ("domain", "main"),
    "base": ("base_map", "cli"),
    "clean": ("base_clean", "cli"),
    "rebase": ("base_diff", "cli"),
    "template": ("template", "cli"),
    "cloud": ("rev_cloud", "cli"),
    "dwg": ("dwg", "cli"),
    "things": ("things", "main"),
    "blocks": ("things", "main_blocks"),
    "preview": ("preview", "cli"),
    "audit": ("run_review", "cli"),
    "next": ("turn", "main"),
    "acad": ("acad", "main"),
    "can": ("can", "main"),
}


ONE = "what near in trace measure table look layers sql blocks edit known found pour real record cloud dwg preview audit marks".split()  # 一次給一張圖的


def loose():
    """選項寫在哪裡都可以：find 圖 --layer 喬木 樹。argparse 本來只認要找的字寫在選項前面的。
    「存到哪裡」每個指令都收 -o 和 --out。"""
    import argparse

    P = argparse.ArgumentParser
    strict = P.parse_known_args
    if strict.__name__ == "anywhere":
        return

    def anywhere(s, args=None, namespace=None):
        if getattr(s, "_busy", False) or any(a.nargs in (argparse.PARSER, argparse.REMAINDER) for a in s._actions):
            return strict(s, args, namespace)  # 有子指令的，輪到子指令自己再放寬
        s._busy = True
        q = s._option_string_actions
        if "--out" in q:
            q.setdefault("-o", q["--out"])
        try:
            return s.parse_known_intermixed_args(args, namespace)
        finally:
            s._busy = False

    P.parse_known_args = anywhere


def single(v, rest):
    """一次只收一張圖的指令，給了案子的資料夾：裡面只有一張就用那一張，不只一張就列出來。"""
    i = 1 if v == "cloud" else 0
    if len(rest) <= i or rest[i].startswith("-") or not Path(rest[i]).is_dir():
        return rest
    from read import ours

    d = Path(rest[i])
    F = ours(d)
    if len(F) == 1:
        print(f"（{d.name} 裡只有一張圖，用 {F[0].relative_to(d.resolve()).as_posix()}）", file=sys.stderr)
        return [*rest[:i], str(F[0]), *rest[i + 1 :]]
    L = "、".join(f.relative_to(d.resolve()).as_posix() for f in F[:12]) + (f"…共 {len(F)} 個" if len(F) > 12 else "")
    print(
        f"{d} 是資料夾，{v} 一次給一個檔。"
        + (f"裡面我們畫的有：{L}" if F else "裡面沒有我們畫的圖（對方的原檔、底圖、交出去的不算）")
        + "。map、find、check 可以給整個資料夾",
        file=sys.stderr,
    )
    return None


def ready():
    """用沒裝套件的 Python 跑也可以：這個資料夾有 .venv 就換過去。"""
    if importlib.util.find_spec("ezdxf"):
        return
    p = HERE / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if p.is_file() and Path(sys.prefix).resolve() != (HERE / ".venv").resolve():
        sys.exit(subprocess.call([str(p), __file__, *sys.argv[1:]]))
    import re

    need = re.findall(r'^ +"([\w-]+)[<>=]', (HERE / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    win = os.name == "nt"
    sys.exit(
        f"還沒安裝。到 {HERE.as_posix()} 跑 {'tools/setup/windows.cmd' if win else 'bash tools/setup/mac.sh'}，要連網，1～3 分鐘，不用管理員權限。"
        f"想自己裝的：uv sync，或 python3 -m venv .venv 再 {'.venv/Scripts/pip' if win else '.venv/bin/pip'} install {' '.join(need)}"
    )


def main(argv):
    try:
        c = go(argv)
        sys.stdout.flush()
        return c
    except BrokenPipeError:  # 後面接 head 之類，讀到一半就關掉
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except Exception as e:  # 使用的人給錯東西，講清楚就好；工具自己的錯才把整串印出來
        if isinstance(e, PermissionError) or "temporary directory" in str(e):
            print(
                f"寫不進去：{getattr(e, 'filename', None) or e}\n可能是別的程式開著這個檔，或你被關在唯讀模式。讀圖也要寫一份索引，"
                "請使用者准許寫入，或把環境變數 CAD_CACHE 設成寫得進去的資料夾",
                file=sys.stderr,
            )
            return 2
        if isinstance(e, FileNotFoundError):
            print(f"找不到 {e.filename or e}", file=sys.stderr)
            return 2
        if type(e).__name__ in ("Bad", "Stop", "Wrong", "Lost", "NoCad"):
            print(e, file=sys.stderr)
            return 2
        note = HERE / ".cad" / "上次的錯.txt"
        try:
            import traceback

            note.parent.mkdir(exist_ok=True)
            note.write_text(
                f"python cad.py {' '.join(argv)}\n{which()}\n\n{''.join(traceback.format_exception(e))}",
                encoding="utf-8",
            )
        except OSError:
            raise e from None
        if not sys.stderr.isatty():  # agent 和測試要看整串；人在視窗裡看到的，講清楚就好
            traceback.print_exception(e)
        print(
            f"\n程式自己出錯了，不是你的圖有問題。先再做一次；還是一樣，就把這個檔傳給幫你的人：{note}\n（{type(e).__name__}：{str(e)[:120]}）",
            file=sys.stderr,
        )
        return 3


def which():
    """哪一版的工具、哪一種電腦：把錯傳給別人的時候，先要知道這兩樣。"""
    import platform

    try:
        sys.path.insert(0, str(TOOLS))
        from outfit import edition

        v = edition()
    except Exception:  # 正在講別的錯，這裡不能再當掉
        v = ""
    return f"工具 {v or '看不出是哪一版'}，Python {platform.python_version()}，{platform.platform()}"


class Bad(Exception):
    pass


SHARED = "\n每個指令都可以加：--domain 哪幾包（換專業，用逗號隔開）、--unit 公釐（程式看錯單位的時候）"


def take(argv, key):
    """每個指令都能加的選項：寫在哪裡、用空格還是 = 都可以。回傳 (後面寫的, 剩下的)。"""
    for i, a in enumerate(argv):
        if a.startswith(key + "="):
            return a[len(key) + 1 :], argv[:i] + argv[i + 1 :]
        if a == key:
            if i + 1 == len(argv) or argv[i + 1].startswith("--"):
                raise Bad(f"{key} 後面要寫東西，像 {key} {'tw-soil-water' if key == '--domain' else '公釐'}")
            return argv[i + 1], argv[:i] + argv[i + 2 :]
    return None, argv


def go(argv):
    v = argv[0] if argv else ""
    if v != "new":  # new、clean 自己有這兩個選項
        name, argv = take(argv, "--domain")
        if name is not None:
            os.environ["CAD_DOMAIN"] = name
    if v not in ("clean", "new"):
        name, argv = take(argv, "--unit")
        if name is not None:
            os.environ["CAD_UNIT"] = "|".join([name, *(str(Path(a).resolve()) for a in argv[1:] if Path(a).exists())])
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    if {"-h", "--help"} & set(argv[1:]) and argv[0] not in ("clean", "new"):
        try:
            return run(argv)
        finally:  # 說明是各支工具自己印的，印完就結束，共用的接在後面
            print(SHARED)
    return run(argv)


def run(argv):
    v, rest = argv[0], argv[1:]
    if v == "can":  # 還沒安裝，也要說得出能做什麼
        sys.path.insert(0, str(TOOLS))
        return importlib.import_module("can").main(rest)
    ready()
    loose()
    sys.path.insert(0, str(TOOLS))
    if (HERE / ".cad").is_dir() or os.environ.get("CAD_BOX"):  # doctor --get 補過的，放進 PATH
        import outfit  # noqa: F401
    if v in ONE:
        rest = single(v, rest)
        if rest is None:
            return 2
        argv = [v, *rest]
    if v in READ or v in KEEP:
        return importlib.import_module("read" if v in READ else "vault").main(argv)
    if v in RUN:
        m, f = RUN[v]
        if not (TOOLS / f"{m}.py").is_file():
            print(f"這個資料夾沒有帶 {v} 這支工具", file=sys.stderr)
            return 2
        return int(getattr(importlib.import_module(m), f)(rest) or 0)
    import difflib

    near = difflib.get_close_matches(v, [*READ, *KEEP, *RUN], 1, 0.5)
    print(
        f"沒有「{v}」這個指令" + (f"，是不是 {near[0]}？" if near else "。") + " 跑 python cad.py 看全部",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        sys.exit(0)
