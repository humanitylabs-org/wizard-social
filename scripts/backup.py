#!/usr/bin/env python3
"""Local, consistent SQLite backup. No user keys are held server-side."""
import sqlite3,os
from pathlib import Path
from datetime import datetime,timezone
os.umask(0o077)
root=Path(os.environ.get('DATA_DIR','/home/telos/.local/share/wizard-social'))
backup=root/'backups';backup.mkdir(mode=0o700,exist_ok=True)
source=sqlite3.connect(root/'social.sqlite')
target=backup/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'.sqlite')
with sqlite3.connect(target) as dest:
 source.backup(dest)
 assert dest.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
source.close()
for old in sorted(backup.glob('*.sqlite'),reverse=True)[7:]:old.unlink()
print('Consistent local backup verified:',target.name)
