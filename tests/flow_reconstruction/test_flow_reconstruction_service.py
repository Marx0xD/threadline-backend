from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.features.flow_reconstruction.service import FlowReconstructionService


class FakeTransaction:
    def __init__(self, db: "FakeDb") -> None:
        self.db = db

    async def __aenter__(self):
        self.db.begin_called += 1
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if exc is not None:
            self.db.rollback_called += 1
        else:
            self.db.commit_called += 1
        return False


class FakeDb:
    def __init__(self) -> None:
        self.begin_called = 0
        self.commit_called = 0
        self.rollback_called = 0
        self.transaction_active = False

    def in_transaction(self) -> bool:
        return self.transaction_active

    async def commit(self) -> None:
        self.commit_called += 1
        self.transaction_active = False

    def begin(self) -> FakeTransaction:
        return FakeTransaction(self)


class FakeReconstructedFlowCaseRepository:
    def __init__(self) -> None:
        self.persist_case_calls: list[dict[str, Any]] = []
        self.upsert_case_calls: list[dict[str, Any]] = []
        self.update_case_calls: list[dict[str, Any]] = []
        self.delete_case_calls: list[dict[str, Any]] = []
        self.get_case_by_project_and_flow_calls: list[dict[str, Any]] = []
        self.get_cases_by_project_and_flow_ids_calls: list[dict[str, Any]] = []
        self.list_cases_by_project_id_calls: list[dict[str, Any]] = []
        self.get_case_by_flow_id_calls: list[dict[str, Any]] = []

        self.case_to_return = SimpleNamespace(
            id="case_123",
            project_id="project_123",
            flow_id="flow_123",
            terminal_state="completed",
            evidence_hash="evidence_hash_123",
        )

        self.cases_to_return = [self.case_to_return]
        self.delete_result = True

    async def persist_case(self, **kwargs):
        self.persist_case_calls.append(kwargs)

        return SimpleNamespace(
            id="case_123",
            **kwargs,
        )

    async def upsert_case(
        self,
        *,
        project_id: str,
        flow_id: str,
        values: dict[str, Any],
    ):
        call = {
            "project_id": project_id,
            "flow_id": flow_id,
            "values": values,
        }

        self.upsert_case_calls.append(call)

        return SimpleNamespace(
            id="case_123",
            project_id=project_id,
            flow_id=flow_id,
            **values,
        )

    async def get_case_by_project_and_flow(
        self,
        *,
        project_id: str,
        flow_id: str,
    ):
        self.get_case_by_project_and_flow_calls.append(
            {
                "project_id": project_id,
                "flow_id": flow_id,
            }
        )

        return self.case_to_return

    async def get_cases_by_project_and_flow_ids(
        self,
        *,
        project_id: str,
        flow_ids: list[str],
    ):
        self.get_cases_by_project_and_flow_ids_calls.append(
            {
                "project_id": project_id,
                "flow_ids": flow_ids,
            }
        )

        return self.cases_to_return

    async def list_cases_by_project_id(
        self,
        *,
        project_id: str,
        limit: int = 50,
        offset: int = 0,
    ):
        self.list_cases_by_project_id_calls.append(
            {
                "project_id": project_id,
                "limit": limit,
                "offset": offset,
            }
        )

        return self.cases_to_return

    async def get_case_by_flow_id(
        self,
        *,
        flow_id: str,
    ):
        self.get_case_by_flow_id_calls.append(
            {
                "flow_id": flow_id,
            }
        )

        return self.case_to_return

    async def update_case(
        self,
        *,
        case_id,
        updates: dict[str, Any],
    ):
        self.update_case_calls.append(
            {
                "case_id": case_id,
                "updates": updates,
            }
        )

        for field_name, value in updates.items():
            setattr(self.case_to_return, field_name, value)

        return self.case_to_return

    async def delete_case(
        self,
        *,
        project_id: str,
        flow_id: str,
    ) -> bool:
        self.delete_case_calls.append(
            {
                "project_id": project_id,
                "flow_id": flow_id,
            }
        )

        return self.delete_result


def make_case_values(**overrides):
    values = {
        "service_name": "orders-api",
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


def make_service():
    db = FakeDb()
    service = FlowReconstructionService(db)
    fake_repo = FakeReconstructedFlowCaseRepository()
    service.repository = fake_repo
    return service, fake_repo, db


@pytest.mark.asyncio
async def test_upsert_case_delegates_to_repo_inside_transaction():
    service, fake_repo, db = make_service()

    values = make_case_values()

    result = await service.upsert_case(
        project_id="project_123",
        flow_id="flow_123",
        values=values,
    )
    assert result.project_id == "project_123"
    assert result.flow_id == "flow_123"
    assert result.terminal_state == "completed"

    assert fake_repo.upsert_case_calls == [
        {
            "project_id": "project_123",
            "flow_id": "flow_123",
            "values": values,
        }
    ]

    assert db.begin_called == 1
    assert db.commit_called == 1
    assert db.rollback_called == 0


@pytest.mark.asyncio
async def test_upsert_case_commits_an_autobegun_read_transaction_before_writing():
    service, fake_repo, db = make_service()
    db.transaction_active = True
    values = make_case_values()

    result = await service.upsert_case(
        project_id="project_123",
        flow_id="flow_123",
        values=values,
    )

    assert result.flow_id == "flow_123"
    assert fake_repo.upsert_case_calls[0]["values"] == values
    assert db.begin_called == 1
    assert db.commit_called == 2
    assert db.rollback_called == 0


@pytest.mark.asyncio
async def test_persist_case_delegates_to_repo_inside_transaction():
    service, fake_repo, db = make_service()
    values = make_case_values()

    result = await service.persist_case(
        project_id="project_123",
        flow_id="flow_123",
        **values,
    )

    assert result.project_id == "project_123"
    assert result.flow_id == "flow_123"
    assert result.terminal_state == "completed"
    assert fake_repo.persist_case_calls == [
        {
            "project_id": "project_123",
            "flow_id": "flow_123",
            **values,
        }
    ]
    assert db.begin_called == 1
    assert db.commit_called == 1
    assert db.rollback_called == 0


@pytest.mark.asyncio
async def test_get_case_by_project_and_flow_delegates_without_transaction():
    service, fake_repo, db = make_service()

    result = await service.get_case_by_project_and_flow(
        project_id="project_123",
        flow_id="flow_123",
    )

    assert result == fake_repo.case_to_return
    assert fake_repo.get_case_by_project_and_flow_calls == [
        {
            "project_id": "project_123",
            "flow_id": "flow_123",
        }
    ]
    assert db.begin_called == 0
    assert db.commit_called == 0
    assert db.rollback_called == 0


@pytest.mark.asyncio
async def test_get_cases_by_project_and_flow_ids_delegates_without_transaction():
    service, fake_repo, db = make_service()

    result = await service.get_cases_by_project_and_flow_ids(
        project_id="project_123",
        flow_ids=["flow_1", "flow_2"],
    )

    assert result == fake_repo.cases_to_return
    assert fake_repo.get_cases_by_project_and_flow_ids_calls == [
        {
            "project_id": "project_123",
            "flow_ids": ["flow_1", "flow_2"],
        }
    ]
    assert db.begin_called == 0
    assert db.commit_called == 0
    assert db.rollback_called == 0


@pytest.mark.asyncio
async def test_list_cases_by_project_id_delegates_without_transaction():
    service, fake_repo, db = make_service()

    result = await service.list_cases_by_project_id(
        project_id="project_123",
        limit=25,
        offset=5,
    )

    assert result == fake_repo.cases_to_return
    assert fake_repo.list_cases_by_project_id_calls == [
        {
            "project_id": "project_123",
            "limit": 25,
            "offset": 5,
        }
    ]
    assert db.begin_called == 0
    assert db.commit_called == 0
    assert db.rollback_called == 0


@pytest.mark.asyncio
async def test_get_case_by_flow_id_delegates_without_transaction():
    service, fake_repo, db = make_service()

    result = await service.get_case_by_flow_id(flow_id="flow_123")

    assert result == fake_repo.case_to_return
    assert fake_repo.get_case_by_flow_id_calls == [
        {
            "flow_id": "flow_123",
        }
    ]
    assert db.begin_called == 0
    assert db.commit_called == 0
    assert db.rollback_called == 0


@pytest.mark.asyncio
async def test_update_case_delegates_to_repo_inside_transaction():
    service, fake_repo, db = make_service()
    case_id = uuid4()

    result = await service.update_case(
        case_id=case_id,
        updates={
            "terminal_state": "failed",
            "error_count": 1,
        },
    )

    assert result == fake_repo.case_to_return
    assert result.terminal_state == "failed"
    assert result.error_count == 1
    assert fake_repo.update_case_calls == [
        {
            "case_id": case_id,
            "updates": {
                "terminal_state": "failed",
                "error_count": 1,
            },
        }
    ]
    assert db.begin_called == 1
    assert db.commit_called == 1
    assert db.rollback_called == 0


@pytest.mark.asyncio
async def test_delete_case_delegates_to_repo_inside_transaction():
    service, fake_repo, db = make_service()

    result = await service.delete_case(
        project_id="project_123",
        flow_id="flow_123",
    )

    assert result is True
    assert fake_repo.delete_case_calls == [
        {
            "project_id": "project_123",
            "flow_id": "flow_123",
        }
    ]
    assert db.begin_called == 1
    assert db.commit_called == 1
    assert db.rollback_called == 0
