import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"

import duckdb, numpy as np, pandas as pd

con = duckdb.connect("data/tomato.duckdb")

seg = con.execute("""
SELECT order_date AS d, city, platform, app_version,
       COUNT(*) AS attempts,
       COUNT(*) FILTER (WHERE status = 'payment_failed') AS failed,
       COALESCE(SUM(items_value_inr) FILTER (WHERE status = 'payment_failed'), 0) AS failed_value
FROM fct_orders GROUP BY 1, 2, 3, 4""").df()
seg["d"] = pd.to_datetime(seg["d"])

# trailing 28-day city baseline, today excluded, needs at least 14 days of history
cd = seg.groupby(["city", "d"])[["attempts", "failed"]].sum().reset_index()
base = []
for city, g in cd.groupby("city"):
    g = g.set_index("d").sort_index().asfreq("D", fill_value=0)
    a = g.attempts.rolling(28, min_periods=14).sum().shift(1)
    f = g.failed.rolling(28, min_periods=14).sum().shift(1)
    base.append(pd.DataFrame({"city": city, "d": g.index, "base_rate": (f / a).values}))
base = pd.concat(base)

m = seg.merge(base, on=["city", "d"]).dropna(subset=["base_rate"])
m["rate"] = m.failed / m.attempts
m["p0"] = m.base_rate.clip(lower=0.005)
m["z"] = (m.rate - m.p0) / np.sqrt(m.p0 * (1 - m.p0) / m.attempts)
m["alert"] = ((m.attempts >= 30) & (m.failed >= 10) & (m.rate >= 3 * m.p0)
              & (m.rate >= 0.08) & (m.z >= 4))

print(f"segment-days checked: {len(m):,}   alert days: {int(m.alert.sum())}")

a = m[m.alert].sort_values(["city", "platform", "app_version", "d"]).copy()
if a.empty:
    print("no alerts"); raise SystemExit

a["gap"] = a.groupby(["city", "platform", "app_version"]).d.diff().dt.days
a["inc"] = (a.gap.isna() | (a.gap > 1)).cumsum()
a["excess"] = (a.failed - a.attempts * a.p0).clip(lower=0)
a["lost_gmv"] = a.excess * (a.failed_value / a.failed)

first = a.groupby("inc").d.transform("min")
a["after_first_day_gmv"] = np.where(a.d > first, a.lost_gmv, 0.0)

inc = a.groupby("inc").agg(
    city=("city", "first"), platform=("platform", "first"), app_version=("app_version", "first"),
    first_day=("d", "min"), last_day=("d", "max"), alert_days=("d", "count"),
    attempts=("attempts", "sum"), failed=("failed", "sum"),
    peak_fail_rate=("rate", "max"), baseline_rate=("p0", "mean"),
    excess_failures=("excess", "sum"), lost_gmv_inr=("lost_gmv", "sum"),
    preventable_after_day1_inr=("after_first_day_gmv", "sum")).reset_index(drop=True)
inc["first_day"] = inc.first_day.dt.strftime("%Y-%m-%d")
inc["last_day"] = inc.last_day.dt.strftime("%Y-%m-%d")
inc = inc.round(4)

print(inc.to_string(index=False))
con.execute("CREATE OR REPLACE TABLE anomaly_alerts AS SELECT * FROM inc")
con.close()
print("\nsaved table anomaly_alerts")