import pytest

from os_eval.errors import INVALID_SUBMISSION, OUT_OF_SCOPE, EvalError
from os_eval.intake import check_submission, read_project
from conftest import FIXTURES


def check(document, challenge, table):
    return check_submission(document, "0" * 64, challenge.challenge, table)


def model(document, kind):
    return next(m["model"] for m in document["optical_models"] if m["model"]["model_kind"] == kind)


@pytest.mark.parametrize("name, pieces, ttl", [("achromat", 2, 55.153), ("singlet", 1, 53.044), ("long-efl", 2, 65.768)])
def test_fixtures_are_accepted(name, pieces, ttl, project, challenge, table):
    submission = check(project(name), challenge, table)
    assert len(submission.geometry.pieces) == pieces
    assert submission.geometry.total_track_mm == pytest.approx(ttl, abs=1e-9)
    assert submission.geometry.max_outline_diameter_mm == pytest.approx(13.2)
    assert any(n["code"] == "SOURCES_REPLACED" for n in submission.notes)


def test_project_digest_is_of_the_exact_bytes():
    _, digest = read_project(FIXTURES / "achromat" / "project.json")
    import hashlib
    assert digest == hashlib.sha256((FIXTURES / "achromat" / "project.json").read_bytes()).hexdigest()


def _edit_material(d):
    d["model_materials"][0]["dispersion"]["b"][0] = "1.44533359"


def _rename_material(d):
    for m in d["model_materials"]:
        if m["material_id"] == "F2":
            m["material_id"] = "SF57"
    model(d, "SURFACE_SEQUENCE")["media"] = ["N-BK7", "SF57"]


def _drop_image(d):
    d["observations"] = []


def _overlap(d):
    model(d, "SURFACE_SEQUENCE")["surfaces"][1]["vertex_z_mm"] = "-1"


INVALID = [
    ("dispersion", _edit_material, "MATERIAL_DISPERSION_MISMATCH"),
    ("unlisted", _rename_material, "MATERIAL_NOT_LISTED"),
    ("absorption", lambda d: d["model_materials"][0].update(absorption_coefficient_per_mm="0.01"), "MATERIAL_ABSORPTION_MISMATCH"),
    ("band", lambda d: d["model_materials"][0]["valid_band_nm"].update(min_nm="500"), None),
    ("image", _drop_image, "IMAGE_PLANE_MISSING"),
    ("order", _overlap, None),
    ("schema", lambda d: d.update(project_schema_version="1.0"), "PROJECT_SCHEMA"),
]


@pytest.mark.parametrize("label, edit, code", INVALID, ids=[c[0] for c in INVALID])
def test_invalid_submissions(label, edit, code, project, challenge, table):
    document = project("achromat")
    edit(document)
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.status == INVALID_SUBMISSION
    if code:
        assert error.value.code == code


def _decentre(d):
    model(d, "COMPOUND")["members"][1]["pose"]["position_mm"][0] = 0.05


def _conic(d):
    model(d, "SURFACE_SEQUENCE")["surfaces"][0]["conic"] = "-0.5"


def _mirror(d):
    lens = d["components"][0]
    lens["optical_role"] = "mirror"


def _tilted_image(d):
    d["observations"][0]["pose"]["quaternion_wxyz"] = [0.9998477, 0.0174524, 0.0, 0.0]


OUT = [
    ("decentre", _decentre, "NOT_COAXIAL"),
    ("conic", _conic, "SURFACE_FORM"),
    ("mirror", _mirror, None),
    ("tilted-image", _tilted_image, "NOT_COAXIAL"),
    ("configurations", lambda d: d.update(configurations=[{"configuration_id": "a"}]), "CONFIGURATIONS"),
]


@pytest.mark.parametrize("label, edit, code", OUT, ids=[c[0] for c in OUT])
def test_out_of_scope_submissions(label, edit, code, project, challenge, table):
    document = project("achromat")
    edit(document)
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    # The Engine may refuse some of these edits outright; it must never be accepted.
    assert error.value.status in (OUT_OF_SCOPE, INVALID_SUBMISSION)
    if code:
        assert error.value.code == code
        assert error.value.status == OUT_OF_SCOPE


def test_not_json(tmp_path):
    path = tmp_path / "p.json"
    path.write_text("{not json")
    with pytest.raises(EvalError) as error:
        read_project(path)
    assert error.value.code == "PROJECT_NOT_JSON"
