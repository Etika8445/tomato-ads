import duckdb

con = duckdb.connect("data/tomato.duckdb", read_only=True)

checks = {
    "orders: duplicate order_id":
        "SELECT COUNT(*) - COUNT(DISTINCT order_id) AS dupes FROM raw_orders",
    "clicks: duplicate click_id":
        "SELECT COUNT(*) - COUNT(DISTINCT click_id) AS dupes FROM raw_ad_clicks",
    "orders: status values":
        "SELECT status, COUNT(*) AS n FROM raw_orders GROUP BY 1 ORDER BY 2 DESC",
    "orders: city values":
        "SELECT city, COUNT(*) AS n FROM raw_orders GROUP BY 1 ORDER BY 1",
    "orders: platform / app_version":
        "SELECT platform, app_version, COUNT(*) AS n FROM raw_orders GROUP BY 1,2 ORDER BY 1,2",
    "orders: payment_method":
        "SELECT payment_method, COUNT(*) AS n FROM raw_orders GROUP BY 1 ORDER BY 2 DESC",
    "orders: date range":
        "SELECT MIN(order_ts) AS min_ts, MAX(order_ts) AS max_ts FROM raw_orders",
    "orders: nulls per column": """
        SELECT
            COUNT(*) - COUNT(order_id) AS order_id,
            COUNT(*) - COUNT(restaurant_id) AS restaurant_id,
            COUNT(*) - COUNT(customer_id) AS customer_id,
            COUNT(*) - COUNT(items_value_inr) AS items_value,
            COUNT(*) - COUNT(discount_inr) AS discount,
            COUNT(*) - COUNT(status) AS status
        FROM raw_orders
    """,
    "orders: items_value <= 0 or huge": """
        SELECT
            COUNT(*) FILTER (WHERE items_value_inr <= 0) AS le0,
            MAX(items_value_inr) AS max_val,
            MEDIAN(items_value_inr) AS med
        FROM raw_orders
    """,
    "orders: discount > items_value":
        "SELECT COUNT(*) AS n FROM raw_orders WHERE discount_inr > items_value_inr",
    "orders: restaurant not in restaurants": """
        SELECT COUNT(*) AS n FROM raw_orders o
        LEFT JOIN raw_restaurants r USING (restaurant_id)
        WHERE r.restaurant_id IS NULL
    """,
    "orders: city differs from restaurant city": """
        SELECT COUNT(*) AS n FROM raw_orders o
        JOIN raw_restaurants r USING (restaurant_id)
        WHERE o.city <> r.city
    """,
    "clicks: campaign not in campaigns": """
        SELECT COUNT(*) AS n FROM raw_ad_clicks c
        LEFT JOIN raw_campaigns m USING (campaign_id)
        WHERE m.campaign_id IS NULL
    """,
    "clicks: restaurant differs from campaign restaurant": """
        SELECT COUNT(*) AS n FROM raw_ad_clicks c
        JOIN raw_campaigns m USING (campaign_id)
        WHERE c.restaurant_id <> m.restaurant_id
    """,
    "clicks: outside campaign dates": """
        SELECT COUNT(*) AS n FROM raw_ad_clicks c
        JOIN raw_campaigns m USING (campaign_id)
        WHERE CAST(c.click_ts AS DATE) NOT BETWEEN m.start_date AND m.end_date
    """,
    "clicks: cost stats and nulls": """
        SELECT
            MIN(cost_inr) AS min_cost,
            MAX(cost_inr) AS max_cost,
            AVG(cost_inr) AS avg_cost,
            COUNT(*) - COUNT(cost_inr) AS nulls,
            COUNT(*) FILTER (WHERE cost_inr <= 0) AS le0
        FROM raw_ad_clicks
    """,
    "clicks: date range":
        "SELECT MIN(click_ts) AS min_ts, MAX(click_ts) AS max_ts FROM raw_ad_clicks",
    "impressions: viewable > impressions":
        "SELECT COUNT(*) AS n FROM raw_ad_impressions WHERE viewable_impressions > impressions",
    "impressions: outside campaign dates": """
        SELECT COUNT(*) AS n FROM raw_ad_impressions i
        JOIN raw_campaigns m USING (campaign_id)
        WHERE i.date NOT BETWEEN m.start_date AND m.end_date
    """,
    "impressions: duplicate campaign-day": """
        SELECT COUNT(*) - COUNT(DISTINCT (campaign_id, date)) AS dupes
        FROM raw_ad_impressions
    """,
    "campaigns: end before start":
        "SELECT COUNT(*) AS n FROM raw_campaigns WHERE end_date < start_date",
    "campaigns: restaurants with >1 campaign": """
        SELECT COUNT(*) AS n FROM (
            SELECT restaurant_id FROM raw_campaigns
            GROUP BY 1 HAVING COUNT(*) > 1
        )
    """,
    "campaigns: start before city launch": """
        SELECT r.city, MIN(m.start_date) AS first_start
        FROM raw_campaigns m
        JOIN raw_restaurants r USING (restaurant_id)
        GROUP BY 1 ORDER BY 2
    """,
    "sessions: dates and duplicates": """
        SELECT
            MIN(date) AS min_date,
            MAX(date) AS max_date,
            COUNT(*) - COUNT(DISTINCT (city, date, platform, app_version)) AS dupes
        FROM raw_sessions
    """,
    "calendar: city count and festivals": """
        SELECT
            COUNT(DISTINCT city) AS cities,
            COUNT(*) FILTER (WHERE is_festival) AS fest_days,
            MAX(rain_mm) AS max_rain
        FROM raw_calendar
    """,
}

try:
    for name, sql in checks.items():
        print("=" * 70)
        print(name)
        try:
            df = con.execute(sql).df()
            print(df.to_string(index=False))
        except Exception as e:
            print("ERROR:", e)
finally:
    con.close()