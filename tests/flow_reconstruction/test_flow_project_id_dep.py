import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.features.flow_reconstruction.dependencies.flow_project_id_dep import (
    get_internal_flow_project_id,
)


class FakeProjectService:
    def __init__(self, project) -> None:
        self.project = project
        self.calls: list[str] = []

    async def get_project_by_id(self, project_id: str):
        self.calls.append(project_id)
        return self.project


@pytest.mark.asyncio
async def test_flow_project_dependency_resolves_public_id_to_internal_uuid() -> None:
    internal_id = uuid.UUID("00000000-0000-0000-0000-000000000123")
    service = FakeProjectService(SimpleNamespace(id=internal_id))

    resolved_id = await get_internal_flow_project_id("project_public_123", service)

    assert resolved_id == internal_id
    assert service.calls == ["project_public_123"]


@pytest.mark.asyncio
async def test_flow_project_dependency_returns_not_found_for_unknown_public_id() -> (
    None
):
    service = FakeProjectService(None)

    with pytest.raises(HTTPException) as exc_info:
        await get_internal_flow_project_id("missing", service)

    assert exc_info.value.status_code == 404
