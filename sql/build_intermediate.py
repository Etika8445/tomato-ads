import duckdb

con = duckdb.connect("data/tomato.duckdb")
con.execute("SET memory_limit='2GB'")
con.execute("SET threads=2")
con.execute("SET temp_directory='data/tmp'")

# Every (click, delivered order) pair: same customer, same restaurant, order within 7 days AFTER the click.
# The table keeps up to 7 days so we can compare windows. The 24h headline window is applied downstream
# (fct_attributed_orders, sem_* tables, answers_q1_q15.py) with: WHERE gap_hrs <= 24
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

checks = [
    ("pairs (click, order) within 7 days", "SELECT COUNT(*) FROM click_order_pairs", 52099),
    ("distinct orders attributed within 24h", "SELECT COUNT(DISTINCT order_id) FROM click_order_pairs WHERE gap_hrs <= 24", 42176),
    ("distinct converted clicks within 24h", "SELECT COUNT(DISTINCT click_id) FROM click_order_pairs WHERE gap_hrs <= 24", 42243),
    ("pairs with a negative gap (expect 0)", "SELECT COUNT(*) FROM click_order_pairs WHERE gap_hrs < 0", 0),
]
for name, sql, expected in checks:
    got = con.execute(sql).fetchone()[0]
    print(f"{'OK      ' if got == expected else 'MISMATCH'} | {name}: {got:,} (expected {expected:,})")

con.close()