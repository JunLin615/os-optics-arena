# OS Eval architecture

OS Eval is the evaluator that Arena owns. It turns one native OS Optics Project and one versioned challenge into a
deterministic result. The same code runs locally and in the official batch, so an entrant sees the score the judge
will compute.

## Pipeline

1. **Challenge** ([os_eval/challenge.py](../os_eval/challenge.py)). `os-eval.challenge.v1` freezes the reference
   conditions, submission rules, sampling, hard constraints, weighted components with their utility anchors and the
   engineering model parameters. Unknown keys are refused. The SHA-256 of its canonical JSON identifies the recipe in
   every result.
2. **Intake** ([os_eval/intake.py](../os_eval/intake.py)). Reads the Project bytes (their SHA-256 is recorded),
   checks the form the A1 model covers and extracts the lens geometry
   ([os_eval/geometry.py](../os_eval/geometry.py)). Sources, targets, extra planes and the declared system aperture
   are ignored and reported, so the entrant cannot choose the measurement conditions. Every glass must be an exact
   entry of the OSDES material table ([os_eval/materials.py](../os_eval/materials.py)). Finally the pinned Engine must
   accept the Project.
3. **Optics** ([os_eval/engine.py](../os_eval/engine.py), [os_eval/optics.py](../os_eval/optics.py),
   [os_eval/imaging.py](../os_eval/imaging.py)). OS Eval builds its own Engine document from the checked lens, places
   its own field sources and traces a uniform entrance-pupil grid with the Engine's public `trace_system_pupil`. Ray
   metrics come from those rays and the diffraction MTF from the Engine's imaging analysis. The
   [metric definitions](osdes/metrics.md) give every formula.
4. **Engineering models** ([os_eval/cost.py](../os_eval/cost.py), [os_eval/tolerance.py](../os_eval/tolerance.py),
   [os_eval/dfx.py](../os_eval/dfx.py)). Cost index, seeded Monte Carlo tolerance yield with a focus compensator and
   the pinned Kit's DFM screening ([engineering models](osdes/engineering.md)).
5. **Scoring** ([os_eval/scoring.py](../os_eval/scoring.py), [os_eval/evaluate.py](../os_eval/evaluate.py)). Hard
   constraints, component utilities, the weighted total and the `os-eval.result.v1` record
   ([scoring and the result](osdes/scoring.md)). Claimed scores in a submission manifest are recorded and ignored.

## Outcomes

[os_eval/errors.py](../os_eval/errors.py) defines the five submission outcomes and the three metric states. An
invalid input, an input outside the evaluation model, a failed constraint and a numerical failure are always
distinguishable, and an unavailable metric is never replaced by another quantity.

## Separation from Gym

Metric calculation (`intake`, `geometry`, optics, engineering models) does not import scoring. Scoring reads only
metric records. A future Gym reward can reuse the metric layers with its own policy and without competition rules.

## Runtime

[requirements/runtime-py312-linux-x86_64.txt](../requirements/runtime-py312-linux-x86_64.txt) locks every runtime
wheel with its digest for CPython 3.12 on Linux x86_64. The three OS wheels agree with
[versions.lock.json](../versions.lock.json), which `tools/check.py` verifies. The Kit's declared CAD dependency is
deliberately not installed, because OS Eval never imports it (see the roadmap's dependency gaps).

### Tracking sibling main

Between joint releases, development also tracks the latest `main` of os-optics, os-optics-kit and os-optics-lens. CI's
`sibling-main` job runs `python tools/install_sibling_main.py`, which installs the third-party part of the hashed lock
and then each OS package from one resolved `main` commit (listed in the job summary), and repeats the foundation
check, the tests, the A1 reproduction and the fixture rebuild check on that stack. It runs on every push to `main`,
once a day, on manual runs, and on pull requests that change CI, the pinned stack or the installer ([CI](ci.md)). The hashed lock remains the baseline that the other jobs use, and the tool never edits it:
versions are locked against each other only at a joint release. A difference between the two tracks is an alignment
gap; record it in the roadmap's dependency gaps.

## Running it

```sh
python -m os_eval evaluate fixtures/a1/achromat/project.json --json result.json   # score one submission
python -m os_eval measure fixtures/a1/achromat/project.json                       # physical metrics only
python tools/reproduce_a1.py                                                      # the A1 exit evidence
```

Independent Engine runs (fields, tolerance builds) go to forked worker processes; `OSEVAL_WORKERS=1` runs them
inline. Results do not depend on the process count.
