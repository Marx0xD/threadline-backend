import asyncio
from collections.abc import Awaitable, Callable
from typing import cast
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from app.features.source_retrieval.connection_registry import (
    SourceClientConnection,
    SourceConnectionKey,
    SourceConnectionRegistry,
)
from app.features.source_retrieval.exceptions import (
    SourceClientCommunicationError,
    SourceClientUnavailableError,
    SourceRequestTimeoutError,
    SourceRetrievalRemoteError,
)
from app.features.source_retrieval.pending_requests import PendingSourceRequests
from app.features.source_retrieval.schemas import (
    ExactSourceRequest,
    ExactSourceResponse,
    SourceRetrievalErrorCode,
)
from app.features.source_retrieval.service import ExactSourceService


PROJECT_ID = UUID("11111111-1111-1111-1111-111111111111")
SNAPSHOT_ID = UUID("22222222-2222-2222-2222-222222222222")
VERSION_KEY = UUID("33333333-3333-3333-3333-333333333333")
REQUEST_ID = UUID("44444444-4444-4444-4444-444444444444")


class FakeConnection:
    def __init__(
        self,
        *,
        key: SourceConnectionKey,
        on_send: Callable[[ExactSourceRequest], Awaitable[None]] | None = None,
    ) -> None:
        self.key = key
        self.on_send = on_send
        self.sent: list[ExactSourceRequest] = []

    async def send(self, message: ExactSourceRequest) -> None:
        self.sent.append(message)
        if self.on_send is not None:
            await self.on_send(message)


def success_response(
    request: ExactSourceRequest,
    *,
    code: str = "return value",
) -> ExactSourceResponse:
    return ExactSourceResponse.model_validate(
        {
            "message_type": "exact_source_response",
            "payload": {
                "status": "success",
                "request_id": request.request_id,
                "source_snapshot_id": request.source_snapshot_id,
                "source_version_key": request.source_version_key,
                "file_path": request.file_path,
                "start_line": request.start_line,
                "end_line": request.start_line,
                "lines_returned": 1,
                "code": code,
            },
        }
    )


def error_response(request: ExactSourceRequest) -> ExactSourceResponse:
    return ExactSourceResponse.model_validate(
        {
            "message_type": "exact_source_response",
            "payload": {
                "status": "error",
                "request_id": request.request_id,
                "error_code": "invalid_line_range",
                "error_message": "requested lines exceed the file",
            },
        }
    )


def make_harness(
    *,
    request_timeout_seconds: float = 1,
    on_send: Callable[[ExactSourceRequest], Awaitable[None]] | None = None,
) -> tuple[
    ExactSourceService,
    FakeConnection,
    PendingSourceRequests,
    SourceConnectionRegistry,
]:
    key = SourceConnectionKey(PROJECT_ID, SNAPSHOT_ID, VERSION_KEY)
    connection = FakeConnection(key=key, on_send=on_send)
    registry = SourceConnectionRegistry()
    registry.register(cast(SourceClientConnection, connection))
    pending = PendingSourceRequests()
    service = ExactSourceService(
        connection_registry=registry,
        pending_requests=pending,
        request_timeout_seconds=request_timeout_seconds,
    )
    return service, connection, pending, registry


async def get_source(
    service: ExactSourceService,
    *,
    file_path: str = "src/example.py",
    source_version_key: UUID = VERSION_KEY,
):
    return await service.get_source(
        project_id=PROJECT_ID,
        source_snapshot_id=SNAPSHOT_ID,
        source_version_key=source_version_key,
        file_path=file_path,
        start_line=12,
        read_length=4,
    )


@pytest.mark.asyncio
async def test_get_source_registers_before_send_and_returns_success_payload() -> None:
    pending_ref: PendingSourceRequests
    connection_ref: FakeConnection

    async def respond(request: ExactSourceRequest) -> None:
        assert pending_ref.has(request.request_id) is True
        assert pending_ref.resolve(
            request.request_id,
            success_response(request, code="line 12"),
            expected_connection=cast(SourceClientConnection, connection_ref),
        ) is True

    service, connection_ref, pending_ref, _ = make_harness(on_send=respond)

    payload = await get_source(service)

    assert payload.code == "line 12"
    assert len(connection_ref.sent) == 1
    request = connection_ref.sent[0]
    assert isinstance(request.request_id, UUID)
    assert payload.request_id == request.request_id
    assert pending_ref.has(request.request_id) is False
    assert request == ExactSourceRequest(
        request_id=request.request_id,
        project_id=PROJECT_ID,
        source_snapshot_id=SNAPSHOT_ID,
        source_version_key=VERSION_KEY,
        file_path="src/example.py",
        start_line=12,
        read_length=4,
    )


@pytest.mark.asyncio
async def test_get_source_requires_exact_registered_identity() -> None:
    service, connection, pending, _ = make_harness()

    with pytest.raises(SourceClientUnavailableError):
        await get_source(service, source_version_key=uuid4())

    assert connection.sent == []
    assert pending.has(REQUEST_ID) is False


@pytest.mark.asyncio
async def test_send_failure_cleans_pending_request_and_wraps_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    send_error = OSError("socket closed")

    async def fail_send(request: ExactSourceRequest) -> None:
        raise send_error

    service, _, pending, _ = make_harness(on_send=fail_send)
    monkeypatch.setattr(service, "_generate_request_id", Mock(return_value=REQUEST_ID))

    with pytest.raises(SourceClientCommunicationError) as caught:
        await get_source(service)

    assert caught.value.__cause__ is send_error
    assert pending.get(REQUEST_ID) is None
    assert pending.has(REQUEST_ID) is False


@pytest.mark.asyncio
async def test_response_timeout_cleans_pending_request_and_preserves_request_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, _, pending, _ = make_harness(request_timeout_seconds=0.01)
    monkeypatch.setattr(service, "_generate_request_id", Mock(return_value=REQUEST_ID))

    with pytest.raises(SourceRequestTimeoutError) as caught:
        await get_source(service)

    assert caught.value.request_id == REQUEST_ID
    assert pending.get(REQUEST_ID) is None
    assert pending.has(REQUEST_ID) is False


@pytest.mark.asyncio
async def test_remote_error_preserves_details_and_cleans_pending_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pending_ref: PendingSourceRequests
    connection_ref: FakeConnection

    async def respond_with_error(request: ExactSourceRequest) -> None:
        assert pending_ref.resolve(
            request.request_id,
            error_response(request),
            expected_connection=cast(SourceClientConnection, connection_ref),
        ) is True

    service, connection_ref, pending_ref, _ = make_harness(
        on_send=respond_with_error
    )
    monkeypatch.setattr(service, "_generate_request_id", Mock(return_value=REQUEST_ID))

    with pytest.raises(SourceRetrievalRemoteError) as caught:
        await get_source(service)

    assert caught.value.request_id == REQUEST_ID
    assert caught.value.error_code is SourceRetrievalErrorCode.INVALID_LINE_RANGE
    assert caught.value.error_message == "requested lines exceed the file"
    assert pending_ref.has(REQUEST_ID) is False


@pytest.mark.asyncio
async def test_simultaneous_requests_correlate_reverse_order_responses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    all_sent = asyncio.Event()
    pending_ref: PendingSourceRequests
    connection_ref: FakeConnection

    async def record_send(request: ExactSourceRequest) -> None:
        if len(connection_ref.sent) == 3:
            all_sent.set()

    service, connection_ref, pending_ref, _ = make_harness(on_send=record_send)
    request_ids = [uuid4(), uuid4(), uuid4()]
    monkeypatch.setattr(
        service,
        "_generate_request_id",
        Mock(side_effect=request_ids),
    )
    paths = ["first.py", "second.py", "third.py"]
    callers = [
        asyncio.create_task(get_source(service, file_path=path))
        for path in paths
    ]
    await asyncio.wait_for(all_sent.wait(), timeout=1)

    for request in reversed(connection_ref.sent):
        assert pending_ref.resolve(
            request.request_id,
            success_response(request, code=f"code:{request.file_path}"),
            expected_connection=cast(SourceClientConnection, connection_ref),
        ) is True

    payloads = await asyncio.gather(*callers)

    assert [payload.code for payload in payloads] == [
        "code:first.py",
        "code:second.py",
        "code:third.py",
    ]
    assert [payload.request_id for payload in payloads] == request_ids
    assert all(not pending_ref.has(request_id) for request_id in request_ids)
