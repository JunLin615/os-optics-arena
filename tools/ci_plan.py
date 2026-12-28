"""Suggest the checks for a revision and judge a CI run (stdlib only).

    python tools/ci_plan.py plan --event pull_request --base BASE --head HEAD   # the checks a change can affect
    python tools/ci_plan.py plan --event workflow_dispatch                      # every check
    python tools/ci_plan.py gate                                                # judge the jobs in $NEEDS

CI starts by hand only, and its ``suite`` input chooses the checks (``docs/ci.md``). The workflow takes the
``Selection`` type and ``gate`` from here. ``plan`` is for local use: it prints the checks that a change can affect.

Only ``--event pull_request`` is narrowed. Any other event selects every check, ``sibling-main`` included. Each changed
path, with both sides of a rename (``git diff --no-renames`` lists a rename as a deletion and an addition), is matched
against ``RULES``; the selection is the union of the matches and an unmatched path selects the full pinned suite and
the full replay. If the changed paths cannot be listed, every check is selected.

``gate`` reads the ``needs`` context as JSON from ``$NEEDS`` and fails unless the planner and ``foundation`` succeeded
and every selected job succeeded. A selected job that was skipped, cancelled or failed, or a missing job, fails it.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# The A1 replay cases of tools/reproduce_a1.py. "claimed" is checked against "achromat", so the two run together.
CASES = ("achromat", "singlet", "long-efl", "claimed")
PARTNERS = {"achromat": ("claimed",), "claimed": ("achromat",)}
ALL = "all"
JOBS = ("evaluator", "reproduce", "sibling-main")
SAFE_TEST = re.compile(r"tests/test_[A-Za-z0-9_]+\.py")


@dataclass
class Selection:
    """What one path, or a whole revision, needs beyond ``foundation`` (which always runs)."""
    tests: set = field(default_factory=set)   # test files to run, or {ALL}
    cases: set = field(default_factory=set)   # replay cases, or {ALL}
    sibling_main: bool = False
    reasons: list = field(default_factory=list)

    def add(self, other: "Selection") -> None:
        self.tests |= other.tests
        self.cases |= other.cases
        self.sibling_main |= other.sibling_main
        self.reasons += other.reasons

    def outputs(self) -> dict:
        tests = ALL if ALL in self.tests else " ".join(sorted(self.tests))
        if ALL in self.cases:
            cases = ALL
        else:
            cases = " ".join(c for c in CASES if c in self.cases)
        return {"evaluator": str(bool(self.tests)).lower(), "tests": tests,
                "reproduce": str(bool(self.cases)).lower(), "cases": cases,
                "sibling-main": str(self.sibling_main).lower()}


def full(reason: str, sibling_main: bool = False) -> Selection:
    return Selection({ALL}, {ALL}, sibling_main, [reason])


def _case_selection(path: str, case: str, reason: str) -> Selection:
    return Selection({ALL}, {case, *PARTNERS.get(case, ())}, False, [reason])


# (pattern, what a change to a matching path needs). fnmatch's "*" also matches "/". First match wins.
def _rules():
    tests_only = lambda *files: (lambda path, status: Selection(set(files), set(), False, [f"{path}: {', '.join(files)}"]))
    rules = [
        # The CI definition and this planner: every check, so a CI change is validated on both tracks.
        (".github/workflows/*", lambda p, s: full(f"{p}: CI definition", sibling_main=True)),
        ("tools/ci_plan.py", lambda p, s: full(f"{p}: CI planner", sibling_main=True)),
        ("tests/test_ci_plan.py", tests_only("tests/test_ci_plan.py")),
        # Sibling-main tooling, and the inputs it reads.
        ("tools/install_sibling_main.py", lambda p, s: Selection({"tests/test_install_sibling_main.py"}, set(), True,
                                                                [f"{p}: sibling-main installer"])),
        ("tests/test_install_sibling_main.py", lambda p, s: Selection({"tests/test_install_sibling_main.py"}, set(), True,
                                                                     [f"{p}: sibling-main installer tests"])),
        ("versions.lock.json", lambda p, s: full(f"{p}: pinned stack", sibling_main=True)),
        ("requirements/*", lambda p, s: full(f"{p}: pinned environment", sibling_main=True)),
        # Anything that the evaluator, its scoring or its inputs can depend on: the whole pinned suite and replay.
        ("os_eval/*", lambda p, s: full(f"{p}: evaluator code")),
        ("challenges/*", lambda p, s: full(f"{p}: challenge data")),
        ("data/*", lambda p, s: full(f"{p}: material data")),
        ("seasons/*", lambda p, s: full(f"{p}: season definition")),
        ("pytest.ini", lambda p, s: full(f"{p}: test configuration")),
        ("tests/conftest.py", lambda p, s: full(f"{p}: shared test fixtures")),
        ("tests/reference_trace.py", lambda p, s: full(f"{p}: shared reference tracer")),
        ("tools/reproduce_a1.py", lambda p, s: Selection(set(), {ALL}, False, [f"{p}: replay tool"])),
        ("tools/build_fixtures.py", tests_only("tests/test_fixtures.py", "tests/test_measure.py")),
        ("tools/check.py", lambda p, s: Selection(reasons=[f"{p}: foundation check"])),
        # Fixtures: the replay cases they feed, and every test (tests load fixtures by name).
        ("fixtures/a1/README.md", tests_only("tests/test_fixtures.py")),
        ("fixtures/a1/expected/*.json", _expected),
        ("fixtures/a1/*", _fixture),
        # Any other test file: that file alone. A deleted test file runs the whole suite (another file may need it).
        ("tests/test_*.py", _test_file),
        # Prose and repository metadata that no check reads beyond foundation's link check.
        ("*.md", lambda p, s: Selection(reasons=[f"{p}: documentation"])),
        ("LICENSE", lambda p, s: Selection(reasons=[f"{p}: licence (foundation)"])),
        (".gitignore", lambda p, s: Selection(reasons=[f"{p}: repository metadata"])),
        (".gitattributes", lambda p, s: full(f"{p}: changes how files are checked out")),
    ]
    return rules


def _expected(path: str, status: str) -> Selection:
    case = Path(path).stem
    if case in CASES:
        return Selection(set(), {case, *PARTNERS.get(case, ())}, False, [f"{path}: expected breakdown of {case}"])
    return full(f"{path}: unknown expectation")


def _fixture(path: str, status: str) -> Selection:
    case = path.split("/")[2] if path.count("/") >= 3 else ""
    if case in CASES:
        return _case_selection(path, case, f"{path}: fixture {case}")
    if case:
        return Selection({ALL}, set(), False, [f"{path}: test fixture {case}"])
    return full(f"{path}: fixture data")


def _test_file(path: str, status: str) -> Selection:
    if status == "D" or not SAFE_TEST.fullmatch(path):
        return Selection({ALL}, set(), False, [f"{path}: {'deleted' if status == 'D' else 'unusual'} test file"])
    return Selection({path}, set(), False, [f"{path}: this test file"])


RULES = _rules()


def classify(path: str, status: str = "M") -> Selection:
    for pattern, rule in RULES:
        if fnmatch.fnmatchcase(path, pattern):
            return rule(path, status)
    return full(f"{path}: no rule (fail-safe: full pinned suite and replay)")


def select(changes: list) -> Selection:
    """The union over ``(status, path)`` pairs."""
    selection = Selection()
    for status, path in changes:
        selection.add(classify(path, status))
    if not changes:
        selection.reasons.append("no changed files")
    return selection


def parse_name_status(text: str) -> list:
    """``git diff --name-status -z`` output as ``(status, path)`` pairs; a rename or copy yields both paths."""
    fields = text.split("\0")
    if fields and fields[-1] == "":
        fields.pop()
    changes, i = [], 0
    while i < len(fields):
        status = fields[i]
        if status[:1] in ("R", "C"):
            changes += [("D" if status[0] == "R" else "M", fields[i + 1]), ("A", fields[i + 2])]
            i += 3
        else:
            changes.append((status[:1], fields[i + 1]))
            i += 2
    return changes


def changed(base: str, head: str) -> list:
    out = subprocess.run(["git", "diff", "--no-renames", "--name-status", "-z", f"{base}...{head}"], cwd=ROOT,
                         check=True, capture_output=True, text=True).stdout
    return parse_name_status(out)


def plan(event: str, base: str | None, head: str | None) -> Selection:
    if event != "pull_request":
        return full(f"{event}: every check runs", sibling_main=True)
    try:
        changes = changed(base, head)
    except (subprocess.CalledProcessError, TypeError) as error:
        return full(f"changed files unavailable ({error}): every check runs", sibling_main=True)
    return select(changes)


def gate(needs: dict) -> list:
    """Problems with the jobs in the ``needs`` context; empty when the run is green."""
    problems = []
    plan_job = needs.get("plan", {})
    if plan_job.get("result") != "success":
        return [f"plan: {plan_job.get('result', 'missing')}"]
    if needs.get("foundation", {}).get("result") != "success":
        problems.append(f"foundation: {needs.get('foundation', {}).get('result', 'missing')}")
    outputs = plan_job.get("outputs", {})
    for job in JOBS:
        selected = outputs.get(job)
        if selected not in ("true", "false"):
            problems.append(f"{job}: the plan gave no selection")
            continue
        result = needs.get(job, {}).get("result", "missing")
        if selected == "true" and result != "success":
            problems.append(f"{job}: selected but {result}")
        elif selected == "false" and result not in ("skipped", "success"):
            problems.append(f"{job}: not selected but {result}")
    return problems


def _write_github(outputs: dict, selection: Selection) -> None:
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as handle:
            for key, value in outputs.items():
                handle.write(f"{key}={value}\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write("### CI selection\n\n| check | selected |\n|---|---|\n| foundation | true |\n")
            handle.write("".join(f"| {k} | `{v}` |\n" for k, v in outputs.items()))
            handle.write("\nWhy:\n\n" + "".join(f"- `{r}`\n" for r in selection.reasons[:200]))


def job_summary(needs: dict, suite: str) -> str:
    rows = ["### CI jobs", "", "| Job | Request | Result |", "|---|---|---|"]
    for job, info in needs.items():
        if job in ("plan", "foundation"):
            request = "always"
        elif job in JOBS:
            request = "requested" if suite in ("full", job) else "omitted"
        else:
            request = "unclassified"
        rows.append(f"| {job} | {request} | {info.get('result', 'missing')} |")
    return "\n".join(rows) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--event", required=True)
    p.add_argument("--base")
    p.add_argument("--head")
    sub.add_parser("gate")
    args = parser.parse_args(argv)
    if args.command == "plan":
        selection = plan(args.event, args.base, args.head)
        outputs = selection.outputs()
        for key, value in outputs.items():
            print(f"{key}={value}")
        for reason in selection.reasons:
            print(f"  {reason}")
        _write_github(outputs, selection)
        return 0
    needs = json.loads(os.environ.get("NEEDS", "{}"))
    if os.environ.get("GITHUB_STEP_SUMMARY") and os.environ.get("SUITE"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(job_summary(needs, os.environ["SUITE"]))
    problems = gate(needs)
    for problem in problems:
        print(f"FAIL {problem}")
    print("CI gate: " + ("failed" if problems else "every selected check passed"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
