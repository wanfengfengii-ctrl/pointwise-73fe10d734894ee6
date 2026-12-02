from collections.abc import Callable
import sqlite3

from catalog.rooms import ROOM_ORDER
from catalog.validation import ScenePair, ServiceError
from floor.current import get_current_scene, set_current_scene
from floor.receipts import ExecutionReceipt, save_execution


def _record_execution(
    db: sqlite3.Connection, *, change_id: str, room: str, decision_id: str,
    before: str, target: str, apply_target: bool, confirmed: bool,
) -> ExecutionReceipt:
    after = target if apply_target else before
    set_current_scene(db, room, before, after)
    receipt = ExecutionReceipt(
        f'execution:{room}:{change_id}', change_id, room, decision_id,
        before, after, apply_target, confirmed,
    )
    save_execution(db, receipt)
    return receipt


def finalize_joint_rooms(
    db: sqlite3.Connection, *, change_id: str, decision_id: str, before: ScenePair,
    target: ScenePair, apply_target: bool, confirmed: bool,
    after_first_room: Callable[[], None] | None = None,
) -> None:
    for room, expected in zip(ROOM_ORDER, before):
        if get_current_scene(db, room) != expected:
            raise ServiceError('current_scene_conflict', f'The formal scene in {room} differs from the request.', 409)
    for index, room in enumerate(ROOM_ORDER):
        _record_execution(
            db, change_id=change_id, room=room, decision_id=decision_id, before=before[index],
            target=target[index], apply_target=apply_target, confirmed=confirmed,
        )
        if index == 0 and after_first_room is not None:
            after_first_room()


def finalize_independent_room(
    db: sqlite3.Connection, *, change_id: str, room: str, decision_id: str,
    before: str, target: str, apply_target: bool, confirmed: bool,
) -> ExecutionReceipt:
    return _record_execution(
        db, change_id=change_id, room=room, decision_id=decision_id, before=before,
        target=target, apply_target=apply_target, confirmed=confirmed,
    )
