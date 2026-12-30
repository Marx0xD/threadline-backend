from datetime import datetime, timezone

from app.features.ingestion.classifier import (
    ClassifiedEvent,
    EventClassifier,
    EventFamily,
    EventPhase,
)
from app.features.ingestion.schemas import EventErrorInfo, ThreadlineEvent


def make_event(**overrides: object) -> ThreadlineEvent:
    data = {
        "event_id": "evt-1",
        "timestamp": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "service_name": "orders-api",
        "environment": "test",
        "event_kind": "user.checkout.step",
        "status": "unknown",
        "correlation_id": "corr-1",
    }
    data.update(overrides)
    return ThreadlineEvent(**data)


def test_http_request_started_classifies_as_http_started_not_terminal() -> None:
    classified = EventClassifier.classify(
        make_event(event_kind="http.request.started", status="started")
    )

    assert classified.family == EventFamily.HTTP
    assert classified.phase == EventPhase.STARTED
    assert classified.is_terminal is False


def test_http_request_completed_classifies_as_http_completed_terminal() -> None:
    classified = EventClassifier.classify(
        make_event(event_kind="http.request.completed", status="completed")
    )

    assert classified.family == EventFamily.HTTP
    assert classified.phase == EventPhase.COMPLETED
    assert classified.is_terminal is True


def test_db_summary_completed_classifies_as_database_completed_terminal() -> None:
    classified = EventClassifier.classify(
        make_event(event_kind="db.summary.completed", status="completed")
    )

    assert classified.family == EventFamily.DATABASE
    assert classified.phase == EventPhase.COMPLETED
    assert classified.is_terminal is True


def test_db_query_failed_classifies_as_database_failed_with_error_terminal() -> None:
    classified = EventClassifier.classify(
        make_event(event_kind="db.query.failed", status="failed")
    )

    assert classified.family == EventFamily.DATABASE
    assert classified.phase == EventPhase.FAILED
    assert classified.has_error is True
    assert classified.is_terminal is True


def test_transition_event_classifies_as_transition_phase() -> None:
    classified = EventClassifier.classify(
        make_event(event_kind="order.status.transition")
    )

    assert classified.family == EventFamily.TRANSITION
    assert classified.phase == EventPhase.TRANSITION


def test_custom_event_classifies_as_custom_unknown_user_step() -> None:
    classified = EventClassifier.classify(
        make_event(event_kind="user.checkout.step", status="seen")
    )

    assert classified.family == EventFamily.CUSTOM
    assert classified.phase == EventPhase.UNKNOWN
    assert classified.is_custom_user_step is True


def test_event_with_error_has_error_even_when_custom() -> None:
    classified = EventClassifier.classify(
        make_event(
            event_kind="user.checkout.step",
            status="seen",
            error=EventErrorInfo(type="ValueError", message="bad input"),
        )
    )

    assert classified.family == EventFamily.CUSTOM
    assert classified.has_error is True


def test_unknown_status_does_not_crash_and_produces_unknown_phase() -> None:
    classified = EventClassifier.classify(
        make_event(event_kind="user.checkout.step", status="mystery")
    )

    assert classified.phase == EventPhase.UNKNOWN
    assert classified.has_error is False


def test_classify_events_returns_classified_events_with_same_length() -> None:
    events = [
        make_event(
            event_id="evt-1", event_kind="http.request.started", status="started"
        ),
        make_event(event_id="evt-2", event_kind="user.checkout.step", status="seen"),
    ]

    classified_events = EventClassifier.classify_events(events)

    assert len(classified_events) == len(events)
    assert all(isinstance(event, ClassifiedEvent) for event in classified_events)
