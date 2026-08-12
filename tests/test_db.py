from zce import db
from zce.classify import TxSummary

A = TxSummary("aa", ("p:0",), (("0014" + "11" * 20, 100),), 1000.0)
B = TxSummary("bb", ("p:0",), (("0014" + "22" * 20, 90),), 1005.0)


def test_schema_created_on_connect(tmp_path):
    conn = db.connect(str(tmp_path / "t.sqlite"))
    tables = {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"runs", "transactions", "conflicts"} <= tables


def test_run_lifecycle(tmp_path):
    conn = db.connect(str(tmp_path / "t.sqlite"))
    run_id = db.start_run(conn, "test run")
    db.finish_run(conn, run_id, seen=10, conflicts=2, unparsed=1)
    row = conn.execute(
        "SELECT seen, conflicts, unparsed, ended_at FROM runs WHERE id=?", (run_id,)
    ).fetchone()
    assert row[0] == 10 and row[1] == 2 and row[2] == 1
    assert row[3] is not None


def test_conflict_roundtrip(tmp_path):
    conn = db.connect(str(tmp_path / "t.sqlite"))
    run_id = db.start_run(conn, "test run")
    db.record_conflict(conn, run_id, A, B)
    conn.commit()
    pairs = db.load_conflicts(conn)
    assert len(pairs) == 1
    loaded_a, loaded_b = pairs[0]
    assert loaded_a == A
    assert loaded_b == B


def test_recording_the_same_conflict_twice_keeps_one(tmp_path):
    conn = db.connect(str(tmp_path / "t.sqlite"))
    run_id = db.start_run(conn, "test run")
    db.record_conflict(conn, run_id, A, B)
    db.record_conflict(conn, run_id, A, B)
    conn.commit()
    assert len(db.load_conflicts(conn)) == 1


def test_recent_outpoints_rebuilds_the_index(tmp_path):
    conn = db.connect(str(tmp_path / "t.sqlite"))
    run_id = db.start_run(conn, "test run")
    db.record_tx(conn, run_id, A)
    conn.commit()
    assert db.recent_outpoints(conn, since=0.0) == {"p:0": "aa"}
    assert db.recent_outpoints(conn, since=2000.0) == {}
