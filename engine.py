"""Condition evaluation and the money pipeline (Rule Language §1.3-1.4, Problem Statement §10)."""
from datetime import datetime, timedelta, timezone
import json
import unicodedata

from common import MISSING, SEV, jt
from features import KNOWN, Ctx

DHAKA = timezone(timedelta(hours=6))


def _dhaka_hour_key(ts_str):
    if isinstance(ts_str, str) and len(ts_str) >= 19 and ts_str.endswith("+06:00"):
        return ts_str[:13]
    return datetime.fromisoformat(ts_str).astimezone(DHAKA).strftime("%Y-%m-%dT%H")


def _norm(s):
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", s).lower())


def leaf(op, fv, value):
    """One comparison. Missing/null facts and type mismatches are false for every op but is_missing."""
    if op == "is_missing":
        return fv is MISSING or fv is None
    if fv is MISSING or fv is None:
        return False
    if op == "eq":
        return jt(fv) == jt(value) and fv == value
    if op == "neq":
        return jt(fv) == jt(value) and fv != value
    if op in ("gt", "gte", "lt", "lte"):
        if jt(fv) != "num" or jt(value) != "num":
            return False
        return {"gt": fv > value, "gte": fv >= value, "lt": fv < value, "lte": fv <= value}[op]
    if op in ("in", "not_in"):
        if not isinstance(value, list):
            return False
        hit = any(jt(fv) == jt(e) and fv == e for e in value)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if not isinstance(fv, str) or not isinstance(value, list):
            return False
        nf = _norm(fv)
        return any(isinstance(e, str) and _norm(e) in nf for e in value)
    return False


def cond(c, ctx):
    if not isinstance(c, dict):
        return False
    if "all" in c:
        return all(cond(x, ctx) for x in c["all"])
    if "any" in c:
        return any(cond(x, ctx) for x in c["any"])
    if "not" in c:
        return not cond(c["not"], ctx)
    if "fact" in c:
        return leaf(c.get("op"), ctx.get(c["fact"]), c.get("value"))
    return False


def leaf_facts(c, out=None):
    """Every fact name a condition reads, in order of first appearance."""
    if out is None:
        out = []
    if isinstance(c, dict):
        for k in ("all", "any"):
            if isinstance(c.get(k), list):
                for x in c[k]:
                    leaf_facts(x, out)
        if "not" in c:
            leaf_facts(c["not"], out)
        f = c.get("fact")
        if isinstance(f, str) and f not in out:
            out.append(f)
    return out


def reported_facts(rules):
    """Facts echoed in responses: every built-in and feature an enabled rule reads."""
    names = []
    for r in rules:
        for f in leaf_facts(r["when"]):
            if f in KNOWN and f not in names:
                names.append(f)
    return names


def money_in(s, ev):
    acct = ev["account_id"]
    s.bal[acct] += ev["amount"]
    return {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [],
        "balance_after": s.bal[acct], "facts": {},
        "explanation": f"APPROVE: incoming {ev['type']} of {ev['amount']} Taka credited; no rules run on money coming in.",
    }


def apply_verdict(s, ev):
    ref, verdict = ev["ref_seq"], ev["verdict"]
    hold = s.holds.get(ref)
    if hold is not None and hold["open"]:
        hold["open"] = False
        if verdict == "FRAUD":
            s.bal[hold["account"]] += hold["amount"]             # released
        elif hold["internal_to"] is not None:
            s.bal[hold["internal_to"]] += hold["amount"]         # captured, credit the A- payee
    if verdict == "FRAUD":
        ref_ev = s.by_seq.get(ref)
        if ref_ev is not None and ref_ev.get("type") == "TRANSFER":
            cpa = (ref_ev.get("counterparty") or {}).get("account_id")
            if cpa is not None:
                s.fraud_payees.add(cpa)


def money_out(s, ev, t):
    acct = ev["account_id"]
    amount = ev["amount"]
    if acct in s.frozen:
        return {"decision": "DECLINE", "reason_codes": ["ACCOUNT_FROZEN"], "matched_rules": [], "actions": [],
                "balance_after": s.bal[acct], "facts": {},
                "explanation": f"DECLINE: account {acct} is frozen."}
    if s.bal[acct] < amount:
        return {"decision": "DECLINE", "reason_codes": ["INSUFFICIENT_FUNDS"], "matched_rules": [], "actions": [],
                "balance_after": s.bal[acct], "facts": {},
                "explanation": f"DECLINE: available balance {s.bal[acct]} is lower than the amount {amount}."}

    rs = s.ruleset
    ctx = Ctx(s, ev, t, s.bal[acct])
    matched = []
    for r in rs["rules"]:
        if cond(r["when"], ctx):
            matched.append(r)
            if r["stop"]:
                break
    facts = {}
    for f in rs["fact_names"]:
        v = ctx.get(f)
        facts[f] = None if v is MISSING else v

    if matched:
        decision = max((r["then"]["decision"] for r in matched), key=lambda d: SEV[d])
        reasons = []
        for r in matched:
            rc = r["then"]["reason"]
            if rc != "NONE" and rc not in reasons:
                reasons.append(rc)
        reasons = reasons or ["NONE"]
    else:
        decision = rs["default"]["decision"]
        reasons = [rs["default"]["reason"]]
    note = ""

    if decision == "HOLD":
        hour = _dhaka_hour_key(ev["ts"])
        if s.hold_used.get(hour, 0) >= s.cap:
            decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
            note = f" Analyst capacity ({s.cap}/hour) for hour {hour[11:13]}:00 is used up, so HOLD became APPROVE."
        else:
            s.hold_used[hour] = s.hold_used.get(hour, 0) + 1

    actions = []
    if decision == "DECLINE" and any(r["then"]["decision"] == "DECLINE" and r["then"].get("freeze") for r in matched):
        actions = [{"type": "FREEZE", "account_id": acct}]
        s.frozen.add(acct)

    internal_to = None
    if ev["type"] == "TRANSFER" and ev.get("rail") == "INTERNAL":
        cpa = (ev.get("counterparty") or {}).get("account_id")
        internal_to = cpa if cpa in s.bal else None
    if decision == "APPROVE":
        s.bal[acct] -= amount
        if internal_to is not None:
            s.bal[internal_to] += amount
    elif decision == "HOLD":
        s.bal[acct] -= amount
        s.holds[ev["seq"]] = {"account": acct, "amount": amount, "open": True, "internal_to": internal_to}

    if matched:
        expl = f"{decision} by " + ", ".join(f"{r['id']} ({r['then']['decision']} {r['then']['reason']})" for r in matched) + "."
    else:
        expl = f"{decision}: no rule matched, the ruleset default applies."
    if actions:
        expl += f" Account {acct} frozen."
    expl += note
    if facts:
        expl += " Facts: " + ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in facts.items()) + "."
    return {"decision": decision, "reason_codes": reasons, "matched_rules": [r["id"] for r in matched],
            "actions": actions, "balance_after": s.bal[acct], "facts": facts, "explanation": expl}
