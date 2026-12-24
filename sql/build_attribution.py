import duckdb

con = duckdb.connect("data/tomato.duckdb")
con.execute("SET memory_limit='2GB'")
con.execute("SET threads=2")
con.execute("SET temp_directory='data/tmp'")

# Every (click, delivered order) pair for the same customer + restaurant, order within 7 days after click
con.execute("""
CREATE OR REPLACE TABLE click_order_pairs AS
SELECT c.click_id, c.customer_id, c.restaurant_id, c.click_ts, c.cost_inr,
       o.order_id, o.order_ts, o.items_value_inr,
       date_diff('minute', c.click_ts, o.order_ts) / 60.0 AS gap_hrs
FROM stg_clicks c
JOIN stg_orders o
  ON o.customer_id = c.customer_id
 AND o.restaurant_id = c.restaurant_id
 AND o.status = 'delivered'
 AND o.order_ts >= c.click_ts
 AND o.order_ts <= c.click_ts + INTERVAL 7 DAY
""")
print("pairs:", con.execute("SELECT COUNT(*) FROM click_order_pairs").fetchone()[0])

def run(title, sql):
    print("=" * 70); print(title)
    print(con.execute(sql).df().to_string(index=False))

run("Q5 total ad spend",
    "SELECT ROUND(SUM(cost_inr),2) spend_inr, COUNT(*) clicks FROM stg_clicks")

for label, h in [("24h (headline)", 24), ("3 days", 72), ("7 days", 168)]:
    run(f"Q4 clicks that led to a delivered order, {label}", f"""
    SELECT (SELECT COUNT(*) FROM stg_clicks) clicks,
           COUNT(DISTINCT click_id) converted,
           ROUND(COUNT(DISTINCT click_id) / (SELECT COUNT(*) FROM stg_clicks), 5) share
    FROM click_order_pairs WHERE gap_hrs <= {h}""")

for label, h in [("24h (headline)", 24), ("3 days", 72), ("7 days", 168)]:
    run(f"Q6 sales-style ROAS (each order counted once), {label}", f"""
    WITH a AS (SELECT DISTINCT order_id, items_value_inr
               FROM click_order_pairs WHERE gap_hrs <= {h}),
         s AS (SELECT SUM(cost_inr) spend FROM stg_clicks)
    SELECT COUNT(*) attributed_orders,
           ROUND(SUM(items_value_inr),0) attributed_revenue,
           ROUND((SELECT spend FROM s),0) spend,
           ROUND(SUM(items_value_inr) / (SELECT spend FROM s), 3) roas
    FROM a""")

for label, h in [("24h", 24), ("7 days", 168)]:
    run(f"Q15 distinct customers who clicked then ordered from that restaurant, {label}", f"""
    SELECT COUNT(DISTINCT customer_id) customers
    FROM click_order_pairs WHERE gap_hrs <= {h}""")

con.close()