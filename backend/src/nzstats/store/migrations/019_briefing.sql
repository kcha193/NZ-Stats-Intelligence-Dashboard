-- Phase 5A: economic briefings, the snapshot each was written from, and checked AI readings. Additive only.
-- A briefing never changes. Its text and snapshot are emptied, and its readings deleted, only when a document it drew on is
-- purged; the row stays as a tombstone. `research_briefing_check` is one row: the last time anything was compared.
-- Rollback: scripts/rollback/019_briefing_down.sql.
CREATE TABLE research_briefing (
  id INTEGER PRIMARY KEY,
  snapshot_sha256 TEXT NOT NULL CHECK (length(snapshot_sha256) = 64),
  template_version TEXT NOT NULL CHECK (length(trim(template_version)) > 0),
  as_of TEXT NOT NULL,
  created_at TEXT NOT NULL,
  previous_id INTEGER REFERENCES research_briefing (id),
  snapshot TEXT,                            -- JSON: every fact, its figures and its provenance; NULL once purged
  content TEXT,                             -- JSON: the checked sentences; NULL once purged
  facts INTEGER NOT NULL CHECK (facts >= 0),
  unreconciled INTEGER NOT NULL CHECK (unreconciled >= 0),  -- facts left out: the database did not confirm them
  rejected TEXT NOT NULL                    -- JSON: fixed code -> sentences left out
);
CREATE TABLE research_briefing_source (
  briefing_id INTEGER NOT NULL REFERENCES research_briefing (id),
  version_id INTEGER NOT NULL REFERENCES research_document_version (id),
  PRIMARY KEY (briefing_id, version_id)
);
CREATE TABLE research_briefing_check (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  checked_at TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN ('stored', 'unchanged', 'failed')),
  confirmed_at TEXT                         -- the last check that did not fail
);
CREATE TABLE research_briefing_reading_run (
  id INTEGER PRIMARY KEY,
  briefing_id INTEGER NOT NULL REFERENCES research_briefing (id),
  input_sha256 TEXT NOT NULL CHECK (length(input_sha256) = 64),
  status TEXT NOT NULL CHECK (status IN ('stored', 'analyst_failed', 'verifier_failed')),
  model TEXT NOT NULL,
  verifier_model TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  checker_version TEXT NOT NULL,
  created_at TEXT NOT NULL,
  seconds REAL NOT NULL CHECK (seconds >= 0),
  error TEXT                                -- a fixed error class, never a message
);
CREATE TABLE research_briefing_reading (
  id INTEGER PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES research_briefing_reading_run (id),
  ordinal INTEGER NOT NULL,
  fact_ids TEXT NOT NULL,                   -- JSON list
  reading TEXT NOT NULL,
  codes TEXT NOT NULL,                      -- JSON list of fixed codes: empty when accepted. A refused reading is never shown
  UNIQUE (run_id, ordinal)
);
CREATE INDEX research_briefing_reading_run_briefing ON research_briefing_reading_run (briefing_id);

CREATE TRIGGER research_briefing_immutable BEFORE UPDATE ON research_briefing
WHEN NOT (
  NEW.snapshot IS NULL AND NEW.content IS NULL AND NEW.id = OLD.id AND NEW.snapshot_sha256 = OLD.snapshot_sha256
  AND NEW.template_version = OLD.template_version AND NEW.as_of = OLD.as_of AND NEW.created_at = OLD.created_at
  AND NEW.previous_id IS OLD.previous_id AND NEW.facts = OLD.facts AND NEW.unreconciled = OLD.unreconciled
  AND NEW.rejected = OLD.rejected AND EXISTS (
    SELECT 1 FROM research_briefing_source s JOIN research_document_version v ON v.id = s.version_id
    WHERE s.briefing_id = OLD.id AND v.purged_at IS NOT NULL))
BEGIN SELECT RAISE(ABORT, 'research_briefing is immutable'); END;
CREATE TRIGGER research_briefing_no_delete BEFORE DELETE ON research_briefing
BEGIN SELECT RAISE(ABORT, 'research_briefing is immutable'); END;
CREATE TRIGGER research_briefing_source_immutable BEFORE UPDATE ON research_briefing_source
BEGIN SELECT RAISE(ABORT, 'research_briefing_source is immutable'); END;
CREATE TRIGGER research_briefing_source_no_delete BEFORE DELETE ON research_briefing_source
BEGIN SELECT RAISE(ABORT, 'research_briefing_source is immutable'); END;
CREATE TRIGGER research_briefing_source_not_purged BEFORE INSERT ON research_briefing_source
WHEN (SELECT purged_at FROM research_document_version WHERE id = NEW.version_id) IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'a purged version cannot support a briefing'); END;
CREATE TRIGGER research_briefing_reading_run_immutable BEFORE UPDATE ON research_briefing_reading_run
BEGIN SELECT RAISE(ABORT, 'research_briefing_reading_run is immutable'); END;
CREATE TRIGGER research_briefing_reading_run_no_delete BEFORE DELETE ON research_briefing_reading_run
BEGIN SELECT RAISE(ABORT, 'research_briefing_reading_run is immutable'); END;
CREATE TRIGGER research_briefing_reading_run_not_purged BEFORE INSERT ON research_briefing_reading_run
WHEN (SELECT snapshot FROM research_briefing WHERE id = NEW.briefing_id) IS NULL
BEGIN SELECT RAISE(ABORT, 'a purged briefing cannot be read'); END;
CREATE TRIGGER research_briefing_reading_immutable BEFORE UPDATE ON research_briefing_reading
BEGIN SELECT RAISE(ABORT, 'research_briefing_reading is immutable'); END;
CREATE TRIGGER research_briefing_reading_no_delete BEFORE DELETE ON research_briefing_reading
WHEN NOT EXISTS (
  SELECT 1 FROM research_briefing_reading_run r JOIN research_briefing_source s ON s.briefing_id = r.briefing_id
  JOIN research_document_version v ON v.id = s.version_id WHERE r.id = OLD.run_id AND v.purged_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'research_briefing_reading is immutable'); END;
