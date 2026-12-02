from dataclasses import dataclass
import sqlite3

from notice.publication import Publication
from notice.reader import list_published_for_changes
from switch.lookup import read_settled_change
from switch.reconcile import RoundReconciliation


@dataclass(frozen=True)
class ShiftSources:
    scope: tuple[str, ...]
    rounds: dict[str, RoundReconciliation | None]
    publications: tuple[Publication, ...]


def collect_shift_sources(db: sqlite3.Connection, change_ids: tuple[str, ...]) -> ShiftSources:
    rounds = {change_id: read_settled_change(db, change_id) for change_id in change_ids}
    return ShiftSources(change_ids, rounds, list_published_for_changes(db, change_ids))
