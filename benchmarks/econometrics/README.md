# Independent checks of the nowcasts (Phase 5B)

Own environment, never imported by `backend/`. Every script opens the database read-only and prints figures of Stats NZ only. Run them on a **copy**
that holds a finished run (open the dashboard on the copy, or build it with `EconometricsBuilder`).

```sh
cd benchmarks/econometrics
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -W ignore reproduce.py COPY.db                          # 25 s
PYTHONPATH=../../backend/src .venv/bin/python -W ignore estimators.py COPY.db gdp   # or cpi, unemployment, regimes; 1 to 2 min each
PYTHONPATH=../../backend/src .venv/bin/python -W ignore leakage.py COPY.db           # 30 s
.venv/bin/python -W ignore stationarity.py COPY.db
```

| Script | What it asks | Shares code with the package |
|---|---|---|
| `reproduce.py` | Does a second implementation, written from the design document, give the same forecasts, errors, tests, ensembles and range coverage? | Nothing |
| `estimators.py` | Do statsmodels and scikit-learn, put in place of the package's estimators, give the same backtest? Is each regime fit at the best peak? | Data and features |
| `leakage.py` | Does any forecast change when every figure not yet out is replaced by nonsense in the database? | Everything under test; the calendar is its own |
| `stationarity.py` | ADF and KPSS over the development years | Nothing |

Results of 28 December 2026 are in `docs/phase-5b-econometrics.md`. The run found one defect, a regime model stopped at a lower peak of its likelihood.
