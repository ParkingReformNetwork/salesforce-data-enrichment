# Salesforce data enrichment

A pipeline to improve the location information of contacts, such as adding a metropolitan area.

## How to use

### Prerequisites

Install [uv](https://docs.astral.sh/uv/) and [just](https://github.com/casey/just).

You also must set the environment variables `SALESFORCE_CONSUMER_KEY`, `SALESFORCE_CONSUMER_SECRET`, `SALESFORCE_DOMAIN`, `MAILCHIMP_KEY`, and `MAILCHIMP_LIST_ID`. Consider using `direnv` and an `.envrc` file. Get the Mailchimp variables from other project maintainers.

The Salesforce variables come from an External Client App configured for the OAuth 2.0 client credentials flow (username/password login uses the SOAP `login()` call, which Salesforce is retiring). A Salesforce admin creates the app in Setup -> External Client Apps Manager, enables OAuth with the `api` scope and the client credentials flow, sets a dedicated integration user as the run-as user under Edit Policies, and shares the Consumer Key and Secret. `SALESFORCE_DOMAIN` is the org's My Domain (Setup -> My Domain), e.g. `example.my.salesforce.com`. The run-as user needs read on `Contact.Email` and read/edit on `MailingStreet`, `MailingCity`, `MailingState`, `MailingPostalCode`, `MailingCountry`, `MailingLatitude`, `MailingLongitude`, and `Metro_Area__c`.

### Install

```bash
just install
```

### Test

```bash
just test
```

### Format

```bash
just fmt
```

### Lint and typecheck

```bash
just lint
```

### Run script

```bash
just run
```

This is a dry run: it logs which fields would change without writing to Salesforce.

You can also start a dry run from GitHub, including for a branch: open the "Check for updates"
workflow in the Actions tab and choose "Run workflow". It only writes to Salesforce if you check
the "Write the changes to Salesforce" box. The daily scheduled run always writes.

### US zip code and metro area data

The files in `data/` fill in missing cities, states, and metro areas for US addresses. They
are checked into the repo rather than fetched at runtime.

Three files are generated from [GeoNames' public postal code
dataset](https://download.geonames.org/export/zip/) (CC BY 4.0), which has the city, state,
and county of each zip code. To pull a fresh copy:

```bash
uv run python scripts/refresh_us_zip_data.py
```

* `us-zip-to-city-state.csv`
* `us-zip-to-metro.csv`: found through the zip code's county.
* `us-city-to-metro.csv`: the most common metro area among the city's zip codes.

Two files are inputs to that script. They come from the US Census Bureau (public domain) and
don't need refreshing:

* `us-county-to-metro.csv`: the [March 2020 metro area
  definitions](https://www2.census.gov/programs-surveys/metro-micro/geographies/reference-files/2020/delineation-files/list1_2020.xls).
  The 2023 definitions rename many metro areas, including New York's, so switching to them
  would change `Metro_Area__c` for a large share of contacts.
* `ct-zip-to-county.csv`: Connecticut replaced its counties with planning regions in 2022.
  GeoNames uses the new regions, but the 2020 definitions use the old counties. This maps each
  zip code to the old county that covers most of its land, according to the [2020 ZCTA
  relationship file](https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt).
  Zip codes that aren't in that file, such as PO boxes, use the county of the nearest one that
  is. The 2023 definitions wouldn't need this file.
