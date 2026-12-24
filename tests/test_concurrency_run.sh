#!/bin/bash
# Owner: Bereket. Run after tests/test_concurrency_setup.sql (once per setup).
# Two sessions try to resolve the same case at the same time.
DB=${1:-mpm_cleantest}

# Session A: locks the case, waits 4 seconds, resolves it with Keep, commits
psql -d $DB -q <<SQL_A 2>&1 | sed 's/^/[A] /' &
BEGIN;
SELECT case_id, status FROM review_case WHERE open_reason = 'Concurrency test' FOR UPDATE;
SELECT pg_sleep(4);
UPDATE review_case SET status = 'resolved', decision = 'Keep', resolution_reason = 'Session A'
WHERE open_reason = 'Concurrency test';
COMMIT;
SQL_A

sleep 1

# Session B: starts while A holds the lock, so it must wait
psql -d $DB -q <<SQL_B 2>&1 | sed 's/^/[B] /'
BEGIN;
SELECT case_id, status FROM review_case WHERE open_reason = 'Concurrency test' FOR UPDATE;
UPDATE review_case SET status = 'resolved', decision = 'Follow up', resolution_reason = 'Session B'
WHERE open_reason = 'Concurrency test';
ROLLBACK;
SQL_B

wait

echo "--- final state: expect one resolution (Keep) and one 'resolved' audit row ---"
psql -d $DB -c "SELECT case_id, status, decision, resolution_reason FROM review_case WHERE open_reason = 'Concurrency test';"
psql -d $DB -c "SELECT action, old_status, new_status, decision FROM review_audit WHERE case_id = (SELECT case_id FROM review_case WHERE open_reason = 'Concurrency test') ORDER BY audit_id;"
