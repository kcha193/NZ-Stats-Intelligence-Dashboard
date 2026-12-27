"""Response models for the forecast intelligence route (Phase 4AV). An allowlist, like `bank_models`.

Values carry the precision they were stored with. Every statistic has its sample size beside it, and every place where the
data are too thin has a sentence saying so instead of a number.
"""

from __future__ import annotations

from typing import Literal

from nzstats.research.api_models import _Out

AiState = Literal["shown", "not_run", "none_passed", "not_permitted"]


class MeasureOut(_Out):
    key: str
    indicator: str
    title: str
    definition: str
    source: str
    decimals: int


class CoverageOut(_Out):
    institution: str
    institution_name: str
    kind: str
    measure: str
    vintages: int
    first_published_on: str
    last_published_on: str
    first_target: str
    last_target: str
    forecasts: int
    restated: int  # taken from a later document that restates the earlier projection
    scored: int


class FactOut(_Out):
    id: str
    kind: str
    measure: str
    text: str
    source: str


class InsightOut(_Out):
    statement: str
    interpretation: str
    fact_ids: list[str]
    model: str
    created_at: str


class ChangeOut(_Out):
    target: str
    from_day: str
    to_day: str
    old: float
    new: float
    change: float
    material: bool


class RevisionTableOut(_Out):
    institution: str
    institution_name: str
    measure: str
    vintages: list[str]
    targets: list[str]
    values: list[list[float | None]]  # one row per vintage, one column per target
    changes: list[ChangeOut]
    cumulative: dict[str, float]
    threshold: float | None
    threshold_basis: str | None
    up: int
    down: int
    unchanged: int
    material: int
    mean: float | None
    mean_absolute: float | None
    largest: ChangeOut | None


class ScoredOut(_Out):
    institution: str
    institution_name: str
    measure: str
    published_on: str
    target: str
    horizon: int
    bucket: str
    forecast: float
    restated: bool
    first: float
    first_basis: str
    first_released_on: str
    latest: float
    error_first: float
    error_latest: float
    no_change: float | None


class RelativeOut(_Out):
    rule: str
    n: int
    mae_ratio: float | None
    rmse_ratio: float | None
    dm_statistic: float | None
    dm_p_value: float | None
    on_revised_data: int


class AccuracyOut(_Out):
    institution: str
    institution_name: str
    measure: str
    bucket: str
    against: Literal["first", "latest"]
    segment: str | None  # None: every scored quarter
    n: int
    first_target: str
    last_target: str
    bias: float | None
    mae: float | None
    rmse: float | None
    median_ae: float | None
    mae_low: float | None
    mae_high: float | None
    direction_hits: int | None
    direction_n: int | None
    relative: list[RelativeOut]
    reason: str | None


class RankingOut(_Out):
    measure: str
    bucket: str
    against: Literal["first", "latest"]
    names: list[str]
    mae: list[float]
    n: int
    reason: str | None


class RuleRecordOut(_Out):
    measure: str
    rule: str
    steps: int
    n: int
    first_target: str
    last_target: str
    bias: float
    mae: float
    rmse: float
    median_ae: float
    mae_low: float | None
    mae_high: float | None
    dm_p_value: float | None


class SurpriseOut(_Out):
    institution: str
    institution_name: str
    measure: str
    target: str
    released_on: str
    forecast_published_on: str
    forecast: float
    actual: float
    actual_basis: str
    surprise: float
    direction: Literal["above", "below", "in_line"]
    earlier: int
    percentile: float | None
    standardised: float | None


class SurpriseIndexOut(_Out):
    institution_name: str
    value: float | None
    target: str | None
    reason: str | None


class HeldForecastOut(_Out):
    institution_name: str
    published_on: str
    value: float


class ConsensusCellOut(_Out):
    measure: str
    target: str
    state: Literal["no_bank", "one_bank", "two_banks", "consensus"]
    n: int
    banks: list[HeldForecastOut]
    references: list[HeldForecastOut]
    stale: list[str]
    median: float | None
    mean: float | None
    low: float | None
    high: float | None
    lower_quartile: float | None
    upper_quartile: float | None
    standard_deviation: float | None
    oldest_days: int | None


class IntelligenceOut(_Out):
    as_of: str
    measures: list[MeasureOut]
    coverage: list[CoverageOut]
    facts: list[FactOut]
    insights: list[InsightOut]
    ai_state: AiState
    revisions: list[RevisionTableOut]
    scored: list[ScoredOut]
    pending: int
    excluded: dict[str, int]
    accuracy: list[AccuracyOut]
    rankings: list[RankingOut]
    rule_records: list[RuleRecordOut]
    surprises: list[SurpriseOut]
    surprise_indices: list[SurpriseIndexOut]
    consensus: list[ConsensusCellOut]
    min_metric: int
    min_consensus: int
