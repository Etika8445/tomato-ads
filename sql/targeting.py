import duckdb
con = duckdb.connect("data/tomato.duckdb", read_only=True)

def run(t, sql):
    print("=" * 70); print(t); print(con.execute(sql).df().to_string(index=False))

for dim in ["cuisine", "city"]:
    run(f"Naive 24h ROAS and click economics by {dim}", f"""
    SELECT {dim}, COUNT(*) clicks, ROUND(AVG(cost_inr),2) avg_cpc,
           ROUND(AVG(is_converted::INT),4) conv_rate,
           ROUND(SUM(cost_inr),0) spend,
           ROUND((SELECT SUM(attributed_gmv_inr) FROM sem_orders o
                  WHERE o.{dim} = c.{dim}) / SUM(cost_inr), 2) naive_roas
    FROM sem_clicks c GROUP BY {dim} ORDER BY naive_roas DESC""")

run("By CPC bid band (campaign bid)", """
SELECT CASE WHEN m.cpc_bid_inr < 8 THEN '1: <8'
            WHEN m.cpc_bid_inr < 10 THEN '2: 8-10'
            WHEN m.cpc_bid_inr < 12 THEN '3: 10-12'
            ELSE '4: 12+' END AS bid_band,
       COUNT(DISTINCT m.campaign_id) AS campaigns,
       COUNT(*) AS clicks,
       ROUND(AVG(c.is_converted::INT), 4) AS conv_rate,
       ROUND(SUM(c.cost_inr), 0) AS spend
FROM sem_clicks c
JOIN dim_campaign m ON m.restaurant_id = c.restaurant_id
GROUP BY 1
ORDER BY 1""")

run("Rating band of advertisers", """
SELECT CASE WHEN r.rating < 3.8 THEN '1: <3.8' WHEN r.rating < 4.2 THEN '2: 3.8-4.2' ELSE '3: 4.2+' END rating_band,
       COUNT(*) clicks, ROUND(AVG(c.is_converted::INT),4) conv_rate, ROUND(SUM(c.cost_inr),0) spend
FROM sem_clicks c JOIN dim_restaurant r USING (restaurant_id) GROUP BY 1 ORDER BY 1""")