from collections.abc import Callable
from dataclasses import dataclass
import sqlite3

from catalog.rooms import ROOM_ORDER
from catalog.validation import ScenePair, ServiceError, require_id, require_room
from floor.execution import finalize_independent_room, finalize_joint_rooms
from floor.preparation import require_preparation
from floor.receipts import ExecutionReceipt, confirm_execution, get_round_executions


SCHEMA = """
CREATE TABLE IF NOT EXISTS changes (
    change_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL CHECK (mode IN ('joint', 'independent')),
    before_jia TEXT NOT NULL REFERENCES scenes(scene_id),
    before_yi TEXT NOT NULL REFERENCES scenes(scene_id),
    target_jia TEXT NOT NULL REFERENCES scenes(scene_id),
    target_yi TEXT NOT NULL REFERENCES scenes(scene_id),
    prep_jia INTEGER REFERENCES preparations(preparation_id),
    prep_yi INTEGER REFERENCES preparations(preparation_id)
);
CREATE TABLE IF NOT EXISTS joint_decisions (
    change_id TEXT PRIMARY KEY REFERENCES changes(change_id),
    decision_id TEXT NOT NULL UNIQUE,
    applied INTEGER NOT NULL CHECK (applied IN (0, 1)),
    confirmed INTEGER NOT NULL CHECK (confirmed IN (0, 1))
);
"""


@dataclass(frozen=True)
class ChangeRequest:
    change_id: str
    before: ScenePair
    target: ScenePair
    mode: str
    preparations: tuple[int | None, int | None]

    def requires_preparation(self, index: int) -> bool:
        return self.mode == 'joint' or self.before[index] != self.target[index]


@dataclass(frozen=True)
class JointDecision:
    change_id: str
    decision_id: str
    applied: bool
    confirmed: bool


def insert_change_request(db: sqlite3.Connection, request: ChangeRequest) -> None:
    db.execute(
        'INSERT INTO changes VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        (request.change_id, request.mode, *request.before, *request.target, *request.preparations),
    )


def get_change_request(db: sqlite3.Connection, change_id: str) -> ChangeRequest | None:
    row = db.execute('SELECT * FROM changes WHERE change_id = ?', (change_id,)).fetchone()
    if row is None:
        return None
    return ChangeRequest(
        row['change_id'], (row['before_jia'], row['before_yi']), (row['target_jia'], row['target_yi']),
        row['mode'], (row['prep_jia'], row['prep_yi']),
    )


def require_change_request(db: sqlite3.Connection, change_id: str) -> ChangeRequest:
    request = get_change_request(db, require_id(change_id, 'change_id'))
    if request is None:
        raise ServiceError('change_not_found', 'The change identifier is unknown.', 404)
    return request


def find_unfinished_change(db: sqlite3.Connection) -> str | None:
    row = db.execute(
        'SELECT c.change_id FROM changes c WHERE '
        '(SELECT COUNT(*) FROM execution_receipts e WHERE e.change_id = c.change_id) < 2 '
        'ORDER BY c.change_id LIMIT 1'
    ).fetchone()
    return row[0] if row is not None else None


def get_joint_decision(db: sqlite3.Connection, change_id: str) -> JointDecision | None:
    row = db.execute(
        'SELECT change_id, decision_id, applied, confirmed FROM joint_decisions WHERE change_id = ?',
        (change_id,),
    ).fetchone()
    if row is None:
        return None
    return JointDecision(row[0], row[1], bool(row[2]), bool(row[3]))


def verify_room_preparation(db: sqlite3.Connection, request: ChangeRequest, index: int) -> None:
    preparation_id = request.preparations[index]
    if request.requires_preparation(index) or preparation_id is not None:
        require_preparation(
            db, preparation_id, change_id=request.change_id,
            room=ROOM_ORDER[index], scene_id=request.target[index],
        )


def _require_flags(apply_target: bool, confirmed: bool) -> None:
    if type(apply_target) is not bool or type(confirmed) is not bool:
        raise ServiceError('invalid_decision', 'The target selection and confirmation flags must be booleans.')


def commit_joint_decision(
    db: sqlite3.Connection, change_id: str, *, apply_target: bool, confirmed: bool = True,
    after_first_room: Callable[[], None] | None = None,
) -> JointDecision:
    _require_flags(apply_target, confirmed)
    request = require_change_request(db, change_id)
    if request.mode != 'joint':
        raise ServiceError('change_mode_conflict', 'This round uses independent decisions.', 409)
    previous = get_joint_decision(db, change_id)
    if previous is not None:
        if previous.applied != apply_target:
            raise ServiceError('decision_conflict', 'The joint decision is already fixed.', 409)
        return previous
    for index in range(len(ROOM_ORDER)):
        verify_room_preparation(db, request, index)
    decision = JointDecision(change_id, f'joint:{change_id}', apply_target, confirmed)
    db.execute(
        'INSERT INTO joint_decisions VALUES (?, ?, ?, ?)',
        (change_id, decision.decision_id, decision.applied, decision.confirmed),
    )
    finalize_joint_rooms(
        db, change_id=change_id, decision_id=decision.decision_id, before=request.before,
        target=request.target, apply_target=apply_target, confirmed=confirmed, after_first_room=after_first_room,
    )
    return decision


def commit_independent_room(
    db: sqlite3.Connection, change_id: str, room: str, *, apply_target: bool, confirmed: bool = True,
) -> ExecutionReceipt:
    _require_flags(apply_target, confirmed)
    request = require_change_request(db, change_id)
    if request.mode != 'independent':
        raise ServiceError('change_mode_conflict', 'This round uses a joint decision.', 409)
    index = ROOM_ORDER.index(require_room(room))
    for previous in get_round_executions(db, change_id):
        if previous.room == room:
            if previous.applied != apply_target:
                raise ServiceError('decision_conflict', 'The hall decision is already fixed.', 409)
            return previous
    verify_room_preparation(db, request, index)
    return finalize_independent_room(
        db, change_id=change_id, room=room, decision_id=f'independent:{room}:{change_id}',
        before=request.before[index], target=request.target[index], apply_target=apply_target, confirmed=confirmed,
    )


def confirm_change(db: sqlite3.Connection, change_id: str, room: str | None = None) -> None:
    request = require_change_request(db, change_id)
    receipts = get_round_executions(db, change_id)
    if room is not None:
        require_room(room)
    if request.mode == 'joint':
        if room is not None:
            raise ServiceError('change_mode_conflict', 'A joint decision is confirmed for both halls together.', 409)
        if get_joint_decision(db, change_id) is None or len(receipts) != len(ROOM_ORDER):
            raise ServiceError('execution_pending', 'The joint result has not been executed.', 409)
        db.execute('UPDATE joint_decisions SET confirmed = 1 WHERE change_id = ?', (change_id,))
    elif room is not None:
        receipts = tuple(receipt for receipt in receipts if receipt.room == room)
        if not receipts:
            raise ServiceError('execution_pending', 'The requested hall result has not been executed.', 409)
    elif len(receipts) != len(ROOM_ORDER):
        raise ServiceError('execution_pending', 'Both hall results must exist for batch confirmation.', 409)
    for receipt in receipts:
        confirm_execution(db, receipt)
