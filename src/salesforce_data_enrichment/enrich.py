from salesforce_data_enrichment.mailchimp_coordinates import Coordinates
from salesforce_data_enrichment.salesforce_entry import ReverseGeocode, SalesforceEntry


def enrich_entry(
    entry: SalesforceEntry,
    coordinates: Coordinates | None,
    reverse_geocode: ReverseGeocode,
    us_zip_to_city_state: dict[str, tuple[str, str]],
    us_zip_to_metro: dict[str, str],
    us_city_and_state_to_metro: dict[tuple[str, str], str],
) -> None:
    """Fill in missing location data and update the metro area on the entry, in place.

    Mailchimp's coordinates are only approximate, so the address they give never replaces
    data the entry already has. That address is completed before it's compared with the
    entry so that the comparison includes the metro area. Otherwise, we could save a zip
    code that replaces or clears the entry's metro area on the next run.
    """

    def complete(e: SalesforceEntry) -> None:
        # normalize() puts the fields into the form that the lookups expect.
        e.normalize()
        e.populate_via_us_zipcode(us_zip_to_city_state)
        e.update_us_metro_area(
            us_zip_to_city_state, us_zip_to_metro, us_city_and_state_to_metro
        )

    # This runs first because US addresses often don't need reverse geocoding.
    entry.infer_us_country(us_zip_to_city_state)
    inferred = entry.infer_via_coordinates(coordinates, reverse_geocode)
    if inferred:
        complete(inferred)
        entry.fill_blanks(inferred)
    complete(entry)
