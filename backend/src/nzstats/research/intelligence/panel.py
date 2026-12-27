"""The forecast panel (Phase 4AV): one row per institution, measure, publication day and target quarter.

Every vintage is kept and none replaces another. Three sources feed it, each with rules of its own already applied:

- the Reserve Bank's held Statement files: the projections proven by `rbnz_mps`, and the earlier projections the same
  file restates, proven by `rbnz_tracks` and dated by the Statement that first published them;
- banks' forecasts from `bank_analytics._prepare`, so a conflict, an undated note or a refused claim stays out;
- the Treasury's checked claims, where they name one quarter.

A horizon counts calendar quarters from the quarter of publication to the target quarter. A forecast published inside the
quarter it targets is a nowcast (0); one for a quarter that is over but not yet reported is a backcast (below 0).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Literal

from nzstats.research.bank_analytics import HISTORY_UNVERIFIED, _prepare
from nzstats.research.bank_forecast import NormalizedForecast
from nzstats.research.bank_outlook import measure_view_of, quarter_stated
from nzstats.research.bank_view import BankView
from nzstats.research.drafts import DraftAllowlist
from nzstats.research.intelligence.measures import SPECS, quarter_index
from nzstats.research.rbnz_mps import RBNZ_INTERPRETER_VERSION, quarter_of
from nzstats.research.rbnz_tracks import load_tracks
from nzstats.research.registry import Institution
from nzstats.research.table_store import latest_interpreter, load_forecasts
from nzstats.research.table_view import held_statements, newest_statements

__all__ = ["Conflict", "Panel", "PanelRow", "build_panel", "horizon", "horizon_bucket", "replace", "settle"]  # fmt: skip

Bucket = Literal["backcast", "nowcast", "h1", "h2", "h3", "h4", "h5_8", "h9"]
BUCKETS: tuple[Bucket, ...] = ("backcast", "nowcast", "h1", "h2", "h3", "h4", "h5_8", "h9")
Basis = Literal["own_document", "restated"]
ForecastKey = tuple[str, int, str, str]  # measure, document version, target quarter, figure


@dataclass(frozen=True)
class PanelRow:
    institution: str
    institution_name: str
    kind: str  # bank | central_bank | government
    measure: str
    published_on: date
    target: str  # YYYY-MM, the quarter's last month
    horizon: int
    value: Decimal
    basis: Basis  # read from the document that published it, or as a later document of the same institution restates it
    version_id: int
    source_cell: str | None
    current: bool  # the institution's view now, under the freshness rules of the consensus
    in_history: bool  # may be used for revisions and accuracy

    @property
    def key(self) -> ForecastKey:
        """What a statement built on this figure rests on. The figure is part of it: a document can be read again, and read
        differently, after a wrong reading was withdrawn."""
        return self.measure, self.version_id, self.target, f"{self.value.normalize():f}"


@dataclass(frozen=True)
class Conflict:
    """A later document restates an earlier projection with another figure. The original is kept."""

    institution: str
    measure: str
    published_on: date
    target: str
    kept_version: int
    other_version: int


@dataclass(frozen=True)
class Panel:
    rows: tuple[PanelRow, ...]
    conflicts: tuple[Conflict, ...]


def horizon(published_on: date, target: str) -> int:
    return quarter_index(target) - (published_on.year * 4 + (published_on.month - 1) // 3)


def horizon_bucket(quarters: int) -> Bucket:
    """One to four quarters ahead stay apart; only longer horizons are grouped."""
    if quarters < 0:
        return "backcast"
    if quarters == 0:
        return "nowcast"
    if quarters <= 4:
        return BUCKETS[quarters + 1]
    return "h5_8" if quarters <= 8 else "h9"


def _slot(r: PanelRow) -> tuple[str, str, date, str]:
    return r.institution, r.measure, r.published_on, r.target


def settle(rows: Iterable[PanelRow]) -> tuple[tuple[PanelRow, ...], tuple[Conflict, ...]]:
    """One row for each institution, measure, day and quarter: the original document, else its newest restatement."""
    kept: dict[tuple, PanelRow] = {}
    conflicts = []
    for r in sorted(rows, key=lambda r: (r.basis != "own_document", -r.version_id)):
        held = kept.setdefault(_slot(r), r)
        if held is not r and held.value != r.value:
            conflicts.append(Conflict(r.institution, r.measure, r.published_on, r.target, held.version_id, r.version_id))  # fmt: skip
    return tuple(sorted(kept.values(), key=_slot)), tuple(conflicts)


def _statement_rows(
    conn: sqlite3.Connection, registry: Mapping[str, Institution], allowlist: DraftAllowlist
) -> list[PanelRow]:
    if not allowlist.auto:
        return []
    newest = {int(row["version_id"]) for row, _ in newest_statements(conn, registry).values()}
    out = []
    for row, inst in held_statements(conn, registry):
        vid, day = int(row["version_id"]), date.fromisoformat(row["published_on"])

        def add(measure: str, on: date, target: str, value: Decimal, basis: Basis, cell: str | None,
                vid: int = vid, inst: Institution = inst) -> None:  # fmt: skip
            out.append(PanelRow(inst.key, inst.name, inst.kind, measure, on, target, horizon(on, target), value, basis,
                                vid, cell, vid in newest and basis == "own_document", True))  # fmt: skip

        if latest_interpreter(conn, vid) == RBNZ_INTERPRETER_VERSION:
            for f in load_forecasts(conn, vid):
                if f.kind == "forecast" and f.value is not None:
                    cell = f"{f.evidence['caption']}!{f.evidence['cell']}"
                    add(f.evidence["history_anchor"]["measure"], day, quarter_of(f.period_text), f.value, "own_document", cell)  # fmt: skip
        for t in load_tracks(conn, vid):
            basis: Basis = "own_document" if t.role == "own" else "restated"
            for target, value in t.points.items():
                add(t.measure, t.published_on, target, value, basis, t.cells[target])
    return out


def _claim_rows(view: BankView, statement_versions: set[int]) -> list[PanelRow]:
    """Banks' forecasts, and the Treasury's, in the measures of the panel."""

    def members(**kw: bool) -> list[NormalizedForecast]:
        prepared = _prepare(view, outlook_only=True, dated_only=True, **kw)
        return [n for items in prepared.partitions.values() for n in items]

    history, current = members(current=False, history=True), members(current=True)
    usable, now = {id(n) for n in history}, {id(n) for n in current}
    references = [n for n in view.markers if n.document_version_id not in statement_versions]
    found: list[PanelRow] = []
    for n in {id(n): n for n in (*history, *current, *references)}.values():
        measure, target, f = measure_view_of(n), quarter_stated(n), n.forecast
        if measure not in SPECS or target is None or f.value is None or not f.published_on:
            continue
        day = date.fromisoformat(f.published_on)
        reference = f.institution.kind != "bank"
        found.append(PanelRow(
            n.institution_key, f.institution.name, f.institution.kind, measure, day, target, horizon(day, target),
            Decimal(repr(f.value)), "own_document", n.document_version_id, None, reference or id(n) in now,
            (reference or id(n) in usable) and n.verifier_version not in HISTORY_UNVERIFIED,
        ))  # fmt: skip
    # Only the newest of an institution's figures for a quarter is its current view.
    newest: dict[tuple[str, str, str], date] = {}
    for r in found:
        slot = (r.institution, r.measure, r.target)
        newest[slot] = max(newest.get(slot, r.published_on), r.published_on)
    return [replace(r, current=r.current and r.published_on == newest[(r.institution, r.measure, r.target)])
            for r in found]  # fmt: skip


def _rows(
    conn: sqlite3.Connection,
    registry: Mapping[str, Institution],
    view: BankView,
    allowlist: DraftAllowlist,
) -> list[PanelRow]:
    versions = {int(row["version_id"]) for row, _ in held_statements(conn, registry)}
    return [*_statement_rows(conn, registry, allowlist), *_claim_rows(view, versions)]


def build_panel(
    conn: sqlite3.Connection,
    registry: Mapping[str, Institution],
    view: BankView,
    allowlist: DraftAllowlist,
) -> Panel:
    """Everything that may be compared, from what is stored now. Read-only."""
    return Panel(*settle(_rows(conn, registry, view, allowlist)))


def stated(conn: sqlite3.Connection, registry: Mapping[str, Institution], view: BankView,
           allowlist: DraftAllowlist) -> frozenset[ForecastKey]:  # fmt: skip
    """The key of every figure that may be shown now, before one is chosen for each quarter."""
    return frozenset(r.key for r in _rows(conn, registry, view, allowlist))
