import struct

import pytest

from zce.protocol import (
    MAGIC_MAINNET,
    MSG_TX,
    build_inv_payload,
    build_message,
    build_version_payload,
    decode_varint,
    encode_varint,
    hash_to_txid,
    parse_inv,
    parse_messages,
    sha256d,
)


def test_sha256d_known_vector():
    # double SHA-256 of the empty string
    assert sha256d(b"").hex() == (
        "5df6e0e2761359d30a8275058e299fcc0381534545f55cf43e41983f5d4c9456"
    )


@pytest.mark.parametrize(
    "value", [0, 1, 0xFC, 0xFD, 0xFFFF, 0x10000, 0xFFFFFFFF, 0x100000000]
)
def test_varint_roundtrip(value):
    encoded = encode_varint(value)
    decoded, offset = decode_varint(encoded, 0)
    assert decoded == value
    assert offset == len(encoded)


def test_varint_uses_shortest_encoding():
    assert len(encode_varint(0xFC)) == 1
    assert len(encode_varint(0xFD)) == 3
    assert len(encode_varint(0x10000)) == 5
    assert len(encode_varint(0x100000000)) == 9


def test_build_message_envelope():
    msg = build_message("verack", b"")
    assert msg[:4] == MAGIC_MAINNET
    assert msg[4:16] == b"verack\x00\x00\x00\x00\x00\x00"
    assert msg[16:20] == b"\x00\x00\x00\x00"
    assert msg[20:24] == sha256d(b"")[:4]
    assert len(msg) == 24


def test_parse_messages_single():
    msg = build_message("ping", b"12345678")
    parsed, rest = parse_messages(msg)
    assert parsed == [("ping", b"12345678")]
    assert rest == b""


def test_parse_messages_multiple_and_partial():
    stream = build_message("verack", b"") + build_message("ping", b"abcdefgh")
    partial = stream[:-3]
    parsed, rest = parse_messages(partial)
    assert parsed == [("verack", b"")]
    assert len(rest) == len(partial) - 24

    parsed, rest = parse_messages(stream)
    assert parsed == [("verack", b""), ("ping", b"abcdefgh")]
    assert rest == b""


def test_parse_messages_skips_bad_checksum():
    msg = bytearray(build_message("ping", b"12345678"))
    msg[20] ^= 0xFF
    parsed, rest = parse_messages(bytes(msg))
    assert parsed == []
    assert rest == b""


def test_parse_messages_resyncs_on_garbage():
    stream = b"\x00\x01\x02" + build_message("verack", b"")
    parsed, rest = parse_messages(stream)
    assert parsed == [("verack", b"")]
    assert rest == b""


def test_version_payload_layout():
    payload = build_version_payload("192.0.2.1", 8333)
    version, services, _timestamp = struct.unpack_from("<iQq", payload, 0)
    assert version == 70015
    assert services == 0
    # relay flag is the final byte and must be true, or the peer sends us no tx invs
    assert payload[-1:] == b"\x01"
    # user agent appears verbatim
    assert b"/zce:0.1/" in payload


def test_version_payload_encodes_peer_address():
    payload = build_version_payload("192.0.2.1", 8333)
    addr_recv = payload[20:46]
    assert addr_recv[8:18] == b"\x00" * 10
    assert addr_recv[18:20] == b"\xff\xff"
    assert addr_recv[20:24] == bytes([192, 0, 2, 1])
    assert addr_recv[24:26] == struct.pack(">H", 8333)


def test_inv_roundtrip():
    items = [(MSG_TX, bytes(range(32))), (2, bytes(range(32, 64)))]
    payload = build_inv_payload(items)
    assert parse_inv(payload) == items


def test_parse_inv_empty():
    assert parse_inv(build_inv_payload([])) == []


def test_hash_to_txid_reverses_byte_order():
    wire = bytes.fromhex(
        "324585ca0b2861b5fdf639fef1d8d19b3250d488b3ccb5f55f2bacd0541dff00"
    )
    assert hash_to_txid(wire) == (
        "00ff1d54d0ac2b5ff5b5ccb388d450329bd1d8f1fe39f6fdb561280bca854532"
    )
