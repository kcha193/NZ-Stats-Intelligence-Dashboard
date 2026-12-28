"""Writes a briefing when something in it has changed, on its own and with no approval step (Phase 5A).

Called when the dashboard opens, after the check for new releases, and by the page itself. Building reads the database only.
The briefing is stored first; a local model, when one is configured and answers, then adds readings in its own thread, so the
page never waits for it. One build and one model run at a time; a request that arrives during one is done after it, because the
one running may have read the figures before what the request is about. A failure leaves the last briefing in place and is recorded.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Literal

from nzstats.clock import from_utc_iso, utc_now
from nzstats.config import Settings
from nzstats.research.bank_view import bank_view
from nzstats.research.briefing import analyst, store
from nzstats.research.briefing.check import reconcile
from nzstats.research.briefing.snapshot import Gap, Snapshot, build_snapshot, freeze
from nzstats.research.drafts import ALLOWLIST_FILE, DraftAllowlistError, load_allowlist
from nzstats.research.intelligence.panel import stated
from nzstats.research.intelligence.service import analyse
from nzstats.research.local_model import (
    JsonModel,
    LocalModelError,
    build_models,
    load_local_model_settings,
    probe_runtime,
)
from nzstats.research.registry import Institution, load_registry
from nzstats.store.db import connect, one_moment

log = logging.getLogger(__name__)
RETRY_AFTER = timedelta(
    minutes=30
)  # before a model that failed on this briefing is tried on it again
ModelState = Literal["not_configured", "unavailable", "ready"]
Models = tuple[JsonModel, JsonModel]


def local_models(env: Mapping[str, str] | None = None) -> tuple[ModelState, Models | None]:
    """(state, analyst and verifier). Loopback only: `load_local_model_settings` refuses any other address."""
    try:
        settings = load_local_model_settings(os.environ if env is None else env)
        if settings is None:
            return "not_configured", None
        status = probe_runtime(settings)
        if status.state != "ready":
            return "unavailable", None
        return "ready", build_models(replace(settings, context_tokens=status.context_tokens))
    except LocalModelError:
        return "unavailable", None


def stated_now(conn: sqlite3.Connection, settings: Settings, registry: Mapping[str, Institution]) -> store.Stated:  # fmt: skip
    """The forecasts a stored briefing may still show, by the registry and the owner's file as they are now."""
    try:
        allowlist = load_allowlist(settings.data_dir / ALLOWLIST_FILE)
    except (DraftAllowlistError, OSError) as exc:
        log.warning("no stored forecast may be shown: %s", type(exc).__name__)
        return frozenset()
    return stated(conn, registry, bank_view(conn, registry, allowlist), allowlist)


def current_snapshot(conn: sqlite3.Connection, settings: Settings, registry: Mapping[str, Institution],
                     as_of: datetime) -> tuple[Snapshot, int]:  # fmt: skip
    """(what may be stated at `as_of`, how many facts the database did not confirm and were left out).

    Read in one moment: a release stored meanwhile is wholly in or wholly out, never half of a sentence."""
    with one_moment(conn):
        return _snapshot(conn, settings, registry, as_of)


def _snapshot(conn: sqlite3.Connection, settings: Settings, registry: Mapping[str, Institution], as_of: datetime) -> tuple[Snapshot, int]:  # fmt: skip
    try:
        allowlist = load_allowlist(settings.data_dir / ALLOWLIST_FILE)
        analysis = analyse(conn, registry, bank_view(conn, registry, allowlist), allowlist, as_of)
    except (DraftAllowlistError, OSError) as exc:
        log.warning("the briefing states no forecast: %s", type(exc).__name__)
        analysis = None
    held = build_snapshot(conn, as_of, analysis)
    confirmed = tuple(f for f in held.facts if reconcile(conn, f))
    missing = len(held.facts) - len(confirmed)
    if missing:
        log.error("%d briefing fact(s) did not reconcile with the database and were left out", missing)  # fmt: skip
        held = freeze(confirmed, (*held.gaps, Gap("unreconciled", "Some figures were left out because the database did not confirm them.")), as_of)  # fmt: skip
    return held, missing


class BriefingBuilder:
    def __init__(self, settings: Settings, *, registry: Callable[[], Mapping[str, Institution]] = load_registry,
                 models: Callable[[], tuple[ModelState, Models | None]] = local_models,
                 now_fn: Callable[[], datetime] = utc_now) -> None:  # fmt: skip
        self._settings, self._registry, self._models, self._now = settings, registry, models, now_fn
        self._build, self._state = threading.Lock(), threading.Lock()
        self._reader: threading.Thread | None = None
        self._worker: threading.Thread | None = None
        self._asked = False  # a build asked for and not begun
        self._wanted: int | None = None  # the newest briefing waiting to be read by the model
        self._being_read: int | None = None
        self.model_state: ModelState | None = None  # None until the first look

    def being_read(self) -> frozenset[int]:
        """The briefings the model is reading or is about to read."""
        with self._state:
            return frozenset(i for i in (self._wanted, self._being_read) if i is not None)

    def building(self) -> bool:
        """Also true between a request and the first step of its thread, so a page that asks again keeps waiting."""
        return self._build.locked() or self._worker is not None

    def join(self, timeout: float | None = None) -> None:
        for thread in (self._worker, self._reader):
            if thread is not None:
                thread.join(timeout)

    def build(self, conn: sqlite3.Connection, *, wait: bool = False) -> store.Outcome | None:
        """Stores a briefing if anything changed. None when another build is running and `wait` is False."""
        if not self._build.acquire(blocking=wait):
            return None
        try:
            now = self._now()
            try:
                registry = self._registry()
                held, missing = current_snapshot(conn, self._settings, registry, now)
                briefing, new = store.store(conn, held, missing, now)
            except Exception:
                log.exception("the briefing could not be written; the last one stays")
                try:
                    store.record_check(conn, now, "failed")
                except (
                    sqlite3.Error
                ):  # what stopped the briefing, a locked database say, can stop this too
                    log.exception("that failure could not be recorded")
                return "failed"
        finally:
            self._build.release()
        self._start_reading(briefing)
        return "stored" if new else "unchanged"

    def start(self) -> None:
        """The same, in the background. Used by the page, which never waits. Asked during a build, it builds once more after it."""
        with self._state:
            self._asked = True
            if self._worker is None:
                self._worker = threading.Thread(target=self._work, name="briefing", daemon=True)
                self._worker.start()

    def _work(self) -> None:
        while True:
            with self._state:
                if not self._asked:
                    self._worker = None
                    return
                self._asked = False
            try:
                conn = connect(self._settings.db_path)
                try:
                    self.build(conn, wait=True)
                finally:
                    conn.close()
            except Exception:  # a thread has nobody to raise to
                log.exception("the briefing could not be written")

    def source(self, conn: sqlite3.Connection, now: datetime, stop: threading.Event) -> tuple[int, list[dict]]:  # fmt: skip
        """As the last step of the on-open check, after its releases are stored. It makes no request."""
        if self.build(conn, wait=True) == "failed":
            return 0, [{"key": "briefing", "outcome": "failed", "error_class": "unexpected"}]
        return 0, []

    def _start_reading(self, briefing_id: int) -> None:
        with self._state:
            if briefing_id == self._being_read:
                return
            self._wanted = (
                briefing_id  # one waits at most: a newer briefing takes the place of an older one
            )
            if self._reader is None:
                self._reader = threading.Thread(target=self._read_wanted, name="briefing-reader", daemon=True)  # fmt: skip
                self._reader.start()

    def _read_wanted(self) -> None:
        while True:
            with self._state:
                self._being_read, self._wanted = self._wanted, None
                if self._being_read is None:
                    self._reader = None
                    return
                briefing_id = self._being_read
            self._read(briefing_id)

    def _read(self, briefing_id: int) -> None:
        try:
            self.model_state, models = self._models()
            if models is None:
                return
            conn = connect(self._settings.db_path)
            try:
                self.read_with(conn, briefing_id, models)
            finally:
                conn.close()
        except Exception as exc:  # its message may hold a model's words, which are not for the log
            log.error("the briefing's AI readings could not be made, and it is complete without them: %s", type(exc).__name__)  # fmt: skip

    def read_with(self, conn: sqlite3.Connection, briefing_id: int, models: Models, *, again: bool = False) -> analyst.Result | None:  # fmt: skip
        """One analyst and verifier run on a stored briefing. None when there is nothing to do."""
        registry, first, second = self._registry(), *models
        held = store.load(conn, registry, stated_now(conn, self._settings, registry), briefing_id)
        facts = analyst.permitted(held.snapshot.facts, registry) if held else ()
        if not facts:
            return None
        sha = analyst.input_sha256(facts, first.model, second.model)
        last = conn.execute("SELECT status, created_at FROM research_briefing_reading_run WHERE briefing_id = ? AND input_sha256 = ?"
                            " ORDER BY id DESC LIMIT 1", (briefing_id, sha)).fetchone()  # fmt: skip
        if last is not None and not again:
            age = self._now() - from_utc_iso(
                last["created_at"]
            )  # negative when the clock moved back: then nothing is known
            if last["status"] == "stored" or timedelta(0) <= age < RETRY_AFTER:
                return None
        try:
            result = analyst.run(first, second, facts, analyst.names(registry))
        except (
            Exception
        ) as exc:  # recorded, or every opening of the dashboard would run into it again
            log.error("the model run ended in an unexpected fault: %s", type(exc).__name__)
            result = analyst.Result("analyst_failed", (), 0.0, "unexpected")
        store.store_run(conn, briefing_id, sha, result.status, model=first.model, verifier_model=second.model,
                        prompt_version=analyst.PROMPT_VERSION, checker_version=analyst.CHECKER_VERSION, now=self._now(),
                        seconds=result.seconds, readings=result.readings, error=result.error)  # fmt: skip
        return result
