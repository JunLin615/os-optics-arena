# Arena roadmap

**Current stage A1. Continue with the first unfinished item.** The owner can request
an independent audit at the end of a stage ([AGENTS.md](AGENTS.md)). The first season is a
planning target. Opening it requires a separate launch decision.

## A1. Reproduce one engineering score

- Define a versioned challenge and result contract with one small, redistributable
  native lens fixture. Include units, hard bounds, metric validity, weights,
  total and input provenance. Test valid, invalid and out-of-scope results.
- Build the local OS Eval entry point using the pinned OS stack. Recompute
  physical quantities, ignore claimed scores and expose JSON and readable output.
- Implement weighted components for image quality, total length, cost, yield
  and DFX. Document assumptions. Test two feasible designs with distinct
  quality, a hard failure and a reproducible tolerance run.

Exit evidence: run one command on a clean checkout, reproduce the breakdown
within stated tolerances and show that a false self-reported score has no effect.

### A1 plan

The [architecture note](docs/architecture.md) describes the evaluator. A1 lands in three development PRs.

1. **Contracts and intake.** Hashed runtime lock, `os-eval.challenge.v1`, the OSDES development material table,
   Project intake with the five outcomes, lens geometry and the A1 fixtures. *Merged in #2.*
2. **Engine optics.** The evaluator's own trace document, entrance-pupil ray grids traced by the Engine, first-order
   quantities, RMS spot, distortion, relative illumination, chief-ray angle, lateral colour and the polychromatic
   diffraction MTF from the Engine's imaging analysis ([metric definitions](docs/osdes/metrics.md)), with an
   independent reference tracer in the tests and a `python -m os_eval measure` command. *Merged in #3.*
3. **OSDES scoring and exit evidence.** Cost index, seeded Monte Carlo tolerance yield with a focus compensator,
   Kit DFM screening, hard constraints, utilities and total, `os-eval.result.v1`, the `python -m os_eval` command,
   a claimed-score test and a one-command reproduction of the fixture breakdowns
   ([engineering models](docs/osdes/engineering.md), [scoring](docs/osdes/scoring.md)). *Merged in #5.*

The [stage report](docs/reviews/a1-stage-report.md) and the [independent stage audit](docs/reviews/a1-stage-audit.md)
are under `docs/reviews/`. The audit's two required fixes were closed in #7 and an independent
[re-verification](docs/reviews/a1-stage-reverification.md) passed, so **A1 is complete**.

### A1 decisions

- OS Eval computes ray metrics from real rays that the pinned Engine traces with its public
  `os_optics.local.trace_system_pupil`, and takes the diffraction MTF from the Engine's own imaging analysis.
  A geometric approximation of the MTF read up to 0.15 low on the achromat and was rejected.
- The Monte Carlo tolerance criterion uses the polychromatic RMS spot after a focus compensator. The Engine's
  imaging analysis takes tens of seconds per build, which a seeded multi-build yield cannot yet afford. The A1
  challenge uses commercial-grade errors; finer errors leave a slow f/5 lens with no measurable yield loss.
- The cost index is a ranking model with documented coefficients, not a quotation. The A1 cost anchors were set from
  the fixtures' computed costs so that the component separates them.
- A scored metric that is unavailable leaves the result `EVALUATION_FAILED` rather than scoring it as zero, and a
  constraint on an unavailable metric fails as not demonstrated.
- A1 accepts centred, uncoated, spherical or plane systems with one circular stop, as the A1 development challenge
  requires. Aspheres, coatings, decentred elements and configurations are reported as out of scope until a
  challenge needs them.
- The material table holds two catalogue glasses for A1. Densities and price indices are documented assumptions.

### Dependency gaps

Record each one here with a minimal reproducer, the affected capability and the local workaround. Gaps between the
pinned stack and the sibling repositories' `main` ([tracking sibling main](docs/architecture.md#tracking-sibling-main))
belong here too.

- **os-optics-kit 0.9.0 and main at `01c33b4c` require `cadquery-ocp-novtk`** (a platform-conditional `Requires-Dist`, not an extra, covering the CI platform Linux x86_64 among others). OS Eval
  uses the Kit's DFM screening, which imports no CAD code. Reproducer: `pip install --no-deps` the lock, then
  `pip check` names the missing package while every Kit module imports. Workaround: the runtime lock installs with
  `--no-deps` and omits it on purpose.

## A2. Rehearse a season

- Author and validate three lens briefs. Publish all rules, frozen fixtures,
  sample counts, dependencies and score precision. Record unsupported physics.
- Build local validation, safe PR intake and batch scoring. Test multi-track
  replacement, duplicate authors, deadlines, late pushes and delayed checks.
- Rehearse a synthetic season from PR snapshots through one leaderboard,
  prize tiers and verifiable rank denominators.

Exit evidence: an independent replay reproduces the same accepted entries,
scores and awards. Confirm a fresh agent can follow the published submission
instructions without a private integration.

## A3. Operate and archive the ladder

Open only after launch authorization. Run the first season, publish results,
archive an immutable evaluation bundle and document the replay procedure.
Release the Arena interface for Gym with fixed tasks, native Projects and
expected score records. Keep historical competitions reproducible.

Exit evidence: replay an archived ranked entry outside the live service and
verify every component and the total. This is the handoff to Gym.
