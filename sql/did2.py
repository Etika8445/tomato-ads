import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import duckdb, numpy as np, pandas as pd
from scipy import stats

con = duckdb.connect("data/tomato.duckdb", read_only=True)
EARLY = ["Bengaluru", "Hyderabad", "Pune", "Chennai"]

panel = con.execute("""
SELECT city, week_num, COUNT(*) AS orders
FROM stg_orders WHERE status='delivered' AND week_num BETWEEN 1 AND 20
GROUP BY 1,2""").df()
panel["log_orders"] = np.log(panel.orders)
ALL = sorted(panel.city.unique())
LATE = [c for c in ALL if c not in EARLY]

ACTUAL, AOV, SPEND = 106084, 574.8, 1905953   # from did.py section F

def did(treated, pre, post, drop=()):
    d = panel[~panel.city.isin(drop)]
    chg = {}
    for city, g in d.groupby("city"):
        chg[city] = (g[g.week_num.isin(post)].log_orders.mean()
- g[g.week_num.isin(pre)].log_orders.mean())
    chg = pd.Series(chg)
    t = chg[chg.index.isin(treated)].values
    c = chg[~chg.index.isin(treated)].values
    b = t.mean() - c.mean()
    vt, vc = t.var(ddof=1) / len(t), c.var(ddof=1) / len(c)
    se = np.sqrt(vt + vc)
    dof = (vt + vc) ** 2 / (vt ** 2 / (len(t) - 1) + vc ** 2 / (len(c) - 1))
    tc = stats.t.ppf(0.975, dof)
    return b, b - tc * se, b + tc * se

def iroas(b):
    return ACTUAL * (1 - np.exp(-b)) * AOV / SPEND

def show(label, b, lo, hi, with_roas=True):
    s = f"{label:34s} {np.expm1(b)*100:6.2f}%  CI [{np.expm1(lo)*100:6.2f}%, {np.expm1(hi)*100:6.2f}%]"
    if with_roas:
        s += f"   iROAS {iroas(b):5.2f}x"
    print(s)

print("=== A. Leave one city out (weeks 1-8 vs 9-16) ===")
show("all 9 cities", *did(EARLY, range(1, 9), range(9, 17)))
for city in ALL:
    show(f"drop {city}", *did(EARLY, range(1, 9), range(9, 17), drop=[city]))

print("\n=== B. Placebo: fake launch inside weeks 1-8 (want ~0, CI includes 0) ===")
for k in range(3, 8):
    show(f"fake launch at week {k}", *did(EARLY, range(1, k), range(k, 9)), with_roas=False)

print("\n=== C. Ramp-up: effect by post window (pre = weeks 1-8) ===")
show("weeks 9-12", *did(EARLY, range(1, 9), range(9, 13)))
show("weeks 13-16", *did(EARLY, range(1, 9), range(13, 17)))

print("\n=== D. Replication: second launch (27 Jul, week 17) ===")
print("treated = 5 late cities, controls = 4 early cities (already live)")
show("pre 13-16 vs post 17-20", *did(LATE, range(13, 17), range(17, 21)), with_roas=False)
show("pre 9-16 vs post 17-20", *did(LATE, range(9, 17), range(17, 21)), with_roas=False)