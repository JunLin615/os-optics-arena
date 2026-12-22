# Stage A1 independent re-verification

A fresh independent auditor, with no development context, re-verified the two required fixes of
[Audit 1](a1-stage-audit.md) on `main` after PR #7. Its report is recorded below as it wrote it. Its non-blocking
notes are tracked in issue #6.

## Scope

- Repository: github.com/JunLin615/os-optics-arena. Audited commit: `main` at `97c2178c31939bcad826053fccb25f82b1db2e29` (PR #7, "Stage A1 audit fixes"). Its parent is `4cddae5`, the commit of Audit 1.
- The local clone at /home/claude/os-optics-arena did not have that commit, so I cloned it fresh from GitHub.
- Read in full: the PR #7 diff, `AGENTS.md`, `docs/reviews/a1-stage-audit.md`, the relevant parts of `docs/reviews/a1-stage-report.md`, `os_eval/tolerance.py`, the changed parts of `os_eval/engine.py`, `os_eval/evaluate.py`, `os_eval/scoring.py`, `os_eval/catalog.py`, `docs/osdes/engineering.md`, and the challenge `challenges/a1-dev-achromat/challenge.json`.
- I also read the pinned Engine's (os-optics 0.18.0) definitions of the error codes `OPTICAL_BODIES_OVERLAP` and `OPTICAL_BODIES_TOUCH`.
- Runtime: the Python 3.12.3 venv with the pinned stack (os-optics 0.18.0, os-optics-kit 0.9.0, os-optics-lens 0.3.0, numpy 2.5.5, scipy 1.18.1), Linux x86-64, 4 cores.
- The audit was read-only. I made no repository changes, pushes or GitHub comments, and launched no other agents.

## What I ran, with outcomes

| Command | Outcome |
| --- | --- |
| `python tools/check.py` | `Arena foundation OK. S1 is a draft.` Exit 0. |
| `python -m pytest -q` | **161 passed** in 593 s. Exit 0. |
| `python tools/reproduce_a1.py` | All four cases reproduced; exit 0; 6 min 53 s. Achromat `SCORED` 65.469. Singlet `SCORED` 39.432. Long-EFL `CONSTRAINT_FAILED`. Claimed `SCORED` 65.469, "claimed score: ignored (identical breakdown to the plain submission)". |
| `git diff --stat 4cddae5 HEAD -- fixtures challenges data` | Empty. The expected breakdowns, the challenge and the material table are unchanged, so the reproduction compares against the same expectations as Audit 1. |
| `python -m os_eval evaluate split005.json` (probe) | `SCORED`, total 22.986. Exit 0. |
| `python -m os_eval evaluate split015.json` (probe) | `SCORED`, total 22.861, the same total Audit 1 recorded before the fix. |
| Direct build probes (my own script, below) | Collisions give `BODIES_INTERFERE`. A real Engine refusal that is not a collision still gives `ENGINE_TRACE`. |
| GitHub CI on `97c2178` (push to main) | `completed success`. |

## Fix 1: tolerance builds whose bodies collide

**Probe design.** I checked `/tmp/a1-probes/split005.json` against the committed achromat fixture.
- It is the cemented N-BK7/F2 achromat split into two elements, with the same stop and radii:
  - L1: N-BK7, R 32.048 / −18.411, CT 4, at z = 2.
  - L2: F2, R −18.411 / −63.337, CT 2, at z = 6.05.
- L1's back vertex is at 6.00 and L2's front vertex at 6.05. Both facing surfaces have radius −18.411, so the air space is 0.05 mm axially across the whole aperture.
- The image plane and the envelope are shifted by the same 0.05 mm.
- It is the design the required fix names.

**End-to-end result (split005).**
- Status `SCORED`, total 22.986. Every hard constraint is `PASS`.
- `tolerance_yield` is `VALID` with value 0:
  - 0 of 32 builds passed; Wilson 95 % interval [0, 0.107]; seed 20270101;
  - `interfering: 12`;
  - the remaining 20 builds traced and failed on RMS, from 9.53 to 88.2 µm against the 9 µm criterion;
  - the nominal build traced at 12.58 µm.
- Each of the 12 interfering builds has `passed: false`, `reason: BUILD_INTERFERENCE` and an Engine message, for example: "OPTICAL_BODIES_OVERLAP … LENS member L1 and LENS member L2 overlap by 0.0328 mm …".
- 12/32 (37.5 %) is plausible. A gap error below −0.05 mm alone has a 25 % chance under the ±0.1 mm uniform draw. Decentre (±0.05 mm on R ≈ 18.4 mm surfaces, about 0.02 mm of axial rim shift per element) and the 3 arcmin tilts add to that.

**My own build probes (split005).** I applied a single gap error to L2, with all other errors zero, axis field only, and called `tolerance.evaluate_build` directly.

| L2 gap error (mm) | Result |
| --- | --- |
| 0, −0.04, −0.049 | Traces, passes (RMS 1.7 to 2.1 µm) |
| −0.0499999, −0.05 | `BODIES_INTERFERE` (`OPTICAL_BODIES_TOUCH`) |
| −0.051, −0.06, −0.1 | `BODIES_INTERFERE` (`OPTICAL_BODIES_OVERLAP`) |
| +1.5, +3.0 | `ENGINE_TRACE` (`MEMBER_OUTSIDE_ENVELOPE`), which maps to `BUILD_TRACE_FAILED` |

- The interference threshold falls exactly at the geometric 0.05 mm gap, within the Engine's 1e-6 mm contact tolerance. That is the correct geometric behaviour.
- A genuine Engine refusal that is not a collision still takes the `BUILD_TRACE_FAILED` path.

**Code.**
- `engine.trace_field` maps only `OPTICAL_BODIES_OVERLAP` and `OPTICAL_BODIES_TOUCH` (read from the exception's `problems`) to `BODIES_INTERFERE`.
- `_run_build` turns that code into a failed build only for perturbed builds (`index >= 0`). A nominal collision, and every other `EvalError`, still gives `BUILD_TRACE_FAILED`, which makes the yield `UNAVAILABLE`.
- The `interfering` count is added to the yield detail.
- The classification happens inside the worker, so nothing has to cross a process boundary.

**Unit tests (both pass in the suite).**
- `test_a_build_whose_bodies_collide_is_a_failed_build`: gap-only errors of ±0.2 mm on the nested-stop fixture push the lens into the stop plate. It asserts a `VALID` yield, builds labelled `BUILD_INTERFERENCE` that carry the `OPTICAL_BODIES` message, an `interfering` count equal to the labelled builds, and a yield no higher than 1 − interfering/6.
- `test_a_genuine_trace_failure_still_leaves_the_yield_unavailable`: an injected `ENGINE_TRACE` failure still gives `UNAVAILABLE` / `BUILD_TRACE_FAILED`.

**Documentation.** `docs/osdes/engineering.md` states the rule: colliding builds are failed builds counted under `interfering`, the stop plate included; any other build the Engine cannot trace leaves the yield `UNAVAILABLE`. The module docstring in `os_eval/tolerance.py` says the same.

**Verdict on Fix 1: closed.** Every element of the smallest passing test is met.

## Fix 2: the yield is labelled simulated

- `docs/osdes/engineering.md` now reads "A simulated yield from a parametric error model, not a measured production yield."
- The catalogue entry for `tolerance_yield` in `os_eval/catalog.py` now reads "Simulated yield (not measured production yield): share of seeded Monte Carlo builds that assemble and whose largest RMS spot after the focus compensator meets the criterion."
- No other repository document outside `docs/reviews/` calls it production yield. This agrees with CONSTITUTION.md line 23.

**Verdict on Fix 2: closed.**

## Regressions checked

**Optical physics, numerics and evaluation accuracy.**
- PR #7 leaves the perturbation model, the focus compensator, the RMS criterion, the Wilson interval, the nominal measurement and the cost and DFX models unchanged.
- The achromat and singlet breakdowns reproduce exactly (metrics within the challenge's relative tolerance of 1e-6), including yields of 27/32 and 0/32.
- The 0.15 mm split probe (split015) gives the same 22.861 as before the fix, with `interfering: 0`. Builds that do not collide are unaffected.

**Scoring and the new skip rule.**
- `evaluate.py` now skips the tolerance run when any constraint other than `tolerance_yield` is not `PASS`. Before, it skipped only on `FAIL`.
- `scoring.score` makes any non-`PASS` constraint `CONSTRAINT_FAILED` whatever the other metrics are. So the new skip cannot change a status, code or total; it only saves run time.
- Long-EFL still reproduces as `CONSTRAINT_FAILED`.

**Reproducibility.**
- The draws are still seeded per build (`default_rng([seed, k])`), and interference is a deterministic Engine verdict on the drawn document.
- The reproduction and the claimed-score test pass.

## New blocking findings

None.

## Non-blocking notes (follow-ups)

1. The stage report (`docs/reviews/a1-stage-report.md` line 53) still records "159 passed". Main now has 161 tests, the 2 new ones added by PR #7. Update it when the re-verification is recorded.
2. Only the two collision codes count as unassemblable builds. Two other Engine refusals that describe unbuildable geometry still fall to `BUILD_TRACE_FAILED` (yield `UNAVAILABLE`):
   - `SURFACES_INTERSECT`: the thickness error makes a lens's own surfaces cross. A1 cannot reach it: the edge-thickness constraint is at least 1 mm against a ±0.1 mm centre-thickness error, and the tolerance run now requires every other constraint to `PASS`.
   - `MEMBER_OUTSIDE_ENVELOPE`: stacked gap and thickness errors exceed the 1 mm envelope margin. A1 reaches it only when nearly every error is at its extreme, and the outcome errs to the safe side (unavailable, not mis-scored).

   Worth a note in issue #6 for challenges with looser tolerances or more elements.
3. `OPTICAL_BODIES_TOUCH` within the Engine's 1e-6 mm tolerance counts as interference (see the −0.0499999 mm probe). Physically that is contact at the design airspace. Counting it as a failed build is defensible; the documents could say so explicitly.
4. The genuine-failure unit test injects the failure by monkeypatching `evaluate_build` rather than using a real Engine refusal. My +1.5 mm envelope probe shows the real path (`MEMBER_OUTSIDE_ENVELOPE` → `ENGINE_TRACE` → `BUILD_TRACE_FAILED`) also behaves correctly. A committed test using a real refusal would be stronger, but it is optional.
5. The follow-ups Audit 1 deferred to issue #6 remain open there, as stated in `docs/reviews/a1-stage-audit.md`: the material-index convention, the compensator range, the seed and sample count, the absolute criterion, and the residual risks. Nothing in PR #7 changes them.

## Residual risks (unchanged from Audit 1)

- There is no diffraction-MTF reference independent of the Engine.
- Reproduction is shown on Linux x86-64 only.
- The runtime record lacks wheel digests and the git revision.
- DFX is the Kit's public screening profile only.
- Monte Carlo uncertainty on the total is about ±4 points at 32 builds.

STAGE VERDICT: PASS
