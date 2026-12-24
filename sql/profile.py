import duckdb

con = duckdb.connect("data/tomato.duckdb", read_only=True)

tables = [
    "calendar",
    "campaigns",
    "restaurants",
    "ad_impressions",
    "sessions",
    "ad_clicks",
    "orders",
]

try:
    for t in tables:
        table_name = f"raw_{t}"
        row_count = con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
        schema_df = con.execute(f"DESCRIBE {table_name}").df()[["column_name", "column_type"]]
        sample_df = con.execute(f"SELECT * FROM {table_name} LIMIT 3").df()

        print("=" * 70)
        print(f"{table_name} ({row_count:,} rows)")
        print(schema_df.to_string(index=False))
        print("\nSample rows:")
        print(sample_df.to_string(index=False))
        print()
finally:
    con.close()