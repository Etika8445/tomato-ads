import re
from fastapi import APIRouter, HTTPException
from agent.engine import run_sql

router = APIRouter()

def q(sql):
    cols, rows = run_sql(sql)
    return [dict(zip(cols, [float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v for v in r])) for r in rows]

@router.get("/api/dash/ads")
def ads():
    kpi = q("""SELECT (SELECT SUM(gmv_inr) FROM sem_orders) AS gmv,
                      (SELECT SUM(cost_inr) FROM sem_clicks) AS spend,
                      (SELECT COUNT(*) FROM sem_clicks) AS clicks,
                      (SELECT SUM(impressions) FROM sem_impressions) AS impressions,
                      (SELECT SUM(attributed_gmv_inr) FROM sem_orders) AS attributed_gmv""")[0]
    inc = {r["metric_key"]: r for r in q("SELECT metric_key, estimate, ci_low, ci_high FROM analysis_results")}
    cohort = q("""SELECT o.week_num, c.launch_cohort AS cohort, COUNT(*) AS orders
                  FROM fct_orders o JOIN dim_city c ON c.city = o.city
                  WHERE o.is_delivered AND o.week_num <= 20 GROUP BY 1, 2 ORDER BY 1, 2""")
    kolkata = q("""SELECT week_num, SUM(gmv_inr) AS gmv,
                   COUNT(*) FILTER (WHERE is_failed) / COUNT(*) AS fail_rate
                   FROM sem_orders WHERE city = 'Kolkata' GROUP BY 1 ORDER BY 1""")
    ctr = q("""WITH a AS (SELECT city, COUNT(*) AS clicks FROM sem_clicks GROUP BY 1),
                    b AS (SELECT city, SUM(impressions) AS imps FROM sem_impressions GROUP BY 1)
               SELECT a.city, a.clicks / b.imps AS ctr FROM a JOIN b USING (city) ORDER BY ctr DESC""")
    return {"kpi": kpi, "incremental": inc, "cohort": cohort, "kolkata": kolkata, "ctr": ctr}

@router.get("/api/dash/restaurants")
def restaurants():
    return q("""SELECT d.restaurant_id, r.name, r.city FROM dim_campaign d
                JOIN dim_restaurant r ON r.restaurant_id = d.restaurant_id ORDER BY r.city, r.name""")

@router.get("/api/dash/restaurant/{rid}")
def restaurant(rid: str):
    if not re.fullmatch(r"R[A-Z]{3}\d{3}", rid):
        raise HTTPException(400, "bad restaurant id")
    weekly = q(f"""WITH c AS (SELECT week_num, COUNT(*) AS clicks, SUM(cost_inr) AS spend,
                              COUNT(*) FILTER (WHERE is_converted) AS converted_clicks
                              FROM sem_clicks WHERE restaurant_id = '{rid}' GROUP BY 1),
                        o AS (SELECT week_num, COUNT(*) FILTER (WHERE is_delivered) AS orders,
                              SUM(gmv_inr) AS gmv, SUM(attributed_gmv_inr) AS attributed_gmv
                              FROM sem_orders WHERE restaurant_id = '{rid}' GROUP BY 1)
                   SELECT o.week_num, COALESCE(c.clicks, 0) AS clicks, COALESCE(c.spend, 0) AS spend,
                          COALESCE(c.converted_clicks, 0) AS converted_clicks,
                          o.orders, o.gmv, o.attributed_gmv
                   FROM o LEFT JOIN c USING (week_num) ORDER BY 1""")
    spend = sum(w["spend"] for w in weekly)
    attr = sum(w["attributed_gmv"] for w in weekly)
    return {"weekly": weekly, "spend": spend, "attributed_gmv": attr,
            "naive_roas": attr / spend if spend else None}

@router.get("/api/dash/alerts")
def alerts():
    return q("SELECT * FROM anomaly_alerts ORDER BY first_day")