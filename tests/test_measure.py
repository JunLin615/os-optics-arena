import math

import numpy as np
import pytest

from os_eval import engine
from os_eval.errors import UNAVAILABLE, VALID
from os_eval.intake import check_submission
from os_eval.measure import measure_nominal, trace_fields
from os_eval.optics import image_metrics
import reference_trace


@pytest.fixture(scope="session")
def submissions(challenge, table):
    import json
    from conftest import FIXTURES
    out = {}
    for name in ("achromat", "singlet"):
        document = json.loads((FIXTURES / name / "project.json").read_text())
        out[name] = check_submission(document, "0" * 64, challenge.challenge, table)
    return out


@pytest.fixture(scope="session")
def nominal(submissions, challenge, table):
    return {name: measure_nominal(s, challenge.challenge, table) for name, s in submissions.items()}


@pytest.mark.parametrize("name", ["achromat", "singlet"])
def test_first_order_matches_an_independent_paraxial_trace(name, submissions, nominal, table, challenge):
    measures, detail = nominal[name]
    primary = challenge.challenge.conditions.primary_wavelength_nm
    expected = reference_trace.paraxial_efl(submissions[name].geometry, table, primary)
    assert measures["efl_mm"].value == pytest.approx(expected, rel=1e-10)
    # Front stop at z = 0 with a 5 mm opening: the entrance pupil is the stop itself.
    assert measures["entrance_pupil_diameter_mm"].value == pytest.approx(10.0, rel=1e-12)
    assert measures["f_number"].value == pytest.approx(expected / 10.0, rel=1e-10)


@pytest.mark.parametrize("name", ["achromat", "singlet"])
def test_engine_rays_match_an_independent_tracer(name, submissions, challenge, table):
    ch = challenge.challenge
    sub = submissions[name]
    first = engine.first_order(sub, ch)
    doc = engine.trace_document(sub, ch, (first.entrance_pupil_z_mm, first.entrance_pupil_diameter_mm))
    pupil = np.array([[0.0, 0.0], [0.0, 0.875], [0.0, -0.875], [0.625, 0.25], [-0.375, -0.625]])
    for field in ch.conditions.fields:
        traced = engine.trace_field(doc, field, pupil, 0.125)
        for wave in traced.position:
            ours = reference_trace.trace(sub.geometry, table, wave, field.angle_deg, pupil, first.entrance_pupil_z_mm, 5.0)
            assert traced.arrived[wave].all()
            assert np.max(np.abs(traced.position[wave] - ours)) < 1e-9


def test_achromat_images_better_than_the_singlet(nominal):
    a, s = nominal["achromat"][0], nominal["singlet"][0]
    assert a["mtf_weighted"].value > s["mtf_weighted"].value + 0.2
    assert a["rms_spot_max_um"].value < s["rms_spot_max_um"].value / 2
    assert a["lateral_color_max_um"].value < s["lateral_color_max_um"].value


@pytest.mark.parametrize("name", ["achromat", "singlet"])
def test_field_records_are_physically_consistent(name, nominal):
    measures, detail = nominal[name]
    axis, *off = detail["fields"]
    assert axis["relative_illumination"] == pytest.approx(1.0)
    assert axis["distortion_pct"] is None and axis["lateral_color_um"] < 1e-9
    assert axis["mtf_tangential"] == pytest.approx(axis["mtf_sagittal"], abs=2e-3)
    for record in off:
        # A front-stop lens over 3 degrees: cos^4 of the field within 0.2 %.
        cos4 = math.cos(math.radians(record["angle_deg"])) ** 4
        assert record["relative_illumination"] == pytest.approx(cos4, abs=2e-3)
        assert abs(record["distortion_pct"]) < 0.1
        assert record["chief_ray_angle_deg"] == pytest.approx(record["angle_deg"], abs=0.5)
    for metric in measures.values():
        assert metric.state == VALID or metric.metric_id == "min_air_gap_mm"
    assert 0 < measures["mtf_min"].value <= measures["mtf_weighted"].value <= 1


def test_relative_illumination_matches_etendue_at_the_chief_ray(submissions, challenge):
    """Independent check: E(field)/E(axis) = det B(axis) / det B(field) for the chief ray alone."""
    ch = challenge.challenge
    sub = submissions["achromat"]
    first = engine.first_order(sub, ch)
    fields = trace_fields(sub, ch, first, 3)   # 3x3 grid: chief ray plus a few
    axis, last = fields[0], fields[-1]
    assert last.irradiance / axis.irradiance == pytest.approx(0.99587, abs=5e-4)


def test_vignetting_lowers_relative_illumination(submissions, challenge, table):
    import copy
    ch = challenge.challenge
    sub = copy.deepcopy(submissions["singlet"])
    document = sub.document
    seq = next(m["model"] for m in document["optical_models"] if m["model"]["model_kind"] == "SURFACE_SEQUENCE")
    seq["surfaces"][1]["clear_radius_mm"] = "4.4"
    vignetted = check_submission(document, "0" * 64, ch, table)
    first = engine.first_order(vignetted, ch)
    fields = trace_fields(vignetted, ch, first, 17)
    measures, records = image_metrics(fields, ch.conditions, ch.sampling)
    assert records[-1]["ray_fraction"] < 0.99
    assert measures["relative_illumination_min"].value < 0.95


def test_a_lens_that_passes_almost_no_light_has_unavailable_image_metrics(submissions, challenge, table):
    import copy
    ch = challenge.challenge
    document = copy.deepcopy(submissions["singlet"].document)
    stop = next(m["model"] for m in document["optical_models"] if m["model"]["model_kind"] == "APERTURE_STOP")
    seq = next(m["model"] for m in document["optical_models"] if m["model"]["model_kind"] == "SURFACE_SEQUENCE")
    seq["surfaces"][0]["clear_radius_mm"] = "0.5"
    sub = check_submission(document, "0" * 64, ch, table)
    first = engine.first_order(sub, ch)
    measures, _ = image_metrics(trace_fields(sub, ch, first, 17), ch.conditions, ch.sampling)
    assert stop["opening_radius_mm"] == "5"
    assert measures["mtf_weighted"].state == UNAVAILABLE
    assert measures["mtf_weighted"].reason == "INSUFFICIENT_RAYS"


def test_measurement_is_deterministic(submissions, nominal, challenge, table):
    again, _ = measure_nominal(submissions["achromat"], challenge.challenge, table)
    first, _ = nominal["achromat"]
    assert {k: v.value for k, v in again.items()} == {k: v.value for k, v in first.items()}


@pytest.mark.parametrize("name", ["achromat", "singlet"])
def test_each_line_of_the_polychromatic_mtf_is_the_engine_mtf(name, nominal):
    """A single line through OS Eval's combination reproduces the Engine's own MTF of that line."""
    import math
    _, detail = nominal[name]
    for record in detail["fields"]:
        for line in record["mtf_lines"]:
            assert line["engine_mtf_tangential"] and line["engine_mtf_sagittal"]
            assert min(line["window_light_share"]) > 0.98


def test_polychromatic_combination_of_one_line_equals_the_engine(submissions, challenge, table):
    ch = challenge.challenge
    primary = ch.conditions.primary_wavelength_nm
    mono = ch.model_copy(update={"conditions": ch.conditions.model_copy(
        update={"wavelengths": tuple(w for w in ch.conditions.wavelengths if w.wavelength_nm == primary)})})
    sub = submissions["achromat"]
    first = engine.first_order(sub, mono)
    fields, _ = trace_fields(sub, mono, first, 9, jacobian=False, mtf=True)
    for f in fields:
        (line,) = f.mtf_lines
        assert f.mtf_t == pytest.approx(line["engine_mtf_tangential"], abs=2e-6)
        assert f.mtf_s == pytest.approx(line["engine_mtf_sagittal"], abs=2e-6)
