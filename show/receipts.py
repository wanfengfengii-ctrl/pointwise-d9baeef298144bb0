from dataclasses import dataclass
import json
import sqlite3


@dataclass(frozen=True, slots=True)
class AdvanceReceipt:
    show: int
    request: str
    expected: str
    response: dict


def create_receipt_tables(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS advance_receipts (
            show INTEGER NOT NULL REFERENCES shows(show),
            request TEXT NOT NULL,
            expected TEXT NOT NULL,
            response_json TEXT NOT NULL,
            PRIMARY KEY (show, request)
        )
    ''')


def get_receipt(db: sqlite3.Connection, show: int, request: str) -> AdvanceReceipt | None:
    row = db.execute('''
        SELECT expected, response_json FROM advance_receipts WHERE show = ? AND request = ?
    ''', (show, request)).fetchone()
    if row is None:
        return None
    return AdvanceReceipt(show, request, row[0], json.loads(row[1]))


def receipt_matches(receipt: AdvanceReceipt, expected: str) -> bool:
    return receipt.expected == expected


def insert_receipt(db: sqlite3.Connection, receipt: AdvanceReceipt):
    db.execute('INSERT INTO advance_receipts VALUES (?, ?, ?, ?)',
               (receipt.show, receipt.request, receipt.expected, json.dumps(receipt.response)))
