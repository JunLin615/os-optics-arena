# OSDES metrics (development, A1)

Every metric a challenge may name is listed in [os_eval/catalog.py](../../os_eval/catalog.py). This page states how
OS Eval computes each one in the A1 evaluation model: centred, uncoated, spherical or plane lenses with one circular
stop and an object at infinity. Lengths are millimetres, the optical axis is design +Z, and wavelengths are vacuum
wavelengths.

## Reference conditions

The challenge fixes the environment (A1: 20 C, vacuum between the elements), the weighted spectral lines, the primary
wavelength and the weighted field angles in the design YZ plane. OS Eval builds its own Engine document from the
checked lens: the OSDES table's glass laws, the challenge environment, its own field sources and an unbounded image
plane at the submitted position ([os_eval/engine.py](../../os_eval/engine.py)). Nothing else from the submitted
Project reaches the Engine.

The A1 [material table](../../data/osdes/materials-dev.json) uses the N-BK7 and F2 Sellmeier coefficients in
the [Kit 0.9.0 prescription](https://github.com/JunLin615/os-optics-kit/blob/v0.9.0/cases/sonnar-telephoto-lens/project.json).
Neither states an `index_reference`. The [Engine 0.18.0 Project convention](https://github.com/JunLin615/os-optics/blob/v0.18.0/src/os_optics/_vendor/shared_contracts/optical_design/optical_model.py#L418-L438)
therefore evaluates them at vacuum wavelengths and takes the indices as absolute. Check the original catalogue's
measurement convention before a season adopts these values. A change to relative indices would require new evidence.

## First order

- `efl_mm`: the Engine's paraxial analysis of the lens at the primary wavelength, `-1 / C` of its ABCD matrix.
- `entrance_pupil_diameter_mm`: the paraxial image of the physical stop in object space, from the Engine's
  `FLOAT_BY_STOP` system-aperture analysis.
- `f_number`: `|EFL| / EPD`.

Both rest on the declared stop being the aperture stop. OS Eval checks it on the real axial beam
(`illumination.aperture_limits`). Along each of the 72 azimuths it bisects the axial pupil edge (see relative
illumination below) and takes the first failing ray, within the bisection tolerance of the edge (`MAX_RADIUS / 2^BISECTIONS`, 7e-7 pupil
radii). The stop limits the beam
there only when that ray met every lens surface in front of the stop and the stop plate then clipped it. Otherwise,
when a lens rim clips it first, or it reaches the stop around a lens outline, or it leaves the lens another way, the
lens works at a slower f-number than the declared stop gives, and the submission is refused (`INVALID_SUBMISSION`,
`STOP_NOT_LIMITING`, with the cause). A rim within the bisection tolerance of the stop's beam is not resolved; its
effect on the f-number is below 1e-6. A rim that cuts into the stop's beam by more than that, even by a micrometre of
rounding, is refused: the declared f-number would then be wrong, however slightly, so size clear apertures to the beam
rounded up. The check needs only the axial pupil, so it runs even when the image grid gives
no metrics; if the axial pupil cannot be bounded, `f_number` and `entrance_pupil_diameter_mm` are `UNAVAILABLE` with the
reason.

## Geometry

[os_eval/geometry.py](../../os_eval/geometry.py) states the conventions. Each glass piece is the solid of revolution
between its two surfaces out to the larger of their edge radii, as the Engine builds it. Volumes are integrated
exactly (Gauss-Legendre on each smooth interval) and tested against closed-form spherical caps and against the
Engine's own solid. `glass_mass_g` uses the OSDES table density. `total_track_mm` runs from the smallest axial position
of a glass vertex or the stop plane to the image plane.

Intake refuses a layout that would make these quantities or the ray order undefined (`INVALID_SUBMISSION`): a glass
piece with a non-positive centre or edge thickness, overlapping elements, an image plane inside the lens, a stop behind
the image, a stop plate less than 0.001 mm wider than its opening (`STOP_PLATE_HAS_NO_WIDTH`), a stop plane within 1e-6 mm of a surface
vertex (`STOP_ON_SURFACE_VERTEX`: the order in which light meets the stop and that surface would be undefined or below
the Engine's resolution) and glass that
crosses the stop plane within the stop plate's radius (`STOP_PLATE_CROSSES_GLASS`). Glass may surround the plate, as
with a stop in the cup of a concave surface (the `nested-stop` fixture). A prescription from another design tool with
its stop on the first vertex therefore needs the stop moved off the vertex (or the glass off the plate) before
submission. The crossing test uses the axial extrema of each spherical or flat face within the plate radius.
The sag is monotone up to the flat rim, so checking the axis and outer radius covers the entire piece.
A lens whose instance id starts with `OSEVAL` in any letter case is refused too (`RESERVED_INSTANCE_ID`).
Challenge authors must also leave the field id `LENS` free for the evaluator's `OSEVAL-LENS` component.

## Real-ray image metrics

For each field OS Eval traces a square grid of normalized entrance-pupil points, `sampling.pupil_grid` points across
the paraxial pupil diameter and extended to `sampling.pupil_overfill` times its radius, with the Engine's
`trace_system_pupil`, at every challenge wavelength. The evaluation sources sit on the lines through the entrance-pupil
centre. Each passing ray carries the challenge weight of its wavelength. An independent sequential tracer in the tests
reproduces the Engine's image points to 1e-9 mm.

Barrel model. A ray is image light only when its Engine path went through the stop opening and refracted at every lens
surface, in axial order. Light that passes around the stop plate or outside an element's outline reaches the image
plane in the Engine's open-air model, but a lens barrel would absorb it; OS Eval counts it apart as stray light
(`stray_rays` in each field record) and leaves it out of every metric. The Engine models no element edge wall either: a
ray that passes outside an element's outline and meets a later surface of it from outside ends with `MEDIUM_MISMATCH`.
OS Eval counts such a ray as blocked light only when its path shows it: among the required surfaces before the one where
it ended that it did not meet (in whatever order it met the others, as for light that meets the glass around a nested
stop first), it crossed the stop plane at or beyond the opening radius, or a lens surface's rim plane at or beyond its
element's outline radius. Any other ray that ends that way fails the evaluation (`EVALUATION_FAILED`). Compound members are ordered by their axial
position, so listing them in another order changes nothing.

"Chief ray" below means the ray through the centre of the paraxial entrance pupil. With pupil aberration (the rear-stop
fixture) it can miss the centre of the real stop slightly; the definitions use it as stated.

- `rms_spot_max_um`: the largest polychromatic RMS radius about the weighted centroid.
- `distortion_max_abs_pct`: `100 (h - k tan(theta)) / (k tan(theta))` with `h` the primary chief-ray height and `k` the
  axial chief ray's paraxial scale `dh/dM` on the same plane (so a defocused plane adds no distortion).
- `chief_ray_angle_max_deg`: the angle of the primary chief ray to the image-plane normal.
- `lateral_color_max_um`: the distance between the chief-ray image points of the shortest and longest wavelength.
- `relative_illumination_min`: for a uniform Lambertian object at infinity, etendue conservation gives the image
  irradiance as the integral of `|det B|^-1` over the passing pupil, with `B = d(u, v)/d(L, M)` the Jacobian from
  object-space direction cosines to the ray's image point (two extra primary traces displaced by 1e-4 in L and M). It
  includes vignetting, pupil aberration, distortion and the cos^4 factors.
  [os_eval/illumination.py](../../os_eval/illumination.py) integrates it in polar coordinates about the pupil centroid:
  the pupil edge by bisection along 72 azimuths, 4 Gauss-Legendre radii per azimuth. A square ray grid is not used
  because its sum moves with how the grid meets the pupil edge (by about 1 % at 17 points, and still 2.5e-4 at 801
  points, on the vignetted rear-stop fixture).

A field whose primary rays reaching the image fall below `sampling.min_ray_fraction` of the grid points inside the
paraxial pupil has its image metrics `UNAVAILABLE` (`INSUFFICIENT_RAYS`); so does a field with image light within 1.5
grid steps of the grid's outer radius (`PUPIL_BEYOND_GRID`: the real pupil may be larger than the grid). A blocked
chief ray makes the chief-ray metrics unavailable, distortion without the axial paraxial scale is unavailable
(`PARAXIAL_SCALE_UNAVAILABLE`), and a pupil the illumination quadrature cannot bound makes relative
illumination unavailable with its own reason. No other quantity stands in.

## Diffraction MTF

[os_eval/imaging.py](../../os_eval/imaging.py) takes the MTF from the Engine's own `IMAGING` analysis: per spectral
line, a ray grid over the launch disc, the Debye integral of the point spread function with each ray's solid angle and
optical path difference, the Engine's own sampling and window checks and a convergence check on twice the rays per
axis. OS Eval adds the lines' complex line-spread transforms on a common origin, so lateral colour and the sign of each
line's OTF count, and reports the modulus.

Engine 0.18 supplies a finite PSF map whose transform gives its line MTF.
On sibling versions with polychromatic analysis, the Engine can use pupil pairs
instead. Transforming the truncated map then differs from that line MTF.
OS Eval reads each fine-grid complex OTF on the Engine's shared frame by line
ID and independently combines it with the challenge weights and arrived ray
shares. Those curves already include displacement. Missing shared-frame
samples leave the field unavailable. The historical lock retains the map method.

- `mtf_weighted`: `sum_fields w_f sum_freq w_q (MTF_T + MTF_S) / 2`, normalized by the weight sums.
- `mtf_min`: the smallest polychromatic MTF over fields, both directions and all challenge frequencies.

The Engine's imaging launch disc covers the whole overfilled grid. The Engine follows one image-forming route per
source and wavelength, so light passing around the stop plate or an element outline does not enter its PSF: the tests
check that a shrunken stop plate leaves the MTF unchanged. The launch disc lies in the plane normal to the source beam,
so in pupil coordinates it reaches `1 / cos(theta)` further tangentially (0.14 % at 3 degrees, inside the overfill).

The PSF and MTF lie on the plane normal to the field's image-space axis (the Engine's convention). It differs from the
image plane by the cosine of the chief-ray angle (reported as `chief_ray_angle_max_deg`, which a rear stop can make
larger than the field angle): 0.9988 at the achromat's 2.8 degrees and 0.9965 at the rear-stop singlet's 4.8 degrees.
A challenge whose chief-ray angles reach about 10 degrees (1.5 %) would need the projection.

If a line's Engine MTF is not known or did not converge (`PSF_WINDOW_TOO_SMALL`, `PUPIL_UNDERSAMPLED`,
`NOT_CONVERGED`), OS Eval first retries with a doubled PSF window or ray grid (twice at most), then reports the
field's MTF unavailable with the Engine's reason.

A cheaper geometric-OTF-times-diffraction-limit model was tried first and rejected: on the achromat fixture it read up
to 0.15 below the Engine's diffraction MTF at 40 and 80 cycles/mm, where the wavefront error is near 0.2 wave.

## Sampling evidence

Ray metrics at the A1 sampling (`pupil_grid` 17, overfill 1.25), compared with a 49-point grid:

| Fixture | Metric | grid 17 | grid 49 |
| --- | --- | --- | --- |
| achromat | `rms_spot_max_um` | 7.528 | 7.540 |
| singlet | `rms_spot_max_um` | 23.27 | 23.46 |

Relative illumination against the independent tracer's polar integral with 2880 azimuths (the tests check these):

| Fixture | pupil edge | largest difference |
| --- | --- | --- |
| achromat, singlet, rear-stop | smooth | about 1e-6 (edge bisection) |
| rear-stop with 5.8 mm lens apertures (RI 0.852) | two apertures, with corners | 3e-5 |

The Engine's imaging analysis reports its own convergence for every MTF value it states.

## Cost of one nominal measurement

Per field, with the pinned Engine on one core: about 10 s of ray tracing (grid, illumination quadrature) and 4 to 10 s
of Engine imaging (a grid retry doubles it). Fields run in parallel processes (`os_eval/parallel.py`, `OSEVAL_WORKERS`,
default the CPU count), with results identical to a sequential run: on 4 cores the achromat takes about 28 s (67 s on
one core) and the singlet, whose 80 cycles/mm line needs the doubled grid, somewhat longer. A strongly blurred lens
needs the Engine's largest grid: the rear-stop singlet (45 um spot) took about 5.5 min on one core. Tolerance trials
therefore use ray metrics only ([engineering models](engineering.md)).
