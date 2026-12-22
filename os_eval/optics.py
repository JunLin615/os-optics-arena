"""Image metrics from the Engine's traced rays (A1 model; definitions in ``docs/osdes/metrics.md``).

Every ray of a field represents the same entrance-pupil area (a uniform square grid), and every ray of wavelength
``lambda`` carries the challenge's normalized spectral weight ``W_lambda``. A blocked ray carries nothing, so
vignetting lowers the weight of a field without changing the weight per ray. Sums below run over the rays that reached
the image plane.

* Polychromatic centroid ``c = sum W x / sum W`` and RMS spot ``sqrt(sum W |x - c|^2 / sum W)``.
* Image-space numerical aperture: the largest sine of the angle between an arriving ray and the field's mean ray
  direction (used only to size the Engine's PSF window). Spot reach: the largest distance of a ray from the centroid.
* The polychromatic MTF is not computed here: ``imaging`` takes it from the Engine's diffraction analysis.
* Relative illumination: ``illumination.field_irradiance`` (etendue conservation, integrated by polar quadrature over
  the traced pupil).
* Distortion: ``100 (h - k tan(theta)) / (k tan(theta))``, with ``h`` the primary chief-ray image height and ``k`` the
  paraxial scale of the axial chief ray on the same image plane, ``k = dh / dM`` at ``M = 0``. Measuring both on the
  evaluated plane keeps a defocus out of the distortion.
* Chief-ray angle: the angle between the primary chief ray and the image-plane normal.
* Lateral colour: the distance between the chief-ray image points of the shortest and the longest wavelength.

Only image-forming rays count: a ray must have passed the stop opening and refracted at every lens surface
(``engine.trace_field``); stray light around the stop plate or an element outline is counted apart. A field whose
primary-wavelength rays reaching the image are fewer than ``min_ray_fraction`` of the grid points inside the paraxial
pupil has its image metrics UNAVAILABLE (``INSUFFICIENT_RAYS``); so does a field with image-forming rays within 1.5 grid
steps of the grid's outer radius (``PUPIL_BEYOND_GRID``: the real pupil may be larger than the grid), and a metric that
needs a chief ray when the chief ray is blocked. No other quantity is substituted.
"""

from __future__ import annotations

import math

import numpy as np

from .measures import unavailable, valid


class FieldResult:
    """Per-field image quantities (``None`` where unavailable, with ``reasons``)."""

    def __init__(self, trace, conditions, sampling):
        self.field_id = trace.field_id
        self.angle_deg = trace.angle_deg
        self.reasons = {}
        primary = conditions.primary_wavelength_nm
        weights = {w.wavelength_nm: w.weight for w in conditions.wavelengths}
        total_w = sum(weights.values())
        coords = trace.coordinates
        lattice = np.rint(coords / trace.step).astype(int)
        nominal = int(np.count_nonzero(np.hypot(coords[:, 0], coords[:, 1]) <= 1 + 1e-12))
        chief = int(np.flatnonzero((lattice == 0).all(axis=1))[0])
        arrived_primary = int(np.count_nonzero(trace.arrived[primary]))
        self.ray_fraction = arrived_primary / nominal
        self.line_share = {w: float(np.count_nonzero(m)) / nominal for w, m in trace.arrived.items()}
        radius = np.hypot(coords[:, 0], coords[:, 1])
        passing = np.zeros(len(coords), dtype=bool)
        stray = np.zeros(len(coords), dtype=bool)
        for wave in trace.arrived:
            passing |= trace.arrived[wave]
            stray |= trace.bypass[wave]
        self.pupil_reach = float(radius[passing].max()) if passing.any() else 0.0
        self.bypass_start = float(radius[stray].min()) if stray.any() else None
        self.bypass_rays = int(np.count_nonzero(stray))
        self.mtf_t = self.mtf_s = None
        self.image_na = self.spot_reach_um = None
        self.rms_spot_um = self.distortion_pct = self.cra_deg = self.lateral_color_um = None
        self.chief_height_mm = None
        self.lateral_color_reason = None
        self.illumination_reason = None
        self.illumination_detail = {}
        self.pupil_centroid = None
        self.mtf_lines = None
        self.aperture_limits = None
        self.irradiance = None
        self.paraxial_scale_mm = None
        if self.ray_fraction < sampling.min_ray_fraction:
            self.reasons["image"] = "INSUFFICIENT_RAYS"
            return
        if self.pupil_reach > sampling.pupil_overfill - 1.5 * trace.step:
            # Image-forming rays on the outermost launch ring: the real pupil may extend beyond the grid.
            self.reasons["image"] = "PUPIL_BEYOND_GRID"
            return
        pos, wts, waves = [], [], []
        for wave, mask in trace.arrived.items():
            pos.append(trace.position[wave][mask])
            wts.append(np.full(int(mask.sum()), weights[wave] / total_w))
            waves.append(np.full(int(mask.sum()), wave))
        pos, wts, waves = np.vstack(pos), np.concatenate(wts), np.concatenate(waves)
        centroid = (pos * wts[:, None]).sum(axis=0) / wts.sum()
        self.rms_spot_um = 1000.0 * math.sqrt(float((((pos - centroid) ** 2).sum(axis=1) * wts).sum() / wts.sum()))
        self.spot_reach_um = 1000.0 * float(np.max(np.hypot(*(pos - centroid).T)))
        dirs = np.vstack([trace.direction[w][m] for w, m in trace.arrived.items()])
        mean = dirs.mean(axis=0)
        mean /= np.linalg.norm(mean)
        self.image_na = float(np.max(np.linalg.norm(np.cross(dirs, mean), axis=1)))
        self.pupil_centroid = coords[trace.arrived[primary]].mean(axis=0)
        if not trace.arrived[primary][chief]:
            self.reasons["chief"] = "CHIEF_RAY_BLOCKED"
            return
        u, v = trace.position[primary][chief]
        self.chief_height_mm = float(math.hypot(u, v))
        du, dv, dn = trace.direction[primary][chief]
        self.cra_deg = math.degrees(math.atan2(math.hypot(du, dv), dn))
        waves_sorted = sorted(trace.arrived)
        short, long_ = waves_sorted[0], waves_sorted[-1]
        if trace.arrived[short][chief] and trace.arrived[long_][chief]:
            self.lateral_color_um = 1000.0 * float(np.hypot(*(trace.position[long_][chief] - trace.position[short][chief])))
        else:
            self.lateral_color_reason = "CHIEF_RAY_BLOCKED"

    def set_illumination(self, irradiance, reason, detail) -> None:
        self.irradiance = irradiance
        self.illumination_detail = detail
        if reason:
            self.illumination_reason = reason
        self.paraxial_scale_mm = detail.get("chief_dh_dm_mm")

    def set_distortion(self, scale_mm: float | None) -> None:
        if scale_mm and self.angle_deg > 0 and self.chief_height_mm is not None:
            ideal = scale_mm * math.tan(math.radians(self.angle_deg))
            self.distortion_pct = 100.0 * (self.chief_height_mm - ideal) / ideal

    def set_mtf(self, entry: dict | None) -> None:
        if entry is None or "reason" in entry:
            self.reasons["mtf"] = entry["reason"] if entry else "NOT_COMPUTED"
            self.mtf_lines = entry.get("lines") if entry else None
        else:
            self.mtf_t, self.mtf_s, self.mtf_lines = entry["T"], entry["S"], entry["lines"]

    def record(self, axis_irradiance: float | None) -> dict:
        ri = None if (self.irradiance is None or not axis_irradiance) else self.irradiance / axis_irradiance
        return {"field_id": self.field_id, "angle_deg": self.angle_deg, "ray_fraction": self.ray_fraction,
                "rms_spot_um": self.rms_spot_um, "mtf_tangential": self.mtf_t, "mtf_sagittal": self.mtf_s,
                "mtf_lines": self.mtf_lines,
                "chief_height_mm": self.chief_height_mm, "distortion_pct": self.distortion_pct,
                "chief_ray_angle_deg": self.cra_deg, "lateral_color_um": self.lateral_color_um,
                "relative_illumination": ri, "pupil_reach": self.pupil_reach, "stray_rays": self.bypass_rays,
                "stray_from_radius": self.bypass_start, "pupil_edge": self.illumination_detail,
                "unavailable": dict(self.reasons, **({"illumination": self.illumination_reason} if self.illumination_reason else {}))}


def image_metrics(fields: list, conditions, sampling) -> tuple[dict, list]:
    """Aggregate the per-field results into the catalog's image metrics; return ``(measures, field records)``."""
    field_w = {f.field_id: f.weight for f in conditions.fields}
    freq_w = list(sampling.mtf_frequency_weights)
    axis = fields[0]
    for f in fields:
        f.set_distortion(axis.paraxial_scale_mm)
    records = [f.record(axis.irradiance) for f in fields]
    out = {}
    blocked = [f.field_id for f in fields if "image" in f.reasons]
    no_mtf = [f.field_id for f in fields if "image" not in f.reasons and f.mtf_t is None]
    image_reason = next((f.reasons["image"] for f in fields if "image" in f.reasons), None)
    if blocked or no_mtf:
        reason = image_reason if blocked else next(f.reasons.get("mtf", "NOT_COMPUTED") for f in fields if f.mtf_t is None)
        for metric in ("mtf_weighted", "mtf_min"):
            out[metric] = unavailable(metric, reason, fields=blocked or no_mtf)
    else:
        num = sum(field_w[f.field_id] * w * 0.5 * (t + s) for f in fields for w, t, s in zip(freq_w, f.mtf_t, f.mtf_s))
        den = sum(field_w[f.field_id] for f in fields) * sum(freq_w)
        out["mtf_weighted"] = valid("mtf_weighted", num / den)
        out["mtf_min"] = valid("mtf_min", min(min(f.mtf_t + f.mtf_s) for f in fields))
    if blocked:
        for metric in ("rms_spot_max_um", "relative_illumination_min"):
            out[metric] = unavailable(metric, image_reason, fields=blocked)
    else:
        out["rms_spot_max_um"] = valid("rms_spot_max_um", max(f.rms_spot_um for f in fields))
        ri = [r["relative_illumination"] for r in records]
        if all(v is not None and math.isfinite(v) for v in ri):
            out["relative_illumination_min"] = valid("relative_illumination_min", min(ri))
        else:
            why = next((f.illumination_reason for f in fields if f.illumination_reason), "NOT_COMPUTED")
            out["relative_illumination_min"] = unavailable("relative_illumination_min", why)
    chief_blocked = [f.field_id for f in fields if set(f.reasons) - {"mtf"}]
    reason = next((f.reasons.get("image") or f.reasons.get("chief") for f in fields if set(f.reasons) - {"mtf"}), None)
    if chief_blocked:
        for metric in ("distortion_max_abs_pct", "chief_ray_angle_max_deg", "lateral_color_max_um"):
            out[metric] = unavailable(metric, reason, fields=chief_blocked)
        return out, records
    out["chief_ray_angle_max_deg"] = valid("chief_ray_angle_max_deg", max(f.cra_deg for f in fields))
    colour_blocked = [f for f in fields if f.lateral_color_um is None]
    out["lateral_color_max_um"] = (
        unavailable("lateral_color_max_um", colour_blocked[0].lateral_color_reason or "NOT_COMPUTED",
                    fields=[f.field_id for f in colour_blocked])
        if colour_blocked else valid("lateral_color_max_um", max(f.lateral_color_um for f in fields)))
    if axis.paraxial_scale_mm is None:
        # The paraxial scale comes from the illumination traces; without them distortion is not computed.
        out["distortion_max_abs_pct"] = unavailable("distortion_max_abs_pct", "PARAXIAL_SCALE_UNAVAILABLE",
                                                    cause=axis.illumination_reason or "NOT_COMPUTED")
    else:
        off_axis = [abs(f.distortion_pct) for f in fields if f.distortion_pct is not None]
        out["distortion_max_abs_pct"] = valid("distortion_max_abs_pct", max(off_axis) if off_axis else 0.0)
    return out, records
