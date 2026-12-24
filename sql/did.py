import os

os.environ["OPENBLAS_NUM_THREADS"]="1"
os.environ["OMP_NUM_THREADS"]="1"
os.environ["MKL_NUM_THREADS"]="1"

import duckdb, itertools, numpy as np, pandas as pd
from scipy import stats
import statsmodels.formula.api as smf

con = duckdb.connect("data/tomato.duckdb", read_only=True)
EARLY = ["Bengaluru", "Hyderabad", "Pune", "Chennai"]
early_sql = "','".join(EARLY)

panel = con.execute("""
WITH o AS (
  SELECT city, week_num, COUNT(*) AS orders, SUM(items_value_inr) AS gmv
  FROM stg_orders WHERE status='delivered' AND week_num BETWEEN 1 AND 16 GROUP BY 1,2),
s AS (
  SELECT city, week_num, SUM(sessions) AS sessions
  FROM stg_sessions WHERE week_num BETWEEN 1 AND 16 GROUP BY 1,2),
cal AS (
  SELECT city,
         CAST(FLOOR(date_diff('day', DATE '2026-04-06', date) / 7.0) + 1 AS INTEGER) AS week_num,
         AVG(rain_mm) AS rain,
         SUM(CASE WHEN is_festival THEN 1 ELSE 0 END) AS fest_days
  FROM stg_calendar GROUP BY 1,2)
SELECT o.city, o.week_num, o.orders, o.gmv, s.sessions, cal.rain, cal.fest_days
FROM o JOIN s USING (city, week_num) JOIN cal USING (city, week_num)
""").df()

print("panel rows (expect 144):", len(panel))
panel["treated"] = panel.city.isin(EARLY).astype(int)
panel["post"] = (panel.week_num >= 9).astype(int)
panel["tp"] = panel.treated * panel.post
panel["log_orders"] = np.log(panel.orders)

print("\n=== A. Average weekly delivered orders ===")
print(panel.groupby(["treated", "post"]).orders.mean().unstack().round(0))

print("\n=== B. Parallel trends: treated minus control gap in log orders, by week ===")
g = panel.groupby(["week_num", "treated"]).log_orders.mean().unstack()
g["gap"] = g[1] - g[0]
pre_mean = g.loc[1:8, "gap"].mean()
g["gap_vs_pre_mean"] = (g["gap"] - pre_mean).round(4)
print(g[["gap_vs_pre_mean"]].T.to_string())
lr = stats.linregress(g.loc[1:8].index, g.loc[1:8, "gap"])
print(f"pre-period slope of gap: {lr.slope:.5f} per week, p-value {lr.pvalue:.3f}  (want: small slope, p > 0.05)")

print("\n=== C. City-level DiD (log orders) ===")
cm = panel.groupby(["city", "treated", "post"]).log_orders.mean().unstack("post")
cm["change"] = cm[1] - cm[0]
cm = cm.reset_index()
t = cm[cm.treated == 1].change.values
c = cm[cm.treated == 0].change.values
print(cm[["city", "treated", "change"]].round(4).to_string(index=False))
beta = t.mean() - c.mean()
vt, vc = t.var(ddof=1) / len(t), c.var(ddof=1) / len(c)
se = np.sqrt(vt + vc)
dof = (vt + vc) ** 2 / (vt ** 2 / (len(t) - 1) + vc ** 2 / (len(c) - 1))
tcrit = stats.t.ppf(0.975, dof)
lo, hi = beta - tcrit * se, beta + tcrit * se
print(f"DiD effect on log orders: {beta:.4f}  (95% CI {lo:.4f} to {hi:.4f})")
print(f"As % change in orders:    {np.expm1(beta)*100:.2f}%  (95% CI {np.expm1(lo)*100:.2f}% to {np.expm1(hi)*100:.2f}%)")

print("\n=== D. Permutation test (all 126 ways to pick 4 'treated' cities) ===")
city_change = cm.set_index("city").change
betas = []
for combo in itertools.combinations(city_change.index, 4):
    rest = [x for x in city_change.index if x not in combo]
    betas.append(city_change[list(combo)].mean() - city_change[rest].mean())
betas = np.array(betas)
p_perm = (np.abs(betas) >= abs(beta) - 1e-12).mean()
print(f"permutation p-value: {p_perm:.3f}  (smallest possible is 0.008)")

print("\n=== E. Cross-check: two-way fixed effects with rain and festivals ===")
m = smf.ols("log_orders ~ tp + rain + fest_days + C(city) + C(week_num)", data=panel).fit(
    cov_type="cluster", cov_kwds={"groups": panel.city.astype("category").cat.codes})
print(f"tp coefficient {m.params['tp']:.4f}, 95% CI {m.conf_int().loc['tp'].values.round(4)}, p {m.pvalues['tp']:.3f}")
print("(only 9 clusters, so treat this p-value as a rough guide)")

print("\n=== F. Money: incremental orders, incremental ROAS, naive ROAS (early cities, 1 Jun - 26 Jul) ===")
post_t = panel[(panel.treated == 1) & (panel.post == 1)]
actual_orders = post_t.orders.sum()
aov = post_t.gmv.sum() / actual_orders
spend = con.execute(f"""
SELECT SUM(c.cost_inr) FROM stg_clicks c JOIN stg_restaurants r USING (restaurant_id)
WHERE r.city IN ('{early_sql}') AND c.click_date BETWEEN DATE '2026-06-01' AND DATE '2026-07-26'
""").fetchone()[0]
attr_rev = con.execute(f"""
SELECT SUM(items_value_inr) FROM (
  SELECT DISTINCT p.order_id, p.items_value_inr
  FROM click_order_pairs p JOIN stg_restaurants r USING (restaurant_id)
  WHERE p.gap_hrs <= 24 AND r.city IN ('{early_sql}')
    AND CAST(p.click_ts AS DATE) BETWEEN DATE '2026-06-01' AND DATE '2026-07-26')
""").fetchone()[0]
print(f"actual orders (4 early cities, wks 9-16): {actual_orders:,}   AOV: {aov:.1f}   spend: {spend:,.0f}")
print(f"NAIVE ROAS (24h attribution): {attr_rev / spend:.2f}x")
for label, b in [("low (CI lower)", lo), ("POINT", beta), ("high (CI upper)", hi)]:
    inc_orders = actual_orders * (1 - np.exp(-b))
    inc_roas = inc_orders * aov / spend
    print(f"incremental orders {label:16s}: {inc_orders:10,.0f}   incremental ROAS: {inc_roas:6.2f}x")