"""Lens geometry of a checked submission: glass pieces, sags, thicknesses, volumes, track length and outline.

Conventions (design frame, millimetres, the optical axis is +Z, light travels towards +Z):

* a spherical surface of signed vertex radius ``R`` (centre of curvature at ``vertex + R`` on the axis) has the sag
  ``s(r) = r^2 / (R (1 + sqrt(1 - r^2 / R^2)))`` (the cancellation-free form of ``R - sign(R) sqrt(R^2 - r^2)``); a
  plane has ``s = 0``;
* a surface extends to its own ``edge_radius_mm`` when it states one, else to the element outline; between that rim
  and the outline the face is taken as a flat annulus at the rim sag (the usual ground step of an edged lens);
* a glass piece is the solid of revolution between two consecutive surfaces of one ``SURFACE_SEQUENCE`` with a glass
  medium between them, out to the larger edge radius of those two surfaces ``r_o`` (the Engine's solid; a surface
  without its own edge reaches the element outline). Its volume is
  ``V = pi r_o^2 (z_b - z_f) + 2 pi integral_0^r_o r (s_b(r) - s_f(r)) dr``, integrated with 64-point Gauss-Legendre on
  each interval between consecutive surface edge radii, where the integrand is smooth, so the result is exact to
  rounding; its mass ``V rho``;
* centre thickness ``z_b - z_f``; edge thickness the glass thickness at ``r_o``;
* total track: from the smallest axial position of any glass vertex or of the stop plane to the image plane.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(64)


@dataclass(frozen=True)
class Surface:
    surface_id: str
    z_mm: float                 # vertex position in the design frame
    radius_mm: float | None     # signed vertex radius; None for a plane
    clear_radius_mm: float
    edge_radius_mm: float | None

    def sag(self, r):
        r = np.asarray(r, dtype=float)
        if self.radius_mm is None:
            return np.zeros_like(r)
        reach = r if self.edge_radius_mm is None else np.minimum(r, self.edge_radius_mm)
        R = self.radius_mm
        ratio = (reach / R) ** 2
        return reach * reach / (R * (1.0 + np.sqrt(1.0 - ratio)))

    def z_at(self, r):
        return self.z_mm + self.sag(r)


@dataclass(frozen=True)
class Piece:
    """One glass piece: the medium between two surfaces of an element."""
    piece_id: str
    element_id: str
    material_id: str
    front: Surface
    back: Surface
    outline_radius_mm: float
    cemented_front: bool     # the front surface is shared with a previous glass piece
    cemented_back: bool

    @property
    def center_thickness_mm(self) -> float:
        return self.back.z_mm - self.front.z_mm

    @property
    def edge_thickness_mm(self) -> float:
        r = self.outline_radius_mm
        return float(self.back.z_at(r) - self.front.z_at(r))

    @property
    def volume_mm3(self) -> float:
        a = self.outline_radius_mm
        breaks = sorted({0.0, a, *(e for e in (self.front.edge_radius_mm, self.back.edge_radius_mm) if e is not None and e < a)})
        integral = 0.0
        for lo, hi in zip(breaks, breaks[1:]):
            r = lo + 0.5 * (hi - lo) * (_NODES + 1.0)
            integral += 0.5 * (hi - lo) * float(np.dot(_WEIGHTS, r * (self.back.sag(r) - self.front.sag(r))))
        return math.pi * a * a * self.center_thickness_mm + 2.0 * math.pi * integral

    @property
    def axial_extent_mm(self) -> tuple[float, float]:
        return self.extent_within(self.outline_radius_mm)

    def extent_within(self, reach: float) -> tuple[float, float]:
        """Axial projection of the solid inside a coaxial cylinder.

        Spherical caps are monotone in radius, including any flat rim.
        The connected piece fills the projection between the two extrema.
        """
        r = min(reach, self.outline_radius_mm)
        return min(self.front.z_mm, float(self.front.z_at(r))), max(self.back.z_mm, float(self.back.z_at(r)))


@dataclass(frozen=True)
class Element:
    """One mechanical group: a ``SURFACE_SEQUENCE`` member (a singlet or a cemented group)."""
    element_id: str
    surfaces: tuple
    pieces: tuple
    outline_radius_mm: float


@dataclass(frozen=True)
class Stop:
    stop_id: str
    z_mm: float
    opening_radius_mm: float
    edge_radius_mm: float


@dataclass
class LensGeometry:
    elements: list
    stop: Stop
    image_z_mm: float
    pieces: list = field(init=False)

    def __post_init__(self):
        self.pieces = [p for e in self.elements for p in e.pieces]

    @property
    def total_track_mm(self) -> float:
        first = min([p.front.z_mm for p in self.pieces] + [self.stop.z_mm])
        return self.image_z_mm - first

    @property
    def max_outline_diameter_mm(self) -> float:
        return 2.0 * max([e.outline_radius_mm for e in self.elements] + [self.stop.edge_radius_mm])

    @property
    def min_center_thickness_mm(self) -> float:
        return min(p.center_thickness_mm for p in self.pieces)

    @property
    def min_edge_thickness_mm(self) -> float:
        return min(p.edge_thickness_mm for p in self.pieces)

    def air_gaps(self) -> list[tuple[str, str, float, float]]:
        """(previous element, next element, axial gap, smallest gap over the shared radius) for consecutive elements."""
        gaps = []
        ordered = sorted(self.elements, key=lambda e: e.surfaces[0].z_mm)
        for prev, nxt in zip(ordered, ordered[1:]):
            back, front = prev.surfaces[-1], nxt.surfaces[0]
            shared = min(prev.pieces[-1].outline_radius_mm, nxt.pieces[0].outline_radius_mm)
            rs = np.linspace(0.0, shared, 257)
            clearance = front.z_at(rs) - back.z_at(rs)
            gaps.append((prev.element_id, nxt.element_id, front.z_mm - back.z_mm, float(np.min(clearance))))
        return gaps

    @property
    def min_air_gap_mm(self) -> float | None:
        gaps = self.air_gaps()
        return min(g[2] for g in gaps) if gaps else None

    def glass_mass_g(self, table) -> float:
        return sum(p.volume_mm3 * table.get(p.material_id).density_g_cm3 / 1000.0 for p in self.pieces)
