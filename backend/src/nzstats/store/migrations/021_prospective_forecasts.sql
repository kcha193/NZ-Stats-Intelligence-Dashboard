-- Phase 5C: an archive of forecasts made before their results, with everything needed to judge them later. Additive only.
-- Official figures only, so nothing here depends on an institution's document. A row never changes: new figures make a new
-- state, and results are read from the stored releases, never written here. Rollback: scripts/rollback/021_prospective_forecasts_down.sql.
CREATE TABLE research_prospective_state (
  id INTEGER PRIMARY KEY,
  fingerprint TEXT NOT NULL CHECK (length(fingerprint) = 64),  -- of every figure read and when each was published
  design_version TEXT NOT NULL CHECK (length(trim(design_version)) > 0),
  code_version TEXT NOT NULL CHECK (length(trim(code_version)) > 0),
  created_at TEXT NOT NULL,
  cutoff TEXT NOT NULL,                     -- when the newest release read was published
  econ_run_id INTEGER NOT NULL REFERENCES research_econ_run (id),
  inputs TEXT NOT NULL,                     -- JSON: series, stored copy, its release and last period
  seconds REAL NOT NULL CHECK (seconds >= 0),
  payload TEXT NOT NULL,                    -- JSON: exploratory results, calibration, readiness of vintages
  UNIQUE (fingerprint, design_version, code_version)
);
CREATE TABLE research_prospective_forecast (
  id INTEGER PRIMARY KEY,
  state_id INTEGER NOT NULL REFERENCES research_prospective_state (id),
  created_at TEXT NOT NULL,
  target TEXT NOT NULL CHECK (target IN ('gdp', 'cpi', 'unemployment')),
  quarter TEXT NOT NULL CHECK (quarter GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),
  horizon TEXT NOT NULL CHECK (horizon IN ('h0', 'h1', 'h2', 'h3', 'h4')),
  model TEXT NOT NULL,
  model_version TEXT NOT NULL CHECK (length(trim(model_version)) > 0),
  shown INTEGER NOT NULL CHECK (shown IN (0, 1)),
  value REAL NOT NULL,
  annual REAL,                              -- CPI only: the annual change this forecast implies
  family TEXT,                              -- of the range shown; NULL where no range may be shown
  quantiles TEXT NOT NULL,                  -- JSON: by family
  detail TEXT NOT NULL,                     -- JSON: number of past errors, levels shown, parts, events
  counts INTEGER NOT NULL CHECK (counts IN (0, 1)),  -- may be judged as a forecast made in advance
  reason TEXT CHECK (reason IN ('already_published', 'inputs_differ')),
  CHECK ((counts = 1) = (reason IS NULL)),
  UNIQUE (state_id, target, quarter, model)
);
CREATE INDEX research_prospective_forecast_target ON research_prospective_forecast (target, quarter);
CREATE TABLE research_prospective_check (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  checked_at TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN ('stored', 'unchanged', 'no_data', 'failed'))
);

CREATE TRIGGER research_prospective_state_immutable BEFORE UPDATE ON research_prospective_state
BEGIN SELECT RAISE(ABORT, 'research_prospective_state is immutable'); END;
CREATE TRIGGER research_prospective_state_no_delete BEFORE DELETE ON research_prospective_state
BEGIN SELECT RAISE(ABORT, 'research_prospective_state is immutable'); END;
CREATE TRIGGER research_prospective_forecast_immutable BEFORE UPDATE ON research_prospective_forecast
BEGIN SELECT RAISE(ABORT, 'research_prospective_forecast is immutable'); END;
CREATE TRIGGER research_prospective_forecast_no_delete BEFORE DELETE ON research_prospective_forecast
BEGIN SELECT RAISE(ABORT, 'research_prospective_forecast is immutable'); END;
