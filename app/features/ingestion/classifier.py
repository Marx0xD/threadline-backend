
from enum import Enum
from typing import Any

from pydantic import BaseModel

from app.features.ingestion.schemas import ThreadlineEvent


class EventFamily(str, Enum):
    HTTP = "http"
    DATABASE = "database"
    TRANSITION = "transition"
    CUSTOM = "custom"


class EventPhase(str, Enum):
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"
    DROPPED = "dropped"
    TRANSITION = "transition"
    UNKNOWN = "unknown"


class ClassifiedEvent(BaseModel):
    event: ThreadlineEvent
    family: EventFamily
    phase: EventPhase
    has_error: bool
    is_terminal: bool
    is_custom_user_step: bool


class EventClassifier:
    @staticmethod
    def classify(event: ThreadlineEvent) -> ClassifiedEvent:
        family = _classify_family(event)
        phase = _classify_phase(event)
        has_error = _has_error(event, phase)

        return ClassifiedEvent(
            event=event,
            family=family,
            phase=phase,
            has_error=has_error,
            is_terminal=phase
            in {EventPhase.COMPLETED, EventPhase.FAILED, EventPhase.DROPPED},
            is_custom_user_step=family == EventFamily.CUSTOM,
        )

    @staticmethod
    def classify_events(events: list[ThreadlineEvent]) -> list[ClassifiedEvent]:
        return [EventClassifier.classify(event) for event in events]


def classify_events(events: list[ThreadlineEvent]) -> list[ClassifiedEvent]:
    return EventClassifier.classify_events(events)


def _classify_family(event: ThreadlineEvent) -> EventFamily:
    event_kind = _normalized_text(getattr(event, "event_kind", None))

    if event_kind.startswith("http."):
        return EventFamily.HTTP
    if event_kind.startswith("db."):
        return EventFamily.DATABASE
    if event_kind.endswith(".transition"):
        return EventFamily.TRANSITION
    return EventFamily.CUSTOM


def _classify_phase(event: ThreadlineEvent) -> EventPhase:
    event_kind = _normalized_text(getattr(event, "event_kind", None))
    status = _normalized_text(getattr(event, "status", None))

    if event_kind.endswith(".transition"):
        return EventPhase.TRANSITION
    if event_kind.endswith(".started") or status == "started":
        return EventPhase.STARTED
    if event_kind.endswith(".completed") or status == "completed":
        return EventPhase.COMPLETED
    if event_kind.endswith(".failed") or status in {"failed", "error"}:
        return EventPhase.FAILED
    if event_kind.endswith(".dropped") or status == "dropped":
        return EventPhase.DROPPED
    return EventPhase.UNKNOWN


def _has_error(event: ThreadlineEvent, phase: EventPhase) -> bool:
    status = _normalized_text(getattr(event, "status", None))
    return (
        getattr(event, "error", None) is not None
        or phase == EventPhase.FAILED
        or status in {"failed", "error"}
    )


def _normalized_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()
