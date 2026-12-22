"""OSDES manufacturing cost index (``cost_index``, in cost units CU).

A development model that ranks designs by what usually drives the price of a small conventional lens; it is not a
quotation. Every coefficient comes from the challenge's ``cost_model``, every glass property from the OSDES material
table. For a lens with glass pieces ``p``, polished faces ``f``, cemented interfaces and mechanical elements ``e``::

    cost = sum_p glass(p) + sum_f surface(f) + n_cemented * cemented_interface
           + n_elements * (element_centering + mechanical_group_assembly)

* ``glass(p) = blank_mass_g(p) * glass_cost_per_g * price_index(material)``. The blank is the cylinder that the piece
  is ground from: diameter ``2 * outline_radius + glass_blank_allowance_mm`` and thickness ``axial extent +
  glass_blank_allowance_mm`` (the axial extent spans both surfaces over the outline, so a meniscus's blank is thicker
  than its centre). Mass = blank volume * table density.
* ``surface(f) = surface_base * shape * (D / surface_diameter_ref_mm)^surface_diameter_exponent
  * (1 + surface_steepness_coefficient * s^2)`` with ``D`` the face's clear diameter, ``shape`` =
  ``surface_plane_factor`` for a plane and 1 for a sphere, and ``s = clear_radius / |R|`` (the sine of the angle of
  the surface normal at the clear-aperture rim; 0 for a plane, 1 for a hemisphere). Each glass piece has two polished
  faces, so a cemented interface counts as two faces (one on each piece) plus one ``cemented_interface``.
* An element is one ``SURFACE_SEQUENCE`` member (a singlet or a cemented group): it is centred and mounted once.
"""

from __future__ import annotations

import math

from .measures import valid


def _surface_cost(surface, model) -> tuple[float, float]:
    """``(cost, steepness s)`` of one polished face."""
    diameter = 2.0 * surface.clear_radius_mm
    if surface.radius_mm is None:
        shape, s = model.surface_plane_factor, 0.0
    else:
        shape, s = 1.0, min(1.0, surface.clear_radius_mm / abs(surface.radius_mm))
    size = (diameter / model.surface_diameter_ref_mm) ** model.surface_diameter_exponent
    return model.surface_base * shape * size * (1.0 + model.surface_steepness_coefficient * s * s), s


def cost_breakdown(geometry, table, model) -> dict:
    """The cost index and its parts (CU)."""
    pieces, faces = [], []
    for piece in geometry.pieces:
        front, back = piece.axial_extent_mm
        diameter = 2.0 * piece.outline_radius_mm + model.glass_blank_allowance_mm
        thickness = (back - front) + model.glass_blank_allowance_mm
        entry = table.get(piece.material_id)
        mass = math.pi / 4.0 * diameter * diameter * thickness * entry.density_g_cm3 / 1000.0
        pieces.append({"piece_id": piece.piece_id, "material_id": piece.material_id, "blank_diameter_mm": diameter,
                       "blank_thickness_mm": thickness, "blank_mass_g": mass,
                       "cost": mass * model.glass_cost_per_g * entry.price_index})
        for surface in (piece.front, piece.back):
            cost, s = _surface_cost(surface, model)
            faces.append({"piece_id": piece.piece_id, "surface_id": surface.surface_id, "steepness": s, "cost": cost})
    cemented = sum(1 for piece in geometry.pieces if piece.cemented_back)
    elements = len(geometry.elements)
    parts = {
        "glass": sum(p["cost"] for p in pieces),
        "surfaces": sum(f["cost"] for f in faces),
        "cementing": cemented * model.cemented_interface,
        "centering": elements * model.element_centering,
        "assembly": elements * model.mechanical_group_assembly,
    }
    return {"total": sum(parts.values()), "parts": parts, "pieces": pieces, "faces": faces,
            "cemented_interfaces": cemented, "elements": elements}


def cost_metrics(submission, table, model) -> dict:
    breakdown = cost_breakdown(submission.geometry, table, model)
    return {"cost_index": valid("cost_index", breakdown["total"], **{k: v for k, v in breakdown.items() if k != "total"})}
