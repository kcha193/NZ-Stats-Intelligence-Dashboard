"""What the dashboard does about the Reserve Bank when it is opened (Phase 4AU). Wired by `cli.py` only.

Requests are made only while the registry approves automated access to the Bank's site; otherwise this makes none. A
Statement already held is still read, because the official figures that prove it may have arrived since.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Callable, Mapping
from datetime import datetime

from nzstats.config import Settings
from nzstats.ocr.collect import collect_ocr, rbnz_fetcher
from nzstats.research.rbnz_ingest import KEY, collect_statement, read_pending_statement
from nzstats.research.registry import Institution, RegistryError, load_registry
from nzstats.sources.artifacts import ArtifactStore
from nzstats.sources.fetcher import Fetcher

log = logging.getLogger(__name__)


def reserve_bank_source(
    settings: Settings,
    *,
    registry: Callable[[], Mapping[str, Institution]] = load_registry,
    fetcher: Callable[[], Fetcher] | None = None,
) -> Callable[[sqlite3.Connection, datetime, threading.Event], tuple[int, list[dict]]]:
    def run(
        conn: sqlite3.Connection, now: datetime, stop: threading.Event
    ) -> tuple[int, list[dict]]:
        try:
            institutions = registry()
        except (RegistryError, OSError) as exc:
            log.warning("the source registry could not be read: %s", type(exc).__name__)
            return 0, [{"key": "reserve-bank", "outcome": "failed", "error_class": "unexpected"}]
        artifacts = ArtifactStore(settings.raw_dir)
        requests, failures = 0, []
        inst = institutions.get(KEY)
        if inst is not None and inst.automated_access_allowed:
            client = fetcher() if fetcher else rbnz_fetcher(settings.data_dir)
            check = collect_ocr(conn, client, artifacts, now, stop=stop)
            requests += check.requests
            if check.error_class:
                failures.append(
                    {
                        "key": "reserve-bank-ocr",
                        "outcome": "failed",
                        "error_class": check.error_class,
                    }
                )
            sent, error = collect_statement(conn, client, artifacts, institutions, now, stop=stop)
            requests += sent
            if error:
                failures.append(
                    {"key": "reserve-bank-statement", "outcome": "failed", "error_class": error}
                )
        read_pending_statement(conn, artifacts, institutions, now)
        return requests, failures

    return run
