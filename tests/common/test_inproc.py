"""The in-process transport between the gate and the hub: streams, failures, no lost chunks."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from ultraollama.common.inproc import QUEUE_SIZE, InProcessTransport


def app_sending(chunks: list[bytes], finish: bool = True, fail_after: bool = False):
    async def app(scope, receive, send):
        await receive()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        for chunk in chunks:
            await send({"type": "http.response.body", "body": chunk, "more_body": True})
            await asyncio.sleep(0)
        if fail_after:
            raise RuntimeError("the front door broke mid-stream")
        if finish:
            await send({"type": "http.response.body", "body": b"", "more_body": False})

    return app


async def read_all(app) -> list[bytes]:
    async with httpx.AsyncClient(transport=InProcessTransport(app), base_url="http://hub") as client:
        async with client.stream("POST", "/api/chat", content=b"{}") as r:
            return [chunk async for chunk in r.aiter_raw()]


async def test_every_chunk_arrives_in_order():
    chunks = [f"{i}\n".encode() for i in range(QUEUE_SIZE * 5)]
    assert b"".join(await read_all(app_sending(chunks))) == b"".join(chunks)


async def test_a_front_door_failing_mid_stream_is_an_error_not_a_hang():
    with pytest.raises(httpx.RemoteProtocolError, match="ended the response early"):
        await asyncio.wait_for(read_all(app_sending([b"a", b"b"], fail_after=True)), 5)


async def test_a_failure_with_a_full_queue_is_still_noticed():
    async def app(scope, receive, send):
        await receive()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        for _ in range(QUEUE_SIZE):  # fill the queue, then fail before the reader takes anything
            await send({"type": "http.response.body", "body": b"x", "more_body": True})
        raise RuntimeError("broke")

    async with httpx.AsyncClient(transport=InProcessTransport(app), base_url="http://hub") as client:
        async with client.stream("POST", "/", content=b"") as r:
            await asyncio.sleep(0.05)  # let the app fill the queue and end
            got = []
            with pytest.raises(httpx.RemoteProtocolError):
                async for chunk in r.aiter_raw():
                    got.append(chunk)
    assert len(got) == QUEUE_SIZE  # what it sent before failing still arrives
