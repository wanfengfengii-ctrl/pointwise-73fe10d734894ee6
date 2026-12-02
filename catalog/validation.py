import sqlite3

from catalog.rooms import ROOM_ORDER, save_scene_rooms, scene_applies_to_room
from catalog.scenes import Scene, get_scene, save_scene
from catalog.texts import TextRevision, get_text_revision, save_text_revision


class ServiceError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 422):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def require_fields(value, required, optional=()) -> None:
    if not isinstance(value, dict):
        raise ServiceError('invalid_input', 'Expected an object.')
    keys = value.keys()
    if not set(required) <= keys or keys - set(required) - set(optional):
        raise ServiceError('invalid_fields', 'Missing required fields or found unexpected fields.')


def require_id(value, field: str) -> str:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ServiceError('invalid_identifier', f'{field} must be a nonblank identifier.')
    if any(ord(character) < 32 or 0xD800 <= ord(character) <= 0xDFFF for character in value):
        raise ServiceError('invalid_identifier', f'{field} contains an invalid character.')
    return value


def require_room(room) -> str:
    if room not in ROOM_ORDER:
        raise ServiceError('unknown_room', 'Use jia or yi as the room identifier.')
    return room


ScenePair = tuple[str, str]


def require_pair(value, field: str) -> ScenePair:
    if not isinstance(value, (list, tuple)) or len(value) != len(ROOM_ORDER):
        raise ServiceError('invalid_pair', f'{field} must contain two scene identifiers in hall order.')
    return require_id(value[0], field), require_id(value[1], field)


def _require_text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ServiceError('invalid_text', f'{field} must contain nonblank text.')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise ServiceError('invalid_text', f'{field} must be valid Unicode text.') from error
    return value


def require_scene(db: sqlite3.Connection, scene_id: str) -> Scene:
    scene = get_scene(db, require_id(scene_id, 'scene_id'))
    if scene is None:
        raise ServiceError('unknown_scene', 'The referenced scene is not registered.')
    return scene


def require_room_scene(db: sqlite3.Connection, room: str, scene_id: str) -> Scene:
    require_room(room)
    scene = require_scene(db, scene_id)
    if not scene_applies_to_room(db, scene_id, room):
        raise ServiceError('scene_not_in_room', 'The referenced scene is unavailable in the requested hall.')
    return scene


def require_text_revision(db: sqlite3.Connection, text_id: str, revision: str) -> TextRevision:
    text = get_text_revision(db, require_id(text_id, 'text_id'), require_id(revision, 'revision'))
    if text is None:
        raise ServiceError('unknown_text_revision', 'The referenced text revision is not registered.')
    return text


def register(db: sqlite3.Connection, *, scenes=(), texts=()) -> dict:
    if not isinstance(scenes, (list, tuple)) or not isinstance(texts, (list, tuple)) or not (scenes or texts):
        raise ServiceError('invalid_registration', 'Supply scenes or text revisions to register.')
    scene_ids = []
    text_keys = []
    for item in scenes:
        require_fields(item, ('scene_id', 'name', 'rooms'))
        scene = Scene(require_id(item['scene_id'], 'scene_id'), _require_text(item['name'], 'name'))
        if not isinstance(item['rooms'], list) or not item['rooms']:
            raise ServiceError('invalid_room_configuration', 'A scene must list at least one applicable hall.')
        rooms = tuple(require_room(room) for room in item['rooms'])
        if len(set(rooms)) != len(rooms) or scene.scene_id in scene_ids:
            raise ServiceError('duplicate_registration', 'A scene or hall is listed more than once.')
        save_scene(db, scene)
        save_scene_rooms(db, scene.scene_id, rooms)
        scene_ids.append(scene.scene_id)
    for item in texts:
        require_fields(item, ('text_id', 'revision', 'body'))
        text = TextRevision(
            require_id(item['text_id'], 'text_id'), require_id(item['revision'], 'revision'),
            _require_text(item['body'], 'body'),
        )
        key = [text.text_id, text.revision]
        if key in text_keys:
            raise ServiceError('duplicate_registration', 'A text revision is listed more than once.')
        try:
            save_text_revision(db, text)
        except ValueError as error:
            raise ServiceError('text_revision_conflict', str(error), 409) from error
        text_keys.append(key)
    return {'status': 'registered', 'scenes': scene_ids, 'texts': text_keys}
