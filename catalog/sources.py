from dataclasses import dataclass
import sqlite3

from catalog.cues import ProgramCue, get_cue
from catalog.translations import TranslationRevision, get_translation


@dataclass(frozen=True, slots=True)
class SourceReference:
    program: str
    cue: str
    language: str
    revision: str | None
    cue_source: str
    translation_source: str | None


def resolve_source_reference(
    db: sqlite3.Connection, program: str, cue: str, language: str, revision: str | None
) -> tuple[ProgramCue | None, TranslationRevision | None, SourceReference | None]:
    original = get_cue(db, program, cue)
    if original is None:
        return None, None, None
    translation = None
    if revision is not None:
        translation = get_translation(db, program, cue, language, revision)
    reference = SourceReference(
        program=program,
        cue=cue,
        language=language,
        revision=revision,
        cue_source=original.source,
        translation_source=None if translation is None else translation.source,
    )
    return original, translation, reference
