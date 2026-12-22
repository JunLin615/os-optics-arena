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

## First order

- `efl_mm`: the Engine's paraxial analysis of the lens at the primary wavelength, `-1 / C` of its ABCD matrix.
- `entrance_pupil_diameter_mm`: the paraxial image of the physical stop in object space, from the Engine's
  `FLOAT_BY_STOP` system-aperture analysis.
- `f_number`: `|EFL| / EPD`.

## Geometry

[os_eval/geometry.py](../../os_eval/geometry.py) states the conventions. Each glass piece is the solid of revolution
between its two surfaces out to the larger of their edge radii, as the Engine builds it. Volumes are integrated
exactly (Gauss-Legendre on each smooth interval) and tested against closed-form spherical caps and against the
Engine's own solid. `glass_mass_g` uses the OSDES table density. `total_track_mm` runs from the smallest axial position
of a glass vertex or the stop plane to the image plane.

## Real-ray image metrics

For each field OS Eval traces a square grid of normalized entrance-pupil points, `sampling.pupil_grid` points across
the paraxial pupil diameter and extended to `sampling.pupil_overfill` times its radius, with the Engine's
`trace_system_pupil`, at every challenge wavelength. The physical stop and the element rims decide which rays pass. Each
passing ray carries the challenge weight of its wavelength. An independent sequential tracer in the tests reproduces the
Engine's image points to 1e-9 mm.

- `rms_spot_max_um`: the largest polychromatic RMS radius about the weighted centroid.
- `distortion_max_abs_pct`: `100 (h - k tan(theta)) / (k tan(theta))` with `h` the primary chief-ray height and `k` the
  axial chief ray's paraxial scale `dh/dM` on the same plane (so a defocused plane adds no distortion).
- `chief_ray_angle_max_deg`: the angle of the primary chief ray to the image-plane normal.
- `lateral_color_max_um`: the distance between the chief-ray image points of the shortest and longest wavelength.
- `relative_illumination_min`: for a uniform Lambertian object at infinity, etendue conservation gives the image
  irradiance as `sum_i |det B_i|^-1` over the passing pupil rays, with `B_i = d(u, v)/d(L, M)` the Jacobian from
  object-space direction cosines to the ray's image point (two extra primary traces displaced by 1e-4 in L and M). It
  includes vignetting, pupil aberration, distortion and the cos^4 factors. A front-stop lens follows cos^4 within the
  tested 0.2 %, and the chief-ray Jacobian alone gives the same ratio.

A field whose primary rays reaching the image fall below `sampling.min_ray_fraction` of the grid points inside the
paraxial pupil has its image metrics `UNAVAILABLE` (`INSUFFICIENT_RAYS`). A blocked chief ray makes the chief-ray
metrics unavailable. No other quantity stands in.

## Diffraction MTF

[os_eval/imaging.py](../../os_eval/imaging.py) takes the MTF from the Engine's own `IMAGING` analysis: per spectral
line, a ray grid overfilling the stop, the Debye integral of the point spread function with each ray's solid angle and
optical path difference, the Engine's own sampling and window checks and a convergence check on twice the rays per
axis. OS Eval adds the lines' complex line-spread transforms on a common origin, so lateral colour and the sign of each
line's OTF count, and reports the modulus.

- `mtf_weighted`: `sum_fields w_f sum_freq w_q (MTF_T + MTF_S) / 2`, normalized by the weight sums.
- `mtf_min`: the smallest polychromatic MTF over fields, both directions and all challenge frequencies.

If a line's Engine MTF is not known or did not converge, OS Eval first retries with a doubled PSF window or ray grid
(twice at most), then reports the field's MTF unavailable with the Engine's reason.

A cheaper geometric-OTF-times-diffraction-limit model was tried first and rejected: on the achromat fixture it read up
to 0.15 below the Engine's diffraction MTF at 40 and 80 cycles/mm, where the wavefront error is near 0.2 wave.

## Sampling evidence

Ray metrics at the A1 sampling (`pupil_grid` 17, overfill 1.25), compared with a 49-point grid:

| Fixture | Metric | grid 17 | grid 49 |
| --- | --- | --- | --- |
| achromat | `rms_spot_max_um` | 7.528 | 7.540 |
| achromat | `relative_illumination_min` | 0.995954 | 0.995955 (grid 33) |
| singlet | `rms_spot_max_um` | 23.27 | 23.46 |

The Engine's imaging analysis reports its own convergence for every MTF value it states.
