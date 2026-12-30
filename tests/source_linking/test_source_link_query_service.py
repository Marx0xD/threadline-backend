import uuid
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

import pytest

from app.features.source_linking.models import SourceLink
from app.features.source_linking.query_service import SourceLinkQueryService
from app.features.source_linking.repository import (
    SourceLinkRepository,
    SourceLinkRepositoryError,
)

PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000401")
FLOW_ID = "flow-1"


def make_service(
    *,
    result: SourceLink | None = None,
) -> tuple[SourceLinkQueryService, AsyncMock]:
    get_by_project_and_flow_id = AsyncMock(return_value=result)
    repository = cast(
        SourceLinkRepository,
        SimpleNamespace(
            get_by_project_and_flow_id=get_by_project_and_flow_id,
        ),
    )
    return SourceLinkQueryService(repository=repository), get_by_project_and_flow_id


@pytest.mark.asyncio
async def test_get_by_project_and_flow_id_forwards_exact_repository_arguments() -> None:
    expected = cast(SourceLink, SimpleNamespace())
    service, repository_get = make_service(result=expected)

    await service.get_by_project_and_flow_id(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )

    repository_get.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )


@pytest.mark.asyncio
async def test_get_by_project_and_flow_id_returns_exact_repository_result() -> None:
    expected = cast(SourceLink, SimpleNamespace())
    service, _ = make_service(result=expected)

    result = await service.get_by_project_and_flow_id(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )

    assert result is expected


@pytest.mark.asyncio
async def test_get_by_project_and_flow_id_preserves_none_result() -> None:
    service, _ = make_service(result=None)

    result = await service.get_by_project_and_flow_id(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_by_project_and_flow_id_propagates_repository_error() -> None:
    expected_error = SourceLinkRepositoryError("query failed")
    service, repository_get = make_service()
    repository_get.side_effect = expected_error

    with pytest.raises(SourceLinkRepositoryError) as exc_info:
        await service.get_by_project_and_flow_id(
            project_id=PROJECT_ID,
            flow_id=FLOW_ID,
        )

    assert exc_info.value is expected_error
