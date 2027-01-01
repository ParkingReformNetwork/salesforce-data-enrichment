"""Tests for the order of operations in the enrichment pipeline."""

from typing import Any
from unittest.mock import Mock

import pytest

from salesforce_data_enrichment.enrich import enrich_entry
from salesforce_data_enrichment.mailchimp_coordinates import Coordinates
from salesforce_data_enrichment.salesforce_entry import SalesforceEntry
from testing_helpers import US_ADDRESS, build_entry, build_geocode

COORDINATES = Coordinates(latitude=1.1, longitude=4.2)

US_ZIP_TO_CITY_STATE = {"11370": ("East Elmhurst", "NY"), "05847": ("Lowell", "VT")}
US_ZIP_TO_METRO = {"11370": "New York-Newark-Jersey City"}
US_CITY_AND_STATE_TO_METRO = {("Tempe", "AZ"): "Phoenix-Mesa-Chandler"}


def enrich(
    entry: SalesforceEntry,
    coordinates: Coordinates | None,
    reverse_geocode: Mock | None = None,
) -> None:
    enrich_entry(
        entry,
        coordinates,
        reverse_geocode if reverse_geocode is not None else build_geocode(),
        US_ZIP_TO_CITY_STATE,
        US_ZIP_TO_METRO,
        US_CITY_AND_STATE_TO_METRO,
    )


def test_normalizes_geocoded_country_and_state() -> None:
    """Nominatim returns "us" and "New York"; Salesforce wants "USA" and "NY"."""
    entry = build_entry()
    enrich(entry, coordinates=COORDINATES)
    assert entry.country == "USA"
    assert entry.state == "NY"
    assert entry.city == "New York"


def test_metro_is_derived_from_the_geocoded_zip() -> None:
    """The metro lookup depends on a zip that only geocoding could supply."""
    entry = build_entry()
    enrich(entry, coordinates=COORDINATES)
    assert entry.zipcode == "11370"
    assert entry.metro == "New York-Newark-Jersey City"


def test_metro_lookup_uses_the_normalized_zip() -> None:
    """A zip+4 must be shortened to 5 digits before the metro lookup, not after."""
    entry = build_entry()
    enrich(
        entry,
        coordinates=COORDINATES,
        reverse_geocode=build_geocode(
            {"country_code": "us", "state": "New York", "postcode": "11370-2314"}
        ),
    )
    assert entry.zipcode == "11370"
    assert entry.metro == "New York-Newark-Jersey City"


@pytest.mark.parametrize("postcode", ["11370:11372", "11370;11372", "NY 11370"])
def test_malformed_us_zip_from_geocode_does_not_fail_the_record(postcode: str) -> None:
    """Regression: these used to raise in normalize(), as if Salesforce had a bad zip."""
    entry = build_entry()
    enrich(
        entry,
        coordinates=COORDINATES,
        reverse_geocode=build_geocode(
            {**US_ADDRESS, "city": "Tempe", "state": "Arizona", "postcode": postcode}
        ),
    )
    assert entry.zipcode is None
    assert entry.city == "Tempe"
    assert entry.state == "AZ"
    assert entry.country == "USA"
    assert entry.metro == "Phoenix-Mesa-Chandler"


def test_us_county_from_geocode_does_not_fail_the_record() -> None:
    """Regression: a county name is not a valid state and used to raise in normalize().

    The zip lookup supplies the real state instead.
    """
    entry = build_entry()
    enrich(
        entry,
        coordinates=COORDINATES,
        reverse_geocode=build_geocode(
            {"country_code": "us", "county": "Queens County", "postcode": "11370"}
        ),
    )
    assert entry.state == "NY"
    assert entry.city == "East Elmhurst"
    assert entry.metro == "New York-Newark-Jersey City"


def test_geocoded_city_is_not_overwritten_by_the_zip_lookup() -> None:
    """Geocoding is more precise than the zip database, so it wins."""
    entry = build_entry()
    enrich(entry, coordinates=COORDINATES)
    assert entry.city == "New York"  # not "East Elmhurst"


def test_enriches_from_existing_data_without_coordinates() -> None:
    """Contacts missing from Mailchimp still get normalized and backfilled."""
    entry = build_entry(country="United States", zipcode="11370-2314")
    reverse_fn = build_geocode()
    enrich(entry, coordinates=None, reverse_geocode=reverse_fn)

    assert not reverse_fn.called
    assert entry.country == "USA"
    assert entry.zipcode == "11370"
    assert entry.city == "East Elmhurst"
    assert entry.state == "NY"
    assert entry.metro == "New York-Newark-Jersey City"


def test_us_address_without_a_country_is_kept() -> None:
    """Regression: geocoding used to replace the whole address and erase the street."""
    entry = build_entry(
        street="123 Fake St", city="East Elmhurst", state="NY", zipcode="11370"
    )
    reverse_fn = build_geocode({**US_ADDRESS, "city": "Tempe", "state": "Arizona"})
    enrich(entry, coordinates=COORDINATES, reverse_geocode=reverse_fn)

    assert not reverse_fn.called
    assert entry.street == "123 Fake St"
    assert entry.city == "East Elmhurst"
    assert entry.country == "USA"
    assert entry.metro == "New York-Newark-Jersey City"


@pytest.mark.parametrize(
    "known",
    [
        {"state": "CA", "country": "USA"},
        {"metro": "Phoenix-Mesa-Chandler"},
        {"street": "123 Fake St"},
    ],
)
def test_mailchimp_never_changes_an_entry_it_disagrees_with(
    known: dict[str, Any],
) -> None:
    """Run twice because data saved by one run counts as known in the next."""
    entry = build_entry(**known)
    original = entry.model_copy()
    for _ in range(2):
        enrich(entry, coordinates=COORDINATES)
        assert entry == original


def test_mailchimp_fills_blanks_when_it_agrees() -> None:
    entry = build_entry(state="New York", metro="New York-Newark-Jersey City")
    enrich(entry, coordinates=COORDINATES)
    assert entry.city == "New York"
    assert entry.state == "NY"
    assert entry.zipcode == "11370"
    assert entry.country == "USA"
    assert entry.metro == "New York-Newark-Jersey City"


def test_non_us_entry_gets_no_metro() -> None:
    entry = build_entry()
    enrich(
        entry,
        coordinates=COORDINATES,
        reverse_geocode=build_geocode(
            {
                "country_code": "gb",
                "state_district": "Greater London",
                "city": "London",
                "postcode": "SW1A 1AA",
            }
        ),
    )
    assert entry.country == "GBR"
    assert entry.state == "Greater London"
    assert entry.city == "London"
    assert entry.zipcode == "SW1A 1AA"
    assert entry.metro is None


@pytest.mark.parametrize(
    "address",
    [
        {"country": "United States", "zipcode": "05847-1234"},
        {"city": "Toronto", "country": "Canada"},
    ],
)
def test_outdated_metro_is_cleared_after_a_move(address: dict[str, Any]) -> None:
    entry = build_entry(**address, metro="New York-Newark-Jersey City")
    enrich(entry, coordinates=None)
    assert entry.metro is None


def test_mailchimp_never_clears_a_metro() -> None:
    """Run twice because data saved by one run counts as known in the next."""
    entry = build_entry(metro="New York-Newark-Jersey City")
    original = entry.model_copy()
    rural = {"country_code": "us", "state": "Vermont", "postcode": "05847"}
    for _ in range(2):
        enrich(entry, coordinates=COORDINATES, reverse_geocode=build_geocode(rural))
        assert entry == original
