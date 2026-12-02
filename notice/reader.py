import sqlite3

from catalog.validation import ServiceError, require_id
from notice.publication import Publication, get_publication, list_publications_for_changes


def read_notice(db: sqlite3.Connection, notice_id: str) -> dict:
    publication = get_publication(db, require_id(notice_id, 'notice_id'))
    if publication is None:
        raise ServiceError('notice_not_published', 'No public notice exists for this identifier.', 404)
    return publication.public_record()


def list_published_for_changes(db: sqlite3.Connection, change_ids: tuple[str, ...]) -> tuple[Publication, ...]:
    return list_publications_for_changes(db, change_ids)
