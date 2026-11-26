import sqlite3

from close.eligibility import is_display_complete
from close.excerpts import CloseExcerpt, get_excerpt_by_show, insert_excerpt
from release.lookup import read_release
from show.display_log import list_display_facts
from show.session import get_show


class CloseIncomplete(ValueError):
    pass


def finish_show(db: sqlite3.Connection, show: int) -> CloseExcerpt:
    session = get_show(db, show)
    existing = get_excerpt_by_show(db, show)
    if existing is not None:
        return existing
    release = read_release(db, session.release)
    facts = list_display_facts(db, show)
    if not is_display_complete(session, release, facts):
        raise CloseIncomplete(f'Show {show} does not have a complete display log')
    return insert_excerpt(db, show, session.release, release.draft, facts)
