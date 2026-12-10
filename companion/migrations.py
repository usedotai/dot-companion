"""Additive state changes. Back up an existing database before upgrading."""
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

VERSION = 3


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
        target = root / ('before-schema-' + str(VERSION) + '-from-' + str(version) + '.sqlite')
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
    if version == 2:
        desktop_migration(db)
        return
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
    db.executescript('''
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT,room TEXT REFERENCES rooms(id),task TEXT,body TEXT,created REAL);
        CREATE VIRTUAL TABLE IF NOT EXISTS conversation_index USING fts5(text, tokenize='unicode61');
        CREATE TRIGGER IF NOT EXISTS conversation_insert AFTER INSERT ON messages BEGIN
          INSERT INTO conversation_index(rowid,text)
          SELECT new.id,json_extract(new.body,'$.content')
          WHERE json_valid(new.body) AND json_extract(new.body,'$.role') IN ('user','assistant')
            AND json_type(new.body,'$.content')='text'
            AND COALESCE(json_array_length(new.body,'$.tool_calls'),0)=0;
        END;
        CREATE TRIGGER IF NOT EXISTS conversation_delete AFTER DELETE ON messages BEGIN
          DELETE FROM conversation_index WHERE rowid=old.id;
        END;
        CREATE TRIGGER IF NOT EXISTS conversation_update AFTER UPDATE ON messages BEGIN
          DELETE FROM conversation_index WHERE rowid=old.id;
          INSERT INTO conversation_index(rowid,text)
          SELECT new.id,json_extract(new.body,'$.content')
          WHERE json_valid(new.body) AND json_extract(new.body,'$.role') IN ('user','assistant')
            AND json_type(new.body,'$.content')='text'
            AND COALESCE(json_array_length(new.body,'$.tool_calls'),0)=0;
        END;
        INSERT INTO conversation_index(rowid,text)
          SELECT id,json_extract(body,'$.content') FROM messages
          WHERE json_valid(body) AND json_extract(body,'$.role') IN ('user','assistant')
            AND json_type(body,'$.content')='text'
            AND COALESCE(json_array_length(body,'$.tool_calls'),0)=0;
        PRAGMA user_version=2;
        COMMIT;
    ''')

    desktop_migration(db)

def desktop_migration(db):
    db.executescript("""
    BEGIN IMMEDIATE;
    CREATE TABLE IF NOT EXISTS desktop_jobs(
      id TEXT PRIMARY KEY, task TEXT NOT NULL, room TEXT NOT NULL, title TEXT NOT NULL,
      prompt TEXT NOT NULL, conversation TEXT, owner TEXT, status TEXT NOT NULL,
      result TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
      cancel_requested INTEGER NOT NULL DEFAULT 0, created REAL, updated REAL);
    PRAGMA user_version=3;
    COMMIT;
    """)
