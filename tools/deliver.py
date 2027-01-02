"""交付：把核可過的那一版打包給人。DXF、DWG、PDF、底圖和審查紀錄放一個資料夾，附一份清單：每個檔的指紋、誰核可、原話是什麼、程式查了什麼、用什麼軟體開過。

    python cad.py deliver work/案子                 交最近核可的那一版。核可以後又改過的不會混進去，會說有哪幾版
    python cad.py deliver work/案子 v7              指定哪一版，也要核可過
    python cad.py deliver work/案子 --draft         還沒有人核可，先送草稿。資料夾和清單都會寫草稿
    python cad.py deliver --check 交付/2026-12-29_v7      驗一包：每個檔跟清單上的指紋一不一樣

交出去的 DXF 跟核可的那一版一個位元組都不差。DWG 由它轉，讀回來逐個物件比過才放進去。交了哪一版會記在 log 裡。"""

import argparse, hashlib, json, re, shutil, sys, tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vault import CAD, Stop, Vault, sha

MARK = "指紋.sha256"  # 一般的 sha256 清單格式，別人不用裝我們的東西也能驗


def pick(V, v, draft):
    """要交哪一版。沒有核可過的不給交，除非說是草稿。"""
    L = V.log()
    if not L:
        raise Stop("還沒有存過任何版本")
    if draft:
        if d := [f for f in V.dirty() if Path(f).suffix.lower() in CAD]:
            raise Stop(f"{'、'.join(d)} 有還沒存的改動，先 save，才知道交的是哪一版")
        return L, L[V.rev(v)[0] - 1]
    ok = [x for x in L if x["approved"]]
    if v:
        x = L[V.rev(v)[0] - 1]
        if not x["approved"]:
            raise Stop(
                f"v{x['v']} 沒有人核可過"
                + (f"，核可過的是 {'、'.join('v' + str(q['v']) for q in ok)}" if ok else "")
                + "。先送草稿的話加 --draft"
            )
        return L, x
    if not ok:
        raise Stop(
            "還沒有人核可過任何一版。給負責的人看（review）、收下他的核可（approve），再交；只是先送草稿的話加 --draft"
        )
    return L, ok[-1]


def paper(dxf, out):
    """整套圖的 PDF，回傳張數。"""
    import pages, preview

    names = pages.names(dxf)
    preview.book(dxf, out, names)
    got = len(re.findall(rb"/Type\s*/Page\b(?!s)", out.read_bytes()))
    if got != len(names):
        raise Stop(f"PDF 只有 {got} 張，圖有 {len(names)} 張")
    return got


def pack(case, v=None, draft=False):
    """打包，回傳 {"folder", "v", "files": [(檔名, 大小, 指紋, 說明)], "notes"}。中途有錯就整個不留。"""
    import dwg, ledger, verify, xrefs

    V = Vault(case)
    L, x = pick(V, v, draft)
    n = x["v"]
    H = V.ours(n)
    if not H:
        raise Stop(f"v{n} 裡沒有圖")
    home = V.dir / "交付"
    day = f"{datetime.now():%Y-%m-%d}_v{n}" + ("_草稿" if draft else "")
    to = next(p for i in range(1, 99) for p in [home / (day + (f"-{i}" if i > 1 else ""))] if not p.exists())
    notes, files, looked = [], [], []
    with tempfile.TemporaryDirectory() as t:
        out = Path(t, "包")
        out.mkdir()
        for f, bases in H.items():
            d = V.export(n, f, Path(t, "讀", str(len(files))))
            for q in (verify.KNOWN, verify.SEEN, "case.toml"):
                if (p := (V.dir / f).with_name(q)).is_file():
                    shutil.copy(p, d.with_name(q))
            r = verify.run(d, *verify.around(V.dir / f))  # 需求和人確認過的圖層對照，用案子裡的那一份
            if r["fix"] and not draft:
                raise Stop(
                    f"{f} 還有 {len(r['fix'])} 項要改，不能交：\n"
                    + "\n".join(f"  {q['say'][:120]}" for q in r["fix"][:8])
                    + "\n改掉再請人核可；看過決定不改的，用 known 寫下理由"
                )
            real = verify.brief(sha(d.read_bytes()))
            looked += [
                f"{f}：程式查過，要改 {len(r['fix'])} 項、看一下 {len(r['look'])} 項、看過決定不改 {len(r['known'])} 項",
                *(f"  要改　{q['say']}" for q in r["fix"]),
                *(f"  看一下　{q['say']}" for q in r["look"]),
                *(f"  不改　{q['say']}　理由：{q['why']}（{q['who']}）" for q in r["known"]),
                "  "
                + (real["say"] if real else "這一版沒有用真的 CAD 開過")
                + ("" if real and real["autocad"] else "。沒有在 AutoCAD 開過"),
            ]
            name = Path(f).name
            shutil.copy(d, out / name)
            files.append((name, "跟核可的那一版一個位元組都不差" if not draft else f"就是 v{n}"))
            w = Path(name).with_suffix(".dwg").name
            try:
                changed, bad, count, who = dwg.to_dwg(d, out / w)
                if bad:
                    raise ValueError(f"轉完讀回來有 {len(bad)} 處不同：{bad[0]}")
                files.append((w, f"由 DXF 轉，用 {who} 讀回來 {count:,} 個物件都一樣"))
                notes += [f"{w}：{q}" for q in changed if dwg.LOST in q]
            except (Exception, SystemExit) as e:
                (out / w).unlink(missing_ok=True)
                notes.append(f"沒有附 {w}：{str(e)[:160]}")
            p = Path(name).with_suffix(".pdf").name
            files.append((p, f"{paper(d, out / p)} 張，實際大小"))
            for b in bases:
                q = (d.parent / b).resolve()
                if q.is_file() and q.is_relative_to(d.parent.resolve()):
                    if not (out / b).exists():
                        (out / b).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy(q, out / b)
                        files.append((b, "底圖，要放在圖的旁邊"))
                else:
                    notes.append(f"底圖 {b} 不在案子裡，沒有附")
            try:
                m = f"審查紀錄{'_' + Path(name).stem if len(H) > 1 else ''}.md"
                (out / m).write_text(ledger.record(V.dir / f, sha(d.read_bytes()), xrefs.marks(d)), encoding="utf-8")
                files.append((m, "草稿，要不要簽由技師決定"))
            except ledger.Wrong as e:
                notes.append(f"沒有審查紀錄：{e}")
        later = [
            y
            for y in L[n:]
            if any(q.get(k) for q in y.get("files", {}).values() for k in ("changed", "added", "deleted", "settings"))
        ]
        if later and not draft:
            notes.append("核可以後又改過，不在這一包裡：" + "、".join(f"v{y['v']}「{y['say']}」" for y in later))
        F = [(a, (out / a).stat().st_size, sha((out / a).read_bytes()), s) for a, s in files]
        (out / "清單.txt").write_text(sheet(V, x, draft, F, notes, looked), encoding="utf-8")
        F.append(("清單.txt", (out / "清單.txt").stat().st_size, sha((out / "清單.txt").read_bytes()), "這份清單"))
        (out / MARK).write_text("".join(f"{h}  {a}\n" for a, _, h, _ in F), encoding="utf-8", newline="\n")
        V.ignore("交付/")
        to.parent.mkdir(exist_ok=True)
        shutil.copytree(out, to)
    if bad := broken(to):
        raise Stop(f"寫出來的檔跟清單對不上：{'、'.join(bad)}")
    V.sent(n, {"v": n, "draft": draft, "folder": to.name, "files": {a: h for a, _, h, _ in F}})
    return {"folder": str(to), "v": n, "draft": draft, "files": F, "notes": notes}


def sheet(V, x, draft, F, notes, looked):
    """清單.txt：人看的。"""
    wide = max(len(a) for a, *_ in F) + 2
    ok = [
        f"核可：{a['by']}，{a['time'][:16].replace('T', ' ')}：「{a['say']}」"
        + (f"（{a['where']}）" if a.get("where") else "")
        for a in x["approved"]
    ]
    return "\n".join(
        [
            f"{V.dir.name}　交付清單" + ("（草稿）" if draft else ""),
            "",
            f"版本 v{x['v']}「{x['say']}」，{datetime.now():%Y-%m-%d %H:%M} 打包",
            *(ok or ["**還沒有人核可**"]),
            "",
            *(f"{a:<{wide}}{b / 1e6:>7.2f} MB　{h[:16]}　{s}" for a, b, h, s in F),
            "",
            *(["要知道的："] + [f"  {q}" for q in notes] + [""] if notes else []),
            *looked,
            "",
            "驗這一包有沒有被改過：在這個資料夾裡，照你的電腦選一種。沒有列出不一樣的檔，就是沒有被改過。",
            "Windows 開 PowerShell 貼上：",
            f"  Get-Content {MARK} -Encoding UTF8 | % {{ $h, $f = $_ -split '  ', 2; if ((Get-FileHash $f).Hash -ne $h) {{ \"$f 不一樣\" }} }}",
            "Mac 開終端機貼上：",
            f"  shasum -a 256 -c {MARK}",
            "這份清單不是簽證文件。",
            "",
        ]
    )


def broken(folder):
    """跟清單對不上的檔。"""
    d = Path(folder)
    if not (d / MARK).is_file():
        raise Stop(f"{folder} 裡沒有 {MARK}，不是交付的資料夾")
    out = []
    for l in (d / MARK).read_text(encoding="utf-8").splitlines():
        h, _, a = l.partition("  ")
        if not (d / a).is_file():
            out.append(f"{a}（不見了）")
        elif hashlib.sha256((d / a).read_bytes()).hexdigest() != h:
            out.append(f"{a}（內容變了）")
    return out


def main(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py deliver", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("case", help="案子的資料夾；加 --check 時是交付的資料夾")
    a.add_argument("v", nargs="?", help="哪一版，不寫就是最近核可的")
    a.add_argument("--draft", action="store_true", help="沒有人核可也交，標成草稿")
    a.add_argument("--check", action="store_true", help="驗一包有沒有被改過")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a = a.parse_args(argv)
    try:
        if a.check:
            bad = broken(a.case)
            print(
                json.dumps({"bad": bad}, ensure_ascii=False)
                if a.json
                else "跟清單對不上：" + "、".join(bad)
                if bad
                else "每個檔都跟清單一樣"
            )
            return int(bool(bad))
        r = pack(a.case, a.v, a.draft)
    except Stop as e:
        print(
            json.dumps({"error": str(e)}, ensure_ascii=False) if a.json else str(e),
            file=sys.stdout if a.json else sys.stderr,
        )
        return 2
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print(f"打包好了：{r['folder']}　v{r['v']}{'（草稿）' if r['draft'] else ''}")
        [print(f"  {n}　{b / 1e6:.2f} MB　{s}") for n, b, _, s in r["files"]]
        [print(f"  注意　{q}") for q in r["notes"]]
    return 0


if __name__ == "__main__":
    sys.exit(main())
