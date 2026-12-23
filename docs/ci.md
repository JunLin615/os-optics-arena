# Continuous integration

One workflow, [`.github/workflows/ci.yml`](../.github/workflows/ci.yml), runs every check. A small planner,
[`tools/ci_plan.py`](../tools/ci_plan.py), decides which jobs a revision needs, and the `ci-gate` job judges the result.
The planner and gate have their own tests ([`tests/test_ci_plan.py`](../tests/test_ci_plan.py)), which the `plan` job
runs before it selects anything.

## Budgets

Targets for an ordinary pull request revision, not enforced limits (no check is shortened or weakened to meet them):

- feedback: 5 minutes median, 10 minutes at the 90th percentile;
- a documentation-only change: 2 minutes;
- runner time: a median of 10 runner-minutes per revision.

A revision that changes the evaluator, its data or the pinned stack runs the whole pinned suite and the whole A1
replay, and takes longer than these targets (see [measurements](#measurements)). Scientific coverage comes first: the
targets are met by not repeating work that a change cannot affect, never by dropping a check that can see it.

## Jobs

| job | what it checks | runs on |
|---|---|---|
| `plan` | the planner and gate tests, then the selection | always |
| `foundation` | `tools/check.py`: repository contracts, links, the lock's agreement | always |
| `evaluator` | `pytest` on the pinned stack: all tests (as two concurrent processes, `tests/test_measure.py` and the rest, which together collect every file once), or the selected test files | when selected |
| `reproduce` | `tools/reproduce_a1.py`: the A1 breakdowns and the claimed-score check, all cases or the selected ones | when selected |
| `sibling-main` | the same checks plus the fixture rebuild on the sibling repositories' latest `main` | push to `main`, daily, manual runs; pull requests only when selected |
| `ci-gate` | fails unless `plan` and `foundation` succeeded and every selected job succeeded | always |

Make `ci-gate` the required status check: it is the one job that always reports and that sees every other job.

## Selection

Only a `pull_request` is narrowed. A push to `main`, the daily schedule and a manual run (Actions, CI, Run workflow,
on any branch) select every job, `sibling-main` included, so every merged revision is checked in full on both tracks.

For a pull request the planner lists the paths that the merge commit changes against its base with
`git diff --no-renames`, so a rename contributes both its old and its new path and a deletion its old path. Each path
is matched against the rules below (first match wins) and the selection is their union. If the paths cannot be listed,
everything runs.

| changed path | selects |
|---|---|
| `.github/workflows/*`, `tools/ci_plan.py` | everything, `sibling-main` included |
| `versions.lock.json`, `requirements/*` | everything, `sibling-main` included |
| `tools/install_sibling_main.py`, `tests/test_install_sibling_main.py` | that test file and `sibling-main` |
| `os_eval/*`, `challenges/*`, `data/*`, `seasons/*`, `pytest.ini`, `tests/conftest.py`, `tests/reference_trace.py`, `.gitattributes` | every test and every replay case |
| `fixtures/a1/<case>/*` for a replay case | every test and that case (`achromat` and `claimed` always together) |
| any other `fixtures/a1/<name>/*` (a test-only fixture) | every test |
| `fixtures/a1/expected/<case>.json` | that replay case (with its partner) |
| `fixtures/a1/README.md` | `tests/test_fixtures.py` |
| `tools/reproduce_a1.py` | every replay case |
| `tools/build_fixtures.py` | `tests/test_fixtures.py`, `tests/test_measure.py` |
| `tests/test_<name>.py`, added or modified | that file |
| `tests/test_<name>.py`, deleted | every test |
| `tools/check.py`, `*.md`, `LICENSE`, `.gitignore` | nothing beyond `foundation` |
| anything else | every test and every replay case (fail-safe) |

So a change to scoring, measurement, tolerance, cost, DFX, challenge or material data always runs the full pinned
suite and the full replay. A documentation change runs `plan`, `foundation` and `ci-gate` only. A new kind of file
falls back to the full run; give it a rule here and in the planner when it is understood
(`test_every_tracked_file_has_a_deliberate_rule` keeps the tracked files covered).

## Sibling main

The `sibling-main` job installs the latest `main` of os-optics, os-optics-kit and os-optics-lens
([tracking sibling main](architecture.md#tracking-sibling-main)) and repeats the foundation check, the tests, the
replay and the fixture rebuild check. It takes about 25 minutes, most of it the same tests and replay as the pinned
jobs, and what it can find is drift on the sibling repositories' `main`, which an Arena pull request does not cause.
It therefore runs on every push to `main`, once a day and on manual runs, and on a pull request only when the pull
request changes the CI definition, the pinned stack or the sibling-main installer. To check a pull request against
sibling `main` before merging, start the workflow manually on its branch.

A `sibling-main` failure on `main` or in the daily run is an alignment gap: record it in the roadmap's dependency gaps
or an issue and fix it in its own pull request ([contributing](../CONTRIBUTING.md)).

## Measurements

Job durations measured on GitHub-hosted `ubuntu-24.04` runners (4 vCPUs), December 2026. Before this selection every
revision ran all four jobs on the left (seven runs on pull requests and `main`, 51318842606 to 51333777467):

| job | before, every revision | now, full selection (run 51419371307) |
|---|---|---|
| `plan` + `foundation` + `ci-gate` | 0.1 min (`foundation` only) | 0.4 min |
| `evaluator` | 6.5 to 12.8 min | 6.2 min (two concurrent processes, 3.3 cores busy) |
| `reproduce` | 6.1 to 10.8 min | 7.7 min (about 3.5 cores busy) |
| `sibling-main` | 14.1 to 24.7 min | only on `main`, daily, manual and CI or stack changes |

So a revision that changes the evaluator or its inputs now costs about 14 runner-minutes and about 8 minutes of wall
time (`reproduce` is the longest job), against a median of about 39 runner-minutes and 25 minutes before. Both pinned jobs keep the
runner's cores busy, so their roughly 45 CPU-minutes are an 11 runner-minute floor that only less physics work could
lower; this selection does not lower it. A documentation-only revision runs `plan`, `foundation` and `ci-gate`, about
0.4 runner-minutes and under a minute of wall time; a test-only revision adds one `evaluator` job of about half a
minute plus that file's tests.
