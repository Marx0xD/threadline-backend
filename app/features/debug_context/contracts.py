from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.features.flow_diagnostics.schemas import FlowDiagnosticReport


class DebugContextContract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DebugFlowSummary(DebugContextContract):
    reconstructed_flow_case_id: UUID
    project_id: UUID
    flow_id: str

    reconstruction_version: int
    evidence_hash: str

    service_name: str | None = None
    environment: str | None = None
    terminal_state: str

    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: float | None = None

    http_method: str | None = None
    http_route: str | None = None
    http_status_code: int | None = None

    has_error: bool
    error_count: int

    db_query_count: int | None = None
    db_duration_ms: float | None = None

    # Case-level provenance, not proof that every event used this version.
    source_version_key: UUID | None = None
    source_version_event_id: str | None = None
    source_version_selection_rule: str | None = None


class DebugSourceLocation(DebugContextContract):
    event_id: str
    file_path: str
    line_number: int = Field(ge=1)
    function_name: str | None = None

    exception_type: str | None = None
    exception_message: str | None = None

    evidence_source: Literal[
        "python_traceback",
        "otel_function_span",
    ]
    line_semantics: Literal[
        "executed_line",
        "function_definition",
    ]
    frame_index: int | None = Field(default=None, ge=0)

    operation_id: str | None = None
    parent_operation_id: str | None = None

    is_application_frame: bool
    is_http_entrypoint: bool = False
    is_exception_origin: bool = False


class DebugTimelineEvent(DebugContextContract):
    event_id: str
    timestamp: datetime

    kind: str
    family: str | None = None
    phase: str | None = None
    status: str | None = None

    operation_id: str | None = None
    parent_operation_id: str | None = None

    is_error: bool = False
    is_terminal: bool = False
    duration_ms: float | None = None

    error_type: str | None = None
    error_message: str | None = None
    traceback: str | None = None
    source_locations: list[DebugSourceLocation] = Field(default_factory=list)


class DebugOperationSummary(DebugContextContract):
    operation_id: str
    parent_operation_id: str | None = None

    event_ids: list[str] = Field(default_factory=list)
    kinds: list[str] = Field(default_factory=list)

    status: str | None = None
    event_count: int
    error_count: int

    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: float | None = None


class RelevantSourceSymbol(DebugContextContract):
    symbol_id: UUID
    source_file_id: UUID
    relative_path: str

    symbol_type: str
    name: str
    qualified_name: str | None = None

    start_line: int | None = None
    end_line: int | None = None

    # Describes selection, not event attribution.
    relevance_origin: Literal[
        "case_source_link",
        "semantic_retrieval",
        "explicit",
    ]


class DebugContext(DebugContextContract):
    contract_version: Literal[1] = 1

    flow: DebugFlowSummary

    diagnostic_report_id: UUID
    diagnostic_report: FlowDiagnosticReport

    events: list[DebugTimelineEvent] = Field(default_factory=list)
    operations: list[DebugOperationSummary] = Field(default_factory=list)

    source_snapshot_id: UUID | None = None
    relevant_source_symbols: list[RelevantSourceSymbol] = Field(default_factory=list)
