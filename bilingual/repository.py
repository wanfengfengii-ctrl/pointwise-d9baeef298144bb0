import json
import sqlite3

from bilingual.snapshots import BilingualSnapshot
from release.repository import insert_release_header


def create_bilingual_tables(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS bilingual_releases (
            release INTEGER PRIMARY KEY REFERENCES releases(release),
            draft INTEGER NOT NULL REFERENCES drafts(draft),
            program TEXT NOT NULL REFERENCES programs(program),
            max_downgrades INTEGER NOT NULL CHECK (max_downgrades >= 0),
            downgrades_used INTEGER NOT NULL CHECK (downgrades_used >= 0),
            entries_json TEXT NOT NULL
        )
    ''')


def insert_bilingual_release(db: sqlite3.Connection, snapshot: BilingualSnapshot) -> BilingualSnapshot:
    """Insert the shared release header and the bilingual body in one transaction."""
    release = insert_release_header(db, snapshot.draft, snapshot.program)
    db.execute('''
        INSERT INTO bilingual_releases
            (release, draft, program, max_downgrades, downgrades_used, entries_json)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (release, snapshot.draft, snapshot.program, snapshot.max_downgrades,
          snapshot.downgrades_used,
          json.dumps([entry.as_dict() for entry in snapshot.entries], allow_nan=False)))
    return _with_release(snapshot, release)


def _with_release(snapshot: BilingualSnapshot, release: int) -> BilingualSnapshot:
    return BilingualSnapshot(release, snapshot.draft, snapshot.program,
                             snapshot.max_downgrades, snapshot.downgrades_used, snapshot.entries)


def load_bilingual_release(db: sqlite3.Connection, release: int) -> BilingualSnapshot | None:
    row = db.execute('''
        SELECT release, draft, program, max_downgrades, downgrades_used, entries_json
        FROM bilingual_releases WHERE release = ?
    ''', (release,)).fetchone()
    if row is None:
        return None
    stored_release, draft, program, max_downgrades, downgrades_used, encoded = row
    return BilingualSnapshot.from_dict(
        stored_release, draft, program, max_downgrades, downgrades_used,
        json.loads(encoded),
    )
