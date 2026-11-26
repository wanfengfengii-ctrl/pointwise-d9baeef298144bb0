import sqlite3

from release.repository import insert_release
from release.snapshots import ReleaseSnapshot, build_release_snapshot
from timing.layout import TimingTrial, preview_draft


class PublicationBlocked(ValueError):
    def __init__(self, trial: TimingTrial):
        super().__init__(f'Draft {trial.draft} has publication blockers')
        self.trial = trial


def issue_release(db: sqlite3.Connection, draft: int) -> ReleaseSnapshot:
    trial = preview_draft(db, draft)
    if not trial.publishable:
        raise PublicationBlocked(trial)
    return insert_release(db, build_release_snapshot(trial))
