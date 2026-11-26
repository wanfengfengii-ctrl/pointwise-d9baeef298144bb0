import sqlite3

from close.excerpts import CloseExcerpt, load_excerpt


class UnknownExcerpt(LookupError):
    pass


def read_excerpt(db: sqlite3.Connection, excerpt: int) -> CloseExcerpt:
    result = load_excerpt(db, excerpt)
    if result is None:
        raise UnknownExcerpt(f'Unknown excerpt {excerpt}')
    return result
