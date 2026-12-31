"""Refresh the generated US zip code CSVs in data/ from GeoNames' postal code dataset.

Source: https://download.geonames.org/export/zip/ (CC BY 4.0, geonames.org).
Run with: uv run python scripts/refresh_us_zip_data.py

Two of the CSVs in data/ are inputs that never change, so this script only reads them.
See the README for where they come from.
"""

import csv
import io
import urllib.request
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

GEONAMES_URL = "https://download.geonames.org/export/zip/{country}.zip"
DATA_DIR = Path("data")


class ZipCode(NamedTuple):
    zipcode: str
    city: str
    state: str
    county_code: str


def fetch_geonames(country: str) -> str:
    url = GEONAMES_URL.format(country=country)
    with urllib.request.urlopen(url, timeout=60) as response:
        archive_bytes = response.read()
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        return archive.read(f"{country}.txt").decode("utf-8")


def parse_military_address(zipcode: str, city: str) -> tuple[str, str]:
    """Split GeoNames' military city, e.g. "APO AE", into a USPS city and state.

    GeoNames leaves the state blank for these. The state comes from the zip code rather
    than from GeoNames' suffix, which is wrong for the Pacific ("AA" instead of "AP").
    """
    if zipcode.startswith("09"):
        state = "AE"
    elif zipcode.startswith("340"):
        state = "AA"
    elif zipcode.startswith("96"):
        state = "AP"
    else:
        raise ValueError(f"Zip code {zipcode} ({city}) has no state")
    return city.split()[0], state


def parse_geonames(geonames_txt: str) -> list[ZipCode]:
    result: dict[str, ZipCode] = {}
    for row in csv.reader(io.StringIO(geonames_txt), delimiter="\t"):
        country, zipcode, city, _region, region_code, _county, county_code = row[:7]
        if country == "PR":
            # Puerto Rico has its own file, where the regions are the counties.
            state, county_code = "PR", region_code
        elif region_code:
            state = region_code
        else:
            city, state = parse_military_address(zipcode, city)
        # A couple of zip codes have both a civilian and a military row; keep the first
        # one we see.
        result.setdefault(zipcode, ZipCode(zipcode, city, state, county_code))
    return sorted(result.values())


def map_zip_to_metro(
    zip_codes: Iterable[ZipCode],
    county_to_metro: dict[tuple[str, str], str],
    ct_zip_to_county: dict[str, str],
) -> dict[str, str]:
    """Look up each zip code's metro area through its county.

    Zip codes outside of any metro area are left out.
    """
    result = {}
    for zipcode, _city, state, geonames_county in zip_codes:
        # GeoNames uses the planning regions that replaced Connecticut's counties in
        # 2022, but our metro areas are defined with the old counties.
        county = ct_zip_to_county.get(zipcode) if state == "CT" else geonames_county
        metro = county_to_metro.get((state, county)) if county else None
        if metro:
            result[zipcode] = metro
    return result


def map_city_to_metro(
    zip_codes: Iterable[ZipCode], zip_to_metro: dict[str, str]
) -> dict[tuple[str, str], str]:
    """Pick the most common metro area among each city's zip codes."""
    metros_by_city: defaultdict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for zipcode, city, state, _county in zip_codes:
        if zipcode in zip_to_metro:
            metros_by_city[(city, state)][zip_to_metro[zipcode]] += 1
    return {
        city_and_state: metros.most_common(1)[0][0]
        for city_and_state, metros in metros_by_city.items()
    }


def read_csv(name: str) -> list[dict[str, str]]:
    with (DATA_DIR / name).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(name: str, header: list[str], rows: Iterable[Iterable[str]]) -> None:
    with (DATA_DIR / name).open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def main() -> None:
    zip_codes = parse_geonames(fetch_geonames("US") + fetch_geonames("PR"))
    county_to_metro = {
        (row["state"], row["county_code"]): row["metro"]
        for row in read_csv("us-county-to-metro.csv")
    }
    ct_zip_to_county = {
        row["zip"]: row["county_code"] for row in read_csv("ct-zip-to-county.csv")
    }
    zip_to_metro = map_zip_to_metro(zip_codes, county_to_metro, ct_zip_to_county)
    city_to_metro = map_city_to_metro(zip_codes, zip_to_metro)

    write_csv(
        "us-zip-to-city-state.csv",
        ["zip", "city", "state"],
        ((z.zipcode, z.city, z.state) for z in zip_codes),
    )
    write_csv("us-zip-to-metro.csv", ["zip", "metro"], sorted(zip_to_metro.items()))
    write_csv(
        "us-city-to-metro.csv",
        ["city", "state", "metro"],
        ((*city, metro) for city, metro in sorted(city_to_metro.items())),
    )
    print(
        f"Wrote {len(zip_codes)} zip codes, of which {len(zip_to_metro)} have a metro "
        f"area, and {len(city_to_metro)} cities with a metro area"
    )


if __name__ == "__main__":
    main()
