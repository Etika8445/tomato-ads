import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import itertools
import duckdb, numpy as np, pandas as pd
from scipy import stats
import statsmodels.formula.api as smf

con = duckdb.connect("data/tomato.duckdb", read_only=True)
EARLY = ["Bengaluru", "Hyderabad", "Pune", "Chennai"]   # Boost launched 1 Jun (start of week 9)

# ------------------------------------------------------------------
# 0. DATA: one row per city x week (weeks 1-20). Nothing is typed in by hand below.
# ------------------------------------------------------------------
panel = con.execute("""
WITH o AS (
  SELECT city, week_num, COUNT(*) AS orders, SUM(items_value_inr) AS gmv
  FROM stg_orders WHERE status = 'delivered' AND week_num BETWEEN 1 AND 20 GROUP BY 1, 2),
cal AS (
  SELECT city,
         CAST(FLOOR(date_diff('day', DATE '2026-04-06', date) / 7.0) + 1 AS INTEGER) AS week_num,
         AVG(rain_mm) AS rain,
         SUM(CASE WHEN is_festival THEN 1 ELSE 0 END) AS fest_days
  FROM stg_calendar GROUP BY 1, 2)
SELECT o.city, o.week_num, o.orders, o.gmv, cal.rain, cal.fest_days
FROM o JOIN cal USING (city, week_num)""").df()
panel["log_orders"] = np.log(panel.orders)
ALL = sorted(panel.city.unique())
LATE = [c for c in ALL if c not in EARLY]
print(f"panel rows (expect 180 = 9 cities x 20 weeks): {len(panel)}")


def window_stats(cities, w0, w1):
    """Actual delivered orders, AOV and Boost spend for these cities in weeks w0..w1."""
    p = panel[panel.city.isin(cities) & panel.week_num.between(w0, w1)]
    lst = "','".join(cities)
    spend = con.execute(f"""
        SELECT SUM(c.cost_inr) FROM stg_clicks c JOIN stg_restaurants r USING (restaurant_id)
        WHERE r.city IN ('{lst}') AND c.week_num BETWEEN {w0} AND {w1}""").fetchone()[0]
    return p.orders.sum(), p.gmv.sum() / p.orders.sum(), spend


def did(treated, pre, post, drop=()):
    """City-level difference-in-differences on log orders, with a Welch t interval."""
    d = panel[~panel.city.isin(drop)]
    chg = pd.Series({
        city: g[g.week_num.isin(post)].log_orders.mean() - g[g.week_num.isin(pre)].log_orders.mean()
        for city, g in d.groupby("city")})
    t = chg[chg.index.isin(treated)].values
    c = chg[~chg.index.isin(treated)].values
    b = t.mean() - c.mean()
    vt, vc = t.var(ddof=1) / len(t), c.var(ddof=1) / len(c)
    se = np.sqrt(vt + vc)
    dof = (vt + vc) ** 2 / (vt ** 2 / (len(t) - 1) + vc ** 2 / (len(c) - 1))
    tc = stats.t.ppf(0.975, dof)
    return dict(b=b, lo=b - tc * se, hi=b + tc * se, chg=chg)


def iroas(b, actual, aov, spend):
    """Incremental revenue / spend. Orders without Boost = actual * exp(-b)."""
    return actual * (1 - np.exp(-b)) * aov / spend


def show(label, r, roas=None):
    s = (f"{label:36s} {np.expm1(r['b'])*100:6.2f}%  "
         f"CI [{np.expm1(r['lo'])*100:6.2f}%, {np.expm1(r['hi'])*100:6.2f}%]")
    if roas is not None:
        s += f"   iROAS {roas:5.2f}x"
    print(s)


PRE, POST = range(1, 9), range(9, 17)
ACTUAL, AOV, SPEND = window_stats(EARLY, 9, 16)
main = did(EARLY, PRE, POST)

# ------------------------------------------------------------------
# 1. THE ESTIMATE
# ------------------------------------------------------------------
p16 = panel[panel.week_num <= 16].copy()
p16["treated"] = p16.city.isin(EARLY).astype(int)
p16["post"] = (p16.week_num >= 9).astype(int)
p16["tp"] = p16.treated * p16.post

print("\n=== 1A. Average weekly delivered orders per city ===")
print(p16.groupby(["treated", "post"]).orders.mean().unstack().round(0))

print("\n=== 1B. City-level changes in log orders (weeks 9-16 minus weeks 1-8) ===")
ch = main["chg"].rename_axis("city").round(4).rename("change").reset_index()
ch["group"] = np.where(ch["city"].isin(EARLY), "early (Boost)", "late (no Boost yet)")

# ch = main["chg"].round(4).rename("change").reset_index()
# ch["group"] = np.where(ch.city.isin(EARLY), "early (Boost)", "late (no Boost yet)")
print(ch.to_string(index=False))

print("\n=== 1C. DiD effect ===")
print(f"effect on log orders: {main['b']:.4f}  (95% CI {main['lo']:.4f} to {main['hi']:.4f})")
show("effect as % change in orders", main)

# permutation test: every way to label 4 of the 9 cities as 'treated'
chg = main["chg"]
betas = np.array([chg[list(c)].mean() - chg[[x for x in chg.index if x not in c]].mean()
                  for c in itertools.combinations(chg.index, 4)])
p_perm = (np.abs(betas) >= abs(main["b"]) - 1e-12).mean()
print(f"\npermutation test over {len(betas)} labelings: p = {p_perm:.3f}  (smallest possible 0.008)")

# ------------------------------------------------------------------
# 2. ASSUMPTION CHECKS
# ------------------------------------------------------------------
print("\n=== 2A. Parallel trends: early-minus-late gap in log orders, by week (relative to weeks 1-8 mean) ===")
g = p16.groupby(["week_num", "treated"]).log_orders.mean().unstack()
g["gap"] = g[1] - g[0]
g["gap_vs_pre"] = (g["gap"] - g.loc[1:8, "gap"].mean()).round(4)
print(g[["gap_vs_pre"]].T.to_string())
lr = stats.linregress(g.loc[1:8].index, g.loc[1:8, "gap"])
print(f"pre-period slope of the gap: {lr.slope:.5f} per week, p = {lr.pvalue:.3f}  (want: slope near 0, p > 0.05)")

print("\n=== 2B. Placebo: pretend Boost launched earlier, inside weeks 1-8 (want ~0, CI includes 0) ===")
for k in range(3, 8):
    show(f"fake launch at week {k}", did(EARLY, range(1, k), range(k, 9)))

print("\n=== 2C. Cross-check: two-way fixed effects with rain and festivals ===")
m = smf.ols("log_orders ~ tp + rain + fest_days + C(city) + C(week_num)", data=p16).fit(
    cov_type="cluster", cov_kwds={"groups": p16.city.astype("category").cat.codes})
print(f"tp coefficient {m.params['tp']:.4f}, 95% CI {m.conf_int().loc['tp'].values.round(4)}, p = {m.pvalues['tp']:.3f}")
print("(only 9 clusters, so this p-value is over-confident; the permutation p above is the one to trust)")

# ------------------------------------------------------------------
# 3. MONEY: incremental orders and incremental ROAS vs naive ROAS
# ------------------------------------------------------------------
lst = "','".join(EARLY)
attr_rev = con.execute(f"""
SELECT SUM(items_value_inr) FROM (
  SELECT DISTINCT p.order_id, p.items_value_inr
  FROM click_order_pairs p JOIN stg_restaurants r USING (restaurant_id)
  WHERE p.gap_hrs <= 24 AND r.city IN ('{lst}')
    AND CAST(p.click_ts AS DATE) BETWEEN DATE '2026-06-01' AND DATE '2026-07-26')""").fetchone()[0]
print("\n=== 3. Money (4 early cities, 1 Jun - 26 Jul) ===")
print(f"actual orders: {ACTUAL:,.0f}   AOV: {AOV:.1f}   Boost spend: {SPEND:,.0f}")
print(f"NAIVE ROAS (24h attribution): {attr_rev / SPEND:.2f}x")
for label, b in [("low (CI lower)", main["lo"]), ("POINT", main["b"]), ("high (CI upper)", main["hi"])]:
    print(f"{label:16s} incremental orders {ACTUAL * (1 - np.exp(-b)):9,.0f}   "
          f"incremental ROAS {iroas(b, ACTUAL, AOV, SPEND):6.2f}x")

# ------------------------------------------------------------------
# 4. ROBUSTNESS
# ------------------------------------------------------------------
print("\n=== 4A. Leave one city out (effect applied to all 4 early cities' totals) ===")
show("all 9 cities", main, iroas(main["b"], ACTUAL, AOV, SPEND))
for city in ALL:
    r = did(EARLY, PRE, POST, drop=[city])
    show(f"drop {city}", r, iroas(r["b"], ACTUAL, AOV, SPEND))

print("\n=== 4B. Does the effect grow as campaigns mature? (each window uses its OWN orders and spend) ===")
for label, (w0, w1) in [("weeks 9-12", (9, 12)), ("weeks 13-16", (13, 16))]:
    r = did(EARLY, PRE, range(w0, w1 + 1))
    a, v, s = window_stats(EARLY, w0, w1)
    show(label, r, iroas(r["b"], a, v, s))

print("\n=== 4C. Replication: second launch on 27 Jul (week 17). Treated = 5 late cities, controls = 4 early cities ===")
print("(controls are already live and still ramping, so this is slightly conservative)")
for label, pre in [("pre 13-16 vs post 17-20", range(13, 17)), ("pre  9-16 vs post 17-20", range(9, 17))]:
    r = did(LATE, pre, range(17, 21))
    a, v, s = window_stats(LATE, 17, 20)
    show(label, r, iroas(r["b"], a, v, s))

# ------------------------------------------------------------------
# 5. SAVE RESULTS (read by build_semantic_tables.py, which feeds the analyst and dashboards)
# ------------------------------------------------------------------

import json
RES = {}
def put(key, est, note, lo=None, hi=None):
    RES[key] = {"estimate": round(float(est), 4),
                "ci_low": None if lo is None else round(float(lo), 4),
                "ci_high": None if hi is None else round(float(hi), 4),
                "note": note, "source": "sql/did.py"}
b, lo, hi = main["b"], main["lo"], main["hi"]
put("inc_roas", iroas(b, ACTUAL, AOV, SPEND),
    "Difference-in-differences, 4 early vs 5 not-yet-launched cities, weeks 9-16",
    iroas(lo, ACTUAL, AOV, SPEND), iroas(hi, ACTUAL, AOV, SPEND))
put("inc_effect_pct", np.expm1(b) * 100,
    "Effect on delivered orders in percent, 95 pct CI",
    np.expm1(lo) * 100, np.expm1(hi) * 100)
put("inc_orders", ACTUAL * (1 - np.exp(-b)),
    "Incremental delivered orders in the early cities, weeks 9-16",
    ACTUAL * (1 - np.exp(-lo)), ACTUAL * (1 - np.exp(-hi)))
put("naive_roas_did_window", attr_rev / SPEND,
    "Naive 24h ROAS in the same cities and weeks")
rep = did(LATE, range(9, 17), range(17, 21))
put("replication_effect_pct", np.expm1(rep["b"]) * 100,
    "Second launch: 5 late cities vs 4 live cities, weeks 17-20",
    np.expm1(rep["lo"]) * 100, np.expm1(rep["hi"]) * 100)
put("perm_p_value", p_perm, "Permutation test p-value over 126 labelings of the first launch")

with open("data/results_did.json", "w") as f:
    json.dump(RES, f, indent=2)
print("\nsaved data/results_did.json")

con.close()