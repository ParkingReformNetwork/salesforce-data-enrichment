"""Refresh the generated US zip code CSVs in data/.

Sources:
* GeoNames' postal code dataset: https://download.geonames.org/export/zip/ (CC BY 4.0)
* US Census Bureau's population by zip code and county (public domain)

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
# This is from the 2010 census. The 2020 version doesn't have the population.
CENSUS_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/rel/zcta_county_rel_10.txt"
)
DATA_DIR = Path("data")


class ZipCode(NamedTuple):
    zipcode: str
    city: str
    state: str
    county_code: str


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def fetch_geonames(country: str) -> str:
    archive_bytes = fetch(GEONAMES_URL.format(country=country))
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


def parse_census_population(census_txt: str) -> dict[str, dict[str, int]]:
    """Map each zip code to how many of its residents live in each county.

    Zip codes without residents, such as PO boxes, are left out.
    """
    result: defaultdict[str, dict[str, int]] = defaultdict(dict)
    for row in csv.DictReader(io.StringIO(census_txt)):
        if residents := int(row["POPPT"]):
            result[row["ZCTA5"]][row["GEOID"]] = residents
    return dict(result)


# In the functions below, a blank metro means that a place is outside of any metro area,
# whereas a missing one means that we don't know.


def map_residents_to_metro(
    population: dict[str, dict[str, int]], county_fips_to_metro: dict[str, str]
) -> dict[str, str]:
    """Find the metro area where most of each zip code's residents live."""
    result = {}
    for zipcode, residents_by_county in population.items():
        residents_by_metro: Counter[str] = Counter()
        for county_fips, residents in residents_by_county.items():
            residents_by_metro[county_fips_to_metro.get(county_fips, "")] += residents
        result[zipcode] = residents_by_metro.most_common(1)[0][0]
    return result


def map_city_to_metro(
    zip_codes: Iterable[ZipCode],
    zip_to_metro: dict[str, str],
    population: dict[str, dict[str, int]],
) -> dict[tuple[str, str], str]:
    """Pick the metro area with the most residents among each city's zip codes."""
    metros_by_city: defaultdict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for zipcode, city, state, _county in zip_codes:
        if zipcode in zip_to_metro:
            # Count at least one resident so that cities with only PO boxes still work.
            residents = sum(population.get(zipcode, {}).values()) or 1
            metros_by_city[(city, state)][zip_to_metro[zipcode]] += residents
    return {
        city_and_state: metros.most_common(1)[0][0]
        for city_and_state, metros in metros_by_city.items()
    }


def map_zip_to_metro(
    zip_codes: Iterable[ZipCode],
    residents_zip_to_metro: dict[str, str],
    residents_city_to_metro: dict[tuple[str, str], str],
    county_to_metro: dict[tuple[str, str], str],
    ct_zip_to_county: dict[str, str],
) -> dict[str, str]:
    """Look up each zip code's metro area from where its residents live.

    Zip codes without residents use their city's metro area. GeoNames' county is the last
    resort because it's sometimes wrong, even for large zip codes.
    """
    result = {}
    for zipcode, city, state, geonames_county in zip_codes:
        metro = residents_zip_to_metro.get(zipcode)
        if metro is None:
            metro = residents_city_to_metro.get((city, state))
        if metro is None:
            # GeoNames uses the planning regions that replaced Connecticut's counties in
            # 2022, but our metro areas are defined with the old counties.
            county = (
                ct_zip_to_county.get(zipcode, "") if state == "CT" else geonames_county
            )
            metro = county_to_metro.get((state, county), "")
        result[zipcode] = metro
    return result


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
    population = parse_census_population(fetch(CENSUS_URL).decode("utf-8"))
    counties = read_csv("us-county-to-metro.csv")
    ct_zip_to_county = {
        row["zip"]: row["county_code"] for row in read_csv("ct-zip-to-county.csv")
    }

    residents_zip_to_metro = map_residents_to_metro(
        population, {row["county_fips"]: row["metro"] for row in counties}
    )
    zip_to_metro = map_zip_to_metro(
        zip_codes,
        residents_zip_to_metro,
        map_city_to_metro(zip_codes, residents_zip_to_metro, population),
        # GeoNames' county codes leave out the two-digit prefix for the state.
        {(row["state"], row["county_fips"][2:]): row["metro"] for row in counties},
        ct_zip_to_county,
    )
    city_to_metro = map_city_to_metro(zip_codes, zip_to_metro, population)

    zip_metro_rows = [row for row in sorted(zip_to_metro.items()) if row[1]]
    city_metro_rows = [
        (*city, metro) for city, metro in sorted(city_to_metro.items()) if metro
    ]
    write_csv(
        "us-zip-to-city-state.csv",
        ["zip", "city", "state"],
        ((z.zipcode, z.city, z.state) for z in zip_codes),
    )
    write_csv("us-zip-to-metro.csv", ["zip", "metro"], zip_metro_rows)
    write_csv("us-city-to-metro.csv", ["city", "state", "metro"], city_metro_rows)
    print(
        f"Wrote {len(zip_codes)} zip codes, of which {len(zip_metro_rows)} have a metro "
        f"area, and {len(city_metro_rows)} cities with a metro area"
    )


if __name__ == "__main__":
    main()
