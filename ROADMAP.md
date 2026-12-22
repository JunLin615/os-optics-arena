# Arena roadmap

**Current stage A1. Continue with the first unfinished item.** Each numbered stage ends in
an independent audit under [AGENTS.md](AGENTS.md). The first season is a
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
   independent reference tracer in the tests and a `python -m os_eval measure` command. *In review.*
3. **OSDES scoring and exit evidence.** Cost index, seeded Monte Carlo tolerance yield with a focus compensator,
   Kit DFM screening, hard constraints, utilities and total, `os-eval.result.v1`, the `python -m os_eval` command,
   a claimed-score test and a one-command reproduction of the fixture breakdowns.

The stage report and the independent stage audit follow under `docs/reviews/`.

### A1 decisions

- OS Eval computes ray metrics from real rays that the pinned Engine traces with its public
  `os_optics.local.trace_system_pupil`, and takes the diffraction MTF from the Engine's own imaging analysis.
  A geometric approximation of the MTF read up to 0.15 low on the achromat and was rejected.
- The Monte Carlo tolerance criterion uses the polychromatic RMS spot after a focus compensator. The Engine's
  imaging analysis takes tens of seconds per build, which a seeded multi-build yield cannot yet afford.
- A1 accepts centred, uncoated, spherical or plane systems with one circular stop, as the A1 development challenge
  requires. Aspheres, coatings, decentred elements and configurations are reported as out of scope until a
  challenge needs them.
- The material table holds two catalogue glasses for A1. Densities and price indices are documented assumptions.

### Dependency gaps

Record each one here with a minimal reproducer, the affected capability and the local workaround.

- **os-optics-kit 0.9.0 requires `cadquery-ocp-novtk` on Linux x86_64** (a `Requires-Dist`, not an extra). OS Eval
  uses the Kit's DFM screening, which imports no CAD code. Reproducer: `pip install --no-deps` the lock, then
  `pip check` names the missing package while every Kit module imports. Workaround: the runtime lock installs with
  `--no-deps` and omits it on purpose.
- **The Engine's `IMAGING` analysis has no barrel model** (os-optics 0.18.0). It takes every ray that reaches the
  image plane, including light that passes around the stop plate or outside an element's outline. Reproducer: the
  achromat fixture with the stop's `edge_radius_mm` set to 5.3 lets light around the plate; `trace_system_pupil` shows
  those rays with no `aperture_stop` event in their lineage. Workaround: OS Eval checks lineage in its own trace and
  limits the imaging launch disc to the image-forming pupil, or reports the MTF `UNAVAILABLE`
  (`LIGHT_BYPASSES_LENS`) when no gap separates the two ([metrics.md](docs/osdes/metrics.md#diffraction-mtf)).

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
