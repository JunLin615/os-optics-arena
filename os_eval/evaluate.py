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
from urllib.parse import urlsplit, urlunsplit

from . import EVALUATOR_NAME, __version__
from .cost import cost_metrics
from .dfx import dfx_metrics
from .errors import EvalError, failed, invalid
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


def _public_url(url):
    """``url`` without any user name or token, so a result never carries credentials. ``None`` for a local path."""
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if not host or not parts.scheme or parts.scheme.split("+")[-1] == "file":
        return None
    if ":" in host:
        host = f"[{host}]"
    if port is not None:
        host = f"{host}:{port}"
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def _source(distribution) -> dict | None:
    """Where an installed distribution came from, beyond its version (PEP 610 ``direct_url.json``).

    ``None`` for an index or lock install, which its version (and the hashed lock) identifies. A Git install, as on the
    sibling-main development track, records its repository and the exact commit, since ``main`` keeps the version
    number of the last release. A local directory is only flagged: its path says nothing reproducible.
    """
    try:
        raw = distribution.read_text("direct_url.json")
        if raw is None:
            return None
        direct = json.loads(raw)
    except (OSError, ValueError):
        return {"kind": "unknown"}
    if not isinstance(direct, dict):
        return {"kind": "unknown"}
    vcs = direct.get("vcs_info")
    if isinstance(vcs, dict):
        return {"kind": "vcs", "vcs": vcs.get("vcs"), "url": _public_url(direct.get("url")),
                "commit": vcs.get("commit_id")}
    archive = direct.get("archive_info")
    if isinstance(archive, dict):
        hashes = archive.get("hashes") if isinstance(archive.get("hashes"), dict) else {}
        legacy = archive.get("hash")
        digest = hashes.get("sha256")
        if digest is None and isinstance(legacy, str) and legacy.startswith("sha256="):
            digest = legacy.removeprefix("sha256=")
        return {"kind": "archive", "sha256": digest if isinstance(digest, str) else None}
    if isinstance(direct.get("dir_info"), dict):
        editable = direct["dir_info"].get("editable", False)
        if isinstance(editable, bool):
            return {"kind": "local_directory", "editable": editable}
    return {"kind": "unknown"}


def _runtime() -> dict:
    versions, sources = {}, {}
    for name in _RUNTIME_PACKAGES:
        try:
            distribution = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            versions[name] = sources[name] = None
            continue
        versions[name] = distribution.version
        sources[name] = _source(distribution)
    return {"python": platform.python_version(), "packages": versions, "sources": sources}


def evaluate(submission_path, loaded) -> dict:
    """Evaluate one submission against a loaded challenge; return the ``os-eval.result.v1`` record."""
    challenge = loaded.challenge
    result = {
        "schema": RESULT_SCHEMA,
        "evaluator": {"name": EVALUATOR_NAME, "version": __version__},
        "challenge": {"challenge_id": challenge.challenge_id, "version": challenge.version, "sha256": loaded.sha256},
        "material_table": None, "runtime": None,
        "project_sha256": None, "status": None, "code": None, "total": None, "total_unrounded": None,
        "score_scale": challenge.score.scale, "components": [], "constraints": [], "metrics": {},
        "detail": {}, "claimed": {"received": None, "used": False}, "diagnostics": [],
    }
    try:
        result["runtime"] = _runtime()
        table = load_material_table(loaded.material_table_path)
        result["material_table"] = {"table_id": table.table_id, "version": table.version, "sha256": table.sha256}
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
        scored = score(measures, challenge)
        first = detail["first_order"]
        result.update(status=scored["status"], code=scored["code"], total=scored["total"],
                      total_unrounded=scored["total_unrounded"], components=scored["components"],
                      constraints=scored["constraints"], metrics={k: v.record() for k, v in sorted(measures.items())},
                      detail={"first_order": {"efl_mm": first.efl_mm, "entrance_pupil_z_mm": first.entrance_pupil_z_mm,
                                             "entrance_pupil_diameter_mm": first.entrance_pupil_diameter_mm},
                              "fields": detail["fields"], "imaging": detail["imaging"]})
        return result
    except EvalError as exc:
        error = exc
    except Exception as exc:
        error = failed("EVALUATOR_ERROR", f"Unexpected {type(exc).__name__} during evaluation")
    result.update(status=error.status, code=error.code)
    result["diagnostics"].append(error.diagnostic())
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
