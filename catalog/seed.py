import sqlite3

from catalog.cues import ProgramCue, insert_cue_if_missing
from catalog.programs import Program, insert_program_if_missing
from catalog.translations import TranslationRevision, insert_translation_if_missing
from inputs import require_array, require_object


def initialize_catalog(db: sqlite3.Connection, value):
    """Fill absent keys inside the caller's initialization transaction."""
    seed = require_object(value, 'seed')
    for program_input in require_array(seed.get('programs'), 'seed programs'):
        program = Program.from_input(program_input)
        insert_program_if_missing(db, program)
        for cue_input in require_array(program_input.get('cues', []), 'seed cues'):
            cue = ProgramCue.from_input(program.program, cue_input)
            insert_cue_if_missing(db, cue)
            translations = require_array(cue_input.get('translations', []), 'seed translations')
            for translation_input in translations:
                translation = TranslationRevision.from_input(cue, translation_input)
                insert_translation_if_missing(db, translation)
