from tests.support import HallCase


MARGINALS = {'jia': ['A', 'B'], 'yi': ['A', 'B']}
BODY = '两厅同场。'
PATHS = ['switch/reconcile.py', 'switch/outcomes.py', 'notice/qualification.py', 'notice/publication.py', 'notice/reader.py']


class TestNotice(HallCase):
    def test_joint_unknown(self):
        for phase, dispatch, actual_scene in (
            ('before_commit_loss', 'manual', ['A', 'A']),
            ('after_commit_loss', 'held', ['B', 'B']),
        ):
            with self.subTest(phase=phase):
                self.hall.start(dispatch=dispatch)
                change = self.change_payload(phase)
                self.request('/change', change, status=202)
                status = self.request(f'/changes/{phase}', status=202)
                self.assertEqual(MARGINALS, status['room_candidates'])
                self.assertEqual([], status['receipts'])
                self.assertEqual(actual_scene, self.hall.physical(phase)[0])
                notice = self.notice_payload(f'notice-{phase}', phase)
                result = self.request('/apply_notice', notice, marker='POINTWISE_BUSINESS v4 joint first issue')
                path = f"/notices/{notice['notice_id']}"
                audience = self.request(path)
                self.scenario(
                    f'v4.{phase}', inputs={'change': change, 'notice': notice, 'room_candidates': MARGINALS},
                    expected='published', actual=result['status'], downstream_expected=[BODY, phase],
                    downstream_actual=[audience['body'], audience['change_id']], code_paths=PATHS,
                    oracle='One common decision gives only AA and BB. Both are present in the applicability set.',
                )
                self.hall.start(dispatch='manual')
                if dispatch == 'manual':
                    self.hall.joint(phase, False)
                else:
                    self.hall.confirm(phase)
                settled = self.request(f'/changes/{phase}')
                self.assertEqual(actual_scene, settled['result'])
                self.assertEqual(1, len({receipt['decision_id'] for receipt in settled['receipts']}))
                self.assertEqual(result, self.request('/apply_notice', notice))
                self.assertEqual(audience, self.request(path))
                self.request('/apply_notice', {**notice, 'applies_to': [['B', 'B']]}, status=409)

    def test_independent_unknown(self):
        self.hall.start(dispatch='manual')
        change = self.change_payload('independent', mode='independent')
        self.request('/change', change, status=202)
        self.hall.independent('independent', 'jia', False, confirmed=False)
        self.hall.independent('independent', 'yi', True, confirmed=False)
        self.assertEqual(['A', 'B'], self.hall.physical('independent')[0])
        pending = self.request('/changes/independent', status=202)
        self.assertEqual(MARGINALS, pending['room_candidates'])
        self.assertEqual([], pending['receipts'])
        notice = self.notice_payload('mixed', 'independent')
        result = self.request('/apply_notice', notice, status=202, marker='POINTWISE_BUSINESS v5 independent visibility')
        audience = self.request('/notices/mixed', status=404)
        self.scenario(
            'v5', inputs={'change': change, 'notice': notice, 'room_candidates': MARGINALS},
            expected='pending', actual=result['status'], downstream_expected=['notice_not_published', None],
            downstream_actual=[audience['code'], audience.get('body')], code_paths=PATHS,
            oracle='Two independent unconfirmed halls permit both diagonal and both mixed pairs.',
        )
        self.hall.confirm('independent', 'jia')
        partial = self.request('/changes/independent', status=202)
        self.assertEqual({'jia': ['A'], 'yi': ['A', 'B']}, partial['room_candidates'])
        self.assertEqual([('jia', 'A')], [(item['room'], item['after']) for item in partial['receipts']])
        self.request('/apply_notice', notice, status=202)
        self.request('/notices/mixed', status=404)
        covering_partial = self.notice_payload('jia-remains', 'independent', applies_to=[['A', 'A'], ['A', 'B']])
        self.request('/apply_notice', covering_partial)
        self.hall.confirm('independent', 'yi')
        settled = self.request('/changes/independent')
        self.assertEqual(2, len({receipt['decision_id'] for receipt in settled['receipts']}))
        rejection = self.request('/apply_notice', notice, status=422)
        self.assertEqual('notice_not_applicable', rejection['code'])
        self.assertEqual(rejection, self.request('/apply_notice', notice, status=422))
        final_audience = self.request('/notices/mixed', status=404)
        self.scenario(
            'v5.one_room_confirmed', inputs={'partial': partial, 'notice': notice},
            expected=['A', 'B'], actual=settled['result'], downstream_expected=['rejected', None],
            downstream_actual=[rejection['status'], final_audience.get('body')], code_paths=PATHS,
            oracle='The first confirmation reduces the possibilities to AA and AB. The second fixes AB.',
        )

    def test_retry(self):
        self.hall.start(dispatch='held')
        self.request('/register', {'texts': [{'text_id': 'same', 'revision': 'r2', 'body': '请留意本厅场次。'}]})
        change = self.change_payload('both', mode='independent')
        self.request('/change', change, status=202)
        notice = self.notice_payload('retry', 'both')
        self.request('/apply_notice', notice, status=202)
        self.hall.start()
        conflict = self.request('/apply_notice', {**notice, 'revision': 'r2'}, status=409)
        self.assertEqual('notice_conflict', conflict['code'])
        self.request('/notices/retry', status=404)
        self.hall.confirm('both')
        self.assertEqual(['B', 'B'], self.request('/changes/both')['result'])
        first = self.request('/apply_notice', notice)
        self.assertEqual(first, self.request('/notices/retry'))
        self.request('/register', {'texts': [{'text_id': 'same', 'revision': 'r3', 'body': '请向馆员咨询。'}]})
        self.hall.start()
        conflict = self.request('/apply_notice', {**notice, 'revision': 'r3'}, status=409)
        self.assertEqual('notice_conflict', conflict['code'])
        self.assertEqual(first, self.request('/apply_notice', {**notice, 'applies_to': [['B', 'B'], ['A', 'A']]}))
        original = self.request('/notices/retry')
        self.assertEqual(first, original)
        shift = self.request('/close_shift', {'shift_id': 'one-release', 'change_ids': ['both']})
        self.scenario(
            'v6', inputs={'notice': notice, 'later_revision': 'r3'}, expected=[BODY, 'r1', 'both'],
            actual=[original['body'], original['revision'], original['change_id']], downstream_expected=['retry'],
            downstream_actual=[item['notice_id'] for item in shift['rounds'][0]['notices']],
            code_paths=['notice/intake.py', 'notice/publication.py', 'notice/reader.py', 'close/provenance.py'],
            oracle='The original application becomes eligible at BB and has one frozen publication under its notice identifier.',
        )

    def test_empty_applicability_and_unchanged_hall(self):
        self.hall.start(dispatch='manual')
        change = self.change_payload('only-yi', target=('A', 'B'), mode='independent')
        self.assertEqual(['yi'], list(change['preparations']))
        self.request('/change', change, status=202)
        valid = self.notice_payload('stable-jia', 'only-yi', applies_to=[['A', 'A'], ['A', 'B'], ['A', 'B']])
        self.assertEqual('published', self.request('/apply_notice', valid)['status'])
        for identifier, applies_to in (('empty', []), ('reversed', [['B', 'A']])):
            with self.subTest(identifier=identifier):
                notice = self.notice_payload(identifier, 'only-yi', applies_to=applies_to)
                self.assertEqual('rejected', self.request('/apply_notice', notice, status=422)['status'])
                self.assertNotIn('body', self.request(f'/notices/{identifier}', status=404))
        self.hall.independent('only-yi', 'jia', False)
        self.hall.independent('only-yi', 'yi', True)
        self.assertEqual(['A', 'B'], self.request('/changes/only-yi')['result'])

    def test_unknown_references_and_revision_conflict(self):
        unknown = self.notice_payload('n', 'unknown')
        self.assertEqual('change_not_found', self.request('/apply_notice', unknown, status=404)['code'])
        self.request('/change', self.change_payload('known'))
        invalid = self.notice_payload('n', 'known', applies_to=[['missing', 'B']])
        self.assertEqual('unknown_scene', self.request('/apply_notice', invalid, status=422)['code'])
        invalid_revision = self.notice_payload('n', 'known', revision='missing')
        result = self.request('/apply_notice', invalid_revision, status=422)
        self.assertEqual('unknown_text_revision', result['code'])
        result = self.request('/register', {'texts': [{'text_id': 'same', 'revision': 'r1', 'body': '另一个正文'}]}, status=409)
        self.assertEqual('text_revision_conflict', result['code'])
        self.assertEqual(BODY, self.request('/apply_notice', self.notice_payload('n', 'known'))['body'])
