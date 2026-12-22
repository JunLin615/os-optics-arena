"""Relative illumination by polar quadrature over the traced pupil (definition in ``docs/osdes/metrics.md``).

For a uniform (Lambertian) object at infinity, conservation of etendue gives the image irradiance near a field's image
point as ``E = integral over the passing pupil of |det B(x, y)|^-1 dx dy``, with ``B = d(u, v) / d(L, M)`` the Jacobian
from object-space direction cosines to the image point of the ray through normalized entrance-pupil point ``(x, y)``.
``RI = E(field) / E(axis)``.

A square ray grid integrates this with an error set by how the grid meets the pupil's edge, which moves with the field
(about 1 % on a vignetted 17-point grid). OS Eval therefore integrates in polar coordinates about the centroid ``c`` of
the passing grid points:

1. along ``N_phi`` azimuths it finds the pupil edge radius ``r_b(phi)`` by bisection (``BISECTIONS`` steps, all azimuths
   in one Engine call per step, of a primary-wavelength source), a ray passing when it went through the stop opening
   and every lens surface;
2. it evaluates ``f = |det B|^-1`` at ``N_r`` Gauss-Legendre radii on ``[0, r_b(phi)]`` per azimuth, from three
   primary-wavelength Engine traces (the field direction and ``L``, ``M`` larger by ``JACOBIAN_STEP``);
3. ``E = (2 pi / N_phi) sum_phi integral_0^r_b f r dr`` (periodic trapezoid in azimuth, Gauss-Legendre in radius).

Accuracy, against an independent tracer with 2880 azimuths (``tests/test_measure.py``): about 1e-6 for a pupil with a
smooth edge, set by the edge bisection; about 3e-5 for a pupil cut by two apertures, whose corners make the azimuthal
rule converge only as ``h^2``. A square grid of 17 points, by comparison, wobbles by about 1e-2 on such pupils.

The pupil of a centred system cut by circular apertures is convex, so it is star-shaped about any interior point and
one edge crossing per azimuth exists. A pupil whose edge lies beyond ``MAX_RADIUS`` pupil radii, or whose centroid ray
is blocked, makes the metric UNAVAILABLE.
"""

from __future__ import annotations

import math

import numpy as np

from . import engine

N_PHI = 72
N_R = 4
BISECTIONS = 22
MAX_RADIUS = 3.0
LIMIT_PROBE = 1e-3          # relative distance beyond the pupil edge at which the limiting aperture is identified
_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(N_R)


def azimuths() -> np.ndarray:
    return 2.0 * math.pi * np.arange(N_PHI) / N_PHI


def radii(edge: np.ndarray) -> np.ndarray:
    """``(N_PHI, N_R)`` Gauss-Legendre radii on ``[0, edge(phi)]``."""
    return 0.5 * (_NODES[None, :] + 1.0) * np.asarray(edge)[:, None]


def polar_integral(edge: np.ndarray, values: np.ndarray) -> float:
    """``integral f dA`` over the star-shaped region ``r < edge(phi)``, from ``values = f`` at ``radii(edge)``."""
    r = radii(edge)
    return float((2.0 * math.pi / N_PHI) * (0.5 * np.asarray(edge) * (_WEIGHTS[None, :] * r * values).sum(axis=1)).sum())


def _passes(document, field, points, required, primary, perturbation="P"):
    trace = engine.trace_field(document, field, points, 1.0, perturbation, required)
    return trace.arrived[primary], trace.position[primary]


def limiting_surfaces(document, field, required, center, edge, primary) -> list:
    """Engine surfaces that clip the rays just outside the pupil edge (``LIMIT_PROBE`` beyond it, every azimuth);
    ``"NOT_CLIPPED"`` for a ray that is not clipped there."""
    unit = np.column_stack((np.cos(azimuths()), np.sin(azimuths())))
    points = np.asarray(center)[None, :] + (np.asarray(edge) * (1.0 + LIMIT_PROBE))[:, None] * unit
    trace = engine.trace_field(document, field, points, 1.0, "P", required)
    return sorted({c if c is not None else "NOT_CLIPPED" for c in trace.clipped_at[primary]})


def field_irradiance(document, field, required, center, primary) -> tuple[float | None, str | None, dict]:
    """``(E, reason, detail)`` for one field; ``detail`` holds the edge radii and the chief-ray paraxial data."""
    center = np.asarray(center, dtype=float)
    phi = azimuths()
    unit = np.column_stack((np.cos(phi), np.sin(phi)))
    ok, _ = _passes(document, field, center[None, :], required, primary)
    if not ok[0]:
        return None, "PUPIL_CENTRE_BLOCKED", {}
    lo = np.zeros(N_PHI)
    hi = np.full(N_PHI, MAX_RADIUS)
    ok, _ = _passes(document, field, center + hi[:, None] * unit, required, primary)
    if ok.any():
        return None, "PUPIL_BEYOND_SEARCH", {}
    for _ in range(BISECTIONS):
        mid = 0.5 * (lo + hi)
        ok, _ = _passes(document, field, center + mid[:, None] * unit, required, primary)
        lo = np.where(ok, mid, lo)
        hi = np.where(ok, hi, mid)
    edge = 0.5 * (lo + hi)
    r = radii(edge)
    points = (center[None, None, :] + r[:, :, None] * unit[:, None, :]).reshape(-1, 2)
    points = np.vstack((points, [[0.0, 0.0]]))                               # the chief ray, for distortion
    p0_ok, p0 = _passes(document, field, points, required, primary, "P")
    pl_ok, pl = _passes(document, field, points, required, primary, "DL")
    pm_ok, pm = _passes(document, field, points, required, primary, "DM")
    step = engine.JACOBIAN_STEP
    quad = slice(0, N_PHI * N_R)
    if not (p0_ok[quad].all() and pl_ok[quad].all() and pm_ok[quad].all()):
        return None, "PUPIL_NOT_STAR_SHAPED", {}
    bl, bm = (pl[quad] - p0[quad]) / step, (pm[quad] - p0[quad]) / step
    det = np.abs(bl[:, 0] * bm[:, 1] - bl[:, 1] * bm[:, 0]).reshape(N_PHI, N_R)
    if np.any(det == 0):
        return None, "JACOBIAN_SINGULAR", {}
    irradiance = polar_integral(edge, 1.0 / det)
    detail = {"edge_radius_min": float(edge.min()), "edge_radius_max": float(edge.max()),
              "limited_by": limiting_surfaces(document, field, required, center, edge, primary)}
    if p0_ok[-1] and pm_ok[-1]:
        detail["chief_dh_dm_mm"] = float(np.hypot(*((pm[-1] - p0[-1]) / step)))
    return irradiance, None, detail
