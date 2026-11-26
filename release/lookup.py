import sqlite3

from release.repository import load_release
from release.snapshots import ReleaseSnapshot


class UnknownRelease(LookupError):
    pass


def read_release(db: sqlite3.Connection, release: int) -> ReleaseSnapshot:
    snapshot = load_release(db, release)
    if snapshot is None:
        raise UnknownRelease(f'Unknown release {release}')
    return snapshot
