from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.features.threadline_project.dependencies.project_ownership_dep import (
    get_owned_internal_project_id,
)


@pytest.mark.asyncio
async def test_internal_project_owner_can_resolve_project() -> None:
    owner_id = uuid4()
    project_id = uuid4()
    service = SimpleNamespace(
        get_project_by_internal_id=AsyncMock(
            return_value=SimpleNamespace(id=project_id)
        )
    )

    resolved = await get_owned_internal_project_id(
        service,
        SimpleNamespace(id=owner_id),
        project_id,
    )

    assert resolved == project_id
    service.get_project_by_internal_id.assert_awaited_once_with(
        project_id=project_id,
        owner_id=owner_id,
    )


@pytest.mark.asyncio
async def test_internal_project_non_owner_and_legacy_null_owner_receive_404() -> None:
    service = SimpleNamespace(get_project_by_internal_id=AsyncMock(return_value=None))

    with pytest.raises(HTTPException) as raised:
        await get_owned_internal_project_id(
            service,
            SimpleNamespace(id=uuid4()),
            uuid4(),
        )

    assert raised.value.status_code == 404
