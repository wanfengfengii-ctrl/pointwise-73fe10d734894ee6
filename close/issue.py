from dataclasses import dataclass
import json
import sqlite3

from catalog.validation import ServiceError, require_id
from close.checks import check_shift_sources
from close.provenance import build_shift_contents
from close.reconcile import collect_shift_sources


SCHEMA = """
CREATE TABLE IF NOT EXISTS shifts (
    shift_id TEXT PRIMARY KEY,
    change_ids TEXT NOT NULL,
    contents TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class ShiftRecord:
    shift_id: str
    change_ids: tuple[str, ...]
    rounds: list[dict]

    def public_record(self) -> dict:
        return {
            'status': 'frozen', 'shift_id': self.shift_id,
            'change_ids': list(self.change_ids), 'rounds': self.rounds,
        }


def get_frozen_shift(db: sqlite3.Connection, shift_id: str) -> ShiftRecord | None:
    row = db.execute('SELECT change_ids, contents FROM shifts WHERE shift_id = ?', (shift_id,)).fetchone()
    if row is None:
        return None
    return ShiftRecord(shift_id, tuple(json.loads(row[0])), json.loads(row[1]))


def _require_scope(change_ids) -> tuple[str, ...]:
    if not isinstance(change_ids, list) or not change_ids:
        raise ServiceError('invalid_shift_scope', 'Supply a nonempty array of change identifiers.')
    scope = tuple(sorted(require_id(change_id, 'change_id') for change_id in change_ids))
    if len(scope) != len(set(scope)):
        raise ServiceError('invalid_shift_scope', 'List each change identifier once.')
    return scope


def close_shift(db: sqlite3.Connection, *, shift_id: str, change_ids: list) -> dict:
    shift_id = require_id(shift_id, 'shift_id')
    scope = _require_scope(change_ids)
    previous = get_frozen_shift(db, shift_id)
    if previous is not None:
        if previous.change_ids != scope:
            raise ServiceError('shift_conflict', 'This shift identifier is frozen with a different scope.', 409)
        return previous.public_record()
    sources = collect_shift_sources(db, scope)
    waiting = check_shift_sources(sources)
    if waiting:
        return {'status': 'pending', 'shift_id': shift_id, 'waiting': list(waiting)}
    record = ShiftRecord(shift_id, scope, build_shift_contents(sources))
    db.execute(
        'INSERT INTO shifts VALUES (?, ?, ?)',
        (shift_id, json.dumps(scope, ensure_ascii=False), json.dumps(record.rounds, ensure_ascii=False)),
    )
    return record.public_record()
