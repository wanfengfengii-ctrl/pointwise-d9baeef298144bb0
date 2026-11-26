import sqlite3

from bilingual.plan import PlanningFailure, PlanningItem, plan_bilingual
from bilingual.snapshots import BilingualReleaseEntry, BilingualSnapshot, PlannedCaption
from catalog.cues import get_cue
from catalog.sources import resolve_source_reference
from catalog.translations import get_translation
from draft.revisions import get_draft
from inputs import InvalidInput, require_array, require_key, require_object
from timing.durations import parse_reading_beats
from timing.windows import BeatWindow


class BilingualPlanBlocked(ValueError):
    def __init__(self, failure, max_downgrades: int):
        super().__init__(failure.message)
        self.failure = failure
        self.max_downgrades = max_downgrades

    def as_dict(self):
        failure = self.failure
        diagnostic = {'occurrence': failure.occurrence, 'code': failure.code,
                      'window': list(failure.window),
                      'interval': None if failure.interval is None else list(failure.interval)}
        if failure.required_downgrades is not None:
            diagnostic['required_downgrades'] = failure.required_downgrades
            diagnostic['max_downgrades'] = failure.max_downgrades
        return {'error': 'bilingual_plan_blocked', 'message': failure.message,
                'max_downgrades': self.max_downgrades, 'diagnostics': [diagnostic]}


def _parse_max_downgrades(value) -> int:
    if type(value) is not int or value < 0:
        raise InvalidInput('max_downgrades must be a non-negative integer')
    return value


def _parse_flag(value, field: str) -> bool:
    if type(value) is not bool:
        raise InvalidInput(f'{field} must be true or false')
    return value


def _load_caption(db, program: str, cue: str, language: str, revision: str):
    cue_record = get_cue(db, program, cue)
    if cue_record is None:
        raise InvalidInput(f'Cue {cue!r} is unknown to program {program!r}')
    translation = get_translation(db, program, cue, language, revision)
    if translation is None:
        raise InvalidInput(
            f'Translation {language!r}/{revision!r} for cue {cue!r} is not registered')
    if translation.text is None or not translation.text.strip():
        raise InvalidInput(
            f'Translation {language!r}/{revision!r} for cue {cue!r} has no usable text')
    beats = parse_reading_beats(translation.reading_beats)
    _, _, source = resolve_source_reference(db, program, cue, language, revision)
    return cue_record, translation, beats, source


def build_bilingual_snapshot(db: sqlite3.Connection, draft_number: int,
                             data: dict) -> BilingualSnapshot:
    draft = get_draft(db, draft_number)
    program = draft.program
    max_downgrades = _parse_max_downgrades(data.get('max_downgrades'))
    request_entries = require_array(data.get('entries'), 'bilingual entries')
    if len(request_entries) != len(draft.occurrences):
        raise InvalidInput('Bilingual entries must cover every draft occurrence in order')
    selected_languages = {selection.language for selection in draft.languages}

    planning_items: list[PlanningItem] = []
    # caption choices kept in draft order: list of dicts keyed by language
    resolved_captions: list[dict[str, tuple]] = []
    for position, (request_entry, occurrence) in enumerate(
        zip(request_entries, draft.occurrences)
    ):
        payload = require_object(request_entry, 'bilingual entry')
        if require_key(payload.get('occurrence'), 'occurrence') != occurrence.occurrence:
            raise InvalidInput(
                f'Bilingual entry {position} must match draft occurrence {occurrence.occurrence!r}')
        kept = require_key(payload.get('kept_language'), 'kept_language')
        downgradable = _parse_flag(payload.get('downgradable'), 'downgradable')
        pair_input = require_array(payload.get('translations'), 'bilingual translations')
        if len(pair_input) != 2:
            raise InvalidInput(
                f'Bilingual entry {occurrence.occurrence!r} must name exactly two translations')
        pair = []
        seen_languages = set()
        for translation_input in pair_input:
            reference = require_object(translation_input, 'translation reference')
            language = require_key(reference.get('language'), 'reference language')
            revision = require_key(reference.get('revision'), 'reference revision')
            referenced_cue = reference.get('cue')
            if referenced_cue is not None and referenced_cue != occurrence.cue:
                raise InvalidInput(
                    f'Bilingual entry {occurrence.occurrence!r} references the wrong cue')
            referenced_program = reference.get('program')
            if referenced_program is not None and referenced_program != program:
                raise InvalidInput(
                    f'Bilingual entry {occurrence.occurrence!r} references another program')
            if language not in selected_languages:
                raise InvalidInput(
                    f'Language {language!r} is not selected by draft {draft_number}')
            if language in seen_languages:
                raise InvalidInput(
                    f'Bilingual entry {occurrence.occurrence!r} repeats language {language!r}')
            seen_languages.add(language)
            # The fixed caption always resolves against the occurrence's own cue.
            cue_record, translation, beats, source = _load_caption(
                db, program, occurrence.cue, language, revision)
            pair.append((language, revision, translation, beats, source, cue_record))
        if kept not in seen_languages:
            raise InvalidInput(
                f'kept_language {kept!r} must be one of the two fixed translations')
        first, second = pair
        if first[5].window != second[5].window:
            raise InvalidInput(
                f'Bilingual entry {occurrence.occurrence!r} mixes cues with different windows')
        window: BeatWindow = first[5].window
        beats_by_language = {item[0]: item[3] for item in pair}
        planning_items.append(PlanningItem(
            occurrence.occurrence, window,
            bilingual_beats=max(beats_by_language.values()),
            mono_beats=beats_by_language[kept],
            downgradable=downgradable, kept_language=kept,
        ))
        resolved_captions.append({item[0]: item for item in pair})

    try:
        modes = plan_bilingual(tuple(planning_items), max_downgrades)
    except PlanningFailure as failure:
        raise BilingualPlanBlocked(failure, max_downgrades) from failure

    entries = []
    downgrades_used = 0
    for item, mode in zip(resolved_captions, modes):
        if mode.mode == 'monolingual':
            downgrades_used += 1
        languages = (mode.kept_language,) if mode.mode == 'monolingual' else tuple(item)
        captions = tuple(_to_planned_caption(item[language]) for language in languages)
        entries.append(BilingualReleaseEntry(
            mode.occurrence, mode.mode, mode.kept_language, mode.window,
            mode.interval, mode.reading_beats, captions,
        ))
    return BilingualSnapshot(None, draft_number, program, max_downgrades,
                             downgrades_used, tuple(entries))


def _to_planned_caption(resolved: tuple) -> PlannedCaption:
    language, revision, translation, beats, source, _cue = resolved
    return PlannedCaption(language, revision, translation.text, beats, source)
