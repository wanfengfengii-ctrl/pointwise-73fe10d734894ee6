from dataclasses import dataclass
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS text_revisions (
    text_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (text_id, revision)
);
"""


@dataclass(frozen=True)
class TextRevision:
    text_id: str
    revision: str
    body: str


def save_text_revision(db: sqlite3.Connection, text: TextRevision) -> None:
    db.execute(
        'INSERT INTO text_revisions VALUES (?, ?, ?) ON CONFLICT(text_id, revision) DO NOTHING',
        (text.text_id, text.revision, text.body),
    )
    if get_text_revision(db, text.text_id, text.revision) != text:
        raise ValueError('text revision already has different content')


def get_text_revision(db: sqlite3.Connection, text_id: str, revision: str) -> TextRevision | None:
    row = db.execute(
        'SELECT text_id, revision, body FROM text_revisions WHERE text_id = ? AND revision = ?',
        (text_id, revision),
    ).fetchone()
    return TextRevision(*row) if row is not None else None
