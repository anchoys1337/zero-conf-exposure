"""Bitcoin P2P wire format: framing, checksums, and compact integers.

Pure byte manipulation with no I/O, so every function here is directly testable.
"""

import hashlib
import random
import socket
import struct
import time

MAGIC_MAINNET = bytes.fromhex("f9beb4d9")
HEADER_SIZE = 24
MSG_TX = 1
PROTOCOL_VERSION = 70015


def sha256d(data):
    """Double SHA-256, the checksum and hash primitive used throughout Bitcoin."""
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def encode_varint(n):
    """Encode an integer in Bitcoin's CompactSize format."""
    if n < 0xFD:
        return struct.pack("<B", n)
    if n <= 0xFFFF:
        return b"\xfd" + struct.pack("<H", n)
    if n <= 0xFFFFFFFF:
        return b"\xfe" + struct.pack("<I", n)
    return b"\xff" + struct.pack("<Q", n)


def decode_varint(buf, offset):
    """Decode a CompactSize at offset. Returns (value, offset_after)."""
    prefix = buf[offset]
    if prefix < 0xFD:
        return prefix, offset + 1
    if prefix == 0xFD:
        return struct.unpack_from("<H", buf, offset + 1)[0], offset + 3
    if prefix == 0xFE:
        return struct.unpack_from("<I", buf, offset + 1)[0], offset + 5
    return struct.unpack_from("<Q", buf, offset + 1)[0], offset + 9


def build_message(command, payload, magic=MAGIC_MAINNET):
    """Wrap a payload in a wire message header."""
    name = command.encode("ascii")
    if len(name) > 12:
        raise ValueError(f"command name too long: {command}")
    header = magic + name.ljust(12, b"\x00") + struct.pack("<I", len(payload))
    return header + sha256d(payload)[:4] + payload


def parse_messages(buf, magic=MAGIC_MAINNET):
    """Pull every complete message out of a receive buffer.

    Returns (messages, remainder). Messages with a bad checksum are dropped rather
    than raised on: a single corrupt message should not kill a long-running peer
    connection. Garbage before the next magic marker is skipped."""
    messages = []
    offset = 0
    while True:
        start = buf.find(magic, offset)
        if start < 0:
            # keep only a possible partial magic at the tail
            tail = max(len(buf) - (len(magic) - 1), offset)
            return messages, buf[tail:]
        if len(buf) - start < HEADER_SIZE:
            return messages, buf[start:]
        length = struct.unpack_from("<I", buf, start + 16)[0]
        end = start + HEADER_SIZE + length
        if len(buf) < end:
            return messages, buf[start:]
        command = buf[start + 4 : start + 16].rstrip(b"\x00").decode("ascii", "replace")
        checksum = buf[start + 20 : start + 24]
        payload = buf[start + HEADER_SIZE : end]
        if sha256d(payload)[:4] == checksum:
            messages.append((command, payload))
        offset = end


def _net_addr(services, ip, port):
    """A 26-byte network address entry: services, IPv4-mapped IPv6, big-endian port."""
    return (
        struct.pack("<Q", services)
        + b"\x00" * 10
        + b"\xff\xff"
        + socket.inet_aton(ip)
        + struct.pack(">H", port)
    )


def build_version_payload(peer_ip, peer_port, user_agent=b"/zce:0.1/"):
    """Build a version payload announcing a non-serving, relay-wanting node.

    Services is 0: we serve nothing. The trailing relay byte must be 1 or the peer
    will never announce transactions to us, which is the entire point. We do not
    send wtxidrelay, so announcements arrive as MSG_TX with plain txids."""
    payload = struct.pack("<iQq", PROTOCOL_VERSION, 0, int(time.time()))
    payload += _net_addr(0, peer_ip, peer_port)
    payload += _net_addr(0, "0.0.0.0", 0)
    payload += struct.pack("<Q", random.getrandbits(64))
    payload += encode_varint(len(user_agent)) + user_agent
    payload += struct.pack("<i", 0)
    payload += b"\x01"
    return payload


def parse_inv(payload):
    """Parse an inv or getdata payload into a list of (type, hash) pairs."""
    count, offset = decode_varint(payload, 0)
    items = []
    for _ in range(count):
        kind = struct.unpack_from("<I", payload, offset)[0]
        items.append((kind, payload[offset + 4 : offset + 36]))
        offset += 36
    return items


def build_inv_payload(items):
    """Build an inv or getdata payload from (type, hash) pairs."""
    payload = encode_varint(len(items))
    for kind, digest in items:
        payload += struct.pack("<I", kind) + digest
    return payload


# getdata shares the inv payload format; the alias makes call sites say what they mean.
build_getdata_payload = build_inv_payload


def hash_to_txid(digest):
    """Wire hashes are internal byte order; display txids are the reverse."""
    return digest[::-1].hex()
