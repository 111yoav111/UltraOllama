"""Packet format (ported from DCP's test_packets.py, generic payloads instead of tasks)."""

from __future__ import annotations

import msgpack
import pytest
import zstandard as zstd

from ultraollama.power.core import packets as p


def packet(payload, flag=None, **header):
    flag = flag or p.PACKET_FLAGS.task_request
    return p.TaskPacket.from_payload(payload, flag, **header).to_bytes()


def test_task_request_round_trip():
    payload = {"model": "llama3:8b", "n": 3, "blob": b"\x00\x01"}
    pkt = p.parse_packet(packet(payload, priority=3))
    assert isinstance(pkt, p.TaskPacket)
    assert pkt.packet_type is p.PACKET_FLAGS.task_request
    assert pkt.priority == 3
    assert pkt.kind is p.PayloadKind.generic
    assert not pkt.is_subtask
    assert pkt.unpack_payload() == payload


def test_header_fields_survive_the_wire():
    raw = packet({"part": 1}, p.PACKET_FLAGS.subtask_request, parent_id=7, subtask_index=1, total_subtasks=2)
    pkt = p.parse_packet(raw)
    assert (pkt.packet_type, pkt.parent_id, pkt.subtask_index, pkt.total_subtasks) == (
        p.PACKET_FLAGS.subtask_request,
        7,
        1,
        2,
    )
    assert pkt.is_subtask


def test_wire_ids_are_unique_and_nonzero():
    ids = {p.parse_packet(packet({})).task_id for _ in range(50)}
    assert len(ids) == 50 and p.NO_PARENT not in ids


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\xff" + b"\x00" * 40,  # unknown flag
        bytes([p.PACKET_FLAGS.ctrl_hello.value]) + b"\x00" * 11,  # DCP's plaintext control packet: refused
        packet({"a": 1})[:10],  # truncated header
        packet({"a": 1})[:-1],  # truncated payload
        packet({"a": 1}) + packet({"b": 2}),  # one frame carries exactly one packet
    ],
)
def test_malformed_input_raises_instead_of_returning_none(raw):
    with pytest.raises(ValueError):
        p.parse_packet(raw)


def _packet_with_raw_payload(raw_payload: bytes) -> p.TaskPacket:
    pkt = p.TaskPacket.from_payload({}, p.PACKET_FLAGS.task_request)
    pkt.raw_payload = raw_payload
    return p.parse_packet(pkt.to_bytes())


def test_payload_must_be_a_dict():
    pkt = _packet_with_raw_payload(zstd.ZstdCompressor().compress(msgpack.packb([1, 2, 3])))
    with pytest.raises(ValueError):
        pkt.unpack_payload()


def test_garbage_payload_raises_value_error():
    pkt = _packet_with_raw_payload(b"not zstd at all")
    with pytest.raises(ValueError):
        pkt.unpack_payload()


def test_decompression_bomb_is_refused():
    bomb = zstd.ZstdCompressor().compress(msgpack.packb({"x": b"\x00" * (p.MAX_DECOMPRESSED_BYTES + 1)}))
    assert len(bomb) < 100_000
    pkt = _packet_with_raw_payload(bomb)
    with pytest.raises(ValueError):
        pkt.unpack_payload()


def test_payload_cannot_carry_objects():
    """msgpack ext types (DCP replaced pickle to stop RCE) must not decode into objects."""
    pkt = _packet_with_raw_payload(zstd.ZstdCompressor().compress(msgpack.packb({"x": msgpack.ExtType(5, b"evil")})))
    value = pkt.unpack_payload()
    assert isinstance(value["x"], msgpack.ExtType)  # inert data, never instantiated


def test_control_type_is_not_a_task_packet():
    with pytest.raises(ValueError):
        p.TaskPacket.from_payload({}, p.PACKET_FLAGS.ctrl_hello)


# ----- review regressions: zstd/msgpack bomb -----------------------------------------------


def _empty_maps_bomb(count: int) -> p.TaskPacket:
    """An array of ``count`` empty maps: 1 byte each on the wire, ~64 bytes each once decoded."""
    raw = b"\xdd" + count.to_bytes(4, "big") + b"\x80" * count
    return _packet_with_raw_payload(zstd.ZstdCompressor(level=19).compress(raw))


def test_tiny_bomb_is_refused_fast_and_without_memory_under_a_small_cap():
    import time
    import tracemalloc

    pkt = _empty_maps_bomb(10_000_000)
    assert pkt.payload_size < 1000  # the reviewer's PoC: a ~400-byte hello
    tracemalloc.start()
    start = time.monotonic()
    try:
        with pytest.raises(ValueError):
            pkt.unpack_payload(64 * 1024)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert time.monotonic() - start < 0.5
    assert peak < 2 * 1024 * 1024  # was ~720 MB


def test_container_budget_refuses_many_small_maps_under_the_size_cap():
    with pytest.raises(ValueError, match="invalid TaskPacket payload"):
        _empty_maps_bomb(5_000).unpack_payload(64 * 1024)  # 5 KB, under the cap, but 5000 dicts
    with pytest.raises(ValueError, match="must be a dict"):
        _empty_maps_bomb(500).unpack_payload(64 * 1024)  # within budget: decoded, then refused as not a dict


def test_payload_cap_applies_to_the_decompressed_size():
    pkt = p.parse_packet(packet({"x": b"\x00" * 100_000}))
    assert pkt.payload_size < 1000
    with pytest.raises(ValueError, match="invalid TaskPacket payload"):
        pkt.unpack_payload(64 * 1024)
    assert pkt.unpack_payload(200_000)["x"] == b"\x00" * 100_000


def test_declared_msgpack_lengths_beyond_the_cap_are_refused():
    raw = b"\x81\xa1k\xdb" + (10**9).to_bytes(4, "big")  # {"k": <a 1 GB string>}, header only
    with pytest.raises(ValueError, match="invalid TaskPacket payload"):
        _packet_with_raw_payload(zstd.ZstdCompressor().compress(raw)).unpack_payload(64 * 1024)
