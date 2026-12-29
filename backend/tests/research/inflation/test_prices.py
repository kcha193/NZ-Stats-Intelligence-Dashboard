from datetime import date

import pytest

from nzstats.adapters.spi.series import MONTHLY_FROM
from nzstats.research.inflation import design
from nzstats.research.inflation.prices import available_on, load
from tests.cpi_support import files as cpi_files
from tests.research.econometrics.support import NOW
from tests.research.inflation.support import SHARES, monthly, price_data, seed_prices, visible
from tests.spi_support import files, page


def test_the_weights_are_those_of_the_official_cpi_workbook():
    """Table 8 of the September 2026 CPI workbook, read here and not by the program."""
    from tests.research.inflation.table8 import weights

    official = weights()
    classes = {"rents_stock": "SE9041", "petrol": "SE907202", "diesel": "SE907203", "food": "SE901", "alcohol_tobacco": "SE902",
               "electricity": "SE904501", "gas": "SE904502", "domestic_air": "SE907303", "international_air": "SE907304", "accommodation": "SE9096"}  # fmt: skip
    for c in design.COMPONENTS:
        assert c.weights == pytest.approx(official[classes[c.slug]]), c.slug
    assert cpi_files("2026-09")


def test_the_printed_shares_and_the_monthly_dates_are_those_of_the_price_release():
    from nzstats.adapters.spi.adapter import SpiAdapter

    held = {s.definition.key: s.observations[-1].value for s in SpiAdapter().parse(page(), files()).series}  # fmt: skip
    assert {c.slug: held[f"spi.weight.{c.slug}"] for c in design.COMPONENTS} == SHARES
    assert held["spi.weight.total"] == design.PRINTED_TOTAL
    assert {c.slug: c.monthly_from for c in design.COMPONENTS if c.monthly_from} == {s: m for s, m in MONTHLY_FROM.items() if s in design.BY_SLUG}  # fmt: skip


def test_before_its_monthly_date_the_real_file_repeats_quarterly_figures_and_after_it_does_not():
    from nzstats.adapters.spi.adapter import SpiAdapter
    from nzstats.stats.periods import add_months

    held = {s.definition.key: {o.period: o.value for o in s.observations} for s in SpiAdapter().parse(page(), files()).series}  # fmt: skip
    for c in design.COMPONENTS:
        x = held[design.PREFIX + c.slug]
        flat = [m for m in x if m[5:] in ("03", "06", "09", "12") and add_months(m, -2) in x and x[m] == x[add_months(m, -1)] == x[add_months(m, -2)]]  # fmt: skip
        # Tax makes tobacco flat for real; nothing else is flat for a whole quarter once it is measured monthly.
        if c.monthly_from:
            assert flat and max(flat) < c.monthly_from, c.slug
        elif c.slug != "alcohol_tobacco":
            assert not flat, c.slug


def test_a_repeated_quarterly_figure_is_not_known_before_the_quarter_ends():
    assert available_on("electricity", "2024-07") == date(2024, 10, 19)
    assert available_on("electricity", "2024-10") == date(2024, 11, 19)
    assert available_on("food", "2024-07") == date(2024, 8, 19)


def test_what_was_known_on_a_day_never_holds_a_later_month():
    data = price_data(visible(monthly()))
    known = data.known(date(2024, 8, 25))
    assert known.last("food") == "2024-07" and known.last("electricity") == "2024-06"
    changed = {s: {m: v * (9 if available_on(s, m) > date(2024, 8, 25) else 1) for m, v in x.items()} for s, x in visible(monthly()).items()}  # fmt: skip
    assert price_data(changed).known(date(2024, 8, 25)).levels == known.levels


def test_a_missing_month_leaves_its_quarter_out():
    levels = visible(monthly())
    del levels["domestic_air"]["2020-05"]
    quarterly = price_data(levels).held().quarterly("domestic_air")
    assert "2020-06" not in quarterly and {"2020-03", "2020-09"} <= quarterly.keys()


def test_a_quarterly_figure_repeated_by_month_waits_for_the_end_of_its_quarter():
    """Before October 2024 the file gives electricity one figure for all three months, so its first month holds the whole quarter."""
    levels = visible(monthly())
    levels["electricity"] = {m: v for m, v in levels["electricity"].items() if m <= "2024-07"}
    held = price_data(levels).held().levels["electricity"]
    assert "2024-07" not in held and max(held) == "2024-06"


def test_new_basket_weights_are_noticed():
    levels = visible(monthly())
    assert price_data(levels).weights_changed == []
    assert price_data(levels, {**SHARES, "petrol": 3.6}).weights_changed == ["petrol"]


def test_stored_prices_are_read_back(conn):
    levels = visible(monthly())
    seed_prices(conn, levels, last="2026-10")
    seed_prices(conn, levels)
    data = load(conn, NOW)
    assert data.newest("food") == levels["food"]
    assert [max(c.points) for c in data.copies["food"]] == ["2026-10", "2026-11"]
    assert data.shares == SHARES and data.weights_changed == []
    assert load(conn, NOW).fingerprint == data.fingerprint
    _, authentic = data.out_by(date(2026, 12, 1))
    assert data.out_by(date(2026, 12, 1))[0].last("food") == "2026-10"
    assert isinstance(authentic, bool)
