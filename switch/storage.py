from contextlib import contextmanager
import sqlite3


@contextmanager
def open_database(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys = ON')
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db: sqlite3.Connection, *, write: bool = False):
    with db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db
