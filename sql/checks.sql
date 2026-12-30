-- Purpose: Evaluate five controls for one explicitly selected snapshot.
-- Bind :report_date (ISO date) and :cycle (MORNING or EVENING).
-- All dates and job timestamps are UTC in this fictional example.
WITH required_feeds(feed) AS (VALUES ('ALPHA'), ('BETA')),
required_jobs(job_name) AS (VALUES ('LOAD_EVENTS'), ('REFRESH_REPORTING')),
snapshot AS (
    SELECT * FROM events WHERE snapshot_date = :report_date AND cycle = :cycle
),
feed_stats AS (
    SELECT f.feed, COUNT(s.event_id) AS actual_rows, MAX(s.event_date) AS latest_date
    FROM required_feeds f LEFT JOIN snapshot s ON f.feed = s.feed
    GROUP BY f.feed
),
freshness AS (
    SELECT feed || ': expected latest ' || DATE(:report_date, '-1 day') ||
           '; actual ' || COALESCE(latest_date, 'NO DATA') AS evidence
    FROM feed_stats
    WHERE latest_date IS NULL OR latest_date <> DATE(:report_date, '-1 day')
),
duplicates AS (
    SELECT feed || '/' || event_id || ': ' || COUNT(*) || ' rows' AS evidence
    FROM snapshot GROUP BY feed, event_id HAVING COUNT(*) > 1
    UNION ALL
    SELECT 'No input rows to evaluate' WHERE NOT EXISTS (SELECT 1 FROM snapshot)
),
reconciliation AS (
    SELECT f.feed || ': expected ' || COALESCE(CAST(c.expected_rows AS TEXT), 'MISSING CONTROL') ||
           '; actual ' || f.actual_rows AS evidence
    FROM feed_stats f LEFT JOIN feed_controls c
      ON f.feed = c.feed AND c.snapshot_date = :report_date AND c.cycle = :cycle
    WHERE c.expected_rows IS NULL OR c.expected_rows <> f.actual_rows
    UNION ALL
    SELECT DISTINCT 'Unexpected feed: ' || s.feed FROM snapshot s
    WHERE NOT EXISTS (SELECT 1 FROM required_feeds f WHERE f.feed = s.feed)
    UNION ALL
    SELECT 'Unexpected control: ' || c.feed FROM feed_controls c
    WHERE c.snapshot_date = :report_date AND c.cycle = :cycle
      AND NOT EXISTS (SELECT 1 FROM required_feeds f WHERE f.feed = c.feed)
),
job_health AS (
    SELECT r.job_name || ': current=' || COALESCE(j.current_state, 'MISSING') ||
           '; last=' || COALESCE(j.last_run_status, 'MISSING') ||
           '; completed=' || COALESCE(j.last_completed_at, 'MISSING') AS evidence
    FROM required_jobs r LEFT JOIN jobs j
      ON r.job_name = j.job_name AND j.snapshot_date = :report_date AND j.cycle = :cycle
    WHERE j.job_name IS NULL OR j.current_state IS NULL
       OR j.current_state NOT IN ('IDLE','RUNNING')
       OR j.last_run_status IS NULL OR j.last_run_status <> 'SUCCEEDED'
       OR j.last_completed_at IS NULL OR SUBSTR(j.last_completed_at, 1, 10) <> :report_date
),
field_quality AS (
    SELECT feed || '/' || event_id || ': ' ||
           CASE WHEN driver_key IS NULL OR TRIM(driver_key) = '' THEN 'missing driver; ' ELSE '' END ||
           CASE WHEN duration_minutes IS NULL OR duration_minutes < 0 THEN 'invalid duration; ' ELSE '' END ||
           CASE WHEN event_date >= :report_date THEN 'event date on/after report date; ' ELSE '' END AS evidence
    FROM snapshot
    WHERE driver_key IS NULL OR TRIM(driver_key) = ''
       OR duration_minutes IS NULL OR duration_minutes < 0 OR event_date >= :report_date
    UNION ALL
    SELECT 'No input rows to evaluate' WHERE NOT EXISTS (SELECT 1 FROM snapshot)
),
checks AS (
    SELECT 1 AS check_order, 'FEED_FRESHNESS' AS check_id, 'Feed freshness' AS title,
           'Each required feed has data through the previous UTC day.' AS rule,
           (SELECT COUNT(*) FROM freshness) AS issue_count,
           (SELECT GROUP_CONCAT(evidence, ' | ') FROM (SELECT evidence FROM freshness ORDER BY evidence)) AS evidence
    UNION ALL
    SELECT 2, 'DUPLICATE_KEYS', 'Duplicate event keys', 'Each feed and event key appears once in the snapshot.',
           (SELECT COUNT(*) FROM duplicates),
           (SELECT GROUP_CONCAT(evidence, ' | ') FROM (SELECT evidence FROM duplicates ORDER BY evidence))
    UNION ALL
    SELECT 3, 'ROW_RECONCILIATION', 'Row count reconciliation', 'Raw rows match independent feed control totals; no unexpected feeds.',
           (SELECT COUNT(*) FROM reconciliation),
           (SELECT GROUP_CONCAT(evidence, ' | ') FROM (SELECT evidence FROM reconciliation ORDER BY evidence))
    UNION ALL
    SELECT 4, 'JOB_HEALTH', 'Scheduled job health', 'Required jobs are idle or running, with a successful completion on the report date.',
           (SELECT COUNT(*) FROM job_health),
           (SELECT GROUP_CONCAT(evidence, ' | ') FROM (SELECT evidence FROM job_health ORDER BY evidence))
    UNION ALL
    SELECT 5, 'FIELD_QUALITY', 'Required field quality', 'Driver key and non-negative duration exist; event date precedes report date.',
           (SELECT COUNT(*) FROM field_quality),
           (SELECT GROUP_CONCAT(evidence, ' | ') FROM (SELECT evidence FROM field_quality ORDER BY evidence))
)
SELECT check_id, title, rule, issue_count,
       CASE WHEN issue_count = 0 THEN 'VERIFY' ELSE 'DISCREPANCY' END AS status,
       COALESCE(evidence, 'No exceptions detected.') AS evidence
FROM checks ORDER BY check_order;
