# Series-identification benchmark (Phase 4AS Task 8, Phase 4AT acceptance)

Diagnostic only. Production code (`backend/`) never imports this script. It runs the synthetic acceptance corpus in
`backend/tests/research/llm_golden.py` (16 invented workbooks with known answers) through the autonomous pipeline
(`xlsx-anz-5-llm`) and scores every emitted figure against the source cells. It never opens a database, a stored
document or a real workbook, so a real model here reads only invented text. Record: `docs/phase-4as-autonomous-llm-extraction.md`.

```sh
# Scripted adversaries (no model needed): the matrix that `test_xlsx_llm_acceptance.py` asserts.
backend/.venv/bin/python benchmarks/llm_series/run.py --scripted

# A real model on a loopback server (llama.cpp shown; bind it to 127.0.0.1 only).
llama-server -m ~/.lmstudio/models/lmstudio-community/Qwen3.5-9B-GGUF/Qwen3.5-9B-Q4_K_M.gguf \
  --host 127.0.0.1 --port 8080 -c 40960 -np 1 --no-webui --alias qwen3.5-9b &
NZSTATS_TABLE_LLM_BASE_URL=http://127.0.0.1:8080/v1 NZSTATS_TABLE_LLM_MODEL=qwen3.5-9b \
  backend/.venv/bin/python benchmarks/llm_series/run.py --live --repeat 2 --server-pid $! \
  --out benchmarks/llm_series/results/$(date +%F)-qwen3.5-9b.json
```

Metrics: false acceptance rate (accepted series not in the gold set), selection precision, supported coverage
(honest or live runs only), numerical fidelity (every figure is the printed value of a bold forecast cell, percent,
the publisher's), publication faults (a wrong vintage recorded as verified), reproducibility (scripted: identical
audit hash and figures on replay; live: identical decisions and series across `--repeat` runs), latency, structured
output validity and the server's peak RSS when `--server-pid` is given.

Phase 4AU ran two real models over the corpus (`results/2026-12-27-*.json`; findings in `docs/phase-4au-real-world-expansion.md`). With
`--repeat 1` the reproducibility count says nothing. `also_correct` in the corpus lists series a workbook prints plainly but the
scripted oracle does not pick: accepting one is right and is not counted as coverage. `approaches.py` measures the approaches that need no model.
