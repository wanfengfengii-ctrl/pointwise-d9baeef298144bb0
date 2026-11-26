from dataclasses import dataclass
import sqlite3

from inputs import require_key, require_object


class UnknownProgram(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class Program:
    program: str
    title: str

    @classmethod
    def from_input(cls, value):
        data = require_object(value, 'program')
        return cls(require_key(data.get('program'), 'program'),
                   require_key(data.get('title'), 'title'))


def create_program_tables(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS programs (
            program TEXT PRIMARY KEY NOT NULL,
            title TEXT NOT NULL
        )
    ''')


def get_program(db: sqlite3.Connection, program: str) -> Program:
    row = db.execute('SELECT program, title FROM programs WHERE program = ?',
                     (program,)).fetchone()
    if row is None:
        raise UnknownProgram(f'Unknown program {program!r}')
    return Program(*row)


def insert_program_if_missing(db: sqlite3.Connection, program: Program):
    db.execute('''
        INSERT INTO programs (program, title) VALUES (?, ?)
        ON CONFLICT (program) DO NOTHING
    ''', (program.program, program.title))
