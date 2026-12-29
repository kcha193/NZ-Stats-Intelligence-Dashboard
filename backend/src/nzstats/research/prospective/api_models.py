"""Response models of the inflation and track record views (Phase 5C): an allowlist. Codes are fixed words; the page writes sentences."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from nzstats.clock import to_akl_iso
from nzstats.research.econometrics.models import spec
from nzstats.research.inflation import design
from nzstats.research.inflation.monthly import Monthly
from nzstats.research.prospective import track
from nzstats.research.prospective.archive import State, Stored
from nzstats.research.prospective.live import reference

TargetKey = Literal["gdp", "cpi", "unemployment"]
HorizonKey = Literal["h0", "h1", "h2", "h3", "h4"]
StandingKey = Literal["too_few", "benchmark", "experimental", "supported", "better"]
OutcomeKey = Literal["stored", "unchanged", "no_data", "failed"]


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ForecastStatusOut(_Out):
    checked_at: str | None
    outcome: OutcomeKey | None


class RangeOut(_Out):
    level: float
    low: float
    high: float


class ForecastOut(_Out):
    target: TargetKey
    quarter: str
    horizon: HorizonKey
    model: str
    title: str
    benchmark: bool
    shown: bool
    value: float
    annual: float | None
    family: str | None
    ranges: list[RangeOut]
    errors: int
    counts: bool
    reason: Literal["already_published", "inputs_differ"] | None
    created_at: str
    judged: int  # quarters in which this model was judged at this origin after the fact


class PartOut(_Out):
    slug: str
    name: str
    share: float
    change: float
    points: float
    known_months: int


class PartsOut(_Out):
    parts: list[PartOut]
    rest_share: float
    rest_change: float
    rest_points: float
    left_out: dict[str, str]


class EventOut(_Out):
    target: TargetKey
    quarter: str
    horizon: HorizonKey
    model: str
    title: str
    event: Literal["gdp_falls", "inflation_above_3", "inflation_eases", "unemployment_rises"]
    probability: float | None
    withheld: str | None
    n: int
    events: int


class StepOut(_Out):
    created_at: str
    horizon: HorizonKey
    value: float
    low: float | None  # the 80% range
    high: float | None


class PathOut(_Out):
    model: str
    title: str
    steps: list[StepOut]


class QuarterOut(_Out):
    quarter: str
    horizon: HorizonKey
    due: str | None
    forecasts: list[ForecastOut]
    parts: PartsOut | None
    paths: list[PathOut]
    lowest: float
    highest: float


class GroupOut(_Out):
    slug: str
    name: str
    month: str
    share: float
    monthly: float | None
    annual: float | None
    points: float | None
    history: dict[str, float]


class MonthlyOut(_Out):
    month: str
    published_at: str
    captured_at: str
    groups: list[GroupOut]
    missing: list[str]
    share: float
    together_monthly: float | None
    together_annual: float | None
    together: dict[str, float]


class ComparisonOut(_Out):
    model: str
    title: str
    horizon: HorizonKey
    sample: Literal["all", "calm", "recent"]
    n: int
    rmse: float
    mae: float
    bias: float
    rmse_ratio: float
    mae_ratio: float
    wins: int
    worst: str
    ratio_without_worst: float


class PrimaryOut(_Out):
    hypothesis: str
    model: str
    reference: str
    horizon: HorizonKey
    n: int
    rmse_ratio: float | None
    p_value: float | None


class PastPointOut(_Out):
    quarter: str
    actual: float
    components: float | None
    mean4: float | None


class ExploratoryOut(_Out):
    references: dict[str, str]
    rows: list[ComparisonOut]
    primary: list[PrimaryOut]
    points: dict[str, list[PastPointOut]]


class VintageOut(_Out):
    slug: str
    releases: int
    captured: int
    published: int
    corrected: int
    first: str | None
    last: str | None
    captured_from: str | None


class StateOut(_Out):
    id: int
    created_at: str
    cutoff: str
    design_version: str
    code_version: str
    fingerprint: str
    weights_changed: list[str]


class InflationPageOut(_Out):
    status: ForecastStatusOut
    state: StateOut | None
    monthly: MonthlyOut | None
    quarters: list[QuarterOut]
    events: list[EventOut]
    exploratory: ExploratoryOut | None


class LevelOut(_Out):
    level: float
    hits: int
    n: int
    width: float
    supported: bool


class FamilyOut(_Out):
    family: str
    n: int
    wis: float
    crps: float | None
    levels: list[LevelOut]
    pit: list[int] | None
    supported: bool


class CalibrationOut(_Out):
    target: TargetKey
    horizon: HorizonKey
    model: str
    title: str
    chosen: str | None
    families: list[FamilyOut]


class RecordOut(_Out):
    target: TargetKey
    horizon: HorizonKey
    model: str
    title: str
    reference: str
    standing: StandingKey
    quarters: int
    pairs: int
    rmse: float | None
    mae: float | None
    bias: float | None
    rmse_ratio: float | None
    mae_ratio: float | None
    p_value: float | None
    coverage: dict[str, tuple[int, int]]


class JudgedOut(_Out):
    target: TargetKey
    quarter: str
    horizon: HorizonKey
    model: str
    title: str
    shown: bool
    value: float
    made_at: str
    published_at: str
    first: float
    corrected: float | None
    latest: float
    inside: bool | None  # its 80% range


class WaitingOut(_Out):
    target: TargetKey
    quarter: str
    horizon: HorizonKey
    models: int
    made_at: str
    due: str | None


class NeedsOut(_Out):
    supported: int
    coverage: int
    test: int


class TrackPageOut(_Out):
    status: ForecastStatusOut
    needs: NeedsOut
    began: str | None  # when the first forecast was stored
    archived: int
    waiting: list[WaitingOut]
    records: list[RecordOut]
    judged: list[JudgedOut]
    left_out: dict[str, int]
    calibration: list[CalibrationOut]
    vintages: list[VintageOut]


def title(target: str, model: str) -> str:
    return design.TITLES.get(model) or spec(target, model).title  # type: ignore[arg-type]


def is_benchmark(target: str, model: str) -> bool:
    return model not in design.MODELS and spec(target, model).family == "benchmark"  # type: ignore[arg-type]


def ranges(r: Stored) -> list[RangeOut]:
    q = r.quantiles.get(r.family or "", {})
    out = []
    for level in r.levels:
        low, high = track.bounds(level)
        if low in q and high in q:
            out.append(RangeOut(level=level, low=q[low], high=q[high]))
    return out


def forecast_out(r: Stored, judged: int) -> ForecastOut:
    return ForecastOut(target=r.target, quarter=r.quarter, horizon=r.horizon, model=r.model, title=title(r.target, r.model), benchmark=is_benchmark(r.target, r.model),
                       shown=r.shown, value=r.value, annual=r.annual, family=r.family, ranges=ranges(r), errors=r.errors, counts=r.counts, reason=r.reason,
                       created_at=to_akl_iso(r.created_at), judged=judged)  # type: ignore[arg-type]  # fmt: skip


def step_out(r: Stored) -> StepOut:
    eighty = next((x for x in ranges(r) if x.level == 0.8), None)
    return StepOut(created_at=to_akl_iso(r.created_at), horizon=r.horizon, value=r.value, low=eighty.low if eighty else None, high=eighty.high if eighty else None)  # type: ignore[arg-type]  # fmt: skip


def parts_out(p: dict[str, Any]) -> PartsOut:
    parts = [PartOut(slug=x["slug"], name=design.BY_SLUG[x["slug"]].name, share=x["share"], change=x["change"], points=x["share"] * x["change"] / 100,
                     known_months=x["known_months"]) for x in p["parts"]]  # fmt: skip
    return PartsOut(parts=parts, rest_share=p["rest_share"], rest_change=p["rest_change"], rest_points=p["rest_share"] * p["rest_change"] / 100,
                    left_out={design.BY_SLUG[k].name: v for k, v in p["left_out"].items()})  # fmt: skip


def events_out(r: Stored) -> list[EventOut]:
    keep = ("event", "probability", "withheld", "n", "events")
    return [EventOut(target=r.target, quarter=r.quarter, horizon=r.horizon, model=r.model, title=title(r.target, r.model), **{k: e[k] for k in keep})
            for e in r.extra.get("events", ())]  # type: ignore[arg-type]  # fmt: skip


def monthly_out(m: Monthly) -> MonthlyOut:
    return MonthlyOut(
        month=m.month, published_at=to_akl_iso(m.published_at), captured_at=to_akl_iso(m.captured_at), share=m.share,
        groups=[GroupOut(slug=g.slug, name=design.BY_SLUG[g.slug].name, month=g.month, share=g.share, monthly=g.monthly, annual=g.annual, points=g.points, history=dict(g.history))
                for g in m.groups],
        missing=[design.BY_SLUG[s].name for s in m.missing], together_monthly=m.together_monthly, together_annual=m.together_annual, together=dict(m.together),
    )  # fmt: skip


def state_out(s: State) -> StateOut:
    return StateOut(id=s.id, created_at=to_akl_iso(s.created_at), cutoff=to_akl_iso(s.cutoff), design_version=s.design_version, code_version=s.code_version,
                    fingerprint=s.fingerprint, weights_changed=[design.BY_SLUG[k].name for k in s.payload["weights_changed"]])  # fmt: skip


def exploratory_out(body: dict[str, Any]) -> ExploratoryOut:
    keep = ("model", "horizon", "sample", "n", "rmse", "mae", "bias", "rmse_ratio", "mae_ratio", "wins", "worst", "ratio_without_worst")  # fmt: skip
    actual = body["actual"]
    return ExploratoryOut(
        references=dict(design.REFERENCE),
        rows=[ComparisonOut(title=title("cpi", r["model"]), **{k: r[k] for k in keep}) for r in body["rows"]],
        primary=[PrimaryOut(**p) for p in body["primary"]],
        points={h: [PastPointOut(quarter=q, actual=actual[q], components=s.get("components", {}).get(q), mean4=s.get("mean4", {}).get(q))
                    for q in sorted({q for x in s.values() for q in x})] for h, s in body["series"].items()},
    )  # fmt: skip


def calibration_out(body: dict[str, Any]) -> list[CalibrationOut]:
    out = []
    for key, c in body.items():
        target, horizon, model = key.split("/")
        families = [FamilyOut(family=f["family"], n=f["n"], wis=f["wis"], crps=f["crps"], pit=f["pit"], supported=f["supported"],
                              levels=[LevelOut(**{k: x[k] for k in ("level", "hits", "n", "width", "supported")}) for x in f["levels"]]) for f in c["families"]]  # fmt: skip
        out.append(CalibrationOut(target=target, horizon=horizon, model=model, title=title(target, model), chosen=c["chosen"], families=families))  # type: ignore[arg-type]  # fmt: skip
    return out


def record_out(r: track.Record) -> RecordOut:
    return RecordOut(
        target=r.target, horizon=r.horizon, model=r.model, title=title(r.target, r.model), reference=title(r.target, reference(r.target, r.horizon)),
        standing=r.status, quarters=len(r.judged), pairs=r.pairs, rmse=r.rmse, mae=r.mae, bias=r.bias, rmse_ratio=r.rmse_ratio, mae_ratio=r.mae_ratio,
        p_value=r.p_value, coverage={str(k): v for k, v in r.coverage.items()},
    )  # type: ignore[arg-type]  # fmt: skip


def judged_out(j: track.Judged) -> JudgedOut:
    r, o = j.row, j.outcome
    return JudgedOut(target=r.target, quarter=r.quarter, horizon=r.horizon, model=r.model, title=title(r.target, r.model), shown=r.shown, value=r.value,
                     made_at=to_akl_iso(r.created_at), published_at=to_akl_iso(o.published_at), first=o.first, corrected=o.corrected, latest=o.latest,
                     inside=j.inside(0.8))  # type: ignore[arg-type]  # fmt: skip
