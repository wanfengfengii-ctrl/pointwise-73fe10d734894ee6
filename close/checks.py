from catalog.rooms import ROOM_ORDER
from catalog.validation import ServiceError
from close.reconcile import ShiftSources


def check_shift_sources(sources: ShiftSources) -> tuple[str, ...]:
    waiting = []
    for change_id in sources.scope:
        record = sources.rounds.get(change_id)
        if record is None:
            waiting.append(change_id)
            continue
        if (
            record.request.change_id != change_id
            or tuple(receipt.room for receipt in record.receipts) != ROOM_ORDER
            or any(receipt.change_id != change_id or not receipt.confirmed for receipt in record.receipts)
            or tuple(receipt.after for receipt in record.receipts) != record.result
        ):
            raise ServiceError('invalid_shift_sources', 'A change has inconsistent execution evidence.', 409)
    valid_scope = set(sources.scope)
    publication_ids = set()
    for publication in sources.publications:
        if publication.change_id not in valid_scope or publication.notice_id in publication_ids:
            raise ServiceError('invalid_shift_sources', 'A publication has inconsistent shift provenance.', 409)
        publication_ids.add(publication.notice_id)
    return tuple(waiting)
