import copy
import json

import pytest

from os_eval.challenge import challenge_json_schema, load_challenge
from conftest import CHALLENGE


def document():
    return json.loads(CHALLENGE.read_text())


def test_development_challenge_loads_with_a_stable_digest(challenge):
    again = load_challenge(document())
    assert again.sha256 == challenge.sha256
    assert challenge.challenge.conditions.fields[0].angle_deg == 0
    assert {c.component_id for c in challenge.challenge.components} == {"image_quality", "size", "cost", "yield", "dfx"}


def test_key_order_does_not_change_the_digest(challenge):
    reordered = dict(reversed(list(document().items())))
    assert load_challenge(reordered).sha256 == challenge.sha256


@pytest.mark.parametrize("edit, fragment", [
    (lambda d: d.update(unknown=1), "Extra inputs"),
    (lambda d: d["constraints"].append({"constraint_id": "x", "metric": "no_such_metric", "max": 1}), "unknown metric"),
    (lambda d: d["constraints"].append({"constraint_id": "y", "metric": "efl_mm"}), "min, max or both"),
    (lambda d: d["sampling"].update(pupil_grid=16), "odd"),
    (lambda d: d["sampling"].update(psf_samples=255), "multiple of 2"),
    (lambda d: d["conditions"]["fields"][1].update(field_id="F0-P"), "pattern"),
    (lambda d: d["conditions"]["fields"][1].update(field_id="LENS"), "reserved"),
    (lambda d: d["conditions"]["fields"].reverse(), "axis"),
    (lambda d: d["conditions"].update(primary_wavelength_nm=550.0), "primary"),
    (lambda d: d["components"][0].update(best=0.1), "distinct"),
    (lambda d: d["tolerance"].update(criterion_max_um=0.0), "greater than 0"),
    (lambda d: d.update(schema="os-eval.challenge.v0"), "schema"),
])
def test_malformed_challenges_are_refused(edit, fragment):
    doc = document()
    edit(doc)
    with pytest.raises(ValueError, match=fragment):
        load_challenge(doc)


def test_json_schema_is_exported():
    schema = challenge_json_schema()
    assert schema["title"] == "Challenge"
    assert "conditions" in schema["properties"]


@pytest.mark.parametrize("value", ["4", True, 4.5])
def test_types_are_not_coerced(value):
    doc = document()
    doc["submission"]["max_lens_elements"] = value
    with pytest.raises(ValueError):
        load_challenge(doc)


def test_non_finite_numbers_are_refused(tmp_path):
    text = CHALLENGE.read_text().replace('"temperature_c": 20.0', '"temperature_c": NaN')
    path = tmp_path / "c.json"
    path.write_text(text)
    with pytest.raises(ValueError, match="non-finite"):
        load_challenge(path)


def test_material_table_digest_is_bound():
    doc = document()
    doc["submission"]["material_table_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="material_table_sha256"):
        load_challenge(doc)
