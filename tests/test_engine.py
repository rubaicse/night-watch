"""Unit tests for engine.py against Rule Language §1.3–1.4 and Problem Statement §10.

Every expected value is derived by hand from the specification.
"""
from datetime import datetime
from types import SimpleNamespace

import pytest

from common import MISSING
from engine import apply_verdict, cond, leaf, money_in, money_out, reported_facts


class DictCtx:
    """Minimal Ctx stub returning MISSING for absent keys."""

    def __init__(self, values):
        self._values = values

    def get(self, name):
        return self._values.get(name, MISSING)


def epoch(ts_str: str) -> int:
    return int(datetime.fromisoformat(ts_str).timestamp())


def fake_session(bal=None, cap=5, rules=None, default=None, frozen=None, fraud_payees=None):
    rules = list(rules or [])
    return SimpleNamespace(
        bal=dict(bal or {"A-1": 50000, "A-2": 20000}),
        frozen=set(frozen or ()),
        fraud_payees=set(fraud_payees or ()),
        holds={},
        hold_used={},
        cap=cap,
        history=[],
        by_seq={},
        ruleset={
            "default": default or {"decision": "APPROVE", "reason": "NONE"},
            "rules": rules,
            "fact_names": reported_facts(rules),
        },
    )


def sample_transfer(seq=2, ts_str="2026-12-10T23:00:00+06:00", acct="A-1", amount=1000,
                    rail="NPSB", to="X-1", memo="pay"):
    return {
        "session_id": "S-1",
        "seq": seq,
        "type": "TRANSFER",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": {
            "id": "C-1",
            "segment": "SALARIED",
            "age_band": "26-35",
            "account_age_days": 365,
            "last_active_days": 1,
            "avg_monthly_out": 30000,
            "home_geo": "Dhaka",
        },
        "account_id": acct,
        "amount": amount,
        "rail": rail,
        "device_id": "D-1",
        "geo": "Dhaka",
        "counterparty": {
            "account_id": to,
            "bank": "Eastern Bank",
            "name": "Payee",
            "first_seen": None,
        },
        "memo": memo,
    }


# =====================================================================
# 1. Missing and null facts: false for every operator except is_missing
# =====================================================================

@pytest.mark.parametrize("fv", [MISSING, None])
def test_missing_and_null_facts_across_all_operators(fv):
    assert leaf("is_missing", fv, None) is True
    assert leaf("is_missing", fv, "ignored") is True

    # Every other operator MUST be false, including neq and not_in (even on empty array!)
    assert leaf("eq", fv, None) is False
    assert leaf("eq", fv, "x") is False
    assert leaf("eq", fv, 0) is False
    assert leaf("eq", fv, False) is False
    assert leaf("neq", fv, None) is False
    assert leaf("neq", fv, "x") is False
    assert leaf("neq", fv, 0) is False
    assert leaf("gt", fv, 0) is False
    assert leaf("gte", fv, 0) is False
    assert leaf("lt", fv, 0) is False
    assert leaf("lte", fv, 0) is False
    assert leaf("in", fv, [None, "x", 0, False]) is False
    assert leaf("in", fv, []) is False
    assert leaf("not_in", fv, ["x"]) is False
    assert leaf("not_in", fv, []) is False
    assert leaf("contains_any", fv, [""]) is False
    assert leaf("contains_any", fv, ["x"]) is False


@pytest.mark.parametrize("fv", [MISSING, None])
def test_not_over_missing_or_null_fact_becomes_true(fv):
    ctx = DictCtx({"x": fv})
    for op, val in [
        ("eq", "a"),
        ("neq", "a"),
        ("gt", 5),
        ("in", ["a"]),
        ("not_in", ["a"]),
        ("not_in", []),
        ("contains_any", [""]),
    ]:
        assert cond({"fact": "x", "op": op, "value": val}, ctx) is False
        assert cond({"not": {"fact": "x", "op": op, "value": val}}, ctx) is True
    assert cond({"not": {"fact": "x", "op": "is_missing", "value": None}}, ctx) is False


# =====================================================================
# 2. Strict types: booleans are not numbers; wrong-type facts are false
# =====================================================================

def test_booleans_are_not_numbers():
    # Spec example: {"fact": "counterparty.is_new", "op": "eq", "value": 1} never matches even when True
    assert leaf("eq", True, 1) is False
    assert leaf("eq", False, 0) is False
    assert leaf("eq", 1, True) is False
    assert leaf("eq", 0, False) is False

    # neq with mismatched types is ALSO false!
    assert leaf("neq", True, 1) is False
    assert leaf("neq", False, 0) is False
    assert leaf("neq", 1, True) is False
    assert leaf("neq", True, 0) is False

    # Surrounding not turns wrong-type neq (false) into true
    ctx = DictCtx({"counterparty.is_new": True})
    assert cond({"not": {"fact": "counterparty.is_new", "op": "neq", "value": 1}}, ctx) is True
    assert cond({"not": {"fact": "counterparty.is_new", "op": "eq", "value": 1}}, ctx) is True

    # Numeric comparisons reject booleans on either side
    for op in ("gt", "gte", "lt", "lte"):
        assert leaf(op, True, 0) is False
        assert leaf(op, False, 1) is False
        assert leaf(op, 2, True) is False
        assert leaf(op, 2, False) is False

    # Same-type booleans compare normally
    assert leaf("eq", True, True) is True
    assert leaf("eq", True, False) is False
    assert leaf("neq", True, False) is True
    assert leaf("neq", True, True) is False


def test_wrong_type_strings_and_numbers():
    assert leaf("eq", "7000", 7000) is False
    assert leaf("neq", "7000", 7000) is False
    assert leaf("eq", 7000, "7000") is False
    assert leaf("neq", 7000, "7000") is False
    for op in ("gt", "gte", "lt", "lte"):
        assert leaf(op, "100", 50) is False
        assert leaf(op, 100, "50") is False


def test_string_eq_neq_exact_case_and_no_trimming():
    assert leaf("eq", "Dhaka", "Dhaka") is True
    assert leaf("eq", "Dhaka", "dhaka") is False
    assert leaf("eq", "Dhaka", " Dhaka ") is False
    assert leaf("neq", "Dhaka", "dhaka") is True
    assert leaf("neq", "Dhaka", "Dhaka ") is True
    assert leaf("neq", "Dhaka", "Dhaka") is False
    # Empty string is present (not missing)
    assert leaf("is_missing", "", None) is False
    assert leaf("eq", "", "") is True


# =====================================================================
# 3. in / not_in with mixed-type elements and empty lists
# =====================================================================

def test_in_and_not_in_mixed_types_and_empty_lists():
    # Empty list: in is false, not_in is true (for any present fact)
    assert leaf("in", "BD", []) is False
    assert leaf("not_in", "BD", []) is True
    assert leaf("in", 1, []) is False
    assert leaf("not_in", 1, []) is True
    assert leaf("in", True, []) is False
    assert leaf("not_in", True, []) is True

    # Mixed-type elements: different types never equal the fact
    assert leaf("in", True, [1, "true", 0]) is False
    assert leaf("not_in", True, [1, "true", 0]) is True

    assert leaf("in", 1, [True, "1", False, 0]) is False
    assert leaf("not_in", 1, [True, "1", False, 0]) is True

    assert leaf("in", 0, [False, "0", None]) is False
    assert leaf("not_in", 0, [False, "0", None]) is True

    assert leaf("in", "1", [1, True, "1"]) is True
    assert leaf("not_in", "1", [1, True, "1"]) is False

    assert leaf("in", False, [0, "false", False]) is True
    assert leaf("not_in", False, [0, "false", False]) is False


# =====================================================================
# 4. contains_any: NFC normalization, lower-casing, empty string, non-string
# =====================================================================

def test_contains_any_nfc_lowercase_empty_and_non_string():
    # Case-insensitive substring on both sides
    assert leaf("contains_any", "Send INVEST Bonus Now", ["bonus"]) is True
    assert leaf("contains_any", "send invest bonus now", ["INVEST"]) is True
    assert leaf("contains_any", "plain payment", ["invest", "lottery"]) is False

    # Empty array is always false
    assert leaf("contains_any", "anything", []) is False
    assert leaf("contains_any", "", []) is False

    # Empty-string element matches any PRESENT string (including "")
    assert leaf("contains_any", "hello", [""]) is True
    assert leaf("contains_any", "hello", ["nomatch", ""]) is True
    assert leaf("contains_any", "", [""]) is True
    # Missing / null does NOT match [""]
    assert leaf("contains_any", MISSING, [""]) is False
    assert leaf("contains_any", None, [""]) is False

    # Non-string fact is always false (even with [""])
    assert leaf("contains_any", 12345, ["123"]) is False
    assert leaf("contains_any", 12345, [""]) is False
    assert leaf("contains_any", True, ["true"]) is False
    assert leaf("contains_any", True, [""]) is False
    assert leaf("contains_any", ["abc"], ["abc"]) is False

    # Unicode NFC normalization on both sides:
    # Latin: precomposed "Café" (\u00e9) vs decomposed "CAFE\u0301" (E + combining acute)
    assert leaf("contains_any", "CAFE\u0301 LATTE", ["caf\u00e9"]) is True
    assert leaf("contains_any", "caf\u00e9 latte", ["CAFE\u0301"]) is True

    # Bangla: vowel sign O composed \u09cb ("বোনাস") vs decomposed \u09c7\u09be
    composed_bangla = "ব\u09cbনাস"
    decomposed_bangla = "ব\u09c7\u09beনাস"
    assert composed_bangla != decomposed_bangla
    assert leaf("contains_any", f"আজকের {decomposed_bangla} টাকা", [composed_bangla]) is True
    assert leaf("contains_any", f"আজকের {composed_bangla} টাকা", [decomposed_bangla]) is True


# =====================================================================
# 5. Compound conditions: empty all / any, nesting, not
# =====================================================================

def test_empty_all_and_empty_any_and_nesting():
    ctx = DictCtx({"a": 10, "b": "OK"})
    assert cond({"all": []}, ctx) is True
    assert cond({"any": []}, ctx) is False
    assert cond({"not": {"all": []}}, ctx) is False
    assert cond({"not": {"any": []}}, ctx) is True

    nested = {
        "all": [
            {"fact": "a", "op": "gte", "value": 10},
            {"any": [
                {"fact": "b", "op": "eq", "value": "NO"},
                {"not": {"fact": "missing_fact", "op": "eq", "value": 1}},
            ]},
        ]
    }
    assert cond(nested, ctx) is True


# =====================================================================
# 6. Integers larger than 32 bits (and > 53-bit IEEE 754 float boundary)
# =====================================================================

def test_integers_larger_than_32_bits_and_53_bits():
    big32 = 5_000_000_000          # > 2**32 - 1 (4,294,967,295)
    big53 = 2**53 + 1              # 9007199254740993 (not exactly representable in float64)
    big53_prev = 2**53             # 9007199254740992
    huge = 10**18

    assert leaf("gt", big32, 4_294_967_295) is True
    assert leaf("eq", big32, 5_000_000_000) is True
    assert leaf("gt", big53, big53_prev) is True
    assert leaf("eq", big53, big53_prev) is False
    assert leaf("neq", big53, big53_prev) is True
    assert leaf("gte", huge, huge) is True
    assert leaf("lte", -huge, -big32) is True
    assert leaf("in", big53, [big53_prev, big53]) is True
    assert leaf("not_in", big53, [big53_prev]) is True


# =====================================================================
# 7. reported_facts and money pipeline unit checks
# =====================================================================

def test_reported_facts_filters_event_and_unknown_and_keeps_post_stop():
    rules = [
        {
            "id": "R-1",
            "when": {"all": [
                {"fact": "event.amount", "op": "gte", "value": 100},
                {"fact": "txn.hour", "op": "gte", "value": 0},
                {"fact": "UNDEFINED:risk_score", "op": "gt", "value": 5},
            ]},
            "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": False},
            "stop": True,
        },
        {
            "id": "R-2",
            "when": {"all": [
                {"fact": "f.out_count_10m", "op": "gte", "value": 1},
                {"fact": "txn.hour", "op": "lt", "value": 24},
            ]},
            "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False},
            "stop": False,
        },
    ]
    assert reported_facts(rules) == ["txn.hour", "f.out_count_10m"]


def test_money_out_frozen_before_insufficient_funds_and_exact_balance():
    s = fake_session(bal={"A-1": 500}, frozen={"A-1"})
    ev = sample_transfer(seq=2, amount=1000)
    # Frozen AND insufficient funds -> step 2 (ACCOUNT_FROZEN) wins over step 3!
    res = money_out(s, ev, epoch(ev["ts"]))
    assert res["decision"] == "DECLINE"
    assert res["reason_codes"] == ["ACCOUNT_FROZEN"]
    assert res["matched_rules"] == []
    assert res["actions"] == []
    assert res["balance_after"] == 500
    assert res["facts"] == {}

    # Exact balance (500 == 500) is NOT insufficient funds
    s2 = fake_session(bal={"A-1": 500})
    ev2 = sample_transfer(seq=2, amount=500)
    res2 = money_out(s2, ev2, epoch(ev2["ts"]))
    assert res2["decision"] == "APPROVE"
    assert res2["balance_after"] == 0


def test_money_in_credits_frozen_account():
    s = fake_session(bal={"A-1": 1000}, frozen={"A-1"})
    ev = {
        "session_id": "S-1", "seq": 2, "type": "SALARY_CREDIT",
        "ts": "2026-12-10T23:00:00+06:00", "received_at": "2026-12-10T23:00:00+06:00",
        "account_id": "A-1", "amount": 5000, "source": "Employer",
    }
    res = money_in(s, ev)
    assert res["decision"] == "APPROVE"
    assert res["reason_codes"] == ["NONE"]
    assert res["matched_rules"] == []
    assert res["actions"] == []
    assert res["balance_after"] == 6000
    assert res["facts"] == {}
    assert s.bal["A-1"] == 6000


def test_hold_capacity_zero_and_verdict_edge_cases():
    rule_hold = {
        "id": "R-H",
        "when": {"fact": "event.amount", "op": "gte", "value": 1},
        "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False},
        "stop": False,
    }
    s = fake_session(bal={"A-1": 10000, "A-2": 5000}, cap=0, rules=[rule_hold])
    ev = sample_transfer(seq=2, amount=3000, rail="INTERNAL", to="A-2")
    res = money_out(s, ev, epoch(ev["ts"]))
    # cap=0: HOLD turns into APPROVE with HOLD_CAPACITY_EXCEEDED, matched_rules unchanged, receiver credited!
    assert res["decision"] == "APPROVE"
    assert res["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    assert res["matched_rules"] == ["R-H"]
    assert res["balance_after"] == 7000
    assert s.bal["A-2"] == 8000
    assert 2 not in s.holds

    # Verdict on non-existent seq -> no crash, no balance change
    apply_verdict(s, {"ref_seq": 999, "verdict": "FRAUD"})
    assert s.bal["A-1"] == 7000
    assert s.bal["A-2"] == 8000
    assert s.fraud_payees == set()
