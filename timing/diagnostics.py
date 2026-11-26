from collections.abc import Iterable
from dataclasses import dataclass

from timing.windows import BeatWindow


@dataclass(frozen=True, slots=True)
class TimingDiagnostic:
    occurrence: str
    code: str
    window: BeatWindow | None
    interval: tuple[int, int] | None

    def as_dict(self):
        return {'occurrence': self.occurrence, 'code': self.code,
                'window': None if self.window is None else self.window.as_list(),
                'interval': None if self.interval is None else list(self.interval)}


def make_timing_diagnostic(occurrence: str, code: str, window: BeatWindow | None,
                           interval: tuple[int, int] | None = None) -> TimingDiagnostic:
    return TimingDiagnostic(occurrence, code, window, interval)


def has_blocking_diagnostics(diagnostics: Iterable[TimingDiagnostic]) -> bool:
    return any(True for _ in diagnostics)
