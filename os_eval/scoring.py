"""OSDES scoring: hard constraints, component utilities and the weighted total.

Scoring reads only metric records (``Measure``); it computes no physics.

* Constraint. ``PASS`` when the metric is ``VALID`` and ``min <= value <= max`` (bounds inclusive, either may be
  absent); ``FAIL`` when it is ``VALID`` and outside; ``NOT_DEMONSTRATED`` when the metric is ``UNAVAILABLE`` or
  ``NOT_EVALUATED``. A design must demonstrate every constraint, so the last also fails it.
* Utility of a component with anchors ``worst`` and ``best``: ``u = clamp((v - worst) / (best - worst), 0, 1)``.
  It is linear between the anchors and works for either direction (``best < worst`` for a metric to minimize).
* Total = ``scale * sum_c w_c u_c / sum_c w_c``, rounded half to even to ``decimals`` places (Python ``round``);
  the unrounded total is kept beside it.

Outcome. Any constraint that is not ``PASS`` makes the result ``CONSTRAINT_FAILED`` (no total). Otherwise, a component
whose metric is not ``VALID`` makes it ``EVALUATION_FAILED`` (``SCORED_METRIC_UNAVAILABLE``): OS Eval does not score a
design on a quantity it could not establish. Otherwise the result is ``SCORED``.
"""

from __future__ import annotations

from .errors import CONSTRAINT_FAILED, EVALUATION_FAILED, SCORED, VALID


def constraint_records(measures: dict, challenge) -> list:
    out = []
    for c in challenge.constraints:
        m = measures.get(c.metric)
        record = {"constraint_id": c.constraint_id, "metric": c.metric, "min": c.min, "max": c.max,
                  "value": None if m is None else m.value, "state": "NOT_EVALUATED" if m is None else m.state}
        if m is None or m.state != VALID:
            record["outcome"] = "NOT_DEMONSTRATED"
            record["reason"] = "NOT_COMPUTED" if m is None else m.reason
        else:
            ok = (c.min is None or m.value >= c.min) and (c.max is None or m.value <= c.max)
            record["outcome"] = "PASS" if ok else "FAIL"
        out.append(record)
    return out


def utility(value: float, worst: float, best: float) -> float:
    return min(1.0, max(0.0, (value - worst) / (best - worst)))


def component_records(measures: dict, challenge) -> list:
    total_w = sum(c.weight for c in challenge.components)
    out = []
    for c in challenge.components:
        m = measures.get(c.metric)
        record = {"component_id": c.component_id, "metric": c.metric, "weight": c.weight, "worst": c.worst,
                  "best": c.best, "value": None if m is None else m.value,
                  "state": "NOT_EVALUATED" if m is None else m.state}
        if m is not None and m.state == VALID:
            u = utility(m.value, c.worst, c.best)
            record["utility"] = u
            record["contribution"] = challenge.score.scale * c.weight * u / total_w
        else:
            record["reason"] = "NOT_COMPUTED" if m is None else m.reason
        out.append(record)
    return out


def score(measures: dict, challenge) -> dict:
    """``{status, code, total, total_unrounded, constraints, components}``."""
    constraints = constraint_records(measures, challenge)
    components = component_records(measures, challenge)
    out = {"constraints": constraints, "components": components, "total": None, "total_unrounded": None, "code": None}
    if any(r["outcome"] != "PASS" for r in constraints):
        out["status"] = CONSTRAINT_FAILED
        out["code"] = "CONSTRAINT_FAILED"
    elif any(r["state"] != VALID for r in components):
        out["status"] = EVALUATION_FAILED
        out["code"] = "SCORED_METRIC_UNAVAILABLE"
    else:
        total = sum(r["contribution"] for r in components)
        out["status"] = SCORED
        out["total_unrounded"] = total
        out["total"] = round(total, challenge.score.decimals)
    return out
