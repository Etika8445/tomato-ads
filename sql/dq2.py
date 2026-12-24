import duckdb

con = duckdb.connect("data/tomato.duckdb", read_only=True)

checks = {
 "1. order dupes: exact copies or conflicting?":
   """SELECT (SELECT COUNT(*) FROM raw_orders) total_rows,
             (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM raw_orders)) distinct_full_rows,
             (SELECT COUNT(DISTINCT order_id) FROM raw_orders) distinct_ids""",
 "2. order dupes: example conflicts (same id, different status/value)":
   """SELECT order_id, COUNT(*) n, COUNT(DISTINCT status) statuses,
             COUNT(DISTINCT items_value_inr) values_, COUNT(DISTINCT order_ts) times
      FROM raw_orders GROUP BY 1 HAVING COUNT(*) > 1
      ORDER BY statuses DESC, values_ DESC LIMIT 10""",
 "3. dupes by month (is it clustered?)":
   """SELECT strftime(order_ts, '%Y-%m') month, COUNT(*) - COUNT(DISTINCT order_id) dupes
      FROM raw_orders GROUP BY 1 ORDER BY 1""",
 "4. null customer_id by status":
   "SELECT status, COUNT(*) FROM raw_orders WHERE customer_id IS NULL GROUP BY 1",
 "5. clicks outside campaign dates: before start or after end":
   """SELECT CASE WHEN CAST(c.click_ts AS DATE) < m.start_date THEN 'before_start' ELSE 'after_end' END kind,
             COUNT(*) n, ROUND(SUM(c.cost_inr),0) cost,
             MIN(date_diff('day', CAST(c.click_ts AS DATE), m.start_date)) min_gap_days,
             MAX(date_diff('day', CAST(c.click_ts AS DATE), m.start_date)) max_gap_days
      FROM raw_ad_clicks c JOIN raw_campaigns m USING (campaign_id)
      WHERE CAST(c.click_ts AS DATE) NOT BETWEEN m.start_date AND m.end_date GROUP BY 1""",
 "6. impressions outside campaign dates":
   """SELECT CASE WHEN i.date < m.start_date THEN 'before_start' ELSE 'after_end' END kind,
             COUNT(*) n, SUM(i.impressions) imps
      FROM raw_ad_impressions i JOIN raw_campaigns m USING (campaign_id)
      WHERE i.date NOT BETWEEN m.start_date AND m.end_date GROUP BY 1""",
 "7. CTR sanity: totals":
   """SELECT (SELECT SUM(impressions) FROM raw_ad_impressions) impressions,
             (SELECT SUM(viewable_impressions) FROM raw_ad_impressions) viewable,
             (SELECT COUNT(*) FROM raw_ad_clicks) clicks,
             (SELECT SUM(cost_inr) FROM raw_ad_clicks) spend""",
 "8. click-to-order gap in hours (same customer + restaurant, order after click)":
   """WITH o AS (SELECT DISTINCT order_id, customer_id, restaurant_id, order_ts FROM raw_orders WHERE customer_id IS NOT NULL),
           j AS (SELECT o.order_id, MIN(date_diff('minute', c.click_ts, o.order_ts)) / 60.0 hrs
                 FROM o JOIN raw_ad_clicks c
                   ON c.customer_id = o.customer_id AND c.restaurant_id = o.restaurant_id
                  AND o.order_ts >= c.click_ts
                 GROUP BY 1)
      SELECT CASE WHEN hrs <= 1 THEN 'a: <=1h' WHEN hrs <= 24 THEN 'b: 1-24h'
                  WHEN hrs <= 72 THEN 'c: 1-3d' WHEN hrs <= 168 THEN 'd: 3-7d'
                  ELSE 'e: >7d' END bucket, COUNT(*) orders
      FROM j GROUP BY 1 ORDER BY 1""",
 "9. android 7.4.x: first and last order date and city":
   """SELECT app_version, city, MIN(CAST(order_ts AS DATE)) first_day, MAX(CAST(order_ts AS DATE)) last_day, COUNT(*) n
      FROM raw_orders WHERE app_version LIKE '7.4%' GROUP BY 1,2 ORDER BY 1,2""",
}

for name, sql in checks.items():
    print("=" * 70)
    print(name)
    try:
        print(con.execute(sql).df().to_string(index=False))
    except Exception as e:
        print("ERROR:", e)