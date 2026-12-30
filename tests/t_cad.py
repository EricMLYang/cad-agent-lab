"""統一入口 cad.py：每個指令都接得到、結束碼對、出錯時圖不動；開案、改、查、審、收回覆、退回，整條走一遍。"""

import argparse, contextlib, hashlib, io, json, os, re, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp()).resolve()
W = T / "案子"
f = W / "圖.dxf"
os.environ["CAD_CACHE"] = str(T / "cache")
os.environ.pop("CAD_DOMAIN", None)
sys.path[:0] = [str(R), str(R / "tools")]
r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def shell(*a, text=None):
    q = subprocess.run(
        [sys.executable, str(R / "cad.py"), *map(str, a)], input=text, capture_output=True, text=True, cwd=T
    )
    return q.returncode, q.stdout, q.stderr


def run(*a, text=None):
    """在同一個程序裡跑，省得每次都重開。結束碼和印出來的字跟真的下指令一樣。"""
    o, e, old = io.StringIO(), io.StringIO(), (sys.argv, sys.stdin)
    sys.stdin = io.StringIO(text or "")
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        try:
            c = cad.main([str(x) for x in a])
        except SystemExit as x:
            c = x.code if isinstance(x.code, int) else 0 if x.code is None else (print(x.code, file=e), 1)[1]
    sys.argv, sys.stdin = old
    os.environ.pop("CAD_DOMAIN", None)
    return int(c or 0), o.getvalue(), e.getvalue()


sha = lambda: hashlib.sha256(f.read_bytes()).hexdigest()
import cad, ezdxf, vault
from kit import Drawing

with ThreadPoolExecutor(8) as X:  # 每個指令都要接得到，而且說明不能是空的
    V = [*cad.READ, *cad.KEEP, *cad.RUN]
    H = {v: run(v, "--help") for v in V}
    bad = {v: q[2][-200:] for v, q in H.items() if q[0] or f"cad.py {v}" not in q[1] or "python tools/" in q[1]}
    say(not bad, f"{len(V)} 個指令都接得到，有說明", bad)
    seen = {}
    old = argparse.ArgumentParser.print_help
    argparse.ArgumentParser.print_help = lambda s, *a, **k: seen.update({s.prog: s._actions})
    [run(v, "--help") for v in V]
    argparse.ArgumentParser.print_help = old
    bad = {
        p: b
        for p, A in seen.items()
        if (b := [x.dest for x in A if not x.help and not isinstance(x, argparse._SubParsersAction)])
    }
    say(len(seen) == len(V) and not bad, "每個指令的每個選項都有說明", bad or len(seen))
    lost = [v for v in V if v not in cad.__doc__]
    say(not lost, "說明裡列得到每個指令", lost)
    q = list(
        X.map(
            lambda a: shell(*a),
            [
                ("fnd", f),
                ("find", T / "沒有.dxf", "字"),
                ("check", T / "沒有.dxf"),
                ("back", T, "v1"),
                ("review", T / "沒有.dxf"),
                ("clean", T / "沒有.dxf", "a.csv", "b.dxf"),
                ("preview", T / "沒有.dxf"),
                ("base", T / "沒有.dwg", T / "空的一"),
                ("template", T / "沒有.dwg", T / "空的二"),
            ],
        )
    )
    say(
        all(c and "Traceback" not in e and "Errno" not in e for c, _, e in q)
        and "find" in q[0][2]
        and not [p for p in T.rglob("*") if p.name.startswith(("沒有", "空的"))],
        "打錯、檔不存在、沒存過版本：說得出原因，不是一堆程式碼，也不留下空的資料夾",
        [(c, e[-160:]) for c, _, e in q],
    )

c, o, e = run("new", W, "--domain", "tw-site-drainage")
say(
    c == 0
    and (W / "需求").is_dir()
    and "tw-site-drainage" in (W / "case.toml").read_text(encoding="utf-8")
    and run("new", W)[0] == 2
    and run("new", T / "乙", "--domain", "沒這包")[0] == 2,
    "開案子；重複開、包名打錯會擋",
    o + e,
)
G = T / "對方寄來的"
for n in ("A", "B"):
    (G / n).mkdir(parents=True)
    (G / n / "說明.md").write_text(f"{n} 的說明\n", encoding="utf-8")
(G / ".DS_Store").write_bytes(b"x")
(G / "圖.dwl").write_bytes(b"x")
c, o, e = run("new", T / "丙", "--from", G, G / "A/說明.md", G / "B/說明.md", G / "A/說明.md")
q = T / "丙/需求"
say(
    c == 0
    and sorted(p.relative_to(q).as_posix() for p in q.rglob("*") if p.is_file())
    == ["B/說明.md", "對方寄來的/A/說明.md", "對方寄來的/B/說明.md", "說明.md"]
    and (q / "B/說明.md").read_text(encoding="utf-8") == "B 的說明\n"
    and "內容不一樣" in o,
    "對方給的可以是整個資料夾；同名的檔不會互相蓋掉，會說放在哪",
    o + e,
)
plain = (T / "丙/case.toml").read_text(encoding="utf-8")
(T / "水保.md").write_text("要交：排水與水土保持設施 配置平面圖\n", encoding="utf-8")
c, o, e = run("new", T / "戊", "--from", T / "水保.md")
q = run("domain", T / "戊")
say(
    c == 0
    and 'domains = ["tw-site-drainage", "tw-soil-water"]' in (T / "戊/case.toml").read_text(encoding="utf-8")
    and "自動選的" in o
    and "case.toml 寫的" in q[1]
    and "# domains" in plain,
    "需求寫了是水保案子，開案時就選好那一包，寫在 case.toml；認不出來的不亂選",
    o + e + q[1][:200],
)
(T / "x.zip").write_bytes(b"PK\x03\x04")
say(run("new", T / "丁", "--from", T / "x.zip")[0] == 2 and not (T / "丁").exists(), "壓縮檔先擋，不會開一半")
D = Drawing("測試工程", unit="公尺", date="2026-12-28")
s = D.sheet("D-01", "排水平面圖", "1:100")
v = D.view(s, (12, 60, 300, 200), (15, 10), 100, "平面")
D.box(4, 4, 19, 12, "C-STRC")
D.ln((22, 2), (28, 2), "C-DRAN")
v.note("溝底 EL.99.00", (28, 2))
v.note("體積 216.0 m³", (12, 12))
v.chain([4, 19], 4, 2.6)
D.save(f)
(W / "需求/需求.md").write_text("溝底 EL. 99.00\n", encoding="utf-8")
(W / "review.json").write_text(
    json.dumps(
        {
            "title": "測試",
            "items": [
                {
                    "kind": "水排不出去",
                    "sheet": "D-01",
                    "q": "溝底對嗎？",
                    "cite": ["EL.99.00"],
                    "from": [["需求.md", "溝底 EL. 99.00"]],
                }
            ],
        },
        ensure_ascii=False,
    ),
    encoding="utf-8",
)
say(run("save", W, "-m", "第一版")[0] == 0 and run("save", W, "-m", "沒變")[1].startswith("跟 v1 一樣"), "存版本")
c, o, e = run("find", f, "溝底", "--json")
say(c == 0 and "EL.99.00" in o and json.loads(o), "找字，--json 讀得回來", o + e)

one = sha()
q = [
    run("edit", f, "-", "-m", "會出錯", text="msp.delete_all_entities()\n1/0"),
    run("edit", f, "-", "-m", "超出範圍", "--only", "圖層:G-TEXT*", text="msp.query('LINE').first.translate(1, 0, 0)"),
    run("edit", f, "-", "-m", "寫錯", text="doc.沒有這個()"),
]
say(
    all(c == 2 for c, *_ in q) and sha() == one and "第 2 行" in q[0][2] and "範圍以外" in q[1][2],
    "改圖的程式出錯、動到範圍外：整個不算，說得出第幾行",
    [(c, e[-200:]) for c, _, e in q],
)
real = vault.Vault.save


def boom(*a, **k):
    k.get("by") == "自動" or (_ for _ in ()).throw(RuntimeError("存不進去"))
    return real(*a, **k)


vault.Vault.save = boom
try:
    with vault.edit(f, "存的時候出錯") as doc:
        doc.modelspace().add_point((1, 1))
    ok = False
except RuntimeError:
    ok = sha() == one
vault.Vault.save = real
say(ok, "圖寫好了、版本卻存不進去：圖也要回到原樣")
CODE = "e = next(e for e in msp.query('MULTILEADER') if '99.00' in e.context.mtext.default_content)\ne.context.mtext.default_content = e.context.mtext.default_content.replace('99.00', '98.90')"
c, o, e = run("edit", f, "-", "-m", "溝底降 10 cm", "--only", "種類:MULTILEADER", text=CODE)
say(c == 0 and "改 1" in o and "98.90" in o and sha() != one, "改一個引線，說得出改了什麼", o + e)
c, o, e = run("diff", W, "--json")
d = json.loads(o)
say(len(d["files"]["圖.dxf"]["changed"]) == 1 and "card" not in d["files"]["圖.dxf"], "diff 的 --json 讀得回來")
c, o, e = run("prove", W)
say(c == 0 and "別的都沒動" in o, "證明別的沒動", o + e)

c, o, e = run("review", f)
say(c == 1 and "沒有產生" in e and "EL.99.00" in e, "圖改了、題目沒改：不產生審圖頁", o + e)
t = (W / "review.json").read_text(encoding="utf-8")
(W / "review.json").write_text(t.replace("EL.99.00", "EL.98.90"), encoding="utf-8")
c, o, e = run("review", f, "--since", "v1")
say(c == 0 and "改動 1" in o and (W / "圖_審圖.html").stat().st_size > 20000, "產生審圖頁，跟 v1 比", o + e)
import ledger

d = ledger.from_html(W / "圖_審圖.html")
(W / "審查紀錄.json").unlink()
A = "\n".join(
    f"{q['id']}. {q['q']}\n   → {'有問題：再降' if q['type'] == '改動' else q['answers'][0][0]}" for q in d["items"]
)
text = f"【審圖回覆】測試\n檔案 圖.dxf，版本 {d['ver']}-{d['q']}\n看的人：王小明\n\n{A}"
c, o, e = run("reply", f, "-", text=text)
say(c == 0 and "要改（1）" in o and "再降" in o and "王小明" in o, "收回覆：紀錄不見了，也能從審圖頁找回題目", o + e)
c, o, e = run("reply", f, "-", text="看過了，可以")
say(c == 2 and "整段貼" in e, "不是回覆的文字會說明要怎麼貼")
c, o, e = run("record", f, "-o", "-")
say(c == 0 and "需求.md 第 1 行" in o and "有問題" in o, "匯出審查紀錄", o + e)

c, o, e = run("check", f, "--json")
d = json.loads(o)
say(
    {"fix", "look", "ok", "known", "pass"} <= set(d) and c == int(not d["pass"]) and d["need"],
    "一次跑完所有檢查，--json 讀得回來",
    e,
)
n = next(x["n"] for x in d["look"] if "沒有程式對過" in x["say"])
c = run("known", f, n, "--why", "測試用，人工看過了")[0]
q = json.loads(run("check", f, "--json")[1])
say(
    c == 0
    and len(q["known"]) == 1
    and run("known", f, n, "--why", "好")[0] == 2
    and run("known", f, 99, "--why", "沒有這一項也要擋")[0] == 2,
    "已知不改：要寫理由，編號要對",
    q["known"],
)
with vault.edit(f, "多一個數字", check=False) as doc:
    doc.modelspace().add_text("H=1.23", height=0.3).set_placement((8, 8))
say(not json.loads(run("check", f, "--json")[1])["known"], "內容一變，已知不改就失效，要重新看")
c, o, e = run("back", W, "v1")
say(c == 0 and sha() == one and "一個位元組都不差" in o, "退回第一版", o + e)
c, o, e = run("log", W)
say("退回 v1" in o and "溝底降 10 cm" in o, "看得到所有版本", o + e)
c, o, e = run("know", "陰井", "--domain", "tw-site-drainage")
say("出處" in o, "查專業知識附出處", o + e)
# ---- 給錯東西 ----
X = T / "錯的"
X.mkdir()
d = ezdxf.new("R2018")
d.modelspace().add_text("溝底 EL.22.72", height=0.3)
d.saveas(X / "好的.dxf")
d.saveas(X / "二進位.dxf", fmt="bin")
good = (X / "好的.dxf").read_bytes()
bad = {
    "a.pdf": b"%PDF-1.4 x",
    "筆記.txt": "溝底要改".encode(),
    "斷掉.dxf": good[:9000],
    "空的.dxf": b"",
    "其實是.dxf": b"AC1032" + bytes(3000),
    "二進位.dxf": (X / "二進位.dxf").read_bytes(),
}
[(X / k).write_bytes(b) for k, b in bad.items()]
C = {k: run("edit", X / k, "-", "-m", "改", text="msp.add_line((0, 0), (1, 1))") for k in bad}
say(
    all(c == 2 and e.strip() for c, _, e in C.values()) and all((X / k).read_bytes() == b for k, b in bad.items()),
    "不是文字 DXF 的（PDF、筆記、傳到一半、DWG 改副檔名）：不改，檔案一個位元組都不動",
    {k: (c, e[:80]) for k, (c, _, e) in C.items()},
)
Y = T / "一張"
(Y / "需求").mkdir(parents=True)
(Y / "case.toml").write_text('name = "一"\n', encoding="utf-8")
[(Y / k).write_bytes(good) for k in ("圖.dxf", "需求/原檔.dxf")]
c, o, e = run("what", Y, "溝底")
say(c == 0 and "用 圖.dxf" in e and "22.72" in o, "給案子的資料夾，裡面只有一張圖就用那一張", o + e)
(Y / "圖2.dxf").write_bytes(good)
C = [run(*a) for a in (("what", Y, "溝底"), ("edit", Y, "-", "-m", "改"), ("audit", Y, "--dry"))]
say(
    all(c == 2 and "圖.dxf、圖2.dxf" in e and "Traceback" not in e for c, _, e in C),
    "不只一張：列出來讓人挑，不噴錯誤訊息",
    [e[-200:] for _, _, e in C],
)
C = [run("map", Y / "圖.dxf", k) for k in ("--domain", "--unit")] + [run("map", "--domain", "--json", Y / "圖.dxf")]
say(
    all(c == 2 and "後面要寫東西" in e and "Traceback" not in e for c, _, e in C),
    "--domain、--unit 後面忘了寫：說要寫什麼",
    [e[-120:] for *_, e in C],
)
A, B = run("map", Y / "圖.dxf", "--unit=公釐"), run("map", Y / "圖.dxf", "--unit", "公釐")
os.environ.pop("CAD_UNIT", None)
last = lambda o: o[o.index("單位：") :]  # 前面那行「建好索引」只有第一次會印
say(
    last(A[1]) == last(B[1]) and A[0] == B[0] == 0 and "照指定的" in A[1],
    "--unit=公釐 跟 --unit 公釐 一樣",
    A[1][-200:] + A[2],
)
C = [run(v, "--help")[1] for v in ("form", "find", "log", "marks", "check")]
say(all("--domain" in o and "--unit" in o for o in C), "每個指令的說明都列出共用的選項", [o[-120:] for o in C])
# 假裝什麼套件都沒裝：提示要列出 pyproject 寫的每一個，少一個他裝完還是不能用
Z = T / "剛抓下來"  # 旁邊沒有 .venv，不然它會自己換過去
Z.mkdir()
[(Z / k).write_bytes((R / k).read_bytes()) for k in ("cad.py", "pyproject.toml")]
q = subprocess.run([sys.executable, "-I", "-S", Z / "cad.py", "map", X / "x.dxf"], capture_output=True, text=True)
need = re.findall(r'^ +"([\w-]+)[<>=]', (R / "pyproject.toml").read_text(encoding="utf-8"), re.M)
o = q.stdout + q.stderr
say(
    q.returncode and len(need) > 6 and "uv sync" in o and all(re.search(rf"\b{n}\b", o) for n in need),
    "套件沒裝：說怎麼裝，每一個都有列",
    (need, o[-300:]),
)
c, o, e = run("doctor", "--json")
say(
    {"Python", "git", "真的 CAD", *need} <= {x["name"] for x in json.loads(o)},
    "看這台電腦缺什麼，要裝的套件每一個都有看",
    e,
)
# 後面取了一個前面已經有的名字，前面那個就不見了，用到它的地方會突然壞掉。連 import 進來的也算
import ast


def twice(f):
    seen, out = {}, []
    for n in ast.parse(f.read_text(encoding="utf-8")).body:
        big = isinstance(n, ast.Assign)
        N = (
            [n.name]
            if isinstance(n, (ast.FunctionDef, ast.ClassDef))
            else [t.id for t in n.targets if isinstance(t, ast.Name)]
            if big
            else [(a.asname or a.name).split(".")[0] for a in n.names]
            if isinstance(n, (ast.Import, ast.ImportFrom))
            else []
        )
        for x in N:
            old = seen.get(x)
            again = big and any(isinstance(k, ast.Name) and k.id == x for k in ast.walk(n.value))  # X = f(X) 是接著改
            if old and not again and not (big and old == "=" and not x.isupper()) and not (old == "import" == kind(n)):
                out.append(f"{f.name}:{n.lineno} {x}")
            seen[x] = kind(n)
    return out


kind = lambda n: "=" if isinstance(n, ast.Assign) else "def" if hasattr(n, "name") else "import"
q = [x for f in (R / "cad.py", *sorted((R / "tools").glob("*.py"))) for x in twice(f)]
say(not q, "同一個檔裡，沒有把用過的名字又拿來用", q)
(Z / "壞.py").write_text(
    "from re import sub\nAA = 1\n\n\ndef f(): ...\n\n\ndef sub(): ...\n\n\nAA = 2\n\n\ndef f(): ...\n", encoding="utf-8"
)
say([x.split()[1] for x in twice(Z / "壞.py")] == ["sub", "AA", "f"], "撞名的抓得到", twice(Z / "壞.py"))
print(f"{sum(r)}/{len(r)}")
