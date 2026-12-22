import json

import pytest
import subprocess
import sys

from conftest import FIXTURES, ROOT


def run(*args):
    return subprocess.run([sys.executable, "-m", "os_eval", *args], cwd=ROOT, capture_output=True, text=True)


def test_measure_reports_an_invalid_input_with_its_exit_code(tmp_path):
    bad = tmp_path / "p.json"
    bad.write_text("{}")
    result = run("measure", str(bad), "--json", "-")
    assert result.returncode == 2
    assert json.loads(result.stdout)["status"] == "INVALID_SUBMISSION"


def test_measure_refuses_a_bad_challenge(tmp_path):
    bad = tmp_path / "c.json"
    bad.write_text('{"schema": "os-eval.challenge.v1"}')
    result = run("measure", str(FIXTURES / "singlet" / "project.json"), "--challenge", str(bad))
    assert result.returncode == 64


def test_measure_reports_every_metric_of_a_fixture_as_json():
    result = run("measure", str(FIXTURES / "achromat" / "project.json"), "--json", "-")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["status"] == "MEASURED"
    states = {k: v["state"] for k, v in report["metrics"].items()}
    assert states.pop("min_air_gap_mm") == "UNAVAILABLE"          # a cemented doublet has no air gap
    assert set(states.values()) == {"VALID"}
    assert report["metrics"]["f_number"]["value"] == pytest.approx(5.0, rel=1e-6)
    assert len(report["fields"]) == 3


def test_evaluate_reports_an_invalid_input_with_its_exit_code(tmp_path):
    bad = tmp_path / "p.json"
    bad.write_text("[]")
    result = run("evaluate", str(bad), "--json", "-")
    assert result.returncode == 2
    record = json.loads(result.stdout)
    assert (record["schema"], record["status"], record["total"]) == ("os-eval.result.v1", "INVALID_SUBMISSION", None)
