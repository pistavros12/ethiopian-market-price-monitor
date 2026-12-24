Concurrency test (Owner: Bereket)

Setup: tests/test_concurrency_setup.sql

1. Session A locked the case with SELECT ... FOR UPDATE.
2. Session B ran the same query and had to wait.
3. Session A resolved the case (Keep) and committed.
4. Session B then saw the case as resolved. Its update was rejected.

Result: one committed resolution and one "resolved" audit row.

Method: row lock (FOR UPDATE) at the default Read Committed level.
It makes the second reviewer wait and then read the new status.