"""Load test: 5 nights at once, each a burst of 30 money events on one account, sent concurrently
in shuffled order. Checks every response arrives within 8 s and that every answer (and so the
final balance) equals a sequential replay of the same night.

Usage: python tests/load_test.py <base_url>
Server: COMPILE_FIXTURES=tests/fixtures/test_rules.json (uses the fixture text of rule R-BIG).
"""
import asyncio
import json
import random
import sys
import time
import uuid

import httpx

sys.path.insert(0, __file__.rsplit("tests", 1)[0] + "tests")
from make_nights import TXT_BIG, bill, card, ev, start, transfer  # noqa: E402

NIGHTS = 5
BURST = 30
LIMIT_MS = 8000
RULES = {"version": "L-1", "default": {"decision": "APPROVE", "reason": "NONE"},
         "rules": [{"id": "R-BIG", "priority": 10, "enabled": True, "text": TXT_BIG}]}


def build(sid, variant):
    """SESSION_START, 30 money-out events on A-1 (one per minute), SESSION_END.
    Big amounts hit R-BIG (HOLD) until capacity runs out; the balance runs out part-way."""
    rnd = random.Random(variant)
    evs = [start(sid, [("A-1", 400000 + 10000 * variant), ("A-2", 1000)], cap=3, rules=RULES)]
    for i in range(BURST):
        seq = i + 2
        hhmm = f"22:{i + 1:02d}" if i + 1 < 60 else "22:59"
        amount = rnd.choice([500, 2500, 9000, 20000, 55000, 70000])
        kind = rnd.choice(["transfer", "transfer", "bill", "card", "internal"])
        if kind == "bill":
            e = bill(sid, seq, hhmm, amount)
        elif kind == "card":
            e = card(sid, seq, hhmm, amount)
        elif kind == "internal":
            e = transfer(sid, seq, hhmm, amount, to="A-2", rail="INTERNAL")
        else:
            e = transfer(sid, seq, hhmm, amount)
        evs.append(e)
    evs.append(ev(sid, BURST + 2, "SESSION_END", "22:59"))
    return evs


async def post(client, url, e):
    t0 = time.monotonic()
    r = await client.post(url + "/decide", content=json.dumps(e), headers={"content-type": "application/json"},
                          timeout=30)
    return e["seq"], r.status_code, r.json(), (time.monotonic() - t0) * 1000


async def play(client, url, variant, concurrent):
    sid = f"S-LOAD{variant}-{uuid.uuid4().hex[:6]}"
    evs = build(sid, variant)
    results = [await post(client, url, evs[0])]
    burst = evs[1:-1]
    if concurrent:
        burst = burst[:]
        random.Random(variant + 100).shuffle(burst)
        dup = burst[:3]  # a few duplicates inside the rush
        results += await asyncio.gather(*(post(client, url, e) for e in burst + dup))
    else:
        for e in burst:
            results.append(await post(client, url, e))
    results.append(await post(client, url, evs[-1]))
    return results


def graded(body):
    return {k: body.get(k) for k in ("decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts")}


async def main(url):
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=200)
    async with httpx.AsyncClient(limits=limits) as client:
        reference = {v: await play(client, url, v, concurrent=False) for v in range(NIGHTS)}
        t0 = time.monotonic()
        concurrent = await asyncio.gather(*(play(client, url, v, concurrent=True) for v in range(NIGHTS)))
        wall = time.monotonic() - t0
    fails = 0
    worst = 0.0
    for v, res in enumerate(concurrent):
        ref = {seq: (st, graded(b)) for seq, st, b, _ in reference[v]}
        seen = {}
        for seq, st, body, ms in res:
            worst = max(worst, ms)
            if ms > LIMIT_MS:
                fails += 1
                print(f"FAIL night {v} seq {seq}: {ms:.0f} ms")
            got = (st, graded(body))
            if seq in seen and seen[seq] != got:
                fails += 1
                print(f"FAIL night {v} seq {seq}: duplicate answered differently")
            seen[seq] = got
            if got != ref[seq]:
                fails += 1
                print(f"FAIL night {v} seq {seq}: {got} != sequential {ref[seq]}")
        money = [b for s, st, b, _ in sorted(res, key=lambda r: r[0]) if "balance_after" in b and b.get("balance_after") is not None]
        ref_money = [b for s, st, b, _ in reference[v] if b.get("balance_after") is not None]
        decisions = {}
        for b in ref_money:
            key = b["decision"] + ("/" + b["reason_codes"][0] if b["decision"] != "APPROVE" or b["reason_codes"] != ["NONE"] else "")
            decisions[key] = decisions.get(key, 0) + 1
        print(f"night {v}: final balance {money[-1]['balance_after']} (sequential {ref_money[-1]['balance_after']}), "
              f"decisions {decisions}")
    print(f"{NIGHTS} nights x {BURST} events concurrently in {wall:.2f} s, slowest response {worst:.0f} ms, "
          f"{fails} failures")
    return fails


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(main((sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/"))) else 0)
