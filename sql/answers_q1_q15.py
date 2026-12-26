import duckdb

con = duckdb.connect("data/tomato.duckdb", read_only=True)

def run(title, sql):
    print("=" * 70)
    print(title)
    print(con.execute(sql).df().to_string(index=False))

LAUNCH = """(VALUES ('Bengaluru',DATE '2026-06-01'),('Hyderabad',DATE '2026-06-01'),
    ('Pune',DATE '2026-06-01'),('Chennai',DATE '2026-06-01'),
    ('Mumbai',DATE '2026-07-27'),('Delhi',DATE '2026-07-27'),('Kolkata',DATE '2026-07-27'),
    ('Ahmedabad',DATE '2026-07-27'),('Jaipur',DATE '2026-07-27')) AS t(city, launch_date)"""

run("Q1 total GMV (delivered orders, items value)", """
SELECT ROUND(SUM(items_value_inr),0) AS gmv_items,
       ROUND(SUM(items_value_inr - discount_inr),0) AS gmv_net_of_discount,
       ROUND(SUM(items_value_inr - discount_inr + delivery_fee_inr),0) AS gmv_customer_paid,
       COUNT(*) AS delivered_orders
FROM stg_orders WHERE status = 'delivered'""")

run("Q2 restaurants that ran Boost at least once", """
SELECT (SELECT COUNT(DISTINCT restaurant_id) FROM stg_campaigns) AS with_campaign,
       (SELECT COUNT(DISTINCT restaurant_id) FROM stg_clicks) AS with_clicks""")

run("Q3 overall CTR", """
SELECT (SELECT COUNT(*) FROM stg_clicks) AS clicks,
       SUM(impressions) AS served, SUM(viewable_impressions) AS viewable,
       ROUND((SELECT COUNT(*) FROM stg_clicks) / SUM(impressions), 5) AS ctr_served,
       ROUND((SELECT COUNT(*) FROM stg_clicks) / SUM(viewable_impressions), 5) AS ctr_viewable
FROM stg_impressions""")

for label, h in [("24h (headline)", 24), ("3 days", 72), ("7 days", 168)]:
    run(f"Q4 share of clicks that led to a delivered order, window {label}", f"""
    SELECT (SELECT COUNT(*) FROM stg_clicks) AS clicks,
           COUNT(DISTINCT click_id) AS converted,
           ROUND(COUNT(DISTINCT click_id) / (SELECT COUNT(*) FROM stg_clicks), 5) AS share
    FROM click_order_pairs WHERE gap_hrs <= {h}""")

run("Q5 total ad spend", """
SELECT ROUND(SUM(cost_inr),2) AS spend_inr, COUNT(*) AS clicks FROM stg_clicks""")

for label, h in [("24h (headline)", 24), ("3 days", 72), ("7 days", 168)]:
    run(f"Q6 ROAS the way sales measures it (each order counted once), window {label}", f"""
    WITH a AS (SELECT DISTINCT order_id, items_value_inr FROM click_order_pairs WHERE gap_hrs <= {h}),
         s AS (SELECT SUM(cost_inr) AS spend FROM stg_clicks)
    SELECT COUNT(*) AS attributed_orders,
           ROUND(SUM(items_value_inr),0) AS attributed_revenue,
           ROUND((SELECT spend FROM s),0) AS spend,
           ROUND(SUM(items_value_inr) / (SELECT spend FROM s), 3) AS roas
    FROM a""")

run("Q7 city with the highest CTR (served impressions)", """
WITH cl AS (SELECT r.city, COUNT(*) AS clicks FROM stg_clicks c
            JOIN stg_restaurants r USING (restaurant_id) GROUP BY 1),
     im AS (SELECT r.city, SUM(i.impressions) AS imps, SUM(i.viewable_impressions) AS viewable
            FROM stg_impressions i JOIN stg_campaigns m USING (campaign_id)
            JOIN stg_restaurants r USING (restaurant_id) GROUP BY 1)
SELECT cl.city, cl.clicks, im.imps,
       ROUND(cl.clicks / im.imps, 5) AS ctr_served,
       ROUND(cl.clicks / im.viewable, 5) AS ctr_viewable
FROM cl JOIN im USING (city) ORDER BY ctr_served DESC""")

run("Q8 cuisine that converts clicks to orders best (24h)", """
SELECT r.cuisine, COUNT(*) AS clicks, COUNT(DISTINCT p.click_id) AS converted,
       ROUND(COUNT(DISTINCT p.click_id) / COUNT(*), 5) AS conv_rate
FROM stg_clicks c
JOIN stg_restaurants r USING (restaurant_id)
LEFT JOIN click_order_pairs p ON p.click_id = c.click_id AND p.gap_hrs <= 24
GROUP BY 1 ORDER BY conv_rate DESC""")

run("Q9a AOV after city launch: restaurants that ran Boost vs never did (delivered)", f"""
WITH launch AS (SELECT * FROM {LAUNCH})
SELECT CASE WHEN m.restaurant_id IS NULL THEN 'never ran Boost' ELSE 'ran Boost' END AS grp,
       COUNT(*) AS orders, ROUND(AVG(o.items_value_inr),2) AS aov
FROM stg_orders o JOIN launch l USING (city)
LEFT JOIN (SELECT DISTINCT restaurant_id FROM stg_campaigns) m USING (restaurant_id)
WHERE o.status = 'delivered' AND o.order_date >= l.launch_date
GROUP BY 1""")

run("Q9b AOV of advertisers: before vs after their own campaign start", """
SELECT CASE WHEN o.order_date >= m.start_date THEN 'after campaign start' ELSE 'before campaign start' END AS period,
       COUNT(*) AS orders, ROUND(AVG(o.items_value_inr),2) AS aov
FROM stg_orders o JOIN stg_campaigns m USING (restaurant_id)
WHERE o.status = 'delivered' GROUP BY 1""")

run("Q10 Kolkata: lowest GMV week and its fall", """
WITH w AS (SELECT week_num, SUM(items_value_inr) AS gmv FROM stg_orders
           WHERE city = 'Kolkata' AND status = 'delivered' GROUP BY 1)
SELECT week_num, ROUND(gmv,0) AS gmv,
       ROUND(gmv - LAG(gmv) OVER (ORDER BY week_num),0) AS change_vs_prev,
       ROUND(gmv / LAG(gmv) OVER (ORDER BY week_num) - 1, 4) AS pct_change
FROM w ORDER BY gmv ASC LIMIT 5""")

run("Q11 order status shares (all deduplicated attempts)", """
SELECT COUNT(*) AS attempts,
       ROUND(COUNT(*) FILTER (WHERE status = 'cancelled') / COUNT(*), 5) AS cancelled_share,
       ROUND(COUNT(*) FILTER (WHERE status = 'payment_failed') / COUNT(*), 5) AS payment_failed_share
FROM stg_orders""")

run("Q12 restaurant with the highest Boost spend", """
SELECT c.restaurant_id, r.name, r.city, ROUND(SUM(c.cost_inr),2) AS spend, COUNT(*) AS clicks
FROM stg_clicks c JOIN stg_restaurants r USING (restaurant_id)
GROUP BY 1,2,3 ORDER BY spend DESC LIMIT 3""")

for k in (41, 42):
    run(f"Q13 share of ad spend from the top {k} advertisers (10% of 411 = 41.1)", f"""
    WITH s AS (SELECT restaurant_id, SUM(cost_inr) AS spend FROM stg_clicks GROUP BY 1),
         r AS (SELECT spend, ROW_NUMBER() OVER (ORDER BY spend DESC) AS rk FROM s)
    SELECT COUNT(*) FILTER (WHERE rk <= {k}) AS advertisers_in_top,
           ROUND(SUM(spend) FILTER (WHERE rk <= {k}) / SUM(spend), 4) AS share FROM r""")

run("Q14 all-India GMV, week 21 vs week 20 (delivered)", """
WITH w AS (SELECT week_num, SUM(items_value_inr) AS gmv FROM stg_orders
           WHERE status = 'delivered' AND week_num IN (20,21) GROUP BY 1)
SELECT MAX(gmv) FILTER (WHERE week_num = 20) AS wk20, MAX(gmv) FILTER (WHERE week_num = 21) AS wk21,
       ROUND(MAX(gmv) FILTER (WHERE week_num = 21) - MAX(gmv) FILTER (WHERE week_num = 20),0) AS change,
       ROUND(MAX(gmv) FILTER (WHERE week_num = 21) / MAX(gmv) FILTER (WHERE week_num = 20) - 1, 4) AS pct_change
FROM w""")

run("Q15 (headline) distinct customers who clicked, then ordered from that restaurant: any later delivered order", """
WITH fc AS (SELECT customer_id, restaurant_id, MIN(click_ts) AS first_click
            FROM stg_clicks WHERE customer_id IS NOT NULL GROUP BY 1,2)
SELECT COUNT(DISTINCT fc.customer_id) AS customers
FROM fc JOIN stg_orders o
  ON o.customer_id = fc.customer_id AND o.restaurant_id = fc.restaurant_id
 AND o.status = 'delivered' AND o.order_ts >= fc.first_click""")

for label, h in [("within 24h", 24), ("within 7 days", 168)]:
    run(f"Q15 (stricter versions) distinct customers, order {label} after a click", f"""
    SELECT COUNT(DISTINCT customer_id) AS customers FROM click_order_pairs WHERE gap_hrs <= {h}""")

con.close()