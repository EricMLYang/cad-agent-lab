"""讓兩個沒參與畫圖的 agent 審同一份圖。一個 Claude、一個 GPT，各開新會話，互相看不到。
用法：python cad.py audit 圖.dxf [--need 需求資料夾] [--tag 名稱] [--dry]
**會花模型費用**（Claude 審一次約 US$1.0–1.3，GPT 沒有回報金額），先問使用者。圖、底圖和需求會送到兩家模型廠商。

審的人只拿到圖、需求、審圖標準、圖面內容和程式檢查結果。**不給 notes.md**，才不會照畫圖的人的說法去看。
結果在 <工作區>/<名稱>_<模型>/review.json，兩份合起來的摘要在 <工作區>/<名稱>.md。"""

import argparse, json, shutil, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock
import ezdxf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from handoff_check import vports
from preview import render
from records import Dxf
from review_page import TYPES, beside, layer_of, words
from run_draw import PY, MODELS, R, kit, nick, run
import domain, verify

PROMPT = f"""你是審圖的人。這份圖不是你畫的，交出去之前由你把關。

資料夾裡有：
- 圖.dxf：要審的圖。
- preview/：每張圖的 PNG。字型是代用的，字寬會差一點，不要當成錯。
- 圖面內容.txt：每張圖看得到的文字、尺寸、引線，附物件編號和位置。
- 圖旁邊的 .dwg、.dxf：這張圖掛的底圖（建築、地下室、測量），量離多遠、有沒有撞到要用到。
- cad.py：讀圖工具，不用自己寫程式撈。`{PY} cad.py map 圖.dxf` 看全圖，`find 圖.dxf 陰井 --in D-01` 找東西，`what 圖.dxf "#812"` 問這是什麼、誰標它，`measure 圖.dxf "#812" "#90"` 量距離，`trace` 沿線走，`table` 讀表格，`look 圖.dxf "#812"` 切小圖。每個都有 --help。
- 程式檢查.txt：程式先查過的事。寫「注意」的，你到圖上確認，是真的就列進 findings；沒寫到的，程式沒有查。
- 需求/：業主的需求和測量資料。需求要的 notes.md 和計算書有交，只是故意不給你看，不要列成缺件；圖上寫「見 notes.md」才要列，因為拿到圖的人看不到。
- 審圖標準.md：要查什麼、意見怎麼寫。

先把每張圖打開看過，再照審圖標準逐項查，每一項都在 checked 交代。不要只讀文字：用 Python（ezdxf）量圖上的幾何，重算數字，拿同一個東西在不同圖上的寫法互相對，也跟需求和測量資料對。

寫 review.json，格式：
{{"findings": [{{"kind": "審圖標準裡的種類，都不合就寫 其他", "severity": "嚴重 或 一般", "sheet": "圖號", "handles": ["物件編號"], "what": "圖上現在是什麼", "why": "為什麼錯，附證據：算式、另一處的物件編號，或需求原文", "fix": "應該是什麼", "declared": false}}],
 "checked": [{{"item": "審圖標準的哪一項", "result": "沒問題 或 有問題 或 查不到", "how": "怎麼查的"}}]}}

- 一個錯寫一條，最要緊的先寫，最多 25 條。
- 只寫證據站得住的。不確定的，在 why 說明哪裡不確定。
- 圖上或說明已經自己寫明的問題也要列，declared 寫 true。
- 不評美不美觀，不要改圖。

規則：只用這個資料夾裡的檔案，不要讀其他資料夾，不要上網，不要安裝套件，中途不能問人。Python 請用 {PY}（已裝 ezdxf、numpy、scipy、shapely、matplotlib）。完成後用一兩句話回覆。"""


def spot(e):
    """物件的位置；引線給箭頭指到的點。"""
    t = e.dxftype()
    try:
        if t == "MULTILEADER":
            return [v for l in e.context.leaders for n in l.lines for v in n.vertices[:1]][0]
        if t == "DIMENSION":
            return e.dxf.text_midpoint if e.dxf.hasattr("text_midpoint") else e.dxf.defpoint
        return e.dxf.insert
    except Exception:
        return None


def facts(path):
    """把每張圖看得到的字和尺寸列出來，審的人不用自己從頭撈。"""
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    out = []

    def row(e, where):
        s = " / ".join(x.strip() for x in words(e).split("\n") if x.strip())
        p = spot(e)
        if not s or p is None:
            return
        if e.dxftype() == "DIMENSION":
            s = f"圖上寫 {s}，實際量 {e.get_measurement():.3f}"
        out.append(
            f"{e.dxf.handle}\t{TYPES.get(e.dxftype(), e.dxftype())}\t{layer_of(e)}\t{where}({p[0]:.2f}, {p[1]:.2f})\t{s}"
        )

    for name in doc.layout_names_in_taborder():
        if name == "Model":
            continue
        lay = doc.paperspace(name)
        out.append(f"\n== 圖紙 {name} ==")
        for e in lay:
            row(e, "紙上 mm ")
        for v, s, w in vports(lay):
            froz = {l.lower() for l in v.frozen_layers}
            k = (1000 if doc.header.get("$INSUNITS") == 6 else 1) / s
            out.append(
                f"\n-- {name} 的視埠 {v.dxf.handle}：比例 1:{k:.4g}，看到模型的 X {w[0]:.2f}～{w[2]:.2f}、Y {w[1]:.2f}～{w[3]:.2f}"
                + (f"，視埠轉了 {v.dxf.view_twist_angle:.1f}°" if v.dxf.get("view_twist_angle", 0) else "")
                + (f"，凍結圖層 {'、'.join(sorted(v.frozen_layers))}" if froz else "")
            )
            for e in msp:
                p = spot(e)
                if p is not None and w[0] <= p[0] <= w[2] and w[1] <= p[1] <= w[3] and layer_of(e).lower() not in froz:
                    row(e, "模型 ")
    return "編號\t種類\t圖層\t位置（引線是箭頭指到的點）\t內容\n" + "\n".join(out) + "\n"


def programs(path, need):
    """程式查得出來的先查掉，審的人把時間留給要判斷的事。畫圖的人說「已知不改」的照樣列成注意，不附他的理由。
    別的 agent 看圖看到的不給：各看各的，才知道是不是都看到同一個錯。"""
    r = verify.run(path, need)
    return [f"注意：{x['say']}" for k in ("fix", "known", "look") for x in r[k] if x["by"] != verify.EYE] + [
        f"沒問題：{x['say']}" for x in r["ok"]
    ]


def pack(ws, dxf, need, std):
    ws.mkdir(parents=True)
    kit(ws, rules=False)  # 規則是給畫圖的人看的
    shutil.copy(dxf, ws / "圖.dxf")
    for p in Dxf.open(dxf).xref_paths().values():  # 底圖照圖裡寫的位置放
        for q in (Path(p.replace("\\", "/")), Path(p.replace("\\", "/")).with_suffix(".dxf")):
            if (Path(dxf).parent / q).is_file() and not q.is_absolute():
                (ws / q).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(Path(dxf).parent / q, ws / q)
    shutil.copytree(need, ws / "需求")
    shutil.copy(std, ws / "審圖標準.md")
    (ws / "圖面內容.txt").write_text(facts(dxf), encoding="utf-8")
    (ws / "程式檢查.txt").write_text("\n".join(programs(dxf, need)) + "\n", encoding="utf-8")
    render(dxf, ws / "preview")


def report(tag, W, models):
    """兩份意見排在一起。編號相同的放在一起看，是不是同一個錯由看的人決定。"""
    out = [f"# 審查意見：{tag}\n"]
    for m in models:
        f = W / f"{tag}_{nick(m)}" / "review.json"
        try:
            fs = json.loads(f.read_text(encoding="utf-8"))["findings"]
        except Exception as x:
            out.append(f"## {nick(m)}\n\n沒有交出可以讀的 review.json：{x}\n")
            continue
        out.append(
            f"## {nick(m)}：{len(fs)} 條，嚴重 {sum(x.get('severity') == '嚴重' for x in fs)} 條\n\n| # | 種類 | 輕重 | 圖 | 物件 | 圖上現在 | 為什麼錯 | 應該是 |\n|---|---|---|---|---|---|---|---|"
        )
        cell = lambda v: str(v).replace("|", "／").replace("\n", " ")
        out += [
            f"| {i} | {cell(x.get('kind'))} | {cell(x.get('severity'))}{'（圖上已註明）' if x.get('declared') else ''} | {cell(x.get('sheet'))} | {cell('、'.join(x.get('handles') or []))} | {cell(x.get('what'))} | {cell(x.get('why'))} | {cell(x.get('fix'))} |"
            for i, x in enumerate(fs, 1)
        ] + [""]
    (W / f"{tag}.md").write_text("\n".join(out), encoding="utf-8")
    return W / f"{tag}.md"


def cli(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py audit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("dxf", metavar="圖.dxf", help="要審的圖")
    a.add_argument("--need", metavar="需求資料夾", help="不寫就用圖旁邊的 需求/ 或 input/")
    a.add_argument("--work", metavar="工作區", help="兩個會話的資料夾放哪裡，不寫就放 work/審圖")
    a.add_argument("--tag", metavar="名稱", help="這次叫什麼，不寫就用案子的名稱")
    a.add_argument(
        "--standard",
        default=str(R / "checks/審圖標準.md"),
        metavar="審圖標準.md",
        help="照哪一份審，不寫就用 checks/ 那一份",
    )
    a.add_argument("--models", default=",".join(MODELS), help="用哪幾個模型，逗號分開")
    a.add_argument("--effort", default="medium", help="想多深：low、medium、high…")
    a.add_argument("--usd", type=float, default=5, help="Claude 那一個最多花多少美元")
    a.add_argument("--turns", type=int, default=90, help="Claude 那一個最多做幾步")
    a.add_argument("--dry", action="store_true", help="只準備資料夾，不開會話，不花錢")
    a = a.parse_args(argv)
    need = a.need or beside(a.dxf)["need"]
    if not need or not Path(need).is_dir():
        print("找不到需求資料夾，用 --need 說在哪裡。沒有需求，審的人不知道該畫成什麼樣", file=sys.stderr)
        return 2
    W = Path(a.work or R / "work/審圖").resolve()
    W.mkdir(parents=True, exist_ok=True)
    tag = a.tag or domain.home(a.dxf).name
    models = a.models.split(",")
    if had := [p.name for m in models if (p := W / f"{tag}_{nick(m)}").exists()]:
        print(f"{W} 裡已經有 {'、'.join(had)}，用 --tag 換一個名稱", file=sys.stderr)
        return 2
    with mock.patch("shutil.which", return_value=None):
        pack(W / f"{tag}_{nick(models[0])}", a.dxf, need, a.standard)
    for m in models[1:]:
        shutil.copytree(W / f"{tag}_{nick(models[0])}", W / f"{tag}_{nick(m)}")
    if a.dry:
        print(f"準備好了，沒有開會話：{W}/{tag}_*")
        return 0
    with ThreadPoolExecutor(len(models)) as ex:
        go = lambda m: run(
            W / f"{tag}_{nick(m)}", m, PROMPT, f"{tag}_{nick(m)}", W, usd=a.usd, turns=a.turns, effort=a.effort
        )
        list(ex.map(go, models))
    print(report(tag, W, models))
    return 0


if __name__ == "__main__":
    sys.exit(cli())
