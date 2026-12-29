"""Which CPI releases exist and which of them this program reads (Phase 5C, monthly CPI readiness).

Stats NZ, "Moving to a monthly CPI: progress" (read 29 December 2026): the CPI of the March 2027 quarter comes out on 23 April 2027 as
before. Two transitional monthly reports follow, April 2027 on 28 May and May 2027 on 29 June, both stated to be unofficial. The first
official monthly CPI comes out on 29 July 2027 with the June 2027 month and the June quarter together. The quarterly CPI continues.
All of them carry the title "Consumers price index: ...", so the calendar gives them one series slug.

Only quarterly figures are read. A month that does not end a quarter has no quarterly figure, so its release is left alone: not
downloaded, not retried, not reported late. A release for a month that ends a quarter is always tried, whatever its title says, because
it must carry the quarterly CPI: if its files have changed, the reader refuses it and says so.
"""

from __future__ import annotations

from nzstats.stats.cpi import is_quarter_end

SLUG = "consumers-price-index"
FIRST_OFFICIAL_MONTH = "2027-06"
TRANSITIONAL_MONTHS = ("2027-04", "2027-05")
FIRST_OFFICIAL_RELEASE = "2027-07-29"
SOURCE = "https://www.stats.govt.nz/topics/moving-to-a-monthly-cpi/"

# SQL over a `release` row aliased `r`: true for releases an adapter can read. A release with no month is tried as before.
READ_SQL = (
    f"NOT (r.series_slug = '{SLUG}' AND r.reference_period IS NOT NULL"
    " AND substr(r.reference_period, 6) NOT IN ('03', '06', '09', '12'))"
)


def kind(reference_period: str) -> str:
    """quarterly | transitional (published as unofficial) | monthly."""
    if reference_period in TRANSITIONAL_MONTHS:
        return "transitional"
    return "quarterly" if is_quarter_end(reference_period) else "monthly"
