"""Detect replacements by watching which transaction claims each outpoint.

A replacement is a conflict over a previous output: two different transactions both
spending the same coin. Only one can ever confirm, so the second sighting of an
outpoint under a new txid is the event this project counts."""

from embit.transaction import Transaction

from zce import db
from zce.classify import TxSummary

DEFAULT_RETENTION_SECONDS = 6 * 60 * 60


def summarise(raw, first_seen):
    """Parse raw transaction bytes into the summary the rest of the system uses."""
    tx = Transaction.parse(raw)
    inputs = tuple(f"{vin.txid.hex()}:{vin.vout}" for vin in tx.vin)
    outputs = tuple((vout.script_pubkey.data.hex(), vout.value) for vout in tx.vout)
    return TxSummary(
        txid=tx.txid().hex(), inputs=inputs, outputs=outputs, first_seen=first_seen
    )


class Observer:
    """Holds the outpoint index and writes findings to the database.

    Single-threaded by design: peer threads hand raw bytes over a queue and exactly
    one consumer calls ingest, which keeps both the index and the SQLite connection
    free of locking concerns."""

    def __init__(self, conn, run_id, retention_seconds=DEFAULT_RETENTION_SECONDS):
        self.conn = conn
        self.run_id = run_id
        self.retention_seconds = retention_seconds
        self.spenders = {}  # outpoint -> txid
        self.summaries = {}  # txid -> TxSummary
        self.seen = 0
        self.conflicts = 0
        self.unparsed = 0

    def ingest(self, raw, now):
        """Take one raw transaction. Returns (original, replacement) on a conflict."""
        try:
            tx = summarise(raw, first_seen=now)
        except Exception:
            # Truncated or malformed payloads must not stop a multi-hour run. The
            # count is reported so the reader knows what fraction was dropped.
            self.unparsed += 1
            return None

        if tx.txid in self.summaries:
            return None

        self.seen += 1
        conflict = None
        for outpoint in tx.inputs:
            previous_txid = self.spenders.get(outpoint)
            if previous_txid is not None and previous_txid != tx.txid:
                original = self.summaries.get(previous_txid)
                if original is not None and conflict is None:
                    conflict = (original, tx)
            self.spenders[outpoint] = tx.txid

        self.summaries[tx.txid] = tx
        db.record_tx(self.conn, self.run_id, tx)

        if conflict is not None:
            self.conflicts += 1
            db.record_conflict(self.conn, self.run_id, conflict[0], conflict[1])
        return conflict

    def prune(self, now):
        """Drop entries older than the retention window. Returns how many were removed."""
        cutoff = now - self.retention_seconds
        stale = [txid for txid, tx in self.summaries.items() if tx.first_seen < cutoff]
        for txid in stale:
            tx = self.summaries.pop(txid)
            for outpoint in tx.inputs:
                if self.spenders.get(outpoint) == txid:
                    del self.spenders[outpoint]
        return len(stale)
