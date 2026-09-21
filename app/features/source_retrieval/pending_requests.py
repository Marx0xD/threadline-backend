from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from uuid import UUID

from app.features.source_retrieval.exceptions import DuplicatePendingSourceRequestError
from app.features.source_retrieval.schemas import ExactSourceResponse

if TYPE_CHECKING:
    from app.features.source_retrieval.connection_registry import SourceClientConnection


class PendingSourceRequests:
    def __init__(self) -> None:
        self._pending: dict[
            UUID,
            asyncio.Future[ExactSourceResponse],
        ] = {}
        self._connections: dict[UUID, SourceClientConnection | None] = {}

    def register(
        self,
        request_id: UUID,
        *,
        connection: SourceClientConnection | None = None,
    ) -> asyncio.Future[ExactSourceResponse]:
        """
        Create and register a pending request.

        Responsibilities:
        - reject duplicate request IDs
        - create a Future tied to the current event loop
        - store it under request_id
        - return the Future to the caller
        """
        if self.has(request_id=request_id):
            raise DuplicatePendingSourceRequestError(request_id=request_id)
        future = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        self._connections[request_id] = connection
        return future

    def resolve(
        self,
        request_id: UUID,
        response: ExactSourceResponse,
        *,
        expected_connection: SourceClientConnection | None = None,
    ) -> bool:
        """
        Resolve a pending request with a source-client response.

        Returns:
            True if a pending request was found and resolved.
            False if request_id was unknown or already cleaned up.
        """
        resolved_future = self.get(request_id=request_id)
        if not resolved_future:
            return False

        if (
            expected_connection is not None
            and self._connections.get(request_id) is not expected_connection
        ):
            return False

        if resolved_future.done():
            return False
        resolved_future.set_result(response)
        self._pending.pop(request_id, None)
        self._connections.pop(request_id, None)
        return True

    def fail(
        self,
        request_id: UUID,
        error: Exception,
    ) -> bool:
        """
        Complete a pending request exceptionally.

        Used when:
        - the WebSocket connection dies
        - communication fails
        - another backend-side failure makes the request impossible

        Returns:
            True if a pending request was found and failed.
            False if request_id was unknown or already cleaned up.
        """
        failed_request = self.get(request_id=request_id)

        if failed_request is None:
            return False

        if failed_request.done():
            return False

        failed_request.set_exception(error)
        self._pending.pop(request_id, None)
        self._connections.pop(request_id, None)

        return True

    def fail_for_connection(
        self,
        connection: SourceClientConnection,
        error: Exception,
    ) -> int:
        """Fail every pending request sent through one exact connection."""
        request_ids = [
            request_id
            for request_id, owner in self._connections.items()
            if owner is connection
        ]

        return sum(
            self.fail(request_id=request_id, error=error)
            for request_id in request_ids
        )

    def remove(
        self,
        request_id: UUID,
    ) -> asyncio.Future[ExactSourceResponse] | None:
        """
        Remove a request from the registry without resolving it.

        Primarily used for timeout/cancellation cleanup.
        """
        future = self._pending.pop(request_id, None)
        self._connections.pop(request_id, None)
        return future

    def get(
        self,
        request_id: UUID,
    ) -> asyncio.Future[ExactSourceResponse] | None:
        """
        Return the Future associated with request_id, if present.
        """
        return self._pending.get(request_id)

    def has(
        self,
        request_id: UUID,
    ) -> bool:
        """
        Return whether request_id is currently pending.
        """
        return request_id in self._pending
