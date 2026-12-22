-- tests/test_constraints.sql
-- Owner: Ribka
-- Each block should FAIL. A failure proves the constraint is doing its job.
-- Run with:  psql -d market_price_monitor -f tests/test_constraints.sql

-- set up two valid parent rows
INSERT INTO market (market_id, market_name, countryiso3, admin1, admin2)
VALUES (475, 'Kobo', 'ETH', 'Amhara', 'North Wollo');

INSERT INTO commodity (commodity_id, commodity_name, category)
VALUES (55, 'Teff (white)', 'cereals and tubers');

-- a valid observation, this one should succeed
INSERT INTO price_observation
    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price)
VALUES ('2025-01-15', 475, 55, '100 KG', 'actual', 'Retail', 'ETB', 9000.00);


\echo '--- TEST 1: negative price must be rejected ---'
INSERT INTO price_observation
    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price)
VALUES ('2025-02-15', 475, 55, '100 KG', 'actual', 'Retail', 'ETB', -5);


\echo '--- TEST 2: duplicate observation must be rejected ---'
INSERT INTO price_observation
    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price)
VALUES ('2025-01-15', 475, 55, '100 KG', 'actual', 'Retail', 'ETB', 9500.00);


\echo '--- TEST 3: unknown market must be rejected ---'
INSERT INTO price_observation
    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price)
VALUES ('2025-03-15', 99999, 55, '100 KG', 'actual', 'Retail', 'ETB', 9000.00);


\echo '--- TEST 4: a resolved case with no decision must be rejected ---'
INSERT INTO review_case (observation_id, status, open_reason)
SELECT observation_id, 'resolved', 'test'
FROM price_observation LIMIT 1;


\echo '--- TEST 5: bad priority value must be rejected ---'
INSERT INTO review_case (observation_id, priority, open_reason)
SELECT observation_id, 'urgent', 'test'
FROM price_observation LIMIT 1;


\echo '--- TEST 6: two open cases on the same observation must be rejected ---'
INSERT INTO review_case (observation_id, open_reason)
SELECT observation_id, 'first case' FROM price_observation LIMIT 1;

INSERT INTO review_case (observation_id, open_reason)
SELECT observation_id, 'second case' FROM price_observation LIMIT 1;


\echo '--- cleanup ---'
DELETE FROM review_case;
DELETE FROM price_observation;
DELETE FROM commodity WHERE commodity_id = 55;
DELETE FROM market    WHERE market_id = 475;
