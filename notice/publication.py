from dataclasses import asdict, dataclass
import sqlite3

from catalog.validation import require_text_revision
from notice.intake import NoticeRequest, bind_notice_request
from notice.qualification import qualify_notice


SCHEMA = """
CREATE TABLE IF NOT EXISTS publications (
    notice_id TEXT PRIMARY KEY REFERENCES notice_requests(notice_id),
    change_id TEXT NOT NULL REFERENCES changes(change_id),
    text_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    body TEXT NOT NULL,
    FOREIGN KEY (text_id, revision) REFERENCES text_revisions(text_id, revision)
);
CREATE INDEX IF NOT EXISTS publications_by_change ON publications(change_id, notice_id);
"""


@dataclass(frozen=True)
class Publication:
    notice_id: str
    change_id: str
    text_id: str
    revision: str
    body: str

    def public_record(self) -> dict:
        return {'status': 'published', **asdict(self)}


def get_publication(db: sqlite3.Connection, notice_id: str) -> Publication | None:
    row = db.execute(
        'SELECT notice_id, change_id, text_id, revision, body FROM publications WHERE notice_id = ?',
        (notice_id,),
    ).fetchone()
    return Publication(*row) if row is not None else None


def list_publications_for_changes(db: sqlite3.Connection, change_ids: tuple[str, ...]) -> tuple[Publication, ...]:
    publications = []
    for change_id in change_ids:
        rows = db.execute(
            'SELECT notice_id, change_id, text_id, revision, body FROM publications '
            'WHERE change_id = ? ORDER BY notice_id', (change_id,),
        )
        publications.extend(Publication(*row) for row in rows)
    return tuple(publications)


def _set_status(db: sqlite3.Connection, notice_id: str, status: str) -> None:
    db.execute('UPDATE notice_requests SET status = ? WHERE notice_id = ?', (status, notice_id))


def commit_first_publication(db: sqlite3.Connection, request: NoticeRequest) -> Publication:
    previous = get_publication(db, request.notice_id)
    if previous is not None:
        return previous
    text = require_text_revision(db, request.text_id, request.revision)
    publication = Publication(request.notice_id, request.change_id, text.text_id, text.revision, text.body)
    db.execute(
        'INSERT INTO publications VALUES (?, ?, ?, ?, ?)',
        (publication.notice_id, publication.change_id, publication.text_id, publication.revision, publication.body),
    )
    _set_status(db, request.notice_id, 'published')
    return publication


def _rejected(request: NoticeRequest) -> dict:
    return {
        'status': 'rejected', 'notice_id': request.notice_id, 'change_id': request.change_id,
        'code': 'notice_not_applicable', 'message': 'The notice applies to none of the possible formal outcomes.',
    }


def apply_notice(
    db: sqlite3.Connection, *, notice_id: str, change_id: str, text_id: str, revision: str, applies_to: list,
) -> dict:
    request = bind_notice_request(
        db, notice_id=notice_id, change_id=change_id, text_id=text_id, revision=revision, applies_to=applies_to,
    )
    publication = get_publication(db, request.notice_id)
    if publication is not None:
        return publication.public_record()
    if request.status == 'rejected':
        return _rejected(request)
    qualification = qualify_notice(db, request)
    if qualification.status == 'published':
        return commit_first_publication(db, request).public_record()
    if qualification.status == 'rejected':
        _set_status(db, request.notice_id, 'rejected')
        return _rejected(request)
    return {'status': 'pending', 'notice_id': request.notice_id, 'change_id': request.change_id}
