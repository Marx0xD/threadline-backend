from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import WebSocketException, status

import app.features.source_retrieval.dependencies as dependencies_module
from app.features.source_retrieval.dependencies import get_source_client_project_id


class FakeDb:
    def __init__(self) -> None:
        self.rolled_back = False

    def in_transaction(self) -> bool:
        return True

    async def rollback(self) -> None:
        self.rolled_back = True


class RollbackSensitiveKeyMetadata:
    """Model SQLAlchemy's rollback expiration for loaded ORM instances."""

    def __init__(self, db: FakeDb, project_id: UUID) -> None:
        self.db = db
        self.project_id = project_id

    @property
    def project_id_fk(self) -> UUID:
        if self.db.rolled_back:
            raise RuntimeError("ORM state was accessed after rollback")
        return self.project_id


@pytest.mark.asyncio
async def test_source_client_key_resolves_project_and_closes_read_transaction(
    monkeypatch,
) -> None:
    project_id = uuid4()
    db = FakeDb()
    service = SimpleNamespace(
        resolve_ingestion_key=AsyncMock(
            return_value=RollbackSensitiveKeyMetadata(db, project_id)
        )
    )
    monkeypatch.setattr(
        dependencies_module,
        "ThreadlineProjectService",
        lambda _: service,
    )
    resolved = await get_source_client_project_id(db, "tl_live_secret")

    assert resolved == project_id
    assert db.rolled_back is True
    service.resolve_ingestion_key.assert_awaited_once_with("tl_live_secret")


@pytest.mark.asyncio
async def test_source_client_rejects_missing_or_invalid_ingestion_key(
    monkeypatch,
) -> None:
    service = SimpleNamespace(resolve_ingestion_key=AsyncMock(return_value=None))
    monkeypatch.setattr(
        dependencies_module,
        "ThreadlineProjectService",
        lambda _: service,
    )

    with pytest.raises(WebSocketException) as missing:
        await get_source_client_project_id(FakeDb(), None)
    with pytest.raises(WebSocketException) as invalid:
        await get_source_client_project_id(FakeDb(), "invalid")

    assert missing.value.code == status.WS_1008_POLICY_VIOLATION
    assert invalid.value.code == status.WS_1008_POLICY_VIOLATION
