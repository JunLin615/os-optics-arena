"""The full evaluation of one submission: ``os-eval.result.v1``.

``evaluate`` runs intake, the nominal optics, the cost index, the Kit's DFX screening and the tolerance Monte Carlo,
then scores the metrics. The tolerance Monte Carlo is the slowest stage; it is skipped (``NOT_EVALUATED``,
``SKIPPED_AFTER_CONSTRAINT_FAILURE``) when a hard constraint on another metric has already failed or is not
demonstrated, since the result is then ``CONSTRAINT_FAILED`` whatever the yield.

A submission may come as a bare Project file or as an ``os-eval.submission.v1`` manifest::

    {"schema": "os-eval.submission.v1", "project": "project.json", "claimed": {...}}

``project`` is relative to the manifest. ``claimed`` is whatever the entrant says about their own result (a total,
metric values). OS Eval copies it into the result under ``claimed.received`` with ``claimed.used = false`` and never
reads it otherwise: every number in the result is recomputed.
"""

from __future__ import annotations

import json
import platform
from importlib import metadata
from pathlib import Path

from . import EVALUATOR_NAME, __version__
from .cost import cost_metrics
from .dfx import dfx_metrics
from .errors import EvalError, invalid
from .intake import check_submission, parse_json_bytes, read_project
from .materials import load_material_table
from .measures import not_evaluated
from .scoring import constraint_records, score

RESULT_SCHEMA = "os-eval.result.v1"
SUBMISSION_SCHEMA = "os-eval.submission.v1"
MAX_MANIFEST_BYTES = 64 * 1024
_RUNTIME_PACKAGES = ("os-optics", "os-optics-kit", "os-optics-lens", "numpy", "pydantic")


def read_submission(path) -> tuple[Path, object]:
    """``(project path, claimed)`` from a Project file or a submission manifest."""
    path = Path(path)
    try:
        raw = path.read_bytes() if path.stat().st_size <= MAX_MANIFEST_BYTES else None
    except OSError:
        return path, None                       # intake reports the missing file
    if raw is None:
        return path, None
    try:
        doc = parse_json_bytes(raw)
    except Exception:
        return path, None
    if not isinstance(doc, dict) or doc.get("schema") != SUBMISSION_SCHEMA:
        return path, None
    if set(doc) - {"schema", "project", "claimed"} or not isinstance(doc.get("project"), str):
        raise invalid("MANIFEST_FORM", "a submission manifest has exactly schema, project and an optional claimed")
    project = (path.parent / doc["project"]).resolve()
    if path.parent.resolve() not in project.parents:
        raise invalid("MANIFEST_PROJECT_PATH", "the manifest's project must lie in the manifest's directory")
    return project, doc.get("claimed")


def _runtime() -> dict:
    versions = {}
    for name in _RUNTIME_PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return {"python": platform.python_version(), "packages": versions}


def evaluate(submission_path, loaded) -> dict:
    """Evaluate one submission against a loaded challenge; return the ``os-eval.result.v1`` record."""
    challenge = loaded.challenge
    table = load_material_table(loaded.material_table_path)
    result = {
        "schema": RESULT_SCHEMA,
        "evaluator": {"name": EVALUATOR_NAME, "version": __version__},
        "challenge": {"challenge_id": challenge.challenge_id, "version": challenge.version, "sha256": loaded.sha256},
        "material_table": {"table_id": table.table_id, "version": table.version, "sha256": table.sha256},
        "runtime": _runtime(),
        "project_sha256": None, "status": None, "code": None, "total": None, "total_unrounded": None,
        "score_scale": challenge.score.scale, "components": [], "constraints": [], "metrics": {},
        "detail": {}, "claimed": {"received": None, "used": False}, "diagnostics": [],
    }
    try:
        project_path, claimed = read_submission(submission_path)
        result["claimed"]["received"] = claimed
        document, digest = read_project(project_path)
        result["project_sha256"] = digest
        submission = check_submission(document, digest, challenge, table)
        result["diagnostics"] = list(submission.notes)
        from .measure import measure_nominal
        measures, detail = measure_nominal(submission, challenge, table)
        measures.update(cost_metrics(submission, table, challenge.cost_model))
        measures.update(dfx_metrics(submission.document, challenge.dfx))
        if any(r["outcome"] != "PASS" for r in constraint_records(measures, challenge)
               if r["metric"] != "tolerance_yield"):
            measures["tolerance_yield"] = not_evaluated("tolerance_yield", "SKIPPED_AFTER_CONSTRAINT_FAILURE")
        else:
            from .tolerance import tolerance_metrics
            measures.update(tolerance_metrics(submission, challenge, detail["first_order"]))
    except EvalError as exc:
        result.update(status=exc.status, code=exc.code)
        result["diagnostics"].append(exc.diagnostic())
        return result
    scored = score(measures, challenge)
    result.update(status=scored["status"], code=scored["code"], total=scored["total"],
                  total_unrounded=scored["total_unrounded"], components=scored["components"],
                  constraints=scored["constraints"])
    result["metrics"] = {k: v.record() for k, v in sorted(measures.items())}
    first = detail["first_order"]
    result["detail"] = {"first_order": {"efl_mm": first.efl_mm, "entrance_pupil_z_mm": first.entrance_pupil_z_mm,
                                        "entrance_pupil_diameter_mm": first.entrance_pupil_diameter_mm},
                        "fields": detail["fields"], "imaging": detail["imaging"]}
    return result


def _fmt(value, digits=6) -> str:
    return "-" if value is None else f"{value:.{digits}g}"


def text_report(result: dict) -> str:
    lines = [f"{result['evaluator']['name']} {result['evaluator']['version']}  challenge "
             f"{result['challenge']['challenge_id']} {result['challenge']['version']} ({result['challenge']['sha256'][:12]})",
             f"project sha256 {result['project_sha256']}"]
    head = f"status {result['status']}"
    if result["total"] is not None:
        head += f"  total {result['total']} / {result['score_scale']:g}"
    elif result["code"] and result["code"] != result["status"]:
        head += f"  ({result['code']})"
    lines.append(head)
    if result["components"]:
        lines.append("components")
        for c in result["components"]:
            if "utility" in c:
                lines.append(f"  {c['component_id']:14s} {c['metric']:22s} {_fmt(c['value']):>10s}  utility "
                             f"{c['utility']:.4f}  weight {c['weight']:g}  points {c['contribution']:.3f}")
            else:
                lines.append(f"  {c['component_id']:14s} {c['metric']:22s} {c['state']} {c.get('reason') or ''}")
    if result["constraints"]:
        lines.append("constraints")
        for c in result["constraints"]:
            bounds = f"[{_fmt(c['min'])}, {_fmt(c['max'])}]"
            lines.append(f"  {c['constraint_id']:18s} {c['metric']:26s} {_fmt(c['value']):>10s} {bounds:>16s}  "
                         f"{c['outcome']}{' ' + str(c.get('reason')) if c.get('reason') else ''}")
    for d in result["diagnostics"]:
        if d.get("severity") == "ERROR":
            lines.append(f"error {d['code']}: {d['message']}")
    if result["claimed"]["received"] is not None:
        lines.append("claimed values were received and ignored; every number above is recomputed")
    return "\n".join(lines)


def dumps(result: dict) -> str:
    return json.dumps(result, indent=1, sort_keys=True, default=float) + "\n"
