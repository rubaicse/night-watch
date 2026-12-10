"""Unit tests for features.py against Rule Language §1.5, §1.6, and §2.

Every expected value is derived by hand from the specification keyword table.
"""
from datetime import datetime
from types import SimpleNamespace

import pytest

from common import MISSING
from features import BUILTINS, FEATURES, Ctx


def epoch(ts_str: str) -> int:
    return int(datetime.fromisoformat(ts_str).timestamp())


def fake_session(history=None, bal=None, fraud_payees=None, frozen=None, holds=None,
                 hold_used=None, cap=5, by_seq=None, ruleset=None):
    return SimpleNamespace(
        bal=dict(bal or {"A-1": 50000, "A-2": 20000}),
        frozen=set(frozen or ()),
        fraud_payees=set(fraud_payees or ()),
        holds=dict(holds or {}),
        hold_used=dict(hold_used or {}),
        cap=cap,
        history=list(history or []),
        by_seq=dict(by_seq or {}),
        ruleset=ruleset or {"default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [], "fact_names": []},
    )


def customer(cid="C-1", avg_monthly_out=30000, home_geo="Dhaka", segment="SALARIED"):
    return {
        "id": cid,
        "segment": segment,
        "age_band": "26-35",
        "account_age_days": 365,
        "last_active_days": 2,
        "avg_monthly_out": avg_monthly_out,
        "home_geo": home_geo,
    }


_OMIT = object()


def make_transfer(ts_str, acct="A-1", cid="C-1", amount=1000, to="X-1", device="D-1",
                  geo="Dhaka", first_seen=None, memo="rent", rail="NPSB",
                  avg_monthly_out=30000, home_geo="Dhaka", extra=None):
    ev = {
        "session_id": "S-1",
        "seq": 1,
        "type": "TRANSFER",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": customer(cid, avg_monthly_out=avg_monthly_out, home_geo=home_geo),
        "account_id": acct,
        "amount": amount,
        "rail": rail,
        "device_id": device,
        "geo": geo,
        "counterparty": {
            "account_id": to,
            "bank": "Eastern Bank",
            "name": "Payee",
            "first_seen": first_seen,
        },
    }
    if memo is not _OMIT:
        ev["memo"] = memo
    if extra:
        ev.update(extra)
    return ev


def make_mfs(ts_str, acct="A-1", cid="C-1", amount=2000, agent="AG-1", geo="Dhaka",
             memo=_OMIT, home_geo="Dhaka", extra=None):
    ev = {
        "session_id": "S-1",
        "seq": 1,
        "type": "MFS_CASHOUT",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": customer(cid, home_geo=home_geo),
        "account_id": acct,
        "amount": amount,
        "agent_id": agent,
        "geo": geo,
    }
    if memo is not _OMIT:
        ev["memo"] = memo
    if extra:
        ev.update(extra)
    return ev


def make_card(ts_str, acct="A-1", cid="C-1", amount=500, card_id="K-1", entry_mode="POS", extra=None):
    ev = {
        "session_id": "S-1",
        "seq": 1,
        "type": "CARD_TXN",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": customer(cid),
        "account_id": acct,
        "amount": amount,
        "card_id": card_id,
        "merchant": {"id": "M-1", "category": "GROCERY", "country": "BD"},
        "entry_mode": entry_mode,
    }
    if extra:
        ev.update(extra)
    return ev


def make_bill(ts_str, acct="A-1", cid="C-1", amount=800, biller="ELECTRICITY", extra=None):
    ev = {
        "session_id": "S-1",
        "seq": 1,
        "type": "BILL_PAY",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": customer(cid),
        "account_id": acct,
        "amount": amount,
        "biller_category": biller,
    }
    if extra:
        ev.update(extra)
    return ev


def make_login(ts_str, cid="C-1", device="D-1", geo="Dhaka", success=False):
    return {
        "session_id": "S-1",
        "seq": 1,
        "type": "LOGIN",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": customer(cid),
        "device_id": device,
        "geo": geo,
        "success": success,
    }


def make_sim_swap(ts_str, cid="C-1"):
    return {
        "session_id": "S-1",
        "seq": 1,
        "type": "SIM_SWAP",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": customer(cid),
    }


def make_device_change(ts_str, cid="C-1", old_dev="D-1", new_dev="D-2"):
    ev = {
        "session_id": "S-1",
        "seq": 1,
        "type": "DEVICE_CHANGE",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": customer(cid),
        "old_device_id": old_dev,
    }
    if new_dev is not _OMIT:
        ev["new_device_id"] = new_dev
    return ev


def make_password_reset(ts_str, cid="C-1", device="D-1", method="SMS_OTP"):
    ev = {
        "session_id": "S-1",
        "seq": 1,
        "type": "PASSWORD_RESET",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": customer(cid),
        "device_id": device,
    }
    if method is not _OMIT:
        ev["method"] = method
    return ev


def make_beneficiary_add(ts_str, cid="C-1", payee="X-1"):
    return {
        "session_id": "S-1",
        "seq": 1,
        "type": "BENEFICIARY_ADD",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": customer(cid),
        "beneficiary": {"account_id": payee, "bank": "Eastern Bank", "name": "Payee"},
    }


def make_salary(ts_str, acct="A-1", cid="C-1", amount=40000):
    return {
        "session_id": "S-1",
        "seq": 1,
        "type": "SALARY_CREDIT",
        "ts": ts_str,
        "received_at": ts_str,
        "customer": customer(cid),
        "account_id": acct,
        "amount": amount,
        "source": "Employer",
    }


def hist(*events):
    return [(e, epoch(e["ts"])) for e in events]


# =====================================================================
# 1. Keyword table completeness (Rule Language §2)
# =====================================================================

def test_keyword_table_exact_set_of_builtins_and_features():
    expected_builtins = {
        "account.balance",
        "txn.hour",
        "txn.geo_is_home",
        "txn.amount_pct_of_monthly_avg",
        "counterparty.is_new",
        "counterparty.first_seen_days",
        "counterparty.confirmed_fraud",
        "counterparty.mins_since_beneficiary_add",
    }
    assert set(BUILTINS) == expected_builtins

    expected_features = {
        "f.agents_90m",
        "f.bills_20m",
        "f.card_30m",
        "f.card_cnt_5m",
        "f.card_count_10m",
        "f.card_max_120m",
        "f.card_max_30m",
        "f.card_txn_15m",
        "f.cash_count_60m",
        "f.cash_max_45m",
        "f.cashouts_10m",
        "f.cp_senders_30m",
        "f.cust_amt_60m",
        "f.dev_big_60m",
        "f.dev_fail_30m",
        "f.dev_people_60m",
        "f.devices_60m",
        "f.failed_25m",
        "f.failed_logins_20m",
        "f.failed_logins_30m",
        "f.failed_logins_45m",
        "f.failed_logins_60m",
        "f.last_memo",
        "f.last_out_memo",
        "f.last_reset_method",
        "f.mins_since_device_change",
        "f.mins_since_fail",
        "f.mins_since_login",
        "f.mins_since_out",
        "f.mins_since_reset",
        "f.mins_since_sim_swap",
        "f.new_device",
        "f.out_cnt_60m",
        "f.out_count_10m",
        "f.out_count_15m",
        "f.out_count_20m",
        "f.out_count_25m",
        "f.out_count_30m",
        "f.out_new_sum_90m",
        "f.out_sum_15m",
        "f.out_sum_30m",
        "f.out_sum_30m_inc",
        "f.out_sum_60m",
        "f.out_sum_90m",
        "f.payers_60m",
        "f.senders_15m",
        "f.senders_to_cp_60m",
        "f.small_card_10m",
        "f.tr_max_60m",
    }
    assert set(FEATURES) == expected_features


def test_undefined_facts_are_missing():
    ev = make_transfer("2026-12-10T23:00:00+06:00")
    ctx = Ctx(fake_session(), ev, epoch(ev["ts"]), 50000)
    for bad in ("f.out_count_45m", "f.failed_logins_50m", "f.risk_score",
                "UNDEFINED:velocity", "not_in_table", 123, None):
        assert ctx.get(bad) is MISSING


# =====================================================================
# 2. Window boundaries: [t - W, t] inclusive on both ends, +/-1s excluded
# =====================================================================

def test_window_boundaries_inclusive_and_one_second_outside():
    # Current event at 23:00:00. For W = 10m (600s), window is [22:50:00, 23:00:00].
    h = hist(
        make_transfer("2026-12-10T22:49:59+06:00", amount=100),  # t - 601s -> OUTSIDE
        make_transfer("2026-12-10T22:50:00+06:00", amount=200),  # t - 600s -> INCLUDED (exact lower bound)
        make_bill("2026-12-10T22:55:00+06:00", amount=300),      # inside
        make_card("2026-12-10T23:00:00+06:00", amount=400),      # t        -> INCLUDED (exact upper bound)
        make_mfs("2026-12-10T23:00:01+06:00", amount=500),       # t + 1s   -> OUTSIDE
    )
    cur = make_transfer("2026-12-10T23:00:00+06:00", amount=900)
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)

    # f.out_count_10m: 22:50:00 + 22:55:00 + 23:00:00 = 3 (current does not count)
    assert ctx.get("f.out_count_10m") == 3
    # f.out_count_15m (window [22:45:00, 23:00:00]): includes 22:49:59 as well -> 4 (23:00:01 still excluded)
    assert ctx.get("f.out_count_15m") == 4
    # f.out_sum_15m: 100 + 200 + 300 + 400 = 1000
    assert ctx.get("f.out_sum_15m") == 1000


def test_window_boundaries_card_5m_10m_15m_30m_and_max():
    # Current CARD_TXN at 23:00:00, amount 150.
    h = hist(
        make_card("2026-12-10T22:29:59+06:00", amount=9999),  # t - 30m - 1s -> outside 30m
        make_card("2026-12-10T22:30:00+06:00", amount=700),   # t - 30m exact -> in 30m
        make_card("2026-12-10T22:44:59+06:00", amount=600),   # t - 15m - 1s -> outside 15m, in 30m
        make_card("2026-12-10T22:45:00+06:00", amount=500),   # t - 15m exact -> in 15m
        make_card("2026-12-10T22:49:59+06:00", amount=400),   # t - 10m - 1s -> outside 10m, in 15m
        make_card("2026-12-10T22:50:00+06:00", amount=300),   # t - 10m exact -> in 10m
        make_card("2026-12-10T22:54:59+06:00", amount=200),   # t - 5m - 1s  -> outside 5m, in 10m
        make_card("2026-12-10T22:55:00+06:00", amount=100),   # t - 5m exact -> in 5m
    )
    cur = make_card("2026-12-10T23:00:00+06:00", amount=150)
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)

    assert ctx.get("f.card_cnt_5m") == 1      # 22:55:00
    assert ctx.get("f.card_count_10m") == 3   # 22:50:00, 22:54:59, 22:55:00
    assert ctx.get("f.card_txn_15m") == 5     # + 22:45:00, 22:49:59
    assert ctx.get("f.card_30m") == 7         # + 22:30:00, 22:44:59 (22:29:59 excluded)
    assert ctx.get("f.card_max_30m") == 700   # max in 30m, current does NOT count
    assert ctx.get("f.card_max_120m") == 9999 # 22:29:59 IS within 120m!


# =====================================================================
# 3. "Current event also counts" (inc=True) vs non-inclusive (inc=False)
# =====================================================================

def test_inc_f_agents_90m():
    h = hist(
        make_mfs("2026-12-10T21:29:59+06:00", acct="A-1", agent="AG-OLD"),  # 90m+1s ago -> out
        make_mfs("2026-12-10T21:30:00+06:00", acct="A-1", agent="AG-1"),    # 90m exact -> in
        make_mfs("2026-12-10T22:00:00+06:00", acct="A-2", agent="AG-OTHER"),# other account -> out
    )
    # Current MFS_CASHOUT with new agent AG-2 -> counts -> {AG-1, AG-2} = 2
    cur_new = make_mfs("2026-12-10T23:00:00+06:00", acct="A-1", agent="AG-2")
    assert Ctx(fake_session(history=h), cur_new, epoch(cur_new["ts"]), 50000).get("f.agents_90m") == 2

    # Current MFS_CASHOUT with same agent AG-1 -> {AG-1} = 1
    cur_dup = make_mfs("2026-12-10T23:00:00+06:00", acct="A-1", agent="AG-1")
    assert Ctx(fake_session(history=h), cur_dup, epoch(cur_dup["ts"]), 50000).get("f.agents_90m") == 1

    # Current TRANSFER on A-1: does NOT qualify as MFS_CASHOUT, but A-1 has 1 earlier MFS agent -> 1
    cur_tr = make_transfer("2026-12-10T23:00:00+06:00", acct="A-1")
    assert Ctx(fake_session(history=h), cur_tr, epoch(cur_tr["ts"]), 50000).get("f.agents_90m") == 1

    # Empty history: current MFS_CASHOUT -> 1; current TRANSFER -> 0
    assert Ctx(fake_session(), cur_new, epoch(cur_new["ts"]), 50000).get("f.agents_90m") == 1
    assert Ctx(fake_session(), cur_tr, epoch(cur_tr["ts"]), 50000).get("f.agents_90m") == 0


def test_inc_payee_senders_vs_non_inc_payers_60m():
    h = hist(
        make_transfer("2026-12-10T22:05:00+06:00", acct="A-1", to="X-MULE"),  # 55m ago (in 60m, out 30m/15m)
        make_transfer("2026-12-10T22:35:00+06:00", acct="A-2", to="X-MULE"),  # 25m ago (in 60m/30m, out 15m)
        make_transfer("2026-12-10T22:50:00+06:00", acct="A-3", to="X-MULE"),  # 10m ago (in 60m/30m/15m)
        make_transfer("2026-12-10T22:55:00+06:00", acct="A-9", to="X-OTHER"), # different payee
    )
    # Current transfer from A-4 to X-MULE at 23:00:00
    cur = make_transfer("2026-12-10T23:00:00+06:00", acct="A-4", to="X-MULE")
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)

    # f.senders_15m (inc=True): {A-3, A-4} -> 2
    assert ctx.get("f.senders_15m") == 2
    # f.cp_senders_30m (inc=True): {A-2, A-3, A-4} -> 3
    assert ctx.get("f.cp_senders_30m") == 3
    # f.senders_to_cp_60m (inc=True): {A-1, A-2, A-3, A-4} -> 4
    assert ctx.get("f.senders_to_cp_60m") == 4
    # f.payers_60m (inc=False!): {A-1, A-2, A-3} -> 3 (current A-4 does NOT count!)
    assert ctx.get("f.payers_60m") == 3

    # Empty history with current transfer A-4 -> X-MULE:
    ctx_empty = Ctx(fake_session(), cur, epoch(cur["ts"]), 50000)
    assert ctx_empty.get("f.senders_15m") == 1
    assert ctx_empty.get("f.cp_senders_30m") == 1
    assert ctx_empty.get("f.senders_to_cp_60m") == 1
    assert ctx_empty.get("f.payers_60m") == 0


def test_inc_card_max_120m_vs_non_inc_card_max_30m():
    # Empty history: current CARD_TXN amount 450
    cur = make_card("2026-12-10T23:00:00+06:00", card_id="K-1", amount=450)
    ctx_empty = Ctx(fake_session(), cur, epoch(cur["ts"]), 50000)
    assert ctx_empty.get("f.card_max_120m") == 450      # current counts
    assert ctx_empty.get("f.card_max_30m") is MISSING   # current does not count -> missing if none

    # Earlier smaller payment (200 at 22:50) -> 120m picks current 450, 30m picks earlier 200
    h = hist(make_card("2026-12-10T22:50:00+06:00", card_id="K-1", amount=200))
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)
    assert ctx.get("f.card_max_120m") == 450
    assert ctx.get("f.card_max_30m") == 200


def test_inc_out_sum_30m_inc_vs_out_sum_30m():
    h = hist(
        make_transfer("2026-12-10T22:29:59+06:00", acct="A-1", amount=9000),  # outside 30m
        make_transfer("2026-12-10T22:30:00+06:00", acct="A-1", amount=1000),  # exact lower bound
        make_bill("2026-12-10T22:45:00+06:00", acct="A-1", amount=500),
        make_salary("2026-12-10T22:50:00+06:00", acct="A-1", amount=50000),   # money-in: NOT in OUT
    )
    cur = make_mfs("2026-12-10T23:00:00+06:00", acct="A-1", amount=2500)
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)

    # Earlier qualifying: 1000 + 500 = 1500
    assert ctx.get("f.out_sum_30m") == 1500
    # Including current MFS_CASHOUT (2500): 1500 + 2500 = 4000
    assert ctx.get("f.out_sum_30m_inc") == 4000

    # On a non-OUT current event (e.g. SALARY_CREDIT), current does NOT qualify for out_sum_30m_inc
    sal = make_salary("2026-12-10T23:00:00+06:00", acct="A-1", amount=99999)
    ctx_sal = Ctx(fake_session(history=h), sal, epoch(sal["ts"]), 50000)
    assert ctx_sal.get("f.out_sum_30m_inc") == 1500


# =====================================================================
# 4. Distinct counts where values of different types differ
# =====================================================================

def test_distinct_values_of_different_types_differ():
    # "1" (str), 1 (int), True (bool), 0 (int), False (bool) are all distinct JSON values!
    h = hist(
        make_mfs("2026-12-10T22:40:00+06:00", acct="A-1", agent="1"),
        make_mfs("2026-12-10T22:41:00+06:00", acct="A-1", agent=1),
        make_mfs("2026-12-10T22:42:00+06:00", acct="A-1", agent=True),
        make_mfs("2026-12-10T22:43:00+06:00", acct="A-1", agent=0),
        make_mfs("2026-12-10T22:44:00+06:00", acct="A-1", agent=False),
        make_mfs("2026-12-10T22:45:00+06:00", acct="A-1", agent=1),      # duplicate int 1
        make_mfs("2026-12-10T22:46:00+06:00", acct="A-1", agent=None),   # missing -> skipped
    )
    cur = make_mfs("2026-12-10T23:00:00+06:00", acct="A-1", agent="1")   # duplicate str "1"
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)
    assert ctx.get("f.agents_90m") == 5


def test_distinct_dev_people_and_devices_mixed_types():
    h = hist(
        make_login("2026-12-10T22:30:00+06:00", cid="1", device="D-1", success=True),
        make_transfer("2026-12-10T22:35:00+06:00", cid=1, device="D-1"),
        make_login("2026-12-10T22:40:00+06:00", cid=True, device="D-1", success=False),
        make_login("2026-12-10T22:41:00+06:00", cid="C-1", device="10", success=True),
        make_login("2026-12-10T22:42:00+06:00", cid="C-1", device=10, success=False),
    )
    cur = make_transfer("2026-12-10T23:00:00+06:00", cid="C-1", device="D-1")
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)

    # f.dev_people_60m (inc=False): "1", 1, True on D-1 -> 3
    assert ctx.get("f.dev_people_60m") == 3
    # f.devices_60m (inc=False, LOGIN of C-1): "10", 10 -> 2
    assert ctx.get("f.devices_60m") == 2


# =====================================================================
# 5. Missing key on current event -> MISSING; past events missing key never count
# =====================================================================

def test_missing_key_on_current_event_returns_missing():
    h = hist(
        make_card("2026-12-10T22:55:00+06:00", card_id="K-1", amount=50),
        make_login("2026-12-10T22:55:00+06:00", device="D-1", success=False),
        make_transfer("2026-12-10T22:55:00+06:00", acct="A-2", to="X-1", device="D-1", amount=20000),
    )
    s = fake_session(history=h)

    # TRANSFER has no card_id -> every card feature is MISSING
    tr = make_transfer("2026-12-10T23:00:00+06:00", acct="A-1", to="X-1", device="D-1")
    ctx_tr = Ctx(s, tr, epoch(tr["ts"]), 50000)
    for feat in ("f.card_30m", "f.card_cnt_5m", "f.card_count_10m", "f.card_txn_15m",
                 "f.card_max_30m", "f.card_max_120m", "f.small_card_10m"):
        assert ctx_tr.get(feat) is MISSING

    # CARD_TXN has no device_id and no counterparty.account_id
    card = make_card("2026-12-10T23:00:00+06:00", acct="A-1", card_id="K-1")
    ctx_card = Ctx(s, card, epoch(card["ts"]), 50000)
    for feat in ("f.dev_big_60m", "f.dev_fail_30m", "f.dev_people_60m",
                 "f.cp_senders_30m", "f.payers_60m", "f.senders_15m", "f.senders_to_cp_60m"):
        assert ctx_card.get(feat) is MISSING

    # Event with account_id=None -> account-keyed features are MISSING
    no_acct = make_transfer("2026-12-10T23:00:00+06:00", acct=None)
    ctx_no_acct = Ctx(s, no_acct, epoch(no_acct["ts"]), 50000)
    assert ctx_no_acct.get("f.out_count_10m") is MISSING
    assert ctx_no_acct.get("f.agents_90m") is MISSING
    assert ctx_no_acct.get("f.last_memo") is MISSING
    assert ctx_no_acct.get("f.mins_since_out") is MISSING


def test_past_events_missing_key_or_wrong_key_type_never_count():
    # MFS_CASHOUT has no device_id; transfer with device_id=None; transfer with device_id=1 (int vs "1")
    h = hist(
        make_mfs("2026-12-10T22:50:00+06:00", amount=25000),                           # no device_id
        make_transfer("2026-12-10T22:51:00+06:00", device=None, amount=25000),        # null device_id
        make_transfer("2026-12-10T22:52:00+06:00", device=1, amount=25000),           # int 1 != str "1"
        make_transfer("2026-12-10T22:53:00+06:00", device="1", amount=25000),         # matches str "1"
    )
    cur = make_transfer("2026-12-10T23:00:00+06:00", device="1", amount=100)
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)
    assert ctx.get("f.dev_big_60m") == 1

    # Even if current event ALSO has device_id=None, it must NOT match past device_id=None -> MISSING
    cur_null = make_transfer("2026-12-10T23:00:00+06:00", device=None, amount=100)
    assert Ctx(fake_session(history=h), cur_null, epoch(cur_null["ts"]), 50000).get("f.dev_big_60m") is MISSING


# =====================================================================
# 6. "last" features: null/absent memo on latest event -> MISSING (no fallback)
# =====================================================================

def test_last_memo_does_not_fall_back_when_latest_is_null_or_absent():
    # Older transfer has a memo, latest transfer has memo=None -> MISSING (no fallback!)
    h_null = hist(
        make_transfer("2026-12-10T22:10:00+06:00", acct="A-1", memo="older memo"),
        make_transfer("2026-12-10T22:20:00+06:00", acct="A-1", memo=None),
    )
    cur = make_transfer("2026-12-10T23:00:00+06:00", acct="A-1", memo="current")
    ctx_null = Ctx(fake_session(history=h_null), cur, epoch(cur["ts"]), 50000)
    assert ctx_null.get("f.last_memo") is MISSING
    assert ctx_null.get("f.last_out_memo") is MISSING

    # Latest transfer omits memo key completely -> MISSING (no fallback!)
    h_absent = hist(
        make_transfer("2026-12-10T22:10:00+06:00", acct="A-1", memo="older memo"),
        make_transfer("2026-12-10T22:20:00+06:00", acct="A-1", memo=_OMIT),
    )
    ctx_absent = Ctx(fake_session(history=h_absent), cur, epoch(cur["ts"]), 50000)
    assert ctx_absent.get("f.last_memo") is MISSING
    assert ctx_absent.get("f.last_out_memo") is MISSING

    # Latest transfer has memo="" (empty string is present, NOT missing!)
    h_empty = hist(
        make_transfer("2026-12-10T22:10:00+06:00", acct="A-1", memo="older"),
        make_transfer("2026-12-10T22:20:00+06:00", acct="A-1", memo=""),
    )
    ctx_empty = Ctx(fake_session(history=h_empty), cur, epoch(cur["ts"]), 50000)
    assert ctx_empty.get("f.last_memo") == ""


def test_last_memo_vs_last_out_memo_and_reset_and_new_device():
    h = hist(
        make_password_reset("2026-12-10T22:05:00+06:00", cid="C-1", method="SMS_OTP"),
        make_transfer("2026-12-10T22:10:00+06:00", acct="A-1", memo="tr-memo"),
        make_device_change("2026-12-10T22:15:00+06:00", cid="C-1", old_dev="D-1", new_dev="D-2"),
        make_mfs("2026-12-10T22:20:00+06:00", acct="A-1", memo="mfs-memo"),
        make_password_reset("2026-12-10T22:25:00+06:00", cid="C-1", method="CALL_CENTER"),
        make_password_reset("2026-12-10T22:26:00+06:00", cid="C-2", method="EMAIL"),
        make_device_change("2026-12-10T22:30:00+06:00", cid="C-1", old_dev="D-2", new_dev="D-3"),
    )
    cur = make_transfer("2026-12-10T23:00:00+06:00", acct="A-1", cid="C-1")
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)

    # f.last_memo only sees TRANSFER -> "tr-memo"; f.last_out_memo sees TRANSFER & MFS_CASHOUT -> "mfs-memo"
    assert ctx.get("f.last_memo") == "tr-memo"
    assert ctx.get("f.last_out_memo") == "mfs-memo"
    assert ctx.get("f.last_reset_method") == "CALL_CENTER"
    assert ctx.get("f.new_device") == "D-3"

    # Empty history -> all MISSING
    ctx_empty = Ctx(fake_session(), cur, epoch(cur["ts"]), 50000)
    assert ctx_empty.get("f.last_memo") is MISSING
    assert ctx_empty.get("f.last_out_memo") is MISSING
    assert ctx_empty.get("f.last_reset_method") is MISSING
    assert ctx_empty.get("f.new_device") is MISSING


# =====================================================================
# 7. "since" features rounded down to whole minutes
# =====================================================================

@pytest.mark.parametrize("past_ts,cur_ts,expected_mins", [
    ("2026-12-10T23:00:00+06:00", "2026-12-10T23:00:00+06:00", 0),   # 0s -> 0
    ("2026-12-10T22:59:01+06:00", "2026-12-10T23:00:00+06:00", 0),   # 59s -> 0 (rounded down)
    ("2026-12-10T22:59:00+06:00", "2026-12-10T23:00:00+06:00", 1),   # 60s -> 1
    ("2026-12-10T22:58:01+06:00", "2026-12-10T23:00:00+06:00", 1),   # 119s -> 1
    ("2026-12-10T22:58:00+06:00", "2026-12-10T23:00:00+06:00", 2),   # 120s -> 2
    ("2026-12-10T22:00:01+06:00", "2026-12-10T23:00:00+06:00", 59),  # 3599s -> 59
    ("2026-12-10T22:00:00+06:00", "2026-12-10T23:00:00+06:00", 60),  # 3600s -> 60
])
def test_since_rounding_down(past_ts, cur_ts, expected_mins):
    h = hist(make_sim_swap(past_ts, cid="C-1"))
    cur = make_transfer(cur_ts, cid="C-1")
    ctx = Ctx(fake_session(history=h), cur, epoch(cur_ts), 50000)
    assert ctx.get("f.mins_since_sim_swap") == expected_mins


def test_all_since_features_filters_and_latest():
    h = hist(
        make_sim_swap("2026-12-10T22:00:00+06:00", cid="C-1"),
        make_login("2026-12-10T22:30:00+06:00", cid="C-1", success=False),        # 30m ago
        make_login("2026-12-10T22:35:00+06:00", cid="C-1", success=True),         # 25m ago
        make_device_change("2026-12-10T22:40:30+06:00", cid="C-1"),               # 19m30s -> 19
        make_sim_swap("2026-12-10T22:45:00+06:00", cid="C-1"),                    # latest: 15m ago
        make_password_reset("2026-12-10T22:50:01+06:00", cid="C-1"),              # 9m59s -> 9
        make_bill("2026-12-10T22:52:10+06:00", acct="A-1"),                       # 7m50s -> 7
        make_login("2026-12-10T22:55:00+06:00", cid="C-1", success=0),            # NOT bool False -> ignored
        make_login("2026-12-10T22:56:00+06:00", cid="C-1", success=1),            # NOT bool True -> ignored
        make_salary("2026-12-10T22:59:00+06:00", acct="A-1"),                     # money-in: NOT OUT
    )
    cur = make_transfer("2026-12-10T23:00:00+06:00", acct="A-1", cid="C-1")
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)

    assert ctx.get("f.mins_since_sim_swap") == 15
    assert ctx.get("f.mins_since_device_change") == 19
    assert ctx.get("f.mins_since_reset") == 9
    assert ctx.get("f.mins_since_fail") == 30
    assert ctx.get("f.mins_since_login") == 25
    assert ctx.get("f.mins_since_out") == 7

    # Empty history -> all MISSING
    ctx_empty = Ctx(fake_session(), cur, epoch(cur["ts"]), 50000)
    for feat in ("f.mins_since_sim_swap", "f.mins_since_device_change", "f.mins_since_reset",
                 "f.mins_since_fail", "f.mins_since_login", "f.mins_since_out"):
        assert ctx_empty.get(feat) is MISSING


# =====================================================================
# 8. Sums skipping events without an amount (f.cust_amt_60m over LOGIN)
# =====================================================================

def test_cust_amt_60m_skips_logins_without_amount():
    h = hist(
        make_transfer("2026-12-10T21:59:59+06:00", cid="C-1", amount=50000),       # outside 60m
        make_login("2026-12-10T22:10:00+06:00", cid="C-1", success=True),          # no amount -> skipped
        make_login("2026-12-10T22:15:00+06:00", cid="C-1", success=False),         # no amount -> skipped
        make_transfer("2026-12-10T22:20:00+06:00", cid="C-1", amount=4000),        # counts
        make_mfs("2026-12-10T22:25:00+06:00", cid="C-1", amount=9000),             # MFS not in (TRANSFER, LOGIN)
        make_transfer("2026-12-10T22:30:00+06:00", cid="C-2", amount=8000),        # other customer
    )
    cur = make_transfer("2026-12-10T23:00:00+06:00", cid="C-1", amount=3000)       # current does not count
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)
    assert ctx.get("f.cust_amt_60m") == 4000

    # Only LOGINs in history -> 0
    h_logins = hist(make_login("2026-12-10T22:50:00+06:00", cid="C-1", success=True))
    assert Ctx(fake_session(history=h_logins), cur, epoch(cur["ts"]), 50000).get("f.cust_amt_60m") == 0


# =====================================================================
# 9. Filters: success == false (strict bool), amount >= 10000, amount <= 100, first_seen null
# =====================================================================

def test_filter_failed_logins_strict_boolean_and_windows():
    h = hist(
        make_login("2026-12-10T22:00:00+06:00", cid="C-1", device="D-1", success=False),   # 60m exact
        make_login("2026-12-10T22:15:00+06:00", cid="C-1", device="D-1", success=False),   # 45m exact
        make_login("2026-12-10T22:30:00+06:00", cid="C-1", device="D-1", success=False),   # 30m exact
        make_login("2026-12-10T22:35:00+06:00", cid="C-1", device="D-1", success=False),   # 25m exact
        make_login("2026-12-10T22:40:00+06:00", cid="C-1", device="D-1", success=False),   # 20m exact
        # Non-qualifying logins (must NOT count):
        make_login("2026-12-10T22:50:00+06:00", cid="C-1", device="D-1", success=True),
        make_login("2026-12-10T22:51:00+06:00", cid="C-1", device="D-1", success=0),
        make_login("2026-12-10T22:52:00+06:00", cid="C-1", device="D-1", success="false"),
        make_login("2026-12-10T22:53:00+06:00", cid="C-1", device="D-1", success=None),
        make_login("2026-12-10T22:54:00+06:00", cid="C-1", device="D-1", success=""),
    )
    cur = make_transfer("2026-12-10T23:00:00+06:00", cid="C-1", device="D-1")
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)

    assert ctx.get("f.failed_logins_20m") == 1
    assert ctx.get("f.failed_25m") == 2
    assert ctx.get("f.failed_logins_30m") == 3
    assert ctx.get("f.dev_fail_30m") == 3
    assert ctx.get("f.failed_logins_45m") == 4
    assert ctx.get("f.failed_logins_60m") == 5


def test_filter_amount_gte_10000_and_amount_lte_100():
    h = hist(
        # For f.dev_big_60m (TRANSFER or MFS_CASHOUT, device_id, amount >= 10000)
        make_transfer("2026-12-10T22:30:00+06:00", device="D-1", amount=9999),      # < 10000 -> out
        make_transfer("2026-12-10T22:31:00+06:00", device="D-1", amount=10000),     # == 10000 -> in
        make_transfer("2026-12-10T22:32:00+06:00", device="D-1", amount=50000),     # > 10000 -> in
        make_transfer("2026-12-10T22:33:00+06:00", device="D-1", amount="20000"),   # string -> out
        make_transfer("2026-12-10T22:34:00+06:00", device="D-1", amount=True),      # bool -> out
        # For f.small_card_10m (CARD_TXN, card_id, amount <= 100)
        make_card("2026-12-10T22:50:00+06:00", card_id="K-1", amount=1),            # <= 100 -> in
        make_card("2026-12-10T22:51:00+06:00", card_id="K-1", amount=100),          # == 100 -> in
        make_card("2026-12-10T22:52:00+06:00", card_id="K-1", amount=101),          # > 100 -> out
        make_card("2026-12-10T22:53:00+06:00", card_id="K-1", amount=False),        # bool -> out
        make_card("2026-12-10T22:54:00+06:00", card_id="K-1", amount=True),         # bool -> out
        make_card("2026-12-10T22:55:00+06:00", card_id="K-1", amount="50"),         # string -> out
    )
    cur_tr = make_transfer("2026-12-10T23:00:00+06:00", device="D-1", amount=20000)
    assert Ctx(fake_session(history=h), cur_tr, epoch(cur_tr["ts"]), 50000).get("f.dev_big_60m") == 2

    cur_card = make_card("2026-12-10T23:00:00+06:00", card_id="K-1", amount=50)
    assert Ctx(fake_session(history=h), cur_card, epoch(cur_card["ts"]), 50000).get("f.small_card_10m") == 2


def test_filter_first_seen_null_in_out_new_sum_90m():
    no_fs = make_transfer("2026-12-10T22:10:00+06:00", acct="A-1", amount=3000)
    del no_fs["counterparty"]["first_seen"]

    h = hist(
        make_transfer("2026-12-10T21:29:59+06:00", acct="A-1", amount=99999, first_seen=None),  # outside 90m
        make_transfer("2026-12-10T21:30:00+06:00", acct="A-1", amount=1000, first_seen=None),   # exact 90m, null -> in
        no_fs,                                                                                  # missing key -> in
        make_transfer("2026-12-10T22:20:00+06:00", acct="A-1", amount=5000, first_seen="2026-11-01"),  # known payee -> out
        make_mfs("2026-12-10T22:30:00+06:00", acct="A-1", amount=7000),                         # MFS not TRANSFER -> out
    )
    cur = make_transfer("2026-12-10T23:00:00+06:00", acct="A-1", amount=2000, first_seen=None)
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)
    assert ctx.get("f.out_new_sum_90m") == 4000


def test_remaining_feature_families():
    h = hist(
        make_transfer("2026-12-10T21:59:59+06:00", acct="A-1", cid="C-1", amount=99000),  # 60m+1s -> out of 60m, in 90m
        make_transfer("2026-12-10T22:00:00+06:00", acct="A-1", cid="C-1", amount=8800),   # 60m exact
        make_mfs("2026-12-10T22:10:00+06:00", acct="A-2", cid="C-1", amount=1500),        # same C-1, diff acct, 50m ago
        make_mfs("2026-12-10T22:20:00+06:00", acct="A-1", cid="C-1", amount=4500),        # 40m ago (in 45m & 60m)
        make_bill("2026-12-10T22:39:59+06:00", acct="A-1", amount=100),                   # outside 20m, in 25m
        make_bill("2026-12-10T22:40:00+06:00", acct="A-1", amount=200),                   # exact 20m
        make_mfs("2026-12-10T22:55:00+06:00", acct="A-1", cid="C-1", amount=1200),        # 5m ago (in 10m, 45m, 60m)
    )
    cur = make_transfer("2026-12-10T23:00:00+06:00", acct="A-1", cid="C-1", amount=100)
    ctx = Ctx(fake_session(history=h), cur, epoch(cur["ts"]), 50000)

    assert ctx.get("f.bills_20m") == 1
    assert ctx.get("f.cash_count_60m") == 3    # keyed by customer.id C-1: 22:10 + 22:20 + 22:55
    assert ctx.get("f.cash_max_45m") == 4500   # keyed by account_id A-1: max(4500, 1200)
    assert ctx.get("f.cashouts_10m") == 1      # keyed by account_id A-1: 22:55
    assert ctx.get("f.tr_max_60m") == 8800     # 21:59:59 excluded
    assert ctx.get("f.out_count_20m") == 2     # A-1: 22:40 bill + 22:55 mfs
    assert ctx.get("f.out_count_25m") == 3     # + 22:39:59 bill
    assert ctx.get("f.out_count_30m") == 3
    assert ctx.get("f.out_cnt_60m") == 5       # A-1: 22:00 tr + 22:20 mfs + 22:39:59 bill + 22:40 bill + 22:55 mfs
    assert ctx.get("f.out_sum_60m") == 8800 + 4500 + 100 + 200 + 1200
    assert ctx.get("f.out_sum_90m") == 99000 + 8800 + 4500 + 100 + 200 + 1200


# =====================================================================
# 10. Built-in facts (Rule Language §1.5, §2)
# =====================================================================

def test_builtin_account_balance_before_event():
    ev = make_transfer("2026-12-10T23:00:00+06:00", amount=1000)
    s = fake_session(bal={"A-1": 12345})
    assert Ctx(s, ev, epoch(ev["ts"]), 12345).get("account.balance") == 12345
    assert Ctx(s, ev, epoch(ev["ts"]), 0).get("account.balance") == 0

    # Money-out events only: missing on LOGIN and SALARY_CREDIT
    login = make_login("2026-12-10T23:00:00+06:00")
    sal = make_salary("2026-12-10T23:00:00+06:00")
    assert Ctx(s, login, epoch(login["ts"]), 12345).get("account.balance") is MISSING
    assert Ctx(s, sal, epoch(sal["ts"]), 12345).get("account.balance") is MISSING


@pytest.mark.parametrize("ts_str,expected_hour", [
    ("2026-12-10T22:00:00+06:00", 22),
    ("2026-12-10T23:59:59+06:00", 23),
    ("2026-12-11T00:00:00+06:00", 0),   # midnight Dhaka (18:00 UTC)
    ("2026-12-11T03:45:12+06:00", 3),
    ("2026-12-10T18:15:00+00:00", 0),   # UTC 18:15 == Dhaka 00:15
])
def test_builtin_txn_hour_dhaka_time(ts_str, expected_hour):
    ev = make_transfer(ts_str)
    assert Ctx(fake_session(), ev, epoch(ts_str), 50000).get("txn.hour") == expected_hour


def test_builtin_txn_hour_missing_on_non_money_out():
    login = make_login("2026-12-10T23:00:00+06:00")
    sal = make_salary("2026-12-10T23:00:00+06:00")
    assert Ctx(fake_session(), login, epoch(login["ts"]), 50000).get("txn.hour") is MISSING
    assert Ctx(fake_session(), sal, epoch(sal["ts"]), 50000).get("txn.hour") is MISSING


def test_builtin_txn_geo_is_home():
    s = fake_session()
    tr_home = make_transfer("2026-12-10T23:00:00+06:00", geo="Rajshahi", home_geo="Rajshahi")
    tr_away = make_transfer("2026-12-10T23:00:00+06:00", geo="Dhaka", home_geo="Rajshahi")
    tr_case = make_transfer("2026-12-10T23:00:00+06:00", geo="rajshahi", home_geo="Rajshahi")
    mfs_home = make_mfs("2026-12-10T23:00:00+06:00", geo="Sylhet", home_geo="Sylhet")
    card = make_card("2026-12-10T23:00:00+06:00")
    card_extra_geo = make_card("2026-12-10T23:00:00+06:00", extra={"geo": "Dhaka"})
    bill = make_bill("2026-12-10T23:00:00+06:00")
    login = make_login("2026-12-10T23:00:00+06:00", geo="Dhaka")

    assert Ctx(s, tr_home, epoch(tr_home["ts"]), 50000).get("txn.geo_is_home") is True
    assert Ctx(s, tr_away, epoch(tr_away["ts"]), 50000).get("txn.geo_is_home") is False
    assert Ctx(s, tr_case, epoch(tr_case["ts"]), 50000).get("txn.geo_is_home") is False
    assert Ctx(s, mfs_home, epoch(mfs_home["ts"]), 50000).get("txn.geo_is_home") is True
    # Missing on CARD_TXN (even with extra unlisted geo), BILL_PAY, and non-money-out events (LOGIN)
    assert Ctx(s, card, epoch(card["ts"]), 50000).get("txn.geo_is_home") is MISSING
    assert Ctx(s, card_extra_geo, epoch(card_extra_geo["ts"]), 50000).get("txn.geo_is_home") is MISSING
    assert Ctx(s, bill, epoch(bill["ts"]), 50000).get("txn.geo_is_home") is MISSING
    assert Ctx(s, login, epoch(login["ts"]), 50000).get("txn.geo_is_home") is MISSING


@pytest.mark.parametrize("amount,avg_out,expected", [
    (15000, 30000, 50),
    (1000, 30000, 3),        # floor(100000 / 30000) = 3
    (500, 0, 50000),         # max(1, 0) = 1 -> floor(500 * 100 / 1) = 50000
    (1, 101, 0),             # floor(100 / 101) = 0
    (10**16 + 1, 1, (10**16 + 1) * 100),  # > 53-bit exact integer math
])
def test_builtin_amount_pct_of_monthly_avg(amount, avg_out, expected):
    ev = make_transfer("2026-12-10T23:00:00+06:00", amount=amount, avg_monthly_out=avg_out)
    assert Ctx(fake_session(), ev, epoch(ev["ts"]), 10**18).get("txn.amount_pct_of_monthly_avg") == expected


def test_builtin_amount_pct_missing_on_non_money_out():
    sal = make_salary("2026-12-10T23:00:00+06:00", amount=5000)
    assert Ctx(fake_session(), sal, epoch(sal["ts"]), 50000).get("txn.amount_pct_of_monthly_avg") is MISSING


def test_builtin_counterparty_first_seen_days_dhaka_calendar():
    s = fake_session()
    # 2026-12-10 23:59:59+06:00 is still Dec 10 in Dhaka -> 0 days since 2026-12-10
    e0 = make_transfer("2026-12-10T23:59:59+06:00", first_seen="2026-12-10")
    assert Ctx(s, e0, epoch(e0["ts"]), 50000).get("counterparty.first_seen_days") == 0

    # 2026-12-11 00:00:00+06:00 is Dec 11 in Dhaka (even though Dec 10 18:00 UTC!) -> 1 day
    e1 = make_transfer("2026-12-11T00:00:00+06:00", first_seen="2026-12-10")
    assert Ctx(s, e1, epoch(e1["ts"]), 50000).get("counterparty.first_seen_days") == 1

    # UTC timestamp corresponding to Dhaka 2026-12-11 00:15 -> Dec 11 - Dec 10 = 1 day
    e_utc = make_transfer("2026-12-10T18:15:00+00:00", first_seen="2026-12-10")
    assert Ctx(s, e_utc, epoch(e_utc["ts"]), 50000).get("counterparty.first_seen_days") == 1

    # 30 days ago
    e30 = make_transfer("2026-12-10T22:00:00+06:00", first_seen="2026-11-10")
    assert Ctx(s, e30, epoch(e30["ts"]), 50000).get("counterparty.first_seen_days") == 30

    # first_seen null -> MISSING
    e_new = make_transfer("2026-12-10T22:00:00+06:00", first_seen=None)
    assert Ctx(s, e_new, epoch(e_new["ts"]), 50000).get("counterparty.first_seen_days") is MISSING


def test_builtin_counterparty_facts_on_transfers_and_missing_on_non_transfers():
    h = hist(
        make_beneficiary_add("2026-12-10T22:00:00+06:00", cid="C-1", payee="X-1"),
        make_beneficiary_add("2026-12-10T22:45:30+06:00", cid="C-1", payee="X-1"),  # latest: 14m30s -> 14
        make_beneficiary_add("2026-12-10T22:55:00+06:00", cid="C-2", payee="X-1"),  # other customer
        make_beneficiary_add("2026-12-10T22:56:00+06:00", cid="C-1", payee="X-2"),  # other payee
    )
    s = fake_session(history=h, fraud_payees={"X-FRAUD"})

    tr1 = make_transfer("2026-12-10T23:00:00+06:00", cid="C-1", to="X-1", first_seen=None)
    ctx1 = Ctx(s, tr1, epoch(tr1["ts"]), 50000)
    assert ctx1.get("counterparty.is_new") is True
    assert ctx1.get("counterparty.confirmed_fraud") is False
    assert ctx1.get("counterparty.mins_since_beneficiary_add") == 14

    tr2 = make_transfer("2026-12-10T23:00:00+06:00", cid="C-1", to="X-FRAUD", first_seen="2026-12-01")
    ctx2 = Ctx(s, tr2, epoch(tr2["ts"]), 50000)
    assert ctx2.get("counterparty.is_new") is False
    assert ctx2.get("counterparty.confirmed_fraud") is True
    assert ctx2.get("counterparty.mins_since_beneficiary_add") is MISSING

    # Missing on all non-TRANSFER events
    for non_tr in (
        make_mfs("2026-12-10T23:00:00+06:00", cid="C-1"),
        make_card("2026-12-10T23:00:00+06:00", cid="C-1"),
        make_bill("2026-12-10T23:00:00+06:00", cid="C-1"),
        make_login("2026-12-10T23:00:00+06:00", cid="C-1"),
    ):
        ctx = Ctx(s, non_tr, epoch(non_tr["ts"]), 50000)
        for fact in ("counterparty.is_new", "counterparty.first_seen_days",
                     "counterparty.confirmed_fraud", "counterparty.mins_since_beneficiary_add"):
            assert ctx.get(fact) is MISSING

    # Missing customer.id must never match MISSING == MISSING in history
    h_missing = hist(make_beneficiary_add("2026-12-10T22:50:00+06:00", cid=None, payee="X-1"))
    tr_missing = make_transfer("2026-12-10T23:00:00+06:00", cid=None, to="X-1")
    assert Ctx(fake_session(history=h_missing), tr_missing, epoch(tr_missing["ts"]), 50000).get(
        "counterparty.mins_since_beneficiary_add"
    ) is MISSING


def test_event_path_resolution():
    ev = make_transfer("2026-12-10T23:00:00+06:00", memo="", extra={"tags": ["a", "b"]})
    ctx = Ctx(fake_session(), ev, epoch(ev["ts"]), 50000)
    assert ctx.get("event.type") == "TRANSFER"
    assert ctx.get("event.customer.segment") == "SALARIED"
    assert ctx.get("event.memo") == ""               # empty string is present
    assert ctx.get("event.counterparty.first_seen") is MISSING  # null is missing
    assert ctx.get("event.card_id") is MISSING       # absent is missing
    assert ctx.get("event.tags.0") is MISSING        # array elements cannot be addressed
