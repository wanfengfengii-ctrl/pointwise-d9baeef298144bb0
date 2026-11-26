from collections.abc import Iterable
from dataclasses import dataclass
import sqlite3

from catalog.sources import SourceReference, resolve_source_reference
from draft.languages import LanguageSelection, classify_caption
from draft.sequence import DraftOccurrence
from inputs import InvalidInput
from timing.windows import BeatWindow


@dataclass(frozen=True, slots=True)
class ResolvedOccurrence:
    occurrence: str
    status: str
    source: SourceReference | None = None
    window: BeatWindow | None = None
    text: str | None = None
    reading_beats: object = None


def validate_program_references(program: str, occurrences: Iterable[DraftOccurrence]):
    for item in occurrences:
        if item.translation is not None and item.translation.program != program:
            raise InvalidInput(f'Occurrence {item.occurrence!r} references another program')


def resolve_occurrences(db: sqlite3.Connection, program: str,
                        selections: Iterable[LanguageSelection],
                        occurrences: Iterable[DraftOccurrence]) -> Iterable[ResolvedOccurrence]:
    by_language = {selection.language: selection for selection in selections}
    for item in occurrences:
        reference = item.translation
        mismatch = reference is not None and (
            reference.program != program or reference.cue != item.cue
            or reference.language != item.language
        )
        revision = None if reference is None or mismatch else reference.revision
        cue, translation, source = resolve_source_reference(
            db, program, item.cue, item.language, revision
        )
        if cue is None:
            yield ResolvedOccurrence(item.occurrence, 'unknown_cue')
            continue
        if mismatch:
            yield ResolvedOccurrence(item.occurrence, 'translation_mismatch', source, cue.window)
            continue
        if reference is not None and translation is None:
            yield ResolvedOccurrence(item.occurrence, 'unknown_translation', source, cue.window)
            continue
        text = None if translation is None else translation.text
        beats = None if translation is None else translation.reading_beats
        status = classify_caption(by_language[item.language], text)
        yield ResolvedOccurrence(item.occurrence, status, source, cue.window, text, beats)
