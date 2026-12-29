-- Removes all research tables (migrations 004, 005 and, when present, 006 to 010, 014 to 016 and 018 to 020). Nothing outside research_* references
-- them, so the Stats NZ data, API and snapshot export are unaffected. Back up data/nzstats.db first: this deletes all
-- stored research commentary. Run with: sqlite3 data/nzstats.db < scripts/rollback/004_research_down.sql
BEGIN IMMEDIATE;
DROP TABLE IF EXISTS research_prospective_check;
DROP TABLE IF EXISTS research_prospective_forecast;
DROP TABLE IF EXISTS research_prospective_state;
DROP TABLE IF EXISTS research_econ_check;
DROP TABLE IF EXISTS research_econ_nowcast;
DROP TABLE IF EXISTS research_econ_run;
DROP TABLE IF EXISTS research_briefing_reading;
DROP TABLE IF EXISTS research_briefing_reading_run;
DROP TABLE IF EXISTS research_briefing_check;
DROP TABLE IF EXISTS research_briefing_source;
DROP TABLE IF EXISTS research_briefing;
DROP TABLE IF EXISTS research_insight;
DROP TABLE IF EXISTS research_insight_source;
DROP TABLE IF EXISTS research_insight_run;
DROP TABLE IF EXISTS research_vintage_point;
DROP TABLE IF EXISTS research_vintage_track;
DROP TABLE IF EXISTS research_vintage_read;
DROP TABLE IF EXISTS research_table_rejection;
DROP TABLE IF EXISTS research_table_forecast;
DROP TABLE IF EXISTS research_table_extraction;
DROP TABLE IF EXISTS research_policy_event;
DROP TABLE IF EXISTS research_manual_import;
DROP TABLE IF EXISTS research_llm_reservation;
DROP TABLE IF EXISTS research_purge_artifact;
DROP TABLE IF EXISTS research_purge;
DROP TABLE IF EXISTS research_summary_publication;
DROP TABLE IF EXISTS research_summary_review;
DROP TABLE IF EXISTS research_forecast_claim;
DROP TABLE IF EXISTS research_llm_usage;
DROP TABLE IF EXISTS research_summary;
DROP TABLE IF EXISTS research_llm_run;
UPDATE research_publication
   SET current_version_id = NULL, duplicate_of_id = NULL, duplicate_of_version_id = NULL;
DROP TABLE research_run_item;
DROP TABLE research_run;
DROP TABLE research_source_health;
DROP TABLE research_section;
DROP TABLE research_document_version;
DROP TABLE research_publication;
DROP TABLE research_institution;
DELETE FROM schema_version WHERE version IN (4, 5, 6, 7, 8, 9, 10, 14, 15, 16, 18, 19, 20, 21);
COMMIT;
