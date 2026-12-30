import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

TerminalState = Literal["completed", "failed", "incomplete", "unknown"]


class ReconstructedCaseSection(BaseModel):
    model_config = ConfigDict(extra="allow")


class ReconstructedCaseFile(BaseModel):
    case: dict[str, Any] = Field(default_factory=dict)
    source_version: dict[str, Any] = Field(default_factory=dict)
    request: dict[str, Any] = Field(default_factory=dict)
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    operations: list[dict[str, Any]] = Field(default_factory=list)
    db: dict[str, Any] = Field(default_factory=dict)
    errors: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)


class ReconstructedFlowCaseResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
    )

    id: uuid.UUID
    # Preserve the existing public project identifier in API responses while
    # the persisted `project_id` is the canonical UUID foreign key.
    project_id: str = Field(
        validation_alias=AliasChoices("public_project_id", "project_id")
    )
    flow_id: str

    service_name: str | None
    source_version_key: uuid.UUID | None = None
    environment: str | None

    terminal_state: TerminalState

    started_at: datetime | None
    completed_at: datetime | None
    duration_ms: int | None

    http_method: str | None
    http_route: str | None
    http_status_code: int | None

    has_error: bool
    error_count: int

    db_query_count: int | None
    db_duration_ms: int | None

    reconstruction_version: int
    evidence_event_count: int
    evidence_hash: str

    case_file: ReconstructedCaseFile

    # ORM attribute is `case_metadata`.
    # API response field should serialize as `metadata`.
    case_metadata: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias="case_metadata",
        serialization_alias="metadata",
    )

    created_at: datetime
    updated_at: datetime


class ReconstructedFlowCaseListResponse(BaseModel):
    cases: list[ReconstructedFlowCaseResponse]
    count: int
