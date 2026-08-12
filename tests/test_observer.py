import pytest
from embit.script import Script
from embit.transaction import Transaction, TransactionInput, TransactionOutput

from zce import db
from zce.observer import Observer, summarise


def build_raw(parent_txid_hex, vout, outputs):
    """Build a real serialised transaction so the parser is exercised, not mocked."""
    vin = [TransactionInput(bytes.fromhex(parent_txid_hex), vout)]
    vout_list = [
        TransactionOutput(value, Script(bytes.fromhex(spk))) for spk, value in outputs
    ]
    return Transaction(vin=vin, vout=vout_list).serialize()


PARENT = "aa" * 32
MERCHANT = "0014" + "11" * 20
CHANGE = "0014" + "22" * 20


def test_summarise_extracts_inputs_and_outputs():
    raw = build_raw(PARENT, 0, [(MERCHANT, 100_000), (CHANGE, 50_000)])
    tx = summarise(raw, first_seen=123.0)
    assert tx.inputs == (f"{PARENT}:0",)
    assert tx.outputs == ((MERCHANT, 100_000), (CHANGE, 50_000))
    assert tx.first_seen == 123.0
    assert len(tx.txid) == 64


@pytest.fixture
def observer(tmp_path):
    conn = db.connect(str(tmp_path / "t.sqlite"))
    return Observer(conn, db.start_run(conn, "test"))


def test_first_sighting_is_not_a_conflict(observer):
    raw = build_raw(PARENT, 0, [(MERCHANT, 100_000)])
    assert observer.ingest(raw, now=1.0) is None
    assert observer.seen == 1


def test_same_transaction_twice_is_not_a_conflict(observer):
    raw = build_raw(PARENT, 0, [(MERCHANT, 100_000)])
    observer.ingest(raw, now=1.0)
    assert observer.ingest(raw, now=2.0) is None
    assert observer.conflicts == 0


def test_second_spender_of_the_same_outpoint_is_a_conflict(observer):
    first = build_raw(PARENT, 0, [(MERCHANT, 100_000)])
    second = build_raw(PARENT, 0, [(CHANGE, 99_000)])
    observer.ingest(first, now=1.0)
    pair = observer.ingest(second, now=2.0)
    assert pair is not None
    a, b = pair
    assert a.first_seen == 1.0
    assert b.first_seen == 2.0
    assert observer.conflicts == 1


def test_different_outpoints_do_not_conflict(observer):
    observer.ingest(build_raw(PARENT, 0, [(MERCHANT, 100_000)]), now=1.0)
    assert observer.ingest(build_raw(PARENT, 1, [(MERCHANT, 100_000)]), now=2.0) is None


def test_unparsable_input_is_counted_not_raised(observer):
    assert observer.ingest(b"\x00\x01\x02", now=1.0) is None
    assert observer.unparsed == 1


def test_prune_drops_entries_past_retention(observer):
    observer.ingest(build_raw(PARENT, 0, [(MERCHANT, 100_000)]), now=1.0)
    removed = observer.prune(now=1.0 + observer.retention_seconds + 1)
    assert removed == 1
    # the outpoint is free again, so a later spender is no longer flagged
    assert (
        observer.ingest(build_raw(PARENT, 0, [(CHANGE, 99_000)]), now=100_000.0) is None
    )


def test_conflict_is_persisted(observer):
    observer.ingest(build_raw(PARENT, 0, [(MERCHANT, 100_000)]), now=1.0)
    observer.ingest(build_raw(PARENT, 0, [(CHANGE, 99_000)]), now=2.0)
    observer.conn.commit()
    assert len(db.load_conflicts(observer.conn)) == 1
