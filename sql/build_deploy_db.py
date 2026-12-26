import duckdb, os

SRC, DST = "data/tomato.duckdb", "data/tomato_deploy.duckdb"
if os.path.exists(DST):
    os.remove(DST) 

con = duckdb.connect(DST)
con.execute(f"ATTACH '{SRC}' AS src (READ_ONLY)")
tables = ["sem_orders", "sem_clicks", "sem_impressions", "analysis_results",
          "dim_city", "dim_campaign", "dim_restaurant", "dim_date", "dim_city_calendar",
          "fct_orders", "fct_clicks", "fct_impressions", "fct_sessions", "fct_attributed_orders","anomaly_alerts"]
for t in tables:
    con.execute(f"CREATE TABLE {t} AS SELECT * FROM src.{t}")
    print(t, con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
con.execute("DETACH src")
con.close()
print("size MB:", round(os.path.getsize(DST) / 1e6, 1))