from dataclasses import dataclass
import json
import sqlite3

from catalog.programs import get_program
from inputs import require_key, require_object
from timing.windows import BeatWindow, parse_window


class CueConflict(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ProgramCue:
    program: str
    cue: str
    window: BeatWindow
    source: str

    @classmethod
    def from_input(cls, program, value):
        data = require_object(value, 'cue registration')
        return cls(program, require_key(data.get('cue'), 'cue'),
                   parse_window(data.get('window')),
                   require_key(data.get('source'), 'cue source'))


def create_cue_tables(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS cues (
            program TEXT NOT NULL REFERENCES programs(program),
            cue TEXT NOT NULL,
            window_json TEXT NOT NULL,
            source TEXT NOT NULL,
            PRIMARY KEY (program, cue)
        )
    ''')


def get_cue(db: sqlite3.Connection, program: str, cue: str) -> ProgramCue | None:
    row = db.execute('''
        SELECT window_json, source FROM cues WHERE program = ? AND cue = ?
    ''', (program, cue)).fetchone()
    if row is None:
        return None
    return ProgramCue(program, cue, parse_window(json.loads(row[0])), row[1])


def _cue_values(cue: ProgramCue):
    return cue.program, cue.cue, json.dumps(cue.window.as_list()), cue.source


def register_cue(db: sqlite3.Connection, cue: ProgramCue):
    get_program(db, cue.program)
    current = get_cue(db, cue.program, cue.cue)
    if current is None:
        db.execute('INSERT INTO cues VALUES (?, ?, ?, ?)', _cue_values(cue))
    elif current != cue:
        raise CueConflict(f'Cue {cue.cue!r} already has a different window or source')


def insert_cue_if_missing(db: sqlite3.Connection, cue: ProgramCue):
    db.execute('''
        INSERT INTO cues VALUES (?, ?, ?, ?)
        ON CONFLICT (program, cue) DO NOTHING
    ''', _cue_values(cue))
