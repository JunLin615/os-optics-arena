import math

import numpy as np
import pytest

from os_eval import engine
from os_eval.optics import irradiance_sum


def test_irradiance_of_a_linear_map_is_the_inverse_determinant():
    rng = np.random.default_rng(1)
    pos = rng.normal(size=(50, 2))
    B = np.array([[50.0, 0.3], [-0.2, 52.0]])
    delta = 1e-4
    dl = pos + delta * B[:, 0]
    dm = pos + delta * B[:, 1]
    passes = np.ones(50, dtype=bool)
    passes[:5] = False
    assert irradiance_sum(pos, dl, dm, passes, delta) == pytest.approx(45 / abs(np.linalg.det(B)), rel=1e-6)


@pytest.mark.parametrize("n, overfill", [(17, 1.0), (17, 1.25), (11, 1.25)])
def test_pupil_grid_is_symmetric_and_contains_the_chief_ray(n, overfill):
    grid = engine.pupil_grid(n, overfill)
    assert any((grid == 0).all(axis=1))
    assert set(map(tuple, np.round(grid, 12))) == set(map(tuple, np.round(-grid, 12)))
    assert set(map(tuple, np.round(grid[:, ::-1], 12))) == set(map(tuple, np.round(grid, 12)))
    assert np.hypot(grid[:, 0], grid[:, 1]).max() <= overfill + 1e-12
    step = 2 / (n - 1)
    area_estimate = len(grid) * step * step
    assert area_estimate == pytest.approx(math.pi * overfill ** 2, rel=0.08)


def test_field_direction_and_quaternion_agree():
    for angle in (0.0, 2.1, 3.0, 20.0):
        L, M, N = engine.field_direction(angle)
        w, x, y, z = engine._quaternion_to((L, M, N))
        # rotate local +Z by the quaternion
        rotated = np.array([2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)])
        assert rotated == pytest.approx([L, M, N], abs=1e-15)
