"""Built-in facts and features of the keyword table (Rule Language §1.5, §1.6, §2)."""
from datetime import date, datetime, timedelta, timezone

from common import MISSING, MONEY_OUT, OUT, jt, path

DHAKA = timezone(timedelta(hours=6))
GEO_OUT = frozenset(("TRANSFER", "MFS_CASHOUT"))

BUILTINS = frozenset((
    "account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new", "counterparty.first_seen_days", "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
))


def _num(v):
    return jt(v) == "num"


# filter lambdas
FAILED = lambda e: e.get("success") is False                                      # noqa: E731
SUCCEEDED = lambda e: e.get("success") is True                                    # noqa: E731
BIG = lambda e: _num(e.get("amount")) and e["amount"] >= 10000                    # noqa: E731
SMALL = lambda e: _num(e.get("amount")) and e["amount"] <= 100                    # noqa: E731
NEW_PAYEE = lambda e: path(e, "counterparty.first_seen") is MISSING              # noqa: E731

FEATURES = {}


def F(name, kind, types, key, window=None, inc=False, field=None, flt=None):
    """Declare a feature.
    kind: count | distinct | sum | max | last | since
    key: dotted path the past event must share with the current one
    window: minutes (windowed kinds); inc: the current event also counts if it qualifies
    field: what distinct/last read; flt: extra filter on the event."""
    FEATURES[name] = {"kind": kind, "types": frozenset(types), "type_list": tuple(types), "key": key,
                      "window": window, "inc": inc, "field": field, "flt": flt}


F("f.agents_90m", "distinct", ["MFS_CASHOUT"], "account_id", 90, True, field="agent_id")
F("f.bills_20m", "count", ["BILL_PAY"], "account_id", 20)
F("f.card_30m", "count", ["CARD_TXN"], "card_id", 30)
F("f.card_cnt_5m", "count", ["CARD_TXN"], "card_id", 5)
F("f.card_count_10m", "count", ["CARD_TXN"], "card_id", 10)
F("f.card_max_120m", "max", ["CARD_TXN"], "card_id", 120, True)
F("f.card_max_30m", "max", ["CARD_TXN"], "card_id", 30)
F("f.card_txn_15m", "count", ["CARD_TXN"], "card_id", 15)
F("f.cash_count_60m", "count", ["MFS_CASHOUT"], "customer.id", 60)
F("f.cash_max_45m", "max", ["MFS_CASHOUT"], "account_id", 45)
F("f.cashouts_10m", "count", ["MFS_CASHOUT"], "account_id", 10)
F("f.cp_senders_30m", "distinct", ["TRANSFER"], "counterparty.account_id", 30, True, field="account_id")
F("f.cust_amt_60m", "sum", ["TRANSFER", "LOGIN"], "customer.id", 60)
F("f.dev_big_60m", "count", ["TRANSFER", "MFS_CASHOUT"], "device_id", 60, flt=BIG)
F("f.dev_fail_30m", "count", ["LOGIN"], "device_id", 30, flt=FAILED)
F("f.dev_people_60m", "distinct", ["LOGIN", "TRANSFER"], "device_id", 60, field="customer.id")
F("f.devices_60m", "distinct", ["LOGIN"], "customer.id", 60, field="device_id")
F("f.failed_25m", "count", ["LOGIN"], "customer.id", 25, flt=FAILED)
for _n in (20, 30, 45, 60):
    F(f"f.failed_logins_{_n}m", "count", ["LOGIN"], "customer.id", _n, flt=FAILED)
F("f.last_memo", "last", ["TRANSFER"], "account_id", field="memo")
F("f.last_out_memo", "last", ["TRANSFER", "MFS_CASHOUT"], "account_id", field="memo")
F("f.last_reset_method", "last", ["PASSWORD_RESET"], "customer.id", field="method")
F("f.mins_since_device_change", "since", ["DEVICE_CHANGE"], "customer.id")
F("f.mins_since_fail", "since", ["LOGIN"], "customer.id", flt=FAILED)
F("f.mins_since_login", "since", ["LOGIN"], "customer.id", flt=SUCCEEDED)
F("f.mins_since_out", "since", OUT, "account_id")
F("f.mins_since_reset", "since", ["PASSWORD_RESET"], "customer.id")
F("f.mins_since_sim_swap", "since", ["SIM_SWAP"], "customer.id")
F("f.new_device", "last", ["DEVICE_CHANGE"], "customer.id", field="new_device_id")
F("f.out_cnt_60m", "count", OUT, "account_id", 60)
for _n in (10, 15, 20, 25, 30):
    F(f"f.out_count_{_n}m", "count", OUT, "account_id", _n)
F("f.out_new_sum_90m", "sum", ["TRANSFER"], "account_id", 90, flt=NEW_PAYEE)
F("f.out_sum_30m_inc", "sum", OUT, "account_id", 30, True)
for _n in (15, 30, 60, 90):
    F(f"f.out_sum_{_n}m", "sum", OUT, "account_id", _n)
F("f.payers_60m", "distinct", ["TRANSFER"], "counterparty.account_id", 60, field="account_id")
F("f.senders_15m", "distinct", ["TRANSFER"], "counterparty.account_id", 15, True, field="account_id")
F("f.senders_to_cp_60m", "distinct", ["TRANSFER"], "counterparty.account_id", 60, True, field="account_id")
F("f.small_card_10m", "count", ["CARD_TXN"], "card_id", 10, flt=SMALL)
F("f.tr_max_60m", "max", ["TRANSFER"], "account_id", 60)

KNOWN = BUILTINS | frozenset(FEATURES)


def _same(a, b):
    if a is MISSING or b is MISSING:
        return False
    return jt(a) == jt(b) and a == b


def _dhaka_hour(ts_str):
    if not isinstance(ts_str, str):
        return MISSING
    if len(ts_str) >= 19 and ts_str.endswith("+06:00"):
        try:
            return int(ts_str[11:13])
        except ValueError:
            return MISSING
    try:
        return datetime.fromisoformat(ts_str).astimezone(DHAKA).hour
    except ValueError:
        return MISSING


def _dhaka_date(ts_str):
    if not isinstance(ts_str, str):
        return None
    if len(ts_str) >= 19 and ts_str.endswith("+06:00"):
        try:
            return date.fromisoformat(ts_str[:10])
        except ValueError:
            return None
    try:
        return datetime.fromisoformat(ts_str).astimezone(DHAKA).date()
    except ValueError:
        return None


def _hashable(v):
    k = jt(v)
    if k in ("list", "obj"):
        import json
        return (k, json.dumps(v, sort_keys=True))
    return (k, v)


def feature(name, ev, t, history):
    """Value of feature `name` for event ev at epoch second t. history: list of (event, ts), seq order."""
    spec = FEATURES[name]
    key = spec["key"]
    kv = path(ev, key)
    if kv is MISSING:
        return MISSING
    types, flt = spec["types"], spec["flt"]

    def qualifies(e):
        if e.get("type") not in types:
            return False
        ek = path(e, key)
        if ek is MISSING or not _same(ek, kv):
            return False
        return flt is None or flt(e)

    kind = spec["kind"]
    if kind in ("last", "since"):
        for e, ts in reversed(history):
            if qualifies(e):
                return (t - ts) // 60 if kind == "since" else path(e, spec["field"])
        return MISSING

    lo = t - spec["window"] * 60
    items = []
    for e, ts in reversed(history):
        if ts < lo:
            break
        if ts <= t and qualifies(e):
            items.append(e)
    if spec["inc"] and qualifies(ev):
        items.append(ev)

    if kind == "count":
        return len(items)
    if kind == "distinct":
        vals = set()
        for e in items:
            v = path(e, spec["field"])
            if v is not MISSING:
                vals.add(_hashable(v))
        return len(vals)
    amounts = [e.get("amount") for e in items if _num(e.get("amount"))]
    if kind == "sum":
        return sum(amounts)
    return max(amounts) if amounts else MISSING  # max


class Ctx:
    """Resolves the facts of one event that reached the rule engine (values cached)."""

    def __init__(self, session, ev, t, balance_before):
        self.s = session
        self.ev = ev
        self.t = t
        self.balance_before = balance_before
        self.cache = {}

    def get(self, fact):
        if fact not in self.cache:
            self.cache[fact] = self._resolve(fact)
        return self.cache[fact]

    def _resolve(self, fact):
        ev = self.ev
        if not isinstance(fact, str):
            return MISSING
        if fact.startswith("event."):
            return path(ev, fact[6:])
        if fact in FEATURES:
            return feature(fact, ev, self.t, self.s.history)
        if fact not in BUILTINS:
            return MISSING  # anything the table does not define reads as missing
        typ = ev.get("type")
        if typ not in MONEY_OUT:
            return MISSING  # all built-in facts apply to money-out events only (Rule Language §1.5)
        if fact == "account.balance":
            return MISSING if self.balance_before is None else self.balance_before
        if fact == "txn.hour":
            return _dhaka_hour(ev.get("ts"))
        if fact == "txn.geo_is_home":
            if typ not in GEO_OUT:
                return MISSING
            geo = path(ev, "geo")
            home = path(ev, "customer.home_geo")
            if geo is MISSING or home is MISSING:
                return MISSING
            return _same(geo, home)
        if fact == "txn.amount_pct_of_monthly_avg":
            amt = ev.get("amount")
            avg = path(ev, "customer.avg_monthly_out")
            if jt(amt) != "num":
                return MISSING
            avg = avg if jt(avg) == "num" else 0
            return (amt * 100) // max(1, avg)
        if typ != "TRANSFER":
            return MISSING
        if fact == "counterparty.is_new":
            return path(ev, "counterparty.first_seen") is MISSING
        if fact == "counterparty.first_seen_days":
            fs = path(ev, "counterparty.first_seen")
            if fs is MISSING:
                return MISSING
            d_ev = _dhaka_date(ev.get("ts"))
            if d_ev is None:
                return MISSING
            try:
                return (d_ev - date.fromisoformat(fs)).days
            except (ValueError, TypeError):
                return MISSING
        if fact == "counterparty.confirmed_fraud":
            cpa = path(ev, "counterparty.account_id")
            return False if cpa is MISSING else cpa in self.s.fraud_payees
        if fact == "counterparty.mins_since_beneficiary_add":
            cpa = path(ev, "counterparty.account_id")
            cust = path(ev, "customer.id")
            if cpa is MISSING or cust is MISSING:
                return MISSING
            for e, ts in reversed(self.s.history):
                if (e.get("type") == "BENEFICIARY_ADD" and _same(path(e, "customer.id"), cust)
                        and _same(path(e, "beneficiary.account_id"), cpa)):
                    return (self.t - ts) // 60
            return MISSING
        return MISSING
