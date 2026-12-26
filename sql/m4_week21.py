import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import duckdb, math, json, pandas as pd

RES = {}
def put(key, est, note):
  RES[key] = {"estimate": round(float(est), 4), "ci_low": None, "ci_high": None,
    "note": note, "source": "sql/m4_week21.py"}

con = duckdb.connect("data/tomato.duckdb", read_only=True)

def run(title, sql):
    print("=" * 70); print(title)
    print(con.execute(sql).df().to_string(index=False))

# ---------- 1. Decomposition ----------
def weekly(cf):
    return con.execute(f"""
    WITH o AS (SELECT week_num, COUNT(*) attempts,
                      COUNT(*) FILTER (WHERE status='delivered') delivered,
                      SUM(items_value_inr) FILTER (WHERE status='delivered') gmv
               FROM stg_orders WHERE {cf} AND week_num IN (20,21) GROUP BY 1),
         s AS (SELECT week_num, SUM(sessions) sessions
               FROM stg_sessions WHERE {cf} AND week_num IN (20,21) GROUP BY 1)
    SELECT * FROM o JOIN s USING (week_num) ORDER BY week_num""").df()

def decompose(label, df):
    a, b = df.iloc[0], df.iloc[1]
    f = {
      "traffic (sessions)":        (a.sessions, b.sessions),
      "attempts per session":      (a.attempts / a.sessions, b.attempts / b.sessions),
      "delivery success rate":     (a.delivered / a.attempts, b.delivered / b.attempts),
      "avg order value":           (a.gmv / a.delivered, b.gmv / b.delivered),
    }
    G0, G1 = a.gmv, b.gmv
    L = (G1 - G0) / math.log(G1 / G0)
    print("=" * 70)
    print(f"1. GMV decomposition, week 20 -> 21: {label}")
    print(f"   GMV {G0:,.0f} -> {G1:,.0f}  (change {G1-G0:,.0f}, {G1/G0-1:+.2%})")
    tot = 0; contrib ={}
    for k, (x0, x1) in f.items():
        c = L * math.log(x1 / x0)
        tot += c
        contrib[k] = c
        print(f"   {k:24s} {x0:12.4f} -> {x1:12.4f}   contribution {c:12,.0f}")
    print(f"   {'sum of contributions':24s} {'':27s} {tot:12,.0f}")
    return G1 - G0, contrib

k_chg, k_contrib = decompose("Kolkata", weekly("city = 'Kolkata'"))
put("wk21_gmv_drop", -k_chg, "Kolkata delivered GMV, week 20 to 21 (fall, positive number)")
put("wk21_success_rate_contribution", -k_contrib["delivery success rate"],
    "GMV decomposition: part of the fall due to the delivery success rate")
decompose("other 8 cities", weekly("city <> 'Kolkata'"))

# ---------- 2. Segments ----------
run("2a. Kolkata orders by platform / version, weeks 20-22", """
SELECT week_num, platform, app_version, COUNT(*) attempts,
       COUNT(*) FILTER (WHERE status='payment_failed') failed,
       ROUND(COUNT(*) FILTER (WHERE status='payment_failed') / COUNT(*), 4) fail_rate
FROM stg_orders WHERE city='Kolkata' AND week_num IN (20,21,22)
GROUP BY 1,2,3 ORDER BY 1,2,3""")

run("2b. Kolkata sessions by platform / version, weeks 20-22 (is demand down?)", """
SELECT week_num, platform, app_version, SUM(sessions) sessions
FROM stg_sessions WHERE city='Kolkata' AND week_num IN (20,21,22)
GROUP BY 1,2,3 ORDER BY 1,2,3""")

run("2c. Kolkata week 21, payment method: 7.4.0 vs all other versions", """
SELECT CASE WHEN app_version='7.4.0' THEN '7.4.0' ELSE 'other versions' END grp,
       payment_method, COUNT(*) attempts,
       COUNT(*) FILTER (WHERE status='payment_failed') failed,
       ROUND(COUNT(*) FILTER (WHERE status='payment_failed') / COUNT(*), 4) fail_rate
FROM stg_orders WHERE city='Kolkata' AND week_num=21
GROUP BY 1,2 ORDER BY 1,2""")

# ---------- 3. Timing ----------
run("3. Kolkata daily payment-failure rate, android 7.4.0 vs other android", """
SELECT order_date,
       CASE WHEN app_version='7.4.0' THEN '7.4.0' WHEN app_version='7.4.1' THEN '7.4.1' ELSE 'other android' END grp,
       COUNT(*) attempts,
       ROUND(COUNT(*) FILTER (WHERE status='payment_failed') / COUNT(*), 3) fail_rate
FROM stg_orders
WHERE city='Kolkata' AND platform='android'
  AND order_date BETWEEN DATE '2026-08-20' AND DATE '2026-09-03'
GROUP BY 1,2 ORDER BY 1,2""")

# ---------- 4. Alternative explanations ----------
run("4a. Kolkata calendar, 17 Aug - 6 Sep (rain / festivals)", """
SELECT date, rain_mm, is_festival, festival_name
FROM stg_calendar WHERE city='Kolkata'
  AND date BETWEEN DATE '2026-08-17' AND DATE '2026-09-06' ORDER BY date""")

run("4b. Payment-failure rate by city, weeks 20 vs 21 (other cities should be flat)", """
SELECT city,
  ROUND(COUNT(*) FILTER (WHERE week_num=20 AND status='payment_failed') / COUNT(*) FILTER (WHERE week_num=20), 4) wk20,
  ROUND(COUNT(*) FILTER (WHERE week_num=21 AND status='payment_failed') / COUNT(*) FILTER (WHERE week_num=21), 4) wk21
FROM stg_orders WHERE week_num IN (20,21) GROUP BY 1 ORDER BY 1""")

# ---------- 5. Sizing ----------
print("=" * 70); print("5a. Bottom-up sizing: excess payment failures on 7.4.0")
base = con.execute("""
SELECT COUNT(*) FILTER (WHERE status='payment_failed') * 1.0 / COUNT(*),
       COUNT(*) FILTER (WHERE status='delivered') * 1.0 /
         NULLIF(COUNT(*) FILTER (WHERE status IN ('delivered','cancelled')), 0)
FROM stg_orders WHERE city='Kolkata' AND week_num=21 AND app_version <> '7.4.0'""").fetchone()
base_fail, deliv_given_ok = base
att, failed, failed_val = con.execute("""
SELECT COUNT(*), COUNT(*) FILTER (WHERE status='payment_failed'),
       SUM(items_value_inr) FILTER (WHERE status='payment_failed')
FROM stg_orders WHERE app_version='7.4.0'""").fetchone()
excess = failed - att * base_fail
avg_val = failed_val / failed
lost = excess * deliv_given_ok * avg_val
print(f"   baseline failure rate (other versions, same city+week): {base_fail:.4f}")
print(f"   7.4.0 attempts {att:,}, failed {failed:,}, expected failures at baseline {att*base_fail:,.0f}")
print(f"   excess failures {excess:,.0f}; avg order value of failed orders {avg_val:,.1f}; delivered-given-not-failed {deliv_given_ok:.3f}")
print(f"   BOTTOM-UP LOST GMV (before any retries): {lost:,.0f}")
put("wk21_lost_gmv", lost, "Bottom-up: excess payment failures on Android 7.4.0 times order value")

print("=" * 70); print("5b. Top-down sizing: Kolkata share of national delivered GMV")
sh = con.execute("""
SELECT week_num,
       SUM(items_value_inr) FILTER (WHERE city='Kolkata') k,
       SUM(items_value_inr) tot
FROM stg_orders WHERE status='delivered' AND week_num BETWEEN 13 AND 24
GROUP BY 1 ORDER BY 1""").df()
sh["share"] = sh.k / sh.tot
print(sh.assign(share=sh.share.round(4)).to_string(index=False))
ref = sh[sh.week_num.between(16, 20)]
exp_share, sd = ref.share.mean(), ref.share.std()
w21 = sh[sh.week_num == 21].iloc[0]
short = (exp_share - w21.share) * w21.tot
print(f"   expected share (wks 16-20 mean) {exp_share:.4f} (sd {sd:.4f}); week 21 share {w21.share:.4f}")
print(f"   TOP-DOWN LOST GMV: {short:,.0f}   (+/- 2sd of normal share noise = {2*sd*w21.tot:,.0f})")
put("wk21_lost_gmv_topdown", short, "Top-down: Kolkata's usual share of national GMV minus its week-21 share")
put("wk21_lost_gmv_topdown_noise", 2 * sd * w21.tot, "Top-down: plus or minus 2 sd of normal share noise")

# ---------- 6. Did failed customers retry? ----------
run("6. Retry check: failed-payment customers who bought again within 60 min", """
SELECT CASE WHEN f.app_version='7.4.0' THEN '7.4.0 (Kolkata wk21)' ELSE 'all other failed payments' END grp,
       COUNT(*) failed_orders,
       COUNT(*) FILTER (WHERE EXISTS (
           SELECT 1 FROM stg_orders d
           WHERE d.customer_id = f.customer_id AND d.restaurant_id = f.restaurant_id
             AND d.status='delivered' AND d.order_ts > f.order_ts
             AND d.order_ts <= f.order_ts + INTERVAL 60 MINUTE)) retried_and_delivered
FROM stg_orders f
WHERE f.status='payment_failed' AND f.customer_id IS NOT NULL
GROUP BY 1""")

with open("data/results_week21.json", "w") as f:
  json.dump(RES, f, indent=2)
print("\nsaved data/results_week21.json")

con.close()