import logging

import pytest
from geopy.exc import GeocoderUnavailable

from salesforce_data_enrichment.main import describe_error


def test_describe_error_omits_geocoder_message() -> None:
    error = GeocoderUnavailable(
        "Max retries exceeded with url: /reverse?lat=1.1&lon=4.2"
    )
    assert describe_error(error) == "GeocoderUnavailable"


def test_describe_error_keeps_our_own_messages() -> None:
    assert (
        describe_error(ValueError("Bad zip for 123")) == "ValueError: Bad zip for 123"
    )


@pytest.mark.parametrize("name", ["geopy", "urllib3.connectionpool"])
def test_library_retry_warnings_are_silenced(name: str) -> None:
    """Their retry warnings include the contact's coordinates."""
    assert not logging.getLogger(name).isEnabledFor(logging.WARNING)
