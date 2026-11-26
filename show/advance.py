import sqlite3

from release.lookup import read_release
from release.snapshots import playable_entries
from show.display_log import DisplayFact, append_display_fact
from show.receipts import AdvanceReceipt, get_receipt, insert_receipt, receipt_matches
from show.session import get_show, next_occurrence, update_show_position


class AdvanceConflict(ValueError):
    def __init__(self, code: str, message: str, **details):
        super().__init__(message)
        self.code = code
        self.details = details


def advance_show(db: sqlite3.Connection, show: int, request: str, expected: str):
    """Record one advance or replay its first success in the caller's write transaction."""
    session = get_show(db, show)
    receipt = get_receipt(db, show, request)
    if receipt is not None:
        if not receipt_matches(receipt, expected):
            raise AdvanceConflict('request_conflict', 'Request number already has other parameters')
        return receipt.response

    release = read_release(db, session.release)
    playable = playable_entries(release)
    selected = next_occurrence(playable, session.position)
    if selected is None:
        raise AdvanceConflict('show_complete', 'No occurrence remains', next_occurrence=None)
    if selected.occurrence != expected:
        raise AdvanceConflict('unexpected_occurrence', 'Expected occurrence is not next',
                              next_occurrence=selected.occurrence)

    fact = DisplayFact(show, session.position + 1, selected)
    following = next_occurrence(playable, fact.display_seq)
    result = {'show': show, 'release': session.release, 'request': request,
              'next_occurrence': None if following is None else following.occurrence,
              **fact.as_dict()}
    append_display_fact(db, fact)
    update_show_position(db, session)
    insert_receipt(db, AdvanceReceipt(show, request, expected, result))
    return result
