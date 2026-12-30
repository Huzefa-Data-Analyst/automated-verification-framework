"""Synthetic operational verification framework; standard library only."""
import argparse
import csv
import html
import json
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
SQL = ROOT / 'sql'
CYCLES = ('MORNING', 'EVENING')
CHECK_IDS = ('FEED_FRESHNESS', 'DUPLICATE_KEYS', 'ROW_RECONCILIATION', 'JOB_HEALTH', 'FIELD_QUALITY')
SCHEMAS = {
    'events': ('snapshot_date', 'cycle', 'feed', 'event_id', 'event_date', 'driver_key', 'duration_minutes'),
    'feed_controls': ('snapshot_date', 'cycle', 'feed', 'expected_rows'),
    'jobs': ('snapshot_date', 'cycle', 'job_name', 'current_state', 'last_run_status', 'last_completed_at'),
}


def iso_date(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError('Date must use YYYY-MM-DD')
    return value


def load_inputs(conn, data_dir):
    """Validate CSV structure and types, preserving data-quality exceptions."""
    conn.executescript((SQL / 'schema.sql').read_text(encoding='utf-8'))
    for table, fields in SCHEMAS.items():
        path = data_dir / f'{table}.csv'
        with path.open(newline='', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            if tuple(reader.fieldnames or ()) != fields:
                raise ValueError(f'{path.name}: unexpected headers')
            for line, row in enumerate(reader, 2):
                try:
                    if None in row or any(v is None for v in row.values()):
                        raise ValueError('Malformed row')
                    row = {k: v.strip() or None for k, v in row.items()}
                    iso_date(row['snapshot_date'])
                    if row['cycle'] not in CYCLES:
                        raise ValueError('Invalid cycle')
                    if table == 'events':
                        iso_date(row['event_date'])
                        if row['duration_minutes'] is not None:
                            row['duration_minutes'] = int(row['duration_minutes'])
                    elif table == 'feed_controls':
                        row['expected_rows'] = int(row['expected_rows'])
                    elif row['last_completed_at'] is not None:
                        value = row['last_completed_at']
                        parsed = datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ')
                        if parsed.strftime('%Y-%m-%dT%H:%M:%SZ') != value:
                            raise ValueError('Job timestamp must be YYYY-MM-DDTHH:MM:SSZ')
                    placeholders = ','.join('?' for _ in fields)
                    conn.execute(f'INSERT INTO {table} VALUES ({placeholders})', tuple(row[k] for k in fields))
                except (ValueError, TypeError, sqlite3.Error) as exc:
                    raise ValueError(f'{path.name}:{line}: {exc}') from exc
    conn.commit()


def evaluate(data_dir, report_date, cycle):
    iso_date(report_date)
    if cycle not in CYCLES:
        raise ValueError('Invalid cycle')
    with closing(sqlite3.connect(':memory:')) as conn:
        conn.row_factory = sqlite3.Row
        load_inputs(conn, Path(data_dir))
        conn.execute('PRAGMA query_only=ON')
        rows = [dict(r) for r in conn.execute((SQL / 'checks.sql').read_text(encoding='utf-8'),
                                             {'report_date': report_date, 'cycle': cycle})]
    if tuple(r['check_id'] for r in rows) != CHECK_IDS:
        raise RuntimeError('Unexpected check set; verification aborted')
    return rows


def render_html(report_date, cycle, rows, run_id, timestamp):
    """Render a standalone accessible report; escape all dynamic content."""
    esc = lambda x: html.escape(str(x), quote=True)
    passed = sum(r['status'] == 'VERIFY' for r in rows)
    failed = len(rows) - passed
    status = 'VERIFY' if failed == 0 else 'DISCREPANCY'
    tone = 'ok' if failed == 0 else 'bad'
    cards = []
    for i, r in enumerate(rows, 1):
        state = 'ok' if r['status'] == 'VERIFY' else 'bad'
        cards.append(f'''<section class="check"><div class="check-head"><span class="index">{i:02}</span><h2>{esc(r['title'])}</h2><span class="status {state}">{esc(r['status'])}</span></div><p class="rule">{esc(r['rule'])}</p><div class="evidence"><strong>Evidence · {esc(r['issue_count'])} issue(s)</strong><p>{esc(r['evidence'])}</p></div><small>{esc(r['check_id'])}</small></section>''')
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{esc(cycle.title())} verification | {esc(report_date)}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f1f5f9;color:#172b42;font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}}main{{max-width:960px;margin:0 auto;padding:32px 20px 48px}}header{{background:#142b43;color:#fff;padding:28px;border-radius:14px}}.eyebrow{{font-size:12px;font-weight:700;letter-spacing:.14em;color:#a5d9de;margin:0 0 10px}}h1{{font-size:34px;line-height:1.15;margin:0 0 10px}}header p{{margin:0;color:#dbe8f4}}.summary{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:18px 0}}.metric,.check{{background:white;border:1px solid #dce4ed;border-radius:12px;padding:18px}}.metric span{{display:block;color:#435871;font-size:13px}}.metric strong{{font-size:30px;line-height:1.3}}.metric .overall{{font-size:18px;margin-top:6px}}.ok{{color:#08664a;background:#e6f5ee}}.bad{{color:#9d271b;background:#fcece8}}.status{{padding:4px 10px;border-radius:6px;font-size:12px;font-weight:800;white-space:nowrap}}.overall{{display:inline-block;padding:4px 8px;border-radius:6px}}.check{{margin-bottom:12px}}.check-head{{display:flex;align-items:center;gap:10px;flex-wrap:wrap}}.index{{color:#587189;font-size:13px;font-weight:bold}}h2{{font-size:19px;margin:0;flex:1;min-width:160px}}.rule{{color:#435871;margin:10px 0}}.evidence{{border-left:3px solid #90a8bc;padding:9px 12px;background:#f5f8fb;border-radius:0 6px 6px 0;overflow-wrap:anywhere}}.evidence p{{margin:3px 0 0}}small{{display:block;margin-top:9px;color:#50667d;font-size:11px;letter-spacing:.04em}}footer{{font-size:12px;color:#435871;margin-top:24px;overflow-wrap:anywhere}}@media(max-width:580px){{.summary{{grid-template-columns:1fr}}h1{{font-size:27px}}}}@media print{{body{{background:white}}.check{{break-inside:avoid}}main{{padding:0}}}}
</style></head><body><main>
<header><p class="eyebrow">DATA RELIABILITY / SYNTHETIC DEMO</p><h1>{esc(cycle.title())} verification</h1><p>Snapshot date: {esc(report_date)} · UTC reporting convention</p></header>
<div class="summary" aria-label="Verification summary"><div class="metric"><span>Overall status</span><strong class="overall {tone}">{status}</strong></div><div class="metric"><span>Checks passed</span><strong>{passed} / {len(rows)}</strong></div><div class="metric"><span>Checks requiring review</span><strong>{failed}</strong></div></div>
{''.join(cards)}
<footer>Illustrative data only. VERIFY means the configured rule passed; it is not human approval. Issue counts use rule-specific units and should not be summed.<br>Run ID: {esc(run_id)} · Generated: {esc(timestamp)}</footer>
</main></body></html>'''


def run_verification(data_dir, output_dir, report_date, cycle):
    rows = evaluate(data_dir, report_date, cycle)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    run_id = uuid4().hex
    timestamp = datetime.now(timezone.utc).isoformat(timespec='microseconds')
    passed = sum(r['status'] == 'VERIFY' for r in rows)
    failed = len(rows) - passed
    status = 'VERIFY' if failed == 0 else 'DISCREPANCY'
    report = output / f'{report_date}_{cycle.lower()}_{run_id}.html'
    temp = report.with_suffix('.tmp')
    try:
        temp.write_text(render_html(report_date, cycle, rows, run_id, timestamp), encoding='utf-8')
        temp.replace(report)
        with closing(sqlite3.connect(output / 'audit.sqlite')) as conn:
            conn.execute('PRAGMA foreign_keys=ON')
            conn.executescript((SQL / 'audit_schema.sql').read_text(encoding='utf-8'))
            with conn:
                conn.execute('INSERT INTO verification_runs VALUES (?,?,?,?,?,?,?,?,?)',
                             (run_id, report_date, cycle, timestamp, status, len(rows), passed, failed, report.name))
                conn.executemany('INSERT INTO verification_results VALUES (?,?,?,?,?,?,?)',
                                 [(run_id, r['check_id'], r['title'], r['rule'], r['issue_count'], r['status'], r['evidence']) for r in rows])
    except Exception:
        temp.unlink(missing_ok=True)
        report.unlink(missing_ok=True)
        raise
    return dict(run_id=run_id, report_date=report_date, cycle=cycle, status=status,
                checks=len(rows), passed=passed, failed=failed, report=str(report))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', required=True, help='Snapshot date YYYY-MM-DD')
    parser.add_argument('--cycle', required=True, type=str.upper, choices=CYCLES)
    parser.add_argument('--data-dir', type=Path, default=ROOT / 'sample_data')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'output')
    parser.add_argument('--strict', action='store_true', help='Exit 1 if any check requires review')
    args = parser.parse_args(argv)
    try:
        result = run_verification(args.data_dir, args.output_dir, args.date, args.cycle)
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        print(f'Verification aborted: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return int(args.strict and result['failed'] > 0)


if __name__ == '__main__':
    sys.exit(main())
