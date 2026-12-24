-- Owner: Bereket. Test data only. Run once.
BEGIN;
INSERT INTO market (market_id, market_name) VALUES (999999, 'TEST market');
INSERT INTO commodity (commodity_id, commodity_name) VALUES (999999, 'TEST commodity');
INSERT INTO price_observation
    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price, is_test)
VALUES ('2025-03-15', 999999, 999999, '100 KG', 'actual', 'Retail', 'ETB', 5000, true);
INSERT INTO review_case (observation_id, open_reason)
SELECT observation_id, 'Concurrency test' FROM price_observation WHERE market_id = 999999;
COMMIT;