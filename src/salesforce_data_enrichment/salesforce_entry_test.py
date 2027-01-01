from typing import Any

import pytest

from salesforce_data_enrichment.mailchimp_coordinates import Coordinates
from testing_helpers import US_ADDRESS, build_entry, build_geocode

COORDINATES = Coordinates(latitude=1.1, longitude=4.2)


# -------------------------------------------------------
# normalize
# -------------------------------------------------------


@pytest.mark.parametrize(
    "arg,expected",
    [
        ("US", "USA"),
        ("AG", "ATG"),
        ("United States", "USA"),
        ("India", "IND"),
        ("USA", "USA"),
        ("MEX", "MEX"),
        # Regression: "UK" used to become "GBA", which isn't a country.
        ("UK", "GBR"),
        ("GB", "GBR"),
        ("XK", "XKX"),
        # Regression: three-letter values used to be assumed valid.
        ("UAE", "ARE"),
        ("usa", "USA"),
        ("us", "USA"),
        ("united states", "USA"),
    ],
)
def test_normalize_country(arg: str, expected: str) -> None:
    entry = build_entry(country=arg)
    entry.normalize()
    assert entry.country == expected


@pytest.mark.parametrize("arg", ["ZZ", "ZZZ", "GBA", "Fake Country"])
def test_normalize_country_unrecognized_raises(arg: str) -> None:
    entry = build_entry(country=arg)
    with pytest.raises(ValueError):
        entry.normalize()


@pytest.mark.parametrize(
    "country,state,expected",
    [
        ("USA", "Arizona", "AZ"),
        ("USA", "AZ", "AZ"),
        ("USA", "arizona", "AZ"),
        ("USA", "az", "AZ"),
        ("USA", "United States Virgin Islands", "VI"),
        ("USA", "AE", "AE"),
        ("MEX", "Arizona", "Arizona"),
        ("MEX", "az", "az"),
    ],
)
def test_normalize_state(country: str, state: str, expected: str) -> None:
    entry = build_entry(country=country, state=state)
    entry.normalize()
    assert entry.state == expected


@pytest.mark.parametrize("arg", ["ZZ", "Fake State"])
def test_normalize_state_unrecognized_raises(arg: str) -> None:
    entry = build_entry(country="USA", state=arg)
    with pytest.raises(ValueError):
        entry.normalize()


@pytest.mark.parametrize(
    "arg,expected",
    [
        ("ST. PAUL", "St. Paul"),
        ("St. Paul", "St. Paul"),
        ("LEE'S SUMMIT", "Lee's Summit"),
        ("O'FALLON", "O'Fallon"),
        ("NYC", "NYC"),
        ("RYE", "Rye"),
    ],
)
def test_normalize_city_capitalization(arg: str, expected: str) -> None:
    entry = build_entry(city=arg)
    entry.normalize()
    assert entry.city == expected


@pytest.mark.parametrize(
    "country,zip,expected",
    [
        ("USA", "11370-2314", "11370"),
        ("USA", "113702314", "11370"),
        ("USA", "07087-6603", "07087"),
        ("USA", "070876603", "07087"),
        ("USA", "11370", "11370"),
        ("USA", None, None),
        ("MEX", "11370-54", "11370-54"),
    ],
)
def test_normalize_zip_code_length(
    country: str, zip: str | None, expected: str | None
) -> None:
    entry = build_entry(country=country, zipcode=zip)
    entry.normalize()
    assert entry.zipcode == expected


@pytest.mark.parametrize("zip", ["1137", "1137023", "abcde", "113a2"])
def test_normalize_zip_code_invalid_raises(zip: str) -> None:
    entry = build_entry(country="USA", zipcode=zip)
    with pytest.raises(ValueError) as exc_info:
        entry.normalize()
    assert "stored in Salesforce" in str(exc_info.value)
    assert zip not in str(exc_info.value)


_US_ZIP_TO_CITY_STATE = {"11370": ("East Elmhurst", "NY")}


# -------------------------------------------------------
# infer_us_country
# -------------------------------------------------------


@pytest.mark.parametrize(
    "country,zip,state,expected",
    [
        (None, "11370", "NY", "USA"),
        (None, "11370-2314", "new york", "USA"),
        ("", "11370", "NY", "USA"),
        # The zip is real, but it isn't in this state.
        (None, "11370", "AZ", None),
        # Mexico also uses five-digit postal codes.
        (None, "11370", "Ciudad de México", None),
        (None, "11370", None, None),
        (None, None, "NY", None),
        (None, "00000", "NY", None),
        (None, "SW1A 1AA", "NY", None),
        ("MEX", "11370", "NY", "MEX"),
    ],
)
def test_infer_us_country(
    country: str | None, zip: str | None, state: str | None, expected: str | None
) -> None:
    entry = build_entry(country=country, zipcode=zip, state=state)
    entry.infer_us_country(_US_ZIP_TO_CITY_STATE)
    assert entry.country == expected


# -------------------------------------------------------
# populate_via_us_zipcode
# -------------------------------------------------------


@pytest.mark.parametrize(
    "country,zip,expected_state,expected_city",
    [
        ("USA", "11370", "NY", "East Elmhurst"),
        ("MEX", "11370", None, None),
        ("USA", "00000", None, None),  # zip not in the lookup table
    ],
)
def test_populate_via_zipcode(
    country: str, zip: str, expected_state: str | None, expected_city: str | None
) -> None:
    entry = build_entry(country=country, zipcode=zip)
    entry.populate_via_us_zipcode(_US_ZIP_TO_CITY_STATE)
    assert entry.state == expected_state
    assert entry.city == expected_city


def test_populate_via_zipcode_does_not_overwrite_existing_city_and_state() -> None:
    entry = build_entry(country="USA", zipcode="11370", city="Flushing", state="NY")
    entry.populate_via_us_zipcode(_US_ZIP_TO_CITY_STATE)
    assert entry.city == "Flushing"
    assert entry.state == "NY"


@pytest.mark.parametrize(
    "city,state,expected_city,expected_state",
    [
        ("Flushing", None, "Flushing", "NY"),
        (None, "NY", "East Elmhurst", "NY"),
        # The zip isn't in this state, so its city isn't either.
        (None, "AZ", None, "AZ"),
    ],
)
def test_populate_via_zipcode_only_fills_blanks(
    city: str | None,
    state: str | None,
    expected_city: str | None,
    expected_state: str,
) -> None:
    entry = build_entry(country="USA", zipcode="11370", city=city, state=state)
    entry.populate_via_us_zipcode(_US_ZIP_TO_CITY_STATE)
    assert (entry.city, entry.state) == (expected_city, expected_state)


# -------------------------------------------------------
# infer_via_coordinates
# -------------------------------------------------------


def test_infer_via_coordinates() -> None:
    entry = build_entry()
    original = entry.model_copy()
    inferred = entry.infer_via_coordinates(COORDINATES, build_geocode())
    assert inferred is not None
    assert inferred.city == "New York"
    assert inferred.zipcode == "11370"
    assert inferred.latitude == 1.1
    assert inferred.longitude == 4.2
    # Raw Nominatim values; normalize() converts these to "USA" and "NY" afterwards.
    assert inferred.country == "US"
    assert inferred.state == "New York"
    assert entry == original


def test_infer_via_coordinates_skips_when_street_is_known() -> None:
    """We can't tell if the street is at the coordinates, so don't guess its city."""
    reverse_fn = build_geocode()
    entry = build_entry(street="123 Fake St")
    assert entry.infer_via_coordinates(COORDINATES, reverse_fn) is None
    assert not reverse_fn.called


@pytest.mark.parametrize(
    "country,zip,city,state,should_geocode",
    [
        # USA: a zip alone is enough (metro CSV / local DB cover the rest).
        ("USA", "11370", None, None, False),
        # USA: city + state is enough for the metro lookup.
        ("USA", None, "Flushing", "NY", False),
        # USA: city alone can't find a metro without state or zip.
        ("USA", None, "Flushing", None, True),
        # USA: state alone can't find a metro without city or zip.
        ("USA", None, None, "NY", True),
        # Non-USA: city + country is enough; metro never applies there.
        ("GB", None, "London", None, False),
        # Non-USA: a zip alone can't fill in city without geocoding (no local DB).
        ("GB", "SW1A 1AA", None, None, True),
        # Non-USA: country alone can't fill in city without geocoding.
        ("GB", None, None, None, True),
    ],
)
def test_infer_via_coordinates_geocode_guard(
    country: str,
    zip: str | None,
    city: str | None,
    state: str | None,
    should_geocode: bool,
) -> None:
    reverse_fn = build_geocode()
    entry = build_entry(country=country, zipcode=zip, city=city, state=state)
    inferred = entry.infer_via_coordinates(COORDINATES, reverse_fn)

    assert reverse_fn.called == should_geocode
    assert (inferred is not None) == should_geocode


def test_infer_via_coordinates_skips_when_no_coordinates() -> None:
    """Most contacts have no Mailchimp coordinates; they must not cost a lookup."""
    reverse_fn = build_geocode()
    entry = build_entry()
    assert entry.infer_via_coordinates(None, reverse_fn) is None
    assert not reverse_fn.called


@pytest.mark.parametrize(
    "addr_key",
    ["city", "town", "municipality", "village", "hamlet"],
)
def test_infer_via_coordinates_city_fallback(addr_key: str) -> None:
    reverse_fn = build_geocode(
        {
            "country_code": "us",
            "state": "New York",
            addr_key: "Small Place",
            "postcode": "11370",
        }
    )
    entry = build_entry()
    inferred = entry.infer_via_coordinates(COORDINATES, reverse_fn)
    assert inferred is not None
    assert inferred.city == "Small Place"


@pytest.mark.parametrize(
    "addr_key",
    ["state", "region", "state_district", "county"],
)
def test_infer_via_coordinates_state_fallback(addr_key: str) -> None:
    reverse_fn = build_geocode(
        {
            "country_code": "gb",
            addr_key: "Some Region",
            "city": "London",
            "postcode": "SW1A 1AA",
        }
    )
    entry = build_entry()
    inferred = entry.infer_via_coordinates(COORDINATES, reverse_fn)
    assert inferred is not None
    assert inferred.state == "Some Region"


@pytest.mark.parametrize("addr_key", ["region", "state_district", "county"])
def test_infer_via_coordinates_ignores_us_state_fallbacks(addr_key: str) -> None:
    """A US county or district is not a valid MailingState, so it must be dropped."""
    reverse_fn = build_geocode(
        {"country_code": "us", addr_key: "Queens County", "postcode": "11370"}
    )
    entry = build_entry()
    inferred = entry.infer_via_coordinates(COORDINATES, reverse_fn)
    assert inferred is not None
    assert inferred.state is None


def test_infer_via_coordinates_skips_when_geocode_returns_none() -> None:
    entry = build_entry()
    reverse_fn = build_geocode(address=None)
    assert entry.infer_via_coordinates(COORDINATES, reverse_fn) is None


def test_infer_via_coordinates_skips_when_no_postcode_found() -> None:
    entry = build_entry()
    reverse_fn = build_geocode({"city": "New York"})
    assert entry.infer_via_coordinates(COORDINATES, reverse_fn) is None


@pytest.mark.parametrize("missing_key", ["city", "state"])
def test_infer_via_coordinates_skips_malformed_us_zip_without_city_and_state(
    missing_key: str,
) -> None:
    """Without a zip, city and state are both needed to find the metro area."""
    address = {**US_ADDRESS, "postcode": "11370:11372"}
    del address[missing_key]
    entry = build_entry(country="USA")
    assert entry.infer_via_coordinates(COORDINATES, build_geocode(address)) is None


# -------------------------------------------------------
# fill_blanks
# -------------------------------------------------------

_INFERRED = build_entry(
    city="Tempe",
    country="USA",
    latitude=1.1,
    longitude=4.2,
    zipcode="85281",
    state="AZ",
    metro="Phoenix-Mesa-Chandler",
)


@pytest.mark.parametrize(
    "known",
    [
        {},
        {"country": "USA"},
        {"country": "united states", "state": "AZ"},
        # Without a country, normalize() can't tell that these are US values.
        {"state": "Arizona"},
        {"zipcode": "85281-1234"},
        {"city": "TEMPE"},
        {"metro": "Phoenix-Mesa-Chandler"},
        {"latitude": 1.1, "longitude": 4.2},
        {"city": ""},
    ],
)
def test_fill_blanks_when_known_data_agrees(known: dict[str, Any]) -> None:
    entry = build_entry(**known)
    entry.fill_blanks(_INFERRED)
    expected = {k: v for k, v in known.items() if v}
    assert entry == _INFERRED.model_copy(update=expected)


@pytest.mark.parametrize(
    "known",
    [
        {"country": "MEX"},
        {"state": "CA"},
        # Not a US state, so it can't be normalized.
        {"state": "Ontario"},
        {"zipcode": "85282"},
        {"zipcode": "SW1A 1AA"},
        {"city": "Phoenix"},
        {"street": "123 Fake St"},
        {"metro": "New York-Newark-Jersey City"},
        {"latitude": 9.9, "longitude": 4.2},
        # One match doesn't make up for a mismatch.
        {"country": "USA", "state": "AZ", "city": "Phoenix"},
    ],
)
def test_fill_blanks_does_nothing_when_known_data_disagrees(
    known: dict[str, Any],
) -> None:
    entry = build_entry(**known)
    original = entry.model_copy()
    entry.fill_blanks(_INFERRED)
    assert entry == original


def test_fill_blanks_does_nothing_when_known_field_was_not_inferred() -> None:
    """A rural zip code has no metro area, so it doesn't match a known one."""
    entry = build_entry(metro="Phoenix-Mesa-Chandler")
    original = entry.model_copy()
    entry.fill_blanks(_INFERRED.model_copy(update={"metro": None}))
    assert entry == original


# -------------------------------------------------------
# update_us_metro_area
# -------------------------------------------------------


@pytest.mark.parametrize(
    "country,zip,city,state,original,expected",
    [
        pytest.param("USA", "11370", "Flushing", "NY", None, "My Metro", id="zip"),
        pytest.param("USA", None, "Tempe", "AZ", None, "My Metro", id="city"),
        pytest.param("USA", "11370", None, None, "Old Metro", "My Metro", id="moved"),
        pytest.param("USA", "05847", None, None, "Old Metro", None, id="rural zip"),
        pytest.param(
            "USA", "05847", "Tempe", "AZ", "Old Metro", None, id="zip beats city"
        ),
        pytest.param(
            "USA", "99999", "Tempe", "AZ", "Old Metro", "Old Metro", id="unknown zip"
        ),
        pytest.param(
            "USA", None, "Lowell", "VT", "Old Metro", "Old Metro", id="unknown city"
        ),
        pytest.param(
            "USA", None, None, None, "Old Metro", "Old Metro", id="no address"
        ),
        pytest.param("CAN", None, "Toronto", "ON", "Old Metro", None, id="abroad"),
        pytest.param(
            "CAN", None, "Toronto", "ON", "Toronto", "Toronto", id="non-US metro"
        ),
        pytest.param("MEX", "11370", "Tempe", "AZ", None, None, id="foreign zip"),
        pytest.param(
            "PRI", "00901", "San Juan", "PR", "Old Metro", "Old Metro", id="Puerto Rico"
        ),
        pytest.param(
            None, "11370", "Flushing", "NY", "Old Metro", "Old Metro", id="no country"
        ),
    ],
)
def test_update_metro_area(
    country: str | None,
    zip: str | None,
    city: str | None,
    state: str | None,
    original: str | None,
    expected: str | None,
) -> None:
    entry = build_entry(
        country=country, zipcode=zip, city=city, state=state, metro=original
    )
    entry.update_us_metro_area(
        us_zip_to_city_state={"11370": ("Flushing", "NY"), "05847": ("Lowell", "VT")},
        us_zip_to_metro={"11370": "My Metro", "10001": "Old Metro"},
        us_city_and_state_to_metro={("Tempe", "AZ"): "My Metro"},
    )
    assert entry.metro == expected


# -------------------------------------------------------
# compute_changes
# -------------------------------------------------------


def test_compute_changes_empty_when_unmodified() -> None:
    entry = build_entry()
    assert not entry.compute_changes(entry.model_dump(by_alias=True))


def test_compute_changes_reports_modified_fields() -> None:
    entry = build_entry()
    original = entry.model_dump(by_alias=True)

    entry.city = "My City"
    entry.zipcode = "11370"

    assert entry.compute_changes(original) == {
        "MailingCity": "My City",
        "MailingPostalCode": "11370",
    }


def test_compute_changes_is_relative_to_the_given_dump() -> None:
    entry = build_entry()
    original = entry.model_dump(by_alias=True)
    entry.city = "My City"
    intermediate = entry.model_dump(by_alias=True)

    entry.country = "USA"

    assert entry.compute_changes(original) == {
        "MailingCity": "My City",
        "MailingCountry": "USA",
    }
    assert entry.compute_changes(intermediate) == {"MailingCountry": "USA"}


def test_compute_changes_includes_cleared_fields() -> None:
    """Nulling a field is a real change that must be written back."""
    entry = build_entry(street="123 Fake St")
    original = entry.model_dump(by_alias=True)

    entry.street = None

    assert entry.compute_changes(original) == {"MailingStreet": None}


def test_compute_changes_includes_float_coordinates() -> None:
    entry = build_entry()
    original = entry.model_dump(by_alias=True)

    entry.latitude = 1.1

    assert entry.compute_changes(original) == {"MailingLatitude": 1.1}
