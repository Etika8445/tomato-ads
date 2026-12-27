# Tomato Ads: is restaurant advertising actually incremental?
 
| | |
|---|---|
| **Live app (dashboards + analyst)** | https://tomato-ads-7esg.onrender.com/ |
| **Analyst API** | `POST https://tomato-ads-7esg.onrender.com/api/ask` (interactive docs at `/docs`) |
| **Executive readout (2 pages)** | [`docs/executive_readout.pdf`](docs/executive_readout.pdf) |
| **Metric definitions and decisions** | [`docs/metric_definitions.md`](docs/metric_definitions.md) |
| **Data dictionary** | [`docs/data_dictionary.md`](docs/data_dictionary.md) |
 
Data: 6 Apr to 4 Oct 2026 (IST), 9 cities, about 1.66 million rows in 7 tables. Boost launched in Bengaluru, Hyderabad, Pune and Chennai on 1 June and in the other five cities on 27 July.
 
---
 
## 1. What I found
 
1. **Sales' 3x reproduces, but only as a naive number.** Counting every delivered order that follows a click by the same customer at the same restaurant within 24 hours gives **3.12x** overall (3.00x in the cities and weeks used for the test). It cannot separate orders the ad caused from orders that would have happened anyway.
2. **The incremental effect is small.** A difference-in-differences on the staggered rollout gives **+1.8% delivered orders** (95% CI -0.4% to +4.0%), an **incremental ROAS of about 0.55x** (95% range -0.13x to 1.22x). Roughly 1 in 5 attributed orders looks caused by the ad. The second launch replicates the result (+2.3% to +3.0%, incremental ROAS 0.74x to 0.97x). Across every method the estimate stays between about 0.4x and 1.0x, and only the top of the widest interval (about 1.6x) gets near half of 3x. Incremental ROAS is **revenue-based, not profit**.
3. **The week-21 dip in Kolkata is a payment bug, not an ads effect.** Kolkata GMV fell ₹396,176 (-20.9%) in week 21 (24-30 Aug) while all-India GMV rose 0.67%. **Android 7.4.0 failed 45% of orders (UPI: 64.5%)** against 1-2% on other versions in the same city on the same days. About **₹340K** was lost (bottom-up ₹339.7K, top-down ₹362.6K).
 
What to change (full detail in the readout): stop selling Boost on the 3x claim and tie pricing to measured value; do not reward bids above about ₹10; avoid restaurants rated below 3.8; run a standing holdout test; alert on payment failures by app version.
 
---
 
## 2. Repository layout
 
```
tomato-ads/
├── README.md
├── app.py                      FastAPI app: /api/ask, dashboards, static pages
├── dashboards.py               filtered dashboard endpoints (validated inputs, read-only SQL)
├── semantic_layer.yaml         metric and dimension definitions used by the analyst
├── requirements.txt            what the live server needs (duckdb pinned)
├── requirements-analysis.txt   extra packages for the analysis scripts
├── agent/
│   ├── engine.py               rule-based text-to-SQL analyst, safety validator
│   ├── test_agent.py           accuracy test (own questions)
│   └── stress_test.py          unseen-phrasing test
├── sql/                        pipeline scripts, in run order (section 3)
├── static/
│   ├── ads.html                ads-team dashboard
│   └── restaurant.html         restaurant-facing dashboard
├── docs/
│   ├── executive_readout.pdf
│   ├── metric_definitions.md
│   ├── data_dictionary.md
│   └── results/                saved outputs of the analysis scripts
└── data/
    ├── tomato_deploy.duckdb    slim database used by the live app (committed)
    ├── results_did.json        saved incrementality results (read by build_semantic_tables.py)
    └── results_week21.json     saved week-21 results
```
 
Raw CSVs (`data/raw/`) and the full working database (`data/tomato.duckdb`) are not committed.
 
---
 
## 3. How to rebuild
 
Python 3.12. From the project root, with a virtual environment active:
 
```
pip install -r requirements.txt -r requirements-analysis.txt
```
 
Put the CSVs in `data/raw/`, then run in this order:
 
| # | Script | What it does |
|---|---|---|
| 1 | `sql/load_data.py` | Loads the 7 CSVs into DuckDB as `raw_*` tables |
| 2 | `sql/profile.py` | Prints columns and sample rows |
| 3 | `sql/dq_checks.py` | Read-only data-quality investigation (orders, clicks, impressions, campaigns, sessions, calendar, load completeness) |
| 4 | `sql/build_staging.py` | Cleans into `stg_*` tables: dedupes orders, takes city from `restaurants`, adds dates and weeks |
| 5 | `sql/build_intermediate.py` | Builds `click_order_pairs` (every click paired with delivered orders by the same customer at the same restaurant within 7 days) |
| 6 | `sql/answers_q1_q15.py` | Prints all 15 answers (needs steps 4 and 5) |
| 7 | `sql/did.py` | Incrementality: estimate, assumption checks, money, robustness. Saves `data/results_did.json` |
| 8 | `sql/m4_week21.py` | Week-21 root cause. Saves `data/results_week21.json` |
| 9 | `sql/build_marts.py` | Dimensional model plus 45 tests |
| 10 | `sql/build_semantic_tables.py` | Flat `sem_*` tables for the analyst and `analysis_results` (reads the saved JSON, exits with an error if any check fails) |
| 11 | `sql/anomaly_alerts.py` | Bonus: payment-failure detector and backtest (creates `anomaly_alerts`) |
| 12 | `sql/targeting.py` | Segment tables used for the readout's targeting section (read-only) |
| 13 | `sql/build_deploy_db.py` | Writes the slim `data/tomato_deploy.duckdb` |
 
Run the app: `uvicorn app:app --port 8000`, then open `http://localhost:8000`.
 
Re-run step 13 and commit the new `.duckdb` whenever upstream tables change. DuckDB files only open reliably on the version that wrote them, so `requirements.txt` pins `duckdb`.
 
---
 
## 3a. M1: Data model, tests, definitions
 
**Cleaning decisions (all in [`docs/metric_definitions.md`](docs/metric_definitions.md))**
 
| Open question in the spec | Decision | Why |
|---|---|---|
| Which revenue (GMV) | `items_value_inr` of **delivered** orders | Cancelled and payment-failed orders never became revenue. Net-of-discount (₹425.6M) and customer-paid (₹438.1M) are available as alternates. |
| Which orders count | Delivered for GMV and attribution; all deduplicated attempts for status shares | Failed attempts are needed to measure failure rates. |
| Attribution window | **24 hours** after a click, same customer and same restaurant | About 85% of matched orders fall within 24h. 3-day and 7-day shown as sensitivity (naive ROAS 3.72x, 3.79x). |
| Which impressions | **Served** for headline CTR, viewable reported alongside | Clicks are billed on served ads. |
| Week | Monday-start, counted from 6 Apr; week 21 = 24-30 Aug | ISO week 21 falls in May and would miss the dip. |
| City | Taken from `restaurants`, never from raw order text | Raw orders contain Bangalore, Bombay, Calcutta and New Delhi aliases (369 rows). |
| Duplicate orders | One row per `order_id`, keeping the copy that has a `customer_id` | 1,195 exact copies plus 5 that differed only in city spelling or a missing customer ID. |
| Active campaign / ran Boost | A restaurant with a campaign; all 411 also have clicks | Both definitions give 411. |
 
**Data issues found and handled**
 
| Issue | Size | Treatment |
|---|---|---|
| Duplicate `order_id` rows | 1,200 | Deduplicated |
| City aliases on orders | 369 rows | City taken from `restaurants` |
| Orders with no `customer_id` | 400 raw, 397 after dedupe | Kept in GMV, excluded from click matching |
| Clicks dated 1-3 days before campaign start | 368 (₹3,561, about 0.05% of spend) | Kept and flagged |
| Impression rows before campaign start | 271 | Kept and flagged |
| Load completeness | 0 rows lost; every CSV data line loaded | Checked in `dq_checks.py` section G |
 
**Model.** A fact constellation: four fact tables at different grains (`fct_orders`, `fct_clicks`, `fct_impressions`, `fct_sessions`) share conformed dimensions (`dim_city`, `dim_date`, `dim_restaurant`, `dim_campaign`, `dim_city_calendar`), plus a bridge table `fct_attributed_orders` linking orders to clicks. Different grains cannot sit in one fact table without multiplying rows. Low-variety columns (platform, app version, payment method, status) stay in the facts as degenerate dimensions. There is no customer dimension because there are no customer attributes.
 
**Tests.** `build_marts.py` runs 48 checks: unique, not null, relationships, accepted values, and reconciliation to the answers below. Result: **45 passed, 3 warnings, 0 failed.** The three warnings are the known issues above (397 missing customer IDs, 368 early clicks, 271 early impression rows).
 
The data has no order-to-click link, so attribution is inferred from customer, restaurant and time. This is an assumption, stated wherever naive ROAS appears.
 
---
 
## 3b. M2: The 15 questions
 
All answers are produced by `sql/answers_q1_q15.py`.
 
| # | Question | Answer |
|---|---|---|
| 1 | Total GMV | **₹440,228,493** (delivered, items value). Net of discount ₹425,555,587; customer paid ₹438,146,397. |
| 2 | Restaurants that ran Boost | **411** |
| 3 | Overall CTR | **2.29%** (served impressions); 3.52% on viewable |
| 4 | Share of clicks that led to an order | **5.25%** (24h, 42,243 of 804,876); 6.26% (3 days); 6.44% (7 days) |
| 5 | Total ad spend | **₹7,774,394.02** |
| 6 | ROAS the way sales measures it | **3.12x** (24h); 3.72x (3 days); 3.79x (7 days). Each order counted once. |
| 7 | City with highest CTR | **Ahmedabad, 3.33%** (Mumbai 2.80%; lowest Delhi 1.82%) |
| 8 | Cuisine converting clicks to orders best | **Pizza, 5.97%** (lowest Biryani 4.57%) |
| 9 | AOV after launch, Boost vs not | **₹573.55 vs ₹573.92: no difference.** Advertisers' own AOV was ₹583.56 before and ₹573.48 after campaign start, but that mixes in time trends. |
| 10 | Kolkata's lowest-GMV week | **Week 21 (24-30 Aug): ₹1,498,844, down ₹396,176 (-20.9%)** |
| 11 | Cancelled / payment-failed share | **3.95% / 1.59%** of 811,935 order attempts |
| 12 | Restaurant with the highest Boost spend | **Che Street Food Kitchen 93 (RCHE093), ₹40,783.67** |
| 13 | Share of ad spend from the top 10% of advertisers | **18.8%** (top 41 of 411; 19.3% if rounded up to 42) |
| 14 | All-India GMV, week 21 vs week 20 | **+₹114,736 (+0.67%)**: ₹17,249,386 to ₹17,364,122. The Kolkata dip is hidden in the national total. |
| 15 | Distinct customers who clicked, then ordered from that restaurant | **43,177** (any later delivered order, because the question gives no window); 34,483 within 24h; 39,927 within 7 days |
 
---
 
## 3c. M3: Incrementality
 
**Design.** Restaurants chose whether to buy Boost, so comparing advertisers with non-advertisers would be biased. The unit is **city by week**, using the staggered launch. In weeks 9-16 the four early cities have Boost and the five late cities do not. Weeks 17+ are excluded from the first test because the controls are treated by then. Outcome: log of weekly delivered orders, so the effect reads as a percentage.
 
Average weekly delivered orders per city: early cities 3,206 to 3,315 (+109); late cities 3,182 to 3,232 (+50). The extra growth of about 59 orders a week (1.8%) is the estimated Boost effect.
 
| Result | Value |
|---|---|
| Effect on orders | **+1.76%** (95% CI -0.40% to +3.98%, Welch interval on 4 vs 5 city changes) |
| Permutation test (all 126 labelings) | p = 0.127 |
| Cross-check, two-way fixed effects with rain and festivals | +2.0%, p = 0.008 (clustered on 9 cities, so over-confident; not the headline) |
| Incremental orders | about 1,839 (range -430 to 4,060) |
| Naive ROAS, same cities and weeks | 3.00x |
| **Incremental ROAS** | **0.55x** (range -0.13x to 1.22x) |
 
**Assumption checks**
 
| Check | Result |
|---|---|
| Parallel trends: early-minus-late gap in weeks 1-8 | Slope 0.0004 per week, p = 0.76 |
| Placebo launches at weeks 3-7 | Effects between -0.6% and +1.0%, all CIs include 0 |
| Leave one city out | Effect 1.3% to 2.4%, incremental ROAS 0.40x to 0.75x. Dropping Kolkata (a control that grew 4%) gives the highest, 2.4%. |
| Ramp-up | Weeks 9-12: +1.05% (0.42x). Weeks 13-16: +2.49% (0.65x). Each window uses its own orders and spend. |
| Replication: second launch (5 late cities, controls = 4 live cities) | +2.98% (0.97x) and +2.25% (0.74x). The controls are still ramping, so this is slightly conservative. |
 
**Limits.** Only 9 cities: the first-launch interval includes zero. The method measures the average city-level effect and cannot say which restaurants benefit. Campaigns started on staggered dates after launch, which dilutes the early-window effect. Revenue, not profit.
 
---
 
## 3d. M4: Week-21 root cause
 
**Decomposition** (Kolkata, week 20 to 21): GMV = sessions x attempts per session x delivery success x average order value, split with the log-mean method so the pieces add up exactly.
 
| Factor | Change | GMV contribution |
|---|---|---|
| Traffic (sessions) | 19,664 to 19,382 | -₹24K |
| Attempts per session | 0.179 to 0.180 | +₹6K |
| **Delivery success rate** | **94.9% to 77.6%** | **-₹341K** |
| Average order value | ₹567 to ₹554 | -₹37K |
| **Total** | ₹1,895,020 to ₹1,498,844 | **-₹396K** |
 
The other 8 cities rose ₹511K (+3.3%), almost entirely from traffic, with delivery success flat.
 
**Drill-down.** Android 7.4.0 had 618 payment failures in 1,374 attempts (**45.0%**); other Kolkata versions that week were at 1.1-1.6%. Within 7.4.0, **UPI failed 64.5%**; card 2.5%, wallet 1.0%, COD 4.2%. Failures run at 41-51% every day from 24 Aug and drop to 1.6% on 30 Aug when 7.4.1 replaces it. Kolkata's payment-failure rate went from 1.5% to 18.6%; other cities moved by less than 0.8 points.
 
**Correlation versus causation.** A segment that moves with the dip is only correlation. What makes the case causal is the combination of:
 
| Evidence | Rules out |
|---|---|
| Same city, same days: 7.4.0 users fail at 45%, others at 1-2% | Weather, a Kolkata-wide outage, demand |
| Starts the day 7.4.0 ships, ends the day 7.4.1 replaces it | Coincidental timing |
| Only UPI on 7.4.0 fails | A general payments failure |
| Other 8 cities flat; attempts per session flat | A national payment problem; customers wanting less |
 
**Size of the impact**
 
| Method | Lost GMV |
|---|---|
| Decomposition (success-rate term) | ₹340.5K |
| Bottom-up (excess failures x average order value) | ₹339.7K |
| Top-down (Kolkata's usual share of national GMV; noise band about ±₹99K) | ₹362.6K |
 
**Headline: about ₹340K, roughly 86% of the drop.** The first two methods use the same failure data, so the top-down figure is the more independent check. About ₹56K of the drop (lower traffic and order value) is **not explained** by the bug; heavier rain that week is one untested possibility. The data does not record retries, so the retry check is uninformative; week 22 shows no catch-up spike. The version number marks the code change, but engineering must confirm the defect itself.
 
---
 
## 3e. M5: Dashboards
 
Served by the same app. Ads team at `/`, restaurant view at `/static/restaurant.html`. Filter state is kept in the page link, so a filtered view can be shared (for example `/#w=21-21&c=Kolkata&tab=compare`).
 
**Ads-team dashboard**
- **Overview:** 9 KPI cards with change versus the previous period of equal length, and a weekly trend with a metric dropdown (GMV, orders, AOV, spend, clicks, CTR, conversion, naive ROAS, cost per click, failure rate, cancellation rate) and launch markers.
- **Compare:** rank cities and cuisines by any metric; click a bar to add it to the filters.
- **Incrementality:** naive vs incremental ROAS with the confidence interval, early vs late cities as an index or average, and the reading of the result.
- **Week-21 investigation:** Kolkata weekly GMV, daily failure rate by app version, failures by payment method.
- **Alerts:** the anomaly-detector backtest.
- **Ask the analyst:** the text-to-SQL box with example questions.
- **Filters** (Overview and Compare): week range, month, presets, city chips, cuisine chips. Incrementality, week-21 and alerts are fixed analyses and are not filtered, because the difference-in-differences needs all 9 cities and a fixed window.
 
**Restaurant dashboard:** pick a restaurant by city, cuisine or name; choose a period; see spend, clicks, impressions, cost per click against bid, CTR, orders after a click, a benchmark against the restaurant's city and all advertisers, four weekly charts, and a note applying the platform-wide incremental ROAS to the restaurant's spend. That note is a platform average, not a measurement for that restaurant, and it is order value, not profit.
 
Dashboard inputs are validated against allow-lists before reaching SQL, and every query goes through the same read-only validator as the analyst.
 
---
 
## 3f. M6: AI analyst
 
**Design.** A rule-based text-to-SQL agent with **no LLM and no API key**. `semantic_layer.yaml` defines every metric once (for example ROAS = attributed GMV / ad spend, CTR = clicks / served impressions) so the analyst never improvises a definition. `agent/engine.py` detects the metric, the breakdown, the filters and the weeks, builds SQL on the flat `sem_*` tables, runs it, and returns the answer, the number, the SQL and a chart. Questions that need custom logic have dedicated handlers (Kolkata's lowest week, status shares, top decile, distinct customers, the week-21 explanation, incremental ROAS). The semantic layer is exactly what would be handed to an LLM later.
 
**API contract**
 
```
POST /api/ask   {"question": "..."}
-> {"answer": "<text>", "value": <number | label | null>, "sql": "<SQL run>", "chart": {...} | null}
```
 
`chart` is an extra field for the UI. Ratios are returned as fractions in `value`, with the percentage in the answer text.
 
**Safety (read-only, four layers)**
1. The question is screened for write intent (delete, update, drop, insert and similar) and refused before anything runs.
2. Every generated query must be a single `SELECT` or `WITH`.
3. Forbidden keywords and non-allow-listed tables are rejected.
4. The database connection itself is opened read-only.
 
**Asks when ambiguous.** "ROAS" without a qualifier asks whether naive or incremental is meant and shows both. Relative dates ("last month") ask for a week number. A question with no recognisable metric lists what the analyst can answer.
 
**Accuracy**
- Own test set (`agent/test_agent.py`, 23 questions: the original 20 plus the three regression tests below): **23/23.** Caveat: I wrote these questions and took their expected values from the same analysis, so this measures that the analyst reproduces known answers, not how it generalises.
- Unseen-phrasing stress test (`agent/stress_test.py`, 20 questions): **18/20 on the first run, 20/20 after fixing the two failures below.** Caveat: I tuned the rules on these questions, so the 20/20 is no longer an independent test.
 
**Known failures (found, diagnosed and fixed)**
 
| Question | What it answered | Cause | Fix |
|---|---|---|---|
| **"top 5 restaurants by ad spend"** | Total ad spend (₹7.77M) with no warning | The restaurant pattern matched "top restaurants" but not "top 5 restaurants", so no breakdown was detected and it fell back to the overall total. Confident and silent, the worst kind of error. | Pattern accepts a number; the row limit follows the N in the question; regression test added |
| **"Compare payment failure rate in Kolkata week 20 vs week 21"** | Right numbers, direction reversed (the rate rose from 1.50% to 18.59% but was reported as falling) | "vs" ordering was never handled, only "from week" | First week is the baseline for "A vs B". For rates, `value` is now the percentage-point change (+17.09 pp) |
| **"How many orders were cancelled in Kolkata?"** | The cancellation rate (4.04%), not a count | "cancel" matched the rate metric first and nothing looked at "how many" | Count-intent rule maps "how many" and "number of" to the count metric unless the question says rate, share or percent |
 
**The lesson:** a rule-based analyst matches keywords, not intent. A safer design would echo what it understood or ask when it sees a ranking word but no breakdown it recognises, and an LLM on top of the same semantic layer would handle phrasing better.
 
---
 
## 3g. Bonus: payment-failure anomaly detector
 
`sql/anomaly_alerts.py`. For each day x city x platform x app version, alert when the failure rate is at least 3x the city's trailing 28-day rate (today excluded), at least 8%, one-sided z of 4 or more, with at least 30 attempts and 10 failures. Consecutive alert days merge into one incident.
 
**Backtest:** 4,542 segment-days checked, **one incident** (Kolkata, Android 7.4.0, 24-29 Aug, 6 alert days), no false alarms. Estimated lost GMV ₹339.8K, of which ₹315.6K fell after the first alert day, so a day-one alert could in principle have saved up to about 93% of it. Shown on the dashboard under Alerts and stored in the `anomaly_alerts` table.
 
**Limits:** the thresholds were set after seeing this incident, so zero false alarms is in-sample; the saving is an upper bound (it assumes an instant fix); the trailing baseline drifts upward during a long incident; it is a backtest and not a scheduled live alert. Next step: run it daily and post to Slack or email.
 
Not built: budget optimiser, forecast.
 
---
 
## 4. Targeting analysis (supports the readout)
 
`sql/targeting.py`. All figures are **naive** attributed returns, which overstate (3.1x naive against about 0.55x incremental), so they show where to test first, not where Boost is proven to work.
 
| Segment | Finding |
|---|---|
| Restaurant rating | Click-to-order conversion 3.0% below 3.8 stars, 4.6% at 3.8-4.2, 5.9% at 4.2+. The 4.2+ band already takes 57% of spend. |
| Cuisine | Naive ROAS from 4.83x (Pizza) to 1.81x (Street Food). Conversion is similar, so the gap is mainly order value. |
| City | Naive ROAS from 2.81x (Pune) to 3.83x (Jaipur): modest spread. |
| CPC bid band | Conversion 5.8% at bids of ₹8-10, 4.8% at ₹10-12, 5.2% above ₹12: higher bids do not buy better clicks. |
 
---
 
## 5. Limitations (read before relying on any number)
 
- **Only 9 cities.** The first-launch confidence interval includes zero; the permutation p-value is 0.127.
- **Attribution is inferred.** There is no order-to-click link. Naive ROAS moves with the window (3.12x at 24h, 3.79x at 7 days); the incremental estimate does not depend on it.
- **Revenue, not profit.** Margin, commission and repeat orders are not in the data.
- **The 0.55x is an average over all advertisers.** The method cannot say which restaurants benefit.
- **Week-21 cause:** strong evidence for the Android 7.4.0 UPI flow, but engineering must confirm the defect. About ₹56K of the drop is unexplained.
- **The analyst is rule-based.** It handles the phrasings it was written and tested for; unusual wording may get a clarifying question or a wrong metric. Its accuracy figures are on questions I wrote and then tuned against.
- **Saved results.** `analysis_results` is filled from `data/results_did.json` and `data/results_week21.json`. If the analysis is rerun, rerun `build_semantic_tables.py` and `build_deploy_db.py`. A few explanatory sentences in the analyst's week-21 answer and in the dashboard text (for example "45%", "UPI 64%") are written into the code and would need editing if the analysis changed.
- **Hosting.** The live app runs on a free tier that sleeps after inactivity; the first request after a pause can take up to a minute.