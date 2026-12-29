# Independent checks of the inflation models and forecast ranges (Phase 5C)

Uses the environment of `../econometrics` and is never imported by `backend/`. Every script opens the database read-only and prints figures of
Stats NZ only. Run them on a **copy** that holds the monthly prices and a stored set of forecasts (open the dashboard on the copy).

```sh
cd benchmarks/inflation
export PYTHONPATH=../../backend/src; PY=../econometrics/.venv/bin/python
$PY dump.py COPY.db OUT.json && $PY -W ignore reproduce.py COPY.db OUT.json   # 1 min
$PY -W ignore bayesian.py COPY.db      # 30 s
$PY -W ignore leakage.py COPY.db       # 50 s
$PY revisions.py DATA_DIR              # a copy that holds several releases, with their raw files
```

| Script | What it asks | Shares code with the package |
|---|---|---|
| `second.py` | The models written again from the design document, by another route where there is one | Nothing |
| `dump.py` | What the package forecasts for every past quarter | Everything: it is the thing being tested |
| `reproduce.py` | Do both give the same forecasts, errors, tests, ranges, scores and choice of range? | Two functions under test (score and quantile of Student's t), checked by numerical integration |
| `bayesian.py` | Is the closed form right? Are the priors sensible? Do the models describe the data? Does the answer hang on the prior? | Nothing |
| `leakage.py` | Does any forecast or range change when every figure not yet out is replaced by nonsense? Which models does one damaged price series touch? | Everything under test; the calendar is its own |
| `revisions.py` | How much do prices and quarterly results change after their first publication? | Nothing |

Results of 29 December 2026 are in `docs/phase-5c-inflation-intelligence.md`, section 11. Not reproduced: `ridge_prices`, `comb_bench` by itself, and the event scores.
