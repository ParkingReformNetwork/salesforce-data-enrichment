import logging
from typing import Any
from unittest.mock import Mock, call

import pytest
from geopy.exc import GeocoderUnavailable
from simple_salesforce.exceptions import SalesforceMalformedRequest

from salesforce_data_enrichment.main import (
    Summary,
    describe_changes,
    describe_error,
    process_entries,
)
from salesforce_data_enrichment.salesforce_entry import FieldValue, SalesforceEntry
from testing_helpers import build_entry


def _rejected_write() -> SalesforceMalformedRequest:
    content: Any = [
        {
            "message": "Email: invalid email address: jane@example.org",
            "errorCode": "INVALID_EMAIL_ADDRESS",
        }
    ]
    return SalesforceMalformedRequest("https://url", 400, "Contact", content)


def test_describe_error_omits_geocoder_message() -> None:
    error = GeocoderUnavailable(
        "Max retries exceeded with url: /reverse?lat=1.1&lon=4.2"
    )
    assert describe_error(error) == "GeocoderUnavailable"


def test_describe_error_omits_salesforce_message() -> None:
    assert (
        describe_error(_rejected_write())
        == "SalesforceMalformedRequest: HTTP 400 INVALID_EMAIL_ADDRESS"
    )


def test_describe_error_keeps_our_own_messages() -> None:
    assert (
        describe_error(ValueError("Bad zip for 123")) == "ValueError: Bad zip for 123"
    )


@pytest.mark.parametrize("name", ["geopy", "urllib3.connectionpool"])
def test_library_retry_warnings_are_silenced(name: str) -> None:
    """Their retry warnings include the contact's coordinates."""
    assert not logging.getLogger(name).isEnabledFor(logging.WARNING)


def test_describe_changes_separates_filled_from_replaced() -> None:
    original = build_entry(state="ny", zipcode="11370", street="1 Main St")
    changes: dict[str, FieldValue] = {
        "MailingState": "NY",
        "MailingCity": "East Elmhurst",
        "MailingCountry": "USA",
        "MailingStreet": None,
    }
    assert describe_changes(original.model_dump(by_alias=True), changes) == (
        "filled ['MailingCity', 'MailingCountry'], "
        "replaced ['MailingState', 'MailingStreet']"
    )


def _set_city(entry: SalesforceEntry) -> None:
    entry.city = "Tempe"


def test_process_entries_writes_only_the_changes() -> None:
    entries = [build_entry(uid="1", state="AZ"), build_entry(uid="2", city="Tempe")]
    write_change = Mock()
    summary = process_entries(entries, _set_city, write_change)
    assert write_change.mock_calls == [call("1", {"MailingCity": "Tempe"})]
    assert summary == Summary(changed=1, failed=0)


def test_process_entries_without_a_writer_only_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    summary = process_entries([build_entry(uid="1")], _set_city, None)
    assert summary == Summary(changed=1, failed=0)
    assert "not written" in caplog.text
    assert "filled ['MailingCity'], replaced []" in caplog.text


def test_process_entries_never_logs_values(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    process_entries([build_entry(uid="1", city="Mesa")], _set_city, None)
    assert "filled [], replaced ['MailingCity']" in caplog.text
    assert "Mesa" not in caplog.text
    assert "Tempe" not in caplog.text


def test_process_entries_continues_after_enrichment_fails() -> None:
    def enrich(entry: SalesforceEntry) -> None:
        # Fail after a partial change, which must not be written.
        _set_city(entry)
        if entry.uid == "1":
            raise ValueError("Bad zip")

    write_change = Mock()
    entries = [build_entry(uid="1"), build_entry(uid="2")]
    summary = process_entries(entries, enrich, write_change)
    assert write_change.mock_calls == [call("2", {"MailingCity": "Tempe"})]
    assert summary == Summary(changed=1, failed=1)


def test_process_entries_continues_after_salesforce_rejects_a_write(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Regression: this used to stop the run and print the contact's data."""
    write_change = Mock(side_effect=[_rejected_write(), None])
    entries = [build_entry(uid="1"), build_entry(uid="2")]
    summary = process_entries(entries, _set_city, write_change)
    assert write_change.call_count == 2
    assert summary == Summary(changed=1, failed=1)
    assert "INVALID_EMAIL_ADDRESS" in caplog.text
    assert "jane@example.org" not in caplog.text
