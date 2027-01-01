import re
from collections.abc import Callable

from geopy.location import Location
from pydantic import BaseModel, Field

from salesforce_data_enrichment.mailchimp_coordinates import Coordinates
from salesforce_data_enrichment.reference_data.country_codes import parse_country_code
from salesforce_data_enrichment.reference_data.state_codes import parse_us_state_code

FieldValue = str | float | None

ReverseGeocode = Callable[[str], Location | None]


def _parse_us_zip(value: str) -> str | None:
    """Shorten zip+4 codes (e.g. "11370-2314" or "070876603") to 5 digits.

    Returns None if the value isn't a zip code.
    """
    digits = value.replace("-", "")
    if len(digits) not in (5, 9) or not digits.isdigit():
        return None
    return digits[:5]


_CITY_ABBREVIATIONS = frozenset({"DC", "LA", "NYC", "SF", "SLC"})


def _lowercase_all_caps_city(city: str) -> str:
    if not city.isupper() or city in _CITY_ABBREVIATIONS:
        return city
    # str.title() capitalizes the letter after an apostrophe. That's right for "O'Fallon"
    # but not for "Lee's Summit".
    return re.sub(r"'S\b", "'s", city.title())


class SalesforceEntry(BaseModel):
    uid: str = Field(..., alias="Id", frozen=True)
    email: str | None = Field(..., alias="Email", frozen=True)
    city: str | None = Field(..., alias="MailingCity")
    country: str | None = Field(..., alias="MailingCountry")
    latitude: float | None = Field(..., alias="MailingLatitude")
    longitude: float | None = Field(..., alias="MailingLongitude")
    zipcode: str | None = Field(..., alias="MailingPostalCode")
    state: str | None = Field(..., alias="MailingState")
    street: str | None = Field(..., alias="MailingStreet")
    metro: str | None = Field(..., alias="Metro_Area__c")

    def compute_changes(
        self, original_model_dump: dict[str, FieldValue]
    ) -> dict[str, FieldValue]:
        new_model_dump = self.model_dump(by_alias=True)
        return {k: v for k, v in new_model_dump.items() if v != original_model_dump[k]}

    def _normalized_country(self) -> str | None:
        if not self.country:
            return None
        country = parse_country_code(self.country)
        if country is None:
            raise ValueError(f"Unrecognized country '{self.country}' for {self.uid}")
        return country

    def infer_us_country(
        self, us_zip_to_city_state: dict[str, tuple[str, str]]
    ) -> None:
        """Set a missing country to the USA if the zip code is in the entry's state.

        The state has to match because other countries also use five-digit postal codes.
        """
        if self.country or not self.zipcode or not self.state:
            return
        zipcode = _parse_us_zip(self.zipcode)
        city_state = us_zip_to_city_state.get(zipcode) if zipcode else None
        if city_state and city_state[1] == parse_us_state_code(self.state):
            self.country = "USA"

    def normalize(self) -> None:
        """Normalize the country code, state, city, and zip.

        This does not add any new data, only normalizes existing data.
        """
        if self.country:
            self.country = self._normalized_country()

        if self.country == "USA" and self.state:
            state = parse_us_state_code(self.state)
            if state is None:
                raise ValueError(f"Unrecognized state '{self.state}' for {self.uid}")
            self.state = state

        if self.city:
            self.city = _lowercase_all_caps_city(self.city)

        if self.country == "USA" and self.zipcode:
            zipcode = _parse_us_zip(self.zipcode)
            if zipcode is None:
                # infer_via_coordinates() already drops malformed geocoded zips, so
                # this one is stored in Salesforce and must be fixed there. We don't log
                # the actual zip code because it's personal information.
                raise ValueError(
                    f"Malformed MailingPostalCode stored in Salesforce for uid {self.uid}"
                )
            self.zipcode = zipcode

    def infer_via_coordinates(
        self, coordinates: Coordinates | None, reverse_geocode: ReverseGeocode
    ) -> "SalesforceEntry | None":
        """Look up the address at the coordinates if this entry needs one.

        This does not change the entry. Use `fill_blanks()` to apply the result.
        """
        if coordinates is None:
            return None

        # We can't check whether the street is at the coordinates, and guessing the rest
        # of its address could send mail to the wrong place.
        if self.street:
            return None

        is_usa = self._normalized_country() == "USA"
        # A US zip is enough on its own: update_us_metro_area looks up the metro
        # directly from it, and populate_via_us_zipcode backfills city/state from a
        # local database. Neither needs a reverse geocode lookup.
        if is_usa and self.zipcode:
            return None
        if is_usa and self.city and self.state:
            return None

        # For non-US, it's enough for us to know their city + country; no need to geocode.
        if not is_usa and self.city and self.country:
            return None

        location = reverse_geocode(f"{coordinates.latitude}, {coordinates.longitude}")
        if location is None:
            return None
        addr = location.raw.get("address")
        if not addr or "postcode" not in addr:
            return None

        country = addr.get("country_code", "").upper() or None

        state = addr.get("state")
        if not state and country != "US":
            state = (
                addr.get("region") or addr.get("state_district") or addr.get("county")
            )

        city = (
            addr.get("city")
            or addr.get("town")
            or addr.get("municipality")
            or addr.get("village")
            or addr.get("hamlet")
        )

        zipcode = addr["postcode"]
        if country == "US":
            # OpenStreetMap data can have malformed zips, e.g. "11370:11372". The city and
            # state are still enough to find the metro area.
            zipcode = _parse_us_zip(zipcode)
            if zipcode is None and not (city and state):
                return None

        return SalesforceEntry(
            Id=self.uid,
            Email=self.email,
            MailingCity=city,
            MailingCountry=country,
            MailingLatitude=coordinates.latitude,
            MailingLongitude=coordinates.longitude,
            MailingPostalCode=zipcode,
            MailingState=state,
            MailingStreet=None,
            Metro_Area__c=None,
        )

    def _agrees_with(self, inferred: "SalesforceEntry") -> bool:
        """Whether every location field this entry already has matches `inferred`.

        `inferred` must be normalized, but this entry doesn't have to be.
        """
        country, state, zipcode = self._normalized_country(), self.state, self.zipcode
        if inferred.country == "USA":
            # normalize() skips these when the entry's country is missing.
            state = parse_us_state_code(state) or state if state else None
            zipcode = _parse_us_zip(zipcode) or zipcode if zipcode else None

        text_fields = (
            (country, inferred.country),
            (state, inferred.state),
            (zipcode, inferred.zipcode),
            (self.city, inferred.city),
            (self.street, inferred.street),
            (self.metro, inferred.metro),
        )
        coordinates = (
            (self.latitude, inferred.latitude),
            (self.longitude, inferred.longitude),
        )
        return all(
            not known or known.casefold() == (new or "").casefold()
            for known, new in text_fields
        ) and all(known is None or known == new for known, new in coordinates)

    def fill_blanks(self, inferred: "SalesforceEntry") -> None:
        """Fill in this entry's missing fields, without replacing any existing ones.

        If any existing field disagrees, nothing is filled in. Otherwise, we could mix two
        places, such as "Austin, CA".
        """
        if not self._agrees_with(inferred):
            return
        for name, value in inferred:
            if value is not None and getattr(self, name) in (None, ""):
                setattr(self, name, value)

    def populate_via_us_zipcode(
        self, us_zip_to_city_state: dict[str, tuple[str, str]]
    ) -> None:
        """Fill in a missing city or state for US zip codes."""
        if self.country != "USA" or not self.zipcode or (self.state and self.city):
            return
        city_state = us_zip_to_city_state.get(self.zipcode)
        if not city_state:
            return
        city, state = city_state
        if self.state and self.state != state:
            return
        self.city = self.city or city
        self.state = state

    def update_us_metro_area(
        self,
        us_zip_to_city_state: dict[str, tuple[str, str]],
        us_zip_to_metro: dict[str, str],
        us_city_and_state_to_metro: dict[tuple[str, str], str],
    ) -> None:
        """Make the metro area match the address, so that it's updated when someone moves.

        The metro area is cleared if the address is known to be outside of every US metro
        area. If we can't tell, such as when the zip code is unknown, it's left alone.
        """
        if not self.country:
            return

        if self.country != "USA":
            # Puerto Rico has US metro areas, but is sometimes stored as its own country.
            # Metro areas that aren't in our data, like "Toronto", were entered by hand.
            if self.country != "PRI" and self.metro in us_zip_to_metro.values():
                self.metro = None
            return

        if self.zipcode:
            if self.zipcode in us_zip_to_metro:
                self.metro = us_zip_to_metro[self.zipcode]
            elif self.zipcode in us_zip_to_city_state:
                self.metro = None
        elif self.city and self.state:
            # A miss could mean the city is spelled differently than in our data.
            self.metro = us_city_and_state_to_metro.get(
                (self.city, self.state), self.metro
            )
