-- Owner: Fenet. Run once, as the database owner, after sql/schema.sql and sql/reports.sql.
-- Passwords are passed in from outside, never saved here:
--   psql -d market_price_monitor -v analyst_pw=... -v reviewer_pw=... -v importer_pw=... -f 01_roles.sql
\set ON_ERROR_STOP on

-- create only the roles that do not exist yet, so this file can be run again
SELECT format('CREATE ROLE %I NOLOGIN', r)
FROM unnest(ARRAY['analyst_role','reviewer_role','importer_role']) AS r
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) \gexec

SELECT format('CREATE ROLE %I LOGIN PASSWORD %L IN ROLE %I', u, pw, r)
FROM (VALUES ('analyst_user',  :'analyst_pw',  'analyst_role'),
             ('reviewer_user', :'reviewer_pw', 'reviewer_role'),
             ('importer_user', :'importer_pw', 'importer_role')) AS v(u, pw, r)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = u) \gexec

GRANT USAGE ON SCHEMA public TO analyst_role, reviewer_role, importer_role;

-- analyst: read only
GRANT SELECT ON market, commodity, price_observation, review_case, review_audit
    TO analyst_role;

-- reviewer: read, open cases, resolve cases
GRANT SELECT ON market, commodity, price_observation, review_case, review_audit
    TO reviewer_role;
GRANT INSERT (observation_id, priority, open_reason) ON review_case TO reviewer_role;
GRANT UPDATE (status, decision, resolution_reason, resolved_by, resolved_at)
    ON review_case TO reviewer_role;
GRANT USAGE ON SEQUENCE review_case_case_id_seq TO reviewer_role;

-- the report view from sql/reports.sql (run that file first)
GRANT SELECT ON v_monthly_price TO analyst_role, reviewer_role;

-- importer: load data, no access to reviews
GRANT SELECT, INSERT, UPDATE ON market, commodity, price_observation,
    import_run, import_reject TO importer_role;
GRANT USAGE ON SEQUENCE import_run_import_run_id_seq,
    import_reject_reject_id_seq, price_observation_observation_id_seq
    TO importer_role;
