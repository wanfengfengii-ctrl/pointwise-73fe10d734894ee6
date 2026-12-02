from dataclasses import dataclass
import sqlite3

from catalog.validation import ScenePair
from notice.intake import NoticeRequest
from switch.lookup import read_notice_basis


@dataclass(frozen=True)
class NoticeQualification:
    status: str
    considered: frozenset[ScenePair]


def qualify_notice(db: sqlite3.Connection, request: NoticeRequest) -> NoticeQualification:
    basis = read_notice_basis(db, request.change_id)
    possible = basis.pairs if basis.change_id == request.change_id else frozenset()
    if not possible:
        return NoticeQualification('pending', possible)
    if possible <= request.applies_to:
        return NoticeQualification('published', possible)
    if possible.isdisjoint(request.applies_to):
        return NoticeQualification('rejected', possible)
    return NoticeQualification('pending', possible)
