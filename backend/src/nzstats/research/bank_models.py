"""Response models for the internal bank-intelligence routes (Phase 4AE). An allowlist, like `api_models`.

These are served only on the loopback draft router (`bank_api`). No raw model output, reviewer, note, error text or
document text beyond the evidence quotes the draft page already shows has a field here.
"""

from __future__ import annotations

from typing import Literal

from nzstats.research.api_models import (
    ConsensusGroupOut,
    ContributorOut,
    ForecastComparisonOut,
    ForecastHistoryOut,
    ForecastOut,
    _Out,
)
from nzstats.research.bank_forecast import Adjustment
from nzstats.research.bank_status import State
from nzstats.research.banks import ReportKind

NOT_A_MARKET_CONSENSUS = "Not a market consensus."
ConsensusTitle = Literal["Consensus of banks", "Two-bank comparison", "Insufficient banks"]


class BankExclusionOut(_Out):
    """A claim or forecast left out of an analysis. `code` and `reason` are fixed strings, never source text."""

    institution_key: str
    summary_id: int
    claim_path: str | None
    code: str
    reason: str


class OutlookPointOut(_Out):
    period: str  # the quarter's last month, YYYY-MM
    value: float


class OutlookPathOut(_Out):
    """One institution's current forecasts of one measure, all from documents that state it the same way."""

    key: str
    name: str
    kind: str  # bank | central_bank | government
    published_on: str | None
    points: list[OutlookPointOut]


class OutlookMeasureOut(_Out):
    """Official results and the forecasts of exactly the same measure: never two definitions on one axis."""

    key: str
    indicator: str
    title: str
    definition: str
    unit: Literal["percent"] = "percent"
    decimals: int
    actual_source: str
    actuals: list[OutlookPointOut]
    paths: list[OutlookPathOut]


class OutlookCoverageOut(_Out):
    """What is held for one institution and indicator. `reason` is fixed wording, never source text."""

    institution_key: str
    institution_name: str
    kind: str
    indicator: str
    state: Literal["current", "held_back", "none", "not_permitted"]
    figures: int
    published_on: str | None
    reason: str | None


class OutlookOut(_Out):
    measures: list[OutlookMeasureOut]
    coverage: list[OutlookCoverageOut]


class BankConsensusGroupOut(ConsensusGroupOut):
    adjustment: Adjustment
    title: ConsensusTitle
    disclaimer: Literal["Not a market consensus."] = NOT_A_MARKET_CONSENSUS
    markers: list[ContributorOut]  # reference institutions on the same measure; never contributors


class BankConsensusOut(_Out):
    groups: list[BankConsensusGroupOut]
    excluded: list[BankExclusionOut]


class DivergenceBankOut(_Out):
    key: str
    name: str
    value: float
    distance_from_median: float  # signed: this bank minus the group median


class DivergenceOut(_Out):
    group_key: str
    indicator: str
    indicator_name: str
    basis_label: str  # the measure (annual or quarterly change...), from the group
    adjustment: Adjustment
    horizon_label: str
    unit_label: str
    spread: float  # maximum minus minimum
    median: float
    banks: list[DivergenceBankOut]


# --- the route responses ------------------------------------------------------------------------------------------
# Same wording as `drafts_api.NOTICE` (a test pins them together); kept here so this module needs no draft import.
NOTICE = (
    "AI-generated analysis for internal use. Claims are checked automatically against source documents but may"
    " contain errors. Not independently reviewed."
)
VIEW_REASONS = {
    "claim_failed_checks": "The claim failed an automated check against its source.",
    "claim_has_warning": "The claim raised an automated warning.",
    "third_party_issuer": "The forecast is attributed to another organisation, not to this bank.",
    "no_value": "The claim states a direction but no number.",
    "table_third_party": "The table attributes the figure to another organisation, not to this bank.",
    "reconciliation_rounding": (
        "The table figure differs from the bank's checked claim only by rounding; the claim is used."
    ),
    "table_unresolved_reconciliation": (
        "The table figure and the bank's checked claim differ in unit, horizon or attribution, or cannot be"
        " matched one-to-one; neither is guessed."
    ),
}


class BankRefOut(_Out):
    key: str
    name: str


class BankForecastOut(_Out):
    forecast: ForecastOut
    claim_path: str
    report_kind: ReportKind
    adjustment: Adjustment
    geography: str
    measure: str
    forecast_author: str | None
    verifier_version: str
    document_version_id: int
    # How the figure was read: a checked model claim, or read directly from a table in the PDF (Phase 4AF).
    extraction_method: Literal["llm_verified", "table"] = "llm_verified"
    # `as_at`: the document states no publication date, so its own printed "as at" date stands in (Phase 4AT).
    date_basis: Literal["published", "as_at"] = "published"


class BankComparisonOut(_Out):
    adjustment: Adjustment
    comparison: ForecastComparisonOut


class BankVintageOut(_Out):
    """A bank's newest dated outlook report against the newest one whose figures were accepted (Phase 4AH).

    `state` is the newest report's: `read`, `incomplete` (a table cell refused or printed without a value),
    `incomplete_scenario` (only scenario cells refused) or `not_read`. `current` is true only when the newest report
    was read and is also the newest accepted one. Dates and fixed words only, never document text.
    """

    institution_key: str
    latest_published_on: str
    latest_accepted_on: str | None
    state: Literal["read", "incomplete", "incomplete_scenario", "not_read"]
    current: bool


class BankForecastsOut(_Out):
    notice: str = NOTICE
    banks: list[BankRefOut]
    forecasts: list[BankForecastOut]
    comparison: list[BankComparisonOut]
    excluded: list[BankExclusionOut]
    # How table-read figures compare with the checked claims, by fixed class (counts only). Agreement is not proof.
    table_reconciliation: dict[str, int] = {}
    # Latest published against latest accepted outlook report, per bank (Phase 4AH); additive.
    vintages: list[BankVintageOut] = []


class BankHistoryOut(_Out):
    adjustment: Adjustment
    history: ForecastHistoryOut


class BankRevisionsOut(_Out):
    histories: list[BankHistoryOut]
    excluded: list[BankExclusionOut]


class BankConsensusViewOut(_Out):
    consensus: BankConsensusOut
    divergence: list[DivergenceOut]


class BankStanceOut(_Out):
    text: str
    claim_status: Literal["clean", "warning", "failed"]
    label: Literal["AI interpretation"] = "AI interpretation"


class BankCardOut(_Out):
    key: str
    name: str
    state: State
    # The report series behind a series-level state (e.g. "Weekly Note" when only that series is missing), so a card
    # never says "nothing received" beside a report it did receive. None when the state applies to the whole bank.
    worst_series: str | None
    report_name: str | None
    published_on: str | None
    stance: BankStanceOut | None


class BankSummaryOut(_Out):
    notice: str = NOTICE
    cards: list[BankCardOut]


class SeriesStatusOut(_Out):
    series_key: str
    series_name: str
    state: State
    newest_published_on: str | None
    ingested_at: str | None  # Pacific/Auckland
    analysed_at: str | None
    last_checked_at: str | None


class BankStatusOut(_Out):
    key: str
    name: str
    state: State
    series: list[SeriesStatusOut]


class BankFreshnessOut(_Out):
    banks: list[BankStatusOut]
    exit_code: int
