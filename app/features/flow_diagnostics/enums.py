from enum import Enum


class DiagnosticItemKind(str, Enum):
    FINDING = "finding"
    OBSERVATION = "observation"
    CONTEXT_GAP = "context_gap"


class DiagnosticSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class DiagnosticResult(str, Enum):
    NO_ISSUES_DETECTED = "no_issues_detected"
    ISSUES_DETECTED = "issues_detected"


class DiagnosticCoverage(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    LIMITED = "limited"
    UNAVAILABLE = "unavailable"


class DiagnosticEvidenceType(str, Enum):
    RECONSTRUCTED_CASE = "reconstructed_case"
    RUNTIME_EVENT = "runtime_event"
    OPERATION = "operation"
    DATABASE_INSIGHT = "database_insight"
class DiagnosticAvailability(str, Enum):
    AVAILABLE = "available"
    PARTIAL = "partial"
    ABSENT = "absent"
    UNAVAILABLE = "unavailable"


class DiagnosticContext(str, Enum):
    RECONSTRUCTION = "reconstruction"
    RUNTIME_EVIDENCE = "runtime_evidence"
    DATABASE = "database"