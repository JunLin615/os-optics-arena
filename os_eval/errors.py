"""Outcome vocabulary shared by every layer.

A submission ends in exactly one status:

* ``SCORED``: every hard constraint holds and every scored metric is valid; the total is reported;
* ``CONSTRAINT_FAILED``: the Project was evaluated, at least one hard constraint failed; no total;
* ``INVALID_SUBMISSION``: the input is malformed or breaks a submission rule (unreadable JSON, a material whose
  dispersion differs from the OSDES table, a missing image plane);
* ``OUT_OF_SCOPE``: the input is a valid Project but uses physics or a form the challenge's evaluation model does not
  cover (a decentred element, an asphere in a spheres-only challenge, a mirror);
* ``EVALUATION_FAILED``: the evaluator or the Engine could not compute a required quantity (a trace error, an Engine
  issue that leaves light untraced). A metric that the design itself leaves undefined, such as an image metric of a
  lens that passes too few rays, is ``UNAVAILABLE`` with its reason instead, and the scoring stage decides its effect.

A metric has its own state: ``VALID`` (a number), ``UNAVAILABLE`` (cannot be defined for this design, with the
reason), or ``NOT_EVALUATED`` (skipped because an earlier stage stopped). An unavailable metric is never replaced by
another quantity.
"""

from __future__ import annotations

SCORED = "SCORED"
CONSTRAINT_FAILED = "CONSTRAINT_FAILED"
INVALID_SUBMISSION = "INVALID_SUBMISSION"
OUT_OF_SCOPE = "OUT_OF_SCOPE"
EVALUATION_FAILED = "EVALUATION_FAILED"
STATUSES = (SCORED, CONSTRAINT_FAILED, INVALID_SUBMISSION, OUT_OF_SCOPE, EVALUATION_FAILED)

VALID = "VALID"
UNAVAILABLE = "UNAVAILABLE"
NOT_EVALUATED = "NOT_EVALUATED"
METRIC_STATES = (VALID, UNAVAILABLE, NOT_EVALUATED)

#: Process exit codes of ``python -m os_eval evaluate``.
EXIT_CODES = {SCORED: 0, CONSTRAINT_FAILED: 1, INVALID_SUBMISSION: 2, OUT_OF_SCOPE: 3, EVALUATION_FAILED: 4}
EXIT_USAGE = 64


class EvalError(Exception):
    """A stop with a public status, a stable code and a message that names the offending input."""

    def __init__(self, status: str, code: str, message: str, location: str | None = None):
        if status not in STATUSES or status == SCORED:
            raise ValueError(f"not a failure status: {status}")
        super().__init__(f"{code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.location = location

    def __reduce__(self):
        # Rebuilt with its fields when it crosses a process boundary (``parallel``).
        return (EvalError, (self.status, self.code, self.message, self.location))

    def diagnostic(self) -> dict:
        record = {"severity": "ERROR", "code": self.code, "message": self.message}
        if self.location:
            record["location"] = self.location
        return record


def invalid(code: str, message: str, location: str | None = None) -> EvalError:
    return EvalError(INVALID_SUBMISSION, code, message, location)


def out_of_scope(code: str, message: str, location: str | None = None) -> EvalError:
    return EvalError(OUT_OF_SCOPE, code, message, location)


def failed(code: str, message: str, location: str | None = None) -> EvalError:
    return EvalError(EVALUATION_FAILED, code, message, location)
