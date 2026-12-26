-- Phase 4AU: the Official Cash Rate from the Reserve Bank's own publications. A snapshot is what the Bank stated at one
-- time (every decision, and the average rate of each complete quarter); it is stored only when it differs from the
-- current one and is never changed, so a correction by the Bank stays visible beside what it replaced. `ocr_check` is
-- the one mutable row: which snapshot is current and when it was last confirmed.
CREATE TABLE ocr_snapshot (
  id INTEGER PRIMARY KEY,
  content_sha256 TEXT NOT NULL UNIQUE,      -- over the decisions and quarter averages
  created_at TEXT NOT NULL,
  series_id TEXT NOT NULL,                  -- the Bank's identifier of the rate series read
  rates_published_on TEXT NOT NULL,         -- the date the Bank printed on the rate table
  corrected INTEGER NOT NULL CHECK (corrected >= 0),  -- earlier decisions this snapshot restates differently
  decisions_artifact_id INTEGER NOT NULL REFERENCES raw_artifact (id),
  rates_artifact_id INTEGER NOT NULL REFERENCES raw_artifact (id)
);
CREATE TABLE ocr_decision (
  snapshot_id INTEGER NOT NULL REFERENCES ocr_snapshot (id),
  announced_on TEXT NOT NULL,
  effective_on TEXT CHECK (effective_on IS NULL OR effective_on >= announced_on),  -- NULL: not evidenced by the rate table
  rate TEXT NOT NULL,                       -- percent per year, exact decimal text
  change_bp INTEGER,                        -- NULL for the first known decision
  statement_url TEXT,                       -- the Monetary Policy Statement published with it, if any
  PRIMARY KEY (snapshot_id, announced_on)
);
CREATE TABLE ocr_quarter (
  snapshot_id INTEGER NOT NULL REFERENCES ocr_snapshot (id),
  quarter TEXT NOT NULL,                    -- YYYY-MM, the quarter's last month
  average TEXT NOT NULL,                    -- mean of the rate over the Bank's published business days
  days INTEGER NOT NULL CHECK (days > 0),
  PRIMARY KEY (snapshot_id, quarter)
);
CREATE TABLE ocr_check (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  snapshot_id INTEGER REFERENCES ocr_snapshot (id),
  rates_through TEXT,                       -- the last business day the rate table covered
  last_attempt_at TEXT NOT NULL,
  last_success_at TEXT,
  error_class TEXT
);
CREATE TRIGGER ocr_snapshot_immutable BEFORE UPDATE ON ocr_snapshot
BEGIN SELECT RAISE(ABORT, 'ocr snapshots are immutable'); END;
CREATE TRIGGER ocr_snapshot_no_delete BEFORE DELETE ON ocr_snapshot
BEGIN SELECT RAISE(ABORT, 'ocr snapshots are immutable'); END;
CREATE TRIGGER ocr_decision_immutable BEFORE UPDATE ON ocr_decision
BEGIN SELECT RAISE(ABORT, 'ocr snapshots are immutable'); END;
CREATE TRIGGER ocr_decision_no_delete BEFORE DELETE ON ocr_decision
BEGIN SELECT RAISE(ABORT, 'ocr snapshots are immutable'); END;
CREATE TRIGGER ocr_quarter_immutable BEFORE UPDATE ON ocr_quarter
BEGIN SELECT RAISE(ABORT, 'ocr snapshots are immutable'); END;
CREATE TRIGGER ocr_quarter_no_delete BEFORE DELETE ON ocr_quarter
BEGIN SELECT RAISE(ABORT, 'ocr snapshots are immutable'); END;
