import uuid
from datetime import UTC, datetime

import pytest

from app.features.flow_reconstruction.repository import ReconstructedFlowCaseRepository
from app.features.threadline_project.models import ThreadlineProject


def make_case_values(**overrides):
    values = {
        "service_name": "orders-api",
        "source_version_key": None,
        "environment": "test",
        "terminal_state": "completed",
        "started_at": datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
        "completed_at": datetime(2026, 1, 1, 12, 0, 1, tzinfo=UTC),
        "duration_ms": 1000,
        "http_method": "GET",
        "http_route": "/orders",
        "http_status_code": 200,
        "has_error": False,
        "error_count": 0,
        "db_query_count": 3,
        "db_duration_ms": 42,
        "reconstruction_version": 1,
        "evidence_event_count": 2,
        "evidence_hash": "evidence_hash_123",
        "case_file": {
            "case": {
                "project_id": "project_123",
                "flow_id": "flow_123",
                "reconstruction_version": "1",
            },
            "request": {},
            "timeline": [],
            "operations": [],
            "db": {},
            "errors": [],
            "evidence": {},
        },
        "case_metadata": {
            "builder": "FlowCaseBuilder",
            "reconstruction_version": 1,
        },
    }

    values.update(overrides)
    return values


async def create_project(db_session, project_id="project_123"):
    project = ThreadlineProject(
        project_name=f"{project_id} API",
        project_id=project_id,
    )
    db_session.add(project)
    await db_session.flush()
    return project


async def upsert_case(
    db_session,
    *,
    project_id="project_123",
    flow_id="flow_123",
    **overrides,
):
    repo = ReconstructedFlowCaseRepository(db_session)
    values = make_case_values(**overrides)
    return await repo.upsert_case(
        project_id=project_id,
        flow_id=flow_id,
        values=values,
    )


@pytest.mark.asyncio
async def test_upsert_case(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    values = make_case_values()

    project = await create_project(db_session)

    created_case = await repo.upsert_case(
        project_id=project.id,
        flow_id="flow_123",
        values=values,
    )

    second_values = make_case_values(
        terminal_state="completed",
        evidence_hash="evidence_hash_new",
        http_status_code=200,
    )
    updated_case = await repo.upsert_case(
        project_id=project.id,
        flow_id="flow_123",
        values=second_values,
    )
    assert updated_case.id == created_case.id
    assert updated_case.project_id == project.id
    assert updated_case.flow_id == "flow_123"
    assert updated_case.terminal_state == "completed"
    assert updated_case.evidence_hash == "evidence_hash_new"
    assert updated_case.http_status_code == 200


@pytest.mark.asyncio
async def test_upsert_and_read_preserve_source_version_key_and_null(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session)
    source_version_key = uuid.uuid4()

    created_case = await repo.upsert_case(
        project_id=project.id,
        flow_id="flow_source_version",
        values=make_case_values(source_version_key=source_version_key),
    )
    stored_case = await repo.get_case_by_project_and_flow(
        project_id=project.id,
        flow_id="flow_source_version",
    )

    assert created_case.source_version_key == source_version_key
    assert stored_case is not None
    assert stored_case.source_version_key == source_version_key

    updated_case = await repo.upsert_case(
        project_id=project.id,
        flow_id="flow_source_version",
        values=make_case_values(source_version_key=None),
    )
    stored_null_case = await repo.get_case_by_project_and_flow(
        project_id=project.id,
        flow_id="flow_source_version",
    )

    assert updated_case.id == created_case.id
    assert updated_case.source_version_key is None
    assert stored_null_case is not None
    assert stored_null_case.source_version_key is None


@pytest.mark.asyncio
async def test_persist_case_preserves_source_version_key(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session)
    source_version_key = uuid.uuid4()

    created_case = await repo.persist_case(
        project_id=project.id,
        flow_id="flow_persist_source_version",
        **make_case_values(source_version_key=source_version_key),
    )
    stored_case = await repo.get_case_by_project_and_flow(
        project_id=project.id,
        flow_id="flow_persist_source_version",
    )

    assert created_case.source_version_key == source_version_key
    assert stored_case is not None
    assert stored_case.source_version_key == source_version_key


@pytest.mark.asyncio
async def test_upsert_case_rejects_invalid_fields(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session)
    values = make_case_values(unexpected_field="nope")

    with pytest.raises(ValueError, match="Invalid ReconstructedFlowCase fields"):
        await repo.upsert_case(
            project_id=project.id,
            flow_id="flow_123",
            values=values,
        )


@pytest.mark.asyncio
async def test_get_case_by_project_and_flow_returns_matching_case(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session)
    await upsert_case(db_session, project_id=project.id, flow_id="flow_123")

    result = await repo.get_case_by_project_and_flow(
        project_id=project.id,
        flow_id="flow_123",
    )

    assert result is not None
    assert result.project_id == project.id
    assert result.flow_id == "flow_123"


@pytest.mark.asyncio
async def test_get_case_by_project_and_flow_isolates_shared_flow_ids(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    project_a = await create_project(db_session, project_id="project_a")
    project_b = await create_project(db_session, project_id="project_b")
    case_a = await upsert_case(
        db_session,
        project_id=project_a.id,
        flow_id="shared_flow",
        evidence_hash="project_a_hash",
    )
    case_b = await upsert_case(
        db_session,
        project_id=project_b.id,
        flow_id="shared_flow",
        evidence_hash="project_b_hash",
    )

    result_a = await repo.get_case_by_project_and_flow(
        project_id=project_a.id,
        flow_id="shared_flow",
    )
    result_b = await repo.get_case_by_project_and_flow(
        project_id=project_b.id,
        flow_id="shared_flow",
    )

    assert result_a is not None and result_a.id == case_a.id
    assert result_b is not None and result_b.id == case_b.id
    assert result_a.project_id != result_b.project_id


@pytest.mark.asyncio
async def test_get_case_by_project_and_flow_returns_none_when_missing(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session)

    result = await repo.get_case_by_project_and_flow(
        project_id=project.id,
        flow_id="missing_flow",
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_cases_by_project_and_flow_ids_filters_by_project_and_flow_ids(
    db_session,
):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session, project_id="project_123")
    other_project = await create_project(db_session, project_id="project_other")
    await upsert_case(db_session, project_id=project.id, flow_id="flow_1")
    await upsert_case(db_session, project_id=project.id, flow_id="flow_2")
    await upsert_case(db_session, project_id=project.id, flow_id="flow_3")
    await upsert_case(
        db_session,
        project_id=other_project.id,
        flow_id="flow_1",
    )

    results = await repo.get_cases_by_project_and_flow_ids(
        project_id=project.id,
        flow_ids=["flow_1", "flow_3", "missing_flow"],
    )

    assert {case.flow_id for case in results} == {"flow_1", "flow_3"}
    assert {case.project_id for case in results} == {project.id}


@pytest.mark.asyncio
async def test_list_cases_by_project_id_returns_project_cases_with_limit_and_offset(
    db_session,
):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session, project_id="project_123")
    other_project = await create_project(db_session, project_id="project_other")
    await upsert_case(db_session, project_id=project.id, flow_id="flow_1")
    await upsert_case(db_session, project_id=project.id, flow_id="flow_2")
    await upsert_case(db_session, project_id=project.id, flow_id="flow_3")
    await upsert_case(
        db_session,
        project_id=other_project.id,
        flow_id="flow_other",
    )

    results = await repo.list_cases_by_project_id(
        project_id=project.id,
        limit=2,
        offset=1,
    )

    assert len(results) == 2
    assert {case.project_id for case in results} == {project.id}


@pytest.mark.asyncio
async def test_update_case_updates_allowed_fields(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session)
    flow_case = await upsert_case(
        db_session,
        project_id=project.id,
        flow_id="flow_123",
    )
    source_version_key = uuid.uuid4()

    updated_case = await repo.update_case(
        case_id=flow_case.id,
        updates={
            "terminal_state": "failed",
            "has_error": True,
            "error_count": 1,
            "evidence_hash": "updated_hash",
            "source_version_key": source_version_key,
        },
    )

    assert updated_case is not None
    assert updated_case.id == flow_case.id
    assert updated_case.terminal_state == "failed"
    assert updated_case.has_error is True
    assert updated_case.error_count == 1
    assert updated_case.evidence_hash == "updated_hash"
    assert updated_case.source_version_key == source_version_key


@pytest.mark.asyncio
async def test_update_case_rejects_invalid_fields(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session)
    flow_case = await upsert_case(
        db_session,
        project_id=project.id,
        flow_id="flow_123",
    )

    with pytest.raises(ValueError, match="Invalid ReconstructedFlowCase update field"):
        await repo.update_case(
            case_id=flow_case.id,
            updates={"project_id": "not_allowed"},
        )


@pytest.mark.asyncio
async def test_update_case_returns_none_when_case_missing(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)

    result = await repo.update_case(
        case_id=uuid.uuid4(),
        updates={"terminal_state": "failed"},
    )

    assert result is None


@pytest.mark.asyncio
async def test_delete_case_deletes_matching_case(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session)
    await upsert_case(db_session, project_id=project.id, flow_id="flow_123")

    deleted = await repo.delete_case(
        project_id=project.id,
        flow_id="flow_123",
    )
    missing_case = await repo.get_case_by_project_and_flow(
        project_id=project.id,
        flow_id="flow_123",
    )

    assert deleted is True
    assert missing_case is None


@pytest.mark.asyncio
async def test_delete_case_returns_false_when_case_missing(db_session):
    repo = ReconstructedFlowCaseRepository(db_session)
    project = await create_project(db_session)

    deleted = await repo.delete_case(
        project_id=project.id,
        flow_id="missing_flow",
    )

    assert deleted is False
