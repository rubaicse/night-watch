"""Night Watch: Byte City Bank's real-time fraud rule engine.

GET /health, POST /decide. In-memory state: run with ONE uvicorn worker.
"""
import asyncio
import json
import logging
import os
from datetime import date

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

import compiler
import engine
from common import ACK, DATE_RE, EVENT_TYPES, MONEY_IN, MONEY_OUT, Bad, canon, is_int, parse_ts

logging.basicConfig(level=os.environ.get("NW_LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("nightwatch")

# A request must be answered within 8 s. Never wait on a ruleset longer than this after the event arrived.
RULESET_WAIT_BUDGET = float(os.environ.get("NW_RULESET_WAIT", "6.8"))
# A gap timer never runs past this many seconds after the oldest buffered request arrived.
GAP_HARD_LIMIT = float(os.environ.get("NW_GAP_HARD_LIMIT", "7.0"))
# Sessions idle this long (and with nothing buffered) are dropped to bound memory over the 48 h window.
SESSION_TTL = float(os.environ.get("NW_SESSION_TTL", "1800"))

# ---------------------------------------------------------------- validation (Problem Statement §7, §8.4)

SEGMENTS = {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}
AGE_BANDS = {"18-25", "26-35", "36-45", "46-59", "60+"}
RAILS = {"NPSB", "BEFTN", "RTGS", "INTERNAL"}

# field -> (kind, arg)
FIELD = {
    "session_id": ("str", None), "seq": ("int", 1), "ts": ("ts", None), "received_at": ("ts", None),
    "account_id": ("str", None), "amount": ("int", 1), "rail": ("enum", RAILS),
    "device_id": ("str", None), "geo": ("str", None), "memo": ("opt_str", None),
    "agent_id": ("str", None), "card_id": ("str", None), "entry_mode": ("enum", {"ONLINE", "POS"}),
    "biller_category": ("str", None), "source": ("str", None), "source_country": ("str", None),
    "success": ("bool", None), "old_device_id": ("str", None), "new_device_id": ("str", None),
    "method": ("str", None), "ref_seq": ("int", 1), "verdict": ("enum", {"FRAUD", "LEGIT"}),
    "customer": ("sub", "customer"), "counterparty": ("sub", "counterparty"), "merchant": ("sub", "merchant"),
    "beneficiary": ("sub", "beneficiary"), "config": ("sub", "config"), "rules": ("obj", None),
}

SUB = {
    "customer": {"id": ("str", None), "segment": ("enum", SEGMENTS), "age_band": ("enum", AGE_BANDS),
                 "account_age_days": ("int", 0), "last_active_days": ("int", 0),
                 "avg_monthly_out": ("int", 0), "home_geo": ("str", None)},
    "counterparty": {"account_id": ("str", None), "bank": ("str", None), "name": ("str", None),
                     "first_seen": ("date_or_null", None)},
    "merchant": {"id": ("str", None), "category": ("str", None), "country": ("str", None)},
    "beneficiary": {"account_id": ("str", None), "bank": ("str", None), "name": ("str", None)},
    "config": {"night_start": ("ts", None), "night_end": ("ts", None), "hold_capacity_per_hour": ("int", 0),
               "gap_timeout_ms": ("int", 0), "accounts": ("accounts", None), "rules": ("obj", None)},
    "account": {"account_id": ("str", None), "customer_id": ("str", None), "balance": ("int", None)},
}

_C = ["customer"]
REQ = {
    "SESSION_START": ["config"],
    "RULES_UPDATE": ["rules"],
    "SESSION_END": [],
    "ANALYST_VERDICT": ["ref_seq", "verdict"],
    "SIM_SWAP": _C,
    "BENEFICIARY_ADD": _C + ["beneficiary"],
    "DEVICE_CHANGE": _C + ["old_device_id", "new_device_id"],
    "LOGIN": _C + ["device_id", "geo", "success"],
    "PASSWORD_RESET": _C + ["device_id", "method"],
    "BILL_PAY": _C + ["account_id", "amount", "biller_category"],
    "CARD_TXN": _C + ["account_id", "amount", "card_id", "merchant", "entry_mode"],
    "MFS_CASHOUT": _C + ["account_id", "amount", "agent_id", "geo", "memo"],
    "REMITTANCE_IN": _C + ["account_id", "amount", "source_country"],
    "SALARY_CREDIT": _C + ["account_id", "amount", "source"],
    "TRANSFER": _C + ["account_id", "amount", "rail", "device_id", "geo", "counterparty", "memo"],
}


def check(obj, name, spec):
    kind, arg = spec
    if kind == "opt_str":                       # memo: may be absent or null
        v = obj.get(name)
        if v is not None and not isinstance(v, str):
            raise Bad(400, "INVALID_FIELD")
        return
    if kind == "date_or_null":                  # counterparty.first_seen: key required, value may be null
        if name not in obj:
            raise Bad(400, "MISSING_FIELD")
        v = obj[name]
        if v is None:
            return
        if not isinstance(v, str) or not DATE_RE.match(v):
            raise Bad(400, "INVALID_FIELD")
        try:
            date.fromisoformat(v)
        except ValueError:
            raise Bad(400, "INVALID_FIELD")
        return
    if name not in obj or obj[name] is None:
        raise Bad(400, "MISSING_FIELD")
    v = obj[name]
    if kind == "str":
        ok = isinstance(v, str)
    elif kind == "int":
        ok = is_int(v) and (arg is None or v >= arg)
    elif kind == "bool":
        ok = isinstance(v, bool)
    elif kind == "enum":
        ok = isinstance(v, str) and v in arg
    elif kind == "ts":
        ok = parse_ts(v) is not None
    elif kind == "obj":
        ok = isinstance(v, dict)
    elif kind == "sub":
        if not isinstance(v, dict):
            raise Bad(400, "INVALID_FIELD")
        for k, s in SUB[arg].items():
            check(v, k, s)
        return
    elif kind == "accounts":
        if not isinstance(v, list):
            raise Bad(400, "INVALID_FIELD")
        for a in v:
            if not isinstance(a, dict):
                raise Bad(400, "INVALID_FIELD")
            for k, s in SUB["account"].items():
                check(a, k, s)
        return
    else:
        ok = False
    if not ok:
        raise Bad(400, "INVALID_FIELD")


def validate(ev):
    """Envelope then type-specific fields. Returns the event type or raises Bad."""
    for f in ("session_id", "seq"):
        check(ev, f, FIELD[f])
    if "type" not in ev or ev["type"] is None:
        raise Bad(400, "MISSING_FIELD")
    for f in ("ts", "received_at"):
        check(ev, f, FIELD[f])
    t = ev["type"]
    if not isinstance(t, str) or t not in EVENT_TYPES:
        raise Bad(400, "UNKNOWN_TYPE")
    for f in REQ[t]:
        check(ev, f, FIELD[f])
    return t


def check_accounts(ev, s):
    """UNKNOWN_ACCOUNT: a money event's account_id, or an INTERNAL transfer's payee, not in config.accounts."""
    if ev["type"] in MONEY_IN or ev["type"] in MONEY_OUT:
        if ev["account_id"] not in s.bal:
            raise Bad(400, "UNKNOWN_ACCOUNT")
        if ev["type"] == "TRANSFER" and ev["rail"] == "INTERNAL" and ev["counterparty"]["account_id"] not in s.bal:
            raise Bad(400, "UNKNOWN_ACCOUNT")


# ---------------------------------------------------------------- one night

class _Item:
    __slots__ = ("seq", "ev", "key", "fut", "arrival")

    def __init__(self, seq, ev, key, fut, arrival):
        self.seq, self.ev, self.key, self.fut, self.arrival = seq, ev, key, fut, arrival


class Session:
    """State of one night (shared interface: bal, frozen, fraud_payees, holds, hold_used, cap,
    history, by_seq, ruleset, responses, pending) plus the seq sequencer."""

    def __init__(self, sid, cfg):
        self.sid = sid
        self.cfg = cfg
        self.cap = cfg["hold_capacity_per_hour"]
        self.gap_s = cfg["gap_timeout_ms"] / 1000.0
        self.bal = {a["account_id"]: a["balance"] for a in cfg["accounts"]}
        self.frozen = set()
        self.fraud_payees = set()
        self.holds = {}        # seq -> {"account", "amount", "open", "internal_to"}
        self.hold_used = {}    # "YYYY-MM-DDTHH" (Dhaka) -> final HOLDs taken that hour
        self.history = []      # [(event, ts_epoch)] of processed events, seq order
        self.by_seq = {}       # seq -> processed event
        self.ruleset = {"default": compiler._default_of(cfg["rules"]), "rules": [], "fact_names": []}
        self.ruleset_task = None   # (task, generation) of the latest compile
        self._gen = 0
        self._installed_gen = 0
        self.responses = {}    # seq -> (status, body, canon)
        self.pending = {}      # seq -> _Item, waiting or being processed
        self.next_seq = 1
        self._draining = False
        self._gap_handle = None
        self._gap_for = None
        self.last_seen = asyncio.get_event_loop().time()

    # ---- sequencer

    async def submit(self, ev):
        self.last_seen = asyncio.get_running_loop().time()
        seq, key = ev["seq"], canon(ev)
        done = self.responses.get(seq)
        if done is not None:
            if done[2] != key:
                return 409, {"error": "PAYLOAD_MISMATCH"}
            return done[0], done[1]
        item = self.pending.get(seq)
        if item is not None:
            if item.key != key:
                return 409, {"error": "PAYLOAD_MISMATCH"}
            return await asyncio.shield(item.fut)
        if seq < self.next_seq:
            return 409, {"error": "STALE_SEQ"}
        loop = asyncio.get_running_loop()
        item = _Item(seq, ev, key, loop.create_future(), loop.time())
        self.pending[seq] = item
        self._kick()
        return await asyncio.shield(item.fut)

    def _kick(self):
        if not self._draining:
            self._draining = True
            asyncio.ensure_future(self._drain())

    async def _drain(self):
        try:
            while True:
                item = self.pending.get(self.next_seq)
                if item is None:
                    break
                self._cancel_gap()
                try:
                    status, body = await self._process(item)
                except Exception:  # never leave a request hanging
                    log.exception("%s seq %s: processing failed", self.sid, item.seq)
                    status, body = 200, dict(ACK)
                self.responses[item.seq] = (status, body, item.key)
                del self.pending[item.seq]
                self.next_seq = item.seq + 1
                if not item.fut.done():
                    item.fut.set_result((status, body))
            if self.pending:
                self._arm_gap()
        finally:
            self._draining = False

    def _arm_gap(self):
        """Each new gap gets a fresh gap_timeout_ms timer (team decision), but it never runs past
        GAP_HARD_LIMIT after the oldest buffered request arrived: a request answered after 8 s
        counts as having had no money effect, which would split our ledger from the grader's."""
        if self._gap_handle is not None and self._gap_for == self.next_seq:
            return
        self._cancel_gap()
        loop = asyncio.get_running_loop()
        oldest = min(i.arrival for i in self.pending.values())
        delay = min(self.gap_s, oldest + GAP_HARD_LIMIT - loop.time())
        self._gap_for = self.next_seq
        self._gap_handle = loop.call_later(max(0.0, delay), self._gap, self.next_seq)

    def _cancel_gap(self):
        if self._gap_handle is not None:
            self._gap_handle.cancel()
            self._gap_handle = None
            self._gap_for = None

    def _gap(self, seq):
        """The gap at `seq` timed out: give up every missing seq below the lowest one we hold."""
        self._gap_handle = None
        self._gap_for = None
        if self.next_seq != seq or seq in self.pending or not self.pending:
            return
        low = min(self.pending)
        log.info("%s: gave up seq %d..%d", self.sid, seq, low - 1)
        self.next_seq = low
        self._kick()

    # ---- processing

    def _start_compile(self, rules):
        """Compile in the background. A finished compile installs itself unless a newer ruleset is
        already installed, so a timed-out update falls back to the latest ruleset that did compile.
        Events are processed in seq order, so installing as soon as it is done is always correct."""
        self._gen += 1
        gen = self._gen
        task = asyncio.ensure_future(compiler.compile_ruleset(rules))
        task.add_done_callback(lambda t: self._install(t, gen))
        self.ruleset_task = (task, gen)

    def _install(self, task, gen):
        if gen > self._installed_gen and not task.cancelled() and task.exception() is None:
            self.ruleset = task.result()
            self._installed_gen = gen

    async def _await_ruleset(self, arrival):
        if self.ruleset_task is None:
            return
        task, gen = self.ruleset_task
        if not task.done():
            budget = arrival + RULESET_WAIT_BUDGET - asyncio.get_running_loop().time()
            await asyncio.wait({task}, timeout=max(0.05, budget))
        if task.done():
            self._install(task, gen)
        else:
            log.error("%s: ruleset not ready in time, using the latest compiled one", self.sid)

    def _reaches_rules(self, ev):
        return ev["account_id"] not in self.frozen and self.bal[ev["account_id"]] >= ev["amount"]

    async def _process(self, item):
        ev = item.ev
        typ = ev["type"]
        t = int(parse_ts(ev["ts"]).timestamp())
        if typ == "SESSION_START":
            if self.ruleset_task is None:
                self._start_compile(ev["config"]["rules"])
            body = dict(ACK)
        elif typ == "RULES_UPDATE":
            self._start_compile(ev["rules"])
            body = dict(ACK)
        elif typ == "ANALYST_VERDICT":
            engine.apply_verdict(self, ev)
            body = dict(ACK)
        elif typ in MONEY_IN:
            body = engine.money_in(self, ev)
        elif typ in MONEY_OUT:
            if self._reaches_rules(ev):
                await self._await_ruleset(item.arrival)
            body = engine.money_out(self, ev, t)
        else:
            body = dict(ACK)
        self.history.append((ev, t))
        self.by_seq[item.seq] = ev
        return 200, body


# ---------------------------------------------------------------- HTTP

app = FastAPI(title="Night Watch")
sessions: dict = {}


def start_session(ev):
    s = Session(ev["session_id"], ev["config"])
    sessions[ev["session_id"]] = s
    return s


async def _evict_idle():
    while True:
        await asyncio.sleep(60)
        now = asyncio.get_running_loop().time()
        for sid in [k for k, s in sessions.items() if not s.pending and now - s.last_seen > SESSION_TTL]:
            del sessions[sid]
            log.info("evicted idle session %s", sid)


@app.on_event("startup")
async def _startup():
    # Import the SDK and build the client now: on a small instance the import alone takes seconds
    # and would block every night if it happened inside the first compile.
    compiler._get_client()
    if not compiler.llm_available():
        log.error("ANTHROPIC_API_KEY not set: only rule texts in COMPILE_FIXTURES can be compiled")
    asyncio.ensure_future(_evict_idle())


@app.get("/health")
async def health():
    return {"status": "ok"}


def _err(status, code):
    return JSONResponse({"error": code}, status_code=status)


@app.post("/decide")
async def decide(request: Request):
    raw = await request.body()
    try:
        ev = json.loads(raw)
    except Exception:
        return _err(400, "MALFORMED_JSON")
    if not isinstance(ev, dict):
        return _err(400, "MALFORMED_JSON")
    try:
        typ = validate(ev)
        s = sessions.get(ev["session_id"])
        if s is None:
            if typ != "SESSION_START":
                raise Bad(400, "UNKNOWN_SESSION")
            s = start_session(ev)
        else:
            check_accounts(ev, s)
    except Bad as e:
        return _err(e.status, e.code)
    status, body = await s.submit(ev)
    return JSONResponse(body, status_code=status)
