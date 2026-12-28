-- Removes the Phase 5B evaluations and nowcasts (migration 020). Back up data/nzstats.db first and stop the dashboard.
-- Official figures are untouched and the current evaluation is made again on the next open, but earlier nowcasts are lost,
-- and with them the only evidence that a model worked before a result was known.
-- Run with: sqlite3 data/nzstats.db < scripts/rollback/020_econometrics_down.sql
BEGIN IMMEDIATE;
DROP TABLE research_econ_check;
DROP TABLE research_econ_nowcast;
DROP TABLE research_econ_run;
DELETE FROM schema_version WHERE version = 20;
COMMIT;
