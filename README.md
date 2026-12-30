# Automated Verification Framework

[![Python CI](https://github.com/Huzefa-Data-Analyst/automated-verification-framework/actions/workflows/python-ci.yml/badge.svg)](https://github.com/Huzefa-Data-Analyst/automated-verification-framework/actions/workflows/python-ci.yml)

**Python · SQL · Data Quality · Operational Monitoring · Test Automation**

A runnable portfolio project that converts recurring operational verification into a repeatable SQL-driven workflow: load a dated snapshot, evaluate control rules, generate a human-readable HTML report, and persist results for audit and trend analysis.

> Independently authored demonstration. All records, identifiers, control rules and reporting dates are fictional examples. No employer systems, production extracts, credentials, or proprietary SQL are included. SQLite is used to make the project reproducible without enterprise infrastructure.

## Overview

Manual verification of data feeds and scheduled processing can be repetitive and difficult to audit. This project demonstrates a small, portable framework that makes each check explicit, records why it passed or failed, and preserves the result of every completed run.

`VERIFY` means an automated rule passed; it does not represent manual approval or guarantee that an entire data pipeline is correct. `DISCREPANCY` means the rule found an issue or could not establish the expected condition.

## Architecture

```mermaid
flowchart TD
    A[Synthetic event CSV] --> D[Validated SQLite input snapshot]
    B[Independent control totals CSV] --> D
    C[Job status CSV] --> D
    D --> E[SQL verification rules]
    E --> F[Python report generator]
    E --> G[(SQLite audit history)]
    F --> H[Standalone HTML report]
    G --> I[Audit queries and exception monitoring]
    J[GitHub Actions] --> K[Unit tests and CLI smoke tests]
```

Inputs are loaded into an in-memory SQLite database for evaluation. The check query is read-only. Reports and audit history are written to a separate output directory, leaving CSVs unchanged.

## Quick start

Requires **Python 3.10+** (standard library only). Open PowerShell or a terminal in the repository root.

```bash
python -m unittest discover -s tests -v
python verify.py --date 2026-06-15 --cycle morning --strict
python verify.py --date 2026-06-15 --cycle evening
```

If `python` is not recognized on Windows, try `py` instead. Both cycles use explicitly dated fictional snapshots, not today's date.

The script prints a JSON summary containing the overall status, check counts, unique run ID and path to the HTML report. Open the generated HTML file in a browser. No web server is required.

| Demo snapshot | Total checks | Passed | Flagged | Overall status |
| --- | ---: | ---: | ---: | --- |
| Morning | 5 | 5 | 0 | VERIFY |
| Evening | 5 | 0 | 5 | DISCREPANCY |

The evening snapshot intentionally includes a stale feed, a duplicated business key, a count mismatch, an unsuccessful job and a missing required field. These are expected demo findings, not failing software tests.

**Example reports:** [Morning](examples/morning_report.html) · [Evening](examples/evening_report.html). GitHub may display HTML source rather than a rendered page; download/open the files locally or run the commands above. The committed examples use fixed illustrative run metadata. Runtime outputs are ignored by Git.

### CLI options and exit codes

```bash
python verify.py --date 2026-06-15 --cycle evening --strict
python verify.py --date 2026-06-15 --cycle morning --data-dir sample_data --output-dir output
```

| Option | Meaning |
| --- | --- |
| `--date` | Required snapshot date, YYYY-MM-DD |
| `--cycle` | Required MORNING or EVENING (case-insensitive) |
| `--data-dir` | CSV input directory; defaults to repository `sample_data/` |
| `--output-dir` | Report and audit directory; defaults to repository `output/` |
| `--strict` | Exit nonzero when any check finds a discrepancy |

Exit `0`: report and audit saved, with no failed checks in strict mode (report-only mode returns 0 even for discrepancies). Exit `1`: completed report contains discrepancies in strict mode. Exit `2`: invalid arguments, input/load/evaluation or output failure. Aborted runs do not count as successful verification; failure details go to stderr. This is a local demo, not a service with production incident tracking.

## Verification rules

Rules are implemented in [`sql/checks.sql`](sql/checks.sql), with bound `:report_date` and `:cycle` parameters. Expected feeds and jobs are explicitly listed in the SQL to catch missing required entities rather than only inspecting whatever data is present.

| Check ID | Verify condition | Issue count unit |
| --- | --- | --- |
| `FEED_FRESHNESS` | Each required feed's latest event date is the preceding UTC calendar day. | Required feeds failing the rule |
| `DUPLICATE_KEYS` | No repeated `(feed, event_id)` keys exist in the selected snapshot. | Duplicated key groups |
| `ROW_RECONCILIATION` | Counts of raw rows match independent controls for required feeds; no unexpected feeds or controls. | Failed comparisons / unexpected entities |
| `JOB_HEALTH` | Each required job exists, is IDLE or RUNNING, and has a successful last completion dated the report day. | Required jobs failing the rule |
| `FIELD_QUALITY` | Each event has a driver key, non-negative integer duration, and an event date before the report day. | Invalid event rows |

An empty snapshot also flags duplicate and field checks as unevaluable; those checks record one issue rather than falsely passing. Missing feed controls and missing jobs are discrepancies. A malformed CSV, invalid typed field, or duplicate control/job key aborts the run instead of producing a misleading report. Issue counts have different units and must not be added together as if they were distinct events.

The job rule intentionally accepts a RUNNING job if its last completed execution succeeded on the report date. It is a simplified snapshot-based policy: it does not enforce morning/evening clock cutoffs, completion-age SLAs, detect stuck jobs or independently validate whether a completion timestamp is earlier than the snapshot capture time.

## Data contract

All input files have a `snapshot_date` and `cycle` column. Each snapshot is independent: do not add morning and evening event rows together as if they were separate real trips. All dates and job timestamps use the demo's UTC convention.

| File | Grain | Other fields |
| --- | --- | --- |
| `events.csv` | Raw event row per snapshot | `feed`, `event_id`, `event_date`, `driver_key`, `duration_minutes` |
| `feed_controls.csv` | One expected count per feed per snapshot | `feed`, `expected_rows` |
| `jobs.csv` | One job per snapshot | `job_name`, `current_state`, `last_run_status`, `last_completed_at` (YYYY-MM-DDTHH:MM:SSZ) |

The demo expects feeds `ALPHA`, `BETA` and jobs `LOAD_EVENTS`, `REFRESH_REPORTING`. Expected counts are independently supplied, not computed from the event rows being tested. Event keys may repeat intentionally so they can be detected by a verification rule. Feed-control and job keys are unique by date, cycle and entity. Blank optional fields are read as SQL NULL.

## Expected evidence in the evening report

| Check | Example finding |
| --- | --- |
| Feed freshness | BETA latest data is June 13; expected June 14 |
| Duplicate event keys | ALPHA/A-001 appears twice |
| Row reconciliation | BETA expected 2 rows, actual 1 |
| Scheduled job health | REFRESH_REPORTING has a failed state and last run |
| Field quality | ALPHA/A-003 has a missing driver |

## Audit history and SQL usage

A completed run creates one uniquely named report and appends one row to `verification_runs` and five rows to `verification_results` in `output/audit.sqlite`. The two audit tables are written in one database transaction. Re-running a date/cycle retains its earlier history. Reports use unique run IDs to avoid overwriting one another. The HTML output and database commit are not a single atomic operation; interruption could leave an orphan report. Runtime failures are surfaced through the CLI rather than logged as completed runs.

Open `output/audit.sqlite` with a SQLite client or use Python's built-in `sqlite3` module. For example:

```python
import sqlite3
from contextlib import closing

with closing(sqlite3.connect('output/audit.sqlite')) as conn:
    for row in conn.execute('''
        SELECT report_date, cycle, status, passed_count, failed_count
        FROM verification_runs
        ORDER BY created_at_utc DESC
    '''):
        print(row)
```

[`sql/audit_queries.sql`](sql/audit_queries.sql) includes run-history and latest-cycle exception queries, using `ROW_NUMBER()` to prevent repeated runs from being counted as separate current statuses. The input schema is in `sql/schema.sql`, while the persistent history schema is in `sql/audit_schema.sql`. The verification SQL can also be run independently against any SQLite database loaded with the input schema and demo CSVs, with the same named parameters.

## Automated tests and continuous integration

```bash
python -m unittest discover -s tests -v
```

The 11 tests cover clean and discrepant snapshots, absent data, missing controls and jobs, stale jobs, unexpected feeds, invalid field values, malformed input, duplicate control keys, persistent history on reruns, safe HTML escaping and CLI exit codes. One test may cover several controls.

The GitHub Actions workflow in `.github/workflows/python-ci.yml` runs the test suite on Python 3.10 and 3.13 whenever code is pushed to `main`, on pull requests targeting `main`, or when manually triggered. It also runs both CLI demo cycles. The clean demo is run in strict mode; the intentionally discrepant demo is run in report mode. CI will only become active when this repository is published to GitHub and Actions is enabled. Local testing was performed using Python 3.13; the remote matrix has not yet been executed at packaging time.

## Repository layout

```text
.
├── README.md
├── verify.py
├── .gitignore
├── .github/workflows/python-ci.yml
├── sample_data/
│   ├── events.csv
│   ├── feed_controls.csv
│   └── jobs.csv
├── sql/
│   ├── schema.sql
│   ├── checks.sql
│   ├── audit_schema.sql
│   └── audit_queries.sql
├── tests/test_verify.py
└── examples/
    ├── morning_report.html
    └── evening_report.html
```

## Design decisions and limitations

- **Portable database:** SQLite and Python's standard library replace enterprise database dependencies in this example; this SQL is SQLite dialect, not drop-in Oracle SQL.
- **Separation of responsibilities:** SQL owns data-quality checks, Python owns input loading, execution, reporting and audit persistence.
- **Explicit cycle selection:** Morning and evening snapshots are selected on demand. There is no scheduler, email delivery, live data connection or automatic verification of any employer application.
- **Bounded scope:** The demo loads CSVs into memory and aggregates detailed exception evidence. For large datasets, use streaming loads, bounded evidence and indexed server-side controls.
- **No manual sign-off:** An automated check result is not a user approval. A production workflow would need role-based sign-off, alert routing, failure audits, retention policies and operational SLAs.
- **Independent reference totals:** In practice, control totals must come from a reliable upstream source and be captured at compatible cutoffs. The synthetic examples only demonstrate the comparison.
- **No production claims:** The demo is tested with fictional snapshots; performance at production scale and integration with external systems have not been evaluated.

## Skills demonstrated

Python, SQL, common table expressions, relational data modeling, data-quality rules, operational verification, exception evidence, audit logging, HTML reporting, unit testing, GitHub Actions and technical documentation.
