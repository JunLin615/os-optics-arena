"""Command line.

``python -m os_eval evaluate SUBMISSION [--challenge FILE] [--json OUT]`` runs the full evaluation of a Project or an
``os-eval.submission.v1`` manifest and prints the ``os-eval.result.v1`` breakdown (``evaluate.py``). Exit codes: 0
SCORED, 1 CONSTRAINT_FAILED, 2 INVALID_SUBMISSION, 3 OUT_OF_SCOPE, 4 EVALUATION_FAILED, 64 usage.

``python -m os_eval measure PROJECT [--challenge FILE] [--json OUT]``:

``measure`` checks a Project and prints every physical metric of the catalog that the A1 pipeline computes, as a
readable table on stdout, and writes the same as JSON to ``--json`` (``-`` for stdout). Exit codes: 0 measured,
2 INVALID_SUBMISSION, 3 OUT_OF_SCOPE, 4 EVALUATION_FAILED, 64 usage.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import EVALUATOR_NAME, __version__
from .challenge import ROOT, load_challenge
from .errors import EXIT_CODES, EXIT_USAGE, EvalError
from .intake import check_submission, read_project
from .materials import load_material_table

DEFAULT_CHALLENGE = ROOT / "challenges" / "a1-dev-achromat" / "challenge.json"


def _measure(args) -> int:
    try:
        loaded = load_challenge(args.challenge)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    table = load_material_table(loaded.material_table_path)
    from .measure import measure_nominal
    try:
        document, digest = read_project(args.project)
        submission = check_submission(document, digest, loaded.challenge, table)
        measures, detail = measure_nominal(submission, loaded.challenge, table)
    except EvalError as exc:
        report = {"status": exc.status, "diagnostics": [exc.diagnostic()]}
        _emit(args, report, f"{exc.status}: {exc.code}: {exc.message}")
        return EXIT_CODES[exc.status]
    report = {"evaluator": {"name": EVALUATOR_NAME, "version": __version__},
              "challenge": {"challenge_id": loaded.challenge.challenge_id, "sha256": loaded.sha256},
              "project_sha256": digest, "status": "MEASURED",
              "metrics": {k: v.record() for k, v in sorted(measures.items())},
              "fields": detail["fields"], "imaging": detail["imaging"], "diagnostics": submission.notes}
    lines = [f"{k:28s} {('%.6g' % v.value) if v.value is not None else v.state + ' ' + str(v.reason):>14s} {v.unit}"
             for k, v in sorted(measures.items())]
    _emit(args, report, "\n".join(lines))
    return 0


def _evaluate(args) -> int:
    try:
        loaded = load_challenge(args.challenge)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    from .evaluate import dumps, evaluate, text_report
    result = evaluate(args.submission, loaded)
    if args.json == "-":
        sys.stdout.write(dumps(result))
    else:
        print(text_report(result))
        if args.json:
            Path(args.json).write_text(dumps(result))
    return EXIT_CODES[result["status"]]


def _emit(args, report: dict, text: str) -> None:
    if args.json == "-":
        print(json.dumps(report, indent=1, default=float))
        return
    print(text)
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1, default=float) + "\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m os_eval", description="OS Eval: the OS Optics Arena evaluator")
    parser.add_argument("--version", action="version", version=f"{EVALUATOR_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    e = sub.add_parser("evaluate", help="evaluate and score a Project or a submission manifest")
    e.add_argument("submission")
    e.add_argument("--challenge", default=str(DEFAULT_CHALLENGE))
    e.add_argument("--json", help="write the os-eval.result.v1 record here ('-': stdout instead of the breakdown)")
    m = sub.add_parser("measure", help="compute the physical metrics of a Project")
    m.add_argument("project")
    m.add_argument("--challenge", default=str(DEFAULT_CHALLENGE))
    m.add_argument("--json", help="write the JSON report here ('-': stdout instead of the table)")
    args = parser.parse_args(argv)
    if args.command == "measure":
        return _measure(args)
    if args.command == "evaluate":
        return _evaluate(args)
    return EXIT_USAGE
