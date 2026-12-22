"""Metric records: a value with its unit and state, or the reason it is unavailable."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .catalog import METRICS
from .errors import NOT_EVALUATED, UNAVAILABLE, VALID


@dataclass
class Measure:
    metric_id: str
    value: float | None
    state: str
    reason: str | None = None
    detail: dict = field(default_factory=dict)

    @property
    def unit(self) -> str:
        return METRICS[self.metric_id].unit

    def record(self, decimals: int | None = None) -> dict:
        value = self.value
        if value is not None and decimals is not None:
            value = round(value, decimals)
        out = {"value": value, "unit": self.unit, "state": self.state}
        if self.reason:
            out["reason"] = self.reason
        if self.detail:
            out["detail"] = self.detail
        return out


def valid(metric_id: str, value: float, **detail) -> Measure:
    value = float(value)
    if not math.isfinite(value):
        return Measure(metric_id, None, UNAVAILABLE, "NON_FINITE", detail)
    return Measure(metric_id, value, VALID, None, detail)


def unavailable(metric_id: str, reason: str, **detail) -> Measure:
    return Measure(metric_id, None, UNAVAILABLE, reason, detail)


def not_evaluated(metric_id: str, reason: str) -> Measure:
    return Measure(metric_id, None, NOT_EVALUATED, reason)
