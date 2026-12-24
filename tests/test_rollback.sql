-- Owner: Bereket. Run after test_concurrency_setup.sql.
-- Writes a case, forces a failure, and shows the write is rolled back.
BEGIN;

-- these writes work
INSERT INTO price_observation
    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price, is_test)
VALUES ('2025-04-15', 999999, 999999, '100 KG', 'actual', 'Retail', 'ETB', 5100, true);

INSERT INTO review_case (observation_id, open_reason)
SELECT observation_id, 'Rollback test' FROM price_observation
WHERE market_id = 999999 AND obs_date = '2025-04-15';

-- expect 1: the write is visible inside the transaction
SELECT count(*) AS cases_before_failure FROM review_case WHERE open_reason = 'Rollback test';

-- this fails on purpose: 'Delete' is not an allowed decision
UPDATE review_case
SET status = 'resolved', decision = 'Delete', resolution_reason = 'Force a failure'
WHERE open_reason = 'Rollback test';

ROLLBACK;

-- expect 0 and 0: nothing was saved
SELECT count(*) AS saved_cases FROM review_case WHERE open_reason = 'Rollback test';
SELECT count(*) AS saved_observations FROM price_observation
WHERE market_id = 999999 AND obs_date = '2025-04-15';
