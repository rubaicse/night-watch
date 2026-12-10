"""Strict in-process HTTP end-to-end tests for Night 0 and e01..e05 nights.

Unlike run_night.py (which skips facts checks when expected facts == {}), this test
strictly asserts exact `facts` equality (including `{}` on step 1/2/3 responses and
no-feature rulesets) and verifies `explanation` is a non-empty string on every money event.
"""
import asyncio
import json
import os
import uuid

import httpx
import pytest

import compiler
import main
from common import MONEY_IN, MONEY_OUT

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIXTURES_PATH = os.path.join(HERE, "fixtures", "abesh_rules.json")

NIGHT_FILES = [
    os.path.join(ROOT, "docs", "Night_Watch_Night_0.json"),
    os.path.join(HERE, "nights", "e01_pipeline_freeze_and_history.json"),
    os.path.join(HERE, "nights", "e02_holds_verdicts_internal.json"),
    os.path.join(HERE, "nights", "e03_hold_capacity_and_freeze.json"),
    os.path.join(HERE, "nights", "e04_facts_rules_update_defaults.json"),
    os.path.join(HERE, "nights", "e05_multi_rule_priority_ties.json"),
]


@pytest.fixture(scope="module", autouse=True)
def preload_abesh_fixtures():
    with open(FIXTURES_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    for text, body in data.items():
        compiler._cache[text] = compiler._finalize(body, text)


def test_health_endpoint():
    async def _run():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/health")
            assert r.status_code == 200
            assert r.json() == {"status": "ok"}

    asyncio.run(_run())


@pytest.mark.parametrize("night_path", NIGHT_FILES, ids=lambda p: os.path.basename(p))
def test_night_strict_fields_and_empty_facts(night_path):
    with open(night_path, encoding="utf-8") as fh:
        night = json.load(fh)

    run_id = uuid.uuid4().hex[:8]
    id_map = {}

    async def _run():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            for d in night["deliveries"]:
                ev = json.loads(json.dumps(d["event"]))
                sid = ev["session_id"]
                ev["session_id"] = id_map.setdefault(sid, f"{sid}-{run_id}")
                r = await client.post("/decide", json=ev)
                assert r.status_code == d.get("status", 200), (ev["seq"], r.text)
                got = r.json()
                exp = d["body"]
                for field in ("decision", "reason_codes", "matched_rules", "actions", "balance_after"):
                    assert got.get(field) == exp.get(field), f"seq {ev['seq']} {field}: {got} != {exp}"
                if "facts" in exp:
                    got_facts = got.get("facts")
                    assert isinstance(got_facts, dict), f"seq {ev['seq']} facts not dict: {got_facts!r}"
                    assert set(got_facts.keys()) == set(exp["facts"].keys()), (
                        f"seq {ev['seq']} facts keys {set(got_facts)} != {set(exp['facts'])}"
                    )
                    for k, v in exp["facts"].items():
                        assert got_facts[k] == v and type(got_facts[k]) is type(v), (
                            f"seq {ev['seq']} facts[{k}] {got_facts[k]!r} != {v!r}"
                        )
                if ev["type"] in MONEY_IN or ev["type"] in MONEY_OUT:
                    assert isinstance(got.get("explanation"), str) and len(got["explanation"]) > 0

    asyncio.run(_run())
