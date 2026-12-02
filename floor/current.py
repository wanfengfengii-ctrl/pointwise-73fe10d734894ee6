import sqlite3

from catalog.validation import ServiceError, require_room, require_room_scene


SCHEMA = """
CREATE TABLE IF NOT EXISTS current_scenes (
    room TEXT PRIMARY KEY CHECK (room IN ('jia', 'yi')),
    scene_id TEXT NOT NULL REFERENCES scenes(scene_id)
);
"""


def get_current_scene(db: sqlite3.Connection, room: str) -> str | None:
    row = db.execute('SELECT scene_id FROM current_scenes WHERE room = ?', (require_room(room),)).fetchone()
    return row[0] if row is not None else None


def set_current_scene(db: sqlite3.Connection, room: str, before: str, after: str) -> None:
    updated = db.execute(
        'UPDATE current_scenes SET scene_id = ? WHERE room = ? AND scene_id = ?',
        (after, room, before),
    )
    if updated.rowcount != 1:
        raise ServiceError('current_scene_conflict', f'The formal scene in {room} differs from the request.', 409)


def initialize_room_if_absent(db: sqlite3.Connection, room: str, scene_id: str) -> None:
    if get_current_scene(db, room) is None:
        require_room_scene(db, room, scene_id)
        db.execute('INSERT INTO current_scenes VALUES (?, ?)', (room, scene_id))
