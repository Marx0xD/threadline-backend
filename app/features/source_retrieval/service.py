import asyncio
import uuid
from uuid import UUID

from app.features.source_retrieval.exceptions import (
    SourceClientCommunicationError,
    SourceClientUnavailableError,
    SourceRequestTimeoutError,
    SourceRetrievalRemoteError,
)

from app.features.source_retrieval.connection_registry import (
    SourceConnectionKey,
    SourceConnectionRegistry,
)
from app.features.source_retrieval.pending_requests import (
    PendingSourceRequests,
)
from app.features.source_retrieval.schemas import (
    ExactSourceErrorPayload,
    ExactSourceRequest,
    ExactSourceSuccessPayload,
)


class ExactSourceService:
    def __init__(
        self,
        *,
        connection_registry: SourceConnectionRegistry,
        pending_requests: PendingSourceRequests,
        request_timeout_seconds: float,
    ) -> None:
        self._connection_registry = connection_registry
        self._pending_requests = pending_requests
        self._request_timeout_seconds = request_timeout_seconds

    async def get_source(
        self,
        *,
        project_id: UUID,
        source_snapshot_id: UUID,
        source_version_key: UUID,
        file_path: str,
        start_line: int,
        read_length: int,
    ) -> ExactSourceSuccessPayload:
        """
        Retrieve an exact source range from the connected source client.

        Responsibilities:
        - build the source connection identity
        - find the active source-client connection
        - create a request/correlation ID
        - build ExactSourceRequest
        - register the pending request
        - send the request through the connection
        - await the correlated response with a timeout
        - translate transport/timeout/remote errors
        - return the successful source payload
        """
        connection_key = self._build_connection_key(
            project_id=project_id,
            source_snapshot_id=source_snapshot_id,
            source_version_key=source_version_key
        )
        connection =  self._connection_registry.get_connection(connection_key)
        if not connection:
            raise SourceClientUnavailableError("No active source client connection found for the requested project/source identity.")
        request_id = self._generate_request_id()

        extraction_request = self._build_request(
            request_id=request_id,
            project_id=project_id,
            source_snapshot_id=source_snapshot_id,
            source_version_key=source_version_key,
            file_path = file_path,
            start_line= start_line,
            read_length=read_length,
        )
        pending_future = self._pending_requests.register(
            request_id=request_id,
            connection=connection,
        )

        try:
            await connection.send(
                message=extraction_request
            )
        except Exception as exc:
            pending = self._pending_requests.remove(request_id)

            if pending is not None and not pending.done():
                pending.cancel()

            raise SourceClientCommunicationError(
                f"Failed to send source retrieval request {request_id}."
            ) from exc

        try:
            response = await asyncio.wait_for(
                pending_future,
                timeout=self._request_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            self._pending_requests.remove(request_id)

            raise SourceRequestTimeoutError(
                request_id=request_id
            ) from exc

        payload = response.payload

        if isinstance(payload, ExactSourceErrorPayload):
            raise SourceRetrievalRemoteError(
                request_id=payload.request_id,
                error_code=payload.error_code,
                error_message=payload.error_message,
            )

        return payload
    def _build_connection_key(
        self,
        *,
        project_id: UUID,
        source_snapshot_id: UUID,
        source_version_key: UUID,
    ) -> SourceConnectionKey:
        """
        Build the exact identity used to locate the connected source client.
        """
        return SourceConnectionKey(
            project_id=project_id,
            source_snapshot_id=source_snapshot_id,
            source_version_key=source_version_key
        )

    def _build_request(
        self,
        *,
        request_id: UUID,
        project_id: UUID,
        source_snapshot_id: UUID,
        source_version_key: UUID,
        file_path: str,
        start_line: int,
        read_length: int,
    ) -> ExactSourceRequest:
        """
        Build the WebSocket request sent to the source client.
        """
        return ExactSourceRequest (
            request_id=request_id,
            project_id=project_id,
            source_snapshot_id=source_snapshot_id,
            source_version_key=source_version_key,
            file_path=file_path,
            start_line=start_line,
            read_length=read_length

        )
    def _generate_request_id(self) -> UUID:
        return uuid.uuid4()
