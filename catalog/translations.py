from dataclasses import dataclass
import json
import sqlite3

from catalog.cues import ProgramCue, register_cue
from inputs import require_array, require_key, require_object, require_text


class TranslationConflict(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class TranslationRevision:
    program: str
    cue: str
    language: str
    revision: str
    text: str | None
    reading_beats: object
    source: str

    @classmethod
    def from_input(cls, cue: ProgramCue, value):
        data = require_object(value, 'translation')
        text = data.get('text')
        if text is not None:
            text = require_text(text, 'translation text')
        return cls(cue.program, cue.cue,
                   require_key(data.get('language'), 'translation language'),
                   require_key(data.get('revision'), 'translation revision'),
                   text, data.get('reading_beats'),
                   require_key(data.get('source'), 'translation source'))


def create_translation_tables(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS translations (
            program TEXT NOT NULL,
            cue TEXT NOT NULL,
            language TEXT NOT NULL,
            revision TEXT NOT NULL,
            text TEXT,
            reading_beats_json TEXT NOT NULL,
            source TEXT NOT NULL,
            PRIMARY KEY (program, cue, language, revision),
            FOREIGN KEY (program, cue) REFERENCES cues(program, cue)
        )
    ''')


def get_translation(db: sqlite3.Connection, program: str, cue: str,
                    language: str, revision: str) -> TranslationRevision | None:
    row = db.execute('''
        SELECT text, reading_beats_json, source FROM translations
        WHERE program = ? AND cue = ? AND language = ? AND revision = ?
    ''', (program, cue, language, revision)).fetchone()
    if row is None:
        return None
    return TranslationRevision(program, cue, language, revision,
                               row[0], json.loads(row[1]), row[2])


def _translation_values(revision: TranslationRevision):
    return (revision.program, revision.cue, revision.language, revision.revision,
            revision.text, json.dumps(revision.reading_beats, allow_nan=False),
            revision.source)


def insert_translation_if_missing(db: sqlite3.Connection, revision: TranslationRevision):
    db.execute('''
        INSERT INTO translations VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (program, cue, language, revision) DO NOTHING
    ''', _translation_values(revision))


def register_cue_with_translations(db: sqlite3.Connection, program: str, data: dict):
    cue = ProgramCue.from_input(program, data)
    inputs = require_array(data.get('translations'), 'translations')
    revisions = [TranslationRevision.from_input(cue, item) for item in inputs]
    register_cue(db, cue)
    for revision in revisions:
        cursor = db.execute('''
            INSERT INTO translations VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (program, cue, language, revision) DO NOTHING
        ''', _translation_values(revision))
        if cursor.rowcount != 1:
            raise TranslationConflict(
                f'Translation {revision.language!r}/{revision.revision!r} already exists'
            )
    return {'program': cue.program, 'cue': cue.cue, 'translations': [
        {'language': item.language, 'revision': item.revision} for item in revisions
    ]}
