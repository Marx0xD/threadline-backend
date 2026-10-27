from types import SimpleNamespace
from uuid import uuid4

import pytest

import app.features.threadline_project.service as service_module
from app.features.threadline_project.schema import ProjectCreateRequest
from app.features.threadline_project.service import ThreadlineProjectService

OWNER_ID = uuid4()


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeDb:
    def begin(self):
        return FakeTransaction()


class FakeThreadlineProjectRepository:
    def __init__(self):
        self.created_project_data = None
        self.created_ingestion_key_data = None
        self.requested_project_id = None
        self.revoked_project_id_fk = None
        self.projects = []
        self.active_key_to_revoke = SimpleNamespace(id=uuid4())
        self.updated_project = None
        self.update_name = None
        self.updated_project_id = None
        self.resolved_key_hash = None
        self.resolved_prefix = None
        self.resolved_ingestion_key = None

    async def create_project(self, project_data, owner_id):
        self.created_project_data = project_data
        self.owner_id = owner_id

        return SimpleNamespace(
            id=uuid4(),
            project_id="test_project_id",
            project_name=project_data.project_name,
        )

    async def get_projects(self, owner_id):
        self.get_projects_called = True
        self.owner_id = owner_id
        return self.projects

    async def get_project_by_id(self, project_id, owner_id):
        self.get_projects_called = True
        self.requested_project_id = project_id
        self.owner_id = owner_id
        for project in self.projects:
            if project.project_id == project_id:
                return project

    async def revoke_active_ingestion_key(self, project_id_fk):
        self.revoked_project_id_fk = project_id_fk
        return self.active_key_to_revoke

    async def create_threadline_ingestion_key(
        self,
        project_id_fk,
        project_name,
        prefix,
        key_hash,
        raw_secret,
    ):
        self.created_ingestion_key_data = {
            "project_id_fk": project_id_fk,
            "project_name": project_name,
            "prefix": prefix,
            "key_hash": key_hash,
            "raw_secret": raw_secret,
        }

        return raw_secret

    async def update_project(self, project_id: str, name: str, owner_id):
        self.update_name = name
        self.updated_project_id = project_id
        self.owner_id = owner_id
        self.updated_project = {"project_id": project_id, "project_name": name}
        return self.updated_project

    async def resolve_ingestion_key_project(self, key_hash: str, prefix: str):
        self.resolved_key_hash = key_hash
        self.resolved_prefix = prefix
        return self.resolved_ingestion_key


@pytest.mark.asyncio
async def test_create_project_creates_project_and_default_ingestion_key(monkeypatch):
    fake_db = FakeDb()
    fake_repository = FakeThreadlineProjectRepository()
    fixed_raw_key = "tl_live_fixed_test_key_abcdefghijklmnopqrstuvwxyz123456"
    fixed_hash = "fixed_hash_value"
    monkeypatch.setattr(
        service_module,
        "generate_raw_ingestion_key",
        lambda: fixed_raw_key,
    )

    monkeypatch.setattr(
        service_module,
        "generate_hash_ingestion_key",
        lambda value: fixed_hash,
    )

    project_data = ProjectCreateRequest(project_name="Test Project")
    service = ThreadlineProjectService(fake_db)
    service.repository = fake_repository

    result = await service.create_project(
        project_data=project_data,
        owner_id=OWNER_ID,
    )
    assert fake_repository.created_project_data.project_name == "Test Project"
    assert fake_repository.owner_id == OWNER_ID

    assert fake_repository.created_ingestion_key_data["raw_secret"] == fixed_raw_key
    assert fake_repository.created_ingestion_key_data["prefix"] == fixed_raw_key[:16]
    assert fake_repository.created_ingestion_key_data["key_hash"] == fixed_hash

    assert result.project.project_name == "Test Project"
    assert result.ingestion_key == fixed_raw_key
    assert result.key_prefix == fixed_raw_key[:16]


@pytest.mark.asyncio
async def test_get_projects_returns_projects_from_repository():
    fake_db = FakeDb()
    fake_repository = FakeThreadlineProjectRepository()

    project = SimpleNamespace(
        id=uuid4(),
        project_id="test_project_id",
        project_name="Test Project",
    )

    fake_repository.projects = [project]
    service = ThreadlineProjectService(fake_db)
    service.repository = fake_repository

    result = await service.get_projects(owner_id=OWNER_ID)

    assert fake_repository.get_projects_called is True
    assert result == [project]


@pytest.mark.asyncio
async def test_get_project_by_id_returns_project_from_repository():
    fake_db = FakeDb()
    fake_repository = FakeThreadlineProjectRepository()

    project = SimpleNamespace(
        id=uuid4(),
        project_id="project_123",
        project_name="Test Project",
    )

    fake_repository.projects = [project]

    service = ThreadlineProjectService(fake_db)
    service.repository = fake_repository

    result = await service.get_project_by_id("project_123", owner_id=OWNER_ID)

    assert fake_repository.requested_project_id == "project_123"
    assert result == project


@pytest.mark.asyncio
async def test_rotate_ingestion_key_revokes_old_key_and_creates_new_key(monkeypatch):
    fake_db = FakeDb()
    fake_repository = FakeThreadlineProjectRepository()

    project = SimpleNamespace(
        id=uuid4(),
        project_id="project_123",
        project_name="Test Project",
    )

    fake_repository.projects = [project]

    fixed_raw_key = "tl_live_rotated_test_key_abcdefghijklmnopqrstuvwxyz123456"
    fixed_hash = "rotated_fixed_hash_value"

    monkeypatch.setattr(
        service_module,
        "generate_raw_ingestion_key",
        lambda: fixed_raw_key,
    )

    monkeypatch.setattr(
        service_module,
        "generate_hash_ingestion_key",
        lambda value: fixed_hash,
    )

    service = ThreadlineProjectService(fake_db)
    service.repository = fake_repository

    result = await service.rotate_ingestion_key(
        project_id="project_123",
        owner_id=OWNER_ID,
    )

    assert fake_repository.requested_project_id == "project_123"
    assert fake_repository.revoked_project_id_fk == project.id

    assert fake_repository.created_ingestion_key_data["project_id_fk"] == project.id
    assert fake_repository.created_ingestion_key_data["project_name"] == "Test Project"
    assert fake_repository.created_ingestion_key_data["raw_secret"] == fixed_raw_key
    assert fake_repository.created_ingestion_key_data["prefix"] == fixed_raw_key[:16]
    assert fake_repository.created_ingestion_key_data["key_hash"] == fixed_hash

    assert result is not None
    assert result.ingestion_key == fixed_raw_key
    assert result.key_prefix == fixed_raw_key[:16]


@pytest.mark.asyncio
async def test_rotate_ingestion_key_returns_none_when_active_ingestion_key_does_not_exist(
    monkeypatch,
):
    fake_db = FakeDb()
    fake_repository = FakeThreadlineProjectRepository()

    project = SimpleNamespace(
        id=uuid4(),
        project_id="project_123",
        project_name="Test Project",
    )

    fake_repository.projects = [project]

    fixed_raw_key = "tl_live_rotated_test_key_abcdefghijklmnopqrstuvwxyz123456"
    fixed_hash = "rotated_fixed_hash_value"
    fake_repository.active_key_to_revoke = None
    monkeypatch.setattr(
        service_module,
        "generate_raw_ingestion_key",
        lambda: fixed_raw_key,
    )

    monkeypatch.setattr(
        service_module,
        "generate_hash_ingestion_key",
        lambda value: fixed_hash,
    )

    service = ThreadlineProjectService(fake_db)
    service.repository = fake_repository

    result = await service.rotate_ingestion_key(
        project_id="project_123",
        owner_id=OWNER_ID,
    )
    assert result is None
    assert fake_repository.requested_project_id == "project_123"
    assert fake_repository.revoked_project_id_fk == project.id
    assert fake_repository.created_ingestion_key_data is None


@pytest.mark.asyncio
async def test_update_project_returns_updated_project_from_repository():
    fake_db = FakeDb()
    fake_repository = FakeThreadlineProjectRepository()

    project = SimpleNamespace(
        id=uuid4(),
        project_id="project_123",
        project_name="Test Project",
    )

    fake_repository.projects = [project]
    service = ThreadlineProjectService(fake_db)
    service.repository = fake_repository
    updated_project = await service.update_project(
        project_id=project.project_id,
        name="test-project",
        owner_id=OWNER_ID,
    )
    print(updated_project)
    assert fake_repository.update_name == updated_project["project_name"]
    assert fake_repository.updated_project_id == "project_123"


@pytest.mark.asyncio
async def test_resolve_ingestion_key_returns_ingestion_key_meta(monkeypatch):
    fake_db = FakeDb()
    fake_repository = FakeThreadlineProjectRepository()
    key_meta = SimpleNamespace(id=uuid4(), project_id_fk=uuid4())
    fake_repository.resolved_ingestion_key = key_meta
    raw_key = "tl_live_fixed_test_key_abcdefghijklmnopqrstuvwxyz123456"
    fixed_hash = "fixed_hash_value"

    monkeypatch.setattr(
        service_module,
        "generate_hash_ingestion_key",
        lambda value: fixed_hash,
    )

    service = ThreadlineProjectService(fake_db)
    service.repository = fake_repository

    result = await service.resolve_ingestion_key(raw_key)

    assert fake_repository.resolved_prefix == raw_key[:16]
    assert fake_repository.resolved_key_hash == fixed_hash
    assert result == key_meta
