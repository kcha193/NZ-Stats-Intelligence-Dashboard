"""`nzstats research ...`: sources, discovery, ingestion, health, and LLM summaries with review.

Nothing here runs on a schedule: every request is a deliberate command. A refused source makes no
request at all, and the refusal names the reason. Summaries need an explicitly configured provider
(`NZSTATS_LLM_*`) and a source whose `llm_processing` permits it; model text is printed with control
characters escaped and is labelled as interpretation, not an official statistic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sqlite3
import sys
from contextlib import closing
from dataclasses import asdict, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from nzstats.clock import to_akl_iso, utc_now
from nzstats.config import Settings
from nzstats.research import policy as pol
from nzstats.research import purge
from nzstats.research import summary_store as ss
from nzstats.research.bank_status import bank_metrics, bank_status, bank_status_exit, render_text
from nzstats.research.contract import OutlookSummary, Provider
from nzstats.research.cpi_reconcile import reconcile
from nzstats.research.drafts import (
    ALLOWLIST_FILE,
    DraftAllowlistError,
    load_allowlist,
    why_not_draft,
)
from nzstats.research.fetch import (
    DEFAULT_MAX_BYTES,
    ResearchFetcher,
    build_research_client,
    research_pacer,
)
from nzstats.research.gold_check import GoldPackError, check_pack, load_pack, probe_pack
from nzstats.research.gold_extension import (
    GoldExtensionError,
    load_extension,
    score_extension,
    write_worksheet,
)
from nzstats.research.health import research_health
from nzstats.research.ingest import RunResult, refusal_for, run_institution
from nzstats.research.manual_import import ImportRefused, import_document
from nzstats.research.outcomes import stored_cpi_releases
from nzstats.research.owner_review import REVIEW_DOCUMENT_VERSION, build_package
from nzstats.research.pilot_eval import AnnotationError, evaluate_stored, load_annotations
from nzstats.research.private import why_not_private
from nzstats.research.providers import (
    LlmConfigError,
    LlmSettings,
    build_provider,
    is_hosted,
    load_llm_settings,
)
from nzstats.research.public import why_not_public
from nzstats.research.quality import version_quality
from nzstats.research.readiness import assess, pipeline_state
from nzstats.research.registry import Institution, RegistryError, load_registry
from nzstats.research.summarise import summarise_versions
from nzstats.research.verify import SCOPE, VERIFIER_VERSION, VerificationContext, resolve_verifier
from nzstats.sources.artifacts import ArtifactStore
from nzstats.store.db import connect, migrate

log = logging.getLogger(__name__)


def _positive_int(text: str) -> int:
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _add_policy_parsers(rsub: argparse._SubParsersAction) -> None:
    """Argument parsing only: the handlers (and the provider they can reach) load when a policy command runs."""
    p_run = rsub.add_parser(
        "run-policy",
        help="preflight (--dry-run) or explicitly execute ONE paid request under an operator policy (4W)",
    )
    p_run.add_argument("policy", help="the policy file (private, under data/)")
    p_run.add_argument(
        "--version", type=_positive_int, required=True, help="the document version id"
    )
    p_run.add_argument(
        "--sections", help="comma-separated section ordinals (default: every section not flagged)"
    )
    mode = p_run.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--dry-run", action="store_true", help="show the preflight; offline and read-only"
    )
    mode.add_argument("--confirm", metavar="HASH8", help="the confirmation code a dry run printed")
    p_init = rsub.add_parser(
        "policy-init",
        help="write a new private policy file with the pins filled in; authorises nothing (4W)",
    )
    p_init.add_argument("out", help="a new file name under data/")
    p_init.add_argument("--issued-by", required=True)
    p_init.add_argument("--policy-id", required=True)
    p_init.add_argument("--days", type=_positive_int, default=pol.POLICY_MAX_DAYS)
    p_init.add_argument("--per-call-usd", type=float, default=pol.POLICY_MAX_PER_CALL_USD)
    p_init.add_argument("--aggregate-usd", type=float, default=pol.POLICY_MAX_AGGREGATE_USD)
    p_init.add_argument("--max-calls", type=_positive_int, default=pol.POLICY_MAX_CALLS)
    rsub.add_parser(
        "policy-audit", help="list policy events, usage and the lifetime ledger; read-only (4W)"
    )
    p_rev = rsub.add_parser(
        "policy-revoke", help="permanently revoke a policy (appended to the audit) (4W)"
    )
    p_rev.add_argument("policy")
    p_rev.add_argument("--reason", required=True)


def add_research_parser(sub: argparse._SubParsersAction) -> None:
    research = sub.add_parser("research", help="institutional economic research sources (Phase 3A)")
    rsub = research.add_subparsers(dest="research_command", required=True)
    rsub.add_parser("sources", help="list registered institutions and their access status")
    p_disc = rsub.add_parser("discover", help="discovery-only dry run (no documents are fetched)")
    p_disc.add_argument("key")
    p_ing = rsub.add_parser("ingest", help="ingest one approved institution")
    p_ing.add_argument("key")
    p_ing.add_argument("--limit", type=_positive_int, help="at most this many documents")
    p_ing.add_argument("--dry-run", action="store_true", help="discover only; write nothing")
    rsub.add_parser("status", help="show research source health")
    p_health = rsub.add_parser(
        "health", help="pipeline health, staleness, queues and withheld publications (Phase 3E)"
    )
    p_health.add_argument("--json", action="store_true", help="machine-readable output")
    p_bank = rsub.add_parser(
        "bank-status", help="read-only source state of each bank by report series (Phase 4AE)"
    )
    p_bank.add_argument("--json", action="store_true", help="machine-readable output")
    p_tables = rsub.add_parser(
        "tables",
        help="figures read deterministically from a stored PDF's forecast tables (Phase 4AF; local, no request)",
    )
    tsub = p_tables.add_subparsers(dest="tables_command", required=True)
    p_text = tsub.add_parser(
        "extract", help="read the tables of one stored PDF version or ANZ forecasts workbook"
    )
    p_text.add_argument("version", type=_positive_int)
    p_text.add_argument(
        "--dry-run", action="store_true", help="count what would be stored; write nothing"
    )
    p_text.add_argument(
        "--list",
        action="store_true",
        help="with --dry-run: print each workbook candidate for the owner's reconciliation (real terminal only)",
    )
    p_text.add_argument(
        "--confirm",
        metavar="HASH8",
        help="store a workbook's figures: the code its dry run printed",
    )
    p_text.add_argument(
        "--mapping",
        metavar="FILE",
        help="apply the owner's canonical series mapping (Phase 4AR, interpreter xlsx-anz-4); ANZ workbook only",
    )
    p_tmap = tsub.add_parser(
        "map",
        help="write the owner's canonical series mapping from positions (Phase 4AR); prints only its hash and counts",
    )
    p_tmap.add_argument("version", type=_positive_int)
    p_tmap.add_argument(
        "--series", action="append", default=[], metavar="INDICATOR:SHEET:BLOCK:COLUMN:BASIS",
        help="e.g. gdp:2:1:C:quarterly; indicator gdp, cpi_inflation or unemployment; repeat per series",
    )  # fmt: skip
    p_tmap.add_argument(
        "--unit-evidence", metavar="SHEET:CELL", help="the unemployment unit note, e.g. 3:A44"
    )
    p_tmap.add_argument(
        "--sheet-context", action="append", default=[], metavar="SHEET:CLASS",
        help="the owner's sheet-name review, e.g. 2:editorial or 2:substantive; repeat per sheet",
    )  # fmt: skip
    p_tmap.add_argument(
        "--published-on",
        metavar="YYYY-MM-DD@SHEET:CELL",
        help="the date the workbook states, and where",
    )
    p_tmap.add_argument(
        "--decided-on", required=True, metavar="YYYY-MM-DD", help="the date of the owner's review"
    )
    p_tmap.add_argument(
        "--out", required=True, metavar="FILE", help="new file to write; never overwritten"
    )
    tsub.add_parser(
        "runtime",
        help="whether the configured loopback model runtime is ready (Phase 4AU); no inference",
    )
    p_tauto = tsub.add_parser(
        "auto",
        help="identify, verify and store a stored workbook's figures with a loopback model (Phase 4AS);"
        " prints counts, codes and hashes only",
    )
    p_tauto.add_argument("version", type=_positive_int)
    p_tauto.add_argument(
        "--dry-run", action="store_true", help="identify and verify, but store nothing"
    )
    p_treview = tsub.add_parser(
        "review",
        help="the owner's series review of a stored workbook: sheets, blocks, unit headers, notes (real terminal only)",
    )
    p_treview.add_argument("version", type=_positive_int)
    p_tshow = tsub.add_parser("show", help="stored figures and rejection codes (no document text)")
    p_tshow.add_argument("version", type=_positive_int)
    p_tshow.add_argument("--json", action="store_true", help="machine-readable output")
    rsub.add_parser(
        "cpi-vintages", help="which CPI quarters have a genuine first-published vintage stored (3E)"
    )
    rsub.add_parser(
        "cpi-reconcile",
        help="check stored CPI vintages and outcomes against the official files kept in data/raw (3F; no request)",
    )
    p_imp = rsub.add_parser(
        "import", help="store an owner-supplied copy of one document (Phase 3E; no request is made)"
    )
    p_imp.add_argument("key")
    p_imp.add_argument("file", help="the saved document (.html, .htm, .pdf or .xlsx)")
    p_imp.add_argument("--url", required=True, help="the document's address on an allowed host")
    p_imp.add_argument("--importer", required=True, help="who obtained and is importing the copy")
    p_imp.add_argument("--note", required=True, help="where and how it was obtained (private)")
    p_imp.add_argument("--title", help="fallback title when the document states none")
    p_imp.add_argument("--published-on", type=date.fromisoformat,
                       help="the institution's publication date (YYYY-MM-DD)")  # fmt: skip
    p_imp.add_argument("--series", help="the report series, e.g. HYEFU")
    p_purge = rsub.add_parser(
        "purge",
        help="remove stored source content when a permission is withdrawn (Phase 3F; dry run by default)",
    )
    p_purge.add_argument("key", nargs="?", help="the institution (omit with --finish)")
    sel = p_purge.add_mutually_exclusive_group()
    sel.add_argument("--acquisition", choices=("manual", "crawler", "all"),
                     help="every stored version obtained this way")  # fmt: skip
    sel.add_argument("--version", type=_positive_int, action="append", default=[],
                     help="a specific document version id (repeatable)")  # fmt: skip
    p_purge.add_argument("--reason", choices=("permission_withdrawn", "takedown", "other"))
    p_purge.add_argument("--by", help="who authorised the purge")
    p_purge.add_argument("--note", help="why, and who asked (private)")
    p_purge.add_argument(
        "--apply", action="store_true", help="do it (the default only shows the plan)"
    )
    p_purge.add_argument("--finish", action="store_true",
                         help="finish removing files left pending by an interrupted purge")  # fmt: skip
    p_orph = rsub.add_parser("orphans", help="stored files that no record references (Phase 3F)")
    p_orph.add_argument("--remove", action="store_true", help="delete the ones older than an hour")
    p_ready = rsub.add_parser(
        "readiness", help="the four pilot permissions per source (Phase 3D-A)"
    )
    p_ready.add_argument(
        "key", nargs="?", help="one institution in detail (default: all, one line each)"
    )
    p_eval = rsub.add_parser(
        "evaluate", help="score stored real summaries against an annotation file (3D-A)"
    )
    p_eval.add_argument(
        "--annotations", required=True, help="JSON annotation file (keep it under data/)"
    )
    p_eval.add_argument("--model", help="only summaries from this model")
    p_gold = rsub.add_parser(
        "check-gold",
        help="test a version-bound gold pack against the stored text and probe the verifier (4Q; calls no model)",
    )
    p_gold.add_argument("--pack", required=True, help="JSON gold pack (keep it under data/)")
    p_gold.add_argument("--json", action="store_true", help="the full report as JSON")
    p_sheet = rsub.add_parser(
        "gold-worksheet",
        help="write a private gold review worksheet from a document alone (4Q; reads no model output)",
    )
    p_sheet.add_argument("version", type=int)
    p_sheet.add_argument(
        "--out", required=True, help="the HTML file to write (keep it under data/)"
    )
    p_owner = rsub.add_parser(
        "owner-review-package",
        help="write one local owner-review page: sheets, open decisions and the gold form (4R; reads no model output)",
    )
    p_owner.add_argument(
        "--version",
        type=int,
        default=REVIEW_DOCUMENT_VERSION,
        help="document version for the gold form (the package is about one document; any other is refused)",
    )
    p_owner.add_argument("--out", help="directory to write (default: <data>/phase-4r/owner-review)")
    p_score = rsub.add_parser(
        "score-gold",
        help="score stored summaries against a human-reviewed gold extension (4Q; calls no model)",
    )
    p_score.add_argument("--extension", required=True, help="reviewed JSON (keep it under data/)")
    p_score.add_argument("--json", action="store_true", help="the full report as JSON")
    p_insights = rsub.add_parser(
        "insights",
        help="ask the local model to interpret the calculated forecast facts; checked, stored, no review step (4AV)",
    )
    p_insights.add_argument(
        "--again", action="store_true", help="run even when the facts have not changed"
    )
    p_econ = rsub.add_parser(
        "econometrics",
        help="run the nowcasting backtest on official figures, read-only and offline (5B); prints errors and states",
    )
    p_econ.add_argument("--target", action="append", choices=["gdp", "cpi", "unemployment"])
    p_econ.add_argument(
        "--holdout", action="store_true", help="include the quarters from March 2022"
    )
    p_econ.add_argument("--readiness", action="store_true", help="also print the data audit")
    p_econ.add_argument("--json", metavar="FILE", help="write the full result")
    rsub.add_parser(
        "inflation",
        help="monthly prices held and the exploratory CPI comparison, read-only and offline (5C)",
    )
    rsub.add_parser(
        "track-record",
        help="forecasts stored before their results and how they did, read-only and offline (5C)",
    )
    p_diag = rsub.add_parser(
        "diagnose",
        help="replay one stored summary under two verifier versions, read-only; prints codes and counts only (4V; calls no model)",
    )
    p_diag.add_argument("summary", type=_positive_int, help="stored summary id")
    p_diag.add_argument(
        "--baseline", help="verifier to compare from (default: the one the summary was stored with)"
    )
    p_diag.add_argument("--proposed", help="verifier to compare to (default: the current one)")
    p_diag.add_argument(
        "--out", help="write a local HTML report here (owner-only; keep it under data/)"
    )
    p_diag.add_argument("--include-text", action="store_true",
                        help="put claim text and quotes in the HTML report (never printed to the terminal)")  # fmt: skip
    p_diag.add_argument("--json", action="store_true", help="the replay as JSON (no source text)")
    p_qual = rsub.add_parser(
        "quality", help="extraction quality of stored document versions (Phase 3D-A)"
    )
    p_qual.add_argument("version", type=_positive_int, nargs="*",
                        help="version ids (default: every current version)")  # fmt: skip
    p_sum = rsub.add_parser("summarise", help="summarise stored versions with the configured LLM")
    p_sum.add_argument("key", nargs="?", help="one institution (default: every permitted one)")
    p_sum.add_argument("--version", type=_positive_int, action="append", default=[],
                       help="a specific document version id (repeatable)")  # fmt: skip
    p_sum.add_argument("--limit", type=_positive_int,
                       help="summarise at most this many not-yet-summarised documents")  # fmt: skip
    p_sum.add_argument(
        "--dry-run", action="store_true", help="estimate cost; call and write nothing"
    )
    _add_policy_parsers(rsub)
    p_list = rsub.add_parser("summaries", help="list stored summaries")
    p_list.add_argument("--status", choices=("verified", "failed_verification", "invalid_output",
                                             "provider_error"))  # fmt: skip
    p_list.add_argument("--review", choices=("unreviewed", "approved", "rejected"))
    p_show = rsub.add_parser("summary", help="inspect one summary with its evidence and checks")
    p_show.add_argument("id", type=_positive_int)
    for name, help_text in (
        ("approve", "approve a verified summary"),
        ("reject", "reject a summary"),
    ):
        p_rev = rsub.add_parser(name, help=help_text)
        p_rev.add_argument("id", type=_positive_int)
        p_rev.add_argument("--reviewer", required=True)
        p_rev.add_argument("--note", required=name == "reject")
    for name, help_text in (
        ("publish", "allow an approved summary to be shown publicly (Phase 3C)"),
        ("withdraw", "stop showing a summary publicly"),
    ):
        p_pub = rsub.add_parser(name, help=help_text)
        p_pub.add_argument("id", type=_positive_int)
        p_pub.add_argument("--approver", required=True)
        p_pub.add_argument("--note", required=True, help="why (private; never shown publicly)")


def build_fetcher(inst: Institution, settings: Settings) -> ResearchFetcher:
    return ResearchFetcher(
        inst,
        build_research_client(settings.user_agent),
        pacer=research_pacer(settings.data_dir, inst),
    )


def build_llm_provider(settings: LlmSettings) -> Provider:
    return build_provider(settings)


def research_command(args: argparse.Namespace, settings: Settings) -> int:
    try:
        registry = load_registry()
    except RegistryError as exc:
        print(f"research registry error: {exc}")
        return 2
    if args.research_command in _SUMMARY_COMMANDS:
        return _SUMMARY_COMMANDS[args.research_command](args, settings, registry)
    if args.research_command == "sources":
        print(f"{'key':<12} {'review':<13} {'policy':<14} {'llm':<11} {'display':<10} {'verified':<11}"
              " access")  # fmt: skip
        for inst in registry.values():
            access = inst.refusal_reason() or "allowed"
            if inst.manual_import_allowed:
                access += "; manual import approved"
            verified = inst.verified_on.isoformat() if inst.verified_on else "-"
            print(f"{inst.key:<12} {inst.review_status.value:<13} {inst.content_policy.value:<14}"
                  f" {inst.llm_processing.value:<11} {inst.display_level().value:<10} {verified:<11}"
                  f" {access}")  # fmt: skip
        return 0
    if args.research_command == "status":
        return _status(settings, registry)
    inst = registry.get(args.key)
    if inst is None:
        print(f"unknown institution {args.key!r}; see `nzstats research sources`")
        return 2
    dry_run = args.research_command == "discover" or args.dry_run
    reason = refusal_for(inst, dry_run=dry_run)
    if reason is not None:  # before any client exists, so nothing can be requested
        print(f"{inst.key}: refused ({reason})")
        return 1
    conn = connect(settings.db_path)
    migrate(conn)
    result = run_institution(
        conn,
        inst,
        build_fetcher(inst, settings),
        artifacts=ArtifactStore(settings.raw_dir),
        dry_run=dry_run,
        limit=getattr(args, "limit", None),
    )
    return _report(result)


def _report(result: RunResult) -> int:
    if result.outcome == "dry_run":
        for c in result.candidates:
            print(f"{c.url}\t{c.title or ''}")
        for mechanism, error_class in result.discovery_errors:
            print(f"discovery {mechanism}: {error_class}")
        print(f"{result.institution}: {len(result.candidates)} candidates (dry run)")
        return 1 if result.discovery_errors and not result.candidates else 0
    for item in result.items:
        suffix = f" ({item.error_class}: {item.detail})" if item.error_class else ""
        print(f"{item.url}: {item.outcome}{suffix}")
    for mechanism, error_class in result.discovery_errors:
        print(f"discovery {mechanism}: {error_class}")
    print(f"{result.institution}: {result.outcome} {result.counts}")
    return 0 if result.outcome == "ok" else 1


def _status(settings: Settings, registry: dict[str, Institution]) -> int:
    conn = connect(settings.db_path)
    migrate(conn)
    rows = {
        r["key"]: r
        for r in conn.execute(
            "SELECT i.key, h.state, h.last_checked_at, h.last_success_at, h.consecutive_failures"
            " FROM research_institution i LEFT JOIN research_source_health h"
            " ON h.institution_id = i.id"
        )
    }
    print(f"{'key':<12} {'state':<10} {'last checked':<21} {'last success':<21} failures")
    for key, inst in registry.items():
        row = rows.get(key)
        if row is None or row["state"] is None:
            state = "never_run" if inst.automated_access_allowed else "gated"
            print(f"{key:<12} {state:<10} {'-':<21} {'-':<21} 0")
            continue
        print(f"{key:<12} {row['state']:<10} {row['last_checked_at'] or '-':<21}"
              f" {row['last_success_at'] or '-':<21} {row['consecutive_failures']}")  # fmt: skip
    return 0


def _safe(text: object) -> str:
    """Model and document text for a terminal: control characters escaped, never interpreted."""
    out = []
    for ch in str(text):
        if ch.isprintable() or ch == " ":
            out.append(ch)
        else:
            code = ord(ch)
            out.append(f"\\x{code:02x}" if code < 0x100 else f"\\u{code:04x}")
    return "".join(out)


def _emit(text: str = "") -> None:
    """Print one or more lines; every line is escaped, so no stored field reaches the terminal raw."""
    for line in str(text).split("\n"):
        print(_safe(line))


def _open(settings: Settings):
    conn = connect(settings.db_path)
    migrate(conn)
    return conn


def _summarise(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    try:
        llm = load_llm_settings(os.environ)
    except LlmConfigError as exc:
        _emit(f"LLM configuration error: {exc}")
        return 2
    if llm.provider == "disabled":
        _emit("no LLM provider is configured; set NZSTATS_LLM_PROVIDER and the related variables"
              " (docs/data-sources/research.md)")  # fmt: skip
        return 1
    # Phase 4X: a source-wide `hosted` permission must not open this path, which has its own retries and caps.
    if is_hosted(llm):
        _emit("refused: `research summarise` never sends text to a hosted provider; hosted processing runs only"
              " through `research run-policy`. Nothing was requested.")  # fmt: skip
        return 2
    if args.key and args.key not in registry:
        _emit(f"unknown institution {args.key!r}; see `nzstats research sources`")
        return 2
    provider = build_llm_provider(llm)
    conn = _open(settings)
    result = summarise_versions(
        conn, registry, provider, pricing=llm.pricing, limits=llm.limits, institution=args.key,
        version_ids=tuple(args.version), limit=args.limit, dry_run=args.dry_run,
    )  # fmt: skip
    for key, reason in result.refusals:
        _emit(f"{key}: refused ({reason})")
    for item in result.items:
        detail = f" ({item.error_class})" if item.error_class else ""
        if item.summary_id is not None:
            detail += f" summary {item.summary_id}, {item.errors} errors, {item.warnings} warnings"
        _emit(f"version {item.version_id} ({item.institution}): {item.outcome}{detail}"
              f" estimated ${item.estimated_usd:.4f}")  # fmt: skip
    where = "dry run" if args.dry_run else f"run {result.run_id}"
    _emit(f"{provider.name}/{provider.model} {where}: {result.outcome} {result.counts};"
          f" spent ${result.spent_usd:.4f} of ${llm.limits.max_run_usd:.2f}; 30-day cap"
          f" ${llm.limits.max_period_usd:.2f}, ${result.period_remaining_usd:.4f} left at start")  # fmt: skip
    return 0 if result.outcome == "ok" else 1


def _list(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:
    conn = _open(settings)
    rows = ss.list_summaries(conn, status=args.status, review_status=args.review)
    _emit(f"{'id':>5} {'institution':<12} {'version':>7} {'status':<20} {'review':<11} {'publication':<11}"
          " model / prompt")  # fmt: skip
    for r in rows:
        decision = ss.publication_state(conn, r["id"])
        published = decision["decision"] if decision else "-"
        _emit(f"{r['id']:>5} {r['institution']:<12} {r['version_id']:>7} {r['status']:<20}"
              f" {r['review_status']:<11} {published:<11} {_safe(r['model'])} / {_safe(r['prompt_version'])}")  # fmt: skip
    _emit(f"{len(rows)} summaries")
    return 0


def _evidence(refs: list[dict]) -> list[str]:
    lines = []
    for ref in refs:
        page = f", page {ref['page']}" if ref.get("page") else ""
        lines.append(f"      [version {ref['version_id']}, section {ref['section_ordinal']}{page}]"
                     f" \"{_safe(ref['quote'])}\"")  # fmt: skip
    return lines


def _show(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:
    conn = _open(settings)
    row = ss.get_summary(conn, args.id)
    if row is None:
        _emit(f"no summary {args.id}")
        return 1
    _emit(f"Summary {row['id']}: {row['institution']} \u2014 {_safe(row['document_title'])}")
    _emit(f"  document version {row['version_id']} (no. {row['version_no']}), published"
          f" {row['published_on'] or 'unknown'}{' (superseded)' if row['superseded_at'] else ''}")  # fmt: skip
    _emit(f"  {row['provider']}/{_safe(row['model'])}, prompt {row['prompt_version']}, processing"
          f" {row['processing_version']}, verifier {row['verifier_version']}, created"
          f" {to_akl_iso(row['created_at'])}")  # fmt: skip
    error = f" ({row['error_class']})" if row["error_class"] else ""
    review = row["review_status"]
    if row["reviewed_by"]:
        review += f" by {_safe(row['reviewed_by'])}: {_safe(row['review_note'] or '')}"
    _emit(f"  status {row['status']}{error}; review {review}")
    decision = ss.publication_state(conn, row["id"])
    if decision:
        _emit(f"  publication {decision['decision']} by {_safe(decision['approver'])}"
              f" ({to_akl_iso(decision['decided_at'])})")  # fmt: skip
    reason = why_not_public(conn, registry, row["id"])
    if reason is None:
        inst = registry[row["institution"]]
        _emit(f"  public: yes ({inst.display_level().value}) when NZSTATS_PUBLIC_RESEARCH=1")
    else:
        _emit(f"  public: no ({_safe(reason)})")
    private = why_not_private(conn, registry, row["id"])
    _emit("  private preview: yes with `nzstats serve --private-research`" if private is None
          else f"  private preview: no ({_safe(private)})")  # fmt: skip
    try:
        allowlist = load_allowlist(settings.db_path.parent / ALLOWLIST_FILE)
    except DraftAllowlistError as exc:
        draft_reason: str | None = str(exc)
    else:
        draft_reason = why_not_draft(conn, registry, allowlist, row["id"])
    _emit("  internal draft: yes with `nzstats serve --internal-drafts`" if draft_reason is None
          else f"  internal draft: no ({_safe(draft_reason)})")  # fmt: skip
    _emit("  Not an official statistic: an interpretation of institutional commentary.")
    _emit(f"  {SCOPE}")
    if ss.is_redacted(row["output_json"]):
        _emit(
            "  content purged: the source text and everything derived from it was removed (research purge)"
        )
    elif row["output_json"]:
        out = json.loads(row["output_json"])
        for name in ("outlook", "uncertainty"):
            if out.get(name):
                _emit(f"  {name}: {_safe(out[name]['text'])}")
                _emit("\n".join(_evidence(out[name]["evidence"])))
        for name in ("drivers", "risks"):
            for st in out.get(name, []):
                _emit(f"  {name[:-1]}: {_safe(st['text'])}")
                _emit("\n".join(_evidence(st["evidence"])))
        _emit(f"  indicators: {', '.join(out.get('indicators', [])) or '-'}")
        for i, c in enumerate(out.get("forecasts", [])):
            value = "-" if c["value"] is None else f"{c['value']:g} {c['unit'] or '(no unit)'}"
            scenario = (
                f" [scenario: {_safe(c['scenario'])}]" if c.get("scenario") else " [baseline]"
            )
            _emit(f"  forecast {i}: {c['indicator']} ({_safe(c['indicator_label'])}), {_safe(c['horizon'])}:"
                  f" {value}, {c['direction']}{scenario}")  # fmt: skip
            if c.get("qualification"):
                _emit(f"      qualification: {_safe(c['qualification'])}")
            _emit("\n".join(_evidence(c["evidence"])))
    elif row["raw_output"] is not None:
        _emit(f"  raw output: {len(row['raw_output'])} characters (stored, not shown)")
    if row["verification"] and not ss.is_redacted(row["verification"]):
        report = json.loads(row["verification"])
        for kind in ("errors", "warnings"):
            for p in report[kind]:
                _emit(f"  {kind[:-1]}: {p['code']}: {_safe(p['message'])}")
    usage = ss.usage_for(conn, row["id"])
    if usage:
        tokens_in = sum(u["input_tokens"] or 0 for u in usage)
        tokens_out = sum(u["output_tokens"] or 0 for u in usage)
        estimated = " (some estimated)" if any(u["usage_estimated"] for u in usage) else ""
        _emit(f"  usage: {len(usage)} calls, {tokens_in} input / {tokens_out} output tokens{estimated},"
              f" ${sum(u['cost_usd'] for u in usage):.4f}, {sum(u['latency_ms'] for u in usage)} ms")  # fmt: skip
    return 0


def _review(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:
    decision = "approved" if args.research_command == "approve" else "rejected"
    try:
        ss.review(_open(settings), args.id, decision=decision, reviewer=args.reviewer, note=args.note,
                  now=utc_now())  # fmt: skip
    except ss.ReviewError as exc:
        _emit(f"refused: {exc}")
        return 1
    _emit(f"summary {args.id}: {decision} by {_safe(args.reviewer.strip())}")
    return 0


def _publication(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    decision = args.research_command  # "publish" or "withdraw"
    conn = _open(settings)
    try:
        ss.record_publication(conn, args.id, decision=decision, approver=args.approver, note=args.note,
                              now=utc_now())  # fmt: skip
    except ss.PublicationError as exc:
        _emit(f"refused: {exc}")
        return 1
    _emit(f"summary {args.id}: {decision} recorded by {_safe(args.approver.strip())}")
    if decision == "publish":
        reason = why_not_public(conn, registry, args.id)
        _emit("  shown publicly when NZSTATS_PUBLIC_RESEARCH=1" if reason is None
              else f"  still not public: {_safe(reason)}")  # fmt: skip
    return 0


def _readiness(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    try:
        llm = load_llm_settings(os.environ)
    except LlmConfigError as exc:
        _emit(f"LLM configuration error: {exc}")
        return 2
    if args.key is None:
        _emit(f"{'key':<12} {'gates':<16} first blocker")
        for inst in registry.values():
            report = assess(inst, llm, env=os.environ)
            granted = sum(g.granted for g in report.gates)
            _emit(f"{inst.key:<12} {f'granted {granted} of 4':<16} {report.first_blocker or '-'}")
        return 0
    inst = registry.get(args.key)
    if inst is None:
        _emit(f"unknown institution {args.key!r}; see `nzstats research sources`")
        return 2
    report = assess(inst, llm, env=os.environ)
    _emit(
        f"{inst.name} ({inst.key}): pilot readiness. Read-only: nothing was requested or changed."
    )
    for number, gate in enumerate(report.gates, 1):
        _emit(
            f"{number}. {gate.title}: {'granted' if gate.granted else 'not granted'} ({gate.detail})"
        )
        for line in gate.evidence:
            _emit(f"     {line}")
        for line in gate.warnings:
            _emit(f"     warning: {line}")
        if gate.blocker:
            _emit(f"     blocked: {gate.blocker}")
    _emit(f"first blocker: {report.first_blocker or 'none'}")
    state = pipeline_state(_open(settings), inst, registry)
    statuses = ", ".join(f"{k} {v}" for k, v in sorted(state.summaries.items())) or "none"
    _emit(f"stored: {state.publications} publications, {state.current_versions} current versions;"
          f" summaries: {statuses}; approved {state.approved}; public now {state.public}")  # fmt: skip
    return 0


def _evaluate(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    try:
        annotations = load_annotations(Path(args.annotations))
    except AnnotationError as exc:
        _emit(f"refused: {exc}")
        return 2
    _emit(
        evaluate_stored(_open(settings), annotations, model=args.model).to_markdown().rstrip("\n")
    )
    return 0


def _check_gold(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    conn = _open(settings)
    try:
        pack = load_pack(Path(args.pack))
        report = check_pack(conn, pack)
        probes = probe_pack(conn, pack)
    except GoldPackError as exc:
        _emit(f"refused: {exc}")
        return 2
    if args.json:
        _emit(json.dumps({"check": report.to_json(), "probes": probes.to_json()}, indent=1))
    else:
        _emit(f"version {report.version_id}: {report.items} items, {report.relative_dates} relative dates:"
              f" {'no problems' if not report.problems else f'{len(report.problems)} problems'}")  # fmt: skip
        for problem in report.problems:
            _emit(f"  {problem.item}: {problem.code}")
        _emit(f"probes: {probes.caught} corruptions caught, {probes.missed} missed, {probes.not_measured} not measured,"
              f" {probes.false_rejections} true claims rejected. Measures the checks, not any model.")  # fmt: skip
        for r in probes.results:
            if r.expected == "accepted" and r.caught:
                _emit(f"  {r.item} true claim rejected: {','.join(r.codes)}")
            elif r.expected == "rejected" and r.measured and not r.caught:
                _emit(f"  {r.item} {r.mutation}: corruption accepted")
    return 0 if not report.problems else 1


def _gold_worksheet(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    try:
        count = write_worksheet(_open(settings), args.version, Path(args.out))
    except GoldExtensionError as exc:
        _emit(f"refused: {exc}")
        return 2
    _emit(
        f"version {args.version}: {count} sentences written for review. Built from the document alone."
    )
    return 0


def _owner_review_package(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    out = Path(args.out) if args.out else settings.data_dir / "phase-4r" / "owner-review"
    try:
        report = build_package(_open(settings), settings.data_dir, out, args.version)
    except GoldExtensionError as exc:
        _emit(f"refused: {exc}")
        return 2
    for key, value in report.items():
        _emit(f"{key}: {value}")
    return 0


def _stored_summary(output_json: str) -> OutlookSummary:
    return OutlookSummary.model_validate_json(output_json)


def _score_gold(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    conn = _open(settings)
    try:
        extension = load_extension(Path(args.extension))
        rows = conn.execute(
            "SELECT s.id, s.output_json, s.verifier_version, p.published_on, i.key AS institution FROM research_summary s"
            " JOIN research_document_version v ON v.id = s.version_id"
            " JOIN research_publication p ON p.id = v.publication_id"
            " JOIN research_institution i ON i.id = p.institution_id"
            " WHERE s.version_id = ? AND s.status IN ('verified', 'failed_verification') ORDER BY s.id",
            (extension.version_id,),
        ).fetchall()
        reports = [
            score_extension(
                conn, _stored_summary(row["output_json"]), extension,
                VerificationContext(
                    published_on=date.fromisoformat(row["published_on"]) if row["published_on"] else None,
                    institution=row["institution"],
                ),
                summary_id=row["id"], verifier=resolve_verifier(row["verifier_version"]),
            )
            for row in rows
        ]  # fmt: skip
    except GoldExtensionError as exc:
        _emit(f"refused: {exc}")
        return 2
    except (
        ValueError
    ) as exc:  # a stored summary or date that no longer parses; its content is not repeated
        _emit(f"refused: a stored summary or date is not valid ({type(exc).__name__})")
        return 2
    if args.json:
        _emit(json.dumps([r.to_json() for r in reports], indent=1))
        return 0
    if not reports:
        _emit(f"version {extension.version_id}: no stored summary to score")
    for report in reports:
        _emit(
            f"version {report.version_id}, summary {report.summary_id}: verifier {report.verifier} {'passed' if report.passed else 'rejected the summary'}; gold {report.gold_counts}"
        )
        for name, view in report.views.items():
            _emit(f"  {name}: claims {view.claims}, precision {view.precision.text}, recall {view.recall.text},"
                  f" numbers {view.numerical_accuracy.text}, periods {view.period_exact.text},"
                  f" issuers {view.issuer_accuracy.text}, unmatched {view.unmatched}, repeated {view.duplicates},"
                  f" expected rejections emitted {view.expected_rejections}, ambiguous {view.ambiguous}")  # fmt: skip
    return 0


def _insights(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    """Prints states, counts and fixed codes only; the text itself is on the page."""
    from nzstats.research.bank_view import bank_view
    from nzstats.research.drafts import ALLOWLIST_FILE, DraftAllowlistError, load_allowlist
    from nzstats.research.intelligence.facts import build_facts
    from nzstats.research.intelligence.interpret import generate, permitted_facts
    from nzstats.research.intelligence.service import analyse
    from nzstats.research.local_model import LocalModelError, load_local_model_settings

    try:
        allowlist = load_allowlist(settings.data_dir / ALLOWLIST_FILE)
    except DraftAllowlistError:
        _emit("refused: data/internal-drafts.json cannot be read")
        return 2
    now = utc_now()
    conn = _open(settings)
    try:
        facts = build_facts(analyse(conn, registry, bank_view(conn, registry, allowlist), allowlist, now))  # fmt: skip
        usable = permitted_facts(facts, registry)
        _emit(f"facts {len(facts)}, a local model may read {len(usable)}")
        if not any(f.institution is not None for f in usable):
            _emit("refused: no source of forecasts permits a model (llm_processing in config/research_sources.toml)")  # fmt: skip
            return 1
        try:
            local = load_local_model_settings(os.environ)
            if local is None:
                _emit(_NOT_CONFIGURED)
                return 2
            model, _ = _local_models(local)
        except LocalModelError as exc:
            _emit(f"refused: local model not ready ({exc.code})")
            return 2
        result = generate(conn, model, facts, registry, now, again=args.again)
    finally:
        conn.close()
    codes = ", ".join(f"{k} {n}" for k, n in sorted(result.rejected.items())) or "none"
    _emit(f"insights: {result.status}, accepted {result.accepted}, refused for: {codes}")
    if result.error:
        _emit(f"  model error {result.error}")
    return 0 if result.status in ("stored", "unchanged") else 1


def _diagnose(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    from nzstats.research import diagnostics as D

    if not settings.db_path.exists():
        _emit("refused: there is no database to read")
        return 2
    conn = D.open_readonly(settings.db_path)
    try:
        replay = D.replay_summary(
            conn, args.summary, baseline=args.baseline, proposed=args.proposed or VERIFIER_VERSION,
            with_text=bool(args.out and args.include_text),
        )  # fmt: skip
    except (D.DiagnosticError, sqlite3.Error) as exc:
        _emit(f"refused: {exc if isinstance(exc, D.DiagnosticError) else type(exc).__name__}")
        return 2
    finally:
        conn.close()
    if args.out:
        try:
            D.write_report(Path(args.out), D.render_html(replay), root=settings.data_dir)
        except D.DiagnosticError as exc:
            _emit(str(exc))
            return 2
    if args.json:
        data = (
            replay.redacted().to_json()
        )  # the terminal never receives claim text, even when the report has it
        _emit(json.dumps(data, indent=1))
        return 0
    b, p = replay.baseline, replay.proposed
    _emit(f"summary {replay.summary_id} (document version {replay.version_id}, {replay.institution}): status {replay.status},"
          f" stored verifier {replay.stored_verifier or 'none'}, stored verification reproduced"
          f" {'yes' if replay.stored_reproduced else 'NO'}, output hash intact {'yes' if replay.output_hash_ok else 'NO'}")  # fmt: skip
    for r in (b, p):
        _emit(f"{r.version}: {r.n_errors} errors, {r.n_warnings} warnings; claims failed {r.claims_failed},"
              f" warning {r.claims_warning}, clean {r.claims_clean} of {r.claims_total}; citation errors {r.citation_errors}")  # fmt: skip
    _emit(
        f"independent root causes in {b.version}: {replay.root_causes_baseline} of {b.n_errors} errors"
    )
    _emit(f"newly accepted: {', '.join(replay.newly_accepted) or 'none'}")
    _emit(f"newly rejected: {', '.join(replay.newly_rejected) or 'none'}")
    for code in sorted(set(b.errors) | set(p.errors)):
        _emit(f"  {code}: {b.errors.get(code, 0)} -> {p.errors.get(code, 0)}")
    for f in replay.findings:
        _emit(f"  {f.path} {f.code}: {f.label}")
    for c in replay.clusters:
        _emit(
            f"  cluster {c.path}: root {c.root}, guaranteed cascade {len(c.guaranteed)}, possible {len(c.possible)}"
        )
    _emit(
        "a new assessment, not a replacement of the stored result; it does not test the economics"
    )
    if args.out:
        _emit(f"report written: {args.out}")
    return 0


def _quality(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:
    conn = _open(settings)
    ids = list(args.version) or [
        r[0] for r in conn.execute(
            "SELECT current_version_id FROM research_publication WHERE current_version_id IS NOT NULL ORDER BY id")
    ]  # fmt: skip
    missing = False
    for version_id in ids:
        report = version_quality(conn, version_id)
        if report is None:
            _emit(f"no version {version_id}")
            missing = True
            continue
        m = report.metrics
        _emit(f"version {version_id}: {report.grade} ({m['sections']} sections, {m['characters']} characters,"
              f" pages {m['page_count'] or '-'}, letters {m['letter_ratio']:.0%}, digits {m['digit_ratio']:.0%})")  # fmt: skip
        for f in report.findings:
            _emit(f"  {f.severity}: {f.code}: {f.message}")
    if not ids:
        _emit("no stored document versions")
    _emit("Heuristic checks: read any version graded review or poor before summarising it.")
    return 1 if missing else 0


def _health(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:
    """Exit 1 when anything needs attention, so a scheduled check can alert on it."""
    try:
        limits = load_llm_settings(os.environ).limits
    except LlmConfigError as exc:
        _emit(f"LLM configuration error: {exc}")
        return 2
    conn = _open(settings)
    now = utc_now()
    report = research_health(
        conn, registry, now=now, limits=limits, env=os.environ,
        artifacts=ArtifactStore(settings.raw_dir),
    )  # fmt: skip
    if args.json:
        metrics = bank_metrics(conn, registry, now - timedelta(days=30), now=now)
        payload = {**report.to_dict(), "bank_metrics": {k: asdict(v) for k, v in metrics.items()}}
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 1 if report.needs_attention else 0
    _emit(f"Research health at {report.checked_at}. Read-only: nothing was requested or changed.")
    _emit(f"{'key':<12} {'routes':<14} {'crawler':<10} {'newest':<11} {'pubs':>5} {'todo':>5} {'review':>6}"
          f" {'to pub':>6} {'public':>6}")  # fmt: skip
    for src in report.sources:
        _emit(f"{src.key:<12} {src.routes:<14} {src.crawler_state or '-':<10} {src.newest_publication_on or '-':<11}"
              f" {src.publications:>5} {src.unsummarised:>5} {src.awaiting_review:>6} {src.awaiting_publication:>6}"
              f" {src.public:>6}")  # fmt: skip
        for f in src.findings:
            _emit(f"  {f.severity}: {f.code}: {f.message}")
    _emit(f"model spend, last 30 days: ${report.spent_period_usd:.4f} of ${report.period_cap_usd:.2f};"
          f" public research API {report.public_switch}")  # fmt: skip
    for f in report.findings:
        _emit(f"{f.severity}: {f.code}: {f.message}")
    _emit("needs attention" if report.needs_attention else "ok")
    return 1 if report.needs_attention else 0


def _bank_status(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    """Read-only: the database is opened `mode=ro`, never created or migrated. Ids, states and dates only."""
    if not settings.db_path.exists():
        _emit("no database yet: nothing to report (this command never creates one)")
        return 3
    try:
        uri = f"{settings.db_path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=30)) as conn:
            conn.row_factory = sqlite3.Row
            statuses = bank_status(conn, registry, utc_now())
    except sqlite3.Error:
        log.warning("bank-status could not read the database")
        _emit("the database could not be read")
        return 3
    code = bank_status_exit(statuses)
    if args.json:
        payload = {"banks": [asdict(s) for s in statuses], "exit_code": code}
        print(json.dumps(payload, indent=2, sort_keys=True))
        return code
    for line in render_text(statuses):
        _emit(line)
    return code


def _cpi_vintages(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    rows = stored_cpi_releases(_open(settings))
    if not rows:
        _emit("no CPI release is stored: no forecast can be matched to an outcome yet")
        return 0
    _emit(f"{'quarter':<8} {'published (NZ)':<26} {'bundles':>7}  first stored")
    for r in rows:
        _emit(
            f"{r.reference_period:<8} {to_akl_iso(r.published_at):<26} {r.bundles:>7}  {to_akl_iso(r.earliest_captured_at)}"
        )
    _emit(f"Quarters listed have their own release stored, but historical captures do not prove first publication. Every quarter"
          f" before {rows[0].reference_period} uses the earliest stored value, from {_safe(rows[0].title)}, and is"
          " labelled earliest stored. Backfilling older releases (a throttled real-site run) needs approval:"
          " docs/cpi-release-runbook.md.")  # fmt: skip
    return 0


_SUFFIXES = {".html": "html", ".htm": "html", ".pdf": "pdf", ".xlsx": "xlsx"}
_TERMINAL_ONLY = "refused: this prints workbook figures; run it yourself in a real terminal, not through a tool or a pipe"
_TERMINAL_ONLY_REVIEW = "refused: this prints workbook text; run it yourself in a real terminal, not through a tool or a pipe"


def _stdout_is_terminal() -> bool:
    return sys.stdout.isatty()


def _real_terminal() -> bool:
    """Both ends are a terminal: figures printed for the owner's reconciliation are not captured by another program."""
    return sys.stdin.isatty() and _stdout_is_terminal()


_MAPPING_MAX_BYTES = 256 * 1024
_SERIES_ARG = re.compile(r"([a-z_]+):([1-9][0-9]{0,3}):([1-9][0-9]{0,3}):([A-Z]{1,3}):([a-z_]+)")
_CELL_ARG = re.compile(r"([1-9][0-9]{0,3}):([A-Z]{1,3}[1-9][0-9]{0,6})")
_CONTEXT_ARG = re.compile(r"([1-9][0-9]{0,3}):([a-z]+)")
_PUBLISHED_ARG = re.compile(r"(\d{4}-\d{2}-\d{2})@([1-9][0-9]{0,3}):([A-Z]{1,3}[1-9][0-9]{0,6})")


def _map_positions(args: argparse.Namespace) -> dict[str, Any] | None:
    """The owner's positions as typed values, or None when any argument is malformed. Never workbook text."""
    series = [_SERIES_ARG.fullmatch(s) for s in args.series]
    contexts = [_CONTEXT_ARG.fullmatch(c) for c in args.sheet_context]
    unit = None if args.unit_evidence is None else _CELL_ARG.fullmatch(args.unit_evidence)
    published = None if args.published_on is None else _PUBLISHED_ARG.fullmatch(args.published_on)
    if (
        not series
        or not all(series)
        or not all(contexts)
        or (args.unit_evidence is not None and unit is None)
        or (args.published_on is not None and published is None)
    ):
        return None
    return {
        "series": [(m[1], int(m[2]), int(m[3]), m[4], m[5]) for m in series if m],
        "sheet_context": [(int(m[1]), m[2]) for m in contexts if m],
        "unit_evidence": None if unit is None else (int(unit[1]), unit[2]),
        "published": None if published is None else (published[1], int(published[2]), published[3]),
    }


def _write_new(path: Path, body: bytes) -> bool:
    """Write a new owner-only file; False when it already exists (a reviewed mapping is never overwritten)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as fh:
        fh.write(body)
    return True


def _tables_map(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    from nzstats.research.table_ingest import map_version_workbook

    positions = _map_positions(args)
    if positions is None:
        _emit("refused: positions must be INDICATOR:SHEET:BLOCK:COLUMN:BASIS, SHEET:CELL, SHEET:CLASS"
              " and YYYY-MM-DD@SHEET:CELL")  # fmt: skip
        return 2
    out = Path(args.out).resolve()
    if not out.is_relative_to(settings.data_dir.resolve()):
        # The file holds workbook text: it lives only under the Git-ignored data directory.
        _emit(
            "refused: write the mapping under the data directory (NZSTATS_DATA_DIR), e.g. data/research/"
        )
        return 2
    if out.exists():
        _emit("refused: the mapping file already exists; a reviewed mapping is never overwritten")
        return 1
    conn = _open(settings)
    try:
        reason, body = map_version_workbook(
            conn,
            args.version,
            ArtifactStore(settings.raw_dir),
            registry,
            decided_on=args.decided_on,
            **positions,
        )
    finally:
        conn.close()
    if reason:
        _emit(f"version {args.version}: refused ({reason})")
        return 1
    if not _write_new(out, body):
        _emit("refused: the mapping file already exists; a reviewed mapping is never overwritten")
        return 1
    n_series, n_context = len(positions["series"]), len(positions["sheet_context"])
    _emit(f"version {args.version}: mapping written, {n_series} series, {n_context} sheet review"
          f"{'' if n_context == 1 else 's'}, sha256 {hashlib.sha256(body).hexdigest()}")  # fmt: skip
    _emit(
        "The file holds workbook text: keep it under data/ and out of any hosted session. Nothing was requested."
    )
    return 0


_NOT_CONFIGURED = (
    "autonomous extraction not configured: set NZSTATS_TABLE_LLM_BASE_URL (http on a loopback IP) and"
    " NZSTATS_TABLE_LLM_MODEL"
)


def _local_models(local: Any) -> tuple[Any, Any]:
    """(identifier, verifier) once the runtime is ready; else `LocalModelError` with its fixed state (Phase 4AU).

    A seam: tests replace it with scripted models."""
    from nzstats.research import local_model

    status = local_model.probe_runtime(local)
    if status.state != "ready":
        raise local_model.LocalModelError(status.state)
    return local_model.build_models(replace(local, context_tokens=status.context_tokens))


def _tables_runtime() -> int:
    """Whether the configured local runtime can be used now. Two small loopback requests; no document, no inference."""
    from nzstats.research import local_model

    try:
        local = local_model.load_local_model_settings(os.environ)
    except local_model.LocalModelError as exc:
        _emit(f"refused: local model configuration ({exc.code})")
        return 2
    if local is None:
        _emit(_NOT_CONFIGURED)
        return 2
    status = local_model.probe_runtime(local)
    missing = f", not served: {', '.join(status.missing_models)}" if status.missing_models else ""
    _emit(f"local runtime: {status.state}{missing}")
    _emit(f"  identifier {local.model}, verifier {local.verifier_model}, context"
          f" {status.context_tokens or 'not stated'}, reply limit {local.max_output_tokens} tokens")  # fmt: skip
    return 0 if status.state == "ready" else 1


def _auto_lines(version: int, result: Any) -> None:
    """Counts, fixed codes and series keys only."""
    by = ", ".join(f"{k} {n}" for k, n in result.by_indicator.items())
    head = f"version {version}: {result.status}"
    if result.reason:
        head += f" ({result.reason})"
    _emit(
        f"{head}, {result.forecasts} figures{f' ({by})' if by else ''}, {result.rejections} rejections"
    )
    for key, decision in result.decisions.items():
        _emit(f"  series {key} {decision}")
    for key, decision in result.tracks.items():
        _emit(f"  vintage {key} {decision}")
    for code, n in result.rejection_codes:
        _emit(f"  rejected {code} x{n}")


def _institution_of(conn: sqlite3.Connection, version: int) -> str | None:
    row = conn.execute(
        "SELECT i.key FROM research_document_version v JOIN research_publication p ON p.id = v.publication_id"
        " JOIN research_institution i ON i.id = p.institution_id WHERE v.id = ?", (version,),
    ).fetchone()  # fmt: skip
    return row[0] if row else None


def _tables_history(
    version: int, settings: Settings, registry: dict[str, Institution], *, dry_run: bool
) -> bool:
    """Phase 4AT: columns proven by their own history. True when that settled the version, so no model is needed."""
    from nzstats.research.rbnz_ingest import extract_statement
    from nzstats.research.rbnz_mps import RBNZ_INTERPRETER_VERSION
    from nzstats.research.table_ingest import anchor_extract_version_tables
    from nzstats.research.xlsx_anchor import ANCHORED_INTERPRETER_VERSION

    conn = _open(settings)
    statement = (
        _institution_of(conn, version) == "rbnz"
    )  # the Reserve Bank's file has its own reader
    extract = extract_statement if statement else anchor_extract_version_tables
    try:
        result = extract(
            conn, version, ArtifactStore(settings.raw_dir), registry, utc_now(), dry_run=dry_run
        )
    finally:
        conn.close()
    _auto_lines(version, result)
    _emit(
        f"Interpreter {RBNZ_INTERPRETER_VERSION if statement else ANCHORED_INTERPRETER_VERSION}. Compared with stored Stats NZ history on this machine;"
        " no model was used and nothing was requested."
    )
    return statement or result.forecasts > 0  # no model reads a Statement


def _tables_auto(
    version: int, settings: Settings, registry: dict[str, Institution], *, dry_run: bool
) -> int:
    """History first (Phase 4AT); the local models are asked only when no column's history proves anything."""
    if _tables_history(version, settings, registry, dry_run=dry_run):
        return 0
    return _tables_model(version, settings, registry, dry_run=dry_run)


def _tables_model(
    version: int, settings: Settings, registry: dict[str, Institution], *, dry_run: bool
) -> int:
    """Phase 4AS: no confirmation code and no owner step. Prints counts, fixed codes, model ids and hashes only."""
    from nzstats.research.local_model import LocalModelError, load_local_model_settings
    from nzstats.research.table_ingest import auto_extract_version_tables
    from nzstats.research.xlsx_llm import AUTONOMOUS_INTERPRETER_VERSION, GATE_VERSION
    from nzstats.research.xlsx_llm_schema import IDENTIFIER_PROMPT_VERSION, VERIFIER_PROMPT_VERSION

    try:
        local = load_local_model_settings(os.environ)
    except LocalModelError as exc:
        _emit(f"refused: local model configuration ({exc.code})")
        return 2
    if local is None:
        _emit(_NOT_CONFIGURED)
        return 2
    try:
        identifier, verifier = _local_models(local)
    except LocalModelError as exc:
        _emit(f"refused: local runtime not ready ({exc.code})")
        return 2
    conn = _open(settings)
    try:
        result = auto_extract_version_tables(
            conn, version, ArtifactStore(settings.raw_dir), registry, utc_now(), identifier=identifier,
            verifier=verifier, run_dir=settings.data_dir / "research" / "llm-runs", dry_run=dry_run,
        )  # fmt: skip
    finally:
        conn.close()
    _auto_lines(version, result)
    if result.publication:
        _emit(f"  publication {result.publication}")
    _emit(f"  identifier {result.identifier_model}, verifier {result.verifier_model}, prompts"
          f" {IDENTIFIER_PROMPT_VERSION}/{VERIFIER_PROMPT_VERSION}, gate {GATE_VERSION}")  # fmt: skip
    if result.audit_sha256:
        _emit(f"  mapping sha256 {result.mapping_sha256 or '-'}, audit sha256 {result.audit_sha256}"
              " (private, under data/research/llm-runs/)")  # fmt: skip
    _emit(
        f"Interpreter {AUTONOMOUS_INTERPRETER_VERSION}. Models on a loopback address only; nothing was requested."
    )
    return 1 if result.status == "refused" else 0


def _read_mapping(path: str) -> bytes | None:
    p = Path(path)
    if not p.is_file() or p.stat().st_size > _MAPPING_MAX_BYTES:
        return None
    return p.read_bytes()


def _tables(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:
    """`tables extract` reads one stored PDF; `tables show` lists stored figures and codes. Never prints cell or label text."""
    from nzstats.research.manual_import import XLSX_EXTRACTOR_VERSION
    from nzstats.research.rbnz_mps import RBNZ_INTERPRETER_VERSION
    from nzstats.research.table_forecast import INTERPRETER_VERSION
    from nzstats.research.table_ingest import (
        extract_version_tables,
        review_version_workbook,
        version_refusal,
    )
    from nzstats.research.table_store import latest_interpreter, load_forecasts, load_rejections
    from nzstats.research.table_view import CURRENT_INTERPRETERS
    from nzstats.research.table_words import EXTRACTOR_VERSION
    from nzstats.research.xlsx_anz import INTERPRETER_VERSION as XLSX_INTERPRETER
    from nzstats.research.xlsx_anz import MAPPED_INTERPRETER_VERSION as XLSX_MAPPED_INTERPRETER

    if args.tables_command == "runtime":
        return _tables_runtime()
    if args.tables_command == "map":
        return _tables_map(args, settings, registry)
    if args.tables_command == "auto":
        return _tables_auto(args.version, settings, registry, dry_run=args.dry_run)
    mapping = None
    if getattr(args, "mapping", None) is not None:
        mapping = _read_mapping(args.mapping)
        if mapping is None:
            _emit(f"refused: the mapping file is missing or larger than {_MAPPING_MAX_BYTES} bytes")
            return 2
    conn = _open(settings)
    try:
        found = conn.execute(
            "SELECT format FROM research_document_version WHERE id = ?", (args.version,)
        ).fetchone()
        workbook = found is not None and found[0] == "xlsx"
        if args.tables_command == "review":
            if not _real_terminal():
                _emit(_TERMINAL_ONLY_REVIEW)
                return 2
            reason, lines = review_version_workbook(
                conn, args.version, ArtifactStore(settings.raw_dir), registry
            )
            if reason:
                _emit(f"version {args.version}: refused ({reason})")
                return 1
            for line in lines:
                _emit(line)
            _emit(f"Reader {XLSX_EXTRACTOR_VERSION}, interpreter {XLSX_INTERPRETER}.")
            _emit("Read locally from the stored copy. Nothing was requested; no model was used.")
            return 0
        if args.tables_command == "extract":
            if args.list and not args.dry_run:
                _emit("refused: --list needs --dry-run")
                return 2
            if args.confirm and args.dry_run:
                _emit("refused: --confirm stores; it cannot be combined with --dry-run")
                return 2
            if args.list and not _real_terminal():
                _emit(_TERMINAL_ONLY)
                return 2
            result = extract_version_tables(
                conn,
                args.version,
                ArtifactStore(settings.raw_dir),
                registry,
                utc_now(),
                dry_run=args.dry_run,
                confirm=args.confirm,
                mapping=mapping,
            )
            if result.status == "refused":
                _emit(f"version {args.version}: refused ({result.reason})")
                return 1
            _emit(
                f"version {args.version}: {result.status}, {result.forecasts} figures, {result.rejections} rejections"
            )
            for code, count in result.rejection_codes:
                _emit(f"  rejected {code} x{count}")
            if result.candidate_hash8:
                _emit(
                    f"  confirmation code {result.candidate_hash8} (over exactly these {result.forecasts} candidates)"
                )
            if args.list:
                for f in result.candidates:
                    cell = f.evidence.get("cell", "?")
                    _emit(f"  sheet {f.page} {cell} {f.indicator:<14} {f.horizon:<26} {f.raw_text:>8} {f.unit}"
                          f" {f.author_role} | {f.label}")  # fmt: skip
            if result.mapping_sha256:
                _emit(
                    f"  mapping {result.mapping_sha256[:12]} (the owner's reviewed canonical series)"
                )
            if workbook:
                used = (
                    XLSX_INTERPRETER if result.mapping_sha256 is None else XLSX_MAPPED_INTERPRETER
                )
                _emit(f"Reader {XLSX_EXTRACTOR_VERSION}, interpreter {used}.")
            else:
                _emit(f"Reader {EXTRACTOR_VERSION}, interpreter {INTERPRETER_VERSION}.")
            _emit("Read locally from the stored copy. Nothing was requested; no model was used.")
            return 0
        if workbook and not _real_terminal():
            _emit(_TERMINAL_ONLY)
            return 2
        row = conn.execute(
            "SELECT v.purged_at, v.acquisition, i.key FROM research_document_version v"
            " JOIN research_publication p ON p.id = v.publication_id"
            " JOIN research_institution i ON i.id = p.institution_id WHERE v.id = ?",
            (args.version,),
        ).fetchone()
        reason, _ = version_refusal(row, registry)
        if reason:
            _emit(f"version {args.version}: refused ({reason})")
            return 1
        stored = load_forecasts(conn, args.version)
        interpreter = latest_interpreter(conn, args.version)
        current = interpreter is None or interpreter in (
            *CURRENT_INTERPRETERS,
            RBNZ_INTERPRETER_VERSION,
        )
        forecasts = [
            {"indicator": f.indicator, "horizon": f.horizon, "kind": f.kind, "unit": f.unit,
             "value": None if f.value is None else str(f.value), "missing": f.missing,
             "author_role": f.author_role, "page": f.page, "table": f.table, "row": f.row, "col": f.col}
            for f in stored
        ]  # fmt: skip
        rejections = [asdict(r) for r in load_rejections(conn, args.version)]
        if args.json:
            print(
                json.dumps(
                    {
                        "version": args.version,
                        "interpreter": interpreter,
                        "current": current,
                        "forecasts": forecasts,
                        "rejections": rejections,
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
            return 0
        _emit(f"version {args.version}: {len(forecasts)} figures, {len(rejections)} rejections")
        if not current:
            expected = XLSX_INTERPRETER if workbook else INTERPRETER_VERSION
            _emit(
                f"  NOT CURRENT: read by {interpreter}, not {expected}; extract again to refresh. Not used by the analytics."
            )
        for f in forecasts:
            _emit(f"  p{f['page']} t{f['table']} r{f['row']} c{f['col']} {f['indicator']:<14} {f['kind']:<8}"
                  f" {f['horizon']:<26} {f['value'] if f['value'] is not None else 'missing'} {f['unit']}")  # fmt: skip
        for r in rejections:
            _emit(f"  rejected {r['code']} p{r['page']} t{r['table']} r{r['row']} c{r['col']}")
        return 0
    finally:
        conn.close()


def _import(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:
    inst = registry.get(args.key)
    if inst is None:
        _emit(f"unknown institution {args.key!r}; see `nzstats research sources`")
        return 2
    refusal = inst.import_refusal()
    if refusal is not None:  # before the file is read
        _emit(f"{inst.key}: refused ({refusal})")
        return 1
    path = Path(args.file)
    file_format = _SUFFIXES.get(path.suffix.lower())
    if file_format is None:
        _emit("refused: the file must be .html, .htm, .pdf or .xlsx (html, pdf or xlsx)")
        return 2
    if not path.is_file():
        _emit("refused: the file does not exist")
        return 2
    if path.stat().st_size > DEFAULT_MAX_BYTES:
        _emit(f"refused: the file is larger than {DEFAULT_MAX_BYTES} bytes")
        return 1
    conn = _open(settings)
    try:
        result = import_document(
            conn, inst, body=path.read_bytes(), file_format=file_format, url=args.url,
            importer=args.importer, note=args.note, now=utc_now(), artifacts=ArtifactStore(settings.raw_dir),
            title=args.title, published_on=args.published_on, series=args.series,
        )  # fmt: skip
    except ImportRefused as exc:
        _emit(f"{inst.key}: refused ({exc})")
        return 1
    warnings = f" warnings: {', '.join(result.warnings)}" if result.warnings else ""
    _emit(f"{inst.key}: {result.outcome} publication {result.publication_id} version"
          f" {result.version_id or '-'} sha256 {result.content_sha256[:12]}{warnings}")  # fmt: skip
    _emit("Stored locally only. LLM processing, review and publication are separate decisions.")
    from nzstats.research.registry import LlmLocalWorkbook

    if file_format == "xlsx" and result.version_id and result.outcome != "unchanged":
        # A workbook is read and verified at once, with no prompt; a refusal is reported. The history check (Phase
        # 4AT) needs no model; the local models (Phase 4AS) also need the source's workbook approval.
        if inst.llm_local_workbook is LlmLocalWorkbook.APPROVED:
            _tables_auto(result.version_id, settings, registry, dry_run=False)
        else:
            _tables_history(result.version_id, settings, registry, dry_run=False)
    return 0


def _purge(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:
    """Plan (default) or perform a purge; `--finish` completes the file step of an interrupted one."""
    conn = _open(settings)
    artifacts = ArtifactStore(settings.raw_dir)
    if args.finish:
        done = purge.finish_pending(conn, artifacts, now=utc_now())
        left = len(purge.pending_artifacts(conn))
        clean = purge.truncate_wal(conn)
        _emit(
            f"finished {done} pending artifact(s); {left} still pending; log {'truncated' if clean else 'still busy'}"
        )
        return 1 if left or not clean else 0
    if not args.key:
        _emit("refused: name the institution (or use --finish)")
        return 2
    try:
        plan = purge.plan_purge(
            conn, args.key, acquisition=args.acquisition, version_ids=tuple(args.version)
        )
    except purge.PurgeError as exc:
        _emit(f"refused: {exc}")
        return 2
    _emit(
        f"{args.key}: {len(plan.version_ids)} version(s) selected {json.dumps(plan.scope, sort_keys=True)}"
    )
    _emit(f"  would remove {plan.sections} section(s), redact {plan.summaries} summary(ies), delete {plan.claims}"
          f" forecast claim(s), withdraw {plan.published} published summary(ies), delete {len(plan.artifacts)} raw artifact(s)")  # fmt: skip
    _emit(
        "  kept: version tombstones and hashes, the import, review, publication and spend logs, and a purge record"
    )
    if not plan.version_ids:
        _emit("nothing to purge")
        return 0
    if not args.apply:
        _emit("Dry run: nothing was changed. Add --apply with --reason, --by and --note to purge.")
        return 0
    if not (args.reason and args.by and args.note):
        _emit("refused: --apply needs --reason, --by and --note")
        return 2
    try:
        result = purge.apply_purge(conn, plan, artifacts, reason=args.reason, purged_by=args.by,
                                   note=args.note, now=utc_now())  # fmt: skip
    except purge.PurgeError as exc:
        _emit(f"refused: {exc}")
        return 2
    _emit(f"purge {result.purge_id}: {result.versions} version(s) purged, {result.artifacts_removed} artifact(s)"
          f" removed, {result.pending} pending")  # fmt: skip
    _emit("Older backups may still hold this content: expire them (README, backup and restore).")
    if not result.wal_truncated:
        _emit("WARNING: a reader kept the write-ahead log busy, so the old pages may remain in the database files."
              " Stop the API and scheduler and run `research purge --finish`.")  # fmt: skip
        return 1
    if result.pending:
        _emit("Some files could not be removed; run `research purge --finish`.")
        return 1
    return 0


def _orphans(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:
    conn = _open(settings)
    artifacts = ArtifactStore(settings.raw_dir)
    found = purge.find_orphan_files(conn, artifacts)
    for path in found:
        _emit(f"{path.parent.name}/{path.name}")
    problems = purge.integrity_problems(conn, artifacts)
    for problem in problems:
        _emit(f"problem: {problem}")
    if args.remove and found:
        _emit(f"removed {purge.remove_orphan_files(conn, artifacts)} unreferenced file(s)")
        return 1 if problems else 0
    _emit(f"{len(found)} unreferenced file(s) older than an hour; {len(problems)} problem(s)")
    return 1 if found or problems else 0


def _cpi_reconcile(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    """Exit 1 on any discrepancy. Reads the database and the kept files only; nothing is requested or changed."""
    result = reconcile(_open(settings), settings.raw_dir)
    matched = sum(1 for v in result.vintages if v.file_sha256)
    _emit(f"{len(result.vintages)} stored all-groups index vintages; {matched} reproduced by one of"
          f" {result.official_files} kept official files")  # fmt: skip
    for v in result.vintages:
        _emit(
            f"  {v.series} vintage {v.vintage_id} {v.release_key}: {v.file_sha256[:12] if v.file_sha256 else 'NO MATCH'}"
        )
    genuine = sorted({o.quarter for o in result.outcomes if o.genuine_first_release})
    _emit(f"{len(result.outcomes)} outcomes checked; first-published is a genuine first release only for:"
          f" {', '.join(genuine) or 'none'}")  # fmt: skip
    for line in result.discrepancies:
        _emit(f"DISCREPANCY: {line}")
    _emit(
        "reconciled: no discrepancies"
        if result.ok
        else f"{len(result.discrepancies)} discrepancy(ies)"
    )
    return 0 if result.ok else 1


def _official(settings: Settings) -> sqlite3.Connection | None:
    """The database `mode=ro`, never created or migrated."""
    if not settings.db_path.exists():
        _emit("cannot run: there is no database")
        return None
    conn = sqlite3.connect(f"{settings.db_path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _inflation(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:  # fmt: skip
    """Phase 5C: the monthly prices held and the exploratory comparison. Official figures only; nothing is stored."""
    from nzstats.research.econometrics.data import load
    from nzstats.research.inflation import backtest, design, prices
    from nzstats.research.inflation.monthly import summary

    if (conn := _official(settings)) is None:
        return 3
    try:
        data, held = load(conn, utc_now()), prices.load(conn, utc_now())
    finally:
        conn.close()
    now = summary(held)
    if now is None:
        _emit("cannot run: no monthly prices are stored yet")
        return 3
    show = lambda v: "n/a" if v is None else f"{v:+.1f}%"  # noqa: E731
    _emit(f"prices of {now.month}, {now.share:.1f}% of the basket: {show(now.together_monthly)} on the month (not the CPI)")  # fmt: skip
    for g in now.groups:
        _emit(f"  {design.BY_SLUG[g.slug].name}: {g.share:.2f}% of the basket, month {show(g.monthly)}, year {show(g.annual)}")  # fmt: skip
    if held.weights_changed:
        _emit(f"reweighted since the design: {', '.join(held.weights_changed)}")
    run = backtest.run(data, held)
    _emit(f"design {design.DESIGN_VERSION}: exploratory, on quarters already seen; error against the simple rule")  # fmt: skip
    for horizon in design.HORIZONS:
        for model in design.MODELS:
            c = backtest.compare(run.records, model, design.REFERENCE[horizon], horizon)
            if c is not None:
                _emit(f"  {horizon} {model}: {c.rmse_ratio:.2f} on {c.n} quarters, {c.ratio_without_worst:.2f} without the most different one")  # fmt: skip
    for (model, reference, horizon), p in backtest.primary_tests(run.records).items():
        _emit(f"  test {model} against {reference}, {horizon}: {'n/a' if p is None else f'p {p:.3f}'} (adjusted)")  # fmt: skip
    return 0


def _track_record(args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]) -> int:  # fmt: skip
    """Phase 5C: forecasts stored before their results, and how they did. Read-only."""
    from nzstats.research.econometrics.data import load
    from nzstats.research.prospective.track import MIN_SUPPORTED, track

    if (conn := _official(settings)) is None:
        return 3
    try:
        found = track(conn, load(conn, utc_now()))
    except sqlite3.OperationalError as exc:
        log.warning("the archive of forecasts could not be read: %s", exc)
        _emit("cannot run: the database is older than this command; start the dashboard once to update it")  # fmt: skip
        return 3
    finally:
        conn.close()
    _emit(f"{len(found.waiting)} forecasts wait for their result; {sum(len(r.judged) for r in found.records)} were judged")  # fmt: skip
    for r in found.records:
        ratio = "" if r.rmse_ratio is None else f", error {r.rmse_ratio:.2f} of the simple rule's"
        _emit(f"  {r.target} {r.horizon} {r.model}: {r.status}, {len(r.judged)} quarters{ratio}")
    for reason, n in found.left_out.items():
        _emit(f"  left out, {reason}: {n}")
    _emit(f"No claim is made before {MIN_SUPPORTED} quarters.")
    return 0


def _econometrics(
    args: argparse.Namespace, settings: Settings, registry: dict[str, Institution]
) -> int:
    """The database is opened `mode=ro`, never created or migrated. Official figures only: no institution's forecast is read."""
    from nzstats.research.econometrics import design, readiness, run
    from nzstats.research.econometrics.data import load

    if not settings.db_path.exists():
        _emit("cannot run: there is no database")
        return 3
    conn = sqlite3.connect(f"{settings.db_path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        data = load(conn, utc_now())
        if not any(data.newest(k) for k in design.TARGETS.values()):
            _emit("cannot run: no official figures are stored yet")
            return 3
        if args.readiness:
            for r in readiness.audit(conn, data):
                size = "" if r.mean_revision is None else f" by {r.mean_revision:.3g} on average"
                _emit(f"{r.key}: {r.frequency}, {r.first} to {r.last}, {r.observations} figures, {r.missing} missing,"
                      f" out after {r.lag} days, {r.copies} copies, {r.revised} revised{size}")  # fmt: skip
            for target, (real, every) in readiness.real_time_origins(data).items():
                _emit(
                    f"{target}: at {real} of {every} backtest origins every figure had already been copied; the backtest reads the newest figures"
                )
    except sqlite3.OperationalError as exc:
        log.warning("econometrics could not read the database: %s", exc)
        _emit("cannot run: the database is older than this command; start the dashboard once to update it")  # fmt: skip
        return 3
    finally:
        conn.close()
    cells = run.evaluate_all(data, args.target or tuple(design.TARGETS), holdout=args.holdout)
    _emit(f"design {design.DESIGN_VERSION}, figures {data.fingerprint[:12]}, holdout: {'included' if args.holdout else 'not run'}")  # fmt: skip
    if not cells:
        _emit("no target has enough past results to judge a model by")

    def ratio(value: float | None) -> str:
        """Too few quarters, or a reference without error, leave no ratio. Zero is a ratio."""
        return "n/a" if value is None else f"{value:.2f}"

    for (target, horizon), cell in cells.items():
        _emit(f"{target} {horizon}: reference {cell.reference}, shown {cell.headline}")
        for name, m in cell.models.items():
            if "incomplete" in m.reasons:
                _emit(f"  {name}: {m.status}, incomplete")
                continue
            d, h = m.development, m.holdout
            seen = "fewer than 8 development forecasts" if d is None else (
                f"RMSE {d.rmse:.3f} (ratio {ratio(m.ratio)}, {ratio(m.calm_ratio)} without exceptional quarters, n {d.n})")  # fmt: skip
            held = f", holdout {h.rmse:.3f} (ratio {ratio(m.holdout_ratio)}, n {h.n})" if h else ""
            _emit(f"  {name}: {m.status}, {seen}{held}")
    if args.json:
        body = {"design": design.DESIGN_VERSION, "fingerprint": data.fingerprint, "cells": run.to_payload(cells)}  # fmt: skip
        Path(args.json).write_text(json.dumps(body, indent=1, allow_nan=False))
    return 0


def _policy_command(name: str):
    """A Phase 4W handler, imported only when its command runs: `serve`, the scheduler and the API never load it."""

    def handler(args, settings, registry):
        from nzstats.research import policy_cli

        return getattr(policy_cli, name)(args, settings, registry)

    return handler


_SUMMARY_COMMANDS = {"run-policy": _policy_command("run_policy"), "policy-init": _policy_command("policy_init"),
                     "policy-audit": _policy_command("policy_audit"), "policy-revoke": _policy_command("policy_revoke"),
                     "cpi-reconcile": _cpi_reconcile, "purge": _purge, "orphans": _orphans, "summarise": _summarise, "import": _import, "health": _health, "bank-status": _bank_status, "tables": _tables, "cpi-vintages": _cpi_vintages, "summaries": _list, "summary": _show,
                     "approve": _review, "reject": _review, "publish": _publication,
                     "withdraw": _publication, "readiness": _readiness,
                     "quality": _quality, "evaluate": _evaluate, "check-gold": _check_gold, "gold-worksheet": _gold_worksheet, "owner-review-package": _owner_review_package, "score-gold": _score_gold, "diagnose": _diagnose, "insights": _insights, "econometrics": _econometrics, "inflation": _inflation, "track-record": _track_record}  # fmt: skip
