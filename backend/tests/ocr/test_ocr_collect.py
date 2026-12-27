"""Collecting and storing the OCR: bounded, polite, idempotent, and never at the cost of good data (Phase 4AU)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from nzstats.ocr import collect
from nzstats.ocr.collect import USER_AGENT, collect_ocr
from nzstats.ocr.store import current_ocr
from nzstats.pipeline.refresh import refresh_status
from nzstats.sources.artifacts import ArtifactStore
from nzstats.sources.fetcher import Fetcher
from nzstats.store.db import connect, migrate

from .rbnz_support import DECISIONS, RATES, Server, page, rates

NOW = datetime(2026, 12, 26, 23, 0, tzinfo=UTC)
MON = 46111  # 30 March 2026


@pytest.fixture
def env(tmp_path):
    conn = connect(tmp_path / "t.db")
    migrate(conn)
    waits: list[float] = []

    def run(server, now=NOW, stop=None):
        fetcher = Fetcher(
            httpx.Client(transport=httpx.MockTransport(server), headers={"User-Agent": USER_AGENT}),
            min_interval=collect.MIN_INTERVAL_SECONDS,
            max_retries=0,
            sleep=waits.append,
        )
        return collect_ocr(conn, fetcher, ArtifactStore(tmp_path / "raw"), now, stop=stop)

    run.conn, run.waits = conn, waits
    return run


def count(conn, table="ocr_snapshot"):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_the_first_check_stores_the_whole_history(env):
    server = Server()
    result = env(server)
    assert (result.outcome, result.requests, result.error_class) == ("stored", 2, None)
    o = current_ocr(env.conn)
    assert (o.rate, o.effective_on, o.announced_on) == (
        Decimal("3.0"),
        date(2026, 12, 10),
        date(2026, 12, 9),
    )
    assert len(o.decisions) == 215 and len(o.quarters) == 35 and o.pending is None
    assert o.rates_through == date(2026, 12, 23) and o.corrected == 0
    assert count(env.conn, "raw_artifact") == 2


def test_requests_follow_the_banks_terms(env):
    server = Server()
    env(server)
    assert {r.headers["user-agent"] for r in server.seen} == {USER_AGENT}
    assert USER_AGENT.startswith("RBNZ-Automated-Agent/") and USER_AGENT.count("/") == 2
    assert {(r.url.scheme, r.url.host) for r in server.seen} == {("https", "www.rbnz.govt.nz")}
    # At most 120 requests an hour, whatever happens.
    assert collect.MIN_INTERVAL_SECONDS >= 30 and env.waits and env.waits[0] > 29


def test_a_later_check_with_nothing_new_makes_one_request_and_stores_nothing(env):
    env(Server())
    server = Server()
    later = NOW + timedelta(hours=1)
    result = env(server, later)
    assert (result.outcome, result.requests) == ("unchanged", 1)
    assert count(env.conn) == 1 and count(env.conn, "raw_artifact") == 2
    assert current_ocr(env.conn).last_success_at == "2026-12-27T00:00:00Z"


def test_a_new_quarter_fetches_the_rate_table_again(env):
    env(Server())
    server = Server()
    assert env(server, datetime(2027, 1, 12, tzinfo=UTC)).requests == 2


def two(first="2.25", second="2.50"):
    return page(("1 April 2026", second), ("18 February 2026", first))


def test_an_announced_change_waits_for_its_effective_date_then_a_new_snapshot_holds_it(env):
    before = {MON: "2.25", MON + 1: "2.25"}
    env(Server(decisions=two(), rates=rates(before)), datetime(2026, 4, 1, 3, tzinfo=UTC))
    o = current_ocr(env.conn)
    assert (o.rate, o.pending.rate, o.pending.announced_on) == (
        Decimal("2.25"),
        Decimal("2.50"),
        date(2026, 4, 1),
    )
    env(
        Server(decisions=two(), rates=rates({**before, MON + 3: "2.50"})),
        datetime(2026, 4, 3, tzinfo=UTC),
    )
    o = current_ocr(env.conn)
    assert (o.rate, o.effective_on, o.pending) == (Decimal("2.50"), date(2026, 4, 2), None)
    assert count(env.conn) == 2 and o.corrected == 0  # filling in a date is not a correction


def test_a_restated_decision_is_kept_beside_the_original_and_counted(env):
    day = {MON: "2.25", MON + 1: "2.25"}
    env(Server(decisions=page(("18 February 2026", "2.25")), rates=rates(day)))
    restated = page(("17 February 2026", "2.25"))
    env(Server(decisions=restated, rates=rates(day)), NOW + timedelta(hours=1))
    assert current_ocr(env.conn).corrected == 1 and count(env.conn) == 2
    # The Bank going back to its first statement makes the first snapshot current again, without a copy.
    env(
        Server(decisions=page(("18 February 2026", "2.25")), rates=rates(day)),
        NOW + timedelta(hours=2),
    )
    assert count(env.conn) == 2 and current_ocr(env.conn).announced_on == date(2026, 2, 18)


def test_going_back_to_an_earlier_snapshot_is_new_data_to_the_dashboard(env):
    """No row is added, yet every view of the rate changes (PR #73 review)."""
    day = {MON: "2.25", MON + 1: "2.25"}
    first, restated = (page((f"{d} February 2026", "2.25")) for d in (18, 17))
    seen = []
    for hours, decisions in enumerate((first, first, restated, first)):
        env(Server(decisions=decisions, rates=rates(day)), NOW + timedelta(hours=hours))
        seen.append(refresh_status(env.conn, ["x"], "on_open").data_version)
    assert count(env.conn) == 2
    assert seen[0] == seen[1] == seen[3] != seen[2]


@pytest.mark.parametrize(
    ("bodies", "error"),
    [
        ({"decisions": 403}, "blocked"),
        ({"decisions": 500}, "network"),
        ({"decisions": "<html>Request unsuccessful. Incapsula incident ID</html>"}, "blocked"),
        ({"decisions": "<html><body>New layout</body></html>"}, "layout_changed"),
        ({"rates": rates({MON: "9"})}, "validation_failed"),
    ],
)
def test_a_failed_check_never_touches_the_stored_rate(env, bodies, error):
    env(Server())
    before = current_ocr(env.conn)
    result = env(Server(**bodies), datetime(2027, 1, 12, tzinfo=UTC))
    assert (result.outcome, result.error_class) == ("failed", error)
    after = current_ocr(env.conn)
    assert (after.rate, after.decisions, after.last_success_at) == (
        before.rate,
        before.decisions,
        before.last_success_at,
    )
    assert after.error_class == error and count(env.conn) == 1


def test_a_failed_first_check_leaves_nothing_to_show(env):
    assert env(Server(decisions=500)).outcome == "failed"
    assert current_ocr(env.conn) is None


def test_a_redirect_off_the_allowed_pages_is_refused(env):
    def elsewhere(request):
        return httpx.Response(302, headers={"location": "https://www.rbnz.govt.nz/emergency"})

    result = env(elsewhere)
    assert result.outcome == "failed" and result.requests == 1


def test_stored_snapshots_cannot_be_changed(env):
    env(Server())
    for sql in ("UPDATE ocr_decision SET rate='9'", "DELETE FROM ocr_quarter", "DELETE FROM ocr_snapshot"):  # fmt: skip
        with pytest.raises(sqlite3.IntegrityError):
            env.conn.execute(sql)


def test_the_excerpts_are_the_ones_served():
    assert "9 December 2026" in DECISIONS and RATES[:2] == b"PK"
