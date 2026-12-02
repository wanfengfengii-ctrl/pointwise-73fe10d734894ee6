import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from catalog.rooms import ROOM_ORDER
from floor.current import get_current_scene
from floor.receipts import get_round_executions
from switch.decision import commit_independent_room, commit_joint_decision, confirm_change
from switch.service import create_server
from switch.storage import open_database, transaction


class LocalHall:
    def __init__(self, db_path):
        self.db_path = db_path
        self.server = None
        self.thread = None

    def start(self, dispatch='automatic', *, after_first_room=None):
        self.stop()
        self.server = create_server(self.db_path, dispatch=dispatch, after_first_room=after_first_room)
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join()
            self.server = None
            self.thread = None

    def request(self, path, payload=None):
        encoded = json.dumps(payload).encode('utf-8') if payload is not None else None
        headers = {'Content-Type': 'application/json'} if encoded is not None else {}
        request = Request(f'http://127.0.0.1:{self.server.server_port}{path}', data=encoded, headers=headers)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response)

    def floor_write(self, operation, *args, **kwargs):
        with open_database(self.db_path) as db, transaction(db, write=True):
            return operation(db, *args, **kwargs)

    def joint(self, change_id, apply_target, *, confirmed=True):
        return self.floor_write(commit_joint_decision, change_id, apply_target=apply_target, confirmed=confirmed)

    def independent(self, change_id, room, apply_target, *, confirmed=True):
        return self.floor_write(commit_independent_room, change_id, room, apply_target=apply_target, confirmed=confirmed)

    def confirm(self, change_id, room=None):
        self.floor_write(confirm_change, change_id, room)

    def physical(self, change_id):
        with open_database(self.db_path) as db, transaction(db):
            current = [get_current_scene(db, room) for room in ROOM_ORDER]
            receipts = [receipt.public_record() for receipt in get_round_executions(db, change_id)]
            return current, receipts


class HallCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.hall = LocalHall(Path(temp.name) / 'hall.sqlite3')
        self.addCleanup(self.hall.stop)
        self.hall.start()

    def request(self, path, payload=None, *, status=200, marker=None):
        actual, result = self.hall.request(path, payload)
        self.assertEqual(status, actual, f'{marker or path} {result}')
        return result

    def change_payload(self, change_id, *, before=('A', 'A'), target=('B', 'B'), mode='joint'):
        preparations = {}
        for room, old, new in zip(ROOM_ORDER, before, target):
            if mode == 'joint' or old != new:
                receipt = self.request('/prepare', {'change_id': change_id, 'room': room, 'scene_id': new})
                preparations[room] = receipt['preparation_id']
        return dict(change_id=change_id, before=list(before), target=list(target), mode=mode, preparations=preparations)

    def notice_payload(self, notice_id, change_id, *, revision='r1', applies_to=None):
        if applies_to is None:
            applies_to = [['A', 'A'], ['B', 'B']]
        return dict(notice_id=notice_id, change_id=change_id, text_id='same', revision=revision, applies_to=applies_to)

    def scenario(self, case_id, *, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
        self.assertEqual(expected, actual, f'POINTWISE_BUSINESS {case_id}')
        self.assertEqual(downstream_expected, downstream_actual, f'POINTWISE_BUSINESS {case_id} downstream')
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': code_paths, 'oracle': oracle,
        }, ensure_ascii=False, separators=(',', ':')), flush=True)
