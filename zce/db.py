"""SQLite persistence.

Transactions and conflicts are stored separately: the transaction table exists so a
restarted run can rebuild its outpoint index, while the conflict table is the actual
dataset the report is built from."""

import json
import sqlite3
import time

from zce.classify import TxSummary

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note TEXT,
    started_at REAL NOT NULL,
    ended_at REAL,
    seen INTEGER,
    conflicts INTEGER,
    unparsed INTEGER
);
CREATE TABLE IF NOT EXISTS transactions (
    txid TEXT PRIMARY KEY,
    run_id INTEGER NOT NULL,
    first_seen REAL NOT NULL,
    inputs TEXT NOT NULL,
    outputs TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tx_first_seen ON transactions(first_seen);
CREATE TABLE IF NOT EXISTS conflicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    a_txid TEXT NOT NULL,
    b_txid TEXT NOT NULL,
    a_first_seen REAL NOT NULL,
    b_first_seen REAL NOT NULL,
    a_inputs TEXT NOT NULL,
    a_outputs TEXT NOT NULL,
    b_inputs TEXT NOT NULL,
    b_outputs TEXT NOT NULL,
    UNIQUE(a_txid, b_txid)
);
"""


def connect(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def start_run(conn, note):
    cur = conn.execute(
        "INSERT INTO runs (note, started_at) VALUES (?, ?)", (note, time.time())
    )
    conn.commit()
    return cur.lastrowid


def finish_run(conn, run_id, seen, conflicts, unparsed):
    conn.execute(
        "UPDATE runs SET ended_at=?, seen=?, conflicts=?, unparsed=? WHERE id=?",
        (time.time(), seen, conflicts, unparsed, run_id),
    )
    conn.commit()


def record_tx(conn, run_id, tx):
    conn.execute(
        "INSERT OR IGNORE INTO transactions (txid, run_id, first_seen, inputs, outputs)"
        " VALUES (?, ?, ?, ?, ?)",
        (tx.txid, run_id, tx.first_seen, json.dumps(tx.inputs), json.dumps(tx.outputs)),
    )


def record_conflict(conn, run_id, a, b):
    conn.execute(
        "INSERT OR IGNORE INTO conflicts (run_id, a_txid, b_txid, a_first_seen,"
        " b_first_seen, a_inputs, a_outputs, b_inputs, b_outputs)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            run_id,
            a.txid,
            b.txid,
            a.first_seen,
            b.first_seen,
            json.dumps(a.inputs),
            json.dumps(a.outputs),
            json.dumps(b.inputs),
            json.dumps(b.outputs),
        ),
    )


def _summary(txid, first_seen, inputs_json, outputs_json):
    return TxSummary(
        txid=txid,
        inputs=tuple(json.loads(inputs_json)),
        outputs=tuple(tuple(o) for o in json.loads(outputs_json)),
        first_seen=first_seen,
    )


def load_conflicts(conn):
    rows = conn.execute(
        "SELECT a_txid, a_first_seen, a_inputs, a_outputs,"
        " b_txid, b_first_seen, b_inputs, b_outputs FROM conflicts ORDER BY id"
    ).fetchall()
    return [(_summary(*row[:4]), _summary(*row[4:])) for row in rows]


def recent_outpoints(conn, since):
    """Rebuild the outpoint index from stored transactions, for resuming a run."""
    index = {}
    for txid, inputs_json in conn.execute(
        "SELECT txid, inputs FROM transactions WHERE first_seen >= ?", (since,)
    ):
        for outpoint in json.loads(inputs_json):
            index[outpoint] = txid
    return index
