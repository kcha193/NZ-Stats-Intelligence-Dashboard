# Selected price indexes (Stats NZ)

Verified 29 December 2026 on the November 2026 release, then on 33 older releases back to December 2023. Adapter: `backend/src/nzstats/adapters/spi/`.
Used by the local inflation page and the forecasts behind it. Not on the public site.

## What it is, and is not

A monthly selection of what households buy, published about 17 to 19 days after the month. **It is not the CPI.** Stats NZ says the same. The ten groups used here
hold 46.5% of the basket in November 2026. The page calls their sum "ten groups together" and shows the share beside it.

| Group | Reference | From | Measured every month from | Weight, December 2024 |
|---|---|---|---|---|
| Food | `CPIM.SE901` | 1960-01 | 1960-01 | 18.45 |
| Alcohol and tobacco | `CPIM.SE902` | 2011-06 | 2011-06 | 5.31 |
| Rents, all tenancies (stock) | `CPIM.SE9041S` | 2006-12 | 2006-12 | 11.21 |
| Electricity | `CPIM.SE904501` | 2011-06 | **2024-10** | 2.66 |
| Gas | `CPIM.SE904502` | 2011-06 | **2021-04** | 0.35 |
| Petrol | `CPIM.SE9072020000` | 2011-06 | 2011-06 | 3.50 |
| Diesel | `CPIM.SE9072030001` | 2011-06 | 2011-06 | 0.44 |
| Domestic air transport | `CPIM.SE907303` | 2015-06, June 2020 missing | 2015-06 | 0.51 |
| International air transport | `CPIM.SE907304` | 2015-06 | **2020-10** | 1.90 |
| Accommodation services | `CPIM.SE9096` | 2017-06 | **2022-01** | 2.68 |

Weights are those of the CPI class each group belongs to. The release's own workbook prints 10.73 for rents and 0.41 for diesel, because its monthly series leave out a small part of the class. The 46.5% uses
the release's figures.

Also stored: the five food groups, alcohol, tobacco, new tenancies (flow), and domestic and overseas accommodation.

## Files

- One CSV of about 11 MB (`selected-price-indexes-<month>-<year>.csv`): required.
- A workbook with the shares of the basket (`spi.weight.*`): optional. Without it the prices are still read.
- Everything goes through the shared fetcher at 10 seconds a request.

## The trap: quarterly figures written as months

Before the dates in bold the file repeats one quarterly figure for all three months in many quarters. The first month then already holds the whole quarter. A model that read it as a month
would see the future. The definition of each series says from when it is monthly, and `research/inflation/prices.py` refuses to use it by month before then.

## Oddities in official files, and what the adapter does

| Seen | In | Handling |
|---|---|---|
| October written `1960.1`, not `1960.10` | 6 releases, 2024 to 2026 | Read as October. Duplicate and gap checks still apply |
| Rents `NA` in the newest month | December 2024, February 2025 | The series ends a month earlier, with a warning. Other prices are kept |
| Status `P` on the newest rents | April and May 2026 | Read as provisional. The June file made them final |
| Published food percentage differs from the index | December 2023, for October 2023 | Release refused |
| No CSV listed on the page | October and November 2023, January 2024, January 2026 | Not available |

33 of the 34 files that exist parse. In the oldest ones, items whose identity differs from the pinned one are left out with a warning.

## Checks

- Identity, base month and base value of every series; no duplicate, no gap; positive values.
- Food is required, must reach the release's month, and must agree with the official monthly and annual percentages within 0.05 points.
- A move above 25% in a month is a warning. The largest seen are 71% (international air, July 2021) and 43% (diesel, March 2026).
- A problem in any other series leaves out that series only.

## Revisions

Across 34 releases, nine of the ten groups never changed after first publication (food: 25,913 comparisons). International air transport changed once: February 2024, by -7.66%, in the March 2024 file.
Monthly prices are therefore close to real-time data. The history before the first release (October 2023) was still not public by month, except food and rents.

## The electronic card files

The ECT adapter has the same strict month pattern (`1960.1` would be refused). No ECT file with that fault has been seen, so it was not changed.
