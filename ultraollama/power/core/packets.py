"""Binary packet format of the control plane, inherited from DCP.

Every packet is a ``TaskPacket``: a 28-byte header (``!B B B B I Q Q H H``)
followed by a ``zstd(msgpack(dict))`` payload, and each one travels inside one
AES-GCM frame (see ``encrypt_layer.py``). The control plane sends only
``PACKET_FLAGS.message`` packets (see ``protocol.py``); the other numbers keep
DCP's wire values, so a DCP-era peer is recognised and refused rather than
misread.

Payloads are plain msgpack dicts - never pickled objects - so a peer can't
make us run code by sending a crafted packet.

Decoding is bounded twice, because a few hundred compressed bytes can expand
into millions of objects: the caller caps the decompressed size (tiny before
the peer has authenticated, see ``channel.py``), and msgpack is held to that
size per string/array/map plus a total budget of containers, so the cost of
decoding stays proportional to the cap rather than to what the peer claims.
"""

from __future__ import annotations

import enum
import itertools
import struct
from typing import Any

import msgpack
import zstandard as zstd


class PACKET_FLAGS(enum.Enum):  # noqa: N801 - DCP's wire-level name, kept recognisable
    task_request = 1  # hub asks a node to do something
    task_result = 2  # node answers
    task_ack = 3
    task_fail = 4
    subtask_request = 5
    subtask_result = 6
    message = 7  # a control-plane message (see protocol.py)

    # DCP's plaintext connection-control packets: never sent or accepted by UltraOllama.
    ctrl_hello = 10  # node connecting
    ctrl_welcome = 11  # hub accepted the node and assigns its id
    ctrl_heartbeat = 12
    ctrl_heartbeat_ack = 13
    ctrl_disconnect = 14
    ctrl_status = 15  # node load report


class PayloadKind(enum.Enum):
    """What a TaskPacket payload carries. DCP's render/simulation kinds are gone."""

    generic = 1
    message = 2


class STATUS_FLAGS(enum.Enum):  # noqa: N801 - wire-level name
    CREATED = 0
    RUNNING = 1
    DONE = 2
    FAILED = 3


TASK_HEADER_FORMAT = "!B B B B I Q Q H H"
TASK_HEADER_SIZE = struct.calcsize(TASK_HEADER_FORMAT)

ZSTD_COMPRESS_LEVEL = 3
# A decompressed payload larger than this is refused (zstd bomb protection); callers pass smaller caps.
MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024
# One map or array allowed per this many decompressed bytes: an empty map is 1 byte on the wire but
# ~64 bytes in Python, so without a budget 1 MB of payload could become 64 MB of dicts.
BYTES_PER_CONTAINER = 64
MIN_CONTAINERS = 64

NO_PARENT = 0
NO_SUBTASK = 0xFFFF

TASK_VALUES_SET = frozenset(f.value for f in PACKET_FLAGS if not f.name.startswith("ctrl_"))

# Wire-level packet ids; 0 is reserved for "no parent".
_id_counter = itertools.count(1)


def next_id() -> int:
    return next(_id_counter)


def _u8(value: int, name: str) -> int:
    if not 0 <= value <= 0xFF:
        raise ValueError(f"{name} must fit in one byte (got {value})")
    return value


class _ContainerBudget:
    """msgpack hook that refuses a payload once it has built too many maps and arrays."""

    __slots__ = ("left",)

    def __init__(self, max_out: int) -> None:
        self.left = max(MIN_CONTAINERS, max_out // BYTES_PER_CONTAINER)

    def __call__(self, value: Any) -> Any:
        self.left -= 1
        if self.left < 0:
            raise ValueError("too many maps and arrays in the payload")
        return value


class TaskPacket:
    """A header plus a compressed msgpack payload."""

    __slots__ = (
        "packet_type",
        "kind",
        "status",
        "priority",
        "task_id",
        "parent_id",
        "subtask_index",
        "total_subtasks",
        "raw_payload",
    )

    packet_type: PACKET_FLAGS
    kind: PayloadKind
    status: STATUS_FLAGS
    priority: int
    task_id: int
    parent_id: int | None
    subtask_index: int | None
    total_subtasks: int | None
    raw_payload: bytes

    @classmethod
    def from_payload(
        cls,
        payload: dict[str, Any],
        packet_type: PACKET_FLAGS,
        kind: PayloadKind = PayloadKind.generic,
        status: STATUS_FLAGS = STATUS_FLAGS.CREATED,
        priority: int = 1,
        parent_id: int | None = None,
        subtask_index: int | None = None,
        total_subtasks: int | None = None,
    ) -> TaskPacket:
        """Build a packet on the sending side; assigns a fresh wire id."""
        if packet_type.value not in TASK_VALUES_SET:
            raise ValueError(f"{packet_type.name} is not a task packet type")
        if not isinstance(payload, dict):
            raise TypeError("payload must be a dict")
        pkt = cls.__new__(cls)
        pkt.packet_type = packet_type
        pkt.kind = kind
        pkt.status = status
        pkt.priority = max(0, min(255, int(priority)))
        pkt.task_id = next_id()
        pkt.parent_id = parent_id
        pkt.subtask_index = subtask_index
        pkt.total_subtasks = total_subtasks
        raw = msgpack.packb(payload, use_bin_type=True)
        pkt.raw_payload = zstd.ZstdCompressor(level=ZSTD_COMPRESS_LEVEL).compress(raw)
        return pkt

    @classmethod
    def from_bytes(cls, data: bytes) -> TaskPacket:
        """Parse one packet on the receiving side. The payload stays compressed."""
        if len(data) < TASK_HEADER_SIZE:
            raise ValueError("data too short for a TaskPacket header")
        (
            packet_type,
            kind,
            status,
            priority,
            payload_size,
            task_id,
            parent_id,
            subtask_index,
            total_subtasks,
        ) = struct.unpack(TASK_HEADER_FORMAT, data[:TASK_HEADER_SIZE])
        if packet_type not in TASK_VALUES_SET:
            raise ValueError(f"not a task packet type: {packet_type}")
        end = TASK_HEADER_SIZE + payload_size
        if len(data) < end:
            raise ValueError("data too short for the TaskPacket payload")
        pkt = cls.__new__(cls)
        try:
            pkt.packet_type = PACKET_FLAGS(packet_type)
            pkt.kind = PayloadKind(kind)
            pkt.status = STATUS_FLAGS(status)
        except ValueError as exc:
            raise ValueError(f"invalid TaskPacket header: {exc}") from None
        pkt.priority = priority
        pkt.task_id = task_id
        pkt.parent_id = parent_id if parent_id != NO_PARENT else None
        pkt.subtask_index = subtask_index if subtask_index != NO_SUBTASK else None
        pkt.total_subtasks = total_subtasks if total_subtasks != NO_SUBTASK else None
        pkt.raw_payload = data[TASK_HEADER_SIZE:end]
        return pkt

    def unpack_payload(self, max_out: int = MAX_DECOMPRESSED_BYTES) -> dict[str, Any]:
        """Decompress and decode the payload; refuses anything but a dict.

        ``max_out`` caps the decompressed size, and through it every msgpack
        length and the number of maps/arrays, so a small packet can't expand
        into a large amount of memory or CPU time.
        """
        max_out = min(max_out, MAX_DECOMPRESSED_BYTES)
        try:
            # Stream with a hard cap: ``decompress(max_output_size=...)`` trusts the
            # size declared in the frame header, which an attacker controls.
            with zstd.ZstdDecompressor().stream_reader(self.raw_payload) as reader:
                raw = reader.read(max_out + 1)
            if len(raw) > max_out:
                raise ValueError("payload too large")
            value = msgpack.unpackb(
                raw,
                raw=False,
                strict_map_key=True,
                max_str_len=max_out,
                max_bin_len=max_out,
                max_ext_len=max_out,
                max_array_len=max_out,
                max_map_len=max_out // 2,
                object_hook=(budget := _ContainerBudget(max_out)),
                list_hook=budget,
            )
        except (zstd.ZstdError, ValueError, msgpack.ExtraData, msgpack.FormatError, msgpack.StackError) as exc:
            raise ValueError(f"invalid TaskPacket payload: {type(exc).__name__}") from None
        if not isinstance(value, dict):
            raise ValueError("TaskPacket payload must be a dict")
        return value

    def to_bytes(self) -> bytes:
        header = struct.pack(
            TASK_HEADER_FORMAT,
            self.packet_type.value,
            self.kind.value,
            self.status.value,
            _u8(self.priority, "priority"),
            len(self.raw_payload),
            self.task_id,
            self.parent_id if self.parent_id is not None else NO_PARENT,
            self.subtask_index if self.subtask_index is not None else NO_SUBTASK,
            self.total_subtasks if self.total_subtasks is not None else NO_SUBTASK,
        )
        return header + self.raw_payload

    @property
    def is_subtask(self) -> bool:
        return self.subtask_index is not None

    @property
    def payload_size(self) -> int:
        return len(self.raw_payload)

    def __repr__(self) -> str:
        return (
            f"TaskPacket(type={self.packet_type.name}, kind={self.kind.name}, status={self.status.name}, "
            f"priority={self.priority}, id={self.task_id})"
        )


Packet = TaskPacket


# ----- parsing -------------------------------------------------------------------------


def parse_packet(data: bytes) -> Packet:
    """Parse exactly one complete packet (the plaintext of one encrypted frame). ``ValueError`` if malformed."""
    if not data:
        raise ValueError("empty packet")
    if data[0] not in TASK_VALUES_SET:
        raise ValueError(f"unknown packet flag 0x{data[0]:02X}")
    if len(data) < TASK_HEADER_SIZE:
        raise ValueError("truncated TaskPacket header")
    payload_size = struct.unpack("!I", data[4:8])[0]
    if len(data) != TASK_HEADER_SIZE + payload_size:
        raise ValueError(f"expected one packet of {TASK_HEADER_SIZE + payload_size} bytes, got {len(data)}")
    return TaskPacket.from_bytes(data)
