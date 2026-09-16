import asyncio
from uuid import UUID

from features.source_retrieval.exceptions import DuplicatePendingSourceRequestError

from app.features.source_retrieval.schemas import ExactSourceResponse


class PendingSourceRequests:
    def __init__(self) -> None:
        self._pending: dict[
            UUID,
            asyncio.Future[ExactSourceResponse],
        ] = {}

    def register(
        self,
        request_id: UUID,
    ) -> asyncio.Future[ExactSourceResponse]:
        """
        Create and register a pending request.

        Responsibilities:
        - reject duplicate request IDs
        - create a Future tied to the current event loop
        - store it under request_id
        - return the Future to the caller
        """
        if (self.has(request_id=request_id)):
            raise DuplicatePendingSourceRequestError(request_id=request_id)
        future  = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        return self._pending[request_id]

    def resolve(
        self,
        request_id: UUID,
        response: ExactSourceResponse,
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

        if resolved_future.done():
            return False
        resolved_future.set_result(response)
        self._pending.pop(request_id,None)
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

        return True


    def remove(
        self,
        request_id: UUID,
    ) -> asyncio.Future[ExactSourceResponse] | None:
        """
        Remove a request from the registry without resolving it.

        Primarily used for timeout/cancellation cleanup.
        """
    
        if not self.has(request_id=request_id):
            return None
        return self._pending.pop(request_id)

    def get(
        self,
        request_id: UUID,
    ) -> asyncio.Future[ExactSourceResponse] | None:
        """
        Return the Future associated with request_id, if present.
        """
        return self._pending[request_id]

    def has(
        self,
        request_id: UUID,
    ) -> bool:
        """
        Return whether request_id is currently pending.
        """
        return request_id in self._pending