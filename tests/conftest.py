import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from os_eval.challenge import load_challenge  # noqa: E402
from os_eval.materials import load_material_table  # noqa: E402

CHALLENGE = ROOT / "challenges" / "a1-dev-achromat" / "challenge.json"
FIXTURES = ROOT / "fixtures" / "a1"


@pytest.fixture(scope="session")
def challenge():
    return load_challenge(CHALLENGE)


@pytest.fixture(scope="session")
def table():
    return load_material_table(ROOT / "data" / "osdes" / "materials-dev.json")


@pytest.fixture
def project():
    """A fresh copy of a fixture Project by name."""
    cache = {}

    def load(name):
        if name not in cache:
            cache[name] = json.loads((FIXTURES / name / "project.json").read_text())
        return copy.deepcopy(cache[name])

    return load
