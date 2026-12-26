import glob, json, os, sys
import duckdb

FILES = ["data/results_did.json", "data/results_week21.json"]
missing = [f for f in FILES if not os.path.exists(f)]
if missing:
    sys.exit(f"Missing {missing}. Run sql/did.py and sql/m4_week21.py first.")
RESULTS = {}
for f in FILES:
    with open(f) as fh:
        RESULTS.update(json.load(fh))

con = duckdb.connect("data/tomato.duckdb")
con.execute("SET memory_limit='2GB'")
con.execute("SET threads=2")
con.execute("SET temp_directory='data/tmp'")

# ---------- flat tables the analyst queries (joins done once, flags precomputed) ----------
con.execute("""
CREATE OR REPLACE TABLE sem_orders AS
SELECT o.order_id, o.city, r.cuisine, o.restaurant_id, r.name AS restaurant_name,
       o.week_num, o.order_date, o.platform, o.app_version, o.payment_method,
       o.gmv_inr, o.is_delivered,
       (o.status = 'cancelled') AS is_cancelled,
       (o.status = 'payment_failed') AS is_failed,
       CASE WHEN a.order_id IS NOT NULL THEN o.gmv_inr ELSE 0 END AS attributed_gmv_inr
FROM fct_orders o
JOIN dim_restaurant r ON r.restaurant_id = o.restaurant_id
LEFT JOIN fct_attributed_orders a ON a.order_id = o.order_id""")

con.execute("""
CREATE OR REPLACE TABLE sem_clicks AS
SELECT c.click_id, c.city, r.cuisine, c.restaurant_id, r.name AS restaurant_name,
       c.week_num, c.platform, c.customer_id, c.click_ts, c.cost_inr,
       (p.click_id IS NOT NULL) AS is_converted
FROM fct_clicks c
JOIN dim_restaurant r ON r.restaurant_id = c.restaurant_id
LEFT JOIN (SELECT DISTINCT click_id FROM click_order_pairs WHERE gap_hrs <= 24) p
       ON p.click_id = c.click_id""")

con.execute("""
CREATE OR REPLACE TABLE sem_impressions AS
SELECT i.campaign_id, i.date, i.week_num, i.city, r.cuisine, i.restaurant_id,
       r.name AS restaurant_name, i.impressions, i.viewable_impressions
FROM fct_impressions i
JOIN dim_restaurant r ON r.restaurant_id = i.restaurant_id""")

# ---------- saved statistical results, with their source ----------
con.execute("""
CREATE OR REPLACE TABLE analysis_results (
  metric_key VARCHAR, estimate DOUBLE, ci_low DOUBLE, ci_high DOUBLE, note VARCHAR, source VARCHAR)""")
for key, v in RESULTS.items():
    con.execute("INSERT INTO analysis_results VALUES (?, ?, ?, ?, ?, ?)",
                [key, v["estimate"], v.get("ci_low"), v.get("ci_high"), v["note"], v["source"]])

# ---------- checks (the script exits with an error if any fails) ----------
failed = 0
def check(name, sql, expected, tol=0.5):
    global failed
    got = con.execute(sql).fetchone()[0]
    ok = got is not None and abs(float(got) - expected) <= tol
    failed += (not ok)
    print(f"{'PASS' if ok else 'FAIL'} | {name}: {got:,} (expected {expected:,})")

print("--- row counts and totals reconcile to the star schema ---")
check("sem_orders rows", "SELECT COUNT(*) FROM sem_orders", 811935, 0)
check("sem_orders GMV", "SELECT SUM(gmv_inr) FROM sem_orders", 440228493)
check("sem_orders GMV = fct_orders GMV", "SELECT (SELECT SUM(gmv_inr) FROM sem_orders) - (SELECT SUM(gmv_inr) FROM fct_orders)", 0, 0.01)
check("attributed GMV (24h)", "SELECT SUM(attributed_gmv_inr) FROM sem_orders", 24289200)
check("sem_clicks rows", "SELECT COUNT(*) FROM sem_clicks", 804876, 0)
check("sem_clicks spend", "SELECT SUM(cost_inr) FROM sem_clicks", 7774394.02, 0.05)
check("converted clicks (24h)", "SELECT COUNT(*) FROM sem_clicks WHERE is_converted", 42243, 0)
check("sem_impressions served", "SELECT SUM(impressions) FROM sem_impressions", 35090638, 0)

print("--- joins did not multiply rows ---")
check("sem_orders duplicate order_id", "SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM sem_orders", 0, 0)
check("sem_clicks duplicate click_id", "SELECT COUNT(*) - COUNT(DISTINCT click_id) FROM sem_clicks", 0, 0)

print("--- saved results are present (the analyst and dashboards read these keys) ---")
needed = ["inc_roas", "inc_effect_pct", "inc_orders", "naive_roas_did_window", "replication_effect_pct",
          "wk21_gmv_drop", "wk21_lost_gmv", "wk21_lost_gmv_topdown"]
for k in needed:
    ok = k in RESULTS
    failed += (not ok)
    print(f"{'PASS' if ok else 'FAIL'} | analysis_results has {k}")

print("\nanalysis_results:")
print(con.execute("SELECT metric_key, ROUND(estimate, 3) AS estimate, ROUND(ci_low, 3) AS ci_low, "
                  "ROUND(ci_high, 3) AS ci_high, source FROM analysis_results ORDER BY 1").df().to_string(index=False))
con.close()
if failed:
    sys.exit(f"\n{failed} check(s) FAILED")
print("\nall checks passed")