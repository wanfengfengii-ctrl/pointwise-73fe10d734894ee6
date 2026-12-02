from dataclasses import dataclass
import sqlite3

from catalog.rooms import ROOM_ORDER
from catalog.validation import ScenePair
from switch.outcomes import possible_scene_pairs
from switch.reconcile import RoundReconciliation, reconcile_change


@dataclass(frozen=True)
class NoticeBasis:
    change_id: str
    pairs: frozenset[ScenePair]


def change_status(db: sqlite3.Connection, change_id: str) -> dict:
    view = reconcile_change(db, change_id)
    receipts = [receipt.public_record() for receipt in view.receipts]
    if view.result is not None:
        return {'status': 'settled', 'change_id': change_id, 'result': list(view.result), 'receipts': receipts}
    pairs = possible_scene_pairs(view)
    candidates = {
        room: sorted({pair[index] for pair in pairs}) for index, room in enumerate(ROOM_ORDER)
    }
    return {'status': 'pending', 'change_id': change_id, 'room_candidates': candidates, 'receipts': receipts}


def read_notice_basis(db: sqlite3.Connection, change_id: str) -> NoticeBasis:
    view = reconcile_change(db, change_id)
    return NoticeBasis(view.request.change_id, possible_scene_pairs(view))


def read_settled_change(db: sqlite3.Connection, change_id: str) -> RoundReconciliation | None:
    view = reconcile_change(db, change_id)
    return view if view.result is not None else None
