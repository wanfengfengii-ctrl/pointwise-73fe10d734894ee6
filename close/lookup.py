import sqlite3

from catalog.validation import ServiceError, require_id
from close.issue import get_frozen_shift


def read_shift(db: sqlite3.Connection, shift_id: str) -> dict:
    record = get_frozen_shift(db, require_id(shift_id, 'shift_id'))
    if record is None:
        raise ServiceError('shift_not_frozen', 'No frozen shift exists for this identifier.', 404)
    return record.public_record()
