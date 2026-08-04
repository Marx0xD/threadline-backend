import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

from app.features.ingestion.models import RawRuntimeEvent

SourceVersionSelectionRule = Literal[
    "terminal_keyed_event",
    "latest_keyed_event",
    "no_keyed_event",
]


@dataclass(frozen=True)
class SourceVersionSelection:
    source_version_key: uuid.UUID | None
    source_event_id: str | None
    selection_rule: SourceVersionSelectionRule


class FlowCaseBuilder:
    def build_case_values(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
        events: list[RawRuntimeEvent],
    ) -> dict[str, Any]:
        ordered_events = self._order_events(events)
        source_version = self._select_source_version(
            ordered_events=ordered_events,
        )

        case_file = self._build_case_file(
            project_id=project_id,
            flow_id=flow_id,
            events=ordered_events,
            source_version=source_version,
        )

        request = case_file["request"]
        db = case_file["db"]
        errors = case_file["errors"]
        evidence = case_file["evidence"]

        return {
            "service_name": request["service_name"],
            "source_version_key": source_version.source_version_key,
            "environment": request["environment"],
            "terminal_state": self._derive_terminal_state(ordered_events),
            "started_at": request["started_at"],
            "completed_at": request["completed_at"],
            "duration_ms": request["duration_ms"],
            "http_method": request["http_method"],
            "http_route": request["http_route"],
            "http_status_code": request["http_status_code"],
            "has_error": len(errors) > 0,
            "error_count": len(errors),
            "db_query_count": db["query_count"],
            "db_duration_ms": db["duration_ms"],
            "reconstruction_version": 1,
            "evidence_event_count": evidence["event_count"],
            "evidence_hash": evidence["evidence_hash"],
            "case_file": self._serialize_case_file(case_file),
            "case_metadata": {
                "builder": "FlowCaseBuilder",
                "reconstruction_version": 1,
            },
        }

    def _serialize_case_file(self, case_file: dict[str, Any]) -> dict[str, Any]:
        """Convert nested values to JSON-compatible types for JSONB storage."""
        return json.loads(
            json.dumps(
                case_file,
                default=self._serialize_case_file_value,
            )
        )

    def _serialize_case_file_value(self, value: Any) -> str:
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, uuid.UUID):
            return str(value)
        raise TypeError(
            f"Object of type {type(value).__name__} is not JSON serializable"
        )

    def _build_case_file(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
        events: list[RawRuntimeEvent],
        source_version: SourceVersionSelection,
    ) -> dict[str, Any]:
        ordered_events = self._order_events(events)

        return {
            "case": {
                "project_id": project_id,
                "flow_id": flow_id,
                "reconstruction_version": 1,
            },
            "source_version": {
                "source_version_key": source_version.source_version_key,
                "source_event_id": source_version.source_event_id,
                "selection_rule": source_version.selection_rule,
            },
            "request": self._build_request_summary(ordered_events),
            "timeline": self._build_timeline(ordered_events),
            "operations": self._build_operations(ordered_events),
            "db": self._build_db_summary(ordered_events),
            "errors": self._build_errors(ordered_events),
            "evidence": self._build_evidence(ordered_events),
        }

    def _order_events(
        self,
        events: list[RawRuntimeEvent],
    ) -> list[RawRuntimeEvent]:
        return sorted(
            events,
            key=lambda event: (
                event.event_timestamp,
                event.received_at,
                str(event.id),
            ),
        )

    def _build_request_summary(
        self,
        events: list[RawRuntimeEvent],
    ) -> dict[str, Any]:
        start_event: RawRuntimeEvent | None = None
        completion_event: RawRuntimeEvent | None = None

        for event in events:
            if self._is_request_start_event(event) and start_event is None:
                start_event = event

            if self._is_request_completion_event(event):
                completion_event = event

        source_event = completion_event or start_event

        duration_ms = None

        if completion_event is not None and completion_event.duration_ms is not None:
            duration_ms = int(round(completion_event.duration_ms))

        elif (
            start_event is not None
            and completion_event is not None
            and start_event.event_timestamp is not None
            and completion_event.event_timestamp is not None
        ):
            duration_ms = int(
                (
                    completion_event.event_timestamp - start_event.event_timestamp
                ).total_seconds()
                * 1000
            )

        return {
            "service_name": source_event.service_name if source_event else None,
            "environment": source_event.environment if source_event else None,
            "started_at": (
                start_event.event_timestamp if start_event is not None else None
            ),
            "completed_at": (
                completion_event.event_timestamp
                if completion_event is not None
                else None
            ),
            "duration_ms": duration_ms,
            "http_method": source_event.http_method if source_event else None,
            "http_route": source_event.route if source_event else None,
            "http_url": source_event.http_url if source_event else None,
            "http_status_code": (
                completion_event.http_status_code
                if completion_event is not None
                else None
            ),
            "start_event_id": (
                start_event.event_id if start_event is not None else None
            ),
            "completion_event_id": (
                completion_event.event_id if completion_event is not None else None
            ),
        }

    def _is_request_start_event(
        self,
        event: RawRuntimeEvent,
    ) -> bool:
        event_family = (event.event_family or "").lower()
        event_phase = (event.event_phase or "").lower()
        event_kind = (event.event_kind or "").lower()

        return (event_family == "http" and event_phase == "started") or event_kind in {
            "http.request.started",
            "http.request.start",
        }

    def _is_request_completion_event(
        self,
        event: RawRuntimeEvent,
    ) -> bool:
        event_family = (event.event_family or "").lower()
        event_phase = (event.event_phase or "").lower()
        event_kind = (event.event_kind or "").lower()

        return (
            event_family == "http" and event_phase in {"completed", "failed"}
        ) or event_kind in {
            "http.request.completed",
            "http.request.failed",
            "http.request.complete",
        }

    def _build_timeline(
        self,
        events: list[RawRuntimeEvent],
    ) -> list[dict[str, Any]]:
        timeline = []
        for event in events:
            timeline.append(
                {
                    "event_id": event.event_id,
                    "event_kind": event.event_kind,
                    "event_family": event.event_family,
                    "event_phase": event.event_phase,
                    "status": event.status,
                    "timestamp": event.event_timestamp,
                    "operation_id": event.operation_id,
                    "parent_operation_id": event.parent_operation_id,
                    "has_error": event.has_error,
                    "is_terminal": event.is_terminal,
                    "duration_ms": event.duration_ms,
                }
            )
        return timeline

    def _build_operations(
        self,
        events: list[RawRuntimeEvent],
    ) -> list[dict[str, Any]]:
        grouped_events = self._group_by_operation_id(events=events)
        parent_to_children = self._identify_relationships(grouped_events)

        operation_nodes: dict[str, dict[str, Any]] = {}

        for operation_id, operation_events in grouped_events.items():
            parent_operation_id = self._get_parent_operation_id(operation_events)

            first_event = operation_events[0]
            last_event = operation_events[-1]

            event_ids = [event.event_id for event in operation_events]

            event_kinds = list(
                dict.fromkeys(
                    event.event_kind
                    for event in operation_events
                    if event.event_kind is not None
                )
            )

            error_count = sum(1 for event in operation_events if event.has_error)

            operation_nodes[operation_id] = {
                "operation_id": operation_id,
                "parent_operation_id": parent_operation_id,
                "event_ids": event_ids,
                "event_kinds": event_kinds,
                "event_count": len(operation_events),
                "started_at": first_event.event_timestamp.isoformat(),
                "completed_at": last_event.event_timestamp,
                "status": last_event.status,
                "has_error": error_count > 0,
                "error_count": error_count,
                "children": [],
            }

        parent_to_children.setdefault(None, [])

        for parent_operation_id, child_operation_ids in parent_to_children.items():
            if parent_operation_id is None:
                continue

            parent_node = operation_nodes.get(parent_operation_id)

            if parent_node is None:
                # TODO: Surface orphaned operation relationships in reconstruction warnings.
                parent_to_children[None].extend(
                    child_operation_id
                    for child_operation_id in child_operation_ids
                    if child_operation_id in operation_nodes
                )
                continue

            for child_operation_id in child_operation_ids:
                child_node = operation_nodes.get(child_operation_id)

                if child_node is not None:
                    parent_node["children"].append(child_node)

        root_operation_ids = parent_to_children.get(None, [])

        return [
            operation_nodes[operation_id]
            for operation_id in root_operation_ids
            if operation_id in operation_nodes
        ]

    def _build_db_summary(
        self,
        events: list[RawRuntimeEvent],
    ) -> dict[str, Any]:
        db_events = [event for event in events if self._has_db_telemetry(event)]
        if not db_events:
            return {
                "telemetry_present": False,
                "query_count": None,
                "duration_ms": None,
                "failed_query_count": None,
                "slow_query_count": None,
                "unique_fingerprint_count": None,
                "repeated_fingerprint_count": None,
                "db_system": None,
                "db_driver": None,
                "source_event_id": None,
            }
        summary_event = db_events[-1]

        return {
            "telemetry_present": True,
            "query_count": summary_event.db_query_count,
            "duration_ms": (
                int(round(summary_event.db_total_duration_ms))
                if summary_event.db_total_duration_ms is not None
                else None
            ),
            "failed_query_count": summary_event.db_failed_query_count,
            "slow_query_count": summary_event.db_slow_query_count,
            "unique_fingerprint_count": summary_event.db_unique_fingerprint_count,
            "repeated_fingerprint_count": summary_event.db_repeated_fingerprint_count,
            "db_system": summary_event.db_system,
            "db_driver": summary_event.db_driver,
            "source_event_id": summary_event.event_id,
        }

    def _build_errors(
        self,
        events: list[RawRuntimeEvent],
    ) -> list[dict[str, Any]]:
        error_events: list[dict[str, Any]] = []

        for event in events:
            if not event.has_error:
                continue
            error = {
                "event_id": event.event_id,
                "event_kind": event.event_kind,
                "event_family": event.event_family,
                "event_phase": event.event_phase,
                "operation_id": event.operation_id,
                "error_type": event.error_type,
                "error_message": event.error_message,
                "timestamp": event.event_timestamp.isoformat(),
            }
            error_events.append(error)
        return error_events

    def _group_by_operation_id(
        self, events: list[RawRuntimeEvent]
    ) -> dict[str, list[RawRuntimeEvent]]:
        grouped_events: dict[str, list[RawRuntimeEvent]] = {}
        for event in events:
            if event.operation_id is None:
                continue
            if event.operation_id not in grouped_events:
                grouped_events[event.operation_id] = []
            grouped_events[event.operation_id].append(event)
        return grouped_events

    def _identify_relationships(
        self,
        operation_events_by_id: dict[str, list[RawRuntimeEvent]],
    ) -> dict[str | None, list[str]]:
        parent_to_children: dict[str | None, list[str]] = {}

        for operation_id, operation_events in operation_events_by_id.items():
            parent_operation_id = self._get_parent_operation_id(operation_events)

            if parent_operation_id not in parent_to_children:
                parent_to_children[parent_operation_id] = []

            parent_to_children[parent_operation_id].append(operation_id)

        return parent_to_children

    # def _build_warnings(
    #     self,
    #     events: list[RawRuntimeEvent],
    # ) -> list[dict[str, Any]]:
    #     pass

    def _build_evidence(
        self,
        events: list[RawRuntimeEvent],
    ) -> dict[str, Any]:
        if len(events) == 0:
            return {
                "event_count": 0,
                "event_ids": [],
                "first_event_id": None,
                "last_event_id": None,
                "first_event_timestamp": None,
                "last_event_timestamp": None,
                "evidence_hash": self._build_evidence_hash([]),
            }
        first_event = events[0]
        last_event = events[-1]

        return {
            "event_count": len(events),
            "event_ids": [event.event_id for event in events],
            "first_event_id": first_event.event_id,
            "last_event_id": last_event.event_id,
            "first_event_timestamp": first_event.event_timestamp,
            "last_event_timestamp": last_event.event_timestamp,
            "evidence_hash": self._build_evidence_hash(events),
        }

    def _build_evidence_hash(
        self,
        events: list[RawRuntimeEvent],
    ) -> str:
        payload = [
            {
                "event_id": event.event_id,
                "event_timestamp": event.event_timestamp.isoformat(),
                "event_kind": event.event_kind,
                "event_family": event.event_family,
                "event_phase": event.event_phase,
                "status": event.status,
                "operation_id": event.operation_id,
                "parent_operation_id": event.parent_operation_id,
                "has_error": event.has_error,
                "is_terminal": event.is_terminal,
                "http_method": event.http_method,
                "route": event.route,
                "http_status_code": event.http_status_code,
                "duration_ms": event.duration_ms,
            }
            for event in events
        ]

        serialized = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )

        evidence_hash = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        return evidence_hash

    def _derive_terminal_state(
        self,
        events: list[RawRuntimeEvent],
    ) -> str:
        if not events:
            return "unknown"

        ordered_events = self._order_events(events)

        terminal_events = [
            event for event in ordered_events if event.is_terminal is True
        ]

        if not terminal_events:
            return "incomplete"

        terminal_event = terminal_events[-1]
        terminal_status = (terminal_event.status or "").lower()

        if terminal_status in {"completed", "failed"}:
            return terminal_status

        return "unknown"

    def _has_db_telemetry(
        self,
        event: RawRuntimeEvent,
    ) -> bool:
        return any(
            value is not None
            for value in (
                event.db_system,
                event.db_driver,
                event.db_query_count,
                event.db_failed_query_count,
                event.db_total_duration_ms,
                event.db_slow_query_count,
                event.db_unique_fingerprint_count,
                event.db_repeated_fingerprint_count,
            )
        )

    def _get_parent_operation_id(
        self,
        operation_events: list[RawRuntimeEvent],
    ) -> str | None:
        parent_operation_ids = {
            event.parent_operation_id
            for event in operation_events
            if event.parent_operation_id is not None
        }

        if not parent_operation_ids:
            return None

        if len(parent_operation_ids) > 1:
            raise ValueError(
                f"Conflicting parent_operation_id values found for operation: "
                f"{parent_operation_ids}"
            )

        return next(iter(parent_operation_ids))

    def _select_source_version(
        self,
        *,
        ordered_events: list[RawRuntimeEvent],
    ) -> SourceVersionSelection:
        """
        Select the source version deterministically.

        Rules:
        1. Latest keyed terminal event wins.
        2. Otherwise, latest keyed event wins.
        3. Otherwise, no source version is selected.
        """
        for event in reversed(ordered_events):
            if event.is_terminal is True and event.source_version_key is not None:
                return SourceVersionSelection(
                    source_version_key=event.source_version_key,
                    source_event_id=event.event_id,
                    selection_rule="terminal_keyed_event",
                )

        for event in reversed(ordered_events):
            if event.source_version_key is not None:
                return SourceVersionSelection(
                    source_version_key=event.source_version_key,
                    source_event_id=event.event_id,
                    selection_rule="latest_keyed_event",
                )

        return SourceVersionSelection(
            source_version_key=None,
            source_event_id=None,
            selection_rule="no_keyed_event",
        )
