import pytest
from refresh_us_zip_data import parse_zip_to_city_state

# GeoNames' US.txt is tab-separated with no header:
# country, zip, city, state name, state code, then columns we don't use.


def _row(zipcode: str, city: str, state_code: str) -> str:
    return f"US\t{zipcode}\t{city}\tState Name\t{state_code}\textra\tcolumns\there"


def test_parse_zip_to_city_state() -> None:
    us_txt = "\n".join(
        [_row("11370", "East Elmhurst", "NY"), _row("85281", "Tempe", "AZ")]
    )
    assert parse_zip_to_city_state(us_txt) == {
        "11370": ("East Elmhurst", "NY"),
        "85281": ("Tempe", "AZ"),
    }


def test_parse_zip_to_city_state_keeps_first_of_duplicate_zips() -> None:
    """Two military bases in Hawaii have both a civilian and a military row."""
    us_txt = "\n".join([_row("96860", "Jbphh", "HI"), _row("96860", "FPO AA", "")])
    assert parse_zip_to_city_state(us_txt) == {"96860": ("Jbphh", "HI")}


@pytest.mark.parametrize(
    "zipcode,geonames_city,expected",
    [
        ("09012", "APO AE", ("APO", "AE")),
        ("34002", "APO AA", ("APO", "AA")),
        # GeoNames mislabels the Pacific as "AA", which is the Americas.
        ("96201", "APO AA", ("APO", "AP")),
        ("96602", "FPO AA", ("FPO", "AP")),
    ],
)
def test_parse_zip_to_city_state_splits_military_addresses(
    zipcode: str, geonames_city: str, expected: tuple[str, str]
) -> None:
    """GeoNames leaves the state blank for military zip codes."""
    us_txt = _row(zipcode, geonames_city, "")
    assert parse_zip_to_city_state(us_txt) == {zipcode: expected}


def test_parse_zip_to_city_state_rejects_other_blank_states() -> None:
    with pytest.raises(ValueError, match="11370"):
        parse_zip_to_city_state(_row("11370", "East Elmhurst", ""))


def test_parse_zip_to_city_state_ignores_trailing_columns() -> None:
    """Only the first five columns are used, and GeoNames may add more."""
    us_txt = "US\t11370\tEast Elmhurst\tNew York\tNY\t" + "\t".join(["x"] * 10)
    assert parse_zip_to_city_state(us_txt) == {"11370": ("East Elmhurst", "NY")}
