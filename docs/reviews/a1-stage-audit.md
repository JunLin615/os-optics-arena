# Stage A1 independent audit

This page records the independent stage-level audit of A1, as AGENTS.md requires at a stage boundary. The auditor was
a fresh agent with no context from the development work. It read the repository at `main` `4cddae5`, ran the test
suite and `tools/reproduce_a1.py` on the hashed lock, and probed the evaluator with designs of its own. It was
read-only and wrote no repository content. The maintainer condensed its report below; the required fixes are quoted
as the auditor wrote them.

## Audit 1: `main` at `4cddae5`

**Scope.** The A1 range `c3cfd24..4cddae5` (PRs #2 to #5), the roadmap exit criteria, the stage report, and the
scientific basis of each metric, model and score.

**Evidence the auditor checked.**
- The test suite and the reproduction passed on a clean install from the hashed lock, with the published breakdowns.
- The independent reference tracer, the barrel model, the aperture-stop check, the MTF combination and the claimed
  score test hold as the stage report states.
- Probes of its own: air-spaced variants of the achromat, perturbed nested-stop builds, and tolerance runs with
  forced errors.

**Verdict.** CHANGES_REQUIRED.

### Required fix 1 (blocking): tolerance builds whose bodies collide

When the drawn errors make two optical bodies overlap or touch, the Engine refuses the document
(`OPTICAL_BODIES_OVERLAP`, `OPTICAL_BODIES_TOUCH`). `_run_build` counted that as `BUILD_TRACE_FAILED`, so the yield
became `UNAVAILABLE` and the whole result `EVALUATION_FAILED`. Reproducers:
- the achromat split into two air-spaced elements 0.05 mm apart evaluated to `EVALUATION_FAILED`, while the same
  design 0.15 mm apart was `SCORED` (22.861);
- on the nested-stop fixture, an air-gap error of -0.05 mm on L1 drives the lens into the stop plate, and about 42 %
  of builds collided.

A tight but valid design was therefore refused instead of scored with a low yield.

> a build that cannot be assembled (bodies overlapping or touching, or a stop plate cutting into glass) counts as a
> failed build, with its own reason such as `BUILD_INTERFERENCE`... Genuine numerical Engine failures must still give
> BUILD_TRACE_FAILED.

> Smallest passing test. The 0.05 mm split doublet, or an equivalent committed fixture, evaluates to SCORED or
> CONSTRAINT_FAILED by its constraints and utilities. Its `tolerance_yield` is VALID, and the interfering builds are
> counted and labelled in the detail. A unit test shows that a forced-overlap build is a failed build, while a genuine
> trace failure still gives BUILD_TRACE_FAILED. engineering.md states the rule.

### Required fix 2: say that the yield is simulated

The constitution keeps simulated and measured production yield apart. engineering.md and the metric catalogue's
summary of `tolerance_yield` must say that the yield is simulated from a parametric error model.

### Follow-ups (non-blocking)

- Mark roadmap item 3 as merged in #5 and link the stage report and this audit.
- The `os_eval` package docstring names a `report` layer that does not exist.
- State the material-index convention (vacuum or air reference of the glass laws) in metrics.md.
- The ±0.2 mm focus compensator sits near the edge of the radius-error cliff of the achromat.
- A public seed can be fitted: use more samples or a secret seed for a scored season.
- An absolute RMS criterion partly counts nominal image quality a second time.
- The tolerance run still executed when a hard constraint was `NOT_DEMONSTRATED`.
- Issue #6 remains valid.

### Residual risks

- No diffraction-MTF reference independent of the Engine.
- Reproduction shown on one platform (Linux, x86-64).
- The runtime record lacks wheel digests and the git revision.
- DFX is the Kit's public screening profile only.
- Monte Carlo uncertainty of about ±4 points on the total at 32 builds.

## Resolution

Closed in the PR that adds this page:
- **Fix 1.** `engine.trace_field` raises `BODIES_INTERFERE` when the Engine's problems carry
  `OPTICAL_BODIES_OVERLAP` or `OPTICAL_BODIES_TOUCH`. A perturbed build that raises it is a failed build,
  `BUILD_INTERFERENCE`; the nominal build and every other Engine failure still give `BUILD_TRACE_FAILED`. The yield
  detail counts such builds under `interfering`. engineering.md states the rule.
  - The auditor's 0.05 mm split achromat now evaluates to `SCORED` 22.986 with a `VALID` yield of 0/32, of which 12
    builds are `BUILD_INTERFERENCE`.
  - `test_a_build_whose_bodies_collide_is_a_failed_build` runs gap-only errors of ±0.2 mm on the nested-stop
    fixture and checks a `VALID` yield with labelled interfering builds.
    `test_a_genuine_trace_failure_still_leaves_the_yield_unavailable` checks that an Engine trace failure still
    leaves the yield `UNAVAILABLE` (`BUILD_TRACE_FAILED`).
- **Fix 2.** engineering.md and the catalogue summary of `tolerance_yield` say that it is a simulated yield, not
  measured production yield.
- **Follow-ups done:** the roadmap item and links, the package docstring, and the tolerance run is now skipped when
  another hard constraint is not `PASS`.
- **Follow-ups deferred** to issue #6: the material-index convention, the compensator range, the seed and sample
  count, the absolute criterion, and the residual risks above.

A fresh independent auditor re-verified both fixes on `main` at `97c2178` and returned **STAGE VERDICT: PASS**. Its
report is recorded in [a1-stage-reverification.md](a1-stage-reverification.md).
