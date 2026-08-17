from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


DIAGNOSTIC_RULESET_VERSION = 1


@dataclass(frozen=True)
class DiagnosticRunIdentity:
    reconstructed_flow_case_id: UUID
    reconstruction_version: int
    evidence_hash: str
    diagnostic_ruleset_version: int


def is_same_diagnostic_run(
    *,
    existing: DiagnosticRunIdentity,
    current: DiagnosticRunIdentity,
) -> bool:
    return existing == current


def build_diagnostic_run_identity(
    *,
    reconstructed_flow_case_id: UUID,
    reconstruction_version: int,
    evidence_hash: str,
) -> DiagnosticRunIdentity:
    if reconstruction_version <= 0:
        raise ValueError("reconstruction_version must be positive")

    if not evidence_hash:
        raise ValueError("evidence_hash cannot be empty")

    return DiagnosticRunIdentity(
        reconstructed_flow_case_id=reconstructed_flow_case_id,
        reconstruction_version=reconstruction_version,
        evidence_hash=evidence_hash,
        diagnostic_ruleset_version=DIAGNOSTIC_RULESET_VERSION,
    )