"""開一個案子的資料夾，還有看這台電腦缺什麼。

    python cad.py new 某社區 --domain tw-site-drainage --from 需求.pdf 底圖.dwg      在 work/ 底下開一個案子
    python cad.py doctor                                                          這台電腦缺什麼、缺了會怎樣
    python cad.py doctor --get                                                    缺的補齊，放在 .cad/，不用管理員權限

案子的資料夾：需求/ 放對方給的原檔（不改），case.toml 寫用哪幾包專業知識，其他是我們畫的。work/ 不會進 repo 的 git；案子自己有版本。"""

import argparse, importlib.metadata as md, os, platform, re, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain, outfit
from ledger import typable
from records import rel

ROOT = Path(__file__).resolve().parents[1]


def bring(s, need):
    """把一個檔或一整個資料夾複製到 需求/。同名但內容不同的，放進它原本資料夾的名稱底下，不會互相蓋掉。回傳要說的話。"""
    to = need / s.name
    junk = shutil.ignore_patterns(".*", "*.dwl", "*.dwl2", "~$*", "Thumbs.db")
    if to.exists():
        if s.is_file() and to.is_file() and s.read_bytes() == to.read_bytes():
            return ""
        n = 1
        while to.exists():
            to = need / (s.parent.name + (f"_{n}" if n > 1 else "")) / s.name
            n += 1
        to.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(s, to, ignore=junk) if s.is_dir() else shutil.copy2(s, to)
    return f"有兩個 {s.name}，內容不一樣，後面那個放在 {rel(to, need.parent)}" if to.parent != need else ""


def main_new(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py new", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("name", metavar="案子", help="名稱，或整個路徑。只寫名稱就開在 work/ 底下")
    a.add_argument("--domain", dest="packs", default="", metavar="包,包", help="用哪幾包專業知識，不寫就用預設的")
    a.add_argument(
        "--from", dest="src", nargs="*", default=[], metavar="檔", help="對方給的檔或整個資料夾，複製一份到 需求/"
    )
    a = a.parse_args(argv)
    d = Path(a.name) if re.search(r"[/\\]", a.name) else ROOT / "work" / a.name
    have = domain.available()
    packs = [p.strip() for p in a.packs.split(",") if p.strip()]
    miss = [p for p in packs if p not in have]
    gone = [s for s in a.src if not Path(s).exists()]
    packed = [s for s in a.src if Path(s).suffix.lower() in (".zip", ".rar", ".7z")]
    if (d / "case.toml").exists():
        print(f"{d} 已經有了", file=sys.stderr)
        return 2
    if miss:
        print(
            f"沒有「{'、'.join(miss)}」這包，現在有：{'、'.join(i for i in have if not i.startswith('_'))}",
            file=sys.stderr,
        )
        return 2
    if gone:
        print(f"找不到 {'、'.join(gone)}", file=sys.stderr)
        return 2
    if packed:
        print(f"{'、'.join(packed)} 是壓縮檔，先解開，再給解開的資料夾", file=sys.stderr)
        return 2
    (d / "需求").mkdir(parents=True, exist_ok=True)
    twice = [w for s in a.src if (w := bring(Path(s).resolve(), d / "需求"))]
    seen = [] if packs else domain.sense(domain.told(d))  # 需求寫了是哪一種，就先選好，每支工具才會用同一組
    packs = packs or (list(dict.fromkeys([*domain.DEFAULT, *seen])) if seen else [])
    (d / "case.toml").write_text(
        f'title = "{d.name}"\nbrief = "需求"          # 對方給的文件放這裡，原檔不改\n'
        + (
            f"domains = {packs!r}".replace("'", '"') + ("     # 看需求裡的字自動選的，不對就改\n" if seen else "\n")
            if packs
            else '# domains = ["tw-site-drainage"]     # 用哪幾包專業知識，python cad.py domain 看有哪些；不寫就看圖名自己認\n'
        )
        + '\n# 只有這個案子才有的規矩可以寫在這裡，格式跟領域包的 [[rule]] 一樣：\n# [[rule]]\n# say = "人孔蓋用業主指定的型號"\n# about = "人孔"\n# from = "某年某月某日會議紀錄"\n',
        encoding="utf-8",
    )
    D = domain.load(near=d)
    read = [
        rel((f.parent / r).resolve(), ROOT)
        for i in D.ids
        if i in have
        for f in [have[i]]
        for r in domain.read(f).get("read", [])
    ]
    print(
        f"開好了：{d}\n  專業知識：{D.name}{'（看需求裡的字自動選的，不對就改 case.toml）' if seen else ''}\n  對方給的檔放 {d / '需求'}（原檔不改；要改對方的圖就直接 edit，會自動複製一份出來）"
        + "".join(f"\n  {w}" for w in twice)
        + (f"\n  動手前先讀：{'、'.join(read)}" if read else "")
        + f"\n  收到底圖：python cad.py map 底圖.dwg，要拿來畫就 python cad.py base 底圖.dwg {typable(d / '判讀')}\n  圖畫好：python cad.py check 圖.dxf，再 python cad.py review 圖.dxf"
    )
    return 0


NEED = {
    "ezdxf": "讀寫 DXF，沒有就什麼都不能做",
    "numpy": "讀圖、檢查",
    "scipy": "地形、等高線",
    "shapely": "面積、碰撞",
    "matplotlib": "轉成圖片和 PDF",
    "pillow": "切小圖",
    "pypdf": "讀他在 PDF 上畫的註解",
}


def doctor():
    """[(好不好, 名稱, 說明)]；None 是少了也能做事，只是有些不行。"""
    from importlib.metadata import PackageNotFoundError

    L = [
        (True, "這份工具", outfit.edition() or "看不出是哪一版"),
        (
            sys.version_info >= (3, 12),
            "Python",
            platform.python_version() + ("" if sys.version_info >= (3, 12) else "，要 3.12 以上"),
        ),
    ]
    for p, why in NEED.items():
        try:
            L.append((True, p, md.version(p)))
        except PackageNotFoundError:
            L.append((False, p, f"沒裝。{why}。在這個資料夾跑 uv sync"))
    for n, (cmd, why, *_) in outfit.GET.items():
        v = outfit.works(n)
        no = f"{'有裝但跑不起來' if shutil.which(cmd) else '沒有'}。{why}。{outfit.how(n)}"
        L.append((bool(v) if n == "git" else bool(v) or None, n, v or no))
    import dwg

    at, v = outfit.runtime()  # 看真的會用來開 DWG 的那一個，不是看裝了哪些
    L.append(
        (
            True if at and not outfit.old(v) and (dwg.built() or outfit.sdk()) else None,
            ".NET",
            f"沒有。讀不了、也交不了 DWG，只能用 DXF。{outfit.how('.NET')}"
            if not at
            else f"{v}。這一版已停止安全更新，讀別人的 DWG 之前先換 {outfit.DOTNET}。{outfit.how('.NET')}"
            if outfit.old(v)
            else f"{v}，但沒有 SDK，轉檔程式編不出來，讀不了 DWG。{outfit.how('.NET')}"
            if not (dwg.built() or outfit.sdk())
            else v,
        )
    )
    try:
        import realcad

        E = realcad.engines()
        L.append(
            (
                True if E else None,
                "真的 CAD",
                "、".join(f"{'AutoCAD' if k == 'autocad' else 'OpenCAD Studio'}（{x}）" for k, x in E)
                if E
                else "這台電腦上沒找到 AutoCAD。不影響看圖、查錯；開檔會不會跳錯誤，要有 AutoCAD 的人開一次才知道"
                + ("。python cad.py real --get 可以下載免費的 OpenCAD Studio" if outfit.MAC else ""),
            )
        )
    except Exception as e:
        L.append((None, "真的 CAD", f"查不出來：{e}"))
    import ezdxf_fix

    f = ezdxf_fix.chinese()
    L.append(
        (True if f else None, "中文字型", f or "沒有。轉出來的圖片中文會變方框，圖檔本身不受影響。裝 Noto Sans CJK TC")
    )
    bad = {i: q for i, x in domain.available().items() if not i.startswith("_") and (q := domain.faults(x))}
    old = domain.load(near=".").stale()
    L.append(
        (
            not bad,
            "領域包",
            "、".join(i for i in domain.available() if not i.startswith("_"))
            if not bad
            else "；".join(f"{i}：{'、'.join(q[:2])}" for i, q in bad.items()),
        )
    )
    L += [(None, "領域包", f"{n} 已經 {k} 天沒對過出處") for n, k in old]
    from index import CACHE

    n = sum(x.stat().st_size for x in CACHE.rglob("*") if x.is_file()) if CACHE.is_dir() else 0
    L.append((n < 1e9 or None, "讀圖的快取", f"{n / 1e6:.0f} MB（{CACHE}），隨時可以整個刪掉"))
    return L


NEXT = "\n**裝好了。** 接下來：" + (
    "把一張圖（DXF、DWG）拖到「審圖.cmd」上面放開，十幾秒後瀏覽器會打開審圖頁。手上沒有圖，雙擊「審圖.cmd」再按 Enter，會用附的範例。"
    if os.name == "nt"
    else "雙擊「審圖（Mac）.command」，再把一張圖（DXF、DWG）拖進去，按 Enter。手上沒有圖，直接按 Enter，會用附的範例。"
)


def main_doctor(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py doctor", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a.add_argument("--get", action="store_true", help="缺的下載回來放在 .cad/，不用管理員權限，不動電腦的設定")
    a = a.parse_args(argv)
    if a.get:
        outfit.get(lambda s: print(s, file=sys.stderr, flush=True))
    L = doctor()
    if a.json:
        import json

        print(json.dumps([{"ok": o, "name": n, "say": s} for o, n, s in L], ensure_ascii=False))
    else:
        show = [x for x in L if not x[0]] if a.get else L  # 剛裝完的人只要知道還缺什麼
        [print(f"{'好　' if o else '缺　' if o is None else '**不行**'} {n}：{s}") for o, n, s in show]
        print(
            ""
            if all(o for o, *_ in L)
            else "「缺」的少了也能做事，只是那一項不行。"
            if all(o is not False for o, *_ in L)
            else "「不行」的要先補好，怎麼補寫在後面。"
        )
        if a.get and all(o is not False for o, *_ in L):
            print("\n裝好了。\n" if os.environ.get("CAD_DROP") else NEXT)  # 雙擊 審圖.cmd 順便裝的，下面馬上就請他拖圖
    return int(any(o is False for o, *_ in L))
