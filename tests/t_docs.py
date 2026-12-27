"""文件和公開的檔：連結的檔案都在、表格每列欄數一樣；會進 git 的檔不能有個人路徑或信箱（這個 repo 是公開的）。"""
import re, subprocess, sys; from pathlib import Path
R = Path(__file__).resolve().parents[1]; r = []
def say(ok, name, more=""): r.append(bool(ok)); print("OK " if ok else "錯 ", name, more if not ok else "")

def faults(text, here):
    """一份 Markdown 裡壞掉的連結和欄數不合的表格。"""
    out = [f"沒有這個檔：{l}" for l in re.findall(r"\]\(([^)\s]+)\)", re.sub(r"`[^`\n]*`", "", text)) if not re.match(r"https?:|mailto:|#", l) and not (here/l.split("#")[0]).exists()]; n = None
    for i, line in enumerate(text.splitlines(), 1):
        if not line.startswith("|"): n = None; continue
        k = len(re.findall(r"(?<!\\)\|", line)); n = n or k
        if k != n: out.append(f"第 {i} 行的表格有 {k - 1} 欄，上面是 {n - 1} 欄")
    return out
def private(text): return [m[0] for m in re.finditer(r"/(?:Users|home)/\w[\w.-]*|/private/tmp/\w+|[\w.+-]+@[\w-]+\.[\w.-]*\w", re.sub(r"https?://[^\s)\"'>]+", "", text)) if m[0] != "noreply@anthropic.com"]

files = [R/f for f in subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard"], cwd=R, capture_output=True, text=True).stdout.splitlines()]
bad = {str(f.relative_to(R)): q for f in files if f.suffix == ".md" and f.exists() and (q := faults(f.read_text(encoding="utf-8"), f.parent))}; say(len(files) > 50 and not bad, "每份文件的連結都在、表格對得齊", bad)
bad = {str(f.relative_to(R)): q[:3] for f in files if f.suffix in (".md", ".py", ".json", ".csv", ".txt", ".html", ".dxf", ".cs", ".csproj") and f.exists() and f != Path(__file__).resolve() and (q := private(f.read_text(encoding="utf-8", errors="ignore")))}; say(not bad, "會公開的檔裡沒有個人路徑或信箱", bad)
say(len(faults("[a](README.md) [b](沒有.md)\n\n| a | b |\n|---|---|\n| 1 |\n", R)) == 2 and not faults("[a](README.md#x) `[c](d)`\n\n| a | b |\n|---|---|\n| 1 \\| 2 | 3 |\n", R), "壞連結和少一欄都報得出來，沒壞的不報")
say(len(private("放在 /Users/someone/x，信箱 a.b@example.com")) == 2 and not private("tools/kit.py、D-01@1:300、noreply@anthropic.com、https://a.gov.tw/home/Laws/x"), "個人路徑和信箱報得出來，一般的字不報")
print(f"{sum(r)}/{len(r)}"); sys.exit(sum(r) != len(r))
