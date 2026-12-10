"""Shared constants and helpers for Night Watch."""
import json
import re
from datetime import datetime

MONEY_IN = frozenset(("SALARY_CREDIT", "REMITTANCE_IN"))
OUT = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")
MONEY_OUT = frozenset(OUT)

EVENT_TYPES = frozenset((
    "ANALYST_VERDICT", "BENEFICIARY_ADD", "BILL_PAY", "CARD_TXN", "DEVICE_CHANGE",
    "LOGIN", "MFS_CASHOUT", "PASSWORD_RESET", "REMITTANCE_IN", "RULES_UPDATE",
    "SALARY_CREDIT", "SESSION_END", "SESSION_START", "SIM_SWAP", "TRANSFER",
))

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}

DECISIONS = ("APPROVE", "HOLD", "DECLINE")
SEV = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}
REASONS = ("ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM",
           "CARD_TESTING", "DORMANT_REACTIVATION", "NONE")
OPS = frozenset(("eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"))

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class _Missing:
    __slots__ = ()

    def __repr__(self):
        return "MISSING"

    def __bool__(self):
        return False


MISSING = _Missing()


class Bad(Exception):
    """An event that cannot be accepted: HTTP status + error code (Problem Statement §8.4)."""

    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def jt(v):
    """JSON type of a value: booleans are not numbers."""
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "num"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "obj"
    if v is None:
        return "null"
    return "?"


def path(obj, dotted):
    """Dotted path lookup. Absent or null -> MISSING. Array elements cannot be addressed."""
    cur = obj
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return MISSING
        cur = cur[part]
    return MISSING if cur is None else cur


def canon(ev):
    """Payload identity for duplicate detection; received_at is ignored (team decision)."""
    body = {k: v for k, v in ev.items() if k != "received_at"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def parse_ts(v):
    """datetime for a valid YYYY-MM-DDTHH:MM:SS+06:00 timestamp, else None."""
    if not isinstance(v, str) or not TS_RE.match(v):
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None
