import sqlite3


ROOM_ORDER = ('jia', 'yi')

SCHEMA = """
CREATE TABLE IF NOT EXISTS scene_rooms (
    scene_id TEXT NOT NULL REFERENCES scenes(scene_id),
    room TEXT NOT NULL CHECK (room IN ('jia', 'yi')),
    PRIMARY KEY (scene_id, room)
);
"""


def save_scene_rooms(db: sqlite3.Connection, scene_id: str, rooms: tuple[str, ...]) -> None:
    db.execute('DELETE FROM scene_rooms WHERE scene_id = ?', (scene_id,))
    db.executemany(
        'INSERT INTO scene_rooms VALUES (?, ?)',
        [(scene_id, room) for room in rooms],
    )


def scene_applies_to_room(db: sqlite3.Connection, scene_id: str, room: str) -> bool:
    return db.execute(
        'SELECT 1 FROM scene_rooms WHERE scene_id = ? AND room = ?',
        (scene_id, room),
    ).fetchone() is not None
