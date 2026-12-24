import duckdb

con = duckdb.connect("data/tomato.duckdb")
con.execute("SET memory_limit='2GB'")
con.execute("SET threads=2")
con.execute("SET temp_directory='data/tmp'")

# ---------------- Dimensions ----------------
con.execute("""
CREATE OR REPLACE TABLE dim_city AS
SELECT * FROM (VALUES
 ('Bengaluru', DATE '2026-06-01', 'early'), ('Hyderabad', DATE '2026-06-01', 'early'),
 ('Pune',      DATE '2026-06-01', 'early'), ('Chennai',   DATE '2026-06-01', 'early'),
 ('Mumbai',    DATE '2026-07-27', 'late'),  ('Delhi',     DATE '2026-07-27', 'late'),
 ('Kolkata',   DATE '2026-07-27', 'late'),  ('Ahmedabad', DATE '2026-07-27', 'late'),
 ('Jaipur',    DATE '2026-07-27', 'late')
) t(city, boost_launch_date, launch_cohort)""")

con.execute("""
CREATE OR REPLACE TABLE dim_date AS
SELECT CAST(d AS DATE) AS date,
       CAST(FLOOR(date_diff('day', DATE '2026-04-06', CAST(d AS DATE)) / 7.0) + 1 AS INTEGER) AS week_num,
       DATE '2026-04-06' + 7 * CAST(FLOOR(date_diff('day', DATE '2026-04-06', CAST(d AS DATE)) / 7.0) AS INTEGER) AS week_start,
       strftime(CAST(d AS DATE), '%Y-%m') AS year_month,
       dayname(CAST(d AS DATE)) AS day_name
FROM generate_series(DATE '2026-04-06', DATE '2026-10-04', INTERVAL 1 DAY) AS t(d)""")

con.execute("""
CREATE OR REPLACE TABLE dim_restaurant AS
SELECT r.restaurant_id, r.name, r.city, r.cuisine, r.rating, r.avg_item_price, r.onboarded_at,
       c.campaign_id IS NOT NULL AS is_advertiser,
       c.start_date AS campaign_start_date
FROM stg_restaurants r LEFT JOIN stg_campaigns c ON c.restaurant_id = r.restaurant_id""")

con.execute("""
CREATE OR REPLACE TABLE dim_campaign AS
SELECT m.campaign_id, m.restaurant_id, r.city, m.start_date, m.end_date,
       m.cpc_bid_inr, m.daily_budget_inr, m.objective
FROM stg_campaigns m JOIN stg_restaurants r ON r.restaurant_id = m.restaurant_id""")

con.execute("""
CREATE OR REPLACE TABLE dim_city_calendar AS
SELECT city, date, rain_mm, is_festival, festival_name FROM stg_calendar""")

# ---------------- Facts ----------------
con.execute("""
CREATE OR REPLACE TABLE fct_orders AS
SELECT order_id, restaurant_id, customer_id, city, order_ts, order_date, week_num,
       platform, app_version, payment_method,
       items_value_inr, delivery_fee_inr, discount_inr, status,
       status = 'delivered' AS is_delivered,
       CASE WHEN status = 'delivered' THEN items_value_inr ELSE 0 END AS gmv_inr,
       CASE WHEN status = 'delivered' THEN items_value_inr - discount_inr ELSE 0 END AS gmv_net_of_discount_inr
FROM stg_orders""")

con.execute("""
CREATE OR REPLACE TABLE fct_clicks AS
SELECT c.click_id, c.restaurant_id, c.customer_id, c.click_ts, c.click_date, c.week_num,
       c.campaign_id, r.city, c.platform, c.cost_inr
FROM stg_clicks c JOIN stg_restaurants r ON r.restaurant_id = c.restaurant_id""")

con.execute("""
CREATE OR REPLACE TABLE fct_impressions AS
SELECT i.campaign_id, i.date AS date,
       CAST(FLOOR(date_diff('day', DATE '2026-04-06', i.date) / 7.0) + 1 AS INTEGER) AS week_num,
       m.restaurant_id, r.city, i.impressions, i.viewable_impressions
FROM stg_impressions i
JOIN stg_campaigns m ON m.campaign_id = i.campaign_id
JOIN stg_restaurants r ON r.restaurant_id = m.restaurant_id""")

con.execute("""
CREATE OR REPLACE TABLE fct_sessions AS
SELECT city, date, week_num, platform, app_version, sessions FROM stg_sessions""")

# one row per order that followed a click by the same customer at the same restaurant within 24h
con.execute("""
CREATE OR REPLACE TABLE fct_attributed_orders AS
SELECT order_id, arg_min(click_id, gap_hrs) AS click_id, MIN(gap_hrs) AS gap_hrs
FROM click_order_pairs WHERE gap_hrs <= 24 GROUP BY order_id""")

# ---------------- dbt-style tests ----------------
tally = {"PASS": 0, "WARN": 0, "FAIL": 0}

def check(name, sql, warn=False):
    bad = con.execute(sql).fetchone()[0]
    s = "PASS" if bad == 0 else ("WARN" if warn else "FAIL")
    tally[s] += 1
    print(f"{s:4s} | {name} | bad rows: {bad}")

def unique(t, expr):
    check(f"unique {t}.{expr}", f"SELECT COUNT(*) - COUNT(DISTINCT {expr}) FROM {t}")

def not_null(t, c, warn=False):
    check(f"not_null {t}.{c}", f"SELECT COUNT(*) FROM {t} WHERE {c} IS NULL", warn)

def rel(t, c, pt, pc):
    check(f"relationships {t}.{c} -> {pt}.{pc}",
          f"SELECT COUNT(*) FROM {t} x LEFT JOIN {pt} p ON x.{c} = p.{pc} "
          f"WHERE x.{c} IS NOT NULL AND p.{pc} IS NULL")

def accepted(t, c, vals):
    lst = ",".join(f"'{v}'" for v in vals)
    check(f"accepted_values {t}.{c}", f"SELECT COUNT(*) FROM {t} WHERE {c} NOT IN ({lst})")

print("\n--- unique ---")
unique("dim_city", "city"); unique("dim_date", "date")
unique("dim_restaurant", "restaurant_id"); unique("dim_campaign", "campaign_id")
unique("dim_city_calendar", "city || '|' || CAST(date AS VARCHAR)")
unique("fct_orders", "order_id"); unique("fct_clicks", "click_id")
unique("fct_impressions", "campaign_id || '|' || CAST(date AS VARCHAR)")
unique("fct_sessions", "city || '|' || CAST(date AS VARCHAR) || '|' || platform || '|' || app_version")
unique("fct_attributed_orders", "order_id")

print("\n--- not_null ---")
for t, c in [("fct_orders", "order_id"), ("fct_orders", "restaurant_id"), ("fct_orders", "city"),
             ("fct_orders", "order_date"), ("fct_orders", "status"), ("fct_orders", "items_value_inr"),
             ("fct_clicks", "click_id"), ("fct_clicks", "campaign_id"), ("fct_clicks", "cost_inr"),
             ("dim_restaurant", "city"), ("dim_campaign", "restaurant_id")]:
    not_null(t, c)
not_null("fct_orders", "customer_id", warn=True)   # known: 397 missing

print("\n--- relationships ---")
for args in [("fct_orders", "restaurant_id", "dim_restaurant", "restaurant_id"),
             ("fct_orders", "city", "dim_city", "city"),
             ("fct_orders", "order_date", "dim_date", "date"),
             ("fct_clicks", "restaurant_id", "dim_restaurant", "restaurant_id"),
             ("fct_clicks", "campaign_id", "dim_campaign", "campaign_id"),
             ("fct_clicks", "click_date", "dim_date", "date"),
             ("fct_impressions", "campaign_id", "dim_campaign", "campaign_id"),
             ("fct_impressions", "date", "dim_date", "date"),
             ("fct_sessions", "city", "dim_city", "city"),
             ("fct_sessions", "date", "dim_date", "date"),
             ("dim_restaurant", "city", "dim_city", "city"),
             ("dim_campaign", "restaurant_id", "dim_restaurant", "restaurant_id"),
             ("dim_city_calendar", "city", "dim_city", "city"),
             ("fct_attributed_orders", "order_id", "fct_orders", "order_id"),
             ("fct_attributed_orders", "click_id", "fct_clicks", "click_id")]:
    rel(*args)

print("\n--- accepted values ---")
accepted("fct_orders", "status", ["delivered", "cancelled", "payment_failed"])
accepted("fct_orders", "platform", ["android", "ios", "web"])
accepted("fct_orders", "payment_method", ["UPI", "card", "COD", "wallet"])

print("\n--- business reconciliation (must match answers already derived) ---")
check("total GMV = 440,228,493", "SELECT CASE WHEN ABS(SUM(gmv_inr) - 440228493) <= 1 THEN 0 ELSE 1 END FROM fct_orders")
check("total spend = 7,774,394.02", "SELECT CASE WHEN ABS(SUM(cost_inr) - 7774394.02) <= 0.05 THEN 0 ELSE 1 END FROM fct_clicks")
check("order rows = 811,935", "SELECT CASE WHEN COUNT(*) = 811935 THEN 0 ELSE 1 END FROM fct_orders")
check("click rows = 804,876", "SELECT CASE WHEN COUNT(*) = 804876 THEN 0 ELSE 1 END FROM fct_clicks")
check("attributed orders (24h) = 42,176", "SELECT CASE WHEN COUNT(*) = 42176 THEN 0 ELSE 1 END FROM fct_attributed_orders")
check("viewable <= served impressions", "SELECT COUNT(*) FROM fct_impressions WHERE viewable_impressions > impressions")

print("\n--- known data issues (warnings, documented not hidden) ---")
check("clicks dated before campaign start (368 known)",
      "SELECT COUNT(*) FROM fct_clicks c JOIN dim_campaign m USING (campaign_id) WHERE c.click_date < m.start_date", warn=True)
check("impression rows before campaign start (271 known)",
      "SELECT COUNT(*) FROM fct_impressions i JOIN dim_campaign m USING (campaign_id) WHERE i.date < m.start_date", warn=True)

print(f"\nSUMMARY: {tally['PASS']} passed, {tally['WARN']} warnings, {tally['FAIL']} failed")
con.close()