from dataclasses import dataclass

from inputs import InvalidInput, require_key, require_object


@dataclass(frozen=True, slots=True)
class LanguageSelection:
    language: str
    required: bool


def parse_language_selection(value) -> tuple[LanguageSelection, ...]:
    choices = require_object(value, 'languages')
    selections = []
    for key, required in choices.items():
        language = require_key(key, 'selected language')
        if type(required) is not bool:
            raise InvalidInput(f'Language {language!r} must specify true or false')
        selections.append(LanguageSelection(language, required))
    return tuple(selections)


def classify_caption(selection: LanguageSelection, text: str | None) -> str:
    if text is not None and text.strip():
        return 'ready'
    return 'required_translation' if selection.required else 'skipped'
