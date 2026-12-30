from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class SourceRetrievalErrorCode(StrEnum):
    SOURCE_IDENTITY_MISMATCH = "source_identity_mismatch"
    INVALID_PATH = "invalid_path"
    FILE_NOT_INDEXED = "file_not_indexed"
    FILE_NOT_FOUND = "file_not_found"
    INVALID_LINE_RANGE = "invalid_line_range"
    SOURCE_READ_FAILED = "source_read_failed"


class SourceClientHello(BaseModel):
    message_type: Literal["source_client_hello"] = "source_client_hello"

    project_id: UUID
    source_snapshot_id: UUID
    source_version_key: UUID


class ExactSourceRequest(BaseModel):
    message_type: Literal["exact_source_request"] = "exact_source_request"

    request_id: UUID

    project_id: UUID
    source_snapshot_id: UUID
    source_version_key: UUID

    file_path: str = Field(min_length=1)
    start_line: int = Field(ge=1)
    read_length: int = Field(ge=1)


class ExactSourceSuccessPayload(BaseModel):
    status: Literal["success"] = "success"

    request_id: UUID

    source_snapshot_id: UUID
    source_version_key: UUID

    file_path: str

    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    lines_returned: int = Field(ge=1)

    code: str


class ExactSourceErrorPayload(BaseModel):
    status: Literal["error"] = "error"

    request_id: UUID

    error_code: SourceRetrievalErrorCode
    error_message: str


ExactSourceResponsePayload = Annotated[
    ExactSourceSuccessPayload | ExactSourceErrorPayload,
    Field(discriminator="status"),
]


class ExactSourceResponse(BaseModel):
    message_type: Literal["exact_source_response"] = "exact_source_response"

    payload: ExactSourceResponsePayload


SourceClientMessage = Annotated[
    SourceClientHello | ExactSourceResponse,
    Field(discriminator="message_type"),
]


BackendSourceMessage = Annotated[
    ExactSourceRequest,
    Field(discriminator="message_type"),
]