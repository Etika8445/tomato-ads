import os
import duckdb

os.makedirs("data/tmp", exist_ok=True)
con = duckdb.connect("data/tomato.duckdb")

con.execute("SET memory_limit='2GB'")
con.execute("SET threads=2")
con.execute("SET temp_directory='data/tmp'")
con.execute("SET preserve_insertion_order=false")

tables = [
    "calendar",
    "campaigns",
    "restaurants",
    "ad_impressions",
    "sessions",
    "ad_clicks",
    "orders",
]

for t in tables:
    path = f"data/raw/{t}.csv"
    rejects_table = f"rejects_{t}"
    con.execute(f"DROP TABLE IF EXISTS {rejects_table}")
    try:
        # Strict pass first; falls back to reject-log capture instead of silent drops
        con.execute(f"""
            CREATE OR REPLACE TABLE raw_{t} AS
            SELECT * FROM read_csv(
                '{path}',
                header = true,
                auto_detect = true,
                sample_size = -1,
                strict_mode = true
            )
        """)
        n = con.execute(f"SELECT COUNT(*) FROM raw_{t}").fetchone()[0]
        print(f"OK     raw_{t}: {n:,} rows (strict)")
    except Exception as strict_err:
        print(f"WARN   raw_{t} strict failed ({strict_err}); logging bad rows...")
        con.execute(f"""
            CREATE OR REPLACE TABLE raw_{t} AS
            SELECT * FROM read_csv(
                '{path}',
                header = true,
                auto_detect = true,
                sample_size = -1,
                store_rejects = true,
                rejects_table = '{rejects_table}'
            )
        """)
        n = con.execute(f"SELECT COUNT(*) FROM raw_{t}").fetchone()[0]
        rej = con.execute(f"SELECT COUNT(*) FROM {rejects_table}").fetchone()[0]
        print(f"PARTIAL raw_{t}: {n:,} rows, {rej:,} rejected -> {rejects_table}")

con.close()