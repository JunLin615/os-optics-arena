# Stage A1 report: reproduce one engineering score

The implementing maintainer wrote this report at the A1 checkpoint. It sets out what A1 delivers and the evidence for
each part. The independent stage audit is recorded separately in [a1-stage-audit.md](a1-stage-audit.md).

## Scope

The audited range is `c3cfd24..4cddae5` on `main`. It contains the A1 development PRs and the review-policy update
made during the stage:

| PR | Content |
| --- | --- |
| #2 | Contracts and intake: hashed runtime lock, `os-eval.challenge.v1`, the OSDES development material table, intake with the five outcomes, lens geometry, the A1 fixtures. 3 isolated reviews. |
| #3 | Engine optics: the evaluator's own trace document, a barrel model for image light, the aperture-stop check, first order, RMS spot, distortion, chief-ray angle, lateral colour, relative illumination by polar etendue quadrature, polychromatic diffraction MTF from the Engine's imaging analysis, `python -m os_eval measure`. 10 isolated reviews. |
| #4 | Owner update to the review policy in AGENTS.md: blockers need demonstrated impact. |
| #5 | Engineering models and scoring: cost index, seeded Monte Carlo tolerance yield, Kit DFM screening, constraints, utilities and total, `os-eval.result.v1`, submission manifests with ignored claimed scores, `python -m os_eval evaluate`, `tools/reproduce_a1.py`, process-parallel Engine runs. 1 isolated review. |

## Roadmap items and exit evidence

1. **A versioned challenge and result contract with a small, redistributable native fixture.**
   - [challenges/a1-dev-achromat/challenge.json](../../challenges/a1-dev-achromat/challenge.json) is the
     `os-eval.challenge.v1` contract.
   - [scoring.md](../osdes/scoring.md) defines `os-eval.result.v1`. It covers units, hard bounds, metric validity,
     weights, total and input provenance: the challenge and material-table digests, the Project digest and the
     runtime versions.
   - Five MIT fixtures cover the cases ([fixtures/a1](../../fixtures/a1/README.md)).
   - The tests cover valid, invalid and out-of-scope submissions.
2. **A local OS Eval entry point on the pinned OS stack.**
   - `python -m os_eval evaluate` and `python -m os_eval measure` run on the hashed lock (os-optics 0.18.0,
     os-optics-kit 0.9.0).
   - They recompute every physical quantity from the Project, with JSON and readable output.
   - Claimed values in a manifest are recorded and never read.
3. **Weighted components for image quality, total length, cost, yield and DFX.**
   - The assumptions are documented in [metrics.md](../osdes/metrics.md) and [engineering.md](../osdes/engineering.md).
   - The test cases are two feasible designs of distinct quality, a hard failure and a reproducible tolerance run.

**Exit evidence.** One command on a clean checkout, `python tools/reproduce_a1.py`, reproduces the breakdowns within
the challenge's stated tolerances (total 0.01, metrics 1e-6 relative). It also shows that a false self-reported total
of 100 changes nothing:

| Case | Status | Total | Image quality (MTF) | Track (mm) | Cost (CU) | Yield | DFX |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Achromat | SCORED | 65.469 | 0.582 | 55.153 | 45.03 | 27/32 | 1.0 |
| Singlet | SCORED | 39.432 | 0.161 | 53.044 | 21.85 | 0/32 | 1.0 |
| Long-EFL | CONSTRAINT_FAILED (EFL, f-number, track) | none | 0.571 | 65.768 | 44.08 | not evaluated | 1.0 |
| Achromat with a claimed total of 100 | identical to the achromat | | | | | | |

## Verification on main

Run on a fresh clone of `main` at `4cddae5`, in a clean venv installed from the hashed lock on 4 cores:

- `python tools/check.py`: OK.
- `python -m pytest -q`: 159 passed in 537 s (161 after PR #7, which added the two audit-fix tests).
- `python tools/reproduce_a1.py`: exit 0 in 407 s, with every case reproduced:
  - achromat SCORED 65.469;
  - singlet SCORED 39.432;
  - long-EFL CONSTRAINT_FAILED;
  - the claimed case is identical to the plain achromat, and its claimed score was ignored.
- `git status` was clean after the runs.

GitHub Actions runs `foundation`, `evaluator` (the test suite) and `reproduce` on every PR and on `main`.

## Scientific basis

**Ray metrics.**
- They come from real rays that the pinned Engine traces through the evaluator's own document.
- An independent sequential tracer in the tests reproduces the Engine's image points to 1e-9 mm and the EFL to
  1e-10. It also reproduces relative illumination to 2e-6 on smooth pupils and to 1e-4 on a pupil cut by two
  apertures, and the entrance pupil of a rear stop. Its rays cover front, rear and nested stops.

**Diffraction MTF.**
- The MTF is the Engine's own Debye-integral imaging, with its convergence checks.
- OS Eval combines the spectral lines as complex line-spread transforms on a common origin.
- One line through that combination equals the Engine's MTF to 2e-6.
- A cheaper geometric approximation read up to 0.15 low and was rejected.

**Barrel model.**
- Light that passes around the stop plate or outside an element outline is stray light and never image light.
- A declared stop that does not limit the axial beam is refused, so a constrained f-number cannot come from a stop
  the light never reaches.
- Neither member order nor labels change any result.

**Tolerance yield.**
- The yield is simulated by a seeded Monte Carlo of a parametric error model. It is not measured production yield,
  as the constitution requires the two to be kept apart.
- Each build is traced by the Engine.
- The refocus solves the exact quadratic of the RMS spot in the image-plane shift.

**Cost index.** The cost index is a documented ranking model, not a quotation.

## Known limits

**Evaluation model.**
- A1 accepts centred, uncoated systems of spheres and planes with one circular stop and an object at infinity.
  Aspheres, coatings, decentred elements and configurations are reported as `OUT_OF_SCOPE`.

**Glass data.**
- The material table holds two catalogue glasses. Densities and price indices are documented development
  assumptions.

**Sampling and noise.**
- The tolerance criterion is geometric, because the Engine's diffraction MTF is too slow per build.
- One of 32 builds is worth 0.94 points of the total. The Wilson interval for the achromat is 0.68 to 0.93, so more
  builds are needed before a scored season.

**Runtime and platform.**
- One full evaluation takes about two minutes on 4 cores.
- Worker processes use `fork`, which works only on the Linux runtime lock.

**Dependency gap.**
- The Kit declares a CAD dependency that OS Eval never imports. It is recorded in the roadmap.

**Deferred follow-ups.**
- Non-blocking review findings are tracked in issue #6. None of them changes a supported A1 result.

## Handoff

- Last merged PR: #7 (`97c2178`), the stage-audit fixes.
- Next work, now that the stage audit has passed: stage A2, "Rehearse a season". That means three lens briefs, safe PR
  intake and batch scoring, and a synthetic season replay.
- Before any scored season:
  - freeze and version the challenge;
  - raise the tolerance sample count;
  - lock the full runtime in the season archive, as the constitution requires.
