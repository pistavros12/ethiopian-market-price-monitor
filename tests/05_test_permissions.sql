-- Owner: Fenet. Each forbidden action must say PASS. Nothing is saved.
--   psql -d market_price_monitor -f 05_test_permissions.sql
\set ON_ERROR_STOP on
BEGIN;

CREATE FUNCTION pg_temp.must_fail(who text, command text) RETURNS text
LANGUAGE plpgsql AS $$
BEGIN
    EXECUTE format('SET LOCAL ROLE %I', who);
    EXECUTE command;
    RAISE EXCEPTION 'FAIL: % was allowed to run: %', who, command;
EXCEPTION WHEN insufficient_privilege THEN
    RETURN 'PASS: ' || who || ' blocked: ' || command;
END $$;

SELECT pg_temp.must_fail('analyst_role',
    'INSERT INTO review_case (observation_id, open_reason) VALUES (1, ''x'')');
SELECT pg_temp.must_fail('analyst_role',
    'UPDATE review_case SET status = ''resolved''');
SELECT pg_temp.must_fail('reviewer_role',
    'UPDATE price_observation SET price = 1');
SELECT pg_temp.must_fail('reviewer_role',
    'DELETE FROM price_observation');
SELECT pg_temp.must_fail('reviewer_role',
    'UPDATE review_audit SET reviewer = ''someone''');
SELECT pg_temp.must_fail('reviewer_role',
    'DELETE FROM review_audit');
SELECT pg_temp.must_fail('importer_role',
    'DELETE FROM review_case');
ROLLBACK;
