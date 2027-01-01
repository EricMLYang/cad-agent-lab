"""用真的 CAD 開圖：打不打得開、有沒有錯、存一次掉了什麼、參照找不找得到、印出來字有沒有疊在一起。自己算得再準，也代替不了真的開一次。
用法：python cad.py real 圖.dxf [--out 資料夾] [--wait 秒] [--json]      --which 看這台電腦有哪些 CAD；--get 下載免費的 OpenCAD Studio 到 .cad/，下載一次就好（只有 Apple 晶片的 Mac 核對過）
有 --out 就留下真的印出來的 PDF（AutoCAD 還會留下整串訊息）。CAD 自己找（repo 的 .cad/、裝好的 App），要指定就設環境變數 CAD_ENGINE。圖和參照先複製到暫存資料夾再開，原檔不動；macOS 上還會斷網，也讀不到你的個人資料夾。
整條跑完過的只有 OpenCAD Studio 2026.53（GPL-3.0，另外執行，不跟這個 repo 綁在一起）。Windows 的 AutoCAD LT 2026 在 2027-01-01、02 試過：開圖、檢查、另存、出圖都動了，出完圖卻退不出來。退不出來的那一行拿掉了，還沒有人重測過整條；有 AutoCAD 的電腦跑 python tests/run.py realcad 就會真的開一次。
等太久會把它關掉，說停在哪一步，訊息照樣留下來。OpenCAD 沒問題，不等於 AutoCAD 沒問題，報告裡會寫是哪一套開的。"""

import argparse, contextlib, glob, hashlib, json, os, platform, re, shutil, signal, subprocess, sys, tempfile, time
from datetime import date
from html import unescape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import outfit

GET = (
    "https://github.com/HakanSeven12/OpenCADStudio/releases/download/v2026.53/OpenCADStudio-v2026.53-macos-arm64.dmg",
    "38f8b8d6c116677f7a05f3d1c7284e5d281e34856a4c87078e768de59c6f7dbd",
)
MM = 25.4 / 72  # PDF 的 1 點是多少公釐
HERE = Path(__file__).resolve().parents[1] / ".cad"  # 下載的 CAD 放這裡，不進 git，之後每次都用得到


class NoCad(Exception):
    pass


# ── 有哪些 CAD ──
def engines():
    """[(種類, 執行檔)]，第一個優先用。"""
    e = os.environ.get("CAD_ENGINE")
    app = "Contents/MacOS/OpenCADStudio"
    found = []
    if e:
        p = Path(e).expanduser()
        p = p / app if p.suffix == ".app" else p
        return [("autocad" if "accoreconsole" in p.name.lower() else "opencad", p)] if p.is_file() else []
    found += [
        ("autocad", Path(p))
        for p in sorted(glob.glob(r"C:\Program Files\Autodesk\AutoCAD *\accoreconsole.exe"), reverse=True)
    ]
    found += [
        ("opencad", p)
        for p in (d / "OpenCADStudio.app" / app for d in (HERE, Path("/Applications"), Path.home() / "Applications"))
        if p.is_file()
    ]
    w = shutil.which("OpenCADStudio")
    return found + ([("opencad", Path(w))] if w else [])


def fetch(folder):
    """下載 OpenCAD Studio，雜湊對了才解開。"""
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise NoCad(
            "自動下載只核對過 Apple 晶片的 Mac。別的系統到 https://github.com/HakanSeven12/OpenCADStudio/releases 下載，再用 CAD_ENGINE 指到執行檔"
        )
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    f = d / "get.dmg"
    subprocess.run(["curl", "-sSfL", "--max-time", "900", "-o", f, GET[0]], check=True)
    h = hashlib.sha256(f.read_bytes()).hexdigest()
    if h != GET[1]:
        f.unlink()
        raise NoCad(f"下載的檔跟核對過的不一樣（{h[:12]}…），已經刪掉")
    m = d / "mnt"
    subprocess.run(
        ["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", m, f], check=True, capture_output=True
    )
    try:
        subprocess.run(  # 壓縮著放，照樣能執行：686 MB 變 293 MB
            ["ditto", "--noclone", "--hfsCompression", m / "OpenCADStudio.app", d / "OpenCADStudio.app"], check=True
        )
    finally:
        subprocess.run(["hdiutil", "detach", m], capture_output=True)
        f.unlink()
        m.exists() and m.rmdir()
    return d / "OpenCADStudio.app"


def fence(work, exe, lisp=False):
    """macOS：斷網、只能寫暫存資料夾、讀不到個人資料夾。別的系統沒有這道，回傳空的。
    lisp：OpenCAD 的 LISP 是另一個程序，兩邊用 /tmp 裡的一條管子講話，只放行那一種名字。"""
    if platform.system() != "Darwin":
        return []
    home = Path.home()
    q = lambda s: json.dumps(s, ensure_ascii=False)  # 中文路徑寫成 \\u5370 的話，沙盒認不得，會變成什麼都不能寫
    keep = [p for p in (exe.parents[2] if len(exe.parents) > 2 else exe.parent, work) if home in p.parents]
    box = (
        f'(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (subpath {q(str(work))}) (literal "/dev/null") (literal "/dev/dtracehelper") (literal "/dev/tty"))(deny file-read* (subpath {q(str(home))}))'
        + "".join(f"(allow file-read* (subpath {q(str(p))}))" for p in keep)
    )
    if lisp:
        pipe = '(regex #"^(/private)?/tmp/ocs_plugin_[0-9a-f_]+$")'
        box += f"(allow file-write* {pipe})(allow network* (local unix-socket {pipe}))(allow network* (remote unix-socket {pipe}))"
    (work / "box.sb").write_text(box, encoding="utf-8")
    return ["sandbox-exec", "-f", str(work / "box.sb")]


# ── OpenCAD Studio ──
def alone(work):
    """它看到的環境：家目錄換成暫存資料夾。"""
    return {
        "HOME": str(work),
        "XDG_CONFIG_HOME": str(work),
        "TMPDIR": str(work),
        "PATH": "/usr/bin:/bin",
        "LANG": "zh_TW.UTF-8",
        "OPENAEC_BEHEERD": "1",
        "OPENAEC_MAP": str(work),
    }


def play(exe, work, lines, wait=60):
    """照順序做一串指令，跟人坐在前面打的一樣：OPEN 圖、(load "x.lsp")、指令、SAVEAS 圖。不開視窗。圖和 .lsp 放在 work 裡。
    回傳它印的字。改過的東西要存出來再比，當下讀到的不算：有的改法它說好了，存檔卻沒有。"""
    work = Path(work).resolve()
    (work / "go.scr").write_text("\n".join(lines) + "\n", encoding="utf-8")
    q = subprocess.run(
        [*fence(work, exe, lisp=True), str(exe), "--batch", str(work / "go.scr")],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=alone(work),
        cwd=work,
        timeout=wait,
    )
    return q.stdout + q.stderr


class OpenCad:
    """用它的指令介面（一行一個 JSON）開圖。"""

    def __init__(s, exe, work):
        env = alone(work)
        s.n = 0
        s.wall = fence(work, exe)
        s.p = subprocess.Popen(
            [*s.wall, str(exe), "--serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
            env=env,
            cwd=work,
        )
        line = s.p.stdout.readline()
        if not line:
            raise NoCad(f"{exe} 啟動不了")
        s.version = json.loads(line).get("version", "?")

    def __call__(s, op, **k):
        s.n += 1
        s.p.stdin.write(json.dumps({"protocol": 1, "request_id": f"r{s.n}", "op": op, **k}) + "\n")
        s.p.stdin.flush()
        line = s.p.stdout.readline()
        if not line:
            raise NoCad(f"CAD 在做「{op}」的時候自己關掉了")
        return json.loads(line)

    def close(s):
        try:
            s.p.stdin.close()
            s.p.wait(10)
        except Exception:
            s.p.kill()


def opencad(exe, f, work):
    """開檔、檢查、原樣另存、印成 PDF。"""
    o = OpenCad(exe, work)
    r = {"engine": f"OpenCAD Studio {o.version}", "fence": bool(o.wall)}
    try:
        t = time.time()
        q = o("open", path=str(f))
        r |= {"opened": bool(q.get("ok")), "open_sec": round(time.time() - t, 2)}
        if not q.get("ok"):
            return r | {"errors": [str(q.get("error"))]}
        st = q["state"]
        doc = st["document_id"]
        r["fonts_missing"] = sorted(
            {n if isinstance(n, str) else n.get("name") or str(n) for n in st.get("missing_fonts") or []}
        )
        q = o("audit", document_id=doc)
        L = [
            (i.get("severity", "error"), " ".join(str(i[k]) for k in ("code", "handle", "message") if i.get(k)))
            if isinstance(i, dict)
            else ("error", str(i))
            for i in q.get("issues") or []
        ]
        r["errors"], r["warnings"] = [t for s, t in L if s == "error"], [t for s, t in L if s != "error"]
        r["xrefs"] = [
            {
                "name": x["name"],
                "path": x["saved_path"],
                "ok": x["status"] == "loaded",
                **({"why": x["diagnostic"]} if x.get("diagnostic") else {}),
            }
            for x in o("xrefs", document_id=doc).get("xrefs") or []
        ]
        q = o(
            "save_verified", document_id=doc, path=str(work / "again.dxf"), target_format="dxf", target_version="2018"
        )
        r["again"] = work / "again.dxf" if q.get("ok") else None
        r["save_error"] = q.get("error")
        q = o("plot", document_id=doc, path=str(work / "print.pdf"), layout="all", apply_plot_styles=False)
        r["plot_error"] = q.get("error")
        if q.get("ok"):
            r["pdf"] = work / "print.pdf"
            r["pages"] = q["result"]["layouts"]
        return r
    finally:
        o.close()


# ── AutoCAD（2027-01 有人在 LT 2026 試過，改過之後還沒有人跑完整條） ──
STEPS = ("open", "audit", "again", "print", "end")
DOING = dict(zip(STEPS, ("開圖", "檢查", "另存", "出圖", "收尾")))
WAIT = 600  # 最多等幾秒，圖大就用 --wait 加
CODE = "mbcs" if os.name == "nt" else "utf-8"  # 指令檔只能用這台電腦的字碼


def script(work):
    """給 accoreconsole 的指令檔。每一步前面印一個記號，跑到哪裡斷掉看得出來。
    照 Autodesk 的說明：這裡不能用 ActiveX（vla-…），會跳對話框的指令要用「-」開頭的那種；-EXPORT 可以一次把全部圖紙印成一個 PDF。
    出完圖不要等 CMDACTIVE 變成 0：它是好幾個狀態加起來的，4 是「正在跑指令檔」，從指令檔裡看永遠等不到 0。以前在這裡一直空按 Enter，每按一次就重複上一個指令，跑不完。"""
    at = lambda k: f'(princ "\\n<<{k}>> ") (princ (getvar "DWGNAME")) (princ)'
    path = lambda n: (work / n).as_posix()
    return "\n".join(
        [
            '(setvar "FILEDIA" 0)',
            '(setvar "BACKGROUNDPLOT" 0)',
            at("open"),
            at("audit"),
            '(command "_.AUDIT" "_N")',
            at("again"),
            f'(command "_.DXFOUT" "{path("again.dxf")}" "16")',
            at("print"),
            '(setvar "TILEMODE" 0)',
            f'(command "_.-EXPORT" "_P" "_A" "{path("print.pdf")}")',
            at("end"),
            "_.QUIT",
            "_Y",
            "",
        ]
    )


def decoded(b):
    """accoreconsole 印的多半是 UTF-16。中文多的時候裡面的 0 不多，照比例猜會猜錯，所以看自己印的「<<」是哪一種寫法。"""
    i = b.find("<<".encode("utf-16-le"))
    if i >= 0 or b.count(0) > len(b) // 4:
        return b[max(i, 0) % 2 :].decode("utf-16-le", "replace")
    try:
        return b.decode()
    except UnicodeDecodeError:
        return b.decode(CODE, "replace")


def audited(text):
    """AUDIT 的結果：(那一行原文, 幾個錯)，還沒檢查完是 None。
    AutoCAD 照它安裝的語言印，沒有英文語言包的電腦，叫它用英文也沒用。所以認不得字的時候看數字：檢查和另存之間，最後一行剛好有兩個整數的，就是「找到幾個、修正幾個」。
    我們只看不改，修正的一定是 0，大的那個就是錯誤數。這個讀法是照英文的格式推的，還沒有拿真的中文輸出對過，所以把原文也留著。"""
    body, done, _ = text.rpartition("<<audit>>")[2].partition("<<again>>")
    if m := re.search(r"Total errors found (\d+).*", body):
        return m[0].strip(), int(m[1])
    L = [(l.strip(), re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d{3})", "", l))) for l in body.splitlines()[1:]]
    L = [(l, max(map(int, n))) for l, n in L if len(n) == 2]
    return L[-1] if L and done else None


def heard(text, name, code=0, wait=WAIT):
    """讀 accoreconsole 印出來的字：走到哪一步、檢查結果、少哪些字型。code 是結束碼，等太久被我們關掉的是 None。"""
    done = [k for k in STEPS if f"<<{k}>>" in text]
    a = audited(text)
    shut = [
        l.strip()
        for l in text.splitlines()
        if re.search(r"error:|Unknown command|Invalid|cannot|Unable|錯誤[:：]|未知的指令|無效|無法", l, re.I)
    ]
    right = bool(re.search(rf"<<open>>\s*{re.escape(name)}", text, re.I))
    r = {
        "opened": right,
        "errors": [],
        "warnings": [],
        "audit": a and a[0],
        "fonts_missing": sorted(  # 「拿 [甲] 代替 [乙]」，少的是後面那個
            {
                m[2]
                for l in text.splitlines()
                if (m := re.fullmatch(r"[^\[\]]*\[([^\[\]]+\.\w{3})\][^\[\]]*\[([^\[\]]+)\][^\[\]]*", l))
            }
        ),
    }
    if not right:
        r["errors"].append(
            f"{name} 沒有打開"
            + ("。說明書只寫 /i 收 DWG，先用 python cad.py dwg 轉成 DWG 再試" if name.lower().endswith(".dxf") else "")
        )
    elif a is None:
        r["errors"].append("看不到 AUDIT 的結果")
    elif a[1]:
        r["errors"].append(f"AUDIT 找到 {a[1]:,} 個錯（原文：{a[0]}）")
    if done != list(STEPS):
        at = f"「{DOING[done[-1]]}」（{done[-1]}）" if done else "「沒有開始」"
        r["errors"].append(
            f"等了 {wait:g} 秒還沒做完，停在{at}，已經把它關掉。圖很大的話加 --wait {max(1800, int(wait) * 3)} 再試"
            if code is None
            else f"只做到{at}就停了，結束碼 {code}"
        )
        r["tail"] = [l.strip()[:200] for l in text.splitlines() if l.strip()][-8:]
    elif code is None:
        shut.insert(0, "每一步都做完了，但它沒有自己結束，等 30 秒後把它關掉")
    r["warnings"] = shut[:8]
    return r


def stop(p):
    """把它和它開的程式一起關掉。只關我們自己開的這一個，不碰使用者正在用的 AutoCAD。"""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        p.wait(30)


def shell(cmd, here, log, wait, rest=30):
    """跑到它自己結束，或等到時間到。印的字直接寫進檔案，中途關掉也留得下來。
    回傳 (結束碼，被我們關掉的是 None, {哪一步: 第幾秒開始})。收尾之後再等 rest 秒，還不結束就關掉。"""
    t, at = time.time(), {}
    with open(log, "wb") as f:
        p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=here, start_new_session=os.name != "nt")
        try:
            while True:
                over = p.poll() is not None
                now, x = round(time.time() - t, 1), decoded(Path(log).read_bytes())
                [at.setdefault(k, now) for k in STEPS if f"<<{k}>>" in x]
                if over or now > wait or now - at.get("end", now) > rest:
                    return p.returncode if over else None, at
                time.sleep(0.2)
        finally:
            if p.poll() is None:
                stop(p)


def desk(work):
    """在哪裡跑。指令檔只能用這台電腦的字碼，路徑有寫不進去的字，就換一個路徑寫得進去、也准我們寫檔的地方，做完再搬回來。"""

    def fits(d):
        try:
            return bool(script(d).encode(CODE))
        except UnicodeEncodeError:
            return False

    if fits(work):
        return work
    env = os.environ.get
    for d in (
        tempfile.gettempdir(),
        env("PUBLIC"),
        env("ProgramData"),
        env("SystemDrive") and env("SystemDrive") + "\\",
    ):
        if d and fits(Path(d)):
            with contextlib.suppress(OSError):  # 公司的電腦常常不准寫公用資料夾，換下一個
                return Path(tempfile.mkdtemp(prefix="cad_", dir=d))
    raise NoCad(
        "AutoCAD 的指令檔寫不進這台電腦的暫存資料夾名稱，也找不到別的地方可以放。先把環境變數 TEMP 改到全英文、寫得進去的資料夾再跑"
    )


def autocad(exe, f, work, wait=WAIT):
    """Windows 的 accoreconsole：跑一個指令檔，檢查、另存、全部圖紙印成一個 PDF。整串輸出留在 accoreconsole.txt，等太久關掉的也有。"""
    here = desk(work)
    s, raw = here / "go.scr", work / "accoreconsole.raw"
    s.write_bytes(script(here).encode(CODE))
    t = time.time()
    try:
        code, at = shell([str(exe), "/i", str(f), "/s", str(s), "/l", "en-US"], here, raw, wait)
    finally:
        if here != work:
            for x in list(here.iterdir()):
                with contextlib.suppress(OSError):  # 剛關掉的程式偶爾還佔著檔
                    shutil.move(x, work / x.name)
            shutil.rmtree(here, ignore_errors=True)
    text = decoded(raw.read_bytes())
    (work / "accoreconsole.txt").write_text(text, encoding="utf-8")
    end = [*at.values(), round(time.time() - t, 1)]
    r = {
        "engine": f"{exe.parent.name}（accoreconsole）",
        "fence": False,
        "open_sec": at.get("audit", end[-1]),
        "steps": {DOING[k]: round(b - a, 1) for k, a, b in zip(at, [0, *end[1:]], end[1:])},
        "xrefs": [],
        **heard(text, f.name, code, wait),
        "log": work / "accoreconsole.txt",
        "again": work / "again.dxf" if "print" in at and (work / "again.dxf").exists() else None,
    }
    if "again" in at and not r["again"]:
        r["save_error"] = "沒有另存出 DXF"
    if "end" in at and (work / "print.pdf").exists():  # 沒做到收尾的，那份 PDF 可能只寫了一半
        import handoff_check

        r["pdf"] = work / "print.pdf"
        r["pages"] = [n for n in handoff_check.read(f).layout_names_in_taborder() if n != "Model"]
    else:
        r["plot_error"] = "沒有印出 PDF"
    return r


# ── 看印出來的樣子 ──
def words(pdf, page):
    """PDF 這一頁的字：[(字, 實際有墨的框 mm，原點在左下)] 和紙張大小。"""
    h = subprocess.run(
        [outfit.pdftotext(), "-f", str(page), "-l", str(page), "-bbox-layout", str(pdf), "-"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout
    m = re.search(r'<page width="([\d.]+)" height="([\d.]+)"', h)
    W, H = float(m[1]) * MM, float(m[2]) * MM
    out = []
    for a in re.finditer(r'<word xMin="([-\d.]+)" yMin="([-\d.]+)" xMax="([-\d.]+)" yMax="([-\d.]+)">(.*?)</word>', h):
        x0, y0, x1, y1 = (float(a[i]) * MM for i in range(1, 5))
        t = unescape(a[5])
        n = len(t)
        up = y1 - y0 > (x1 - x0) * 1.3 and n > 1
        cjk = sum(ord(c) > 0x2E7F for c in t)
        L, T = (y1 - y0, x1 - x0) if up else (x1 - x0, y1 - y0)
        em = min(T / 1.1, L / n if cjk == n else T / 1.4 if cjk else T / 1.12)
        top, low = (
            max(0, 0.78 * T - (0.86 if cjk else 0.73) * em),
            max(0, 0.22 * T - (0.1 if cjk else 0.02) * em),
        )  # 字型的框上下都有留白，去掉才是看得到的字
        out.append((t, (x0 + top, H - y1, x1 - low, H - y0) if up else (x0, H - y1 + low, x1, H - y0 - top)))
    return out, (W, H)


def piled(L):
    """哪幾個字疊在一起：[(a, b, 疊到的框, 佔小的那個幾成)]"""
    out = []
    for i, (t, a) in enumerate(L):
        for u, b in L[i + 1 :]:
            x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
            if x1 - x0 < 0.3 or y1 - y0 < 0.25:
                continue
            k = (x1 - x0) * (y1 - y0) / max(1e-9, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))
            if k > 0.12:
                out.append((t, u, (x0, y0, x1, y1), round(k, 2)))
    return out


def owners(f):
    """每張圖紙上，每個字印在哪裡、是哪個物件：{圖名: [(x0, y0, x1, y1, 編號, 內容, 底圖的還是有遮罩的)]}"""
    import read

    R = read.Reader(f)
    out = {}
    for q in R.rows("text is not null and x0 is not null"):
        kind = "底圖" if "|" in q["layer"] else "遮罩" if "遮罩" in (q["extra"] or "") else ""
        if q["space"] != "Model":
            out.setdefault(q["space"], []).append((q["x0"], q["y0"], q["x1"], q["y1"], q["handle"], q["text"], kind))
            continue
        for n, v in R.views:
            if q["layer"].lower() in (l.lower() for l in v["frozen"]) or not q["vis"]:
                continue
            P = [R.to_paper(v, a, b) for a in (q["x0"], q["x1"]) for b in (q["y0"], q["y1"])]
            X, Y = [p[0] for p in P], [p[1] for p in P]
            b = v["box"]
            if min(X) < b[2] and max(X) > b[0] and min(Y) < b[3] and max(Y) > b[1]:
                out.setdefault(n, []).append((min(X), min(Y), max(X), max(Y), q["handle"], q["text"], kind))
    return out


def printed(pages, f, ours):
    """每張圖：字疊在一起的、跟預覽圖差多少、是不是空的。pages 是 [(圖名, pdf, 第幾頁)]。"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage

    own = owners(f)
    clean = lambda t: re.sub(r"\s", "", t)
    out = []

    def whose(name, t, b):  # 印出來的字是圖上哪個物件：內容對得上、位置最近的
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        C = [
            (max(q[0] - x, x - q[2], 0) + max(q[1] - y, y - q[3], 0), q)
            for q in own.get(name, ())
            if clean(t) in clean(q[5] or "")
        ]
        C = min(C, default=None, key=lambda c: c[0])
        return C[1] if C and C[0] < 25 else None

    for name, pdf, page in pages:
        L, (W, H) = words(pdf, page)
        hit = {}
        for t, u, b, k in piled(L):
            a, c = whose(name, t, b), whose(name, u, b)
            key = tuple(sorted((a[4] if a else t, c[4] if c else u)))
            if a and c and (a[4] == c[4] or {a[6], c[6]} == {"底圖", "遮罩"}):
                continue  # 同一個物件自己的上下行；我們有遮罩的字蓋住底圖的字，都看得清楚
            say = lambda q, t: re.sub(r"\s+", " ", q[5]).strip()[:24] if q else t
            if key not in hit or hit[key]["share"] < k:
                hit[key] = {
                    "a": say(a, t),
                    "a_handle": a and a[4],
                    "b": say(c, u),
                    "b_handle": c and c[4],
                    "mm": [round(v, 1) for v in b],
                    "share": k,
                }
        d = {
            "sheet": name,
            "paper_mm": [round(W), round(H)],
            "words": len(L),
            "piled": sorted(hit.values(), key=lambda q: -q["share"]),
        }
        if ours.get(name):
            q = subprocess.run(
                ["pdftoppm", "-f", str(page), "-l", str(page), "-r", "110", "-gray", str(pdf)],
                capture_output=True,
                check=True,
            ).stdout
            import io

            A = np.asarray(Image.open(io.BytesIO(q)))
            im = Image.open(ours[name]).convert("L")
            B = np.asarray(im.resize(A.shape[::-1]))
            a, b = A < 150, B < 150
            fat = lambda m: ndimage.binary_dilation(
                m < 235, np.ones((11, 11))
            )  # 淺灰的細線也算有畫；差 1 mm 以內算同一個位置
            d |= {
                "blank": bool((A < 235).mean() < 0.002),
                "only_here": round(float((a & ~fat(B)).sum() / max(1, a.sum())), 3),
                "only_preview": round(float((b & ~fat(A)).sum() / max(1, b.sum())), 3),
            }
        out.append(d)
    return out


def leaves(pdf):
    """這份 PDF 有幾頁。"""
    h = subprocess.run([outfit.pdftotext(), "-bbox", str(pdf), "-"], capture_output=True, check=True).stdout
    return h.count(b"<page width=")


def run(path, out=None, engine=None, wait=WAIT):
    """開一次，回傳整理好的結果（寫成 JSON 也讀得回來）。wait 是 AutoCAD 最多等幾秒。"""
    f = Path(path).resolve()
    E = [engine] if engine else engines()
    if not E:
        raise NoCad(
            "這台電腦沒有找到能用指令操作的 CAD。裝了 AutoCAD 的 Windows 會自己找到；Mac 可以先跑 python cad.py real --get，下載一次就好"
        )
    import dxf_diff, handoff_check, pages, preview
    from records import Dxf

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        W = Path(t).resolve()
        g = W / f"drawing{f.suffix.lower()}"
        shutil.copy(f, g)
        refs = Dxf.open(f).xref_paths().values()  # DWG 也讀得到它掛了誰
        for p in {
            q
            for n in refs
            for q in (
                f.parent / str(n).replace("\\", "/"),
                (f.parent / str(n).replace("\\", "/")).with_suffix(".dxf"),
                (f.parent / str(n).replace("\\", "/")).with_suffix(".dwg"),
            )
        }:
            if p.is_file():
                k = W / p.relative_to(f.parent) if f.parent in p.parents else W / p.name
                k.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(p, k)
        kind, exe = E[0]
        use = (lambda *a: autocad(*a, wait)) if kind == "autocad" else opencad
        r = {
            "file": f.name,
            "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            "date": date.today().isoformat(),
            "autocad": kind == "autocad",
            **use(exe, g, W),
        }
        again = r.pop("again", None)
        pdf = r.pop("pdf", None)
        log = r.pop("log", None)
        names = r.pop("pages", [])
        if again:
            c = dxf_diff.compare(g, again)
            lost = [f"{c['where'].get(k, '')} {c['say'].get(k, k)}".strip()[:160] for k in c["deleted"]]
            moved = [f"{k}：{c['say'].get(k, v)}"[:160] for k, v in [*c["changed"].items()]]
            if g.suffix == ".dxf":
                r |= {"lost": lost, "altered": len(moved), "alter_examples": moved[:5]}
            else:  # DWG 是拿我們讀到的，跟它讀到、存出來的比。不一樣可能是哪一邊讀錯，不是圖錯，所以只列出來、不判錯
                r["read_apart"] = {"lost": len(lost), "altered": len(moved), "examples": [*lost[:3], *moved[:3]]}
        if r.get("opened") and "tail" not in r and (P := pages.find(g)):  # 圖框在模型空間的，另外做一份排好圖紙的來印
            doc = handoff_check.read(g)
            for n in pages.lay_out(doc, g, P):  # 比例猜的那幾張，放一個不會印的點，才不會被當成沒人用的圖紙，再排一次
                doc.paperspace(n).add_point((0, 0), dxfattribs={"layer": "Defpoints"})
            r["in_model"] = len(P)
            to = W / "印"  # CAD 只准讀寫這個資料夾，檔案和底圖都要放進去
            to.mkdir()
            [shutil.copy(p, to) for p in g.parent.iterdir() if p.is_file() and p != g and p.suffix in (".dwg", ".dxf")]
            g = to / "排成圖紙.dxf"
            doc.saveas(g)
            q = use(exe, g, to)
            pdf, names = q.get("pdf"), q.get("pages", [])
            r["plot_error"] = q.get("plot_error") or "；".join(q["errors"][:2]) or None
        L = [(n, pdf, i) for i, n in enumerate(names, 1) if n != "Model"] if pdf else []
        if L and (k := leaves(pdf)) != len(names):
            r["plot_error"] = f"印出 {k} 頁，圖紙有 {len(names)} 張，對不起來，沒有一張一張看"
            L = []
        if L:
            P = preview.render(g, W / "ours", 110)
            r["sheets"] = printed(L, g, dict(zip(pages.names(g), P)))
        if out:
            Path(out).mkdir(parents=True, exist_ok=True)
            [
                shutil.copy(p, Path(out) / n)
                for p, n in ((pdf, f"{f.stem}_真CAD.pdf"), (log, f"{f.stem}_真CAD.txt"))
                if p
            ]
    r["ok"] = bool(r.get("opened")) and not (
        r["errors"]
        or r.get("lost")
        or r.get("altered")
        or r.get("save_error")
        or r.get("plot_error")
        or any(not x["ok"] for x in r["xrefs"])
        or any(s["piled"] or s.get("blank") for s in r.get("sheets", ()))
    )
    return r


def keep(r):
    from index import CACHE

    f = CACHE / "real" / f"{r['sha256'][:20]}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    return r


def last(sha):
    """這份檔（看雜湊，改過就不算）上一次用真的 CAD 開的結果；沒開過是 None。"""
    from index import CACHE

    f = CACHE / "real" / f"{sha[:20]}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def say(r):
    """給人看的幾行。"""
    L = [
        f"{r['file']}：用 {r['engine']} 開，{'打得開' if r.get('opened') else '打不開'}（{r.get('open_sec', 0)} 秒）"
        + ("" if r["autocad"] else "。這不是 AutoCAD")
    ]
    L += [f"  錯誤：{e}" for e in r["errors"][:8]] or [
        "  檢查沒有錯誤" + (f"（原文：{r['audit']}）" if r.get("audit") else "")
    ]
    if r.get("tail"):
        L += ["  它最後說的："] + [f"    {x}" for x in r["tail"]]
    if r.get("steps"):
        L.append("  每一步幾秒：" + "、".join(f"{k} {v:g}" for k, v in r["steps"].items()))
    L += [f"  警告：{e}" for e in r.get("warnings", [])[:5]]
    if r.get("xrefs"):
        bad = [x for x in r["xrefs"] if not x["ok"]]
        L.append(
            f"  外部參照 {len(r['xrefs'])} 個"
            + ("都找得到" if not bad else "，找不到：" + "、".join(x["path"] for x in bad))
        )
    if "lost" in r:
        L.append(
            "  原樣另存再比："
            + (
                "一個物件都沒掉、沒變"
                if not r["lost"] and not r["altered"]
                else f"掉了 {len(r['lost'])} 個，變了 {r['altered']} 個："
                + "；".join([*r["lost"][:3], *r["alter_examples"][:3]])
            )
        )
    if q := r.get("read_apart"):
        L.append(
            "  這份 DWG，我們讀到的跟它讀到的："
            + (
                "一樣"
                if not q["lost"] + q["altered"]
                else f"{q['lost'] + q['altered']} 個不一樣，可能是哪一邊讀錯，不算圖錯：" + "；".join(q["examples"])
            )
        )
    if r.get("fonts_missing"):
        L.append("  這台電腦沒有的字型：" + "、".join(r["fonts_missing"]) + "，印出來是別的字型代替的")
    for s in r.get("sheets", ()):
        L.append(
            f"  {s['sheet']}："
            + ("**整張是空的**" if s.get("blank") else "印得出來")
            + (f"，跟預覽圖對不上的 {max(s['only_here'], s['only_preview']):.1%}" if "only_here" in s else "")
            + (f"，**{len(s['piled'])} 處字疊在一起**" if s["piled"] else "")
        )
        L += [
            f"    「{q['a']}」{q['a_handle'] or ''} 和「{q['b']}」{q['b_handle'] or ''}，在圖紙 ({q['mm'][0]:.0f}, {q['mm'][1]:.0f}) mm"
            for q in s["piled"][:8]
        ]
    if r.get("in_model"):
        L.append(f"  圖框在模型空間：另外排成 {r['in_model']} 張圖紙來印，原檔沒有動")
    L += [f"  {n}：{r[k]}" for k, n in (("save_error", "不能另存"), ("plot_error", "不能印")) if r.get(k)]
    return "\n".join(L)


def main(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py real", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("dxf", nargs="*", metavar="圖.dxf", help="可以一次給好幾個")
    a.add_argument("--out", metavar="資料夾", help="留下真的 CAD 印出來的 PDF 和訊息")
    a.add_argument("--wait", type=float, default=WAIT, metavar="秒", help=f"AutoCAD 最多等幾秒，不寫是 {WAIT}")
    a.add_argument("--json", action="store_true", help="給程式讀的")
    a.add_argument("--which", action="store_true", help="只看這台電腦找得到哪些 CAD")
    a.add_argument(
        "--get",
        nargs="?",
        const=str(HERE),
        metavar="資料夾",
        help="下載免費的 OpenCAD Studio，約 300 MB；不寫就放 .cad/",
    )
    a = a.parse_args(argv)
    try:
        if a.get:
            print(
                f"下載好了：{fetch(a.get)}\n"
                + (
                    "之後會自己找到，不用再下載。"
                    if Path(a.get).resolve() == HERE
                    else f"用之前：export CAD_ENGINE={Path(a.get).resolve() / 'OpenCADStudio.app'}\n"
                )
                + "約佔 300 MB，不要用了整個刪掉就好。它沒有經過 Apple 驗證，所以只用指令開，而且斷網。"
            )
            return 0
        if a.which or not a.dxf:
            E = engines()
            print(
                "\n".join(f"{ {'opencad': 'OpenCAD Studio', 'autocad': 'AutoCAD'}[k] }　{p}" for k, p in E)
                or "沒有找到"
            )
            return 0 if E else 1
        R = [keep(run(p, a.out, wait=a.wait)) for p in a.dxf]
    except (NoCad, subprocess.CalledProcessError) as e:
        print(f"{e}", file=sys.stderr)
        return 2
    print(json.dumps(R if len(R) > 1 else R[0], ensure_ascii=False, indent=1) if a.json else "\n".join(map(say, R)))
    return 0 if all(r["ok"] for r in R) else 1


if __name__ == "__main__":
    sys.exit(main())
