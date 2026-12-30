import asyncio
from typing import Any, cast
from uuid import uuid4

import pytest

import app.features.source_retrieval.connection_registry as connection_registry_module
from app.features.source_retrieval.connection_registry import SourceClientConnection
from app.features.source_retrieval.schemas import ExactSourceRequest


def make_request(*, file_path: str = "src/example.py") -> ExactSourceRequest:
    return ExactSourceRequest(
        request_id=uuid4(),
        project_id=uuid4(),
        source_snapshot_id=uuid4(),
        source_version_key=uuid4(),
        file_path=file_path,
        start_line=3,
        read_length=7,
    )


def make_connection(websocket: Any) -> SourceClientConnection:
    return SourceClientConnection(
        project_id=uuid4(),
        source_snapshot_id=uuid4(),
        source_version_key=uuid4(),
        websocket=cast(Any, websocket),
    )


@pytest.mark.asyncio
async def test_send_serializes_backend_message() -> None:
    class RecordingWebSocket:
        def __init__(self) -> None:
            self.messages: list[dict[str, Any]] = []

        async def send_json(self, message: dict[str, Any]) -> None:
            self.messages.append(message)

    websocket = RecordingWebSocket()
    connection = make_connection(websocket)
    request = make_request()

    await connection.send(request)

    assert websocket.messages == [request.model_dump(mode="json")]


@pytest.mark.asyncio
async def test_concurrent_sends_are_serialized() -> None:
    class BlockingWebSocket:
        def __init__(self) -> None:
            self.first_started = asyncio.Event()
            self.release_first = asyncio.Event()
            self.active_sends = 0
            self.maximum_active_sends = 0
            self.paths: list[str] = []

        async def send_json(self, message: dict[str, Any]) -> None:
            self.active_sends += 1
            self.maximum_active_sends = max(
                self.maximum_active_sends,
                self.active_sends,
            )
            self.paths.append(message["file_path"])
            if len(self.paths) == 1:
                self.first_started.set()
                await self.release_first.wait()
            self.active_sends -= 1

    websocket = BlockingWebSocket()
    connection = make_connection(websocket)
    first = asyncio.create_task(connection.send(make_request(file_path="first.py")))
    await websocket.first_started.wait()
    second = asyncio.create_task(connection.send(make_request(file_path="second.py")))
    await asyncio.sleep(0)

    assert websocket.paths == ["first.py"]
    assert websocket.maximum_active_sends == 1

    websocket.release_first.set()
    await asyncio.gather(first, second)

    assert websocket.paths == ["first.py", "second.py"]
    assert websocket.maximum_active_sends == 1


@pytest.mark.asyncio
async def test_send_failure_propagates() -> None:
    error = OSError("socket write failed")

    class FailingWebSocket:
        async def send_json(self, message: dict[str, Any]) -> None:
            raise error

    connection = make_connection(FailingWebSocket())

    with pytest.raises(OSError) as caught:
        await connection.send(make_request())

    assert caught.value is error


@pytest.mark.asyncio
async def test_send_timeout_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    class HangingWebSocket:
        async def send_json(self, message: dict[str, Any]) -> None:
            await asyncio.Event().wait()

    real_timeout = asyncio.timeout
    monkeypatch.setattr(
        connection_registry_module.asyncio,
        "timeout",
        lambda _: real_timeout(0.01),
    )
    connection = make_connection(HangingWebSocket())

    with pytest.raises(TimeoutError):
        await connection.send(make_request())
