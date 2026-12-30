# app/features/runtime_evidence/schemas.py

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class RuntimeEvidenceFlowSummary(BaseModel):
    flow_id: str
    service_name: str
    environment: str
    started_at: datetime
    last_event_at: datetime
    event_count: int
    has_error: bool
    is_terminal: bool
    source_version_key: UUID | None = None


class RuntimeEvidenceItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sdk_name: str
    sdk_version: str
    received_at: datetime

    event_id: str
    event_kind: str
    status: str
    event_family: str
    event_phase: str

    service_name: str
    environment: str

    flow_id: str | None = None
    parent_flow_id: str | None = None
    correlation_id: str | None = None

    operation_id: str | None = None
    parent_operation_id: str | None = None

    trace_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None

    event_timestamp: datetime
    duration_ms: float | None = None

    transport: str | None = None
    route: str | None = None
    http_method: str | None = None
    http_url: str | None = None
    http_status_code: int | None = None

    db_system: str | None = None
    db_driver: str | None = None
    db_query_count: int | None = None
    db_failed_query_count: int | None = None
    db_total_duration_ms: float | None = None
    db_slow_query_count: int | None = None
    db_unique_fingerprint_count: int | None = None
    db_repeated_fingerprint_count: int | None = None

    has_error: bool
    is_terminal: bool
    is_custom_user_step: bool

    error_type: str | None = None
    error_message: str | None = None

    raw_event: dict[str, Any]
    classified_event: dict[str, Any] | None = None
    indexed_fields: dict[str, Any]
    metadata_json: dict[str, Any]
    source_version_key: UUID | None = None
