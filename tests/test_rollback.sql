-- Owner: Bereket. Run after test_concurrency_setup.sql.
BEGIN;

-- this write works
INSERT INTO review_case (observation_id, open_reason)
SELECT observation_id, 'Rollback test' FROM price_observation WHERE market_id = 999999;

-- this fails: 'Delete' is not an allowed decision
UPDATE review_case
SET status = 'resolved', decision = 'Delete', resolution_reason = 'Force a failure'
WHERE open_reason = 'Rollback test';

ROLLBACK;

-- expect 0
SELECT count(*) AS saved_cases FROM review_case WHERE open_reason = 'Rollback test';