"""Additive state changes. Back up an existing database before upgrading."""
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

VERSION = 1


def migrate(db, path):
    version = db.execute('PRAGMA user_version').fetchone()[0]
    if version > VERSION:
        raise ValueError('This state needs a newer Companion version')
    if version == VERSION:
        return
    tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    if tables and str(path) != ':memory:':
        root = Path(path).parent / 'backups'
        root.mkdir(mode=0o700, exist_ok=True)
        target = root / ('before-schema-' + str(VERSION) + '.sqlite')
        if not target.exists():
            fd, temporary = tempfile.mkstemp(prefix='.migration-', dir=root)
            os.close(fd)
            try:
                with closing(sqlite3.connect(temporary)) as backup:
                    db.backup(backup)
                with open(temporary, 'rb') as file: os.fsync(file.fileno())
                os.replace(temporary, target)
            finally:
                if os.path.exists(temporary): os.unlink(temporary)
    db.executescript('''
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS connection_checks(
          service TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, status TEXT NOT NULL,
          checked REAL, error TEXT);
        CREATE TABLE IF NOT EXISTS deliveries(
          destination TEXT, event INTEGER, status TEXT, message_id INTEGER,
          error TEXT, updated REAL, PRIMARY KEY(destination,event));
        CREATE TABLE IF NOT EXISTS memory_tombstones(
          scope TEXT, key TEXT, forgotten REAL, PRIMARY KEY(scope,key));
        CREATE TABLE IF NOT EXISTS memory_audit(
          id INTEGER PRIMARY KEY, memory TEXT, scope TEXT, key TEXT,
          source TEXT, revision INTEGER, operation TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS task_policies(task TEXT PRIMARY KEY, tools TEXT NOT NULL);
        PRAGMA user_version=1;
        COMMIT;
    ''')
