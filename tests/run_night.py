"""Replay a night file against a running Night Watch server and diff every graded field.

Usage: python tests/run_night.py <base_url> <night.json> [--quiet]

Night file format (Night 0 compatible):
  {"waves": [{"kind": "ooo", "order": [4, 3]}, ...],
   "deliveries": [{"event": {...}, "wave": "seq" | "ooo", "block": <wave index>,
                   "status": 200, "body": {...}}, ...]}
Extra optional fields per delivery:
  delay_ms              sleep this long before sending it
  concurrent_with_next  send it together with the next delivery
  raw                   send this string verbatim as the body instead of "event"
  min_ms / max_ms       bounds on this request's response time
  note                  free text, printed on failure
Waves "seq" are sent alone and awaited. Consecutive deliveries of one "ooo" block are
sent concurrently in waves[block].order with a 50 ms stagger. A dropped event is simply
absent; a late copy is the same event later in the list with delay_ms >= 4000.
Every session_id is rewritten to a value unique to this run.
"""
import asyncio
import copy
import json
import sys
import time
import uuid

import httpx

LIMIT_MS = 8000
STAGGER_S = 0.05


def _rewrite(deliveries):
    run = uuid.uuid4().hex[:8]
    ids = {}
    for d in deliveries:
        ev = d.get("event")
        if isinstance(ev, dict) and isinstance(ev.get("session_id"), str):
            ids.setdefault(ev["session_id"], f"{ev['session_id']}-{run}")
    out = []
    for d in deliveries:
        d = copy.deepcopy(d)
        ev = d.get("event")
        if isinstance(ev, dict) and isinstance(ev.get("session_id"), str):
            ev["session_id"] = ids[ev["session_id"]]
        if isinstance(d.get("raw"), str):
            for old, new in ids.items():
                d["raw"] = d["raw"].replace(old, new)
        out.append(d)
    return out


def _groups(night, deliveries):
    """Split deliveries into send groups: (list_of_deliveries, concurrent: bool)."""
    waves = night.get("waves", [])
    groups, i = [], 0
    while i < len(deliveries):
        d = deliveries[i]
        if d.get("wave") == "ooo":
            block = d.get("block")
            j = i
            while j < len(deliveries) and deliveries[j].get("wave") == "ooo" and deliveries[j].get("block") == block:
                j += 1
            members = deliveries[i:j]
            order = waves[block].get("order", []) if isinstance(block, int) and block < len(waves) else []
            ordered, left = [], list(members)
            for seq in order:
                for m in left:
                    if isinstance(m.get("event"), dict) and m["event"].get("seq") == seq:
                        ordered.append(m)
                        left.remove(m)
                        break
            groups.append((ordered + left, True))
            i = j
        elif d.get("concurrent_with_next"):
            j = i
            while j < len(deliveries) and deliveries[j].get("concurrent_with_next"):
                j += 1
            groups.append((deliveries[i:j + 1], True))
            i = j + 1
        else:
            groups.append(([d], False))
            i += 1
    return groups


def _label(d):
    ev = d.get("event")
    if isinstance(ev, dict):
        return f"seq {ev.get('seq')!s:>3} {str(ev.get('type'))[:16]:<16}"
    return "raw body".ljust(24)


def _diff(d, status, body, ms):
    problems = []
    if status != d.get("status", 200):
        problems.append(f"status {status} != {d.get('status')}")
    exp = d.get("body") or {}
    if not isinstance(body, dict):
        problems.append(f"body not a JSON object: {body!r}")
        return problems
    if "error" in exp:
        if body.get("error") != exp["error"]:
            problems.append(f"error {body.get('error')!r} != {exp['error']!r}")
    else:
        for f in ("decision", "reason_codes", "matched_rules", "actions"):
            if body.get(f) != exp.get(f):
                problems.append(f"{f} {body.get(f)!r} != {exp.get(f)!r}")
        if body.get("balance_after") != exp.get("balance_after"):
            problems.append(f"balance_after {body.get('balance_after')!r} != {exp.get('balance_after')!r}")
        ef = exp.get("facts")
        if isinstance(ef, dict) and ef:
            gf = body.get("facts") or {}
            for k, v in ef.items():
                if k not in gf or gf[k] != v or type(gf[k]) is not type(v):
                    problems.append(f"facts[{k}] {gf.get(k, '<absent>')!r} != {v!r}")
            for k in gf:
                if k not in ef:
                    problems.append(f"facts[{k}] extra")
    if ms > LIMIT_MS:
        problems.append(f"took {ms:.0f} ms > {LIMIT_MS}")
    if "min_ms" in d and ms < d["min_ms"]:
        problems.append(f"took {ms:.0f} ms < min {d['min_ms']}")
    if "max_ms" in d and ms > d["max_ms"]:
        problems.append(f"took {ms:.0f} ms > max {d['max_ms']}")
    return problems


async def _send(client, url, d):
    if d.get("delay_ms"):
        await asyncio.sleep(d["delay_ms"] / 1000)
    content = d["raw"].encode() if isinstance(d.get("raw"), str) else json.dumps(d["event"], ensure_ascii=False).encode()
    t0 = time.monotonic()
    try:
        r = await client.post(url + "/decide", content=content, headers={"content-type": "application/json"},
                              timeout=30)
        ms = (time.monotonic() - t0) * 1000
        try:
            body = r.json()
        except ValueError:
            body = r.text
        return r.status_code, body, ms
    except httpx.HTTPError as e:
        return None, f"{type(e).__name__}: {e}", (time.monotonic() - t0) * 1000


async def run(url, path, quiet=False, client=None):
    with open(path, encoding="utf-8") as fh:
        night = json.load(fh)
    deliveries = _rewrite(night["deliveries"])
    own = client is None
    client = client or httpx.AsyncClient()
    ok = fail = 0
    try:
        for members, concurrent in _groups(night, deliveries):
            if concurrent:
                async def staggered(k, d):
                    await asyncio.sleep(k * STAGGER_S)
                    return await _send(client, url, d)
                results = await asyncio.gather(*(staggered(k, d) for k, d in enumerate(members)))
            else:
                results = [await _send(client, url, members[0])]
            for d, (status, body, ms) in zip(members, results):
                problems = _diff(d, status, body, ms)
                if problems:
                    fail += 1
                    print(f"FAIL {_label(d)} {ms:6.0f} ms  " + "; ".join(problems)
                          + (f"  [{d['note']}]" if d.get("note") else ""))
                else:
                    ok += 1
                    if not quiet:
                        print(f"OK   {_label(d)} {ms:6.0f} ms")
    finally:
        if own:
            await client.aclose()
    print(f"{path}: {ok} OK, {fail} FAIL")
    return ok, fail


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        sys.exit(2)
    _, failed = asyncio.run(run(args[0].rstrip("/"), args[1], quiet="--quiet" in sys.argv))
    sys.exit(1 if failed else 0)
