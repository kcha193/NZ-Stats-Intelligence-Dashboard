-- Removes the Phase 4AV forecast vintages and AI interpretations (migration 018). Back up data/nzstats.db first and stop
-- the dashboard. Documents, their own projections and official figures are untouched, and the vintages can be read again.
-- Run with: sqlite3 data/nzstats.db < scripts/rollback/018_forecast_vintages_down.sql
BEGIN IMMEDIATE;
DROP TABLE research_insight;
DROP TABLE research_insight_source;
DROP TABLE research_insight_run;
DROP TABLE research_vintage_point;
DROP TABLE research_vintage_track;
DROP TABLE research_vintage_read;
DELETE FROM schema_version WHERE version = 18;
COMMIT;
