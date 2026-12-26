"""Fast non-destructive configuration regression checks (no PostgreSQL needed)."""
import os, subprocess, sys
from pathlib import Path
server = Path(__file__).parent / 'server.py'
base = {**os.environ, 'SUPERADMIN_TOKEN':'A'*48, 'LICENSE_KEY_PEPPER':'B'*48, 'RENDER':'true'}
for db in ['', 'sqlite:///./temp.sqlite3']:
    env = {**base, 'DATABASE_URL':db}
    p = subprocess.run([sys.executable, '-c', 'import server'], cwd=server.parent, env=env, capture_output=True, text=True)
    assert p.returncode != 0, p.stdout
    assert 'Render DATABASE_URL' in p.stderr or 'DATABASE_URL is required' in p.stderr, p.stderr
print('PASS: Render rejects missing and SQLite DATABASE_URL')
