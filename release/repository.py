from dataclasses import replace
import json
import sqlite3

from release.snapshots import ReleaseEntry, ReleaseSnapshot


def create_release_tables(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS releases (
            release INTEGER PRIMARY KEY,
            draft INTEGER NOT NULL REFERENCES drafts(draft),
            program TEXT NOT NULL REFERENCES programs(program)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS release_entries (
            release INTEGER NOT NULL REFERENCES releases(release),
            position INTEGER NOT NULL CHECK (position >= 0),
            occurrence TEXT NOT NULL,
            entry_json TEXT NOT NULL,
            PRIMARY KEY (release, position),
            UNIQUE (release, occurrence)
        )
    ''')


def insert_release(db: sqlite3.Connection, snapshot: ReleaseSnapshot) -> ReleaseSnapshot:
    cursor = db.execute('INSERT INTO releases (draft, program) VALUES (?, ?)',
                        (snapshot.draft, snapshot.program))
    release = cursor.lastrowid
    db.executemany('INSERT INTO release_entries VALUES (?, ?, ?, ?)', (
        (release, position, entry.occurrence, json.dumps(entry.as_dict()))
        for position, entry in enumerate(snapshot.entries)
    ))
    return replace(snapshot, release=release)


def load_release(db: sqlite3.Connection, release: int) -> ReleaseSnapshot | None:
    header = db.execute('SELECT draft, program FROM releases WHERE release = ?',
                        (release,)).fetchone()
    if header is None:
        return None
    rows = db.execute('''
        SELECT entry_json FROM release_entries WHERE release = ? ORDER BY position
    ''', (release,))
    entries = tuple(ReleaseEntry.from_dict(json.loads(row[0])) for row in rows)
    return ReleaseSnapshot(release, header[0], header[1], entries)
