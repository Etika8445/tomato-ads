import duckdb

con = duckdb.connect("data/tomato.duckdb", read_only=True)

checks = {
    "A. the 5 order_ids with conflicting duplicate rows": """
        SELECT *
        FROM raw_orders
        WHERE order_id IN (
            SELECT order_id
            FROM (SELECT DISTINCT * FROM raw_orders)
            GROUP BY 1
            HAVING COUNT(*) > 1
        )
        ORDER BY order_id, order_ts
    """,
    "B. duplicates by month": """
        SELECT
            strftime(order_ts, '%Y-%m') AS mon,
            COUNT(*) - COUNT(DISTINCT order_id) AS dupes
        FROM raw_orders
        GROUP BY 1
        ORDER BY 1
    """,
    "C. Kolkata android 7.4.x vs older: status mix (2026-08-24 to 2026-08-30)": """
        SELECT
            app_version,
            status,
            COUNT(*) AS n,
            ROUND(
                100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY app_version),
                2
            ) AS pct_within_version
        FROM raw_orders
        WHERE city IN ('Kolkata', 'Calcutta')
          AND platform = 'android'
          AND CAST(order_ts AS DATE) BETWEEN '2026-08-24' AND '2026-08-30'
        GROUP BY 1, 2
        ORDER BY 1, 2
    """,
}

try:
    for name, sql in checks.items():
        print("=" * 70)
        print(name)
        try:
            print(con.execute(sql).df().to_string(index=False))
        except Exception as e:
            print("ERROR:", e)
finally:
    con.close()