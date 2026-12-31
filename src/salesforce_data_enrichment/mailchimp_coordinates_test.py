from typing import Any

import pytest

from salesforce_data_enrichment.mailchimp_coordinates import (
    Coordinates,
    find_coordinates,
    parse_coordinates_by_email,
)


def _member(email: str, latitude: float, longitude: float) -> dict[str, Any]:
    return {
        "email_address": email,
        "location": {"latitude": latitude, "longitude": longitude},
    }


def test_parse_coordinates_by_email_skips_members_without_a_location() -> None:
    """Mailchimp reports 0, 0 when it doesn't know the location."""
    members = [_member("a@example.org", 1.1, 4.2), _member("b@example.org", 0, 0)]
    assert parse_coordinates_by_email(members) == {
        "a@example.org": Coordinates(1.1, 4.2)
    }


@pytest.mark.parametrize("mailchimp", ["jane@example.org", "Jane@Example.org"])
@pytest.mark.parametrize("salesforce", ["jane@example.org", "Jane@Example.org"])
def test_find_coordinates_ignores_capitalization(
    mailchimp: str, salesforce: str
) -> None:
    coordinates_by_email = parse_coordinates_by_email([_member(mailchimp, 1.1, 4.2)])
    assert find_coordinates(coordinates_by_email, salesforce) == Coordinates(1.1, 4.2)


@pytest.mark.parametrize("email", [None, "unknown@example.org"])
def test_find_coordinates_without_a_match(email: str | None) -> None:
    coordinates_by_email = {"jane@example.org": Coordinates(1.1, 4.2)}
    assert find_coordinates(coordinates_by_email, email) is None
