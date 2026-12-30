import asyncio
from typing import Any, cast
from uuid import uuid4

import pytest
from fastapi import WebSocketDisconnect, status

from app.features.source_retrieval.connection_registry import (
    SourceClientConnection,
    SourceConnectionKey,
    SourceConnectionRegistry,
)
from app.features.source_retrieval.exceptions import SourceClientCommunicationError
from app.features.source_retrieval.pending_requests import PendingSourceRequests
from app.features.source_retrieval.schemas import (
    ExactSourceRequest,
    ExactSourceResponse,
)
from app.features.source_retrieval.websocket import source_client_websocket
from app.main import app


class FakeWebSocket:
    def __init__(self) -> None:
        self.messages: asyncio.Queue[Any] = asyncio.Queue()
        self.accepted = False
        self.close_code: int | None = None
        self.sent_json: list[Any] = []

    async def accept(self) -> None:
        self.accepted = True

    async def receive_json(self) -> Any:
        message = await self.messages.get()
        if isinstance(message, BaseException):
            raise message
        return message

    async def close(self, *, code: int) -> None:
        self.close_code = code

    async def send_json(self, data: Any) -> None:
        self.sent_json.append(data)

    def send(self, message: Any) -> None:
        self.messages.put_nowait(message)

    def disconnect(self) -> None:
        self.send(WebSocketDisconnect())


def source_identity() -> tuple[dict[str, str], SourceConnectionKey]:
    project_id = uuid4()
    source_snapshot_id = uuid4()
    source_version_key = uuid4()
    hello = {
        "message_type": "source_client_hello",
        "project_id": str(project_id),
        "source_snapshot_id": str(source_snapshot_id),
        "source_version_key": str(source_version_key),
    }
    key = SourceConnectionKey(
        project_id=project_id,
        source_snapshot_id=source_snapshot_id,
        source_version_key=source_version_key,
    )
    return hello, key


async def wait_until_registered(
    registry: SourceConnectionRegistry,
    key: SourceConnectionKey,
) -> None:
    for _ in range(100):
        if registry.has_connection(key):
            return
        await asyncio.sleep(0)
    raise AssertionError("source client was not registered")


def start_endpoint(
    websocket: FakeWebSocket,
    registry: SourceConnectionRegistry,
    pending_requests: PendingSourceRequests,
    ingestion_project_id,
) -> asyncio.Task[None]:
    return asyncio.create_task(
        source_client_websocket(
            websocket=cast(Any, websocket),
            registry=registry,
            pending_requests=pending_requests,
            ingestion_project_id=ingestion_project_id,
        )
    )


def test_websocket_route_is_mounted() -> None:
    assert any(
        getattr(route, "path", None) == "/api/v1/source-retrieval/ws"
        for route in app.routes
    )


@pytest.mark.asyncio
async def test_connection_serializes_outbound_source_request() -> None:
    websocket = FakeWebSocket()
    _, key = source_identity()
    connection = SourceClientConnection(
        project_id=key.project_id,
        source_snapshot_id=key.source_snapshot_id,
        source_version_key=key.source_version_key,
        websocket=cast(Any, websocket),
    )
    request = ExactSourceRequest(
        request_id=uuid4(),
        project_id=key.project_id,
        source_snapshot_id=key.source_snapshot_id,
        source_version_key=key.source_version_key,
        file_path="src/example.py",
        start_line=1,
        read_length=5,
    )

    await connection.send(request)

    assert websocket.sent_json == [request.model_dump(mode="json")]


@pytest.mark.asyncio
async def test_valid_hello_registers_and_disconnect_unregisters_connection() -> None:
    registry = SourceConnectionRegistry()
    pending_requests = PendingSourceRequests()
    websocket = FakeWebSocket()
    hello, key = source_identity()
    websocket.send(hello)

    endpoint = start_endpoint(websocket, registry, pending_requests, key.project_id)
    await wait_until_registered(registry, key)

    connection = registry.get_connection(key)
    assert websocket.accepted is True
    assert connection is not None
    assert connection.websocket is websocket

    websocket.disconnect()
    await endpoint

    assert registry.get_connection(key) is None


@pytest.mark.asyncio
async def test_exact_source_response_resolves_correlated_request() -> None:
    registry = SourceConnectionRegistry()
    pending_requests = PendingSourceRequests()
    websocket = FakeWebSocket()
    hello, key = source_identity()
    websocket.send(hello)
    endpoint = start_endpoint(websocket, registry, pending_requests, key.project_id)
    await wait_until_registered(registry, key)

    request_id = uuid4()
    connection = registry.get_connection(key)
    assert connection is not None
    response_future = pending_requests.register(
        request_id,
        connection=connection,
    )
    websocket.send(
        {
            "message_type": "exact_source_response",
            "payload": {
                "status": "error",
                "request_id": str(request_id),
                "error_code": "file_not_found",
                "error_message": "missing",
            },
        }
    )

    response = await asyncio.wait_for(response_future, timeout=1)
    assert isinstance(response, ExactSourceResponse)
    assert response.payload.request_id == request_id
    assert pending_requests.has(request_id) is False

    websocket.disconnect()
    await endpoint


@pytest.mark.asyncio
async def test_disconnect_fails_requests_owned_by_exact_connection() -> None:
    registry = SourceConnectionRegistry()
    pending_requests = PendingSourceRequests()
    websocket = FakeWebSocket()
    hello, key = source_identity()
    websocket.send(hello)
    endpoint = start_endpoint(websocket, registry, pending_requests, key.project_id)
    await wait_until_registered(registry, key)

    connection = registry.get_connection(key)
    assert connection is not None
    request_id = uuid4()
    response_future = pending_requests.register(
        request_id,
        connection=connection,
    )

    websocket.disconnect()
    await endpoint

    with pytest.raises(SourceClientCommunicationError):
        await response_future
    assert pending_requests.has(request_id) is False


@pytest.mark.asyncio
async def test_transport_failure_unregisters_and_fails_owned_requests() -> None:
    registry = SourceConnectionRegistry()
    pending_requests = PendingSourceRequests()
    websocket = FakeWebSocket()
    hello, key = source_identity()
    websocket.send(hello)
    endpoint = start_endpoint(websocket, registry, pending_requests, key.project_id)
    await wait_until_registered(registry, key)

    connection = registry.get_connection(key)
    assert connection is not None
    request_id = uuid4()
    response_future = pending_requests.register(
        request_id,
        connection=connection,
    )
    websocket.send(RuntimeError("receive failed"))
    await endpoint

    assert websocket.close_code == status.WS_1011_INTERNAL_ERROR
    assert registry.get_connection(key) is None
    with pytest.raises(SourceClientCommunicationError):
        await response_future
    assert pending_requests.has(request_id) is False


@pytest.mark.asyncio
async def test_response_cannot_resolve_request_owned_by_another_connection() -> None:
    registry = SourceConnectionRegistry()
    pending_requests = PendingSourceRequests()
    first_websocket = FakeWebSocket()
    first_hello, first_key = source_identity()
    first_websocket.send(first_hello)
    first_endpoint = start_endpoint(
        first_websocket,
        registry,
        pending_requests,
        first_key.project_id,
    )
    await wait_until_registered(registry, first_key)

    second_websocket = FakeWebSocket()
    second_hello, second_key = source_identity()
    second_websocket.send(second_hello)
    second_endpoint = start_endpoint(
        second_websocket,
        registry,
        pending_requests,
        second_key.project_id,
    )
    await wait_until_registered(registry, second_key)

    first_connection = registry.get_connection(first_key)
    assert first_connection is not None
    request_id = uuid4()
    response_future = pending_requests.register(
        request_id,
        connection=first_connection,
    )
    second_websocket.send(
        {
            "message_type": "exact_source_response",
            "payload": {
                "status": "error",
                "request_id": str(request_id),
                "error_code": "file_not_found",
                "error_message": "wrong connection",
            },
        }
    )
    await asyncio.sleep(0)

    assert response_future.done() is False
    assert pending_requests.has(request_id) is True

    first_websocket.disconnect()
    second_websocket.disconnect()
    await asyncio.gather(first_endpoint, second_endpoint)
    with pytest.raises(SourceClientCommunicationError):
        await response_future


@pytest.mark.asyncio
async def test_old_disconnect_cannot_unregister_replacement_connection() -> None:
    registry = SourceConnectionRegistry()
    pending_requests = PendingSourceRequests()
    hello, key = source_identity()

    old_websocket = FakeWebSocket()
    old_websocket.send(hello)
    old_endpoint = start_endpoint(
        old_websocket,
        registry,
        pending_requests,
        key.project_id,
    )
    await wait_until_registered(registry, key)
    old_connection = registry.get_connection(key)
    assert old_connection is not None

    new_websocket = FakeWebSocket()
    new_websocket.send(hello)
    new_endpoint = start_endpoint(
        new_websocket,
        registry,
        pending_requests,
        key.project_id,
    )
    for _ in range(100):
        replacement = registry.get_connection(key)
        if replacement is not None and replacement is not old_connection:
            break
        await asyncio.sleep(0)
    else:
        raise AssertionError("replacement source client was not registered")

    old_request = pending_requests.register(uuid4(), connection=old_connection)
    old_websocket.disconnect()
    await old_endpoint

    assert registry.get_connection(key) is replacement
    with pytest.raises(SourceClientCommunicationError):
        await old_request

    new_websocket.disconnect()
    await new_endpoint


@pytest.mark.asyncio
async def test_malformed_hello_is_rejected_without_registration() -> None:
    registry = SourceConnectionRegistry()
    pending_requests = PendingSourceRequests()
    websocket = FakeWebSocket()
    hello, key = source_identity()
    hello["project_id"] = "not-a-uuid"
    websocket.send(hello)

    await source_client_websocket(
        websocket=cast(Any, websocket),
        registry=registry,
        pending_requests=pending_requests,
        ingestion_project_id=key.project_id,
    )

    assert websocket.close_code == status.WS_1008_POLICY_VIOLATION
    assert registry.has_connection(key) is False


@pytest.mark.asyncio
async def test_second_hello_is_rejected_as_unsupported_message() -> None:
    registry = SourceConnectionRegistry()
    pending_requests = PendingSourceRequests()
    websocket = FakeWebSocket()
    hello, key = source_identity()
    websocket.send(hello)
    websocket.send(hello)

    await source_client_websocket(
        websocket=cast(Any, websocket),
        registry=registry,
        pending_requests=pending_requests,
        ingestion_project_id=key.project_id,
    )

    assert websocket.close_code == status.WS_1008_POLICY_VIOLATION
    assert registry.get_connection(key) is None


@pytest.mark.asyncio
async def test_ingestion_key_cannot_register_for_another_project() -> None:
    registry = SourceConnectionRegistry()
    pending_requests = PendingSourceRequests()
    websocket = FakeWebSocket()
    hello, key = source_identity()
    websocket.send(hello)

    await source_client_websocket(
        websocket=cast(Any, websocket),
        registry=registry,
        pending_requests=pending_requests,
        ingestion_project_id=uuid4(),
    )

    assert websocket.close_code == status.WS_1008_POLICY_VIOLATION
    assert registry.get_connection(key) is None
