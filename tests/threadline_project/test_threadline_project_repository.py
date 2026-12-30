import pytest
from sqlalchemy import select
from uuid import uuid4

from app.features.authentication.model import ThreadlineUser
from app.features.threadline_project.models import (
    ThreadlineIngestionKey,
    ThreadlineProject,
)
from app.features.threadline_project.repository import ThreadlineProjectRepository
from app.features.threadline_project.schema import ProjectCreateRequest


async def create_owner(db_session) -> ThreadlineUser:
    owner = ThreadlineUser(keycloak_subject=str(uuid4()))
    db_session.add(owner)
    await db_session.flush()
    return owner


@pytest.mark.asyncio
async def test_create_project_inserts_project_row(db_session):
    repo = ThreadlineProjectRepository(db_session)
    owner = await create_owner(db_session)
    project_data = ProjectCreateRequest(project_name="Payments API")
    created_project = await repo.create_project(project_data, owner_id=owner.id)
    result = await db_session.execute(
        select(ThreadlineProject).where(
            ThreadlineProject.project_id == created_project.project_id
        )
    )
    saved_project = result.scalar_one_or_none()

    assert saved_project is not None
    assert saved_project.project_name == "Payments API"
    assert saved_project.project_id == created_project.project_id
    assert saved_project.owner_id == owner.id


@pytest.mark.asyncio
async def test_get_project_by_id_returns_matching_project(db_session):
    repo = ThreadlineProjectRepository(db_session)
    owner = await create_owner(db_session)

    created_project = await repo.create_project(
        ProjectCreateRequest(project_name="Payments API"),
        owner_id=owner.id,
    )
    fetched_project = await repo.get_project_by_id(
        created_project.project_id,
        owner_id=owner.id,
    )

    assert fetched_project is not None
    assert fetched_project.project_id == created_project.project_id
    assert fetched_project.project_name == "Payments API"


@pytest.mark.asyncio
async def test_get_projects_returns_saved_projects(db_session):
    repo = ThreadlineProjectRepository(db_session)
    owner = await create_owner(db_session)

    payments_project = await repo.create_project(
        ProjectCreateRequest(project_name="Payments API"),
        owner_id=owner.id,
    )
    billing_project = await repo.create_project(
        ProjectCreateRequest(project_name="Billing API"),
        owner_id=owner.id,
    )

    projects = await repo.get_projects(owner_id=owner.id)

    assert len(projects) == 2
    assert {project.project_id for project in projects} == {
        payments_project.project_id,
        billing_project.project_id,
    }
    assert {project.project_name for project in projects} == {
        "Payments API",
        "Billing API",
    }


@pytest.mark.asyncio
async def test_project_queries_hide_other_owners_and_legacy_null_projects(
    db_session,
) -> None:
    repo = ThreadlineProjectRepository(db_session)
    owner = await create_owner(db_session)
    other_owner = await create_owner(db_session)
    owned_project = await repo.create_project(
        ProjectCreateRequest(project_name="Owned"),
        owner_id=owner.id,
    )
    other_project = await repo.create_project(
        ProjectCreateRequest(project_name="Other"),
        owner_id=other_owner.id,
    )
    legacy_project = ThreadlineProject(
        project_name="Legacy",
        project_id=str(uuid4()),
        owner_id=None,
    )
    db_session.add(legacy_project)
    await db_session.flush()

    projects = await repo.get_projects(owner_id=owner.id)

    assert [project.id for project in projects] == [owned_project.id]
    assert (
        await repo.get_project_by_id(
            other_project.project_id,
            owner_id=owner.id,
        )
        is None
    )
    assert (
        await repo.get_project_by_id(
            legacy_project.project_id,
            owner_id=owner.id,
        )
        is None
    )
    assert (
        await repo.get_project_by_internal_id(
            other_project.id,
            owner_id=owner.id,
        )
        is None
    )


@pytest.mark.asyncio
async def test_get_project_by_id_returns_none_when_project_missing(db_session):
    repo = ThreadlineProjectRepository(db_session)
    owner = await create_owner(db_session)

    fetched_project = await repo.get_project_by_id(
        "missing-public-project-id",
        owner_id=owner.id,
    )

    assert fetched_project is None


@pytest.mark.asyncio
async def test_update_project_updates_project_name(db_session):
    repo = ThreadlineProjectRepository(db_session)
    owner = await create_owner(db_session)
    created_project = await repo.create_project(
        ProjectCreateRequest(project_name="Payments API"),
        owner_id=owner.id,
    )

    updated_project = await repo.update_project(
        created_project.project_id,
        "Billing API",
        owner_id=owner.id,
    )
    result = await db_session.execute(
        select(ThreadlineProject).where(
            ThreadlineProject.project_id == created_project.project_id
        )
    )
    saved_project = result.scalar_one_or_none()

    assert updated_project is not None
    assert updated_project.project_id == created_project.project_id
    assert updated_project.project_name == "Billing API"
    assert saved_project is not None
    assert saved_project.project_name == "Billing API"


@pytest.mark.asyncio
async def test_create_threadline_ingestion_key_saves_hash_prefix_and_project_fk(
    db_session,
):
    repo = ThreadlineProjectRepository(db_session)
    owner = await create_owner(db_session)
    created_project = await repo.create_project(
        ProjectCreateRequest(project_name="Payments API"),
        owner_id=owner.id,
    )
    key_hash = "hashed-secret-value"
    prefix = "tlk_live"

    await repo.create_threadline_ingestion_key(
        created_project.id,
        created_project.project_name,
        "raw-secret-value",
        prefix,
        key_hash,
    )
    result = await db_session.execute(
        select(ThreadlineIngestionKey).where(
            ThreadlineIngestionKey.project_id_fk == created_project.id
        )
    )
    saved_key = result.scalar_one_or_none()

    assert saved_key is not None
    assert saved_key.project_id_fk == created_project.id
    assert saved_key.key_prefix == prefix
    assert saved_key.key_hash == key_hash
    assert saved_key.key_name == "Payments API-default-key"


@pytest.mark.asyncio
async def test_create_threadline_ingestion_key_does_not_save_raw_secret(db_session):
    repo = ThreadlineProjectRepository(db_session)
    owner = await create_owner(db_session)
    created_project = await repo.create_project(
        ProjectCreateRequest(project_name="Payments API"),
        owner_id=owner.id,
    )
    raw_secret = "tlk_live_raw_secret_123"

    await repo.create_threadline_ingestion_key(
        created_project.id,
        created_project.project_name,
        raw_secret,
        "tlk_live",
        "hashed-secret-value",
    )
    result = await db_session.execute(
        select(ThreadlineIngestionKey).where(
            ThreadlineIngestionKey.project_id_fk == created_project.id
        )
    )
    saved_key = result.scalar_one_or_none()

    assert saved_key is not None
    assert raw_secret not in {
        saved_key.key_name,
        saved_key.key_prefix,
        saved_key.key_hash,
    }


@pytest.mark.asyncio
async def test_revoke_active_ingestion_key_sets_revoked_at(db_session):
    repo = ThreadlineProjectRepository(db_session)
    owner = await create_owner(db_session)
    created_project = await repo.create_project(
        ProjectCreateRequest(project_name="Payments API"),
        owner_id=owner.id,
    )
    await repo.create_threadline_ingestion_key(
        created_project.id,
        created_project.project_name,
        "raw-secret-value",
        "tlk_live",
        "hashed-secret-value",
    )

    revoked_key = await repo.revoke_active_ingestion_key(created_project.id)
    result = await db_session.execute(
        select(ThreadlineIngestionKey).where(
            ThreadlineIngestionKey.project_id_fk == created_project.id
        )
    )
    saved_key = result.scalar_one_or_none()

    assert revoked_key is not None
    assert revoked_key.revoked_at is not None
    assert saved_key is not None
    assert saved_key.revoked_at is not None


@pytest.mark.asyncio
async def test_revoke_active_ingestion_key_returns_none_when_no_active_key_exists(
    db_session,
):
    repo = ThreadlineProjectRepository(db_session)
    owner = await create_owner(db_session)
    created_project = await repo.create_project(
        ProjectCreateRequest(project_name="Payments API"),
        owner_id=owner.id,
    )

    revoked_key = await repo.revoke_active_ingestion_key(created_project.id)

    assert revoked_key is None
