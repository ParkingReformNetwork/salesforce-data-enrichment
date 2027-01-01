"""Look up US metro areas. scripts/refresh_us_zip_data.py generates the CSVs."""

import csv
from pathlib import Path


def parse_us_zip_to_metro(csv_text: str) -> dict[str, str]:
    return {row["zip"]: row["metro"] for row in csv.DictReader(csv_text.splitlines())}


def parse_us_city_and_state_to_metro(csv_text: str) -> dict[tuple[str, str], str]:
    return {
        (row["city"], row["state"]): row["metro"]
        for row in csv.DictReader(csv_text.splitlines())
    }


def read_us_zip_to_metro() -> dict[str, str]:
    return parse_us_zip_to_metro(Path("data/us-zip-to-metro.csv").read_text())


def read_us_city_and_state_to_metro() -> dict[tuple[str, str], str]:
    return parse_us_city_and_state_to_metro(
        Path("data/us-city-to-metro.csv").read_text()
    )
