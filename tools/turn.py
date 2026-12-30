"""每個案子走到哪、輪到誰、接下來跑哪個指令。不用記步驟。

    python cad.py next                 work/ 底下每個案子
    python cad.py next work/案子        只看這個案子，每張圖一行
    python cad.py next 圖.dxf

只看留下來的紀錄（版本、交辦單、審圖頁、回覆、核可），不重新檢查圖，所以很快。圖對不對還是要跑 check。"""

import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger, marks
from ledger import typable
from records import rel

ROOT = Path(__file__).resolve().parents[1]
US, HIM, OTHER, DONE = "畫圖的", "負責審的人", "別人", "—"
ORDER = (HIM, OTHER, US, DONE)


def state(f, V=None, log=None):
    """一張圖走到哪：{"at" 走到哪, "who" 輪到誰, "do" 接下來跑什麼, "note"}。照順序看，先遇到的先做。"""
    f, now = Path(f).resolve(), marks.code(f)
    L, J = ledger.Ledger(f), marks.List(f)
    q, name = typable(f), rel(f, V.dir) if V else f.name
    out = lambda who, at, do="": {"who": who, "at": at, "do": do and f"python cad.py {do}"}
    ok = next((x for x in reversed(log or []) if any(a["files"].get(name) == now for a in x["approved"])), None)
    if ok:
        a = next(a for a in reversed(ok["approved"]) if a["files"].get(name) == now)
        return (
            out(DONE, f"交出去了（v{ok['v']}，{a['by']}核可）")
            if ok["sent"]
            else out(US, f"{a['by']}核可了（v{ok['v']}），還沒有打包", f"deliver {typable(f.parent)}")
        )
    todo = [i for i in J.items if marks.open_(i)]
    if ask := [i for i in todo if i["ask"]]:
        return out(HIM, f"有 {len(ask)} 件交辦講得不清楚，要先問：{ask[0]['ask'][:40]}", f"marks {q}")
    if todo:
        D = marks.check(f, J)  # 沒有改過的不用比，很快
        left = [
            i["n"] for i in todo if not D or not (s := D["items"][i["n"]])["hit"] and not s["near"] and not s["also"]
        ]
        bad = [i["n"] for i in todo if D and D["items"][i["n"]]["ok"] is False]
        if left or bad:
            k = "、".join(map(str, left or bad))
            return out(US, f"交辦 {len(todo)} 件，第 {k} 件{'還沒改' if left else '改得不一樣'}", f"marks {q}")
    page = next((p for p in reversed(L.pages) if now.startswith(p["ver"])), None)
    r = next((r for r in reversed(L.replies) if now.startswith(r["ver"])), None)
    if not page:
        why = "交辦的都改了" if todo else "還沒有給人審過" if not L.pages else "上次審過以後又改了"
        return out(US, f"{why}，要做審圖頁", f"review {q} --first")
    if (not r or r["time"] < page["time"]) and (n := sum(bool(i.get("fix")) for i in page["items"])):
        return out(US, f"初審說有 {n} 題畫錯了，先改好再給他看", f"review {q} --first")
    if not r or r["time"] < page["time"] and r["q"] != page["q"]:
        him = f"{len(page['items'])} 題" + (
            f"，{n} 題照初審建議就好" if (n := sum(i.get("who") == "照建議" for i in page["items"])) else ""
        )
        html = marks_page(f)
        return out(HIM, f"審圖頁做好了（{him}），等他看", "") | {
            "note": f"把 {html.name} 傳給他" if html.is_file() else ""
        }
    who, T = r["by"] or "他", ledger.tasks(next(p for p in L.pages if (p["ver"], p["q"]) == (r["ver"], r["q"])), r)
    if r["ok"]:
        return out(
            US, f"{who}在審圖頁上勾了核可，還沒有記", f"approve {typable(f.parent)} --by {typable(r['by'] or '誰')}"
        )
    if W := T["先問別人"]:
        return out(OTHER, f"{len(W)} 題等{'、'.join(dict.fromkeys(x['whom'] for x in W))}回答", "") | {
            "note": "問到了，再請他在審圖頁上選"
        }
    if n := len(T["看不出來"]) + len(T["沒回答"]):
        return out(US, f"{who}有 {n} 題看不出來或沒回答，要補根據再問", f"review {q} --first")
    return out(HIM, f"{who}看完了，沒有說核可", "")


def marks_page(f):
    from review_page import page_of

    return page_of(f)


def look(folder):
    """一個案子裡每張圖的狀態：[{"case", "file", …}]。"""
    from read import ours
    from vault import Stop, Vault

    folder = Path(folder).resolve()
    F = [folder] if folder.is_file() else ours(folder)
    top = folder.parent if folder.is_file() else folder
    try:
        V = Vault(top)
        log, dirty = V.log(), set(V.dirty())
    except Stop:
        V, log, dirty = None, [], set()
    out = []
    for f in F:
        s = state(f, V, log)
        if V and rel(f, V.dir) in dirty:
            s["note"] = "；".join(x for x in ("有改過還沒存版本（save）", s.get("note")) if x)
        out.append({"case": top.name, "file": rel(f, top), **s})
    if not folder.is_file() and (s := comments(top)):
        out.append({"case": top.name, "file": "", **s})
    return out or [
        {"case": top.name, "file": "", "who": US, "at": "還沒有圖", "do": f"python cad.py domain {typable(top)}"}
    ]


def comments(top):
    """審查意見那一輪走到哪：還有幾條沒回、回了還沒核對。寫成表交出去的就不用再說。"""
    f = top / "審查意見.json"
    if not f.is_file():
        return None
    r = json.loads(f.read_text(encoding="utf-8"))["rounds"][-1]
    I = [q for q in r["items"] if q["hand"] != ["無"]]
    left, q = [x for x in I if not x.get("reply")], typable(top)
    if left:
        due = f"（{d[0][:40]}）" if (d := r.get("due")) else ""
        return {"who": US, "at": f"審查意見 {len(I)} 條，還有 {len(left)} 條沒回{due}", "do": f"python cad.py comments {q}"}  # fmt: skip
    if not r.get("out"):
        return {"who": US, "at": f"審查意見 {len(I)} 條都回了，送出去之前核對一次，再寫成表", "do": f"python cad.py comments {q} --check"}  # fmt: skip
    return None


def cases(d):
    """這個資料夾裡有哪幾個案子：有 case.toml 的，或直接放著圖的。自己就是案子就只有自己。"""
    d = Path(d).resolve()
    kids = [p for p in sorted(d.iterdir()) if p.is_dir() and not p.name.startswith((".", "_"))]
    if (d / "case.toml").is_file() or any(p.suffix.lower() in (".dxf", ".dwg") for p in d.iterdir()):
        return [d]
    return [
        p for p in kids if (p / "case.toml").is_file() or any(x.suffix.lower() in (".dxf", ".dwg") for x in p.iterdir())
    ]


def main(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py next", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("path", nargs="?", help="案子的資料夾，或一張圖。不寫就看 work/ 底下全部")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a = a.parse_args(argv)
    p = Path(a.path) if a.path else ROOT / "work"
    if not p.exists():
        print(
            "還沒有案子。開一個：python cad.py new 案子 --from 對方給的檔" if not a.path else f"找不到 {p}",
            file=sys.stderr,
        )
        return 1
    R = [x for d in ([p] if p.is_file() else cases(p)) for x in look(d)]
    R.sort(key=lambda x: ORDER.index(x["who"]))
    if a.json:
        print(json.dumps(R, ensure_ascii=False))
        return 0
    if not R:
        print(f"{p} 裡沒有案子，也沒有圖。開一個：python cad.py new 案子 --from 對方給的檔")
        return 0
    for w in ORDER:
        if G := [x for x in R if x["who"] == w]:
            print(f"輪到{w}（{len(G)}）" if w != DONE else f"做完的（{len(G)}）")
            for x in G:
                print(
                    f"  {x['case']}{'｜' + x['file'] if x['file'] else ''}　{x['at']}"
                    + (f"。{x['note']}" if x.get("note") else "")
                )
                if x["do"]:
                    print(f"      {x['do']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
