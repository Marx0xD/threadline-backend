from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from app.features.debug_context.contracts import (
    DebugContext,
    DebugFlowSummary,
    DebugOperationSummary,
    DebugTimelineEvent,
    RelevantSourceSymbol,
)
from app.features.flow_diagnostics.enums import DiagnosticEvidenceType
from app.features.flow_diagnostics.schemas import FlowDiagnosticReport
from app.features.flow_reconstruction.models import ReconstructedFlowCase


class DebugContextIdentityMismatchError(ValueError):
    """Raised when a report and reconstructed case identify different runs."""


class DebugContextBuilder:
    """Build one transient debug context from already-retrieved artifacts."""

    def __init__(
        self,
        *,
        reconstructed_case: ReconstructedFlowCase,
        diagnostic_report_id: UUID,
        diagnostic_report: FlowDiagnosticReport,
        source_snapshot_id: UUID | None = None,
        relevant_source_symbols: Sequence[RelevantSourceSymbol] = (),
    ) -> None:
        self.reconstructed_case = reconstructed_case
        self.diagnostic_report_id = diagnostic_report_id
        self.diagnostic_report = diagnostic_report
        self.source_snapshot_id = source_snapshot_id
        self.relevant_source_symbols = tuple(relevant_source_symbols)

    def build(self) -> DebugContext:
        case_file = self._get_case_file()
        self._validate_inputs()

        referenced_event_ids = self._collect_referenced_event_ids()
        referenced_operation_ids = self._collect_referenced_operation_ids()
        events = self._select_events(
            case_file=case_file,
            referenced_event_ids=referenced_event_ids,
        )
        operations = self._select_operations(
            case_file=case_file,
            referenced_operation_ids=referenced_operation_ids,
            selected_event_ids={event.event_id for event in events},
        )

        return DebugContext(
            flow=self._build_flow_summary(case_file=case_file),
            diagnostic_report_id=self.diagnostic_report_id,
            diagnostic_report=self.diagnostic_report,
            events=events,
            operations=operations,
            source_snapshot_id=self.source_snapshot_id,
            relevant_source_symbols=self._prepare_source_symbols(
                self.relevant_source_symbols
            ),
        )

    def _get_case_file(self) -> Mapping[str, Any]:
        case_file = self.reconstructed_case.case_file

        if not isinstance(case_file, Mapping):
            raise ValueError("Reconstructed flow case has an invalid case_file")

        return case_file

    def _validate_inputs(self) -> None:
        """Require the case and report to identify the same evidence run."""
        case = self.reconstructed_case
        report = self.diagnostic_report

        comparisons = (
            ("project_id", case.project_id, report.project_id),
            ("flow_id", case.flow_id, report.flow_id),
            (
                "reconstructed_flow_case_id",
                case.id,
                report.reconstructed_flow_case_id,
            ),
            (
                "reconstruction_version",
                case.reconstruction_version,
                report.reconstruction_version,
            ),
            ("evidence_hash", case.evidence_hash, report.evidence_hash),
        )

        for field_name, case_value, report_value in comparisons:
            if case_value != report_value:
                raise DebugContextIdentityMismatchError(
                    f"Diagnostic report {field_name} does not match "
                    "the reconstructed case"
                )

    def _collect_referenced_event_ids(self) -> set[str]:
        """Collect only diagnostic references whose IDs are SDK event IDs."""
        referenced_event_ids: set[str] = set()

        for item in self.diagnostic_report.items:
            for reference in item.evidence_references:
                if reference.evidence_type in {
                    DiagnosticEvidenceType.RUNTIME_EVENT,
                    DiagnosticEvidenceType.DATABASE_INSIGHT,
                }:
                    referenced_event_ids.add(reference.record_id)

        return referenced_event_ids

    def _collect_referenced_operation_ids(self) -> set[str]:
        """Collect operation IDs explicitly named by diagnostic evidence."""
        referenced_operation_ids: set[str] = set()

        for item in self.diagnostic_report.items:
            for reference in item.evidence_references:
                if reference.evidence_type is DiagnosticEvidenceType.OPERATION:
                    referenced_operation_ids.add(reference.record_id)

        return referenced_operation_ids

    def _select_events(
        self,
        *,
        case_file: Mapping[str, Any],
        referenced_event_ids: set[str],
    ) -> list[DebugTimelineEvent]:
        """Project selected events in the reconstruction's timeline order."""
        timeline = case_file.get("timeline") or []
        request = case_file.get("request") or {}
        errors = case_file.get("errors") or []

        error_by_event_id: dict[str, Mapping[str, Any]] = {}
        for error in errors:
            if not isinstance(error, Mapping):
                continue

            event_id = error.get("event_id")
            if isinstance(event_id, str) and event_id:
                error_by_event_id[event_id] = error

        selected_event_ids = set(referenced_event_ids)

        if isinstance(request, Mapping):
            for key in ("start_event_id", "completion_event_id"):
                event_id = request.get(key)
                if isinstance(event_id, str) and event_id:
                    selected_event_ids.add(event_id)

        selected_event_ids.update(error_by_event_id)

        for event in timeline:
            if not isinstance(event, Mapping) or not event.get("is_terminal"):
                continue

            event_id = event.get("event_id")
            if isinstance(event_id, str) and event_id:
                selected_event_ids.add(event_id)

        selected_events: list[DebugTimelineEvent] = []
        emitted_event_ids: set[str] = set()

        for event in timeline:
            if not isinstance(event, Mapping):
                continue

            event_id = event.get("event_id")
            if (
                not isinstance(event_id, str)
                or event_id not in selected_event_ids
                or event_id in emitted_event_ids
            ):
                continue

            error = error_by_event_id.get(event_id)
            source_locations = error.get("source_locations") if error else []
            if not isinstance(source_locations, Sequence) or isinstance(
                source_locations,
                (str, bytes),
            ):
                source_locations = []
            selected_events.append(
                DebugTimelineEvent(
                    event_id=event_id,
                    timestamp=event["timestamp"],
                    kind=event["event_kind"],
                    family=event.get("event_family"),
                    phase=event.get("event_phase"),
                    status=event.get("status"),
                    operation_id=event.get("operation_id"),
                    parent_operation_id=event.get("parent_operation_id"),
                    is_error=bool(event.get("has_error")) or error is not None,
                    is_terminal=bool(event.get("is_terminal")),
                    duration_ms=event.get("duration_ms"),
                    error_type=error.get("error_type") if error else None,
                    error_message=(error.get("error_message") if error else None),
                    traceback=error.get("traceback") if error else None,
                    source_locations=[
                        location
                        for location in source_locations
                        if isinstance(location, Mapping)
                    ],
                )
            )
            emitted_event_ids.add(event_id)

        return selected_events

    @staticmethod
    def _flatten_operations(
        operations: Sequence[Mapping[str, Any]],
    ) -> list[Mapping[str, Any]]:
        """Flatten the persisted operation tree in stable pre-order."""
        flattened_operations: list[Mapping[str, Any]] = []
        stack = list(reversed(operations))

        while stack:
            operation = stack.pop()
            if not isinstance(operation, Mapping):
                continue

            flattened_operations.append(operation)
            children = operation.get("children") or []
            if isinstance(children, Sequence) and not isinstance(
                children, (str, bytes)
            ):
                stack.extend(
                    child for child in reversed(children) if isinstance(child, Mapping)
                )

        return flattened_operations

    def _select_operations(
        self,
        *,
        case_file: Mapping[str, Any],
        referenced_operation_ids: set[str],
        selected_event_ids: set[str],
    ) -> list[DebugOperationSummary]:
        operations = case_file.get("operations") or []
        if not isinstance(operations, Sequence) or isinstance(operations, (str, bytes)):
            return []

        flattened_operations = self._flatten_operations(operations)
        operation_by_id = {
            operation_id: operation
            for operation in flattened_operations
            if isinstance(
                operation_id := operation.get("operation_id"),
                str,
            )
            and operation_id
        }

        selected_ids = {
            operation_id
            for operation_id in referenced_operation_ids
            if operation_id in operation_by_id
        }

        for operation_id, operation in operation_by_id.items():
            operation_event_ids = {
                event_id
                for event_id in operation.get("event_ids") or []
                if isinstance(event_id, str)
            }
            if operation_event_ids & selected_event_ids:
                selected_ids.add(operation_id)

        for operation_id in tuple(selected_ids):
            current_operation_id: str | None = operation_id
            visited_ids: set[str] = set()

            while current_operation_id and current_operation_id not in visited_ids:
                visited_ids.add(current_operation_id)
                current = operation_by_id.get(current_operation_id)
                if current is None:
                    break

                parent_operation_id = current.get("parent_operation_id")
                if not isinstance(parent_operation_id, str) or not parent_operation_id:
                    break

                if parent_operation_id not in operation_by_id:
                    break

                selected_ids.add(parent_operation_id)
                current_operation_id = parent_operation_id

        operation_summaries: list[DebugOperationSummary] = []

        for operation in flattened_operations:
            operation_id = operation.get("operation_id")
            if operation_id not in selected_ids:
                continue

            event_ids = [
                event_id
                for event_id in operation.get("event_ids") or []
                if isinstance(event_id, str) and event_id in selected_event_ids
            ]
            event_kinds = [
                event_kind
                for event_kind in operation.get("event_kinds") or []
                if isinstance(event_kind, str)
            ]

            operation_summaries.append(
                DebugOperationSummary(
                    operation_id=operation_id,
                    parent_operation_id=operation.get("parent_operation_id"),
                    event_ids=event_ids,
                    kinds=event_kinds,
                    status=operation.get("status"),
                    event_count=operation.get("event_count", len(event_ids)),
                    error_count=operation.get("error_count", 0),
                    started_at=operation.get("started_at"),
                    completed_at=operation.get("completed_at"),
                    duration_ms=operation.get("duration_ms"),
                )
            )

        return operation_summaries

    def _build_flow_summary(
        self,
        *,
        case_file: Mapping[str, Any],
    ) -> DebugFlowSummary:
        """Project persisted case facts without recomputing them."""
        case = self.reconstructed_case
        source_version = case_file.get("source_version") or {}
        if not isinstance(source_version, Mapping):
            source_version = {}

        return DebugFlowSummary(
            reconstructed_flow_case_id=case.id,
            project_id=case.project_id,
            flow_id=case.flow_id,
            reconstruction_version=case.reconstruction_version,
            evidence_hash=case.evidence_hash,
            service_name=case.service_name,
            environment=case.environment,
            terminal_state=case.terminal_state,
            started_at=case.started_at,
            completed_at=case.completed_at,
            duration_ms=case.duration_ms,
            http_method=case.http_method,
            http_route=case.http_route,
            http_status_code=case.http_status_code,
            has_error=case.has_error,
            error_count=case.error_count,
            db_query_count=case.db_query_count,
            db_duration_ms=case.db_duration_ms,
            source_version_key=case.source_version_key,
            source_version_event_id=source_version.get("source_event_id"),
            source_version_selection_rule=source_version.get("selection_rule"),
        )

    def _prepare_source_symbols(
        self,
        symbols: Sequence[RelevantSourceSymbol],
    ) -> list[RelevantSourceSymbol]:
        """Deduplicate symbols and return the stable V1 display order."""
        symbol_by_id: dict[UUID, RelevantSourceSymbol] = {}
        for symbol in symbols:
            symbol_by_id.setdefault(symbol.symbol_id, symbol)

        return sorted(
            symbol_by_id.values(),
            key=lambda symbol: (
                symbol.relative_path,
                symbol.start_line is None,
                symbol.start_line if symbol.start_line is not None else 0,
                symbol.end_line is None,
                symbol.end_line if symbol.end_line is not None else 0,
                symbol.qualified_name or symbol.name,
                str(symbol.symbol_id),
            ),
        )
