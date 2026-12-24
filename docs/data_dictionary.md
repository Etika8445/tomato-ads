# Data dictionary

| Table | Grain | Key | Notes |
|---|---|---|---|
| dim_city | city | city | Launch date and early/late cohort |
| dim_date | day | date | week_num, week_start, year_month |
| dim_restaurant | restaurant | restaurant_id | cuisine, rating, is_advertiser |
| dim_campaign | campaign | campaign_id | bid, daily budget, dates |
| dim_city_calendar | city x day | city, date | rain_mm, festivals |
| fct_orders | order attempt | order_id | status, gmv_inr (delivered only) |
| fct_clicks | click | click_id | cost_inr, city |
| fct_impressions | campaign x day | campaign_id, date | served and viewable |
| fct_sessions | city x day x platform x version | composite | traffic |
| fct_attributed_orders | attributed order | order_id | 24h window, nearest click |