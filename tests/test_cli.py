import json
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
