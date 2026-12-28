"""The page's response models (Phase 5B): an allowlist. Codes are fixed words; the page turns them into sentences."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from nzstats.clock import to_akl_iso
from nzstats.research.econometrics import design
from nzstats.research.econometrics.evaluate import Cell, ModelResult
from nzstats.research.econometrics.models import spec
from nzstats.research.econometrics.nowcast import Nowcast
from nzstats.research.econometrics.store import Run

TargetKey = Literal["gdp", "cpi", "unemployment"]
HorizonKey = Literal["h0", "h1", "h2", "h3", "h4"]
StatusKey = Literal["benchmark", "experimental", "candidate", "proven"]

COLUMNS = {
    "cards": "Card spending", "core": "Core retail card spending", "services": "Services card spending", "fuel": "Fuel card spending",
    "consumables": "Grocery card spending", "momentum": "Three-month card momentum", "employment": "Employment growth",
    "unemployment": "Change in unemployment", "gdp_last": "Last GDP figure", "gdp_mean4": "GDP over four quarters",
    "cpi_annual": "Annual inflation", "wages": "Wage growth", "last": "Last published figure", "mean4": "Last four quarters",
    "food": "Food prices", "petrol": "Petrol prices", "non_tradables": "Non-tradable prices", "gap": "Unemployment gap",
    "factor": "Common factor of card spending", "cash_rate": "Change in the cash rate", "migration": "Change in net migration",
}  # fmt: skip


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EconStatusOut(_Out):
    building: bool
    checked_at: str | None
    outcome: Literal["stored", "unchanged", "no_data", "failed"] | None


class EconPartOut(_Out):
    key: str
    title: str
    value: float


class EconStepOut(_Out):
    day: str
    releases: list[str]
    corrected: list[str] = []  # releases whose figures were replaced that day
    value: float
    change: float | None  # against the step before
    real_time: bool


class EconAlternativeOut(_Out):
    model: str
    title: str
    family: str
    status: StatusKey
    value: float


class EconPreviousOut(_Out):
    value: float
    created_at: str
    model: str
    title: str


class EconReserveBankOut(_Out):
    measure: str
    value: float
    published_on: str
    compared_with: float  # our figure for the same measure
    difference: float


class EconTrainingOut(_Out):
    first: str
    last: str
    rows: int | None
    penalty: float | None
    predictors: list[str]


class EconNowcastOut(_Out):
    target: TargetKey
    quarter: str
    horizon: HorizonKey
    model: str
    title: str
    family: str
    status: StatusKey
    usual_gap: bool
    value: float
    low: float | None
    high: float | None
    annual: float | None
    base: float
    parts: list[EconPartOut]
    weights: list[EconPartOut]
    path: list[EconStepOut]
    training: EconTrainingOut
    alternatives: list[EconAlternativeOut]
    previous: EconPreviousOut | None
    reserve_bank: EconReserveBankOut | None


class EconModelOut(_Out):
    model: str
    title: str
    family: str
    status: StatusKey
    reasons: list[str]
    n: int | None
    rmse: float | None
    mae: float | None
    bias: float | None
    median_ae: float | None
    ratio: float | None
    ratio_low: float | None
    ratio_high: float | None
    calm_ratio: float | None
    r2: float | None
    wins: int
    direction_right: int
    direction_of: int
    holm_p: float | None
    cw_p: float | None
    better: bool
    holdout_n: int | None
    holdout_rmse: float | None
    holdout_ratio: float | None
    holdout_r2: float | None
    covered: int | None
    coverage_of: int | None
    coverage_width: float | None
    interval_shown: bool


class EconSplitOut(_Out):
    name: str
    n: int
    rmse: dict[str, float]


class EconCellOut(_Out):
    target: TargetKey
    horizon: HorizonKey
    reference: str
    headline: str
    development: tuple[str, str]
    development_n: int  # quarters; a model's own count is empty below eight
    holdout: tuple[str, str] | None
    holdout_n: int
    models: list[EconModelOut]
    splits: list[EconSplitOut]


class EconSeriesOut(_Out):
    key: str
    name: str
    frequency: str
    unit: str
    adjusted: bool
    first: str
    last: str
    observations: int
    missing: int
    lag: int
    copies: int
    revised: int
    mean_revision: float | None


class EconRealTimeOut(_Out):
    target: TargetKey
    real_time: int
    origins: int


class EconStateModelOut(_Out):
    model: str
    states: int
    means: list[float]
    bic: float
    log_score: float
    agreement: float | None
    later_start: float | None
    supported: bool


class EconGrowthPointOut(_Out):
    quarter: str
    growth: float
    rule: Literal["contraction", "recovery", "slowdown", "expansion"]
    filtered: float | None
    smoothed: float | None


class EconInflationPointOut(_Out):
    quarter: str
    annual: float
    rule: Literal["below", "inside", "above"]
    move: Literal["rising", "falling", "steady"]
    filtered: float | None
    smoothed: float | None


class EconGrowthOut(_Out):
    last: str
    chosen: str | None
    breaks: list[str]
    models: list[EconStateModelOut]
    path: list[EconGrowthPointOut]


class EconInflationOut(_Out):
    last: str
    chosen: str | None
    breaks: list[str]
    models: list[EconStateModelOut]
    path: list[EconInflationPointOut]


class EconFactorPointOut(_Out):
    month: str
    value: float


class EconPastOut(_Out):
    created_at: str
    target: TargetKey
    quarter: str
    horizon: HorizonKey
    title: str
    status: StatusKey
    value: float


class EconRunOut(_Out):
    id: int
    created_at: str
    design_version: str
    code_version: str
    fingerprint: str
    seconds: float
    nowcasts: list[EconNowcastOut]
    cells: list[EconCellOut]
    growth: EconGrowthOut | None
    inflation: EconInflationOut | None
    factor: list[EconFactorPointOut]
    series: list[EconSeriesOut]
    real_time: list[EconRealTimeOut]
    failed: list[str]  # parts of the regimes that broke, as against had too little data


class EconometricsPageOut(_Out):
    run: EconRunOut | None
    status: EconStatusOut
    history: list[EconPastOut]


class EconBacktestPointOut(_Out):
    quarter: str
    actual: float
    values: dict[str, float]


class EconBacktestOut(_Out):
    target: TargetKey
    horizon: HorizonKey
    holdout_from: str
    points: list[EconBacktestPointOut]


def _part(key: str, value: float) -> EconPartOut:
    return EconPartOut(key=key, title=COLUMNS.get(key, key), value=value)


def _model(target: design.Target, r: ModelResult) -> EconModelOut:
    s, d, h, c = spec(target, r.model), r.development, r.holdout, r.coverage
    low, high = r.ratio_interval or (None, None)
    return EconModelOut(
        model=r.model, title=s.title, family=s.family, status=r.status, reasons=list(r.reasons),
        n=d.n if d else None, rmse=d.rmse if d else None, mae=d.mae if d else None, bias=d.bias if d else None,
        median_ae=d.median_ae if d else None, ratio=r.ratio, ratio_low=low, ratio_high=high, calm_ratio=r.calm_ratio, r2=r.r2,
        wins=r.wins, direction_right=r.direction[0], direction_of=r.direction[1], holm_p=r.holm_p, cw_p=r.cw_p, better=r.better,
        holdout_n=h.n if h else None, holdout_rmse=h.rmse if h else None, holdout_ratio=r.holdout_ratio, holdout_r2=r.holdout_r2,
        covered=c.hits if c else None, coverage_of=c.n if c else None, coverage_width=c.width if c else None,
        interval_shown=bool(c and c.shown),
    )  # fmt: skip


def cell_out(target: design.Target, horizon: design.Horizon, c: Cell) -> EconCellOut:
    late = sum(q >= design.HOLDOUT_FROM for q in c.actual)
    return EconCellOut(
        target=target, horizon=horizon, reference=c.reference, headline=c.headline, development=c.development, holdout=c.holdout,
        development_n=len(c.actual) - late, holdout_n=late,
        models=[_model(target, r) for r in c.models.values()],
        splits=[EconSplitOut(name=n, n=s["n"], rmse=s["rmse"]) for n, s in c.splits.items()],
    )  # fmt: skip


def nowcast_out(n: Nowcast, run: Run, previous: EconPreviousOut | None, reserve_bank: EconReserveBankOut | None) -> EconNowcastOut:  # fmt: skip
    s, d = spec(n.target, n.model), n.detail
    path, before = [], None
    for step in d["path"]:
        path.append(EconStepOut(**step, change=None if before is None else step["value"] - before))
        before = step["value"]
    others = [o for o in run.nowcasts if (o.target, o.quarter) == (n.target, n.quarter) and o.model != n.model]  # fmt: skip
    known = max(run.cells[n.target, n.horizon].actual)
    return EconNowcastOut(
        target=n.target, quarter=n.quarter, horizon=n.horizon, model=n.model, title=s.title, family=s.family, status=n.status,
        usual_gap=d["usual_gap"], value=n.value, low=None if n.half_width is None else n.value - n.half_width,
        high=None if n.half_width is None else n.value + n.half_width, annual=n.annual, base=d["base"],
        parts=[_part(k, v) for k, v in d["contributions"].items()],
        weights=[EconPartOut(key=k, title=spec(n.target, k).title, value=v) for k, v in d.get("weights", {}).items()],
        path=path, training=EconTrainingOut(first=d.get("first", design.TRAIN_FROM), last=d.get("last", known), rows=d.get("rows"), penalty=d.get("penalty"),
                                            predictors=[COLUMNS.get(c, c) for c in s.columns]),
        alternatives=[EconAlternativeOut(model=o.model, title=spec(o.target, o.model).title, family=spec(o.target, o.model).family,
                                         status=o.status, value=o.value) for o in others],
        previous=previous, reserve_bank=reserve_bank,
    )  # fmt: skip


def _states(body: dict) -> dict:
    return {
        **{k: body[k] for k in ("last", "chosen", "breaks", "path")},
        "models": [{"model": k, **v} for k, v in body["models"].items()],
    }


def run_out(run: Run, nowcasts: list[EconNowcastOut]) -> EconRunOut:
    growth, inflation = run.regimes["growth"], run.regimes["inflation"]
    return EconRunOut(
        id=run.id, created_at=to_akl_iso(run.created_at), design_version=run.design_version, code_version=run.code_version,
        fingerprint=run.fingerprint[:12], seconds=run.seconds, nowcasts=nowcasts,
        cells=[cell_out(t, h, c) for (t, h), c in run.cells.items()],
        growth=EconGrowthOut(**_states(growth)) if growth else None,
        inflation=EconInflationOut(**_states(inflation)) if inflation else None,
        factor=[EconFactorPointOut(**p) for p in run.regimes["factor"]],
        series=[EconSeriesOut(**s) for s in run.data["series"]],
        real_time=[EconRealTimeOut(target=t, real_time=a, origins=b) for t, (a, b) in run.data["real_time"].items()],
        failed=list(run.regimes.get("failed", [])),
    )  # fmt: skip
