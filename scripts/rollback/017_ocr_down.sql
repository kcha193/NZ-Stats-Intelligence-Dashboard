-- Reverses 017_ocr.sql. The stored raw copies stay in raw_artifact. Run only on a stopped dashboard, after a backup.
BEGIN IMMEDIATE;
DROP TABLE ocr_check;
DROP TABLE ocr_quarter;
DROP TABLE ocr_decision;
DROP TABLE ocr_snapshot;
DELETE FROM schema_version WHERE version = 17;
COMMIT;
