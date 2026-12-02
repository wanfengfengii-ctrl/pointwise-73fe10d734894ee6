from dataclasses import dataclass
import sqlite3

from catalog.rooms import ROOM_ORDER
from catalog.validation import ScenePair
from floor.receipts import ExecutionReceipt, get_round_executions
from switch.decision import ChangeRequest, JointDecision, get_joint_decision, require_change_request


@dataclass(frozen=True)
class RoundReconciliation:
    request: ChangeRequest
    joint: JointDecision | None
    receipts: tuple[ExecutionReceipt, ...]
    result: ScenePair | None
    reliable: bool


def _unavailable(request: ChangeRequest) -> RoundReconciliation:
    return RoundReconciliation(request, None, (), None, False)


def _matches_room(request: ChangeRequest, receipt: ExecutionReceipt) -> bool:
    if receipt.change_id != request.change_id or receipt.room not in ROOM_ORDER:
        return False
    index = ROOM_ORDER.index(receipt.room)
    before = request.before[index]
    after = request.target[index] if receipt.applied else before
    return (receipt.before, receipt.after) == (before, after)


def _joint_reconciliation(
    request: ChangeRequest, decision: JointDecision | None, receipts: tuple[ExecutionReceipt, ...],
) -> RoundReconciliation:
    if decision is None:
        if receipts:
            return _unavailable(request)
        return RoundReconciliation(request, None, (), None, True)
    if decision.change_id != request.change_id or tuple(receipt.room for receipt in receipts) != ROOM_ORDER:
        return _unavailable(request)
    for receipt in receipts:
        if (receipt.decision_id, receipt.applied, receipt.confirmed) != (
            decision.decision_id, decision.applied, decision.confirmed
        ):
            return _unavailable(request)
    if not decision.confirmed:
        return RoundReconciliation(request, None, (), None, True)
    result = request.target if decision.applied else request.before
    return RoundReconciliation(request, decision, receipts, result, True)


def reconcile_change(db: sqlite3.Connection, change_id: str) -> RoundReconciliation:
    request = require_change_request(db, change_id)
    receipts = get_round_executions(db, change_id)
    if any(not _matches_room(request, receipt) for receipt in receipts):
        return _unavailable(request)
    decision = get_joint_decision(db, change_id)
    if request.mode == 'joint':
        return _joint_reconciliation(request, decision, receipts)
    if decision is not None or len({receipt.decision_id for receipt in receipts}) != len(receipts):
        return _unavailable(request)
    confirmed = tuple(receipt for receipt in receipts if receipt.confirmed)
    result = None
    if tuple(receipt.room for receipt in confirmed) == ROOM_ORDER:
        result = confirmed[0].after, confirmed[1].after
    return RoundReconciliation(request, None, confirmed, result, True)
