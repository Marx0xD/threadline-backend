from uuid import UUID

from app.features.source_retrieval.schemas import SourceRetrievalErrorCode


class SourceRetrievalError(Exception):
    """Base exception for exact source retrieval failures."""


class SourceClientUnavailableError(SourceRetrievalError):
    """No active source client exists for the requested source identity."""


class SourceRequestTimeoutError(SourceRetrievalError):
    def __init__(self, request_id: UUID) -> None:
        self.request_id = request_id
        super().__init__(
            f"Source retrieval request {request_id} timed out."
        )


class SourceClientCommunicationError(SourceRetrievalError):
    """The backend failed to communicate with the connected source client."""


class SourceRetrievalRemoteError(SourceRetrievalError):
    """
    The source client received the request but rejected or failed
    to fulfill it.
    """

    def __init__(
        self,
        *,
        request_id: UUID,
        error_code: SourceRetrievalErrorCode,
        error_message: str,
    ) -> None:
        self.request_id = request_id
        self.error_code = error_code
        self.error_message = error_message

        super().__init__(
            f"Source retrieval failed "
            f"[{error_code.value}]: {error_message}"
        )
class DuplicatePendingSourceRequestError(SourceRetrievalError):
    """A request ID is already registered as pending."""

    def __init__(self, request_id: UUID) -> None:
        self.request_id = request_id

        super().__init__(
            f"Source retrieval request {request_id} is already pending."
        )