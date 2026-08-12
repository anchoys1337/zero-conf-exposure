"""Command-line entry point: python -m zce collect | report"""

import argparse
import queue
import signal
import sys
import threading
import time

from zce import db
from zce.observer import Observer
from zce.p2p import PeerThread, discover_peers

PRUNE_INTERVAL_SECONDS = 600
STATUS_INTERVAL_SECONDS = 30


def cmd_collect(args):
    conn = db.connect(args.db)
    run_id = db.start_run(conn, args.note)
    observer = Observer(conn, run_id, retention_seconds=args.retention_hours * 3600)

    # Resume detection ability across restarts against the same database.
    restored = db.recent_outpoints(conn, since=time.time() - observer.retention_seconds)
    observer.spenders.update(restored)
    if restored:
        print(f"Restored {len(restored):,} outpoints from previous runs")

    peers = discover_peers(limit=args.peers * 8)
    if not peers:
        print("ERROR: no peers could be resolved from the DNS seeds", file=sys.stderr)
        return 1
    print(f"Resolved {len(peers)} peer addresses, connecting to {args.peers}")

    work = queue.Queue(maxsize=20000)
    stop = threading.Event()
    reserve = list(peers)
    threads = []

    def dial(count):
        """Start up to count new peer threads from the reserve list."""
        started = []
        while reserve and len(started) < count:
            thread = PeerThread(reserve.pop(0), work, stop)
            thread.start()
            started.append(thread)
        return started

    threads.extend(dial(args.peers))

    signal.signal(signal.SIGINT, lambda *_: stop.set())

    deadline = time.time() + args.minutes * 60 if args.minutes else None
    last_prune = last_status = time.time()
    started = time.time()

    while not stop.is_set():
        if deadline is not None and time.time() >= deadline:
            break
        try:
            raw = work.get(timeout=1.0)
        except queue.Empty:
            raw = None
        if raw is not None:
            conflict = observer.ingest(raw, now=time.time())
            if conflict is not None:
                original, replacement = conflict
                print(f"conflict: {original.txid} replaced by {replacement.txid}")

        now = time.time()
        if now - last_prune > PRUNE_INTERVAL_SECONDS:
            observer.prune(now)
            last_prune = now
        if now - last_status > STATUS_INTERVAL_SECONDS:
            # Commit on the status cadence, not the prune cadence: an interrupted
            # multi-hour run should lose seconds of work, not minutes.
            conn.commit()
            # Peers drop over a long run. Without refilling, a multi-hour collection
            # slowly goes deaf and the sample quietly stops growing.
            threads = [t for t in threads if t.is_alive()]
            missing = args.peers - len(threads)
            if missing > 0:
                replacements = dial(missing)
                threads.extend(replacements)
                if replacements:
                    print(f"Replaced {len(replacements)} dropped peer(s)")
                elif not reserve:
                    reserve.extend(discover_peers(limit=args.peers * 8))
            print(
                f"[{(now - started) / 60:6.1f} min] seen {observer.seen:,} "
                f"conflicts {observer.conflicts:,} unparsed {observer.unparsed:,} "
                f"queue {work.qsize():,} peers {len(threads)}/{args.peers}"
            )
            last_status = now

    stop.set()
    db.finish_run(conn, run_id, observer.seen, observer.conflicts, observer.unparsed)
    conn.commit()
    conn.close()
    print(
        f"\nRun finished: {observer.seen:,} transactions, "
        f"{observer.conflicts:,} conflicts, {observer.unparsed:,} unparsed"
    )
    return 0


def cmd_report(args):
    import os

    from zce.report import render_findings, summarise_conflicts

    conn = db.connect(args.db)
    pairs = db.load_conflicts(conn)
    run_rows = conn.execute(
        "SELECT id, seen, conflicts, unparsed FROM runs"
        " WHERE ended_at IS NOT NULL ORDER BY id"
    ).fetchall()
    summary = summarise_conflicts(pairs)
    text = render_findings(summary, run_rows)
    with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)

    # A single figure carrying its own surface, referenced from markdown with a
    # relative path. Theme-specific images would need a <picture> element, and GitHub
    # leaves relative paths inside raw HTML unrewritten, so those links break.
    if summary["total"]:
        try:
            from zce.chart import save_verdict_chart
        except ImportError:
            print("(!) Pillow is not installed; skipping the chart", file=sys.stderr)
        else:
            os.makedirs(args.assets, exist_ok=True)
            path = os.path.join(args.assets, "verdicts.png")
            save_verdict_chart(summary, path, args.chart_mode)
            print(f"Wrote {path}")

    conn.close()
    print(f"Wrote {args.out} from {len(pairs)} recorded conflicts")
    return 0


def cmd_export(args):
    """Write a shareable copy holding only what the report needs.

    The transactions table exists so an interrupted run can rebuild its outpoint
    index; it is the bulk of the file and no figure depends on it. Dropping it makes
    the dataset small enough to live in the repository while keeping every published
    number reproducible."""
    source = db.connect(args.db)
    target = db.connect(args.out)
    for table in ("runs", "conflicts"):
        columns = [r[1] for r in source.execute(f"PRAGMA table_info({table})")]
        placeholders = ",".join("?" * len(columns))
        rows = source.execute(f"SELECT {','.join(columns)} FROM {table}").fetchall()
        target.executemany(
            f"INSERT OR REPLACE INTO {table} ({','.join(columns)})"
            f" VALUES ({placeholders})",
            rows,
        )
        print(f"copied {len(rows):,} rows from {table}")
    target.commit()
    target.execute("VACUUM")
    target.close()
    source.close()
    print(f"Wrote {args.out}")
    return 0


def main():
    parser = argparse.ArgumentParser(
        prog="zce", description="Observe Bitcoin transaction replacements"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    collect = sub.add_parser("collect", help="listen to peers and record conflicts")
    collect.add_argument(
        "--db", default="data/observations.sqlite", help="database path"
    )
    collect.add_argument(
        "--peers", type=int, default=8, help="peer connections to open"
    )
    collect.add_argument(
        "--minutes",
        type=int,
        default=0,
        help="stop after N minutes (0 = until interrupted)",
    )
    collect.add_argument("--note", default="", help="note recorded with this run")
    collect.add_argument(
        "--retention-hours",
        type=int,
        default=6,
        help="how long an outpoint stays in the index",
    )
    collect.set_defaults(func=cmd_collect)

    report = sub.add_parser("report", help="write FINDINGS.md from a collected database")
    # Defaults to the committed dataset so a fresh clone reproduces the published
    # findings with no arguments; pass --db to report on your own collection.
    report.add_argument(
        "--db", default="data/replacements.sqlite", help="database path"
    )
    report.add_argument("--out", default="FINDINGS.md", help="output path")
    report.add_argument(
        "--assets", default="assets", help="directory for the generated chart"
    )
    report.add_argument(
        "--chart-mode",
        default="light",
        choices=("light", "dark"),
        help="palette the chart carries; it supplies its own surface either way",
    )
    report.set_defaults(func=cmd_report)

    export = sub.add_parser(
        "export", help="write a shareable database with only the report's inputs"
    )
    export.add_argument("--db", default="data/observations.sqlite", help="source path")
    export.add_argument(
        "--out", default="data/replacements.sqlite", help="destination path"
    )
    export.set_defaults(func=cmd_export)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
