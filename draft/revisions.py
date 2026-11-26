from dataclasses import asdict, dataclass
import json
import sqlite3

from catalog.programs import get_program
from draft.languages import LanguageSelection, parse_language_selection
from draft.references import validate_program_references
from draft.sequence import DraftOccurrence, TranslationReference, build_occurrence_sequence
from inputs import InvalidInput


class UnknownDraft(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class DraftRevision:
    draft: int
    program: str
    languages: tuple[LanguageSelection, ...]
    occurrences: tuple[DraftOccurrence, ...]

    def summary(self):
        return {'draft': self.draft, 'program': self.program,
                'occurrences': [item.occurrence for item in self.occurrences]}


def create_draft_tables(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS drafts (
            draft INTEGER PRIMARY KEY,
            program TEXT NOT NULL REFERENCES programs(program),
            languages_json TEXT NOT NULL
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS draft_occurrences (
            draft INTEGER NOT NULL REFERENCES drafts(draft),
            position INTEGER NOT NULL CHECK (position >= 0),
            occurrence TEXT NOT NULL,
            cue TEXT NOT NULL,
            language TEXT NOT NULL,
            translation_json TEXT,
            PRIMARY KEY (draft, position),
            UNIQUE (draft, occurrence)
        )
    ''')


def save_draft(db: sqlite3.Connection, program: str, data: dict) -> DraftRevision:
    get_program(db, program)
    selections = parse_language_selection(data.get('languages'))
    occurrences = build_occurrence_sequence(data.get('occurrences'))
    validate_program_references(program, occurrences)
    language_flags = {selection.language: selection.required for selection in selections}
    for item in occurrences:
        if item.language not in language_flags:
            raise InvalidInput(f'Occurrence {item.occurrence!r} uses an unselected language')
    cursor = db.execute('INSERT INTO drafts (program, languages_json) VALUES (?, ?)',
                        (program, json.dumps(language_flags)))
    draft = cursor.lastrowid
    rows = []
    for position, item in enumerate(occurrences):
        reference = item.translation
        encoded = None if reference is None else json.dumps(asdict(reference))
        rows.append((draft, position, item.occurrence, item.cue, item.language, encoded))
    db.executemany('INSERT INTO draft_occurrences VALUES (?, ?, ?, ?, ?, ?)', rows)
    return DraftRevision(draft, program, selections, occurrences)


def get_draft(db: sqlite3.Connection, draft: int) -> DraftRevision:
    header = db.execute('SELECT program, languages_json FROM drafts WHERE draft = ?',
                        (draft,)).fetchone()
    if header is None:
        raise UnknownDraft(f'Unknown draft {draft}')
    rows = db.execute('''
        SELECT occurrence, cue, language, translation_json
        FROM draft_occurrences WHERE draft = ? ORDER BY position
    ''', (draft,))
    occurrences = []
    for occurrence, cue, language, encoded in rows:
        reference = None if encoded is None else TranslationReference(**json.loads(encoded))
        occurrences.append(DraftOccurrence(occurrence, cue, language, reference))
    return DraftRevision(draft, header[0], parse_language_selection(json.loads(header[1])),
                         tuple(occurrences))
