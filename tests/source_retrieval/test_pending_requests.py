from uuid import uuid4

import pytest

from app.features.source_retrieval.exceptions import (
    DuplicatePendingSourceRequestError,
    SourceClientCommunicationError,
)
from app.features.source_retrieval.pending_requests import PendingSourceRequests
from app.features.source_retrieval.schemas import ExactSourceResponse


def make_response(request_id):
    return ExactSourceResponse.model_validate(
        {
            "message_type": "exact_source_response",
            "payload": {
                "status": "error",
                "request_id": request_id,
                "error_code": "file_not_found",
                "error_message": "missing",
            },
        }
    )


@pytest.mark.asyncio
async def test_register_creates_and_stores_future() -> None:
    pending = PendingSourceRequests()
    request_id = uuid4()

    future = pending.register(request_id)

    assert future.done() is False
    assert pending.get(request_id) is future
    assert pending.has(request_id) is True
    future.cancel()


@pytest.mark.asyncio
async def test_duplicate_request_id_is_rejected() -> None:
    pending = PendingSourceRequests()
    request_id = uuid4()
    future = pending.register(request_id)

    with pytest.raises(DuplicatePendingSourceRequestError) as caught:
        pending.register(request_id)

    assert caught.value.request_id == request_id
    future.cancel()


@pytest.mark.asyncio
async def test_resolve_completes_correct_future_and_removes_request() -> None:
    pending = PendingSourceRequests()
    resolved_id = uuid4()
    other_id = uuid4()
    resolved_future = pending.register(resolved_id)
    other_future = pending.register(other_id)
    response = make_response(resolved_id)

    assert pending.resolve(resolved_id, response) is True

    assert await resolved_future is response
    assert other_future.done() is False
    assert pending.get(resolved_id) is None
    assert pending.has(resolved_id) is False
    other_future.cancel()


@pytest.mark.asyncio
async def test_resolve_returns_false_for_unknown_and_completed_requests() -> None:
    pending = PendingSourceRequests()
    unknown_id = uuid4()
    request_id = uuid4()
    future = pending.register(request_id)
    response = make_response(request_id)
    future.set_result(response)

    assert pending.resolve(unknown_id, make_response(unknown_id)) is False
    assert pending.resolve(request_id, response) is False

    pending.remove(request_id)


@pytest.mark.asyncio
async def test_fail_completes_future_exceptionally_and_removes_request() -> None:
    pending = PendingSourceRequests()
    request_id = uuid4()
    future = pending.register(request_id)
    error = SourceClientCommunicationError("connection closed")

    assert pending.fail(request_id, error) is True

    with pytest.raises(SourceClientCommunicationError) as caught:
        await future
    assert caught.value is error
    assert pending.get(request_id) is None
    assert pending.has(request_id) is False
    assert pending.fail(request_id, error) is False


@pytest.mark.asyncio
async def test_remove_returns_future_and_updates_get_and_has() -> None:
    pending = PendingSourceRequests()
    request_id = uuid4()
    future = pending.register(request_id)

    removed = pending.remove(request_id)

    assert removed is future
    assert pending.get(request_id) is None
    assert pending.has(request_id) is False
    assert pending.remove(request_id) is None
    future.cancel()
