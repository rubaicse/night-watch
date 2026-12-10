"""Writes tests/nights/t0*.json and tests/fixtures/test_rules.json.

Every expected response below is written by hand from the spec (Problem Statement §6-§10,
Rule Language §1), not produced by running the service. Only event boilerplate is generated.

Ruleset T-1 (fixtures):
  R-BIG  prio 10: event.amount gte 50000            -> HOLD ACCOUNT_TAKEOVER, keep checking
  R-VEL  prio 20: f.out_count_10m gte 2             -> DECLINE MULE_ACTIVITY, stop
  reported facts: f.out_count_10m (event.* is never echoed)
Ruleset T-2:
  R-ALL  prio 10: event.amount gte 1                -> DECLINE NONE, stop; no reported facts
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

TXT_BIG = "If the amount is 50000 Taka or more, hold it for the analysts as an account takeover, and keep checking the rest."
TXT_VEL = ("If the account has already sent 2 or more outgoing payments (transfers, MFS cash-outs, card payments or "
           "bill payments) in the 10 minutes before this one, decline it as mule activity and don't check any further rules.")
TXT_ALL = "If the amount is 1 Taka or more, decline it with no fraud reason and don't check any further rules."

FIXTURES = {
    TXT_BIG: {"when": {"fact": "event.amount", "op": "gte", "value": 50000},
              "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False}, "stop": False},
    TXT_VEL: {"when": {"fact": "f.out_count_10m", "op": "gte", "value": 2},
              "then": {"decision": "DECLINE", "reason": "MULE_ACTIVITY", "freeze": False}, "stop": True},
    TXT_ALL: {"when": {"fact": "event.amount", "op": "gte", "value": 1},
              "then": {"decision": "DECLINE", "reason": "NONE", "freeze": False}, "stop": True},
}

T1 = {"version": "T-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
    {"id": "R-BIG", "priority": 10, "enabled": True, "text": TXT_BIG},
    {"id": "R-VEL", "priority": 20, "enabled": True, "text": TXT_VEL}]}
T2 = {"version": "T-2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
    {"id": "R-ALL", "priority": 10, "enabled": True, "text": TXT_ALL}]}

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def cust(n):
    return {"id": f"C-{n}", "segment": "SALARIED", "age_band": "26-35", "account_age_days": 1000,
            "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Rajshahi"}


def ts(hhmm, ss="00"):
    return f"2026-12-10T{hhmm}:{ss}+06:00"


def ev(sid, seq, typ, hhmm, **kw):
    e = {"session_id": sid, "seq": seq, "type": typ, "ts": ts(hhmm), "received_at": ts(hhmm, "01")}
    e.update(kw)
    return e


def start(sid, accounts, cap=5, rules=T1):
    return ev(sid, 1, "SESSION_START", "22:00", config={
        "night_start": ts("22:00"), "night_end": "2026-12-11T04:00:00+06:00",
        "hold_capacity_per_hour": cap, "gap_timeout_ms": 1500,
        "accounts": [{"account_id": a, "customer_id": "C-" + a[2:], "balance": b} for a, b in accounts],
        "rules": rules})


def transfer(sid, seq, hhmm, amount, acct="A-1", to="X-9", rail="NPSB", **kw):
    e = ev(sid, seq, "TRANSFER", hhmm, customer=cust(acct[2:]), account_id=acct, amount=amount, rail=rail,
           device_id="D-1", geo="Rajshahi",
           counterparty={"account_id": to, "bank": "Eastern Bank", "name": "Payee", "first_seen": None})
    e.update(kw)
    return e


def bill(sid, seq, hhmm, amount, acct="A-1"):
    return ev(sid, seq, "BILL_PAY", hhmm, customer=cust(acct[2:]), account_id=acct, amount=amount,
              biller_category="ELECTRICITY")


def card(sid, seq, hhmm, amount, acct="A-1"):
    return ev(sid, seq, "CARD_TXN", hhmm, customer=cust(acct[2:]), account_id=acct, amount=amount, card_id="K-1",
              merchant={"id": "M-1", "category": "GROCERY", "country": "BD"}, entry_mode="POS")


def money(decision, reasons, matched, balance, facts=None, actions=None):
    b = {"decision": decision, "reason_codes": reasons, "matched_rules": matched, "actions": actions or [],
         "balance_after": balance}
    if facts is not None:
        b["facts"] = facts
    return b


def d(event, body, status=200, **extra):
    x = {"event": event, "wave": "seq", "status": status, "body": body}
    x.update(extra)
    return x


def err(event, code, status=400, **extra):
    return d(event, {"error": code}, status, **extra)


def raw(text, code):
    return {"raw": text, "wave": "seq", "status": 400, "body": {"error": code}}


nights = {}

# ---------------------------------------------------------------- t01: dropped seq, gap timeout, late copy
S = "S-T01"
nights["t01_dropped_seq_and_late_copy"] = {"waves": [], "deliveries": [
    d(start(S, [("A-1", 100000)]), ACK),
    # no rule: amount < 50000, no earlier payment -> default APPROVE; 100000 - 1000
    d(transfer(S, 2, "22:01", 1000), money("APPROVE", ["NONE"], [], 99000, {"f.out_count_10m": 0})),
    # seq 3 is dropped. seq 4 waits gap_timeout_ms (1500) then is processed without seq 3.
    # history: seq 2 only -> f.out_count_10m = 1 < 2 -> APPROVE; 99000 - 3000
    d(transfer(S, 4, "22:03", 3000), money("APPROVE", ["NONE"], [], 96000, {"f.out_count_10m": 1}),
      min_ms=1300, max_ms=4000, note="answered after the 1.5 s gap timeout"),
    # the late copy of seq 3 arrives >= 4 s after its slot was given up
    d(transfer(S, 3, "22:02", 2000), {"error": "STALE_SEQ"}, 409, delay_ms=4000),
    # seq 3 never entered history: seq 2 + seq 4 -> 2 -> R-VEL DECLINE, balance unchanged
    d(transfer(S, 5, "22:04", 4000), money("DECLINE", ["MULE_ACTIVITY"], ["R-VEL"], 96000, {"f.out_count_10m": 2})),
    d(ev(S, 6, "SESSION_END", "22:10"), ACK),
]}

# ---------------------------------------------------------------- t02: duplicates
S = "S-T02"
t02_seq4 = transfer(S, 4, "22:03", 1000)
t02_seq4_body = money("DECLINE", ["MULE_ACTIVITY"], ["R-VEL"], 39500, {"f.out_count_10m": 2})
t02_seq8 = ev(S, 8, "SALARY_CREDIT", "22:07", customer=cust(1), account_id="A-1", amount=10000, source="Employer")
nights["t02_duplicates"] = {"waves": [{"kind": "ooo", "order": [4, 4, 3]}], "deliveries": [
    d(start(S, [("A-1", 100000)]), ACK),
    # R-BIG matches (HOLD, keep checking), R-VEL count 0 no -> HOLD; reserve 60000
    d(transfer(S, 2, "22:01", 60000), money("HOLD", ["ACCOUNT_TAKEOVER"], ["R-BIG"], 40000, {"f.out_count_10m": 0})),
    # out-of-order wave: seq 4, a duplicate of seq 4 (both wait in the buffer), then seq 3
    {"event": bill(S, 3, "22:02", 500), "wave": "ooo", "block": 0, "status": 200,
     "body": money("APPROVE", ["NONE"], [], 39500, {"f.out_count_10m": 1})},
    {"event": t02_seq4, "wave": "ooo", "block": 0, "status": 200, "body": t02_seq4_body},
    {"event": t02_seq4, "wave": "ooo", "block": 0, "status": 200, "body": t02_seq4_body,
     "note": "duplicate while waiting in the buffer"},
    d(ev(S, 5, "RULES_UPDATE", "22:04", rules=T2), ACK),
    # duplicate of seq 4 after the RULES_UPDATE: repeats the first answer
    d(t02_seq4, t02_seq4_body, note="duplicate after RULES_UPDATE"),
    # new ruleset T-2: amount >= 1 -> DECLINE with reason NONE; no facts read
    d(card(S, 6, "22:05", 200), money("DECLINE", ["NONE"], ["R-ALL"], 39500, {})),
    # LEGIT on the open hold of seq 2: captured, available balance unchanged
    d(ev(S, 7, "ANALYST_VERDICT", "22:06", ref_seq=2, verdict="LEGIT"), ACK),
    d(t02_seq8, money("APPROVE", ["NONE"], [], 49500)),
    d(dict(t02_seq8, amount=99999), {"error": "PAYLOAD_MISMATCH"}, 409),
    d(dict(t02_seq8, received_at=ts("22:07", "09")), money("APPROVE", ["NONE"], [], 49500),
      note="same payload, other received_at: a duplicate"),
    d(ev(S, 9, "SESSION_END", "22:10"), ACK),
]}

# ---------------------------------------------------------------- t03: validation
S = "S-T03"
good = transfer(S, 2, "22:01", 1000)
no_amount = {k: v for k, v in good.items() if k != "amount"}
no_first_seen = dict(good, counterparty={"account_id": "X-9", "bank": "Eastern Bank", "name": "Payee"})
nights["t03_validation"] = {"waves": [], "deliveries": [
    d(start(S, [("A-1", 100000), ("A-2", 50000)]), ACK),
    raw("this is not json{", "MALFORMED_JSON"),
    raw("[1, 2, 3]", "MALFORMED_JSON"),
    err(no_amount, "MISSING_FIELD"),
    err(dict(good, amount=None), "MISSING_FIELD"),
    err(dict(good, amount=15000.0), "INVALID_FIELD"),
    err(dict(good, amount=0), "INVALID_FIELD"),
    err(dict(good, amount=True), "INVALID_FIELD"),
    err(dict(good, ts="2026-12-10 22:01:00"), "INVALID_FIELD"),
    err(dict(good, rail="SWIFT"), "INVALID_FIELD"),
    err(dict(good, type="WIRE_OUT"), "UNKNOWN_TYPE"),
    err(dict(good, session_id="S-NOPE"), "UNKNOWN_SESSION"),
    err(dict(good, account_id="A-404"), "UNKNOWN_ACCOUNT"),
    err(transfer(S, 2, "22:01", 1000, to="A-999", rail="INTERNAL"), "UNKNOWN_ACCOUNT"),
    err(no_first_seen, "MISSING_FIELD"),
    # none of the invalid seq-2 events took seq 2's turn: the valid one is processed normally
    d(good, money("APPROVE", ["NONE"], [], 99000, {"f.out_count_10m": 0}), max_ms=1000),
    err(transfer(S, 3, "22:02", -5), "INVALID_FIELD"),
    # INTERNAL A-1 -> A-2: approved, A-2 credited at once. A-1: 99000 - 5000
    d(transfer(S, 3, "22:02", 5000, to="A-2", rail="INTERNAL"),
      money("APPROVE", ["NONE"], [], 94000, {"f.out_count_10m": 1}), max_ms=1000),
    # A-2 now holds 55000 (proves the credit): R-BIG -> HOLD, reserve all of it
    d(bill(S, 4, "22:04", 55000, acct="A-2"), money("HOLD", ["ACCOUNT_TAKEOVER"], ["R-BIG"], 0, {"f.out_count_10m": 0})),
    d(bill(S, 5, "22:05", 1, acct="A-2"), money("DECLINE", ["INSUFFICIENT_FUNDS"], [], 0)),
    d(ev(S, 6, "SESSION_END", "22:10"), ACK),
]}

# ---------------------------------------------------------------- t04: two nights at once, same account ids
A, B = "S-T04A", "S-T04B"


def c(x):
    x["concurrent_with_next"] = True
    return x


nights["t04_isolation"] = {"waves": [], "deliveries": [
    d(start(A, [("A-1", 100000)]), ACK),
    d(start(B, [("A-1", 2000)]), ACK),
    c(d(transfer(A, 2, "22:01", 1500), money("APPROVE", ["NONE"], [], 98500, {"f.out_count_10m": 0}))),
    d(transfer(B, 2, "22:01", 1500), money("APPROVE", ["NONE"], [], 500, {"f.out_count_10m": 0})),
    c(d(transfer(A, 3, "22:02", 1500), money("APPROVE", ["NONE"], [], 97000, {"f.out_count_10m": 1}))),
    d(transfer(B, 3, "22:02", 1500), money("DECLINE", ["INSUFFICIENT_FUNDS"], [], 500)),
    # B's declined seq 3 is still history ("whatever decision it got"): count 2 in both nights
    c(d(transfer(A, 4, "22:03", 1000), money("DECLINE", ["MULE_ACTIVITY"], ["R-VEL"], 97000, {"f.out_count_10m": 2}))),
    d(transfer(B, 4, "22:03", 100), money("DECLINE", ["MULE_ACTIVITY"], ["R-VEL"], 500, {"f.out_count_10m": 2})),
    # A's seq 5 is dropped: A waits for its gap, B is not blocked by it
    c(d(transfer(A, 6, "22:06", 10), money("DECLINE", ["MULE_ACTIVITY"], ["R-VEL"], 97000, {"f.out_count_10m": 3}),
        min_ms=1300, max_ms=4000)),
    d(ev(B, 5, "SESSION_END", "22:10"), ACK, max_ms=1000),
    d(ev(A, 7, "SESSION_END", "22:10"), ACK),
]}

if __name__ == "__main__":
    os.makedirs(os.path.join(HERE, "nights"), exist_ok=True)
    for name, night in nights.items():
        with open(os.path.join(HERE, "nights", name + ".json"), "w", encoding="utf-8") as fh:
            json.dump(night, fh, ensure_ascii=False, indent=1)
    fx = dict(FIXTURES)
    with open(os.path.join(HERE, "fixtures", "night0_rules.json"), encoding="utf-8") as fh:
        fx.update(json.load(fh))
    with open(os.path.join(HERE, "fixtures", "test_rules.json"), "w", encoding="utf-8") as fh:
        json.dump(fx, fh, ensure_ascii=False, indent=1)
    print("wrote", len(nights), "nights and", len(fx), "fixtures")
