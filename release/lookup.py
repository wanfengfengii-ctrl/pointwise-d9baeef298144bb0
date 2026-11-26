import sqlite3

from bilingual.repository import load_bilingual_release
from release.repository import load_release, load_release_header
from release.snapshots import ReleaseSnapshot


class UnknownRelease(LookupError):
    pass


def read_release(db: sqlite3.Connection, release: int):
    """Return the frozen mono snapshot or the frozen bilingual snapshot."""
    if load_release_header(db, release) is None:
        raise UnknownRelease(f'Unknown release {release}')
    bilingual = load_bilingual_release(db, release)
    if bilingual is not None:
        return bilingual
    snapshot = load_release(db, release)
    if snapshot is None:
        raise UnknownRelease(f'Unknown release {release}')
    return snapshot
