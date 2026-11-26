from dataclasses import dataclass
import sqlite3

from release.lookup import read_release
from release.snapshots import ReleaseEntry, playable_entries


class UnknownShow(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class ShowSession:
    show: int
    release: int
    position: int


def create_show_tables(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS shows (
            show INTEGER PRIMARY KEY,
            release INTEGER NOT NULL REFERENCES releases(release),
            position INTEGER NOT NULL CHECK (position >= 0)
        )
    ''')


def next_occurrence(entries: tuple[ReleaseEntry, ...], position: int) -> ReleaseEntry | None:
    return entries[position] if position < len(entries) else None


def open_show(db: sqlite3.Connection, release: int):
    snapshot = read_release(db, release)
    first = next_occurrence(playable_entries(snapshot), 0)
    cursor = db.execute('INSERT INTO shows (release, position) VALUES (?, 0)', (release,))
    return {'show': cursor.lastrowid, 'release': release,
            'next_occurrence': None if first is None else first.occurrence}


def get_show(db: sqlite3.Connection, show: int) -> ShowSession:
    row = db.execute('SELECT show, release, position FROM shows WHERE show = ?',
                     (show,)).fetchone()
    if row is None:
        raise UnknownShow(f'Unknown show {show}')
    return ShowSession(*row)


def update_show_position(db: sqlite3.Connection, session: ShowSession):
    cursor = db.execute('''
        UPDATE shows SET position = position + 1 WHERE show = ? AND position = ?
    ''', (session.show, session.position))
    if cursor.rowcount != 1:
        raise RuntimeError('Show position changed during an advance transaction')
