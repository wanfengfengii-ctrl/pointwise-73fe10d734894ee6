from catalog.validation import ServiceError
from switch.storage import open_database
from tests.support import HallCase


class TestChange(HallCase):
    def test_both_ready(self):
        self.request('/register', {'scenes': [
            {'scene_id': 'A', 'name': '地球岩层', 'rooms': ['jia', 'yi']},
            {'scene_id': 'B', 'name': '火星地貌', 'rooms': ['jia', 'yi']},
        ]})
        payload = self.change_payload('r-normal')
        self.assertEqual((['A', 'A'], []), self.hall.physical('r-normal'))
        result = self.request('/change', payload)
        looked_up = self.request('/changes/r-normal')
        self.assertEqual(result, looked_up)
        self.assertEqual('settled', result['status'])
        receipts = result['receipts']
        self.assertEqual(2, len({item['receipt_id'] for item in receipts}))
        self.assertEqual(1, len({item['decision_id'] for item in receipts}))
        self.scenario(
            'v1', inputs=payload, expected=['B', 'B'], actual=result['result'],
            downstream_expected=[['r-normal', 'jia', 'A', 'B'], ['r-normal', 'yi', 'A', 'B']],
            downstream_actual=[[item[key] for key in ('change_id', 'room', 'before', 'after')] for item in receipts],
            code_paths=['switch/decision.py', 'floor/execution.py', 'switch/lookup.py'],
            oracle='Two qualified halls commit the same requested decision and each leaves a hall receipt.',
        )

    def test_round_replay(self):
        payload = self.change_payload('old')
        result = self.request('/change', payload)
        back = self.change_payload('back', before=('B', 'B'), target=('A', 'A'))
        self.request('/change', back)
        self.hall.start()
        self.assertEqual(result, self.request('/change', payload))
        self.assertEqual(result, self.request('/changes/old'))
        self.assertEqual(['A', 'A'], self.hall.physical('old')[0])
        conflict = self.request('/change', {**payload, 'mode': 'independent'}, status=409)
        self.assertEqual('change_conflict', conflict['code'])
        self.assertEqual('change_not_found', self.request('/changes/unknown', status=404)['code'])

    def test_wrong_room(self):
        self.request('/register', {'scenes': [{'scene_id': 'B', 'name': '火星地貌', 'rooms': ['jia']}]})
        payload = {'room': 'yi', 'scene_id': 'B', 'change_id': 'wrong'}
        result = self.request('/prepare', payload, status=422)
        with open_database(self.hall.db_path) as db:
            count = db.execute('SELECT COUNT(*) FROM preparations WHERE change_id = ?', ('wrong',)).fetchone()[0]
        self.scenario(
            'v2', inputs=payload, expected='scene_not_in_room', actual=result['code'],
            downstream_expected=0, downstream_actual=count,
            code_paths=['catalog/rooms.py', 'floor/preparation.py'],
            oracle='The registered target is limited to jia, so yi cannot acquire evidence for it.',
        )

    def test_missing_preparation(self):
        payload = self.change_payload('missing')
        del payload['preparations']['yi']
        result = self.request('/change', payload, status=422)
        self.request('/changes/missing', status=404)
        current, receipts = self.hall.physical('missing')
        self.scenario(
            'v3', inputs=payload, expected='missing_preparation', actual=result['code'],
            downstream_expected=[['A', 'A'], []], downstream_actual=[current, receipts],
            code_paths=['switch/intake.py', 'floor/preparation.py', 'floor/current.py'],
            oracle='A joint change requires a correct preparation for each hall before any execution.',
        )

    def test_receipt_binding(self):
        payload = self.change_payload('binding')
        old_yi = self.request('/prepare', {'change_id': 'earlier', 'room': 'yi', 'scene_id': 'B'})
        wrong_scene = self.request('/prepare', {'change_id': 'binding', 'room': 'yi', 'scene_id': 'A'})
        for wrong in (old_yi['preparation_id'], payload['preparations']['jia'], wrong_scene['preparation_id']):
            with self.subTest(receipt=wrong):
                modified = {**payload, 'preparations': {**payload['preparations'], 'yi': wrong}}
                result = self.request('/change', modified, status=422)
                self.assertEqual('invalid_preparation', result['code'])
                self.assertEqual((['A', 'A'], []), self.hall.physical('binding'))
                self.request('/changes/binding', status=404)
        self.assertEqual(['B', 'B'], self.request('/change', payload)['result'])

    def test_joint_commit_boundary(self):
        observed = []

        def interrupt():
            observed.append(self.hall.physical('interrupted'))
            raise ServiceError('checkpoint_interrupted', 'Interrupted during the joint write.', 503)

        self.hall.start(after_first_room=interrupt)
        payload = self.change_payload('interrupted')
        result = self.request('/change', payload, status=503)
        self.assertEqual('checkpoint_interrupted', result['code'])
        self.assertEqual([(['A', 'A'], [])], observed)
        self.hall.start(dispatch='manual')
        self.assertEqual((['A', 'A'], []), self.hall.physical('interrupted'))
        self.assertEqual('pending', self.request('/changes/interrupted', status=202)['status'])
        self.hall.start()
        settled = self.request('/change', payload)
        self.assertEqual(['B', 'B'], settled['result'])
        self.assertEqual(2, len(settled['receipts']))

    def test_new_round_can_follow_held_physical_result(self):
        self.hall.start(dispatch='held')
        first = self.change_payload('first')
        self.request('/change', first, status=202)
        self.hall.start()
        back = self.change_payload('next', before=('B', 'B'), target=('A', 'A'))
        self.request('/change', back)
        self.hall.confirm('first')
        self.assertEqual(['B', 'B'], self.request('/changes/first')['result'])
        self.assertEqual(['A', 'A'], self.request('/changes/next')['result'])
