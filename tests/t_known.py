"""「說過不改」是照查到的那句話記的。程式改了句子的寫法，記過的理由就對不上，同一件事會再冒出來煩人：範例裡記過的，每一條都要還對得上。"""

import json, sys
import tidy  # noqa: F401  暫存的東西跑完自己收
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import verify

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def lost(f):
    """這一份記過、現在卻對不上的。"""
    out = []
    for name, W in json.loads(f.read_text(encoding="utf-8")).items():
        hit = {x["say"] for x in verify.run(f.with_name(name))["known"]}
        out += [f"{f.parent.parent.name}/{name}：{k[:70]}" for k in W if k not in hit]
    return out


F = sorted((R / "cases").glob("*/*/已知不改.json"))
with ThreadPoolExecutor(2) as p:
    L = [x for q in p.map(lost, F) for x in q]
say(
    len(F) >= 4 and not L, "範例記過的「不改」，每一條都還對得上現在的句子。對不上的，把那個檔裡的句子改成現在的寫法", L
)
print(f"{sum(r)}/{len(r)}")
