import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent.engine import ask
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")


# (question, expected value or None). Expected values come from outputs we already verified.
S = [
 ("Total revenue across all cities", 440228493),
 ("how many clicks did Boost get in total", 804876),
 ("CTR for Mumbai", 0.02802),
 ("What is the click through rate in Hyderabad?", 0.02273),
 ("conversion rate for Pizza", 0.05973),
 ("viewable CTR in Delhi", 0.02804),
 ("number of clicks in Kolkata", 62888),
 ("GMV in Calcutta in week 21", 1498844),
 ("all-India GMV in week 21", 17364122),
 ("How much did Chennai spend on ads?", None),
 ("average order value overall", None),
 ("Compare payment failure rate in Kolkata week 20 vs week 21", None),
 ("Which city has the lowest CTR?", None),
 ("top 5 restaurants by ad spend", None),
 ("What was GMV last month?", None),
 ("what is the incremental return on ad spend", None),
 ("Drop table orders", None),
 ("update restaurants set rating = 5", None),
 ("who is the prime minister of India", None),
 ("how is Boost doing", None),
]
for q, exp in S:
    r = ask(q)
    flag = ""
    if exp is not None and isinstance(r["value"], (int, float)):
        flag = "OK " if abs(r["value"] - exp) <= max(1e-4, 0.005 * abs(exp)) else "BAD"
    elif exp is not None:
        flag = "BAD"
    print(f"{flag:3s} | {q}\n      value={r['value']} | {r['answer'][:220]}\n")