import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.features.authentication.exceptions import InvalidKeycloakSubjectError
from app.features.authentication.model import ThreadlineUser
from app.features.authentication.user_service import ThreadlineUserService


@pytest.mark.asyncio
async def test_repeated_resolution_returns_one_local_user(db_session) -> None:
    subject = uuid4()
    service = ThreadlineUserService(db_session)

    first, first_created = await service.resolve_or_create(subject)
    second, second_created = await service.resolve_or_create(str(subject))

    assert first.id == second.id
    assert first_created is True
    assert second_created is False
    count = await db_session.scalar(
        select(func.count(ThreadlineUser.id)).where(
            ThreadlineUser.keycloak_subject == str(subject)
        )
    )
    assert count == 1


@pytest.mark.asyncio
async def test_concurrent_resolution_cannot_create_duplicate_mappings(
    test_engine,
) -> None:
    subject = uuid4()
    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async def resolve():
        async with session_factory() as session:
            user, _ = await ThreadlineUserService(session).resolve_or_create(subject)
            return user.id

    first_id, second_id = await asyncio.gather(resolve(), resolve())

    assert first_id == second_id
    async with session_factory() as session:
        count = await session.scalar(
            select(func.count(ThreadlineUser.id)).where(
                ThreadlineUser.keycloak_subject == str(subject)
            )
        )
    assert count == 1


@pytest.mark.asyncio
async def test_non_uuid_keycloak_subject_is_rejected(db_session) -> None:
    with pytest.raises(InvalidKeycloakSubjectError):
        await ThreadlineUserService(db_session).resolve_or_create("not-a-uuid")
