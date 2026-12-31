"""圖的版本。底下是 git（107 MB 的圖存 12 版，整理後 8 MB），上面加看得懂圖的操作。每個案子自己一個，放在案子的資料夾裡，不會推出去。
指令：save、log、diff、prove、back、undo、merge、approve，每個怎麼用看 HOW，或 python cad.py save --help。

寫程式改圖用 edit()：做完才存，有錯就整個不算，沒動到的物件保留原檔的原文。

    from vault import edit
    with edit("work/案子/圖.dxf", "跌水往下游移 20 公尺", only=["圖層:C-*"]) as doc: ...   # doc 是 ezdxf 的圖"""

import argparse, fnmatch, hashlib, json, os, re, shutil, subprocess, sys, tempfile
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain, outfit
import dxf_diff as dd
import graft
from graft import KEY, alike, forget, own
from ledger import typable
from records import LINKS, Dxf, gone, lame, mend, numbered, parse, piped, rel, remap, sniff, sound, swap_in, wording

CAD = {".dxf", ".dwg"}
ALT = ".cad-versions"  # Codex 不准在它的工作資料夾最上層建 .git，版本就放這裡，其他都一樣
HEAVY = 60e6  # 沒整理的超過這麼多，就讓 git 整理一次：99 MB 的圖存 13 版，整理前 129 MB，整理後 18 MB，花 7 秒
BIG = 8e6  # 比這大的，存的時候不順便查毛病（要等十幾秒），但會說沒有查
NOBODY = re.compile(r"agent|claude|gpt|codex|opus|sonnet|haiku|gemini|^ai\b|自動|程式|機器人", re.I)  # 不是人，不能核可
sha = lambda b: hashlib.sha256(b).hexdigest()


class Stop(Exception):
    """不能做，原因寫在裡面。檔案都沒動。"""


class Vault:
    def __init__(self, folder, make=False):
        self.asked = Path(folder)
        self.dir = domain.home(folder)  # 圖放在案子的子資料夾裡，也存在同一個案子的版本
        self.store = self.dir / (ALT if (self.dir / ALT).is_dir() else ".git")
        if not shutil.which("git"):  # 只看圖的人不需要它：審圖頁接得住這個 Stop，照樣做得出來
            raise Stop(f"沒有 git，存不了版本、改不了圖。{outfit.how('git')}")
        if self.store.name == ALT:
            return
        q = subprocess.run(["git", "-C", str(self.dir), "rev-parse", "--show-toplevel"], capture_output=True)
        top = Path(q.stdout.decode(errors="replace").strip()).resolve() if q.returncode == 0 else None
        if top == self.dir:
            return
        if top and subprocess.run(["git", "-C", str(top), "check-ignore", "-q", str(self.dir)]).returncode:
            raise Stop(
                f"{self.dir} 在另一個 git（{top.name}）裡面，而且沒有被忽略，存在這裡會混進那個 repo。案子請放在 work/ 底下"
            )
        if not make:
            raise Stop(f"{self.dir} 還沒有存過版本，先用 save 存第一版")
        try:
            self.git("init", "-q", "-b", "main")
        except Stop as e:
            self.store = self.dir / ALT
            try:
                self.git("init", "-q", "-b", "main")
            except Stop:
                raise e from None
        (self.store / "info/attributes").write_text("* -text\n")
        (self.store / "info/exclude").write_text(
            f"*.bak\n*.dwl\n*.dwl2\n*.sv$\n~$*\n.DS_Store\n交付/\n.審圖/\n{ALT}/\n"
        )  # 換行不准改；AutoCAD 的鎖定檔、審圖頁的留底不存

    def ignore(self, line):
        """不存進版本的東西，加一行。"""
        f = self.store / "info/exclude"
        s = f.read_text(encoding="utf-8") if f.is_file() else ""
        if line not in s.splitlines():
            f.write_text(s + line + "\n", encoding="utf-8")

    def tag(self, kind, n, rec):
        """在第 n 版掛一張紙條：ok 是核可，out 是交付。"""
        name = f"{kind}/v{n}-{datetime.now():%Y%m%d%H%M%S%f}"
        self.git("tag", "-a", "--cleanup=verbatim", name, self.rev(n)[1], "-m", json.dumps(rec, ensure_ascii=False))

    def sent(self, n, rec):
        """記下第 n 版交出去了。"""
        self.tag("out", n, {"time": datetime.now().astimezone().isoformat(timespec="minutes"), **rec})

    def notes(self, kind):
        """{版的雜湊: [紙條]}"""
        out = {}
        for l in self.git("for-each-ref", f"refs/tags/{kind}", "--format=%(*objectname)%09%(contents)%00").split("\0"):
            if "\t" in l:
                h, t = l.strip().split("\t", 1)
                out.setdefault(h, []).append(json.loads(t))
        return out

    def git(self, *a, raw=False, ok=False):
        q = subprocess.run(
            [
                "git",
                "-C",
                str(self.dir),
                *((f"--git-dir={self.store}", f"--work-tree={self.dir}") if self.store.name == ALT else ()),
                "-c",
                "user.name=cad",
                "-c",
                "user.email=cad@local",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "core.autocrlf=false",
                "-c",
                "core.quotepath=false",
                "-c",
                "gc.auto=0",
                *a,
            ],
            capture_output=True,
        )
        if q.returncode and not ok:
            e = q.stderr.decode(errors="replace").strip()[:300]
            raise Stop(
                f"git {a[0]} 失敗：{e}"
                + (
                    "\n存版本的地方不准寫，多半是 agent 的沙盒擋的：請使用者准許這個指令，或改在上一層資料夾開 agent"
                    if re.search("not permitted|denied|read-only", e, re.I)
                    else ""
                )
            )
        return q.stdout if raw else q.stdout.decode(errors="replace").strip()

    # ---- 看 ----
    def commits(self):
        return self.git("rev-list", "--reverse", "--first-parent", "HEAD", ok=True).split()

    def rev(self, v):
        """v3、最新、或 git 的雜湊 → (第幾版, 雜湊)。"""
        C = self.commits()
        m = re.fullmatch(r"v?(\d{1,5})", str(v)) if v is not None else None
        if v in (None, "最新", "HEAD") and C:
            return len(C), C[-1]
        if m and 1 <= int(m[1]) <= len(C):
            return int(m[1]), C[int(m[1]) - 1]
        k = [i for i, c in enumerate(C) if c.startswith(str(v)) and len(str(v)) >= 6]
        if len(k) == 1:
            return k[0] + 1, C[k[0]]
        raise Stop(f"沒有 {v} 這一版，現在有 v1～v{len(C)}" if C else "還沒有任何版本")

    def drawings(self):
        """資料夾裡的圖檔。裡面自己有版本的子資料夾是別的案子，不算。"""
        other = {g.parent for n in (".git", ALT) for g in self.dir.rglob(n) if g.parent != self.dir}
        return [
            p
            for p in sorted(self.dir.rglob("*"))
            if p.suffix.lower() in CAD and not {".git", ALT} & set(p.parts) and other.isdisjoint(p.parents)
        ]

    def files(self, v):
        return [f for f in self.git("ls-tree", "-r", "--name-only", self.rev(v)[1]).splitlines()]

    def ours(self, v):
        """這一版裡我們的圖：{檔名: [它掛的底圖]}。被別張圖掛著的、對方給的原檔都不算。"""
        from review_page import beside

        D = {f: self.dxf(v, f) for f in self.files(v) if f.lower().endswith(".dxf")}
        need = next((q for f in D if (q := beside(self.dir / f)["need"])), None)
        mine = lambda f: not (need and (self.dir / f).resolve().is_relative_to(Path(need).resolve()))
        use = {f: [p.replace("\\", "/") for p in d.xref_paths().values()] for f, d in D.items() if mine(f)}
        base = {str(Path(f).parent / Path(p).with_suffix("")) for f, L in use.items() for p in L}
        return {f: L for f, L in use.items() if str(Path(f).with_suffix("")) not in base}

    def which(self, v, theirs, path):
        """對方傳來的是哪一張圖：指令給的就是圖、只有一張、檔名一樣，都不是就看物件編號最像哪一張。"""
        F = list(self.ours(v))
        same = [f for f in F if (self.dir / f).resolve() == Path(path).resolve()]
        same = same or (F if len(F) == 1 else [f for f in F if Path(f).stem == Path(theirs).stem])
        if len(same) == 1:
            return same[0]
        ids = lambda d: {(d.units[i].key, d.units[i].kind) for i in d.objects()}
        T = ids(Dxf.open(theirs))
        like = sorted(((len(T & q) / max(1, len(T | q)), f) for f in F for q in [ids(self.dxf(v, f))]), reverse=True)
        if like and like[0][0] > 0.5 and (len(like) == 1 or like[0][0] - like[1][0] > 0.2):
            return like[0][1]
        raise Stop(f"看不出他改的是哪一張，用 --file 說：{'、'.join(F)}")

    def read(self, v, name):
        return self.git("show", f"{self.rev(v)[1]}:{name}", raw=True)

    def dxf(self, v, name):
        b = self.read(v, name)
        if not name.lower().endswith(".dwg"):
            return Dxf(b, name)
        with tempfile.TemporaryDirectory() as t:
            q = Path(t, "a.dwg")
            q.write_bytes(b)
            return Dxf.open(q)

    def having(self, code, name):
        """這個檔的雜湊開頭是 code 的，是第幾版（從新的往回找）。"""
        C = {c: i for i, c in enumerate(self.commits(), 1)}
        for c in self.git("rev-list", "--first-parent", "HEAD", "--", name, ok=True).split():
            if name in self.files(c) and sha(self.read(c, name)).startswith(code):
                return C[c]

    def export(self, v, name, folder):
        """把第 v 版的一張圖和旁邊的底圖寫到 folder，回傳圖的路徑。"""
        Path(folder).mkdir(parents=True, exist_ok=True)
        [
            Path(folder, Path(x).name).write_bytes(self.read(v, x))
            for x in self.files(v)
            if Path(x).parent == Path(name).parent and Path(x).suffix.lower() in CAD
        ]
        return Path(folder, Path(name).name)

    def dirty(self):
        return [
            l[3:]
            for l in self.git("status", "--porcelain", "-uall", "--no-renames", "-z", raw=True)
            .decode(errors="surrogateescape")
            .split("\0")
            if l
        ]

    def log(self):
        C = self.commits()
        ok, sent = self.notes("ok"), self.notes("out")
        out = []
        for i, c in enumerate(C, 1):
            when, body = self.git("show", "-s", "--format=%cI%x00%B", c).split("\0", 1)
            m = re.search(r"^cad: (\{.*\})$", body, re.M)
            out.append(
                {
                    "v": i,
                    "hash": c[:10],
                    "time": when[:16].replace("T", " "),
                    "say": body.strip().splitlines()[0],
                    **(json.loads(m[1]) if m else {}),
                    "approved": ok.get(c, []),
                    "sent": sent.get(c, []),
                }
            )
        return out

    # ---- 存 ----
    def save(self, say, by="agent", only=(), check=True):
        """存一版。回傳這一版動到了什麼；沒有東西變就不存。"""
        old = self.commits()
        D = self.dirty()
        if old and not D:
            return {"v": len(old), "nothing": True}
        r, self.pairs = {}, {}  # pairs：前後兩版和差別，提醒漏改的時候用
        for f in D if old else [rel(p, self.dir) for p in self.drawings()]:
            p = self.dir / f
            if p.suffix.lower() not in CAD:
                continue
            had = bool(old) and bool(self.git("ls-tree", "HEAD", "--", f))
            try:
                if not had:
                    r[f] = {"first": True, "objects": len(Dxf.open(p).objects())}
                elif not p.exists():
                    r[f] = {"removed": True}
                else:
                    A, B = self.dxf(None, f), Dxf.open(p)
                    r[f] = c = self.change(A, B, only)
                    if p.suffix.lower() == ".dxf" and p.stat().st_size < BIG:
                        self.pairs[f] = (A, B, c)
            except Exception as e:
                r[f] = {"unread": f"檔案有存，但讀不出內容，說不出改了什麼：{type(e).__name__} {str(e)[:80]}"}
                continue  # 存進去最重要
            if had and p.exists() and check and p.stat().st_size >= BIG:
                r[f]["unchecked"] = p.stat().st_size
            elif had and p.exists() and check:
                try:
                    r[f] |= self.worse(f, p)
                except Exception as e:
                    r[f]["worse"] = [f"檢查跑不完，不知道有沒有新的毛病：{type(e).__name__} {str(e)[:80]}"]
        small = {
            f: {
                k: (len(v) if isinstance(v, (list, dict)) else v)
                for k, v in x.items()
                if k
                in (
                    "changed",
                    "deleted",
                    "added",
                    "outside",
                    "settings",
                    "worse",
                    "better",
                    "first",
                    "objects",
                    "removed",
                    "unread",
                    "unchecked",
                )
            }
            for f, x in r.items()
        }
        self.git("add", "-A")
        self.git(
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            f"{say}\n\ncad: {json.dumps({'by': by, 'only': list(only), 'files': small}, ensure_ascii=False)}",
        )
        C = self.commits()
        for f in r:
            if (self.dir / f).exists() and sha(self.read(None, f)) != sha((self.dir / f).read_bytes()):
                raise Stop(f"{f} 存進去跟原檔不一樣，不要相信這一版")
        if sum(p.stat().st_size for p in (self.store / "objects").glob("??/*")) > HEAVY:
            self.git("gc", "-q")
        return {"v": len(C), "hash": C[-1][:10], "say": say, "by": by, "only": list(only), "files": r}

    def change(self, A, B, only=()):
        c = dd.compare(A, B)
        c["outside"] = [k for k in (*c["changed"], *c["deleted"], *c["added"]) if only and not inside(only, k, c)]
        return c

    def worse(self, f, p, v=None, need=None, table=None):
        """第 v 版（不寫是最新一版）沒有、p 才有的毛病；還有這中間修好的。"""
        import verify

        if not (need or table):
            need, table = verify.around(p)
        with tempfile.TemporaryDirectory(dir=self.store) as t:  # 外部參照的底圖要在旁邊才查得準
            return verify.versus(self.export(v, f, t), p, need, table)

    # ---- 退回、取消、合併 ----
    def keep(self, why):
        """動手之前，沒存的先存一版，不會弄丟。"""
        return (
            self.save(f"{why}{' ' if why[-1].isascii() else ''}之前先存", by="自動", check=False)["v"]
            if self.dirty()
            else None
        )

    def back(self, v, by="agent"):
        n, c = self.rev(v)
        kept = self.keep(f"退回 v{n}")
        self.git("restore", f"--source={c}", "--staged", "--worktree", "--", ".")
        same = self.git("write-tree") == self.git("rev-parse", f"{c}^{{tree}}")
        wrong = [f for f in self.files(c) if sha((self.dir / f).read_bytes()) != sha(self.read(c, f))]
        if wrong or not same:
            raise Stop(f"退回之後跟 v{n} 不一樣：{wrong}")
        self.git(
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            f"退回 v{n}\n\ncad: {json.dumps({'by': by, 'back': n}, ensure_ascii=False)}",
        )
        return {"v": len(self.commits()), "back": n, "kept": kept, "files": len(self.files(c)), "exact": True}

    def undo(self, v, only=(), by="agent"):
        """取消第 v 版做的事，後面改的留著。"""
        n, c = self.rev(v)
        if n == 1:
            raise Stop("v1 是第一版，沒有更早的可以回去")
        kept = self.keep(f"取消 v{n}")
        done = {}
        hit = [
            f
            for f in self.git("diff", "--name-only", f"{c}^", c).splitlines()
            if Path(f).suffix.lower() == ".dxf" and (self.dir / f).exists()
        ]
        if not hit:
            raise Stop(f"v{n} 沒有動到 DXF，沒有可以單獨取消的。要整個回去用 back v{n - 1}")
        new = {}
        for f in hit:
            if f not in self.files(n - 1):
                raise Stop(f"{f} 是 v{n} 才有的檔，要拿掉請直接刪")
            new[f], done[f] = apply(Dxf.open(self.dir / f), self.dxf(n, f), self.dxf(n - 1, f), only)
        if any(d["clash"] for d in done.values()):
            return {"undo": n, "files": done, "stopped": True}
        for f, b in new.items():
            write(self.dir / f, b)
        r = self.save(f"取消 v{n} 的改動" + (f"（只有 {'、'.join(only)}）" if only else ""), by=by)
        return {"undo": n, "kept": kept, "files": done, "saved": r, "v": r["v"]}

    def merge(self, theirs, base, name=None, by="agent", who="對方"):
        """對方拿 base 那一版去改，這邊也繼續改了。兩邊都改到的同一個物件會列出來，不會自己選。"""
        n, _ = self.rev(base)
        name = Path(name).as_posix() if name else self.which(n, theirs, self.asked)
        new, d = apply(Dxf.open(self.dir / name), self.dxf(n, name), Dxf.open(theirs))
        if d["clash"]:
            return {"merge": name, "files": {name: d}, "stopped": True}
        kept = self.keep("合併")
        write(self.dir / name, new)
        r = self.save(f"合併{who}從 v{n} 改的 {Path(theirs).name}", by=by)
        return {"merge": name, "kept": kept, "files": {name: d}, "saved": r, "v": r["v"]}

    # ---- 核可、證明 ----
    def bases(self, v, name):
        """第 v 版的這張圖，掛的是哪幾份底圖、內容是哪一份。"""
        import xrefs

        with tempfile.TemporaryDirectory() as t:
            return xrefs.marks(self.export(v, name, t))

    def approve(self, v, by, words="", where=""):
        """by 是誰，words 是本人的原話（照抄），where 是在哪說的。沒有原話，就要在審查紀錄裡找得到這個人對這一版勾了核可、而且沒有還要改的。
        沒寫哪一版，就是他在審圖頁核可的那一版。"""
        by, words = (by or "").strip(), (words or "").strip()
        if not by or NOBODY.search(by):
            raise Stop("核可要寫是哪一個人（--by），agent 不能自己核可")
        n, c = self.rev(v or self.seen(by))
        if not words:
            import ledger as led

            R = [
                (x, r, L)
                for f in self.files(c)
                if Path(f).suffix.lower() in CAD
                for L in [led.Ledger(self.dir / f)]
                for x in [sha(self.read(c, f))]
                for r in L.replies
                if x.startswith(r["ver"]) and led.same(r["by"], by) and r.get("ok") and L.saw(r) == self.bases(c, f)
            ]
            if not R:
                raise Stop(
                    f"找不到 {by} 核可 v{n} 的話（圖和底圖都要是他看的那一份）。把本人的原話照抄在 --words，或請他在審圖頁勾「這一版我核可」再用 reply 收下回覆"
                )
            r, L = R[-1][1:]
            by = r["by"]  # 照他在審圖頁上寫的
            t = led.tasks(next(p for p in L.pages if (p["ver"], p["q"]) == (r["ver"], r["q"])), r)
            left = {k: len(t[k]) for k in ("要改", "標出來的", "先問別人", "看不出來", "沒回答") if t[k]}
            left |= {"決定了要改圖的": len(D)} if (D := [q for q in t["決定"] if q["flag"]]) else {}
            if left:
                raise Stop(
                    f"{by} 對 v{n} 的回覆還有" + "、".join(f"{k} {q} 件" for k, q in left.items()) + "，不能算核可"
                )
            fast = sum(q["bulk"] for k in ("確認", "決定") for q in t[k])
            words = f"審圖頁回覆，{len(t['確認'])} 件確認、{len(t['決定'])} 件決定" + (
                f"，其中 {fast} 件{led.FIRST}" if fast else ""
            )
            where = f"審查紀錄 {r['time']}"
        rec = {
            "v": n,
            "by": by,
            "say": words,
            "where": where,
            "time": datetime.now().astimezone().isoformat(timespec="minutes"),
            "files": {f: sha(self.read(c, f)) for f in self.files(c) if Path(f).suffix.lower() in CAD},
        }
        self.tag("ok", n, rec)
        return rec

    def seen(self, by):
        """他在審圖頁勾了核可的是哪一版。那個樣子還沒存過就先存。"""
        import ledger as led, xrefs

        who = []
        for p in self.drawings():
            f = rel(p, self.dir)
            L = led.Ledger(p)
            for r in reversed(L.replies):
                if r.get("ok"):
                    who.append(r["by"])
                if not led.same(r["by"], by) or not r.get("ok"):
                    continue
                for i, c in reversed([*enumerate(self.commits(), 1)]):
                    if (
                        f in self.files(c)
                        and sha(self.read(c, f)).startswith(r["ver"])
                        and self.bases(c, f) == L.saw(r)  # 底圖換過的那一版，他沒看過
                    ):
                        return f"v{i}"
                if sha(p.read_bytes()).startswith(r["ver"]) and xrefs.marks(p) == L.saw(r):
                    return f"v{self.save('審圖頁核可的這一版', by='自動')['v']}"
        raise Stop(
            f"找不到 {by} 在審圖頁勾過核可。"
            + (f"勾過的是：{'、'.join(dict.fromkeys(who))}。" if who else "")
            + f'有本人的原話，就寫是哪一版和原話：approve 案子 v3 --by {led.typable(by)} --words "…"'
        )

    def approved(self):
        return next((x for x in reversed(self.log()) if x["approved"]), None)

    def prove(self, v1, v2=None, picture=True, only=()):
        a, b = self.rev(v1)[0], self.rev(v2)[0]
        cad = lambda v: [f for f in self.files(v) if Path(f).suffix.lower() in CAD]
        A, B = cad(a), cad(b)
        moved = {f for f in B if f in A and self.read(a, f) != self.read(b, f)}
        twin = {f for f in moved if f.lower().endswith(".dwg") and str(Path(f).with_suffix(".dxf")) in moved}
        out = {}
        for f in sorted(moved - twin):
            with tempfile.TemporaryDirectory(dir=self.store) as t:
                out[f] = prove(*(self.export(v, f, Path(t, f"v{v}")) for v in (a, b)), only, picture)
        return {
            "from": f"v{a}",
            "to": f"v{b}",
            "files": out,
            "gone": [f for f in A if f not in B],
            "new": [f for f in B if f not in A],
            "twin": sorted(twin),  # 同名的 DXF 也變了，只比了 DXF
            "unsaved": [f for f in self.dirty() if Path(f).suffix.lower() in CAD],
        }


def rehearse(path):
    """試改用的：圖、它用到的底圖、同案子的其他圖和設定，照原來的位置複製到暫存資料夾。回傳（資料夾, 原來的資料夾, 那一份圖）。"""
    import after
    from read import Reader

    p = Path(path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"找不到 {path}")
    f = domain.case(p.parent)
    top = f.parent if f and p.is_relative_to(f.parent) else p.parent
    t = Path(tempfile.mkdtemp()).resolve()
    want = {p: p.relative_to(top)}
    for q in (p, *after.beside(p)):
        want.setdefault(q, q.relative_to(top)) if q.is_relative_to(top) else 0
        for x in Reader(q, quiet=True).m["xref"].values():
            if x["file"] and (g := Path(x["file"]).resolve()).is_file():
                for g in {g, *(g.with_suffix(s) for s in CAD if g.with_suffix(s).is_file())}:
                    want.setdefault(
                        g, g.relative_to(top) if g.is_relative_to(top) else q.relative_to(top).parent / g.name
                    )
    for d in {top, p.parent, *(top / n for n in ("需求", "input"))}:
        for g in d.glob("*") if d.is_dir() else ():
            if g.suffix.lower() in (".toml", ".json", ".md", ".csv", ".txt", ".py") and g.stat().st_size < 5e6:
                want.setdefault(g, g.relative_to(top))
    for g, to in want.items():
        (t / to).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(g, t / to)
    return t, top, t / want[p]


def workcopy(path):
    """對方的原檔（DWG，或放在案子 需求/ 裡的）不改：複製一份到案子的資料夾，先存成第一版，改那一份。回傳（要改的檔, 要說的話）。"""
    p = Path(path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"找不到 {path}")
    d = domain.origin(p)
    if not d and p.suffix.lower() != ".dwg":
        return p, modern(p)
    to = (d or p.parent) / f"{p.stem}.dxf"
    say = f"原圖 {rel(p, d or p.parent)}"
    if to.exists():
        try:
            L = [x for x in Vault(to.parent).log() if x["say"].startswith("原圖 ")]
        except Stop:
            L = []
        mine = [f for x in L if x["say"] == say for f in x.get("files", {}) if (to.parent / f).exists()]
        if L and not mine:  # 兩個資料夾裡有同名的原檔：這一份還沒有人拿來改過
            to = to.with_name(f"{p.stem}_{p.parent.name}.dxf")
        if mine or not L or to.exists():
            raise Stop(f"{p.name} 是原檔，不改。拿來改的已經有一份了：{to.with_name(mine[0]) if mine else to}")
    v = Vault(to.parent, make=True)  # 先確定存得了版本再複製，免得留下半套
    if p.suffix.lower() == ".dwg":
        import dwg

        _, n, diff = dwg.to_dxf(p, to)
        how = f"轉成 DXF（{dwg.told(n, diff)}）"
    else:
        shutil.copy2(p, to)
        how = "複製一份"
    v.save(say, by="對方", check=False)
    return to, f"{p.name} 是原檔，沒有動。{how}，放在 {to}，之後都用這一份" + (f"\n{x}" if (x := modern(to)) else "")


def modern(p):
    """R13、R14 的 DXF 沒辦法只改一處，存檔一定整份換成 R2000 的格式；很舊的 R12 和有些程式匯出的檔，物件沒有編號，也講不清楚改了哪一個。
    先換好存一版，後面每次改了什麼才對得清楚。回傳要說的話。"""
    raw = Path(p).read_bytes()
    src = Dxf(mend(raw), str(p))
    v = re.search(rb"\$ACADVER\s+1\s+(AC101[24])\b", src.data[:4000])
    bare = not v and (
        lame(raw)
        or any(u.sec == "ENTITIES" and u.kind not in ("SECTION", "ENDSEC") and ":" in u.key for u in src.units)
    )
    if not v and not bare:
        return ""
    with tempfile.TemporaryDirectory() as t:
        d = numbered(raw) if bare else parse(src.sealed())  # R12 存檔會把編號重排、單位丟掉，R2000 才留得住
        d.saveas(Path(t, "a.dxf"))
        b = Path(t, "a.dxf").read_bytes()
    c = {} if bare else dd.compare(src, Dxf(b))
    V = Vault(Path(p).parent, make=True)
    V.save("開始改之前", by="自動", check=False)
    write(p, b)
    n = V.save(f"{Path(p).name} {'每個物件加上編號' if bare else '換成 R2000 的格式'}", by="自動", check=False)["v"]
    if bare:  # 沒有編號可以一個對一個，比種類和數量
        N = [
            Counter(
                u.kind
                for u in d.units
                if u.sec in ("ENTITIES", "BLOCKS") and u.kind not in ("SECTION", "ENDSEC", "EOF")
            )
            for d in (src, Dxf(b))
        ]
        miss = "、".join(
            f"{k} 原本 {N[0][k]} 個、現在 {N[1][k]} 個"
            for k in N[0]
            if N[0][k] != N[1][k] and k not in ("BLOCK", "ENDBLK")
        )
        return f"這個檔的物件沒有編號，說不清楚改了哪一個，已經換成 R2000 的格式、每個都加上編號，存成 v{n}。" + (
            f"**加完數量不一樣**：{miss}" if miss else "每一種物件的數量都跟原來一樣"
        )
    from ezdxf.render.arrows import ARROWS

    arrow = lambda h: (
        (m := re.fullmatch("圖塊「_(.+)」裡", c["where"].get(h, ""))) and m[1] in {*ARROWS.__acad__, "CLOSEDFILLED"}
    )
    tips = sum(bool(arrow(h)) for h in c["added"])  # 新格式每個檔都有一套標註箭頭的圖塊，不是圖上多了東西
    N = {**{k: len(c[k]) for k in ("changed", "deleted")}, "added": len(c["added"]) - tips}
    bad = "、".join(f"{t} {N[k]} 個" for k, t in (("changed", "變了"), ("deleted", "少了"), ("added", "多了")) if N[k])
    return f"原本是 {'R13' if v[1] == b'AC1012' else 'R14'} 的格式，改圖一定要換成 R2000，換好存成 v{n}。" + (
        f"**換格式之後物件不一樣**：{bad}，用 python cad.py diff 看"
        if bad
        else f"{c['before']:,} 個物件看起來都跟原來一樣" + "（檔裡多了標註箭頭用的圖塊，圖上看不出差別）" * bool(tips)
    )


def plain(b, name):
    """要直接改的，只能是完整的文字 DXF。看內容，不看副檔名：給錯檔（PDF、筆記）照改，會把人家的檔蓋掉。"""
    sniff(b, name)
    kind = "DWG" if b[:2] == b"AC" else "二進位的 DXF" if b[:18] == b"AutoCAD Binary DXF" else ""
    if kind:
        raise Stop(f"{name} 的內容是{kind}，不能直接改，檔案沒有動。在 CAD 另存成 2018 的 DXF（文字格式）再改那一份")


def writable(p):
    """DWG 只讀不改：改了要重寫整個檔，沒動到的東西也會變。"""
    if Path(p).suffix.lower() == ".dwg":
        raise Stop(
            f"{Path(p).name} 是 DWG，不能直接改。先跑 python cad.py dwg {typable(Path(p).name)} 轉成 DXF，改那一份；交出去的時候 deliver 會轉回 DWG"
        )


def opened(p):
    """有人正在 AutoCAD 開著同名的圖（旁邊有 .dwl）：回傳他的名字，看不出來是誰就回「有人」；沒有是空的。
    AutoCAD 當掉也會留下這個檔，所以只提醒，不擋。"""
    f = Path(p).with_suffix(".dwl")
    try:
        return (wording(f).strip().split("\n")[0][:40] or "有人") if f.is_file() else ""
    except OSError:  # 鎖著讀不到，那就是開著
        return "有人"


def write(p, b):
    """先寫到旁邊再換過去，寫到一半斷掉也不會壞。"""
    writable(p)
    p = Path(p)
    t = p.with_name(p.name + ".tmp")
    t.write_bytes(b)
    swap_in(t, p)


def home(e, doc):
    """這個物件在哪個圖塊、模型或圖紙裡，回傳名稱。ezdxf 不認得的物件（表格、Civil 3D 的）也找得到。"""
    o = e.dxf.get("owner")
    return next((b.name for b in doc.blocks if b.block_record_handle == o), None)


def handle_of(tag, doc, path, whole=False):
    """讀圖工具給的編號（#2D7、#2D7.3）→ 圖檔裡那個物件的編號。底圖裡的、打錯的、AutoCAD 表格裡的，當場說。whole：要整個刪掉的，表格也可以。"""
    h = tag.strip().lstrip("#")
    if "|" in h:
        raise Stop(f"#{h} 在底圖 {h.split('|')[0]} 裡，這張圖改不到，要去原檔改")
    if "." in h:  # 圖塊裡面的：真正的物件在圖塊定義裡
        from read import Lost, Reader

        try:
            h = Reader(path).tagged(h)[0]["sub"]
        except Lost as e:
            raise Stop(str(e)) from None
    if h.upper() not in doc.entitydb:
        raise Stop(f"這張圖沒有 #{h}。可能已經刪掉了，或是別張圖的編號")
    e = doc.entitydb[h.upper()]
    if e.dxftype() == "ACAD_TABLE" and not whole or (home(e, doc) or "").upper().startswith("*T"):
        raise Stop(
            f"{tag} 是 AutoCAD 的表格。看得到的字只是它存的一份畫面，在這裡改了，AutoCAD 一更新表格就變回舊的。"
            "請人在 AutoCAD 改那一格，或先炸開（EXPLODE）存檔再改；整張不要了可以 drop"
        )
    return h.upper()


def obj(doc, path):
    """改圖的程式裡用的 obj("#2D7")：編號 → ezdxf 的物件。"""
    return lambda tag: doc.entitydb[handle_of(tag, doc, path)]


def drop(doc, path):
    """改圖的程式裡用的 drop("#361,#362")：刪掉這幾個，不管在模型、圖紙還是圖塊裡。"""

    def go(tags):
        E = [
            doc.entitydb[handle_of(t, doc, path, whole=True)]
            for t in (re.split(r"[,、\s]+", tags.strip()) if isinstance(tags, str) else tags)
        ]
        for e in E:
            if e.dxftype() == "ATTRIB":
                raise Stop(f"#{e.dxf.handle} 是圖塊的屬性，不能單獨刪。要清空就 swap 成空字串，或刪整個圖塊")
            doc.blocks.get(home(e, doc)).delete_entity(e)
        return len(E)

    return go


ALIKE = (("Øø⌀∅φΦ", "%%[cC]"), ("°", "%%[dD]"), ("±", "%%[pP]"), ("%", "%%%"))  # 同一個符號的幾種寫法


def loose(t):
    """一段字換成找它用的寫法：Ø、φ、%%C 是同一個符號，圖上寫哪一種都找得到。"""
    same = {c: f"(?:{code}|[{signs}])" for signs, code in ALIKE for c in signs}
    return "".join(same.get(c, re.escape(c)) for c in t)


def as_drawn(new, was):
    """換上去的字，符號照圖上那一處原本的寫法。"""
    for signs, code in ALIKE if "%%" not in new else ():
        if m := re.search(f"{code}|[{signs}]", was):
            new = re.sub(f"[{signs}]", lambda _: m[0], new)
    return new


def swap(doc, path):
    """改圖的程式裡用的 swap("#8E3,#285", "22.72", "22.70")：這幾個物件上的字換掉，引線、屬性、多行文字都可以。
    哪一個上面沒有舊的字，就整個不算；22.7 不會換到 22.72 裡面的。"""

    def go(tags, old, new):
        rx = re.compile(
            (r"(?<!\d)(?<!\d\.)" if old[:1].isdigit() else "")
            + loose(old)
            + (r"(?!\d|\.\d)" if old[-1:].isdigit() else "")
        )
        n = 0
        for tag in re.split(r"[,、\s]+", tags.strip()) if isinstance(tags, str) else tags:
            e = doc.entitydb[handle_of(tag, doc, path)]
            t = e.dxftype()
            if t == "DIMENSION" and not rx.search(e.dxf.get("text", "")):
                raise Stop(f"{tag} 是標註，數字是量出來的，不能直接換。要改的是它量的那條線")
            C = (
                [(e, "text")]
                if t == "MTEXT"
                else [(e.context.mtext, "default_content")]
                if t == "MULTILEADER" and e.context.mtext
                else [(a.dxf, "text") for a in e.attribs]
                if t == "INSERT"
                else [(e.dxf, "text")]
                if e.dxf.is_supported("text")
                else []
            )
            k = 0
            for o, key in C:
                raw = getattr(o, key)
                if re.match(r"\d{3}(?!\d)", old) and re.search(
                    rf"(?<![\d(,])\d{{1,3}}(?:,\d{{3}})*,{re.escape(old)}", raw
                ):
                    raise Stop(f"{tag} 上面的「{raw[:60]}」，{old} 是千分位後面的那一段，要整個數字一起寫，像 1,200")
                s, m = rx.subn(lambda m: as_drawn(new, m[0]), raw)
                if m:
                    setattr(o, key, s)
                    k += m
            if not k:
                now = "／".join(getattr(o, key) for o, key in C)
                raise Stop(f"{tag} 上面沒有「{old}」" + (f"，寫的是「{now[:80]}」" if now else f"，它是{t}，沒有字"))
            n += k
        return n

    return go


def inside(only, k, c):
    """這個物件在不在交代的範圍裡。"""
    q = c["card"].get(k, {})
    w = c["where"].get(k, "")
    for o in only:
        if o.strip().startswith("#"):
            o = "編號:" + o.replace("#", "")
        a, _, b = o.replace("：", ":", 1).partition(":")
        L = [x.strip() for x in re.split("[,、]", b)]
        if (
            a == "圖層"
            and any(fnmatch.fnmatch(q.get("layer", "").lower(), x.lower()) for x in L)
            or a == "圖"
            and any(x.lower() in w.lower() for x in L)
            or a == "編號"
            and {k, *q.get("own", ())} & {x.upper() for x in L}
            or a == "種類"
            and q.get("kind", "") in [x.upper() for x in L]
        ):
            return True
        if a == "框" and q.get("box"):
            x0, y0, x1, y1 = map(float, L)
            u = q["box"]
            return (
                True if u[0] >= x0 - 1e-6 and u[1] >= y0 - 1e-6 and u[2] <= x1 + 1e-6 and u[3] <= y1 + 1e-6 else False
            )
        if a not in ("圖層", "圖", "編號", "種類", "框"):
            raise Stop(f"看不懂範圍「{o}」，要寫成 #2D7,#3F、圖層:C-*、圖:D-01、框:x0,y0,x1,y1 或 種類:TEXT")
    return False


# ---- 把一段改動搬到另一版上 ----
def wanted(d, keys, table):
    """這幾筆用到哪些圖層、線型、字型、標註樣式。table 是 {(種類, 名稱): 編號}，回傳用到的編號。"""
    kind = {8: "LAYER", 6: "LTYPE", 7: "STYLE", 3: "DIMSTYLE"}
    ids, out, todo = set(table.values()), set(), [k for k in keys if k in d.at]
    while todo:
        for c, v in d.tags(todo.pop()):
            h = (
                table.get((kind[c], v.strip().lower()))
                if c in kind
                else KEY(v.strip().encode())
                if c in LINKS
                else None
            )
            if h in ids and h not in out:
                out.add(h)
                todo.append(h)  # 圖層又用到線型，標註樣式又用到字型
    return out


def apply(cur, a, b, only=()):
    """把「a 改成 b」的那些改動，套到 cur 上。cur 在同一個物件又改過別的，就是衝突，列出來不動手。
    回傳（新檔的位元組, {改了幾個、已經是那樣的幾個、clash: 衝突}）。"""
    c = dd.compare(a, b)
    if c["mixed"]:
        raise Stop(
            f"有 {c['mixed']} 個物件編號一樣、種類卻不同：這份檔整個重新編過號（多半是貼到新檔過），照編號搬會搬錯，沒有動。先用 diff 看差在哪，再用 edit 照著改"
        )
    pick = lambda ks: [k for k in ks if not only or inside(only, k, c)]
    ch, de, ad = pick(c["changed"]), pick(c["deleted"]), pick(c["added"])
    clash = []
    W = c["where"]
    like_a, like_b = alike(cur, a, [*ch, *de]), alike(cur, b, [*ch, *ad])
    name = lambda k: f"{W[k]} {k} {c['say'][k][0] or c['say'][k][1]}"
    for k in ch:
        if k not in cur.at:
            clash.append(f"{name(k)}：這邊已經刪掉了")
        elif k not in like_a and k not in like_b:
            clash.append(f"{name(k)}：兩邊都改過")
    for k in de:
        if k in cur.at and k not in like_a:
            clash.append(f"{name(k)}：要刪掉，但這邊又改過")
    lay = lambda d: {d.units[i].key: d.raw(i) for i, u in enumerate(d.units) if u.kind == "LAYOUT"}
    L = [k for k in {*lay(a), *lay(b)} if (k in lay(a)) != (k in lay(b))]
    if L:
        clash.append(f"這次改動多了或少了 {len(L)} 個配置，不能單獨搬，請整版退回或手動做")
    sheet = [x for x in c["settings"] if x.startswith("圖塊「")]
    clash += [f"{x}：不能單獨搬" for x in sheet]
    blocks = lambda d: {u.home.lower() for u in d.units if u.kind == "BLOCK"}
    BA, BC = blocks(a), blocks(cur)
    born = {u.home for k in ad for u in [b.units[b.at[k]]] if u.sec == "BLOCKS" and u.home.lower() not in BA}
    ad = [k for k in ad if b.units[b.at[k]].home not in born]  # 整個新的圖塊，連名字一起帶
    bare = lambda d, n: [
        remap(d.raw(i), lambda c, v: b"" if c in LINKS else None).replace(b"\r", b"")
        for i, u in enumerate(d.units)
        if u.sec == "BLOCKS" and u.home.lower() == n.lower()
    ]
    clash += [f"圖塊「{n}」兩邊都新加了，內容不一樣" for n in born if n.lower() in BC and bare(b, n) != bare(cur, n)]
    info = {
        "changed": len(ch),
        "deleted": len(de),
        "added": len(ad),
        "clash": clash,
        "list": [f"{name(k)}" for k in (*ch, *de, *ad)][:40],
    }
    if clash:
        return None, info
    swap, drop, add = {}, [], []
    seed = [max(d.top() for d in (cur, a, b)) + 1]
    names = {}
    have = {cur.name_of(u).lower() for u in cur.units if u.kind == "BLOCK"}

    def fresh():
        seed[0] += 1
        return f"{seed[0] - 1:X}"

    eol = b"\r\n" if b"\r\n" in cur.data[:400] else b"\n"
    ends = lambda x: x.replace(b"\r\n", b"\n").replace(b"\n", eol) if eol == b"\r\n" else x.replace(b"\r\n", b"\n")

    def handles(raw, table):
        return (
            remap(raw, lambda c, v: table[KEY(v)].encode() if c in LINKS and KEY(v) in table else None)
            if table
            else raw
        )

    def rename(raw):
        return remap(
            raw,
            lambda c, v: (
                names[t].encode(b.codec, "surrogateescape")
                if c in (2, 3) and names.get(t := b.text(v), t) != t
                else None
            ),
        )

    BR = {b.name_of(u): u.key for u in b.units if u.kind == "BLOCK_RECORD"}

    def bring(block):
        """把 b 的一個圖塊整個帶過來，編號全部換新的。名字撞到（標註的畫面 *D12 這種）就換名字。"""
        if block in names:
            return
        names[block] = (
            block
            if block.lower() not in have
            else next(
                n
                for i in range(1, 10**6)
                if (n := f"{re.match(r'[*]?[A-Za-z]*', block)[0] or 'B'}{90000 + i}").lower() not in have
            )
        )
        have.add(names[block].lower())
        I = [i for i, u in enumerate(b.units) if u.sec == "BLOCKS" and u.home == block]
        [bring(q) for i in I for q in b.needs(i) if q.lower() not in have or q.startswith("*")]
        t = {h: fresh() for i in I for h in own(b.raw(i))}
        t[BR[block]] = fresh()
        add.append(("BLOCKS", ends(rename(handles(b"".join(b.raw(i) for i in I), t)))))
        add.append(("BLOCK_RECORD", ends(rename(handles(b.raw(BR[block]), t)))))

    def carry(k, table=None):
        """b 的一個物件，帶上 cur 沒有的圖塊；標註的畫面一定重新帶，才不會指到舊的。"""
        for q in b.needs(b.at[k]):
            if q.lower() not in have or q.upper().startswith("*D"):
                bring(q)
        return ends(rename(handles(b.raw(k), table)))

    [bring(n) for n in sorted(born) if n.lower() not in BC]
    for k in ch:
        if k not in like_b:  # 屬性、結尾記號自己的編號，可能剛好是這邊別的東西在用的
            took = (own(b.raw(k)) - own(cur.raw(k))) & cur.ids
            swap[k] = carry(k, {h: fresh() for h in took})
    drop = [k for k in de if k in cur.at]
    prev = {}
    last = None
    for u in b.units:
        prev[u.key] = (
            last
            if last and b.units[b.at[last]].home == u.home and b.units[b.at[last]].kind not in ("SECTION", "BLOCK")
            else None
        )
        last = u.key
    ren = {}
    pb, pc = dd.places(b), dd.places(cur)
    spot = {
        pc(u.home): "ENTITIES" if u.home.lower() in ("*model_space", "*paper_space") else u.home
        for u in cur.units
        if u.kind == "BLOCK"
    }  # 圖紙照名字對。CAD 存檔時開著哪一張，哪一張的內容就換地方放
    for k in ad:  # 編號被這邊拿去用了就換一個；上下順序照 b 的，接在同一個物件後面
        if k in like_b:
            continue
        ren[k] = fresh() if own(b.raw(k)) & cur.ids else k
        t = {h: (ren[k] if h == k else fresh()) for h in own(b.raw(k))} if ren[k] != k else None
        p = prev[k]
        while p and (p in drop or p not in cur.at) and p not in ren:
            p = prev[p]
        add.append((p if p in cur.at else spot.get(pb(b.units[b.at[k]].home), b.units[b.at[k]].home), carry(k, t)))
    T = {("LAYER", "圖層"), ("STYLE", "字型樣式"), ("DIMSTYLE", "標註樣式"), ("LTYPE", "線型")}
    key = lambda d, u: (u.kind, d.name_of(u).lower())
    TA, TB, TC = (
        {key(d, u): u.key for u in d.units if u.sec == "TABLES" and u.kind in {t for t, _ in T}} for d in (a, b, cur)
    )
    n, idle = 0, []
    used = wanted(b, [*ch, *ad, *(u.key for u in b.units if u.home in born)], TB)
    for t, h in TB.items():  # 圖層、樣式：b 多的、搬過來的東西用得到的才補進來；b 改過的跟著改
        if t not in TC and t not in TA:
            if h not in used:
                idle.append(b.name_of(b.units[b.at[h]]))
                continue
            add.append((t[0], ends(handles(b.raw(h), {h: fresh()} if h in cur.ids else None))))
            n += 1
        elif (
            t in TA
            and t in TC
            and not only
            and any(x.startswith(dict(T)[t[0]] + "「") and f"「{t[1]}」" in x.lower() for x in c["settings"])
        ):
            swap[TC[t]] = ends(handles(b.raw(h), {h: TC[t]}))
            n += 1
    dead = {h for k in drop for h in own(cur.raw(k))}
    out = Dxf(forget(Dxf(cur.patch(swap, drop, add)), dead))
    if out.twice - cur.twice:
        raise Stop(f"合起來有 {len(out.twice - cur.twice)} 個編號重複，沒有存。這是工具的錯，請回報")
    out = out.sealed()
    info |= {
        "already": sum(k in like_b for k in (*ch, *ad)) + sum(k not in cur.at for k in de),
        "settings": n,
        "idle": [x for x in idle if x != "VIEWPORTS"],  # 這一個是轉 DWG 時自己多出來的
        "renumbered": sum(k != v for k, v in ren.items()),
    }
    try:
        sound(cur.data)
    except Exception:
        bad = parse(out).audit().errors  # 原本就要用救的才讀得進去
    else:
        try:
            bad = sound(out).audit().errors
        except Exception as e:
            info["clash"] = [f"合起來的檔讀不回來，沒有存：{type(e).__name__} {str(e)[:120]}"]
            return None, info
    if bad:
        info["clash"] = [f"合起來的檔有毛病，沒有存：{str(e.message)[:120]}" for e in bad[:5]]
        return None, info
    return out, info


# ---- 改圖：做完才存，沒動到的留原文 ----
@contextmanager
def edit(path, say, only=(), by="agent", save=True, strict=True, check=True, few=None):
    """改圖。with 裡面拿到 ezdxf 的圖，離開時才存。
    中途出錯、或動到交代範圍以外的東西（strict），檔案就維持原樣。離開之後 doc.result 有這次動到什麼；check 會順便查有沒有改出新的毛病（約 1 秒）。
    few：只會動到這幾個編號的物件，大檔就只讀這幾個；做不到會丟出 few.Whole，要不給 few 重來一次。"""
    p = Path(path).resolve()
    before = p.read_bytes()
    writable(p)
    plain(before, p.name)
    src = Dxf(before, str(p))
    if "SECTION:ENTITIES" not in src.at:
        raise Stop(f"{p.name} 裡找不到放物件的那一段，寫法這套工具不認得，檔案沒有動。在 CAD 另存成 2018 的 DXF 再改")
    if few:
        import few as F

        small, doc = F.take(src, few)
    else:
        doc = parse(src.sealed())  # 原檔的「下一個編號」太小的話，一讀進來就會撞號
    doc.result = None
    doc.before = None
    if save:
        v = Vault(p.parent, make=True)
        x = v.save("開始改之前", by="自動", check=False)
        if (c := x.get("files", {}).get(rel(p, v.dir), {})) and "changed" in c:
            doc.before = {"v": x["v"], **{k: len(c[k]) for k in ("changed", "deleted", "added")}}
    only = [
        "#" + ",#".join(handle_of(h, doc, p) for h in re.split("[,、]", o)) if o.strip().startswith("#") else o
        for o in only
    ]
    yield doc
    b = F.put(src, small, doc) if few else graft.save(src, doc)
    c = dd.compare(src, b)
    c["outside"] = [k for k in (*c["changed"], *c["deleted"], *c["added"]) if only and not inside(only, k, c)]
    if c["outside"] and strict:
        raise Stop(
            "動到交代範圍以外的東西，沒有存：\n"
            + "\n".join(f"  {c['where'][k]} #{k} {c['say'][k][0] or c['say'][k][1]}" for k in c["outside"][:12])
        )
    write(p, b)
    doc.change = (src, Dxf(b), c)
    try:
        doc.result = Vault(p.parent).save(say, by=by, only=only, check=check) if save else c
        if save and (who := opened(p)):
            doc.result["open"] = who
    except BaseException:
        write(p, before)
        raise  # 存版本失敗，圖也要回到原樣


# ---- 證明 ----
def prove(a, b, only=(), picture=True):
    """三種互不相干的方法：原文比對、樣子比對、把兩版畫出來逐點比。任何一種對不起來都會寫出來。
    picture：True 是大檔只畫有改到的那幾張，"all" 是每一張都畫，False 不畫。"""
    A, B = Dxf.open(a), Dxf.open(b)
    c = Vault.change(None, A, B, only)
    n = c["before"]
    kept = n - len(c["changed"]) - len(c["deleted"])
    why = []
    r = {
        "sha": [sha(A.data), sha(B.data)],
        "objects": n,
        "untouched": kept,
        "byte_same": c["same"],
        "look_same": len(c["rewritten"]),
        "renumbered": len(c["renumbered"]),
        "mixed": c["mixed"],
        "changed": len(c["changed"]),
        "deleted": len(c["deleted"]),
        "added": len(c["added"]),
        "settings": c["settings"],
        "outside": [f"{c['where'][k]} #{k} {c['say'][k][0] or c['say'][k][1]}" for k in c["outside"]],
    }
    if c["same"] + len(c["rewritten"]) + len(c["renumbered"]) != kept:
        why.append("數量兜不攏")
    if picture:
        import look_diff

        r["picture"] = look_diff.compare(a, b, c, every=picture == "all")
        why += [
            f"{s['sheet']}：畫面有 {len(s['odd'])} 塊變了，清單裡卻沒有對應的物件" for s in r["picture"] if s["odd"]
        ]
    if c["outside"]:
        why.append(f"動到交代範圍以外的 {len(c['outside'])} 個")
    r["why"] = why
    r["ok"] = not why
    return r


# ---- 指令 ----
def lines(c, most=30):
    """一張圖改了什麼，一個物件一行。"""
    from read import ZH

    W, S = c["where"], c["say"]

    def q(k, i, bare=False):
        kind, layer, text = [*S[k][i].split(" ", 2), "", ""][:3]
        text = re.sub(r"\s+", " ", re.sub(r"\\\\[Pn]|\\n", " ", text.strip("'\""))).strip()[:60]
        return f"{ZH.get(kind, kind)}" + (f"「{text}」" if text and not bare else "") + f"［{layer}］"

    L = (
        [
            (
                k,
                f"改　{W[k]} #{k} {q(k, 0, any(d[0] == '文字' for d in c['changed'][k]))}：{dd.tell_diff(c['changed'][k])[:400]}",
            )
            for k in c["changed"]
        ]
        + [(k, f"刪　{W[k]} #{k} {q(k, 0)}") for k in c["deleted"]]
        + [(k, f"加　{W[k]} #{k} {q(k, 1)}") for k in c["added"]]
    )
    L = [t for _, t in sorted(L, key=lambda x: W[x[0]].startswith("圖塊「"))]  # 圖面上直接看得到的先列
    L += [f"設定　{x}" for x in c["settings"]]
    return L[:most] + ([f"…還有 {len(L) - most} 個，加 --all 看全部"] if len(L) > most else [])


def say_file(f, x, most=30):
    if x.get("unread"):
        return [f"{f}：{x['unread']}"]
    if x.get("first"):
        return [f"{f}：第一次存，{x['objects']:,} 個物件"]
    if x.get("removed"):
        return [f"{f}：檔案不見了，也記下來了"]
    L = (
        [
            f"{f}：改 {len(x['changed'])}、刪 {len(x['deleted'])}、加 {len(x['added'])}，其他 {x['before'] - len(x['changed']) - len(x['deleted']):,} 個沒動"
        ]
        + strange(x.get("mixed"), x["before"], x["before"] - len(x["changed"]) - len(x["deleted"]))
        + ["  " + l for l in lines(x, most)]
    )
    if x.get("outside"):
        L.append(f"  **動到交代範圍以外的 {len(x['outside'])} 個**：" + "、".join(x["outside"][:12]))
    return (
        L
        + [f"  **{w}**" for w in x.get("blind", [])]
        + [f"  **新的毛病** {w}" for w in x.get("worse", [])[:10]]
        + (
            [
                f"  **還有 {len(x['worse']) - 10} 個新的毛病**，看全部：python cad.py check {typable(f)} --since 改之前那一版 --all"
            ]
            if len(x.get("worse", [])) > 10
            else []
        )
        + (
            [
                f"  **改之前對得起來、現在對不上的數字 {len(x['slip'])} 個**：{'；'.join(x['slip'][:8])}。多半是有一樣沒跟著改：字、圖上的線、引線的箭頭"
            ]
            if x.get("slip")
            else []
        )
        + [f"  原本就有，改過還在　{w}" for w in x.get("still", [])[:6]]
        + [f"  修好了　{w}" for w in x.get("better", [])[:6]]
        + (
            [
                f"  檔案大（{x['unchecked'] / 1e6:.0f} MB），**沒有查有沒有改出新的毛病**。要查：python cad.py check {typable(f)} --since 改之前那一版"
            ]
            if x.get("unchecked")
            else []
        )
    )


def strange(mixed, n, kept):
    """編號對不起來、或大部分都不一樣，要先說，後面的數字才看得懂。"""
    return (
        [f"  **編號對不起來**：有 {mixed} 個物件編號一樣、種類卻不同，可能整份貼到新檔過。改用樣子來對，上下順序沒有比"]
        if mixed
        else []
    ) + (["  **大部分都不一樣，不像是同一張圖改出來的**"] if n > 20 and kept < n / 2 else [])


def proved(r):
    """每一張都對得起來，也沒有少掉哪一張，才算證明了。"""
    return all(x["ok"] for x in r["files"].values()) and not r["gone"]


def say(verb, r, most=30):
    if verb == "log":
        return (
            "\n".join(
                f"v{x['v']}　{x['time']}　{x.get('by', '')}　{x['say']}"
                + "".join(
                    f"\n      {f}："
                    + "、".join(
                        f"{t} {q[k]}"
                        for k, t in (
                            ("changed", "改"),
                            ("deleted", "刪"),
                            ("added", "加"),
                            ("settings", "設定"),
                            ("outside", "超出範圍"),
                            ("worse", "新的毛病"),
                        )
                        if q.get(k)
                    )
                    for f, q in x.get("files", {}).items()
                    if any(q.get(k) for k in ("changed", "deleted", "added", "settings"))
                )
                + "".join(
                    f"\n      ✓ {a['by']} 核可（{a['time'][:16].replace('T', ' ')}）：{a['say']}" for a in x["approved"]
                )
                + "".join(
                    f"\n      → {a['time'][:16].replace('T', ' ')} 交出去{'（草稿）' if a['draft'] else ''}：交付/{a['folder']}"
                    for a in x["sent"]
                )
                for x in r
            )
            or "還沒有任何版本"
        )
    if verb == "diff":
        return "\n".join(
            [f"{r['from']} → {r['to']}"]
            + [l for f, x in r["files"].items() for l in say_file(f, x, most)]
            + ([] if r["files"] else ["  圖一樣，沒有改"])
        )
    if verb == "prove":
        L = [
            f"{r['from']} → {r['to']}：" + ("別的都沒動" if proved(r) else "**有對不起來的，看下面**")
            if r["files"] or r["gone"]
            else "兩版的圖一樣"
        ]
        L += [f"  **少了 {f}**，前一版還有" for f in r["gone"]]
        L += [f"  多了 {f}，前一版沒有，沒得比" for f in r["new"]]
        L += [f"  {f} 也變了，只比了同名的 DXF" for f in r["twin"]]
        L += [f"  **{f} 現在還有沒存的改動，不在這次證明裡。** 先 save 再證明" for f in r["unsaved"]]
        for f, x in r["files"].items():
            L += (
                [
                    f"{f}　{x['sha'][0][:8]} → {x['sha'][1][:8]}",
                    f"  原本 {x['objects']:,} 個物件：沒動 {x['untouched']:,}（原文一個字都沒變的 {x['byte_same']:,}），改 {x['changed']}、刪 {x['deleted']}、加 {x['added']}",
                ]
                + strange(x.get("mixed"), x["objects"], x["untouched"])
                + [
                    f"  {q['sheet']}：畫面變了 {q['spots']} 塊，都說得出是哪個物件"
                    if not q["odd"]
                    else f"  **{q['sheet']}：有 {len(q['odd'])} 塊畫面變了，說不出是誰改的**"
                    for q in x.get("picture", [])
                    if q["spots"]
                ]
                + (
                    [f"  另外 {n} 張沒有改到東西，檔案大，沒有畫出來比，只比過原文。要全部畫就加 --all"]
                    if (n := sum(bool(q.get("skipped")) for q in x.get("picture", [])))
                    else []
                )
                + [f"  設定　{q}" for q in x["settings"][:8]]
                + [f"  超出範圍　{q}" for q in x["outside"][:12]]
                + [f"  **{w}**" for w in x["why"]]
            )
        return "\n".join(L)
    if verb == "approve":
        return (
            f"記下來了：{r['by']} 核可 v{r['v']}，原話「{r['say']}」"
            + (f"（{r['where']}）" if r["where"] else "")
            + "\n"
            + "\n".join(f"  {f}　{h[:8]}" for f, h in r["files"].items())
        )
    if r.get("nothing"):
        return f"跟 v{r['v']} 一樣，沒有東西要存"
    if r.get("stopped"):
        return "**沒有動手**，有衝突，要先決定用哪一邊：\n" + "\n".join(
            f"  {x}" for q in r["files"].values() for x in q["clash"][:20]
        )
    if verb == "back":
        return f"退回 v{r['back']} 了，{r['files']} 個檔一個位元組都不差，現在是 v{r['v']}" + (
            f"。退之前沒存的先存成 v{r['kept']}" if r["kept"] else ""
        )
    s = r.get("saved", r)
    return (
        {"undo": f"取消了 v{r.get('undo')} 的改動，後面改的都還在。", "merge": f"合起來了：{r.get('merge')}。"}.get(
            verb, ""
        )
        + f"存成 v{s['v']}　{s.get('say', '')}\n"
        + "\n".join(l for f, x in s.get("files", {}).items() for l in say_file(f, x, most))
        + "".join(
            f"\n  他多加的{'、'.join(f'「{i}」' for i in x['idle'][:8])}沒有東西在用，沒有帶過來"
            for x in (r.get("files", {}).values() if verb == "merge" else ())
            if x.get("idle")
        )
        + (
            f"\n  **{r['open']} 正在 AutoCAD 開著這張圖**（旁邊有 .dwl）：他看到的還是舊的，一存檔就會蓋掉這次改的。請他關掉再重開；或不用關，跑 python cad.py acad 這張圖 --edits，他在自己開著的圖裡一處一處套用。AutoCAD 當掉也會留下這個檔，沒有人開著就不用管"
            if r.get("open")
            else ""
        )
    )


def lean(x):
    """給 --json 的：拿掉又大又用不到的。"""
    if isinstance(x, dict):
        return {k: lean(v) for k, v in x.items() if k not in ("card", "used", "new_names")}
    return [lean(v) for v in x] if isinstance(x, (list, tuple)) else x


BIG_EDIT = float(os.environ.get("CAD_BIG_EDIT", 3e6))  # 超過這麼大的檔，改圖時只讀點名的那幾個物件
ONLY = "只准動到：#2D7,#3F、圖層:C-*、圖:D-01、框:x0,y0,x1,y1、種類:TEXT。可以給好幾次，其中一個就算"
HOW = {
    "save": """存一版，附上動到了什麼、有沒有超出交代的範圍、有沒有改出新的毛病。
cad.py edit 會自己存。人在 CAD 改過、或重跑畫圖程式以後，用這個存。

    python cad.py save work/案子 -m "王技師在 AutoCAD 改了陰井 A2" --only 圖:D-01""",
    "log": "有哪些版：每一版動到什麼、誰核可過、交出去過沒有。",
    "diff": """兩版差在哪，一個物件一行。不寫版次：有還沒存的改動，就比現在和最後一版；沒有就比最後兩版。

    python cad.py diff work/案子 v3 v7
    python cad.py diff 我們的.dxf 他傳來的.dwg      直接比兩個檔，不用存過版本""",
    "prove": """證明別的都沒動：原文、樣子、畫面三種方法各查一次，任何一種對不起來都會寫出來。不寫版次就是最後兩版。
檔案很大時只畫有改到的那幾張，會說有幾張沒畫；--all 每一張都畫。

    python cad.py prove work/案子 v3 v7
    python cad.py prove 前.dxf 後.dxf --only 圖:D-01      直接比兩個檔""",
    "back": """整個退回某一版，一個位元組都不差。退回也算一版，後面的不會不見；沒存的會先存起來。

    python cad.py back work/案子 v3""",
    "undo": """只取消那一次的改動，後面改的留著。後面又改過同一個物件，就停下來列出來。

    python cad.py undo work/案子 v5""",
    "merge": """對方拿 v3 去改，這邊也繼續改了，合起來。兩邊都改到的同一個物件會列出來，不會自己選。

    python cad.py merge work/案子 他改的.dxf --base v3 --who 王技師""",
    "approve": """記下誰核可哪一版，綁在那一版的內容上，之後改了就不算。
**agent 不能自己核可**：要有本人的原話，或他在審圖頁勾過「這一版我核可」。

    python cad.py approve work/案子 v7 --by 王技師 --words "第 7 版可以送" --where "LINE 12/29"
    python cad.py approve work/案子 --by 王技師         他在審圖頁核可過，不用寫哪一版，也不用寫原話""",
}


def two(a, b, t):
    """不在版本裡的兩個檔。DWG 先轉到暫存的資料夾 t，掛的底圖一起帶過去，畫面才比得準。"""
    out = []
    for i, f in enumerate((a, b)):
        p = Path(f)
        if not p.is_file():
            raise Stop(f"找不到 {f}")
        if p.suffix.lower() != ".dxf":
            d, q = Dxf.open(p), Path(t, str(i), p.stem + ".dxf")
            q.parent.mkdir()
            q.write_bytes(d.data)
            for x in {x.replace("\\", "/") for x in d.xref_paths().values()}:
                for y in (Path(x), Path(x).with_suffix(".dxf")):
                    if not y.is_absolute() and ".." not in y.parts and (p.parent / y).is_file():
                        (q.parent / y).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy(p.parent / y, q.parent / y)
            p = q
        out.append(p)
    return out


def main(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    V = a.add_subparsers(dest="verb", required=True)
    P = {
        v: V.add_parser(v, description=t, formatter_class=argparse.RawDescriptionHelpFormatter) for v, t in HOW.items()
    }
    for v, p in P.items():
        p.add_argument("case", metavar="案子", help="案子的資料夾，或裡面的圖")
    P["save"].add_argument("-m", dest="say", required=True, metavar="改了什麼", help="一句話，寫進版本紀錄")
    P["save"].add_argument("--fast", action="store_true", help="不查有沒有改出新的毛病")
    for v in ("diff", "prove"):
        P[v].add_argument("a", nargs="?", metavar="舊的", help="v3，或另一個檔")
        P[v].add_argument("b", nargs="?", metavar="新的", help="v7")
    for v in ("back", "undo"):
        P[v].add_argument("v", metavar="版次", help="v3")
    P["approve"].add_argument("v", nargs="?", metavar="版次", help="不寫就是他在審圖頁核可的那一版")
    P["merge"].add_argument("theirs", metavar="他改的.dxf", help="對方改過傳回來的，DXF 或 DWG")
    P["merge"].add_argument("--base", required=True, metavar="v3", help="他是拿哪一版去改的")
    P["merge"].add_argument("--file", metavar="圖.dxf", help="案子裡有好幾張圖時，是哪一張")
    P["merge"].add_argument("--who", default="對方", help="誰改的")
    P["approve"].add_argument("--by", required=True, metavar="誰", help="核可的人")
    P["approve"].add_argument("--words", default="", metavar="原話", help="本人的原話，照抄")
    P["approve"].add_argument("--where", default="", metavar="在哪說的", help="LINE、電話、會議…，加上日期")
    P["prove"].add_argument("--no-picture", action="store_true", help="不比畫面，快一點")
    for v in ("save", "undo", "prove"):
        P[v].add_argument("--only", action="append", default=[], metavar="範圍", help=ONLY)
    for v in ("save", "back", "undo", "merge"):
        P[v].add_argument("--by", default="agent", metavar="誰", help="誰做的，不寫是 agent")
    for p in P.values():
        p.add_argument("--all", action="store_true", help="全部列出來")
        p.add_argument("--json", action="store_true", help="給程式讀的")
    q = a.parse_args(argv)
    v = q.verb
    try:
        if (
            v in ("diff", "prove")
            and Path(q.case).is_file()
            and q.a
            and (Path(q.a).is_file() or Path(q.a).suffix.lower() in CAD)
        ):
            names = [Path(q.case).name, Path(q.a).name]
            r = {"from": names[0], "to": names[1], "files": {}, "gone": [], "new": [], "twin": [], "unsaved": []}
            with tempfile.TemporaryDirectory() as t:
                A, B = two(q.case, q.a, t)
                if A.read_bytes() != B.read_bytes():
                    r["files"][names[1]] = (
                        Vault.change(None, Dxf.open(A), Dxf.open(B)) if v == "diff" else prove(A, B, q.only, picture(q))
                    )
        else:
            C = Vault(q.case, make=v == "save")
            r = do(C, q)
            tips = hints(C) if v == "save" and not q.fast else {}
    except Stop as e:
        print(
            json.dumps({"error": str(e)}, ensure_ascii=False) if q.json else str(e),
            file=sys.stdout if q.json else sys.stderr,
        )
        return 2
    if v != "save":
        tips = {}
    if q.json:
        print(json.dumps(lean(r) | ({"tips": tips} if tips else {}), ensure_ascii=False, default=str))
    else:
        import after

        print(say(v, r, 10**6 if q.all else 30))
        [print("\n".join(after.tell(x.get("left", []), x.get("bumps", [])))) for x in tips.values()]
    return int(isinstance(r, dict) and bool(r.get("stopped") or v == "prove" and not proved(r)))


def hints(C):
    """人在 CAD 改過、存進來的時候，也列出舊的數字還寫在哪、搬過的東西現在碰到什麼：{檔: {"left", "bumps"}}。"""
    import after

    out = {}
    for f, (A, B, c) in getattr(C, "pairs", {}).items():
        try:
            x = {"left": after.left(A, B, c, C.dir / f), "bumps": after.bumps(A, B, c, C.dir / f)}
        except Exception as e:  # 已經存好了，提醒做不出來不能算沒存成
            print(f"{f} 有沒有漏改、碰到什麼，沒有查成：{type(e).__name__} {str(e)[:80]}", file=sys.stderr)
            continue
        if x := {k: v for k, v in x.items() if v}:
            out[f] = x
    return out


def picture(q):
    return False if q.no_picture else "all" if q.all else True


def do(C, q):
    v = q.verb
    if v == "save":
        return C.save(q.say, q.by, q.only, check=not q.fast)
    if v == "log":
        return C.log()
    if v == "prove":
        y = C.rev(q.b)[0]
        return C.prove(q.a or max(1, y - 1), y, picture(q), q.only)
    if v == "back":
        return C.back(q.v, q.by)
    if v == "undo":
        return C.undo(q.v, q.only, q.by)
    if v == "merge":
        return C.merge(q.theirs, q.base, q.file, q.by, q.who)
    if v == "approve":
        return C.approve(q.v, q.by, q.words, q.where)
    D = [f for f in C.dirty() if Path(f).suffix.lower() in CAD and (C.dir / f).exists()]
    if q.a is None and D or q.a and not q.b and D:
        x = C.rev(q.a)[0]
        now = {
            f for f in {*D, *C.files(x)} if f in C.files(x) and (C.dir / f).exists() and Path(f).suffix.lower() in CAD
        }
        return {
            "from": f"v{x}",
            "to": "現在（還沒存）",
            "files": {
                f: C.change(C.dxf(x, f), Dxf.open(C.dir / f))
                for f in sorted(now)
                if C.read(x, f) != (C.dir / f).read_bytes()
            },
        }
    y = C.rev(q.b)[0] if q.b or not q.a else len(C.commits())
    x = C.rev(q.a)[0] if q.a else max(1, y - 1)
    return {
        "from": f"v{x}",
        "to": f"v{y}",
        "files": {
            f: C.change(C.dxf(x, f), C.dxf(y, f))
            for f in C.files(y)
            if Path(f).suffix.lower() in CAD and f in C.files(x) and C.read(x, f) != C.read(y, f)
        },
    }


def before_after(doc, now, out):
    """這次改的，改之前、改之後並排畫成一張。"""
    import look_diff

    was, _, c = doc.change
    p = Path(now)
    with tempfile.NamedTemporaryFile(dir=p.parent, prefix="~", suffix=".dxf", delete=False) as f:
        f.write(was.data)  # 放在圖旁邊，底圖才找得到
    try:
        n, all_ = look_diff.show(f.name, p, c, out)
    finally:
        gone(f.name)
    return (
        f"前後對照圖：{out}" + (f"（改到 {all_} 個地方，畫了前 {n} 個）" if all_ > n else "")
        if n
        else "改到的東西在圖上看不到，沒有前後對照圖"
    )


def trial(q, argv):
    """先試改給人看：整套在暫存的一份上做，原來的圖、版本紀錄都不動。"""
    import contextlib, io, os, stat

    p = Path(q.dxf).resolve()
    pic = Path(q.pic or p.with_name(f"{p.stem}_試改.png")).resolve()
    code = piped() if q.code == "-" else wording(q.code)
    try:
        t, top, to = rehearse(p)
    except (FileNotFoundError, Stop, OSError) as e:
        print(e, file=sys.stderr)
        return 2
    o, e = io.StringIO(), io.StringIO()
    try:
        (t / "~改.py").write_text(code, encoding="utf-8")
        skip = {"--try", q.dxf, q.code, q.pic, "--pic"}
        more = [x for x in argv if x not in skip]
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            r = main_edit([str(to), str(t / "~改.py"), *more, "--pic", str(pic)])
    finally:

        def again(fn, f, _):  # git 的檔是唯讀的，Windows 要先改掉才刪得了
            with contextlib.suppress(OSError):
                os.chmod(f, stat.S_IWRITE)
                fn(f)

        shutil.rmtree(t, onexc=again)

    def back(s):
        """暫存的位置換回他那個資料夾。--json 裡的路徑是跳脫過的（Windows 的 \\、中文），印給人看的不是；Windows 要人照打的用 /。"""
        for way in (
            *((lambda x, a=a: json.dumps(str(x), ensure_ascii=a)[1:-1]) for a in (True, False) if q.json),
            str,
            lambda x: Path(x).as_posix(),
        ):
            s = s.replace(way(t), way(top))
        return s.replace("~改.py", q.code)

    if e.getvalue():
        print(back(e.getvalue()).rstrip(), file=sys.stderr)
    if q.json:
        print(back(o.getvalue()).rstrip())
    elif r != 2:
        would = re.sub(r"(?<!會)存成 v(?=\d)", "會存成 v", back(o.getvalue()).rstrip())  # 還沒有存，不要說存了
        print(f"**試改，{p.name} 沒有動，也沒有多存一版。真的改會這樣：**\n" + would)
        print("把對照圖和上面這幾件給他看，他點頭以後，拿掉 --try 再跑一次就是真的改。")
    return r


def main_edit(argv=None):
    """改圖：給一段 Python，做完才存，出錯或動到範圍外就整個不算。裡面可以用：
    swap("#8E3,#285", "22.72", "22.70")   這幾個物件上的字換掉，引線、屬性、多行文字都可以；有一個上面沒有舊的字就不算
    drop("#361,#362")                      刪掉這幾個，在哪一張圖都可以
    obj("#2D7")                            拿一個物件（編號用 find、what 查），像 obj("#DB").translate(0.5, 0, 0) 往東移
    stretch("-0.5,0.95,1.2,1.3", 0, 0.10)   跟 AutoCAD 的拉伸一樣：框（左,下,右,上）裡的端點往右 0、往上 0.10，標註重新量。細節看 tools/stretch.py 開頭
    remeasure("#14A")                      自己搬過標註量的點以後，重新量、重新畫
    msp、doc                               模型空間、ezdxf 的整份圖，要加新的東西用"""
    a = argparse.ArgumentParser(
        prog="cad.py edit",
        description=main_edit.__doc__
        + """

    python cad.py edit 圖.dxf 改.py -m "陰井 A2 溝底改 22.70" --only "#2D7,#3F"
    echo 'swap("#2D7,#3F", "22.72", "22.70")' | python cad.py edit 圖.dxf - -m "…" --only "#2D7,#3F"

會自己存版本，原本沒存過的先存一份。沒動到的物件保留原檔的原文。""",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    a.add_argument("dxf", metavar="圖.dxf", help="要改的圖")
    a.add_argument("code", metavar="改.py", help="改圖的 .py，或 - 從標準輸入讀")
    a.add_argument("-m", dest="say", required=True, metavar="改了什麼", help="一句話，寫進版本紀錄")
    a.add_argument("--only", action="append", default=[], metavar="範圍", help=ONLY)
    a.add_argument("--by", default="agent", metavar="誰", help="誰做的，不寫是 agent")
    a.add_argument("--loose", action="store_true", help="動到範圍外也存，但會列出來")
    a.add_argument("--fast", action="store_true", help="不查有沒有改出新的毛病")
    a.add_argument(
        "--try", dest="trial", action="store_true", help="先試改：原來的圖不動，看會動到什麼，出一張前後對照圖給他點頭"
    )
    a.add_argument("--pic", metavar="圖.png", help="出一張前後對照圖。--try 不寫就放在圖旁邊，叫 圖名_試改.png")
    a.add_argument("--all", action="store_true", help="全部列出來")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    q = a.parse_args(argv)
    if q.trial:
        return trial(q, argv)
    import traceback, acad, ezdxf, stretch
    from records import Bad

    import few

    notes = []
    name = "<標準輸入>" if q.code == "-" else q.code
    note = ""
    try:
        text = piped() if q.code == "-" else wording(q.code)
        code = compile(text, name, "exec")
        q.dxf, note = workcopy(q.dxf)

        def go(K=None):
            with edit(q.dxf, q.say, q.only, q.by, strict=not q.loose, check=not q.fast, few=K) as doc:
                exec(
                    code,
                    {
                        "__name__": "edit",
                        "doc": doc,
                        "msp": doc.modelspace(),
                        "ezdxf": ezdxf,
                        "obj": (find := obj(doc, q.dxf)),
                        "swap": swap(doc, q.dxf),
                        "drop": drop(doc, q.dxf),
                        "stretch": stretch.stretch(doc, q.dxf, find, notes),
                        "remeasure": lambda tags: notes.extend(
                            filter(None, (stretch.remeasure(find(t)) for t in re.split(r"[,、\s]+", tags.strip())))
                        ),
                    },
                )
            return doc

        doc = None
        if Path(q.dxf).stat().st_size > BIG_EDIT and (K := few.plan(text, q.dxf)):
            try:
                doc = go(K)
            except Exception:  # 只讀幾個做不到，或程式出錯：整份讀再來一次，錯也由那一次說
                notes.clear()
        doc = doc or go()
    except (Stop, Bad, FileNotFoundError) as e:
        print("\n".join(x for x in (note, str(e)) if x), file=sys.stderr)
        return 2
    except Exception as e:
        at = next((f.lineno for f in reversed(traceback.extract_tb(e.__traceback__)) if f.filename == name), None)
        print(
            note
            + "\n" * bool(note)
            + f"改圖的程式出錯，圖沒有動：{type(e).__name__} {e}"
            + (f"（第 {at} 行）" if at else ""),
            file=sys.stderr,
        )
        return 2
    r = doc.result
    if q.pic:
        try:
            notes.append(before_after(doc, q.dxf, q.pic))
        except Exception as e:
            notes.append(f"**前後對照圖沒有畫成**：{type(e).__name__} {str(e)[:80]}")
    old, hit = [], []
    if o := acad.original(q.dxf):
        notes.append(f"要在他開著的 {o.name} 上一處一處看、照改：python cad.py acad {typable(o)} --edits")
    if b := doc.before:  # 上一版之後有人動過，可能是他在 AutoCAD 改的
        notes.insert(
            0,
            f"**動手之前，這個檔已經跟 v{b['v'] - 1} 不一樣**（改 {b['changed']}、刪 {b['deleted']}、加 {b['added']}），先存成 v{b['v']}。有人改過的話，先看他改了什麼：python cad.py diff {typable(Path(q.dxf).parent)} v{b['v'] - 1} v{b['v']}",
        )
    if not q.fast:
        import after, index

        if doc.change[0].data and len(doc.change[0].data) > BIG_EDIT:
            index.patch(q.dxf, *doc.change)  # 大圖整份重讀要二十幾秒，只換改過的那幾列
        try:  # 圖已經存好了，提醒做不出來也要說
            old = after.left(*doc.change, q.dxf)
            hit = after.bumps(*doc.change, q.dxf)
        except Exception as e:
            notes.append(f"**舊的數字還寫在哪、碰到了什麼，這次沒有查成**：{type(e).__name__} {str(e)[:80]}")
    if q.json:
        print(
            json.dumps(
                lean(r)
                | ({"note": note} if note else {})
                | ({"notes": notes} if notes else {})
                | ({"left": old} if old else {})
                | ({"bumps": hit} if hit else {}),
                ensure_ascii=False,
                default=str,
            )
        )
    else:
        print(
            "\n".join(
                [
                    *([note] if note else []),
                    *notes,
                    say("save", r, 10**6 if q.all else 30),
                    *(after.tell(old, hit) if old or hit else []),
                ]
            )
        )
    return int(any(x.get("worse") for x in r.get("files", {}).values()))


if __name__ == "__main__":
    sys.exit(main())
