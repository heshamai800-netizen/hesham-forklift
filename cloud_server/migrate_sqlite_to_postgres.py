"""One-time offline migration, ONLY from a backed-up SQLite file to an EMPTY PostgreSQL DB.

Example:
  python migrate_sqlite_to_postgres.py --sqlite ./backup/hesham_cloud.sqlite3 --dry-run
  python migrate_sqlite_to_postgres.py --sqlite ./backup/hesham_cloud.sqlite3 --apply

Set DATABASE_URL to the target PostgreSQL URL, never paste it into a command or
commit it to Git. Stop writes to the source while backing up / migrating.
"""
import argparse
import datetime as dt
import os
import sqlite3
import sys
from pathlib import Path
from sqlalchemy import create_engine, inspect, select, func, text
from sqlalchemy.sql.sqltypes import DateTime, Boolean

# Import schema using target DB URL, not local SQLite fallback.
from server import Base


def normalize(url):
    if url.startswith('postgres://'):
        return 'postgresql+psycopg://' + url[len('postgres://'):]
    if url.startswith('postgresql://'):
        return 'postgresql+psycopg://' + url[len('postgresql://'):]
    return url


def convert(value, col):
    if value is None:
        return None
    if isinstance(col.type, DateTime) and isinstance(value, str):
        return dt.datetime.fromisoformat(value)
    if isinstance(col.type, Boolean):
        return bool(value)
    return value


def migrate(source, target, apply=False):
    if not source.exists() or not source.is_file():
        raise RuntimeError(f'SQLite backup does not exist: {source}')
    if not target.startswith(('postgresql://', 'postgres://', 'postgresql+psycopg://')):
        raise RuntimeError('Target DATABASE_URL must be PostgreSQL')
    src = sqlite3.connect(f'file:{source.resolve()}?mode=ro', uri=True)
    src.row_factory = sqlite3.Row
    pg = create_engine(normalize(target), pool_pre_ping=True)
    try:
        src_tables = {r['name'] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        known = {table.name for table in Base.metadata.sorted_tables}
        extra = src_tables - known
        if extra:
            raise RuntimeError('Unrecognized SQLite tables; stop and review schema: ' + ', '.join(sorted(extra)))
        pg_tables = set(inspect(pg).get_table_names())
        missing = known - pg_tables
        if missing:
            raise RuntimeError('Missing PostgreSQL tables; start updated server once to create schema: ' + ', '.join(sorted(missing)))
        with pg.connect() as conn:
            populated = [t.name for t in Base.metadata.sorted_tables if conn.scalar(select(func.count()).select_from(t))]
        if populated:
            raise RuntimeError('REFUSING migration: PostgreSQL already contains data in: ' + ', '.join(populated) + '. Use a reviewed merge migration instead.')
        counts = {t.name: src.execute(f'SELECT COUNT(*) FROM "{t.name}"').fetchone()[0] if t.name in src_tables else 0
                  for t in Base.metadata.sorted_tables}
        print('Source counts:', counts)
        print('Target is empty. Mode:', 'APPLY' if apply else 'DRY RUN (no writes)')
        if not apply:
            return counts
        # One transaction: failed insert rolls back entire migration.
        with pg.begin() as conn:
            # Lock out another migration; check again once the lock is held.
            conn.execute(text('SELECT pg_advisory_xact_lock(5829217)'))
            if any(conn.scalar(select(func.count()).select_from(t)) for t in Base.metadata.sorted_tables):
                raise RuntimeError('Target became populated before migration; aborting')
            for t in Base.metadata.sorted_tables:
                if t.name not in src_tables:
                    continue
                rows = src.execute(f'SELECT * FROM "{t.name}"').fetchall()
                cols = {c.name: c for c in t.columns}
                if rows:
                    payload = [{k: convert(r[k], cols[k]) for k in r.keys() if k in cols} for r in rows]
                    conn.execute(t.insert(), payload)
                if 'id' in cols and cols['id'].autoincrement and isinstance(cols['id'].type, __import__('sqlalchemy').Integer):
                    # Restore the next ID after explicit integer primary-key inserts.
                    seq = conn.scalar(text('SELECT pg_get_serial_sequence(:table, :col)'), {'table': t.name, 'col': 'id'})
                    if seq:
                        val = conn.scalar(select(func.max(cols['id'])))
                        conn.execute(text('SELECT setval(CAST(:seq AS regclass), :v, :is_called)'),
                                     {'seq': seq, 'v': val if val is not None else 1, 'is_called': val is not None})
            for t in Base.metadata.sorted_tables:
                actual = conn.scalar(select(func.count()).select_from(t))
                if actual != counts[t.name]:
                    raise RuntimeError(f'Count mismatch in {t.name}: source={counts[t.name]}, target={actual}')
        print('Migration committed; all table counts verified.')
        return counts
    finally:
        pg.dispose()
        src.close()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sqlite', type=Path, required=True, help='backed-up SQLite file')
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--dry-run', action='store_true')
    g.add_argument('--apply', action='store_true')
    args = p.parse_args()
    url = os.getenv('DATABASE_URL', '').strip()
    if not url:
        sys.exit('DATABASE_URL must be set to PostgreSQL target')
    try:
        migrate(args.sqlite, url, apply=args.apply)
    except Exception as e:
        sys.exit('Migration aborted: ' + str(e))
