from typing import Any

import pytest
from simple_salesforce.exceptions import SalesforceError

from salesforce_data_enrichment.salesforce_api import (
    error_codes,
    normalize_domain,
    query_fields,
)


def test_query_fields_uses_salesforce_aliases() -> None:
    fields = query_fields().split(", ")
    assert "Id" in fields
    assert "MailingPostalCode" in fields
    assert "Metro_Area__c" in fields
    # Every field must resolve to its Salesforce alias, not the Python attribute name.
    assert "zipcode" not in fields


@pytest.mark.parametrize(
    "arg",
    [
        "example.my.salesforce.com",
        "https://example.my.salesforce.com",
        "https://example.my.salesforce.com/",
        " example.my ",
    ],
)
def test_normalize_domain(arg: str) -> None:
    assert normalize_domain(arg) == "example.my"


@pytest.mark.parametrize(
    "arg", ["login.salesforce.com", "test.salesforce.com", "login", "", "example"]
)
def test_normalize_domain_rejects_generic_hosts(arg: str) -> None:
    with pytest.raises(ValueError):
        normalize_domain(arg)


@pytest.mark.parametrize(
    "content,expected",
    [
        (
            [{"message": "Bad email: a@b.org", "errorCode": "INVALID_EMAIL_ADDRESS"}],
            ["INVALID_EMAIL_ADDRESS"],
        ),
        # simple-salesforce falls back to the raw text when the response isn't JSON.
        ("<html>a@b.org</html>", []),
    ],
)
def test_error_codes(content: Any, expected: list[str]) -> None:
    assert error_codes(SalesforceError("url", 400, "Contact", content)) == expected
