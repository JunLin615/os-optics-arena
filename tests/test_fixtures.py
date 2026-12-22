import subprocess
import sys

from conftest import ROOT


def test_committed_fixtures_match_a_fresh_engine_import():
    result = subprocess.run([sys.executable, str(ROOT / "tools" / "build_fixtures.py"), "--check"],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_fixture_licence_notice_is_present():
    notice = (ROOT / "fixtures" / "a1" / "README.md").read_text()
    assert "MIT" in notice
