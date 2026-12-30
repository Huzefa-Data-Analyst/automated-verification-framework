-- Persistent audit history is separate from the temporary input database.
CREATE TABLE IF NOT EXISTS verification_runs (
    run_id TEXT PRIMARY KEY,
    report_date TEXT NOT NULL,
    cycle TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('VERIFY','DISCREPANCY')),
    check_count INTEGER NOT NULL,
    passed_count INTEGER NOT NULL,
    failed_count INTEGER NOT NULL,
    report_file TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verification_results (
    run_id TEXT NOT NULL REFERENCES verification_runs(run_id),
    check_id TEXT NOT NULL,
    title TEXT NOT NULL,
    rule TEXT NOT NULL,
    issue_count INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('VERIFY','DISCREPANCY')),
    evidence TEXT NOT NULL,
    PRIMARY KEY(run_id, check_id)
);
CREATE INDEX IF NOT EXISTS ix_runs_date_cycle ON verification_runs(report_date, cycle);
