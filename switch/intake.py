from collections.abc import Callable
import sqlite3

from catalog.rooms import ROOM_ORDER
from catalog.validation import ServiceError, require_fields, require_id, require_pair, require_room_scene, require_scene
from floor.current import get_current_scene
from floor.receipts import get_round_executions
from switch.decision import (
    ChangeRequest, commit_independent_room, commit_joint_decision, find_unfinished_change,
    get_change_request, get_joint_decision, insert_change_request, verify_room_preparation,
)
from switch.lookup import change_status
from switch.storage import transaction


DISPATCH_MODES = ('automatic', 'manual', 'held')


def _parse_request(change_id, before, target, mode, preparations) -> ChangeRequest:
    if mode not in ('joint', 'independent'):
        raise ServiceError('invalid_mode', 'Use joint or independent mode.')
    require_fields(preparations, (), ROOM_ORDER)
    receipt_ids = []
    for room in ROOM_ORDER:
        if room in preparations:
            value = preparations[room]
            if type(value) is not int or not 0 < value < 2**63:
                raise ServiceError('invalid_preparation', 'A preparation identifier must be a positive SQLite integer.')
            receipt_ids.append(value)
        else:
            receipt_ids.append(None)
    return ChangeRequest(
        require_id(change_id, 'change_id'), require_pair(before, 'before'), require_pair(target, 'target'),
        mode, (receipt_ids[0], receipt_ids[1]),
    )


def _accept(db: sqlite3.Connection, request: ChangeRequest) -> None:
    previous = get_change_request(db, request.change_id)
    if previous is not None:
        if previous != request:
            raise ServiceError('change_conflict', 'This change identifier is bound to different parameters.', 409)
        return
    if find_unfinished_change(db) is not None:
        raise ServiceError('change_in_progress', 'Complete the current physical change before accepting a new round.', 409)
    for index, room in enumerate(ROOM_ORDER):
        before, target = request.before[index], request.target[index]
        require_scene(db, before)
        if get_current_scene(db, room) != before:
            raise ServiceError('current_scene_conflict', f'The formal scene in {room} differs from the request.', 409)
        if request.requires_preparation(index) or request.preparations[index] is not None:
            require_room_scene(db, room, target)
        verify_room_preparation(db, request, index)
    insert_change_request(db, request)


def _dispatch(
    db: sqlite3.Connection, request: ChangeRequest, *, confirmed: bool,
    after_first_room: Callable[[], None] | None,
) -> None:
    if request.mode == 'joint':
        with transaction(db, write=True):
            if get_joint_decision(db, request.change_id) is None:
                commit_joint_decision(
                    db, request.change_id, apply_target=True, confirmed=confirmed,
                    after_first_room=after_first_room,
                )
        return
    for room in ROOM_ORDER:
        with transaction(db, write=True):
            executions = get_round_executions(db, request.change_id)
            if all(receipt.room != room for receipt in executions):
                commit_independent_room(db, request.change_id, room, apply_target=True, confirmed=confirmed)


def change(
    db: sqlite3.Connection, *, change_id: str, before: list, target: list, mode: str, preparations: dict,
    dispatch: str = 'automatic', after_first_room: Callable[[], None] | None = None,
) -> dict:
    if dispatch not in DISPATCH_MODES:
        raise ValueError('unknown floor dispatch mode')
    request = _parse_request(change_id, before, target, mode, preparations)
    with transaction(db, write=True):
        _accept(db, request)
    if dispatch != 'manual':
        _dispatch(db, request, confirmed=dispatch == 'automatic', after_first_room=after_first_room)
    with transaction(db):
        return change_status(db, change_id)
