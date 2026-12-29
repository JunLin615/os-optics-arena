"""DFX screening with os-optics-kit (``dfx_score``, ``dfx_fail_count``).

OS Eval runs the pinned Kit's own screening, ``python -m os_optics_kit dfx check PROJECT --family dfm --profile
public-screening``, on the submitted Project, and reads the ``outcome`` of each row of its ``dfx.json`` report (the
Kit maps outcomes to statuses itself: ADVISORY to WARNING, MANUAL_REVIEW to UNKNOWN):

* ``dfx_fail_count``: rows with outcome ``FAIL``;
* ``dfx_score = (PASS + 0.5 ADVISORY + 0.5 MANUAL_REVIEW) / (PASS + ADVISORY + MANUAL_REVIEW + FAIL)``: the share of
  applicable rules met, a rule that is only advisory or needs a manual review counting half. ``NOT_APPLICABLE`` rows
  do not count.

A row the Kit could not evaluate (``NOT_EVALUATED``) leaves both metrics ``UNAVAILABLE`` (``DFX_RULE_NOT_EVALUATED``):
OS Eval does not guess its outcome. The Kit's report says itself that its limits are public-data screening
assumptions, not supplier approval.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from .errors import failed
from .measures import unavailable, valid

_CREDIT = {"PASS": 1.0, "ADVISORY": 0.5, "MANUAL_REVIEW": 0.5, "FAIL": 0.0}
TIMEOUT_S = 300

# A1 takes a Project alone. These later Kit rules require a saved ray run or a mount.
# Keep the exclusion independent of outcome, and surface the evidence outside the score.
_SUPPLEMENTAL = {"FAB.AOI.MAX", "FAB.AOI.RANGE", "FAB.CA.MOUNT.MIN"}


def kit_report(document: dict, model) -> dict:
    """Run the Kit's DFX check on ``document``; return its ``dfx.json``."""
    with tempfile.TemporaryDirectory(prefix="oseval-dfx-") as tmp:
        project = Path(tmp) / "project.json"
        project.write_text(json.dumps(document, sort_keys=True), encoding="utf-8")
        families = ",".join(f.lower() for f in model.families)
        command = [sys.executable, "-m", "os_optics_kit", "dfx", "check", str(project), "--family", families,
                   "--profile", model.profile, "--out", str(Path(tmp) / "dfx"), "--fail-on", "none"]
        try:
            run = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=tmp)
        except subprocess.TimeoutExpired:
            raise failed("DFX_TIMEOUT", f"the Kit's DFX check took longer than {TIMEOUT_S} s") from None
        report = Path(tmp) / "dfx" / "dfx.json"
        if run.returncode != 0 or not report.is_file():
            tail = (run.stderr or run.stdout).strip().splitlines()[-1:] or ["no output"]
            raise failed("DFX_CHECK_FAILED", f"the Kit's DFX check exited with {run.returncode}: {tail[0]}")
        return json.loads(report.read_text(encoding="utf-8"))


def dfx_metrics(document: dict, model) -> dict:
    report = kit_report(document, model)
    rows = [r for r in report.get("rows", []) if r.get("family") in model.families]
    supplemental = [r for r in rows if r.get("rule_id") in _SUPPLEMENTAL]
    rows = [r for r in rows if r.get("rule_id") not in _SUPPLEMENTAL]
    counts = Counter(r.get("outcome") for r in rows)
    detail = {"profile": report.get("profile"), "counts": dict(sorted(counts.items())),
              "failed_rules": sorted({f'{r.get("rule_id")} ({r["subject"]["id"]})' for r in rows
                                      if r.get("outcome") == "FAIL"}),
              "advisory_rules": sorted({f'{r.get("rule_id")} ({r["subject"]["id"]})' for r in rows
                                        if r.get("outcome") == "ADVISORY"})}
    if supplemental:
        detail["supplemental_rules"] = [
            {key: r.get(key) for key in ("rule_id", "subject", "outcome", "reason")} for r in supplemental
        ]
    unknown = set(counts) - set(_CREDIT) - {"NOT_APPLICABLE", "NOT_EVALUATED"}
    if unknown:
        raise failed("DFX_OUTCOME_UNKNOWN", f"the Kit reported outcomes OS Eval does not know: {sorted(unknown)}")
    if counts.get("NOT_EVALUATED"):
        reason = "DFX_RULE_NOT_EVALUATED"
        return {"dfx_score": unavailable("dfx_score", reason, **detail),
                "dfx_fail_count": unavailable("dfx_fail_count", reason, **detail)}
    applicable = sum(counts.get(s, 0) for s in _CREDIT)
    if applicable == 0:
        reason = "NO_APPLICABLE_DFX_RULE"
        return {"dfx_score": unavailable("dfx_score", reason, **detail),
                "dfx_fail_count": valid("dfx_fail_count", 0, **detail)}
    score = sum(_CREDIT[s] * counts.get(s, 0) for s in _CREDIT) / applicable
    return {"dfx_score": valid("dfx_score", score, **detail),
            "dfx_fail_count": valid("dfx_fail_count", counts.get("FAIL", 0), **detail)}
