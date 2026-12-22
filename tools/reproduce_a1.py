"""Reproduce the A1 exit evidence in one command: ``python tools/reproduce_a1.py``.

It evaluates the A1 fixture submissions against the development challenge and compares each breakdown with the
committed expectation in ``fixtures/a1/expected/``: the status and code exactly, the total within the challenge's
``reproduction.total_abs`` and every component, constraint and metric value within ``reproduction.metric_rel``
(relative, or absolute for an expected 0). The ``claimed`` case is the achromat submitted through a manifest that
claims a false total of 100; it must reproduce the plain achromat's result exactly (apart from the claimed block),
which shows that a self-reported score has no effect.

``--write`` records new expectations instead (review the diff before committing them). ``--case NAME`` limits the run.
Exit status 0 when everything reproduces, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from os_eval.challenge import load_challenge  # noqa: E402
from os_eval.evaluate import evaluate  # noqa: E402

CHALLENGE = ROOT / "challenges" / "a1-dev-achromat" / "challenge.json"
FIXTURES = ROOT / "fixtures" / "a1"
EXPECTED = FIXTURES / "expected"
CASES = {
    "achromat": FIXTURES / "achromat" / "project.json",   # feasible, well corrected
    "singlet": FIXTURES / "singlet" / "project.json",     # feasible, lower image quality and yield
    "long-efl": FIXTURES / "long-efl" / "project.json",   # hard failure
    "claimed": FIXTURES / "claimed" / "submission.json",  # the achromat with a false claimed score
}


def breakdown(result: dict) -> dict:
    """The reproducible part of a result."""
    return {
        "status": result["status"], "code": result["code"], "total": result["total"],
        "project_sha256": result["project_sha256"], "challenge_sha256": result["challenge"]["sha256"],
        "components": {c["component_id"]: {"value": c["value"], "utility": c.get("utility")} for c in result["components"]},
        "constraints": {c["constraint_id"]: {"value": c["value"], "outcome": c["outcome"]} for c in result["constraints"]},
        "metrics": {k: {"value": v["value"], "state": v["state"]} for k, v in result["metrics"].items()},
    }


def _close(actual, expected, rel: float) -> bool:
    if expected is None or actual is None:
        return actual is expected
    if isinstance(expected, str):
        return actual == expected
    return abs(actual - expected) <= (rel * abs(expected) if expected else rel)


def compare(actual: dict, expected: dict, tolerances) -> list:
    problems = []
    for key in ("status", "code", "project_sha256", "challenge_sha256"):
        if actual[key] != expected[key]:
            problems.append(f"{key}: {actual[key]!r} != expected {expected[key]!r}")
    if not (actual["total"] is expected["total"] is None) and not (
            actual["total"] is not None and expected["total"] is not None
            and abs(actual["total"] - expected["total"]) <= tolerances.total_abs):
        problems.append(f"total: {actual['total']} != expected {expected['total']} (tolerance {tolerances.total_abs})")
    for group in ("components", "constraints", "metrics"):
        if set(actual[group]) != set(expected[group]):
            problems.append(f"{group}: keys differ")
            continue
        for name, record in expected[group].items():
            for field, value in record.items():
                if not _close(actual[group][name][field], value, tolerances.metric_rel):
                    problems.append(f"{group}.{name}.{field}: {actual[group][name][field]} != expected {value}")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="record the expectations instead of checking them")
    parser.add_argument("--case", action="append", choices=sorted(CASES), help="only these cases (repeatable)")
    args = parser.parse_args(argv)
    loaded = load_challenge(CHALLENGE)
    tolerances = loaded.challenge.reproduction
    ok = True
    results = {}
    for name in args.case or list(CASES):
        start = time.time()
        result = evaluate(CASES[name], loaded)
        results[name] = result
        actual = breakdown(result)
        path = EXPECTED / f"{name}.json"
        if args.write:
            EXPECTED.mkdir(exist_ok=True)
            path.write_text(json.dumps(actual, indent=1, sort_keys=True) + "\n")
            print(f"{name}: wrote {path.relative_to(ROOT)} ({result['status']}, total {result['total']})")
            continue
        problems = compare(actual, json.loads(path.read_text()), tolerances)
        ok &= not problems
        verdict = "reproduced" if not problems else "DIFFERS"
        print(f"{name}: {verdict}  {result['status']}  total {result['total']}  ({time.time() - start:.0f} s)")
        for p in problems:
            print(f"  {p}")
    if not args.write and {"achromat", "claimed"} <= set(results):
        plain, claimed = (breakdown(results[n]) for n in ("achromat", "claimed"))
        same = plain == claimed and results["claimed"]["claimed"]["used"] is False \
            and results["claimed"]["claimed"]["received"]["total"] == 100.0
        ok &= same
        print("claimed score: " + ("ignored (identical breakdown to the plain submission)" if same else "HAD AN EFFECT"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
