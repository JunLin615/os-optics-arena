# OSDES engineering models (development, A1)

The engineering metrics of the [catalog](../../os_eval/catalog.py) beside the optics: the cost index, the tolerance
yield and the DFX screening. Each module's docstring holds the full definition; this page states the model, its
assumptions and the A1 evidence. Every coefficient is part of the challenge (`cost_model`, `tolerance`, `dfx`), so a
season freezes it with the challenge digest.

## Cost index (`cost_index`, CU)

[os_eval/cost.py](../../os_eval/cost.py). A ranking model of what drives the price of a small conventional lens, not a
quotation:

```
cost = sum over glass pieces of blank_mass_g * glass_cost_per_g * price_index
     + sum over polished faces of surface_base * shape * (D / D_ref)^exponent * (1 + k * s^2)
     + cemented interfaces * cemented_interface
     + elements * (element_centering + mechanical_group_assembly)
```

- The blank is the cylinder a piece is ground from: outline diameter plus the allowance, axial extent (both sag
  ends over the outline) plus the allowance. Its mass uses the OSDES table density, and its price the table's
  `price_index` (N-BK7 = 1). Both are documented development assumptions in the
  [material table](../../data/osdes/materials-dev.json).
- Every glass piece has two polished faces, so a cemented interface is two faces plus one cementing step.
- `D` is the face's clear diameter. `shape` is `surface_plane_factor` for a plane and 1 for a sphere.
- `s = clear_radius / |R|` is the sine of the rim slope: 0 for a plane and 1 for a hemisphere.
- An element (one `SURFACE_SEQUENCE` member) is centred and mounted once.

On the A1 challenge, the achromat costs 45.03 CU:

| Part | CU |
| --- | --- |
| Glass | 4.10 |
| Four faces | 21.92 |
| Cementing | 8 |
| Centring | 5 |
| Assembly | 6 |

The singlet costs 21.85 CU. The challenge's cost anchors (worst 60, best 20 CU) were set from these values, so that
cost separates the designs.

## Tolerance yield (`tolerance_yield`)

[os_eval/tolerance.py](../../os_eval/tolerance.py). A simulated yield from a parametric error model, not a measured
production yield. It is a seeded Monte Carlo of `samples` builds. Each build draws
uniform errors on these quantities:

- every curved radius (relative);
- every centre thickness;
- every axial gap between consecutive members, stacked up through the barrel, with the first member and the image
  plane fixed;
- every element's decentre in x and y;
- every element's tilt about x and y.

Build `k` draws from `numpy.random.default_rng([seed, k])`, so the result does not depend on the number of
processes (`OSEVAL_WORKERS`). Members are visited in axial order. Each preceding air gap is drawn first,
then the element radii, glass thicknesses, decentre and tilt. A1 excludes air spaces inside an element.
The gaps have no seating floor. The barrel check uses the shifted stop and the perturbed rim centres and
normals. At both nominal and compensated focus each arriving ray carries the weight of its spectral line.

Each build is traced by the Engine with the same barrel model as the nominal measurement. Every off-axis field is
traced at four azimuths, because decentre and tilt break the symmetry. A single image-plane shift within
`focus_compensator_mm` minimizes the largest polychromatic RMS spot over the fields. It is solved by golden section
on the exact quadratic `RMS^2(dz) = a + 2 b dz + c dz^2`, and a test checks that quadratic against a moved image
plane. A build passes when that RMS is at most `criterion_max_um` and every field passes at least
`sampling.min_ray_fraction` of its pupil. The yield is the passing share. The detail reports the Wilson 95 %
interval, the nominal build and every build.

The criterion is geometric because the Engine's diffraction MTF takes tens of seconds per build (see the roadmap
decisions). A build that cannot be assembled is a failed build with reason `BUILD_INTERFERENCE`: the drawn
errors make two optical bodies overlap or touch, which the Engine reports as `OPTICAL_BODIES_OVERLAP` or
`OPTICAL_BODIES_TOUCH` (including contact within the Engine's 1e-6 mm tolerance and a lens pushed into the stop
plate). Intersecting surfaces (`SURFACES_INTERSECT`) and a member outside the expanded build envelope
(`MEMBER_OUTSIDE_ENVELOPE`) count the same way. These builds count against yield and appear under `interfering`. Any other
build the Engine cannot trace leaves the yield `UNAVAILABLE` (`BUILD_TRACE_FAILED`), never a failed build, because a
numerical failure says nothing about the design.

The A1 challenge uses commercial-grade errors, each a half width:

| Error | Half width |
| --- | --- |
| Radius | 0.5 % |
| Centre thickness | 0.1 mm |
| Air gap | 0.1 mm |
| Decentre | 0.05 mm |
| Tilt | 3 arcmin |

It also sets a ±0.2 mm focus compensator, a 9 µm criterion, 32 builds and an 11-point pupil grid. Results:

- **Achromat.** Nominal 7.37 µm at the 11-point grid, which is 2 % below the 17-point nominal measurement. Yield
  27/32 = 0.844, Wilson interval 0.68 to 0.93.
- **Singlet.** Nominal 23.6 µm, yield 0.

Checks with deliberately large errors on the achromat (8 builds each):
- a 0.5 mm gap error with no compensator gives RMS spots from 9.8 to 45.6 µm;
- a 30 arcmin tilt raises them to 7.7 to 8.9 µm.

On 4 cores the Monte Carlo takes about 90 s.

## DFX screening (`dfx_score`, `dfx_fail_count`)

[os_eval/dfx.py](../../os_eval/dfx.py) runs the pinned Kit's own screening on the submitted Project:

```
python -m os_optics_kit dfx check PROJECT --family dfm --profile public-screening
```

It reads each row's `outcome`:

- `dfx_fail_count` counts the `FAIL` rows.
- `dfx_score = (PASS + 0.5 ADVISORY + 0.5 MANUAL_REVIEW) / (PASS + ADVISORY + MANUAL_REVIEW + FAIL)`.
- `NOT_APPLICABLE` rows do not count.
- A `NOT_EVALUATED` row leaves both metrics `UNAVAILABLE`.

The Kit's profile states that its limits are public-data screening assumptions, not supplier approval. Results on
the fixtures:

| Fixture | `dfx_score` | Why |
| --- | --- | --- |
| Achromat | 1 | 16 rules pass |
| Singlet | 1 | |
| Rear-stop singlet | 0.75 | 4 advisories: clear apertures 0.6 mm from the edge |
| Nested-stop meniscus | 0.9375 | |

### A1 Project-only DFM scope on sibling main

A1 takes no saved ray run or mount declaration. Kit added three evidence-dependent
rules after the reference version. OS Eval reports `FAB.AOI.MAX`, `FAB.AOI.RANGE`
and `FAB.CA.MOUNT.MIN` separately in `supplemental_rules` with the subject,
outcome and reason. These rules never enter either score or failure count, even
when evaluated. Missing evidence earns no pass or failure. Any unevaluated rule
inside the scored set still makes both metrics unavailable. A later challenge
that scores these checks will need to specify its ray run and mount inputs.
