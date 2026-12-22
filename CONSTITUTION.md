# Arena constitution

## Mission

Make OS Optics the way people and agents design, exchange and improve optical
systems. A successful competition leaves the community better native Projects,
more useful engineering measurements and a growing library of reproducible work.

## Product commitments

1. Build on OS Optics. Accept native Projects and evaluate them with OS Engine
   and Kit. Any design method is welcome. The official run decides the score.
2. Publish every ranked submission under the unmodified standard MIT License.
   Encourage forks, commercial reuse, derivative work and training. Require the
   original notices and reject added use restrictions.
3. Keep entry simple for a person or an agent. A GitHub PR is the entry. Give
   local tools the same evaluation rules as the official runner, with structured
   results and actionable diagnostics.
4. Measure engineering trade-offs. OSDES (OS Optics Design Evaluation Standard)
   assigns explicit weights to image quality, size including total length, cost,
   tolerance yield and design for manufacturing, assembly and testing (DFX).
   Publish units, limits, formulas and approximations. A defined cost index is
   enough. Distinguish simulated yield from measured production yield.
5. Keep tracks stable and vary briefs quarterly. Freeze the full evaluation
   recipe for each season. Improve rules between seasons and preserve old scores.
6. Arena owns OS Eval, OSDES, seasonal challenges, intake, scoring, rankings and
   awards. [Gym](https://github.com/JunLin615/os-optics-gym) consumes released
   Arena contracts after the ladder works. Keep training and model policy outside
   the competition judge.

## Independent upgrade cadence

[versions.lock.json](versions.lock.json) pins the development wheels and catalog
by version and digest. Lens is a source of starting designs. Agent and Harness
are optional clients and have no runtime role in judging. This baseline records
direct inputs only. Before official scoring, lock the full runtime including
transitive dependencies, platform, evaluator revision, materials, numerical
settings and sampling recipe in the season archive.

Review upstream releases monthly at most in normal development. An update is
optional. Use one dedicated upgrade PR with before/after fixture results, score
deltas and a rollback reference. Revert that PR to roll back development. A
new baseline never rewrites a frozen season. Weekly Engine or Kit releases
and fortnightly client releases must not trigger Arena upgrades. Track
upstream gaps here without making coordinated changes to the other repositories.
