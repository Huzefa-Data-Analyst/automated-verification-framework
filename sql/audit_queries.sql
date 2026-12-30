-- Execute against output/audit.sqlite after running the verification CLI.
-- 1. Run history, including reruns of the same reporting cycle.
SELECT report_date, cycle, created_at_utc, status, passed_count, failed_count
FROM verification_runs ORDER BY created_at_utc DESC;

-- 2. Latest result for each date and cycle, then list exceptions only.
WITH latest AS (
    SELECT run_id, report_date, cycle,
           ROW_NUMBER() OVER (PARTITION BY report_date, cycle ORDER BY created_at_utc DESC, run_id DESC) AS rn
    FROM verification_runs
)
SELECT l.report_date, l.cycle, r.check_id, r.issue_count, r.evidence
FROM latest l JOIN verification_results r ON l.run_id = r.run_id
WHERE l.rn = 1 AND r.status = 'DISCREPANCY'
ORDER BY l.report_date DESC, l.cycle, r.check_id;
