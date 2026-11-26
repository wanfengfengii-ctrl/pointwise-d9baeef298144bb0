from dataclasses import asdict, dataclass

from catalog.sources import SourceReference


@dataclass(frozen=True, slots=True)
class PlannedCaption:
    """One fixed translation actually adopted inside a bilingual group."""
    language: str
    revision: str
    text: str
    reading_beats: int
    source: SourceReference

    def as_dict(self):
        return {'language': self.language, 'revision': self.revision, 'text': self.text,
                'reading_beats': self.reading_beats, 'source': asdict(self.source)}

    @classmethod
    def from_dict(cls, data):
        return cls(data['language'], data['revision'], data['text'], data['reading_beats'],
                   SourceReference(**data['source']))


@dataclass(frozen=True, slots=True)
class BilingualReleaseEntry:
    """Frozen group of one occurrence: either two captions (bilingual) or one (mono)."""
    occurrence: str
    mode: str  # "bilingual" or "monolingual"
    kept_language: str
    window: tuple[int, int]
    interval: tuple[int, int]
    reading_beats: int
    captions: tuple[PlannedCaption, ...]

    @property
    def status(self) -> str:
        return 'ready'

    @property
    def source(self):
        """Bilingual groups verify both routes through :meth:`captions`."""
        if len(self.captions) == 1:
            return self.captions[0].source
        return tuple(caption.source for caption in self.captions)

    def as_dict(self):
        return {'kind': 'bilingual_entry', 'occurrence': self.occurrence, 'status': 'ready',
                'mode': self.mode, 'kept_language': self.kept_language,
                'window': list(self.window), 'interval': list(self.interval),
                'reading_beats': self.reading_beats,
                'languages': [caption.language for caption in self.captions],
                'captions': [caption.as_dict() for caption in self.captions]}

    @classmethod
    def from_dict(cls, data):
        return cls(data['occurrence'], data['mode'], data['kept_language'],
                   tuple(data['window']), tuple(data['interval']), data['reading_beats'],
                   tuple(PlannedCaption.from_dict(item) for item in data['captions']))


@dataclass(frozen=True, slots=True)
class BilingualSnapshot:
    release: int | None
    draft: int
    program: str
    max_downgrades: int
    downgrades_used: int
    entries: tuple[BilingualReleaseEntry, ...]

    def as_dict(self):
        return {'kind': 'bilingual', 'release': self.release, 'draft': self.draft,
                'program': self.program, 'max_downgrades': self.max_downgrades,
                'downgrades_used': self.downgrades_used,
                'entries': [entry.as_dict() for entry in self.entries]}

    @classmethod
    def from_dict(cls, release, draft, program, max_downgrades, downgrades_used, entries):
        return cls(release, draft, program, max_downgrades, downgrades_used,
                   tuple(BilingualReleaseEntry.from_dict(item) for item in entries))


def playable_bilingual_entries(snapshot: BilingualSnapshot) -> tuple[BilingualReleaseEntry, ...]:
    """Every fixed bilingual group forms exactly one actual first execution."""
    return snapshot.entries
