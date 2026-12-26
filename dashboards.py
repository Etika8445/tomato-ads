"""Dashboard API. Every filter value is validated against an allow-list before it is put into SQL,
and every query still goes through agent.engine.run_sql (SELECT-only, table allow-list, read-only DB)."""
import re
from decimal import Decimal
from functools import lru_cache

from fastapi import APIRouter, HTTPException
from agent.engine import run_sql

router = APIRouter()

MAX_WEEK = 26
CITIES = ["Ahmedabad", "Bengaluru", "Chennai", "Delhi", "Hyderabad", "Jaipur", "Kolkata", "Mumbai", "Pune"]
CUISINES = ["Biryani", "Chinese", "Desserts", "Healthy", "North Indian", "Pizza", "South Indian", "Street Food"]
RID = re.compile(r"R[A-Z]{3}\d{3}")


# ---------------------------------------------------------------- helpers
def _val(v):
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float, Decimal)):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def q(sql):
    cols, rows = run_sql(sql)
    return [dict(zip(cols, map(_val, r))) for r in rows]


def div(a, b):
    return (a / b) if b else None


def _weeks(w_from, w_to):
    a = max(1, min(MAX_WEEK, int(w_from)))
    b = max(1, min(MAX_WEEK, int(w_to)))
    return (b, a) if a > b else (a, b)


def _pick(csv, allowed, label):
    vals = sorted({v.strip() for v in (csv or "").split(",") if v.strip()})
    for v in vals:
        if v not in allowed:
            raise HTTPException(400, f"unknown {label}: {v}")
    return tuple(vals)


def _in(col, vals):
    return f"{col} IN ({', '.join(chr(39) + v + chr(39) for v in vals)})"


def _cond(a, b, cities, cuisines):
    parts = [f"week_num BETWEEN {a} AND {b}"]
    if cities:
        parts.append(_in("city", cities))
    if cuisines:
        parts.append(_in("cuisine", cuisines))
    return " AND ".join(parts)


def _ratios(o, c, i):
    """o, c, i are the raw sums from sem_orders, sem_clicks, sem_impressions."""
    return {
        "gmv": o["gmv"], "orders": o["orders"], "attempts": o["attempts"],
        "spend": c["spend"], "clicks": c["clicks"], "impressions": i["impressions"],
        "aov": div(o["gmv"], o["orders"]),
        "ctr": div(c["clicks"], i["impressions"]),
        "viewable_ctr": div(c["clicks"], i["viewable"]),
        "conv": div(c["converted"], c["clicks"]),
        "naive_roas": div(o["attributed_gmv"], c["spend"]),
        "cpc": div(c["spend"], c["clicks"]),
        "fail_rate": div(o["failed"], o["attempts"]),
        "cancel_rate": div(o["cancelled"], o["attempts"]),
    }


_ORDER_SUMS = """COALESCE(SUM(gmv_inr), 0) AS gmv, COUNT(*) FILTER (WHERE is_delivered) AS orders,
  COUNT(*) AS attempts, COUNT(*) FILTER (WHERE is_cancelled) AS cancelled,
  COUNT(*) FILTER (WHERE is_failed) AS failed, COALESCE(SUM(attributed_gmv_inr), 0) AS attributed_gmv"""
_CLICK_SUMS = """COALESCE(SUM(cost_inr), 0) AS spend, COUNT(*) AS clicks,
  COUNT(*) FILTER (WHERE is_converted) AS converted"""
_IMP_SUMS = """COALESCE(SUM(impressions), 0) AS impressions, COALESCE(SUM(viewable_impressions), 0) AS viewable"""


# ---------------------------------------------------------------- ads team: filtered
@lru_cache(maxsize=512)
def _kpis(a, b, cities, cuisines):
    w = _cond(a, b, cities, cuisines)
    o = q(f"SELECT {_ORDER_SUMS} FROM sem_orders WHERE {w}")[0]
    c = q(f"SELECT {_CLICK_SUMS} FROM sem_clicks WHERE {w}")[0]
    i = q(f"SELECT {_IMP_SUMS} FROM sem_impressions WHERE {w}")[0]
    return _ratios(o, c, i)


@lru_cache(maxsize=512)
def _weekly(a, b, cities, cuisines):
    w = _cond(a, b, cities, cuisines)
    o = {int(r["week_num"]): r for r in q(f"SELECT week_num, {_ORDER_SUMS} FROM sem_orders WHERE {w} GROUP BY 1")}
    c = {int(r["week_num"]): r for r in q(f"SELECT week_num, {_CLICK_SUMS} FROM sem_clicks WHERE {w} GROUP BY 1")}
    i = {int(r["week_num"]): r for r in q(f"SELECT week_num, {_IMP_SUMS} FROM sem_impressions WHERE {w} GROUP BY 1")}
    zo = dict(gmv=0, orders=0, attempts=0, cancelled=0, failed=0, attributed_gmv=0)
    zc = dict(spend=0, clicks=0, converted=0)
    zi = dict(impressions=0, viewable=0)
    out = []
    for wk in range(a, b + 1):
        out.append({"week": wk, **_ratios(o.get(wk, zo), c.get(wk, zc), i.get(wk, zi))})
    return out


@lru_cache(maxsize=512)
def _by_dim(dim, a, b, cities, cuisines):
    """Breakdown by city or cuisine. The filter on the breakdown dimension itself is ignored,
    so the user can compare every city (or cuisine) while other filters stay applied."""
    w = _cond(a, b, () if dim == "city" else cities, () if dim == "cuisine" else cuisines)
    o = {r["k"]: r for r in q(f"SELECT {dim} AS k, {_ORDER_SUMS} FROM sem_orders WHERE {w} GROUP BY 1")}
    c = {r["k"]: r for r in q(f"SELECT {dim} AS k, {_CLICK_SUMS} FROM sem_clicks WHERE {w} GROUP BY 1")}
    i = {r["k"]: r for r in q(f"SELECT {dim} AS k, {_IMP_SUMS} FROM sem_impressions WHERE {w} GROUP BY 1")}
    zo = dict(gmv=0, orders=0, attempts=0, cancelled=0, failed=0, attributed_gmv=0)
    zc = dict(spend=0, clicks=0, converted=0)
    zi = dict(impressions=0, viewable=0)
    keys = CITIES if dim == "city" else CUISINES
    return [{"key": k, **_ratios(o.get(k, zo), c.get(k, zc), i.get(k, zi))} for k in keys]


@router.get("/api/dash/ads")
def ads(w_from: int = 1, w_to: int = MAX_WEEK, cities: str = "", cuisines: str = ""):
    a, b = _weeks(w_from, w_to)
    ci = _pick(cities, CITIES, "city")
    cu = _pick(cuisines, CUISINES, "cuisine")
    n = b - a + 1
    prev = _kpis(a - n, a - 1, ci, cu) if a - n >= 1 else None
    return {"range": [a, b], "cities": list(ci), "cuisines": list(cu),
            "kpi": _kpis(a, b, ci, cu), "prev": prev, "prev_range": [a - n, a - 1] if prev else None,
            "weekly": _weekly(a, b, ci, cu),
            "by_city": _by_dim("city", a, b, ci, cu),
            "by_cuisine": _by_dim("cuisine", a, b, ci, cu)}


# ---------------------------------------------------------------- ads team: fixed analyses
@lru_cache(maxsize=1)
def _static():
    results = {r["metric_key"]: r for r in q(
        "SELECT metric_key, estimate, ci_low, ci_high, note FROM analysis_results")}

    rows = q("""SELECT o.week_num, c.launch_cohort AS cohort, COUNT(*) AS orders, COUNT(DISTINCT o.city) AS n_cities
                FROM fct_orders o JOIN dim_city c ON c.city = o.city
                WHERE o.is_delivered AND o.week_num <= 20 GROUP BY 1, 2 ORDER BY 1, 2""")
    per = {}
    for r in rows:
        per.setdefault(r["cohort"], {})[int(r["week_num"])] = r["orders"] / r["n_cities"]
    cohort = {"weeks": list(range(1, 21))}
    for k, d in per.items():
        base = sum(d[w] for w in range(1, 9)) / 8
        cohort[k] = {"avg": [round(d[w], 1) for w in range(1, 21)],
                     "index": [round(100 * d[w] / base, 2) for w in range(1, 21)]}

    kolkata = q("""SELECT week_num, SUM(gmv_inr) AS gmv, COUNT(*) AS attempts,
                   COUNT(*) FILTER (WHERE is_failed) AS failed
                   FROM sem_orders WHERE city = 'Kolkata' GROUP BY 1 ORDER BY 1""")
    for r in kolkata:
        r["fail_rate"] = div(r["failed"], r["attempts"])

    daily = q("""SELECT order_date AS d,
                   CASE WHEN app_version = '7.4.0' THEN 'Android 7.4.0'
                        WHEN app_version = '7.4.1' THEN 'Android 7.4.1'
                        WHEN platform = 'android' THEN 'Android other versions'
                        ELSE 'iOS and web' END AS grp,
                   COUNT(*) AS attempts, COUNT(*) FILTER (WHERE is_failed) AS failed
                 FROM sem_orders
                 WHERE city = 'Kolkata' AND order_date BETWEEN DATE '2026-08-17' AND DATE '2026-09-06'
                 GROUP BY 1, 2 ORDER BY 1, 2""")

    pay = q("""SELECT CASE WHEN app_version = '7.4.0' THEN 'Android 7.4.0' ELSE 'All other versions' END AS grp,
                 payment_method, COUNT(*) AS attempts, COUNT(*) FILTER (WHERE is_failed) AS failed
               FROM sem_orders WHERE city = 'Kolkata' AND week_num = 21 GROUP BY 1, 2 ORDER BY 1, 2""")

    try:
        alerts = q("SELECT * FROM anomaly_alerts ORDER BY first_day")
    except Exception:
        alerts = []

    return {"results": results, "cohort": cohort, "kolkata_weekly": kolkata,
            "kolkata_daily": daily, "kolkata_payment": pay, "alerts": alerts}


@router.get("/api/dash/ads/static")
def ads_static():
    return _static()


@router.get("/api/dash/alerts")
def alerts():
    return _static()["alerts"]


# ---------------------------------------------------------------- restaurant view
@lru_cache(maxsize=1)
def _restaurants():
    return q("""SELECT d.restaurant_id, r.name, r.city, r.cuisine, r.rating,
                       d.cpc_bid_inr, d.daily_budget_inr, d.start_date
                FROM dim_campaign d JOIN dim_restaurant r ON r.restaurant_id = d.restaurant_id
                ORDER BY r.city, r.name""")


@router.get("/api/dash/restaurants")
def restaurants():
    return _restaurants()


@lru_cache(maxsize=256)
def _bench(city, a, b):
    where = f"week_num BETWEEN {a} AND {b}" + (f" AND city = '{city}'" if city else "")
    c = q(f"SELECT {_CLICK_SUMS} FROM sem_clicks WHERE {where}")[0]
    i = q(f"SELECT {_IMP_SUMS} FROM sem_impressions WHERE {where}")[0]
    return {"ctr": div(c["clicks"], i["impressions"]), "conv": div(c["converted"], c["clicks"]),
            "cpc": div(c["spend"], c["clicks"])}


@lru_cache(maxsize=512)
def _restaurant(rid, a, b):
    meta = [m for m in _restaurants() if m["restaurant_id"] == rid]
    if not meta:
        return None
    meta = meta[0]
    w = f"restaurant_id = '{rid}' AND week_num BETWEEN {a} AND {b}"
    o = {int(r["week_num"]): r for r in q(f"SELECT week_num, {_ORDER_SUMS} FROM sem_orders WHERE {w} GROUP BY 1")}
    c = {int(r["week_num"]): r for r in q(f"SELECT week_num, {_CLICK_SUMS} FROM sem_clicks WHERE {w} GROUP BY 1")}
    i = {int(r["week_num"]): r for r in q(f"SELECT week_num, {_IMP_SUMS} FROM sem_impressions WHERE {w} GROUP BY 1")}
    zo = dict(gmv=0, orders=0, attempts=0, cancelled=0, failed=0, attributed_gmv=0)
    zc = dict(spend=0, clicks=0, converted=0)
    zi = dict(impressions=0, viewable=0)
    weekly = [{"week": wk, **_ratios(o.get(wk, zo), c.get(wk, zc), i.get(wk, zi))} for wk in range(a, b + 1)]
    tot_o = {k: sum(o.get(wk, zo)[k] for wk in range(a, b + 1)) for k in zo}
    tot_c = {k: sum(c.get(wk, zc)[k] for wk in range(a, b + 1)) for k in zc}
    tot_i = {k: sum(i.get(wk, zi)[k] for wk in range(a, b + 1)) for k in zi}
    return {"meta": meta, "weekly": weekly, "total": _ratios(tot_o, tot_c, tot_i),
            "converted_clicks": tot_c["converted"],
            "bench_city": _bench(meta["city"], a, b), "bench_all": _bench("", a, b)}


@router.get("/api/dash/restaurant/{rid}")
def restaurant(rid: str, w_from: int = 1, w_to: int = MAX_WEEK):
    if not RID.fullmatch(rid):
        raise HTTPException(400, "bad restaurant id")
    a, b = _weeks(w_from, w_to)
    r = _restaurant(rid, a, b)
    if r is None:
        raise HTTPException(404, "restaurant has no Boost campaign")
    inc = _static()["results"].get("inc_roas")
    return {**r, "range": [a, b], "platform_inc_roas": inc}