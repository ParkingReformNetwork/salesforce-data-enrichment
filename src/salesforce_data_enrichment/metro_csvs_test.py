import pytest

from salesforce_data_enrichment.metro_csvs import (
    parse_us_city_and_state_to_metro,
    parse_us_zip_to_metro,
    read_us_city_and_state_to_metro,
    read_us_zip_to_metro,
)


def test_parse_us_zip_to_metro() -> None:
    csv_text = 'zip,metro\n07087,"New York-Newark-Jersey City, NY-NJ-PA"\n'
    assert parse_us_zip_to_metro(csv_text) == {
        "07087": "New York-Newark-Jersey City, NY-NJ-PA"
    }


def test_parse_us_city_and_state_to_metro() -> None:
    csv_text = 'city,state,metro\nTempe,AZ,"Phoenix-Mesa-Chandler, AZ"\n'
    assert parse_us_city_and_state_to_metro(csv_text) == {
        ("Tempe", "AZ"): "Phoenix-Mesa-Chandler, AZ"
    }


# The tests below check the CSVs in data/, so that a bad refresh doesn't go unnoticed.


@pytest.mark.parametrize(
    "zipcode,expected",
    [
        ("11370", "New York-Newark-Jersey City, NY-NJ-PA"),
        ("85281", "Phoenix-Mesa-Chandler, AZ"),
        # GeoNames puts these in a faraway county.
        ("33967", "Cape Coral-Fort Myers, FL"),
        ("78574", "McAllen-Edinburg-Mission, TX"),
        # GeoNames' county is also wrong for this PO box, which has no residents.
        ("33112", "Miami-Fort Lauderdale-Pompano Beach, FL"),
        # Connecticut needs its old counties, even for PO boxes. Puerto Rico has its own
        # source file.
        ("06510", "New Haven-Milford, CT"),
        ("06404", "Bridgeport-Stamford-Norwalk, CT"),
        ("00901", "San Juan-Bayamón-Caguas, PR"),
        # Rural Nebraska and a military base aren't in a metro area.
        ("69201", None),
        ("09012", None),
    ],
)
def test_checked_in_zip_to_metro(zipcode: str, expected: str | None) -> None:
    assert read_us_zip_to_metro().get(zipcode) == expected


def test_checked_in_metros_are_never_blank() -> None:
    """A blank metro would erase the contact's existing Metro_Area__c."""
    assert all(read_us_zip_to_metro().values())
    assert all(read_us_city_and_state_to_metro().values())


def test_checked_in_city_to_metro() -> None:
    city_to_metro = read_us_city_and_state_to_metro()
    assert city_to_metro["Tempe", "AZ"] == "Phoenix-Mesa-Chandler, AZ"
    assert city_to_metro["Portland", "OR"] != city_to_metro["Portland", "ME"]
