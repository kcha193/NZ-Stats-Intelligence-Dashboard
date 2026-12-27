-- Removes the Phase 5A economic briefings and their AI readings (migration 019). Back up data/nzstats.db first and stop
-- the dashboard. Official figures and documents are untouched; the current briefing is written again on the next open, but
-- earlier ones are lost.
-- Run with: sqlite3 data/nzstats.db < scripts/rollback/019_briefing_down.sql
BEGIN IMMEDIATE;
DROP TABLE research_briefing_reading;
DROP TABLE research_briefing_reading_run;
DROP TABLE research_briefing_check;
DROP TABLE research_briefing_source;
DROP TABLE research_briefing;
DELETE FROM schema_version WHERE version = 19;
COMMIT;
