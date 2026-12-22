"""An independent sequential ray tracer for centred spherical systems (test reference only).

It shares no code with the Engine or with OS Eval's optics: plain vector refraction (Snell's law in vector form) at
spheres and planes, the OSDES Sellmeier laws for the glass indices, index 1 between the elements (the A1 challenge's
vacuum environment) and a hard circular stop. Rays start on a plane in front of the lens on the straight lines
through their entrance-pupil points, so a virtual pupil behind the lens is handled. Each surface's clear aperture is
a hard circle, as the Engine's ``EDGE_AS_OPAQUE_RIM`` treats it.
"""

import math

import numpy as np

from os_eval.materials import sellmeier_index


def _events(geometry):
    events = [(geometry.stop.z_mm, "stop", None, None)]
    for element in geometry.elements:
        media = [piece.material_id for piece in element.pieces]
        for k, surface in enumerate(element.surfaces):
            events.append((surface.z_mm, "surface", surface, media[k] if k < len(media) else None))
    return sorted(events, key=lambda e: e[0])


def trace_directions(geometry, table, wavelength_nm, direction, pupil_xy, ep_z, ep_radius):
    """Image-plane (x, y) of rays of object-space direction ``(L, M, N)``; NaN where the stop blocks a ray."""
    d0 = np.asarray(direction, dtype=float)
    pupil = np.column_stack((np.asarray(pupil_xy) * ep_radius, np.full(len(pupil_xy), ep_z)))
    start = min(e[0] for e in _events(geometry)) - 10.0
    p = pupil - np.outer((ep_z - start) / d0[2], d0)
    d = np.tile(d0, (len(p), 1))
    alive = np.ones(len(p), dtype=bool)
    n1 = 1.0
    for z, kind, surface, after in _events(geometry):
        if kind == "stop":
            t = (z - p[:, 2]) / d[:, 2]
            q = p + t[:, None] * d
            alive &= np.hypot(q[:, 0], q[:, 1]) <= geometry.stop.opening_radius_mm
            continue
        n2 = 1.0 if after is None else sellmeier_index(table.get(after), wavelength_nm)
        if surface.radius_mm is None:
            t = (surface.z_mm - p[:, 2]) / d[:, 2]
            p = p + t[:, None] * d
            normal = np.tile([0.0, 0.0, -1.0], (len(p), 1))
            alive &= np.hypot(p[:, 0], p[:, 1]) <= surface.clear_radius_mm
        else:
            centre = np.array([0.0, 0.0, surface.z_mm + surface.radius_mm])
            oc = p - centre
            b = np.sum(oc * d, axis=1)
            c = np.sum(oc * oc, axis=1) - surface.radius_mm ** 2
            t = -b - np.sign(surface.radius_mm) * np.sqrt(b * b - c)
            p = p + t[:, None] * d
            normal = (p - centre) / surface.radius_mm
            normal = np.where((np.sum(normal * d, axis=1) < 0)[:, None], normal, -normal)
        alive &= np.hypot(p[:, 0], p[:, 1]) <= surface.clear_radius_mm
        mu = n1 / n2
        cos_i = -np.sum(normal * d, axis=1)
        k = 1.0 - mu * mu * (1.0 - cos_i * cos_i)
        d = mu * d + (mu * cos_i - np.sqrt(k))[:, None] * normal
        n1 = n2
    t = (geometry.image_z_mm - p[:, 2]) / d[:, 2]
    out = (p + t[:, None] * d)[:, :2]
    out[~alive] = np.nan
    return out


def trace(geometry, table, wavelength_nm, angle_deg, pupil_xy, ep_z, ep_radius):
    a = math.radians(angle_deg)
    return trace_directions(geometry, table, wavelength_nm, (0.0, math.sin(a), math.cos(a)), pupil_xy, ep_z, ep_radius)


def relative_illumination(geometry, table, wavelength_nm, angles_deg, pupil_xy, ep_z, ep_radius, delta=1e-4):
    """``sum |det d(x, y)/d(L, M)|^-1`` per field over rays passing in all three traces, normalized to the first."""
    sums = []
    for angle in angles_deg:
        L, M = 0.0, math.sin(math.radians(angle))
        def at(l, m):
            return trace_directions(geometry, table, wavelength_nm, (l, m, math.sqrt(1 - l * l - m * m)), pupil_xy, ep_z, ep_radius)
        p0, pl, pm = at(L, M), at(L + delta, M), at(L, M + delta)
        ok = ~(np.isnan(p0).any(axis=1) | np.isnan(pl).any(axis=1) | np.isnan(pm).any(axis=1))
        bl, bm = (pl[ok] - p0[ok]) / delta, (pm[ok] - p0[ok]) / delta
        sums.append(float(np.sum(1.0 / np.abs(bl[:, 0] * bm[:, 1] - bl[:, 1] * bm[:, 0]))))
    return [s / sums[0] for s in sums]


def paraxial_efl(geometry, table, wavelength_nm):
    """EFL from a y-nu paraxial trace of a marginal ray from infinity."""
    y, nu, n, z = 1.0, 0.0, 1.0, None
    for element in geometry.elements:
        media = [piece.material_id for piece in element.pieces]
        for k, surface in enumerate(element.surfaces):
            if z is not None:
                y += (surface.z_mm - z) * nu / n
            z = surface.z_mm
            n2 = 1.0 if k >= len(media) else sellmeier_index(table.get(media[k]), wavelength_nm)
            power = 0.0 if surface.radius_mm is None else (n2 - n) / surface.radius_mm
            nu -= y * power
            n = n2
    return -1.0 / nu


def relative_illumination_polar(geometry, table, wavelength_nm, angles_deg, ep_z, ep_radius, delta=1e-4,
                                n_phi=36, n_r=8, bisections=40):
    """The same etendue integral by polar quadrature about the pupil point (0, 0), with the pupil edge found by
    bisection on this tracer's hard stop (assumes the pupil is star-shaped about its centre)."""
    nodes, weights = np.polynomial.legendre.leggauss(n_r)
    phi = 2 * math.pi * np.arange(n_phi) / n_phi
    unit = np.column_stack((np.cos(phi), np.sin(phi)))
    sums = []
    for angle in angles_deg:
        M = math.sin(math.radians(angle))
        def at(l, m, xy):
            return trace_directions(geometry, table, wavelength_nm, (l, m, math.sqrt(1 - l * l - m * m)), xy, ep_z, ep_radius)
        lo, hi = np.zeros(n_phi), np.full(n_phi, 3.0)
        for _ in range(bisections):
            mid = 0.5 * (lo + hi)
            ok = ~np.isnan(at(0.0, M, mid[:, None] * unit)).any(axis=1)
            lo, hi = np.where(ok, mid, lo), np.where(ok, hi, mid)
        edge = lo
        r = 0.5 * (nodes[None, :] + 1) * edge[:, None]
        xy = (r[:, :, None] * unit[:, None, :]).reshape(-1, 2)
        p0, pl, pm = at(0.0, M, xy), at(delta, M, xy), at(0.0, M + delta, xy)
        bl, bm = (pl - p0) / delta, (pm - p0) / delta
        f = (1.0 / np.abs(bl[:, 0] * bm[:, 1] - bl[:, 1] * bm[:, 0])).reshape(n_phi, n_r)
        sums.append(float((2 * math.pi / n_phi) * (0.5 * edge * (weights[None, :] * r * f).sum(axis=1)).sum()))
    return [s / sums[0] for s in sums]
