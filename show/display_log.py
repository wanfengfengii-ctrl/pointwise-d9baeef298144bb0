from dataclasses import dataclass
import json
import sqlite3

from release.snapshots import ReleaseEntry


def decode_frozen_entry(data: dict):
    if data.get('kind') == 'bilingual_entry':
        from bilingual.snapshots import BilingualReleaseEntry
        return BilingualReleaseEntry.from_dict(data)
    return ReleaseEntry.from_dict(data)


@dataclass(frozen=True, slots=True)
class DisplayFact:
    show: int
    display_seq: int
    entry: object

    def as_dict(self):
        return {'display_seq': self.display_seq, **self.entry.as_dict()}

    def frozen_identity(self):
        """Occurrence plus every adopted source route for end-of-show verification."""
        if hasattr(self.entry, 'captions'):
            sources = tuple(caption.source for caption in self.entry.captions)
            return self.entry.occurrence, self.entry.mode, sources, self.entry.interval
        source = self.entry.source
        return self.entry.occurrence, self.entry.status, source, self.entry.interval


def create_display_tables(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS display_facts (
            show INTEGER NOT NULL REFERENCES shows(show),
            display_seq INTEGER NOT NULL CHECK (display_seq > 0),
            occurrence TEXT NOT NULL,
            entry_json TEXT NOT NULL,
            PRIMARY KEY (show, display_seq),
            UNIQUE (show, occurrence)
        )
    ''')


def append_display_fact(db: sqlite3.Connection, fact: DisplayFact):
    db.execute('INSERT INTO display_facts VALUES (?, ?, ?, ?)',
               (fact.show, fact.display_seq, fact.entry.occurrence, json.dumps(fact.entry.as_dict())))


def list_display_facts(db: sqlite3.Connection, show: int) -> tuple[DisplayFact, ...]:
    rows = db.execute('''
        SELECT display_seq, entry_json FROM display_facts WHERE show = ? ORDER BY display_seq
    ''', (show,))
    return tuple(DisplayFact(show, sequence, decode_frozen_entry(json.loads(entry)))
                 for sequence, entry in rows)
