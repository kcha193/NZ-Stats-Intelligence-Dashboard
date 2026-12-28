"""One evaluation of every target, and its JSON form (Phase 5B). Deterministic: the same figures give the same result."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict

from nzstats.research.econometrics import backtest, design, evaluate
from nzstats.research.econometrics.data import Dataset
from nzstats.research.econometrics.evaluate import Cell, Coverage, Key, ModelResult
from nzstats.research.intelligence.metrics import ErrorSummary

Prospective = Mapping[tuple[str, str, str], Sequence[tuple[float, float]]]


def evaluate_all(data: Dataset, targets: Iterable[design.Target] = tuple(design.TARGETS), *, holdout: bool = False,
                 prospective: Prospective | None = None) -> dict[Key, Cell]:  # fmt: skip
    """Without `holdout` no quarter from the holdout is forecast at all."""
    cells: dict[Key, Cell] = {}
    labels = evaluate.condition_labels(data)
    for target in targets:
        last = max(data.newest(design.TARGETS[target]), default="") if holdout else backtest.DEVELOPMENT_ENDS  # fmt: skip
        records = backtest.run(data, (target,), last=last) if last >= design.FIRST_TARGET else []
        cells |= evaluate.evaluate(records, prospective=prospective, labels=labels)
    return cells


def to_payload(cells: Mapping[Key, Cell]) -> dict[str, dict]:
    return {f"{t}/{h}": asdict(c) for (t, h), c in cells.items()}


def _pair(value):
    return None if value is None else tuple(value)


def _model(body: Mapping) -> ModelResult:
    summaries = {k: ErrorSummary(**body[k]) if body[k] else None for k in ("development", "calm", "holdout")}  # fmt: skip
    return ModelResult(**{
        **body, **summaries, "reasons": tuple(body["reasons"]), "direction": tuple(body["direction"]),
        "ratio_interval": _pair(body["ratio_interval"]), "coverage": Coverage(**body["coverage"]) if body["coverage"] else None,
    })  # fmt: skip


def from_payload(body: Mapping[str, Mapping]) -> dict[Key, Cell]:
    out: dict[Key, Cell] = {}
    for key, cell in body.items():
        target, horizon = key.split("/")
        out[target, horizon] = Cell(**{
            **cell, "models": {m: _model(r) for m, r in cell["models"].items()},
            "rolling": {m: [tuple(p) for p in path] for m, path in cell["rolling"].items()},
            "development": tuple(cell["development"]), "holdout": _pair(cell["holdout"]),
        })  # fmt: skip
    return out
