import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from urllib.parse import unquote, urlsplit

from catalog import rooms, scenes, texts
from catalog.bootstrap import install_catalog_defaults
from catalog.validation import ServiceError, register, require_fields
from close import issue as shift_store
from close.lookup import read_shift
from floor import current, receipts
from floor.preparation import prepare
from notice import intake as notice_store
from notice import publication as publication_store
from notice.reader import read_notice
from switch import decision
from switch.intake import DISPATCH_MODES, change
from switch.lookup import change_status
from switch.storage import open_database, transaction


DEFAULTS = Path(__file__).resolve().parents[1] / 'samples' / 'defaults.json'
SCHEMAS = (
    scenes.SCHEMA, rooms.SCHEMA, texts.SCHEMA, current.SCHEMA, decision.SCHEMA,
    receipts.SCHEMA, notice_store.SCHEMA, publication_store.SCHEMA, shift_store.SCHEMA,
)
GET_ROUTES = {'changes': change_status, 'notices': read_notice, 'shifts': read_shift}
POST_ROUTES = {
    '/register': (register, (), ('scenes', 'texts')),
    '/prepare': (prepare, ('change_id', 'room', 'scene_id'), ()),
    '/change': (change, ('change_id', 'before', 'target', 'mode', 'preparations'), ()),
    '/apply_notice': (publication_store.apply_notice, ('notice_id', 'change_id', 'text_id', 'revision', 'applies_to'), ()),
    '/close_shift': (shift_store.close_shift, ('shift_id', 'change_ids'), ()),
}


def initialize_database(db_path) -> None:
    with DEFAULTS.open(encoding='utf-8') as source:
        defaults = json.load(source)
    with open_database(db_path) as db:
        with db:
            db.executescript('BEGIN IMMEDIATE;\n' + '\n'.join(SCHEMAS) + '\nCOMMIT;')
        with transaction(db, write=True):
            install_catalog_defaults(db, defaults)
            for room in rooms.ROOM_ORDER:
                current.initialize_room_if_absent(db, room, defaults['current'][room])


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        self._respond(self._get)

    def do_POST(self):
        self._respond(self._post)

    def _respond(self, operation):
        try:
            path = urlsplit(self.path).path
            with open_database(self.server.db_path) as db:
                result = operation(db, path)
            status = {'pending': 202, 'rejected': 422}.get(result['status'], 200)
        except ServiceError as error:
            result = {'status': 'error', 'code': error.code, 'message': str(error)}
            status = error.http_status
        except sqlite3.OperationalError as error:
            if getattr(error, 'sqlite_errorcode', None) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            result = {'status': 'error', 'code': 'database_busy', 'message': 'Retry the same request.'}
            status = 503
        encoded = json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _get(self, db, path):
        if path == "/health":
            return {"status": "ready"}
        segments = path.split('/')
        if len(segments) != 3 or segments[1] not in GET_ROUTES or not segments[2]:
            raise ServiceError('route_not_found', 'This endpoint is unknown.', 404)
        try:
            identifier = unquote(segments[2], errors='strict')
        except UnicodeDecodeError as error:
            raise ServiceError('invalid_identifier', 'The path identifier is not valid UTF-8.', 400) from error
        with transaction(db):
            return GET_ROUTES[segments[1]](db, identifier)

    def _request_json(self):
        if self.headers.get_content_type() != 'application/json':
            raise ServiceError('unsupported_media_type', 'Send application/json.', 415)
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError as error:
            raise ServiceError('invalid_length', 'Supply a valid Content-Length.', 400) from error
        if length < 0 or length > 128 * 1024:
            raise ServiceError('invalid_length', 'The request body exceeds the allowed size.', 413)
        try:
            return json.loads(self.rfile.read(length).decode('utf-8'))
        except (UnicodeDecodeError, ValueError, RecursionError) as error:
            raise ServiceError('invalid_json', 'Send a valid UTF-8 JSON body.', 400) from error

    def _post(self, db, path):
        route = POST_ROUTES.get(path)
        if route is None:
            raise ServiceError('route_not_found', 'This endpoint is unknown.', 404)
        handler, required, optional = route
        payload = self._request_json()
        require_fields(payload, required, optional)
        if handler is change:
            return change(db, **payload, dispatch=self.server.dispatch, after_first_room=self.server.after_first_room)
        with transaction(db, write=True):
            return handler(db, **payload)


def create_server(db_path, *, port: int = 0, dispatch: str = 'automatic', after_first_room=None) -> ThreadingHTTPServer:
    if dispatch not in DISPATCH_MODES:
        raise ValueError('unknown floor dispatch mode')
    initialize_database(db_path)
    server = ThreadingHTTPServer(('127.0.0.1', port), RequestHandler)
    server.db_path = db_path
    server.dispatch = dispatch
    server.after_first_room = after_first_room
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the science museum hall service on loopback.')
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--dispatch', choices=DISPATCH_MODES, default='automatic')
    args = parser.parse_args()
    with create_server(args.db, port=args.port, dispatch=args.dispatch) as server:
        print(f'Listening at http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
