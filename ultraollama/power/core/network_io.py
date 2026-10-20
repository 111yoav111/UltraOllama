"""Reading and writing packets on an asyncio stream, inherited from DCP.

Every packet is exactly one encrypted frame of a ``SessionCrypto`` session;
nothing is read in plaintext after the handshake (``encrypt_layer.py``).

All writes to one connection go through a shared ``asyncio.Lock`` so frames
written from different tasks never interleave.
"""

from __future__ import annotations

import asyncio
import logging

from .encrypt_layer import SessionCrypto
from .packets import Packet, parse_packet

log = logging.getLogger("ollamapower.net")


async def read_one_packet(reader: asyncio.StreamReader, crypto: SessionCrypto) -> Packet | None:
    """Read exactly one packet. ``None`` on a clean end of stream; ``ValueError`` on bad data."""
    plaintext = await crypto.decrypt_from_reader(reader)
    if plaintext is None:
        return None
    pkt = parse_packet(plaintext)
    log.debug("recv %r", pkt)
    return pkt


async def send_packet(writer: asyncio.StreamWriter, lock: asyncio.Lock, data: bytes, crypto: SessionCrypto) -> None:
    """Write one already-built packet, encrypted.

    Encryption happens under the lock so frames hit the wire in counter order.
    """
    async with lock:
        writer.write(crypto.encrypt(data))
        await writer.drain()
