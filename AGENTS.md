# AGENTS.md

A simple Python project that runs in a cron job every day via GitHub Actions pipeline to improve the location information of contacts. It uses:

* Salesforce API: source of truth for contacts; reads and writes records.
* Mailchimp API: source of lat/long coordinates per email.
* OpenStreetMap's Nominatim API (via `geopy`): reverse-geocodes coordinates into addresses. Rate-limited per OSM's usage policy.
* GeoNames' postal code dataset and the Census Bureau's metro area definitions: local CSVs in `data/` for zip code and metro area lookups. Don't edit the generated ones by hand; see "US zip code and metro area data" in the README.

The pipeline works best with U.S.-based addresses, but it still attempts to enrich non-U.S. addresses.

Mailchimp's coordinates are approximate, so never replace existing Salesforce data with data inferred from them. Only fill in blank fields, and only when the contact's existing location data agrees.

`Metro_Area__c` is different: every run makes it match the address in Salesforce, including clearing it when the address is known to be outside of every US metro area. Metro areas set by hand on those contacts don't last.

## How to run commands

* `just fmt`: autoformat
* `just lint`: run Ruff and ty (type checker)
* `just test`: run Pytest
* `just run`: dry run that logs which fields would change. It needs every secret and reads real contact data. **Never run `just run --write` without explicit permission: it changes the production Salesforce data.**

## Coding style

* Keep code simple and maintainable. Use best practices like testing code, type hints, and a functional style (but not dogmatic). Avoid premature generalization.
* Tests should focus on our own code, rather than testing the std lib and third-parties other than our integration with them.
* Never leak personal information (PI) in logs and exceptions. Keep in mind the GitHub Actions logs are public.
* Keep in mind that we're using external APIs that can be rate limited. Where possible, avoid making unnecessary calls, consider retries, etc.
