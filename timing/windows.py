from dataclasses import dataclass

from inputs import InvalidInput


@dataclass(frozen=True, slots=True)
class BeatWindow:
    start: int
    end: int

    def as_list(self) -> list[int]:
        return [self.start, self.end]


def parse_window(value) -> BeatWindow:
    if not isinstance(value, list) or len(value) != 2:
        raise InvalidInput('window must be a pair of integer beats')
    start, end = value
    if type(start) is not int or type(end) is not int or start >= end:
        raise InvalidInput('window must have integer endpoints with start less than end')
    return BeatWindow(start, end)


def next_start_beat(window: BeatWindow, previous_end: int | None) -> int:
    return window.start if previous_end is None else max(window.start, previous_end)


def fits_window(window: BeatWindow, start: int, end: int) -> bool:
    return window.start <= start < end <= window.end
