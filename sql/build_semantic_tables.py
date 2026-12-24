import duckdb

con = duckdb.connect("data/tomato.duckdb")
con.execute("SET memory_limit='2GB'")
con.execute("SET threads=2")
con.execute("SET temp_directory='data/tmp'")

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

# Results of the statistical analyses (copied from did.py, did2.py, m4_week21.py outputs).
con.execute("""
CREATE OR REPLACE TABLE analysis_results (
  metric_key VARCHAR, estimate DOUBLE, ci_low DOUBLE, ci_high DOUBLE, note VARCHAR)""")
con.execute("""
INSERT INTO analysis_results VALUES
 ('inc_roas', 0.55, -0.13, 1.22, 'Difference-in-differences, 4 early vs 5 late cities, weeks 9-16 (did.py)'),
 ('inc_effect_pct', 1.76, -0.40, 3.98, 'Effect on delivered orders in percent, 95 pct CI (did.py)'),
 ('inc_orders', 1839, -430, 4060, 'Incremental delivered orders in early cities, weeks 9-16 (did.py)'),
 ('naive_roas_did_window', 3.00, NULL, NULL, 'Naive 24h ROAS, same cities and weeks (did.py)'),
 ('replication_effect_pct', 2.25, 0.60, 3.92, 'Second launch, late cities weeks 17-20 (did2.py)'),
 ('wk21_gmv_drop', 396176, NULL, NULL, 'Kolkata GMV week 20 to 21 (m4_week21.py)'),
 ('wk21_lost_gmv', 339659, NULL, NULL, 'Bottom-up: excess UPI failures on Android 7.4.0 (m4_week21.py)'),
 ('wk21_lost_gmv_topdown', 362558, NULL, NULL, 'Top-down: Kolkata share of national GMV (m4_week21.py)')""")

for name, sql in {
  "sem_orders rows (811,935)": "SELECT COUNT(*) FROM sem_orders",
  "total GMV (440,228,493)": "SELECT SUM(gmv_inr) FROM sem_orders",
  "attributed GMV (24,289,200)": "SELECT SUM(attributed_gmv_inr) FROM sem_orders",
  "sem_clicks rows (804,876)": "SELECT COUNT(*) FROM sem_clicks",
  "converted clicks (42,243)": "SELECT COUNT(*) FROM sem_clicks WHERE is_converted",
  "sem_impressions served (35,090,638)": "SELECT SUM(impressions) FROM sem_impressions",
}.items():
    print(name, "->", con.execute(sql).fetchone()[0])
con.close()