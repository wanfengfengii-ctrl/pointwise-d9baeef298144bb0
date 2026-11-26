from dataclasses import asdict, dataclass

from catalog.sources import SourceReference
from timing.layout import TimingTrial


@dataclass(frozen=True, slots=True)
class ReleaseEntry:
    occurrence: str
    status: str
    source: SourceReference
    window: tuple[int, int]
    text: str | None
    reading_beats: int | None
    interval: tuple[int, int] | None

    def as_dict(self):
        return {'occurrence': self.occurrence, 'status': self.status,
                'source': asdict(self.source), 'window': list(self.window),
                'text': self.text, 'reading_beats': self.reading_beats,
                'interval': None if self.interval is None else list(self.interval)}

    @classmethod
    def from_dict(cls, data):
        interval = data['interval']
        return cls(data['occurrence'], data['status'], SourceReference(**data['source']),
                   tuple(data['window']), data['text'], data['reading_beats'],
                   None if interval is None else tuple(interval))


@dataclass(frozen=True, slots=True)
class ReleaseSnapshot:
    release: int | None
    draft: int
    program: str
    entries: tuple[ReleaseEntry, ...]

    def as_dict(self):
        return {'release': self.release, 'draft': self.draft, 'program': self.program,
                'entries': [entry.as_dict() for entry in self.entries]}


def build_release_snapshot(trial: TimingTrial) -> ReleaseSnapshot:
    if not trial.publishable:
        raise ValueError('A blocked trial cannot form a release snapshot')
    entries = tuple(
        ReleaseEntry(item.occurrence, item.status, item.source,
                     (item.window.start, item.window.end), item.text,
                     item.reading_beats, item.interval)
        for item in trial.entries
    )
    return ReleaseSnapshot(None, trial.draft, trial.program, entries)


def playable_entries(snapshot) -> tuple:
    """Playable frozen entries for either a mono or a bilingual release."""
    if isinstance(snapshot, ReleaseSnapshot):
        return tuple(entry for entry in snapshot.entries if entry.status == 'ready')
    from bilingual.snapshots import playable_bilingual_entries
    return playable_bilingual_entries(snapshot)
