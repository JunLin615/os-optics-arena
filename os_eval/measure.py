"""Compute every physical metric of a checked submission (no scoring policy)."""

from __future__ import annotations

from . import engine
from .errors import invalid
from .measures import unavailable, valid
from .illumination import field_irradiance
from .imaging import polychromatic_mtf
from .optics import FieldResult, image_metrics


def geometry_metrics(submission, table) -> dict:
    g = submission.geometry
    out = {
        "total_track_mm": valid("total_track_mm", g.total_track_mm),
        "max_outline_diameter_mm": valid("max_outline_diameter_mm", g.max_outline_diameter_mm),
        "lens_element_count": valid("lens_element_count", len(g.pieces)),
        "glass_mass_g": valid("glass_mass_g", g.glass_mass_g(table)),
        "min_center_thickness_mm": valid("min_center_thickness_mm", g.min_center_thickness_mm),
        "min_edge_thickness_mm": valid("min_edge_thickness_mm", g.min_edge_thickness_mm),
    }
    gap = g.min_air_gap_mm
    out["min_air_gap_mm"] = valid("min_air_gap_mm", gap) if gap is not None else unavailable("min_air_gap_mm", "NO_AIR_GAP")
    return out


def trace_fields(submission, challenge, first, grid: int, entrance_pupil=None, document=None, jacobian: bool = True,
                 mtf: bool = False):
    """Trace every challenge field on a ``grid``-point pupil lattice; return the ``FieldResult`` list.

    ``jacobian=False`` skips the illumination quadrature (no relative illumination or distortion)."""
    sampling = challenge.sampling
    pupil = entrance_pupil or (first.entrance_pupil_z_mm, first.entrance_pupil_diameter_mm)
    doc = document or engine.trace_document(submission, challenge, pupil)
    coordinates = engine.pupil_grid(grid, sampling.pupil_overfill)
    step = 2.0 / (grid - 1)
    required = engine.required_lineage(submission)
    results = []
    for field in challenge.conditions.fields:
        main = engine.trace_field(doc, field, coordinates, step, required=required)
        result = FieldResult(main, challenge.conditions, sampling)
        if jacobian and "image" not in result.reasons:
            result.set_illumination(*field_irradiance(doc, field, required, result.pupil_centroid,
                                                      challenge.conditions.primary_wavelength_nm))
            if field.angle_deg == 0:
                _check_aperture_stop(submission, result.illumination_detail.get("limited_by"))
        results.append(result)
    settings = None
    if mtf:
        entries, settings = polychromatic_mtf(doc, challenge, results, pupil[1] / 2.0)
        for field, result in zip(challenge.conditions.fields, results):
            if "image" not in result.reasons:
                result.set_mtf(entries.get(field.field_id))
    return (results, settings) if mtf else results


def _check_aperture_stop(submission, limited_by) -> None:
    """The declared stop must be the aperture stop: every axial ray just outside the real pupil edge is clipped by the
    stop plate. Otherwise f-number and entrance pupil, which OS Eval takes from the declared stop, would be wrong."""
    stop = engine.stop_surface_id(submission)
    if limited_by is not None and limited_by != [stop]:
        others = [s for s in limited_by if s != stop]
        raise invalid("STOP_NOT_LIMITING", "the declared aperture stop does not limit the axial beam: "
                      f"{', '.join(others)} clips it first")


def measure_nominal(submission, challenge, table) -> tuple[dict, dict]:
    """Return ``(measures by metric id, detail)`` for the first-order, geometry and image metrics."""
    first = engine.first_order(submission, challenge)
    measures = {
        "efl_mm": valid("efl_mm", first.efl_mm),
        "f_number": valid("f_number", first.f_number),
        "entrance_pupil_diameter_mm": valid("entrance_pupil_diameter_mm", first.entrance_pupil_diameter_mm,
                                            entrance_pupil_z_mm=first.entrance_pupil_z_mm),
    }
    measures.update(geometry_metrics(submission, table))
    fields, imaging_settings = trace_fields(submission, challenge, first, challenge.sampling.pupil_grid, mtf=True)
    image, records = image_metrics(fields, challenge.conditions, challenge.sampling)
    if "limited_by" not in fields[0].illumination_detail:
        # The axial pupil could not be bounded, so the declared stop is not shown to be the aperture stop.
        reason = fields[0].illumination_reason or fields[0].reasons.get("image") or "NOT_COMPUTED"
        for metric in ("f_number", "entrance_pupil_diameter_mm"):
            measures[metric] = unavailable(metric, reason)
    measures.update(image)
    return measures, {"first_order": first, "fields": records, "imaging": imaging_settings}
