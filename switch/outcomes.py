from itertools import product

from catalog.rooms import ROOM_ORDER
from catalog.validation import ScenePair
from switch.reconcile import RoundReconciliation


def possible_scene_pairs(view: RoundReconciliation) -> frozenset[ScenePair]:
    if not view.reliable:
        return frozenset()
    if view.result is not None:
        return frozenset((view.result,))
    request = view.request
    if request.mode == 'joint':
        return frozenset((request.before, request.target))
    confirmed = {receipt.room: receipt.after for receipt in view.receipts}
    choices = []
    for index, room in enumerate(ROOM_ORDER):
        if room in confirmed:
            choices.append((confirmed[room],))
        else:
            choices.append((request.before[index], request.target[index]))
    return frozenset(product(*choices))
