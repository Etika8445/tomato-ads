# Metric definitions and ambiguity decisions

Study calendar: 6 Apr to 4 Oct 2026 (IST), 9 cities, Monday-start weeks counted from 6 Apr.

## Ambiguities in metric_spec v0.3 and how they were resolved

| Open question | Decision | Why |
|---|---|---|
| Which revenue (GMV) | `items_value_inr` of **delivered** orders only | Cancelled and payment-failed orders never became revenue. Net-of-discount (₹425.6M) and customer-paid (₹438.1M) are available as alternates. |
| Which orders count | Delivered for GMV and attribution. Q11 shares use all deduplicated attempts | Failed attempts are not sales, but they are needed to measure failure rates. |
| Attribution window | **24 hours** after a click, same customer and same restaurant | About 85% of matched orders fall within 24h. 3-day and 7-day shown as sensitivity (ROAS 3.72x, 3.79x). |
| Which impressions | **Served** impressions for headline CTR, viewable CTR reported alongside | Clicks are billed on served ads. Standard definition. |
| Week | Monday-start, counted from 6 Apr. Week 21 = 24-30 Aug | ISO week 21 falls in May and would miss the dip. |
| City | Taken from `restaurants`, never the raw order text | Raw orders contain aliases (Bangalore, Bombay, Calcutta, New Delhi). |
| Duplicate orders | One row per `order_id`, preferring the copy with a `customer_id` | 1,195 exact copies plus 5 that differed only in city spelling or a missing customer ID. |
| Active campaign | A campaign with at least one click | All 411 campaigns qualify. |
| Ran Boost | Restaurant with a campaign (all 411 also have clicks) | Both definitions give 411. |

## Metrics

- **GMV** = sum of `items_value_inr` where status = delivered.
- **Ad spend** = sum of `cost_inr` over all clicks.
- **CTR** = clicks / served impressions.
- **Conversion rate** = delivered orders attributed to a click (24h) / clicks.
- **Naive (sales) ROAS** = revenue of attributed orders (each order counted once) / ad spend. Result: 3.12x overall, 3.00x in the DiD window.
- **Incremental ROAS** = (actual orders x (1 - exp(-DiD effect)) x AOV) / ad spend, using the difference-in-differences effect on log delivered orders. Result: about 0.55x (95% CI -0.13x to 1.22x), with replication supporting roughly 0.4x to 1.0x.

Incremental ROAS is on revenue, not profit.

## Known data issues

- 397 orders have no customer_id (cannot be attributed).
- 368 clicks and 271 impression rows are dated 1-3 days before campaign start.
- The data holds no order-to-click link, so attribution is inferred from customer, restaurant and time.