-- Phase 5B: evaluations of the nowcasting models and every nowcast made. Additive only. Official figures only, so nothing
-- here depends on an institution's document. A row never changes: new data make a new run, and earlier nowcasts stay.
-- Rollback: scripts/rollback/020_econometrics_down.sql.
CREATE TABLE research_econ_run (
  id INTEGER PRIMARY KEY,
  fingerprint TEXT NOT NULL CHECK (length(fingerprint) = 64),  -- of the figures read and when each was published
  design_version TEXT NOT NULL CHECK (length(trim(design_version)) > 0),
  code_version TEXT NOT NULL CHECK (length(trim(code_version)) > 0),
  created_at TEXT NOT NULL,
  seconds REAL NOT NULL CHECK (seconds >= 0),
  payload TEXT NOT NULL,                    -- JSON: the evaluation, regimes, data audit and revision paths
  UNIQUE (fingerprint, design_version, code_version)
);
CREATE TABLE research_econ_nowcast (
  id INTEGER PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES research_econ_run (id),
  created_at TEXT NOT NULL,
  target TEXT NOT NULL CHECK (target IN ('gdp', 'cpi', 'unemployment')),
  quarter TEXT NOT NULL CHECK (quarter GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),
  horizon TEXT NOT NULL CHECK (horizon IN ('h0', 'h1', 'h2', 'h3', 'h4')),
  model TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('benchmark', 'experimental', 'candidate', 'proven')),
  headline INTEGER NOT NULL CHECK (headline IN (0, 1)),
  value REAL NOT NULL,
  half_width REAL CHECK (half_width > 0),   -- NULL where an interval may not be shown
  annual REAL,                              -- CPI only: the annual change this nowcast implies
  detail TEXT NOT NULL,                     -- JSON: base, contributions, rows, penalty, weights
  UNIQUE (run_id, target, quarter, model)
);
CREATE INDEX research_econ_nowcast_target ON research_econ_nowcast (target, quarter);
CREATE TABLE research_econ_check (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  checked_at TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN ('stored', 'unchanged', 'no_data', 'failed'))
);

CREATE TRIGGER research_econ_run_immutable BEFORE UPDATE ON research_econ_run
BEGIN SELECT RAISE(ABORT, 'research_econ_run is immutable'); END;
CREATE TRIGGER research_econ_run_no_delete BEFORE DELETE ON research_econ_run
BEGIN SELECT RAISE(ABORT, 'research_econ_run is immutable'); END;
CREATE TRIGGER research_econ_nowcast_immutable BEFORE UPDATE ON research_econ_nowcast
BEGIN SELECT RAISE(ABORT, 'research_econ_nowcast is immutable'); END;
CREATE TRIGGER research_econ_nowcast_no_delete BEFORE DELETE ON research_econ_nowcast
BEGIN SELECT RAISE(ABORT, 'research_econ_nowcast is immutable'); END;
