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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "src"))

from nzstats.research.local_model import build_models, load_local_model_settings  # noqa: E402
from tests.research.llm_golden import CASES, metrics, run_case, run_matrix  # noqa: E402


def _rss_kib(pid: int | None) -> int | None:
    if pid is None:
        return None
    out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return int(out.stdout.strip()) if out.stdout.strip().isdigit() else None


def live(repeat: int, server_pid: int | None) -> dict:
    settings = load_local_model_settings(os.environ)
    if settings is None:
        raise SystemExit("no local model configured (NZSTATS_TABLE_LLM_BASE_URL and NZSTATS_TABLE_LLM_MODEL)")
    scores, cases, peak = [], [], 0
    for case in CASES:
        runs = []
        for _ in range(repeat):
            identifier, verifier = build_models(settings)
            s = run_case(case, "live", (identifier, verifier))
            assert s is not None
            runs.append(s)
            peak = max(peak, _rss_kib(server_pid) or 0)
        same = all((r.accepted_series, r.decisions) == (runs[0].accepted_series, runs[0].decisions) for r in runs)
        for r in runs:
            r.reproducible = same
        scores.extend(runs)
        cases.append({
            "case": case.name, "covers": case.covers, "refusals": sorted({r.refusal for r in runs if r.refusal}),
            "decisions": runs[0].decisions, "true": len(runs[0].true_series), "truth": len(runs[0].truth_series),
            "false": sorted(map(list, runs[0].false_series)), "reproducible": same,
            "seconds": [round(r.seconds, 2) for r in runs],
        })  # fmt: skip
    m = metrics(scores)
    m["structured_output_invalid"] = sum(1 for s in scores if s.refusal == "model_output_invalid")
    m["refusals"] = dict(Counter(s.refusal for s in scores if s.refusal))
    return {
        "mode": "live", "identifier_model": settings.model, "verifier_model": settings.verifier_model,
        "structured": settings.structured, "repeat": repeat, "server_peak_rss_mib": round(peak / 1024) if peak else None,
        "metrics": m, "cases": cases,
    }  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scripted", action="store_true")
    mode.add_argument("--live", action="store_true")
    ap.add_argument("--repeat", type=int, default=2)
    ap.add_argument("--server-pid", type=int)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    if args.scripted:
        scores = run_matrix()
        report = {"mode": "scripted", "metrics": metrics(scores),
                  "behaviours": dict(Counter(s.behaviour for s in scores))}  # fmt: skip
    else:
        report = live(max(1, args.repeat), args.server_pid)
    text = json.dumps(report, indent=2, sort_keys=True)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n")


if __name__ == "__main__":
    main()
