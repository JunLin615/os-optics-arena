"""Compute every physical metric of a checked submission (no scoring policy)."""

from __future__ import annotations

from . import engine, parallel
from .errors import EvalError, invalid
from .measures import unavailable, valid
from .illumination import STOP_LIMITED, aperture_limits, field_irradiance, pupil_edge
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
    stop = engine.stop_surface_id(submission)
    state = {"document": doc, "coordinates": coordinates, "step": step, "required": required, "stop": stop,
             "challenge": challenge, "jacobian": jacobian}
    results = []
    for field, outcome in zip(challenge.conditions.fields, parallel.run(_trace_one, list(challenge.conditions.fields), state)):
        # In field order, as a sequential run would stop: the axial stop check, then any trace failure.
        if isinstance(outcome, EvalError):
            raise outcome
        if jacobian and field.angle_deg == 0:
            _check_aperture_stop(outcome.aperture_limits)
        results.append(outcome)
    settings = None
    if mtf:
        entries, settings = polychromatic_mtf(doc, challenge, results, pupil[1] / 2.0)
        for field, result in zip(challenge.conditions.fields, results):
            if "image" not in result.reasons:
                result.set_mtf(entries.get(field.field_id))
    return (results, settings) if mtf else results


def _trace_one(state: dict, field):
    """One field's ``FieldResult`` (with its illumination quadrature), or the ``EvalError`` that stopped it."""
    doc, coordinates, step, required, stop = (state[k] for k in ("document", "coordinates", "step", "required", "stop"))
    challenge, jacobian = state["challenge"], state["jacobian"]
    primary = challenge.conditions.primary_wavelength_nm
    try:
        main = engine.trace_field(doc, field, coordinates, step, required=required)
        result = FieldResult(main, challenge.conditions, challenge.sampling)
        axis = field.angle_deg == 0
        if jacobian and "image" not in result.reasons:
            result.set_illumination(*field_irradiance(doc, field, required, result.pupil_centroid, primary,
                                                      stop if axis else None))
            result.aperture_limits = result.illumination_detail.get("limited_by")
        elif jacobian and axis:
            # The image grid gave no metrics, but the stop check needs only the axial pupil edge.
            lo, hi, why = pupil_edge(doc, field, required, (0.0, 0.0), primary)
            if hi is not None:
                result.aperture_limits = aperture_limits(doc, field, required, stop, (0.0, 0.0), hi, primary)
            else:
                result.illumination_reason = why
        return result
    except EvalError as exc:
        return exc


_LIMIT_TEXT = {"OUTSIDE_OUTLINE": "light passes outside a lens outline before the stop",
               "NOT_CLIPPED": "the beam edge leaves the lens's route without meeting the stop plate"}


def _check_aperture_stop(limits) -> None:
    """The declared stop must be the aperture stop: at every azimuth of the axial pupil edge the image-forming route
    ends at the stop plate. Otherwise f-number and entrance pupil, which OS Eval takes from the declared stop, would
    be wrong. ``limits`` None: not checked (f-number then UNAVAILABLE, see ``measure_nominal``)."""
    if limits is None or limits == [STOP_LIMITED]:
        return
    causes = [_LIMIT_TEXT.get(c, f"{c} clips the beam first") for c in limits if c != STOP_LIMITED]
    raise invalid("STOP_NOT_LIMITING", "the declared aperture stop does not limit the axial beam: " + "; ".join(causes))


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
    if fields[0].aperture_limits is None:
        # The axial pupil could not be bounded, so the declared stop is not shown to be the aperture stop.
        reason = fields[0].illumination_reason or "PUPIL_NOT_BOUNDED"
        for metric in ("f_number", "entrance_pupil_diameter_mm"):
            measures[metric] = unavailable(metric, reason)
    measures.update(image)
    return measures, {"first_order": first, "fields": records, "imaging": imaging_settings}
