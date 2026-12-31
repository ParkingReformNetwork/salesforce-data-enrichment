from salesforce_data_enrichment.reference_data.state_codes import parse_us_state_code
from salesforce_data_enrichment.us_zip_lookup import (
    parse_us_zip_to_city_state,
    read_us_zip_to_city_state,
)


def test_parse_us_zip_to_city_state() -> None:
    csv_text = "zip,city,state\n11370,East Elmhurst,NY\n85281,Tempe,AZ\n"
    assert parse_us_zip_to_city_state(csv_text) == {
        "11370": ("East Elmhurst", "NY"),
        "85281": ("Tempe", "AZ"),
    }


def test_parse_us_zip_to_city_state_keeps_leading_zeros() -> None:
    """Zip codes are strings, not numbers: 07087 must not become 7087."""
    csv_text = "zip,city,state\n07087,Union City,NJ\n"
    assert parse_us_zip_to_city_state(csv_text) == {"07087": ("Union City", "NJ")}


def test_checked_in_data_has_a_city_and_valid_state_for_every_zip() -> None:
    """Regression: military zips had a blank state and a city like "APO AE"."""
    zip_to_city_state = read_us_zip_to_city_state()
    assert zip_to_city_state["09012"] == ("APO", "AE")
    invalid = {
        zipcode
        for zipcode, (city, state) in zip_to_city_state.items()
        if not city or parse_us_state_code(state) != state
    }
    assert not invalid
