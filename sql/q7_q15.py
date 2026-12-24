import duckdb

con = duckdb.connect("data/tomato.duckdb", read_only=True)

def run(title, sql):
    print("=" * 70); print(title)
    print(con.execute(sql).df().to_string(index=False))

run("Q7 CTR by city (served impressions)", """
WITH cl AS (SELECT r.city, COUNT(*) clicks FROM stg_clicks c
            JOIN stg_restaurants r USING (restaurant_id) GROUP BY 1),
     im AS (SELECT r.city, SUM(i.impressions) imps, SUM(i.viewable_impressions) viewable
            FROM stg_impressions i JOIN stg_campaigns m USING (campaign_id)
            JOIN stg_restaurants r USING (restaurant_id) GROUP BY 1)
SELECT cl.city, cl.clicks, im.imps,
       ROUND(cl.clicks / im.imps, 5) ctr_served,
       ROUND(cl.clicks / im.viewable, 5) ctr_viewable
FROM cl JOIN im USING (city) ORDER BY ctr_served DESC""")

run("Q8 click-to-order conversion by cuisine (24h)", """
SELECT r.cuisine, COUNT(*) clicks,
       COUNT(DISTINCT p.click_id) converted,
       ROUND(COUNT(DISTINCT p.click_id) / COUNT(*), 5) conv_rate
FROM stg_clicks c
JOIN stg_restaurants r USING (restaurant_id)
LEFT JOIN click_order_pairs p ON p.click_id = c.click_id AND p.gap_hrs <= 24
GROUP BY 1 ORDER BY conv_rate DESC""")

run("Q9a AOV after city launch: advertisers vs non-advertisers (delivered)", """
WITH launch AS (
  SELECT * FROM (VALUES ('Bengaluru',DATE '2026-06-01'),('Hyderabad',DATE '2026-06-01'),
    ('Pune',DATE '2026-06-01'),('Chennai',DATE '2026-06-01'),
    ('Mumbai',DATE '2026-07-27'),('Delhi',DATE '2026-07-27'),('Kolkata',DATE '2026-07-27'),
    ('Ahmedabad',DATE '2026-07-27'),('Jaipur',DATE '2026-07-27')) t(city, launch_date))
SELECT CASE WHEN m.restaurant_id IS NULL THEN 'never ran Boost' ELSE 'ran Boost' END grp,
       COUNT(*) orders, ROUND(AVG(o.items_value_inr),2) aov
FROM stg_orders o JOIN launch l USING (city)
LEFT JOIN (SELECT DISTINCT restaurant_id FROM stg_campaigns) m USING (restaurant_id)
WHERE o.status='delivered' AND o.order_date >= l.launch_date
GROUP BY 1""")

run("Q9b AOV of advertisers: before vs after their own campaign start", """
SELECT CASE WHEN o.order_date >= m.start_date THEN 'after campaign start' ELSE 'before campaign start' END per,
       COUNT(*) orders, ROUND(AVG(o.items_value_inr),2) aov
FROM stg_orders o JOIN stg_campaigns m USING (restaurant_id)
WHERE o.status='delivered' GROUP BY 1""")

run("Q10 Kolkata weekly GMV (delivered), lowest week and drop", """
WITH w AS (SELECT week_num, SUM(items_value_inr) gmv FROM stg_orders
           WHERE city='Kolkata' AND status='delivered' GROUP BY 1)
SELECT week_num, ROUND(gmv,0) gmv,
       ROUND(gmv - LAG(gmv) OVER (ORDER BY week_num),0) change_vs_prev,
       ROUND(gmv / LAG(gmv) OVER (ORDER BY week_num) - 1, 4) pct_change
FROM w ORDER BY gmv ASC LIMIT 5""")

run("Q11 order status shares (all attempts)", """
SELECT COUNT(*) attempts,
       ROUND(COUNT(*) FILTER (WHERE status='cancelled') / COUNT(*), 5) cancelled_share,
       ROUND(COUNT(*) FILTER (WHERE status='payment_failed') / COUNT(*), 5) payment_failed_share
FROM stg_orders""")

run("Q12 restaurant with the highest Boost spend", """
SELECT c.restaurant_id, r.name, r.city, ROUND(SUM(c.cost_inr),2) spend, COUNT(*) clicks
FROM stg_clicks c JOIN stg_restaurants r USING (restaurant_id)
GROUP BY 1,2,3 ORDER BY spend DESC LIMIT 3""")

for k in (41, 42):
    run(f"Q13 share of spend from top {k} advertisers", f"""
    WITH s AS (SELECT restaurant_id, SUM(cost_inr) spend FROM stg_clicks GROUP BY 1),
         r AS (SELECT spend, ROW_NUMBER() OVER (ORDER BY spend DESC) rk FROM s)
    SELECT COUNT(*) FILTER (WHERE rk <= {k}) advertisers_in_top,
           ROUND(SUM(spend) FILTER (WHERE rk <= {k}) / SUM(spend), 4) share FROM r""")

run("Q14 all-India GMV week 21 vs week 20 (delivered)", """
WITH w AS (SELECT week_num, SUM(items_value_inr) gmv FROM stg_orders
           WHERE status='delivered' AND week_num IN (20,21) GROUP BY 1)
SELECT MAX(gmv) FILTER (WHERE week_num=20) wk20, MAX(gmv) FILTER (WHERE week_num=21) wk21,
       ROUND(MAX(gmv) FILTER (WHERE week_num=21) - MAX(gmv) FILTER (WHERE week_num=20),0) change,
       ROUND(MAX(gmv) FILTER (WHERE week_num=21) / MAX(gmv) FILTER (WHERE week_num=20) - 1, 4) pct_change
FROM w""")

run("Q15 customers who clicked then ordered from that restaurant, any later order (delivered)", """
WITH fc AS (SELECT customer_id, restaurant_id, MIN(click_ts) first_click
            FROM stg_clicks WHERE customer_id IS NOT NULL GROUP BY 1,2)
SELECT COUNT(DISTINCT fc.customer_id) customers
FROM fc JOIN stg_orders o
  ON o.customer_id = fc.customer_id AND o.restaurant_id = fc.restaurant_id
 AND o.status='delivered' AND o.order_ts >= fc.first_click""")