-- Owner: Bereket. Test data only, removed by ROLLBACK at the end.
BEGIN;

INSERT INTO market (market_id, market_name) VALUES (999999, 'TEST market');
INSERT INTO commodity (commodity_id, commodity_name) VALUES (999999, 'TEST commodity');

INSERT INTO price_observation
    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price, is_test)
VALUES
    ('2025-03-15', 999999, 999999, '100 KG', 'actual', 'Retail', 'ETB', 5000, true);

-- open a case
INSERT INTO review_case (observation_id, open_reason)
SELECT observation_id, 'Test case'
FROM price_observation
WHERE market_id = 999999;

-- resolve it
UPDATE review_case
SET status = 'resolved', decision = 'Keep', resolution_reason = 'Price checked'
WHERE open_reason = 'Test case';

-- expect two rows: opened and resolved
SELECT action, old_status, new_status, decision, reviewer
FROM review_audit
ORDER BY audit_id;

-- expect an error: already resolved
UPDATE review_case
SET decision = 'Follow up'
WHERE open_reason = 'Test case';

ROLLBACK;