import sqlite3

from catalog.scenes import get_scene
from catalog.texts import get_text_revision
from catalog.validation import register


def install_catalog_defaults(db: sqlite3.Connection, defaults: dict) -> None:
    # A scene and its hall assignments are one catalog entry.
    scenes = [item for item in defaults['scenes'] if get_scene(db, item['scene_id']) is None]
    texts = [
        item for item in defaults['texts']
        if get_text_revision(db, item['text_id'], item['revision']) is None
    ]
    if scenes or texts:
        register(db, scenes=scenes, texts=texts)
