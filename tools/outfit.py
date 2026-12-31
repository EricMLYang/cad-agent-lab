"""外面的程式：這台電腦有沒有、沒有要怎麼補。Windows 和 Mac 不一樣的地方都寫在這裡，別支工具只來問，不要自己判斷。

    python cad.py doctor           缺什麼、缺了會怎樣
    python cad.py doctor --get     缺的補齊，放在這個資料夾的 .cad/。不用管理員權限，不動電腦的設定，整個刪掉就還原

.NET 兩邊都自己下載。git、poppler、LibreDWG 在 Windows 下載別人編好的檔，指紋對了才解開；Mac 沒有編好的，用 brew 裝，這裡只列出要打的指令。"""

import functools, hashlib, json, os, platform, re, shutil, subprocess, sys, tarfile, tempfile, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from records import Bad

ROOT = Path(__file__).resolve().parents[1]
BOX = Path(os.environ.get("CAD_BOX") or ROOT / ".cad")
WIN, MAC = os.name == "nt", sys.platform == "darwin"
exe = lambda n: n + ".exe" if WIN else n


@functools.cache
def edition():
    """這份工具是哪一版，像「e79e597 2026-12-31」。ZIP 是打包的時候寫好的，git 抓的問 git；看不出來是空的。"""
    try:
        s = (ROOT / "tools/setup/version.txt").read_text(encoding="utf-8").strip()
        if s.startswith("$") and (ROOT / ".git").exists():
            c = ["git", "-C", str(ROOT), "log", "-1", "--format=%h %cs"]
            s = subprocess.run(c, capture_output=True, encoding="utf-8", timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    return "" if s.startswith("$") else s


# 名稱：(執行檔, 少了會怎樣, 網址, SHA-256, 只留這些, 執行檔放在解開後的哪裡)。換版本就改網址和指紋，tools/tech_check.py 會說有沒有新的
GET = {
    "git": (
        "git",
        "存不了版本、改不了圖",
        "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip",
        "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28",
        r".",
        "cmd",
    ),
    "poppler": (
        "pdftotext",
        "PDF 改用 pypdf 讀，少數字會認錯；也驗不了真的 CAD 印出來的字",
        "https://github.com/oschwartz10612/poppler-windows/releases/download/v26.09.0-0/Release-26.09.0-0.zip",
        "7a6f256a0ddf7536182246a5733331bf4677cbcc34f4663774947ad34556c8d0",
        r"(?i)Library/bin/(?:pdftotext\.exe|(?:api-ms-win-crt-.*|msvcp140|vcruntime140(?:_1)?|deflate|freetype|icudt\d+|icuuc\d+|jpeg8|lcms2|lerc|libcrypto-3-x64|libcurl|liblzma|libpng16|libssh2|openjp2|poppler|psl-5|tiff|zlib|zstd)\.dll)$|share/poppler/|LICENSE",
        "Library/bin",
    ),
    "LibreDWG": (
        "dwg2dxf",
        "轉 DWG 以後沒有另一套程式核對，比較不保險",
        "https://github.com/LibreDWG/libredwg/releases/download/0.15/libredwg-0.15-win64.zip",
        "d1470a554df855d6adc6423e6e6dc564ff1ac64506d552c34816ce6b454e23da",
        r"(?:^|/)(?:dwg2dxf\.exe|libredwg-0\.dll|libiconv-2\.dll|COPYING)$",
        "",
    ),
}
FOR = {"git": "存版本、改圖用的程式", "poppler": "讀 PDF 用的程式", "LibreDWG": "核對 DWG 用的程式"}
BREW = {"git": "xcode-select --install", "poppler": "brew install poppler", "LibreDWG": "brew install libredwg"}
APT = {
    "git": "sudo apt install git",
    "poppler": "sudo apt install poppler-utils",
    "LibreDWG": "看 https://github.com/LibreDWG/libredwg",
}
DOTNET = 10  # 至少要這一版：8 和 9 都在 2026-11-10 停止安全更新，而它會打開別人給的檔
RELEASES = f"https://builds.dotnet.microsoft.com/dotnet/release-metadata/{DOTNET}.0/releases.json"


def how(name):
    """這台電腦要怎麼補，一句話。"""
    if name == ".NET" or WIN:  # 拖圖進來的人不打指令，再裝一次也會補
        return f"補上（要連網）：雙擊「{'安裝.cmd' if WIN else '安裝（Mac）.command'}」，或 python cad.py doctor --get"
    return ("Mac：" if MAC else "") + (BREW if MAC else APT)[name]


@functools.cache
def pdftotext():
    """poppler 的 pdftotext 在哪，沒有就丟 FileNotFoundError。**不要直接叫名字**：Git for Windows 帶著一個同名、不同家的（Xpdf），
    在 Git Bash 裡會先找到它，Claude Code 就是這樣跑指令的。它讀中文整個不見，也不會說。"""
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = Path(d, exe("pdftotext"))
        try:
            if d and p.is_file():
                q = subprocess.run([str(p), "-v"], capture_output=True, timeout=20)
                if b"poppler" in (q.stdout + q.stderr).lower():
                    return str(p)
        except (OSError, subprocess.TimeoutExpired):
            pass
    raise FileNotFoundError("poppler")


def open_it(p):
    """用這台電腦平常開它的程式打開（Word、瀏覽器）。打不開就算了，叫它的人要先把檔名印出來。"""
    try:
        if WIN:
            os.startfile(str(p))
        else:
            subprocess.run(["open" if MAC else "xdg-open", str(p)], capture_output=True)
    except OSError:
        pass


def works(name):
    """這個程式的版本；沒有、或有但跑不起來（少了 DLL、壞掉）是空的。"""
    try:
        c = pdftotext() if name == "poppler" else shutil.which(GET[name][0])
        q = subprocess.run([c, "-v" if name == "poppler" else "--version"], capture_output=True, timeout=20) if c else None  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return ""
    m = re.search(r"\d+(?:\.\d+)+\S*", (q.stdout + q.stderr).decode("utf-8", "replace")) if q else None
    return m[0] if m else ""


def path():
    """.cad/ 裡補過的放進 PATH，別的程式才找得到。電腦自己有裝的優先。"""
    P = os.environ.get("PATH", "").split(os.pathsep)
    new = [str(d) for n, x in GET.items() if (d := BOX / n / x[5]).is_dir() and str(d) not in P]
    if new:
        os.environ["PATH"] = os.pathsep.join([*P, *new])


# ---- .NET：轉 DWG 用 ----
def dotnets():
    """這台電腦的每一個 dotnet。自己補的排第一。"""
    H = Path.home()
    L = [BOX / "dotnet" / exe("dotnet"), shutil.which("dotnet")]
    L += [os.environ["DOTNET_ROOT"] + "/" + exe("dotnet")] if os.environ.get("DOTNET_ROOT") else []
    L += [H / ".dotnet" / exe("dotnet")]
    if WIN:
        L += [Path(os.environ.get(k, "C:/")) / d / "dotnet.exe" for k, d in (("ProgramFiles", "dotnet"), ("LOCALAPPDATA", "Microsoft/dotnet"))]  # fmt: skip
    else:
        L += ["/usr/local/share/dotnet/dotnet", "/opt/homebrew/bin/dotnet", "/usr/share/dotnet/dotnet"]
    out = {}
    for p in L:
        if p and Path(p).is_file():
            out.setdefault(Path(p).resolve(), str(p))
    return list(out.values())


def _list(p, what):
    """[(版本數字, 版本)]，新的在前。what 是 sdks 或 runtimes。"""
    try:
        t = subprocess.run([p, f"--list-{what}"], capture_output=True, timeout=30).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return []
    rx = r"^(\d+\.\d+\.\d+)\S* \[" if what == "sdks" else r"^Microsoft\.NETCore\.App (\d+\.\d+\.\d+) "
    return sorted({(tuple(map(int, v.split("."))), v) for v in re.findall(rx, t, re.M)}, reverse=True)


@functools.cache
def runtime():
    """用來跑轉檔程式的：(dotnet 在哪, 版本)，版本最新的那一個；都沒有是 (None, "")。"""
    L = [(R[0], p) for p in dotnets() if (R := _list(p, "runtimes"))]
    if not L:
        return None, ""
    (_, v), p = max(L, key=lambda q: q[0])
    return p, v


def sdk():
    """用來編轉檔程式的 dotnet，要 8 以上；沒有是 None。"""
    L = [(S[0], p) for p in dotnets() if (S := _list(p, "sdks")) and S[0][0][0] >= 8]
    return max(L, key=lambda q: q[0])[1] if L else None


old = lambda v: bool(v) and int(v.split(".")[0]) < DOTNET


# ---- 下載 ----
def curl(url, to=None):
    """用系統的 curl：Windows 10 和 Mac 都有，公司的憑證和代理它也認得。"""
    c = shutil.which("curl")
    if not c:
        raise Bad("這台電腦沒有 curl，下載不了")
    q = subprocess.run(
        [c, "-sSfL", "--retry", "2", "--max-time", "900", *(["-o", str(to)] if to else []), url], capture_output=True
    )
    if q.returncode:
        raise Bad(f"下載不了 {url}：{q.stderr.decode('utf-8', 'replace').strip()[-160:]}")
    return q.stdout


def fetch(url, code, to, keep=".", kind="sha256"):
    """下載、對指紋、只解開 keep 要的，最外面只有一層資料夾就拿掉。to 原本有東西就整個換掉。"""
    to.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        f = Path(t, "get")
        curl(url, f)
        with f.open("rb") as b:
            got = hashlib.file_digest(b, kind).hexdigest()
        if got != code:
            raise Bad(f"下載的檔跟核對過的不一樣（{got[:12]}…），沒有用：{url}")
        out = Path(t, "x")
        if url.endswith(".zip"):
            with zipfile.ZipFile(f) as z:
                z.extractall(out)
        else:
            with tarfile.open(f) as z:
                z.extractall(out, filter="data")
        top = list(out.iterdir())
        root = top[0] if len(top) == 1 and top[0].is_dir() else out
        new = Path(tempfile.mkdtemp(dir=to.parent, prefix="新_"))  # 跟目的地同一顆硬碟，才能直接改名
        try:
            for p in (p for p in root.rglob("*") if p.is_file()):
                if re.search(keep, name := p.relative_to(root).as_posix()):
                    (new / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, new / name)
            shutil.rmtree(to, ignore_errors=True)
            new.rename(to)
        finally:
            shutil.rmtree(new, ignore_errors=True)
    return to


def get_dotnet(say):
    """只留執行用的那一塊（約 80 MB）。要編轉檔程式才下載整套 SDK，編完就丟。"""
    import dwg

    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    rid = f"{'win' if WIN else 'osx' if MAC else 'linux'}-{arch}"
    r = json.loads(curl(RELEASES))["releases"][0]
    build = not dwg.built() and not sdk()
    part = r["sdk"] if build else r["runtime"]
    x = next(
        (
            x
            for x in part["files"]
            if x["rid"] == rid and re.fullmatch(r"dotnet-(sdk|runtime)-[\w-]+\.(zip|tar\.gz)", x["name"])
        ),  # fmt: skip
        None,
    )
    if not x:
        raise Bad(f"微軟沒有給這種電腦（{rid}）的 .NET")
    say(f"  .NET {r['runtime']['version']}：下載{'整套，約 300 MB，編好轉檔程式就刪' if build else '，約 35 MB'}…")
    keep = r"^(dotnet(\.exe)?|LICENSE\.txt|ThirdPartyNotices\.txt)$|^host/|^shared/Microsoft\.NETCore\.App/"
    to = BOX / "dotnet"
    if build:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            whole = fetch(x["url"], x["hash"], Path(t, "sdk"), kind="sha512")
            dwg.build(str(whole / exe("dotnet")))
            shutil.rmtree(to, ignore_errors=True)
            for p in (p for p in whole.rglob("*") if p.is_file()):
                if re.search(keep, name := p.relative_to(whole).as_posix()):
                    (to / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, to / name)
    else:
        fetch(x["url"], x["hash"], to, keep, "sha512")
        dwg.build()
    return r["runtime"]["version"]


def get(say=print):
    """缺的補齊。回傳有沒有全部補好。"""
    fine = True
    for n, (cmd, _, url, code, keep, at) in GET.items():
        if works(n):
            continue
        if not WIN:
            say(f"  {n}：請自己打 {(BREW if MAC else APT)[n]}")
            fine = False
            continue
        try:
            say(f"  下載{FOR[n]}（{n}）…")
            fetch(url, code, BOX / n, keep)
            path()
            if not works(n):
                raise Bad(f"下載了，但 {cmd} 跑不起來")
        except (Bad, OSError, zipfile.BadZipFile) as e:
            say(f"  {n} 沒有補成：{e}")
            fine = False
    import dwg

    try:
        if not runtime()[0] or old(runtime()[1]) or not (dwg.built() or sdk()):
            get_dotnet(say)
            runtime.cache_clear()
        dwg.build()
    except (Bad, OSError, KeyError, ValueError, tarfile.TarError, zipfile.BadZipFile) as e:
        say(f"  .NET 沒有補成：{e}")
        fine = False
    L = [f.lstat() for f in BOX.rglob("*") if f.is_file()] if BOX.is_dir() else []
    size = sum(getattr(q, "st_blocks", 0) * 512 or q.st_size for q in L)  # Mac 會壓縮程式檔，看真的佔多少
    say(f"  放在 {BOX}，共 {size / 1e6:.0f} MB。不要了就整個資料夾刪掉")
    return fine


path()  # 載進來就生效，用到這些程式的工具只要 import 它
