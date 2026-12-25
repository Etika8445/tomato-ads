# Tomato Ads: is restaurant advertising actually incremental?

**Live app:** https://tomato-ads-7esg.onrender.com/ (analyst: POST /api/ask, docs: /docs)
**Executive readout (PDF):** docs/executive_readout.pdf

## Headline findings
- Sales' 3x ROAS reproduces as a *naive* number: 3.12x overall (24h attribution), 3.00x in the DiD window.
- Difference-in-differences on the staggered rollout gives **+1.8% orders** (95% CI -0.4% to +4.0%),
  i.e. **incremental ROAS 0.55x** (CI -0.13x to 1.22x). The second launch replicates it (+2.3% to +3.0%).
  Incremental ROAS is revenue-based, not profit.
- The week-21 Kolkata dip (-₹396K, -20.9%) is a payment bug: Android 7.4.0 UPI failed 64.5% of the time.
  About **₹340K** lost (bottom-up ₹340K, top-down ₹363K). All-India GMV still rose 0.67%.

## Repo layout
| Path | Purpose |
|---|---|
| `sql/` | Load, profile, data-quality, staging, marts, DiD, week-21 scripts |
| `docs/metric_definitions.md`, `docs/data_dictionary.md` | Metric definitions and ambiguity decisions |
| `semantic_layer.yaml` | Metric/dimension definitions used by the analyst |
| `agent/` | Rule-based text-to-SQL analyst, tests |
| `app.py`, `dashboards.py`, `static/` | API and the two dashboards |
| `data/tomato_deploy.duckdb` | Slim database used by the live app |

## Rebuild
1. Put the CSVs in `data/raw/`.
2. Run in order: `load_data.py`, `build_staging.py`, `build_attribution.py`, `build_marts.py`,
   `build_semantic_tables.py`, `build_deploy_db.py`.
3. `uvicorn app:app --port 8000`

## M1 data model and tests
Star schema (dim_city, dim_date, dim_restaurant, dim_campaign, dim_city_calendar; fct_orders, fct_clicks,
fct_impressions, fct_sessions, fct_attributed_orders). 45 tests pass, 3 documented warnings, 0 failures
(unique, not null, relationships, accepted values, reconciliation to answers).

## M2 answers to the 15 questions
| # | Question | Answer |
|---|---|---|
| 1 | Total GMV | ₹440,228,493 (delivered, items value) |
| 2 | Restaurants that ran Boost | 411 |
| 3 | Overall CTR | 2.29% (served); 3.52% viewable |
| 4 | Clicks leading to an order | 5.25% (24h); 6.26% (3 days); 6.44% (7 days) |
| 5 | Total ad spend | ₹7,774,394.02 |
| 6 | ROAS the way sales measures it | 3.12x (24h); 3.72x (3 days); 3.79x (7 days) |
| 7 | City with highest CTR | Ahmedabad, 3.33% |
| 8 | Cuisine converting best | Pizza, 5.97% |
| 9 | AOV after launch, Boost vs not | ₹573.55 vs ₹573.92: no difference |
| 10 | Kolkata lowest GMV week | Week 21 (24-30 Aug), ₹1,498,844, down ₹396,176 (-20.9%) |
| 11 | Cancelled / payment failed | 3.95% / 1.59% of order attempts |
| 12 | Top Boost spender | Che Street Food Kitchen 93 (RCHE093), ₹40,783.67 |
| 13 | Top 10% advertisers' share of spend | 18.8% (top 41 of 411); 19.3% if top 42 |
| 14 | All-India GMV, week 21 vs 20 | +₹114,736 (+0.67%) |
| 15 | Distinct customers: click then order | 43,177 (any later delivered order); 34,483 within 24h |

SQL for each is in `sql/q1_q5.py`, `sql/build_attribution.py`, `sql/q7_q15.py`.
Q15 has no time window in the question, so the headline is unbounded. The 24h figure is shown alongside.

## M6 analyst accuracy
- Own test set (`agent/test_agent.py`): 21/21 after the fix below.
  Caveat: I wrote these questions and took their expected values from the same analysis, so this
  measures reproduction, not generalisation.
- Unseen-phrasing stress test (`agent/stress_test.py`, 20 questions): 18/20 on first run; 20/20 after fixing the two failures below. 
  Caveat: I tuned the rules on these questions, so the 20/20 is no longer an independent test.
- Safety: SELECT-only validator, table allowlist, read-only database connection, write requests refused.
- Ambiguity: "ROAS" without a qualifier asks naive vs incremental; relative dates ("last month") ask for a week number.

### Known failure (found and fixed)
- **Question:** "How many orders were cancelled in Kolkata?"
- **Wrong answer:** 4.04%, the cancellation rate, not a count of orders.
- **Cause:** the analyst picks the metric by keyword. "cancel" matched the `cancel_rate` metric first, and nothing
  looked at "how many", which asks for a count.
- **Fix:** a count-intent rule maps "how many" and "number of" to the count metric (`cancelled_orders`,
  `failed_payments`) unless the question says rate, share or percent. A test case was added.
- **Lesson:** a rule-based analyst matches keywords, not intent. An LLM would handle this better, and the
  semantic layer is ready to be given to one.

## Bonus: payment-failure anomaly detector
- Rule (`sql/anomaly_alerts.py`): for each day x city x platform x app version, alert when the failure rate is at
  least 3x the city's trailing 28-day rate (floored at 0.5% in code), at least 8%, one-sided z of 4 or more, with
  at least 30 attempts and 10 failures.
- Backtest: 4,542 segment-days, one incident (Kolkata Android 7.4.0, 24–29 Aug 2026, 6 days), no false alarms.
  Estimated lost GMV ₹339.8K, of which ₹315.6K fell after the first alert day.
- Limits: thresholds were set after seeing this incident, so zero false alarms is in-sample; the saving is an upper
  bound (instant fix assumed); the trailing baseline is city-level (not version-specific) and drifts upward in long
  incidents; it is a backtest, not a scheduled live alert. Next step: run it daily (and copy `anomaly_alerts` into
  `data/tomato_deploy.duckdb` during builds) and post to Slack or email.
- Shown live on the ads dashboard (card "Payment-failure alerts" via `/api/dash/alerts`).

## Method notes and limits
- Attribution is inferred (customer + restaurant + 24h after click); the data has no order-to-click link.
- Only 9 cities, so DiD intervals are wide; permutation p = 0.127; the regression p = 0.008 is over-confident with 9 clusters.
- The analyst is rule-based (no LLM). The semantic layer can be handed to an LLM later.