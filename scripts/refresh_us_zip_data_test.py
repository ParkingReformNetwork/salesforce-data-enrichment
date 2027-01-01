import pytest
from refresh_us_zip_data import (
    ZipCode,
    map_city_to_metro,
    map_residents_to_metro,
    map_zip_to_metro,
    parse_census_population,
    parse_geonames,
)

# GeoNames' files are tab-separated with no header: country, zip, city, state name,
# state code, county name, county code, then columns we don't use.


def _row(zipcode: str, city: str, state_code: str, county_code: str = "") -> str:
    return f"US\t{zipcode}\t{city}\tState\t{state_code}\tCounty\t{county_code}\t\t\t1.1\t4.2"


def test_parse_geonames() -> None:
    us_txt = "\n".join(
        [_row("85281", "Tempe", "AZ", "013"), _row("11370", "East Elmhurst", "NY")]
    )
    assert parse_geonames(us_txt) == [
        ZipCode("11370", "East Elmhurst", "NY", ""),
        ZipCode("85281", "Tempe", "AZ", "013"),
    ]


def test_parse_geonames_puerto_rico() -> None:
    """Its regions are counties, whereas the region of a US row is the state."""
    pr_txt = "PR\t00601\tAdjuntas\tAdjuntas\t001\t\t\t\t\t18.1\t-66.7"
    assert parse_geonames(pr_txt) == [ZipCode("00601", "Adjuntas", "PR", "001")]


def test_parse_geonames_keeps_first_of_duplicate_zips() -> None:
    """Two military bases in Hawaii have both a civilian and a military row."""
    us_txt = "\n".join(
        [_row("96860", "Jbphh", "HI", "003"), _row("96860", "FPO AA", "")]
    )
    assert parse_geonames(us_txt) == [ZipCode("96860", "Jbphh", "HI", "003")]


@pytest.mark.parametrize(
    "zipcode,geonames_city,city,state",
    [
        ("09012", "APO AE", "APO", "AE"),
        ("34002", "APO AA", "APO", "AA"),
        # GeoNames mislabels the Pacific as "AA", which is the Americas.
        ("96201", "APO AA", "APO", "AP"),
        ("96602", "FPO AA", "FPO", "AP"),
    ],
)
def test_parse_geonames_splits_military_addresses(
    zipcode: str, geonames_city: str, city: str, state: str
) -> None:
    """GeoNames leaves the state blank for military zip codes."""
    us_txt = _row(zipcode, geonames_city, "")
    assert parse_geonames(us_txt) == [ZipCode(zipcode, city, state, "")]


def test_parse_geonames_rejects_other_blank_states() -> None:
    with pytest.raises(ValueError, match="11370"):
        parse_geonames(_row("11370", "East Elmhurst", ""))


def test_parse_census_population() -> None:
    census_txt = (
        "ZCTA5,STATE,COUNTY,GEOID,POPPT,HUPT\n"
        "78574,48,215,48215,57000,1\n"
        "78574,48,489,48489,71,1\n"
        "77201,48,201,48201,0,0\n"
    )
    assert parse_census_population(census_txt) == {
        "78574": {"48215": 57000, "48489": 71}
    }


def test_map_residents_to_metro() -> None:
    population = {
        # B has the largest county, but A has more residents across its two counties.
        "00001": {"01001": 30, "01003": 30, "01005": 40},
        "00002": {"01001": 10, "01999": 90},
    }
    county_fips_to_metro = {"01001": "A", "01003": "A", "01005": "B"}
    assert map_residents_to_metro(population, county_fips_to_metro) == {
        "00001": "A",
        "00002": "",
    }


def test_map_zip_to_metro_prefers_residents_then_city_then_county() -> None:
    zip_codes = [
        ZipCode("00001", "Mission", "TX", "489"),
        ZipCode("00002", "Mission", "TX", "489"),
        ZipCode("00003", "Raymondville", "TX", "489"),
        # A blank metro is a real answer, so it must not fall through to the county.
        ZipCode("00004", "Rural", "TX", "489"),
        # The same county code in another state is a different county.
        ZipCode("00005", "Valentine", "NE", "489"),
        ZipCode("09012", "APO", "AE", ""),
    ]
    assert map_zip_to_metro(
        zip_codes,
        residents_zip_to_metro={"00001": "McAllen", "00004": ""},
        residents_city_to_metro={("Mission", "TX"): "McAllen", ("Rural", "TX"): ""},
        county_to_metro={("TX", "489"): "Raymondville"},
        ct_zip_to_county={},
    ) == {
        "00001": "McAllen",
        "00002": "McAllen",
        "00003": "Raymondville",
        "00004": "",
        "00005": "",
        "09012": "",
    }


def test_map_zip_to_metro_uses_the_old_connecticut_counties() -> None:
    zip_codes = [
        ZipCode("06404", "Botsford", "CT", "190"),
        # Without an old county, there's no metro, rather than a wrong one.
        ZipCode("06999", "New Zip", "CT", "001"),
    ]
    county_to_metro = {("CT", "001"): "Bridgeport"}
    assert map_zip_to_metro(zip_codes, {}, {}, county_to_metro, {"06404": "001"}) == {
        "06404": "Bridgeport",
        "06999": "",
    }


def test_map_city_to_metro_picks_the_metro_with_the_most_residents() -> None:
    zip_codes = [
        ZipCode("00001", "Springfield", "MA", ""),
        ZipCode("00002", "Springfield", "MA", ""),
        ZipCode("00003", "Springfield", "MA", ""),
        ZipCode("00004", "Springfield", "IL", ""),
        ZipCode("00005", "Mostly Rural", "IL", ""),
        ZipCode("00006", "Mostly Rural", "IL", ""),
        ZipCode("00007", "Unknown", "IL", ""),
    ]
    zip_to_metro = {
        "00001": "A",
        "00002": "B",
        "00003": "B",
        "00004": "C",
        "00005": "C",
        "00006": "",
    }
    population = {"00001": {"1": 60, "2": 40}, "00002": {"1": 50}, "00006": {"1": 9}}
    assert map_city_to_metro(zip_codes, zip_to_metro, population) == {
        ("Springfield", "MA"): "A",
        # Nobody lives in its only zip code.
        ("Springfield", "IL"): "C",
        ("Mostly Rural", "IL"): "",
    }
