"""Run the live compiler accuracy and parallel latency checks from any directory."""

import argparse
import asyncio
import difflib
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path


HERE = Path(__file__).resolve().parent
BENCHMARK_CASES = (
    "Night 0 R-1 R-ATO-02",
    "Ordered multilingual substrings",
    "Five levels with negation",
    "Different payee senders at 60, including current",
    "First paid days and confirmed fraud",
)


def json_text(value, *, indent=None):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=indent)


def canonical_condition(value):
    if not isinstance(value, dict):
        return value
    for group in ("all", "any"):
        if value.keys() == {group} and isinstance(value[group], list):
            children = [canonical_condition(child) for child in value[group]]
            return {group: sorted(children, key=json_text)}
    if value.keys() == {"not"}:
        return {"not": canonical_condition(value["not"])}
    fact = value.get("fact")
    if isinstance(fact, str) and re.fullmatch(r"unknown\.[a-z0-9]+(?:_[a-z0-9]+)*", fact):
        # The contract assigns missing semantics to the prefix and leaves the name open.
        return {**value, "fact": "unknown.<name>"}
    return value


def canonical_rule(value):
    if isinstance(value, dict) and "when" in value:
        return {**value, "when": canonical_condition(value["when"])}
    return value


def match(expected, actual):
    # JSON serialization distinguishes true, 1, 1.0, and "1"; Python equality does not.
    return json_text(canonical_rule(expected)) == json_text(canonical_rule(actual))


def show_diff(expected, actual):
    diff = difflib.unified_diff(
        json_text(canonical_rule(expected), indent=2).splitlines(),
        json_text(canonical_rule(actual), indent=2).splitlines(),
        fromfile="expected",
        tofile="actual",
        lineterm="",
    )
    print("\n".join(diff))


def diagnose(exc):
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__
    return f"{name} (HTTP {status})" if type(status) is int else name


class LiveCalls:
    """Observe the real model calls while leaving their outputs and timing intact."""

    def __init__(self, compiler):
        self.compiler = compiler
        self.original_ask = compiler._ask
        self.attempts = {}
        self.errors = {}

    async def ask(self, model, effort, text):
        self.attempts[text] = self.attempts.get(text, 0) + 1
        try:
            return await self.original_ask(model, effort, text)
        except Exception as exc:
            self.errors.setdefault(text, []).append(diagnose(exc))
            raise

    def failure(self, text, exc):
        causes = [diagnose(exc), *self.errors.get(text, ())]
        return ", ".join(dict.fromkeys(causes))

    async def cold(self, operation):
        compiler = self.compiler
        compiler._cache.clear()
        compiler._inflight.clear()
        compiler._ask = self.ask
        baseline = asyncio.all_tasks()
        try:
            return await operation()
        finally:
            # Late answers may still write into the compiler cache. Finish or cancel
            # their tasks before another run starts or the HTTP client is closed.
            outstanding = asyncio.all_tasks() - baseline
            for task in outstanding:
                task.cancel()
            await asyncio.gather(*outstanding, return_exceptions=True)
            compiler._ask = self.original_ask
            if compiler._client is not None:
                await compiler._client.close()
                compiler._client = None


async def accuracy_round(compiler, live, cases, round_number):
    passed = set()
    for case in cases:
        text, expected = case["text"], case["expected"]
        compiler._cache.pop(text, None)
        started = time.perf_counter()
        try:
            actual = await compiler.compile_text(text)
            success = bool(live.attempts.get(text)) and match(expected, actual)
        except Exception as exc:
            actual = {"error": live.failure(text, exc)}
            success = False
        elapsed = time.perf_counter() - started
        print(f"Run {round_number} {'PASS' if success else 'FAIL'} {elapsed:.3f} s  {case['name']}", flush=True)
        if success:
            passed.add(case["name"])
        else:
            if not live.attempts.get(text):
                print("No live model call was attempted.")
            show_diff(expected, actual)
    print(f"Run {round_number}: {len(passed)}/{len(cases)} passed", flush=True)
    return passed


async def benchmark(compiler, live, cases):
    by_name = {case["name"]: case for case in cases}
    numbered = {f"BENCH-{index}": by_name[name] for index, name in enumerate(BENCHMARK_CASES, 1)}
    ruleset = {
        "version": "compiler-benchmark",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {"id": rule_id, "priority": index, "enabled": True, "text": case["text"]}
            for index, (rule_id, case) in enumerate(numbered.items())
        ],
    }
    elapsed_by_text = {}
    failures = {}
    compile_text = compiler.compile_text

    async def timed_compile(text):
        started = time.perf_counter()
        try:
            return await compile_text(text)
        except Exception as exc:
            failures[text] = live.failure(text, exc)
            raise
        finally:
            elapsed_by_text[text] = time.perf_counter() - started

    compiler.compile_text = timed_compile
    started = time.perf_counter()
    try:
        result = await compiler.compile_ruleset(ruleset)
    finally:
        compiler.compile_text = compile_text
    elapsed = time.perf_counter() - started
    compiled = {rule["id"]: {key: value for key, value in rule.items() if key != "id"} for rule in result["rules"]}
    passed = 0
    for rule_id, case in numbered.items():
        text = case["text"]
        actual = compiled.get(rule_id, {"error": failures.get(text, "rule missing from compiled ruleset")})
        success = bool(live.attempts.get(text)) and match(case["expected"], actual)
        passed += success
        print(f"Batch {'PASS' if success else 'FAIL'} {elapsed_by_text[text]:.3f} s  {case['name']}")
        if not success:
            show_diff(case["expected"], actual)
    slowest = max(elapsed_by_text.values())
    print(f"Cold five-rule batch: {elapsed:.3f} s wall time, {slowest:.3f} s slowest rule, {passed}/5 passed")
    return passed == len(numbered)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("all", "accuracy", "latency"), default="all")
    args = parser.parse_args()
    os.environ.pop("COMPILE_FIXTURES", None)
    sys.path.insert(0, str(HERE.parent))
    import compiler

    if not compiler.llm_available():
        print("Live tests blocked: no Anthropic or Gemini credential is configured. No calls made.", file=sys.stderr)
        return 2
    dependency = "httpx" if compiler._use_gemini() else "anthropic"
    if importlib.util.find_spec(dependency) is None:
        print(f"Live tests blocked: this Python interpreter has no {dependency} package. No calls made.", file=sys.stderr)
        return 2

    # Compiler exception logs can include provider response details. Use safe summaries above.
    compiler.log.disabled = True
    cases = json.loads((HERE / "compile_cases.json").read_text(encoding="utf-8"))
    if len({case["name"] for case in cases}) != len(cases) or len({case["text"] for case in cases}) != len(cases):
        raise ValueError("Names and rule texts must each be unique")
    success = True
    if args.mode != "latency":
        rounds = []
        for number in (1, 2):
            live = LiveCalls(compiler)
            rounds.append(asyncio.run(live.cold(lambda: accuracy_round(compiler, live, cases, number))))
        stable = rounds[0] & rounds[1]
        print(f"Final accuracy: {sum(map(len, rounds))}/{2 * len(cases)} calls passed, {len(stable)}/{len(cases)} cases passed both runs")
        success = len(stable) == len(cases)
    if args.mode != "accuracy":
        live = LiveCalls(compiler)
        success = asyncio.run(live.cold(lambda: benchmark(compiler, live, cases))) and success
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
