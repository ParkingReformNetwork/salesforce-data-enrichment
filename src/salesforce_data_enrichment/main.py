import logging
import sys
from argparse import ArgumentParser
from collections.abc import Callable, Iterable
from functools import partial
from typing import NamedTuple

from geopy import Nominatim
from geopy.exc import GeopyError
from geopy.extra.rate_limiter import RateLimiter
from simple_salesforce.exceptions import SalesforceError

from salesforce_data_enrichment import metro_csvs, salesforce_api, us_zip_lookup
from salesforce_data_enrichment.enrich import enrich_entry
from salesforce_data_enrichment.env import check_required_env_vars
from salesforce_data_enrichment.mailchimp_coordinates import (
    find_coordinates,
    get_coordinates_by_email,
)
from salesforce_data_enrichment.salesforce_entry import FieldValue, SalesforceEntry

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
# Our logs are public. When requests are retried, these libraries log warnings that
# include contacts' coordinates.
logging.getLogger("geopy").setLevel(logging.ERROR)
logging.getLogger("urllib3").setLevel(logging.ERROR)


def create_parser() -> ArgumentParser:
    parser = ArgumentParser()
    parser.add_argument(
        "--write", action="store_true", help="Write results to Salesforce"
    )
    return parser


def describe_error(error: Exception) -> str:
    """Describe the error without leaking personal information into the public logs."""
    name = type(error).__name__
    if isinstance(error, GeopyError):
        # The message can include the request URL, which has the contact's coordinates.
        return name
    if isinstance(error, SalesforceError):
        # The message includes Salesforce's response, which can quote the contact's data.
        codes = salesforce_api.error_codes(error)
        return f"{name}: HTTP {error.status} {', '.join(codes)}".rstrip()
    return f"{name}: {error}"


def describe_changes(
    original_model_dump: dict[str, FieldValue], changes: dict[str, FieldValue]
) -> str:
    """List which blank fields were filled and which existing values were replaced.

    A replaced value was reformatted, overwritten, or cleared. We don't log the values
    because our logs are public.
    """
    filled = sorted(k for k in changes if original_model_dump[k] is None)
    replaced = sorted(k for k in changes if original_model_dump[k] is not None)
    return f"filled {filled}, replaced {replaced}"


class Summary(NamedTuple):
    changed: int
    failed: int


def process_entries(
    entries: Iterable[SalesforceEntry],
    enrich: Callable[[SalesforceEntry], None],
    write_change: Callable[[str, dict[str, FieldValue]], None] | None,
) -> Summary:
    """Enrich every entry and write its changes, or only log them if there's no writer.

    A failure is logged and counted, but it doesn't stop the remaining entries.
    """
    changed = 0
    failed = 0
    for entry in entries:
        original_model_dump = entry.model_dump(by_alias=True)
        try:
            enrich(entry)
            changes = entry.compute_changes(original_model_dump)
            if not changes:
                continue
            if write_change:
                write_change(entry.uid, changes)
        except Exception as e:  # noqa: BLE001 - one bad record must not stop the rest
            failed += 1
            logger.warning(f"Failed to process {entry.uid}: {describe_error(e)}")
            continue

        changed += 1
        outcome = (
            "saved to Salesforce" if write_change else "computed (but not written)"
        )
        description = describe_changes(original_model_dump, changes)
        logger.info(f"Changes {outcome} for {entry.uid}: {description}")
    return Summary(changed, failed)


def main() -> None:
    args = create_parser().parse_args()
    check_required_env_vars()

    salesforce_client = salesforce_api.init_client()
    entries = salesforce_api.load_data(salesforce_client)
    logger.info(f"Loaded {len(entries)} Salesforce records")

    coordinates_by_email = get_coordinates_by_email()
    logger.info(f"Loaded {len(coordinates_by_email)} coordinates from Mailchimp")

    us_zip_to_metro = metro_csvs.read_us_zip_to_metro()
    us_city_and_state_to_metro = metro_csvs.read_us_city_and_state_to_metro()
    us_zip_to_city_state = us_zip_lookup.read_us_zip_to_city_state()
    geocoder = Nominatim(
        user_agent="parking_reform_network_data_enrichment", timeout=10
    )
    reverse_geocode = RateLimiter(
        geocoder.reverse, min_delay_seconds=1.1, swallow_exceptions=False
    )

    def enrich(entry: SalesforceEntry) -> None:
        enrich_entry(
            entry,
            find_coordinates(coordinates_by_email, entry.email),
            reverse_geocode,
            us_zip_to_city_state,
            us_zip_to_metro,
            us_city_and_state_to_metro,
        )

    write_change = partial(salesforce_api.write_change, salesforce_client)
    summary = process_entries(entries, enrich, write_change if args.write else None)

    logger.info(f"Total records changed: {summary.changed}, failed: {summary.failed}")
    if summary.failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
