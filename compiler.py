"""Turns the desk's spoken English rules into compiled rules (Rule Language §1).

The condition is translated by Claude, with the keyword table and the desk's conventions
in a cached system prompt. The outcome (decision, reason, freeze, stop) uses fixed words
(Rule Language §1.7): it is parsed deterministically and overrides the model when the
words are unambiguous. Compiled rules are cached by exact text.

Test hook: COMPILE_FIXTURES=<file.json> with {"<rule text>": {"when":..,"then":..,"stop":..}}
preloads the cache, so tests run without the LLM.
"""
import asyncio
import json
import logging
import os
import re
import time

from common import DECISIONS, OPS, REASONS
from features import BUILTINS, FAILED, FEATURES, BIG, NEW_PAYEE, SMALL, SUCCEEDED

log = logging.getLogger("nightwatch.compiler")

PRIMARY_MODEL = os.environ.get("NW_MODEL", "claude-opus-5-5")
PRIMARY_EFFORT = os.environ.get("NW_EFFORT", "low")
FALLBACK_MODEL = os.environ.get("NW_FALLBACK_MODEL", "claude-haiku-5-5")
FALLBACK_EFFORT = os.environ.get("NW_FALLBACK_EFFORT", "low")
PRIMARY_DEADLINE = float(os.environ.get("NW_PRIMARY_DEADLINE", "4.2"))
TOTAL_DEADLINE = float(os.environ.get("NW_TOTAL_DEADLINE", "5.0"))

# ---------------------------------------------------------------- keyword table for the prompt

TYPENAME = {"TRANSFER": "transfers", "MFS_CASHOUT": "MFS cash-outs", "CARD_TXN": "card payments",
            "BILL_PAY": "bill payments", "LOGIN": "logins", "DEVICE_CHANGE": "device changes",
            "SIM_SWAP": "SIM swaps", "PASSWORD_RESET": "password resets"}
KEYNAME = {"account_id": "the same account (account_id)", "customer.id": "the same customer (customer.id)",
           "card_id": "the same card (card_id)", "device_id": "the same device (device_id)",
           "counterparty.account_id": "the same payee account (counterparty.account_id)"}
FILTERDOC = {FAILED: "whose event.success equals false", SUCCEEDED: "whose event.success equals true",
             BIG: "whose event.amount is at least 10000", SMALL: "whose event.amount is at most 100",
             NEW_PAYEE: "whose event.counterparty.first_seen is missing or null (payees never paid before)"}


def _join(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1]


def _describe(name, sp):
    tl = sp["type_list"]
    types = f"{_join([TYPENAME[t] for t in tl])} ({', '.join(tl)})"
    key = KEYNAME[sp["key"]]
    flt = " " + FILTERDOC[sp["flt"]] if sp["flt"] else ""
    kind, field = sp["kind"], sp["field"]
    if kind == "last":
        return (f"The event.{field} of the latest earlier event among the {types} of {key}{flt}. "
                f"Missing if there is none, or if that event has no event.{field}.")
    if kind == "since":
        return (f"Whole minutes, rounded down, from the latest earlier event among the {types} of {key}{flt} "
                f"to this event. Missing if there is none.")
    head = {"count": f"Number of earlier {types} of {key}{flt}",
            "distinct": f"Number of different values of event.{field} among the earlier {types} of {key}{flt}",
            "sum": f"Sum of event.amount over the earlier {types} of {key}{flt}",
            "max": f"Largest event.amount among the earlier {types} of {key}{flt}"}[kind]
    s = head + f", whose time is in the {sp['window']} minutes before this event (both ends of the window included)"
    if kind == "sum":
        s += "; events without event.amount are skipped"
    s += ". " + ("The current event also counts if it qualifies." if sp["inc"] else "The current event does not count.")
    s += " Missing if none." if kind == "max" else " 0 if none."
    return s


EVENT_DOC = """EVENT TYPES (value of event.type)
- LOGIN (login): the customer tried to log in, on a device, from a place; success says whether it worked.
- DEVICE_CHANGE (device change): the customer moved the account from an old device to a new one.
- SIM_SWAP (SIM swap): the customer's SIM card was replaced.
- PASSWORD_RESET (password reset): the customer's password was reset, by a method such as SMS_OTP or CALL_CENTER.
- BENEFICIARY_ADD (beneficiary add): the customer saved a new payee (beneficiary).
- TRANSFER (transfer): money sent from the customer's account to a payee account, at this bank or another, over a rail.
- MFS_CASHOUT (MFS cash-out): cash taken out of the customer's account through a mobile financial services agent.
- CARD_TXN (card payment): a payment with the customer's card at a merchant, online or at a point of sale.
- BILL_PAY (bill payment): a bill paid from the customer's account (electricity, gas, ...).
- SALARY_CREDIT (salary credit), REMITTANCE_IN (incoming remittance), ANALYST_VERDICT (analyst verdict).
Outgoing payments = TRANSFER, MFS_CASHOUT, CARD_TXN, BILL_PAY (always said with their four kinds).
Rules are only ever evaluated on outgoing payments.

EVENT FIELDS (read from the current event; a field the event does not have is missing)
- event.type: the event type (one of the event types above).
- event.amount: the amount in whole Taka.
- event.account_id: the customer's own account at the bank.
- event.customer.id: the customer.
- event.customer.segment: the customer's segment: STUDENT, SALARIED, BUSINESS, ELDERLY, EXPAT_FAMILY or GENERAL.
- event.customer.age_band: the customer's age band, a STRING: "18-25", "26-35", "36-45", "46-59" or "60+".
- event.customer.account_age_days: days since the customer's account was opened.
- event.customer.last_active_days: days since the customer was last active before tonight.
- event.customer.avg_monthly_out: the customer's average monthly outgoing amount in Taka.
- event.customer.home_geo: the customer's usual city or district.
- event.geo: where this event was made (transfer, MFS cash-out, login).
- event.device_id: the device used (transfer, login, password reset).
- event.rail: the transfer rail: NPSB, BEFTN, RTGS or INTERNAL.
- event.memo: free text the customer wrote on a transfer or MFS cash-out; may be absent or null.
- event.counterparty.account_id: the payee's account (transfer).
- event.counterparty.bank: the payee's bank (transfer).
- event.counterparty.name: the payee's name (transfer).
- event.counterparty.first_seen: the date this customer first paid this payee, or null if never (transfer).
- event.agent_id: the MFS agent who paid the cash out.
- event.card_id: the card used (card payment).
- event.merchant.id: the merchant (card payment).
- event.merchant.category: what the merchant sells, e.g. GROCERY (card payment).
- event.merchant.country: the merchant's country, e.g. BD (card payment).
- event.entry_mode: how the card was used: ONLINE or POS.
- event.biller_category: what kind of bill, e.g. ELECTRICITY (bill payment).
- event.source: who paid the salary (salary credit).
- event.source_country: where the remittance came from (incoming remittance).
- event.success: whether the login worked (login), boolean.
- event.old_device_id / event.new_device_id: the device before / after the change (device change).
- event.method: how the password was reset, e.g. SMS_OTP or CALL_CENTER (password reset).
- event.beneficiary.account_id / event.beneficiary.bank / event.beneficiary.name (beneficiary add).
- event.ref_seq / event.verdict (analyst verdict)."""

BUILTIN_DOC = """BUILT-IN FACTS
- account.balance (integer): what the customer could still spend from account_id just before this event.
- txn.hour (integer 0-23): the hour a clock in Dhaka showed when the event happened.
- txn.geo_is_home (boolean): whether geo is exactly customer.home_geo (the event was made in the customer's usual city/district). Missing on events without a geo.
- txn.amount_pct_of_monthly_avg (integer): floor(amount x 100 / max(1, avg_monthly_out)) - the amount as a percentage of the customer's average monthly outgoing amount.
- counterparty.is_new (boolean): whether this is a transfer to a payee this customer has never paid before (first_seen is null). Transfers only.
- counterparty.first_seen_days (integer): how many days ago, counted on a calendar in Dhaka, the customer first paid this payee. Missing if first_seen is null. Transfers only.
- counterparty.confirmed_fraud (boolean): whether the bank's analysts have confirmed this payee as a fraudster (a FRAUD verdict on an earlier transfer to it). Transfers only.
- counterparty.mins_since_beneficiary_add (integer): full minutes that had passed, when this event happened, since this customer last added this payee as a beneficiary. Missing if never. Transfers only."""

FEATURE_DOC = ("FEATURES (computed from the night's history; these are the ONLY features - no other names, "
               "no other windows exist)\n" + "\n".join(f"- {n}: {_describe(n, sp)}" for n, sp in FEATURES.items()))

EXAMPLES = r"""EXAMPLES
Text: If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules.
JSON: {"when":{"all":[{"fact":"f.mins_since_sim_swap","op":"lte","value":60},{"fact":"counterparty.is_new","op":"eq","value":true},{"any":[{"fact":"event.amount","op":"gte","value":50000},{"fact":"f.out_count_10m","op":"gte","value":1}]}]},"then":{"decision":"DECLINE","reason":"ACCOUNT_TAKEOVER","freeze":true},"stop":true}

Text: If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.
JSON: {"when":{"all":[{"fact":"f.failed_logins_45m","op":"gte","value":2},{"fact":"f.mins_since_sim_swap","op":"lte","value":60}]},"then":{"decision":"HOLD","reason":"ACCOUNT_TAKEOVER","freeze":false},"stop":false}

Text: Hold it as mule activity and keep checking the rest when either the number of different accounts that sent transfers to this payee account in the 60 minutes before this one, counting this transfer too, is 3 or more, or it is not the case that the payee's bank is one of these: "Byte City Bank".
JSON: {"when":{"any":[{"fact":"f.senders_to_cp_60m","op":"gte","value":3},{"not":{"fact":"event.counterparty.bank","op":"in","value":["Byte City Bank"]}}]},"then":{"decision":"HOLD","reason":"MULE_ACTIVITY","freeze":false},"stop":false}

Text: If this customer has failed to log in 3 or more times in the 50 minutes before this event, decline it as an account takeover and don't check any further rules.
JSON: {"when":{"fact":"UNDEFINED:failed logins in the 50 minutes before","op":"gte","value":3},"then":{"decision":"DECLINE","reason":"ACCOUNT_TAKEOVER","freeze":false},"stop":true}

Text: Approve it with no fraud reason and don't check any further rules if all of these: the customer is an elderly customer, the memo is missing or null, and the amount is less than 500 Taka.
JSON: {"when":{"all":[{"fact":"event.customer.segment","op":"eq","value":"ELDERLY"},{"fact":"event.memo","op":"is_missing","value":null},{"fact":"event.amount","op":"lt","value":500}]},"then":{"decision":"APPROVE","reason":"NONE","freeze":false},"stop":true}

Text: When the memo contains any of these, ignoring case: "invest", "bonus", "লটারি", and whether the payee is new equals the number 1, hold it for the analysts as a social engineering scam and keep checking the rest.
JSON: {"when":{"all":[{"fact":"event.memo","op":"contains_any","value":["invest","bonus","লটারি"]},{"fact":"counterparty.is_new","op":"eq","value":1}]},"then":{"decision":"HOLD","reason":"SOCIAL_ENGINEERING_SCAM","freeze":false},"stop":false}"""

SYSTEM = r"""You are the rule compiler of Night Watch, Byte City Bank's real-time fraud rule engine.
The bank's risk desk speaks each fraud rule as one piece of English. You translate ONE rule text into its exact compiled form. Output ONLY a single JSON object: no prose, no markdown, no code fences.

OUTPUT SHAPE
{"when": CONDITION, "then": {"decision": DECISION, "reason": REASON, "freeze": BOOLEAN}, "stop": BOOLEAN}
DECISION: "APPROVE" | "HOLD" | "DECLINE"
REASON: "ACCOUNT_TAKEOVER" | "MULE_ACTIVITY" | "SOCIAL_ENGINEERING_SCAM" | "CARD_TESTING" | "DORMANT_REACTIVATION" | "NONE"
CONDITION is exactly one of:
  {"fact": KEYWORD, "op": OPERATOR, "value": VALUE}
  {"all": [CONDITION, ...]}   true when every child is true; an empty list is always true
  {"any": [CONDITION, ...]}   true when at least one child is true; an empty list is never true
  {"not": CONDITION}          true when the child is false

OPERATORS
- eq / neq: equal / not equal; VALUE has the JSON type the text says (string, integer, true/false).
- gt, gte, lt, lte: numeric comparison with an integer VALUE.
- in / not_in: VALUE is an array; the fact equals one / none of the elements.
- contains_any: VALUE is an array of strings; the fact contains at least one of them as a substring, ignoring case.
- is_missing: the fact is missing or null; VALUE is null.

HOW THE DESK SPEAKS (always true; use it to parse exactly)
- Facts are never named by code name, always by meaning, with enough detail that exactly one keyword of the table fits. Map each phrase to that keyword.
- Numbers are written in digits exactly as in the rule ("Taka" or "minutes" may follow). Copy them exactly.
- Boundaries: "X or more" / "at least X" -> gte. "X or less" / "no more than X" -> lte. "more than X" -> gt. "less than X" -> lt. A boundary can be embedded in the phrase: "the SIM was swapped 60 minutes ago or less" -> f.mins_since_sim_swap lte 60; "failed to log in 2 or more times in the 45 minutes before this event" -> f.failed_logins_45m gte 2; "already sent 1 or more outgoing payments ..." -> count gte 1; "the amount is 50000 Taka or more" -> event.amount gte 50000.
- Plain equality ("is", "equals", "it's a ...") -> eq. "is not equal to" / "is something other than" -> neq (only those phrases).
- "it is not the case that ..." -> {"not": ...} wrapped around exactly the group it covers. Never invent a "not" otherwise; never rewrite neq as not(eq) or vice versa.
- "is missing or null" -> is_missing.
- Lists: "is one of these: a, b" -> in; "is none of these: a, b" -> not_in (also for one-element lists). "contains any of these, ignoring case: ..." -> contains_any. Keep every element, in order. "one of an empty list of values, which is never true" -> in []. "none of an empty list ..." -> not_in []. "all of an empty list of conditions are met, which is always true" -> {"all": []}. "any of an empty list of conditions ..., which is never true" -> {"any": []}.
- Grouping is always explicit: "both A and B" -> all; "either A or B" -> any; "all of these: ..." -> all; "any one of these: ..." -> any; spoken lists such as "three things: A, B, and either C or D" -> all [A, B, any[C, D]]. Follow the stated grouping exactly; nest as said.
- Open text values (memo words, names, places, merchant/biller categories, reset methods, ids) are in double quotes: copy them EXACTLY (case, spacing, Bangla) as JSON strings without the quotes.
- Published enum values may be said in plain words that fit exactly one value: "sent by RTGS" -> event.rail eq "RTGS"; "elderly customers" -> event.customer.segment eq "ELDERLY"; "aged 60 or more" -> event.customer.age_band eq "60+" (age bands are STRINGS "18-25","26-35","36-45","46-59","60+", never numbers); "made online" -> event.entry_mode eq "ONLINE"; "at a point of sale" -> event.entry_mode eq "POS"; "an internal transfer"/"to another account at this bank" -> event.rail eq "INTERNAL". Event kinds: "it's an MFS cash-out" -> event.type eq "MFS_CASHOUT", etc.
- Types: booleans are true/false, null is null. When the text names a type that differs from what the fact holds, keep that type: "the number 1" -> 1 (a number even if the fact is boolean), "the string \"7000\"" -> "7000" (a string even if the fact is numeric). Never "fix" such mismatches.
- "a payee they have never paid before" -> counterparty.is_new eq true; "a payee they have paid before" -> counterparty.is_new eq false. "the event was made in the customer's home city/district" -> txn.geo_is_home eq true.
- Every part of the condition is said, and nothing else. Do NOT add conditions that are not said (e.g. do not add event.type checks the text does not state).
- The outcome uses fixed words: "approve it" / "hold it (for the analysts)" / "decline it" (the form may vary: declined, holding...). Reason: "as an account takeover" ACCOUNT_TAKEOVER, "as mule activity" MULE_ACTIVITY, "as a social engineering scam" SOCIAL_ENGINEERING_SCAM, "as card testing" CARD_TESTING, "as a dormant reactivation" DORMANT_REACTIVATION, "with no fraud reason" NONE. "and freeze the account" -> freeze true (otherwise false). "and don't check any further rules" -> stop true; "and keep checking the rest" -> stop false.

LINKING PHRASES TO FEATURES - BE EXACT
A feature keyword fits only if EVERY detail the text states agrees with the keyword's definition:
 (1) what is measured: a count of events / number of DIFFERENT values / sum of amounts / largest amount / whole minutes since the latest such event / a field of the latest such event;
 (2) which event types (outgoing payments are always said with their four kinds: transfers, MFS cash-outs, card payments, bill payments);
 (3) any filter (failed logins, successful logins, amount at least 10000, amount at most 100, payees never paid before);
 (4) the key shared with this event (same account / same customer / same card / same device / same payee account);
 (5) the window in minutes;
 (6) whether this event itself counts (only when the text says so explicitly, e.g. "counting this one too" vs "not counting this one").
If NO keyword fits exactly - e.g. a window the table does not define for that measure (failed logins in 50 minutes, outgoing payments in 45 minutes), a key or event type that differs from every definition, or something the table does not have at all (a risk score, a velocity score, a device age) - use the fact "UNDEFINED:<short description>". It reads as missing. Never approximate with a nearby keyword and never compute anything yourself.
Fields of the current event use "event.<path>" (e.g. event.amount, event.memo, event.customer.segment, event.counterparty.bank). Built-in facts and features use their keyword exactly as listed below.

KEYWORD TABLE
""" + EVENT_DOC + "\n\n" + BUILTIN_DOC + "\n\n" + FEATURE_DOC + "\n\n" + EXAMPLES + "\n"

# Known event field paths (to repair a missing "event." prefix)
EVENT_PATHS = {
    "type", "amount", "account_id", "customer.id", "customer.segment", "customer.age_band",
    "customer.account_age_days", "customer.last_active_days", "customer.avg_monthly_out",
    "customer.home_geo", "geo", "device_id", "rail", "memo", "counterparty.account_id",
    "counterparty.bank", "counterparty.name", "counterparty.first_seen", "agent_id", "card_id",
    "merchant.id", "merchant.category", "merchant.country", "entry_mode", "biller_category",
    "source", "source_country", "success", "old_device_id", "new_device_id", "method",
    "beneficiary.account_id", "beneficiary.bank", "beneficiary.name", "ref_seq", "verdict",
}


class CompileError(Exception):
    pass


# ---------------------------------------------------------------- outcome words

_QUOTED = re.compile(r'"[^"]*"|“[^”]*”')
REASON_RX = [
    ("ACCOUNT_TAKEOVER", r"account[\s-]+takeovers?"),
    ("MULE_ACTIVITY", r"mule\s+activit"),
    ("SOCIAL_ENGINEERING_SCAM", r"social[\s-]+engineering\s+scams?"),
    ("CARD_TESTING", r"card\s+testing"),
    ("DORMANT_REACTIVATION", r"dormant\s+reactivations?"),
    ("NONE", r"no\s+fraud\s+reasons?"),
]
DECISION_RX = [("APPROVE", r"\bapprov\w*"), ("HOLD", r"\bhold\w*|\bheld\b"), ("DECLINE", r"\bdeclin\w*")]
FREEZE_RX = r"\bfreez\w*"
KEEP_RX = r"keep\s+checking|keeps?\s+on\s+checking|continue\s+checking"
STOP_RX = (r"(don't|do not|dont|no)\s+(check|checking)?\s*(any\s+)?further\s+rules"
           r"|not\s+check\s+any\s+further|further\s+rules\s+(are|is)\s+(not\s+)?check")


def parse_outcome(text):
    """Outcome parts that the fixed outcome words give unambiguously (quoted values ignored)."""
    t = _QUOTED.sub(" ", text).lower().replace("’", "'")
    out = {}
    found = [d for d, rx in DECISION_RX if re.search(rx, t)]
    if len(found) == 1:
        out["decision"] = found[0]
    found = [r for r, rx in REASON_RX if re.search(rx, t)]
    if len(found) == 1:
        out["reason"] = found[0]
    out["freeze"] = bool(re.search(FREEZE_RX, t))
    keep, stop = bool(re.search(KEEP_RX, t)), bool(re.search(STOP_RX, t))
    if keep != stop:
        out["stop"] = stop
    return out


# ---------------------------------------------------------------- normalization

def _fix_fact(f):
    if not isinstance(f, str):
        raise CompileError("fact is not a string")
    f = f.strip()
    if f.startswith("UNDEFINED") or f in BUILTINS or f in FEATURES or f.startswith("event."):
        return f
    if f in EVENT_PATHS:
        return "event." + f
    if "f." + f in FEATURES:
        return "f." + f
    return f  # unknown name: reads as missing


def _norm(c, depth=0):
    if depth > 12:
        raise CompileError("condition too deep")
    if not isinstance(c, dict):
        raise CompileError(f"condition is not an object: {c!r}")
    if "all" in c or "any" in c:
        k = "all" if "all" in c else "any"
        if not isinstance(c[k], list):
            raise CompileError(f"{k} is not a list")
        return {k: [_norm(x, depth + 1) for x in c[k]]}
    if "not" in c:
        return {"not": _norm(c["not"], depth + 1)}
    if "fact" in c:
        op = c.get("op")
        if op not in OPS:
            raise CompileError(f"bad op {op!r}")
        v = c.get("value")
        if op in ("gt", "gte", "lt", "lte") and isinstance(v, float) and v.is_integer():
            v = int(v)
        if op in ("in", "not_in", "contains_any") and not isinstance(v, list):
            v = [v]
        if op == "is_missing":
            v = None
        return {"fact": _fix_fact(c["fact"]), "op": op, "value": v}
    raise CompileError(f"unknown condition form: {c!r}")


def _finalize(raw, text):
    if not isinstance(raw, dict) or "when" not in raw:
        raise CompileError("no 'when'")
    when = _norm(raw["when"])
    then = raw.get("then") if isinstance(raw.get("then"), dict) else {}
    det = parse_outcome(text)
    decision = det.get("decision", then.get("decision"))
    reason = det.get("reason", then.get("reason"))
    freeze = det.get("freeze", bool(then.get("freeze", False)))
    stop = det.get("stop", raw.get("stop"))
    if decision not in DECISIONS:
        raise CompileError(f"bad decision {decision!r}")
    if reason not in REASONS:
        raise CompileError(f"bad reason {reason!r}")
    if not isinstance(stop, bool):
        raise CompileError("stop not said")
    return {"when": when, "then": {"decision": decision, "reason": reason, "freeze": freeze and decision == "DECLINE"},
            "stop": stop}


def _extract_json(s):
    i = s.find("{")
    if i < 0:
        raise CompileError("no JSON in model output")
    obj, _ = json.JSONDecoder().raw_decode(s[i:])
    return obj


# ---------------------------------------------------------------- cache + fixtures

_cache = {}      # rule text -> compiled body
_inflight = {}   # rule text -> asyncio.Task


def _load_fixtures():
    fx = os.environ.get("COMPILE_FIXTURES")
    if not fx:
        return
    with open(fx, encoding="utf-8") as fh:
        data = json.load(fh)
    for text, body in data.items():
        _cache[text] = _finalize(body, text)
    log.info("loaded %d compile fixtures from %s", len(data), fx)


_load_fixtures()

# ---------------------------------------------------------------- LLM

_client = None


def _get_client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.AsyncAnthropic(max_retries=1, timeout=TOTAL_DEADLINE + 30)
    return _client


def llm_available():
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or os.environ.get("GEMINI_API_KEY"))


# Gemini path: used when GEMINI_API_KEY is set and no Anthropic key is.
GEMINI_MODEL = os.environ.get("NW_GEMINI_MODEL", "gemini-3.5-flash-lite")
# httpx logs full request URLs at INFO; keep it quiet
logging.getLogger("httpx").setLevel(logging.WARNING)


def _use_gemini():
    return bool(os.environ.get("GEMINI_API_KEY")) and not (
        os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


async def _ask_gemini(text):
    import httpx
    t0 = time.monotonic()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": "Rule text:\n" + text + "\n\nReply with the JSON object only."}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json",
                             "thinkingConfig": {"thinkingBudget": int(os.environ.get("NW_GEMINI_THINKING", "512"))}},
    }
    headers = {"x-goog-api-key": os.environ["GEMINI_API_KEY"]}  # never put the key in the URL
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.post(url, headers=headers, json=payload)
        if r.status_code == 400 and "thinkingConfig" in payload["generationConfig"]:
            # a 400 may be the thinking setting: retry once without it
            del payload["generationConfig"]["thinkingConfig"]
            r = await http.post(url, headers=headers, json=payload)
    if r.status_code != 200:
        raise CompileError(f"gemini HTTP {r.status_code}: {r.text[:300]}")
    out = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
    body = _finalize(_extract_json(out), text)
    log.info("compiled by %s in %.2fs: %s", GEMINI_MODEL, time.monotonic() - t0, json.dumps(body, ensure_ascii=False))
    return body


GEMINI_HEDGE = int(os.environ.get("NW_GEMINI_HEDGE", "2"))


async def _ask_gemini_hedged(text):
    """Gemini latency varies a lot (0.9 s to 7 s for the same rule): send the same request
    GEMINI_HEDGE times at once and take the first good answer."""
    tasks = [asyncio.ensure_future(_ask_gemini(text)) for _ in range(max(1, GEMINI_HEDGE))]
    last = None
    try:
        for fut in asyncio.as_completed(tasks):
            try:
                return await fut
            except Exception as e:  # noqa: BLE001
                last = e
        raise last
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()


async def _ask(model, effort, text):
    if _use_gemini():
        return await _ask_gemini_hedged(text)
    t0 = time.monotonic()
    resp = await _get_client().messages.create(
        model=model,
        max_tokens=8000,
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral", "ttl": "1h"}}],
        messages=[{"role": "user", "content": "Rule text:\n" + text + "\n\nReply with the JSON object only."}],
        output_config={"effort": effort},
    )
    if resp.stop_reason == "refusal":
        raise CompileError("model refused")
    out = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
    body = _finalize(_extract_json(out), text)
    log.info("compiled by %s in %.2fs: %s", model, time.monotonic() - t0, json.dumps(body, ensure_ascii=False))
    return body


async def _translate(text):
    """Race the primary and the fallback model inside the time budget."""
    start = time.monotonic()
    primary = asyncio.ensure_future(_ask(PRIMARY_MODEL, PRIMARY_EFFORT, text))
    fallback = None
    if FALLBACK_MODEL and FALLBACK_MODEL != PRIMARY_MODEL and not _use_gemini():
        fallback = asyncio.ensure_future(_ask(FALLBACK_MODEL, FALLBACK_EFFORT, text))

    def _late(task):  # a late primary answer still improves the cache for next time
        if not task.cancelled() and task.exception() is None:
            _cache[text] = task.result()

    try:
        done, _ = await asyncio.wait({primary}, timeout=TOTAL_DEADLINE if _use_gemini() else PRIMARY_DEADLINE)
        if primary in done and primary.exception() is None:
            return primary.result()
        if primary in done:
            log.warning("primary model failed: %r", primary.exception())
        else:
            primary.add_done_callback(_late)
        pending = {t for t in (primary, fallback) if t is not None and not t.done()}
        if fallback is not None and fallback.done():
            if fallback.exception() is None:
                return fallback.result()
            log.warning("fallback model failed: %r", fallback.exception())
        while pending:
            left = TOTAL_DEADLINE - (time.monotonic() - start)
            if left <= 0:
                break
            # prefer the fallback's answer now; take the primary's if it comes first
            done, pending = await asyncio.wait(pending, timeout=left, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if t.exception() is None:
                    return t.result()
                log.warning("model failed: %r", t.exception())
        raise CompileError("translation timed out or failed")
    finally:
        if fallback is not None and not fallback.done():
            fallback.cancel()


async def compile_text(text):
    if text in _cache:
        return _cache[text]
    task = _inflight.get(text)
    if task is None:
        task = asyncio.ensure_future(_translate(text))
        _inflight[text] = task

        def _done(t):
            _inflight.pop(text, None)
            if not t.cancelled() and t.exception() is None:
                _cache[text] = t.result()
        task.add_done_callback(_done)
    return await asyncio.shield(task)


# ---------------------------------------------------------------- rulesets

def _default_of(rs):
    d = rs.get("default") if isinstance(rs, dict) and isinstance(rs.get("default"), dict) else {}
    return {"decision": d.get("decision") if d.get("decision") in DECISIONS else "APPROVE",
            "reason": d.get("reason") if d.get("reason") in REASONS else "NONE"}


async def compile_ruleset(rs):
    """-> {"default", "rules", "fact_names"}. Never raises: a rule that cannot be translated in time is left out."""
    from engine import reported_facts
    raw = rs.get("rules") if isinstance(rs, dict) and isinstance(rs.get("rules"), list) else []
    enabled = [r for r in raw if isinstance(r, dict) and r.get("enabled") is True]
    enabled.sort(key=lambda r: (r.get("priority", 0), str(r.get("id", ""))))

    async def one(r):
        try:
            return {"id": r.get("id"), **(await compile_text(r.get("text") or ""))}
        except Exception as e:  # noqa: BLE001
            log.error("rule %s not compiled: %r", r.get("id"), e)
            return None

    results = await asyncio.gather(*(one(r) for r in enabled))
    rules = [x for x in results if x is not None]
    log.info("ruleset %s: %d/%d rules compiled", rs.get("version") if isinstance(rs, dict) else None,
             len(rules), len(enabled))
    return {"default": _default_of(rs), "rules": rules, "fact_names": reported_facts(rules)}
