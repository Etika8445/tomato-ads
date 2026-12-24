import duckdb

con = duckdb.connect("data/tomato.duckdb")

con.execute("""
CREATE OR REPLACE TABLE stg_restaurants AS
SELECT restaurant_id, name, city, cuisine, rating, avg_item_price, onboarded_at
FROM raw_restaurants
""")

con.execute("""
CREATE OR REPLACE TABLE stg_orders AS
SELECT order_id, restaurant_id, customer_id, city, order_ts,
       CAST(order_ts AS DATE) AS order_date,
       CAST(FLOOR(date_diff('day', DATE '2026-04-06', CAST(order_ts AS DATE)) / 7.0) + 1 AS INTEGER) AS week_num,
       platform, app_version, payment_method,
       items_value_inr, delivery_fee_inr, discount_inr, status
FROM (
    SELECT o.order_id, o.restaurant_id, o.customer_id,
           r.city AS city,                      -- canonical city from restaurants
           o.order_ts, o.platform, o.app_version, o.payment_method,
           o.items_value_inr, o.delivery_fee_inr, o.discount_inr, o.status,
           ROW_NUMBER() OVER (
               PARTITION BY o.order_id
               ORDER BY (o.customer_id IS NULL), o.order_ts
           ) AS rn
    FROM raw_orders o
    JOIN raw_restaurants r USING (restaurant_id)
)
WHERE rn = 1
""")

con.execute("""
CREATE OR REPLACE TABLE stg_clicks AS
SELECT c.click_id, c.restaurant_id, c.customer_id, c.click_ts,
       CAST(c.click_ts AS DATE) AS click_date,
       CAST(FLOOR(date_diff('day', DATE '2026-04-06', CAST(c.click_ts AS DATE)) / 7.0) + 1 AS INTEGER) AS week_num,
       c.campaign_id, c.cost_inr, c.platform
FROM raw_ad_clicks c
""")

con.execute("""
CREATE OR REPLACE TABLE stg_campaigns AS
SELECT * FROM raw_campaigns
""")

con.execute("""
CREATE OR REPLACE TABLE stg_impressions AS
SELECT * FROM raw_ad_impressions
""")

con.execute("""
CREATE OR REPLACE TABLE stg_sessions AS
SELECT s.*,
       CAST(FLOOR(date_diff('day', DATE '2026-04-06', s.date) / 7.0) + 1 AS INTEGER) AS week_num
FROM raw_sessions s
""")

con.execute("""
CREATE OR REPLACE TABLE stg_calendar AS
SELECT * FROM raw_calendar
""")

# Validation
checks = {
  "stg_orders rows (expect 811,935)": "SELECT COUNT(*) FROM stg_orders",
  "distinct order_id (should equal rows)": "SELECT COUNT(DISTINCT order_id) FROM stg_orders",
  "cities in stg_orders (expect 9)": "SELECT COUNT(DISTINCT city) FROM stg_orders",
  "orders with null customer_id": "SELECT COUNT(*) FROM stg_orders WHERE customer_id IS NULL",
  "android 7.4.x orders (expect 1,750)": "SELECT COUNT(*) FROM stg_orders WHERE app_version LIKE '7.4%'",
  "min / max week_num": "SELECT MIN(week_num), MAX(week_num) FROM stg_orders",
  "stg_clicks rows (expect 804,876)": "SELECT COUNT(*) FROM stg_clicks",
}
for name, sql in checks.items():
    print(name, "->", con.execute(sql).fetchall())

con.close()