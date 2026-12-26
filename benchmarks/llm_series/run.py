"""Phase 4AS/4AT series-identification benchmark: the synthetic acceptance corpus through scripted or real models.

Synthetic workbooks only (`backend/tests/research/llm_golden.py`). This script never opens a stored document, a
database or a real workbook, so a real model here reads only invented text. Production code never imports it.

    # scripted adversaries (no model needed): the same matrix the acceptance tests assert
    backend/.venv/bin/python benchmarks/llm_series/run.py --scripted

    # a real model at the loopback endpoint (the same NZSTATS_TABLE_LLM_* settings `tables auto` uses)
    NZSTATS_TABLE_LLM_BASE_URL=http://127.0.0.1:8080/v1 NZSTATS_TABLE_LLM_MODEL=qwen3.5-9b \\
      backend/.venv/bin/python benchmarks/llm_series/run.py --live --repeat 2 --server-pid PID --out results/x.json

Prints counts, rates, codes and timings only.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "src"))

from nzstats.research.local_model import build_models, load_local_model_settings, probe_runtime  # noqa: E402
from tests.research.llm_golden import CASES, metrics, run_case, run_matrix  # noqa: E402


def _rss_kib(pid: int | None) -> int | None:
    if pid is None:
        return None
    out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return int(out.stdout.strip()) if out.stdout.strip().isdigit() else None


def _write(out: Path | None, report: dict) -> None:
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")


def _call(d) -> dict:
    return {"outcome": d.outcome, "seconds": d.seconds, "input_tokens": d.input_tokens, "output_tokens": d.output_tokens}


def live(repeat: int, server_pid: int | None, names: Sequence[str], save: Callable[[dict], None]) -> dict:
    """Runs the chosen cases, saving the report after each one, so a stopped run still leaves its evidence."""
    settings = load_local_model_settings(os.environ)
    if settings is None:
        raise SystemExit("no local model configured (NZSTATS_TABLE_LLM_BASE_URL and NZSTATS_TABLE_LLM_MODEL)")
    runtime = probe_runtime(settings)
    if runtime.state != "ready":
        raise SystemExit(f"local runtime: {runtime.state}")
    settings = replace(settings, context_tokens=runtime.context_tokens)
    chosen = [c for c in CASES if not names or c.name in names]
    scores, cases, calls, peak, report = [], [], [], 0, {}
    for case in chosen:
        runs, mine = [], []
        for _ in range(repeat):
            identifier, verifier = build_models(settings)
            s = run_case(case, "live", (identifier, verifier))
            assert s is not None
            runs.append(s)
            mine += [("identifier", d) for d in identifier.diagnostics] + [("verifier", d) for d in verifier.diagnostics]
            peak = max(peak, _rss_kib(server_pid) or 0)
        same = all((r.accepted_series, r.decisions) == (runs[0].accepted_series, runs[0].decisions) for r in runs)
        for r in runs:
            r.reproducible = same
        scores.extend(runs)
        calls += [d for _, d in mine]
        cases.append({
            "case": case.name, "covers": case.covers, "refusals": sorted({r.refusal for r in runs if r.refusal}),
            "decisions": runs[0].decisions, "true": len(runs[0].true_series), "truth": len(runs[0].truth_series),
            "false": sorted(map(list, runs[0].false_series)), "reproducible": same,
            "seconds": [round(r.seconds, 2) for r in runs], "calls": [{"role": k, **_call(d)} for k, d in mine],
        })  # fmt: skip
        m = metrics(scores)
        m["structured_output_invalid"] = sum(1 for s in scores if s.refusal == "model_output_invalid")
        m["refusals"] = dict(Counter(s.refusal for s in scores if s.refusal))
        busy = sum(d.seconds for d in calls if d.output_tokens)
        report = {
            "mode": "live", "identifier_model": settings.model, "verifier_model": settings.verifier_model,
            "structured": settings.structured, "thinking": settings.thinking, "context_tokens": runtime.context_tokens,
            "repeat": repeat, "complete": len(cases) == len(chosen), "cases_run": len(cases),
            "server_peak_rss_mib": round(peak / 1024) if peak else None, "calls": len(calls),
            "mean_call_seconds": round(sum(d.seconds for d in calls) / len(calls), 1),
            "output_tokens_per_second": round(sum(d.output_tokens or 0 for d in calls) / busy, 1) if busy else None,
            "inference_cost_usd": 0, "metrics": m, "cases": cases,
        }  # fmt: skip
        save(report)
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scripted", action="store_true")
    mode.add_argument("--live", action="store_true")
    ap.add_argument("--repeat", type=int, default=2)
    ap.add_argument("--server-pid", type=int)
    ap.add_argument("--cases", nargs="*", default=[], choices=[c.name for c in CASES], metavar="NAME")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    if args.scripted:
        scores = run_matrix()
        report = {"mode": "scripted", "metrics": metrics(scores),
                  "behaviours": dict(Counter(s.behaviour for s in scores))}  # fmt: skip
    else:
        report = live(max(1, args.repeat), args.server_pid, args.cases, lambda r: _write(args.out, r))
    print(json.dumps(report, indent=2, sort_keys=True))
    _write(args.out, report)


if __name__ == "__main__":
    main()
