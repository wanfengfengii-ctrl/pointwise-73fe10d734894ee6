from dataclasses import asdict
import sqlite3

from catalog.validation import ServiceError, require_id, require_room_scene
from floor.receipts import PreparationReceipt, get_preparation, save_preparation


def prepare(db: sqlite3.Connection, *, change_id: str, room: str, scene_id: str) -> dict:
    change_id = require_id(change_id, 'change_id')
    require_room_scene(db, room, scene_id)
    receipt = save_preparation(db, change_id, room, scene_id)
    return {'status': 'prepared', **asdict(receipt)}


def require_preparation(
    db: sqlite3.Connection, preparation_id: int | None, *, change_id: str, room: str, scene_id: str
) -> PreparationReceipt:
    if preparation_id is None:
        raise ServiceError('missing_preparation', f'The request needs a preparation receipt for {room}.')
    if type(preparation_id) is not int or not 0 < preparation_id < 2**63:
        raise ServiceError('invalid_preparation', 'A preparation identifier must be a positive SQLite integer.')
    receipt = get_preparation(db, preparation_id)
    if receipt is None or (receipt.change_id, receipt.room, receipt.scene_id) != (change_id, room, scene_id):
        raise ServiceError('invalid_preparation', 'The receipt must bind this change, hall, and target scene.')
    return receipt
