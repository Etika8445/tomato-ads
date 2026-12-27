"""Generates docs/data_dictionary.md: every table and column, with type, key and meaning.

Column names, types and row counts are read from the database, so they cannot drift out of date. The meanings are
written below (DESC). The script warns when a column in the database has no description, or when a description
refers to a column that no longer exists.

    python sql/build_data_dictionary.py              (reads data/tomato.duckdb, writes docs/data_dictionary.md)
    python sql/build_data_dictionary.py path/to.duckdb

Run after build_semantic_tables.py and anomaly_alerts.py so every table exists."""
import os, sys, datetime
import duckdb

args = [a for a in sys.argv[1:] if not a.startswith("--")]
DB = args[0] if args else "data/tomato.duckdb"
con = duckdb.connect(DB, read_only=True)
existing = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}

# ---------------------------------------------------------------------------------------------
# Table-level facts: purpose, grain, primary key, foreign keys, built by, tests
# ---------------------------------------------------------------------------------------------
T = {
 # raw
 "raw_orders": dict(purpose="One row per order attempt, as exported from production.", grain="order attempt (with 1,200 duplicate rows)",
    pk=[], fk={}, built="load_data.py", tests="none (raw)"),
 "raw_ad_clicks": dict(purpose="One row per Boost click.", grain="click", pk=["click_id"], fk={}, built="load_data.py", tests="none (raw)"),
 "raw_ad_impressions": dict(purpose="Ad impressions per campaign per day.", grain="campaign x day", pk=["campaign_id", "date"], fk={}, built="load_data.py", tests="none (raw)"),
 "raw_campaigns": dict(purpose="One row per Boost campaign (one per advertiser).", grain="campaign", pk=["campaign_id"], fk={}, built="load_data.py", tests="none (raw)"),
 "raw_restaurants": dict(purpose="One row per restaurant.", grain="restaurant", pk=["restaurant_id"], fk={}, built="load_data.py", tests="none (raw)"),
 "raw_sessions": dict(purpose="App sessions (traffic), the denominator for conversion of traffic into orders.", grain="city x day x platform x app version",
    pk=["city", "date", "platform", "app_version"], fk={}, built="load_data.py", tests="none (raw)"),
 "raw_calendar": dict(purpose="Rain and festival flags per city per day.", grain="city x day", pk=["city", "date"], fk={}, built="load_data.py", tests="none (raw)"),
 # intermediate
 "click_order_pairs": dict(purpose="Every (click, delivered order) pair for the same customer at the same restaurant, with the order placed within 7 days after the click. The 24-hour attribution window is applied downstream with `gap_hrs <= 24`.",
    grain="click x order pair", pk=["click_id", "order_id"], fk={"click_id": "stg_clicks.click_id", "order_id": "stg_orders.order_id"},
    built="build_intermediate.py", tests="row-count and window checks printed by build_intermediate.py"),
 # dimensions
 "dim_city": dict(purpose="The nine cities with the date Boost launched in each and the launch cohort.", grain="city", pk=["city"], fk={},
    built="build_marts.py", tests="unique city"),
 "dim_date": dict(purpose="Calendar of study days with Monday-start week numbers (week 1 starts 6 Apr 2026).", grain="day", pk=["date"], fk={},
    built="build_marts.py", tests="unique date"),
 "dim_restaurant": dict(purpose="Restaurants with their canonical city and cuisine, flagged if they ever ran Boost.", grain="restaurant", pk=["restaurant_id"],
    fk={"city": "dim_city.city"}, built="build_marts.py", tests="unique restaurant_id; city exists in dim_city; city not null"),
 "dim_campaign": dict(purpose="Boost campaigns with the city of the advertiser.", grain="campaign", pk=["campaign_id"],
    fk={"restaurant_id": "dim_restaurant.restaurant_id"}, built="build_marts.py", tests="unique campaign_id; restaurant_id exists in dim_restaurant; restaurant_id not null"),
 "dim_city_calendar": dict(purpose="Rain and festival flags per city per day.", grain="city x day", pk=["city", "date"], fk={"city": "dim_city.city"},
    built="build_marts.py", tests="unique city + date; city exists in dim_city"),
 # facts
 "fct_orders": dict(purpose="Deduplicated order attempts with delivered-only GMV measures.", grain="order attempt", pk=["order_id"],
    fk={"restaurant_id": "dim_restaurant.restaurant_id", "city": "dim_city.city", "order_date": "dim_date.date"},
    built="build_marts.py", tests="unique order_id; not null on keys, city, date, status, items value; relationships to restaurant, city and date; accepted values for status, platform and payment method; reconciliation to total GMV and row count"),
 "fct_clicks": dict(purpose="Boost clicks with the advertiser's canonical city.", grain="click", pk=["click_id"],
    fk={"restaurant_id": "dim_restaurant.restaurant_id", "campaign_id": "dim_campaign.campaign_id", "click_date": "dim_date.date"},
    built="build_marts.py", tests="unique click_id; not null on click_id, campaign_id, cost; relationships to restaurant, campaign and date; reconciliation to total spend and row count"),
 "fct_impressions": dict(purpose="Served and viewable impressions per campaign per day.", grain="campaign x day", pk=["campaign_id", "date"],
    fk={"campaign_id": "dim_campaign.campaign_id", "date": "dim_date.date"}, built="build_marts.py",
    tests="unique campaign + date; relationships to campaign and date; viewable never exceeds served"),
 "fct_sessions": dict(purpose="App sessions (traffic) by city, day, platform and app version.", grain="city x day x platform x app version",
    pk=["city", "date", "platform", "app_version"], fk={"city": "dim_city.city", "date": "dim_date.date"},
    built="build_marts.py", tests="unique on the four-column key; relationships to city and date"),
 "fct_attributed_orders": dict(purpose="Bridge between orders and clicks: each delivered order that followed a click within 24 hours, tied to its nearest earlier click.",
    grain="attributed order", pk=["order_id"], fk={"order_id": "fct_orders.order_id", "click_id": "fct_clicks.click_id"},
    built="build_marts.py", tests="unique order_id; relationships to fct_orders and fct_clicks; row count reconciles to 42,176"),
 # serving
 "sem_orders": dict(purpose="Flat copy of orders with cuisine and restaurant name attached and true/false flags, so analyst queries need no joins.",
    grain="order attempt", pk=["order_id"], fk={}, built="build_semantic_tables.py", tests="row count, GMV and attributed GMV reconcile; no duplicate order_id"),
 "sem_clicks": dict(purpose="Flat copy of clicks with cuisine and restaurant name attached and a conversion flag.",
    grain="click", pk=["click_id"], fk={}, built="build_semantic_tables.py", tests="row count, spend and converted clicks reconcile; no duplicate click_id"),
 "sem_impressions": dict(purpose="Flat copy of impressions with city, cuisine and restaurant name attached.",
    grain="campaign x day", pk=["campaign_id", "date"], fk={}, built="build_semantic_tables.py", tests="served impressions reconcile"),
 "analysis_results": dict(purpose="Headline results of the statistical analyses (incrementality and week-21), read by the analyst and the dashboards. Values come from `data/results_did.json` and `data/results_week21.json`, written by `did.py` and `m4_week21.py`.",
    grain="one row per result", pk=["metric_key"], fk={}, built="build_semantic_tables.py", tests="required keys present; script stops if any is missing"),
 "anomaly_alerts": dict(purpose="Incidents found by the payment-failure anomaly detector in its backtest.", grain="incident",
    pk=[], fk={}, built="anomaly_alerts.py", tests="backtest result printed by anomaly_alerts.py"),
}

# ---------------------------------------------------------------------------------------------
# Column meanings
# ---------------------------------------------------------------------------------------------
D = {
 "raw_orders": {
  "order_id": "Order attempt id. 1,200 rows are duplicates.", "restaurant_id": "Restaurant the order was placed with.",
  "customer_id": "Customer. Null on 400 rows.", "city": "City text as typed on the order. Contains aliases (Bangalore, Bombay, Calcutta, New Delhi), so it is not used.",
  "order_ts": "Order time (IST).", "platform": "android, ios or web.",
  "app_version": "App build. 7.4.0 and 7.4.1 appear only for Kolkata on Android (24-30 Aug).", "payment_method": "UPI, card, COD or wallet.",
  "items_value_inr": "Value of the food items in INR.", "delivery_fee_inr": "Delivery fee in INR.", "discount_inr": "Discount applied in INR.",
  "status": "delivered, cancelled or payment_failed."},
 "raw_ad_clicks": {"click_id": "Click id.", "restaurant_id": "Advertiser that paid for the click.", "customer_id": "Customer who clicked.",
  "click_ts": "Click time (IST).", "campaign_id": "Campaign that was billed.", "cost_inr": "What the restaurant paid for the click, in INR.", "platform": "Platform of the click."},
 "raw_ad_impressions": {"campaign_id": "Campaign.", "date": "Day.", "impressions": "Impressions served.", "viewable_impressions": "Impressions that were viewable (a subset of served)."},
 "raw_campaigns": {"campaign_id": "Campaign id.", "restaurant_id": "Advertiser.", "start_date": "First day of the campaign.", "end_date": "Last day of the campaign.",
  "cpc_bid_inr": "Maximum bid per click in INR.", "daily_budget_inr": "Daily budget in INR.", "objective": "Campaign objective (orders)."},
 "raw_restaurants": {"restaurant_id": "Restaurant id.", "name": "Restaurant name.", "city": "Canonical city (the source of truth for city).", "cuisine": "Cuisine.",
  "rating": "Average rating, 3.0 to 4.9.", "avg_item_price": "Average item price in INR.", "onboarded_at": "Date the restaurant joined Tomato."},
 "raw_sessions": {"city": "City.", "date": "Day.", "platform": "android, ios or web.", "app_version": "App build.", "sessions": "Number of app sessions."},
 "raw_calendar": {"date": "Day.", "city": "City.", "rain_mm": "Rainfall in millimetres.", "is_festival": "True on a festival day.", "festival_name": "Festival name, if any."},

 "click_order_pairs": {"click_id": "The click.", "customer_id": "Customer who clicked and ordered.", "restaurant_id": "Restaurant of both the click and the order.",
  "click_ts": "Click time.", "cost_inr": "Cost of the click.", "order_id": "The delivered order that followed.", "order_ts": "Order time.",
  "items_value_inr": "Items value of the order.", "gap_hrs": "Hours from the click to the order (0 to 168)."},

 "dim_city": {"city": "Canonical city name.", "boost_launch_date": "Date Boost launched in the city (1 Jun or 27 Jul 2026).",
  "launch_cohort": "early (4 cities, launched 1 Jun) or late (5 cities, launched 27 Jul)."},
 "dim_date": {"date": "Calendar day.", "week_num": "Week number, Monday-start, week 1 = 6-12 Apr 2026, week 21 = 24-30 Aug.", "week_start": "Monday that starts the week.",
  "year_month": "Calendar month as YYYY-MM.", "day_name": "Day of the week."},
 "dim_restaurant": {"restaurant_id": "Restaurant id.", "name": "Restaurant name.", "city": "Canonical city.", "cuisine": "Cuisine.", "rating": "Average rating.",
  "avg_item_price": "Average item price in INR.", "onboarded_at": "Date the restaurant joined Tomato.",
  "is_advertiser": "True if the restaurant has a Boost campaign.", "campaign_start_date": "Start date of its campaign (null if none)."},
 "dim_campaign": {"campaign_id": "Campaign id.", "restaurant_id": "Advertiser.", "city": "City of the advertiser.", "start_date": "First day of the campaign.",
  "end_date": "Last day of the campaign.", "cpc_bid_inr": "Maximum bid per click in INR.", "daily_budget_inr": "Daily budget in INR.", "objective": "Campaign objective."},
 "dim_city_calendar": {"city": "City.", "date": "Day.", "rain_mm": "Rainfall in millimetres.", "is_festival": "True on a festival day.", "festival_name": "Festival name, if any."},

 "fct_orders": {"order_id": "Order attempt id, unique after deduplication.", "restaurant_id": "Restaurant.", "customer_id": "Customer. Null on 397 rows (kept in GMV, excluded from click matching).",
  "city": "Canonical city (from the restaurant).", "order_ts": "Order time (IST).", "order_date": "Order day.", "week_num": "Monday-start week number (week 21 = 24-30 Aug).",
  "platform": "android, ios or web.", "app_version": "App build.", "payment_method": "UPI, card, COD or wallet.", "items_value_inr": "Items value in INR.",
  "delivery_fee_inr": "Delivery fee in INR.", "discount_inr": "Discount in INR.", "status": "delivered, cancelled or payment_failed.",
  "is_delivered": "True if status is delivered.", "gmv_inr": "GMV: items value if delivered, otherwise 0. The headline GMV measure.",
  "gmv_net_of_discount_inr": "Items value minus discount if delivered, otherwise 0 (alternate GMV)."},
 "fct_clicks": {"click_id": "Click id.", "restaurant_id": "Advertiser.", "customer_id": "Customer who clicked.", "click_ts": "Click time (IST).", "click_date": "Click day.",
  "week_num": "Monday-start week number.", "campaign_id": "Campaign billed.", "city": "Advertiser's canonical city.", "platform": "Platform of the click.",
  "cost_inr": "What the restaurant paid for the click, in INR (sum = ad spend)."},
 "fct_impressions": {"campaign_id": "Campaign.", "date": "Day.", "week_num": "Monday-start week number.", "restaurant_id": "Advertiser.", "city": "Advertiser's canonical city.",
  "impressions": "Impressions served (denominator of headline CTR).", "viewable_impressions": "Impressions that were viewable."},
 "fct_sessions": {"city": "City.", "date": "Day.", "week_num": "Monday-start week number.", "platform": "android, ios or web.", "app_version": "App build.", "sessions": "App sessions."},
 "fct_attributed_orders": {"order_id": "Delivered order that followed a click within 24h.", "click_id": "The nearest earlier click by the same customer at the same restaurant.",
  "gap_hrs": "Hours from that click to the order (0 to 24)."},

 "sem_orders": {"order_id": "Order attempt id.", "city": "Canonical city.", "cuisine": "Cuisine of the restaurant.", "restaurant_id": "Restaurant.",
  "restaurant_name": "Restaurant name.", "week_num": "Monday-start week number.", "order_date": "Order day.", "platform": "android, ios or web.", "app_version": "App build.",
  "payment_method": "UPI, card, COD or wallet.", "gmv_inr": "GMV (delivered orders only, otherwise 0).", "is_delivered": "True if delivered.",
  "is_cancelled": "True if cancelled.", "is_failed": "True if payment failed.",
  "attributed_gmv_inr": "GMV if the order followed a click within 24h (same customer and restaurant), otherwise 0."},
 "sem_clicks": {"click_id": "Click id.", "city": "Advertiser's canonical city.", "cuisine": "Cuisine of the advertiser.", "restaurant_id": "Advertiser.",
  "restaurant_name": "Advertiser name.", "week_num": "Monday-start week number.", "platform": "Platform of the click.", "customer_id": "Customer who clicked.",
  "click_ts": "Click time.", "cost_inr": "Cost of the click in INR.", "is_converted": "True if a delivered order by the same customer at that restaurant followed within 24h."},
 "sem_impressions": {"campaign_id": "Campaign.", "date": "Day.", "week_num": "Monday-start week number.", "city": "Advertiser's canonical city.", "cuisine": "Cuisine of the advertiser.",
  "restaurant_id": "Advertiser.", "restaurant_name": "Advertiser name.", "impressions": "Impressions served.", "viewable_impressions": "Impressions that were viewable."},
 "analysis_results": {"metric_key": "Name of the result (for example inc_roas, inc_effect_pct, wk21_lost_gmv).", "estimate": "Point estimate.",
  "ci_low": "Lower end of the 95% confidence interval, if any.", "ci_high": "Upper end of the 95% confidence interval, if any.",
  "note": "What the number is and how it was produced.", "source": "Script that produced it."},
 "anomaly_alerts": {"city": "City of the incident.", "platform": "Platform of the incident.", "app_version": "App build of the incident.",
  "first_day": "First alert day.", "last_day": "Last alert day.", "alert_days": "Number of alert days in the incident.", "attempts": "Order attempts on alert days.",
  "failed": "Payment failures on alert days.", "peak_fail_rate": "Highest daily failure rate during the incident.",
  "baseline_rate": "Average trailing 28-day failure rate used as the baseline.", "excess_failures": "Failures above the baseline.",
  "lost_gmv_inr": "Estimated GMV lost to the excess failures.", "preventable_after_day1_inr": "Part of that loss that fell after the first alert day."},
}

SECTIONS = [
 ("Raw tables", "Loaded as-is from the CSV files by `load_data.py`. Not used by the analysis except through the staging layer.",
  ["raw_orders", "raw_ad_clicks", "raw_ad_impressions", "raw_campaigns", "raw_restaurants", "raw_sessions", "raw_calendar"]),
 ("Intermediate", "Working table that links clicks to orders. Built from the staging tables.", ["click_order_pairs"]),
 ("Core model: dimensions", "Descriptive tables shared by every fact table (conformed dimensions).",
  ["dim_city", "dim_date", "dim_restaurant", "dim_campaign", "dim_city_calendar"]),
 ("Core model: facts", "Measurements at four different grains (orders, clicks, impressions, sessions) plus one bridge table.",
  ["fct_orders", "fct_clicks", "fct_impressions", "fct_sessions", "fct_attributed_orders"]),
 ("Serving layer", "Tables the analyst and the dashboards read. Derived from the core model; safe to rebuild at any time.",
  ["sem_orders", "sem_clicks", "sem_impressions", "analysis_results", "anomaly_alerts"]),
]

REL = [
 ("fct_orders", "restaurant_id", "dim_restaurant", "restaurant_id"), ("fct_orders", "city", "dim_city", "city"), ("fct_orders", "order_date", "dim_date", "date"),
 ("fct_clicks", "restaurant_id", "dim_restaurant", "restaurant_id"), ("fct_clicks", "campaign_id", "dim_campaign", "campaign_id"), ("fct_clicks", "click_date", "dim_date", "date"),
 ("fct_impressions", "campaign_id", "dim_campaign", "campaign_id"), ("fct_impressions", "date", "dim_date", "date"),
 ("fct_sessions", "city", "dim_city", "city"), ("fct_sessions", "date", "dim_date", "date"),
 ("dim_restaurant", "city", "dim_city", "city"), ("dim_campaign", "restaurant_id", "dim_restaurant", "restaurant_id"), ("dim_city_calendar", "city", "dim_city", "city"),
 ("fct_attributed_orders", "order_id", "fct_orders", "order_id"), ("fct_attributed_orders", "click_id", "fct_clicks", "click_id"),
]

STAGING = [
 ("stg_orders", "Deduplicated to one row per `order_id`, keeping the copy that has a `customer_id`. City taken from `restaurants` (fixes 369 alias rows). Adds `order_date` and `week_num`."),
 ("stg_clicks", "Copy of `raw_ad_clicks` plus `click_date` and `week_num`."),
 ("stg_sessions", "Copy of `raw_sessions` plus `week_num`."),
 ("stg_restaurants, stg_campaigns, stg_impressions, stg_calendar", "Straight copies of the raw tables (no fixes needed)."),
]

warnings = []
out = [f"""# Data dictionary

Every table and column in the project, with type, key and meaning. **Column names, types and row counts are read from the database by
[`sql/build_data_dictionary.py`](../sql/build_data_dictionary.py)**; the meanings are written in that script. Generated {datetime.date.today().isoformat()}.

**Layers.** `raw_*` (as loaded) -> `stg_*` (cleaned) -> `click_order_pairs` (intermediate) -> `dim_*` / `fct_*` (core model, tested) -> `sem_*` (serving, read by the analyst and dashboards).

**Conventions.** Weeks are Monday-start counted from 6 Apr 2026 (week 21 = 24-30 Aug). GMV is the items value of delivered orders. City always comes from the
restaurant, never from raw order text. Attribution: a delivered order by the same customer at the same restaurant within 24 hours after a click. All money is in INR.
Times are IST. Key: **PK** = primary key (or part of a composite key), **FK** = foreign key to the table and column shown.
"""]

out.append("## Staging layer (`stg_*`)\n\nBuilt by `build_staging.py`. These mirror the raw tables with the fixes below, so their columns are those of the raw tables plus the additions noted.\n")
out.append("| Table | What changed |\n|---|---|")
for n, t in STAGING:
    out.append(f"| `{n}` | {t} |")
out.append("")

out.append("## How the core tables join\n\nEach row is a foreign-key relationship that is tested (every value must exist in the parent table).\n")
out.append("| From | Column | To | Column |\n|---|---|---|---|")
for a, b, c, d in REL:
    out.append(f"| `{a}` | `{b}` | `{c}` | `{d}` |")
out.append("")
out.append("Why the facts are separate tables: orders, clicks, impressions and sessions have different grains, and joining them directly would multiply rows "
           "and corrupt every total. They are combined only after each is aggregated to a shared grain (city, week, cuisine, restaurant).\n")

n_tables = n_cols = 0
for title, intro, tables in SECTIONS:
    out.append(f"## {title}\n\n{intro}\n")
    for t in tables:
        info = T.get(t, {})
        if t not in existing:
            out.append(f"### `{t}`\n\n*Not present in this database (build step not run yet).*\n")
            warnings.append(f"table {t} not found in {DB}")
            continue
        cols = con.execute(f"SELECT column_name, data_type FROM information_schema.columns WHERE table_name = '{t}' ORDER BY ordinal_position").fetchall()
        n_rows = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        desc = D.get(t, {})
        for c, _ in cols:
            if c not in desc:
                warnings.append(f"no description for {t}.{c}")
        for c in desc:
            if c not in {x[0] for x in cols}:
                warnings.append(f"description for {t}.{c} but the column does not exist")
        pk = ", ".join(f"`{c}`" for c in info.get("pk", [])) or "none"
        out.append(f"### `{t}`\n\n{info.get('purpose', '')}\n")
        out.append(f"- **Grain:** {info.get('grain', '')}\n- **Primary key:** {pk}\n- **Rows:** {n_rows:,}\n- **Built by:** `{info.get('built', '')}`\n- **Tests:** {info.get('tests', '')}\n")
        out.append("| Column | Type | Key | Meaning |\n|---|---|---|---|")
        for c, ty in cols:
            key = "PK" if c in info.get("pk", []) else ""
            if c in info.get("fk", {}):
                key = (key + " " if key else "") + f"FK -> {info['fk'][c]}"
            out.append(f"| `{c}` | {ty} | {key} | {desc.get(c, '*(no description yet)*')} |")
        out.append("")
        n_tables += 1
        n_cols += len(cols)

os.makedirs("docs", exist_ok=True)
with open("docs/data_dictionary.md", "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
print(f"wrote docs/data_dictionary.md: {n_tables} tables, {n_cols} columns")
if warnings:
    print(f"\n{len(warnings)} warning(s):")
    for w in warnings:
        print("  -", w)
else:
    print("every column has a description")
con.close()