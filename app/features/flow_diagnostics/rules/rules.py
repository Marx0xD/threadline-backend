from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from app.features.flow_diagnostics.enums import (
    DiagnosticItemKind,
    DiagnosticSeverity,
)


class EmissionScope(str, Enum):
    CASE = "case"
    REQUEST = "request"
    EVENT = "event"
    OPERATION = "operation"
    OPERATION_PAIR = "operation_pair"
    DATABASE_INSIGHT = "database_insight"


class SeverityPolicy(str, Enum):
    FIXED = "fixed"
    HTTP_STATUS = "http_status"
    SDK = "sdk"


@dataclass(frozen=True)
class DiagnosticRule:
    rule_id: str
    rule_version: int

    item_kind: DiagnosticItemKind
    emission_scope: EmissionScope

    severity_policy: SeverityPolicy
    default_severity: DiagnosticSeverity | None

    required_inputs: tuple[str, ...]

    trigger: str
    non_triggers: tuple[str, ...] = ()
