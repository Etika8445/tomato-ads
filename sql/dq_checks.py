import duckdb

con = duckdb.connect("data/tomato.duckdb", read_only=True)

SECTIONS = {

"A. ORDERS": {
 "A1 duplicate order_id rows":
   "SELECT COUNT(*) - COUNT(DISTINCT order_id) AS dupes FROM raw_orders",
 "A2 duplicates: exact copies or conflicting versions?":
   """SELECT (SELECT COUNT(*) FROM raw_orders) AS total_rows,
             (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM raw_orders)) AS distinct_full_rows,
             (SELECT COUNT(DISTINCT order_id) FROM raw_orders) AS distinct_ids""",
 "A3 the order_ids whose duplicate copies differ (expect 5 ids, 10 rows)":
   """SELECT * FROM raw_orders WHERE order_id IN (
        SELECT order_id FROM (SELECT DISTINCT * FROM raw_orders)
        GROUP BY 1 HAVING COUNT(*) > 1) ORDER BY order_id""",
 "A4 duplicates by month (clustered or spread out?)":
   """SELECT strftime(order_ts, '%Y-%m') AS mon, COUNT(*) - COUNT(DISTINCT order_id) AS dupes
      FROM raw_orders GROUP BY 1 ORDER BY 1""",
 "A5 status values":
   "SELECT status, COUNT(*) AS n FROM raw_orders GROUP BY 1 ORDER BY 2 DESC",
 "A6 NEW: status null or outside the allowed list (expect 0)":
   """SELECT COUNT(*) AS bad FROM raw_orders
      WHERE status IS NULL OR status NOT IN ('delivered','cancelled','payment_failed')""",
 "A7 city values (spelling aliases)":
   "SELECT city, COUNT(*) AS n FROM raw_orders GROUP BY 1 ORDER BY 1",
 "A8 order city differs from the restaurant's city":
   """SELECT COUNT(*) AS n FROM raw_orders o JOIN raw_restaurants r USING (restaurant_id)
      WHERE o.city <> r.city""",
 "A9 platform and app_version":
   "SELECT platform, app_version, COUNT(*) AS n FROM raw_orders GROUP BY 1,2 ORDER BY 1,2",
 "A10 payment_method":
   "SELECT payment_method, COUNT(*) AS n FROM raw_orders GROUP BY 1 ORDER BY 2 DESC",
 "A11 order date range":
   "SELECT MIN(order_ts) AS first_order, MAX(order_ts) AS last_order FROM raw_orders",
 "A12 NEW: nulls in every order column":
   """SELECT COUNT(*) - COUNT(order_id) AS order_id, COUNT(*) - COUNT(restaurant_id) AS restaurant_id,
             COUNT(*) - COUNT(customer_id) AS customer_id, COUNT(*) - COUNT(city) AS city,
             COUNT(*) - COUNT(order_ts) AS order_ts, COUNT(*) - COUNT(platform) AS platform,
             COUNT(*) - COUNT(app_version) AS app_version, COUNT(*) - COUNT(payment_method) AS payment_method,
             COUNT(*) - COUNT(items_value_inr) AS items_value, COUNT(*) - COUNT(delivery_fee_inr) AS delivery_fee,
             COUNT(*) - COUNT(discount_inr) AS discount, COUNT(*) - COUNT(status) AS status
      FROM raw_orders""",
 "A13 null customer_id by status":
   "SELECT status, COUNT(*) AS n FROM raw_orders WHERE customer_id IS NULL GROUP BY 1",
 "A14 value ranges (items_value <= 0, negative fee or discount, max, median)":
   """SELECT COUNT(*) FILTER (WHERE items_value_inr <= 0) AS items_le_0,
             COUNT(*) FILTER (WHERE delivery_fee_inr < 0) AS neg_fee,
             COUNT(*) FILTER (WHERE discount_inr < 0) AS neg_discount,
             MAX(items_value_inr) AS max_val, MEDIAN(items_value_inr) AS median_val FROM raw_orders""",
 "A15 discount greater than items value (expect 0)":
   "SELECT COUNT(*) AS n FROM raw_orders WHERE discount_inr > items_value_inr",
 "A16 orders whose restaurant is missing from restaurants (expect 0)":
   """SELECT COUNT(*) AS n FROM raw_orders o LEFT JOIN raw_restaurants r USING (restaurant_id)
      WHERE r.restaurant_id IS NULL""",
},

"B. CLICKS": {
 "B1 duplicate click_id":
   "SELECT COUNT(*) - COUNT(DISTINCT click_id) AS dupes FROM raw_ad_clicks",
 "B2 NEW: nulls in click columns":
   """SELECT COUNT(*) - COUNT(customer_id) AS customer_id, COUNT(*) - COUNT(restaurant_id) AS restaurant_id,
             COUNT(*) - COUNT(campaign_id) AS campaign_id, COUNT(*) - COUNT(click_ts) AS click_ts,
             COUNT(*) - COUNT(cost_inr) AS cost_inr FROM raw_ad_clicks""",
 "B3 click campaign missing from campaigns (expect 0)":
   """SELECT COUNT(*) AS n FROM raw_ad_clicks c LEFT JOIN raw_campaigns m USING (campaign_id)
      WHERE m.campaign_id IS NULL""",
 "B4 click restaurant differs from the campaign's restaurant (expect 0)":
   """SELECT COUNT(*) AS n FROM raw_ad_clicks c JOIN raw_campaigns m USING (campaign_id)
      WHERE c.restaurant_id <> m.restaurant_id""",
 "B5 cost stats":
   """SELECT MIN(cost_inr) AS min_cost, MAX(cost_inr) AS max_cost, ROUND(AVG(cost_inr),3) AS avg_cost,
             COUNT(*) FILTER (WHERE cost_inr <= 0) AS le_0 FROM raw_ad_clicks""",
 "B6 click date range":
   "SELECT MIN(click_ts) AS first_click, MAX(click_ts) AS last_click FROM raw_ad_clicks",
 "B7 clicks outside their campaign dates":
   """SELECT CASE WHEN CAST(c.click_ts AS DATE) < m.start_date THEN 'before_start' ELSE 'after_end' END AS kind,
             COUNT(*) AS n, ROUND(SUM(c.cost_inr),0) AS cost,
             MIN(date_diff('day', CAST(c.click_ts AS DATE), m.start_date)) AS min_gap_days,
             MAX(date_diff('day', CAST(c.click_ts AS DATE), m.start_date)) AS max_gap_days
      FROM raw_ad_clicks c JOIN raw_campaigns m USING (campaign_id)
      WHERE CAST(c.click_ts AS DATE) NOT BETWEEN m.start_date AND m.end_date GROUP BY 1""",
},

"C. IMPRESSIONS": {
 "C1 viewable greater than served (expect 0)":
   "SELECT COUNT(*) AS n FROM raw_ad_impressions WHERE viewable_impressions > impressions",
 "C2 duplicate campaign-day rows":
   """SELECT COUNT(*) - COUNT(DISTINCT campaign_id || CAST(date AS VARCHAR)) AS dupes
      FROM raw_ad_impressions""",
 "C3 impression rows outside campaign dates":
   """SELECT CASE WHEN i.date < m.start_date THEN 'before_start' ELSE 'after_end' END AS kind,
             COUNT(*) AS n, SUM(i.impressions) AS imps
      FROM raw_ad_impressions i JOIN raw_campaigns m USING (campaign_id)
      WHERE i.date NOT BETWEEN m.start_date AND m.end_date GROUP BY 1""",
 "C4 totals for a CTR sanity check":
   """SELECT (SELECT SUM(impressions) FROM raw_ad_impressions) AS served,
             (SELECT SUM(viewable_impressions) FROM raw_ad_impressions) AS viewable,
             (SELECT COUNT(*) FROM raw_ad_clicks) AS clicks,
             (SELECT ROUND(SUM(cost_inr),2) FROM raw_ad_clicks) AS spend""",
},

"D. CAMPAIGNS AND RESTAURANTS": {
 "D1 campaigns ending before they start (expect 0)":
   "SELECT COUNT(*) AS n FROM raw_campaigns WHERE end_date < start_date",
 "D2 restaurants with more than one campaign (expect 0)":
   "SELECT COUNT(*) AS n FROM (SELECT restaurant_id FROM raw_campaigns GROUP BY 1 HAVING COUNT(*) > 1)",
 "D3 first campaign start by city (confirms the two launch dates)":
   """SELECT r.city, MIN(m.start_date) AS first_start FROM raw_campaigns m
      JOIN raw_restaurants r USING (restaurant_id) GROUP BY 1 ORDER BY 2""",
 "D4 NEW: restaurants: duplicate ids, nulls, rating range":
   """SELECT COUNT(*) - COUNT(DISTINCT restaurant_id) AS dup_ids,
             COUNT(*) - COUNT(city) AS null_city, COUNT(*) - COUNT(cuisine) AS null_cuisine,
             MIN(rating) AS min_rating, MAX(rating) AS max_rating FROM raw_restaurants""",
},

"E. SESSIONS AND CALENDAR": {
 "E1 sessions: date range and duplicate keys":
   """SELECT MIN(date) AS first_day, MAX(date) AS last_day,
             COUNT(*) - COUNT(DISTINCT city || CAST(date AS VARCHAR) || platform || app_version) AS dupes
      FROM raw_sessions""",
 "E2 calendar: cities, festival days, max rain":
   """SELECT COUNT(DISTINCT city) AS cities, COUNT(*) FILTER (WHERE is_festival) AS festival_days,
             MAX(rain_mm) AS max_rain FROM raw_calendar""",
},

"F. LEADS FOR LATER STEPS (context, not cleaning)": {
 "F1 click-to-order gap (decides the attribution window)":
   """WITH o AS (SELECT DISTINCT order_id, customer_id, restaurant_id, order_ts
                 FROM raw_orders WHERE customer_id IS NOT NULL),
           j AS (SELECT o.order_id, MIN(date_diff('minute', c.click_ts, o.order_ts)) / 60.0 AS hrs
                 FROM o JOIN raw_ad_clicks c
                   ON c.customer_id = o.customer_id AND c.restaurant_id = o.restaurant_id
                  AND o.order_ts >= c.click_ts
                 GROUP BY 1)
      SELECT CASE WHEN hrs <= 1 THEN 'a: <=1h' WHEN hrs <= 24 THEN 'b: 1-24h'
                  WHEN hrs <= 72 THEN 'c: 1-3d' WHEN hrs <= 168 THEN 'd: 3-7d'
                  ELSE 'e: >7d' END AS bucket, COUNT(*) AS orders
      FROM j GROUP BY 1 ORDER BY 1""",
 "F2 android 7.4.x: where and when it appears":
   """SELECT app_version, city, MIN(CAST(order_ts AS DATE)) AS first_day,
             MAX(CAST(order_ts AS DATE)) AS last_day, COUNT(*) AS n
      FROM raw_orders WHERE app_version LIKE '7.4%' GROUP BY 1,2 ORDER BY 1,2""",
 "F3 Kolkata android week 21: status mix by app version":
   """SELECT app_version, status, COUNT(*) AS n FROM raw_orders
      WHERE city IN ('Kolkata','Calcutta') AND platform = 'android'
        AND CAST(order_ts AS DATE) BETWEEN '2026-08-24' AND '2026-08-30'
      GROUP BY 1,2 ORDER BY 1,2""",
},
}

for section, checks in SECTIONS.items():
    print("\n" + "#" * 70)
    print(section)
    print("#" * 70)
    for name, sql in checks.items():
        print("=" * 70)
        print(name)
        try:
            print(con.execute(sql).df().to_string(index=False))
        except Exception as e:
            print("ERROR:", e)

# ---------- G. LOAD COMPLETENESS AND REMAINING COLUMN CHECKS ----------
print("\n" + "#" * 70)
print("G. LOAD COMPLETENESS (CSV data lines vs rows loaded)")
print("#" * 70)
import os
for t in ["calendar", "campaigns", "restaurants", "ad_impressions", "sessions", "ad_clicks", "orders"]:
    path = f"data/raw/{t}.csv"
    with open(path, "rb") as f:
        lines = sum(1 for _ in f) - 1          # minus the header line
    loaded = con.execute(f"SELECT COUNT(*) FROM raw_{t}").fetchone()[0]
    flag = "OK     " if lines == loaded else "DIFFERS"
    print(f"{flag} | {t}: {lines:,} data lines in CSV, {loaded:,} rows loaded, gap {lines - loaded:,}")

extra = {
 "G2 impressions: nulls and negatives":
   """SELECT COUNT(*) - COUNT(impressions) AS null_imps, COUNT(*) - COUNT(viewable_impressions) AS null_viewable,
             COUNT(*) FILTER (WHERE impressions < 0 OR viewable_impressions < 0) AS negatives
      FROM raw_ad_impressions""",
 "G3 sessions: nulls and negatives":
   """SELECT COUNT(*) - COUNT(sessions) AS null_sessions, COUNT(*) FILTER (WHERE sessions < 0) AS negatives,
             MIN(sessions) AS min_sessions, MAX(sessions) AS max_sessions FROM raw_sessions""",
 "G4 calendar: nulls, negative rain, festival flag without a name":
   """SELECT COUNT(*) - COUNT(rain_mm) AS null_rain, COUNT(*) FILTER (WHERE rain_mm < 0) AS neg_rain,
             COUNT(*) FILTER (WHERE is_festival AND festival_name IS NULL) AS festival_no_name
      FROM raw_calendar""",
 "G5 campaigns: nulls and odd bid or budget":
   """SELECT COUNT(*) - COUNT(cpc_bid_inr) AS null_bid, COUNT(*) - COUNT(daily_budget_inr) AS null_budget,
             COUNT(*) FILTER (WHERE cpc_bid_inr <= 0 OR daily_budget_inr <= 0) AS non_positive,
             MIN(cpc_bid_inr) AS min_bid, MAX(cpc_bid_inr) AS max_bid FROM raw_campaigns""",
 "G6 sessions and calendar cover the same city-days":
   """SELECT (SELECT COUNT(DISTINCT city || CAST(date AS VARCHAR)) FROM raw_sessions) AS session_city_days,
             (SELECT COUNT(*) FROM raw_calendar) AS calendar_city_days""",
}
for name, sql in extra.items():
    print("=" * 70)
    print(name)
    try:
        print(con.execute(sql).df().to_string(index=False))
    except Exception as e:
        print("ERROR:", e)            

con.close()