import logging
from typing import Any, NamedTuple

from mailchimp3 import MailChimp

from salesforce_data_enrichment.env import pop_env

# Quiet the logs for less noise and to reduce the risk of leaking PI.
logging.getLogger("mailchimp3.client").setLevel(logging.CRITICAL)


class Coordinates(NamedTuple):
    latitude: float
    longitude: float

    @classmethod
    def from_mailchimp(cls, entry: dict[str, Any]) -> "Coordinates | None":
        lat: float = entry["location"]["latitude"]
        long: float = entry["location"]["longitude"]
        return cls(lat, long) if lat and long else None


def get_coordinates_by_email() -> dict[str, Coordinates]:
    key, list_id = pop_env("MAILCHIMP_KEY", "MAILCHIMP_LIST_ID")
    client = MailChimp(mc_api=key)
    result = client.lists.members.all(
        list_id=list_id,
        fields="members.email_address,members.location.latitude,members.location.longitude",
        get_all=True,
    )["members"]
    return parse_coordinates_by_email(result)


def parse_coordinates_by_email(members: list[dict[str, Any]]) -> dict[str, Coordinates]:
    """Map lowercase emails to coordinates. Use `find_coordinates()` to look one up."""
    return {
        member["email_address"].lower(): coords
        for member in members
        if (coords := Coordinates.from_mailchimp(member)) is not None
    }


def find_coordinates(
    coordinates_by_email: dict[str, Coordinates], email: str | None
) -> Coordinates | None:
    """Ignore capitalization, which can differ between Mailchimp and Salesforce."""
    return coordinates_by_email.get(email.lower()) if email else None
