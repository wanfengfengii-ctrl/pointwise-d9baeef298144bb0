def parse_reading_beats(value) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError('reading_beats must be a positive integer')
    return value


def end_beat(start: int, reading_beats: int) -> int:
    return start + reading_beats
