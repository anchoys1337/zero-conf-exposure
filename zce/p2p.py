"""Minimal Bitcoin peer-to-peer client.

This is not a node. It stores no chain, validates nothing, announces nothing and
answers no requests for data. It performs the handshake, asks for the transactions
its peers announce, and hands the raw bytes on."""

import queue
import socket
import threading
import time

from zce.protocol import (
    MSG_TX,
    build_getdata_payload,
    build_message,
    build_version_payload,
    parse_inv,
    parse_messages,
)

DNS_SEEDS = (
    "seed.bitcoin.sipa.be",
    "dnsseed.bluematt.me",
    "seed.bitcoinstats.com",
    "seed.bitcoin.jonasschnelli.ch",
    "seed.btc.petertodd.net",
    "seed.bitcoin.sprovoost.nl",
    "dnsseed.emzy.de",
    "seed.bitcoin.wiz.biz",
)
DEFAULT_PORT = 8333
HANDSHAKE_TIMEOUT = 20
READ_TIMEOUT = 90


def discover_peers(limit=64):
    """Resolve the DNS seeds into IPv4 peer addresses.

    Seeds go down from time to time; failures are skipped rather than fatal."""
    found = []
    for seed in DNS_SEEDS:
        try:
            for info in socket.getaddrinfo(
                seed, DEFAULT_PORT, socket.AF_INET, socket.SOCK_STREAM
            ):
                ip = info[4][0]
                if ip not in found:
                    found.append(ip)
        except OSError:
            continue
        if len(found) >= limit:
            break
    return found[:limit]


class PeerThread(threading.Thread):
    """One connection to one peer, pushing raw transaction bytes onto a queue."""

    def __init__(self, ip, out_queue, stop_event, port=DEFAULT_PORT):
        super().__init__(daemon=True)
        self.ip = ip
        self.port = port
        self.out_queue = out_queue
        self.stop_event = stop_event
        self.sock = None
        self.txs_received = 0
        self.error = None

    def run(self):
        try:
            self._connect()
            self._pump()
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            if self.sock is not None:
                try:
                    self.sock.close()
                except OSError:
                    pass

    def _connect(self):
        self.sock = socket.create_connection(
            (self.ip, self.port), timeout=HANDSHAKE_TIMEOUT
        )
        self.sock.sendall(
            build_message("version", build_version_payload(self.ip, self.port))
        )
        buf = b""
        deadline = time.time() + HANDSHAKE_TIMEOUT
        got_version = False
        while time.time() < deadline:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("peer closed during handshake")
            buf += chunk
            messages, buf = parse_messages(buf)
            for command, _payload in messages:
                if command == "version":
                    got_version = True
                    self.sock.sendall(build_message("verack", b""))
                elif command == "verack" and got_version:
                    self.sock.settimeout(READ_TIMEOUT)
                    return
        raise TimeoutError("handshake did not complete")

    def _pump(self):
        buf = b""
        while not self.stop_event.is_set():
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                raise ConnectionError("peer closed the connection")
            buf += chunk
            messages, buf = parse_messages(buf)
            for command, payload in messages:
                self._handle(command, payload)

    def _handle(self, command, payload):
        if command == "inv":
            wanted = [item for item in parse_inv(payload) if item[0] == MSG_TX]
            if wanted:
                self.sock.sendall(
                    build_message("getdata", build_getdata_payload(wanted))
                )
        elif command == "tx":
            self.txs_received += 1
            try:
                self.out_queue.put(payload, timeout=5)
            except queue.Full:
                # The consumer is behind. Dropping is better than stalling every peer;
                # the collector reports the drop count.
                pass
        elif command == "ping":
            # A peer that gets no pong disconnects, which would end a long run early.
            self.sock.sendall(build_message("pong", payload[:8]))
