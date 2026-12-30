import csv
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from verify import CHECK_IDS, evaluate, render_html, run_verification

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / 'sample_data'
DAY = '2026-06-15'


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data = self.root / 'data'
        shutil.copytree(SAMPLES, self.data)
        self.output = self.root / 'output'

    def edit_csv(self, filename, transform):
        path = self.data / filename
        with path.open(newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            fields = reader.fieldnames
            rows = list(reader)
        with path.open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(transform(rows))

    def test_morning_all_pass_including_running_job(self):
        rows = evaluate(self.data, DAY, 'MORNING')
        self.assertEqual(tuple(r['check_id'] for r in rows), CHECK_IDS)
        self.assertTrue(all(r['status'] == 'VERIFY' and r['issue_count'] == 0 for r in rows))

    def test_evening_detects_all_five_discrepancies(self):
        rows = evaluate(self.data, DAY, 'EVENING')
        self.assertTrue(all(r['status'] == 'DISCREPANCY' and r['issue_count'] == 1 for r in rows))
        for row, expected in zip(rows, ['BETA', 'A-001', 'expected 2; actual 1', 'REFRESH_REPORTING', 'missing driver']):
            self.assertIn(expected, row['evidence'])

    def test_absent_snapshot_cannot_pass(self):
        rows = evaluate(self.data, '2026-06-16', 'MORNING')
        self.assertTrue(all(r['status'] == 'DISCREPANCY' for r in rows))

    def test_missing_control_and_job(self):
        self.edit_csv('feed_controls.csv', lambda rows: [r for r in rows if not (r['cycle'] == 'MORNING' and r['feed'] == 'BETA')])
        self.edit_csv('jobs.csv', lambda rows: [r for r in rows if not (r['cycle'] == 'MORNING' and r['job_name'] == 'LOAD_EVENTS')])
        results = {r['check_id']: r for r in evaluate(self.data, DAY, 'MORNING')}
        self.assertIn('MISSING CONTROL', results['ROW_RECONCILIATION']['evidence'])
        self.assertIn('MISSING', results['JOB_HEALTH']['evidence'])
        self.assertEqual(results['FEED_FRESHNESS']['status'], 'VERIFY')

    def test_stale_successful_job_is_flagged(self):
        def stale(rows):
            rows[0]['last_completed_at'] = '2026-06-14T06:00:00Z'
            return rows
        self.edit_csv('jobs.csv', stale)
        results = {r['check_id']: r for r in evaluate(self.data, DAY, 'MORNING')}
        self.assertEqual(results['JOB_HEALTH']['status'], 'DISCREPANCY')

    def test_unexpected_feed_and_negative_duration(self):
        def bad(rows):
            rows[0]['feed'] = 'UNEXPECTED'
            rows[0]['duration_minutes'] = '-1'
            return rows
        self.edit_csv('events.csv', bad)
        results = {r['check_id']: r for r in evaluate(self.data, DAY, 'MORNING')}
        self.assertIn('Unexpected feed', results['ROW_RECONCILIATION']['evidence'])
        self.assertIn('invalid duration', results['FIELD_QUALITY']['evidence'])

    def test_invalid_csv_aborts_without_report_or_audit(self):
        (self.data / 'events.csv').write_text('invalid,header\n1,2\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            run_verification(self.data, self.output, DAY, 'MORNING')
        self.assertFalse(self.output.exists())

    def test_duplicate_control_aborts(self):
        self.edit_csv('feed_controls.csv', lambda rows: rows + [rows[0]])
        with self.assertRaises(ValueError):
            evaluate(self.data, DAY, 'MORNING')

    def test_reports_and_audit_preserve_reruns(self):
        runs = [run_verification(self.data, self.output, DAY, cycle) for cycle in ('MORNING', 'EVENING', 'MORNING')]
        self.assertEqual(len({r['run_id'] for r in runs}), 3)
        for r in runs:
            self.assertIn(r['status'], Path(r['report']).read_text(encoding='utf-8'))
        with closing(sqlite3.connect(self.output / 'audit.sqlite')) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM verification_runs').fetchone()[0], 3)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM verification_results').fetchone()[0], 15)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM verification_results WHERE status='DISCREPANCY'").fetchone()[0], 5)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            conn.executescript((ROOT / 'sql/audit_queries.sql').read_text(encoding='utf-8'))

    def test_html_escapes_evidence(self):
        rows = evaluate(self.data, DAY, 'MORNING')
        rows[0]['evidence'] = '<script>alert(1)</script>'
        report = render_html(DAY, 'MORNING', rows, 'demo', 'demo')
        self.assertNotIn('<script>', report)
        self.assertIn('&lt;script&gt;', report)

    def test_cli_exit_codes(self):
        base = [sys.executable, str(ROOT / 'verify.py'), '--data-dir', str(self.data), '--output-dir', str(self.output), '--date', DAY]
        for cycle, strict, expected in [('morning', True, 0), ('evening', False, 0), ('evening', True, 1)]:
            cmd = base + ['--cycle', cycle] + (['--strict'] if strict else [])
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, expected, result.stderr)
        (self.data / 'jobs.csv').unlink()
        result = subprocess.run(base + ['--cycle', 'morning'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('Verification aborted', result.stderr)


if __name__ == '__main__':
    unittest.main()
