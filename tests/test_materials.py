import pytest

from os_eval.materials import sellmeier_index


@pytest.mark.parametrize("material, nd", [("N-BK7", 1.5168), ("F2", 1.62004)])
def test_table_laws_reproduce_the_catalogue_d_line_index(table, material, nd):
    # Datasheet nd at 587.5618 nm, 5 decimals.
    assert sellmeier_index(table.get(material), 587.5618) == pytest.approx(nd, abs=2e-5)


def test_every_entry_has_positive_density_and_price(table):
    for entry in table.entries.values():
        assert entry.density_g_cm3 > 0 and entry.price_index > 0
