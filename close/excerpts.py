from dataclasses import dataclass
import json
import sqlite3

from release.snapshots import ReleaseEntry
from show.display_log import DisplayFact


@dataclass(frozen=True, slots=True)
class ExcerptRow:
    display_seq: int
    entry: ReleaseEntry

    def as_dict(self):
        return {'display_seq': self.display_seq, **self.entry.as_dict()}


@dataclass(frozen=True, slots=True)
class CloseExcerpt:
    excerpt: int
    show: int
    release: int
    draft: int
    rows: tuple[ExcerptRow, ...]

    def as_dict(self):
        return {'excerpt': self.excerpt, 'show': self.show, 'release': self.release,
                'draft': self.draft, 'rows': [row.as_dict() for row in self.rows]}


def create_excerpt_tables(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS excerpts (
            excerpt INTEGER PRIMARY KEY,
            show INTEGER NOT NULL UNIQUE REFERENCES shows(show),
            release INTEGER NOT NULL REFERENCES releases(release),
            draft INTEGER NOT NULL REFERENCES drafts(draft),
            rows_json TEXT NOT NULL
        )
    ''')


def insert_excerpt(db: sqlite3.Connection, show: int, release: int, draft: int,
                   facts: tuple[DisplayFact, ...]) -> CloseExcerpt:
    rows = tuple(ExcerptRow(fact.display_seq, fact.entry) for fact in facts)
    cursor = db.execute('''
        INSERT INTO excerpts (show, release, draft, rows_json) VALUES (?, ?, ?, ?)
    ''', (show, release, draft, json.dumps([row.as_dict() for row in rows])))
    return CloseExcerpt(cursor.lastrowid, show, release, draft, rows)


def _decode(row) -> CloseExcerpt | None:
    if row is None:
        return None
    excerpt, show, release, draft, encoded = row
    rows = tuple(ExcerptRow(item['display_seq'], ReleaseEntry.from_dict(item))
                 for item in json.loads(encoded))
    return CloseExcerpt(excerpt, show, release, draft, rows)


def get_excerpt_by_show(db: sqlite3.Connection, show: int) -> CloseExcerpt | None:
    return _decode(db.execute('''
        SELECT excerpt, show, release, draft, rows_json FROM excerpts WHERE show = ?
    ''', (show,)).fetchone())


def load_excerpt(db: sqlite3.Connection, excerpt: int) -> CloseExcerpt | None:
    return _decode(db.execute('''
        SELECT excerpt, show, release, draft, rows_json FROM excerpts WHERE excerpt = ?
    ''', (excerpt,)).fetchone())
