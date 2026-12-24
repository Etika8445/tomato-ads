import duckdb

con = duckdb.connect("data/tomato.duckdb", read_only=True)

def run(title, sql):
    print("=" * 70)
    print(title)
    print(con.execute(sql).df().to_string(index=False))

run("Q1 total GMV (delivered)", """
SELECT ROUND(SUM(items_value_inr),0) gmv_items,
       ROUND(SUM(items_value_inr - discount_inr),0) gmv_net_of_discount,
       ROUND(SUM(items_value_inr - discount_inr + delivery_fee_inr),0) gmv_customer_paid,
       COUNT(*) delivered_orders
FROM stg_orders WHERE status = 'delivered'""")

run("Q2 restaurants that ran Boost", """
SELECT (SELECT COUNT(DISTINCT restaurant_id) FROM stg_campaigns) with_campaign,
       (SELECT COUNT(DISTINCT restaurant_id) FROM stg_clicks) with_clicks""")

run("Q3 overall CTR", """
SELECT (SELECT COUNT(*) FROM stg_clicks) clicks,
       SUM(impressions) served, SUM(viewable_impressions) viewable,
       ROUND((SELECT COUNT(*) FROM stg_clicks) / SUM(impressions), 5) ctr_served,
       ROUND((SELECT COUNT(*) FROM stg_clicks) / SUM(viewable_impressions), 5) ctr_viewable
FROM stg_impressions""")

for label, hrs in [("24h (headline)", 24), ("3 days", 72), ("7 days", 168)]:
    run(f"Q4 share of clicks leading to a delivered order, window {label}", f"""
    SELECT COUNT(*) clicks,
           COUNT(*) FILTER (WHERE EXISTS (
               SELECT 1 FROM stg_orders o
               WHERE o.customer_id = c.customer_id
                 AND o.restaurant_id = c.restaurant_id
                 AND o.status = 'delivered'
                 AND o.order_ts >= c.click_ts
                 AND o.order_ts <= c.click_ts + INTERVAL '{hrs} hours')) converted
    FROM stg_clicks c""")

run("Q5 total ad spend", """
SELECT ROUND(SUM(cost_inr),2) spend_inr, COUNT(*) clicks FROM stg_clicks""")