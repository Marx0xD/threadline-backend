from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class BackendModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class DatabaseTelemetryMode(str, Enum):
    SUMMARY = "summary"
    SCOPED = "scoped"
    DEBUG = "debug"


class DatabaseOperation(str, Enum):
    SELECT = "SELECT"
    INSERT = "INSERT"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    OTHER = "OTHER"


class DatabaseInsightSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class DatabaseInsightType(str, Enum):
    SLOW_QUERY = "SLOW_QUERY"
    REPEATED_QUERY = "REPEATED_QUERY"
    POSSIBLE_N_PLUS_ONE = "POSSIBLE_N_PLUS_ONE"
    DB_HEAVY_FLOW = "DB_HEAVY_FLOW"
    MANY_UNIQUE_QUERIES = "MANY_UNIQUE_QUERIES"


class DatabaseInsight(BackendModel):
    insight_type: DatabaseInsightType
    message: str
    severity: DatabaseInsightSeverity
    count: int | None = None
    query: str | None = None
    table: str | None = None
    fingerprintId: str | None = None
    operation: DatabaseOperation | None = None
    duration: float | None = None


class DatabaseFingerprintSummary(BackendModel):
    fingerprint_id: str
    statement_summary: str | None = None
    operation: DatabaseOperation | None = None
    table: str | None = None
    count: int = 0
    total_duration_ms: float = 0.0
    max_duration_ms: float = 0.0
    avg_duration_ms: float = 0.0
    slow_count: int = 0
    failed_count: int = 0
    signal: str | None = None
    severity: DatabaseInsightSeverity | None = None


class DatabaseSummary(BackendModel):
    query_count: int = 0
    failed_query_count: int = 0
    total_duration_ms: float = 0.0
    slow_query_count: int = 0
    unique_fingerprint_count: int = 0
    repeated_fingerprint_count: int = 0
    operation_counts: dict[str, int] = Field(default_factory=dict)
    table_counts: dict[str, int] = Field(default_factory=dict)
    top_queries: list[DatabaseFingerprintSummary] = Field(default_factory=list)
    insights: list[DatabaseInsight] = Field(default_factory=list)
    capped: bool = False
    dropped_fingerprint_count: int = 0


class DatabaseQuery(BackendModel):
    fingerprint_id: str | None = None
    statement_summary: str | None = None
    statement_normalized: str | None = None
    system: str | None = None
    driver: str | None = None
    operation: DatabaseOperation | None = None
    table: str | None = None
    duration_ms: float | None = None
    rowcount: int | None = None
    executemany: bool = False
    parameter_count: int | None = None


class DatabaseScope(BackendModel):
    name: str
    query_count: int = 0
    failed_query_count: int = 0
    total_duration_ms: float = 0.0
    slow_query_count: int = 0
    top_queries: list[DatabaseFingerprintSummary] = Field(default_factory=list)
    insights: list[DatabaseInsight] = Field(default_factory=list)
    operation_counts: dict[str, int] = Field(default_factory=dict)
    table_counts: dict[str, int] = Field(default_factory=dict)


class DatabaseTelemetry(BackendModel):
    mode: DatabaseTelemetryMode
    system: str | None = None
    driver: str | None = None
    summary: DatabaseSummary | None = None
    scope: DatabaseScope | None = None
    query: DatabaseQuery | None = None
    insights: list[DatabaseInsight] = Field(default_factory=list)


class ClientAddress(BackendModel):
    host: str
    port: int


class EventErrorInfo(BackendModel):
    type: str
    message: str
    code: str | None = None
    stack: str | None = None


class HttpRequestEventFields(BackendModel):
    method: str | None = None
    url: str | None = None
    params: dict[str, Any] | None = None
    headers: dict[str, Any] | None = None
    cookies: dict[str, Any] | None = None
    body: Any | None = None
    expected_body_schema: dict[str, Any] | None = None
    client_address: ClientAddress | None = None


class OtelSpanEventFields(BackendModel):
    name: str | None = None
    trace_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None
    kind: str | None = None
    status_code: str | None = None
    status_description: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    start_time_unix_nano: int | None = None
    end_time_unix_nano: int | None = None
    duration_ms: float | None = None
    operation_id: str | None = None
    parent_operation_id: str | None = None


class OtelTraceEventFields(BackendModel):
    trace_id: str | None = None
    spans: list[OtelSpanEventFields] = Field(default_factory=list)
    request_span: OtelSpanEventFields | None = None


class ThreadlineEvent(BackendModel):
    event_id: str
    timestamp: datetime
    service_name: str
    environment: str
    otel: OtelTraceEventFields | None = None
    database: DatabaseTelemetry | None = None
    route: str | None = None
    transport: str | None = None
    event_kind: str
    status: str
    correlation_id: str | None = None
    flow_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    error: EventErrorInfo | None = None
    request: HttpRequestEventFields | None = None
    parent_flow_id: str | None = None
    operation_id: str | None = None
    parent_operation_id: str | None = None
    source_version_key: UUID | None = None


class EventBatchRequest(BackendModel):
    sdk_name: str = "threadline-python-sdk"
    sdk_version: str = "0.1.0"
    project_key: str = ""
    events: list[ThreadlineEvent] = Field(default_factory=list)


class SidecarAckResponse(BackendModel):
    accepted: bool
    received_count: int
    message: str | None = None
    failed_count: int = 0
    errors: list[str] = Field(default_factory=list)
