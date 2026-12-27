# Answers to the 15 business questions

Every answer below is produced by [`sql/answers_q1_q15.py`](../sql/answers_q1_q15.py), which runs the queries shown here against
the staging tables and writes this file. Definitions (GMV, attribution window, week, city, impressions) are explained in
[`metric_definitions.md`](metric_definitions.md). Generated 2026-12-27.

**Conventions.** GMV = items value of delivered orders. A click leads to an order if the same customer orders (delivered) from the
same restaurant within 24 hours. Weeks are Monday-start from 6 Apr 2026 (week 21 = 24-30 Aug). City comes from the restaurant,
never from the raw order text. Orders are deduplicated by `order_id`.

| # | Question | Answer |
|---|---|---|
| 1 | What was total GMV over the six months? | **₹440,228,493** (delivered, items value). Net of discount ₹425,555,587; customer paid ₹438,146,397; 766,975 delivered orders. |
| 2 | How many restaurants ran Boost at least once? | **411** restaurants have a campaign; 411 have at least one click. |
| 3 | What is the overall CTR of Boost? | **2.29%** on served impressions (804,876 clicks / 35,090,638 impressions); 3.52% on viewable impressions. |
| 4 | What share of Boost clicks led to an order? | **5.25%** within 24h (42,243 of 804,876 clicks); 6.26% within 3 days; 6.44% within 7 days. |
| 5 | What was total ad spend? | **₹7,774,394.02** across 804,876 clicks. |
| 6 | What is the ROAS of Boost the way sales measures it? | **3.12x** at 24h (42,176 orders, ₹24,289,200 revenue); 3.71x at 3 days; 3.79x at 7 days. |
| 7 | Which city has the highest CTR? | **Ahmedabad**, 3.33% (next: Mumbai 2.80%; lowest: Delhi 1.82%). |
| 8 | Which cuisine converts clicks to orders best? | **Pizza**, 5.97% (next: Street Food 5.75%; lowest: Biryani 4.57%). |
| 9 | After launch, is the average order value different at restaurants that ran Boost? | **No meaningful difference.** After launch, AOV is ₹573.55 at restaurants that ran Boost vs ₹573.92 at those that never did (-0.06%). Advertisers' own AOV was ₹583.56 before and ₹573.48 after their campaign start, but that comparison mixes in time trends. Both are raw comparisons, not causal. |
| 10 | Which week had the lowest GMV in Kolkata, and by how much did it fall? | **Week 21**: ₹1,498,844, down ₹396,176 (-20.9%) vs the previous week. |
| 11 | What share of orders were cancelled, and what share failed at payment? | **3.95% cancelled, 1.59% failed at payment** (of 811,935 order attempts). |
| 12 | Which restaurant spent the most on Boost, and how much? | **Che Street Food Kitchen 93 (RCHE093), Chennai: ₹40,783.67** (3,345 clicks). |
| 13 | What share of all ad spend comes from the top 10% of advertisers? | **18.8%** (top 41); 19.3% if rounded up to the top 42. Spend is spread out, not concentrated. |
| 14 | How did all-India GMV change in week 21 compared with week 20? | **+₹114,736 (+0.67%)**: ₹17,249,386 to ₹17,364,122. National GMV did not fall, so any city-level dip (see Q10) is hidden in the total. |
| 15 | How many distinct customers clicked an ad and then ordered from that restaurant? | **43,177** (any later delivered order); 34,483 within 24h; 39,927 within 7 days. |

---

## Q1. What was total GMV over the six months?

**Answer:** **₹440,228,493** (delivered, items value). Net of discount ₹425,555,587; customer paid ₹438,146,397; 766,975 delivered orders.

**Definition:** GMV = items value of **delivered** orders (before discounts and delivery fees). Alternates are shown.

*GMV, three definitions*

```sql
SELECT ROUND(SUM(items_value_inr),0) AS gmv_items,
       ROUND(SUM(items_value_inr - discount_inr),0) AS gmv_net_of_discount,
       ROUND(SUM(items_value_inr - discount_inr + delivery_fee_inr),0) AS gmv_customer_paid,
       COUNT(*) AS delivered_orders
FROM stg_orders WHERE status = 'delivered'
```

| gmv_items | gmv_net_of_discount | gmv_customer_paid | delivered_orders |
|---|---|---|---|
| 440,228,493 | 425,555,587 | 438,146,397 | 766,975 |

---

## Q2. How many restaurants ran Boost at least once?

**Answer:** **411** restaurants have a campaign; 411 have at least one click.

**Definition:** A restaurant with a campaign. The count of restaurants with at least one click is shown alongside.

*Restaurants with a campaign / with clicks*

```sql
SELECT (SELECT COUNT(DISTINCT restaurant_id) FROM stg_campaigns) AS with_campaign,
       (SELECT COUNT(DISTINCT restaurant_id) FROM stg_clicks) AS with_clicks
```

| with_campaign | with_clicks |
|---|---|
| 411 | 411 |

---

## Q3. What is the overall CTR of Boost?

**Answer:** **2.29%** on served impressions (804,876 clicks / 35,090,638 impressions); 3.52% on viewable impressions.

**Definition:** CTR = clicks / **served** impressions. CTR on viewable impressions is shown alongside.

*CTR*

```sql
SELECT (SELECT COUNT(*) FROM stg_clicks) AS clicks,
       SUM(impressions) AS served, SUM(viewable_impressions) AS viewable,
       ROUND((SELECT COUNT(*) FROM stg_clicks) / SUM(impressions), 5) AS ctr_served,
       ROUND((SELECT COUNT(*) FROM stg_clicks) / SUM(viewable_impressions), 5) AS ctr_viewable
FROM stg_impressions
```

| clicks | served | viewable | ctr_served | ctr_viewable |
|---|---|---|---|---|
| 804,876 | 35,090,638 | 22,838,649 | 0.02294 | 0.03524 |

---

## Q4. What share of Boost clicks led to an order?

**Answer:** **5.25%** within 24h (42,243 of 804,876 clicks); 6.26% within 3 days; 6.44% within 7 days.

**Definition:** A click leads to an order if the same customer orders (delivered) from the same restaurant within **24 hours** after it. 3-day and 7-day windows shown as sensitivity.

*Share of clicks converting, window 24h (headline)*

```sql
SELECT (SELECT COUNT(*) FROM stg_clicks) AS clicks,
       COUNT(DISTINCT click_id) AS converted,
       ROUND(COUNT(DISTINCT click_id) / (SELECT COUNT(*) FROM stg_clicks), 5) AS share
FROM click_order_pairs WHERE gap_hrs <= 24
```

| clicks | converted | share |
|---|---|---|
| 804,876 | 42,243 | 0.05248 |

*Share of clicks converting, window 3 days*

```sql
SELECT (SELECT COUNT(*) FROM stg_clicks) AS clicks,
       COUNT(DISTINCT click_id) AS converted,
       ROUND(COUNT(DISTINCT click_id) / (SELECT COUNT(*) FROM stg_clicks), 5) AS share
FROM click_order_pairs WHERE gap_hrs <= 72
```

| clicks | converted | share |
|---|---|---|
| 804,876 | 50,417 | 0.06264 |

*Share of clicks converting, window 7 days*

```sql
SELECT (SELECT COUNT(*) FROM stg_clicks) AS clicks,
       COUNT(DISTINCT click_id) AS converted,
       ROUND(COUNT(DISTINCT click_id) / (SELECT COUNT(*) FROM stg_clicks), 5) AS share
FROM click_order_pairs WHERE gap_hrs <= 168
```

| clicks | converted | share |
|---|---|---|
| 804,876 | 51,837 | 0.0644 |

---

## Q5. What was total ad spend?

**Answer:** **₹7,774,394.02** across 804,876 clicks.

**Definition:** Sum of `cost_inr` over every click (what restaurants paid for Boost clicks).

*Total ad spend*

```sql
SELECT ROUND(SUM(cost_inr),2) AS spend_inr, COUNT(*) AS clicks FROM stg_clicks
```

| spend_inr | clicks |
|---|---|
| 7,774,394.02 | 804,876 |

---

## Q6. What is the ROAS of Boost the way sales measures it?

**Answer:** **3.12x** at 24h (42,176 orders, ₹24,289,200 revenue); 3.71x at 3 days; 3.79x at 7 days.

**Definition:** Naive ROAS = revenue of orders attributed to a click (24h, each order counted once) / ad spend. Not causal; see the incrementality analysis for the incremental figure.

*Naive ROAS, window 24h (headline)*

```sql
WITH a AS (SELECT DISTINCT order_id, items_value_inr FROM click_order_pairs WHERE gap_hrs <= 24),
     s AS (SELECT SUM(cost_inr) AS spend FROM stg_clicks)
SELECT COUNT(*) AS attributed_orders,
       ROUND(SUM(items_value_inr),0) AS attributed_revenue,
       ROUND((SELECT spend FROM s),0) AS spend,
       ROUND(SUM(items_value_inr) / (SELECT spend FROM s), 3) AS roas
FROM a
```

| attributed_orders | attributed_revenue | spend | roas |
|---|---|---|---|
| 42,176 | 24,289,200 | 7,774,394 | 3.124 |

*Naive ROAS, window 3 days*

```sql
WITH a AS (SELECT DISTINCT order_id, items_value_inr FROM click_order_pairs WHERE gap_hrs <= 72),
     s AS (SELECT SUM(cost_inr) AS spend FROM stg_clicks)
SELECT COUNT(*) AS attributed_orders,
       ROUND(SUM(items_value_inr),0) AS attributed_revenue,
       ROUND((SELECT spend FROM s),0) AS spend,
       ROUND(SUM(items_value_inr) / (SELECT spend FROM s), 3) AS roas
FROM a
```

| attributed_orders | attributed_revenue | spend | roas |
|---|---|---|---|
| 50,107 | 28,879,404 | 7,774,394 | 3.715 |

*Naive ROAS, window 7 days*

```sql
WITH a AS (SELECT DISTINCT order_id, items_value_inr FROM click_order_pairs WHERE gap_hrs <= 168),
     s AS (SELECT SUM(cost_inr) AS spend FROM stg_clicks)
SELECT COUNT(*) AS attributed_orders,
       ROUND(SUM(items_value_inr),0) AS attributed_revenue,
       ROUND((SELECT spend FROM s),0) AS spend,
       ROUND(SUM(items_value_inr) / (SELECT spend FROM s), 3) AS roas
FROM a
```

| attributed_orders | attributed_revenue | spend | roas |
|---|---|---|---|
| 51,078 | 29,440,017 | 7,774,394 | 3.787 |

---

## Q7. Which city has the highest CTR?

**Answer:** **Ahmedabad**, 3.33% (next: Mumbai 2.80%; lowest: Delhi 1.82%).

**Definition:** City = the restaurant's city (from `restaurants`). CTR = clicks / served impressions.

*CTR by city*

```sql
WITH cl AS (SELECT r.city, COUNT(*) AS clicks FROM stg_clicks c
            JOIN stg_restaurants r USING (restaurant_id) GROUP BY 1),
     im AS (SELECT r.city, SUM(i.impressions) AS imps, SUM(i.viewable_impressions) AS viewable
            FROM stg_impressions i JOIN stg_campaigns m USING (campaign_id)
            JOIN stg_restaurants r USING (restaurant_id) GROUP BY 1)
SELECT cl.city, cl.clicks, im.imps,
       ROUND(cl.clicks / im.imps, 5) AS ctr_served,
       ROUND(cl.clicks / im.viewable, 5) AS ctr_viewable
FROM cl JOIN im USING (city) ORDER BY ctr_served DESC
```

| city | clicks | imps | ctr_served | ctr_viewable |
|---|---|---|---|---|
| Ahmedabad | 73,929 | 2,221,401 | 0.03328 | 0.05115 |
| Mumbai | 73,812 | 2,633,825 | 0.02802 | 0.04309 |
| Chennai | 118,891 | 4,367,656 | 0.02722 | 0.04187 |
| Kolkata | 62,888 | 2,384,405 | 0.02637 | 0.04055 |
| Hyderabad | 110,416 | 4,857,863 | 0.02273 | 0.03491 |
| Jaipur | 81,418 | 3,613,159 | 0.02253 | 0.03467 |
| Pune | 103,396 | 5,289,426 | 0.01955 | 0.03 |
| Bengaluru | 112,869 | 6,035,995 | 0.0187 | 0.0287 |
| Delhi | 67,257 | 3,686,908 | 0.01824 | 0.02804 |

---

## Q8. Which cuisine converts clicks to orders best?

**Answer:** **Pizza**, 5.97% (next: Street Food 5.75%; lowest: Biryani 4.57%).

**Definition:** Conversion = delivered order from the same customer at that restaurant within 24h of the click.

*Conversion by cuisine (24h)*

```sql
SELECT r.cuisine, COUNT(*) AS clicks, COUNT(DISTINCT p.click_id) AS converted,
       ROUND(COUNT(DISTINCT p.click_id) / COUNT(*), 5) AS conv_rate
FROM stg_clicks c
JOIN stg_restaurants r USING (restaurant_id)
LEFT JOIN click_order_pairs p ON p.click_id = c.click_id AND p.gap_hrs <= 24
GROUP BY 1 ORDER BY conv_rate DESC
```

| cuisine | clicks | converted | conv_rate |
|---|---|---|---|
| Pizza | 106,530 | 6,363 | 0.05973 |
| Street Food | 106,409 | 6,118 | 0.0575 |
| Chinese | 89,560 | 4,768 | 0.05324 |
| Healthy | 108,400 | 5,688 | 0.05247 |
| South Indian | 76,599 | 3,993 | 0.05213 |
| Desserts | 98,362 | 4,963 | 0.05046 |
| North Indian | 113,899 | 5,542 | 0.04866 |
| Biryani | 105,149 | 4,808 | 0.04573 |

---

## Q9. After launch, is the average order value different at restaurants that ran Boost?

**Answer:** **No meaningful difference.** After launch, AOV is ₹573.55 at restaurants that ran Boost vs ₹573.92 at those that never did (-0.06%). Advertisers' own AOV was ₹583.56 before and ₹573.48 after their campaign start, but that comparison mixes in time trends. Both are raw comparisons, not causal.

**Definition:** AOV of delivered orders on or after the city's launch date, restaurants that ran Boost vs restaurants that never did (selection bias: advertisers chose to advertise). A before/after comparison for advertisers is shown too.

*AOV after city launch, Boost vs never*

```sql
WITH launch AS (SELECT * FROM (VALUES ('Bengaluru',DATE '2026-06-01'),('Hyderabad',DATE '2026-06-01'),
    ('Pune',DATE '2026-06-01'),('Chennai',DATE '2026-06-01'),
    ('Mumbai',DATE '2026-07-27'),('Delhi',DATE '2026-07-27'),('Kolkata',DATE '2026-07-27'),
    ('Ahmedabad',DATE '2026-07-27'),('Jaipur',DATE '2026-07-27')) AS t(city, launch_date))
SELECT CASE WHEN m.restaurant_id IS NULL THEN 'never ran Boost' ELSE 'ran Boost' END AS grp,
       COUNT(*) AS orders, ROUND(AVG(o.items_value_inr),2) AS aov
FROM stg_orders o JOIN launch l USING (city)
LEFT JOIN (SELECT DISTINCT restaurant_id FROM stg_campaigns) m USING (restaurant_id)
WHERE o.status = 'delivered' AND o.order_date >= l.launch_date
GROUP BY 1
```

| grp | orders | aov |
|---|---|---|
| ran Boost | 182,889 | 573.55 |
| never ran Boost | 224,917 | 573.92 |

*AOV of advertisers, before vs after their campaign start*

```sql
SELECT CASE WHEN o.order_date >= m.start_date THEN 'after campaign start' ELSE 'before campaign start' END AS period,
       COUNT(*) AS orders, ROUND(AVG(o.items_value_inr),2) AS aov
FROM stg_orders o JOIN stg_campaigns m USING (restaurant_id)
WHERE o.status = 'delivered' GROUP BY 1
```

| period | orders | aov |
|---|---|---|
| before campaign start | 177,542 | 583.56 |
| after campaign start | 165,368 | 573.48 |

---

## Q10. Which week had the lowest GMV in Kolkata, and by how much did it fall?

**Answer:** **Week 21**: ₹1,498,844, down ₹396,176 (-20.9%) vs the previous week.

**Definition:** Weeks are Monday-start from 6 Apr 2026. Fall = GMV minus the previous week's GMV.

*Lowest Kolkata weeks*

```sql
WITH w AS (SELECT week_num, SUM(items_value_inr) AS gmv FROM stg_orders
           WHERE city = 'Kolkata' AND status = 'delivered' GROUP BY 1)
SELECT week_num, ROUND(gmv,0) AS gmv,
       ROUND(gmv - LAG(gmv) OVER (ORDER BY week_num),0) AS change_vs_prev,
       ROUND(gmv / LAG(gmv) OVER (ORDER BY week_num) - 1, 4) AS pct_change
FROM w ORDER BY gmv ASC LIMIT 5
```

| week_num | gmv | change_vs_prev | pct_change |
|---|---|---|---|
| 21 | 1,498,844 | -396,176 | -0.2091 |
| 6 | 1,700,202 | -22,568 | -0.0131 |
| 5 | 1,722,770 | -2,499 | -0.0014 |
| 4 | 1,725,269 | -39,317 | -0.0223 |
| 8 | 1,734,993 | -31,320 | -0.0177 |

---

## Q11. What share of orders were cancelled, and what share failed at payment?

**Answer:** **3.95% cancelled, 1.59% failed at payment** (of 811,935 order attempts).

**Definition:** Share of all deduplicated order attempts.

*Status shares*

```sql
SELECT COUNT(*) AS attempts,
       ROUND(COUNT(*) FILTER (WHERE status = 'cancelled') / COUNT(*), 5) AS cancelled_share,
       ROUND(COUNT(*) FILTER (WHERE status = 'payment_failed') / COUNT(*), 5) AS payment_failed_share
FROM stg_orders
```

| attempts | cancelled_share | payment_failed_share |
|---|---|---|
| 811,935 | 0.03949 | 0.01589 |

---

## Q12. Which restaurant spent the most on Boost, and how much?

**Answer:** **Che Street Food Kitchen 93 (RCHE093), Chennai: ₹40,783.67** (3,345 clicks).

**Definition:** Total `cost_inr` over the restaurant's clicks.

*Top spenders*

```sql
SELECT c.restaurant_id, r.name, r.city, ROUND(SUM(c.cost_inr),2) AS spend, COUNT(*) AS clicks
FROM stg_clicks c JOIN stg_restaurants r USING (restaurant_id)
GROUP BY 1,2,3 ORDER BY spend DESC LIMIT 3
```

| restaurant_id | name | city | spend | clicks |
|---|---|---|---|---|
| RCHE093 | Che Street Food Kitchen 93 | Chennai | 40,783.67 | 3,345 |
| RBEN091 | Ben South Indian Kitchen 91 | Bengaluru | 39,767.56 | 3,405 |
| RCHE101 | Che North Indian Kitchen 101 | Chennai | 39,553.13 | 3,095 |

---

## Q13. What share of all ad spend comes from the top 10% of advertisers?

**Answer:** **18.8%** (top 41); 19.3% if rounded up to the top 42. Spend is spread out, not concentrated.

**Definition:** 10% of 411 advertisers = 41.1, so the top 41 (rounded down) is the headline; the top 42 is shown alongside.

*Spend share of the top 41 advertisers*

```sql
WITH s AS (SELECT restaurant_id, SUM(cost_inr) AS spend FROM stg_clicks GROUP BY 1),
     r AS (SELECT spend, ROW_NUMBER() OVER (ORDER BY spend DESC) AS rk FROM s)
SELECT COUNT(*) FILTER (WHERE rk <= 41) AS advertisers_in_top,
       ROUND(SUM(spend) FILTER (WHERE rk <= 41) / SUM(spend), 4) AS share FROM r
```

| advertisers_in_top | share |
|---|---|
| 41 | 0.1883 |

*Spend share of the top 42 advertisers*

```sql
WITH s AS (SELECT restaurant_id, SUM(cost_inr) AS spend FROM stg_clicks GROUP BY 1),
     r AS (SELECT spend, ROW_NUMBER() OVER (ORDER BY spend DESC) AS rk FROM s)
SELECT COUNT(*) FILTER (WHERE rk <= 42) AS advertisers_in_top,
       ROUND(SUM(spend) FILTER (WHERE rk <= 42) / SUM(spend), 4) AS share FROM r
```

| advertisers_in_top | share |
|---|---|
| 42 | 0.1926 |

---

## Q14. How did all-India GMV change in week 21 compared with week 20?

**Answer:** **+₹114,736 (+0.67%)**: ₹17,249,386 to ₹17,364,122. National GMV did not fall, so any city-level dip (see Q10) is hidden in the total.

**Definition:** Delivered GMV, all cities. Week 21 = 24-30 Aug.

*All-India GMV, week 20 vs 21*

```sql
WITH w AS (SELECT week_num, SUM(items_value_inr) AS gmv FROM stg_orders
           WHERE status = 'delivered' AND week_num IN (20,21) GROUP BY 1)
SELECT MAX(gmv) FILTER (WHERE week_num = 20) AS wk20, MAX(gmv) FILTER (WHERE week_num = 21) AS wk21,
       ROUND(MAX(gmv) FILTER (WHERE week_num = 21) - MAX(gmv) FILTER (WHERE week_num = 20),0) AS change,
       ROUND(MAX(gmv) FILTER (WHERE week_num = 21) / MAX(gmv) FILTER (WHERE week_num = 20) - 1, 4) AS pct_change
FROM w
```

| wk20 | wk21 | change | pct_change |
|---|---|---|---|
| 17,249,386 | 17,364,122 | 114,736 | 0.0067 |

---

## Q15. How many distinct customers clicked an ad and then ordered from that restaurant?

**Answer:** **43,177** (any later delivered order); 34,483 within 24h; 39,927 within 7 days.

**Definition:** The question gives no time window, so the headline is **any later delivered order** (after the customer's first click at that restaurant). The stricter 24-hour and 7-day versions are shown alongside.

*Any later delivered order*

```sql
WITH fc AS (SELECT customer_id, restaurant_id, MIN(click_ts) AS first_click
            FROM stg_clicks WHERE customer_id IS NOT NULL GROUP BY 1,2)
SELECT COUNT(DISTINCT fc.customer_id) AS customers
FROM fc JOIN stg_orders o
  ON o.customer_id = fc.customer_id AND o.restaurant_id = fc.restaurant_id
 AND o.status = 'delivered' AND o.order_ts >= fc.first_click
```

| customers |
|---|
| 43,177 |

*Order within 24h after a click*

```sql
SELECT COUNT(DISTINCT customer_id) AS customers FROM click_order_pairs WHERE gap_hrs <= 24
```

| customers |
|---|
| 34,483 |

*Order within 7 days after a click*

```sql
SELECT COUNT(DISTINCT customer_id) AS customers FROM click_order_pairs WHERE gap_hrs <= 168
```

| customers |
|---|
| 39,927 |
