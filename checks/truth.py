"""標準答案：只用題目給的數字，另外算一次。"""
from scipy.optimize import brentq
Q, n, b = 6.5, .015, 2.0
def normal(S):
    y = brentq(lambda y: b*y/n*(b*y/(b+2*y))**(2/3)*S**.5 - Q, .05, 6); v = Q/(b*y); return dict(y=round(y,3), v=round(v,3), Fr=round(v/(9.81*y)**.5,3), freeboard=round(1.8-y,3))
print("02 上游段 1/400", normal(1/400)); print("02 下游段 1/160", normal(1/160))
inv = {"0": 12.32, "120上": 12.32-120/400, "120下": 12.32-120/400-.5}; inv["200"] = inv["120下"]-80/160; print("02 溝底高", {k: round(v,3) for k, v in inv.items()})
print("01 18 級級高", round(3400/18,1), "mm；19 級", round(3400/19,1))
print("03 滯洪體積", 15*8*1.8, "沉砂體積", 15*8*.5)
A = 3.14159*.15**2; print("03 孔口滿水位放流量", round(.6*A*(2*9.81*(102.3-100.5-.15))**.5, 3), "cms（C=0.6）")
