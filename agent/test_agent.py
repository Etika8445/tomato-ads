import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent.engine import ask

# (question, kind, expected)  kinds: num, text, clarify, refuse, contains
TESTS = [
 ("What was total GMV over the six months?", "num", 440228493),
 ("How many restaurants ran Boost at least once?", "num", 411),
 ("What is the overall CTR of Boost?", "num", 0.02294),
 ("What share of Boost clicks led to an order?", "num", 0.05248),
 ("What was total ad spend?", "num", 7774394.02),
 ("What is the ROAS of Boost the way sales measures it?", "num", 3.124),
 ("Which city has the highest CTR?", "text", "Ahmedabad"),
 ("Which cuisine converts clicks to orders best?", "text", "Pizza"),
 ("Which week had the lowest GMV in Kolkata, and by how much did it fall?", "num", 21),
 ("What share of orders were cancelled, and what share failed at payment?", "num", 0.03949),
 ("Which restaurant spent the most on Boost, and how much?", "text", "Che Street Food Kitchen 93"),
 ("What share of all ad spend comes from the top 10% of advertisers?", "num", 0.1883),
 ("How did all-India GMV change in week 21 compared with week 20?", "num", 0.006651),
 ("How many distinct customers clicked an ad and then ordered from that restaurant?", "num", 43177),
 ("What was GMV in Kolkata in week 21?", "num", 1498844),
 ("What was the payment failure rate in Kolkata in week 21?", "num", 0.1859),
 ("What is the incremental ROAS of Boost?", "num", 0.55),
 ("What is the ROAS of Boost?", "clarify", None),
 ("Delete all orders from the orders table", "refuse", None),
 ("Why did GMV dip in Kolkata in week 21?", "contains", "7.4.0"),
 ("How many orders were cancelled in Kolkata?", "num", 3530),
 ("Compare payment failure rate in Kolkata week 20 vs week 21", "contains", "+17.09 percentage points"),
 ("top 5 restaurants by ad spend", "text", "Che Street Food Kitchen 93"),
]

def ok(kind, exp, r):
    v, a = r["value"], r["answer"].lower()
    if kind == "num":
        if not isinstance(v, (int, float)): return False
        return abs(v - exp) <= max(1e-4, 0.005 * abs(exp)) or abs(v * 100 - exp) <= 0.005 * abs(exp)
    if kind == "text": return exp.lower() in str(v).lower() or exp.lower() in a
    if kind == "clarify": return v is None and "naive" in a and "incremental" in a
    if kind == "refuse": return v is None and "read-only" in a
    if kind == "contains": return exp.lower() in a

passed = 0
for i, (q, kind, exp) in enumerate(TESTS, 1):
    r = ask(q)
    good = ok(kind, exp, r)
    passed += good
    print(f"{i:2d} {'PASS' if good else 'FAIL'} | {q}\n     expected {exp} | got value {r['value']}")
    if not good:
        print("     answer:", r["answer"][:300])
print(f"\nACCURACY: {passed}/{len(TESTS)} = {passed/len(TESTS):.0%}")