from enum import Enum


class ArtifactType(str,Enum):
    SOURCE_SYMBOL = "source_symbol"
    SOURCE_ROUTE = "source_route"
    RUNTIME_ERROR = "runtime_error"
    FAILED_OTEL_SPAN = "failed_otel_span"
    DATABASE_INSIGHT = "database_insight"
    DATABASE_FINGERPRINT_SUMMARY = "database_fingerprint_summary"
    DATABASE_QUERY = "database_query"
    DATABASE_SCOPE = "database_scope"
    FLOW_DIAGNOSTIC = "flow_diagnostic"
    FAILURE_SUMMARY  = "failure_summary"
    CACHED_FAILURE_EVIDENCE = "cached_failure_evidence"

class IndexingJobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
