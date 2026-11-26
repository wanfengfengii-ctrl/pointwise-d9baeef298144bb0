from dataclasses import dataclass

from inputs import InvalidInput, require_array, require_key, require_object


@dataclass(frozen=True, slots=True)
class TranslationReference:
    program: str
    cue: str
    language: str
    revision: str

    @classmethod
    def from_input(cls, value):
        data = require_object(value, 'translation reference')
        return cls(require_key(data.get('program'), 'reference program'),
                   require_key(data.get('cue'), 'reference cue'),
                   require_key(data.get('language'), 'reference language'),
                   require_key(data.get('revision'), 'reference revision'))


@dataclass(frozen=True, slots=True)
class DraftOccurrence:
    occurrence: str
    cue: str
    language: str
    translation: TranslationReference | None


def build_occurrence_sequence(value) -> tuple[DraftOccurrence, ...]:
    seen = set()
    sequence = []
    for item in require_array(value, 'occurrences'):
        data = require_object(item, 'occurrence')
        occurrence = require_key(data.get('occurrence'), 'occurrence number')
        if occurrence in seen:
            raise InvalidInput(f'Duplicate occurrence {occurrence!r}')
        cue = require_key(data.get('cue'), 'occurrence cue')
        language = require_key(data.get('language'), 'occurrence language')
        reference_input = data.get('translation')
        reference = None if reference_input is None else TranslationReference.from_input(reference_input)
        sequence.append(DraftOccurrence(occurrence, cue, language, reference))
        seen.add(occurrence)
    return tuple(sequence)
