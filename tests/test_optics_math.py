import math

import numpy as np
import pytest

from os_eval import engine
from os_eval import illumination


@pytest.mark.parametrize("offset", [0.0, 0.3, 0.7])
def test_polar_quadrature_integrates_over_an_off_centre_disc(offset):
    """A unit disc whose centre is ``offset`` from the quadrature origin: area pi and first moment pi * offset."""
    phi = illumination.azimuths()
    # Edge of the disc |p - (offset, 0)| = 1 along each azimuth from the origin.
    edge = offset * np.cos(phi) + np.sqrt(1.0 - (offset * np.sin(phi)) ** 2)
    r = illumination.radii(edge)
    x = r * np.cos(phi)[:, None]
    assert illumination.polar_integral(edge, np.ones_like(r)) == pytest.approx(math.pi, rel=1e-12)
    assert illumination.polar_integral(edge, x) == pytest.approx(math.pi * offset, abs=1e-12)
    assert illumination.polar_integral(edge, 1.0 + 0.1 * x * x) == pytest.approx(math.pi * (1 + 0.1 * (0.25 + offset ** 2)), rel=1e-12)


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
