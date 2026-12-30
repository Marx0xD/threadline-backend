from sqlalchemy import ForeignKeyConstraint

from app.database.base import Base
from app.database.model_registry import import_all_models


def test_internal_project_foreign_keys_target_the_project_uuid_primary_key() -> None:
    import_all_models()

    project_foreign_key_targets = {
        foreign_key.target_fullname
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if isinstance(constraint, ForeignKeyConstraint)
        for foreign_key in constraint.elements
        if foreign_key.target_fullname.startswith("threadline_project.")
    }

    assert project_foreign_key_targets == {"threadline_project.id"}
