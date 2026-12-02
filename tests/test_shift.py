from tests.support import HallCase


class TestShift(HallCase):
    def test_unsettled(self):
        self.request('/change', self.change_payload('settled'))
        self.hall.start(dispatch='held')
        waiting_change = self.change_payload('waiting', before=('B', 'B'), target=('A', 'A'), mode='independent')
        self.request('/change', waiting_change, status=202)
        self.hall.confirm('waiting', 'jia')
        payload = {'shift_id': 'end', 'change_ids': ['waiting', 'settled']}
        result = self.request('/close_shift', payload, status=202)
        audience = self.request('/shifts/end', status=404)
        self.scenario(
            'v7.multiple_changes', inputs=payload, expected=['waiting'], actual=result['waiting'],
            downstream_expected='shift_not_frozen', downstream_actual=audience['code'],
            code_paths=['switch/lookup.py', 'close/reconcile.py', 'close/checks.py', 'close/issue.py'],
            oracle='One settled round and one confirmed hall of the next round leave the shift incomplete.',
        )
        self.hall.confirm('waiting', 'yi')
        frozen = self.request('/close_shift', payload)
        self.assertEqual(['settled', 'waiting'], frozen['change_ids'])
        self.assertEqual([['B', 'B'], ['A', 'A']], [round_['result'] for round_ in frozen['rounds']])
        self.assertEqual([2, 2], [len(round_['receipts']) for round_ in frozen['rounds']])
        self.assertEqual(frozen, self.request('/shifts/end'))
        unknown = {'shift_id': 'invalid', 'change_ids': ['unknown', 'settled']}
        self.assertEqual('change_not_found', self.request('/close_shift', unknown, status=404)['code'])
        self.request('/shifts/invalid', status=404)

    def test_fixed_copy(self):
        first = self.request('/change', self.change_payload('01-out'))
        first_notice = self.request('/apply_notice', self.notice_payload('first', '01-out'))
        back = self.change_payload('02-back', before=('B', 'B'), target=('A', 'A'))
        self.request('/change', back)
        last = self.request('/change', self.change_payload('03-out'))
        self.request('/register', {'texts': [{'text_id': 'same', 'revision': 'r2', 'body': '本轮两厅同场。'}]})
        last_notice = self.request('/apply_notice', self.notice_payload('last', '03-out', revision='r2'))
        payload = {'shift_id': 'fixed', 'change_ids': ['03-out', '02-back', '01-out']}
        fixed = self.request('/close_shift', payload)
        records = fixed['rounds']
        self.assertEqual([['B', 'B'], ['A', 'A'], ['B', 'B']], [item['result'] for item in records])
        self.assertEqual([first['receipts'], last['receipts']], [records[0]['receipts'], records[2]['receipts']])
        self.assertEqual(6, len({r['receipt_id'] for item in records for r in item['receipts']}))
        self.assertEqual([[first_notice], [], [last_notice]], [item['notices'] for item in records])
        self.scenario(
            'v8.original_sources', inputs=payload, expected=['01-out', '02-back', '03-out'],
            actual=[item['change_id'] for item in records],
            downstream_expected=[['first', '01-out', '两厅同场。'], ['last', '03-out', '本轮两厅同场。']],
            downstream_actual=[[n['notice_id'], n['change_id'], n['body']] for item in records for n in item['notices']],
            code_paths=['close/reconcile.py', 'close/provenance.py', 'close/issue.py'],
            oracle='The two BB rounds retain distinct source identifiers, receipts, and notice revisions.',
        )
        self.request('/register', {'scenes': [{'scene_id': 'B', 'name': '火星地貌特展', 'rooms': ['jia']}]})
        self.hall.start()
        self.hall.start()
        denied = self.request('/prepare', {'change_id': 'later', 'room': 'yi', 'scene_id': 'B'}, status=422)
        self.assertEqual('scene_not_in_room', denied['code'])
        self.request('/prepare', {'change_id': 'later', 'room': 'jia', 'scene_id': 'B'})
        self.assertEqual(['B', 'B'], self.hall.physical('03-out')[0])
        later = self.change_payload('later', before=('B', 'B'), target=('A', 'A'))
        self.assertEqual(['A', 'A'], self.request('/change', later)['result'])
        self.assertEqual(last, self.request('/changes/03-out'))
        self.assertEqual(first_notice, self.request('/notices/first'))
        self.assertEqual(fixed, self.request('/close_shift', payload))
        self.assertEqual(fixed, self.request('/shifts/fixed'))
        self.request('/close_shift', {'shift_id': 'fixed', 'change_ids': ['later']}, status=409)

    def test_unpublished_omitted(self):
        self.hall.start(dispatch='held')
        self.request('/change', self.change_payload('held'), status=202)
        notice = self.notice_payload('late', 'held', applies_to=[['B', 'B']])
        self.request('/apply_notice', notice, status=202)
        self.request('/notices/late', status=404)
        self.hall.confirm('held')
        stored = self.request('/close_shift', {'shift_id': 'archive', 'change_ids': ['held']})
        self.assertEqual([], stored['rounds'][0]['notices'])
        published = self.request('/apply_notice', notice)
        self.hall.start()
        self.assertEqual(published, self.request('/notices/late'))
        reopened = self.request('/shifts/archive')
        self.assertEqual(stored, reopened)
        self.scenario(
            'v8.unpublished_omitted', inputs={'notice': notice, 'shift_id': 'archive'},
            expected='published', actual=published['status'], downstream_expected=[],
            downstream_actual=reopened['rounds'][0]['notices'],
            code_paths=['notice/publication.py', 'close/issue.py', 'close/lookup.py'],
            oracle='The notice was still pending at the moment of the first freeze and was published afterwards.',
        )
