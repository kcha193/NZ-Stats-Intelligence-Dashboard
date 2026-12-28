"""The whole analysis for one moment (Phase 4AV), and its response. Read-only and computed on each request.

Nothing here calls a model or the network. The page and `nzstats research insights` read the same `Analysis`, so a stored
interpretation can only ever be about the facts the page shows.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from nzstats.clock import AKL, to_akl_iso
from nzstats.research.bank_view import BankView
from nzstats.research.drafts import DraftAllowlist
from nzstats.research.intelligence import models as m
from nzstats.research.intelligence.benchmarks import RuleRecord, simple_rule_record
from nzstats.research.intelligence.dispersion import MIN_CONSENSUS, ConsensusCell, consensus_at
from nzstats.research.intelligence.facts import BANKS, Fact, build_facts, day_words, facts_sha256
from nzstats.research.intelligence.interpret import current_insights, permitted_facts, run_state
from nzstats.research.intelligence.measures import SPECS
from nzstats.research.intelligence.metrics import MIN_METRIC
from nzstats.research.intelligence.outcomes import Outcomes
from nzstats.research.intelligence.panel import Panel, PanelRow, build_panel, horizon_bucket
from nzstats.research.intelligence.revisions import Change, RevisionTable, revision_tables
from nzstats.research.intelligence.scoring import (
    AccuracyCell,
    Against,
    Scores,
    accuracy,
    by_segment,
    ranking,
    score,
)
from nzstats.research.intelligence.surprises import Surprise, surprise_index, surprises
from nzstats.research.registry import Institution

_AGAINST: tuple[Against, ...] = ("first", "latest")


@dataclass(frozen=True)
class Analysis:
    as_of: date
    panel: Panel
    outcomes: Outcomes
    scores: Scores
    revisions: tuple[RevisionTable, ...]
    surprises: tuple[Surprise, ...]
    consensus: tuple[ConsensusCell, ...]
    records: Mapping[str, tuple[RuleRecord, ...]]
    acquisitions: Mapping[int, str]


def analyse(
    conn: sqlite3.Connection,
    registry: Mapping[str, Institution],
    view: BankView,
    allowlist: DraftAllowlist,
    now: datetime,
) -> Analysis:
    today = now.astimezone(AKL).date()
    held = build_panel(conn, registry, view, allowlist)
    # Asked about an earlier day (Phase 5A), nothing published since may be read.
    panel = Panel(tuple(r for r in held.rows if r.published_on <= today), held.conflicts)
    outcomes = Outcomes(conn, now)
    measures = {r.measure for r in panel.rows}
    return Analysis(
        today, panel, outcomes, score(panel, outcomes),
        tuple(revision_tables(panel.rows, outcomes.history)),
        tuple(surprises(panel.rows, outcomes)),
        tuple(c for c in consensus_at(panel.rows, today, current_only=True)
              if outcomes.latest(c.measure, c.target) is None),
        {k: simple_rule_record(k, outcomes.history(k)) for k in SPECS if k in measures},
        {int(r["id"]): r["acquisition"] for r in conn.execute("SELECT id, acquisition FROM research_document_version")},
    )  # fmt: skip


def _num(x: Decimal | float | None) -> float | None:
    return None if x is None else round(float(x), 6)


def _change(c: Change) -> m.ChangeOut:
    return m.ChangeOut(target=c.target, from_day=c.from_day.isoformat(), to_day=c.to_day.isoformat(), old=float(c.old),
                       new=float(c.new), change=float(c.change), material=c.material)  # fmt: skip


def _revision(t: RevisionTable) -> m.RevisionTableOut:
    s = t.summary
    return m.RevisionTableOut(
        institution=t.institution, institution_name=t.institution_name, measure=t.measure,
        vintages=[d.isoformat() for d in t.vintages], targets=list(t.targets),
        values=[[_num(t.values.get((d, q))) for q in t.targets] for d in t.vintages],
        changes=[_change(c) for c in t.changes], cumulative={q: float(v) for q, v in t.cumulative.items()},
        threshold=_num(t.threshold.value) if t.threshold else None,
        threshold_basis=t.threshold.basis if t.threshold else None,
        up=s.up if s else 0, down=s.down if s else 0, unchanged=s.unchanged if s else 0, material=s.material if s else 0,
        mean=_num(s.mean) if s else None, mean_absolute=_num(s.mean_absolute) if s else None,
        largest=_change(s.largest) if s else None,
    )  # fmt: skip


def _accuracy(c: AccuracyCell, segment: str | None = None) -> m.AccuracyOut:
    s, interval, d = c.summary, c.mae_interval, c.direction
    return m.AccuracyOut(
        institution=c.institution, institution_name=c.institution_name, measure=c.measure, bucket=c.bucket,
        against=c.against, segment=segment, n=c.n, first_target=c.first_target, last_target=c.last_target,
        bias=_num(s.bias) if s else None, mae=_num(s.mae) if s else None, rmse=_num(s.rmse) if s else None,
        median_ae=_num(s.median_ae) if s else None, mae_low=_num(interval[0]) if interval else None,
        mae_high=_num(interval[1]) if interval else None, direction_hits=d.hits if d else None,
        direction_n=d.n if d else None, reason=c.reason,
        relative=[
            m.RelativeOut(rule=rule, n=r.n, mae_ratio=_num(r.mae_ratio), rmse_ratio=_num(r.rmse_ratio),
                          dm_statistic=_num(r.dm.statistic) if r.dm else None,
                          dm_p_value=_num(r.dm.p_value) if r.dm else None, on_revised_data=r.on_revised_data)
            for rule, r in c.relative.items()
        ],
    )  # fmt: skip


def _coverage(a: Analysis) -> list[m.CoverageOut]:
    groups: dict[tuple[str, str], list[PanelRow]] = defaultdict(list)
    for r in a.panel.rows:
        groups[(r.institution, r.measure)].append(r)
    scored = Counter((s.row.institution, s.row.measure) for s in a.scores.scored)
    out = []
    for key, rows in sorted(groups.items()):
        days, targets = [r.published_on for r in rows], [r.target for r in rows]
        out.append(m.CoverageOut(
            institution=key[0], institution_name=rows[0].institution_name, kind=rows[0].kind, measure=key[1],
            vintages=len(set(days)), first_published_on=min(days).isoformat(), last_published_on=max(days).isoformat(),
            first_target=min(targets), last_target=max(targets), forecasts=len(rows),
            restated=sum(r.basis == "restated" for r in rows), scored=scored[key],
        ))  # fmt: skip
    return out


def _rankings(a: Analysis) -> list[m.RankingOut]:
    """Only where two or more institutions have a scored forecast; otherwise there is nothing to rank."""
    held: dict[tuple, set[str]] = defaultdict(set)
    for s in a.scores.scored:
        held[(s.row.measure, horizon_bucket(s.row.horizon))].add(s.row.institution)
    out = []
    for (measure, bucket), names in sorted(held.items()):
        if len(names) < 2:
            continue
        for against in _AGAINST:
            r = ranking(a.scores, measure, bucket, against)
            out.append(m.RankingOut(measure=measure, bucket=bucket, against=against, reason=r.reason,
                                    names=[p.institution_name for p in r.places], mae=[round(p.mae, 6) for p in r.places],
                                    n=r.places[0].n if r.places else 0))  # fmt: skip
    return out


def _held(rows: tuple[PanelRow, ...]) -> list[m.HeldForecastOut]:
    return [m.HeldForecastOut(institution_name=r.institution_name, published_on=r.published_on.isoformat(), value=float(r.value))
            for r in rows]  # fmt: skip


def _fact_source(f: Fact, a: Analysis) -> str:
    official = SPECS[f.measure].source
    if f.institution is None:
        return official
    days = sorted({r.published_on for r in a.panel.rows if r.version_id in f.versions})
    published = f", document of {day_words(days[-1])}" if days else ""
    who = "Banks' forecasts" if f.institution == BANKS else f.institution_name
    return f"{who}{published}" + (
        f"; {official}" if f.kind == "surprise" and official != who else ""
    )


def intelligence_out(
    conn: sqlite3.Connection, a: Analysis, registry: Mapping[str, Institution]
) -> m.IntelligenceOut:
    facts = build_facts(a)
    insights = current_insights(conn, facts, registry)
    usable = permitted_facts(facts, registry)
    about_forecasts = any(f.institution is not None for f in facts)
    state: m.AiState
    if insights:
        state = "shown"
    elif about_forecasts and not any(f.institution is not None for f in usable):
        state = "not_permitted"
    else:
        state = "none_passed" if run_state(conn, facts_sha256(usable)) else "not_run"
    segments = [
        _accuracy(c, name)
        for by in ("period", "inflation") for against in _AGAINST
        for name, cells in sorted(by_segment(a.scores, against, by).items())
        for c in cells if c.summary is not None
    ]  # fmt: skip
    sources = sorted({(s.institution, s.institution_name) for s in a.surprises})
    indices = []
    for key, name in sources:
        i = surprise_index(a.surprises, key)
        indices.append(m.SurpriseIndexOut(institution_name=name, value=_num(i.value), target=i.target, reason=i.reason))  # fmt: skip
    return m.IntelligenceOut(
        as_of=a.as_of.isoformat(),
        measures=[m.MeasureOut(key=s.key, indicator=s.indicator, title=s.title, definition=s.definition, source=s.source,
                               decimals=s.decimals) for k, s in SPECS.items() if k in {r.measure for r in a.panel.rows}],
        coverage=_coverage(a),
        facts=[m.FactOut(id=f.id, kind=f.kind, measure=f.measure, text=f.text, source=_fact_source(f, a)) for f in facts],
        insights=[m.InsightOut(statement=i.statement, interpretation=i.interpretation, fact_ids=list(i.fact_ids), model=i.model,
                               created_at=to_akl_iso(i.created_at)) for i in insights],
        ai_state=state,
        revisions=[_revision(t) for t in a.revisions],
        scored=[
            m.ScoredOut(
                institution=s.row.institution, institution_name=s.row.institution_name, measure=s.row.measure,
                published_on=s.row.published_on.isoformat(), target=s.row.target, horizon=s.row.horizon,
                bucket=horizon_bucket(s.row.horizon), forecast=float(s.row.value), restated=s.row.basis == "restated",
                first=float(s.first.value), first_basis=s.first.basis, first_released_on=s.first.released_on.isoformat(),
                latest=float(s.latest.value), error_first=float(s.error("first")), error_latest=float(s.error("latest")),
                no_change=_num(s.rules.get("no_change")),
            )
            for s in a.scores.scored
        ],
        pending=len(a.scores.pending),
        excluded=dict(Counter(code for _, code in a.scores.excluded)),
        accuracy=[_accuracy(c) for against in _AGAINST for c in accuracy(a.scores, against)] + segments,
        rankings=_rankings(a),
        rule_records=[
            m.RuleRecordOut(
                measure=r.measure, rule=r.rule, steps=r.steps, n=r.n, first_target=r.first_target, last_target=r.last_target,
                bias=round(r.summary.bias, 6), mae=round(r.summary.mae, 6), rmse=round(r.summary.rmse, 6),
                median_ae=round(r.summary.median_ae, 6), mae_low=_num(r.mae_interval[0]) if r.mae_interval else None,
                mae_high=_num(r.mae_interval[1]) if r.mae_interval else None,
                dm_p_value=_num(r.against_no_change.p_value) if r.against_no_change else None,
            )
            for records in a.records.values() for r in records
        ],
        surprises=[
            m.SurpriseOut(
                institution=s.institution, institution_name=s.institution_name, measure=s.measure, target=s.target,
                released_on=s.actual.released_on.isoformat(), forecast_published_on=s.forecast.published_on.isoformat(),
                forecast=float(s.forecast.value), actual=float(s.actual.value), actual_basis=s.actual.basis,
                surprise=float(s.surprise), direction=s.direction, earlier=s.earlier, percentile=_num(s.percentile),
                standardised=_num(s.standardised),
            )
            for s in a.surprises
        ],
        surprise_indices=indices,
        consensus=[
            m.ConsensusCellOut(
                measure=c.measure, target=c.target, state=c.state, n=c.n, banks=_held(c.contributors),
                references=_held(c.references), stale=list(c.stale), median=_num(c.median), mean=_num(c.mean),
                low=_num(c.low), high=_num(c.high), lower_quartile=_num(c.lower_quartile),
                upper_quartile=_num(c.upper_quartile), standard_deviation=_num(c.standard_deviation),
                oldest_days=c.oldest_days,
            )
            for c in a.consensus
        ],
        min_metric=MIN_METRIC, min_consensus=MIN_CONSENSUS,
    )  # fmt: skip


def empty_out(now: datetime) -> m.IntelligenceOut:
    """What the page gets when the registry or the owner's file cannot be read: nothing, in every section."""
    return m.IntelligenceOut(
        as_of=now.astimezone(AKL).date().isoformat(), measures=[], coverage=[], facts=[], insights=[], ai_state="not_run",
        revisions=[], scored=[], pending=0, excluded={}, accuracy=[], rankings=[], rule_records=[], surprises=[],
        surprise_indices=[], consensus=[], min_metric=MIN_METRIC, min_consensus=MIN_CONSENSUS,
    )  # fmt: skip
