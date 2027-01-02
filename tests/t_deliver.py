"""交付：只交核可過的那一版，一個位元組都不差；沒核可、還有要改的不給交；交出去的檔被改過驗得出來。"""

import os, re, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import ezdxf
import deliver, dwg, vault as V
from kit import Drawing
from xrefs import attach

T = Path(tempfile.mkdtemp())
W = T / "案子"
W.mkdir()
ok = n = 0


def say(name, cond, show=""):
    global ok, n
    n += 1
    ok += bool(cond)
    print("OK " if cond else "錯 ", name, "" if cond else str(show)[:400])


def stop(fn):
    try:
        fn()
        return ""
    except V.Stop as e:
        return str(e)


b = ezdxf.new("R2018")
b.units = 6
b.modelspace().add_lwpolyline([(0, 0), (90, 0), (90, 60), (0, 60)], close=True)
b.saveas(W / "base.dxf")
b.saveas(W / "base.dwg")  # 內容不重要，只看有沒有一起交
D = Drawing("測試工程", date="2026-12-29")
for k in (1, 2):
    v = D.view(D.sheet(f"D-0{k}", f"測試圖 {k}", "1:400"), (20, 60, 260, 230), (45, 30), 400)
D.pl([(10, 10), (80, 40)], "C-DRAN")
attach(D.doc, "BASE", "base.dwg")
f = W / "圖.dxf"
D.save(f)
TXT = next(
    a.dxf.handle
    for e in D.doc.paperspace("D-01 測試圖 1").query("INSERT")
    for a in e.attribs
    if a.dxf.text == "測試工程"
)
C = V.Vault(W, make=True)
C.save("第一版", check=False)
one = f.read_bytes()

t = stop(lambda: deliver.pack(W))
say("沒有人核可過就不給交", "沒有人核可過" in t and not (W / "交付").exists(), t)
r = deliver.pack(W, draft=True)
s = (Path(r["folder"]) / "清單.txt").read_text(encoding="utf-8")
say("草稿可以交，資料夾和清單都寫草稿", "草稿" in r["folder"] and "還沒有人核可" in s, s)

# 轉 DWG 會拿掉 DGN 線型的零件，收件的人要知道
G = T / "DGN"
G.mkdir()
D = Drawing("測試工程", date="2026-12-29")
D.view(D.sheet("D-01", "測試圖", "1:400"), (20, 60, 260, 230), (45, 30), 400)
D.pl([(10, 10), (80, 40)], "C-DRAN")
junk = D.doc.rootdict.add_new_dict(dwg.DGN)
for i in range(3):
    junk.add_xrecord(f"樣式-{i}")
D.save(G / "圖.dxf")
V.Vault(G, make=True).save("第一版", check=False)
s = (Path(deliver.pack(G, draft=True)["folder"]) / "清單.txt").read_text(encoding="utf-8")
say("轉 DWG 拿掉的東西，清單會說", "圖.dwg：3 筆 DGN 線型的零件沒有帶過來" in s or "沒有附 圖.dwg" in s, s)

C.approve("v1", "王技師", "第 1 版可以送", "電話 12/29")
with V.edit(f, "工程名稱改了", check=False) as doc:
    doc.entitydb[TXT].dxf.text = "改過的工程"
r = deliver.pack(W)
B = Path(r["folder"])
s = (B / "清單.txt").read_text(encoding="utf-8")
say("核可以後又改過，交的還是核可的那一版，一個位元組都不差", (B / "圖.dxf").read_bytes() == one and r["v"] == 1, r)
say(
    "清單寫誰核可、原話，還有哪一版不在裡面",
    all(x in s for x in ("王技師", "第 1 版可以送", "電話 12/29", "v2「工程名稱改了」")),
    s,
)
say("底圖一起交，PDF 有兩張", (B / "base.dwg").is_file() and "2 張" in s and (B / "圖.pdf").stat().st_size > 1000, s)
say("沒在 AutoCAD 開過要說", "沒有在 AutoCAD 開過" in s, s)
t = stop(lambda: deliver.pack(W, "v2"))
say("指定沒核可的那一版，不給交", "v2 沒有人核可過" in t and "核可過的是 v1" in t, t)

say("交出去的檔驗得過", deliver.broken(B) == [])


def told():
    """照清單.txt 寫的，用系統內建的指令驗。回傳它印的有問題的檔。"""
    win = os.name == "nt"
    way = re.search(r"Windows 開 PowerShell 貼上：\n(.+)" if win else r"Mac 開終端機貼上：\n(.+)", s)[1].strip()
    cmd = ["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); " + way]
    env = {
        k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"
    }  # 從新版 PowerShell 裡跑測試，舊版會找錯模組
    q = subprocess.run(cmd if win else ["sh", "-c", way], cwd=B, capture_output=True, encoding="utf-8", env=env)
    return [l for l in (q.stdout + q.stderr).splitlines() if l.strip() and not l.endswith(": OK")]


say("別人照清單寫的，用系統內建的指令也驗得過", told() == [], told())
(B / "圖.pdf").write_bytes(b"x")
say("改過的檔，照清單的指令也驗得出來", "圖.pdf" in "".join(told()), told())
(B / "base.dwg").unlink()
say("被改過、少了檔，都抓得到", deliver.broken(B) == ["圖.pdf（內容變了）", "base.dwg（不見了）"], deliver.broken(B))
say(
    "交了哪一版記在版本紀錄裡",
    [len(x["sent"]) for x in C.log()] == [2, 0] and C.log()[0]["sent"][1]["folder"] == B.name,
)
say("交付的檔不會存進版本", not C.dirty(), C.dirty())

with V.edit(f, "兩個字疊在一起", check=False) as doc:
    [
        doc.paperspace("D-01 測試圖 1").add_text("疊在一起的字", height=4, dxfattribs={"insert": (100, 100)})
        for _ in range(2)
    ]
C.approve("v3", "王技師", "可以")
had = sorted(p.name for p in (W / "交付").iterdir())
t = stop(lambda: deliver.pack(W))
say(
    "核可了但程式查到還有要改的，不給交，也不留半包",
    "要改" in t and sorted(p.name for p in (W / "交付").iterdir()) == had,
    t,
)
c = deliver.main([str(W), "--draft", "--json"])
say("指令跑得起來", c == 0)
print(f"{ok}/{n}")
