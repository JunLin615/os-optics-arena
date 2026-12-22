"""An independent sequential ray tracer for centred spherical systems (test reference only).

It shares no code with the Engine or with OS Eval's optics: plain vector refraction (Snell's law in vector form) at
spheres and planes, the OSDES Sellmeier laws for the glass indices, and index 1 between the elements (the A1
challenge's vacuum environment).
"""

import math

import numpy as np

from os_eval.materials import sellmeier_index


def trace(geometry, table, wavelength_nm, angle_deg, pupil_xy, ep_z, ep_radius):
    """Image-plane (x, y) of rays through normalized entrance-pupil points; NaN if a ray misses a sphere."""
    a = math.radians(angle_deg)
    d0 = np.array([0.0, math.sin(a), math.cos(a)])
    p = np.column_stack((np.asarray(pupil_xy) * ep_radius, np.full(len(pupil_xy), ep_z)))
    d = np.tile(d0, (len(p), 1))
    n1 = 1.0
    surfaces = []
    for element in geometry.elements:
        media = [piece.material_id for piece in element.pieces]
        for k, surface in enumerate(element.surfaces):
            after = media[k] if k < len(media) else None
            surfaces.append((surface, after))
    for surface, after in surfaces:
        n2 = 1.0 if after is None else sellmeier_index(table.get(after), wavelength_nm)
        if surface.radius_mm is None:
            t = (surface.z_mm - p[:, 2]) / d[:, 2]
            p = p + t[:, None] * d
            normal = np.tile([0.0, 0.0, 1.0], (len(p), 1))
        else:
            centre = np.array([0.0, 0.0, surface.z_mm + surface.radius_mm])
            oc = p - centre
            b = np.sum(oc * d, axis=1)
            c = np.sum(oc * oc, axis=1) - surface.radius_mm ** 2
            disc = b * b - c
            t = -b - np.sign(surface.radius_mm) * np.sqrt(disc)
            p = p + t[:, None] * d
            normal = (p - centre) / surface.radius_mm   # unit normal pointing towards -Z at the vertex... sign below
            normal = np.where((np.sum(normal * d, axis=1) < 0)[:, None], normal, -normal)
        mu = n1 / n2
        cos_i = -np.sum(normal * d, axis=1)
        k = 1.0 - mu * mu * (1.0 - cos_i * cos_i)
        d = mu * d + (mu * cos_i - np.sqrt(k))[:, None] * normal
        n1 = n2
    t = (geometry.image_z_mm - p[:, 2]) / d[:, 2]
    return (p + t[:, None] * d)[:, :2]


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
