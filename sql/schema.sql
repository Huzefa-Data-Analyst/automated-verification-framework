-- Input snapshots are fictional. Duplicate event keys are intentionally allowed
-- so verification can detect them rather than reject them at ingestion.
CREATE TABLE events (
    snapshot_date TEXT NOT NULL,
    cycle TEXT NOT NULL CHECK(cycle IN ('MORNING','EVENING')),
    feed TEXT NOT NULL,
    event_id TEXT NOT NULL,
    event_date TEXT NOT NULL,
    driver_key TEXT,
    duration_minutes INTEGER
);
CREATE TABLE feed_controls (
    snapshot_date TEXT NOT NULL,
    cycle TEXT NOT NULL CHECK(cycle IN ('MORNING','EVENING')),
    feed TEXT NOT NULL,
    expected_rows INTEGER NOT NULL CHECK(expected_rows >= 0),
    PRIMARY KEY(snapshot_date, cycle, feed)
);
CREATE TABLE jobs (
    snapshot_date TEXT NOT NULL,
    cycle TEXT NOT NULL CHECK(cycle IN ('MORNING','EVENING')),
    job_name TEXT NOT NULL,
    current_state TEXT,
    last_run_status TEXT,
    last_completed_at TEXT,
    PRIMARY KEY(snapshot_date, cycle, job_name)
);
CREATE INDEX ix_events_snapshot ON events(snapshot_date, cycle, feed, event_id);
