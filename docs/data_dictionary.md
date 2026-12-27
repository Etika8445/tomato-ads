# Data dictionary

Every table and column in the project, with type, key and meaning. **Column names, types and row counts are read from the database by
[`sql/build_data_dictionary.py`](../sql/build_data_dictionary.py)**; the meanings are written in that script. Generated 2026-12-27.

**Layers.** `raw_*` (as loaded) -> `stg_*` (cleaned) -> `click_order_pairs` (intermediate) -> `dim_*` / `fct_*` (core model, tested) -> `sem_*` (serving, read by the analyst and dashboards).

**Conventions.** Weeks are Monday-start counted from 6 Apr 2026 (week 21 = 24-30 Aug). GMV is the items value of delivered orders. City always comes from the
restaurant, never from raw order text. Attribution: a delivered order by the same customer at the same restaurant within 24 hours after a click. All money is in INR.
Times are IST. Key: **PK** = primary key (or part of a composite key), **FK** = foreign key to the table and column shown.

## Staging layer (`stg_*`)

Built by `build_staging.py`. These mirror the raw tables with the fixes below, so their columns are those of the raw tables plus the additions noted.

| Table | What changed |
|---|---|
| `stg_orders` | Deduplicated to one row per `order_id`, keeping the copy that has a `customer_id`. City taken from `restaurants` (fixes 369 alias rows). Adds `order_date` and `week_num`. |
| `stg_clicks` | Copy of `raw_ad_clicks` plus `click_date` and `week_num`. |
| `stg_sessions` | Copy of `raw_sessions` plus `week_num`. |
| `stg_restaurants, stg_campaigns, stg_impressions, stg_calendar` | Straight copies of the raw tables (no fixes needed). |

## How the core tables join

Each row is a foreign-key relationship that is tested (every value must exist in the parent table).

| From | Column | To | Column |
|---|---|---|---|
| `fct_orders` | `restaurant_id` | `dim_restaurant` | `restaurant_id` |
| `fct_orders` | `city` | `dim_city` | `city` |
| `fct_orders` | `order_date` | `dim_date` | `date` |
| `fct_clicks` | `restaurant_id` | `dim_restaurant` | `restaurant_id` |
| `fct_clicks` | `campaign_id` | `dim_campaign` | `campaign_id` |
| `fct_clicks` | `click_date` | `dim_date` | `date` |
| `fct_impressions` | `campaign_id` | `dim_campaign` | `campaign_id` |
| `fct_impressions` | `date` | `dim_date` | `date` |
| `fct_sessions` | `city` | `dim_city` | `city` |
| `fct_sessions` | `date` | `dim_date` | `date` |
| `dim_restaurant` | `city` | `dim_city` | `city` |
| `dim_campaign` | `restaurant_id` | `dim_restaurant` | `restaurant_id` |
| `dim_city_calendar` | `city` | `dim_city` | `city` |
| `fct_attributed_orders` | `order_id` | `fct_orders` | `order_id` |
| `fct_attributed_orders` | `click_id` | `fct_clicks` | `click_id` |

Why the facts are separate tables: orders, clicks, impressions and sessions have different grains, and joining them directly would multiply rows and corrupt every total. They are combined only after each is aggregated to a shared grain (city, week, cuisine, restaurant).

## Raw tables

Loaded as-is from the CSV files by `load_data.py`. Not used by the analysis except through the staging layer.

### `raw_orders`

One row per order attempt, as exported from production.

- **Grain:** order attempt (with 1,200 duplicate rows)
- **Primary key:** none
- **Rows:** 813,135
- **Built by:** `load_data.py`
- **Tests:** none (raw)

| Column | Type | Key | Meaning |
|---|---|---|---|
| `order_id` | VARCHAR |  | Order attempt id. 1,200 rows are duplicates. |
| `restaurant_id` | VARCHAR |  | Restaurant the order was placed with. |
| `customer_id` | VARCHAR |  | Customer. Null on 400 rows. |
| `city` | VARCHAR |  | City text as typed on the order. Contains aliases (Bangalore, Bombay, Calcutta, New Delhi), so it is not used. |
| `order_ts` | TIMESTAMP |  | Order time (IST). |
| `platform` | VARCHAR |  | android, ios or web. |
| `app_version` | VARCHAR |  | App build. 7.4.0 and 7.4.1 appear only for Kolkata on Android (24-30 Aug). |
| `payment_method` | VARCHAR |  | UPI, card, COD or wallet. |
| `items_value_inr` | DOUBLE |  | Value of the food items in INR. |
| `delivery_fee_inr` | BIGINT |  | Delivery fee in INR. |
| `discount_inr` | DOUBLE |  | Discount applied in INR. |
| `status` | VARCHAR |  | delivered, cancelled or payment_failed. |

### `raw_ad_clicks`

One row per Boost click.

- **Grain:** click
- **Primary key:** `click_id`
- **Rows:** 804,876
- **Built by:** `load_data.py`
- **Tests:** none (raw)

| Column | Type | Key | Meaning |
|---|---|---|---|
| `click_id` | VARCHAR | PK | Click id. |
| `restaurant_id` | VARCHAR |  | Advertiser that paid for the click. |
| `customer_id` | VARCHAR |  | Customer who clicked. |
| `click_ts` | TIMESTAMP |  | Click time (IST). |
| `campaign_id` | VARCHAR |  | Campaign that was billed. |
| `cost_inr` | DOUBLE |  | What the restaurant paid for the click, in INR. |
| `platform` | VARCHAR |  | Platform of the click. |

### `raw_ad_impressions`

Ad impressions per campaign per day.

- **Grain:** campaign x day
- **Primary key:** `campaign_id`, `date`
- **Rows:** 30,821
- **Built by:** `load_data.py`
- **Tests:** none (raw)

| Column | Type | Key | Meaning |
|---|---|---|---|
| `campaign_id` | VARCHAR | PK | Campaign. |
| `date` | DATE | PK | Day. |
| `impressions` | BIGINT |  | Impressions served. |
| `viewable_impressions` | BIGINT |  | Impressions that were viewable (a subset of served). |

### `raw_campaigns`

One row per Boost campaign (one per advertiser).

- **Grain:** campaign
- **Primary key:** `campaign_id`
- **Rows:** 411
- **Built by:** `load_data.py`
- **Tests:** none (raw)

| Column | Type | Key | Meaning |
|---|---|---|---|
| `campaign_id` | VARCHAR | PK | Campaign id. |
| `restaurant_id` | VARCHAR |  | Advertiser. |
| `start_date` | DATE |  | First day of the campaign. |
| `end_date` | DATE |  | Last day of the campaign. |
| `cpc_bid_inr` | DOUBLE |  | Maximum bid per click in INR. |
| `daily_budget_inr` | BIGINT |  | Daily budget in INR. |
| `objective` | VARCHAR |  | Campaign objective (orders). |

### `raw_restaurants`

One row per restaurant.

- **Grain:** restaurant
- **Primary key:** `restaurant_id`
- **Rows:** 1,080
- **Built by:** `load_data.py`
- **Tests:** none (raw)

| Column | Type | Key | Meaning |
|---|---|---|---|
| `restaurant_id` | VARCHAR | PK | Restaurant id. |
| `name` | VARCHAR |  | Restaurant name. |
| `city` | VARCHAR |  | Canonical city (the source of truth for city). |
| `cuisine` | VARCHAR |  | Cuisine. |
| `rating` | DOUBLE |  | Average rating, 3.0 to 4.9. |
| `avg_item_price` | BIGINT |  | Average item price in INR. |
| `onboarded_at` | DATE |  | Date the restaurant joined Tomato. |

### `raw_sessions`

App sessions (traffic), the denominator for conversion of traffic into orders.

- **Grain:** city x day x platform x app version
- **Primary key:** `city`, `date`, `platform`, `app_version`
- **Rows:** 4,920
- **Built by:** `load_data.py`
- **Tests:** none (raw)

| Column | Type | Key | Meaning |
|---|---|---|---|
| `city` | VARCHAR | PK | City. |
| `date` | DATE | PK | Day. |
| `platform` | VARCHAR | PK | android, ios or web. |
| `app_version` | VARCHAR | PK | App build. |
| `sessions` | BIGINT |  | Number of app sessions. |

### `raw_calendar`

Rain and festival flags per city per day.

- **Grain:** city x day
- **Primary key:** `city`, `date`
- **Rows:** 1,638
- **Built by:** `load_data.py`
- **Tests:** none (raw)

| Column | Type | Key | Meaning |
|---|---|---|---|
| `date` | DATE | PK | Day. |
| `city` | VARCHAR | PK | City. |
| `rain_mm` | DOUBLE |  | Rainfall in millimetres. |
| `is_festival` | BOOLEAN |  | True on a festival day. |
| `festival_name` | VARCHAR |  | Festival name, if any. |

## Intermediate

Working table that links clicks to orders. Built from the staging tables.

### `click_order_pairs`

Every (click, delivered order) pair for the same customer at the same restaurant, with the order placed within 7 days after the click. The 24-hour attribution window is applied downstream with `gap_hrs <= 24`.

- **Grain:** click x order pair
- **Primary key:** `click_id`, `order_id`
- **Rows:** 52,099
- **Built by:** `build_intermediate.py`
- **Tests:** row-count and window checks printed by build_intermediate.py

| Column | Type | Key | Meaning |
|---|---|---|---|
| `click_id` | VARCHAR | PK FK -> stg_clicks.click_id | The click. |
| `customer_id` | VARCHAR |  | Customer who clicked and ordered. |
| `restaurant_id` | VARCHAR |  | Restaurant of both the click and the order. |
| `click_ts` | TIMESTAMP |  | Click time. |
| `cost_inr` | DOUBLE |  | Cost of the click. |
| `order_id` | VARCHAR | PK FK -> stg_orders.order_id | The delivered order that followed. |
| `order_ts` | TIMESTAMP |  | Order time. |
| `items_value_inr` | DOUBLE |  | Items value of the order. |
| `gap_hrs` | DOUBLE |  | Hours from the click to the order (0 to 168). |

## Core model: dimensions

Descriptive tables shared by every fact table (conformed dimensions).

### `dim_city`

The nine cities with the date Boost launched in each and the launch cohort.

- **Grain:** city
- **Primary key:** `city`
- **Rows:** 9
- **Built by:** `build_marts.py`
- **Tests:** unique city

| Column | Type | Key | Meaning |
|---|---|---|---|
| `city` | VARCHAR | PK | Canonical city name. |
| `boost_launch_date` | DATE |  | Date Boost launched in the city (1 Jun or 27 Jul 2026). |
| `launch_cohort` | VARCHAR |  | early (4 cities, launched 1 Jun) or late (5 cities, launched 27 Jul). |

### `dim_date`

Calendar of study days with Monday-start week numbers (week 1 starts 6 Apr 2026).

- **Grain:** day
- **Primary key:** `date`
- **Rows:** 182
- **Built by:** `build_marts.py`
- **Tests:** unique date

| Column | Type | Key | Meaning |
|---|---|---|---|
| `date` | DATE | PK | Calendar day. |
| `week_num` | INTEGER |  | Week number, Monday-start, week 1 = 6-12 Apr 2026, week 21 = 24-30 Aug. |
| `week_start` | DATE |  | Monday that starts the week. |
| `year_month` | VARCHAR |  | Calendar month as YYYY-MM. |
| `day_name` | VARCHAR |  | Day of the week. |

### `dim_restaurant`

Restaurants with their canonical city and cuisine, flagged if they ever ran Boost.

- **Grain:** restaurant
- **Primary key:** `restaurant_id`
- **Rows:** 1,080
- **Built by:** `build_marts.py`
- **Tests:** unique restaurant_id; city exists in dim_city; city not null

| Column | Type | Key | Meaning |
|---|---|---|---|
| `restaurant_id` | VARCHAR | PK | Restaurant id. |
| `name` | VARCHAR |  | Restaurant name. |
| `city` | VARCHAR | FK -> dim_city.city | Canonical city. |
| `cuisine` | VARCHAR |  | Cuisine. |
| `rating` | DOUBLE |  | Average rating. |
| `avg_item_price` | BIGINT |  | Average item price in INR. |
| `onboarded_at` | DATE |  | Date the restaurant joined Tomato. |
| `is_advertiser` | BOOLEAN |  | True if the restaurant has a Boost campaign. |
| `campaign_start_date` | DATE |  | Start date of its campaign (null if none). |

### `dim_campaign`

Boost campaigns with the city of the advertiser.

- **Grain:** campaign
- **Primary key:** `campaign_id`
- **Rows:** 411
- **Built by:** `build_marts.py`
- **Tests:** unique campaign_id; restaurant_id exists in dim_restaurant; restaurant_id not null

| Column | Type | Key | Meaning |
|---|---|---|---|
| `campaign_id` | VARCHAR | PK | Campaign id. |
| `restaurant_id` | VARCHAR | FK -> dim_restaurant.restaurant_id | Advertiser. |
| `city` | VARCHAR |  | City of the advertiser. |
| `start_date` | DATE |  | First day of the campaign. |
| `end_date` | DATE |  | Last day of the campaign. |
| `cpc_bid_inr` | DOUBLE |  | Maximum bid per click in INR. |
| `daily_budget_inr` | BIGINT |  | Daily budget in INR. |
| `objective` | VARCHAR |  | Campaign objective. |

### `dim_city_calendar`

Rain and festival flags per city per day.

- **Grain:** city x day
- **Primary key:** `city`, `date`
- **Rows:** 1,638
- **Built by:** `build_marts.py`
- **Tests:** unique city + date; city exists in dim_city

| Column | Type | Key | Meaning |
|---|---|---|---|
| `city` | VARCHAR | PK FK -> dim_city.city | City. |
| `date` | DATE | PK | Day. |
| `rain_mm` | DOUBLE |  | Rainfall in millimetres. |
| `is_festival` | BOOLEAN |  | True on a festival day. |
| `festival_name` | VARCHAR |  | Festival name, if any. |

## Core model: facts

Measurements at four different grains (orders, clicks, impressions, sessions) plus one bridge table.

### `fct_orders`

Deduplicated order attempts with delivered-only GMV measures.

- **Grain:** order attempt
- **Primary key:** `order_id`
- **Rows:** 811,935
- **Built by:** `build_marts.py`
- **Tests:** unique order_id; not null on keys, city, date, status, items value; relationships to restaurant, city and date; accepted values for status, platform and payment method; reconciliation to total GMV and row count

| Column | Type | Key | Meaning |
|---|---|---|---|
| `order_id` | VARCHAR | PK | Order attempt id, unique after deduplication. |
| `restaurant_id` | VARCHAR | FK -> dim_restaurant.restaurant_id | Restaurant. |
| `customer_id` | VARCHAR |  | Customer. Null on 397 rows (kept in GMV, excluded from click matching). |
| `city` | VARCHAR | FK -> dim_city.city | Canonical city (from the restaurant). |
| `order_ts` | TIMESTAMP |  | Order time (IST). |
| `order_date` | DATE | FK -> dim_date.date | Order day. |
| `week_num` | INTEGER |  | Monday-start week number (week 21 = 24-30 Aug). |
| `platform` | VARCHAR |  | android, ios or web. |
| `app_version` | VARCHAR |  | App build. |
| `payment_method` | VARCHAR |  | UPI, card, COD or wallet. |
| `items_value_inr` | DOUBLE |  | Items value in INR. |
| `delivery_fee_inr` | BIGINT |  | Delivery fee in INR. |
| `discount_inr` | DOUBLE |  | Discount in INR. |
| `status` | VARCHAR |  | delivered, cancelled or payment_failed. |
| `is_delivered` | BOOLEAN |  | True if status is delivered. |
| `gmv_inr` | DOUBLE |  | GMV: items value if delivered, otherwise 0. The headline GMV measure. |
| `gmv_net_of_discount_inr` | DOUBLE |  | Items value minus discount if delivered, otherwise 0 (alternate GMV). |

### `fct_clicks`

Boost clicks with the advertiser's canonical city.

- **Grain:** click
- **Primary key:** `click_id`
- **Rows:** 804,876
- **Built by:** `build_marts.py`
- **Tests:** unique click_id; not null on click_id, campaign_id, cost; relationships to restaurant, campaign and date; reconciliation to total spend and row count

| Column | Type | Key | Meaning |
|---|---|---|---|
| `click_id` | VARCHAR | PK | Click id. |
| `restaurant_id` | VARCHAR | FK -> dim_restaurant.restaurant_id | Advertiser. |
| `customer_id` | VARCHAR |  | Customer who clicked. |
| `click_ts` | TIMESTAMP |  | Click time (IST). |
| `click_date` | DATE | FK -> dim_date.date | Click day. |
| `week_num` | INTEGER |  | Monday-start week number. |
| `campaign_id` | VARCHAR | FK -> dim_campaign.campaign_id | Campaign billed. |
| `city` | VARCHAR |  | Advertiser's canonical city. |
| `platform` | VARCHAR |  | Platform of the click. |
| `cost_inr` | DOUBLE |  | What the restaurant paid for the click, in INR (sum = ad spend). |

### `fct_impressions`

Served and viewable impressions per campaign per day.

- **Grain:** campaign x day
- **Primary key:** `campaign_id`, `date`
- **Rows:** 30,821
- **Built by:** `build_marts.py`
- **Tests:** unique campaign + date; relationships to campaign and date; viewable never exceeds served

| Column | Type | Key | Meaning |
|---|---|---|---|
| `campaign_id` | VARCHAR | PK FK -> dim_campaign.campaign_id | Campaign. |
| `date` | DATE | PK FK -> dim_date.date | Day. |
| `week_num` | INTEGER |  | Monday-start week number. |
| `restaurant_id` | VARCHAR |  | Advertiser. |
| `city` | VARCHAR |  | Advertiser's canonical city. |
| `impressions` | BIGINT |  | Impressions served (denominator of headline CTR). |
| `viewable_impressions` | BIGINT |  | Impressions that were viewable. |

### `fct_sessions`

App sessions (traffic) by city, day, platform and app version.

- **Grain:** city x day x platform x app version
- **Primary key:** `city`, `date`, `platform`, `app_version`
- **Rows:** 4,920
- **Built by:** `build_marts.py`
- **Tests:** unique on the four-column key; relationships to city and date

| Column | Type | Key | Meaning |
|---|---|---|---|
| `city` | VARCHAR | PK FK -> dim_city.city | City. |
| `date` | DATE | PK FK -> dim_date.date | Day. |
| `week_num` | INTEGER |  | Monday-start week number. |
| `platform` | VARCHAR | PK | android, ios or web. |
| `app_version` | VARCHAR | PK | App build. |
| `sessions` | BIGINT |  | App sessions. |

### `fct_attributed_orders`

Bridge between orders and clicks: each delivered order that followed a click within 24 hours, tied to its nearest earlier click.

- **Grain:** attributed order
- **Primary key:** `order_id`
- **Rows:** 42,176
- **Built by:** `build_marts.py`
- **Tests:** unique order_id; relationships to fct_orders and fct_clicks; row count reconciles to 42,176

| Column | Type | Key | Meaning |
|---|---|---|---|
| `order_id` | VARCHAR | PK FK -> fct_orders.order_id | Delivered order that followed a click within 24h. |
| `click_id` | VARCHAR | FK -> fct_clicks.click_id | The nearest earlier click by the same customer at the same restaurant. |
| `gap_hrs` | DOUBLE |  | Hours from that click to the order (0 to 24). |

## Serving layer

Tables the analyst and the dashboards read. Derived from the core model; safe to rebuild at any time.

### `sem_orders`

Flat copy of orders with cuisine and restaurant name attached and true/false flags, so analyst queries need no joins.

- **Grain:** order attempt
- **Primary key:** `order_id`
- **Rows:** 811,935
- **Built by:** `build_semantic_tables.py`
- **Tests:** row count, GMV and attributed GMV reconcile; no duplicate order_id

| Column | Type | Key | Meaning |
|---|---|---|---|
| `order_id` | VARCHAR | PK | Order attempt id. |
| `city` | VARCHAR |  | Canonical city. |
| `cuisine` | VARCHAR |  | Cuisine of the restaurant. |
| `restaurant_id` | VARCHAR |  | Restaurant. |
| `restaurant_name` | VARCHAR |  | Restaurant name. |
| `week_num` | INTEGER |  | Monday-start week number. |
| `order_date` | DATE |  | Order day. |
| `platform` | VARCHAR |  | android, ios or web. |
| `app_version` | VARCHAR |  | App build. |
| `payment_method` | VARCHAR |  | UPI, card, COD or wallet. |
| `gmv_inr` | DOUBLE |  | GMV (delivered orders only, otherwise 0). |
| `is_delivered` | BOOLEAN |  | True if delivered. |
| `is_cancelled` | BOOLEAN |  | True if cancelled. |
| `is_failed` | BOOLEAN |  | True if payment failed. |
| `attributed_gmv_inr` | DOUBLE |  | GMV if the order followed a click within 24h (same customer and restaurant), otherwise 0. |

### `sem_clicks`

Flat copy of clicks with cuisine and restaurant name attached and a conversion flag.

- **Grain:** click
- **Primary key:** `click_id`
- **Rows:** 804,876
- **Built by:** `build_semantic_tables.py`
- **Tests:** row count, spend and converted clicks reconcile; no duplicate click_id

| Column | Type | Key | Meaning |
|---|---|---|---|
| `click_id` | VARCHAR | PK | Click id. |
| `city` | VARCHAR |  | Advertiser's canonical city. |
| `cuisine` | VARCHAR |  | Cuisine of the advertiser. |
| `restaurant_id` | VARCHAR |  | Advertiser. |
| `restaurant_name` | VARCHAR |  | Advertiser name. |
| `week_num` | INTEGER |  | Monday-start week number. |
| `platform` | VARCHAR |  | Platform of the click. |
| `customer_id` | VARCHAR |  | Customer who clicked. |
| `click_ts` | TIMESTAMP |  | Click time. |
| `cost_inr` | DOUBLE |  | Cost of the click in INR. |
| `is_converted` | BOOLEAN |  | True if a delivered order by the same customer at that restaurant followed within 24h. |

### `sem_impressions`

Flat copy of impressions with city, cuisine and restaurant name attached.

- **Grain:** campaign x day
- **Primary key:** `campaign_id`, `date`
- **Rows:** 30,821
- **Built by:** `build_semantic_tables.py`
- **Tests:** served impressions reconcile

| Column | Type | Key | Meaning |
|---|---|---|---|
| `campaign_id` | VARCHAR | PK | Campaign. |
| `date` | DATE | PK | Day. |
| `week_num` | INTEGER |  | Monday-start week number. |
| `city` | VARCHAR |  | Advertiser's canonical city. |
| `cuisine` | VARCHAR |  | Cuisine of the advertiser. |
| `restaurant_id` | VARCHAR |  | Advertiser. |
| `restaurant_name` | VARCHAR |  | Advertiser name. |
| `impressions` | BIGINT |  | Impressions served. |
| `viewable_impressions` | BIGINT |  | Impressions that were viewable. |

### `analysis_results`

Headline results of the statistical analyses (incrementality and week-21), read by the analyst and the dashboards. Values come from `data/results_did.json` and `data/results_week21.json`, written by `did.py` and `m4_week21.py`.

- **Grain:** one row per result
- **Primary key:** `metric_key`
- **Rows:** 11
- **Built by:** `build_semantic_tables.py`
- **Tests:** required keys present; script stops if any is missing

| Column | Type | Key | Meaning |
|---|---|---|---|
| `metric_key` | VARCHAR | PK | Name of the result (for example inc_roas, inc_effect_pct, wk21_lost_gmv). |
| `estimate` | DOUBLE |  | Point estimate. |
| `ci_low` | DOUBLE |  | Lower end of the 95% confidence interval, if any. |
| `ci_high` | DOUBLE |  | Upper end of the 95% confidence interval, if any. |
| `note` | VARCHAR |  | What the number is and how it was produced. |
| `source` | VARCHAR |  | Script that produced it. |

### `anomaly_alerts`

Incidents found by the payment-failure anomaly detector in its backtest.

- **Grain:** incident
- **Primary key:** none
- **Rows:** 1
- **Built by:** `anomaly_alerts.py`
- **Tests:** backtest result printed by anomaly_alerts.py

| Column | Type | Key | Meaning |
|---|---|---|---|
| `city` | VARCHAR |  | City of the incident. |
| `platform` | VARCHAR |  | Platform of the incident. |
| `app_version` | VARCHAR |  | App build of the incident. |
| `first_day` | VARCHAR |  | First alert day. |
| `last_day` | VARCHAR |  | Last alert day. |
| `alert_days` | BIGINT |  | Number of alert days in the incident. |
| `attempts` | BIGINT |  | Order attempts on alert days. |
| `failed` | BIGINT |  | Payment failures on alert days. |
| `peak_fail_rate` | DOUBLE |  | Highest daily failure rate during the incident. |
| `baseline_rate` | DOUBLE |  | Average trailing 28-day failure rate used as the baseline. |
| `excess_failures` | DOUBLE |  | Failures above the baseline. |
| `lost_gmv_inr` | DOUBLE |  | Estimated GMV lost to the excess failures. |
| `preventable_after_day1_inr` | DOUBLE |  | Part of that loss that fell after the first alert day. |

