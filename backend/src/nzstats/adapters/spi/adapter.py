"""Monthly Selected price indexes: food, housing, transport and other prices from one official CSV.

Food is required: it has official percentages to reconcile with. Any other series with a problem is left out with a warning, so
it takes away only what reads it. The workbook (shares of the CPI basket) is optional.
"""

from __future__ import annotations

import csv
import io
import logging
import math
import re
from collections.abc import Iterator, Mapping
from typing import NoReturn

from nzstats.adapters.base import Finding, ParsedBundle, ParsedSeries
from nzstats.adapters.spi.series import (
    BY_KEY,
    BY_REFERENCE,
    CSV_FILE,
    FOOD,
    FOOD_MONTH,
    FOOD_YEAR,
    KEYS,
    SHARES,
    SLUG,
    SUBJECT,
    WEIGHT_PREFIX,
    WORKBOOK_FILE,
    share_definition,
)
from nzstats.adapters.spi.workbook import read_shares
from nzstats.clock import AKL
from nzstats.domain import ErrorClass, IngestError, Observation, ObsStatus, Point, SeriesDef
from nzstats.sources.calendar import parse_title
from nzstats.sources.release_page import ReleasePage
from nzstats.stats.periods import add_months, month_range

log = logging.getLogger(__name__)
LAYOUT_VERSION = "spi-1"
HEADER = ["Series_reference", "Period", "Data_value", "STATUS", "UNITS", "Subject", "Group", "Series_title_1", "Series_title_2", "Series_title_3"]  # fmt: skip
MAX_FILE, MAX_ROWS = 40_000_000, 300_000  # November 2026: 10.9 MB and about 70,000 rows
PERIOD = re.compile(r"[1-9][0-9]{3}\.(0[1-9]|1[0-2])")
SHORT_OCTOBER = re.compile(r"[1-9][0-9]{3}\.1")
STATUS = {"FINAL": ObsStatus.FINAL, "P": ObsStatus.PROVISIONAL, "REVISED": ObsStatus.UNKNOWN}
PCT_TOLERANCE = (
    0.05 + 1e-6
)  # the percentages are printed to one decimal; measured maximum 0.05000000005
# Above the largest move since 2011 of each kind: 71% (international air, July 2021), 43% (diesel, March 2026).
LARGE_MOVE = 0.25


def _fail(message: str) -> NoReturn:
    raise IngestError(ErrorClass.VALIDATION_FAILED, message)


def _layout(message: str) -> NoReturn:
    raise IngestError(ErrorClass.LAYOUT_CHANGED, message)


class _Bad(Exception):
    """A problem confined to one series. Its text is ours, never the file's."""


def _rows(raw: bytes) -> Iterator[list[str]]:
    if len(raw) > MAX_FILE:
        _fail("Selected price indexes file exceeds size limit")
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        if next(reader, None) != HEADER:
            _layout("Selected price indexes CSV schema changed")
        for n, row in enumerate(reader):
            if n >= MAX_ROWS:
                _fail("Selected price indexes file exceeds row limit")
            if len(row) != len(HEADER):
                _layout("Selected price indexes CSV has malformed rows")
            yield row
    except (UnicodeError, csv.Error) as exc:
        raise IngestError(
            ErrorClass.LAYOUT_CHANGED, "Selected price indexes file cannot be decoded"
        ) from exc


def _points(rows: list[list[str]], reference: str) -> dict[str, tuple[float, ObsStatus]]:
    """One series. "NA" is a month Stats NZ states as missing: it is left out, never filled."""
    out: dict[str, tuple[float, ObsStatus]] = {}
    seen: set[str] = set()
    for row in rows:
        # Two of twelve releases wrote October as "1960.1", a number that lost its zero. January is always ".01", and a file where it
        # is not has a gap or a repeated month below.
        month = f"{row[1]}0" if SHORT_OCTOBER.fullmatch(row[1]) else row[1]
        if not PERIOD.fullmatch(month):
            raise _Bad("has a malformed period")
        period = month.replace(".", "-")
        if period in seen:
            raise _Bad("repeats a month")
        if period > reference:
            raise _Bad("has a month after the reference month")
        seen.add(period)
        if row[3] not in STATUS:
            raise _Bad("has an unknown status")
        if row[2] == "NA":
            continue
        try:
            value = float(row[2])
        except ValueError:
            raise _Bad("has a value that is not a number") from None
        if not math.isfinite(value):
            raise _Bad("has a value that is not a number")
        out[period] = (value, STATUS[row[3]])
    if not out or max(seen) != reference:
        raise _Bad("does not include the reference month")
    if len(seen) != len(month_range(min(seen), reference)):
        raise _Bad("has a gap")
    return out


def _index(ref: str, rows: list[list[str]], reference: str) -> ParsedSeries:
    pin = BY_REFERENCE[ref]
    if any(tuple(r[4:]) != ("Index", SUBJECT, pin.group, *pin.titles) for r in rows):
        raise _Bad("has different metadata")
    points = _points(rows, reference)
    if any(v <= 0 for v, _ in points.values()):
        raise _Bad("has an index that is not positive")
    month, value = pin.base
    if points.get(month, (None,))[0] != value:
        raise _Bad("is on a different base")
    key = pin.definition.key
    return ParsedSeries(
        pin.definition, tuple(Observation(key, p, *points[p]) for p in sorted(points))
    )


def _reconcile_food(food: ParsedSeries, rows: dict[str, list[list[str]]], reference: str) -> None:
    """The food index must give Stats NZ's own monthly and annual percentages, month by month."""
    level = {o.period: o.value for o in food.observations}
    for ref, lag in ((FOOD_MONTH, 1), (FOOD_YEAR, 12)):
        if ref not in rows:
            _layout("the official food percentages are missing")
        try:
            official = _points(rows[ref], reference)
        except _Bad as exc:
            _fail(f"the official food percentage {exc}")
        for period, (pct, _) in official.items():
            before = level.get(add_months(period, -lag))
            if before is None or period not in level:
                continue
            if not abs((level[period] / before - 1) * 100 - pct) <= PCT_TOLERANCE:
                _fail(f"food prices do not reconcile with the official percentage for {period}")


class SpiAdapter:
    series_slug = SLUG
    required_downloads = (CSV_FILE,)
    optional_downloads = (WORKBOOK_FILE,)
    optional_series_prefixes = (WEIGHT_PREFIX,)
    previous_keys = KEYS
    preserve_publication_coverage = True
    explained = False  # read for the inflation page; no story of its own

    def parse(self, page: ReleasePage, files: Mapping[str, bytes]) -> ParsedBundle:
        title = parse_title(page.title)
        reference = title.reference_period
        if title.series_slug != SLUG:
            _fail("Selected price indexes source title does not match adapter")
        if not reference or reference >= page.published_at.astimezone(AKL).strftime("%Y-%m"):
            _fail("Selected price indexes reference month is incompatible with publication")
        wanted = {*BY_REFERENCE, FOOD_MONTH, FOOD_YEAR}
        rows: dict[str, list[list[str]]] = {}
        for row in _rows(files[CSV_FILE]):
            if row[0] in wanted:
                rows.setdefault(row[0], []).append(row)
        series, notes = [], []
        for ref, pin in BY_REFERENCE.items():
            try:
                if ref not in rows:
                    raise _Bad("is not in the file")
                series.append(_index(ref, rows[ref], reference))
            except _Bad as exc:
                if pin.definition.key == FOOD:
                    _fail(f"the food price index {exc}")
                notes.append(f"{pin.definition.key} left out: it {exc}")
        _reconcile_food(next(s for s in series if s.definition.key == FOOD), rows, reference)
        shares, warnings = self._shares(files.get(WORKBOOK_FILE), reference)
        return ParsedBundle(LAYOUT_VERSION, (*series, *shares), (*notes, *warnings))

    @staticmethod
    def _shares(raw: bytes | None, reference: str) -> tuple[list[ParsedSeries], list[str]]:
        if raw is None:
            return [], ["shares of the CPI basket unavailable: workbook not downloaded"]
        try:
            shares = read_shares(raw)
        except Exception:  # optional input: nothing it does may block the price indexes
            log.warning("Selected price indexes workbook could not be read", exc_info=True)
            return [], ["shares of the CPI basket unavailable: workbook layout changed"]
        out = []
        for slug in (*SHARES.values(), "total"):
            d = share_definition(slug)
            out.append(ParsedSeries(d, (Observation(d.key, reference, shares[slug], ObsStatus.FINAL),)))  # fmt: skip
        return out, []

    def validate(
        self,
        bundle: ParsedBundle,
        *,
        reference_period: str | None,
        previous: Mapping[str, Mapping[str, Point]],
    ) -> list[Finding]:
        findings: list[Finding] = []

        def add(rule: str, severity: str, message: str) -> None:
            findings.append(Finding(rule, severity, message))

        keys = [s.definition.key for s in bundle.series]
        if len(keys) != len(set(keys)):
            add("duplicates", "error", "Duplicate price series")
        if FOOD not in keys:
            add("coverage", "error", "The food price index is missing")
        for s in bundle.series:
            d, now = s.definition, {o.period: o.value for o in s.observations}
            if d.key != _expected(d.key).key or d.definition_id != d.key:
                add("metadata", "error", "Unexpected price series")
            if max(now) != reference_period:
                # Rents were "NA" in the newest month of two releases. What reads them waits; food and the others do not.
                add("reference", "error" if d.key == FOOD else "warning", f"{d.key} does not end at the release's reference month")  # fmt: skip
            before = previous.get(d.key) or {}
            if lost := set(before) - set(now):
                # Only food blocks the release; a shorter history elsewhere takes away only what needs it.
                add("coverage", "error" if d.key == FOOD else "warning", f"Published months lost for {d.key}: {len(lost)} ({min(lost)} to {max(lost)})")  # fmt: skip
            changed = [p for p in set(before) & set(now) if abs(before[p].value - now[p]) > 1e-9]
            if changed:
                add("revisions", "warning", f"Historical revisions captured: {d.key}, {len(changed)} months from {min(changed)}")  # fmt: skip
            if d.unit == "index" and reference_period:
                last = now.get(add_months(reference_period, -1))
                if last and abs(now.get(reference_period, last) / last - 1) > LARGE_MOVE:
                    add("structural_change", "warning", f"Large price movement: {d.key}")
        for key in previous:
            if previous[key] and key not in keys:
                add("optional", "warning", f"Price series no longer read: {key}")
        return findings


def _expected(key: str) -> SeriesDef:
    if key.startswith(WEIGHT_PREFIX):
        return share_definition(key.removeprefix(WEIGHT_PREFIX))
    if key not in BY_KEY:
        _fail("Unexpected price series")
    return BY_KEY[key].definition
