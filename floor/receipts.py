from dataclasses import asdict, dataclass
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS preparations (
    preparation_id INTEGER PRIMARY KEY,
    change_id TEXT NOT NULL,
    room TEXT NOT NULL CHECK (room IN ('jia', 'yi')),
    scene_id TEXT NOT NULL REFERENCES scenes(scene_id),
    UNIQUE (change_id, room, scene_id)
);
CREATE TABLE IF NOT EXISTS execution_receipts (
    receipt_id TEXT NOT NULL UNIQUE,
    change_id TEXT NOT NULL REFERENCES changes(change_id),
    room TEXT NOT NULL CHECK (room IN ('jia', 'yi')),
    decision_id TEXT NOT NULL,
    before_scene TEXT NOT NULL REFERENCES scenes(scene_id),
    after_scene TEXT NOT NULL REFERENCES scenes(scene_id),
    applied INTEGER NOT NULL CHECK (applied IN (0, 1)),
    confirmed INTEGER NOT NULL CHECK (confirmed IN (0, 1)),
    PRIMARY KEY (change_id, room)
);
"""


@dataclass(frozen=True)
class PreparationReceipt:
    preparation_id: int
    change_id: str
    room: str
    scene_id: str


@dataclass(frozen=True)
class ExecutionReceipt:
    receipt_id: str
    change_id: str
    room: str
    decision_id: str
    before: str
    after: str
    applied: bool
    confirmed: bool

    def public_record(self) -> dict:
        record = asdict(self)
        del record['confirmed']
        return record


def save_preparation(db: sqlite3.Connection, change_id: str, room: str, scene_id: str) -> PreparationReceipt:
    db.execute(
        'INSERT INTO preparations(change_id, room, scene_id) VALUES (?, ?, ?) '
        'ON CONFLICT(change_id, room, scene_id) DO NOTHING', (change_id, room, scene_id),
    )
    row = db.execute(
        'SELECT preparation_id, change_id, room, scene_id FROM preparations '
        'WHERE change_id = ? AND room = ? AND scene_id = ?', (change_id, room, scene_id),
    ).fetchone()
    return PreparationReceipt(*row)


def get_preparation(db: sqlite3.Connection, preparation_id: int) -> PreparationReceipt | None:
    row = db.execute(
        'SELECT preparation_id, change_id, room, scene_id FROM preparations WHERE preparation_id = ?',
        (preparation_id,),
    ).fetchone()
    return PreparationReceipt(*row) if row is not None else None


def save_execution(db: sqlite3.Connection, receipt: ExecutionReceipt) -> None:
    db.execute(
        'INSERT INTO execution_receipts VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        (receipt.receipt_id, receipt.change_id, receipt.room, receipt.decision_id,
         receipt.before, receipt.after, receipt.applied, receipt.confirmed),
    )


def get_round_executions(db: sqlite3.Connection, change_id: str) -> tuple[ExecutionReceipt, ...]:
    rows = db.execute(
        'SELECT receipt_id, change_id, room, decision_id, before_scene, after_scene, applied, confirmed '
        'FROM execution_receipts WHERE change_id = ? ORDER BY room', (change_id,),
    )
    return tuple(ExecutionReceipt(*row[:6], bool(row[6]), bool(row[7])) for row in rows)


def confirm_execution(db: sqlite3.Connection, receipt: ExecutionReceipt) -> None:
    db.execute('UPDATE execution_receipts SET confirmed = 1 WHERE receipt_id = ?', (receipt.receipt_id,))
