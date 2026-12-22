"""The metric catalog: every quantity a challenge may constrain or score, with its unit and definition.

The full mathematical definitions, reference conditions and limits are documented with the module that computes each
metric (and collected in the OSDES documentation as the metrics land). A challenge may only name metrics listed here;
adding one is an evaluator change reviewed like any other.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MetricDef:
    metric_id: str
    unit: str
    family: str
    summary: str


_DEFS = (
    # First order (paraxial, primary wavelength).
    MetricDef("efl_mm", "mm", "first_order", "Paraxial effective focal length at the primary wavelength."),
    MetricDef("f_number", "1", "first_order", "Paraxial f-number |EFL| / entrance pupil diameter (infinite object); the declared stop must limit the axial beam."),
    MetricDef("entrance_pupil_diameter_mm", "mm", "first_order", "Diameter of the paraxial image of the aperture stop in object space."),
    # Geometry of the submitted Project.
    MetricDef("total_track_mm", "mm", "geometry", "Axial distance from the first optical surface or stop to the image plane."),
    MetricDef("max_outline_diameter_mm", "mm", "geometry", "Largest mechanical outline diameter of any lens element or the stop plate."),
    MetricDef("lens_element_count", "1", "geometry", "Number of glass pieces (a cemented doublet counts two)."),
    MetricDef("glass_mass_g", "g", "geometry", "Mass of the finished glass pieces from their solids of revolution and OSDES densities."),
    MetricDef("min_center_thickness_mm", "mm", "geometry", "Smallest axial glass thickness of any piece."),
    MetricDef("min_edge_thickness_mm", "mm", "geometry", "Smallest glass thickness of any piece at its outline radius."),
    MetricDef("min_air_gap_mm", "mm", "geometry", "Smallest axial air gap between consecutive glass pieces (none: no gap)."),
    # Image quality (real rays through the Engine).
    MetricDef("mtf_weighted", "1", "image_quality", "Field- and frequency-weighted mean of the polychromatic tangential and sagittal MTF."),
    MetricDef("mtf_min", "1", "image_quality", "Smallest polychromatic MTF over fields, directions and challenge frequencies."),
    MetricDef("rms_spot_max_um", "um", "image_quality", "Largest polychromatic RMS spot radius about the field centroid."),
    MetricDef("distortion_max_abs_pct", "%", "image_quality", "Largest |h / (k tan angle) - 1| over fields, primary wavelength: h the chief-ray height, k = dh/dM of the axial chief ray on the same image plane."),
    MetricDef("relative_illumination_min", "1", "image_quality", "Smallest image irradiance relative to the axis: etendue integral of |det d(u,v)/d(L,M)|^-1 over the traced entrance pupil."),
    MetricDef("chief_ray_angle_max_deg", "deg", "image_quality", "Largest chief-ray angle of incidence on the image plane, primary wavelength."),
    MetricDef("lateral_color_max_um", "um", "image_quality", "Largest separation of the chief-ray image points of the extreme wavelengths."),
    # Engineering models.
    MetricDef("cost_index", "CU", "cost", "OSDES manufacturing cost index: glass, surface fabrication, cementing and assembly."),
    MetricDef("tolerance_yield", "1", "tolerance", "Simulated yield (not measured production yield): share of seeded Monte Carlo builds that assemble and whose largest RMS spot after the focus compensator meets the criterion."),
    MetricDef("dfx_score", "1", "dfx", "Share of applicable os-optics-kit DFM screening rules met (advisories and manual reviews count half)."),
    MetricDef("dfx_fail_count", "1", "dfx", "Number of os-optics-kit DFM screening rows with outcome FAIL."),
)

METRICS: dict[str, MetricDef] = {d.metric_id: d for d in _DEFS}
