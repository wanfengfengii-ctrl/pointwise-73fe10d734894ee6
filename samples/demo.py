import json
from pathlib import Path
from tempfile import TemporaryDirectory

from catalog.rooms import ROOM_ORDER
from tests.support import LocalHall


SAMPLES = Path(__file__).resolve().parent


def _sample(name):
    with (SAMPLES / name).open(encoding='utf-8') as source:
        return json.load(source)


def _request(hall, path, payload=None, *, expected=200):
    status, body = hall.request(path, payload)
    if status != expected:
        raise RuntimeError(f'{path} returned {status}, expected {expected}: {body}')
    return body


def _change(hall, request, *, expected=200):
    preparations = {}
    for room, before, target in zip(ROOM_ORDER, request['before'], request['target']):
        if request['mode'] == 'joint' or before != target:
            receipt = _request(hall, '/prepare', {'change_id': request['change_id'], 'room': room, 'scene_id': target})
            preparations[room] = receipt['preparation_id']
    return _request(hall, '/change', {**request, 'preparations': preparations}, expected=expected)


def _run(hall):
    arrangement = _sample('arrange.json')
    notices = _sample('publish.json')
    shift = _sample('handover.json')
    hall.start()
    _request(hall, '/register', arrangement['register'])
    regular, reset = [_change(hall, change) for change in arrangement['changes']]

    hall.start(dispatch='manual')
    joint = notices['joint']
    joint_wait = _change(hall, joint['change'], expected=202)
    joint_issue = _request(hall, '/apply_notice', joint['notice'])
    joint_read = _request(hall, '/notices/same-shared')
    hall.joint('shared', False)
    joint_result = _request(hall, '/changes/shared')

    hall.start(dispatch='held')
    independent = notices['independent']
    independent_wait = _change(hall, independent['change'], expected=202)
    independent_pending = _request(hall, '/apply_notice', independent['notice'], expected=202)
    independent_hidden = _request(hall, '/notices/same-independent', expected=404)
    hall.start()
    hall.confirm('independent')
    independent_result = _request(hall, '/changes/independent')
    independent_issue = _request(hall, '/apply_notice', independent['notice'])

    frozen = _request(hall, '/close_shift', shift)
    hall.start()
    retrieved = _request(hall, '/shifts/closing')
    actual = {
        'regular': regular['result'], 'reset': reset['result'],
        'joint': [joint_issue['status'], joint_result['result']],
        'independent': [independent_pending['status'], independent_issue['status'], independent_result['result']],
        'same_marginals': joint_wait['room_candidates'] == independent_wait['room_candidates'],
    }
    expected = {
        'regular': ['B', 'B'], 'reset': ['A', 'A'], 'joint': ['published', ['A', 'A']],
        'independent': ['pending', 'published', ['B', 'B']], 'same_marginals': True,
    }
    downstream_actual = {
        'shared': [joint_read['body'], joint_read['change_id']],
        'independent_before_confirmation': independent_hidden.get('body'),
        'shift_rounds': [record['change_id'] for record in retrieved['rounds']],
        'frozen_copy_retrieved': retrieved == frozen,
    }
    downstream_expected = {
        'shared': ['两厅同场。', 'shared'], 'independent_before_confirmation': None,
        'shift_rounds': ['independent', 'regular', 'reset', 'shared'], 'frozen_copy_retrieved': True,
    }
    if actual != expected or downstream_actual != downstream_expected:
        raise RuntimeError(f'Observed unexpected hall service results: {actual}, {downstream_actual}')
    print(json.dumps({'normal_change': regular, 'joint_notice': joint_read, 'independent_notice': independent_issue,
                      'shift': retrieved}, ensure_ascii=False, indent=2))
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': 'v4', 'input': {'arrange': arrangement, 'publish': notices, 'handover': shift},
        'expected': expected, 'actual': actual, 'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': ['switch/outcomes.py', 'notice/qualification.py', 'notice/reader.py', 'close/issue.py'],
        'oracle': 'One joint decision allows AA or BB. Two decisions also allow AB and BA until confirmed. The shift scope contains four original changes.',
    }, ensure_ascii=False, separators=(',', ':')), flush=True)


def main():
    with TemporaryDirectory() as directory:
        hall = LocalHall(Path(directory) / 'demo.sqlite3')
        try:
            _run(hall)
        finally:
            hall.stop()


if __name__ == '__main__':
    main()
