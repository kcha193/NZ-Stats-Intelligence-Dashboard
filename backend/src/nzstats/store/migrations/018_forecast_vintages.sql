-- Phase 4AV: earlier forecast vintages printed inside a later document, and checked AI interpretations. Additive only.
-- A `read` is one reading of a document (content-free: fixed codes and hashes) and stays as a tombstone after a purge.
-- Its tracks are one measure's projection as published on one day: 'previous' when the document restates the one
-- before it, 'own' when a figure states a measure its main table does not. Exact decimal text; never changed.
-- An AI interpretation names the documents its facts came from, and is deleted when any of them is purged.
-- Rollback: scripts/rollback/018_forecast_vintages_down.sql.
CREATE TABLE research_vintage_read (
  id INTEGER PRIMARY KEY,
  version_id INTEGER NOT NULL REFERENCES research_document_version (id),
  reader_version TEXT NOT NULL CHECK (length(trim(reader_version)) > 0),
  inputs_sha256 TEXT NOT NULL CHECK (length(inputs_sha256) = 64),  -- the official figures and dates it was checked with
  decisions TEXT NOT NULL,                                         -- JSON: measure/role -> 'accepted' or a fixed code
  read_at TEXT NOT NULL,
  UNIQUE (version_id, reader_version, inputs_sha256)
);
CREATE TABLE research_vintage_track (
  id INTEGER PRIMARY KEY,
  read_id INTEGER NOT NULL REFERENCES research_vintage_read (id),
  measure TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('own', 'previous')),
  published_on TEXT NOT NULL,               -- the day this projection was first published
  evidence TEXT NOT NULL,
  UNIQUE (read_id, measure, role)
);
CREATE TABLE research_vintage_point (
  track_id INTEGER NOT NULL REFERENCES research_vintage_track (id),
  quarter TEXT NOT NULL,                    -- YYYY-MM, the quarter's last month
  value TEXT NOT NULL,
  cell TEXT NOT NULL,                       -- sheet!A1
  PRIMARY KEY (track_id, quarter)
);
CREATE TABLE research_insight_run (
  id INTEGER PRIMARY KEY,
  facts_sha256 TEXT NOT NULL CHECK (length(facts_sha256) = 64),
  model TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  checker_version TEXT NOT NULL,
  created_at TEXT NOT NULL,
  accepted INTEGER NOT NULL CHECK (accepted >= 0),
  rejected TEXT NOT NULL                    -- JSON: fixed code -> count
);
CREATE TABLE research_insight_source (
  run_id INTEGER NOT NULL REFERENCES research_insight_run (id),
  version_id INTEGER NOT NULL REFERENCES research_document_version (id),
  PRIMARY KEY (run_id, version_id)
);
CREATE TABLE research_insight (
  id INTEGER PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES research_insight_run (id),
  ordinal INTEGER NOT NULL,
  statement TEXT NOT NULL,                  -- the calculated facts it reads, word for word
  interpretation TEXT NOT NULL,             -- labelled as interpretation wherever it is shown
  fact_ids TEXT NOT NULL,                   -- JSON list
  UNIQUE (run_id, ordinal)
);

CREATE TRIGGER research_vintage_read_immutable BEFORE UPDATE ON research_vintage_read
BEGIN SELECT RAISE(ABORT, 'research_vintage_read is immutable'); END;
CREATE TRIGGER research_vintage_read_no_delete BEFORE DELETE ON research_vintage_read
BEGIN SELECT RAISE(ABORT, 'research_vintage_read is immutable'); END;
CREATE TRIGGER research_vintage_read_not_purged BEFORE INSERT ON research_vintage_read
WHEN (SELECT purged_at FROM research_document_version WHERE id = NEW.version_id) IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'the text of a purged version cannot have forecast vintages'); END;
CREATE TRIGGER research_vintage_track_immutable BEFORE UPDATE ON research_vintage_track
BEGIN SELECT RAISE(ABORT, 'research_vintage_track is immutable'); END;
CREATE TRIGGER research_vintage_track_no_delete BEFORE DELETE ON research_vintage_track
WHEN NOT EXISTS (
  SELECT 1 FROM research_vintage_read r JOIN research_document_version v ON v.id = r.version_id
  WHERE r.id = OLD.read_id AND v.purged_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'research_vintage_track is immutable'); END;
CREATE TRIGGER research_vintage_point_immutable BEFORE UPDATE ON research_vintage_point
BEGIN SELECT RAISE(ABORT, 'research_vintage_point is immutable'); END;
CREATE TRIGGER research_vintage_point_no_delete BEFORE DELETE ON research_vintage_point
WHEN NOT EXISTS (
  SELECT 1 FROM research_vintage_track t JOIN research_vintage_read r ON r.id = t.read_id
  JOIN research_document_version v ON v.id = r.version_id WHERE t.id = OLD.track_id AND v.purged_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'research_vintage_point is immutable'); END;

CREATE TRIGGER research_insight_run_immutable BEFORE UPDATE ON research_insight_run
BEGIN SELECT RAISE(ABORT, 'research_insight_run is immutable'); END;
CREATE TRIGGER research_insight_run_no_delete BEFORE DELETE ON research_insight_run
BEGIN SELECT RAISE(ABORT, 'research_insight_run is immutable'); END;
CREATE TRIGGER research_insight_source_immutable BEFORE UPDATE ON research_insight_source
BEGIN SELECT RAISE(ABORT, 'research_insight_source is immutable'); END;
CREATE TRIGGER research_insight_source_no_delete BEFORE DELETE ON research_insight_source
BEGIN SELECT RAISE(ABORT, 'research_insight_source is immutable'); END;
CREATE TRIGGER research_insight_source_not_purged BEFORE INSERT ON research_insight_source
WHEN (SELECT purged_at FROM research_document_version WHERE id = NEW.version_id) IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'a purged version cannot support an interpretation'); END;
CREATE TRIGGER research_insight_immutable BEFORE UPDATE ON research_insight
BEGIN SELECT RAISE(ABORT, 'research_insight is immutable'); END;
CREATE TRIGGER research_insight_no_delete BEFORE DELETE ON research_insight
WHEN NOT EXISTS (
  SELECT 1 FROM research_insight_source s JOIN research_document_version v ON v.id = s.version_id
  WHERE s.run_id = OLD.run_id AND v.purged_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'research_insight is immutable'); END;
