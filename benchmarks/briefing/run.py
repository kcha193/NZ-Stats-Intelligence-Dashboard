"""Measures the briefing's AI readings (Phase 5A). Diagnostic only: production code never imports this.

--checker           the fixed checker against labelled sentences; no model
--live              a loopback model over the SYNTHETIC cases
--real DATA_DIR     a loopback model over the newest stored briefing in a COPY of the data directory: only the facts that
                    `analyst.permitted` allows, which today are official Stats NZ figures and nothing else

Synthetic and real results go to separate files. `--out` refuses to overwrite.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cases import CASES, FOURTH, GOLD, SECOND, THIRD

from nzstats.config import load_settings
from nzstats.research.briefing import analyst, store
from nzstats.research.briefing.builder import local_models, stated_now
from nzstats.research.briefing.facts import BriefFact
from nzstats.research.local_model import JsonModel
from nzstats.research.registry import load_registry
from nzstats.store.db import connect


class _Counted:
    """One model, counting its calls and the readings its first answer held."""

    def __init__(self, inner: JsonModel) -> None:
        self._inner, self.hosted, self.model = inner, inner.hosted, inner.model
        self.replies: list[str] = []

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        self.replies.append(self._inner.complete(system, user, schema))
        return self.replies[-1]


class _Memory:
    """The largest resident size of the model server, sampled each half second."""

    def __init__(self, pid: int | None) -> None:
        self.pid, self.peak, self._stop = pid, 0, threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)

    def _watch(self) -> None:
        while not self._stop.wait(0.5):
            out = subprocess.run(["ps", "-o", "rss=", "-p", str(self.pid)], capture_output=True, text=True, check=False)
            self.peak = max(self.peak, int(out.stdout.strip() or 0) // 1024)

    def __enter__(self) -> _Memory:
        if self.pid:
            self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()


def checker(labelled: Sequence[tuple[str, tuple[BriefFact, ...], bool]], names: Sequence[str]) -> dict[str, Any]:
    wrong = [(text, ok, analyst.check_reading(text, cited, names)) for text, cited, ok in labelled]
    return {
        "sentences": len(labelled), "may_be_shown": sum(ok for _, _, ok in labelled),
        "accepted_wrongly": [t for t, ok, codes in wrong if not ok and not codes],
        "refused_wrongly": [{"text": t, "codes": list(codes)} for t, ok, codes in wrong if ok and codes],
    }  # fmt: skip


def one(facts: Sequence[BriefFact], models: tuple[JsonModel, JsonModel], names: Sequence[str]) -> dict[str, Any]:
    writer, judge = _Counted(models[0]), _Counted(models[1])
    result = analyst.run(writer, judge, facts, names)
    by_id = {f.id: f for f in facts}
    try:
        first = json.loads(writer.replies[0])["readings"] if writer.replies else []
        first_codes = [list(analyst.check_reading(r["reading"], [by_id[x] for x in r["fact_ids"] if x in by_id], names)) for r in first]
    except (ValueError, KeyError, TypeError):
        first, first_codes = [], []
    return {
        "status": result.status, "error": result.error, "seconds": round(result.seconds, 1), "calls": len(writer.replies) + len(judge.replies),
        "first_answer": len(first), "first_answer_clean": sum(not c for c in first_codes),
        "accepted": [{"facts": list(r.fact_ids), "text": r.text} for r in result.readings if not r.codes],
        "refused": [{"codes": list(r.codes), "text": r.text} for r in result.readings if r.codes],
    }  # fmt: skip


def summary(rows: Sequence[dict[str, Any]], peak: int) -> dict[str, Any]:
    seconds = sorted(r["seconds"] for r in rows)
    accepted = [a["text"] for r in rows for a in r["accepted"]]
    return {
        "runs": len(rows), "failed_runs": sum(r["status"] != "stored" for r in rows), "calls": sum(r["calls"] for r in rows),
        "first_answers": sum(r["first_answer"] for r in rows), "first_answers_clean": sum(r["first_answer_clean"] for r in rows),
        "accepted": len(accepted), "accepted_distinct": len(set(accepted)), "runs_with_a_reading": sum(bool(r["accepted"]) for r in rows),
        "refusal_codes": dict(Counter(c for r in rows for x in r["refused"] for c in x["codes"]).most_common()),
        "seconds_median": seconds[len(seconds) // 2], "seconds_longest": seconds[-1], "server_peak_rss_mib": peak or None, "cost": 0,
    }  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--checker", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--real", type=Path)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--server-pid", type=int)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    registry = load_registry()
    names = analyst.names(registry)
    report: dict[str, Any] = {"prompt": analyst.PROMPT_VERSION, "checker_version": analyst.CHECKER_VERSION, "at": time.strftime("%F")}
    if args.checker:
        report["checker"] = checker((*GOLD, *SECOND, *THIRD, *FOURTH), names)
    if args.live or args.real:
        state, models = local_models()
        if models is None:
            print(f"no local model: {state}", file=sys.stderr)
            return 3
        if args.real:
            settings = load_settings({"NZSTATS_DATA_DIR": str(args.real)})
            conn = connect(settings.db_path)
            held = store.load(conn, registry, stated_now(conn, settings, registry))
            if held is None:
                print("no stored briefing", file=sys.stderr)
                return 3
            facts = analyst.permitted(held.snapshot.facts, registry)
            if any(f.institution is not None for f in facts):
                print("an institution's fact is permitted: do not print this run", file=sys.stderr)
                return 3
            cases, report["data"] = {"stored_briefing": facts}, "REAL official Stats NZ figures"
        else:
            cases, report["data"] = CASES, "SYNTHETIC"
        report["model"], report["verifier_model"] = models[0].model, models[1].model
        with _Memory(args.server_pid) as memory:
            rows = [{"case": name, "facts": len(facts)} | one(facts, models, names) for _ in range(args.repeat) for name, facts in cases.items()]
        report["summary"], report["rows"] = summary(rows, memory.peak), rows
    text = json.dumps(report, indent=1, ensure_ascii=False)
    if args.out:
        with args.out.open("x") as f:
            f.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
