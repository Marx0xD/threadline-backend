from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.features.ingestion.extractor import ExtractedRuntimeEvent
from app.features.ingestion.models import RawRuntimeEvent
from app.features.ingestion.repository import IngestionRepository
from app.features.threadline_project.models import ThreadlineProject


def make_extracted_event(**overrides: object) -> ExtractedRuntimeEvent:
    data = {
        "sdk_name": "threadline-python-sdk",
        "sdk_version": "0.1.0",
        "event_id": "evt-1",
        "event_kind": "http.request.started",
        "event_status": "started",
        "event_family": "http",
        "event_phase": "started",
        "service_name": "orders-api",
        "environment": "test",
        "flow_id": "flow-1",
        "parent_flow_id": None,
        "correlation_id": "corr-1",
        "operation_id": "op-1",
        "parent_operation_id": None,
        "trace_id": None,
        "span_id": None,
        "parent_span_id": None,
        "event_timestamp": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "duration_ms": None,
        "transport": "http",
        "route": "/orders/{order_id}",
        "http_method": "GET",
        "http_url": "https://example.test/orders/123",
        "http_status_code": None,
        "db_system": None,
        "db_driver": None,
        "db_query_count": None,
        "db_failed_query_count": None,
        "db_total_duration_ms": None,
        "db_slow_query_count": None,
        "db_unique_fingerprint_count": None,
        "db_repeated_fingerprint_count": None,
        "has_error": False,
        "is_terminal": False,
        "is_custom_user_step": False,
        "error_type": None,
        "error_message": None,
        "raw_event": {"event_id": "evt-1"},
        "classified_event": {"family": "http"},
        "indexed_fields": {"event": {"kind": "http.request.started"}},
        "metadata_json": {"schema": "raw_runtime_event.v1"},
    }
    data.update(overrides)
    return ExtractedRuntimeEvent(**data)


def test_raw_runtime_event_row_includes_project_and_ingestion_key_ids() -> None:
    project_id = uuid4()
    ingestion_key_id = uuid4()

    row = IngestionRepository._to_raw_runtime_event_row(
        extracted_event=make_extracted_event(),
        project_id=project_id,
        ingestion_key_id=ingestion_key_id,
    )

    assert row.project_id == project_id
    assert row.ingestion_key_id == ingestion_key_id


@pytest.mark.parametrize("source_version_key", [uuid4(), None])
def test_raw_runtime_event_row_preserves_source_version_key(
    source_version_key,
) -> None:
    row = IngestionRepository._to_raw_runtime_event_row(
        extracted_event=make_extracted_event(
            source_version_key=source_version_key,
        ),
        project_id=uuid4(),
        ingestion_key_id=None,
    )

    assert row.source_version_key == source_version_key


@pytest.mark.asyncio
async def test_save_events_persists_uuid_and_null_without_source_snapshot(
    db_session,
) -> None:
    project = ThreadlineProject(
        project_name="Pre-snapshot project",
        project_id=f"pre-snapshot-{uuid4()}",
    )
    db_session.add(project)
    await db_session.flush()
    source_version_key = uuid4()
    repository = IngestionRepository(db_session)

    rows = await repository.save_events(
        extracted_events=[
            make_extracted_event(
                event_id=f"evt-key-{uuid4()}",
                source_version_key=source_version_key,
            ),
            make_extracted_event(
                event_id=f"evt-null-{uuid4()}",
                source_version_key=None,
            ),
        ],
        project_id=project.id,
        ingestion_key_id=None,
    )
    persisted = list(
        (
            await db_session.execute(
                select(RawRuntimeEvent).where(
                    RawRuntimeEvent.id.in_([row.id for row in rows])
                )
            )
        )
        .scalars()
        .all()
    )

    assert [row.source_version_key for row in rows] == [source_version_key, None]
    assert {row.source_version_key for row in persisted} == {
        source_version_key,
        None,
    }


@pytest.mark.asyncio
async def test_save_events_preserves_existing_integrity_error_behavior(
    db_session,
) -> None:
    project = ThreadlineProject(
        project_name="Duplicate event project",
        project_id=f"duplicate-{uuid4()}",
    )
    db_session.add(project)
    await db_session.flush()
    duplicate_event_id = f"evt-duplicate-{uuid4()}"
    repository = IngestionRepository(db_session)

    with pytest.raises(IntegrityError):
        await repository.save_events(
            extracted_events=[
                make_extracted_event(event_id=duplicate_event_id),
                make_extracted_event(event_id=duplicate_event_id),
            ],
            project_id=project.id,
            ingestion_key_id=None,
        )
