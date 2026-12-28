# OSDES scoring and the result record (development, A1)

[os_eval/scoring.py](../../os_eval/scoring.py) reads only metric records. [os_eval/evaluate.py](../../os_eval/evaluate.py)
runs the whole pipeline and writes `os-eval.result.v1`.

## Constraints, utilities and total

- **Constraint.** `PASS` when the metric is `VALID` and within `[min, max]`. Both bounds are inclusive, and either may
  be absent. `FAIL` when the metric is `VALID` but outside the bounds. `NOT_DEMONSTRATED` when the metric is
  unavailable or was not evaluated. That also fails the constraint, because a design must demonstrate every
  requirement.
- **Utility.** `u = clamp((v - worst) / (best - worst), 0, 1)` for each component. It is linear between the
  challenge's anchors, and `best < worst` handles a metric to minimize.
- **Total.** `scale * sum w u / sum w`, rounded half to even to `score.decimals` places. The unrounded value is kept
  beside it.

## Outcome

| Status | When | Exit code |
| --- | --- | --- |
| `SCORED` | every constraint passes and every component metric is `VALID` | 0 |
| `CONSTRAINT_FAILED` | a constraint fails or is not demonstrated | 1 |
| `INVALID_SUBMISSION` | intake refused the input, or the manifest is malformed | 2 |
| `OUT_OF_SCOPE` | the Project uses a form the A1 model does not cover | 3 |
| `EVALUATION_FAILED` | the evaluator or the Engine failed, or a scored metric is unavailable (`SCORED_METRIC_UNAVAILABLE`) | 4 |

The tolerance Monte Carlo is skipped (`NOT_EVALUATED`, `SKIPPED_AFTER_CONSTRAINT_FAILURE`) once a hard constraint has
already failed, because the outcome cannot change.

## Submissions and claimed scores

A submission is a Project file, or an `os-eval.submission.v1` manifest:

```json
{"schema": "os-eval.submission.v1", "project": "project.json", "claimed": {"total": 100.0}}
```

The `project` path must stay inside the manifest's directory. `claimed` is whatever the entrant says about their
result. It is copied verbatim to `claimed.received` with `claimed.used = false`, and nothing else reads it.

## `os-eval.result.v1`

| Key | Content |
| --- | --- |
| `schema`, `evaluator`, `challenge` (id, version, canonical SHA-256), `material_table` (id, version, SHA-256), `runtime` (Python, package versions and `sources` by package) | provenance. A source is `null` for an index or hashed-lock install, `vcs` with the repository URL and exact commit for [sibling main](../architecture.md#tracking-sibling-main) (local and invalid URLs become `null`), `archive` with SHA-256 when supplied, `local_directory` with a boolean `editable` flag, or `unknown` for unrecognized metadata |
| `project_sha256` | SHA-256 of the Project bytes |
| `status`, `code`, `total`, `total_unrounded`, `score_scale` | the outcome |
| `components` | per component: metric, value, anchors, weight, utility and points (`contribution`) |
| `constraints` | per constraint: metric, bounds, value, state and outcome |
| `metrics` | every computed metric record: value, unit, state, reason and detail (cost breakdown, tolerance builds, DFX counts) |
| `detail` | first order, per-field records, imaging settings |
| `claimed`, `diagnostics` | as above; intake notes and the error that stopped an evaluation |

`python -m os_eval evaluate SUBMISSION [--json OUT]` prints a readable breakdown and can write the record. `--json -`
prints the record instead.

An unexpected evaluator exception returns `EVALUATION_FAILED` with code `EVALUATOR_ERROR` and no total.
The diagnostic identifies the exception type. Runtime or material table provenance is `null` if the failure
prevented its collection.

## Reproduction

`python tools/reproduce_a1.py` evaluates four cases and compares each breakdown with
[fixtures/a1/expected](../../fixtures/a1/expected):

- the achromat;
- the singlet;
- the hard-failing long-EFL lens;
- the achromat submitted through a manifest that claims a total of 100.

The status, code and digests must match exactly. The total must agree within `reproduction.total_abs`, and every
value within `reproduction.metric_rel`. The claimed case must equal the plain achromat.

The results:

| Case | Status | Total |
| --- | --- | --- |
| Achromat | `SCORED` | 65.469 |
| Singlet | `SCORED` | 39.432 |
| Long-EFL | `CONSTRAINT_FAILED` (focal length, f-number, track) | none |
| Claimed achromat | identical to the achromat | |

The run takes about 6.5 minutes on 4 cores.
