"""用瀏覽器把審圖頁真的點一遍：拖圖進來的人一處一處按、複製結果、改圖再拖一次；負責的人看的那一頁也打得開。
用暫存的設定檔開，不碰使用者的瀏覽器。這台沒有 Chrome 或 Edge 就略過，會說。"""

import html, json, os, re, shutil, subprocess, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import ezdxf
import domain, ledger, outfit, review_page as rp, verify

T = Path(tempfile.mkdtemp())
r = []
W = [Path(os.environ[k]) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if os.environ.get(k)]
SEEK = [p / x for x in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe") for p in W]
SEEK += [Path("/Applications") / f"{n}.app/Contents/MacOS/{n}" for n in ("Google Chrome", "Microsoft Edge", "Chromium")]
SEEK += [Path(p) for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge") if (p := shutil.which(n))]
WEB = next((p for p in SEEK if p.is_file()), None)


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def act(page, js, who):
    """開這一頁，照 js 點，回傳它 log 的東西。who 一樣就是同一個瀏覽器，記得住上次說過的。"""
    s = page.read_text(encoding="utf-8")
    run = (
        "<script>(async()=>{const R=[],log=x=>R.push(x),wait=ms=>new Promise(r=>setTimeout(r,ms));onerror=m=>log('壞了：'+m);"
        "const B=t=>[...document.querySelectorAll('button')].find(b=>b.offsetParent&&b.textContent.trim().startsWith(t));"
        "const card=()=>$('#card').innerText.replace(/\\s+/g,' ');"
        "for(let i=0;i<200&&!(D&&dlg.open);i++)await wait(50);try{%s}catch(e){log('壞了：'+e.stack)}"
        "const p=document.createElement('pre');p.id='RES';p.textContent=JSON.stringify(R);document.body.append(p)})()</script></body>"
    )
    page.write_text(s.replace("</body>", run % js), encoding="utf-8", newline="\n")
    try:
        o = subprocess.run(
            [
                *(
                    str(WEB),
                    "--headless=new",
                    "--disable-gpu",
                    "--no-sandbox",
                    "--no-first-run",
                    "--disable-extensions",
                ),
                *("--no-default-browser-check", "--disable-sync", "--disable-background-networking"),
                *(f"--user-data-dir={T / who}", "--window-size=1300,900", "--virtual-time-budget=20000", "--dump-dom"),
                page.as_uri(),
            ],
            capture_output=True,
            timeout=120,
        ).stdout.decode("utf-8", "replace")
    finally:
        page.write_text(s, encoding="utf-8", newline="\n")
    m = re.search(r'<pre id="RES">(.*?)</pre>', o, re.S)
    return json.loads(html.unescape(m[1])) if m else ["壞了：頁面沒有跑起來", o[-300:]]


def drop(f):
    ok, t, out = rp.one((str(f), {}, "plain", domain.SET, False, True))
    return Path(out)


if not WEB:
    print("略過：這台沒有 Chrome 或 Edge，網頁沒有點過")
    print("1/1")
    sys.exit()

f = T / "排水溝.dxf"
shutil.copy(rp.SAMPLE, f)
page = drop(f)
n = sum(q["type"] == "查到" for q in ledger.from_html(page)["items"])
L = act(
    page,
    """
    log(dlg.innerText);B('一處一處看').click();await wait(500);log(card());
    B('真的錯').click();await wait(600);log(card());
    B('不算錯').click();await wait(400);log(String($('.note').hidden));
    $('.note textarea').value='配置名忘了改';$('.note textarea').dispatchEvent(new Event('input'));B('下一處').click();await wait(400);log(card());
    go(D.items.findIndex(i=>i.type==='查到'&&i.spots));await wait(300);B('下一個 ›').click();await wait(300);log(String(!!B('改之前'))+card());
    D.items.forEach((i,k)=>{if(i.type==='查到'&&!done(i))st.ans[i.id]={v:k%3,t:''}});save();
    st.pins.push({s:0,x:1,y:1,h:'',w:'平面圖上',l:'',m:null,t:'溝寬寫錯',k:'',o:'',f:false});
    go(D.items.findIndex(i=>i.nums));await wait(300);B('沒看到不對的').click();await wait(600);
    log(String(!!$('#out'))+' '+!!B('複製結果')+' '+dlg.innerText.includes('核可'));log(text());
    """,
    "甲",
)
bad = [x for x in L if x.startswith("壞了")]
say(not bad and len(L) == 8, "整條路點得完，頁面沒有出錯", bad or L)
L += [""] * (8 - len(L))
say(f"{n}\n程式查到" in L[0] and L[0].index("查到要改的") < L[0].index("要設計的人決定的"), "打開先看到查到幾處，設計的題目在後面", L[0][:300])  # fmt: skip
say(f"第 1 處，共 {n} 處" in L[1] and f"第 2 處，共 {n} 處" in L[2], "按「真的錯」就到下一處", (L[1][:80], L[2][:80]))
say(L[3] == "false" and "第 3 處" in L[4], "「不算錯」先問一句為什麼，再到下一處", (L[3], L[4][:80]))
say(L[5].startswith("false") and "這是第 2 個" in L[5], "一題有好幾處的跳得過去，不會冒出改之前、改之後", L[5][:200])
say(L[6] == "true true false", "看完就是可以複製的結果，不問畫圖的人要不要核可", L[6])
K = ledger.Ledger(f)
p, a = K.add(L[7])
k = ledger.tasks(p, a)
say(sum(len(k[x]) for x in ("要改", "不算錯", "看不出來")) == n and len(k["標出來的"]) == 1 and any(q["note"] == "配置名忘了改" for q in k["不算錯"]), "複製出來的，agent 一題都沒有漏收", {x: len(v) for x, v in k.items()})  # fmt: skip
say(f"程式查到 {n} 處：真的錯 {len(k['要改'])}、不算錯 {len(k['不算錯'])}、" in L[7], "網頁算的跟 agent 算的一樣", L[7][:300])  # fmt: skip
say(f"，工具 {outfit.edition()}\n" in L[7] if outfit.edition() else "工具" not in L[7][:200], "結果說得出是哪一版的工具說的", L[7][:200])  # fmt: skip

# ---- 改好一處，存檔，再拖一次。沒有人收過他的回覆 ----
K.f.unlink()
d = ezdxf.readfile(f)
d.entitydb["1F1"].dxf.text = "251435.856"
d.saveas(f)
verify.note(f, [("#F8", "淨寬寫 1.80 m，C-03 畫的是 2.00 m")])  # agent 自己看圖看到的，跟程式查到的分開算
page = drop(f)
L = act(page, "log(JSON.stringify(D.items.filter(done).map(i=>[i.q,i.answers[st.ans[i.id].v][0],st.ans[i.id].t])));log(dlg.innerText);", "甲")  # fmt: skip
A = json.loads(L[0]) if L[0].startswith("[") else []
still = {q["q"] for q in k["不算錯"]} & {q["q"] for q in ledger.from_html(page)["items"]}
say(len(still) == len(k["不算錯"]) - 1 > 1 and {x[0] for x in A} == still and all(x[1] == "不算錯" for x in A) and any(x[2] == "配置名忘了改" for x in A) and "上次說的" in L[-1], "說過不算錯的不用再說，說真的錯的還在", L)  # fmt: skip
say(f"{n - 1}\n程式查到" in L[-1] and "坐標寫" not in L[-1], "改好的那一處不見了", L[-1][:200])
L = act(page, "log(JSON.stringify(D.items.filter(done).length));log(dlg.innerText);go(D.items.findIndex(i=>i.kind===SAW));await wait(300);log(card());B('真的錯').click();await wait(400);log(text())", "乙") + [""] * 3  # fmt: skip
say(L[0] == "0", "別人的瀏覽器從頭來")
say("1\nagent 看到" in L[1] and "agent 看圖看到的" in L[1] and "淨寬寫" in L[2] and "程式沒有算過" in L[2], "agent 看到的自己一組，說清楚程式沒有算過", L[1:3])  # fmt: skip
say(f"程式查到 {n - 1} 處：真的錯 0、" in L[3] and "agent 看到 1 處：真的錯 1、不算錯 0" in L[3], "他的回答，程式的和 agent 的分開算", L[3][:300])  # fmt: skip

# ---- 給負責的人看的那一頁 ----
out, d, _ = rp.make(R / "cases/02_channel/opus56/output.dxf", out=T / "技師.html")
L = act(
    out,
    "log(dlg.innerText);D.items.forEach((i,k)=>{st.ans[i.id]={v:0,t:''}});save();for(let k=0;k<D.items.length;k++){go(k);await wait(60)}result();log(dlg.innerText);log(text());",
    "丙",
)
say(not any(x.startswith("壞了") for x in L) and "要你決定" in L[0] and "程式查到" not in L[0] and "核可" in L[1] and "程式查到" not in L[2], "給負責的人看的那一頁照舊，每一題都打得開", [x[:200] for x in L])  # fmt: skip
print(f"{sum(r)}/{len(r)}")
