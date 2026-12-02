from dataclasses import dataclass
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS scenes (
    scene_id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Scene:
    scene_id: str
    name: str


def get_scene(db: sqlite3.Connection, scene_id: str) -> Scene | None:
    row = db.execute(
        'SELECT scene_id, name FROM scenes WHERE scene_id = ?', (scene_id,)
    ).fetchone()
    return Scene(*row) if row is not None else None


def save_scene(db: sqlite3.Connection, scene: Scene) -> None:
    db.execute(
        'INSERT INTO scenes VALUES (?, ?) '
        'ON CONFLICT(scene_id) DO UPDATE SET name = excluded.name',
        (scene.scene_id, scene.name),
    )
