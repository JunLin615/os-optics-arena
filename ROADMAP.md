# Arena roadmap

**Current stage A1. Start with the first item.** Each numbered stage ends in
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
