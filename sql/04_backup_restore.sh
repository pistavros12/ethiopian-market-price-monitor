#!/bin/bash
# Owner: Fenet. Back up, restore into a second database, compare.
# Connection settings come from PGHOST, PGUSER and ~/.pgpass, not from this file.
set -e

SRC=market_price_monitor
COPY=market_price_monitor_restore

pg_dump -Fc -f backup.dump "$SRC"
dropdb --if-exists "$COPY"
createdb "$COPY"
pg_restore --exit-on-error -d "$COPY" backup.dump

check() {
    psql -d "$1" -At -v ON_ERROR_STOP=1 <<'SQL'
SELECT 'market', COUNT(*) FROM market;
SELECT 'commodity', COUNT(*) FROM commodity;
SELECT 'price_observation', COUNT(*) FROM price_observation;
SELECT 'import_run', COUNT(*) FROM import_run;
SELECT 'import_reject', COUNT(*) FROM import_reject;
SELECT 'review_case', COUNT(*) FROM review_case;
SELECT 'review_audit', COUNT(*) FROM review_audit;
SELECT c.case_id, c.observation_id, c.status, c.decision,
       a.action, a.reviewer, a.changed_at
FROM review_case c
LEFT JOIN review_audit a ON a.case_id = c.case_id
ORDER BY c.case_id, a.audit_id;
SQL
}

check "$SRC" > before.txt
check "$COPY" > after.txt

if diff before.txt after.txt; then
    echo "PASS: restored database matches"
else
    echo "FAIL: databases are different"
    exit 1
fi
