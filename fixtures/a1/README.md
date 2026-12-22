# A1 fixtures

Small native OS Optics Projects for the A1 development challenge
([challenge.json](../../challenges/a1-dev-achromat/challenge.json)). Each directory holds the designer's
`prescription.csv` and the `project.json` that the pinned Engine imports from it
(`python tools/build_fixtures.py`; `--check` verifies that the committed files are current).

| Fixture | Design | Role in the tests |
| --- | --- | --- |
| `achromat` | Cemented N-BK7 / F2 doublet, EFL 50 mm, f/5, front stop | Feasible, well corrected |
| `singlet` | N-BK7 singlet bent for least polychromatic spot | Feasible, lower image quality |
| `long-efl` | The achromat scaled to EFL 60 mm | Hard failure (focal length and track) |
| `nested-stop` | N-BK7 meniscus with the stop inside the cup of its concave front | Glass surrounding the stop plate |
| `rear-stop` | N-BK7 singlet with its stop 16.5 mm behind it, f/4.5 | Virtual entrance pupil behind the lens; vignetting and stray-light edits |

`claimed/` holds a copy of the achromat with an `os-eval.submission.v1` manifest that claims a false total of 100, and
`expected/` the breakdowns that `python tools/reproduce_a1.py` reproduces ([scoring](../../docs/osdes/scoring.md)).

The invalid and out-of-scope cases are edits of these Projects made inside the tests, so each one differs from a
valid fixture by exactly the property under test.

The designs were optimized for this repository with a numerical least-squares search on the polychromatic spot.
They are released under the repository's [MIT License](../../LICENSE). The glass dispersion laws are the SCHOTT
Sellmeier coefficients of the OSDES development material table
([materials-dev.json](../../data/osdes/materials-dev.json)).
