# Briefing benchmark (Phase 5A)

Diagnostic only: `backend/` never imports it. Record: `docs/phase-5a-economic-briefing.md`.

| File | What it is |
|---|---|
| `cases.py` | SYNTHETIC fact sets a model reads, and labelled sentences for the fixed check |
| `run.py` | `--checker` (no model), `--live` (a loopback model on the synthetic sets), `--real DIR` (the same on a stored briefing) |
| `audit.py` | Recalculates every number of the newest stored briefing with its own SQL. Prints ids and counts, never a figure |
| `results/` | One file for each run. Synthetic and real runs are never in one file |

```sh
backend/.venv/bin/python benchmarks/briefing/run.py --checker

llama-server -m ~/.lmstudio/models/lmstudio-community/Qwen3.5-9B-GGUF/Qwen3.5-9B-Q4_K_M.gguf \
  --host 127.0.0.1 --port 8080 -c 16384 -np 1 --no-webui --alias qwen3.5-9b
export NZSTATS_TABLE_LLM_BASE_URL=http://127.0.0.1:8080/v1 NZSTATS_TABLE_LLM_MODEL=qwen3.5-9b
backend/.venv/bin/python benchmarks/briefing/run.py --live --server-pid PID --out benchmarks/briefing/results/NAME.json

# Work on a COPY of the data directory: opening a database may migrate it.
backend/.venv/bin/python benchmarks/briefing/audit.py COPY
backend/.venv/bin/python benchmarks/briefing/run.py --real COPY
```

`--real` sends only what `analyst.permitted` allows, and stops if that ever includes an institution's fact, because it prints what the model wrote.

A set of labelled sentences measures the check once. After the check is changed for one of them, the set only guards against going back, and a
new measurement needs a new set.
