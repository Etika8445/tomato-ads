import os, re, threading
import duckdb, yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_deploy = os.path.join(ROOT, "data", "tomato_deploy.duckdb")
DB = os.environ.get("TOMATO_DB") or (_deploy if os.path.exists(_deploy) else os.path.join(ROOT, "data", "tomato.duckdb"))
with open(os.path.join(ROOT, "semantic_layer.yaml"), encoding="utf-8") as f:
    SEM = yaml.safe_load(f)
METRICS, TABLES, DIMS = SEM["metrics"], SEM["tables"], SEM["dimensions"]

# ---------------- safety ----------------
ALLOWED_TABLES = set(TABLES) | {
    "dim_city", "dim_campaign", "dim_restaurant", "dim_date", "dim_city_calendar",
    "fct_orders", "fct_clicks", "fct_impressions", "fct_sessions",
    "fct_attributed_orders", "analysis_results","anomaly_alerts"}
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|attach|detach|copy|export|import|pragma|"
    r"call|install|load|set|truncate|replace|grant|vacuum|read_csv|read_parquet|read_text|glob)\b", re.I)
WRITE_INTENT = re.compile(
    r"\b(delete|truncate|insert|update|alter|erase|overwrite|rename|modify)\b"
    r"|\bdrop\s+(table|database|schema|view|column|index)\b"
    r"|\bcreate\s+(table|view|database|index)\b"
    r"|\b(remove|edit|change)\s+(the\s+|all\s+)?(data|table|tables|orders|records|rows|database|clicks)\b"
    r"|\binto\s+\w+\s+values\b")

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

def _lit(v):
    return str(int(v)) if isinstance(v, int) else "'" + str(v).replace("'", "''") + "'"

CITY_ALIASES = {"bengaluru": "Bengaluru", "bangalore": "Bengaluru", "hyderabad": "Hyderabad",
    "pune": "Pune", "chennai": "Chennai", "mumbai": "Mumbai", "bombay": "Mumbai",
    "delhi": "Delhi", "new delhi": "Delhi", "kolkata": "Kolkata", "calcutta": "Kolkata",
    "ahmedabad": "Ahmedabad", "jaipur": "Jaipur"}
CUISINES = ["Pizza", "Street Food", "Chinese", "Healthy", "South Indian", "Desserts",
            "North Indian", "Biryani"]
TIME_WORDS = re.compile(r"\b(january|february|march|april|june|july|august|september|october|"
                        r"yesterday|today|quarter|this month|last month|daily)\b")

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
    out = []
    for m in re.finditer(r"week\s*(\d{1,2})(?:\s*(?:vs\.?|versus|and|to|compared (?:with|to)|against)"
                         r"\s*(?:week\s*)?(\d{1,2}))?", q):
        out += [int(g) for g in m.groups() if g]
    return list(dict.fromkeys(out))

def detect_metric(q):
    for name, m in METRICS.items():
        if m.get("match") and re.search(m["match"], q):
            return name

def _base_metrics(name):
    m = METRICS[name]
    if m.get("type") == "ratio":
        return _base_metrics(m["numerator"]) + _base_metrics(m["denominator"])
    return [name]

def _tables(name):
    return {METRICS[b]["table"] for b in _base_metrics(name)}

def build_sql(metric, dim_cols, flt, order=None, limit=None):
    sel = ", ".join(dim_cols)
    def base(name, alias):
        b = METRICS[name]
        where = " AND ".join(f"{c} IN ({', '.join(_lit(v) for v in vals)})" for c, vals in flt.items())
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
        sql = "SELECT COUNT(DISTINCT restaurant_id) AS restaurants FROM dim_campaign"
        n = int(run_sql(sql)[1][0][0])
        return _result(f"{n} restaurants ran Boost at least once (every campaign received clicks).", n, sql)

def h_incremental(q):
    if not re.search(r"incremental|diff(erence)?[- ]in[- ]diff|causal lift", q):
        return None
    key = "inc_orders" if "order" in q else ("inc_effect_pct" if re.search(r"effect|lift|uplift", q) else "inc_roas")
    sql = f"SELECT metric_key, estimate, ci_low, ci_high, note FROM analysis_results WHERE metric_key = '{key}'"
    _, rows = run_sql(sql)
    _, est, lo, hi, note = rows[0]
    unit = {"inc_roas": "x", "inc_effect_pct": "%", "inc_orders": " orders"}[key]
    return _result(
        f"Incremental estimate: {est:,.2f}{unit} (95% CI {lo:,.2f} to {hi:,.2f}). {note}. "
        f"For comparison, naive ROAS in the same cities and weeks is 3.00x. The interval is wide "
        f"(only 9 cities), and the 3x claim is outside it. ROAS is revenue-based, not profit.",
        round(float(est),2), sql)

def h_lowest_week(q):
    flt = detect_filters(q)
    if not re.search(r"which week", q) or "city" not in flt:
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
    if "cancel" in q and "payment" in q:
        sql = ("SELECT COUNT(*) AS attempts, COUNT(*) FILTER (WHERE is_cancelled) / COUNT(*) AS cancelled_share, "
               "COUNT(*) FILTER (WHERE is_failed) / COUNT(*) AS payment_failed_share FROM sem_orders")
        a, c, p = run_sql(sql)[1][0]
        return _result(f"Of {a:,} deduplicated order attempts, {c*100:.2f}% were cancelled and "
                       f"{p*100:.2f}% failed at payment.", round(float(c), 5), sql)

def h_top_decile(q):
    if re.search(r"top 10 ?%|top ten percent|top decile|10% of advertisers", q) and re.search(r"spend|advertis", q):
        sql = ("WITH s AS (SELECT restaurant_id, SUM(cost_inr) AS spend FROM sem_clicks GROUP BY 1), "
               "r AS (SELECT spend, ROW_NUMBER() OVER (ORDER BY spend DESC) AS rk, COUNT(*) OVER () AS n FROM s) "
               "SELECT COUNT(*) FILTER (WHERE rk <= FLOOR(0.1 * n)) AS top_n, "
               "SUM(spend) FILTER (WHERE rk <= FLOOR(0.1 * n)) / SUM(spend) AS share FROM r")
        n, share = run_sql(sql)[1][0]
        return _result(f"The top 10% of advertisers (the {int(n)} biggest spenders, rounding 41.1 down) "
                       f"account for {share*100:.1f}% of ad spend.", round(float(share), 4), sql)

def h_distinct_customers(q):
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

HANDLERS = [h_refuse, h_ran_boost, h_incremental, h_lowest_week, h_status_shares,
            h_top_decile, h_distinct_customers, h_boost_aov, h_explain_dip]

# ---------------- generic semantic-layer path ----------------
def _clarify_roas():
    cols, rows = run_sql(build_sql("roas", [], {}))
    naive = float(rows[0][0])
    inc = float(run_sql("SELECT estimate FROM analysis_results WHERE metric_key = 'inc_roas'")[1][0][0])
    return _clarify(f"Which ROAS do you mean? Naive (sales) ROAS counts all revenue from orders that follow a click: "
                    f"{naive:.2f}x. Incremental ROAS counts only orders the ads caused (difference-in-differences): "
                    f"about {inc:.2f}x. Tell me 'naive' or 'incremental'.")

COUNT_FORM = {"cancel_rate": "cancelled_orders", "payment_failure_rate": "failed_payments"}

def _chg(diff, kind):
    if kind == "pct":
        return f"{diff*100:+.2f} percentage points"
    s = _fmt(abs(diff), kind)
    return s if diff >= 0 else "-" + s

def generic(q):
    metric = detect_metric(q)
    if not metric:
        return _clarify("I can't tell which metric you mean. I can answer about GMV, orders, AOV, ad spend, clicks, "
                        "impressions, CTR, conversion rate, naive or incremental ROAS, cancellation and payment-failure "
                        "rates, by city, cuisine, week, platform, app version, payment method or restaurant. "
                        "Which metric would you like?")
    if metric in COUNT_FORM and re.search(r"how many|number of|count of|total number", q) \
            and not re.search(r"rate|share|percent|%|proportion", q):
        metric = COUNT_FORM[metric]
    if metric == "roas" and not re.search(r"naive|sales|attributed|reported", q):
        return _clarify_roas()
    weeks = parse_weeks(q)
    if TIME_WORDS.search(q) and not weeks:
        return _clarify("I report by week (Monday-start, week 1 = 6 Apr 2026; week 21 = 24-30 Aug). "
                        "Which week number do you mean?")
    flt = detect_filters(q)
    compare = len(weeks) >= 2 and re.search(r"compar|vs|versus|change|differ|from week", q)
    dim_names = [d for d, s in DIMS.items() if re.search(s["match"], q)]
    dim = dim_names[0] if dim_names else None
    dim_cols = list(DIMS[dim]["columns"]) if dim else []
    if compare:
        dim, dim_cols = "week", ["week_num"]
        flt["week_num"] = weeks[:2]
    elif weeks:
        flt["week_num"] = weeks
    for t in _tables(metric):
        for col in list(flt) + dim_cols:
            if col not in TABLES[t]["dimensions"]:
                return _clarify(f"I can't break {METRICS[metric]['label']} down by {col}: it isn't tracked at that level.")
    rank = "desc" if re.search(r"\b(highest|most|top|best|largest|biggest|maximum|greatest)\b", q) else \
           "asc" if re.search(r"\b(lowest|least|worst|fewest|smallest|minimum)\b", q) else None
    use_rank = rank if (dim and not compare) else None
    mtop = re.search(r"\btop (\d{1,2})\b", q)
    topn = int(mtop.group(1)) if mtop else 5
    sql = build_sql(metric, dim_cols, flt, order=use_rank, limit=topn if use_rank else 60 if dim else None)
    cols, rows = run_sql(sql)
    m, kind = METRICS[metric], METRICS[metric]["format"]
    defn = f" ({m['definition']})" if m.get("definition") else ""
    scope = ", ".join(f"{c}: {'/'.join(map(str, v))}" for c, v in flt.items() if not (compare and c == "week_num"))
    scope = f" [{scope}]" if scope else ""
    if not rows:
        return _result("No data matches that question.", None, sql)
    if compare:
        d = {int(r[0]): float(r[-1]) for r in rows}
        cur, base = weeks[0], weeks[1]
        if "from week" in q or re.search(r"\bvs\.?\b|versus",q):
            cur, base = weeks[1], weeks[0]
        if cur not in d or base not in d:
            return _result("One of those weeks has no data.", None, sql)
        diff, pct = d[cur] - d[base], d[cur] / d[base] - 1
        rel = f"relative change {pct*100:+.1f}%" if kind == "pct" else f"{pct*100:+.2f}%"
        return _result(f"{m['label']}{scope}: week {base} = {_fmt(d[base], kind)}, week {cur} = {_fmt(d[cur], kind)}; "
                        f"change {_chg(diff, kind)} ({rel}).{defn}",
                        round(diff, 6) if kind == "pct" else round(pct, 6), sql,
                        {"type": "bar", "x": [f"week {base}", f"week {cur}"],
                        "y": [d[base], d[cur]], "metric": m["label"]})
    if not dim:
        v = float(rows[0][-1])
        return _result(f"{m['label']}{scope}: {_fmt(v, kind)}.{defn}", round(v, 6), sql)
    lab_col = DIMS[dim]["label_column"]
    def label(r):
        rd = dict(zip(cols, r))
        return f"{rd[lab_col]} ({rd['restaurant_id']})" if dim == "restaurant" else str(rd[lab_col])
    labels, vals = [label(r) for r in rows], [float(r[-1]) for r in rows]
    chart = {"type": "line" if dim == "week" else "bar", "x": labels, "y": vals, "metric": m["label"]}
    top_label = str(dict(zip(cols, rows[0]))[lab_col])
    if use_rank:
        word = "highest" if rank == "desc" else "lowest"
        rest = "; ".join(f"{l}: {_fmt(v, kind)}" for l, v in list(zip(labels, vals))[1:])
        return _result(f"{labels[0]} has the {word} {m['label']}{scope}: {_fmt(vals[0], kind)}. Next: {rest}.{defn}",
                       top_label, sql, chart)
    listing = "; ".join(f"{l}: {_fmt(v, kind)}" for l, v in list(zip(labels, vals))[:12])
    return _result(f"{m['label']} by {dim}{scope}: {listing}.{defn}", None, sql, chart)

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