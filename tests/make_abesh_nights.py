"""Generates tests/nights/e01..e05*.json and tests/fixtures/abesh_rules.json.

Every expected response below is derived by hand from the specification
(Problem Statement §7–§10, Rule Language §1–§2), never produced by running the service.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

# ---- Rule texts (all follow Rule Language §1.7 wording & outcome words)

TXT_FREEZE_8K = (
    "If the amount is 8000 Taka or more, decline it as an account takeover, "
    "freeze the account, and don't check any further rules."
)
TXT_OUT_CNT_2 = (
    "If the account has already sent 2 or more outgoing payments (transfers, MFS cash-outs, "
    "card payments or bill payments) in the 10 minutes before this one, hold it for the analysts "
    "as mule activity, and keep checking the rest."
)
TXT_PAYERS_1 = (
    "If the number of different accounts that sent transfers to the same payee account in the "
    "60 minutes before this one, not counting this one, is 1 or more, hold it for the analysts "
    "as mule activity, and keep checking the rest."
)
TXT_CONFIRMED_FRAUD = (
    "If the payee has been confirmed as a fraudster by the bank's analysts, decline it as a "
    "social engineering scam and don't check any further rules."
)
TXT_BIG_DEC_7K = (
    "If the amount is 7000 Taka or more, decline it as an account takeover and don't check any further rules."
)
TXT_MED_HOLD_3K = (
    "If the amount is 3000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."
)
TXT_HOLD_1K = (
    "If the amount is 1000 Taka or more, hold it for the analysts as an account takeover, and keep checking the rest."
)
TXT_FREEZE_50K = (
    "If the amount is 50000 Taka or more, decline it as a dormant reactivation, "
    "freeze the account, and don't check any further rules."
)
TXT_STOP_HOME_5K = (
    "If the amount is 5000 Taka or more and the event was made in the customer's usual city or district, "
    "approve it with no fraud reason and don't check any further rules."
)
TXT_CARD_AND_SIM = (
    "If the number of earlier card payments of the same card in the 30 minutes before this one is "
    "1 or more and the customer's latest SIM swap was 60 minutes ago or less, decline it as card testing "
    "and don't check any further rules."
)
TXT_DISABLED_BAL = (
    "If the customer's available balance before this event is 1 Taka or more, decline it as mule activity "
    "and don't check any further rules."
)
TXT_FAILED_AND_DEV = (
    "If the customer has failed to log in 1 or more times in the 60 minutes before this event and the "
    "customer's latest device change was 30 minutes ago or less, decline it as an account takeover "
    "and don't check any further rules."
)
TXT_TIE_A = (
    "If the amount is 1000 Taka or more, hold it for the analysts as card testing, and keep checking the rest."
)
TXT_TIE_2 = (
    "If the amount is 1000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."
)
TXT_TIE_Z = (
    "If the amount is 1000 Taka or more, decline it as mule activity and keep checking the rest."
)
TXT_TIE_10 = (
    "If the amount is 1000 Taka or more, approve it with no fraud reason and keep checking the rest."
)
TXT_STOP_50K_HOLD = (
    "If the amount is 50000 Taka or more, hold it for the analysts with no fraud reason "
    "and don't check any further rules."
)
TXT_LATE_500 = (
    "If the amount is 500 Taka or more, approve it with no fraud reason and keep checking the rest."
)

FIXTURES = {
    TXT_FREEZE_8K: {
        "when": {"fact": "event.amount", "op": "gte", "value": 8000},
        "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True},
        "stop": True,
    },
    TXT_OUT_CNT_2: {
        "when": {"fact": "f.out_count_10m", "op": "gte", "value": 2},
        "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False},
        "stop": False,
    },
    TXT_PAYERS_1: {
        "when": {"fact": "f.payers_60m", "op": "gte", "value": 1},
        "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False},
        "stop": False,
    },
    TXT_CONFIRMED_FRAUD: {
        "when": {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": True},
        "then": {"decision": "DECLINE", "reason": "SOCIAL_ENGINEERING_SCAM", "freeze": False},
        "stop": True,
    },
    TXT_BIG_DEC_7K: {
        "when": {"fact": "event.amount", "op": "gte", "value": 7000},
        "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": False},
        "stop": True,
    },
    TXT_MED_HOLD_3K: {
        "when": {"fact": "event.amount", "op": "gte", "value": 3000},
        "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False},
        "stop": False,
    },
    TXT_HOLD_1K: {
        "when": {"fact": "event.amount", "op": "gte", "value": 1000},
        "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False},
        "stop": False,
    },
    TXT_FREEZE_50K: {
        "when": {"fact": "event.amount", "op": "gte", "value": 50000},
        "then": {"decision": "DECLINE", "reason": "DORMANT_REACTIVATION", "freeze": True},
        "stop": True,
    },
    TXT_STOP_HOME_5K: {
        "when": {"all": [
            {"fact": "event.amount", "op": "gte", "value": 5000},
            {"fact": "txn.geo_is_home", "op": "eq", "value": True},
        ]},
        "then": {"decision": "APPROVE", "reason": "NONE", "freeze": False},
        "stop": True,
    },
    TXT_CARD_AND_SIM: {
        "when": {"all": [
            {"fact": "f.card_30m", "op": "gte", "value": 1},
            {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
        ]},
        "then": {"decision": "DECLINE", "reason": "CARD_TESTING", "freeze": False},
        "stop": True,
    },
    TXT_DISABLED_BAL: {
        "when": {"fact": "account.balance", "op": "gte", "value": 1},
        "then": {"decision": "DECLINE", "reason": "MULE_ACTIVITY", "freeze": False},
        "stop": True,
    },
    TXT_FAILED_AND_DEV: {
        "when": {"all": [
            {"fact": "f.failed_logins_60m", "op": "gte", "value": 1},
            {"fact": "f.mins_since_device_change", "op": "lte", "value": 30},
        ]},
        "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": False},
        "stop": True,
    },
    TXT_TIE_A: {
        "when": {"fact": "event.amount", "op": "gte", "value": 1000},
        "then": {"decision": "HOLD", "reason": "CARD_TESTING", "freeze": False},
        "stop": False,
    },
    TXT_TIE_2: {
        "when": {"fact": "event.amount", "op": "gte", "value": 1000},
        "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False},
        "stop": False,
    },
    TXT_TIE_Z: {
        "when": {"fact": "event.amount", "op": "gte", "value": 1000},
        "then": {"decision": "DECLINE", "reason": "MULE_ACTIVITY", "freeze": False},
        "stop": False,
    },
    TXT_TIE_10: {
        "when": {"fact": "event.amount", "op": "gte", "value": 1000},
        "then": {"decision": "APPROVE", "reason": "NONE", "freeze": False},
        "stop": False,
    },
    TXT_STOP_50K_HOLD: {
        "when": {"fact": "event.amount", "op": "gte", "value": 50000},
        "then": {"decision": "HOLD", "reason": "NONE", "freeze": False},
        "stop": True,
    },
    TXT_LATE_500: {
        "when": {"fact": "event.amount", "op": "gte", "value": 500},
        "then": {"decision": "APPROVE", "reason": "NONE", "freeze": False},
        "stop": False,
    },
}

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def cust(n, home_geo="Dhaka"):
    return {
        "id": f"C-{n}", "segment": "SALARIED", "age_band": "26-35",
        "account_age_days": 1000, "last_active_days": 1,
        "avg_monthly_out": 30000, "home_geo": home_geo,
    }


def ts(hhmm, ss="00", day="2026-12-10"):
    return f"{day}T{hhmm}:{ss}+06:00"


def ev(sid, seq, typ, hhmm, ss="00", day="2026-12-10", **kw):
    t = ts(hhmm, ss, day)
    e = {"session_id": sid, "seq": seq, "type": typ, "ts": t, "received_at": t}
    e.update(kw)
    return e


def start(sid, accounts, rules, cap=5, start_hhmm="22:00"):
    return ev(sid, 1, "SESSION_START", start_hhmm, config={
        "night_start": ts(start_hhmm), "night_end": "2026-12-11T04:00:00+06:00",
        "hold_capacity_per_hour": cap, "gap_timeout_ms": 1500,
        "accounts": [{"account_id": a, "customer_id": "C-" + a[2:], "balance": b} for a, b in accounts],
        "rules": rules,
    })


def transfer(sid, seq, hhmm, amount, acct="A-1", to="X-1", rail="NPSB", geo="Dhaka",
             first_seen=None, ss="00", day="2026-12-10"):
    return ev(
        sid, seq, "TRANSFER", hhmm, ss=ss, day=day,
        customer=cust(acct[2:]), account_id=acct, amount=amount, rail=rail,
        device_id="D-1", geo=geo,
        counterparty={"account_id": to, "bank": "Eastern Bank", "name": "Payee", "first_seen": first_seen},
    )


def bill(sid, seq, hhmm, amount, acct="A-1", ss="00", day="2026-12-10"):
    return ev(
        sid, seq, "BILL_PAY", hhmm, ss=ss, day=day,
        customer=cust(acct[2:]), account_id=acct, amount=amount, biller_category="ELECTRICITY",
    )


def card(sid, seq, hhmm, amount, acct="A-1", card_id="K-1", ss="00", day="2026-12-10"):
    return ev(
        sid, seq, "CARD_TXN", hhmm, ss=ss, day=day,
        customer=cust(acct[2:]), account_id=acct, amount=amount, card_id=card_id,
        merchant={"id": "M-1", "category": "GROCERY", "country": "BD"}, entry_mode="POS",
    )


def mfs(sid, seq, hhmm, amount, acct="A-1", agent="AG-1", geo="Dhaka", ss="00", day="2026-12-10"):
    return ev(
        sid, seq, "MFS_CASHOUT", hhmm, ss=ss, day=day,
        customer=cust(acct[2:]), account_id=acct, amount=amount, agent_id=agent, geo=geo,
    )


def money(decision, reasons, matched, balance, facts=None, actions=None):
    b = {
        "decision": decision, "reason_codes": reasons, "matched_rules": matched,
        "actions": actions or [], "balance_after": balance,
    }
    if facts is not None:
        b["facts"] = facts
    return b


def d(event, body, status=200, **extra):
    x = {"event": event, "wave": "seq", "status": status, "body": body}
    x.update(extra)
    return x


nights = {}

# =====================================================================
# e01: pipeline order (frozen before insufficient funds), freeze action,
#      money-in into frozen account, declined events enter history
# =====================================================================
S = "S-E01"
E1_R1 = {
    "version": "E1-R1",
    "default": {"decision": "APPROVE", "reason": "NONE"},
    "rules": [
        {"id": "R-FREEZE", "priority": 10, "enabled": True, "text": TXT_FREEZE_8K},
        {"id": "R-CNT", "priority": 20, "enabled": True, "text": TXT_OUT_CNT_2},
    ],
}
E1_R2 = {
    "version": "E1-R2",
    "default": {"decision": "APPROVE", "reason": "NONE"},
    "rules": [
        {"id": "R-PAYERS", "priority": 10, "enabled": True, "text": TXT_PAYERS_1},
    ],
}
nights["e01_pipeline_freeze_and_history"] = {"waves": [], "deliveries": [
    d(start(S, [("A-1", 10000), ("A-2", 5000)], E1_R1), ACK),
    # seq 2: A-2 insufficient funds (5000 < 6000) -> DECLINE INSUFFICIENT_FUNDS, enters history
    d(transfer(S, 2, "22:01", 6000, acct="A-2", to="X-1"),
      money("DECLINE", ["INSUFFICIENT_FUNDS"], [], 5000, {})),
    # seq 3: A-2 insufficient funds again -> enters history (A-2 now has 2 outgoing events in 10m)
    d(bill(S, 3, "22:02", 6000, acct="A-2"),
      money("DECLINE", ["INSUFFICIENT_FUNDS"], [], 5000, {})),
    # seq 4: A-2 bill 1000 reaches rules; f.out_count_10m == 2 (from the 2 INSUFFICIENT_FUNDS declines!) -> R-CNT HOLD
    d(bill(S, 4, "22:03", 1000, acct="A-2"),
      money("HOLD", ["MULE_ACTIVITY"], ["R-CNT"], 4000, {"f.out_count_10m": 2})),
    # seq 5: A-1 transfer 8000 -> R-FREEZE (stop=true, freeze=true); facts STILL includes R-CNT's f.out_count_10m
    d(transfer(S, 5, "22:04", 8000, acct="A-1", to="X-1"),
      money("DECLINE", ["ACCOUNT_TAKEOVER"], ["R-FREEZE"], 10000, {"f.out_count_10m": 0},
            actions=[{"type": "FREEZE", "account_id": "A-1"}])),
    # seq 6: A-1 is BOTH frozen AND insufficient funds (10000 < 50000) -> step 2 ACCOUNT_FROZEN wins; enters history!
    d(transfer(S, 6, "22:05", 50000, acct="A-1", to="X-FROZ"),
      money("DECLINE", ["ACCOUNT_FROZEN"], [], 10000, {})),
    # seq 7: SALARY_CREDIT into frozen A-1 -> credited! 10000 + 20000 = 30000
    d(ev(S, 7, "SALARY_CREDIT", "22:06", customer=cust(1), account_id="A-1", amount=20000, source="Employer"),
      money("APPROVE", ["NONE"], [], 30000, {})),
    # seq 8: REMITTANCE_IN into frozen A-1 -> credited! 30000 + 5000 = 35000
    d(ev(S, 8, "REMITTANCE_IN", "22:07", customer=cust(1), account_id="A-1", amount=5000, source_country="AE"),
      money("APPROVE", ["NONE"], [], 35000, {})),
    # seq 9: MFS_CASHOUT from frozen A-1 (funds sufficient, still frozen) -> step 2 ACCOUNT_FROZEN
    d(mfs(S, 9, "22:08", 100, acct="A-1"),
      money("DECLINE", ["ACCOUNT_FROZEN"], [], 35000, {})),
    # seq 10: RULES_UPDATE to check f.payers_60m
    d(ev(S, 10, "RULES_UPDATE", "22:08", ss="30", rules=E1_R2), ACK),
    # seq 11: A-2 -> X-FROZ: seq 6 (ACCOUNT_FROZEN decline) IS in history so f.payers_60m == 1 -> R-PAYERS HOLD
    d(transfer(S, 11, "22:09", 500, acct="A-2", to="X-FROZ"),
      money("HOLD", ["MULE_ACTIVITY"], ["R-PAYERS"], 3500, {"f.payers_60m": 1})),
    d(ev(S, 12, "SESSION_END", "22:15"), ACK),
]}

# =====================================================================
# e02: HOLD reserve/release/capture, INTERNAL credits, repeated/invalid verdicts,
#      FRAUD verdict on declined TRANSFER sets counterparty.confirmed_fraud
# =====================================================================
S = "S-E02"
E2_R1 = {
    "version": "E2-R1",
    "default": {"decision": "APPROVE", "reason": "NONE"},
    "rules": [
        {"id": "R-CF", "priority": 10, "enabled": True, "text": TXT_CONFIRMED_FRAUD},
        {"id": "R-BIG-DEC", "priority": 20, "enabled": True, "text": TXT_BIG_DEC_7K},
        {"id": "R-MED-HOLD", "priority": 30, "enabled": True, "text": TXT_MED_HOLD_3K},
    ],
}
nights["e02_holds_verdicts_internal"] = {"waves": [], "deliveries": [
    d(start(S, [("A-1", 10000), ("A-2", 1000), ("A-3", 10000)], E2_R1, cap=10), ACK),
    # seq 2: approved INTERNAL A-1 -> A-2 (2000): A-1 8000, A-2 immediately 3000
    d(transfer(S, 2, "22:01", 2000, acct="A-1", to="A-2", rail="INTERNAL"),
      money("APPROVE", ["NONE"], [], 8000, {"counterparty.confirmed_fraud": False})),
    # seq 3: A-2 spends 2500 (proves immediate credit: 3000 - 2500 = 500; confirmed_fraud null on BILL_PAY)
    d(bill(S, 3, "22:02", 2500, acct="A-2"),
      money("APPROVE", ["NONE"], [], 500, {"counterparty.confirmed_fraud": None})),
    # seq 4: held INTERNAL A-1 -> A-2 (4000): A-1 reserved to 4000; A-2 stays 500!
    d(transfer(S, 4, "22:03", 4000, acct="A-1", to="A-2", rail="INTERNAL"),
      money("HOLD", ["MULE_ACTIVITY"], ["R-MED-HOLD"], 4000, {"counterparty.confirmed_fraud": False})),
    # seq 5: A-2 tries 1000 -> INSUFFICIENT_FUNDS (proves held INTERNAL did not credit A-2 yet)
    d(bill(S, 5, "22:04", 1000, acct="A-2"),
      money("DECLINE", ["INSUFFICIENT_FUNDS"], [], 500, {})),
    # seq 6: LEGIT on open hold seq 4 -> captured, A-2 credited: 500 + 4000 = 4500
    d(ev(S, 6, "ANALYST_VERDICT", "22:05", ref_seq=4, verdict="LEGIT"), ACK),
    # seq 7: repeated LEGIT on already-resolved seq 4 -> NO money effect (A-2 stays 4500)
    d(ev(S, 7, "ANALYST_VERDICT", "22:06", ref_seq=4, verdict="LEGIT"), ACK),
    # seq 8: A-2 spends 2000 -> 4500 - 2000 = 2500 (proves credited exactly once!)
    d(bill(S, 8, "22:07", 2000, acct="A-2"),
      money("APPROVE", ["NONE"], [], 2500, {"counterparty.confirmed_fraud": None})),
    # seq 9: HOLD NPSB A-1 -> X-BAD1 (3500): A-1 reserved to 500
    d(transfer(S, 9, "22:08", 3500, acct="A-1", to="X-BAD1"),
      money("HOLD", ["MULE_ACTIVITY"], ["R-MED-HOLD"], 500, {"counterparty.confirmed_fraud": False})),
    # seq 10: FRAUD on open hold seq 9 -> releases 3500 to A-1 (4000) and marks X-BAD1 confirmed fraud
    d(ev(S, 10, "ANALYST_VERDICT", "22:09", ref_seq=9, verdict="FRAUD"), ACK),
    # seq 11: repeated FRAUD on resolved seq 9 -> NO money effect (A-1 stays 4000, not 7500!)
    d(ev(S, 11, "ANALYST_VERDICT", "22:10", ref_seq=9, verdict="FRAUD"), ACK),
    # seq 12: verdict on approved non-HOLD seq 2 -> NO money effect (A-1 stays 4000, A-2 stays 2500)
    d(ev(S, 12, "ANALYST_VERDICT", "22:11", ref_seq=2, verdict="LEGIT"), ACK),
    # seq 13: verdict on never-processed seq 999 -> NO money effect
    d(ev(S, 13, "ANALYST_VERDICT", "22:12", ref_seq=999, verdict="FRAUD"), ACK),
    # seq 14 & 15: verdict on non-money LOGIN event -> NO money effect
    d(ev(S, 14, "LOGIN", "22:13", customer=cust(1), device_id="D-1", geo="Dhaka", success=True), ACK),
    d(ev(S, 15, "ANALYST_VERDICT", "22:14", ref_seq=14, verdict="FRAUD"), ACK),
    # seq 16: A-1 spends 1000 -> 4000 - 1000 = 3000 (proves A-1 released exactly once and no spurious effects)
    d(bill(S, 16, "22:15", 1000, acct="A-1"),
      money("APPROVE", ["NONE"], [], 3000, {"counterparty.confirmed_fraud": None})),
    # seq 17: A-3 -> X-BAD2 (7000) -> DECLINED by R-BIG-DEC; A-3 stays 10000
    d(transfer(S, 17, "22:16", 7000, acct="A-3", to="X-BAD2"),
      money("DECLINE", ["ACCOUNT_TAKEOVER"], ["R-BIG-DEC"], 10000, {"counterparty.confirmed_fraud": False})),
    # seq 18: FRAUD verdict on DECLINED transfer seq 17 -> NO money effect, marks X-BAD2 confirmed fraud!
    d(ev(S, 18, "ANALYST_VERDICT", "22:17", ref_seq=17, verdict="FRAUD"), ACK),
    # seq 19: A-1 (different customer!) -> X-BAD2 (500) -> counterparty.confirmed_fraud is True -> R-CF DECLINE!
    d(transfer(S, 19, "22:18", 500, acct="A-1", to="X-BAD2"),
      money("DECLINE", ["SOCIAL_ENGINEERING_SCAM"], ["R-CF"], 3000, {"counterparty.confirmed_fraud": True})),
    # seq 20: A-3 -> X-GOOD (1000) -> APPROVE, A-3 10000 - 1000 = 9000
    d(transfer(S, 20, "22:19", 1000, acct="A-3", to="X-GOOD"),
      money("APPROVE", ["NONE"], [], 9000, {"counterparty.confirmed_fraud": False})),
    d(ev(S, 21, "SESSION_END", "22:25"), ACK),
]}

# =====================================================================
# e03: hold capacity 5, 6th HOLD -> APPROVE HOLD_CAPACITY_EXCEEDED,
#      resolved holds don't free capacity, next Dhaka hour resets, freeze
# =====================================================================
S = "S-E03"
E3_R1 = {
    "version": "E3-R1",
    "default": {"decision": "APPROVE", "reason": "NONE"},
    "rules": [
        {"id": "R-HOLD", "priority": 10, "enabled": True, "text": TXT_HOLD_1K},
        {"id": "R-FRZ", "priority": 20, "enabled": True, "text": TXT_FREEZE_50K},
    ],
}
nights["e03_hold_capacity_and_freeze"] = {"waves": [], "deliveries": [
    d(start(S, [("A-1", 100000), ("A-2", 10000)], E3_R1, cap=5), ACK),
    # seq 2..6: 5 HOLDs in Dhaka hour 22 (capacity 5/5)
    d(bill(S, 2, "22:10", 1000, acct="A-1"), money("HOLD", ["ACCOUNT_TAKEOVER"], ["R-HOLD"], 99000, {})),
    d(bill(S, 3, "22:11", 1000, acct="A-1"), money("HOLD", ["ACCOUNT_TAKEOVER"], ["R-HOLD"], 98000, {})),
    d(bill(S, 4, "22:12", 1000, acct="A-1"), money("HOLD", ["ACCOUNT_TAKEOVER"], ["R-HOLD"], 97000, {})),
    d(bill(S, 5, "22:13", 1000, acct="A-1"), money("HOLD", ["ACCOUNT_TAKEOVER"], ["R-HOLD"], 96000, {})),
    d(bill(S, 6, "22:14", 1000, acct="A-1"), money("HOLD", ["ACCOUNT_TAKEOVER"], ["R-HOLD"], 95000, {})),
    # seq 7 & 8: resolve 2 holds in hour 22 (FRAUD releases 1000 -> 96000; LEGIT captures); capacity STILL 5/5!
    d(ev(S, 7, "ANALYST_VERDICT", "22:20", ref_seq=2, verdict="FRAUD"), ACK),
    d(ev(S, 8, "ANALYST_VERDICT", "22:21", ref_seq=3, verdict="LEGIT"), ACK),
    # seq 9: 6th HOLD in hour 22 (22:59:59) -> APPROVE ["HOLD_CAPACITY_EXCEEDED"], matched_rules unchanged,
    #        debited from A-1 (96000 - 2000 = 94000) and INTERNAL receiver A-2 credited immediately (10000 + 2000 = 12000)!
    d(transfer(S, 9, "22:59", 2000, acct="A-1", to="A-2", rail="INTERNAL", ss="59"),
      money("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-HOLD"], 94000, {})),
    # seq 10: hour 23 (23:00:00), matches R-HOLD + R-FRZ -> DECLINE with FREEZE (does NOT consume hold capacity!)
    d(transfer(S, 10, "23:00", 60000, acct="A-1", to="X-1"),
      money("DECLINE", ["ACCOUNT_TAKEOVER", "DORMANT_REACTIVATION"], ["R-HOLD", "R-FRZ"], 94000, {},
            actions=[{"type": "FREEZE", "account_id": "A-1"}])),
    # seq 11: later money-out from frozen A-1 -> step 2 ACCOUNT_FROZEN
    d(bill(S, 11, "23:01", 500, acct="A-1"),
      money("DECLINE", ["ACCOUNT_FROZEN"], [], 94000, {})),
    # seq 12: hour 23 HOLD for A-2 (12000 - 1000 = 11000): proves capacity reset in hour 23 AND seq 9 credited A-2!
    d(bill(S, 12, "23:05", 1000, acct="A-2"),
      money("HOLD", ["ACCOUNT_TAKEOVER"], ["R-HOLD"], 11000, {})),
    d(ev(S, 13, "SESSION_END", "23:10"), ACK),
]}

# =====================================================================
# e04: facts reporting (post-stop enabled rules, null when missing, no event.*,
#      no disabled rules), RULES_UPDATE sees pre-update history,
#      default decision/reason including default HOLD consuming capacity & midnight reset
# =====================================================================
S = "S-E04"
E4_R1 = {
    "version": "E4-R1",
    "default": {"decision": "DECLINE", "reason": "DORMANT_REACTIVATION"},
    "rules": [
        {"id": "R-DISABLED", "priority": 5, "enabled": False, "text": TXT_DISABLED_BAL},
        {"id": "R-STOP", "priority": 10, "enabled": True, "text": TXT_STOP_HOME_5K},
        {"id": "R-AFTER-STOP", "priority": 20, "enabled": True, "text": TXT_CARD_AND_SIM},
    ],
}
E4_R2 = {
    "version": "E4-R2",
    "default": {"decision": "HOLD", "reason": "NONE"},
    "rules": [
        {"id": "R-NEW-FEAT", "priority": 10, "enabled": True, "text": TXT_FAILED_AND_DEV},
    ],
}
nights["e04_facts_rules_update_defaults"] = {"waves": [], "deliveries": [
    d(start(S, [("A-1", 50000)], E4_R1, cap=1, start_hhmm="23:00"), ACK),
    # seq 2 & 3: events BEFORE RULES_UPDATE (will be read by E4-R2 later!)
    d(ev(S, 2, "LOGIN", "23:05", customer=cust(1), device_id="D-1", geo="Dhaka", success=False), ACK),
    d(ev(S, 3, "DEVICE_CHANGE", "23:06", customer=cust(1), old_device_id="D-1", new_device_id="D-2"), ACK),
    # seq 4: R-STOP matches & stops; facts STILL reports R-AFTER-STOP's f.card_30m & f.mins_since_sim_swap (null!),
    #        does NOT report event.amount or R-DISABLED's account.balance!
    d(transfer(S, 4, "23:10", 5000, acct="A-1", to="X-1", geo="Dhaka"),
      money("APPROVE", ["NONE"], ["R-STOP"], 45000,
            {"txn.geo_is_home": True, "f.card_30m": None, "f.mins_since_sim_swap": None})),
    # seq 5: CARD_TXN (no geo -> txn.geo_is_home null); no rule matches -> default DECLINE DORMANT_REACTIVATION
    d(card(S, 5, "23:12", 1000, acct="A-1", card_id="K-1"),
      money("DECLINE", ["DORMANT_REACTIVATION"], [], 45000,
            {"txn.geo_is_home": None, "f.card_30m": 0, "f.mins_since_sim_swap": None})),
    # seq 6: RULES_UPDATE -> E4-R2 (default HOLD / NONE, reads f.failed_logins_60m & f.mins_since_device_change)
    d(ev(S, 6, "RULES_UPDATE", "23:15", rules=E4_R2), ACK),
    # seq 7: sees pre-update seq 2 (failed login 15m ago) & seq 3 (device change 14m ago) -> R-NEW-FEAT DECLINE!
    d(bill(S, 7, "23:20", 1000, acct="A-1"),
      money("DECLINE", ["ACCOUNT_TAKEOVER"], ["R-NEW-FEAT"], 45000,
            {"f.failed_logins_60m": 1, "f.mins_since_device_change": 14})),
    # seq 8: 23:40 -> mins_since_device_change == 34 (> 30) -> no match -> default HOLD (uses hour 23 cap 1/1!)
    d(bill(S, 8, "23:40", 2000, acct="A-1"),
      money("HOLD", ["NONE"], [], 43000,
            {"f.failed_logins_60m": 1, "f.mins_since_device_change": 34})),
    # seq 9: 23:59:59 -> default HOLD hits hour 23 cap 1/1 -> APPROVE ["HOLD_CAPACITY_EXCEEDED"], matched_rules []!
    d(bill(S, 9, "23:59", 3000, acct="A-1", ss="59"),
      money("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], [], 40000,
            {"f.failed_logins_60m": 1, "f.mins_since_device_change": 53})),
    # seq 10: 2026-12-11T00:00:00+06:00 -> new Dhaka hour (00) resets capacity -> default HOLD succeeds!
    d(bill(S, 10, "00:00", 1000, acct="A-1", day="2026-12-11"),
      money("HOLD", ["NONE"], [], 39000,
            {"f.failed_logins_60m": 1, "f.mins_since_device_change": 54})),
    d(ev(S, 11, "SESSION_END", "00:10", day="2026-12-11"), ACK),
]}

# =====================================================================
# e05: multiple matched rules with stop/continue, severity, dedup reasons,
#      dropping NONE, priority ties broken by id in ascending codepoint order
# =====================================================================
S = "S-E05"
E5_R1 = {
    "version": "E5-R1",
    "default": {"decision": "APPROVE", "reason": "NONE"},
    # Deliberately scrambled order! Codepoint order for prio 10 must be: R-10 < R-2 < R-Z < R-a
    "rules": [
        {"id": "R-a", "priority": 10, "enabled": True, "text": TXT_TIE_A},
        {"id": "R-LATE", "priority": 20, "enabled": True, "text": TXT_LATE_500},
        {"id": "R-2", "priority": 10, "enabled": True, "text": TXT_TIE_2},
        {"id": "R-Z", "priority": 10, "enabled": True, "text": TXT_TIE_Z},
        {"id": "R-STOP-BIG", "priority": 5, "enabled": True, "text": TXT_STOP_50K_HOLD},
        {"id": "R-10", "priority": 10, "enabled": True, "text": TXT_TIE_10},
    ],
}
nights["e05_multi_rule_priority_ties"] = {"waves": [], "deliveries": [
    d(start(S, [("A-1", 100000)], E5_R1, cap=5), ACK),
    # seq 2: 2000 -> R-STOP-BIG false (no effect); R-10, R-2, R-Z, R-a, R-LATE all match in codepoint order!
    #        DECLINE wins over HOLD/APPROVE; reasons deduped in eval order with NONE dropped!
    d(bill(S, 2, "22:01", 2000, acct="A-1"),
      money("DECLINE", ["MULE_ACTIVITY", "CARD_TESTING"], ["R-10", "R-2", "R-Z", "R-a", "R-LATE"], 100000, {})),
    # seq 3: 60000 -> R-STOP-BIG (prio 5, stop=true) matches and stops before prio 10/20 rules!
    d(bill(S, 3, "22:02", 60000, acct="A-1"),
      money("HOLD", ["NONE"], ["R-STOP-BIG"], 40000, {})),
    # seq 4: 600 -> only R-LATE matches (APPROVE / NONE)
    d(bill(S, 4, "22:03", 600, acct="A-1"),
      money("APPROVE", ["NONE"], ["R-LATE"], 39400, {})),
    # seq 5: 100 -> no rule matches -> default APPROVE / NONE
    d(bill(S, 5, "22:04", 100, acct="A-1"),
      money("APPROVE", ["NONE"], [], 39300, {})),
    d(ev(S, 6, "SESSION_END", "22:10"), ACK),
]}


if __name__ == "__main__":
    os.makedirs(os.path.join(HERE, "nights"), exist_ok=True)
    os.makedirs(os.path.join(HERE, "fixtures"), exist_ok=True)
    for name, night in nights.items():
        with open(os.path.join(HERE, "nights", name + ".json"), "w", encoding="utf-8") as fh:
            json.dump(night, fh, ensure_ascii=False, indent=1)
    # Include existing test_rules.json too so abesh_rules.json can run every night in tests/nights/
    fx = {}
    existing = os.path.join(HERE, "fixtures", "test_rules.json")
    if os.path.exists(existing):
        with open(existing, encoding="utf-8") as fh:
            fx.update(json.load(fh))
    fx.update(FIXTURES)
    with open(os.path.join(HERE, "fixtures", "abesh_rules.json"), "w", encoding="utf-8") as fh:
        json.dump(fx, fh, ensure_ascii=False, indent=1)
    print("wrote", len(nights), "nights and", len(fx), "fixtures")
