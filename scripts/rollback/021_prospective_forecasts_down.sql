-- Removes the Phase 5C archive of forecasts (migration 021). Back up data/nzstats.db first and stop the dashboard.
-- Official figures and the Phase 5B nowcasts are untouched. Forecasts of open quarters are made again on the next open, but
-- earlier ones are lost, and with them the only evidence that a model worked before a result was known.
-- Run with: sqlite3 data/nzstats.db < scripts/rollback/021_prospective_forecasts_down.sql
BEGIN IMMEDIATE;
DROP TABLE research_prospective_check;
DROP TABLE research_prospective_forecast;
DROP TABLE research_prospective_state;
DELETE FROM schema_version WHERE version = 21;
COMMIT;
