from dataclasses import dataclass, field
import json
import sqlite3

from catalog.validation import ScenePair, ServiceError, require_id, require_pair, require_scene, require_text_revision
from switch.decision import require_change_request


SCHEMA = """
CREATE TABLE IF NOT EXISTS notice_requests (
    notice_id TEXT PRIMARY KEY,
    change_id TEXT NOT NULL REFERENCES changes(change_id),
    text_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    applies_to TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'rejected', 'published')),
    FOREIGN KEY (text_id, revision) REFERENCES text_revisions(text_id, revision)
);
"""


@dataclass(frozen=True)
class NoticeRequest:
    notice_id: str
    change_id: str
    text_id: str
    revision: str
    applies_to: frozenset[ScenePair]
    status: str = field(default='pending', compare=False)


def get_notice_request(db: sqlite3.Connection, notice_id: str) -> NoticeRequest | None:
    row = db.execute('SELECT * FROM notice_requests WHERE notice_id = ?', (notice_id,)).fetchone()
    if row is None:
        return None
    pairs = frozenset(tuple(pair) for pair in json.loads(row['applies_to']))
    return NoticeRequest(row['notice_id'], row['change_id'], row['text_id'], row['revision'], pairs, row['status'])


def bind_notice_request(
    db: sqlite3.Connection, *, notice_id: str, change_id: str, text_id: str, revision: str, applies_to: list,
) -> NoticeRequest:
    if not isinstance(applies_to, list):
        raise ServiceError('invalid_applicability', 'applies_to must be an array of scene pairs.')
    request = NoticeRequest(
        require_id(notice_id, 'notice_id'), require_id(change_id, 'change_id'),
        require_id(text_id, 'text_id'), require_id(revision, 'revision'),
        frozenset(require_pair(pair, 'applies_to') for pair in applies_to),
    )
    previous = get_notice_request(db, request.notice_id)
    if previous is not None:
        if previous != request:
            raise ServiceError('notice_conflict', 'This notice identifier is bound to different parameters.', 409)
        return previous
    require_change_request(db, request.change_id)
    require_text_revision(db, request.text_id, request.revision)
    for scene_id in sorted({scene for pair in request.applies_to for scene in pair}):
        require_scene(db, scene_id)
    db.execute(
        'INSERT INTO notice_requests VALUES (?, ?, ?, ?, ?, ?)',
        (request.notice_id, request.change_id, request.text_id, request.revision,
         json.dumps(sorted(request.applies_to), ensure_ascii=False), request.status),
    )
    return request
