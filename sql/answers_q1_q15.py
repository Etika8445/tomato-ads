"""Answers to the 15 business questions. Single source of truth for the SQL.

    python sql/answers_q1_q15.py              runs every query, prints the answers, checks them against the values
                                              verified earlier, and writes docs/answers.md (answer + SQL + result)
    python sql/answers_q1_q15.py --no-doc     print only
    python sql/answers_q1_q15.py path/to.duckdb   use another database file

Needs build_staging.py and build_intermediate.py to have run (reads stg_* and click_order_pairs)."""
import os, sys, textwrap, datetime
import duckdb

args = [a for a in sys.argv[1:] if not a.startswith("--")]
DB = args[0] if args else "data/tomato.duckdb"
WRITE_DOC = "--no-doc" not in sys.argv
con = duckdb.connect(DB, read_only=True)


def run(sql):
    res = con.execute(sql)
    return [d[0] for d in res.description], res.fetchall()


LAUNCH = """(VALUES ('Bengaluru',DATE '2026-06-01'),('Hyderabad',DATE '2026-06-01'),
    ('Pune',DATE '2026-06-01'),('Chennai',DATE '2026-06-01'),
    ('Mumbai',DATE '2026-07-27'),('Delhi',DATE '2026-07-27'),('Kolkata',DATE '2026-07-27'),
    ('Ahmedabad',DATE '2026-07-27'),('Jaipur',DATE '2026-07-27')) AS t(city, launch_date)"""

inr = lambda v: f"₹{float(v):,.0f}"
inr2 = lambda v: f"₹{float(v):,.2f}"
pct = lambda v, d=2: f"{float(v) * 100:.{d}f}%"

WINDOWS = [("24h (headline)", 24), ("3 days", 72), ("7 days", 168)]

# Each question: id, text, how it is defined, list of (label, SQL), headline(results) -> str.
# results[i] is (columns, rows) for query i.
Q = []


def add(qid, text, definition, queries, headline):
    Q.append(dict(id=qid, text=text, definition=definition, queries=queries, headline=headline))


add(1, "What was total GMV over the six months?",
    "GMV = items value of **delivered** orders (before discounts and delivery fees). Alternates are shown.",
    [("GMV, three definitions", """
SELECT ROUND(SUM(items_value_inr),0) AS gmv_items,
       ROUND(SUM(items_value_inr - discount_inr),0) AS gmv_net_of_discount,
       ROUND(SUM(items_value_inr - discount_inr + delivery_fee_inr),0) AS gmv_customer_paid,
       COUNT(*) AS delivered_orders
FROM stg_orders WHERE status = 'delivered'""")],
    lambda r: f"**{inr(r[0][1][0][0])}** (delivered, items value). Net of discount {inr(r[0][1][0][1])}; "
              f"customer paid {inr(r[0][1][0][2])}; {int(r[0][1][0][3]):,} delivered orders.")

add(2, "How many restaurants ran Boost at least once?",
    "A restaurant with a campaign. The count of restaurants with at least one click is shown alongside.",
    [("Restaurants with a campaign / with clicks", """
SELECT (SELECT COUNT(DISTINCT restaurant_id) FROM stg_campaigns) AS with_campaign,
       (SELECT COUNT(DISTINCT restaurant_id) FROM stg_clicks) AS with_clicks""")],
    lambda r: f"**{int(r[0][1][0][0])}** restaurants have a campaign; {int(r[0][1][0][1])} have at least one click.")

add(3, "What is the overall CTR of Boost?",
    "CTR = clicks / **served** impressions. CTR on viewable impressions is shown alongside.",
    [("CTR", """
SELECT (SELECT COUNT(*) FROM stg_clicks) AS clicks,
       SUM(impressions) AS served, SUM(viewable_impressions) AS viewable,
       ROUND((SELECT COUNT(*) FROM stg_clicks) / SUM(impressions), 5) AS ctr_served,
       ROUND((SELECT COUNT(*) FROM stg_clicks) / SUM(viewable_impressions), 5) AS ctr_viewable
FROM stg_impressions""")],
    lambda r: f"**{pct(r[0][1][0][3])}** on served impressions ({int(r[0][1][0][0]):,} clicks / {int(r[0][1][0][1]):,} impressions); "
              f"{pct(r[0][1][0][4])} on viewable impressions.")

add(4, "What share of Boost clicks led to an order?",
    "A click leads to an order if the same customer orders (delivered) from the same restaurant within **24 hours** after it. "
    "3-day and 7-day windows shown as sensitivity.",
    [(f"Share of clicks converting, window {lab}", f"""
SELECT (SELECT COUNT(*) FROM stg_clicks) AS clicks,
       COUNT(DISTINCT click_id) AS converted,
       ROUND(COUNT(DISTINCT click_id) / (SELECT COUNT(*) FROM stg_clicks), 5) AS share
FROM click_order_pairs WHERE gap_hrs <= {h}""") for lab, h in WINDOWS],
    lambda r: f"**{pct(r[0][1][0][2])}** within 24h ({int(r[0][1][0][1]):,} of {int(r[0][1][0][0]):,} clicks); "
              f"{pct(r[1][1][0][2])} within 3 days; {pct(r[2][1][0][2])} within 7 days.")

add(5, "What was total ad spend?",
    "Sum of `cost_inr` over every click (what restaurants paid for Boost clicks).",
    [("Total ad spend", "SELECT ROUND(SUM(cost_inr),2) AS spend_inr, COUNT(*) AS clicks FROM stg_clicks")],
    lambda r: f"**{inr2(r[0][1][0][0])}** across {int(r[0][1][0][1]):,} clicks.")

add(6, "What is the ROAS of Boost the way sales measures it?",
    "Naive ROAS = revenue of orders attributed to a click (24h, each order counted once) / ad spend. Not causal; "
    "see the incrementality analysis for the incremental figure.",
    [(f"Naive ROAS, window {lab}", f"""
WITH a AS (SELECT DISTINCT order_id, items_value_inr FROM click_order_pairs WHERE gap_hrs <= {h}),
     s AS (SELECT SUM(cost_inr) AS spend FROM stg_clicks)
SELECT COUNT(*) AS attributed_orders,
       ROUND(SUM(items_value_inr),0) AS attributed_revenue,
       ROUND((SELECT spend FROM s),0) AS spend,
       ROUND(SUM(items_value_inr) / (SELECT spend FROM s), 3) AS roas
FROM a""") for lab, h in WINDOWS],
    lambda r: f"**{float(r[0][1][0][3]):.2f}x** at 24h ({int(r[0][1][0][0]):,} orders, {inr(r[0][1][0][1])} revenue); "
              f"{float(r[1][1][0][3]):.2f}x at 3 days; {float(r[2][1][0][3]):.2f}x at 7 days.")

add(7, "Which city has the highest CTR?",
    "City = the restaurant's city (from `restaurants`). CTR = clicks / served impressions.",
    [("CTR by city", """
WITH cl AS (SELECT r.city, COUNT(*) AS clicks FROM stg_clicks c
            JOIN stg_restaurants r USING (restaurant_id) GROUP BY 1),
     im AS (SELECT r.city, SUM(i.impressions) AS imps, SUM(i.viewable_impressions) AS viewable
            FROM stg_impressions i JOIN stg_campaigns m USING (campaign_id)
            JOIN stg_restaurants r USING (restaurant_id) GROUP BY 1)
SELECT cl.city, cl.clicks, im.imps,
       ROUND(cl.clicks / im.imps, 5) AS ctr_served,
       ROUND(cl.clicks / im.viewable, 5) AS ctr_viewable
FROM cl JOIN im USING (city) ORDER BY ctr_served DESC""")],
    lambda r: f"**{r[0][1][0][0]}**, {pct(r[0][1][0][3])} (next: {r[0][1][1][0]} {pct(r[0][1][1][3])}; "
              f"lowest: {r[0][1][-1][0]} {pct(r[0][1][-1][3])}).")

add(8, "Which cuisine converts clicks to orders best?",
    "Conversion = delivered order from the same customer at that restaurant within 24h of the click.",
    [("Conversion by cuisine (24h)", """
SELECT r.cuisine, COUNT(*) AS clicks, COUNT(DISTINCT p.click_id) AS converted,
       ROUND(COUNT(DISTINCT p.click_id) / COUNT(*), 5) AS conv_rate
FROM stg_clicks c
JOIN stg_restaurants r USING (restaurant_id)
LEFT JOIN click_order_pairs p ON p.click_id = c.click_id AND p.gap_hrs <= 24
GROUP BY 1 ORDER BY conv_rate DESC""")],
    lambda r: f"**{r[0][1][0][0]}**, {pct(r[0][1][0][3])} (next: {r[0][1][1][0]} {pct(r[0][1][1][3])}; "
              f"lowest: {r[0][1][-1][0]} {pct(r[0][1][-1][3])}).")


def q9_headline(r):
    a = {row[0]: row for row in r[0][1]}
    b = {row[0]: row for row in r[1][1]}
    yes, no = a["ran Boost"], a["never ran Boost"]
    aft, bef = b["after campaign start"], b["before campaign start"]
    gap = (float(yes[2]) / float(no[2]) - 1) * 100
    verdict = "**No meaningful difference.**" if abs(gap) < 2 else f"**Different by {gap:+.1f}%.**"
    return (f"{verdict} After launch, AOV is {inr2(yes[2])} at restaurants that ran Boost vs "
            f"{inr2(no[2])} at those that never did ({gap:+.2f}%). Advertisers' own AOV was "
            f"{inr2(bef[2])} before and {inr2(aft[2])} after their campaign start, but that comparison mixes in time trends. "
            f"Both are raw comparisons, not causal.")


add(9, "After launch, is the average order value different at restaurants that ran Boost?",
    "AOV of delivered orders on or after the city's launch date, restaurants that ran Boost vs restaurants that never did "
    "(selection bias: advertisers chose to advertise). A before/after comparison for advertisers is shown too.",
    [("AOV after city launch, Boost vs never", f"""
WITH launch AS (SELECT * FROM {LAUNCH})
SELECT CASE WHEN m.restaurant_id IS NULL THEN 'never ran Boost' ELSE 'ran Boost' END AS grp,
       COUNT(*) AS orders, ROUND(AVG(o.items_value_inr),2) AS aov
FROM stg_orders o JOIN launch l USING (city)
LEFT JOIN (SELECT DISTINCT restaurant_id FROM stg_campaigns) m USING (restaurant_id)
WHERE o.status = 'delivered' AND o.order_date >= l.launch_date
GROUP BY 1"""),
     ("AOV of advertisers, before vs after their campaign start", """
SELECT CASE WHEN o.order_date >= m.start_date THEN 'after campaign start' ELSE 'before campaign start' END AS period,
       COUNT(*) AS orders, ROUND(AVG(o.items_value_inr),2) AS aov
FROM stg_orders o JOIN stg_campaigns m USING (restaurant_id)
WHERE o.status = 'delivered' GROUP BY 1""")],
    q9_headline)

add(10, "Which week had the lowest GMV in Kolkata, and by how much did it fall?",
    "Weeks are Monday-start from 6 Apr 2026. Fall = GMV minus the previous week's GMV.",
    [("Lowest Kolkata weeks", """
WITH w AS (SELECT week_num, SUM(items_value_inr) AS gmv FROM stg_orders
           WHERE city = 'Kolkata' AND status = 'delivered' GROUP BY 1)
SELECT week_num, ROUND(gmv,0) AS gmv,
       ROUND(gmv - LAG(gmv) OVER (ORDER BY week_num),0) AS change_vs_prev,
       ROUND(gmv / LAG(gmv) OVER (ORDER BY week_num) - 1, 4) AS pct_change
FROM w ORDER BY gmv ASC LIMIT 5""")],
    lambda r: f"**Week {int(r[0][1][0][0])}**: {inr(r[0][1][0][1])}, down {inr(abs(float(r[0][1][0][2])))} "
              f"({pct(r[0][1][0][3], 1)}) vs the previous week.")

add(11, "What share of orders were cancelled, and what share failed at payment?",
    "Share of all deduplicated order attempts.",
    [("Status shares", """
SELECT COUNT(*) AS attempts,
       ROUND(COUNT(*) FILTER (WHERE status = 'cancelled') / COUNT(*), 5) AS cancelled_share,
       ROUND(COUNT(*) FILTER (WHERE status = 'payment_failed') / COUNT(*), 5) AS payment_failed_share
FROM stg_orders""")],
    lambda r: f"**{pct(r[0][1][0][1])} cancelled, {pct(r[0][1][0][2])} failed at payment** (of {int(r[0][1][0][0]):,} order attempts).")

add(12, "Which restaurant spent the most on Boost, and how much?",
    "Total `cost_inr` over the restaurant's clicks.",
    [("Top spenders", """
SELECT c.restaurant_id, r.name, r.city, ROUND(SUM(c.cost_inr),2) AS spend, COUNT(*) AS clicks
FROM stg_clicks c JOIN stg_restaurants r USING (restaurant_id)
GROUP BY 1,2,3 ORDER BY spend DESC LIMIT 3""")],
    lambda r: f"**{r[0][1][0][1]} ({r[0][1][0][0]}), {r[0][1][0][2]}: {inr2(r[0][1][0][3])}** ({int(r[0][1][0][4]):,} clicks).")

add(13, "What share of all ad spend comes from the top 10% of advertisers?",
    "10% of 411 advertisers = 41.1, so the top 41 (rounded down) is the headline; the top 42 is shown alongside.",
    [(f"Spend share of the top {k} advertisers", f"""
WITH s AS (SELECT restaurant_id, SUM(cost_inr) AS spend FROM stg_clicks GROUP BY 1),
     r AS (SELECT spend, ROW_NUMBER() OVER (ORDER BY spend DESC) AS rk FROM s)
SELECT COUNT(*) FILTER (WHERE rk <= {k}) AS advertisers_in_top,
       ROUND(SUM(spend) FILTER (WHERE rk <= {k}) / SUM(spend), 4) AS share FROM r""") for k in (41, 42)],
    lambda r: f"**{pct(r[0][1][0][1], 1)}** (top {int(r[0][1][0][0])}); {pct(r[1][1][0][1], 1)} if rounded up to the top {int(r[1][1][0][0])}. "
              + ("Spend is spread out, not concentrated." if float(r[0][1][0][1]) < 0.3 else "Spend is concentrated in a few advertisers."))

add(14, "How did all-India GMV change in week 21 compared with week 20?",
    "Delivered GMV, all cities. Week 21 = 24-30 Aug.",
    [("All-India GMV, week 20 vs 21", """
WITH w AS (SELECT week_num, SUM(items_value_inr) AS gmv FROM stg_orders
           WHERE status = 'delivered' AND week_num IN (20,21) GROUP BY 1)
SELECT MAX(gmv) FILTER (WHERE week_num = 20) AS wk20, MAX(gmv) FILTER (WHERE week_num = 21) AS wk21,
       ROUND(MAX(gmv) FILTER (WHERE week_num = 21) - MAX(gmv) FILTER (WHERE week_num = 20),0) AS change,
       ROUND(MAX(gmv) FILTER (WHERE week_num = 21) / MAX(gmv) FILTER (WHERE week_num = 20) - 1, 4) AS pct_change
FROM w""")],
    lambda r: f"**{'+' if float(r[0][1][0][2]) >= 0 else '-'}{inr(abs(float(r[0][1][0][2])))} ({float(r[0][1][0][3]) * 100:+.2f}%)**: "
              f"{inr(r[0][1][0][0])} to {inr(r[0][1][0][1])}."
              + (" National GMV did not fall, so any city-level dip (see Q10) is hidden in the total." if float(r[0][1][0][2]) >= 0 else ""))

add(15, "How many distinct customers clicked an ad and then ordered from that restaurant?",
    "The question gives no time window, so the headline is **any later delivered order** (after the customer's first click "
    "at that restaurant). The stricter 24-hour and 7-day versions are shown alongside.",
    [("Any later delivered order", """
WITH fc AS (SELECT customer_id, restaurant_id, MIN(click_ts) AS first_click
            FROM stg_clicks WHERE customer_id IS NOT NULL GROUP BY 1,2)
SELECT COUNT(DISTINCT fc.customer_id) AS customers
FROM fc JOIN stg_orders o
  ON o.customer_id = fc.customer_id AND o.restaurant_id = fc.restaurant_id
 AND o.status = 'delivered' AND o.order_ts >= fc.first_click""")] +
    [(f"Order {lab} after a click", f"SELECT COUNT(DISTINCT customer_id) AS customers FROM click_order_pairs WHERE gap_hrs <= {h}")
     for lab, h in [("within 24h", 24), ("within 7 days", 168)]],
    lambda r: f"**{int(r[0][1][0][0]):,}** (any later delivered order); {int(r[1][1][0][0]):,} within 24h; "
              f"{int(r[2][1][0][0]):,} within 7 days.")

# Values verified earlier in the project (full database). The script reports MATCH or DIFFERS per question.
EXPECTED = {
    1: ("GMV", lambda r: float(r[0][1][0][0]), 440228493, 0.5),
    2: ("restaurants", lambda r: float(r[0][1][0][0]), 411, 0),
    3: ("CTR served", lambda r: float(r[0][1][0][3]), 0.02294, 0.00001),
    4: ("24h share", lambda r: float(r[0][1][0][2]), 0.05248, 0.00001),
    5: ("spend", lambda r: float(r[0][1][0][0]), 7774394.02, 0.01),
    6: ("naive ROAS 24h", lambda r: float(r[0][1][0][3]), 3.124, 0.001),
    7: ("top city", lambda r: r[0][1][0][0], "Ahmedabad", None),
    8: ("top cuisine", lambda r: r[0][1][0][0], "Pizza", None),
    10: ("week", lambda r: int(r[0][1][0][0]), 21, 0),
    11: ("cancelled share", lambda r: float(r[0][1][0][1]), 0.03949, 0.00001),
    12: ("top spender", lambda r: r[0][1][0][0], "RCHE093", None),
    13: ("top-41 share", lambda r: float(r[0][1][0][1]), 0.1883, 0.0001),
    14: ("change", lambda r: float(r[0][1][0][2]), 114736, 0.5),
    15: ("any later order", lambda r: float(r[0][1][0][0]), 43177, 0),
}


def md_table(cols, rows, limit=12):
    def cell(v):
        if isinstance(v, float):
            return f"{v:,.5f}".rstrip("0").rstrip(".") if abs(v) < 100 else f"{v:,.2f}".rstrip("0").rstrip(".")
        if isinstance(v, int):
            return f"{v:,}"
        return str(v)
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for row in rows[:limit]:
        out.append("| " + " | ".join(cell(v) for v in row) + " |")
    if len(rows) > limit:
        out.append(f"| *{len(rows) - limit} more rows not shown* |" + " |" * (len(cols) - 1))
    return "\n".join(out)


doc = [f"""# Answers to the 15 business questions

Every answer below is produced by [`sql/answers_q1_q15.py`](../sql/answers_q1_q15.py), which runs the queries shown here against
the staging tables and writes this file. Definitions (GMV, attribution window, week, city, impressions) are explained in
[`metric_definitions.md`](metric_definitions.md). Generated {datetime.date.today().isoformat()}.

**Conventions.** GMV = items value of delivered orders. A click leads to an order if the same customer orders (delivered) from the
same restaurant within 24 hours. Weeks are Monday-start from 6 Apr 2026 (week 21 = 24-30 Aug). City comes from the restaurant,
never from the raw order text. Orders are deduplicated by `order_id`.

| # | Question | Answer |
|---|---|---|"""]
body = []
mismatch = 0
print(f"Database: {DB}\n")
for item in Q:
    results = [run(sql) for _, sql in item["queries"]]
    headline = item["headline"](results)
    doc.append(f"| {item['id']} | {item['text']} | {headline} |")
    body.append(f"\n---\n\n## Q{item['id']}. {item['text']}\n\n**Answer:** {headline}\n\n**Definition:** {item['definition']}\n")
    for (label, sql), (cols, rows) in zip(item["queries"], results):
        body.append(f"\n*{label}*\n\n```sql\n{textwrap.dedent(sql).strip()}\n```\n\n{md_table(cols, rows)}\n")
    print(f"Q{item['id']:>2}. {item['text']}\n      {headline.replace('**', '')}")
    if item["id"] in EXPECTED:
        name, getter, want, tol = EXPECTED[item["id"]]
        got = getter(results)
        ok = (got == want) if tol is None else abs(got - want) <= tol
        mismatch += (not ok)
        print(f"      check vs verified value ({name}): {'MATCH' if ok else f'DIFFERS: got {got}, verified {want}'}")

print(f"\nChecks against verified values: {len(EXPECTED) - mismatch}/{len(EXPECTED)} match")
if WRITE_DOC:
    os.makedirs("docs", exist_ok=True)
    with open("docs/answers.md", "w", encoding="utf-8") as f:
        f.write("\n".join(doc) + "\n" + "".join(body))
    print("wrote docs/answers.md")
con.close()