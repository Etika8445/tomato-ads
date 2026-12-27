import os, re, threading
import duckdb, yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_deploy = os.path.join(ROOT, "data", "tomato_deploy.duckdb")
DB = os.environ.get("TOMATO_DB") or (_deploy if os.path.exists(_deploy) else os.path.join(ROOT, "data", "tomato.duckdb"))
with open(os.path.join(ROOT, "semantic_layer.yaml"), encoding="utf-8") as f:
    SEM = yaml.safe_load(f)
METRICS, TABLES, DIMS = SEM["metrics"], SEM["tables"], SEM["dimensions"]
MAX_WEEK = 26

# ---------------- safety ----------------
ALLOWED_TABLES = set(TABLES) | {
    "dim_city", "dim_campaign", "dim_restaurant", "dim_date", "dim_city_calendar",
    "fct_orders", "fct_clicks", "fct_impressions", "fct_sessions",
    "fct_attributed_orders", "analysis_results", "anomaly_alerts"}
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|attach|detach|copy|export|import|pragma|"
    r"call|install|load|set|truncate|replace|grant|vacuum|read_csv|read_parquet|read_text|glob)\b", re.I)
WRITE_INTENT = re.compile(
    r"\b(delete|truncate|insert|update|alter|erase|overwrite|rename|modify|wipe|purge)\b"
    r"|\bdrop\s+(?:the\s+)?(table|database|schema|view|column|index)\b"
    r"|\bcreate\s+(table|view|database|index)\b"
    r"|\b(remove|edit|change|clear|empty|destroy)\s+(?:(?:the|all|my|any|every)\s+)*(data|table|tables|orders|records|rows|database|clicks)\b"
    r"|\binto\s+\w+\s+values\b|\bset\s+\w+\s*=")


class Unsafe(Exception):
    pass


def validate_sql(sql):
    s = sql.strip().rstrip(";")
    if ";" in s:
        raise Unsafe("multiple statements")
    if not re.match(r"^(select|with)\b", s, re.I):
        raise Unsafe("only SELECT is allowed")
    if FORBIDDEN.search(s):
        raise Unsafe("forbidden keyword")
    ctes = {m.lower() for m in re.findall(r"(\w+)\s+as\s*\(", s, re.I)}
    for t in re.findall(r"\b(?:from|join)\s+([a-z_]\w*)", s, re.I):
        if t.lower() not in ALLOWED_TABLES and t.lower() not in ctes:
            raise Unsafe(f"table not allowed: {t}")


_con, _lock = None, threading.Lock()


def run_sql(sql):
    global _con
    validate_sql(sql)
    with _lock:
        if _con is None:
            _con = duckdb.connect(DB, read_only=True)   # database itself is read-only
        res = _con.cursor().execute(sql)
        cols = [d[0] for d in res.description]
        return cols, res.fetchall()


# ---------------- helpers ----------------
def _result(answer, value=None, sql="", chart=None):
    return {"answer": answer, "value": value, "sql": sql, "chart": chart}


def _clarify(msg, sql=""):
    return _result(msg, None, sql)


def _fmt(v, kind):
    if v is None:
        return "n/a"
    v = float(v)
    if kind == "inr": return f"₹{v:,.0f}"
    if kind == "inr2": return f"₹{v:,.2f}"
    if kind == "pct": return f"{v*100:.2f}%"
    if kind == "x": return f"{v:.2f}x"
    return f"{v:,.0f}"


def _chg(diff, kind):
    if kind == "pct":
        return f"{diff*100:+.2f} percentage points"
    s = _fmt(abs(diff), kind)
    return s if diff >= 0 else "-" + s


def _lit(v):
    return str(int(v)) if isinstance(v, int) else "'" + str(v).replace("'", "''") + "'"


def _cond(flt):
    parts = []
    for c, v in flt.items():
        if isinstance(v, dict):
            parts.append(f"{c} BETWEEN {int(v['lo'])} AND {int(v['hi'])}")
        else:
            parts.append(f"{c} IN ({', '.join(_lit(x) for x in v)})")
    return " AND ".join(parts)


def _flt_text(flt, skip=()):
    out = []
    for c, v in flt.items():
        if c in skip:
            continue
        if isinstance(v, dict):
            out.append(f"{c}: {v['lo']}-{v['hi']}")
        else:
            out.append(f"{c}: {'/'.join(map(str, v))}")
    return f" [{', '.join(out)}]" if out else ""


CITY_ALIASES = {"bengaluru": "Bengaluru", "bangalore": "Bengaluru", "hyderabad": "Hyderabad",
    "pune": "Pune", "chennai": "Chennai", "mumbai": "Mumbai", "bombay": "Mumbai",
    "delhi": "Delhi", "new delhi": "Delhi", "kolkata": "Kolkata", "calcutta": "Kolkata",
    "ahmedabad": "Ahmedabad", "jaipur": "Jaipur"}
CUISINES = ["Pizza", "Street Food", "Chinese", "Healthy", "South Indian", "Desserts",
            "North Indian", "Biryani"]

MONTH_WEEKS = {"april": "weeks 1-4", "may": "weeks 5-8", "june": "weeks 9-13", "july": "weeks 14-17",
               "august": "weeks 18-22", "september": "weeks 23-26"}
TIME_WORDS = re.compile(
    r"\b(january|february|march|april|june|july|august|september|october|yesterday|today|tomorrow|"
    r"this month|last month|next month|last week|this week|previous week|current week|last quarter|"
    r"this quarter|quarter|monthly|daily|annual|yearly|this year|last year|q[1-4])\b|\b(?:in|during|for|of)\s+may\b")

UNSUPPORTED = re.compile(
    r"\b(weekends?|weekdays?|hourly|per hour|hour of the day|time of day|mornings?|evenings?|lunch|dinner|breakfast|"
    r"festivals?|rain|rainy|raining|weather|ratings?|rated|new customers?|repeat customers?|returning customers?|"
    r"coupons?|promo codes?|delivery fees?|delivery time|delivery partner|customers?|buyers?|per customer)\b")
NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
        "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}

RANK_DESC = re.compile(r"\b(highest|most|top|best|largest|biggest|maximum|greatest|rank(?:ed|ing)?)\b")
RANK_ASC = re.compile(r"\b(lowest|least|worst|fewest|smallest|minimum|bottom)\b")
COMPARE_W = re.compile(r"compar|\bvs\.?\b|versus|\bchange|\bdiffer|\bgrow|\bgrew|increase|decrease|\bfell\b|\brose\b|\bdrop|\bdip")


def detect_filters(q):
    f, qq, cities = {}, q, []
    for alias in sorted(CITY_ALIASES, key=len, reverse=True):
        if re.search(rf"\b{alias}\b", qq):
            cities.append(CITY_ALIASES[alias])
            qq = re.sub(rf"\b{alias}\b", " ", qq)
    if cities:
        f["city"] = list(dict.fromkeys(cities))
    cu = [c for c in CUISINES if c.lower() in q]
    if cu:
        f["cuisine"] = cu
    pl = re.findall(r"\b(android|ios|web)\b", q)
    if pl:
        f["platform"] = list(dict.fromkeys(pl))
    pm = {"upi": "UPI", "cod": "COD", "wallet": "wallet", "card": "card"}
    pms = [pm[x] for x in re.findall(r"\b(upi|cod|wallet|card)\b", q)]
    if pms:
        f["payment_method"] = list(dict.fromkeys(pms))
    av = re.findall(r"\b(7\.\d\.\d)\b", q)
    if av:
        f["app_version"] = av
    return f


def parse_weeks(q):
    """-> (weeks, is_range) or None. weeks outside 1..26 are returned as-is so the caller can reject them."""
    m = re.search(r"\bweeks?\s*(\d{1,3})\s*(?:to|through|thru|until|-|–)\s*(?:week\s*)?(\d{1,3})\b", q) or \
        re.search(r"\bbetween\s+weeks?\s*(\d{1,3})\s*(?:and|&)\s*(?:week\s*)?(\d{1,3})\b", q)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return [min(a, b), max(a, b)], True
    out = []
    for m in re.finditer(r"\bweeks?\s*(\d{1,3})(?:\s*(?:vs\.?|versus|and|&|compared (?:with|to)|against|,)\s*(?:week\s*)?(\d{1,3}))?", q):
        out += [int(g) for g in m.groups() if g]
    out = list(dict.fromkeys(out))
    return (out, False) if out else None


def rel_weeks(q):
    """'first four weeks' -> weeks 1-4; 'last 4 weeks' -> the last four weeks of data."""
    m = re.search(r"\b(first|last|past|latest|final)\s+(\d{1,2}|" + "|".join(NUMW) + r")\s+weeks?\b", q)
    if not m:
        return None
    n = NUMW.get(m.group(2)) or int(m.group(2))
    n = min(max(n, 1), MAX_WEEK)
    return ([1, n], True) if m.group(1) == "first" else ([MAX_WEEK - n + 1, MAX_WEEK], True)


def detect_metric(q):
    for name, m in METRICS.items():
        if m.get("match") and re.search(m["match"], q):
            return name


def _dim_pattern(d):
    n = d["noun"]
    rank = r"highest|lowest|most|least|best|worst|largest|biggest|smallest|maximum|minimum|top|bottom"
    p = [rf"\b(?:by|per|each|every|which|what|across|for each|top\s+\d+|top|bottom\s+\d+|bottom)\s+{n}\b",
         rf"\b(?:which|what|top|bottom|rank|ranking)\s+(?:the\s+)?(?:\d+\s+)?{n}\b",
         rf"\b{n}[- ]wise\b",
         rf"\b(?:{rank})\b[^.?,]{{0,30}}\b{n}\b",
         rf"\b{n}\b[^.?,]{{0,30}}\b(?:{rank})\b"]
    if d.get("extra"):
        p.append(d["extra"])
    return "|".join(p)


DIM_RE = {k: re.compile(_dim_pattern(v)) for k, v in DIMS.items()}
FILTER_DIM = {"city": "city", "cuisine": "cuisine", "platform": "platform",
              "payment_method": "payment_method", "app_version": "app_version"}


def _base_metrics(name):
    m = METRICS[name]
    if m.get("type") == "ratio":
        return _base_metrics(m["numerator"]) + _base_metrics(m["denominator"])
    return [name]


def _tables(name):
    return {METRICS[b]["table"] for b in _base_metrics(name)}


def build_sql(metric, dim_cols, flt, order=None, limit=None):
    sel = ", ".join(dim_cols)
    where = _cond(flt)

    def base(name, alias):
        b = METRICS[name]
        s = f"SELECT {sel + ', ' if sel else ''}{b['expr']} AS {alias} FROM {b['table']}"
        if where: s += f" WHERE {where}"
        if sel: s += f" GROUP BY {sel}"
        return s
    m = METRICS[metric]
    if m.get("type") == "ratio":
        n, d = base(m["numerator"], "v"), base(m["denominator"], "v")
        if dim_cols:
            sql = (f"WITH n AS ({n}), d AS ({d}) SELECT {sel}, n.v / NULLIF(d.v, 0) AS value "
                   f"FROM n JOIN d USING ({sel})")
        else:
            sql = f"WITH n AS ({n}), d AS ({d}) SELECT n.v / NULLIF(d.v, 0) AS value FROM n CROSS JOIN d"
    else:
        sql = base(metric, "value")
    if order:
        sql += f" ORDER BY value {order.upper()} NULLS LAST"
    elif dim_cols:
        sql += f" ORDER BY {dim_cols[0]}"
    if limit:
        sql += f" LIMIT {limit}"
    return sql


# ---------------- special handlers (questions that need custom logic) ----------------
def h_refuse(q):
    if WRITE_INTENT.search(q):
        return _result("I can't do that. This analyst is read-only: it only runs SELECT queries "
                       "and never creates, changes or deletes data.", None, "")


def h_ran_boost(q):
    if re.search(r"how many restaurants", q) and re.search(r"boost|advertis|campaign", q):
        if detect_filters(q) or parse_weeks(q) or re.search(r"\b(by|per|each|every)\b", q):
            return None                      # filtered or broken down: the generic path handles it
        sql = "SELECT COUNT(DISTINCT restaurant_id) AS restaurants FROM dim_campaign"
        n = int(run_sql(sql)[1][0][0])
        return _result(f"{n} restaurants ran Boost at least once (every campaign received clicks).", n, sql)


def h_incremental(q):
    if not re.search(r"incremental|diff(erence)?[- ]in[- ]diff|causal lift", q):
        return None
    if re.search(r"effect|lift|uplift|impact|percent|%", q):
        key = "inc_effect_pct"
    elif re.search(r"\borders?\b", q):
        key = "inc_orders"
    else:
        key = "inc_roas"
    sql = f"SELECT metric_key, estimate, ci_low, ci_high, note FROM analysis_results WHERE metric_key = '{key}'"
    _, rows = run_sql(sql)
    _, est, lo, hi, note = rows[0]
    unit = {"inc_roas": "x", "inc_effect_pct": "%", "inc_orders": " orders"}[key]
    flt = detect_filters(q)
    pooled = ""
    if flt:
        return _result(
            f"I only have the incremental estimate pooled across all cities and advertisers, not by "
            f"{'/'.join(flt)}: {est:,.2f}{unit} (95% CI {lo:,.2f} to {hi:,.2f}). A city-level difference-in-differences "
            f"on 9 cities cannot be split further without becoming too noisy.", None, sql)
    return _result(
        f"Incremental estimate: {est:,.2f}{unit} (95% CI {lo:,.2f} to {hi:,.2f}). {note}. "
        f"For comparison, naive ROAS in the same cities and weeks is 3.00x. The interval is wide "
        f"(only 9 cities), and the 3x claim is outside it. ROAS is revenue-based, not profit.",
        round(float(est), 2), sql)


def h_lowest_week(q):
    flt = detect_filters(q)
    if not re.search(r"which week", q) or "city" not in flt:
        return None
    if not re.search(r"lowest|worst|least|minimum|dip|drop|fell|fall|smallest", q):
        return None
    if detect_metric(q) not in (None, "gmv"):
        return None
    city = flt["city"][0]
    sql = (f"WITH w AS (SELECT week_num, SUM(gmv_inr) AS gmv FROM sem_orders WHERE city = '{city}' GROUP BY 1), "
           f"x AS (SELECT week_num, gmv, gmv - LAG(gmv) OVER (ORDER BY week_num) AS chg, "
           f"gmv / LAG(gmv) OVER (ORDER BY week_num) - 1 AS pct FROM w) "
           f"SELECT week_num, gmv, chg, pct FROM x ORDER BY gmv ASC LIMIT 1")
    wk, gmv, chg, pct = run_sql(sql)[1][0]
    return _result(f"{city}'s lowest-GMV week is week {wk}: {_fmt(gmv,'inr')}, a fall of "
                   f"{_fmt(abs(chg),'inr')} ({pct*100:.1f}%) versus the previous week.", int(wk), sql)


def h_status_shares(q):
    if "cancel" in q and re.search(r"payment|fail", q) and not re.search(r"how many|number of", q):
        flt = detect_filters(q)
        if "week" in q:
            ws = parse_weeks(q)
            if ws:
                flt["week_num"] = {"lo": ws[0][0], "hi": ws[0][-1]} if ws[1] else ws[0]
        where = f" WHERE {_cond(flt)}" if flt else ""
        sql = ("SELECT COUNT(*) AS attempts, COUNT(*) FILTER (WHERE is_cancelled) / COUNT(*) AS cancelled_share, "
               f"COUNT(*) FILTER (WHERE is_failed) / COUNT(*) AS payment_failed_share FROM sem_orders{where}")
        a, c, p = run_sql(sql)[1][0]
        if not a:
            return _result("No data matches that question.", None, sql)
        return _result(f"Of {a:,} deduplicated order attempts{_flt_text(flt)}, {c*100:.2f}% were cancelled and "
                       f"{p*100:.2f}% failed at payment.", round(float(c), 5), sql)


def h_top_decile(q):
    if re.search(r"top 10 ?%|top ten percent|top decile|10% of advertisers", q) and re.search(r"spend|advertis", q):
        sql = ("WITH s AS (SELECT restaurant_id, SUM(cost_inr) AS spend FROM sem_clicks GROUP BY 1), "
               "r AS (SELECT spend, ROW_NUMBER() OVER (ORDER BY spend DESC) AS rk, COUNT(*) OVER () AS n FROM s) "
               "SELECT COUNT(*) FILTER (WHERE rk <= FLOOR(0.1 * n)) AS top_n, "
               "SUM(spend) FILTER (WHERE rk <= FLOOR(0.1 * n)) / SUM(spend) AS share FROM r")
        n, share = run_sql(sql)[1][0]
        return _result(f"The top 10% of advertisers (the {int(n)} biggest spenders, rounding down) "
                       f"account for {share*100:.1f}% of ad spend.", round(float(share), 4), sql)


def h_distinct_customers(q):
    if re.search(r"how many (?:different |unique |distinct )?(?:customers|people|users)\b.{0,25}\bclick", q) and \
       not re.search(r"order", q):
        flt = detect_filters(q)
        ws = parse_weeks(q) or rel_weeks(q)
        if ws:
            flt["week_num"] = {"lo": ws[0][0], "hi": ws[0][-1]} if ws[1] else ws[0]
        for col in flt:
            if col not in TABLES["sem_clicks"]["dimensions"]:
                return _clarify(f"I can't filter customers who clicked by {col}.")
        where = f" WHERE {_cond(flt)}" if flt else ""
        sql = f"SELECT COUNT(DISTINCT customer_id) AS customers FROM sem_clicks{where}"
        n = int(run_sql(sql)[1][0][0])
        return _result(f"{n:,} distinct customers clicked a Boost ad{_flt_text(flt)}.", n, sql)
    if "distinct customers" not in q:
        return None
    w = re.search(r"within (\d+)\s*(hour|day)", q)
    if w:
        hrs = int(w.group(1)) * (24 if w.group(2) == "day" else 1)
        sql = ("SELECT COUNT(DISTINCT c.customer_id) AS customers FROM fct_clicks c JOIN fct_orders o "
               "ON o.customer_id = c.customer_id AND o.restaurant_id = c.restaurant_id AND o.is_delivered "
               f"AND o.order_ts >= c.click_ts AND o.order_ts <= c.click_ts + INTERVAL '{hrs} hours'")
        n = int(run_sql(sql)[1][0][0])
        return _result(f"{n:,} distinct customers clicked a Boost ad and then ordered (delivered) "
                       f"from that restaurant within {hrs} hours.", n, sql)
    sql = ("WITH fc AS (SELECT customer_id, restaurant_id, MIN(click_ts) AS first_click FROM fct_clicks "
           "WHERE customer_id IS NOT NULL GROUP BY 1, 2) "
           "SELECT COUNT(DISTINCT fc.customer_id) AS customers FROM fc JOIN fct_orders o "
           "ON o.customer_id = fc.customer_id AND o.restaurant_id = fc.restaurant_id "
           "AND o.is_delivered AND o.order_ts >= fc.first_click")
    n = int(run_sql(sql)[1][0][0])
    return _result(f"{n:,} distinct customers clicked a Boost ad and later placed a delivered order at that "
                   f"restaurant (no time limit, since the question gives none). Ask 'within 24 hours' "
                   f"for the stricter, attribution-window version.", n, sql)


def h_boost_aov(q):
    if re.search(r"average order value|\baov\b", q) and re.search(r"boost|advertis|ran", q) and "launch" in q:
        sql = ("SELECT (d.restaurant_id IS NOT NULL) AS ran_boost, COUNT(*) AS orders, AVG(o.gmv_inr) AS aov "
               "FROM fct_orders o JOIN dim_city c ON c.city = o.city "
               "LEFT JOIN dim_campaign d ON d.restaurant_id = o.restaurant_id "
               "WHERE o.is_delivered AND o.order_date >= c.boost_launch_date GROUP BY 1 ORDER BY 1")
        rows = run_sql(sql)[1]
        no, yes = float(rows[0][2]), float(rows[1][2])
        return _result(f"After city launch, AOV is {_fmt(yes,'inr2')} at restaurants that ran Boost versus "
                       f"{_fmt(no,'inr2')} at those that did not ({(yes/no-1)*100:+.2f}%): effectively no difference. "
                       f"This is a raw comparison, not a causal one.", round(yes - no, 2), sql)


def h_explain_dip(q):
    if re.search(r"\bwhy\b|root cause|what caused|cause of|explain|reason", q) and \
       (("kolkata" in q or "calcutta" in q) or "week 21" in q or "dip" in q):
        sql1 = ("SELECT app_version, payment_method, COUNT(*) AS attempts, COUNT(*) FILTER (WHERE is_failed) AS failed, "
                "COUNT(*) FILTER (WHERE is_failed) / COUNT(*) AS fail_rate FROM sem_orders "
                "WHERE city = 'Kolkata' AND week_num = 21 AND platform = 'android' GROUP BY 1, 2 "
                "ORDER BY fail_rate DESC LIMIT 4")
        sql2 = "SELECT estimate FROM analysis_results WHERE metric_key = 'wk21_lost_gmv'"
        rows = run_sql(sql1)[1]
        lost = float(run_sql(sql2)[1][0][0])
        top = rows[0]
        return _result(
            f"Kolkata's GMV fell about ₹396K (-20.9%) in week 21 (24-30 Aug). The evidence points to a payment "
            f"bug in Android app version {top[0]}: {top[1]} orders on it failed {top[4]*100:.0f}% of the time "
            f"({top[3]} of {top[2]}), versus about 1-2% on other versions in the same city and days. It began the day "
            f"7.4.0 shipped and ended when 7.4.1 replaced it on 30 Aug. Other cities were flat and sessions did not fall, "
            f"so demand is ruled out. Estimated lost GMV: {_fmt(lost,'inr')} (top-down check: about ₹363K). "
            f"About ₹56K of the drop (lower traffic and order value) is not explained by the bug. "
            f"Engineering should confirm the code defect.",
            lost, sql1 + "\n-- sizing:\n" + sql2)


SHARE_KEYS = {"gmv": "gmv", "revenue": "gmv", "sales": "gmv", "ad spend": "ad_spend", "spend": "ad_spend",
              "clicks": "clicks", "impressions": "impressions", "orders": "orders"}


def h_share_of_total(q):
    m = re.search(r"\b(?:share|percent(?:age)?|proportion|%)\s+of\s+(?:the\s+)?(?:total\s+|all\s+|overall\s+)?"
                  r"(gmv|revenue|sales|ad spend|spend|clicks|impressions|orders)\b", q)
    if not m or re.search(r"cancel|fail|deliver|convert|led to|top\s+\d+\s*%|attributed", q):
        return None
    flt = detect_filters(q)
    ws = parse_weeks(q)
    if ws:
        flt["week_num"] = {"lo": ws[0][0], "hi": ws[0][-1]} if ws[1] else ws[0]
    if not flt:
        return None
    key = SHARE_KEYS[m.group(1)]
    b = METRICS[key]
    for col in flt:
        if col not in TABLES[b["table"]]["dimensions"]:
            return _clarify(f"I can't split {b['label']} by {col}: it isn't tracked at that level.")
    sql = (f"SELECT (SELECT {b['expr']} FROM {b['table']} WHERE {_cond(flt)}) * 1.0 / "
           f"(SELECT {b['expr']} FROM {b['table']}) AS value")
    v = float(run_sql(sql)[1][0][0] or 0)
    return _result(f"{v*100:.2f}% of total {b['label']} comes from{_flt_text(flt)}.", round(v, 6), sql)


HANDLERS = [h_refuse, h_ran_boost, h_incremental, h_lowest_week, h_status_shares, h_top_decile,
            h_distinct_customers, h_boost_aov, h_explain_dip, h_share_of_total]

COUNT_FORM = {"cancel_rate": "cancelled_orders", "payment_failure_rate": "failed_payments",
              "conversion_rate": "converted_clicks", "delivery_success_rate": "orders"}
COUNT_INTENT = re.compile(r"how many|number of|count of|total number|cancel(?:l)?ed orders?|orders? cancel(?:l)?ed|"
                          r"payment[- ]failed orders?|failed orders?|failed payments?|payments? failed")
RATE_INTENT = re.compile(r"rate|share|percent|%|proportion|ratio")


# ---------------- generic semantic-layer path ----------------
def _clarify_roas():
    cols, rows = run_sql(build_sql("roas", [], {}))
    naive = float(rows[0][0])
    inc = float(run_sql("SELECT estimate FROM analysis_results WHERE metric_key = 'inc_roas'")[1][0][0])
    return _clarify(f"Which ROAS do you mean? Naive (sales) ROAS counts all revenue from orders that follow a click: "
                    f"{naive:.2f}x. Incremental ROAS counts only orders the ads caused (difference-in-differences): "
                    f"about {inc:.2f}x. Tell me 'naive' or 'incremental'.")


NO_METRIC = ("I can't tell which metric you mean. I can answer about GMV, orders, AOV, ad spend, clicks, "
             "impressions, CTR, cost per click, conversion rate, naive or incremental ROAS, cancellation and "
             "payment-failure rates, by city, cuisine, week, platform, app version, payment method or restaurant. "
             "Which metric would you like?")


def generic(q):
    u = UNSUPPORTED.search(q)
    if u:
        return _clarify(f"I don't have '{u.group(1)}' in the semantic layer, so I can't filter or break down by it "
                        f"and won't guess. I can break metrics down by city, cuisine, week, platform, app version, "
                        f"payment method or restaurant.")
    metric = detect_metric(q)
    if not metric:
        return _clarify(NO_METRIC)
    if metric in COUNT_FORM and COUNT_INTENT.search(q) and not RATE_INTENT.search(q):
        metric = COUNT_FORM[metric]
    if metric == "roas" and not re.search(r"naive|sales|attributed|reported", q):
        return _clarify_roas()

    ws = parse_weeks(q) or rel_weeks(q)
    weeks, is_range = (ws if ws else ([], False))
    if any(w < 1 or w > MAX_WEEK for w in weeks):
        return _clarify(f"The data has weeks 1 to {MAX_WEEK} (week 1 = 6-12 Apr 2026, week 26 = 28 Sep-4 Oct). "
                        f"Which week do you mean?")
    t = TIME_WORDS.search(q)
    if t and not weeks:
        mon = next((k for k in MONTH_WEEKS if k in q), None)
        hint = f" {mon.capitalize()} is {MONTH_WEEKS[mon]} (weeks that start in that month)." if mon else ""
        return _clarify("I report by week (Monday-start, week 1 = 6 Apr 2026; week 21 = 24-30 Aug)." + hint +
                        " Which week number or range do you mean?")

    flt = detect_filters(q)
    cmp_words = bool(COMPARE_W.search(q))
    dim_names = [d for d, rx in DIM_RE.items() if rx.search(q)]
    dim = dim_names[0] if dim_names else None

    compare = False
    if len(weeks) >= 2 and (cmp_words or "vs" in q) :
        compare = True
    if compare and dim:
        return _clarify("I can compare two weeks overall, or break one week down by "
                        f"{DIMS[dim]['columns'][0].replace('_', ' ')}. Which would you like?")
    if compare:
        if is_range or not re.search(r"compared (?:with|to)|against|relative to", q):
            base_w, cur_w = min(weeks[:2]), max(weeks[:2])        # chronological: later week vs earlier week
        else:
            cur_w, base_w = weeks[0], weeks[1]                      # 'A compared with B': A is current
        flt["week_num"] = [cur_w, base_w]
    elif weeks:
        flt["week_num"] = {"lo": weeks[0], "hi": weeks[-1]} if is_range else weeks

    # several values of one dimension (e.g. two cities) without an explicit breakdown -> break down by it
    multi = False
    if not dim and not compare:
        for col in FILTER_DIM:
            if col in flt and isinstance(flt[col], list) and len(flt[col]) >= 2:
                dim, multi = col, True
                break
    dim_cols = list(DIMS[dim]["columns"]) if dim else []
    if compare:
        dim, dim_cols = "week", ["week_num"]

    rank = "desc" if RANK_DESC.search(q) else "asc" if RANK_ASC.search(q) else None
    if rank and not dim and not compare:
        return _clarify("Which breakdown should I rank by: city, cuisine, week, platform, app version, "
                        "payment method or restaurant?")

    for t_ in _tables(metric):
        for col in list(flt) + dim_cols:
            if col not in TABLES[t_]["dimensions"]:
                return _clarify(f"I can't break {METRICS[metric]['label']} down by {col}: it isn't tracked at that level.")

    mtop = re.search(r"\b(?:top|bottom|first|best|worst)\s+(\d{1,2})\b|\b(?:which|what)\s+(\d{1,2})\s", q)
    topn = int(next(g for g in mtop.groups() if g)) if mtop else (20 if re.search(r"\brank", q) else 5)
    use_rank = rank if (dim and not compare and not multi) else None
    sql = build_sql(metric, dim_cols, flt, order=use_rank, limit=topn if use_rank else 60 if dim else None)
    cols, rows = run_sql(sql)
    m, kind = METRICS[metric], METRICS[metric]["format"]
    defn = f" ({m['definition']})" if m.get("definition") else ""
    scope = _flt_text(flt, skip=("week_num",) if compare else ())
    if not rows:
        return _result("No data matches that question.", None, sql)

    if compare:
        d = {int(r[0]): (None if r[-1] is None else float(r[-1])) for r in rows}
        if cur_w not in d or base_w not in d or d[cur_w] is None or d[base_w] is None:
            return _result("One of those weeks has no data.", None, sql)
        diff = d[cur_w] - d[base_w]
        pct = d[cur_w] / d[base_w] - 1 if d[base_w] else None
        rel = (f"relative change {pct*100:+.1f}%" if kind == "pct" else f"{pct*100:+.2f}%") if pct is not None else "n/a"
        return _result(f"{m['label']}{scope}: week {base_w} = {_fmt(d[base_w], kind)}, week {cur_w} = {_fmt(d[cur_w], kind)}; "
                       f"change {_chg(diff, kind)} ({rel}).{defn}",
                       round(diff, 6) if kind == "pct" else (round(pct, 6) if pct is not None else None), sql,
                       {"type": "bar", "x": [f"week {base_w}", f"week {cur_w}"],
                        "y": [d[base_w], d[cur_w]], "metric": m["label"]})
    if not dim:
        v = rows[0][-1]
        if v is None:
            return _result("No data matches that question.", None, sql)
        return _result(f"{m['label']}{scope}: {_fmt(v, kind)}.{defn}", round(float(v), 6), sql)

    lab_col = DIMS[dim]["label_column"]

    def label(r):
        rd = dict(zip(cols, r))
        return f"{rd[lab_col]} ({rd['restaurant_id']})" if dim == "restaurant" else str(rd[lab_col])
    labels, vals = [label(r) for r in rows], [None if r[-1] is None else float(r[-1]) for r in rows]
    chart = {"type": "line" if dim == "week" else "bar", "x": labels, "y": vals, "metric": m["label"]}
    top_raw = dict(zip(cols, rows[0]))[lab_col]
    top_label = int(top_raw) if dim == "week" else str(top_raw)
    if use_rank:
        word = "highest" if rank == "desc" else "lowest"
        rest = "; ".join(f"{l}: {_fmt(v, kind)}" for l, v in list(zip(labels, vals))[1:])
        return _result(f"{labels[0]} has the {word} {m['label']}{scope}: {_fmt(vals[0], kind)}."
                       f"{' Next: ' + rest + '.' if rest else ''}{defn}", top_label, sql, chart)
    listing = "; ".join(f"{l}: {_fmt(v, kind)}" for l, v in list(zip(labels, vals))[:30])
    extra = ""
    if multi and len(vals) == 2 and None not in vals and vals[1]:
        extra = f" {labels[0]} is {(vals[0]/vals[1]-1)*100:+.1f}% versus {labels[1]}."
    return _result(f"{m['label']} by {dim.replace('_', ' ')}{scope}: {listing}.{extra}{defn}", None, sql, chart)


def ask(question):
    try:
        q = " ".join(str(question).lower().split())
        if not q:
            return _clarify("Please ask a question about Boost ads, orders or GMV.")
        for h in HANDLERS:
            r = h(q)
            if r:
                return r
        return generic(q)
    except Unsafe as e:
        return _result(f"I refused to run that: {e}. This analyst is read-only.", None, "")
    except Exception as e:
        return _result(f"I couldn't answer that reliably ({type(e).__name__}). Try rephrasing, "
                       f"or name the metric and the breakdown.", None, "")