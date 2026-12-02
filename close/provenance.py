from close.reconcile import ShiftSources


def build_shift_contents(sources: ShiftSources) -> list[dict]:
    publications = {change_id: [] for change_id in sources.scope}
    for publication in sorted(sources.publications, key=lambda item: item.notice_id):
        publications[publication.change_id].append(publication.public_record())
    contents = []
    for change_id in sources.scope:
        record = sources.rounds[change_id]
        if record is None or record.result is None:
            raise ValueError('shift contents require settled rounds')
        contents.append({
            'change_id': change_id,
            'result': list(record.result),
            'receipts': [receipt.public_record() for receipt in record.receipts],
            'notices': publications[change_id],
        })
    return contents
