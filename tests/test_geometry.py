import math

import pytest

from os_eval.geometry import Piece, Surface


def cap_volume(radius, a):
    """Volume between a spherical cap of signed radius ``radius`` and its chord plane out to ``a``: pi h^2 (3R - h) / 3."""
    R = abs(radius)
    h = R - math.sqrt(R * R - a * a)
    return math.pi * h * h * (3 * R - h) / 3


@pytest.mark.parametrize("radius", [30.0, 80.0, 1000.0])
def test_plano_convex_volume_matches_the_spherical_cap(radius):
    a, tc = 6.0, 4.0
    front = Surface("S1", 0.0, radius, 5.0, None)
    back = Surface("S2", tc, None, 5.0, None)
    piece = Piece("L", "L", "N-BK7", front, back, a, False, False)
    h = radius - math.sqrt(radius * radius - a * a)
    expected = math.pi * a * a * (tc - h) + cap_volume(radius, a)
    assert piece.volume_mm3 == pytest.approx(expected, rel=1e-12)
    assert piece.edge_thickness_mm == pytest.approx(tc - h, rel=1e-12)


def test_biconcave_volume_adds_both_caps():
    a = 5.0
    front = Surface("S1", 0.0, -40.0, 4.0, None)   # rim bends towards -Z: thicker at the edge
    back = Surface("S2", 3.0, 25.0, 4.0, None)     # rim bends towards +Z: thicker at the edge
    piece = Piece("L", "L", "F2", front, back, a, False, False)
    def ring(radius):  # volume between the vertex tangent plane and the surface out to a: cylinder minus cap
        h = abs(radius) - math.sqrt(radius * radius - a * a)
        return math.pi * a * a * h - cap_volume(radius, a)
    expected = math.pi * a * a * 3.0 + ring(-40.0) + ring(25.0)
    assert piece.volume_mm3 == pytest.approx(expected, rel=1e-12)


def test_surface_edge_radius_flattens_the_rim():
    s = Surface("S", 0.0, 20.0, 4.0, 5.0)
    assert float(s.sag(6.0)) == pytest.approx(float(s.sag(5.0)))
    assert float(s.sag(0.0)) == 0.0


def test_stop_crossing_between_adjacent_samples_is_refused():
    from os_eval.errors import EvalError
    from os_eval.geometry import Element, LensGeometry, Stop
    from os_eval.intake import _check_layout

    front = Surface("S1", 0.0, 20.0, 4.0, None)
    back = Surface("S2", 1e-5, 20.0, 4.0, None)
    piece = Piece("L", "L", "F2", front, back, 5.0, False, False)
    element = Element("L", (front, back), (piece,), 5.0)
    z = float(front.z_at(5 * 3000.5 / 4096))
    with pytest.raises(EvalError, match="STOP_PLATE_CROSSES_GLASS"):
        _check_layout(LensGeometry([element], Stop("STOP", z, 2.0, 5.0), 10.0))
    _check_layout(LensGeometry([element], Stop("STOP", z, 2.0, 3.0), 10.0))


def test_large_radius_sag_has_no_cancellation():
    s = Surface("S", 0.0, 1e9, 1.0, None)
    assert float(s.sag(1.0)) == pytest.approx(1.0 / (2e9), rel=1e-12)


@pytest.mark.parametrize("edge, radius", [(4.0, 8.0), (6.0, 6.6001)])
def test_volume_is_exact_with_a_flattened_rim(edge, radius):
    from scipy.integrate import quad
    a = 6.6
    front = Surface("S1", 0.0, radius, 3.5, edge)
    back = Surface("S2", 6.0, None, 3.5, None)
    piece = Piece("L", "L", "N-BK7", front, back, a, False, False)
    inner, _ = quad(lambda r: r * (0.0 - float(front.sag(r))), 0.0, a, points=[edge], epsabs=0, epsrel=1e-13, limit=200)
    expected = math.pi * a * a * 6.0 + 2.0 * math.pi * inner
    assert piece.volume_mm3 == pytest.approx(expected, rel=1e-12)
