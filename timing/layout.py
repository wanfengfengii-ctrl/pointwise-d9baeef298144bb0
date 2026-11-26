from dataclasses import asdict, dataclass
import sqlite3

from catalog.sources import SourceReference
from draft.references import resolve_occurrences
from draft.revisions import get_draft
from timing.diagnostics import TimingDiagnostic, has_blocking_diagnostics, make_timing_diagnostic
from timing.durations import end_beat, parse_reading_beats
from timing.windows import BeatWindow, fits_window, next_start_beat


@dataclass(frozen=True, slots=True)
class TrialEntry:
    occurrence: str
    status: str
    source: SourceReference | None
    window: BeatWindow | None
    text: str | None
    reading_beats: int | None
    interval: tuple[int, int] | None

    def as_dict(self):
        return {'occurrence': self.occurrence, 'status': self.status,
                'source': None if self.source is None else asdict(self.source),
                'window': None if self.window is None else self.window.as_list(),
                'text': self.text, 'reading_beats': self.reading_beats,
                'interval': None if self.interval is None else list(self.interval)}


@dataclass(frozen=True, slots=True)
class TimingTrial:
    draft: int
    program: str
    entries: tuple[TrialEntry, ...]
    diagnostics: tuple[TimingDiagnostic, ...]

    @property
    def publishable(self) -> bool:
        return not has_blocking_diagnostics(self.diagnostics)

    def as_dict(self):
        return {'draft': self.draft, 'program': self.program,
                'entries': [entry.as_dict() for entry in self.entries],
                'diagnostics': [item.as_dict() for item in self.diagnostics],
                'publishable': self.publishable}


def preview_draft(db: sqlite3.Connection, draft_number: int) -> TimingTrial:
    draft = get_draft(db, draft_number)
    resolved = resolve_occurrences(db, draft.program, draft.languages, draft.occurrences)
    previous_end = None
    entries = []
    diagnostics = []
    for item in resolved:
        status = item.status
        interval = None
        beats = None
        problem = None
        if status == 'ready':
            try:
                beats = parse_reading_beats(item.reading_beats)
            except ValueError:
                problem = 'invalid_reading_beats'
            else:
                start = next_start_beat(item.window, previous_end)
                end = end_beat(start, beats)
                interval = (start, end)
                previous_end = end
                if not fits_window(item.window, start, end):
                    problem = 'outside_window'
        elif status != 'skipped':
            problem = status
        if problem is not None:
            status = 'blocked'
            diagnostics.append(make_timing_diagnostic(item.occurrence, problem, item.window, interval))
        entries.append(TrialEntry(item.occurrence, status, item.source, item.window,
                                  item.text, beats, interval))
    return TimingTrial(draft.draft, draft.program, tuple(entries), tuple(diagnostics))
