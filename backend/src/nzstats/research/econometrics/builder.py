"""Evaluates the models and makes the nowcasts when the figures have changed (Phase 5B). No approval step and no scheduler.

It runs as a step of the on-open check, after new releases are stored and before the briefing. The same figures are never
evaluated twice; a quarter that begins without a new release only adds its nowcast. It reads official figures and the cash
rate, makes no request and calls no model. A failure leaves the last run in place and is recorded.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime

from nzstats.clock import utc_now
from nzstats.config import Settings
from nzstats.research.econometrics import design, nowcast, readiness, regimes, run, store
from nzstats.research.econometrics.data import Dataset, load
from nzstats.research.econometrics.evaluate import Cell, Key, Prospective
from nzstats.store.db import connect, one_moment

log = logging.getLogger(__name__)


def _evaluate(data: Dataset, prospective: Prospective) -> dict[Key, Cell]:
    return run.evaluate_all(data, holdout=True, prospective=prospective)


class EconometricsBuilder:
    def __init__(self, settings: Settings | None, *, evaluation: Callable[[Dataset, Prospective], dict[Key, Cell]] = _evaluate,
                 study: Callable[[Dataset], dict] = regimes.analyse, now_fn: Callable[[], datetime] = utc_now,
                 then: Callable[[sqlite3.Connection], object] | None = None) -> None:  # fmt: skip
        self._settings, self._evaluation, self._study, self._now = settings, evaluation, study, now_fn  # fmt: skip
        self._then = then  # what reads the nowcasts, when they are made for the page (Phase 5C)
        self._lock, self._start = threading.Lock(), threading.Lock()
        self._worker: threading.Thread | None = None

    def building(self) -> bool:
        return self._lock.locked() or self._worker is not None

    def join(self, timeout: float | None = None) -> None:
        if (worker := self._worker) is not None:
            worker.join(timeout)

    def build(self, conn: sqlite3.Connection) -> store.Outcome:
        with self._lock:
            now = self._now()
            try:
                outcome = self._build(conn, now)
            except Exception:
                log.exception("the nowcasts could not be worked out; the last ones stay")
                outcome = "failed"
            try:
                store.record_check(conn, now, outcome)
            except sqlite3.Error:
                log.exception("the state of the nowcasts could not be recorded")
            return outcome

    def _build(self, conn: sqlite3.Connection, now: datetime) -> store.Outcome:
        with one_moment(conn):
            data = load(conn, now)
            if not any(data.newest(k) for k in design.TARGETS.values()):
                return "no_data"
            run_id = store.find(conn, data.fingerprint)
            if run_id is None:
                evidence = store.prospective(conn, data)
                audit = {"series": [asdict(r) for r in readiness.audit(conn, data)],
                         "real_time": {t: list(v) for t, v in readiness.real_time_origins(data).items()}}  # fmt: skip
        if run_id is None:
            began = time.monotonic()
            cells = self._evaluation(data, evidence)
            states = self._study(data)
            rows = nowcast.nowcasts(data, cells, now)
            store.save_run(conn, data.fingerprint, cells, states, audit, time.monotonic() - began, now, rows)  # fmt: skip
            return "stored"
        have = store.held_quarters(conn, run_id)
        open_now = {(t, q, h) for t in design.TARGETS for q, h in nowcast.live_quarters(data, t, now)}  # fmt: skip
        if {(t, q) for t, q, _ in open_now} <= have:
            return "unchanged"
        held = store.read(conn, run_id)
        if held is None:
            return "unchanged"
        # A target that could not be judged has no cell and gets no nowcast, however often it is asked for.
        if not any((t, h) in held.cells and (t, q) not in have for t, q, h in open_now):
            return "unchanged"
        added = store.save_nowcasts(conn, run_id, nowcast.nowcasts(data, dict(held.cells), now), now)  # fmt: skip
        return "stored" if added else "unchanged"

    def source(self, conn: sqlite3.Connection, now: datetime, stop: threading.Event) -> tuple[int, list[dict]]:  # fmt: skip
        """As a step of the on-open check. It makes no request."""
        if not stop.is_set() and self.build(conn) == "failed":
            return 0, [{"key": "econometrics", "outcome": "failed", "error_class": "unexpected"}]
        return 0, []

    def start(self) -> None:
        """The same in the background, for the page. A second request while one runs is not needed: it reads the same figures."""
        with self._start:
            if self._worker is None and self._settings is not None:
                self._worker = threading.Thread(target=self._work, name="econometrics", daemon=True)
                self._worker.start()

    def _work(self) -> None:
        assert self._settings is not None
        try:
            conn = connect(self._settings.db_path)
            try:
                self.build(conn)
                if self._then is not None:
                    self._then(conn)
            finally:
                conn.close()
        except Exception:  # a thread has nobody to raise to
            log.exception("the nowcasts could not be worked out")
        finally:
            with self._start:
                self._worker = None
